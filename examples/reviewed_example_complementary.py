"""Measure the second retrieved card on separate synthetic compound requests."""

import argparse
from collections import defaultdict
import json
import os
from pathlib import Path
from unittest.mock import patch

import httpx

from examples import reviewed_example_cards as cards
from examples.domain_orchestration_live import MODELS, OPTIONS, TRACING_OFF, LocalOllama, digest, distribution, loopback
from examples.reviewed_example_experiment import extract, packet
from examples.reviewed_example_intent import gate

CASES = (
    {
        "id": "X01", "operation": "wage",
        "text": "Set the wage budget for North on 2026-02-07 to $426.37 with full coverage. Provide a 23-minute break and no shifts before 09:20.",
        "terms": {"site": "north", "start_date": "2026-02-07", "budget_cents": "42637", "coverage": "required",
                  "break_minutes": "23", "earliest_start": "09:20"},
        "blockers": ["break_minutes", "earliest_start"],
    },
    {
        "id": "X02", "operation": "repair",
        "text": "Repair plan-south with $506.80 and full coverage. Allow 11 hours of rest between shifts and keep commitment shift-jordan protected.",
        "terms": {"parent": "plan-south", "budget_cents": "50680", "coverage": "required", "rest_hours": "11",
                  "commitment": "shift-jordan"},
        "blockers": ["repair", "rest_hours", "commitment"],
    },
    {
        "id": "X03", "operation": "forecast",
        "text": "Forecast demand there for role desk on 2026-02-08.",
        "terms": {"start_date": "2026-02-08", "role": "desk"},
        "blockers": ["site", "reference"],
    },
)


def run_model(client, model):
    rows = []
    transport = LocalOllama(client, model)
    receipt = transport.prepare()
    try:
        for index, case in enumerate(CASES):
            operation, text = case["operation"], case["text"]
            selection = cards.complementary_cards(operation, text)
            if len(selection) != 2:
                raise ValueError(f"{case['id']} must exercise the second card.")
            for count in ((1, 2) if index % 2 == 0 else (2, 1)):
                with patch.object(cards, "complementary_cards", return_value=selection[:count]):
                    prompt, card_ids = packet(operation, text, (), "E", {})
                transport.observations = []
                raw, error = extract(transport, operation, prompt)
                result, detail = gate(text, operation, raw)
                rows.append({
                    "case": case["id"], "model": model, "cards": card_ids, "requested_cards": count,
                    "error": error, "raw": raw, "result": result, "unresolved_source": detail["unresolved_source"],
                    "raw_terms_exact": raw["terms"] == case["terms"],
                    "kept_required_blockers": set(case["blockers"]) <= set(result["unresolved"]),
                    "gated_terms_exact": result["terms"] == case["terms"],
                    "advisory_complete": result["action"] not in ("read", "review") and
                        sorted(result["unresolved"]) == sorted(case["blockers"]) and result["terms"] == case["terms"],
                    "measurements": transport.observations, "planner_calls": 0,
                })
    finally:
        receipt["resident_before_unload"] = transport.stop()
    return rows, receipt


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--origin", default="http://127.0.0.1:11674")
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    os.environ.update(TRACING_OFF)
    os.environ["WPA_GEMINI_FREE_TIER_VERIFIED"] = "0"
    rows, receipts = [], []
    with args.out.with_suffix(".jsonl").open("x") as interim:
        with httpx.Client(base_url=loopback(args.origin), trust_env=False, follow_redirects=False, timeout=100) as client:
            for model in MODELS:
                batch, receipt = run_model(client, model)
                for row in batch:
                    print(json.dumps(row), file=interim, flush=True)
                rows.extend(batch)
                receipts.append(receipt)
    groups = defaultdict(list)
    for row in rows:
        groups[f"{row['model']}:{row['requested_cards']}"].append(row)
    summary = {key: {
        "turns": len(group),
        **{k: sum(row[k] for row in group) for k in (
            "raw_terms_exact", "kept_required_blockers", "gated_terms_exact", "advisory_complete")},
        "prompt_tokens": distribution([m["prompt_eval_count"] for row in group for m in row["measurements"]
                                      if "prompt_eval_count" in m]),
        "transport_ms": distribution([m["transport_ms"] for row in group for m in row["measurements"]]),
    } for key, group in groups.items()}
    with args.out.open("x") as result:
        json.dump({"cases": CASES, "case_digest": digest(CASES), "generation": OPTIONS, "receipts": receipts,
                   "selection": "Separate posthoc compound-case panel. Keep the same top card and vary only the second.",
                   "summary": summary, "rows": rows}, result, indent=2)
        result.write("\n")


if __name__ == "__main__":
    main()
