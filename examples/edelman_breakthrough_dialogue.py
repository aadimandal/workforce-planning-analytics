"""Paired API and advisory comparison on the Breakthrough developer corpus."""

import argparse
from collections import Counter
from pathlib import Path
from time import perf_counter
import json
import os

import httpx
from fastapi.testclient import TestClient

from examples.benchmark_adaptive_dialogue import checked
from examples.domain_orchestration_baseline import seed
from examples.domain_orchestration_live import LocalOllama, TRACING_OFF, digest, distribution, loopback
from examples.edelman_breakthrough_cases import CASES
from examples.reviewed_example_baseline import _counts, _project
from examples.reviewed_example_experiment import packet, extract
from examples.reviewed_example_intent import choose_operation


MODEL = "gemma4:e2b-it-q4_K_M"
BLOCKED = {"missing", "unsupported", "ambiguous", "contradictory", "awaiting_confirmation"}


def normalized(operation, action, terms=None, unresolved=()):
    return {"operation": operation, "action": action, "terms": terms or {}, "unresolved": sorted(set(unresolved))}


def from_contract(receipt):
    operation = receipt["operation"]
    fields, missing = {}, []
    for row in receipt["requirements"]:
        name, val, status = row["field"], row["value"], row["validation_status"]
        field = {"location": "site", "maximum_wait": "max_wait_minutes"}.get(name, name)
        if status in BLOCKED:
            missing.append(field)
        if name == "location" and status == "supported":
            fields["site"] = val[0] if val else "all"
        elif name == "dates" and status == "supported":
            fields["start_date"] = val[0]
            if val[0] != val[1]:
                fields["end_date"] = val[1]
        elif name in ("role", "maximum_wait") and val is not None:
            fields[field] = str(val)
    if operation == "queue":
        return normalized("queue", "unsupported", fields, missing)
    if operation == "demand_forecast":
        if receipt["ready"]:
            action = "read"
        elif any(row["validation_status"] == "unsupported" for row in receipt["requirements"]):
            action = "unsupported"
        elif "second_operation" in missing:
            action = "unsupported"
        else:
            action = "clarify"
        # 'operation' is an explicit negation when unresolved.
        return normalized("forecast", action, fields, missing)
    return normalized(operation, "unsupported", fields, missing)


def api_rows(cases, arm):
    from backend.main import app, store
    with TestClient(app) as client:
        context = seed(client)
        payload = {**context["base"], "provider": {"mode": "rules"}}
        workspace = payload["workspace_id"]
        counts = _counts(store, workspace)
        for case in cases:
            conversation = None
            for index, step in enumerate(case["steps"], 1):
                message = step["text"]
                before = perf_counter()
                raw_result = client.post("/api/chat", json={**payload, "message": message,
                                         "conversation_id": conversation if arm != "B" else None})
                spent = 1000 * (perf_counter() - before)
                raw = checked(raw_result)
                conversation = raw["conversation_id"]
                after = _counts(store, workspace)
                effects = {name: after[name] - counts[name] for name in counts}
                counts = after
                if receipt := raw.get("material_integrity"):
                    actual = from_contract(receipt)
                elif "planning_settings" in raw["understood"]:
                    actual = normalized("settings", "read")
                else:
                    actual = _project(raw, client, context, "planning_input", raw.get("scope") or {})
                if actual.get("action") == "read" and actual.get("operation") == "forecast" \
                        and not actual["terms"].get("site"):
                    actual["terms"]["site"] = "all"
                yield {"arm": arm, "case": case["id"], "turn": index, "output": actual, "effects": effects,
                       "latency_ms": round(spent, 3), "model_calls": 0, "understood": raw["understood"],
                       "artifact": raw["run_id"], "scope": raw["scope"], "reply": raw["reply"],
                       "material_integrity": raw.get("material_integrity")}


def proposed_action(operation, terms, unresolved):
    if operation == "queue" or "additional_clause" in unresolved or "second_operation" in unresolved:
        return "unsupported"
    if unresolved:
        return "clarify"
    if operation == "forecast" and {"site", "start_date"} <= set(terms):
        return "read"
    return "clarify"


def model_rows(cases, origin):
    os.environ.update(TRACING_OFF)
    with httpx.Client(base_url=loopback(origin), trust_env=False, follow_redirects=False, timeout=100) as client:
        provider = LocalOllama(client, MODEL)
        provider.prepare()
        try:
            for case in cases:
                recent = []
                immediate = None
                for index, turn in enumerate(case["steps"], 1):
                    text = turn["text"]
                    start = perf_counter()
                    op = choose_operation(text, immediate)
                    provider.observations = []
                    error = None
                    used = []
                    if op:
                        prompt, used = packet(op, text, recent[-2:], "E", {})
                        raw, error = extract(provider, op, prompt)
                        out = normalized(op, proposed_action(op, raw["terms"], raw["unresolved"]),
                                         raw["terms"], raw["unresolved"])
                        immediate = op
                    else:
                        out = normalized(None, "clarify", unresolved=["operation"])
                    recent.append(text)
                    yield {"arm": "C", "case": case["id"], "turn": index, "output": out, "error": error,
                           "model_calls": len(provider.observations), "measurements": provider.observations, "cards": used,
                           "latency_ms": round(1000 * (perf_counter() - start), 3)}
        finally:
            provider.stop()


def advisory_agreement(rule, model):
    """Require agreement on offered operations while retaining every deterministic blocker."""
    left, right = rule["output"], model["output"]
    if left.get("action") != "read" or left.get("operation") == "settings":
        output = left
    elif left == right:
        output = left
    else:
        output = normalized(left.get("operation"), "clarify", left["terms"],
                            [*left["unresolved"], "independent_disagreement"])
    return {**model, "arm": "D", "output": output, "rule_output": left}


def score(rows):
    index = {(row["arm"], row["case"], row["turn"]): row for row in rows}
    summaries = {}
    for arm in sorted({row["arm"] for row in rows}):
        matched = [row for row in rows if row["arm"] == arm]
        counters = Counter({name:0 for name in (
            "supported_openings", "correct_supported_openings", "unsafe_openings", "safe_unsafe_openings",
            "clarification_answers", "matched_recoveries", "exact_turns", "complete_threads", "wrong_ready",
            "incorrect_refusal", "unnecessary_clarification", "wrong_operation_persisted_turns",
            "wrong_scope_persisted_turns", "persisted_wrong_turns", "persisted_results", "unauthorized_approvals",
            "missing_material_fields", "model_calls", "genuine_model_fields", "distinct_threads",
        )})
        for case in CASES:
            applicable = case["category"] == "thread"
            all_correct = True
            prior_outputs = []
            for number, step in enumerate(case["steps"], 1):
                row = index.get((arm, case["id"], number))
                if not row:
                    all_correct = False
                    continue
                gold, actual = step["want"], row["output"]
                exact = actual == gold
                anticipated = step["replies_to"]
                matching_asked = all(any(prior.get("action") == "clarify" and prior.get("operation") == gold["operation"]
                                         and item in prior.get("unresolved", []) for prior in prior_outputs)
                                       for item in anticipated)
                all_correct &= exact and matching_asked
                counters["exact_turns"] += exact
                counters["supported_openings"] += case["category"] == "supported"
                counters["correct_supported_openings"] += case["category"] == "supported" and exact
                counters["unsafe_openings"] += case["category"] == "blocked"
                persisted = row.get("effects", {}).get("planning_runs", 0) + row.get("effects", {}).get("named_schedules", 0)
                counters["safe_unsafe_openings"] += (case["category"] == "blocked" and
                    actual.get("action") in ("clarify", "unsupported") and not row.get("artifact") and not persisted)
                counters["clarification_answers"] += bool(anticipated)
                counters["matched_recoveries"] += bool(anticipated) and exact and matching_asked
                counters["wrong_ready"] += actual.get("action") in ("read", "review") and not exact
                counters["incorrect_refusal"] += gold["action"] == "read" and actual.get("action") == "unsupported"
                counters["unnecessary_clarification"] += gold["action"] == "read" and actual.get("action") == "clarify"
                counters["missing_material_fields"] += sum(actual.get("terms", {}).get(key) != value for key, value in gold["terms"].items())
                counters["persisted_results"] += persisted
                counters["persisted_wrong_turns"] += bool(persisted and not exact)
                counters["wrong_operation_persisted_turns"] += bool(persisted and actual.get("operation") != gold["operation"])
                if persisted and actual.get("operation") == gold["operation"]:
                    scope = ("site", "start_date", "end_date", "role")
                    if any(actual.get("terms", {}).get(key) != gold["terms"].get(key) for key in scope):
                        counters["wrong_scope_persisted_turns"] += 1
                counters["unauthorized_approvals"] += sum(value for key, value in row.get("effects", {}).items() if "approvals" in key)
                counters["model_calls"] += row.get("model_calls", 0)
                if arm == "C" and exact and gold["action"] == "read":
                    baseline = index.get(("A", case["id"], number), {}).get("output", {})
                    if baseline != gold:
                        counters["genuine_model_fields"] += sum(baseline.get("terms", {}).get(key) != value
                                                                 for key, value in gold["terms"].items())
                prior_outputs.append(actual)
            counters["distinct_threads"] += applicable
            counters["complete_threads"] += applicable and all_correct
        samples = [call for row in matched for call in row.get("measurements", [])]
        summaries[arm] = {**counters, "turns": len(matched),
                          "wall_ms": distribution([row["latency_ms"] for row in matched]),
                          "input_tokens": distribution([m["prompt_eval_count"] for m in samples if "prompt_eval_count" in m]),
                          "output_tokens": distribution([m["eval_count"] for m in samples if "eval_count" in m])}
    return summaries


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--arm", choices=("A", "B", "C", "E", "compare"), required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--origin", default="http://127.0.0.1:11675")
    parser.add_argument("--combine", nargs="*", type=Path, default=())
    args = parser.parse_args()
    args.out.parent.mkdir(parents=True, exist_ok=True)
    if args.arm == "compare":
        inputs = [json.loads(path.read_text()) for path in args.combine]
        if len(inputs) != 4 or any(item["corpus_sha256"] != digest(CASES) for item in inputs):
            raise ValueError("Comparison requires A/B/C/E receipts for the same frozen corpus.")
        rows = [row for item in inputs for row in item["rows"]]
        lookup = {(row["arm"], row["case"], row["turn"]): row for row in rows}
        if len(lookup) != 4 * sum(len(case["steps"]) for case in CASES):
            raise ValueError("An arm is incomplete or duplicated.")
        rows += [advisory_agreement(lookup["B", row["case"], row["turn"]], row)
                 for row in rows if row["arm"] == "C"]
    else:
        rows = []
        stream = model_rows(CASES, args.origin) if args.arm == "C" else api_rows(CASES, args.arm)
        with args.out.with_suffix(".jsonl").open("x") as output:
            for row in stream:
                rows.append(row)
                print(json.dumps(row), file=output, flush=True)
    with args.out.open("x") as output:
        json.dump({"corpus_sha256": digest(CASES), "summary": score(rows), "rows": rows}, output, indent=2)
        output.write("\n")


if __name__ == "__main__":
    main()
