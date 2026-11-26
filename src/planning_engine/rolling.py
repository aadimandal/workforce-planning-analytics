"""Role-capacity rolling optimization over whole local operating dates.

Protected shifts keep all paid and active coordinates and their booked wage.
Editable dates are solved under the current policy. This engine has no named
assignments, overtime, or cross-date concurrency constraints.
"""
from __future__ import annotations

from collections import Counter, defaultdict
from dataclasses import dataclass
from fractions import Fraction
from math import isclose
from pathlib import Path
import json
from tempfile import TemporaryDirectory

import pandas as pd

from coverage_rules import compile_fixed_coverage, compile_requirements, load_role_config
from planning_calendar import is_closed_date, staffed_window
from planning_engine.workflow import solver_config
import staffing_optimizer as staffing


BUCKET_KEY = ["location_id", "bucket_start"]
ROLE_KEY = [*BUCKET_KEY, "role_id"]
SHIFT_TIMES = ["coverage_start", "coverage_end", "shift_start", "shift_end"]
SHIFT_KEY = ["location_id", "role_id", *SHIFT_TIMES]
SHIFT_AMOUNTS = ["headcount", "paid_hours", "active_hours", "hourly_cost", "estimated_labor_cost"]
MAX_HORIZON_DAYS = 366


class RollingConflict(ValueError):
    """A proposed scope or constraint would invalidate a protected schedule."""

    def __init__(self, code, message):
        super().__init__(message)
        self.details = {"code": code, "message": message, "solver_status": "blocked"}


@dataclass(frozen=True)
class Window:
    start: pd.Timestamp
    days: int

    @property
    def dates(self):
        return pd.date_range(self.start, periods=self.days, freq="D")

    @property
    def end(self):
        return self.start + pd.Timedelta(days=self.days - 1)


def _date(value):
    timestamp = pd.Timestamp(value)
    if value is None or pd.isna(timestamp) or timestamp.tzinfo is not None or timestamp != timestamp.normalize():
        raise ValueError("Use a whole local operating date for a rolling plan.")
    return timestamp


def _window(start, days):
    if type(days) is not int or not 1 <= days <= MAX_HORIZON_DAYS:
        raise ValueError(f"Choose a rolling horizon from 1 to {MAX_HORIZON_DAYS} calendar days.")
    return Window(_date(start), days)


def _dataframe(data, required, dates):
    frame = pd.DataFrame(data).copy()
    if frame.empty:
        for column in required:
            if column not in frame:
                frame[column] = pd.Series(dtype=object)
    if not set(required).issubset(frame.columns):
        raise ValueError("A rolling forecast or saved schedule is missing required evidence columns.")
    for field in dates:
        frame[field] = pd.to_datetime(frame[field], format="ISO8601")
        if frame[field].isna().any() or frame[field].dt.tz is not None:
            raise ValueError("A rolling forecast or saved schedule must use local operating timestamps.")
    return frame


def _on_dates(frame, column, dates):
    if frame.empty:
        return frame.copy()
    return frame.loc[frame[column].dt.normalize().isin(dates)].copy()


def _date_strings(dates):
    return [date.strftime("%Y-%m-%d") for date in sorted(dates)]


def _calendar(config, locations, dates):
    width = pd.Timedelta(minutes=config["bucket_minutes"])
    buckets = set()
    for location in locations:
        for day in dates:
            if is_closed_date(day, config, location):
                continue
            start, end = staffed_window(day, config, location)
            if end <= start or start.floor(width) != start or (end - start) % width:
                raise RollingConflict(
                    "unsupported_calendar",
                    f"The operating hours in {location} on {day.date()} must form a same-day, aligned grid.",
                )
            buckets.update((location, stamp) for stamp in pd.date_range(start, end, freq=width, inclusive="left"))
    return buckets


def _forecast_coordinates(forecast, config, locations, dates):
    keys = set(forecast[BUCKET_KEY].itertuples(index=False, name=None))
    if len(keys) != len(forecast) or keys != _calendar(config, locations, dates):
        raise RollingConflict(
            "forecast_calendar_mismatch",
            "The forecast must include exactly one row per open bucket in the selected locations and dates.",
        )
    return keys


def _compile(forecast, config):
    with TemporaryDirectory() as temp:
        file = Path(temp) / "config.json"
        file.write_text(json.dumps(config), encoding="utf-8")
        roles, rules = load_role_config(file)
    windows = config.get("fixed_coverage_windows", [])
    width = config["bucket_minutes"]
    shift = config.get("shift_constraints", {})
    constraints = staffing.ShiftConstraints(
        bucket_minutes=width, minimum_hours=shift.get("minimum_hours", 2),
        maximum_hours=shift.get("maximum_hours", 8),
        start_increment_minutes=shift.get("start_increment_minutes", width),
        pre_shift_buffer_minutes=shift.get("pre_shift_buffer_minutes", 0),
        post_shift_buffer_minutes=shift.get("post_shift_buffer_minutes", 0),
    )
    requirements = compile_requirements(
        forecast, roles, rules, config.get("location_overrides"), fixed_windows=windows,
    )
    fixed = compile_fixed_coverage(forecast, windows, roles, bucket_minutes=width)
    return staffing.validate_requirements(requirements, constraints), staffing.validate_fixed_coverage(fixed, constraints), constraints


def _coverage(shifts, requirements, fixed, constraints, *, reprice=False):
    """Verify paid and active coordinates and recompute realized coverage."""
    if shifts.duplicated(SHIFT_KEY).any():
        raise RollingConflict("duplicate_commitment", "The shift evidence contains duplicate commitments.")
    width = pd.Timedelta(minutes=constraints.bucket_minutes)
    before = pd.Timedelta(minutes=constraints.pre_shift_buffer_minutes)
    after = pd.Timedelta(minutes=constraints.post_shift_buffer_minutes)
    keys = set(requirements[ROLE_KEY].itertuples(index=False, name=None))
    rates = requirements.groupby(["location_id", "role_id"])["hourly_cost"].first().to_dict()
    scheduled = Counter()
    assignments = defaultdict(list)
    verified = shifts.copy()
    for i, shift in enumerate(verified.itertuples(index=False)):
        start, end = shift.coverage_start, shift.coverage_end
        group = shift.location_id, shift.role_id
        active = (end - start).total_seconds() / 3600
        paid = (shift.shift_end - shift.shift_start).total_seconds() / 3600
        started_minute = start.hour * 60 + start.minute
        if not (
            end > start and (end - width).date() == start.date()
            and start == start.floor(width) and end == end.floor(width)
            and started_minute % constraints.start_increment_minutes == 0
            and shift.shift_start == start - before and shift.shift_end == end + after
            and constraints.minimum_hours <= paid <= constraints.maximum_hours
        ):
            raise RollingConflict(
                "shift_rule_conflict",
                f"The saved {shift.role_id} shift at {shift.location_id} on {start.date()} conflicts with the current shift rules.",
            )
        try:
            count = int(shift.headcount)
            rate = float(shift.hourly_cost)
            valid_accounting = (
                count > 0 and count == shift.headcount and rate >= 0
                and isclose(float(shift.active_hours), active, rel_tol=0, abs_tol=1e-9)
                and isclose(float(shift.paid_hours), paid, rel_tol=0, abs_tol=1e-9)
                and isclose(float(shift.estimated_labor_cost), paid * count * rate, rel_tol=1e-12, abs_tol=1e-9)
            )
        except (ValueError, TypeError, OverflowError):
            valid_accounting = False
        if not valid_accounting:
            raise RollingConflict(
                "paid_time_conflict",
                f"The saved shift at {shift.location_id} on {start.date()} does not reconcile to its paid time and wage.",
            )
        for stamp in pd.date_range(start, end, freq=width, inclusive="left"):
            key = shift.location_id, stamp, shift.role_id
            if key not in keys:
                raise RollingConflict(
                    "shift_calendar_conflict",
                    f"The saved {shift.role_id} shift at {shift.location_id} on {start.date()} falls outside the current calendar or role coverage grid.",
                )
            scheduled[key] += count
        if reprice:
            rate = rates[group]
            verified.iloc[i, verified.columns.get_loc("hourly_cost")] = rate
            verified.iloc[i, verified.columns.get_loc("estimated_labor_cost")] = paid * count * rate
        assignments[shift.location_id, start.normalize()].append((shift.role_id, start, end, count))

    coverage = requirements.copy()
    coverage["scheduled_headcount"] = [scheduled[key] for key in coverage[ROLE_KEY].itertuples(index=False, name=None)]
    cap = coverage.loc[coverage["scheduled_headcount"] > coverage["maximum_headcount"]]
    if not cap.empty:
        row = cap.iloc[0]
        raise RollingConflict(
            "staffing_cap_conflict",
            f"The saved {row.role_id} shifts at {row.location_id} exceed the current cap at {row.bucket_start.isoformat()}.",
        )
    coverage["shortage_headcount"] = (coverage["required_headcount"] - coverage["scheduled_headcount"]).clip(lower=0)
    fixed = fixed.copy()
    fixed["scheduled_headcount"] = [
        sum(count for role, start, end, count in assignments[row.location_id, row.bucket_start.normalize()]
            if role in row.eligible_roles and start <= row.bucket_start and end >= row.coverage_until)
        for row in fixed.itertuples(index=False)
    ]
    fixed["shortage_headcount"] = (fixed["minimum_headcount"] - fixed["scheduled_headcount"]).clip(lower=0)
    return verified, coverage, fixed


def _exact_wages(shifts):
    return sum(
        Fraction(str(row.hourly_cost)) * int(row.headcount)
        * Fraction(int((row.shift_end - row.shift_start).total_seconds()), 3600)
        for row in shifts.itertuples(index=False)
    )


def _shortage_objective(coverage, fixed):
    return sum(int(row.shortage_headcount) * Fraction(str(row.shortage_weight))
               for row in coverage.itertuples(index=False)) + int(fixed["shortage_headcount"].sum())


def _prefer_prior(optimized, prior, requirements, fixed, constraints, *, strict):
    try:
        choice, coverage, fixed_coverage = _coverage(prior, requirements, fixed, constraints, reprice=True)
    except RollingConflict:
        return optimized["shifts"], False
    if strict and (coverage.shortage_headcount.any() or fixed_coverage.shortage_headcount.any()):
        return optimized["shifts"], False
    if (_exact_wages(choice) == _exact_wages(optimized["shifts"])
            and _shortage_objective(coverage, fixed_coverage)
            == _shortage_objective(optimized["coverage"], optimized["fixed_coverage"])):
        return choice, True
    return optimized["shifts"], False


def _subset_keys(frame, keys):
    mask = [key in keys for key in frame[BUCKET_KEY].itertuples(index=False, name=None)]
    return frame.loc[mask]


def _metrics(forecast, shifts, shortages, dates, common_buckets=None):
    selected = _on_dates(shifts, "coverage_start", dates)
    observed = _on_dates(forecast, "bucket_start", dates)
    gaps = _on_dates(shortages, "bucket_start", dates)
    if common_buckets is not None:
        observed = _subset_keys(observed, common_buckets)
        gaps = _subset_keys(gaps, common_buckets)
    return dict(
        modeled_wages=float(_exact_wages(selected)),
        paid_hours=float((selected.paid_hours * selected.headcount).sum()),
        forecast_units=float(observed.prediction.sum()),
        shortage_worker_intervals=int(gaps.uncovered_worker_slots.sum()),
    )


def _shift_changes(prior, current, matched_dates, appended_dates):
    before = {tuple(row[column] for column in SHIFT_KEY): row for row in prior.to_dict(orient="records")}
    after = {tuple(row[column] for column in SHIFT_KEY): row for row in current.to_dict(orient="records")}
    changes = []
    for key in sorted(before.keys() | after.keys()):
        day = key[2].normalize()
        if day not in matched_dates and day not in appended_dates:
            continue
        old, new = before.get(key, {}), after.get(key, {})
        old_heads, new_heads = int(old.get("headcount", 0)), int(new.get("headcount", 0))
        old_cost, new_cost = float(old.get("estimated_labor_cost", 0)), float(new.get("estimated_labor_cost", 0))
        if old_heads == new_heads and old_cost == new_cost:
            continue
        changes.append({**dict(zip(SHIFT_KEY, key)), "operating_date": day.date().isoformat(),
                        "scope": "appended" if day in appended_dates else "matched",
                        "previous_headcount": old_heads, "updated_headcount": new_heads,
                        "previous_wages": old_cost, "updated_wages": new_cost})
    return changes


def _matched_wage_rows(prior, current, matched_dates):
    def amounts(shifts):
        matched = _on_dates(shifts, "coverage_start", matched_dates)
        return {
            (day, site, role): (_exact_wages(group), float((group.paid_hours * group.headcount).sum()))
            for (day, site, role), group in matched.groupby(
                [matched.coverage_start.dt.normalize(), "location_id", "role_id"]
            )
        }

    old, new = amounts(prior), amounts(current)
    rows = []
    for day, site, role in sorted(old.keys() | new.keys()):
        previous_wages, previous_hours = old.get((day, site, role), (0, 0))
        updated_wages, updated_hours = new.get((day, site, role), (0, 0))
        rows.append(dict(
            operating_date=day.date().isoformat(), location_id=site, role_id=role,
            previous_wages=float(previous_wages), updated_wages=float(updated_wages),
            wage_change=float(updated_wages - previous_wages),
            previous_paid_hours=previous_hours, updated_paid_hours=updated_hours,
        ))
    return rows


@dataclass(frozen=True)
class Snapshot:
    window: Window
    location: str | None
    config: dict
    forecast: pd.DataFrame
    shifts: pd.DataFrame
    shortages: pd.DataFrame

    @classmethod
    def from_result(cls, result):
        scope = result["scope"]
        window = _window(scope["start"], scope["days"])
        if _date(scope["end"]) != window.end or scope.get("role") is not None:
            raise RollingConflict("scope_conflict", "Select a saved role-capacity plan with its complete role scope.")
        config = solver_config(result.get("run", {}).get("configuration") or result["config"])
        return cls(
            window, scope.get("location"), config,
            _dataframe(result["forecast"], [*BUCKET_KEY, "prediction"], ["bucket_start"]),
            _dataframe(result["shifts"], [*SHIFT_KEY, *SHIFT_AMOUNTS], SHIFT_TIMES),
            _dataframe(result["shortages"], [*BUCKET_KEY, "uncovered_worker_slots"], ["bucket_start"]),
        )

    def sites(self, locations):
        default = [self.location] if self.location is not None else self.forecast.location_id.unique()
        sites = sorted(set(locations if locations is not None else default))
        if not sites or (self.location is not None and sites != [self.location]):
            raise RollingConflict("location_scope_conflict", "Use the same selected locations as the saved plan.")
        return sites

    def comparable_roles(self, new_config):
        roles = {role["role_id"] for role in self.config["roles"]}
        if (self.config["bucket_minutes"] != new_config["bucket_minutes"]
                or roles != {role["role_id"] for role in new_config["roles"]}
                or self.config.get("currency", "USD") != "USD" or new_config.get("currency", "USD") != "USD"):
            raise RollingConflict(
                "comparison_basis_conflict",
                "The plans must use the same bucket width, role catalog, and USD wage accounting.",
            )
        return sorted(roles)


def _compare(baseline, updated, sites, roles, prior_buckets, current_buckets):
    previous, revised = baseline.window, updated.window
    matched = set(revised.dates) & set(previous.dates)
    appended = set(revised.dates) - matched
    elapsed = {date for date in previous.dates if date < revised.start}
    dropped = set(previous.dates) - matched - elapsed
    old_matched = {key for key in prior_buckets if key[1].normalize() in matched}
    new_matched = {key for key in current_buckets if key[1].normalize() in matched}
    common_buckets = old_matched & new_matched
    previous_metrics = _metrics(baseline.forecast, baseline.shifts, baseline.shortages, matched, common_buckets)
    updated_metrics = _metrics(updated.forecast, updated.shifts, updated.shortages, matched, common_buckets)
    matched_delta = {key: updated_metrics[key] - previous_metrics[key] for key in previous_metrics}
    matched_delta["modeled_wages"] = float(
        _exact_wages(_on_dates(updated.shifts, "coverage_start", matched))
        - _exact_wages(_on_dates(baseline.shifts, "coverage_start", matched))
    )
    return dict(
        matched_dates=_date_strings(matched), appended_dates=_date_strings(appended),
        elapsed_dates=_date_strings(elapsed), dropped_dates=_date_strings(dropped),
        comparison=dict(
            locations=sites, roles=roles, currency="USD", bucket_minutes=updated.config["bucket_minutes"],
            wage_basis="Exact pro-rata paid endpoint minutes attributed to the shift's active operating date",
            shortage_basis="Each run's required coverage on common location and time buckets",
            matched=dict(
                previous=previous_metrics, updated=updated_metrics, delta=matched_delta,
                common_buckets=len(common_buckets), previous_only_buckets=len(old_matched - new_matched),
                updated_only_buckets=len(new_matched - old_matched),
            ),
            appended=_metrics(updated.forecast, updated.shifts, updated.shortages, appended),
            dropped=_metrics(baseline.forecast, baseline.shifts, baseline.shortages, dropped),
        ),
        matched_wage_rows=_matched_wage_rows(baseline.shifts, updated.shifts, matched),
        shift_changes=_shift_changes(baseline.shifts, updated.shifts, matched, appended),
    )


def compare_plans(baseline, updated, *, locations=None):
    """Compare any compatible historical ancestor with a later stored plan."""
    baseline = Snapshot.from_result(baseline)
    updated = Snapshot.from_result(updated)
    if updated.window.start < baseline.window.start or baseline.location != updated.location:
        raise RollingConflict("scope_conflict", "Compare chronologically ordered plans with the same location scope.")
    sites = baseline.sites(locations)
    roles = baseline.comparable_roles(updated.config)
    prior_buckets = _forecast_coordinates(baseline.forecast, baseline.config, sites, baseline.window.dates)
    current_buckets = _forecast_coordinates(updated.forecast, updated.config, sites, updated.window.dates)
    return _compare(baseline, updated, sites, roles, prior_buckets, current_buckets)


def replan(parent, forecast, config, *, start, days, protected_days, locations=None, prefer_existing=False,
           budget_cents=None, require_full_coverage=None, progress=None):
    """Return the revised plan and reconciliation against its immutable parent."""
    progress = progress or (lambda *_: None)
    revised = _window(start, days)
    baseline = Snapshot.from_result(parent)
    previous = baseline.window
    if revised.start < previous.start or revised.start > previous.end + pd.Timedelta(days=1):
        raise RollingConflict("scope_conflict", "Start a replan within the parent horizon or on the first day after it.")
    if type(protected_days) is not int or not 0 <= protected_days <= days:
        raise ValueError("Protected days must fit within the revised horizon.")
    protected = set(revised.dates[:protected_days])
    matched = set(revised.dates) & set(previous.dates)
    if not protected <= matched:
        raise RollingConflict("protected_scope_conflict", "Every protected day must already be covered by the parent plan.")
    editable = set(revised.dates) - protected
    config = solver_config(config)
    roles = baseline.comparable_roles(config)
    forecast = _dataframe(forecast, [*BUCKET_KEY, "prediction"], ["bucket_start"])
    sites = baseline.sites(locations)
    prior_buckets = _forecast_coordinates(baseline.forecast, baseline.config, sites, previous.dates)
    active_buckets = _forecast_coordinates(forecast, config, sites, revised.dates)
    protected_old = {key for key in prior_buckets if key[1].normalize() in protected}
    protected_new = {key for key in active_buckets if key[1].normalize() in protected}
    if protected_old != protected_new:
        location, timestamp = min(protected_old ^ protected_new)
        raise RollingConflict(
            "protected_calendar_conflict",
            f"Open intervals changed at {location} on protected date {timestamp.date()}. Review the commitment before revising its calendar.",
        )

    requirements, fixed, constraints = _compile(forecast, config)
    locked, locked_coverage, locked_windows = _coverage(
        _on_dates(baseline.shifts, "coverage_start", protected),
        _on_dates(requirements, "bucket_start", protected),
        _on_dates(fixed, "bucket_start", protected), constraints,
    )
    strict = require_full_coverage if require_full_coverage is not None else budget_cents is not None
    locked_shortage = int(staffing.shortage_ledger(locked_coverage, locked_windows).uncovered_worker_slots.sum())
    if strict and (locked_coverage.shortage_headcount.any() or locked_windows.shortage_headcount.any()):
        error = staffing.StaffingInfeasible(
            "protected_coverage",
            "Protected shifts leave shortages under the updated forecast. Full required coverage needs revised commitments.",
            budget_cents=budget_cents,
        )
        error.details["protected_shortage_worker_intervals"] = locked_shortage
        raise error
    locked_wage = staffing.paid_wage_cent_minutes(locked) if budget_cents is not None or strict else 0
    if not strict and type(budget_cents) is int and 0 <= budget_cents and locked_wage > budget_cents * 60:
        raise staffing.StaffingInfeasible(
            "protected_budget", "The paid obligations for protected shifts alone exceed the labor budget.",
            budget_cents=budget_cents, minimum_wage_cent_minutes=locked_wage,
        )

    progress(65, "Optimizing editable operating dates")
    editable_requirements = _on_dates(requirements, "bucket_start", editable)
    editable_fixed = _on_dates(fixed, "bucket_start", editable)
    options = {}
    if budget_cents is not None or require_full_coverage is not None:
        options.update(
            budget_cents=budget_cents, require_full_coverage=require_full_coverage,
            committed_wage_cent_minutes=locked_wage,
        )
    optimized = staffing.optimize(editable_requirements, constraints, editable_fixed, **options)
    selected, retained = optimized["shifts"], False
    if prefer_existing:
        prior_edit = _on_dates(baseline.shifts, "coverage_start", editable)
        if not prior_edit.empty:
            selected, retained = _prefer_prior(optimized, prior_edit, editable_requirements, editable_fixed, constraints,
                                               strict=strict)

    progress(85, "Reconciling locked shifts and matched-date wages")
    selected = _dataframe(selected, [*SHIFT_KEY, *SHIFT_AMOUNTS], SHIFT_TIMES)
    sections = [frame for frame in (locked, selected) if not frame.empty]
    shifts = pd.concat(sections, ignore_index=True) if sections else selected
    shifts, coverage, fixed_coverage = _coverage(shifts, requirements, fixed, constraints)
    if strict and (coverage.shortage_headcount.any() or fixed_coverage.shortage_headcount.any()):
        raise RuntimeError("The reviewed rolling shifts failed the enforced coverage constraints.")
    status = "optimal" if not editable_requirements.empty else "not_required"
    plan = staffing.plan_result(shifts, coverage, fixed_coverage, status)
    if status == "optimal":
        plan["status"] = "OPTIMAL_ROLLING_ROLE_LEVEL_CAPACITY_PLAN"
    elif not forecast.empty:
        plan["status"] = "FIXED_COMMITMENT_PLAN"
    else:
        plan["status"] = "CLOSED_SCOPE"
    if "budget" in optimized:
        plan["budget"] = optimized["budget"]
    if budget_cents is not None and staffing.paid_wage_cent_minutes(shifts) > budget_cents * 60:
        raise RuntimeError("The reviewed rolling shifts exceeded the enforced labor budget.")

    updated = Snapshot(revised, baseline.location, config, forecast, shifts, plan["shortages"])
    return plan, dict(
        **_compare(baseline, updated, sites, roles, prior_buckets, active_buckets),
        protected_dates=_date_strings(protected), editable_dates=_date_strings(editable),
        protected_shift_rows=len(locked), previous_editable_pattern_retained=retained,
        protected_shortage_worker_intervals=locked_shortage,
    )
