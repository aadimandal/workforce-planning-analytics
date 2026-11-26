"""Diagnose severe held-event floors by relaxing the hard cap in a separate exact enumeration."""
from __future__ import annotations

import argparse
from dataclasses import asdict, replace
import json
from itertools import product
from pathlib import Path

from examples.edelman_breakthrough_repair_robust import HELD, SEVERE, fixture
from examples.edelman_grand_robust import active_cost, early_options, shortfall


def critical_event(design, event, prior):
    available = [(-1, *sorted(set(w.cells))) if allowed else (-1,)
                 for w, allowed in zip(design.late, event.available)]
    uncapped = replace(design, cap=1_000_000, scored=())
    outcomes = [
        (shortfall(event.demand, early + late),
         active_cost(uncapped.early, early) + active_cost(uncapped.late, late) + uncapped.cancellation)
        for early in early_options(uncapped) for late in product(*available)
    ]
    assert all(paid < uncapped.cap for _, paid in outcomes)
    eligible = [outcome for outcome in outcomes if outcome[1] <= design.cap]
    assert min(eligible) == tuple(prior["perfect_hindsight_cap"][:2])
    threshold = min((pay for gap, pay in outcomes if gap < SEVERE), default=None)
    uncapped_optimum = min(outcomes)
    return {
        "event": asdict(event), "hard_cap_cents": design.cap,
        "best_under_cap": min(eligible), "best_without_cap": uncapped_optimum,
        "hindsight_wage_threshold_to_avoid_severe_cents": threshold,
        "extra_cents_to_avoid_severe": None if threshold is None else threshold - design.cap,
        "qualification_or_availability_keeps_severe_even_without_cap": threshold is None,
        "exact_candidate_schedules_examined": len(outcomes),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--receipt", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    receipt = json.loads(args.receipt.read_text())
    designs = tuple(fixture(*HELD))
    assert len(receipt["rows"]) == len(designs)
    rows = []
    for design, raw in zip(designs, receipt["rows"]):
        assert design.identity == raw["roster"] and design.cap == raw["cap_cents"]
        for index, (event, observed) in enumerate(zip(design.scored, raw["events"])):
            assert list(event.demand) == observed["event"]["demand"]
            assert list(event.available) == observed["event"]["available"]
            values = observed["values"]
            if values["perfect_hindsight_cap"][0] >= SEVERE:
                rows.append({"roster": design.identity, "event_index": index,
                             **critical_event(design, event, values)})
            assert values["perfect_hindsight_cap"][0] <= values["expected_adaptive"][0]
    result = {
        "mode": "posthoc diagnostic of held minimum shortage events",
        "fixture_sha256": receipt["fixture_sha256"],
        "severe_under_best_cap_constrained_hindsight": len(rows),
        "severe_without_cap": sum(row["qualification_or_availability_keeps_severe_even_without_cap"] for row in rows),
        "rows": rows,
    }
    args.out.write_text(json.dumps(result, indent=2) + "\n")


if __name__ == "__main__":
    main()
