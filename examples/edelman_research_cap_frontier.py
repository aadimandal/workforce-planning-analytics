"""Evaluate the existing exact roster repair policy under seven wage caps."""
import argparse
import json
from pathlib import Path
from time import perf_counter

from examples.benchmark_named_repair import ShiftConstraints, fixture, solve_named

CAPS_CENTS = (283203, 283204, 300000, 350000, 400000, 450000, 489784)
OUTSTANDING_CENT_MINUTES = 51000


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, required=True)
    output = parser.parse_args().out
    requirements, roster, prior, _ = fixture(60, 3, 28)
    rows = []
    for cap in CAPS_CENTS:
        started = perf_counter()
        result = solve_named(requirements, roster, ShiftConstraints(15, 1, 1, 15), budget_cents=cap,
                             repair_reference=prior, outstanding_wage_cent_minutes=OUTSTANDING_CENT_MINUTES)
        row = {"cap_cents": cap, "status": result["solver_status"],
               "elapsed_ms": round(1000 * (perf_counter() - started), 3)}
        if result["solver_status"] == "optimal":
            total = result["budget"]["total_wage_cent_minutes"]
            if total > cap * 60 or result["uncovered_worker_slots"] != 0:
                raise AssertionError(f"Cap or required coverage violated at {cap}")
            row.update(wage_cent_minutes=total, assignment_edits=result["repair"]["changed_assignments"],
                       uncovered_worker_intervals=result["uncovered_worker_slots"])
        else:
            row["minimum_budget_cents"] = result.get("budget", {}).get("minimum_budget_cents")
        rows.append(row)
    output.write_text(json.dumps(rows, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(rows, indent=2))


if __name__ == "__main__":
    main()
