"""Two-stage role-level staffing optimizer.

Stage 1 minimizes weighted uncovered headcount. Stage 2 keeps that optimal
shortage outcome and minimizes labor cost. It produces a capacity plan, not a
named-worker roster; worker availability belongs in a later allocation layer.
"""
from __future__ import annotations

from dataclasses import dataclass
from fractions import Fraction
from functools import reduce
from math import gcd, lcm
from itertools import groupby
from numbers import Integral

import numpy as np
import pandas as pd
from scipy.optimize import Bounds, LinearConstraint
from job_cancellation import cancellable_milp as milp
from scipy.sparse import coo_matrix, hstack


REQUIRED_COLUMNS = {"location_id", "bucket_start", "role_id", "required_headcount", "hourly_cost", "shortage_weight"}
FIXED_COVERAGE_COLUMNS = {"location_id", "bucket_start", "window_id", "minimum_headcount", "eligible_roles"}
ROLE_SOLVER_SECONDS = 20
MAX_ROLE_REQUIREMENTS = 20_000
MAX_ROLE_CHOICES = 50_000
MAX_ROLE_COEFFICIENTS = 2_000_000


class StaffingInfeasible(ValueError):
    """An evaluated staffing model has no schedule that satisfies its hard constraints."""

    def __init__(self, code, message, *, budget_cents=None, minimum_wage_cent_minutes=None):
        super().__init__(message)
        minimum_cents = None if minimum_wage_cent_minutes is None else (minimum_wage_cent_minutes + 59) // 60
        self.details = {
            "code": code, "message": message, "solver_status": "infeasible", "budget_cents": budget_cents,
            "minimum_wage_cent_minutes": minimum_wage_cent_minutes, "minimum_budget_cents": minimum_cents,
            "additional_budget_cents": None if minimum_cents is None or budget_cents is None
            else max(0, minimum_cents - budget_cents),
        }
        if code == "coverage_infeasible":
            self.details["diagnosis"] = {
                "conflicting_group": "Required coverage and hard staffing constraints, with the wage cap removed",
                "unchanged_constraints": "Operating periods, approved role and shift limits, and protected commitments",
                "budget_increase_can_help": False,
            }
        elif code == "budget_infeasible":
            self.details["diagnosis"] = {
                "conflicting_group": "Hard wage cap and the selected coverage and commitment policy",
                "unchanged_constraints": "Operating periods, approved role and shift limits, and protected commitments",
                "budget_increase_can_help": minimum_cents is not None,
                "proof": "Exact minimum under the same policy after removing only the wage cap",
            }


def _nonnegative_integer(value, label):
    if isinstance(value, (bool, np.bool_)) or not isinstance(value, Integral) or value < 0:
        raise ValueError(f"{label} must be a nonnegative integer.")
    return int(value)


def _hourly_wage_cents(value):
    try:
        cents = Fraction(str(value)) * 100
    except (ValueError, ZeroDivisionError):
        cents = Fraction(-1)
    if cents < 0 or cents.denominator != 1:
        raise ValueError("Hard wage accounting requires nonnegative hourly wages stated in whole cents.")
    return cents.numerator


def _paid_minutes(shifts):
    minutes = (pd.to_datetime(shifts["shift_end"]) - pd.to_datetime(shifts["shift_start"])) / pd.Timedelta(minutes=1)
    if ((~np.isfinite(minutes)) | (minutes <= 0) | (minutes % 1 != 0)).any():
        raise ValueError("Hard wage accounting requires positive, whole-minute paid shift durations.")
    if "paid_hours" in shifts and not np.isclose(shifts["paid_hours"], minutes / 60, rtol=0, atol=1e-9).all():
        raise ValueError("Paid hours disagree with the recorded shift start and end.")
    return [int(value) for value in minutes]


def paid_wage_cent_minutes(shifts: pd.DataFrame) -> int:
    """Exact total paid wage in USD cent-minutes, a sixtieth of one USD cent."""
    if shifts.empty:
        return 0
    rates = [_hourly_wage_cents(value) for value in shifts["hourly_cost"]]
    heads = [_nonnegative_integer(value, "Shift headcount") for value in shifts["headcount"]]
    totals = [rate * minutes * count for rate, minutes, count in zip(rates, _paid_minutes(shifts), heads)]
    if "estimated_labor_cost" in shifts and not np.isclose(
        shifts["estimated_labor_cost"], [value / 6000 for value in totals], rtol=1e-12, atol=1e-9,
    ).all():
        raise ValueError("Modeled wages disagree with the recorded hourly wages and paid shift durations.")
    return sum(totals)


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
    if len(requirements) > MAX_ROLE_REQUIREMENTS:
        raise ValueError(f"Plan at most {MAX_ROLE_REQUIREMENTS:,} role requirements in one calculation.")
    missing = sorted(REQUIRED_COLUMNS - set(requirements.columns))
    if missing:
        raise ValueError(f"Requirements input missing: {', '.join(missing)}")
    data = requirements[list(REQUIRED_COLUMNS)].copy()
    data["maximum_headcount"] = requirements.get("maximum_headcount", np.inf)
    data["bucket_start"] = pd.to_datetime(data["bucket_start"], errors="coerce")
    for column in ("required_headcount", "hourly_cost", "shortage_weight"):
        data[column] = pd.to_numeric(data[column], errors="coerce")
    data["maximum_headcount"] = pd.to_numeric(data["maximum_headcount"].fillna(np.inf), errors="raise")
    amounts = data[["required_headcount", "hourly_cost", "shortage_weight"]]
    if data.isna().any().any() or not np.isfinite(amounts).all().all() or (amounts < 0).any().any():
        raise ValueError("Requirements contain invalid timestamps or nonfinite or negative values.")
    finite_caps = data.loc[np.isfinite(data["maximum_headcount"]), "maximum_headcount"]
    if (data["maximum_headcount"] < 0).any() or (finite_caps % 1 != 0).any() or (data["required_headcount"] % 1 != 0).any():
        raise ValueError("Staffing requirements and capacities must be nonnegative integer headcounts.")
    if data.groupby(["location_id", "role_id"])["hourly_cost"].nunique().gt(1).any():
        raise ValueError("Each location and role must have one hourly wage for the planning run.")
    if data.duplicated(["location_id", "bucket_start", "role_id"]).any():
        raise ValueError("Requirements contain duplicate location/time/role buckets.")
    if data["bucket_start"].ne(data["bucket_start"].dt.floor(f"{constraints.bucket_minutes}min")).any():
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
                    if len(candidates) >= MAX_ROLE_CHOICES:
                        raise ValueError(f"The role plan exceeds {MAX_ROLE_CHOICES:,} shift choices. Reduce the period or role scope.")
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
    if fixed_coverage is not None and len(fixed_coverage) > MAX_ROLE_REQUIREMENTS:
        raise ValueError(f"Plan at most {MAX_ROLE_REQUIREMENTS:,} fixed coverage requirements in one calculation.")
    if fixed_coverage is None or fixed_coverage.empty:
        return pd.DataFrame(columns=[*sorted(FIXED_COVERAGE_COLUMNS), "coverage_until", "constraint_type"])
    missing = sorted(FIXED_COVERAGE_COLUMNS - set(fixed_coverage.columns))
    if missing:
        raise ValueError(f"Fixed coverage input missing: {', '.join(missing)}")
    data = fixed_coverage[list(FIXED_COVERAGE_COLUMNS)].copy()
    data["bucket_start"] = pd.to_datetime(data["bucket_start"], errors="coerce")
    bucket = pd.Timedelta(minutes=constraints.bucket_minutes)
    data["coverage_until"] = data["bucket_start"] + bucket
    if "coverage_until" in fixed_coverage:
        data["coverage_until"] = pd.to_datetime(fixed_coverage["coverage_until"], errors="raise")
        if not data["coverage_until"].gt(data["bucket_start"]).all():
            raise ValueError("Continuous coverage must end after it begins.")
    data["constraint_type"] = np.where(data["coverage_until"] > data["bucket_start"] + bucket, "continuity", "fixed_window")
    if "constraint_type" in fixed_coverage:
        data["constraint_type"] = fixed_coverage["constraint_type"]
    if not data["constraint_type"].isin(["continuity", "fixed_window"]).all():
        raise ValueError("Unknown fixed coverage constraint type.")
    if ((data["constraint_type"] == "fixed_window") & (data["coverage_until"] != data["bucket_start"] + bucket)).any():
        raise ValueError("A fixed-window row must cover exactly one planning bucket.")
    data["minimum_headcount"] = pd.to_numeric(data["minimum_headcount"], errors="coerce")
    data["eligible_roles"] = data["eligible_roles"].map(lambda roles: tuple(roles) if isinstance(roles, (list, tuple)) else ())
    if data.isna().any().any() or (data["minimum_headcount"] < 0).any() or data["eligible_roles"].map(len).eq(0).any():
        raise ValueError("Fixed coverage contains invalid timestamps, headcounts, or eligible roles.")
    if (data["minimum_headcount"] % 1 != 0).any() or data.duplicated(["location_id", "bucket_start", "window_id"]).any():
        raise ValueError("Fixed coverage headcounts must be integers with unique location/time/window rows.")
    if any(data[col].ne(data[col].dt.floor(f"{constraints.bucket_minutes}min")).any() for col in ("bucket_start", "coverage_until")):
        raise ValueError("Fixed coverage timestamps are not aligned to the planning bucket size.")
    return data.sort_values(["location_id", "bucket_start", "window_id"]).reset_index(drop=True)


def integer_objective(weights):
    """Use the smallest integer coefficients proportional to decimal policy weights.

    A one-unit change in this objective exceeds the MILP feasibility tolerance,
    including when a configured weight is much smaller than that tolerance.
    """
    ratios = {v: Fraction(str(v)) for v in np.unique(weights)}
    denominator = lcm(*(fraction.denominator for fraction in ratios.values()))
    integers = {v: int(fraction * denominator) for v, fraction in ratios.items()}
    common = reduce(gcd, integers.values(), 0) or 1
    return np.array([integers[v] // common for v in weights], dtype=float)


def additional_window_workers(residual):
    """Minimum extra heads for overlapping window floors after ordinary gaps are filled."""
    if not residual:
        return 0
    eligible = [set(roles) for roles, amount in residual]
    counts = [amount for roles, amount in residual]
    if set.intersection(*eligible):
        return max(counts)
    roles = sorted(set.union(*eligible))
    incidence = [[int(role in group) for role in roles] for group in eligible]
    result = milp(np.ones(len(roles)), integrality=np.ones(len(roles)),
                  bounds=Bounds(0, max(counts)), constraints=LinearConstraint(incidence, counts, np.inf),
                  options={"mip_rel_gap": 0, "time_limit": ROLE_SOLVER_SECONDS})
    if not result.success:
        raise RuntimeError(f"Physical shortage accounting failed: {result.message}")
    added = np.rint(result.x).astype(int)
    if (np.asarray(incidence) @ added < counts).any():
        raise RuntimeError("Physical shortage accounting returned insufficient capacity.")
    return int(added.sum())


def shortage_ledger(coverage, fixed):
    # Ordinary role minima are dedicated. Fixed floors count the same active
    # heads across every floor for which their role is eligible.
    keys = ["location_id", "bucket_start"]
    ledger = coverage.groupby(keys, as_index=True)["shortage_headcount"].sum().to_frame("ordinary_shortage_slots")
    ledger["fixed_shortage_slots"] = 0
    ledger["uncovered_worker_slots"] = ledger["ordinary_shortage_slots"]
    gaps = fixed.loc[fixed.constraint_type.eq("fixed_window") & fixed.shortage_headcount.gt(0)]
    if not gaps.empty:
        ordinary = coverage.set_index(keys + ["role_id"])["shortage_headcount"].to_dict()
        cache = {}
        for (location, stamp), windows in gaps.groupby(keys):
            residual = []
            for row in windows.itertuples(index=False):
                roles = tuple(sorted(set(row.eligible_roles)))
                extra = row.shortage_headcount - sum(ordinary.get((location, stamp, role), 0) for role in roles)
                if extra > 0:
                    residual.append((roles, int(extra)))
            signature = tuple(sorted(residual))
            if signature not in cache:
                cache[signature] = additional_window_workers(signature)
            ledger.loc[(location, stamp), "fixed_shortage_slots"] = windows.shortage_headcount.sum()
            ledger.loc[(location, stamp), "uncovered_worker_slots"] += cache[signature]
    return ledger.reset_index()


def plan_result(shifts, coverage, fixed, solver_status):
    ledger = shortage_ledger(coverage, fixed)
    continuity_missing = int(fixed.loc[fixed.constraint_type.eq("continuity"), "shortage_headcount"].sum())
    missing = int(ledger.uncovered_worker_slots.sum())
    return {
        "status": "OPTIMAL_ROLE_LEVEL_CAPACITY_PLAN" if solver_status == "optimal" else "NO_FEASIBLE_SHIFTS",
        "solver_status": solver_status,
        "coverage_status": "soft_shortage" if missing or continuity_missing else "covered",
        "weighted_shortage": float((coverage.shortage_headcount * coverage.shortage_weight).sum() + fixed.shortage_headcount.sum()),
        "uncovered_worker_slots": missing,
        "ordinary_shortage_slots": int(ledger.ordinary_shortage_slots.sum()),
        "fixed_shortage_slots": int(ledger.fixed_shortage_slots.sum()),
        "continuity_shortage": continuity_missing,
        "paid_hours": float((shifts.paid_hours * shifts.headcount).sum()),
        "active_hours": float((shifts.active_hours * shifts.headcount).sum()),
        "estimated_labor_cost": float(shifts.estimated_labor_cost.sum()),
        "shifts": shifts, "coverage": coverage, "fixed_coverage": fixed, "shortages": ledger,
    }


def _budget_result(plan, budget_cents, committed, strict):
    if budget_cents is not None or strict:
        wages = paid_wage_cent_minutes(plan["shifts"])
        total = wages + committed
        if budget_cents is not None and total > budget_cents * 60:
            raise RuntimeError("Selected shifts exceeded the hard budget during exact paid-time verification.")
        plan["estimated_labor_cost"] = wages / 6000
        plan["budget"] = {
            "limit_cents": budget_cents, "labor_cost_cent_minutes": wages,
            "committed_wage_cent_minutes": committed, "total_wage_cent_minutes": total,
            "require_full_coverage": strict,
        }
        if strict:
            plan["budget"]["minimum_budget_cents"] = (total + 59) // 60
    return plan


def optimize(requirements: pd.DataFrame, constraints: ShiftConstraints = ShiftConstraints(),
             fixed_coverage: pd.DataFrame | None = None, *,
             full_period_roles: frozenset[str] = frozenset(), budget_cents: int | None = None,
             require_full_coverage: bool | None = None, committed_wage_cent_minutes: int = 0) -> dict:
    """Minimize cost after authorized shortages, under any supplied hard wage budget."""
    if require_full_coverage is not None and type(require_full_coverage) is not bool:
        raise ValueError("require_full_coverage must be a Boolean.")
    if budget_cents is not None:
        budget_cents = _nonnegative_integer(budget_cents, "Budget in cents")
    committed = _nonnegative_integer(committed_wage_cent_minutes, "Committed paid wage units")
    strict = budget_cents is not None if require_full_coverage is None else require_full_coverage
    if committed and budget_cents is None and not strict:
        raise ValueError("Committed paid wage units require a hard budget or exact full-coverage accounting.")
    exact_wages = budget_cents is not None or strict
    req = validate_requirements(requirements, constraints)
    fixed = validate_fixed_coverage(fixed_coverage, constraints)
    rates = {value: _hourly_wage_cents(value) for value in req.hourly_cost.unique()} if exact_wages else {}
    if not fixed.empty:
        role_catalog = req.groupby("location_id")["role_id"].agg(set).to_dict()
        time_keys = set(zip(req.location_id, req.bucket_start))
        for row in fixed.itertuples(index=False):
            if set(row.eligible_roles) - role_catalog.get(row.location_id, set()):
                raise ValueError("Fixed coverage references a role without a wage and availability grid at its location.")
            if (row.location_id, row.bucket_start) not in time_keys:
                raise ValueError("Fixed coverage starts outside the location's operating grid.")

    def coverage_failure():
        return StaffingInfeasible("coverage_infeasible", "No schedule can meet the required coverage under the staffing constraints.",
                                  budget_cents=budget_cents)

    def budget_failure():
        # A separate hard-coverage solve establishes whether any higher budget
        # could help and the smallest budget in whole cents that can.
        minimum = committed
        if strict:
            try:
                compliant = optimize(req, constraints, fixed, full_period_roles=full_period_roles,
                                     require_full_coverage=True)
            except StaffingInfeasible as error:
                raise coverage_failure() from error
            minimum += compliant["budget"]["labor_cost_cent_minutes"]
        return StaffingInfeasible("budget_infeasible", "No schedule satisfies the hard paid-wage budget and coverage policy.",
                                  budget_cents=budget_cents, minimum_wage_cent_minutes=minimum)

    remaining_wage_units = None if budget_cents is None else budget_cents * 60 - committed
    if remaining_wage_units is not None and remaining_wage_units < 0:
        raise budget_failure()
    candidates = candidate_shifts(req, constraints)
    if full_period_roles:
        if full_period_roles - set(req.role_id):
            raise ValueError("A full-period restriction references an unknown role.")
        if req.location_id.nunique() != 1 or req.bucket_start.dt.normalize().nunique() != 1:
            raise ValueError("Full-period role restrictions require one operating period per solve.")
        entire = (candidates.coverage_start.eq(req.bucket_start.min()) &
                  candidates.coverage_end.eq(req.bucket_start.max() + pd.Timedelta(minutes=constraints.bucket_minutes)))
        candidates = candidates.loc[entire | ~candidates.role_id.isin(full_period_roles)].reset_index(drop=True)
    if candidates.empty:
        if strict and (req["required_headcount"].gt(0).any() or fixed["minimum_headcount"].gt(0).any()):
            raise coverage_failure()
        coverage = req.copy()
        coverage["scheduled_headcount"] = 0
        coverage["shortage_headcount"] = coverage["required_headcount"]
        fixed["scheduled_headcount"] = 0
        fixed["shortage_headcount"] = fixed["minimum_headcount"]
        shifts = candidates.assign(headcount=pd.Series(dtype=int), estimated_labor_cost=pd.Series(dtype=float),
                                   hourly_cost=pd.Series(dtype=float), active_hours=pd.Series(dtype=float))
        plan = plan_result(shifts, coverage, fixed, "optimal" if exact_wages else "no_candidate_shifts")
        return _budget_result(plan, budget_cents, committed, strict)

    shift_count, bucket_count = len(candidates), len(req)
    # A duplicate of a candidate above every eligible floor cannot improve
    # coverage. Actual hard caps are imposed on each bucket below.
    peaks = req.groupby(["location_id", "role_id"])["required_headcount"].max().to_dict()
    for row in fixed.itertuples(index=False):
        for role in row.eligible_roles:
            key = row.location_id, role
            peaks[key] = max(peaks[key], row.minimum_headcount)
    upper_shifts = [peaks[row.location_id, row.role_id] for row in candidates.itertuples(index=False)]
    rows, cols, values = [], [], []
    for shift_index, shift in enumerate(candidates.itertuples(index=False)):
        covered = req.index[(req["location_id"] == shift.location_id) & (req["role_id"] == shift.role_id) &
                            (req["bucket_start"] >= shift.coverage_start) & (req["bucket_start"] < shift.coverage_end)]
        if len(values) + len(covered) > MAX_ROLE_COEFFICIENTS:
            raise ValueError("The role coverage matrix exceeds the local resource limit. Reduce the period or role scope.")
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
                                   (candidates["coverage_end"] >= row.coverage_until)]
        if len(values) + len(fixed_values) + len(covered) > MAX_ROLE_COEFFICIENTS:
            raise ValueError("The fixed coverage matrix exceeds the local resource limit. Reduce the period or role scope.")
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
    shortage_count = bucket_count + fixed_count
    shortage_bound = np.zeros(shortage_count) if strict else np.concatenate([lower, fixed["minimum_headcount"].to_numpy(dtype=float)])
    bounds = Bounds(np.zeros(shift_count + shortage_count), np.concatenate([upper_shifts, shortage_bound]))
    integrality = np.ones(shift_count + shortage_count)
    role_cost = req.groupby(["location_id", "role_id"])["hourly_cost"].first().to_dict()
    wages = np.array([role_cost[row.location_id, row.role_id] for row in candidates.itertuples(index=False)])
    labor_cost = candidates.paid_hours.to_numpy() * wages
    if exact_wages:
        exact_costs = [rates[wage] * minutes for wage, minutes in zip(wages, _paid_minutes(candidates))]
        divisor = reduce(gcd, exact_costs, 0) or 1
        scaled_costs = [cost // divisor for cost in exact_costs]
        max_cost = sum(cost * int(upper) for cost, upper in zip(scaled_costs, upper_shifts))
        # Keep the integer cost comparison in the solver's supported numerical range.
        if max(scaled_costs, default=0) >= (1 << 49) or max_cost >= (1 << 49):
            raise ValueError("Hard wage accounting exceeds the solver's supported integer-cost range.")
        cost_units = np.array(scaled_costs, dtype=float)
        if remaining_wage_units is not None and remaining_wage_units // divisor < max_cost:
            cap = np.concatenate([cost_units, np.zeros(shortage_count)])
            base_constraints.append(LinearConstraint(cap, -np.inf, remaining_wage_units // divisor))
    else:
        paid_minutes = ((candidates.shift_end - candidates.shift_start) / pd.Timedelta(minutes=1)).to_numpy()
        cost_units = integer_objective(wages) * paid_minutes

    stage_two_constraints = base_constraints
    if not strict:
        shortage_weights = integer_objective(np.concatenate([weights, np.ones(fixed_count)]))
        stage_one_cost = np.concatenate([np.zeros(shift_count), shortage_weights])
        stage_one = milp(c=stage_one_cost, integrality=integrality, bounds=bounds, constraints=base_constraints,
                         options={"mip_rel_gap": 0, "time_limit": ROLE_SOLVER_SECONDS})
        if not stage_one.success:
            raise RuntimeError(f"Stage 1 optimization failed: {stage_one.message}")
        optimal_shortage = float(np.dot(shortage_weights, np.rint(stage_one.x[shift_count:])))
        shortage_limit = coo_matrix((shortage_weights, (np.zeros(shortage_count), np.arange(shift_count, shift_count + shortage_count))),
                                    shape=(1, shift_count + shortage_count))
        stage_two_constraints = base_constraints + [LinearConstraint(shortage_limit, -np.inf, optimal_shortage)]
    stage_two = milp(c=np.concatenate([cost_units, np.zeros(shortage_count)]), integrality=integrality,
                     bounds=bounds, constraints=stage_two_constraints,
                     options={"mip_rel_gap": 0, "time_limit": ROLE_SOLVER_SECONDS})
    if not stage_two.success:
        if strict and stage_two.status == 2:
            raise coverage_failure() if budget_cents is None else budget_failure()
        raise RuntimeError(f"Stage 2 optimization failed: {stage_two.message}")

    quantities = np.rint(stage_two.x[:shift_count]).astype(int)
    shifts = candidates.loc[quantities > 0].copy()
    shifts["headcount"] = quantities[quantities > 0]
    shifts["active_hours"] = (shifts["coverage_end"] - shifts["coverage_start"]).dt.total_seconds() / 3600
    shifts["hourly_cost"] = wages[quantities > 0]
    shifts["estimated_labor_cost"] = labor_cost[quantities > 0] * quantities[quantities > 0]
    scheduled = np.asarray(coverage_matrix @ quantities).reshape(-1).astype(int)
    coverage = req.copy()
    coverage["scheduled_headcount"] = scheduled
    coverage["shortage_headcount"] = (coverage["required_headcount"] - scheduled).clip(lower=0)
    fixed["scheduled_headcount"] = np.asarray(fixed_matrix @ quantities).reshape(-1).astype(int)
    fixed["shortage_headcount"] = (fixed["minimum_headcount"] - fixed["scheduled_headcount"]).clip(lower=0)
    realized = np.concatenate([coverage["shortage_headcount"], fixed["shortage_headcount"]])
    shortage_failure = realized.any() if strict else np.dot(shortage_weights, realized) != optimal_shortage
    if (shortage_failure or (scheduled > req["maximum_headcount"]).any()
            or abs(np.dot(cost_units, quantities) - stage_two.fun) >= 0.5):
        raise RuntimeError("Selected shifts failed verification against the objectives or staffing caps.")
    plan = plan_result(shifts.reset_index(drop=True), coverage, fixed, "optimal")
    return _budget_result(plan, budget_cents, committed, strict)
