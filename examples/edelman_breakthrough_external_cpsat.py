"""Try bounded CP-SAT counterexample searches for the 18 historical nonproofs."""
from __future__ import annotations

import argparse
from collections import Counter, defaultdict
import hashlib
from datetime import datetime
import json
from pathlib import Path
from time import perf_counter

from examples.research_runtime_security import require_safe_research_runtime

require_safe_research_runtime()

from ortools.sat.python import cp_model

from examples import edelman_grand_robust_disruption as study
from examples.edelman_research_adaptive import Assignment, Cell, inspect, options, week

ROOT = Path(__file__).resolve().parents[1]
PROTOCOL = ROOT / "reports/edelman-breakthrough/external-cpsat-protocol.md"
TIME_LIMIT = 6


def reconstruct(held):
    held_cases = tuple(study.cases(zip(range(40, 52), study.VARIANTS)))
    development_cases = tuple(study.cases(zip(range(83, 86), study.VARIANTS[:3])))
    manifests = {
        "development": [study.describe(case) for case in development_cases],
        "held": [study.describe(case) for case in held_cases],
    }
    digest = hashlib.sha256(json.dumps(manifests, default=str, sort_keys=True).encode()).hexdigest()
    if held["manifest_sha256"] != digest:
        raise ValueError("Historical problem manifest differs")
    return {case.name: case for case in held_cases}


def assignments(rows):
    return [Assignment(Cell(datetime.fromisoformat(stamp), site, role), worker)
            for worker, site, role, stamp in rows]


def formulate(case):
    model = cp_model.CpModel()
    cells = options(case)
    variables = {}
    employee_hour = defaultdict(list)
    employee_day = defaultdict(list)
    employee_week = defaultdict(list)
    for group in cells.values():
        for row in group:
            worker, start = row.worker, row.cell.start
            take = model.new_bool_var(f"x{len(variables)}")
            variables[row] = take
            employee_hour[worker, start].append(take)
            employee_day[worker, start.date()].append(take)
            employee_week[worker, week(start)].append(take)
    for slot in employee_hour.values():
        model.add_at_most_one(slot)
    for (worker, _), slot in employee_day.items():
        model.add(sum(slot) <= case.workers[worker].daily)
    for (worker, _), slot in employee_week.items():
        model.add(sum(slot) <= case.workers[worker].weekly)
    for row in case.locked:
        model.add(variables[row] == 1)
    coverage = sum(case.cells.values())
    selected = sum(variables.values())
    for cell, choices in cells.items():
        chosen = sum(variables[row] for row in choices)
        if case.allow_shortage:
            model.add(chosen <= case.cells[cell])
        else:
            model.add(chosen == case.cells[cell])
    wages = case.obligation + sum(case.workers[row.worker].wage_cents * take for row, take in variables.items())
    if case.budget is not None:
        model.add(wages <= case.budget)
    edits = len(case.prior) + sum((-1 if row in case.prior else 1) * take for row, take in variables.items())
    return model, variables, {"uncovered_worker_hours": coverage - selected, "paid_cents": wages, "changes": edits}


def try_improvement(case, old, policy):
    witness = inspect(case, assignments(old["assignments"]))
    fields = ("uncovered_worker_hours", "paid_cents", "changes") if policy == "wage" else (
        "uncovered_worker_hours", "changes", "paid_cents")
    assert all(witness[field] == old[field] for field in fields)
    model, variables, objective = formulate(case)
    results = {}
    for field in fields:
        if field == "uncovered_worker_hours" and not case.allow_shortage:
            assert witness[field] == 0
            results[field] = {"status": "hard_coverage"}
            continue
        proto = model.clone()
        target = witness[field]
        proto.add(objective[field] <= target - 1)
        solver = cp_model.CpSolver()
        solver.parameters.num_search_workers = 1
        solver.parameters.random_seed = 0
        solver.parameters.linearization_level = 2
        solver.parameters.max_time_in_seconds = TIME_LIMIT
        status = solver.solve(proto)
        results[field] = {"status": solver.status_name(status).lower(), "seconds": solver.wall_time, "target": target}
        if status in (cp_model.OPTIMAL, cp_model.FEASIBLE):
            alternative = inspect(case, [row for row, take in variables.items() if solver.value(take)])
            assert alternative[field] < target
            results[field]["counterexample"] = {key: alternative[key] for key in fields}
        model.add(objective[field] == target)
    proven = {"infeasible", "hard_coverage"}
    return {
        "id": case.name, "policy": policy, "phases": results,
        "all_improvements_proved_infeasible": all(value["status"] in proven for value in results.values()),
        "historical_scope_proved": all(results[key]["status"] in proven for key in
                                      (fields[:2] if policy == "wage" else fields)),
        "counterexample_found": any("counterexample" in result for result in results.values()),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--held", required=True, type=Path)
    parser.add_argument("--out", required=True, type=Path)
    args = parser.parse_args()
    start = perf_counter()
    held = json.loads(args.held.read_text())
    cases = reconstruct(held)
    selected = [(row, name) for row in held["receipts"] for name, status in row["cross_check"].items()
                if status == "unverified"]
    assert len(selected) == 18
    rows = []
    with args.out.with_suffix(".jsonl").open("x") as ledger:
        for row, policy in selected:
            result = try_improvement(cases[row["id"]], row["policies"][policy], policy)
            rows.append(result)
            print(json.dumps(result), file=ledger, flush=True)
    summary = {
        "protocol_sha256": hashlib.sha256(PROTOCOL.read_bytes()).hexdigest(),
        "source_sha256": hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
        "held_receipt_sha256": hashlib.sha256(args.held.read_bytes()).hexdigest(),
        "rows": rows, "seconds": perf_counter() - start,
        "phase_statuses": Counter(value["status"] for row in rows for value in row["phases"].values()),
        "prior_objectives_proven": sum(r["historical_scope_proved"] for r in rows),
        "including_tie_proven": sum(r["all_improvements_proved_infeasible"] for r in rows),
        "counterexample_cases": sum(r["counterexample_found"] for r in rows),
    }
    with args.out.open("x") as stream:
        stream.write(json.dumps(summary, indent=2) + "\n")
    print({key: value for key, value in summary.items() if key != "rows"})


if __name__ == "__main__":
    main()
