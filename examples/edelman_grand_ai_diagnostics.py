"""Recompute stage-repair diagnostics from existing historical language receipts."""
from argparse import ArgumentParser
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
from typing import Any


def repaired_requirements(predicted, expected, fields):
    return {
        **{key: value for key, value in predicted.items() if key not in fields},
        **{key: value for key, value in expected.items() if key in fields},
    }


def repairs(case):
    expected = case["truth"]["requirements"]
    actual = case["requirements"]
    got_decision = case["decision"] == case["truth"]["decision"]
    did_review = case["decision"] == "review"
    needs_review = case["truth"]["decision"] == "review"
    counts = Counter(
        cases=1, eligible=int(needs_review), exact=int(case["exact"]),
        decision_correct=int(got_decision), decision_oracle=int(actual == expected),
        all_field_oracle=int(got_decision),
        numeric_only_oracle=int(got_decision and repaired_requirements(actual, expected, {"budget_cents"}) == expected),
        inequality_and_strength_oracle=int(
            got_decision and repaired_requirements(actual, expected, {"bound", "budget_strength"}) == expected
        ),
        scope_and_entity_oracle=int(
            got_decision and repaired_requirements(actual, expected, {"dates", "start_date", "end_date",
                                                                      "horizon_days", "location", "worker_id"}) == expected
        ),
        invented_field_drop_oracle=int(got_decision and {k: v for k, v in actual.items() if k in expected} == expected),
        unqualified_reviews=int(did_review and not needs_review),
        num_correct=int("budget_cents" in expected and actual.get("budget_cents") == expected["budget_cents"]),
        num_expected=int("budget_cents" in expected),
        bound_correct=int("bound" in expected and actual.get("bound") == expected["bound"]),
        bound_expected=int("bound" in expected),
        strength_correct=int("budget_strength" in expected and actual.get("budget_strength") == expected["budget_strength"]),
        strength_expected=int("budget_strength" in expected),
        missing_fields=len(expected.keys() - actual.keys()),
        invented_fields=len(actual.keys() - expected.keys()),
        wrong_named_fields=sum(expected[k] != actual[k] for k in expected.keys() & actual.keys()),
    )
    return counts


def diagnose(folder: Path) -> dict[str, Any]:
    result = {}
    for model in ("qwen25", "qwen3", "gemma4"):
        raw = (folder / f"{model}-held.json").read_bytes()
        data = json.loads(raw)
        result[model] = {
            "receipt_sha256": sha256(raw).hexdigest(),
            "arms": {arm: dict(sum((repairs(case) for case in stats["rows"]), Counter()))
                     for arm, stats in data["arms"].items()},
        }
    return result


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("receipts", type=Path)
    args = parser.parse_args()
    print(json.dumps(diagnose(args.receipts), sort_keys=True, indent=2))
