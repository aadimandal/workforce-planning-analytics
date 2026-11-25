"""Independent finite oracle for the named roster, plus explicit counterexamples."""

from dataclasses import dataclass
from datetime import datetime, timedelta
from fractions import Fraction
from itertools import product
from pathlib import Path
from random import Random
import sys

import pandas as pd
from pydantic import ValidationError
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from planning_engine.named import NamedRoster, solve_named
from staffing_optimizer import ShiftConstraints


OPEN = datetime(2026, 1, 5, 9)
MONDAY = OPEN.date()
HALF = timedelta(minutes=30)


def requirement(location, role, bucket, need=1, cap=2, weight=1):
    return {"location_id": location, "role_id": role, "bucket_start": bucket,
            "required_headcount": need, "maximum_headcount": cap, "shortage_weight": weight, "hourly_cost": 12}


def worker(identifier, windows, eligibility, *, wage=2000, lowest=30, highest=120, weekly=240,
           usage=((MONDAY, 0),), skills=()):
    return {"worker_id": identifier, "eligibility": [{"location_id": site, "role_id": role} for site, role in eligibility],
            "skills": skills, "availability": [{"location_id": site, "start": a, "end": b} for site, a, b in windows],
            "hourly_wage_cents": wage, "minimum_paid_shift_minutes": lowest, "maximum_paid_shift_minutes": highest,
            "maximum_weekly_paid_minutes": weekly,
            "outside_plan_paid_minutes": [{"week_start": day, "outside_plan_paid_minutes": minutes}
                                          for day, minutes in usage]}


def roster(*workers, coverage="required", **rules):
    return NamedRoster.model_validate({"timezone": "Etc/UTC", "workweek_start_weekday": 0,
                                       "coverage_policy": coverage, "workers": workers, **rules})


def fixed(location, first, end, roles, need):
    return {"location_id": location, "bucket_start": first, "coverage_until": end, "eligible_roles": roles,
            "window_id": f"{location}:{first}", "minimum_headcount": need}


@dataclass(frozen=True)
class Assignment:
    worker: str
    site: str
    role: str
    start: datetime
    stop: datetime
    paid_start: datetime
    paid_end: datetime
    wage: int

    @property
    def exact_wages(self):
        return self.wage * ((self.paid_end - self.paid_start).seconds // 60)


def independent_patterns(person, cells, policy, rules):
    """Enumerate arbitrary binary attendance strings and check each complete shift directly."""
    patterns = []
    sites_roles = {(row.location_id, row.role_id) for row in person.eligibility}
    for site, role in sorted(sites_roles):
        if not policy.required_skills_by_role.get(role, set()).issubset(person.skills):
            continue
        buckets = sorted(bucket for loc, job, bucket in cells if loc == site and job == role)
        for bits in product((False, True), repeat=len(buckets)):
            active = [stamp for hour, stamp in zip(bits, buckets) if hour]
            if not active or active[-1] - active[0] != (len(active) - 1) * HALF:
                continue
            start, stop = active[0], active[-1] + HALF
            if (start.hour * 60 + start.minute) % rules.start_increment_minutes:
                continue
            a = start - timedelta(minutes=rules.pre_shift_buffer_minutes)
            b = stop + timedelta(minutes=rules.post_shift_buffer_minutes)
            minutes = (b - a).seconds // 60
            if not (rules.minimum_hours * 60 <= minutes <= rules.maximum_hours * 60
                    and person.minimum_paid_shift_minutes <= minutes <= person.maximum_paid_shift_minutes):
                continue
            if not any(available.start <= a and b <= available.end and available.location_id == site
                       for available in person.availability):
                continue
            wage = person.hourly_wage_cents
            for hold in policy.protected_shifts:
                if (hold.worker_id, hold.location_id, hold.role_id, hold.coverage_start, hold.coverage_end,
                        hold.paid_start, hold.paid_end) == (person.worker_id, site, role, start, stop, a, b):
                    wage = hold.hourly_wage_cents
            patterns.append(Assignment(person.worker_id, site, role, start, stop, a, b, wage))
    return patterns


def reference_person_assignments(person, cells, policy, rules):
    patterns = independent_patterns(person, cells, policy, rules)
    locked = {Assignment(shift.worker_id, shift.location_id, shift.role_id, shift.coverage_start, shift.coverage_end,
                         shift.paid_start, shift.paid_end, shift.hourly_wage_cents)
              for shift in policy.protected_shifts if shift.worker_id == person.worker_id}
    for bits in product((False, True), repeat=len(patterns)):
        options = [item for keep, item in zip(bits, patterns) if keep]
        if not locked.issubset(options):
            continue
        minutes = {entry.week_start: entry.outside_plan_paid_minutes for entry in person.outside_plan_paid_minutes}
        occupied = set()
        overlap = False
        for item in options:
            current = item.paid_start
            while current < item.paid_end:
                overlap |= current in occupied
                occupied.add(current)
                days_from_week_start = (current.weekday() - policy.workweek_start_weekday) % 7
                minutes[current.date() - timedelta(days=days_from_week_start)] += 1
                current += timedelta(minutes=1)
        if not overlap and all(value <= person.maximum_weekly_paid_minutes for value in minutes.values()):
            yield options


def census(choices, requirements, floors, policy):
    ordinary, fixed_gaps = [], []
    weighted = Fraction(0)
    for row in requirements:
        actual = sum(shift.site == row["location_id"] and shift.role == row["role_id"]
                     and shift.start <= row["bucket_start"] < shift.stop for shift in choices)
        if actual > row["maximum_headcount"]:
            return None
        gap = max(0, row["required_headcount"] - actual)
        ordinary.append((actual, gap))
        weighted += Fraction(str(row["shortage_weight"])) * gap
    for row in floors:
        actual = sum(shift.site == row["location_id"] and shift.role in row["eligible_roles"]
                     and shift.start <= row["bucket_start"] and row["coverage_until"] <= shift.stop for shift in choices)
        gap = max(0, row["minimum_headcount"] - actual)
        fixed_gaps.append((actual, gap))
        weighted += gap
    if policy.coverage_policy == "required" and any(gap for _, gap in [*ordinary, *fixed_gaps]):
        return None
    exact = sum(shift.exact_wages for shift in choices)
    return (weighted, exact), ordinary, fixed_gaps


def exhaustive(rows, windows, policy, rules):
    cells = [(row["location_id"], row["role_id"], row["bucket_start"]) for row in rows]
    optimal = None
    for group in product(*(reference_person_assignments(person, cells, policy, rules) for person in policy.workers)):
        value = census([shift for worker_shifts in group for shift in worker_shifts], rows, windows, policy)
        if value is not None and (optimal is None or value[0] < optimal):
            optimal = value[0]
    return optimal


def seeded_case(seed):
    rng = Random(seed)
    rows = [requirement(site, job, OPEN + i * HALF, rng.randrange(3), rng.randrange(3), rng.choice((.25, 1, 2)))
            for site, job in (("one", "lead"), ("two", "associate")) for i in range(2)]
    rules = ShiftConstraints(30, .5, 1, 30, rng.choice((0, 5)), rng.choice((0, 5)))
    windows = [fixed("one", OPEN, OPEN + rng.choice((HALF, 2 * HALF)), ("lead",), rng.randrange(2))]
    employees = []
    for name in ("alpha", "beta"):
        availability = [(site, OPEN + timedelta(minutes=rng.choice((-10, 0, 30))),
                         OPEN + timedelta(minutes=rng.choice((60, 70)))) for site in ("one", "two")]
        pairs = [(site, job) for site, job in (("one", "lead"), ("two", "associate")) if rng.random() > .2]
        employees.append(worker(name, availability, pairs or [("one", "lead")],
                                wage=rng.choice((0, 1400, 1925, 2100)), weekly=rng.choice((30, 55, 90)),
                                highest=rng.choice((35, 60)), usage=((MONDAY, rng.choice((0, 20))),)))
    protected = []
    if seed % 7 == 0:
        protected = [{"worker_id": "alpha", "location_id": "one", "role_id": "lead", "coverage_start": OPEN,
                      "coverage_end": OPEN + HALF, "paid_start": OPEN - timedelta(minutes=rules.pre_shift_buffer_minutes),
                      "paid_end": OPEN + HALF + timedelta(minutes=rules.post_shift_buffer_minutes), "hourly_wage_cents": 3500}]
    policy = roster(*employees, coverage=rng.choice(("required", "minimize_shortages")), protected_shifts=protected)
    return rows, windows, policy, rules


@pytest.mark.parametrize("seed", range(48))
def test_named_optimizer_matches_exhaustive_roster(seed):
    rows, windows, policy, rules = seeded_case(seed)
    expected = exhaustive(rows, windows, policy, rules)
    actual = solve_named(pd.DataFrame(rows), policy, rules, pd.DataFrame(windows))
    if expected is None:
        assert actual["solver_status"] == "infeasible"
        assert "shifts" not in actual
        return
    assert actual["solver_status"] == "optimal"
    assert actual["weighted_shortage"] == float(expected[0])
    assert actual["labor_cost_sixtieth_cents"] == expected[1]
    chosen = [Assignment(item.worker_id, item.location_id, item.role_id, item.coverage_start,
                         item.coverage_end, item.shift_start, item.shift_end, item.hourly_wage_cents)
              for item in actual["shifts"].itertuples(index=False)]
    for person in policy.workers:
        observed = {item for item in chosen if item.worker == person.worker_id}
        assert observed in [set(items) for items in reference_person_assignments(person,
                           [(row["location_id"], row["role_id"], row["bucket_start"]) for row in rows], policy, rules)]
    _, ordinary, fixed_counts = census(chosen, rows, windows, policy)
    actual_ordered = {(row["location_id"], row["role_id"], row["bucket_start"]): totals
                      for row, totals in zip(rows, ordinary)}
    for cell in actual["coverage"].itertuples(index=False):
        assert (cell.scheduled_headcount, cell.shortage_headcount) == actual_ordered[
            cell.location_id, cell.role_id, cell.bucket_start]
    assert list(zip(actual["fixed_coverage"].scheduled_headcount,
                    actual["fixed_coverage"].shortage_headcount)) == fixed_counts
    assert actual["paid_hours"] == pytest.approx(sum((item.paid_end - item.paid_start).seconds for item in chosen) / 3600)


def test_two_available_half_hours_cannot_fill_one_hour_shift():
    rows = [requirement("one", "lead", OPEN + i * HALF) for i in range(2)]
    employees = [worker(f"worker-{i}", [("one", OPEN + i * HALF, OPEN + (i+1) * HALF)], [("one", "lead")])
                 for i in range(2)]
    rules = ShiftConstraints(30, 1, 1, 30)
    assert solve_named(pd.DataFrame(rows), roster(*employees), rules)["solver_status"] == "infeasible"
    alternative = solve_named(pd.DataFrame(rows), roster(*employees, coverage="minimize_shortages"), rules)
    assert alternative["weighted_shortage"] == 2
    assert alternative["paid_hours"] == 0
    assert alternative["shifts"].empty


def test_paid_padding_prevents_adjacent_cross_site_double_booking():
    rows = [requirement("one", "lead", OPEN), requirement("two", "lead", OPEN + HALF)]
    pairs = [("one", "lead"), ("two", "lead")]
    windows = [(site, OPEN - HALF, OPEN + 3 * HALF) for site, _ in pairs]
    primary = worker("primary", windows, pairs, wage=1925)
    substitute = worker("substitute", windows, [("two", "lead")], wage=2100)
    rules = ShiftConstraints(30, 1, 1, 30, 15, 15)
    assert solve_named(pd.DataFrame(rows), roster(primary), rules)["solver_status"] == "infeasible"
    answer = solve_named(pd.DataFrame(rows), roster(primary, substitute), rules)
    assert set(answer["shifts"].worker_id) == {"primary", "substitute"}
    assert answer["paid_hours"] == 2
    assert answer["estimated_labor_cost"] == 40.25


def test_paid_padding_allocates_prior_week_without_losing_original_wage():
    midnight = OPEN.replace(hour=0)
    rows = pd.DataFrame([requirement("one", "lead", midnight)])
    person_windows = [("one", midnight - HALF, midnight + HALF)]
    policy = ShiftConstraints(30, .5, 1, 30, 15, 0)
    prior_week = MONDAY - timedelta(days=7)
    existing = [{"worker_id": "primary", "location_id": "one", "role_id": "lead", "coverage_start": midnight,
                 "coverage_end": midnight + HALF, "paid_start": midnight - timedelta(minutes=15),
                 "paid_end": midnight + HALF, "hourly_wage_cents": 1925}]
    person = worker("primary", person_windows, [("one", "lead")], wage=1400, weekly=60,
                    usage=((MONDAY, 0), (prior_week, 45)))
    result = solve_named(rows, roster(person, protected_shifts=existing), policy)
    assert result["weekly_paid_minutes"] == [
        {"worker_id": "primary", "week_start": prior_week.isoformat(), "outside_plan": 45, "scheduled": 15,
         "total": 60, "maximum": 60},
        {"worker_id": "primary", "week_start": MONDAY.isoformat(), "outside_plan": 0, "scheduled": 30,
         "total": 30, "maximum": 60},
    ]
    assert result["estimated_labor_cost"] == 14.4375
    assert result["shifts"].protected.tolist() == [True]
    assert result["shifts"].hourly_wage_cents.tolist() == [1925]
    person["maximum_weekly_paid_minutes"] = 59
    assert solve_named(rows, roster(person, protected_shifts=existing), policy)["solver_status"] == "infeasible"
    with pytest.raises(ValueError, match="every affected workweek"):
        incomplete = worker("primary", person_windows, [("one", "lead")])
        solve_named(rows, roster(incomplete), policy)


def test_explicit_skills_and_location_role_pairs_limit_assignment():
    rows = pd.DataFrame([requirement("one", "coach", OPEN), requirement("two", "coach", OPEN)])
    windows = [(site, OPEN, OPEN + HALF) for site in ("one", "two")]
    missing_skill = worker("unqualified", windows, [("one", "coach"), ("two", "coach")], wage=500)
    coach_one = worker("qualified-one", windows, [("one", "coach")], wage=1900, skills=("coach-certified",))
    coach_two = worker("qualified-two", windows, [("two", "coach")], wage=2400, skills=("coach-certified",))
    result = solve_named(rows, roster(missing_skill, coach_one, coach_two,
                         required_skills_by_role={"coach": ("coach-certified",)}), ShiftConstraints(30, .5, .5, 30))
    assert result["shifts"].worker_id.tolist() == ["qualified-one", "qualified-two"]
    assert result["estimated_labor_cost"] == 21.5
    with pytest.raises(ValidationError, match="Extra inputs are not permitted"):
        roster(coach_one, minimum_rest_hours=8)
    with pytest.raises(ValueError, match="unknown role"):
        solve_named(rows, roster(coach_one, required_skills_by_role={"coaches": ("coach-certified",)}),
                    ShiftConstraints(30, .5, .5, 30))


@pytest.mark.parametrize("stamp", [datetime(2026, 3, 8, 2), datetime(2026, 11, 1, 1)])
def test_ambiguous_and_skipped_wall_clock_intervals_are_rejected(stamp):
    grid = pd.DataFrame([requirement("one", "lead", stamp)])
    worker_week = stamp.date() - timedelta(days=stamp.weekday())
    person = worker("example", [("one", stamp, stamp + HALF)], [("one", "lead")], usage=((worker_week, 0),))
    rules = roster(person).model_copy(update={"timezone": "America/Indiana/Indianapolis"})
    with pytest.raises(ValueError, match="ambiguous or skipped"):
        solve_named(grid, rules, ShiftConstraints(30, .5, .5, 30))
