"""Replay the frozen 180-shock stability cohort using the production scheduling engine."""
from __future__ import annotations

import argparse
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
from statistics import median
import sys
from time import monotonic, perf_counter

from examples import edelman_breakthrough_repair as frozen
from examples import edelman_research_adaptive as adaptive


ARCHIVE_SHA256 = "29410c7e81017ca6db884544c508bb0c44edfeeeade2359a293469333399c1ec"
FIXTURE_SHA256 = "66c4dfaf749b0404f837195a0bcefec9d04c972cfd3085cd132c346e9851c69f"
PROTOCOL_SHA256 = "3ded2fba67d92239933584c0146039ab5bd635b1e161205f9fe056064de518b2"


def production(case, inputs, seconds, *, worker_first=False, cost_first=False, ceiling=None, edit_limit=None):
    started = perf_counter()
    requirements, roster, reference = inputs
    result = adaptive.solve_named(
        requirements, roster, adaptive.ShiftConstraints(60, 1, 1, 60), budget_cents=case.budget,
        repair_reference=reference, outstanding_wage_cent_minutes=case.obligation * 60,
        maximum_wage_cent_minutes=None if ceiling is None else ceiling * 60,
        solve_deadline=monotonic() + seconds, worker_first=worker_first, cost_first=cost_first,
        maximum_assignment_edits=edit_limit,
    )
    status = result["solver_status"]
    if status != "optimal":
        return adaptive.finish(case, status, started, reason=result.get("code", result["status"]))
    selected = []
    for row in result["shifts"].itertuples(index=False):
        assert row.paid_minutes == 60 and row.coverage_start == row.shift_start
        assert row.coverage_end == row.shift_end == row.shift_start + adaptive.HOUR
        selected.append(frozen.ASSIGNMENT(frozen.CELL(row.coverage_start, row.location_id, row.role_id), row.worker_id))
    receipt = frozen.with_worker_metrics(case, adaptive.finish(case, status, started, selected,
                                                              candidates=result["candidate_count"]))
    assert receipt["paid_cents"] * 60 == result["budget"]["total_wage_cent_minutes"]
    assert receipt["changes"] == result["repair"]["changed_assignments"]
    assert receipt["retained"] == result["repair"]["preserved_assignments"]
    assert receipt["affected_workers"] == result["affected_employees"]
    assert receipt["uncovered_worker_hours"] == result["uncovered_worker_slots"]
    assert ceiling is None or receipt["paid_cents"] <= ceiling
    assert edit_limit is None or receipt["changes"] <= edit_limit
    return receipt


def summarize(rows):
    allowance, worker, ten_edit = [], [], []
    for row in rows:
        policies = row["policies"]
        base = policies["stable_wage"]
        edits = policies.get("allowance_edits", {})
        people = policies.get("allowance_workers", {})
        ten = policies.get("avoid_ten", {})
        if base["status"] != "optimal":
            continue
        if edits.get("status") == "optimal" and base["uncovered_worker_hours"] == edits["uncovered_worker_hours"]:
            allowance.append((base["changes"] - edits["changes"], edits["paid_cents"] - base["paid_cents"]))
            if people.get("status") == "optimal" and edits["uncovered_worker_hours"] == people["uncovered_worker_hours"]:
                worker.append((edits["affected_workers"] - people["affected_workers"], people["changes"] - edits["changes"]))
        if ten.get("status") == "optimal" and base["uncovered_worker_hours"] == ten["uncovered_worker_hours"]:
            ten_edit.append(ten["paid_cents"] - base["paid_cents"])
    names = ("stable_wage", "allowance_edits", "allowance_workers", "avoid_ten")
    statuses = {name: dict(Counter(row["policies"].get(name, {}).get("status", "inapplicable") for row in rows))
                for name in names}
    return {"cases": len(rows), "equal_coverage_wage_and_allowance": len(allowance),
            "avoids_ten_edits_at_most_25_dollars": sum(saved >= 10 and cost <= 2500 for saved, cost in allowance),
            "median_edits_avoided_at_two_percent": median([saved for saved, _ in allowance]) if allowance else None,
            "median_additional_pay_cents_at_two_percent": median([cost for _, cost in allowance]) if allowance else None,
            "exact_equal_coverage_ten_edit_quotes": len(ten_edit),
            "median_ten_edit_quote_cents": median(ten_edit) if ten_edit else None,
            "equal_coverage_edit_and_worker": len(worker),
            "worker_first_fewer_people_and_more_edits": sum(people > 0 and edits > 0 for people, edits in worker),
            "point_statuses": statuses}


def score(roster_id, shock, case, seconds, people_seconds):
    inputs = adaptive.production_inputs(case)
    stable = production(case, inputs, seconds, cost_first=True)
    rows = {"stable_wage": stable}
    if stable["status"] == "optimal":
        ceiling = min(case.budget, stable["paid_cents"] * 102 // 100)
        rows["allowance_edits"] = production(case, inputs, seconds, ceiling=ceiling)
        rows["allowance_workers"] = production(case, inputs, people_seconds, worker_first=True, ceiling=ceiling)
        if stable["changes"] >= 10:
            quote = production(case, inputs, seconds, cost_first=True, edit_limit=stable["changes"] - 10)
            if quote["status"] == "optimal" and quote["uncovered_worker_hours"] > stable["uncovered_worker_hours"]:
                # The lexicographic first objective proved that even the best
                # coverage under this edit limit misses the reference coverage.
                quote = {"status": "infeasible", "reason": "ten_edit_limit_requires_more_shortage",
                         "authorized_shortage_witness": quote}
            rows["avoid_ten"] = quote
    return {"id": case.name, "roster": roster_id, "shock": shock, "policies": rows}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--archive", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--seconds", type=float, default=6)
    parser.add_argument("--people-seconds", type=float, default=2)
    args = parser.parse_args()
    started = perf_counter()
    archive_bytes = args.archive.read_bytes()
    assert sha256(archive_bytes).hexdigest() == ARCHIVE_SHA256
    archive = json.loads(archive_bytes)
    assert archive["fixture_sha256"] == FIXTURE_SHA256
    assert sha256(frozen.PROTOCOL.read_bytes()).hexdigest() == archive["protocol_sha256"] == PROTOCOL_SHA256
    dev, held = tuple(frozen.cohort(frozen.DEV)), tuple(frozen.cohort(frozen.HELD))
    fixture = {label: [frozen.earlier.describe(case) for _, _, case in cases]
               for label, cases in (("development", dev), ("held", held))}
    assert sha256(json.dumps(fixture, default=str, sort_keys=True).encode()).hexdigest() == FIXTURE_SHA256
    historical = summarize(archive["cases"])
    assert (historical["cases"], historical["equal_coverage_wage_and_allowance"],
            historical["avoids_ten_edits_at_most_25_dollars"], historical["exact_equal_coverage_ten_edit_quotes"],
            historical["median_ten_edit_quote_cents"], historical["worker_first_fewer_people_and_more_edits"]
            ) == (180, 156, 71, 143, 902, 40)
    current = []
    agreements = {"stable_wage": Counter(), "allowance_edits": Counter(), "allowance_workers": Counter(),
                  "avoid_ten": Counter()}
    metrics = {"stable_wage": frozen.WAGE, "allowance_edits": frozen.EDITS,
               "allowance_workers": frozen.PEOPLE, "avoid_ten": frozen.WAGE}
    for index, ((roster, shock, case), prior) in enumerate(zip(held, archive["cases"], strict=True), 1):
        row = score(roster, shock, case, args.seconds, args.people_seconds)
        assert (row["id"], row["roster"], row["shock"]) == (prior["id"], prior["roster"], prior["shock"])
        for name, comparison in metrics.items():
            before, after = (source["policies"].get(name) for source in (prior, row))
            if before is None or after is None:
                continue
            agreement = frozen.agreement(before, after, comparison)
            agreements[name][agreement] += 1
            assert agreement != "disagreed", (case.name, name, before, after)
        current.append(row)
        if index % 10 == 0:
            print(f"Production stability replay {index}/{len(held)}", file=sys.stderr, flush=True)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps({"archive_sha256": ARCHIVE_SHA256, "fixture_sha256": FIXTURE_SHA256,
                                   "protocol_sha256": PROTOCOL_SHA256, "seconds": args.seconds,
                                   "people_seconds": args.people_seconds, "elapsed_seconds": perf_counter() - started,
                                   "archive_metrics": historical, "production_metrics": summarize(current),
                                   "agreements": {key: dict(counts) for key, counts in agreements.items()},
                                   "cases": current}, indent=2) + "\n")


if __name__ == "__main__":
    main()
