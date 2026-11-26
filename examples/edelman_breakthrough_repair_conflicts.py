"""Exhaustive conflict witnesses and single-group counterfactuals for tiny fictional rosters."""
from __future__ import annotations

import argparse
from collections import Counter
from dataclasses import dataclass
from hashlib import sha256
from itertools import product
import json
from pathlib import Path


@dataclass(frozen=True)
class Fixture:
    key: str
    cells: tuple[tuple[int, str, str], ...]
    need: tuple[int, ...]
    wage: tuple[int, ...]
    budget: int
    daily: tuple[int, ...]
    qualified: frozenset[tuple[int, int]]
    available: frozenset[tuple[int, int]]
    protected: frozenset[tuple[int, int]] = frozenset()
    obligation: int = 0


def fixtures():
    single = ((8, "north", "desk"),)
    shared = frozenset({(0, 0), (0, 1)})
    same_time = (single[0], (8, "south", "support"))
    later = (single[0], (9, "north", "desk"))
    return (
        Fixture("protected_absence", single, (1,), (2300,), 6200, (1,), frozenset({(0, 0)}),
                frozenset(), frozenset({(0, 0)})),
        Fixture("availability_and_coverage", single, (1,), (2300,), 6200, (1,),
                frozenset({(0, 0)}), frozenset()),
        Fixture("qualification_and_coverage", single, (1,), (2300,), 6200, (1,),
                frozenset(), frozenset({(0, 0)})),
        Fixture("simultaneous_sites", same_time, (1, 1), (2300,), 6200, (2,), shared, shared),
        Fixture("paid_hour_limit", later, (1, 1), (2300,), 6200, (1,), shared, shared),
        Fixture("wages_plus_cancellation", single, (1,), (2300,), 3099, (1,),
                frozenset({(0, 0)}), frozenset({(0, 0)}), obligation=800),
    )


def alternatives(fixture):
    pairs = tuple(product(range(len(fixture.wage)), range(len(fixture.cells))))
    for bits in product((0, 1), repeat=len(pairs)):
        chosen = frozenset(pair for selected, pair in zip(bits, pairs) if selected)
        counts = Counter(cell for _, cell in chosen)
        at_time = Counter((person, fixture.cells[cell][0]) for person, cell in chosen)
        per_day = Counter(person for person, _ in chosen)
        pay = sum(fixture.wage[person] for person, _ in chosen) + fixture.obligation
        details = {
            "coverage": sum(abs(need - counts[index]) for index, need in enumerate(fixture.need)),
            "qualification": len(chosen - fixture.qualified),
            "availability": len(chosen - fixture.available),
            "only_one_simultaneous_location": sum(max(0, amount - 1) for amount in at_time.values()),
            "paid_hour_limit": sum(max(0, hours - fixture.daily[person]) for person, hours in per_day.items()),
            "protected": len(fixture.protected - chosen),
            "budget": max(0, pay - fixture.budget),
        }
        yield {"solution": sorted(chosen), "paid_cents": pay, "violation": details}


def prove(fixture):
    enumerated = tuple(alternatives(fixture))
    all_groups = tuple(enumerated[0]["violation"])

    def matching(required):
        return [row for row in enumerated if all(row["violation"][key] == 0 for key in required)]

    assert not matching(all_groups)
    minimal = set(all_groups)
    for name in all_groups:
        if not matching(minimal - {name}):
            minimal.remove(name)
    assert not matching(minimal)
    witnesses = {name: matching(minimal - {name})[0] for name in sorted(minimal)}
    relaxations = {}
    for name in all_groups:
        candidates = matching(set(all_groups) - {name})
        if candidates:
            price = min(candidates, key=lambda row: (row["violation"][name], row["paid_cents"], row["solution"]))
            relaxations[name] = {"smallest_violation": price["violation"][name], "candidate": price,
                                 "requires_separate_authorization": True}
    return {
        "fixture": fixture.key, "candidate_subsets": len(enumerated), "groups": all_groups,
        "one_inclusion_minimal_core": sorted(minimal), "drop_each_core_group_witnesses": witnesses,
        "one_group_counterfactuals_under_all_other_constraints": relaxations,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    report = {"source_sha256": sha256(Path(__file__).read_bytes()).hexdigest(),
              "method": "No use of production optimization or approvals. Budget violations use cents, coverage and "
                        "hour or availability changes use one-hour assignment units. A simultaneous-location violation "
                        "is only a structural witness and cannot be authorized.",
              "rows": [prove(fixture) for fixture in fixtures()]}
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(report, indent=2) + "\n")


if __name__ == "__main__":
    main()
