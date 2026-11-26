"""Check decision feasibility and reconcile reporting independently of selected solver variables."""

from collections import defaultdict
from datetime import datetime, time, timedelta, timezone
from decimal import Decimal
from math import isclose
from zoneinfo import ZoneInfo

import pandas as pd
from numpy import bool_

from staffing_optimizer import shortage_ledger, validate_fixed_coverage, validate_requirements


MINUTE = timedelta(minutes=1)
SUBSECOND = timedelta(microseconds=1)
COVERAGE_KEYS = ("location_id", "role_id", "bucket_start")
FIXED_KEYS = ("location_id", "bucket_start", "coverage_until", "window_id", "eligible_roles", "constraint_type")


class DecisionMismatch(RuntimeError):
    """A computed proposal failed independent verification before publication."""


def require(condition, description):
    if not condition:
        raise DecisionMismatch(description)


def spans_minutes(start, end):
    difference = end - start
    require(difference % MINUTE == timedelta(0), "Paid or active boundaries have fractional elapsed minutes.")
    return difference // MINUTE


def covers(windows, site, start, end):
    cursor = start
    for window in sorted(windows, key=lambda item: item.start):
        if window.location_id == site and window.start <= cursor < window.end:
            cursor = window.end
    return cursor >= end


def assignment_key(row):
    return (row.worker_id, row.location_id, row.role_id, row.coverage_start, row.coverage_end,
            row.shift_start, row.shift_end)


def approved_key(row):
    return (row.worker_id, row.location_id, row.role_id, row.coverage_start, row.coverage_end,
            row.paid_start, row.paid_end)


def count_shift(counters, grid, row, width):
    cursor = row.coverage_start
    while cursor < row.coverage_end:
        cell = row.location_id, row.role_id, cursor
        require(cell in grid and cursor + width <= row.coverage_end,
                "Assignment extends beyond the approved active grid.")
        counters[cell] += row.headcount
        cursor += width


def compare_counts(expected, reported, keys, minimum, computed):
    found = {tuple(getattr(row, key) for key in keys): row for row in reported.itertuples(index=False)}
    require(len(expected) == len(found) == len(reported), "Coverage output changed the approved grid.")
    missing = 0
    for row in expected.itertuples(index=False):
        key = tuple(getattr(row, name) for name in keys)
        count, need = computed(row), getattr(row, minimum)
        shortage = max(need - count, 0)
        check = found.get(key)
        require(check is not None and getattr(check, minimum) == need and check.scheduled_headcount == count
                and check.shortage_headcount == shortage, "Reported coverage differs from independent assignment counts.")
        if hasattr(row, "maximum_headcount"):
            require(count <= row.maximum_headcount and check.maximum_headcount == row.maximum_headcount
                    and check.hourly_cost == row.hourly_cost and check.shortage_weight == row.shortage_weight,
                    "An assignment exceeded an approved role cap or the report changed the approved role policy.")
        missing += shortage
    return missing


def check_coverage(result, ordinary, floors, counters, by_site, strict):
    def continuous_staff(row):
        return sum(shift.headcount for shift in by_site[row.location_id]
                   if shift.role_id in row.eligible_roles and shift.coverage_start <= row.bucket_start
                   and shift.coverage_end >= row.coverage_until)

    ordinary_missing = compare_counts(ordinary, result["coverage"], COVERAGE_KEYS, "required_headcount",
                                      lambda row: counters[row.location_id, row.role_id, row.bucket_start])
    fixed_missing = compare_counts(floors, result["fixed_coverage"], FIXED_KEYS, "minimum_headcount", continuous_staff)
    if strict:
        require(not (ordinary_missing or fixed_missing), "A confirmed mandatory coverage requirement is unmet.")
    # Apply overlapping-window aggregation only to counts independently verified above.
    shortage = shortage_ledger(result["coverage"], result["fixed_coverage"])
    continuity_missing = int(result["fixed_coverage"].loc[
        result["fixed_coverage"].constraint_type.eq("continuity"), "shortage_headcount"].sum())
    expected_weighted = sum(result["coverage"].shortage_headcount * result["coverage"].shortage_weight) + fixed_missing
    expected_status = "soft_shortage" if shortage["uncovered_worker_slots"].any() or continuity_missing else "covered"
    reported_shortage = result["shortages"]
    # Canonical saved JSON sorts object keys. Column presentation order must
    # not invalidate an otherwise exact independent recount after recovery.
    # Preserve every column/value/type check, including extra/duplicate fields.
    same_shortages = (len(reported_shortage.columns) == len(shortage.columns)
                      and set(reported_shortage.columns) == set(shortage.columns)
                      and reported_shortage.loc[:, shortage.columns].equals(shortage))
    require(result["continuity_shortage"] == continuity_missing and result["coverage_status"] == expected_status
            and isclose(result["weighted_shortage"], expected_weighted, abs_tol=1e-9)
            and all(result[column] == int(shortage[column].sum())
                    for column in ("ordinary_shortage_slots", "fixed_shortage_slots", "uncovered_worker_slots"))
            and same_shortages, "Summary or interval shortages do not reconcile.")
    return ordinary_missing, fixed_missing


def verify_wage_result(plan, scope, policy, requirements, fixed, constraints):
    """Recount an unparented hard-cap role proposal from its approved staffing grid."""
    ordinary = validate_requirements(requirements, constraints)
    floors = validate_fixed_coverage(fixed, constraints)
    grid = {(row.location_id, row.role_id, row.bucket_start): row.hourly_cost
            for row in ordinary.itertuples(index=False)}
    for table in (ordinary, floors):
        require(table.location_id.isin(policy["locations"]).all()
                and all(scope["start"] <= str(value.date()) <= scope["end"] for value in table.bucket_start),
                "The compiled grid disagrees with the confirmed site or date scope.")
    if scope.get("location") is not None:
        require(policy["locations"] == [scope["location"]], "The compiled location is outside the confirmed scope.")

    counters, by_site = defaultdict(int), defaultdict(list)
    wages = paid = active = 0
    for row in plan["shifts"].itertuples(index=False):
        minutes = spans_minutes(row.shift_start, row.shift_end)
        active_minutes = spans_minutes(row.coverage_start, row.coverage_end)
        cents = Decimal(str(row.hourly_cost)) * 100
        rate = grid.get((row.location_id, row.role_id, row.coverage_start))
        require(rate is not None and cents == Decimal(str(rate)) * 100 and cents == int(cents) >= 0,
                "Paid rate or active assignment is outside the reviewed role/site grid.")
        require(constraints.minimum_hours * 60 <= minutes <= constraints.maximum_hours * 60
                and active_minutes > 0 and active_minutes % constraints.bucket_minutes == 0
                and row.coverage_start.date() == (row.coverage_end - SUBSECOND).date()
                and (row.coverage_start.hour * 60 + row.coverage_start.minute) % constraints.start_increment_minutes == 0
                and row.coverage_start - row.shift_start == MINUTE * constraints.pre_shift_buffer_minutes
                and row.shift_end - row.coverage_end == MINUTE * constraints.post_shift_buffer_minutes
                and row.headcount == int(row.headcount) > 0,
                "Paid duration, capacity, grid or buffers disagree with the reviewed shift policy.")
        wage = int(cents) * minutes * int(row.headcount)
        require(isclose(row.estimated_labor_cost, wage / 6000, rel_tol=0, abs_tol=1e-8)
                and isclose(row.paid_hours, minutes / 60, abs_tol=1e-9)
                and isclose(row.active_hours, active_minutes / 60, abs_tol=1e-9),
                "A paid result row does not reconcile.")
        count_shift(counters, grid, row, MINUTE * constraints.bucket_minutes)
        by_site[row.location_id].append(row)
        wages += wage
        paid += minutes * row.headcount
        active += active_minutes * row.headcount

    budget = policy["budget_cents"]
    strict = policy["coverage_policy"] == "require_full_coverage"
    proof = plan["budget"]
    require(proof["limit_cents"] == budget and proof["labor_cost_cent_minutes"] == wages
            and proof["committed_wage_cent_minutes"] == 0 and proof["total_wage_cent_minutes"] == wages
            and proof["require_full_coverage"] == strict and wages <= budget * 60,
            "Paid shifts or claimed commitments disagree with the reviewed cap.")
    require(isclose(plan["paid_hours"], paid / 60, abs_tol=1e-9)
            and isclose(plan["active_hours"], active / 60, abs_tol=1e-9)
            and isclose(plan["estimated_labor_cost"], wages / 6000, abs_tol=1e-9),
            "The aggregate paid shifts do not reconcile.")
    ordinary_missing, fixed_missing = check_coverage(plan, ordinary, floors, counters, by_site, strict)
    if strict:
        require(proof["minimum_budget_cents"] == (wages + 59) // 60,
                "The reported wage floor disagrees with the verified full-coverage result.")
    return {"version": 2, "scope": scope, "coverage_policy": policy["coverage_policy"],
            "verified_wage_cent_minutes": wages, "committed_wage_cent_minutes": 0,
            "total_wage_cent_minutes": wages, "hard_budget_cents": budget,
            "remaining_wage_cent_minutes": budget * 60 - wages, "ordinary_shortage": ordinary_missing,
            "fixed_shortage": fixed_missing}


def verify_completed_role_status(result):
    """Only completed solver outcomes or explicit no-calculation plans may be approved."""
    status = result.get("status")
    solver = result.get("summary", {}).get("solver_status")
    optimal = {"OPTIMAL_ROLE_LEVEL_CAPACITY_PLAN", "OPTIMAL_ROLLING_ROLE_LEVEL_CAPACITY_PLAN"}
    require((solver == "optimal" and status in optimal)
            or (solver == "not_required" and status in {"CLOSED_SCOPE", "FIXED_COMMITMENT_PLAN"}),
            "The saved role plan has no completed, approvable solver outcome.")


def verify_saved_wage_result(result, manifest, configuration):
    """Recount an immutable, unparented hard-cap role artifact at approval time.

    Parented revisions have historical protected rates and distinct accounting;
    callers must not apply this unparented verifier to them.
    """
    from planning_engine.workflow import compile_role_plan, solver_config

    require(not manifest.get("parent_run_id"), "Use a parent-aware verifier for a role revision.")
    policy = manifest.get("adaptive") or {}
    budget = policy.get("budget_cents")
    require(type(budget) is int and budget >= 0, "The reviewed role wage cap is missing.")
    require(manifest.get("configuration") == solver_config(configuration),
            "The saved role configuration differs from the reviewed planning input.")
    require(result.get("run") == manifest and result.get("scope") == manifest["scope"],
            "The saved result and manifest do not have the same scope and evidence.")
    for key, value in result["summary"].items():
        require(result.get(key) == value, "The saved role summary and displayed values disagree.")
    require(result.get("budget") == manifest.get("budget"), "The saved role wage proofs disagree.")

    def table(rows, columns):
        frame = pd.DataFrame(rows) if rows else pd.DataFrame(columns=columns)
        for column in ("bucket_start", "coverage_start", "coverage_end", "coverage_until", "shift_start", "shift_end"):
            if column in frame:
                frame[column] = pd.to_datetime(frame[column], format="ISO8601")
        if "eligible_roles" in frame:
            frame["eligible_roles"] = frame["eligible_roles"].map(tuple)
        return frame

    forecast = table(result["forecast"], ())
    requirements, fixed, constraints = compile_role_plan(forecast, configuration)
    reported = {**result["summary"], "budget": result["budget"]}
    for key, expected in (("coverage", validate_requirements(requirements, constraints)),
                          ("fixed_coverage", validate_fixed_coverage(fixed, constraints))):
        reported[key] = table(result[key], [*expected.columns, "scheduled_headcount", "shortage_headcount"])
    reported["shifts"] = table(result["shifts"], ())
    shortage = shortage_ledger(reported["coverage"], reported["fixed_coverage"])
    saved_shortages = table(result["shortages"], shortage.columns)
    require(set(saved_shortages.columns) == set(shortage.columns), "The saved shortage table has a different schema.")
    # Canonical JSON sorts object keys. DataFrame.equals also compares column
    # order, which is a transport detail rather than a numerical discrepancy.
    reported["shortages"] = saved_shortages.reindex(columns=shortage.columns)
    reported["continuity_shortage"] = int(reported["fixed_coverage"].loc[
        reported["fixed_coverage"].constraint_type.eq("continuity"), "shortage_headcount"].sum())
    return verify_wage_result(reported, manifest["scope"], policy, requirements, fixed, constraints)


def calendar_days(start, end):
    while start < end:
        following = datetime.combine(start.date() + timedelta(days=1), time())
        stop = min(end, following)
        yield start.date(), spans_minutes(start, stop)
        start = stop


def workweek(day, weekday):
    return day - timedelta(days=(day.weekday() - weekday) % 7)


def absolute_boundary(stamp, zone):
    clock = stamp.replace(tzinfo=None)
    alternatives = {clock.replace(tzinfo=zone, fold=fold).astimezone(timezone.utc) for fold in (0, 1)}
    matched = {item for item in alternatives if item.astimezone(zone).replace(tzinfo=None) == clock}
    require(len(matched) == 1, "A ledger boundary is an ambiguous or nonexistent local time.")
    return next(iter(matched))


def absolute_interval(start, end, zone):
    first, last = absolute_boundary(start, zone), absolute_boundary(end - SUBSECOND, zone) + SUBSECOND
    require(last - first == end - start, "A paid ledger interval crosses a time-zone offset change.")
    return first, last


def check_rest(selected, rule, zone):
    # Outside intervals are evidence about the current roster, not decisions to reschedule.
    actual = sorted(absolute_interval(start, end, zone) for start, end in selected)
    rest = MINUTE * rule.minimum_minutes
    require(all(left[1] + rest <= right[0] for left, right in zip(actual, actual[1:])),
            "Employee timeline does not meet the approved rest rule.")
    for other in rule.outside_plan_paid_intervals:
        beginning, ending = absolute_interval(other.start, other.end, zone)
        require(all(last + rest <= beginning or ending + rest <= first for first, last in actual),
                "A selected shift violates rest against approved outside-plan intervals.")


def check_time_ledgers(result, ordinary, constraints, roster, day_minutes, week_minutes):
    weekday = roster.workweek_start_weekday
    scope_start = ordinary.bucket_start.min() - MINUTE * constraints.pre_shift_buffer_minutes
    scope_end = ordinary.bucket_start.max() + MINUTE * (constraints.bucket_minutes + constraints.post_shift_buffer_minutes)
    weeks = {workweek(day, weekday) for day, _ in calendar_days(scope_start, scope_end)}
    for protected in roster.protected_shifts:
        weeks.update(workweek(day, weekday) for day, _ in calendar_days(protected.paid_start, protected.paid_end))

    expected = {}
    for worker in roster.workers:
        approved = {item.week_start: item.outside_plan_paid_minutes for item in worker.outside_plan_paid_minutes}
        for week in weeks:
            maximum = worker.maximum_weekly_paid_minutes
            used = week_minutes[worker.worker_id, week]
            require(week in approved and used + approved[week] <= maximum, "Weekly paid time exceeds the approved ledger.")
            key = worker.worker_id, week.isoformat()
            expected[key] = {"worker_id": key[0], "week_start": key[1], "outside_plan": approved[week],
                             "scheduled": used, "total": used + approved[week], "maximum": maximum}
    rows = result["weekly_paid_minutes"]
    actual = {(row["worker_id"], row["week_start"]): row for row in rows}
    require(len(rows) == len(actual) and actual == expected, "Reported weekly paid time differs from approved records.")

    employees = {worker.worker_id: worker for worker in roster.workers if worker.maximum_daily_paid_minutes is not None}
    outside_days = {worker.worker_id: {item.day.isoformat(): item.outside_plan_paid_minutes
                                      for item in worker.outside_plan_daily_paid_minutes} for worker in employees.values()}
    seen = set()
    for row in result.get("daily_paid_minutes", ()):
        worker, day = row["worker_id"], row["day"]
        maximum = employees[worker].maximum_daily_paid_minutes if worker in employees else None
        key = worker, day
        require(key not in seen and day in outside_days.get(worker, {}),
                "Reported daily paid time lacks a unique approved ledger row.")
        prior = outside_days[worker][day]
        used = day_minutes[worker, datetime.fromisoformat(day).date()]
        require(row["outside_plan"] == prior and row["scheduled"] == used
                and row["total"] == prior + used <= maximum == row["maximum"],
                "Reported daily paid time differs from approved records.")
        seen.add(key)
    require(all((worker, day.isoformat()) in seen for (worker, day), minutes in day_minutes.items()
                if minutes and worker in employees), "A selected shift is missing from the daily paid-time report.")


def changed_shift_minutes(reference, chosen):
    """Count each employee's paid minutes that occur in only one of the two schedules."""
    def paid_ranges(keys):
        groups = defaultdict(list)
        for worker, _, _, _, _, start, end in keys:
            groups[worker].append((start, end))
        for worker, intervals in groups.items():
            merged = []
            for start, end in sorted(intervals):
                if merged and start <= merged[-1][1]:
                    merged[-1] = (merged[-1][0], max(end, merged[-1][1]))
                else:
                    merged.append((start, end))
            groups[worker] = merged
        return groups

    old, new = paid_ranges(reference), paid_ranges(chosen)
    total = sum(spans_minutes(start, end) for schedule in (old, new)
                for intervals in schedule.values() for start, end in intervals)
    common = 0
    for worker in old.keys() & new.keys():
        earlier, later = iter(old[worker]), iter(new[worker])
        a, b = next(earlier, None), next(later, None)
        while a is not None and b is not None:
            start, end = max(a[0], b[0]), min(a[1], b[1])
            if end > start:
                common += spans_minutes(start, end)
            if a[1] < b[1]:
                a = next(earlier, None)
            else:
                b = next(later, None)
    return total - 2 * common


def verify_named_result(result, requirements, fixed, constraints, roster, budget, obligations, *, repair_reference=None,
                        maximum_wage_cent_minutes=None, maximum_assignment_edits=None,
                        maximum_affected_employees=None, minimum_retained_assignments=None):
    """Check named decisions against approved inputs and reconcile displayed costs and counts."""
    require(result.get("solver_status") == "optimal" and result.get("status") in {
        "OPTIMAL_EXPERIMENTAL_NAMED_SCHEDULE", "OPTIMAL_NAMED_SCHEDULE"},
        "The named result is incomplete, timed out or has no reported optimal solver status.")
    require(result.get("coverage_policy") == roster.coverage_policy, "The result changed its authorized shortage policy.")
    approved = {(*approved_key(row), row.hourly_wage_cents) for row in roster.protected_shifts}
    retained, chosen = set(), set()
    employees = {worker.worker_id: worker for worker in roster.workers}
    ordinary = validate_requirements(requirements, constraints)
    floors = validate_fixed_coverage(fixed, constraints)
    grid = {(row.location_id, row.role_id, row.bucket_start) for row in ordinary.itertuples(index=False)}
    counters, by_site = defaultdict(int), defaultdict(list)
    week_minutes, day_minutes = defaultdict(int), defaultdict(int)
    worker_assignments = defaultdict(list)
    total_minutes = total_active_minutes = wages = committed = 0
    zone = ZoneInfo(roster.timezone)
    for row in result["shifts"].itertuples(index=False):
        require(isinstance(row.protected, (bool, bool_)), "The protected-assignment marker is not an explicit Boolean.")
        worker = employees.get(row.worker_id)
        require(worker is not None, "Assignment has no approved employee.")
        require(any(item.role_id == row.role_id and item.location_id == row.location_id for item in worker.eligibility)
                and roster.required_skills_by_role.get(row.role_id, set()) <= worker.skills,
                "Assignment lacks a required role, location or skill.")
        require(row.shift_start <= row.coverage_start < row.coverage_end <= row.shift_end,
                "Active time must be inside the paid shift.")
        require(covers(worker.availability, row.location_id, row.shift_start, row.shift_end),
                "Assignment is outside approved availability.")
        duration = spans_minutes(row.shift_start, row.shift_end)
        active = spans_minutes(row.coverage_start, row.coverage_end)
        require(constraints.minimum_hours * 60 <= duration <= constraints.maximum_hours * 60
                and worker.minimum_paid_shift_minutes <= duration <= worker.maximum_paid_shift_minutes
                and duration == row.paid_minutes and row.headcount == 1
                and isclose(row.paid_hours, duration / 60, abs_tol=1e-9)
                and isclose(row.active_hours, active / 60, abs_tol=1e-9),
                "Paid duration differs from policy or the reported count.")
        absolute_interval(row.shift_start, row.shift_end, zone)
        first_minute = row.coverage_start.hour * 60 + row.coverage_start.minute
        require(first_minute % constraints.start_increment_minutes == 0, "An active start violates the approved increment.")
        before = spans_minutes(row.shift_start, row.coverage_start)
        after = spans_minutes(row.coverage_end, row.shift_end)
        assignment = assignment_key(row)
        require(assignment not in chosen, "Assignment identity is duplicated.")
        chosen.add(assignment)
        key = (*assignment, row.hourly_wage_cents)
        if row.protected:
            require(key in approved and key not in retained, "Protected assignment identity or wage changed.")
            require(before >= constraints.pre_shift_buffer_minutes and after >= constraints.post_shift_buffer_minutes,
                    "A protected assignment no longer meets an approved minimum paid buffer.")
            retained.add(key)
            committed += row.hourly_wage_cents * duration
        else:
            require(before == constraints.pre_shift_buffer_minutes and after == constraints.post_shift_buffer_minutes
                    and row.coverage_start.date() == (row.coverage_end - SUBSECOND).date(),
                    "A new assignment has invalid paid buffers or crosses operating dates.")
            require(row.hourly_wage_cents == worker.hourly_wage_cents, "The assignment used a different approved wage.")
        value = row.hourly_wage_cents * duration
        require(value == row.labor_cost_sixtieth_cents
                and isclose(row.estimated_labor_cost, value / 6000, rel_tol=0, abs_tol=1e-9)
                and Decimal(str(row.hourly_cost)) * 100 == row.hourly_wage_cents,
                "Assignment wages differ from minutes times hourly wage.")
        wages += value
        total_minutes += duration
        total_active_minutes += active
        worker_assignments[row.worker_id].append((row.shift_start, row.shift_end))
        by_site[row.location_id].append(row)
        count_shift(counters, grid, row, MINUTE * constraints.bucket_minutes)
        for day, minutes in calendar_days(row.shift_start, row.shift_end):
            week_minutes[row.worker_id, workweek(day, roster.workweek_start_weekday)] += minutes
            day_minutes[row.worker_id, day] += minutes

    require(retained == approved, "A protected assignment was omitted.")
    for worker, intervals in worker_assignments.items():
        timeline = sorted(intervals)
        require(all(left[1] <= right[0] for left, right in zip(timeline, timeline[1:])),
                "Employee paid intervals overlap.")
        if rest := roster.minimum_rest_by_worker.get(worker):
            check_rest(timeline, rest, zone)
    check_time_ledgers(result, ordinary, constraints, roster, day_minutes, week_minutes)
    ordinary_missing, fixed_missing = check_coverage(result, ordinary, floors, counters, by_site,
                                                     roster.coverage_policy == "required")

    require(all(type(row["cancellation_pay_cents"]) is int and row["cancellation_pay_cents"] >= 0 for row in obligations),
            "Cancellation pay must be authorized nonnegative whole cents.")
    identified_obligations = [(row["release_id"], row["assignment_id"]) for row in obligations
                              if "release_id" in row and "assignment_id" in row]
    require(len(identified_obligations) == len(set(identified_obligations)), "A cancellation obligation was counted more than once.")
    cancellation = sum(row["cancellation_pay_cents"] * 60 for row in obligations)
    amount = wages + cancellation
    require(cancellation >= 0 and isclose(result["paid_hours"], total_minutes / 60, rel_tol=0, abs_tol=1e-9)
            and isclose(result["active_hours"], total_active_minutes / 60, rel_tol=0, abs_tol=1e-9)
            and wages == result["labor_cost_sixtieth_cents"]
            and isclose(wages / 6000, result["estimated_labor_cost"], rel_tol=0, abs_tol=1e-8),
            "Result wage or paid-time totals fail reconciliation.")
    if budget is not None:
        proof = result["budget"]
        require(amount <= budget * 60 and proof["limit_cents"] == budget
                and proof["committed_wage_cent_minutes"] == committed
                and proof.get("outstanding_wage_cent_minutes", 0) == cancellation
                and proof["total_wage_cent_minutes"] == amount,
                "The hard cap, protected wages or cancellation obligations could not be reconciled.")
    else:
        require(result.get("budget") is None, "The result claims a hard wage cap that was not authorized.")
    if maximum_wage_cent_minutes is not None:
        ceiling = min(budget * 60, maximum_wage_cent_minutes) if budget is not None else maximum_wage_cent_minutes
        require(amount <= ceiling == result.get("maximum_wage_cent_minutes"),
                "The verified schedule exceeds or misstates its exact comparison wage ceiling.")
    totals = ("outstanding_wage_cent_minutes", "total_wage_cent_minutes", "total_modeled_wage_cost")
    if cancellation or any(name in result for name in totals):
        require(all(name in result for name in totals)
                and result["outstanding_wage_cent_minutes"] == cancellation and result["total_wage_cent_minutes"] == amount
                and isclose(result["total_modeled_wage_cost"], amount / 6000, rel_tol=0, abs_tol=1e-8),
                "Reported named wage obligation totals differ from approved records.")
    stability = {}
    if repair_reference is not None:
        reference = {approved_key(row) for row in repair_reference}
        changed = reference ^ chosen
        expected = {"reference_assignments": len(reference), "preserved_assignments": len(reference & chosen),
                    "removed_assignments": len(reference - chosen), "added_assignments": len(chosen - reference),
                    "changed_assignments": len(changed)}
        affected_employees = len({row[0] for row in changed})
        require(result.get("affected_employees") == affected_employees
                and all(result.get("repair", {}).get(key) == value for key, value in expected.items()),
                "The selected schedule does not reconcile to the reported changes from the approved roster.")
        require(maximum_assignment_edits is None or expected["changed_assignments"] <= maximum_assignment_edits,
                "The verified schedule exceeds its assignment-edit limit.")
        require(maximum_affected_employees is None or affected_employees <= maximum_affected_employees,
                "The verified schedule exceeds its affected-employee limit.")
        require(minimum_retained_assignments is None or expected["preserved_assignments"] >= minimum_retained_assignments,
                "The verified schedule is below its minimum retained assignments.")
        stability = {**expected, "affected_employees": affected_employees,
                     "changed_shift_minutes": changed_shift_minutes(reference, chosen)}

    return {"version": 2, "semantic": "approved structured roster, coverage and wage policy",
            "mathematical": "approved grids and roster recounted independently of the optimized placements",
            "operational": "assignment, eligibility, availability, paid time, coverage and commitment recount passed",
            "verified_assignments": len(result["shifts"]), "verified_protected": len(retained),
            "verified_coverage_rows": len(ordinary) + len(floors), "paid_minutes": total_minutes,
            "labor_wage_cent_minutes": wages, "cancellation_wage_cent_minutes": cancellation,
            "total_wage_cent_minutes": amount, "remaining_wage_cent_minutes": budget * 60 - amount if budget is not None else None,
            "ordinary_shortage": ordinary_missing, "fixed_shortage": fixed_missing, **stability}
