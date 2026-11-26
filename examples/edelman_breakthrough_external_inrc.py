"""Recheck the restricted INRC-II benchmark and add original within-week H3 transitions."""
from __future__ import annotations

import argparse
from collections import Counter, defaultdict
from datetime import datetime, timedelta
from hashlib import sha256
from itertools import pairwise
import json
from pathlib import Path
from time import perf_counter
from zipfile import ZipFile

from examples.research_runtime_security import require_safe_research_runtime

require_safe_research_runtime()

import numpy as np
from ortools.sat.python import cp_model
from scipy.optimize import Bounds, LinearConstraint, milp
from scipy.sparse import coo_array

from examples.edelman_research_adaptive import Assignment, Cell, HOUR, START, inspect, options, production
from examples.edelman_research_inrc2 import FAMILIES, SOURCE_SHA256, cases
from examples.edelman_research_inrc2_flow import exact_flow

LIMIT_SECONDS = 6
ROOT = Path(__file__).resolve().parents[1]
PROTOCOL = ROOT / "reports/edelman-breakthrough/external-protocol.md"


def read_transitions(path):
    contracts = {}
    with ZipFile(path) as archive:
        for family in FAMILIES:
            source = json.loads(archive.read(f"{family}/Sc-{family}.json"))
            shift_ids = tuple(shift["id"] for shift in source["shiftTypes"])
            forbidden_names = frozenset(
                (item["precedingShiftType"], successor)
                for item in source["forbiddenShiftTypeSuccessions"]
                for successor in item["succeedingShiftTypes"]
            )
            contracts[family] = (shift_ids, forbidden_names)
    return contracts


def verify(case, assignment, shift_types, forbidden):
    """Check the actual schedule using names and days directly, apart from either model."""
    receipt = inspect(case, assignment)
    nurse_timeline = defaultdict(list)
    for row in assignment:
        day = row.cell.start.date()
        midnight_reference = START + timedelta(days=(day - START.date()).days)
        offset = (row.cell.start - midnight_reference) // HOUR
        assert row.cell.start == midnight_reference + offset * HOUR
        nurse_timeline[row.worker].append((day, shift_types[offset]))
    for roster in nurse_timeline.values():
        for (early, first), (late, second) in pairwise(sorted(roster)):
            if (late - early).days == 1 and (first, second) in forbidden:
                raise AssertionError(f"{case.name}: original H3 transition violated")
    return receipt["paid_cents"]


def iso_assignments(receipt):
    return [
        Assignment(Cell(datetime.fromisoformat(stamp), site, role), worker)
        for worker, site, role, stamp in receipt.get("assignments", [])
    ]


def norm_cost(case, row):
    # Exact affine transformation because the objective uses a fixed number of assignments.
    return (case.workers[row.worker].wage_cents - 1700) // 25


def cents(normalized, total):
    return None if normalized is None else 1700 * total + 25 * float(normalized)


def cp_h3(case, shift_types, forbidden, relaxed):
    started = perf_counter()
    model = cp_model.CpModel()
    choices = options(case)
    decision = {row: model.new_bool_var(f"n{j}") for j, row in enumerate(
        row for cell, rows in choices.items() if case.cells[cell] for row in rows
    )}
    groups = defaultdict(list)
    daily = defaultdict(list)
    for row in decision:
        groups[row.worker, row.cell.start].append(decision[row])
        daily[row.worker, row.cell.start.date()].append(decision[row])
    for variables in daily.values():
        model.add_at_most_one(variables)
    for cell, need in case.cells.items():
        if need:
            model.add(sum(decision[row] for row in choices[cell]) == need)
    idx = {shift_id: k for k, shift_id in enumerate(shift_types)}
    for worker in case.workers:
        for day in range(6):
            today = START + timedelta(days=day)
            for first, second in forbidden:
                pair = groups[worker, today + idx[first] * HOUR] + groups[
                    worker, today + timedelta(days=1) + idx[second] * HOUR
                ]
                if pair:
                    model.add_at_most_one(pair)
    # Daily objectives of the H1/H2/H4 optimum are exact independent relaxation floors.
    for day in {row.cell.start.date() for row in relaxed}:
        floor = sum(norm_cost(case, row) for row in relaxed if row.cell.start.date() == day)
        day_cost = sum(norm_cost(case, row) * x for row, x in decision.items() if row.cell.start.date() == day)
        model.add(day_cost >= floor)
    warm = set(relaxed)
    for row, x in decision.items():
        model.add_hint(x, int(row in warm))
    model.minimize(sum(norm_cost(case, row) * x for row, x in decision.items()))
    solver = cp_model.CpSolver()
    solver.parameters.num_search_workers = 1
    solver.parameters.random_seed = 0
    solver.parameters.max_time_in_seconds = LIMIT_SECONDS
    state = solver.solve(model)
    solution = None
    if state in (cp_model.OPTIMAL, cp_model.FEASIBLE):
        result = [row for row, x in decision.items() if solver.value(x)]
        solution = verify(case, result, shift_types, forbidden)
        assert solution == cents(solver.objective_value, sum(case.cells.values()))
    return {
        "status": solver.status_name(state).lower(),
        "paid_cents": solution,
        "bound_cents": cents(solver.best_objective_bound, sum(case.cells.values())) if solution is not None else None,
        "observed_ms": round(1000 * (perf_counter() - started), 3),
    }


def milp_h3(case, shift_types, forbidden):
    started = perf_counter()
    candidates = sorted(row for cell, rows in options(case).items() if case.cells[cell] for row in rows)
    lower, upper, coords, indices = [], [], [], []

    def add(cols, lo, hi):
        lower.append(lo)
        upper.append(hi)
        coords.extend([len(lower) - 1] * len(cols))
        indices.extend(cols)

    day_cells = defaultdict(list)
    assign_cells = defaultdict(list)
    for col, row in enumerate(candidates):
        day_cells[row.worker, row.cell.start.date()].append(col)
        assign_cells[row.cell].append(col)
    for group in day_cells.values():
        add(group, 0, 1)
    for cell, need in case.cells.items():
        if need:
            add(assign_cells[cell], need, need)
    for (worker, day), day_columns in day_cells.items():
        tomorrow = day + timedelta(days=1)
        next_cols = day_cells.get((worker, tomorrow), ())
        for first in day_columns:
            slot1 = shift_types[(candidates[first].cell.start.hour - START.hour)]
            for second in next_cols:
                slot2 = shift_types[(candidates[second].cell.start.hour - START.hour)]
                if (slot1, slot2) in forbidden:
                    add([first, second], 0, 1)
    matrix = coo_array((np.ones(len(indices)), (coords, indices)), shape=(len(lower), len(candidates))).tocsc()
    fit = milp([norm_cost(case, row) for row in candidates], integrality=np.ones(len(candidates)),
               bounds=Bounds(0, 1), constraints=LinearConstraint(matrix, lower, upper),
               options={"time_limit": LIMIT_SECONDS, "mip_rel_gap": 0.0})
    solution = None
    if fit.x is not None:
        result = [row for row, x in zip(candidates, fit.x, strict=True) if x > 0.5]
        solution = verify(case, result, shift_types, forbidden)
        assert abs(solution - cents(fit.fun, sum(case.cells.values()))) < 1e-6
    statuses = {0: "optimal", 1: "time_limit", 2: "infeasible"}
    return {
        "status": statuses.get(fit.status, "solver_error"),
        "paid_cents": solution,
        "bound_cents": cents(getattr(fit, "mip_dual_bound", None), sum(case.cells.values())) if solution is not None else None,
        "observed_ms": round(1000 * (perf_counter() - started), 3),
    }


def run_case(case, histories, contracts):
    product = production(case, "wage")
    flow = exact_flow(case)
    old = histories[case.name]["runs"]
    assert product["status"] == flow["status"] == old["product_wage"]["status"] == "optimal"
    assert product["paid_cents"] == flow["paid_cents"] == old["product_wage"]["paid_cents"]
    assert all(case.workers[name].wage_cents == 1700 + 25 * i for i, name in enumerate(case.workers))
    shift_types, forbidden = contracts[case.name.split("/")[0]]
    relaxation = iso_assignments(flow)
    try:
        verify(case, relaxation, shift_types, forbidden)
    except AssertionError:
        prior_flow_obeys_h3 = False
    else:
        prior_flow_obeys_h3 = True
    cp = cp_h3(case, shift_types, forbidden, relaxation)
    mip = milp_h3(case, shift_types, forbidden)
    for result in (cp, mip):
        if result["paid_cents"] is not None:
            assert result["paid_cents"] >= flow["paid_cents"]
    valid = [r["paid_cents"] for r in (cp, mip) if r["paid_cents"] is not None]
    h3_matches_flow_bound = bool(valid and min(valid) == flow["paid_cents"])
    jointly_optimal = cp["status"] == mip["status"] == "optimal" and cp["paid_cents"] == mip["paid_cents"]
    jointly_infeasible = cp["status"] == mip["status"] == "infeasible"
    if all(r["status"] in ("optimal", "infeasible") for r in (cp, mip)):
        assert jointly_optimal or jointly_infeasible
    bound = max(r["bound_cents"] or flow["paid_cents"] for r in (cp, mip))
    return {
        "case_id": case.name, "restricted_cents": flow["paid_cents"],
        "historical_cp_sat_status": old["cp_sat_wage"]["status"],
        "historical_cp_sat_matches_flow_cost": old["cp_sat_wage"].get("paid_cents") == flow["paid_cents"],
        "prior_flow_obeys_h3": prior_flow_obeys_h3,
        "restricted_product_ms": product["elapsed_ms"], "restricted_flow_ms": flow["elapsed_ms"],
        "h3_cp_sat": cp, "h3_milp": mip,
        "h3_equal_relaxation_proof": h3_matches_flow_bound,
        "matched_h3_optimal": jointly_optimal, "matched_h3_infeasible": jointly_infeasible,
        "h3_best_incumbent_cents": min(valid, default=None),
        "h3_best_bound_cents": bound,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--archive", required=True, type=Path)
    parser.add_argument("--history", required=True, type=Path)
    parser.add_argument("--out", required=True, type=Path)
    args = parser.parse_args()
    started = perf_counter()
    old = {row["id"]: row for row in map(json.loads, args.history.read_text().splitlines())}
    contracts = read_transitions(args.archive)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    rows = []
    with args.out.with_suffix(".jsonl").open("x") as ledger:
        for case in cases(args.archive):
            row = run_case(case, old, contracts)
            rows.append(row)
            print(json.dumps(row), file=ledger, flush=True)
    assert len(rows) == len(old) == 30
    summary = {
        "archive_sha256": SOURCE_SHA256,
        "protocol_sha256": sha256(PROTOCOL.read_bytes()).hexdigest(),
        "source_sha256": sha256(Path(__file__).read_bytes()).hexdigest(),
        "seconds": perf_counter() - started,
        "cases": len(rows),
        "restricted_three_way_matches": len(rows),
        "historical_timeouts_with_verified_restricted_cost": sum(
            r["historical_cp_sat_status"] == "unverified" and r["historical_cp_sat_matches_flow_cost"] for r in rows
        ),
        "h3_cp_sat_statuses": Counter(r["h3_cp_sat"]["status"] for r in rows),
        "h3_milp_statuses": Counter(r["h3_milp"]["status"] for r in rows),
        "h3_both_proven_optimal": sum(r["matched_h3_optimal"] for r in rows),
        "h3_both_proven_infeasible": sum(r["matched_h3_infeasible"] for r in rows),
        "h3_verified_incumbent_matching_relaxation": sum(r["h3_equal_relaxation_proof"] for r in rows),
        "old_flow_solutions_violating_h3": sum(not r["prior_flow_obeys_h3"] for r in rows),
        "rows": rows,
    }
    args.out.write_text(json.dumps(summary, indent=2) + "\n")
    print(json.dumps({k: v for k, v in summary.items() if k != "rows"}))


if __name__ == "__main__":
    main()
