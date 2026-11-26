"""Compare named repair baselines and employee-centric policies on a frozen cohort."""
from __future__ import annotations

import argparse
from collections import Counter, defaultdict
from dataclasses import replace
from hashlib import sha256
from itertools import product
import json
from math import ceil
from pathlib import Path
from random import Random
from statistics import mean, median
import sys
from time import perf_counter

import numpy as np

from examples import edelman_research_adaptive as adaptive
from examples import edelman_grand_robust_disruption as earlier

PROTOCOL = Path(__file__).resolve().parents[1] / "reports/edelman-breakthrough/operations-protocol.md"
DEV = (177, 178)
HELD = tuple(range(196, 214))
SHOCKS = (*earlier.SHOCKS, "simultaneous_capacity")
ROSTERS = (
    (8, 1, 3, 1, 1, 1100, False), (9, 1, 4, 2, 1, 1550, True),
    (10, 1, 5, 2, 2, 3000, False), (12, 2, 3, 1, 1, 1200, True),
    (13, 2, 4, 2, 1, 2700, False), (14, 2, 5, 2, 2, 4300, True),
    (15, 2, 6, 2, 1, 2700, False), (16, 2, 4, 2, 2, 6200, True),
    (17, 2, 5, 1, 1, 4400, False), (18, 3, 3, 1, 1, 1900, True),
    (19, 3, 4, 2, 2, 6700, False), (20, 3, 5, 2, 1, 4400, True),
    (21, 3, 6, 2, 2, 8800, False), (22, 2, 6, 2, 2, 9900, True),
    (23, 3, 4, 2, 1, 2700, False), (24, 3, 5, 2, 2, 7800, True),
    (24, 2, 4, 1, 1, 3800, False), (24, 3, 6, 2, 2, 7200, True),
)
PRODUCT_SECONDS = 6
INDEPENDENT_SECONDS = 4
BOOTSTRAP_SEED = 948110
BOOTSTRAP_DRAWS = 1500

ASSIGNMENT = adaptive.Assignment
CELL = adaptive.Cell


def simultaneous_capacity(base):
    cells = dict(base.cells)
    anchor = sorted(base.prior - base.locked)[len(base.prior - base.locked) // 2]
    rivals = sorted(cell for cell in cells if cell.start == anchor.cell.start and cell != anchor.cell)
    neighbor = next((cell for cell in rivals if cell.site != anchor.cell.site), rivals[0])
    cells[anchor.cell] += 1
    cells[neighbor] += 1
    unavailable = {row for row in sorted(base.available)
                   if row[1] == neighbor.site and row[2] == neighbor.start and
                   (neighbor.site, neighbor.role) in base.workers[row[0]].roles}
    protected = {(row.worker, row.cell.site, row.cell.start) for row in base.locked}
    candidates = sorted(unavailable - protected)
    available = base.available - set(candidates[::3])
    return replace(base, name=f"{base.name}-simultaneous_capacity", cells=cells, available=available)


def cohort(ids):
    for roster_id, profile in zip(ids, ROSTERS):
        base = adaptive.describe(roster_id, *profile)
        for label, shock in enumerate(SHOCKS):
            case = (simultaneous_capacity(base) if shock == "simultaneous_capacity"
                    else earlier.shock(base, roster_id, label, shock))
            yield roster_id, shock, case


def independently_eligible(case):
    return {
        ASSIGNMENT(cell, worker)
        for cell, demand in case.cells.items() if demand > 0
        for worker, profile in case.workers.items()
        if (cell.site, cell.role) in profile.roles and (worker, cell.site, cell.start) in case.available
    }


def disruption(prior, present):
    added, removed = present - prior, prior - present
    swap_keys = set(row.cell for row in added) & set(row.cell for row in removed)
    adds_in_cell = Counter(row.cell for row in added)
    drops_in_cell = Counter(row.cell for row in removed)
    old, new = ({(row.worker, row.cell.start): row.cell for row in side} for side in (removed, added))
    common = old.keys() & new.keys()
    paid_added = Counter((row.worker, row.cell.start.date()) for row in added)
    paid_removed = Counter((row.worker, row.cell.start.date()) for row in removed)
    return {
        "affected_workers": len({row.worker for row in added | removed}),
        "additions": len(added), "removals": len(removed),
        "same_cell_replacements": sum(min(adds_in_cell[slot], drops_in_cell[slot]) for slot in swap_keys),
        "same_start_role_changes": sum(old[key].role != new[key].role for key in common),
        "same_start_site_changes": sum(old[key].site != new[key].site for key in common),
        "worker_day_hours_changed": sum(abs(paid_added[key] - paid_removed[key])
                                         for key in paid_added.keys() | paid_removed.keys()),
    }


def with_worker_metrics(case, receipt):
    if "assignments" in receipt:
        from datetime import datetime

        selected = {ASSIGNMENT(CELL(datetime.fromisoformat(start), site, role), worker)
                    for worker, site, role, start in receipt["assignments"]}
        receipt.update(disruption(case.prior, selected))
    return receipt


def retain_without_repair(case):
    started = perf_counter()
    try:
        verified = adaptive.finish(case, "verified_feasible", started, sorted(case.prior))
        return with_worker_metrics(case, verified)
    except AssertionError as issue:
        eligible = independently_eligible(case)
        attended = case.prior & eligible
        remaining = Counter(row.cell for row in attended)
        return adaptive.finish(case, "unchanged_invalid", started, reason=str(issue),
                               projected_uncovered_worker_hours=sum(max(0, need - remaining[cell])
                                                                    for cell, need in case.cells.items()),
                               projected_pay_cents=case.obligation + sum(case.workers[row.worker].wage_cents
                                                                         for row in attended))


def production(case, inputs, *, cost_first, ceiling=None):
    grid, roster, reference = inputs
    start = perf_counter()
    output = adaptive.solve_named(
        grid, roster, adaptive.ShiftConstraints(60, 1, 1, 60), budget_cents=case.budget,
        repair_reference=reference, outstanding_wage_cent_minutes=case.obligation * 60,
        cost_first=cost_first, maximum_wage_cent_minutes=None if ceiling is None else ceiling * 60,
        solve_deadline=start + PRODUCT_SECONDS,
    )
    status = output["solver_status"]
    if status != "optimal":
        return adaptive.finish(case, status, start, reason=output.get("code", output["status"]))
    records = output["shifts"].itertuples(index=False)
    selected = []
    for row in records:
        assert row.paid_minutes == 60 and row.coverage_start == row.shift_start
        assert row.coverage_end == row.shift_end == row.shift_start + adaptive.HOUR
        selected.append(ASSIGNMENT(CELL(row.coverage_start, row.location_id, row.role_id), row.worker_id))
    receipt = adaptive.finish(case, status, start, selected, candidates=output["candidate_count"], gap=0)
    assert receipt["paid_cents"] * 60 == output["budget"]["total_wage_cent_minutes"]
    assert receipt["uncovered_worker_hours"] == output["uncovered_worker_slots"]
    assert receipt["changes"] == output["repair"]["changed_assignments"]
    assert ceiling is None or receipt["paid_cents"] <= ceiling
    return with_worker_metrics(case, receipt)


def cp_policy(case, objectives, *, ceiling=None, gap_limit=None, edit_limit=None, retain_minimum=None):
    start = perf_counter()
    cp = adaptive.cp_model
    model = cp.CpModel()
    eligible = sorted(independently_eligible(case))
    x = {row: model.new_bool_var(f"assign_{index}") for index, row in enumerate(eligible)}
    if case.locked - x.keys():
        return adaptive.finish(case, "infeasible", start, reason="protected_assignment_has_no_choice")
    for row in case.locked:
        model.add(x[row] == 1)

    time, day, week, cell, changed = (defaultdict(list) for _ in range(5))
    for row, decision in x.items():
        worker, slot = row.worker, row.cell
        time[worker, slot.start].append(decision)
        day[worker, slot.start.date()].append(decision)
        week[worker, adaptive.week(slot.start)].append(decision)
        cell[slot].append(decision)
        if row not in case.prior:
            changed[worker].append(decision)
    for row in sorted(case.prior):
        changed[row.worker].append(1 - x[row] if row in x else 1)
    for choices in time.values():
        model.add(sum(choices) <= 1)
    for (worker, _), choices in day.items():
        model.add(sum(choices) <= case.workers[worker].daily)
    for (worker, _), choices in week.items():
        model.add(sum(choices) <= case.workers[worker].weekly)
    losses = []
    for slot, demand in case.cells.items():
        loss = model.new_int_var(0, demand if case.allow_shortage else 0, f"loss_{len(losses)}")
        losses.append(loss)
        model.add(sum(cell[slot]) + loss == demand)
    shortage = sum(losses)
    affected = []
    if "affected_workers" in objectives:
        for worker, flags in sorted(changed.items()):
            indicator = model.new_bool_var(f"worker_affected_{worker}")
            model.add_max_equality(indicator, flags)
            affected.append(indicator)
    edit = len(case.prior) + sum((-1 if row in case.prior else 1) * decision
                                 for row, decision in x.items())
    pay = case.obligation + sum(case.workers[row.worker].wage_cents * decision for row, decision in x.items())
    limit = min(case.budget, ceiling) if ceiling is not None else case.budget
    model.add(pay <= limit)
    if gap_limit is not None:
        model.add(shortage <= gap_limit)
    if edit_limit is not None:
        model.add(edit <= edit_limit)
    if retain_minimum is not None:
        model.add(sum(decision for row, decision in x.items() if row in case.prior) >= retain_minimum)

    demand = sum(case.cells.values())
    expressions = {
        "uncovered_worker_hours": (shortage, demand), "changes": (edit, demand + len(case.prior)),
        "affected_workers": (sum(affected), len(case.workers)), "paid_cents": (pay, limit),
    }
    objective, scale = 0, 1
    for key in reversed(objectives):
        expression, bound = expressions[key]
        objective += expression * scale
        scale *= bound + 1
    assert scale < 2 ** 53
    model.minimize(objective)

    solver = cp.CpSolver()
    solver.parameters.num_search_workers = 1
    solver.parameters.random_seed = 0
    solver.parameters.max_time_in_seconds = INDEPENDENT_SECONDS
    status = solver.solve(model)
    if status not in (cp.OPTIMAL, cp.FEASIBLE):
        details = {"cp_status": solver.status_name(status)}
        return adaptive.finish(case, "infeasible" if status == cp.INFEASIBLE else "unverified", start, **details)
    rows = [row for row, decision in x.items() if solver.value(decision)]
    receipt = adaptive.finish(case, "optimal" if status == cp.OPTIMAL else "unverified", start, rows,
                              candidates=len(x), objective=round(solver.objective_value),
                              lower_bound=solver.best_objective_bound)
    receipt = with_worker_metrics(case, receipt)
    assert receipt["paid_cents"] <= limit
    if gap_limit is not None:
        assert receipt["uncovered_worker_hours"] <= gap_limit
    if edit_limit is not None:
        assert receipt["changes"] <= edit_limit
    if retain_minimum is not None:
        assert receipt["retained"] >= retain_minimum
    return receipt


WAGE = ("uncovered_worker_hours", "paid_cents", "changes")
EDITS = ("uncovered_worker_hours", "changes", "paid_cents")
PEOPLE = ("uncovered_worker_hours", "affected_workers", "changes", "paid_cents")


def agreement(first, second, metrics):
    if first["status"] == second["status"] == "optimal":
        return "agreed_optimum" if all(first[k] == second[k] for k in metrics) else "disagreed"
    impossible = {"infeasible", "budget_infeasible", "assignment_limit_infeasible"}
    if first["status"] in impossible and second["status"] in impossible:
        return "agreed_infeasible"
    if (first["status"] in impossible | {"optimal"} and second["status"] in impossible | {"optimal"}):
        return "disagreed"
    return "unresolved"


def conflict(case, baseline):
    if baseline["status"] not in ("infeasible", "budget_infeasible"):
        return {}
    eligible = independently_eligible(case)
    absent = case.locked - eligible
    if absent:
        # Projection onto a single assignment: fixing 0 and 1 is contradictory,
        # while removing either fact leaves that one Boolean satisfiable.
        return {"type": "protected_unavailable", "projected_boolean_constraints": [0, 1],
                "assignment": [min(absent).worker, min(absent).cell.start.isoformat(),
                               min(absent).cell.site, min(absent).cell.role]}
    counts = Counter(row.cell for row in eligible)
    scarce = [(cell, needed, counts[cell]) for cell, needed in case.cells.items() if needed > counts[cell]]
    if scarce and not case.allow_shortage:
        return {"type": "optimistic_cell_capacity", "cells": [
            [cell.start.isoformat(), cell.site, cell.role, needed, bound] for cell, needed, bound in sorted(scarce)
        ]}
    raised = cp_policy(replace(case, budget=1_000_000), WAGE)
    if raised["status"] == "optimal" and raised["paid_cents"] > case.budget:
        return {"type": "cap_increase_witness", "minimum_cents": raised["paid_cents"],
                "increase_cents": raised["paid_cents"] - case.budget,
                "covered_after_increase": sum(case.cells.values()) - raised["uncovered_worker_hours"],
                "independent": raised}
    return {"type": "no_isolated_witness", "diagnostic_status": raised["status"]}


def score(roster_id, shock, case):
    inputs = adaptive.production_inputs(case)
    policies = {
        "unchanged": retain_without_repair(case), "greedy": with_worker_metrics(case, adaptive.greedy(case)),
        "stable_wage": production(case, inputs, cost_first=True),
        "minimum_edits": production(case, inputs, cost_first=False),
    }
    independent = {"stable_wage": cp_policy(case, WAGE), "minimum_edits": cp_policy(case, EDITS)}
    checks = {name: agreement(policies[name], other, WAGE) for name, other in independent.items()}
    baseline = policies["stable_wage"]
    if baseline["status"] == "optimal":
        wage = baseline["paid_cents"]
        ceiling = min(case.budget, wage * 102 // 100)
        gap_limit = baseline["uncovered_worker_hours"]
        policies["allowance_edits"] = production(case, inputs, cost_first=False, ceiling=ceiling)
        policies["allowance_workers"] = cp_policy(case, PEOPLE, ceiling=ceiling, gap_limit=gap_limit)
        if policies["allowance_edits"]["status"] == "optimal":
            assert policies["allowance_edits"]["uncovered_worker_hours"] == gap_limit
        policies["preserve_95"] = cp_policy(case, WAGE, gap_limit=gap_limit,
                                           retain_minimum=(95 * len(case.prior) + 99) // 100)
        policies["avoid_ten"] = (cp_policy(case, WAGE, gap_limit=gap_limit, edit_limit=baseline["changes"] - 10)
                                  if baseline["changes"] >= 10 else {"status": "inapplicable"})
    return {
        "id": case.name, "roster": roster_id, "shock": shock, "prior_assignments": len(case.prior),
        "requested_hours": sum(case.cells.values()), "protected": len(case.locked),
        "workers": len(case.workers), "cap_cents": case.budget, "cancellation_cents": case.obligation,
        "shortage_authorized": case.allow_shortage, "policies": policies, "independent": independent,
        "cross_check": checks, "conflict": conflict(case, baseline),
    }


def pair_rows(rows, first, second, allowed_status=None):
    accepted = allowed_status or {"optimal", "verified_feasible"}
    for row in rows:
        before = row["policies"].get(first, {})
        after = row["policies"].get(second, {})
        if before.get("status") in accepted and after.get("status") in accepted:
            yield row["roster"], before, after


def distribution(values):
    if not values:
        return None
    quantiles = np.quantile(values, [0, .1, .25, .5, .75, .9, 1], method="linear").tolist()
    return {"quantiles_min_p10_q1_median_q3_p90_max": quantiles, "mean": mean(values)}


def bootstrap(grouped, summarize_value=median):
    rng = Random(BOOTSTRAP_SEED)
    keys = sorted(grouped)
    if not keys:
        return None
    sampled = [summarize_value([value for key in rng.choices(keys, k=len(keys)) for value in grouped[key]])
               for _ in range(BOOTSTRAP_DRAWS)]
    return np.quantile(sampled, [.025, .975], method="linear").tolist()


def paired(rows, first, second, *, intervals=False):
    all_pairs = list(pair_rows(rows, first, second))
    same = [(roster, a, b) for roster, a, b in all_pairs
            if a["uncovered_worker_hours"] == b["uncovered_worker_hours"]]
    result = {
        "pairs": len(all_pairs), "same_coverage": len(same),
        "coverage_improves": sum(a["uncovered_worker_hours"] > b["uncovered_worker_hours"] for _, a, b in all_pairs),
        "coverage_worsens": sum(a["uncovered_worker_hours"] < b["uncovered_worker_hours"] for _, a, b in all_pairs),
        "edit_improves_at_most_2500_more_cents": sum(a["changes"] - b["changes"] >= 10 and
                                                    b["paid_cents"] - a["paid_cents"] <= 2500 for _, a, b in same),
        "fewer_workers_more_edits": sum(b["affected_workers"] < a["affected_workers"] and
                                        b["changes"] > a["changes"] for _, a, b in same),
        "cents_per_avoided_edit": distribution([(b["paid_cents"] - a["paid_cents"]) / (a["changes"] - b["changes"])
                                                 for _, a, b in same if b["changes"] < a["changes"]]),
    }
    for key in ("paid_cents", "changes", "affected_workers"):
        delta = [b[key] - a[key] for _, a, b in same]
        result[key] = {"distribution": distribution(delta), "less": sum(x < 0 for x in delta),
                       "same": delta.count(0), "more": sum(x > 0 for x in delta)}
        if intervals:
            cluster = defaultdict(list)
            for roster, a, b in same:
                cluster[roster].append(b[key] - a[key])
            result[key]["roster_bootstrap_95_median_delta"] = bootstrap(cluster)
    return result


def summarize(rows):
    names = sorted({name for row in rows for name in row["policies"]})
    summary = {}
    for name in names:
        policies = [row["policies"][name] for row in rows if name in row["policies"]]
        legal = [row for row in policies if row["status"] in ("optimal", "verified_feasible")]
        summary[name] = {
            "statuses": dict(Counter(row["status"] for row in policies)),
            "full_coverage": sum(row["uncovered_worker_hours"] == 0 for row in legal),
            "severe_shortage": sum(row["uncovered_worker_hours"] >= 3 for row in legal),
            "paid_cents": distribution([row["paid_cents"] for row in legal]),
            "edits": distribution([row["changes"] for row in legal]),
            "workers": distribution([row["affected_workers"] for row in legal]),
            "runtime_ms": distribution([row["elapsed_ms"] for row in policies if "elapsed_ms" in row]),
        }
    baseline = "stable_wage"
    return {
        "policies": summary,
        "paired_from_stable_wage": {name: paired(rows, baseline, name, intervals=name.startswith("allowance"))
                                    for name in names if name != baseline},
        "workers_vs_edits_same_cap": paired(rows, "allowance_edits", "allowance_workers", intervals=True),
        "repair_shocks": {shock: paired([row for row in rows if row["shock"] == shock], baseline, "allowance_edits")
                          for shock in SHOCKS},
        "roster_sizes": {size: paired([row for row in rows if lo <= row["workers"] <= hi], baseline, "allowance_edits")
                         for size, lo, hi in (("8–14", 8, 14), ("15–19", 15, 19), ("20–24", 20, 24))},
        "independent": {name: dict(Counter(row["cross_check"][name] for row in rows))
                         for name in (baseline, "minimum_edits")},
        "conflict_types": dict(Counter(row["conflict"]["type"] for row in rows if row["conflict"])),
    }


def exhaustive_cases():
    rng = Random(112465)
    for index in range(18):
        slots = [CELL(adaptive.START + adaptive.HOUR * period, f"s{site}", "service")
                 for period in range(2) for site in range(1 + (index % 3 == 0))]
        workers = {str(i): adaptive.Worker(rng.randrange(1500, 2500, 15),
                   frozenset((slot.site, slot.role) for slot in slots), 1 + (i % 2), 2)
                   for i in range(3)}
        availability = frozenset((worker, slot.site, slot.start) for worker in workers for slot in slots
                                 if rng.randrange(6) or worker == "0")
        counts = {slot: 1 for slot in slots}
        prior = frozenset({ASSIGNMENT(slots[0], "0"), ASSIGNMENT(slots[-1], "1")})
        locked = frozenset({ASSIGNMENT(slots[0], "0")}) if index % 2 == 0 else frozenset()
        yield adaptive.Case(f"enum-{index}", counts, workers, availability, prior, locked,
                            4000 + 700 * (index % 5), index * 21, bool(index % 2))


def exhaustive(case):
    # Expand the binary space directly, separately from the optimizer variables.
    options = sorted(independently_eligible(case))
    accepted = []
    for mask in product((0, 1), repeat=len(options)):
        solution = [row for included, row in zip(mask, options) if included]
        try:
            values = adaptive.inspect(case, solution)
        except AssertionError:
            continue
        values.update(disruption(case.prior, set(solution)))
        accepted.append(values)
    comparisons = []
    for objective in (WAGE, EDITS, PEOPLE):
        expected = min((tuple(row[key] for key in objective) for row in accepted), default=None)
        actual = cp_policy(case, objective)
        observed = tuple(actual[key] for key in objective) if actual["status"] == "optimal" else None
        assert actual["status"] in ("optimal", "infeasible") and observed == expected, (case.name, objective)
        comparisons.append({"objective": objective, "value": observed, "status": actual["status"]})
    # Vary both epsilon limits. An edit bound alone suppresses cheaper
    # Pareto points with more authorized shortage.
    points = []
    wage_first = ("paid_cents", "changes", "uncovered_worker_hours")
    maximum_shortage = sum(case.cells.values()) if case.allow_shortage else 0
    maximum_edits = len(case.prior) + sum(case.cells.values())
    for gap_limit, edit_limit in product(range(maximum_shortage + 1), range(maximum_edits + 1)):
        pool = [row for row in accepted if row["changes"] <= edit_limit and row["uncovered_worker_hours"] <= gap_limit]
        expected_row = min(pool, key=lambda row: tuple(row[key] for key in wage_first), default=None)
        expected = tuple(expected_row[key] for key in WAGE) if expected_row is not None else None
        actual = cp_policy(case, wage_first, gap_limit=gap_limit, edit_limit=edit_limit)
        observed = tuple(actual[key] for key in WAGE) if actual["status"] == "optimal" else None
        assert actual["status"] in ("optimal", "infeasible") and observed == expected, (case.name, gap_limit, edit_limit)
        points.append({"maximum_shortage": gap_limit, "maximum_edits": edit_limit, "result": observed})
    values = {tuple(row[key] for key in WAGE) for row in accepted}
    frontier = sorted(value for value in values if not any(
        other != value and all(first <= second for first, second in zip(other, value)) for other in values
    ))
    for point in frontier:
        assert point in {tuple(row["result"]) for row in points if row["result"] is not None}
    return {"case": case.name, "assignment_subsets": 2 ** len(options), "feasible": len(accepted),
            "checks": comparisons, "epsilon_points": points, "complete_frontier": frontier}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--mode", required=True, choices=("manifest", "development", "held", "exhaustive"))
    parser.add_argument("--out", required=True, type=Path)
    args = parser.parse_args()
    start = perf_counter()
    protocols = sha256(PROTOCOL.read_bytes()).hexdigest()
    dev, held = tuple(cohort(DEV)), tuple(cohort(HELD))
    manifest = {
        "development": [earlier.describe(case) for _, _, case in dev],
        "held": [earlier.describe(case) for _, _, case in held],
    }
    artifact = {"protocol_sha256": protocols, "fixture_sha256": sha256(json.dumps(
        manifest, default=str, sort_keys=True).encode()).hexdigest(), "mode": args.mode}
    if args.mode == "manifest":
        artifact["cases"] = manifest
    elif args.mode == "exhaustive":
        artifact["cases"] = [exhaustive(case) for case in exhaustive_cases()]
    else:
        inputs = dev if args.mode == "development" else held
        rows = []
        for number, triple in enumerate(inputs, 1):
            rows.append(score(*triple))
            if number % 10 == 0:
                print(f"Named repair {number}/{len(inputs)}", file=sys.stderr, flush=True)
        artifact["cases"] = rows
        artifact["summary"] = summarize(rows)
    artifact["elapsed_seconds"] = perf_counter() - start
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(artifact, indent=2, default=str) + "\n")


if __name__ == "__main__":
    main()
