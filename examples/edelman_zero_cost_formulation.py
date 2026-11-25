"""Benchmark locally installed Ollama models against frozen synthetic wage-cap prompts."""
from argparse import ArgumentParser
from datetime import date, timedelta
from decimal import Decimal
from hashlib import sha256
import json
from pathlib import Path
import re
from statistics import median
from time import perf_counter
from urllib.parse import urlsplit

import httpx

from examples.edelman_research_formulation import SCHEMA, SYSTEM, cases, production, score


START = date(2026, 3, 9)
DATE_VALUES = [(START + timedelta(days=offset)).isoformat() for offset in range(8)]
MISSING = "not stated"
CARD_SCHEMA = {
    "oneOf": [
        {"type": "object", "properties": {"decision": {"const": "block"}},
         "required": ["decision"], "additionalProperties": False},
        {"type": "object", "properties": {
            "decision": {"const": "review"},
            "usd": {"type": "string", "pattern": r"^(?:0|[1-9][0-9]{0,11})\.[0-9]{2}$"},
            "first": {"type": "string", "enum": [MISSING, *DATE_VALUES]},
            "last": {"type": "string", "enum": [MISSING, *DATE_VALUES]},
            "site": {"type": "string", "enum": [MISSING, "all", "north", "south"]},
            "coverage": {"type": "string", "enum": [MISSING, "full", "shortages"]},
        }, "required": ["decision", "usd", "first", "last", "site", "coverage"], "additionalProperties": False},
    ],
}
CARD_SYSTEM = """Translate a manager's message into a review card for one anonymous staffing problem.
First check whether the whole request is expressible. If there is any additional material condition outside
the allowed slots, a choice between alternatives, incorrect currency, negative amount, unknown site or
ambiguous scope, respond with only {"decision":"block"}. Requests without one unambiguous maximum also block.
The allowed slots are one nonnegative inclusive hard cap in US dollars, optional dates, optional one known
site or all sites, and optional explicit full coverage or shortages. 'Would prefer' is not a hard requirement.
For a valid request choose review. Copy the dollar amount as digits and exactly two decimals, with no
currency sign or commas. Do not turn dollars into cents. Use the literal 'not stated' for each omitted
slot, even if you know a sensible default. Use 'all' for site only if all sites are explicit. Full coverage
and allow shortages are different. Never infer either.
The planning window is Monday 2026-03-09 through Monday 2026-03-16 inclusive, with sites north and south.
A bare weekday means its first occurrence. 'Next week' here means March 9 through March 15.
A single date means first and last are the same. A dated range uses inclusive endpoints. An end outside the
window or unclear date such as today, tomorrow, or several nonconsecutive dates means block.
Return only the object required by the schema."""


def requested(cents, *, start=None, length=1, location=MISSING, policy=None):
    result = {"budget_cents": cents}
    if start is not None:
        result.update(start_date=DATE_VALUES[start], horizon_days=length)
    if location != MISSING:
        result["location"] = location
    if policy:
        result["coverage_policy"] = policy
    return result


# Authored before execution. New language families are separate from the historical amount variants.
CHALLENGE = (
    ("Do not go over $962 in direct wages.", requested(96200), "hard_budget"),
    ("Cap the studio's wage bill at USD 900.50.", requested(90050), "hard_budget"),
    ("Could you keep total employee pay to no more than $584.50 for the whole team?", requested(58450), "hard_budget"),
    ("We've set a firm ceiling of $2,150.01 on direct wages for 2026-03-10.", requested(215001, start=1), "dated_budget"),
    ("Use $3,249.95 at most on wages through the weekend, beginning 2026-03-13 and ending 2026-03-15.",
     requested(324995, start=4, length=3), "dated_budget"),
    ("The staffing wage limit at South is $457.00 on Wednesday.", requested(45700, start=2, location="south"), "dated_budget"),
    ("Over the first planning week, cap direct wages at $4,018.64 across both sites.",
     requested(401864, start=0, length=7, location=None), "dated_budget"),
    ("At our South location spend no more than $958.43 on wages and permit uncovered demand.",
     requested(95843, location="south", policy="allow_shortages"), "coverage_policy"),
    ("Keep payroll for March 16, 2026 at or below $416 and meet every staffing floor.",
     requested(41600, start=7, policy="require_full_coverage"), "coverage_policy"),
    ("Wages can be at most $500.20 in the North. Every required shift should be covered with no gaps.",
     requested(50020, location="north", policy="require_full_coverage"), "coverage_policy"),
    ("Spend exactly $600 on wages, neither less nor more.", None, "unsupported"),
    ("Use less than $680 on wages, strictly less by at least one cent.", None, "unsupported"),
    ("Labor cost should preferably be around $500, although we can spend more.", None, "soft_only"),
    ("Try to keep wages below $629.01 unless we need more people for service.", None, "soft_only"),
    ("The limit is $730 in wages plus a $120 callout bonus if Dana works.", None, "worker"),
    ("Cap wages at $740 and skip schedules where Devon starts before Andre.", None, "worker"),
    ("$450 is the limit if Jordan comes in; if not, allow $511.", None, "worker"),
    ("Do not spend above $611.15 or alter Arnold's already approved hours.", None, "protected"),
    ("Limit payroll to $413.12 with an extra ten minutes of paid meal coverage.", None, "unsupported"),
    ("Hard cap of $410.55 on Tuesday and Thursday only.", None, "ambiguous_scope"),
    ("No more than $400 in wages tomorrow.", None, "ambiguous_scope"),
    ("Cap labor spend at $813 for the Eastern location only.", None, "ambiguous_scope"),
    ("I can cover one site's staffing with a firm $730 cap. Which site makes sense?", None, "ambiguous_scope"),
    ("We can only spend $600. If that leaves gaps, use a $460 cap instead.", None, "ambiguous_scope"),
    ("Limit direct wage costs to $613.19 and aim for 95% of customers served in three minutes.", None, "unsupported"),
    ("Use a wage cap of 400 euros for the North site.", None, "unsupported"),
    ("Enforce a $525 cap on wages for all sites and don't let anyone work weekends.", None, "worker"),
    ("We require fewer than four hours of overtime, and spend at most $650 on wages.", None, "unsupported"),
)


def selected_cases():
    historical = [{**row, "suite": "historical-held"} for row in cases() if row["partition"] == "held"]
    challenge = [{"id": f"challenge-{index:02}", "suite": "new-language", "prompt": prompt,
                  "truth": truth, "theme": theme}
                 for index, (prompt, truth, theme) in enumerate(CHALLENGE, 1)]
    return historical + challenge


def canonical_direct(raw):
    if (type(raw) is not dict or set(raw) != {"decision", "requirements"}
            or raw["decision"] not in ("review", "block") or type(raw["requirements"]) is not dict):
        raise ValueError("invalid result shape")
    fields = raw["requirements"]
    types = {"budget_cents": (int,), "start_date": (str,), "horizon_days": (int,),
             "location": (str, type(None)), "coverage_policy": (str,)}
    if any(field not in types or type(value) not in types[field] for field, value in fields.items()):
        raise ValueError("invalid result field")
    if fields.keys() - types.keys():
        raise ValueError("unknown result field")
    return {"decision": raw["decision"], "requirements": fields}


def canonical_card(raw):
    if raw == {"decision": "block"}:
        return {"decision": "block", "requirements": {}}
    keys = {"decision", "usd", "first", "last", "site", "coverage"}
    if type(raw) is not dict or set(raw) != keys or raw["decision"] != "review":
        raise ValueError("invalid card shape")
    if not isinstance(raw["usd"], str) or not re.fullmatch(CARD_SCHEMA["oneOf"][1]["properties"]["usd"]["pattern"], raw["usd"]):
        raise ValueError("invalid dollar amount")
    requirements = {"budget_cents": int(Decimal(raw["usd"]) * 100)}
    first, last, site, coverage = (raw[key] for key in ("first", "last", "site", "coverage"))
    if first != MISSING or last != MISSING:
        if first not in DATE_VALUES or last not in DATE_VALUES or first > last:
            raise ValueError("invalid date span")
        requirements.update(start_date=first, horizon_days=DATE_VALUES.index(last) - DATE_VALUES.index(first) + 1)
    if site != MISSING:
        if site not in {"all", "north", "south"}:
            raise ValueError("invalid site")
        requirements["location"] = None if site == "all" else site
    if coverage != MISSING:
        policies = {"full": "require_full_coverage", "shortages": "allow_shortages"}
        if coverage not in policies:
            raise ValueError("invalid coverage")
        requirements["coverage_policy"] = policies[coverage]
    return {"decision": "review", "requirements": requirements}


ARMS = {"direct": (SYSTEM, SCHEMA, canonical_direct),
        "card": (CARD_SYSTEM, CARD_SCHEMA, canonical_card)}
SETTINGS = {"temperature": 0, "seed": 317, "num_ctx": 4096, "num_predict": 180}


def propose(client, model, arm, row):
    system, schema, decoder = ARMS[arm]
    started = perf_counter()
    try:
        body = client.post("/api/chat", json={
            "model": model, "stream": False, "format": schema, "options": SETTINGS,
            "messages": [{"role": "system", "content": system}, {"role": "user", "content": row["prompt"]}],
        }).raise_for_status().json()
        raw_text = body["message"]["content"]
        elapsed = (perf_counter() - started) * 1000
        evidence = {"raw": raw_text, "elapsed_ms": round(elapsed, 3)}
        keys = ("prompt_eval_count", "eval_count", "total_duration", "load_duration", "eval_duration", "done_reason")
        evidence.update({key: body[key] for key in keys if key in body})
        try:
            evidence.update(decoder(json.loads(raw_text)))
        except (TypeError, ValueError, KeyError) as error:
            evidence.update(decision="error", error=type(error).__name__)
        return {**row, **evidence}
    except (TypeError, ValueError, KeyError, httpx.HTTPError) as error:
        return {**row, "decision": "error", "error": type(error).__name__,
                "elapsed_ms": round((perf_counter() - started) * 1000, 3)}


def summarize(rows):
    result = score(rows)
    result["invalid"] = sum(row["decision"] == "error" for row in rows)
    result["solver_calls"] = 0
    times = sorted(row["elapsed_ms"] for row in rows)
    if times:
        result["median_ms"] = median(times)
        result["p95_ms"] = times[(95 * len(times) - 1) // 100]
    available = [row for row in rows if row.get("eval_duration") and row.get("eval_count")]
    if available:
        result["median_generation_tokens_per_second"] = median(
            row["eval_count"] * 1e9 / row["eval_duration"] for row in available
        )
    return result


def run_local(client, models, rows):
    status = client.get("/api/status").raise_for_status().json()
    if status.get("cloud", {}).get("disabled") is not True:
        raise ValueError("Require a loopback Ollama server with cloud explicitly disabled.")
    installed = client.get("/api/tags").raise_for_status().json()["models"]
    names = {entry["name"].lower() for entry in installed
             if not entry.get("remote_host") and not entry.get("remote_model")
             and "cloud" not in entry["name"].lower().split(":")[-1]}
    for model in models:
        if model.lower() not in names:
            raise ValueError(f"Requested model is absent from local Ollama inventory: {model}")
    results = {}
    for model in models:
        # A fixed development case preloads model weights outside the measured rows.
        warmup = propose(client, model, "direct", cases()[0])
        by_arm = {arm: [] for arm in ARMS}
        for index, row in enumerate(rows):
            for arm in (("direct", "card") if index % 2 == 0 else ("card", "direct")):
                by_arm[arm].append(propose(client, model, arm, row))
        running = client.get("/api/ps").raise_for_status().json()["models"]
        results[model] = {"warmup": warmup, "runtime_models": running, "arms": {
            arm: {suite: summarize([row for row in arm_rows if row["suite"] == suite])
                  for suite in ("historical-held", "new-language")}
            for arm, arm_rows in by_arm.items()
        }}
    version = client.get("/api/version").raise_for_status().json()["version"]
    return {"version": version, "cloud_disabled": True, "installed": installed, "settings": SETTINGS, "models": results,
            "external_inference_calls": 0}


def manifest(rows):
    inputs = {"cases": rows, "direct": {"prompt": SYSTEM, "schema": SCHEMA},
              "card": {"prompt": CARD_SYSTEM, "schema": CARD_SCHEMA}, "settings": SETTINGS}
    return {"sha256": sha256(json.dumps(inputs, sort_keys=True).encode()).hexdigest(), **inputs}


def write(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, indent=2, ensure_ascii=False) + "\n")


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--mode", choices=("manifest", "development", "live", "guarded"), required=True)
    parser.add_argument("--base-url", default="http://127.0.0.1:11659")
    parser.add_argument("--model", action="append")
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    rows = selected_cases()
    frozen = manifest(rows)
    if args.mode == "manifest":
        write(args.output, frozen)
        return
    if args.mode == "guarded":
        results = list(production(rows))
        write(args.output, {"manifest_sha256": frozen["sha256"], "results": {
            suite: score([row for row in results if row["suite"] == suite])
            for suite in ("historical-held", "new-language")
        }, "emitted_run_ids": [row["id"] for row in results if row["run_id"]]})
        return
    address = urlsplit(args.base_url)
    if (address.scheme != "http" or address.hostname not in {"127.0.0.1", "localhost", "::1"}
            or address.path or address.username or address.password or address.query or address.fragment):
        parser.error("Use a local loopback Ollama URL without a path or credentials.")
    if args.mode == "development":
        rows = [{**row, "suite": "historical-held"} for row in cases() if row["partition"] == "development"][:15]
    with httpx.Client(base_url=args.base_url, timeout=30, trust_env=False, follow_redirects=False) as client:
        result = run_local(client, args.model or ["qwen2.5:1.5b"], rows)
    write(args.output, {"manifest_sha256": frozen["sha256"], "mode": args.mode, **result})


if __name__ == "__main__":
    main()
