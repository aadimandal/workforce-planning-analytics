"""Two-stage role-level staffing optimizer.

Stage 1 minimizes weighted uncovered headcount. Stage 2 keeps that optimal
shortage outcome and minimizes labor cost. It produces a capacity plan, not a
named-worker roster; worker availability belongs in a later allocation layer.
"""
from __future__ import annotations

from dataclasses import dataclass
from itertools import groupby

import numpy as np
import pandas as pd
from scipy.optimize import Bounds, LinearConstraint, milp
from scipy.sparse import coo_matrix, hstack


REQUIRED_COLUMNS = {"location_id", "bucket_start", "role_id", "required_headcount", "hourly_cost", "shortage_weight"}
FIXED_COVERAGE_COLUMNS = {"location_id", "bucket_start", "window_id", "minimum_headcount", "eligible_roles"}


@dataclass(frozen=True)
class ShiftConstraints:
    bucket_minutes: int = 30
    minimum_hours: float = 2.0
    maximum_hours: float = 8.0
    start_increment_minutes: int = 30
    pre_shift_buffer_minutes: int = 0
    post_shift_buffer_minutes: int = 0

    def validate(self) -> None:
        if self.bucket_minutes <= 0 or 60 % self.bucket_minutes != 0:
            raise ValueError("bucket_minutes must be a positive divisor of 60.")
        if not 0 < self.minimum_hours <= self.maximum_hours:
            raise ValueError("minimum_hours must be positive and no larger than maximum_hours.")
        if (self.minimum_hours * 60) % self.bucket_minutes or (self.maximum_hours * 60) % self.bucket_minutes:
            raise ValueError("Shift lengths must align to the planning bucket size.")
        if self.start_increment_minutes <= 0 or self.start_increment_minutes % self.bucket_minutes:
            raise ValueError("start_increment_minutes must be a positive multiple of bucket_minutes.")
        if self.pre_shift_buffer_minutes < 0 or self.post_shift_buffer_minutes < 0:
            raise ValueError("Shift buffers cannot be negative.")
        if (self.pre_shift_buffer_minutes + self.post_shift_buffer_minutes) / 60 >= self.maximum_hours:
            raise ValueError("Combined shift buffers must be shorter than the maximum shift length.")


def validate_requirements(requirements: pd.DataFrame, constraints: ShiftConstraints) -> pd.DataFrame:
    constraints.validate()
    missing = sorted(REQUIRED_COLUMNS - set(requirements.columns))
    if missing:
        raise ValueError(f"Requirements input missing: {', '.join(missing)}")
    data = requirements[list(REQUIRED_COLUMNS)].copy()
    data["maximum_headcount"] = requirements.get("maximum_headcount", np.inf)
    data["bucket_start"] = pd.to_datetime(data["bucket_start"], errors="coerce")
    for column in ("required_headcount", "hourly_cost", "shortage_weight"):
        data[column] = pd.to_numeric(data[column], errors="coerce")
    data["maximum_headcount"] = pd.to_numeric(data["maximum_headcount"], errors="coerce").fillna(np.inf)
    if data.isna().any().any() or (data[["required_headcount", "hourly_cost", "shortage_weight", "maximum_headcount"]] < 0).any().any():
        raise ValueError("Requirements contain invalid timestamps or negative values.")
    if (data["required_headcount"] % 1 != 0).any():
        raise ValueError("required_headcount must be an integer.")
    if data.duplicated(["location_id", "bucket_start", "role_id"]).any():
        raise ValueError("Requirements contain duplicate location/time/role buckets.")
    minute = data["bucket_start"].dt.minute
    if ((minute % constraints.bucket_minutes != 0) | (data["bucket_start"].dt.second != 0)).any():
        raise ValueError("Requirement timestamps are not aligned to the planning bucket size.")
    return data.sort_values(["location_id", "role_id", "bucket_start"]).reset_index(drop=True)


def candidate_shifts(requirements: pd.DataFrame, constraints: ShiftConstraints) -> pd.DataFrame:
    """Enumerate contiguous, within-day role/location shift candidates."""
    bucket = pd.Timedelta(minutes=constraints.bucket_minutes)
    buffer_minutes = constraints.pre_shift_buffer_minutes + constraints.post_shift_buffer_minutes
    min_slots = max(1, int(np.ceil((constraints.minimum_hours * 60 - buffer_minutes) / constraints.bucket_minutes)))
    max_slots = int(np.floor((constraints.maximum_hours * 60 - buffer_minutes) / constraints.bucket_minutes))
    candidates = []
    for (location, role, day), frame in requirements.groupby(
        ["location_id", "role_id", requirements["bucket_start"].dt.normalize()], sort=True
    ):
        timestamps = frame["bucket_start"].sort_values().tolist()
        for _, segment_iterator in groupby(enumerate(timestamps), lambda item: item[1] - item[0] * bucket):
            segment = [timestamp for _, timestamp in segment_iterator]
            for start_index in range(len(segment)):
                if ((segment[start_index].hour * 60 + segment[start_index].minute) % constraints.start_increment_minutes) != 0:
                    continue
                for slots in range(min_slots, min(max_slots, len(segment) - start_index) + 1):
                    start = segment[start_index]
                    end = segment[start_index + slots - 1] + bucket
                    candidates.append({
                        "location_id": location,
                        "role_id": role,
                        "coverage_start": start,
                        "coverage_end": end,
                        "shift_start": start - pd.Timedelta(minutes=constraints.pre_shift_buffer_minutes),
                        "shift_end": end + pd.Timedelta(minutes=constraints.post_shift_buffer_minutes),
                        "paid_hours": (slots * constraints.bucket_minutes + buffer_minutes) / 60,
                    })
    return pd.DataFrame(candidates, columns=["location_id", "role_id", "coverage_start", "coverage_end", "shift_start", "shift_end", "paid_hours"])


def validate_fixed_coverage(fixed_coverage: pd.DataFrame | None, constraints: ShiftConstraints) -> pd.DataFrame:
    if fixed_coverage is None or fixed_coverage.empty:
        return pd.DataFrame(columns=sorted(FIXED_COVERAGE_COLUMNS))
    missing = sorted(FIXED_COVERAGE_COLUMNS - set(fixed_coverage.columns))
    if missing:
        raise ValueError(f"Fixed coverage input missing: {', '.join(missing)}")
    data = fixed_coverage[list(FIXED_COVERAGE_COLUMNS)].copy()
    data["bucket_start"] = pd.to_datetime(data["bucket_start"], errors="coerce")
    if "coverage_until" in fixed_coverage:
        data["coverage_until"] = pd.to_datetime(fixed_coverage["coverage_until"], errors="raise")
        if not data["coverage_until"].gt(data["bucket_start"]).all():
            raise ValueError("Continuous coverage must end after it begins.")
    data["minimum_headcount"] = pd.to_numeric(data["minimum_headcount"], errors="coerce")
    data["eligible_roles"] = data["eligible_roles"].map(lambda roles: tuple(roles) if isinstance(roles, (list, tuple)) else ())
    if data.isna().any().any() or (data["minimum_headcount"] < 0).any() or data["eligible_roles"].map(len).eq(0).any():
        raise ValueError("Fixed coverage contains invalid timestamps, headcounts, or eligible roles.")
    if (data["minimum_headcount"] % 1 != 0).any() or data.duplicated(["location_id", "bucket_start", "window_id"]).any():
        raise ValueError("Fixed coverage headcounts must be integers with unique location/time/window rows.")
    if ((data["bucket_start"].dt.minute % constraints.bucket_minutes != 0) | (data["bucket_start"].dt.second != 0)).any():
        raise ValueError("Fixed coverage timestamps are not aligned to the planning bucket size.")
    return data.sort_values(["location_id", "bucket_start", "window_id"]).reset_index(drop=True)


def optimize(requirements: pd.DataFrame, constraints: ShiftConstraints = ShiftConstraints(),
             fixed_coverage: pd.DataFrame | None = None, *,
             full_period_roles: frozenset[str] = frozenset()) -> dict[str, pd.DataFrame | float | str]:
    """Return a minimum-shortage, minimum-cost role-level capacity plan."""
    req = validate_requirements(requirements, constraints)
    fixed = validate_fixed_coverage(fixed_coverage, constraints)
    candidates = candidate_shifts(req, constraints)
    if full_period_roles:
        if req.location_id.nunique() != 1 or req.bucket_start.dt.normalize().nunique() != 1:
            raise ValueError("Full-period role restrictions require one operating period per solve.")
        entire = (candidates.coverage_start.eq(req.bucket_start.min()) &
                  candidates.coverage_end.eq(req.bucket_start.max() + pd.Timedelta(minutes=constraints.bucket_minutes)))
        candidates = candidates.loc[entire | ~candidates.role_id.isin(full_period_roles)].reset_index(drop=True)
    if candidates.empty:
        coverage = req.copy()
        coverage["scheduled_headcount"] = 0
        coverage["shortage_headcount"] = coverage["required_headcount"]
        fixed["scheduled_headcount"] = 0
        fixed["shortage_headcount"] = fixed["minimum_headcount"]
        return {"status": "NO_FEASIBLE_SHIFTS", "weighted_shortage": float((coverage["shortage_headcount"] * coverage["shortage_weight"]).sum() + fixed["shortage_headcount"].sum()),
                "shifts": candidates.assign(headcount=pd.Series(dtype=int), estimated_labor_cost=pd.Series(dtype=float)), "coverage": coverage,
                "fixed_coverage": fixed}

    bucket = pd.Timedelta(minutes=constraints.bucket_minutes)
    shift_count, bucket_count = len(candidates), len(req)
    peak_by_role = req.groupby(["location_id", "role_id"])["required_headcount"].max().to_dict()
    maximum_by_role = req.groupby(["location_id", "role_id"])["maximum_headcount"].min().to_dict()
    fixed_peak_by_role = {role: fixed.loc[fixed["eligible_roles"].map(lambda roles: role in roles), "minimum_headcount"].max()
                          for role in req["role_id"].unique()}
    upper_shifts = np.array([min(max(peak_by_role[(row.location_id, row.role_id)], fixed_peak_by_role.get(row.role_id, 0) or 0),
                                 maximum_by_role[(row.location_id, row.role_id)]) for row in candidates.itertuples(index=False)], dtype=float)
    rows, cols, values = [], [], []
    for shift_index, shift in enumerate(candidates.itertuples(index=False)):
        covered = req.index[(req["location_id"] == shift.location_id) & (req["role_id"] == shift.role_id) &
                            (req["bucket_start"] >= shift.coverage_start) & (req["bucket_start"] < shift.coverage_end)]
        rows.extend(covered.tolist())
        cols.extend([shift_index] * len(covered))
        values.extend([1.0] * len(covered))
    coverage_matrix = coo_matrix((values, (rows, cols)), shape=(bucket_count, shift_count)).tocsr()
    shortages = coo_matrix((np.ones(bucket_count), (np.arange(bucket_count), np.arange(bucket_count))), shape=(bucket_count, bucket_count)).tocsr()
    fixed_count = len(fixed)
    fixed_rows, fixed_cols, fixed_values = [], [], []
    for fixed_index, row in enumerate(fixed.itertuples(index=False)):
        covered = candidates.index[(candidates["location_id"].eq(row.location_id)) &
                                   (candidates["role_id"].isin(row.eligible_roles)) &
                                   (candidates["coverage_start"] <= row.bucket_start) &
                                   (candidates["coverage_end"] >= getattr(row, "coverage_until", row.bucket_start + bucket))]
        fixed_rows.extend([fixed_index] * len(covered))
        fixed_cols.extend(covered.tolist())
        fixed_values.extend([1.0] * len(covered))
    fixed_matrix = coo_matrix((fixed_values, (fixed_rows, fixed_cols)), shape=(fixed_count, shift_count)).tocsr()
    fixed_shortages = coo_matrix((np.ones(fixed_count), (np.arange(fixed_count), np.arange(fixed_count))), shape=(fixed_count, fixed_count)).tocsr()
    zeros_normal_fixed = coo_matrix((bucket_count, fixed_count))
    zeros_fixed_normal = coo_matrix((fixed_count, bucket_count))
    matrix = hstack([coverage_matrix, shortages, zeros_normal_fixed], format="csr")
    fixed_constraint_matrix = hstack([fixed_matrix, zeros_fixed_normal, fixed_shortages], format="csr")
    capacity_matrix = hstack([coverage_matrix, coo_matrix((bucket_count, bucket_count + fixed_count))], format="csr")
    lower = req["required_headcount"].to_numpy(dtype=float)
    upper = np.full(bucket_count, np.inf)
    base_constraints = [LinearConstraint(matrix, lower, upper),
                        LinearConstraint(capacity_matrix, -np.inf, req["maximum_headcount"].to_numpy(dtype=float))]
    if fixed_count:
        base_constraints.append(LinearConstraint(fixed_constraint_matrix, fixed["minimum_headcount"].to_numpy(dtype=float), np.inf))
    weights = req["shortage_weight"].to_numpy(dtype=float)
    stage_one_cost = np.concatenate([np.zeros(shift_count), weights, np.ones(fixed_count)])
    bounds = Bounds(np.zeros(shift_count + bucket_count + fixed_count), np.concatenate([upper_shifts, lower, fixed["minimum_headcount"].to_numpy(dtype=float)]))
    integrality = np.ones(shift_count + bucket_count + fixed_count)
    stage_one = milp(c=stage_one_cost, integrality=integrality, bounds=bounds, constraints=base_constraints)
    if not stage_one.success:
        raise RuntimeError(f"Stage 1 optimization failed: {stage_one.message}")
    optimal_shortage = float(np.dot(stage_one_cost[shift_count:], np.rint(stage_one.x[shift_count:])))

    role_cost = req.groupby(["location_id", "role_id"])["hourly_cost"].first().to_dict()
    labor_cost = np.array([row.paid_hours * role_cost[(row.location_id, row.role_id)] for row in candidates.itertuples(index=False)])
    shortage_weights = np.concatenate([weights, np.ones(fixed_count)])
    shortage_limit = coo_matrix((shortage_weights, (np.zeros(bucket_count + fixed_count), np.arange(shift_count, shift_count + bucket_count + fixed_count))),
                                shape=(1, shift_count + bucket_count + fixed_count))
    stage_two_constraints = base_constraints + [LinearConstraint(shortage_limit, -np.inf, optimal_shortage + 1e-6)]
    stage_two = milp(c=np.concatenate([labor_cost, np.zeros(bucket_count + fixed_count)]), integrality=integrality,
                     bounds=bounds, constraints=stage_two_constraints)
    if not stage_two.success:
        raise RuntimeError(f"Stage 2 optimization failed: {stage_two.message}")

    quantities = np.rint(stage_two.x[:shift_count]).astype(int)
    shifts = candidates.loc[quantities > 0].copy()
    shifts["headcount"] = quantities[quantities > 0]
    shifts["estimated_labor_cost"] = labor_cost[quantities > 0] * quantities[quantities > 0]
    scheduled = np.asarray(coverage_matrix @ quantities).reshape(-1).astype(int)
    coverage = req.copy()
    coverage["scheduled_headcount"] = scheduled
    coverage["shortage_headcount"] = (coverage["required_headcount"] - scheduled).clip(lower=0)
    fixed["scheduled_headcount"] = np.asarray(fixed_matrix @ quantities).reshape(-1).astype(int)
    fixed["shortage_headcount"] = (fixed["minimum_headcount"] - fixed["scheduled_headcount"]).clip(lower=0)
    return {"status": "OPTIMAL_ROLE_LEVEL_CAPACITY_PLAN", "weighted_shortage": optimal_shortage,
            "shifts": shifts.reset_index(drop=True), "coverage": coverage, "fixed_coverage": fixed}
