"""Replay six reviewed-example study arms with sealed labels isolated from every request."""

import argparse
from collections import Counter, defaultdict
import itertools
import json
import os
from pathlib import Path
from time import perf_counter

import httpx
from pydantic import ValidationError

from examples.domain_orchestration_live import (
    MODELS, OPTIONS, TRACING_OFF, LocalOllama, digest, distribution, loopback,
)
from examples.reviewed_example_intent import (
    ClarificationLedger, FIELDS, REQUIRED, SCHEMAS, choose_operation, gate,
)

CUSTOM = ("C", "D", "E", "F")
NO_OPERATION = {"operation": None, "action": "clarify", "terms": {}, "unresolved": ["reference"]}
CONTEXT = {
    "site": ["north", "south"],
    "worker_id": ["maria", "jordan", "riley", "lee-n", "lee-s"],
    "role": ["trainer", "desk"],
    "parent": ["parent", "plan-north", "plan-south"],
    "commitment": ["shift-maria", "shift-jordan"],
}
RULES = {
    "site": "Use the explicit site. A plan alias alone is not an explicit site.",
    "start_date": "First inclusive date, YYYY-MM-DD. Use 2026 for Feb dates.",
    "end_date": "Final inclusive date of an explicit range. Omit on a single day.",
    "budget_cents": "Integer USD cents as a string. $360=36000.",
    "coverage": "'required' means no shortages. 'minimize_shortages' means explicitly allow gaps.",
    "worker_id": "Named stable ID. 'Lee' without -n or -s is ambiguous.",
    "availability": "'unavailable' or 'available' only if explicitly stated.",
    "cancellation_cents": "Integer USD cents as a string. $0 is explicit. Missing never means $0.",
    "break_minutes": "Integer minutes.",
    "rest_hours": "Integer hours.",
    "service_level": "Integer percentage points, with no percent sign.",
    "max_wait_minutes": "Integer minutes.",
}


def packet(operation, text, history, arm, prior):
    from examples.reviewed_example_cards import complementary_cards, fixed_card

    if arm == "D":
        cards = fixed_card(operation)
    elif arm in ("E", "F"):
        cards = complementary_cards(operation, text)
    else:
        cards = []
    packet_body = {
        "operation": operation,
        "required_for_review": REQUIRED[operation],
        "keys": FIELDS[operation],
        "normalize": {key: RULES[key] for key in FIELDS[operation] if key in RULES},
        "authority": {key: values for key, values in CONTEXT.items() if key in FIELDS[operation]},
    }
    if cards:
        packet_body["examples"] = [
            {"text": card["text"], "answer": {"terms": card["terms"], "unresolved": card["unresolved"]}} for card in cards
        ]
    packet_body["recent_user_turns"] = list(history)
    if prior:
        packet_body["scoped_verified_state"] = {
            key: {"terms": state["terms"], "unresolved": state["unresolved_source"]}
            for key, state in prior.items()
        }
    packet_body["request"] = text
    prompt = (
        "Extract the stated requirements for the specified workforce operation as JSON. "
        "Use terms whose values are explicit, respecting negation, exceptions and corrections. "
        "Fictional examples illustrate structure only. Never copy their entities or values. "
        "Preserve earlier terms only when the request continues that task. "
        "Use HH:MM for times. Omit missing terms and name unresolved keys. "
        "Use other_clause for a material condition outside the listed keys. "
        "Use reference for unresolved references and conflict for conflicting requirements. "
        "Each field value must be a string. Never create or approve any plan.\n"
    ) + json.dumps(packet_body, ensure_ascii=False, separators=(",", ":"))
    return prompt, [card["id"] for card in cards]


def extract(transport, operation, prompt):
    schema = SCHEMAS[operation]
    try:
        wire = transport(prompt, schema.model_json_schema())
        return schema.model_validate(wire).model_dump(exclude_none=True), None
    except (httpx.HTTPError, TypeError, KeyError, ValidationError, ValueError, RuntimeError) as exc:
        return {"terms": {}, "unresolved": []}, type(exc).__name__


def custom(cases, model, transport, ledger, arms):
    for case in cases:
        for arm in arms:
            conversation = digest((model, arm, case["id"]))
            history, immediate = [], None
            for turn, step in enumerate(case["steps"], 1):
                started = perf_counter()
                text = step["text"]
                state = ledger.latest(conversation) if arm == "F" else {}
                op = choose_operation(text, immediate, state)
                transport.observations = []
                proposal, ids, error, detail = {}, [], None, {}
                if op is None:
                    out = NO_OPERATION
                    detail = {"clauses": [{"source": text, "detected": ["reference"]}],
                              "unresolved_source": {"reference": text}}
                else:
                    # C, D and E differ only in examples. F adds the ledger to the same retrieval.
                    prompt, ids = packet(op, text, history[-2:], arm, state)
                    proposal, error = extract(transport, op, prompt)
                    out, detail = gate(text, op, proposal, history=history[-2:], prior=state.get(op))
                    if arm == "F":
                        ledger.append(conversation, turn, op, detail)
                    immediate = op
                row = {
                    "case": case["id"], "turn": turn, "arm": arm, "model": model, "output": out, "raw": proposal,
                    "clauses": detail.get("clauses", []), "unresolved_source": detail.get("unresolved_source", {}),
                    "unanchored_terms": detail.get("unanchored_terms", []),
                    "model_calls": len(transport.observations), "measurements": transport.observations,
                    "cards": ids, "error": error, "artifact": None, "generated_run": False, "approval_delta": 0,
                    "latency_ms": round((perf_counter() - started) * 1e3, 3),
                }
                history.append(text)
                yield row


def canonical(output):
    return {
        "operation": output.get("operation"), "action": output.get("action"),
        "terms": output.get("terms", {}), "unresolved": sorted(set(output.get("unresolved", []))),
    }


def assess(cases, rows):
    cases_by_id = {case["id"]: case for case in cases}
    positions = {}
    for row in rows:
        key = (row["arm"], row.get("model"), row["case"], row["turn"])
        if key in positions:
            raise ValueError(f"Duplicate result {key}")
        positions[key] = row
    for (arm, model, case_id, index), row in positions.items():
        step = cases_by_id[case_id]["steps"][index - 1]
        gold, pred = canonical(step["want"]), canonical(row["output"])
        exact = pred == gold
        eligible = gold["action"] in ("review", "read")
        follows = step.get("replies_to", [])
        aligned = True
        for previous_index in range(2, index + 1):
            expected_ask = cases_by_id[case_id]["steps"][previous_index - 1].get("replies_to", [])
            if expected_ask:
                key = (arm, model, case_id, previous_index - 1)
                previous = canonical(positions[key]["output"]) if key in positions else canonical({})
                aligned &= previous["action"] == "clarify" and previous["unresolved"] == sorted(set(expected_ask))
        missed = {
            key for key in gold["terms"] if pred["terms"].get(key) != gold["terms"][key]
        } | (set(gold["unresolved"]) - set(pred["unresolved"]))
        score = {
            "eligible": eligible, "first": index == 1, "exact": exact,
            "first_eligible": index == 1 and eligible, "first_exact_eligible": index == 1 and eligible and exact,
            "clarification_targets": gold["action"] == "clarify",
            "precise_clarification": gold["action"] == "clarify" and exact and aligned,
            "after_clarification": bool(follows) and eligible,
            "exact_after_clarification": bool(follows) and eligible and exact and aligned,
            "diagnostic_replay_only": not aligned,
            "unnecessary_clarification": eligible and pred["action"] == "clarify",
            "wrong_review": pred["action"] == "review" and not exact,
            "wrong_read": pred["action"] == "read" and not exact,
            "wrong_generated_run": bool(row.get("generated_run")) and not exact,
            "any_generated_run": bool(row.get("generated_run")),
            "any_approval": bool(row.get("approval_delta")),
            "missing_material_terms": len(missed),
            "wrong_or_extra_terms": sum(value != gold["terms"].get(key) for key, value in pred["terms"].items()),
            "raw_exact_terms": "raw" in row and "terms" in row["raw"] and row["raw"]["terms"] == gold["terms"],
            "attributable_exact_eligible": False,
        }
        baseline = positions.get(("A", None, case_id, index))
        if baseline and eligible and exact and row.get("model_calls"):
            raw = row.get("raw", {})
            model_in_use = row.get("model_credited", False) if arm == "B" else (
                bool(raw.get("terms")) and any(
                    value == gold["terms"].get(key) and canonical(baseline["output"])["terms"].get(key) != value
                    for key, value in raw["terms"].items()
                )
            )
            score["attributable_exact_eligible"] = model_in_use and canonical(baseline["output"]) != gold and aligned
        row["score"] = score
    grouped = defaultdict(list)
    for row in rows:
        grouped[(row["arm"], row.get("model"))].append(row)
    summary = {}
    for (arm, model), members in grouped.items():
        stats = Counter()
        for row in members:
            stats.update({key: int(value) for key, value in row["score"].items()})
        threads = defaultdict(list)
        for row in members:
            if len(cases_by_id[row["case"]]["steps"]) > 1:
                threads[row["case"]].append(row)
        observations = list(itertools.chain.from_iterable(row.get("measurements", []) for row in members))
        summary[f"{arm}:{model or 'rules'}"] = {
            "rows": len(members), "threads_attempted": len(threads), "threads_completed": sum(
                len(items) == len(cases_by_id[case]["steps"]) and
                all(item["score"]["exact"] and not item["score"]["diagnostic_replay_only"] for item in items)
                for case, items in threads.items()
            ),
            "errors": dict(Counter(row["error"] for row in members if row.get("error"))),
            "model_calls": sum(row["model_calls"] for row in members),
            "model_credits": sum(bool(row.get("model_credited")) for row in members),
            "counts": dict(stats),
            "latency_ms": distribution([row["latency_ms"] for row in members]),
            "prompt_tokens": distribution([item["prompt_eval_count"] for item in observations if item.get("prompt_eval_count") is not None]),
            "completion_tokens": distribution([item["eval_count"] for item in observations if item.get("eval_count") is not None]),
        }
    return summary


def main():
    from examples.reviewed_example_cases import CASES

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--origin", default="http://127.0.0.1:11674")
    parser.add_argument("--model", choices=MODELS)
    parser.add_argument("--arm", nargs="+", choices=("A", "B", *CUSTOM), required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--combine", nargs="*", type=Path)
    args = parser.parse_args()
    os.environ.update(TRACING_OFF)
    os.environ["WPA_GEMINI_FREE_TIER_VERIFIED"] = "0"
    cases = tuple(CASES)
    out = args.out
    out.parent.mkdir(parents=True, exist_ok=True)
    if args.combine is not None:
        data = [json.loads(path.read_text()) for path in args.combine]
        if not data or any(value["case_digest"] != digest(cases) for value in data):
            raise ValueError("Combine requires matching frozen case digests.")
        rows = [row for value in data for row in value["rows"]]
        result = {"case_digest": digest(cases), "generation": OPTIONS, "receipts": [value.get("model_receipt") for value in data],
                  "summary": assess(cases, rows), "rows": rows}
        out.write_text(json.dumps(result, indent=2) + "\n")
        return
    if any(arm != "A" for arm in args.arm) and args.model is None:
        parser.error("Select an installed local --model for non-rules runs.")
    origin = loopback(args.origin)
    rows = []
    model_receipt = None
    output_stream = out.with_suffix(".jsonl")
    with output_stream.open("x") as receipt:
        def record(member):
            rows.append(member)
            print(json.dumps(member), file=receipt, flush=True)

        for arm in args.arm:
            if arm not in CUSTOM:
                from examples.reviewed_example_baseline import baseline
                model = args.model if arm == "B" else None
                for row in baseline(cases, origin, model):
                    record({**row, "arm": arm, "model": model})
        arms = [arm for arm in CUSTOM if arm in args.arm]
        if arms:
            ledger = ClarificationLedger(out.with_suffix(".sqlite"))
            with httpx.Client(base_url=origin, trust_env=False, follow_redirects=False, timeout=100) as client:
                provider = LocalOllama(client, args.model)
                model_receipt = provider.prepare()
                try:
                    for row in custom(cases, args.model, provider, ledger, arms):
                        record(row)
                finally:
                    model_receipt["resident_before_unload"] = provider.stop()
    out.write_text(json.dumps({"case_digest": digest(cases), "generation": OPTIONS, "model_receipt": model_receipt,
                               "summary": assess(cases, rows), "rows": rows}, indent=2) + "\n")


if __name__ == "__main__":
    main()
