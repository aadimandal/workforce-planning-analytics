"""Run the frozen matched adaptive scheduling and independent CP-SAT experiment."""
from __future__ import annotations

import argparse
from collections import Counter, defaultdict
from dataclasses import dataclass, replace
from datetime import date, datetime, timedelta
import hashlib
import json
import os
from pathlib import Path
import platform
from random import Random
from statistics import median, quantiles
import sys
from time import perf_counter

from examples.research_runtime_security import require_safe_research_runtime

require_safe_research_runtime()

import ortools
from ortools.sat.python import cp_model
import pandas as pd
import scipy

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from planning_engine.named import NamedRoster, ProtectedShift, solve_named
from staffing_optimizer import ShiftConstraints

HOUR = timedelta(hours=1)
START = datetime(2026, 4, 6, 8)
SOLVER_SECONDS = 12
POLICIES = ("wage", "disruption")
VARIANTS = (
    (8, 1, 7, 1, 1, 0, False),
    (10, 1, 7, 2, 1, 8000, True),
    (16, 2, 9, 1, 1, 1800, False),
    (20, 2, 10, 2, 2, 0, True),
    (24, 2, 14, 1, 1, 11000, False),
    (27, 3, 14, 1, 1, 4500, True),
    (33, 3, 14, 2, 2, 12500, False),
    (39, 3, 21, 1, 1, 0, True),
    (48, 3, 21, 2, 2, 35000, False),
    (60, 3, 28, 2, 2, 20000, True),
)
SHOCKS = (
    "one_absence", "multiple_absences", "demand_increase", "demand_drop", "shifted_hours", "closure",
    "lower_cap", "lost_availability", "role_capacity_loss", "site_transfer_conflict", "protected_absence",
)
ROLES = ("cashier", "service")


@dataclass(frozen=True, order=True)
class Cell:
    start: datetime
    site: str
    role: str


@dataclass(frozen=True, order=True)
class Assignment:
    cell: Cell
    worker: str


@dataclass(frozen=True)
class Worker:
    wage_cents: int
    roles: frozenset[tuple[str, str]]
    daily: int
    weekly: int


@dataclass(frozen=True)
class Case:
    name: str
    cells: dict[Cell, int]
    workers: dict[str, Worker]
    available: frozenset[tuple[str, str, datetime]]
    prior: frozenset[Assignment] = frozenset()
    locked: frozenset[Assignment] = frozenset()
    budget: int | None = None
    obligation: int = 0
    allow_shortage: bool = False


def week(stamp: datetime) -> date:
    return stamp.date() - timedelta(days=stamp.weekday())


def describe(scenario, workers, sites, days, periods, daily, cushion, allow_shortage):
    rng = Random(41718 + scenario)
    site_names = [f"s{site}" for site in range(sites)]
    dates = [START + timedelta(days=day) for day in range(days)]
    times = [day + period * HOUR for day in dates for period in range(periods)]
    roster, availability = {}, set()
    for number in range(workers):
        name = f"w{number:02d}"
        home = number % sites
        local_index = number // sites
        locations = [site_names[home]]
        if sites > 1 and local_index % 4 == 0:
            locations.append(site_names[(home + 1) % sites])
        skills = ROLES if local_index % 3 == 0 else (ROLES[local_index % 2],)
        wage = 1350 + rng.randrange(87) * 11 + local_index * (3 + scenario)
        roster[name] = Worker(wage, frozenset((site, role) for site in locations for role in skills),
                              daily, 7 + max(0, daily - 1) * 4 + local_index % 2)
        for location in locations:
            for start in times:
                availability.add((name, location, start))

    cells = {Cell(start, site, role): 1 for start in times for site in site_names for role in ROLES}
    reference = Case(f"v{scenario:02d}", cells, roster, frozenset(availability))
    eligible = options(reference)
    decisions = Schedule(reference)
    for cell in sorted(cells):
        local = [row for row in eligible[cell] if int(row.worker[1:]) % sites == int(cell.site[1:])]
        rng.shuffle(local)
        choice = next(row for row in local if decisions.admissible(row))
        decisions.add(choice)
    prior = frozenset(decisions.picked)
    locks = frozenset(next(row for row in sorted(prior) if row.cell.start == START and row.cell.site == site)
                      for site in site_names)
    return replace(reference, prior=prior, locked=locks, budget=decisions.wage + cushion,
                   allow_shortage=allow_shortage)


def disrupt(base: Case, kind: str):
    cells, availability = dict(base.cells), set(base.available)
    changed = sorted(base.prior - base.locked)
    day = sorted({item.cell.start.date() for item in changed})[1]
    tomorrow = [item for item in changed if item.cell.start.date() == day]
    first = tomorrow[0]
    cell, budget, obligation = first.cell, base.budget, 0

    def remove(rows):
        for row in rows:
            availability.discard((row.worker, row.cell.site, row.cell.start))

    if kind == "one_absence":
        remove([first])
        obligation = 715
    elif kind == "multiple_absences":
        remove(tomorrow[:3])
        obligation = 715
    elif kind == "demand_increase":
        cells[cell] += 2
    elif kind == "demand_drop":
        cells[cell] = 0
    elif kind == "shifted_hours":
        cells[cell] = 0
        late = cell.start + 3 * HOUR
        cells[Cell(late, cell.site, cell.role)] = 1
        availability.update((worker, site, late) for worker, site, start in base.available if start == cell.start
                            and site == cell.site)
    elif kind == "closure":
        cells = {key: (0 if key.site == cell.site and key.start.date() == day else need)
                 for key, need in cells.items()}
    elif kind == "lower_cap":
        budget = sum(base.workers[row.worker].wage_cents for row in base.prior) * 86 // 100
    elif kind == "lost_availability":
        second_day = day + timedelta(days=1)
        availability = {(worker, site, start) for worker, site, start in availability
                        if worker != first.worker or start.date() not in (day, second_day)}
        obligation = 715
    elif kind == "role_capacity_loss":
        availability = {(worker, site, start) for worker, site, start in availability
                        if site != cell.site or start != cell.start or (site, cell.role) not in base.workers[worker].roles}
    elif kind == "site_transfer_conflict":
        sites = sorted({key.site for key in cells})
        other_site = sites[-1]
        affected = Cell(cell.start, other_site, cell.role)
        cells[affected] = 2
        availability = {(worker, site, start) for worker, site, start in availability
                        if site != other_site or start != cell.start or
                        int(worker[1:]) % len(sites) != int(other_site[1:])}
    elif kind == "protected_absence":
        remove([min(base.locked)])
    else:
        raise ValueError(f"Unknown shock: {kind}")
    return replace(base, name=f"{base.name}-{kind}", cells=cells, available=frozenset(availability),
                   budget=budget, obligation=obligation)


def options(case: Case):
    indexed = defaultdict(list)
    for employee, site, start in sorted(case.available):
        indexed[site, start].append(employee)
    return {cell: [Assignment(cell, person) for person in indexed[cell.site, cell.start]
                   if (cell.site, cell.role) in case.workers[person].roles]
            for cell, need in case.cells.items() if need}


@dataclass
class Schedule:
    case: Case

    def __post_init__(self):
        self.picked = set()
        self.slots = Counter()
        self.overlap = set()
        self.daily = Counter()
        self.weekly = Counter()
        self.wage = self.case.obligation

    def admissible(self, row: Assignment):
        cell, name = row.cell, row.worker
        worker = self.case.workers[name]
        return (
            self.slots[cell] < self.case.cells.get(cell, 0)
            and (cell.site, cell.role) in worker.roles
            and (name, cell.site, cell.start) in self.case.available
            and (name, cell.start) not in self.overlap
            and self.daily[name, cell.start.date()] < worker.daily
            and self.weekly[name, week(cell.start)] < worker.weekly
            and (self.case.budget is None or self.wage + worker.wage_cents <= self.case.budget)
        )

    def add(self, row: Assignment):
        cell, name = row.cell, row.worker
        self.picked.add(row)
        self.slots[cell] += 1
        self.overlap.add((name, cell.start))
        self.daily[name, cell.start.date()] += 1
        self.weekly[name, week(cell.start)] += 1
        self.wage += self.case.workers[name].wage_cents


def inspect(case: Case, rows: list[Assignment]):
    """Check actual assignments without access to either solver's variables or candidate generation."""
    schedule = Schedule(case)
    for row in sorted(rows):
        if not schedule.admissible(row):
            raise AssertionError(f"{case.name}: illegal assignment {row}")
        schedule.add(row)
    if not case.locked <= schedule.picked or (case.budget is not None and schedule.wage > case.budget):
        raise AssertionError(f"{case.name}: missing protected assignment or excess total wage")
    shortage = sum(need - schedule.slots[cell] for cell, need in case.cells.items())
    if shortage and not case.allow_shortage:
        raise AssertionError(f"{case.name}: mandatory coverage shortfall of {shortage} worker-hours")
    prior_cost = sum(case.workers[row.worker].wage_cents for row in case.prior) if case.prior else None
    return {
        "uncovered_worker_hours": shortage,
        "changes": len(case.prior ^ schedule.picked),
        "retained": len(case.prior & schedule.picked),
        "scheduled_cents": schedule.wage - case.obligation,
        "paid_cents": schedule.wage,
        "change_in_pay_from_prior_cents": None if prior_cost is None else schedule.wage - prior_cost,
        "assignment_count": len(rows),
    }


def finish(case, status, start, rows=None, **metadata):
    result = {"status": status, "elapsed_ms": round(1000 * (perf_counter() - start), 3), **metadata}
    if rows is not None:
        result.update(inspect(case, rows))
        result["assignments"] = [[row.worker, row.cell.site, row.cell.role, row.cell.start.isoformat()]
                                 for row in sorted(rows)]
    return result


def greedy(case: Case):
    started = perf_counter()
    schedule = Schedule(case)
    if case.budget is not None and case.obligation > case.budget:
        return finish(case, "heuristic_failure", started)
    for row in sorted(case.locked):
        if not schedule.admissible(row):
            return finish(case, "heuristic_failure", started)
        schedule.add(row)
    for row in sorted(case.prior - case.locked):
        if schedule.admissible(row):
            schedule.add(row)
    eligible = options(case)
    for cell in sorted(eligible, key=lambda cell: (len(eligible[cell]), cell)):
        for row in sorted(eligible[cell], key=lambda row: (case.workers[row.worker].wage_cents, row.worker)):
            if schedule.admissible(row):
                schedule.add(row)
    if not case.allow_shortage and any(schedule.slots[cell] != need for cell, need in case.cells.items()):
        return finish(case, "heuristic_failure", started)
    return finish(case, "verified_feasible", started, list(schedule.picked))


def production_inputs(case: Case):
    times = sorted({cell.start for cell in case.cells})
    weeks = sorted({week(start) for start in times})
    days = sorted({start.date() for start in times})
    records = [{
        "location_id": cell.site, "role_id": cell.role, "bucket_start": cell.start, "required_headcount": count,
        "maximum_headcount": count, "hourly_cost": 0, "shortage_weight": 1,
    } for cell, count in sorted(case.cells.items())]
    availability = defaultdict(list)
    for name, site, start in sorted(case.available):
        availability[name].append({"location_id": site, "start": start, "end": start + HOUR})

    def shift(row):
        return ProtectedShift(worker_id=row.worker, location_id=row.cell.site, role_id=row.cell.role,
                              coverage_start=row.cell.start, coverage_end=row.cell.start + HOUR,
                              paid_start=row.cell.start, paid_end=row.cell.start + HOUR,
                              hourly_wage_cents=case.workers[row.worker].wage_cents)

    workers = [{
        "worker_id": name, "hourly_wage_cents": worker.wage_cents,
        "eligibility": [{"location_id": site, "role_id": role} for site, role in sorted(worker.roles)],
        "availability": availability[name],
        "minimum_paid_shift_minutes": 60, "maximum_paid_shift_minutes": 60,
        "maximum_daily_paid_minutes": 60 * worker.daily, "maximum_weekly_paid_minutes": 60 * worker.weekly,
        "outside_plan_paid_minutes": [{"week_start": day, "outside_plan_paid_minutes": 0} for day in weeks],
        "outside_plan_daily_paid_minutes": [{"day": day, "outside_plan_paid_minutes": 0} for day in days],
    } for name, worker in case.workers.items()]
    roster = NamedRoster(timezone="Etc/UTC", workweek_start_weekday=0,
                         coverage_policy="minimize_shortages" if case.allow_shortage else "required",
                         workers=workers, protected_shifts=[shift(row) for row in sorted(case.locked)])
    reference = tuple(shift(row) for row in sorted(case.prior))
    return pd.DataFrame(records), roster, reference


def production(case: Case, policy: str):
    grid, roster, reference = production_inputs(case)
    started = perf_counter()
    result = solve_named(grid, roster, ShiftConstraints(60, 1, 1, 60), budget_cents=case.budget,
                         outstanding_wage_cent_minutes=case.obligation * 60,
                         repair_reference=reference if policy == "disruption" else None)
    status = result["solver_status"]
    if status != "optimal":
        return finish(case, status, started, reason=result.get("code", result["status"]))
    rows = []
    for row in result["shifts"].itertuples(index=False):
        if not (row.paid_minutes == 60 and row.coverage_start == row.shift_start
                and row.coverage_end == row.shift_end == row.shift_start + HOUR):
            raise AssertionError(f"{case.name}: result has an unexpected shift interval")
        rows.append(Assignment(Cell(row.coverage_start, row.location_id, row.role_id), row.worker_id))
    receipt = finish(case, status, started, rows, candidates=result["candidate_count"])
    if (receipt["scheduled_cents"] * 60 != result["labor_cost_sixtieth_cents"]
            or receipt["uncovered_worker_hours"] != result["uncovered_worker_slots"]):
        raise AssertionError(f"{case.name}: reported labor cost or coverage fails reconciliation")
    if case.budget is not None and receipt["paid_cents"] * 60 != result["budget"]["total_wage_cent_minutes"]:
        raise AssertionError(f"{case.name}: reported budget fails reconciliation")
    if policy == "disruption" and receipt["changes"] != result["repair"]["changed_assignments"]:
        raise AssertionError(f"{case.name}: reported edits fail reconciliation")
    return receipt


def independent(case: Case, policy: str):
    started = perf_counter()
    model = cp_model.CpModel()
    choices_by_cell = options(case)
    choices = {row: model.new_bool_var(f"a{index}")
               for index, row in enumerate(row for group in choices_by_cell.values() for row in group)}
    if case.locked - choices.keys():
        return finish(case, "infeasible", started, reason="required_assignment_unavailable")
    for row in case.locked:
        model.add(choices[row] == 1)

    by_hour, by_day, by_week = defaultdict(list), defaultdict(list), defaultdict(list)
    for row, decision in choices.items():
        by_hour[row.worker, row.cell.start].append(decision)
        by_day[row.worker, row.cell.start.date()].append(decision)
        by_week[row.worker, week(row.cell.start)].append(decision)
    for decisions in by_hour.values():
        model.add(sum(decisions) <= 1)
    for (person, _), decisions in by_day.items():
        model.add(sum(decisions) <= case.workers[person].daily)
    for (person, _), decisions in by_week.items():
        model.add(sum(decisions) <= case.workers[person].weekly)
    deficits = []
    for cell, need in case.cells.items():
        filled = sum(choices[row] for row in choices_by_cell.get(cell, ()))
        if case.allow_shortage:
            missing = model.new_int_var(0, need, f"d{len(deficits)}")
            deficits.append(missing)
            model.add(filled + missing == need)
        else:
            model.add(filled == need)
    wage = sum(case.workers[row.worker].wage_cents * decision for row, decision in choices.items())
    if case.budget is not None:
        model.add(wage <= case.budget - case.obligation)
    edits = sum((-1 if row in case.prior else 1) * decision for row, decision in choices.items())
    objectives = ([sum(deficits)] if case.allow_shortage else []) + ([edits] if policy == "disruption" else []) + [wage]
    solver = cp_model.CpSolver()
    solver.parameters.num_search_workers = 1
    solver.parameters.random_seed = 0
    phases = []
    deadline = perf_counter() + SOLVER_SECONDS
    for objective in objectives:
        solver.parameters.max_time_in_seconds = max(0, deadline - perf_counter())
        model.minimize(objective)
        status = solver.solve(model)
        phases.append(solver.status_name(status))
        if status != cp_model.OPTIMAL:
            final = "infeasible" if status == cp_model.INFEASIBLE else "unverified"
            rows = [row for row, decision in choices.items() if solver.value(decision)] if status == cp_model.FEASIBLE else None
            return finish(case, final, started, rows, cp_sat_phases=phases)
        model.add(objective == solver.value(objective))
    rows = [row for row, decision in choices.items() if solver.value(decision)]
    return finish(case, "optimal", started, rows, candidates=len(choices), cp_sat_phases=phases)


def case_receipt(case: Case, compare_policy=POLICIES, include_greedy=True):
    receipt = {
        "id": case.name, "workers": len(case.workers), "cells": len(case.cells),
        "sites": len({cell.site for cell in case.cells}), "days": len({cell.start.date() for cell in case.cells}),
        "coverage_requested_worker_hours": sum(case.cells.values()), "budget_cents": case.budget,
        "obligation_cents": case.obligation, "shortage_authorized": case.allow_shortage,
        "prior_assignments": len(case.prior), "protected_assignments": len(case.locked),
        "prior_wage_cents": sum(case.workers[row.worker].wage_cents for row in case.prior) if case.prior else None,
        "runs": {}, "independent_comparisons": {},
    }
    if include_greedy:
        receipt["runs"]["greedy"] = greedy(case)
    for policy in compare_policy:
        product, baseline = production(case, policy), independent(case, policy)
        keys = ("uncovered_worker_hours", "paid_cents") + (("changes",) if policy == "disruption" else ())
        Product, Baseline = product["status"], baseline["status"]
        if Product == Baseline == "optimal":
            agreement = all(product[key] == baseline[key] for key in keys)
        elif Product == Baseline == "infeasible":
            agreement = True
        elif Product in ("optimal", "infeasible") and Baseline in ("optimal", "infeasible"):
            agreement = False
        else:
            agreement = None
        receipt["runs"][f"product_{policy}"] = product
        receipt["runs"][f"cp_sat_{policy}"] = baseline
        receipt["independent_comparisons"][policy] = agreement
    return receipt


def paired(cases, first, second, metric):
    differences = [value["runs"][first][metric] - value["runs"][second][metric] for value in cases
                   if metric in value["runs"][first] and metric in value["runs"][second]]
    if not differences:
        return {"pairs": 0}
    quartiles = quantiles(differences, n=4, method="inclusive") if len(differences) > 1 else differences * 3
    return {"pairs": len(differences), "median": median(differences), "q1": quartiles[0], "q3": quartiles[2],
            "minimum": min(differences), "maximum": max(differences),
            "negative": sum(value < 0 for value in differences), "ties": differences.count(0),
            "positive": sum(value > 0 for value in differences)}


def summarize(cases):
    policies = tuple(cases[0]["runs"])
    summary = {policy: {"statuses": dict(Counter(row["runs"][policy]["status"] for row in cases)),
                        "median_ms": median(row["runs"][policy]["elapsed_ms"] for row in cases)}
               for policy in policies}
    for policy in policies:
        valid = [row["runs"][policy] for row in cases if "paid_cents" in row["runs"][policy]]
        summary[policy]["verified_schedules"] = len(valid)
        summary[policy]["full_coverage_schedules"] = sum(row["uncovered_worker_hours"] == 0 for row in valid)
        for metric in ("changes", "uncovered_worker_hours", "paid_cents"):
            if valid:
                summary[policy][f"median_{metric}"] = median(row[metric] for row in valid)
                summary[policy][f"mean_{metric}"] = sum(row[metric] for row in valid) / len(valid)
    return summary


def fingerprint():
    protocol = ROOT / "reports/edelman-research-and-impact/adaptive-protocol.md"
    return {"os": platform.platform(), "cpu_count": os.cpu_count(), "python": platform.python_version(),
            "pandas": pd.__version__, "scipy": scipy.__version__, "ortools": ortools.__version__,
            "protocol_sha256": hashlib.sha256(protocol.read_bytes()).hexdigest(),
            "solver_phase_limit_seconds": SOLVER_SECONDS}


def run(output: Path):
    cases = []
    with output.open("w", encoding="utf-8") as ledger:
        for variant, profile in enumerate(VARIANTS):
            base = describe(variant, *profile)
            inspect(base, list(base.prior))
            for kind in SHOCKS:
                receipt = case_receipt(disrupt(base, kind))
                cases.append(receipt)
                ledger.write(json.dumps(receipt) + "\n")
                ledger.flush()
            print(f"Completed {len(cases)} of {len(VARIANTS) * len(SHOCKS)} cases", file=sys.stderr, flush=True)

    metric_names = ("changes", "paid_cents", "uncovered_worker_hours")
    comparisons = {
        competitor: {metric: paired(cases, "product_disruption", competitor, metric) for metric in metric_names}
        for competitor in ("product_wage", "greedy")
    }
    return {
        "environment": fingerprint(), "cases": len(cases), "solver_summary": summarize(cases),
        "by_coverage_policy": {
            label: summarize([row for row in cases if row["shortage_authorized"] == value])
            for label, value in (("mandatory", False), ("shortage_authorized", True))},
        "independent_comparison": {
            policy: dict(Counter(str(row["independent_comparisons"][policy]) for row in cases)) for policy in POLICIES},
        "paired_disruption_minus_comparator": comparisons,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)
    results = run(args.out / "adaptive-cases.jsonl")
    report = json.dumps(results, indent=2)
    (args.out / "adaptive-summary.json").write_text(report + "\n", encoding="utf-8")
    print(report)


if __name__ == "__main__":
    main()
