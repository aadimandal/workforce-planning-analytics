"""Rerun restricted INRC-II with an independently constructed exact integer network."""
import argparse
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
from statistics import median
from time import perf_counter

from examples.research_runtime_security import require_safe_research_runtime

require_safe_research_runtime()

from ortools.graph.python import min_cost_flow

from examples.edelman_research_adaptive import Assignment, finish, fingerprint
from examples.edelman_research_inrc2 import SOURCE_SHA256, cases


def exact_flow(case):
    started = perf_counter()
    flow = min_cost_flow.SimpleMinCostFlow()
    source, sink = 0, 1
    staff_dates = {}
    needs = {}
    assignment_arcs = {}
    dates = sorted({cell.start.date() for cell in case.cells})
    for name in case.workers:
        for day in dates:
            node = 2 + len(staff_dates)
            flow.add_arc_with_capacity_and_unit_cost(source, node, 1, 0)
            staff_dates[name, day] = node
    for cell, need in sorted(case.cells.items()):
        if need:
            node = 2 + len(staff_dates) + len(needs)
            flow.add_arc_with_capacity_and_unit_cost(node, sink, need, 0)
            needs[cell] = node
    for cell, node in needs.items():
        for name, worker in case.workers.items():
            if (cell.site, cell.role) not in worker.roles:
                continue
            arc = flow.add_arc_with_capacity_and_unit_cost(staff_dates[name, cell.start.date()], node, 1,
                                                          worker.wage_cents)
            assignment_arcs[arc] = Assignment(cell, name)
    total = sum(case.cells.values())
    flow.set_node_supply(source, total)
    flow.set_node_supply(sink, -total)
    status = flow.solve()
    if status != flow.OPTIMAL:
        return finish(case, "infeasible" if status == flow.INFEASIBLE else "unverified", started,
                      flow_status=status.name)
    rows = [row for arc, row in assignment_arcs.items() if flow.flow(arc) == 1]
    receipt = finish(case, "optimal", started, rows, flow_status=status.name)
    if receipt["paid_cents"] != flow.optimal_cost():
        raise AssertionError(f"Flow cost reconciliation failed for {case.name}")
    return receipt


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--archive", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    original = {}
    for line in (args.out / "inrc2-cases.jsonl").read_text(encoding="utf-8").splitlines():
        row = json.loads(line)
        original[row["id"]] = row["runs"]["product_wage"]
    results = []
    for case in cases(args.archive):
        result = exact_flow(case)
        expected = original[case.name]
        result["id"] = case.name
        result["agreement"] = expected["status"] == result["status"] and (
            result["status"] == "infeasible" or expected.get("paid_cents") == result.get("paid_cents"))
        results.append(result)
    if len(original) != len(results):
        raise ValueError("Expected the complete original run for the exact matched comparison.")
    protocol = Path(__file__).resolve().parents[1] / "reports/edelman-research-and-impact/inrc2-flow-followup-protocol.md"
    summary = {"source_sha256": SOURCE_SHA256, "original_cases": len(original), "environment": fingerprint(),
               "followup_protocol_sha256": sha256(protocol.read_bytes()).hexdigest(),
               "flow_statuses": dict(Counter(row["status"] for row in results)),
               "objective_and_status_agreement": dict(Counter(str(row["agreement"]) for row in results)),
               "observed_median_ms": median(row["elapsed_ms"] for row in results), "results": results}
    (args.out / "inrc2-flow-summary.json").write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
    print({key: value for key, value in summary.items() if key != "results"})


if __name__ == "__main__":
    main()
