"""Assignment-based recount for basic and rolling anonymous role decisions."""
from collections import defaultdict
from fractions import Fraction
from math import isclose, isfinite, ulp
from zoneinfo import ZoneInfo

import pandas as pd

from backend.decision_verification import (
    MINUTE, SUBSECOND, DecisionMismatch, absolute_interval, check_coverage, count_shift, require,
    spans_minutes, verify_completed_role_status,
)
from backend.verification_receipts import approved_input_reference, bind_receipt, role_context, require_bound_receipt
from planning_calendar import is_closed_date, staffed_window
from planning_engine.workflow import compile_role_plan, solver_config
from staffing_optimizer import shortage_ledger, validate_fixed_coverage, validate_requirements


SHIFT_COORDINATES = ("location_id", "role_id", "coverage_start", "coverage_end", "shift_start", "shift_end")


def table(rows, columns=()):
    frame = rows.copy() if isinstance(rows, pd.DataFrame) else pd.DataFrame(rows)
    if frame.empty:
        frame = frame.reindex(columns=list(columns) or frame.columns)
    for name in ("bucket_start", "coverage_start", "coverage_end", "coverage_until", "shift_start", "shift_end"):
        if name in frame:
            frame[name] = pd.to_datetime(frame[name], format="ISO8601")
    if "eligible_roles" in frame:
        frame["eligible_roles"] = frame["eligible_roles"].map(tuple)
    return frame


def plain_exact(value):
    return int(value) if value.denominator == 1 else str(value)


def close(actual, expected):
    return isclose(float(actual), float(expected), rel_tol=0, abs_tol=max(1e-8, 4 * ulp(float(expected))))


def role_input_context(manifest, configuration, locations, parent=None):
    return role_context(manifest, locations, parent)


def forecast_grid(forecast, configuration, scope, locations):
    first, last = pd.Timestamp(scope["start"]), pd.Timestamp(scope["end"])
    require(first == first.normalize() and last == last.normalize() and first.tzinfo is None and last.tzinfo is None
            and type(scope["days"]) is int and 1 <= scope["days"] <= 366
            and last == first + pd.Timedelta(days=scope["days"] - 1), "The reviewed operating-date scope is inconsistent.")
    sites = [scope["location"]] if scope.get("location") is not None else sorted(locations)
    require(bool(sites) and set(sites) <= set(locations) and len(sites) == len(set(sites)),
            "The reviewed location scope is not in the approved observations.")
    width = pd.Timedelta(minutes=configuration["bucket_minutes"])
    expected = set()
    for site in sites:
        for day in pd.date_range(first, last, freq="D"):
            if is_closed_date(day, configuration, site):
                continue
            start, end = staffed_window(day, configuration, site)
            require(end > start and start.floor(width) == start and (end - start) % width == pd.Timedelta(0),
                    "The configured operating calendar is not an aligned same-day grid.")
            expected.update((site, value) for value in pd.date_range(start, end, freq=width, inclusive="left"))
    require(set(("location_id", "bucket_start", "prediction")) <= set(forecast.columns),
            "The saved forecast is missing its approved coordinates.")
    keys = set(forecast[["location_id", "bucket_start"]].itertuples(index=False, name=None))
    require(len(keys) == len(forecast) and keys == expected, "The forecast omitted, duplicated or changed an operating interval.")
    require(all(isfinite(value) and value >= 0 for value in forecast.prediction), "Forecast demand must be finite and nonnegative.")
    return sites


def verify_role_plan(plan, forecast, configuration, scope, locations, *, policy=None, parent=None, timezone=None):
    """Rebuild input grids and recount assignments without calling the optimizer.

    Historical protected role rows retain their exact booked rate and headcount;
    editable rows must use the current approved rate. Solver optimality remains
    a reported status, separately distinguished from this feasibility recount.
    """
    configuration = solver_config(configuration)
    sites = forecast_grid(forecast, configuration, scope, locations)
    zone = ZoneInfo(timezone) if timezone else None
    if zone:
        for stamp in forecast.bucket_start:
            absolute_interval(stamp.to_pydatetime(), (stamp + pd.Timedelta(minutes=configuration["bucket_minutes"])).to_pydatetime(), zone)
    verify_completed_role_status({"status": plan["status"], "summary": plan})
    policy = policy or {}
    require(policy.get("coverage_policy") in {None, "require_full_coverage", "allow_shortages"},
            "The analytical result has no supported authorized coverage policy.")
    if "locations" in policy:
        require(sorted(policy["locations"]) == sorted(sites), "The coverage policy changes the authorized location scope.")
    strict = policy.get("coverage_policy") == "require_full_coverage"
    authorized_shortages = policy.get("coverage_policy") == "allow_shortages"
    budget = policy.get("budget_cents")
    require(budget is None or type(budget) is int and budget >= 0, "The authorized wage cap is invalid.")
    protected_until = policy.get("protected_through")
    protected_count = policy.get("protected_days", 0)
    require(type(protected_count) is int and 0 <= protected_count <= scope["days"], "Protected dates are invalid.")
    if parent and (parent.get("run", {}).get("adaptive") or {}).get("coverage_policy") == "require_full_coverage":
        require(strict, "A revision cannot relax its approved parent's mandatory coverage.")
    if plan["status"] == "FIXED_COMMITMENT_PLAN":
        require(protected_count == scope["days"], "A fixed-commitment result leaves editable dates without a solve.")
    expected_protected = {}
    if protected_count:
        require(parent is not None and protected_until == (pd.Timestamp(scope["start"]) + pd.Timedelta(days=protected_count - 1)).date().isoformat(),
                "The protected prefix has no exact approved parent basis.")
        require_bound_receipt(parent.get("run", {}).get("decision_verification"), "role_capacity", parent)
        prior_forecast = table(parent["forecast"])
        prior_keys = {(row.location_id, row.bucket_start) for row in prior_forecast.itertuples(index=False)
                      if scope["start"] <= row.bucket_start.date().isoformat() <= protected_until}
        current_keys = {(row.location_id, row.bucket_start) for row in forecast.itertuples(index=False)
                        if scope["start"] <= row.bucket_start.date().isoformat() <= protected_until}
        require(prior_keys == current_keys, "The approved operating grid changed on protected dates.")
        for row in table(parent["shifts"]).itertuples(index=False):
            if scope["start"] <= row.coverage_start.date().isoformat() <= protected_until:
                key = tuple(getattr(row, name) for name in SHIFT_COORDINATES)
                require(key not in expected_protected, "The parent repeats a protected assignment.")
                expected_protected[key] = (int(row.headcount), Fraction(str(row.hourly_cost)) * 100)
    else:
        require(protected_until is None, "A protected-through date disagrees with the empty protected prefix.")
    if forecast.empty:
        require(not expected_protected and plan["status"] == "CLOSED_SCOPE"
                and all(plan[key].empty for key in ("shifts", "coverage", "fixed_coverage", "shortages"))
                and all(plan[key] == 0 for key in ("paid_hours", "active_hours", "estimated_labor_cost", "weighted_shortage",
                         "ordinary_shortage_slots", "fixed_shortage_slots", "uncovered_worker_slots")),
                "A closed scope contains or omits protected assignments, coverage or financial amounts.")
        proof = plan.get("budget")
        require(budget is None or proof is not None, "The closed result is missing its authorized wage proof.")
        if proof is not None:
            require((budget is not None or strict) and isinstance(proof, dict) and proof.get("limit_cents") == budget
                    and all(proof.get(name) == 0 for name in ("labor_cost_cent_minutes", "committed_wage_cent_minutes", "total_wage_cent_minutes"))
                    and proof.get("require_full_coverage") == strict,
                    "The closed result claims an inconsistent or unauthorized wage proof.")
        return {"verified_assignments": 0, "verified_protected": 0, "verified_wage_cent_minutes": 0,
                "committed_wage_cent_minutes": 0, "total_wage_cent_minutes": 0, "hard_budget_cents": budget,
                "ordinary_shortage": 0, "fixed_shortage": 0, "eligible_for_approval": True}
    requirements, fixed, constraints = compile_role_plan(forecast, configuration)
    ordinary, floors = validate_requirements(requirements, constraints), validate_fixed_coverage(fixed, constraints)
    grid = {(row.location_id, row.role_id, row.bucket_start): Fraction(str(row.hourly_cost)) * 100
            for row in ordinary.itertuples(index=False)}
    counters, by_site = defaultdict(int), defaultdict(list)
    wages = Fraction(0)
    committed = Fraction(0)
    paid = active = 0
    chosen, retained = set(), set()
    for row in plan["shifts"].itertuples(index=False):
        key = tuple(getattr(row, name) for name in SHIFT_COORDINATES)
        require(key not in chosen, "An anonymous assignment is duplicated.")
        chosen.add(key)
        minutes, active_minutes = spans_minutes(row.shift_start, row.shift_end), spans_minutes(row.coverage_start, row.coverage_end)
        if zone:
            absolute_interval(row.shift_start.to_pydatetime(), row.shift_end.to_pydatetime(), zone)
        require(not isinstance(row.headcount, bool) and row.headcount == int(row.headcount) > 0,
                "Anonymous headcount must be a positive whole number.")
        count = int(row.headcount)
        rate = Fraction(str(row.hourly_cost)) * 100
        approved_rate = grid.get((row.location_id, row.role_id, row.coverage_start))
        require(approved_rate is not None and rate >= 0, "An assignment is outside the approved location, role or operating grid.")
        protected = protected_until is not None and row.coverage_start.date().isoformat() <= protected_until
        if protected:
            require(expected_protected.get(key) == (count, rate), "A protected assignment, booked wage or headcount changed.")
            retained.add(key)
        else:
            require(rate == approved_rate, "An editable assignment used a different approved wage rate.")
        require(constraints.minimum_hours * 60 <= minutes <= constraints.maximum_hours * 60
                and active_minutes > 0 and active_minutes % constraints.bucket_minutes == 0
                and row.coverage_start == row.coverage_start.floor(pd.Timedelta(minutes=constraints.bucket_minutes))
                and row.coverage_start.date() == (row.coverage_end - SUBSECOND).date()
                and (row.coverage_start.hour * 60 + row.coverage_start.minute) % constraints.start_increment_minutes == 0
                and row.coverage_start - row.shift_start == MINUTE * constraints.pre_shift_buffer_minutes
                and row.shift_end - row.coverage_end == MINUTE * constraints.post_shift_buffer_minutes,
                "An anonymous assignment violates the approved paid-time or active-time policy.")
        value = rate * minutes * count
        require(close(row.estimated_labor_cost, value / 6000) and close(row.paid_hours, Fraction(minutes, 60))
                and close(row.active_hours, Fraction(active_minutes, 60)), "An assignment's wages or paid-time display does not reconcile.")
        count_shift(counters, grid, row, MINUTE * constraints.bucket_minutes)
        by_site[row.location_id].append(row)
        wages += value
        committed += value if protected else 0
        paid += minutes * count
        active += active_minutes * count
    require(retained == set(expected_protected), "A protected anonymous assignment was omitted.")
    require(close(plan["estimated_labor_cost"], wages / 6000) and close(plan["paid_hours"], Fraction(paid, 60))
            and close(plan["active_hours"], Fraction(active, 60)), "Aggregate anonymous wages or hours do not reconcile to assignments.")
    ordinary_missing, fixed_missing = check_coverage(plan, ordinary, floors, counters, by_site, strict)
    if budget is not None or strict:
        proof = plan.get("budget")
        require(isinstance(proof, dict) and proof.get("limit_cents") == budget
                and proof.get("labor_cost_cent_minutes") == wages - committed
                and proof.get("committed_wage_cent_minutes") == committed
                and proof.get("total_wage_cent_minutes") == wages and proof.get("require_full_coverage") == strict,
                "The anonymous wage proof changes the cap, committed wages or exact totals.")
        require(budget is None or wages <= budget * 60, "The assignments exceed the authorized hard wage cap.")
        if strict:
            require(proof.get("minimum_budget_cents") == -(-wages // 60), "The claimed wage floor does not reconcile.")
    else:
        require(plan.get("budget") is None, "The result claims a hard wage proof that was not authorized.")
    missing = bool(ordinary_missing or fixed_missing)
    return {"verified_assignments": len(chosen), "verified_protected": len(retained), "paid_minutes": paid,
            "verified_wage_cent_minutes": plain_exact(wages), "committed_wage_cent_minutes": plain_exact(committed),
            "total_wage_cent_minutes": plain_exact(wages), "hard_budget_cents": budget,
            "remaining_wage_cent_minutes": plain_exact(Fraction(budget * 60) - wages) if budget is not None else None,
            "ordinary_shortage": ordinary_missing, "fixed_shortage": fixed_missing,
            "eligible_for_approval": not missing or authorized_shortages,
            "shortages_authorized": authorized_shortages, "locations": sites}


def saved_role_plan(result, configuration):
    forecast = table(result["forecast"], ("location_id", "bucket_start", "prediction"))
    plan = {**result["summary"], "status": result["status"], "budget": result.get("budget")}
    if forecast.empty:
        for key in ("coverage", "fixed_coverage", "shifts", "shortages"):
            plan[key] = table(result[key])
        return forecast, plan
    requirements, fixed, constraints = compile_role_plan(forecast, configuration)
    for key, expected in (("coverage", validate_requirements(requirements, constraints)),
                          ("fixed_coverage", validate_fixed_coverage(fixed, constraints))):
        plan[key] = table(result[key], [*expected.columns, "scheduled_headcount", "shortage_headcount"])
    plan["shifts"] = table(result["shifts"])
    ledger = shortage_ledger(plan["coverage"], plan["fixed_coverage"])
    plan["shortages"] = table(result["shortages"], ledger.columns).reindex(columns=ledger.columns)
    plan["continuity_shortage"] = int(plan["fixed_coverage"].loc[
        plan["fixed_coverage"].constraint_type.eq("continuity"), "shortage_headcount"].sum())
    return forecast, plan


def verify_saved_role(result, manifest, configuration, locations, *, input_reference=None, parent=None, require_receipt=True):
    require(result.get("run") == manifest and result.get("run_id") == manifest.get("id")
            and result.get("scope") == manifest.get("scope"), "The saved role result and manifest identity disagree.")
    require(manifest.get("configuration") == solver_config(configuration), "The saved role configuration is not currently approved.")
    if input_reference is not None:
        require(manifest.get("planning_input") == input_reference, "The verification input revision is stale.")
    for key, value in result["summary"].items():
        require(result.get(key) == value, "The saved role summary disagrees with its displayed values.")
    require(result.get("budget") == manifest.get("budget"), "The saved role result and manifest wage proofs disagree.")
    context = role_input_context(manifest, configuration, locations, parent)
    if require_receipt:
        require_bound_receipt(manifest.get("decision_verification"), "role_capacity", result, context)
    forecast, plan = saved_role_plan(result, configuration)
    metrics = verify_role_plan(plan, forecast, configuration, manifest["scope"], locations,
                               policy=manifest.get("adaptive"), parent=parent,
                               timezone=(input_reference or {}).get("timezone"))
    require(manifest["scope"].get("role") is None and metrics["eligible_for_approval"],
            "Unapproved shortages or an incomplete role projection cannot be approved. Review an explicit coverage-policy proposal.")
    return bind_receipt("role_capacity", result, context, metrics, eligible=True)


def verify_role_source(manifest, approved):
    """Match identities and dates to authoritative input, independently of receipts."""
    if "input_locations" in manifest:
        require(manifest["input_locations"] == sorted(window["location_id"] for window in approved["observation_windows"]),
                "The declared analytical input locations changed the approved observation domain.")
    require(manifest.get("planning_input") == approved_input_reference(approved)
            and manifest.get("dataset_id") == approved["dataset_id"]
            and manifest.get("dataset_revision") == approved["dataset_revision"]
            and manifest.get("dataset_fingerprint") == approved["dataset_fingerprint"]
            and manifest.get("configuration") == solver_config(approved["config"]),
            "The saved analytical source does not match its approved data/configuration revision.")
    origin = pd.Timestamp(max(row["end_date"] for row in approved["observation_windows"])) + pd.Timedelta(days=1)
    scope = manifest["scope"]
    first = pd.Timestamp(scope["start"])
    require(first >= origin and (first - origin).days + scope["days"] <= approved["settings"]["forecast_days"],
            "The saved analytical scope is outside its approved observation cutoff or forecast horizon.")
