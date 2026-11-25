"""Frozen cost-disruption comparison against an independent small-instance oracle."""
from argparse import ArgumentParser
from dataclasses import dataclass
from datetime import datetime, timedelta
from itertools import product
from pathlib import Path
from random import Random
from statistics import median
from time import perf_counter
from unittest.mock import patch
import json
import platform

import pandas as pd
import scipy

from examples.benchmark_named_repair import NamedRoster, ProtectedShift, ShiftConstraints, fixture, solve_named
from planning_engine.frontier import ADDITIONAL_WAGE_PERCENTAGES, calculate_repair_frontier


SEEDS = range(3701, 3725)
START = datetime(2026, 4, 13, 8)
SHIFT = timedelta(minutes=30)
EDIT_LIMIT = 2
ROLE = "service"
SITES = ("east", "west")
RATES = ("steady", "flex", "relief")
RULES = ShiftConstraints(30, .5, .5, 30)


@dataclass(frozen=True)
class Slot:
    index: int
    site: str
    start: datetime
    required: bool


@dataclass(frozen=True)
class Employee:
    name: str
    wage: int
    available: frozenset[int]
    weekly_limit: int
    outside_minutes: int


@dataclass(frozen=True)
class Instance:
    slots: tuple[Slot, ...]
    employees: tuple[Employee, ...]
    prior: tuple[tuple[int, str], ...]
    protected: dict[tuple[int, str], int]
    obligation: int
    cap_cents: int | None


def independent_instance(seed):
    rng = Random(seed)
    variant = seed - SEEDS.start
    periods = ((0, 0), (1, 0), (0, 1), (1, 3), (1, 1))
    occupied = range(3 + variant % 3)
    slots = tuple(Slot(i, SITES[site], START + 2 * SHIFT * hour, i < 2 or rng.random() > .16)
                  for i, (site, hour) in enumerate(periods) if i in occupied)
    former = tuple((index, ("flex", "relief", "flex", "relief", "steady")[index])
                   for index in occupied if index != 4 or variant % 4 != 0)
    premium = (1, 3, 8, 14)[variant % 4]
    floor_rate = rng.randrange(1401, 1698, 2)
    people = []
    for i, label in enumerate(RATES):
        available = {slot.index for slot in slots if rng.random() > (.33 if variant % 5 == 0 else .13)}
        if variant % 6 == 2 and label == "flex":
            available.discard(0)
        else:
            available.update(index for index, person in former if person == label and variant % 5 != 0)
        if variant in (6, 17):
            available.discard(1)
        weekly_limit = rng.choice((60, 90, 120))
        outside = (15 if i and variant % 5 == 3 else 0)
        rate = (floor_rate, floor_rate * (100 + premium) // 100, floor_rate + rng.randint(4, 175))[i]
        people.append(Employee(label, rate, frozenset(available), weekly_limit, outside))
    protected = {(0, "flex"): people[1].wage + 5} if variant % 4 in (1, 2) else {}
    obligation = (0, 2220, 9780)[variant % 3]
    cap = None if variant % 3 == 0 else (
        (sum(row.required for row in slots) * floor_rate // 2) * (103 if variant % 6 == 1 else 118) // 100
        + obligation // 60
    )
    return Instance(slots, tuple(people), former, protected, obligation, cap)


def engine_input(instance):
    slot_by_id = {slot.index: slot for slot in instance.slots}
    people = []
    for worker in instance.employees:
        eligible = [{"location_id": site, "role_id": ROLE} for site in SITES]
        available = [
            {"location_id": slot.site, "start": slot.start, "end": slot.start + SHIFT}
            for slot in instance.slots if slot.index in worker.available
        ]
        people.append({
            "worker_id": worker.name, "eligibility": eligible, "availability": available,
            "hourly_wage_cents": worker.wage, "minimum_paid_shift_minutes": 30, "maximum_paid_shift_minutes": 30,
            "maximum_weekly_paid_minutes": worker.weekly_limit,
            "outside_plan_paid_minutes": [{"week_start": START.date(), "outside_plan_paid_minutes": worker.outside_minutes}],
        })

    def shift(index, name, wage):
        slot = slot_by_id[index]
        return ProtectedShift(worker_id=name, location_id=slot.site, role_id=ROLE,
                              coverage_start=slot.start, coverage_end=slot.start + SHIFT,
                              paid_start=slot.start, paid_end=slot.start + SHIFT, hourly_wage_cents=wage)

    protected = tuple(shift(index, name, wage) for (index, name), wage in instance.protected.items())
    prior = tuple(shift(index, name, instance.protected.get((index, name), 1500)) for index, name in instance.prior)
    requirements = pd.DataFrame([
        {"location_id": slot.site, "bucket_start": slot.start, "role_id": ROLE,
         "required_headcount": int(slot.required), "maximum_headcount": 1, "hourly_cost": 10, "shortage_weight": 1}
        for slot in instance.slots
    ])
    roster = NamedRoster(timezone="UTC", workweek_start_weekday=0, workers=people,
                         protected_shifts=protected, coverage_policy="required")
    return requirements, roster, prior


def feasible_schedules(instance):
    previous = set(instance.prior)
    choices = [[*([] if slot.required else [None]),
                *(worker for worker in instance.employees if slot.index in worker.available)]
               for slot in instance.slots]
    for selection in product(*choices):
        assignments = [(slot, worker) for slot, worker in zip(instance.slots, selection) if worker is not None]
        identity = frozenset((slot.index, worker.name) for slot, worker in assignments)
        if not instance.protected.keys() <= identity:
            continue
        if len({(slot.start, worker.name) for slot, worker in assignments}) != len(assignments):
            continue
        if any(30 * sum(chosen == worker for _, chosen in assignments) + worker.outside_minutes > worker.weekly_limit
               for worker in instance.employees):
            continue
        pay = sum(30 * instance.protected.get((slot.index, worker.name), worker.wage) for slot, worker in assignments)
        cost = pay + instance.obligation
        if instance.cap_cents is None or cost <= 60 * instance.cap_cents:
            yield cost, len(identity ^ previous), identity


def verify_case(seed):
    case = independent_instance(seed)
    req, roster, prior = engine_input(case)
    actual_schedules = []

    def observe(*args, **options):
        result = solve_named(*args, **options)
        actual_schedules.append(result)
        return result

    start = perf_counter()
    with patch("planning_engine.frontier.solve_named", side_effect=observe):
        comparison = calculate_repair_frontier(req, roster, RULES, prior=prior, budget_cents=case.cap_cents,
                                              outstanding_wage_cent_minutes=case.obligation,
                                              maximum_assignment_edits=EDIT_LIMIT)
    elapsed = perf_counter() - start
    available = tuple(feasible_schedules(case))
    if not available:
        assert comparison["points"][0]["solver_status"] == "infeasible", (seed, comparison)
        assert len(comparison["points"]) == 1
        return {"seed": seed, "feasible_schedules": 0, "elapsed_ms": 1000 * elapsed, **comparison}
    minimum = min(point[0] for point in available)
    slot_lookup = {(slot.site, pd.Timestamp(slot.start)): slot.index for slot in case.slots}
    assert len(comparison["points"]) == 6
    assert len(actual_schedules) == 6
    for row, solution in zip(comparison["points"], actual_schedules):
        allowance = row["allowance_percent"]
        assert row["maximum_assignment_edits"] == (EDIT_LIMIT if row["kind"] == "assignment_edit_limit" else None)
        manual_cap = case.cap_cents * 60 if case.cap_cents is not None else None
        if allowance is not None:
            allowance_cap = minimum * (100 + allowance) // 100
            manual_cap = min(manual_cap, allowance_cap) if manual_cap is not None else allowance_cap
        assert row["wage_cap_cent_minutes"] == manual_cap, (seed, row)
        eligible = [(wages, edits, identity) for wages, edits, identity in available
                    if (manual_cap is None or wages <= manual_cap)
                    and (row["kind"] != "assignment_edit_limit" or edits <= EDIT_LIMIT)]
        if not eligible:
            assert row["solver_status"] == "infeasible" and "assignment_edits" not in row, (seed, row)
            continue
        assert row["solver_status"] == "optimal", (seed, row)
        cost_first = row["kind"] in {"minimum_wages", "assignment_edit_limit"}
        order = (lambda row: row[:2]) if cost_first else (lambda row: (row[1], row[0]))
        optimum = min(map(order, eligible))
        actual = row["wage_cent_minutes"], row["assignment_edits"]
        schedule = frozenset((slot_lookup[shift.location_id, shift.coverage_start], shift.worker_id)
                             for shift in solution["shifts"].itertuples())
        assert order(actual) == optimum and (*actual, schedule) in eligible, (seed, row, optimum)
        assert row["uncovered_worker_intervals"] == 0
        assert row["preserved_assignments"] == len(schedule & set(case.prior))
    return {"seed": seed, "feasible_schedules": len(available), "elapsed_ms": 1000 * elapsed, **comparison}


def historical():
    requirements, roster, prior, _ = fixture(60, 3, 28)
    start = perf_counter()
    result = calculate_repair_frontier(requirements, roster, ShiftConstraints(15, 1, 1, 15),
                                      prior=prior, budget_cents=489784,
                                      outstanding_wage_cent_minutes=51000, maximum_assignment_edits=EDIT_LIMIT)
    return {**result, "elapsed_ms": 1000 * (perf_counter() - start),
            "individuals": 60, "locations": 3, "days": 28}


def summarize(rows):
    compared = [row["points"] for row in rows if row["feasible_schedules"]]
    by_allowance = {}
    for allowance in ADDITIONAL_WAGE_PERCENTAGES:
        changes, costs = zip(*[
            (points[0]["assignment_edits"] - point["assignment_edits"],
             (point["wage_cent_minutes"] - points[0]["wage_cent_minutes"]) / 6000)
            for points in compared for point in points if point["allowance_percent"] == allowance
        ])
        by_allowance[str(allowance)] = {"cases": len(changes), "fewer_edits": sum(change > 0 for change in changes),
                                       "median_edits_avoided": median(changes), "median_wage_increase_usd": median(costs),
                                       "maximum_edits_avoided": max(changes)}
    return {"independent_cases": len(rows), "feasible_instances": len(compared),
            "infeasible_instances": len(rows) - len(compared),
            "total_points": sum(len(row["points"]) for row in rows),
            "infeasible_edit_limits": sum(points[-1]["solver_status"] == "infeasible" for points in compared),
            "allowances": by_allowance}


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--skip-historical", action="store_true")
    options = parser.parse_args()
    cases = [verify_case(seed) for seed in SEEDS]
    result = {"python": platform.python_version(), "scipy": scipy.__version__, "platform": platform.platform(),
              "summary": summarize(cases), "cases": cases}
    if not options.skip_historical:
        result["historical"] = historical()
    options.out.parent.mkdir(parents=True, exist_ok=True)
    options.out.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(result["summary"], indent=2))


if __name__ == "__main__":
    main()
