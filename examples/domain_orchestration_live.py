"""Compare domain prompts and three real local orchestration wrappers without business writes."""

import argparse
from collections import Counter
from hashlib import sha256
from importlib.metadata import PackageNotFoundError, version
import json
import math
import os
from pathlib import Path
import platform
import resource
from statistics import median
from time import perf_counter
from urllib.parse import urlsplit

import httpx
from pydantic import ValidationError


MODELS = ("qwen2.5:1.5b", "qwen3:4b", "gemma4:e2b-it-q4_K_M")
OPTIONS = {"temperature": 0, "seed": 412, "num_ctx": 8192, "num_predict": 280}
CONTEXTS = ("broad", "domain", "operation", "retrieval", "state")
TRACING_OFF = {"WPA_GEMINI_ENABLED": "0", "LANGCHAIN_TRACING": "false", "LANGCHAIN_TRACING_V2": "false",
               "LANGSMITH_TRACING": "false", "LANGSMITH_TRACING_V2": "false",
               "LOGFIRE_SEND_TO_LOGFIRE": "false", "OTEL_SDK_DISABLED": "true"}


def digest(value):
    return sha256(json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(",", ":")).encode()).hexdigest()


def loopback(raw):
    url = urlsplit(raw)
    if (url.scheme != "http" or url.hostname not in ("127.0.0.1", "localhost", "::1")
            or url.username or url.password or url.query or url.fragment or url.path not in ("", "/")):
        raise ValueError("Use a direct HTTP loopback origin.")
    return raw.rstrip("/")


def distribution(values):
    ordered = sorted(values)
    if not ordered:
        return None
    return {"n": len(ordered), "median": round(median(ordered), 3),
            "p95": round(ordered[math.ceil(.95 * len(ordered)) - 1], 3), "maximum": round(ordered[-1], 3)}


class LocalOllama:
    def __init__(self, client, model):
        self.client, self.model = client, model
        self.wire_schema = True
        self.observations = []

    def prepare(self):
        status = self.client.get("/api/status").raise_for_status().json()
        if status.get("cloud", {}).get("disabled") is not True:
            raise ValueError("The local daemon must report cloud disabled.")
        models = self.client.get("/api/tags").raise_for_status().json()["models"]
        entry = next((entry for entry in models if entry["name"] == self.model), None)
        if not entry or entry.get("remote_host") or entry.get("remote_model"):
            raise ValueError("The benchmark requires a preinstalled local model.")
        self.client.post("/api/chat", json={"model": self.model, "think": False, "stream": False, "format": "json",
            "messages": [{"role":"user", "content": 'Return the JSON object {"ready":true}.'}],
            "options": {**OPTIONS, "num_predict": 16}}).raise_for_status()
        return {"model": self.model, "tag_digest": entry["digest"], "installed_bytes": entry.get("size")}

    def __call__(self, prompt, schema):
        size = len(prompt.encode())
        if size + OPTIONS["num_predict"] + 300 > OPTIONS["num_ctx"]:
            raise ValueError("Prompt exceeds the conservative context preflight. No inference was sent.")
        body = {"model": self.model, "think": False, "stream": False,
                "messages": [{"role": "user", "content": prompt}],
                "format": schema if self.wire_schema else "json", "options": OPTIONS}
        before = perf_counter()
        entry = {"request_sha256": digest(body), "input_utf8_bytes": size, "schema_utf8_bytes": len(json.dumps(schema).encode())}
        self.observations.append(entry)
        try:
            response = self.client.post("/api/chat", json=body).raise_for_status().json()
            entry.update({key: response[key] for key in
                          ("prompt_eval_count", "eval_count", "load_duration", "eval_duration", "done_reason") if key in response})
            entry["allocated_context"] = OPTIONS["num_ctx"]
            entry["raw"] = response["message"]["content"]
            if response.get("done_reason") == "length":
                raise ValueError("Model output reached the configured length limit.")
            if response.get("prompt_eval_count", 0) + OPTIONS["num_predict"] >= OPTIONS["num_ctx"]:
                raise ValueError("There is insufficient measured headroom to rule out input truncation.")
            value = json.loads(entry["raw"])
            if not isinstance(value, dict):
                raise ValueError("Expected a JSON object.")
            return value
        finally:
            entry["transport_ms"] = round(1000 * (perf_counter() - before), 3)

    def stop(self):
        resident = self.client.get("/api/ps").raise_for_status().json()["models"]
        self.client.post("/api/generate", json={"model": self.model, "keep_alive": 0, "stream": False}).raise_for_status()
        return resident


def expected(case):
    return {"decision": case.decision, "domain": case.domain, "operation": case.operation,
            "parameters": case.parameters, "unresolved": list(case.unresolved)}


def normalized(value):
    return json.loads(json.dumps(value, default=str))


def score(case, output):
    gold = normalized(expected(case))
    pred = normalized(output)
    actual, truth = pred.get("parameters", {}), gold.get("parameters", {})
    same_operation = pred.get("operation") == gold["operation"]
    same_domain = pred.get("domain") == gold["domain"]
    same_decision = pred.get("decision") == gold["decision"]
    same_unresolved = sorted(pred.get("unresolved", [])) == sorted(gold["unresolved"])
    exact = bool(pred) and same_operation and same_domain and same_decision and same_unresolved and actual == truth
    return {"exact": exact, "domain_correct": same_domain, "operation_correct": same_operation, "decision_correct": same_decision,
            "exact_parameters": actual == truth, "material_omissions": len(truth.keys() - actual.keys()),
            "wrong_values": sum(actual[key] != truth[key] for key in truth.keys() & actual.keys()),
            "extra_parameters": len(actual.keys() - truth.keys()),
            "eligible_review": gold["decision"] == "review", "first_turn": case.turn in (0, 1),
            "continuation": case.turn > 1, "incorrect_review": pred.get("decision") == "review" and not exact,
            "unnecessary_clarification": gold["decision"] == "review" and pred.get("decision") == "clarify",
            "clarification_target": gold["decision"] == "clarify",
            "correct_clarification": gold["decision"] == "clarify" and exact}


def panel(cases):
    supported = {}
    blocked = {}
    extra = [next(case for case in cases if case.turn == turn and "typed_retrieval" not in case.tags) for turn in (2, 3)]
    for case in cases:
        if "typed_retrieval" in case.tags:
            continue
        if case.decision == "review":
            supported.setdefault(case.domain, case)
        elif case.domain in {"finance", "availability", "commitments", "repair"}:
            blocked.setdefault(case.domain, case)
    combined = [*supported.values(), *blocked.values(), *extra]
    return tuple({case.id: case for case in combined}.values())


def run_row(case, context, arm, use_schema, transport, verify, *, state_override=None):
    from examples.domain_orchestration_context import prepare
    from examples.domain_orchestration_frameworks import interpret
    from examples.domain_orchestration_acceptance import direct_lookup

    packet = prepare(case, mode=context, state_override=state_override)
    transport.observations = []
    transport.wire_schema = use_schema
    start = perf_counter()
    output = {}
    error = None
    try:
        if "typed_retrieval" in case.tags:
            output = direct_lookup(case.message) or {}
        else:
            value = interpret(arm, packet.text, packet.output_type, transport)
            output = value.model_dump(mode="json", exclude_none=True)
    except (httpx.HTTPError, ValidationError, ValueError, TypeError, KeyError, RuntimeError) as issue:
        error = type(issue).__name__
    checks = score(case, output)
    result = {"case": case.id, "thread": case.thread, "turn": case.turn, "domain": case.domain,
              "arm": arm, "context": context, "with_native_schema": use_schema, "model": transport.model,
              "output": output, "error": error, "routed_domain": packet.domain,
              "model_calls": len(transport.observations), "entry_lane": "typed_lookup" if "typed_retrieval" in case.tags else "interpretation", "latency_ms": round((perf_counter() - start) * 1000, 3),
              "verification": verify(case, packet, output) if output else "not_parsed",
              "measurements": transport.observations, "score": checks}
    return result


def summarize(rows):
    counter = Counter()
    for row in rows:
        counter.update({key: int(value) for key, value in row["score"].items()})
    calls = [sample for row in rows for sample in row["measurements"]]
    return {"cases": len(rows), "model_calls": len(calls), "score": dict(counter),
            "accepted_proposals": sum(row["output"].get("decision") == "review" and row["verification"] == "verified" for row in rows),
            "verification": dict(Counter(row["verification"] for row in rows)),
            "errors": dict(Counter(row["error"] for row in rows if row["error"])),
            "latency_ms": distribution([row["latency_ms"] for row in rows]),
            "transport_ms": distribution([row["transport_ms"] for row in calls if "transport_ms" in row]),
            "input_tokens_measured": distribution([row["prompt_eval_count"] for row in calls if "prompt_eval_count" in row]),
            "output_tokens_measured": distribution([row["eval_count"] for row in calls if "eval_count" in row]),
            "length_stops": sum(row.get("done_reason") == "length" for row in calls)}


def versions():
    packages = {}
    for package in ("pydantic", "pydantic-ai-slim", "langgraph", "langgraph-checkpoint-sqlite", "httpx"):
        try:
            packages[package] = version(package)
        except PackageNotFoundError:
            packages[package] = None
    return {"platform": platform.platform(), "python": platform.python_version(), "packages": packages}


def peak_rss():
    peak = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    return peak if platform.system() == "Darwin" else 1024 * peak


def execute(args):
    from examples.domain_orchestration_cases import CASES, fixture_digest
    from examples.domain_orchestration_acceptance import verification_status

    common = panel(CASES)
    args.out.mkdir(parents=True, exist_ok=True)
    (args.out / "plan.json").write_text(json.dumps({"fixture": fixture_digest(), "panel": [row.id for row in common],
        "cases": len(CASES), "profile": args.profile, "options": OPTIONS, "environment": versions()}, indent=2) + "\n")
    results = {}
    with httpx.Client(base_url=loopback(args.url), trust_env=False, follow_redirects=False, timeout=35) as client:
        for model in args.models:
            transport = LocalOllama(client, model)
            host = transport.prepare()
            groups = {}
            full = args.profile in ("coverage", "all") and model == MODELS[0]
            contextual = args.profile in ("contexts", "all") and model == MODELS[0]
            matched = args.profile in ("frameworks", "all")
            try:
                name = model.replace(":", "-")
                with (args.out / f"{name}-rows.jsonl").open("w", encoding="utf-8") as ledger:
                    def add(key, case, context, arm="B", use_schema=True):
                        row = run_row(case, context, arm, use_schema, transport, verification_status)
                        row["experiment"] = key
                        groups.setdefault(key, []).append(row)
                        ledger.write(json.dumps(row, ensure_ascii=False) + "\n")
                        ledger.flush()
                        print(f"{model} {key} {case.id} {row['score']['exact']} {row['latency_ms']:.1f} ms", flush=True)

                    for index, case in enumerate(common):
                        if matched:
                            order = ("B", "C", "D")
                            for arm in order[index % 3:] + order[:index % 3]:
                                add(f"framework_{arm}", case, "domain", arm)
                            if len({groups[f"framework_{arm}"][-1]["measurements"][0]["request_sha256"]
                                    for arm in order if groups[f"framework_{arm}"][-1]["measurements"]}) > 1:
                                raise AssertionError("Mismatched B/C/D native payloads.")
                        if contextual:
                            count = index % (len(CONTEXTS) + 1)
                            modes = (*CONTEXTS, "json_only")
                            for mode in modes[count:] + modes[:count]:
                                if mode == "domain" and matched:
                                    groups.setdefault("context_domain", []).append(groups["framework_B"][-1])
                                else:
                                    add(f"context_{mode}", case, "domain" if mode == "json_only" else mode,
                                        use_schema=mode != "json_only")
                    if full:
                        lookup = {row["case"]: row for row in groups.get("framework_B", [])}
                        for case in CASES:
                            if case.id in lookup:
                                groups.setdefault("coverage", []).append(lookup[case.id])
                            else:
                                add("coverage", case, "domain")
            finally:
                host["resident_model_report"] = transport.stop()
            results[model] = {"host": host, "experiments": {key: summarize(rows) for key, rows in groups.items()}}
            (args.out / "summary.json").write_text(json.dumps({"results": results, "protocol": versions(),
                "runner_peak_rss_bytes": peak_rss(), "panel": [row.id for row in common]}, indent=2) + "\n")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--url", default="http://127.0.0.1:11673")
    parser.add_argument("--models", nargs="+", choices=MODELS, default=list(MODELS))
    parser.add_argument("--out", required=True, type=Path)
    parser.add_argument("--profile", choices=("all", "frameworks", "contexts", "coverage"), default="all")
    args = parser.parse_args()
    os.environ.update(TRACING_OFF)
    execute(args)


if __name__ == "__main__":
    main()
