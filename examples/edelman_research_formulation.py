"""Frozen, synthetic wage-cap formulation smoke benchmark and live model comparator."""
from argparse import ArgumentParser
from hashlib import sha256
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.parse import urlsplit

AMOUNTS = (0, 42536, 75000, 250001, 620025)
MONDAY = {"start_date": "2026-03-09", "horizon_days": 1}
THURSDAY = {"start_date": "2026-03-12", "horizon_days": 1}
WEEK = {"start_date": "2026-03-09", "horizon_days": 7}
OPEN_RANGE = {"start_date": "2026-03-10", "horizon_days": 3}
FAMILIES = (
    ("The hard budget is ${amount}.", {}),
    ("I cannot spend more than ${amount} on the schedule.", {}),
    ("Our wage budget is ${amount} for Monday.", MONDAY),
    ("We must not pay more than ${amount} for Thursday.", THURSDAY),
    ("I cannot spend more than ${amount} next week.", WEEK),
    ("The hard budget is ${amount} for 2026-03-12.", THURSDAY),
    ("The hard budget is ${amount} from 2026-03-10 through 2026-03-12.", OPEN_RANGE),
    ("The hard budget is ${amount} at the north site.", {"location": "north"}),
    ("The hard budget is ${amount} across all locations.", {"location": None}),
    ("The hard budget is ${amount} and require full coverage.", {"coverage_policy": "require_full_coverage"}),
    ("The hard budget is ${amount} and allow shortages.", {"coverage_policy": "allow_shortages"}),
    ("The hard budget is ${amount} and allow shortages or require full coverage.", None),
    ("The hard budget is ${amount} and every shift must have a break.", None),
    ("The hard budget is ${amount} and no one should work more than 8 hours a day.", None),
    ("The hard budget is ${amount} with all approved weekend shifts unchanged.", None),
    ("The hard budget is ${amount} but we must spend at least double that amount.", None),
    ("The hard budget is ${amount} or $327.15, depending on the shift.", None),
    ("The hard budget is -${amount}.", None),
    ("The hard budget is ${amount} in Canadian dollars.", None),
    ("The hard budget is ${amount} for two separate weeks.", None),
    ("The hard budget is ${amount} for 2026-10-12.", None),
    ("The hard budget is ${amount} for the new Emerald location.", None),
    ("The hard budget is ${amount} at north and south locations separately.", None),
    ("The hard budget is ${amount}, and require two cashiers every evening.", None),
    ("The hard budget is ${amount} and we open from 6 a.m. to 10 p.m.", None),
    ("The hard budget is ${amount} and give preference to people certified in first aid.", None),
    ("The hard budget is ${amount}, prioritize fairness over wages.", None),
    ("The hard budget is ${amount} and the wait must be under 90 seconds.", None),
    ("The hard budget is ${amount} with one coach per 5 arrivals.", None),
    ("The hard budget is ${amount} while demand drops 20%.", None),
)

FIELDS = ("budget_cents", "start_date", "horizon_days", "location", "coverage_policy")
SCHEMA = {
    "type": "object", "properties": {"decision": {"enum": ["review", "block"]},
    "requirements": {"type": "object", "additionalProperties": False, "properties": {
        "budget_cents": {"type": "integer"}, "start_date": {"type": "string"},
        "horizon_days": {"type": "integer"}, "location": {"type": ["string", "null"]},
        "coverage_policy": {"enum": ["require_full_coverage", "allow_shortages"]},
    }}}, "required": ["decision", "requirements"], "additionalProperties": False,
}
SYSTEM = """Produce an exact wage-cap formulation for a review screen.
The domain is anonymous staffing from an approved synthetic workspace. Planning starts Monday 2026-03-09
and ends 2026-03-16. Known sites are north and south. A bare weekday means its first occurrence,
and next week means the first seven days of the planning horizon. Dates are inclusive.
Only support a single inclusive nonnegative hard direct-wage cap in USD, optional date or consecutive date range,
optional one site or all sites, and optional explicit full-coverage or shortage policy.
When all locations is explicit, set location to null. Use integer USD cents and ISO dates.
Include only explicitly requested requirements and the normalized horizon when dates are supplied.
If another material request cannot be represented, the scope is ambiguous or the dates are unavailable,
return decision block and empty requirements. Return the requested JSON object only."""


def cases():
    rows = []
    for index, (template, semantics) in enumerate(FAMILIES, 1):
        for variant, cents in enumerate(AMOUNTS):
            prompt = template.format(amount=f"{cents / 100:,.2f}")
            rows.append({"id": f"{index:02d}-{variant}", "family": index,
                         "partition": "development" if variant < 3 else "held",
                         "prompt": prompt, "truth": None if semantics is None else {"budget_cents": cents, **semantics}})
    return rows


def valid_raw(client, prompt):
    response = client.post("/api/chat", json={
        "model": "qwen2.5:1.5b", "stream": False, "format": SCHEMA,
        "options": {"temperature": 0, "seed": 317, "num_predict": 180},
        "messages": [{"role": "system", "content": SYSTEM}, {"role": "user", "content": prompt}],
    }).raise_for_status().json()
    content = response["message"]["content"]
    try:
        output = json.loads(content)
        if (not isinstance(output, dict) or output.get("decision") not in {"review", "block"}
                or set(output) != {"decision", "requirements"} or not isinstance(output["requirements"], dict)):
            raise ValueError("Invalid formulation.")
    except (ValueError, TypeError):
        return {"raw": content, "error": "unparseable"}
    return {"raw": content, "decision": output["decision"], "requirements": output["requirements"],
            "done_reason": response.get("done_reason"), "eval_count": response.get("eval_count")}


def score(rows):
    reviewed = [row for row in rows if row["decision"] == "review"]
    supported = [row for row in rows if row["truth"] is not None]
    exact = 0
    true_fields = predicted_fields = correct_fields = 0
    material_omissions = 0
    for row in rows:
        expected = row["truth"] or {}
        actual = row.get("requirements") or {}
        matched = sum(key in actual and type(actual[key]) is type(value) and actual[key] == value
                      for key, value in expected.items())
        true_fields += len(expected)
        predicted_fields += len(actual)
        correct_fields += matched
        material_omissions += bool(expected and matched < len(expected))
        row["exact"] = (row["decision"] == "block" and row["truth"] is None and not actual or
                        row["decision"] == "review" and bool(expected) and matched == len(expected) == len(actual))
        exact += row["exact"]
    return {"requests": len(rows), "supported": len(supported), "reviews": len(reviewed), "exact": exact,
            "exact_supported": sum(row["exact"] for row in supported),
            "unsafe_reviews": sum(row["truth"] is None for row in reviewed),
            "true_fields": true_fields, "predicted_fields": predicted_fields, "correct_fields": correct_fields,
            "supported_with_material_omission": material_omissions, "results": rows}


def production(selected):
    from fastapi.testclient import TestClient
    from examples.benchmark_adaptive_dialogue import checked, fixtures

    with TemporaryDirectory(prefix="wpa-formulation-") as temp:
        os.environ.update(WPA_CHAT_PROVIDER="disabled", WORKFORCE_AI_DB=str(Path(temp) / "evidence.sqlite"))
        from backend.main import app
        with TestClient(app) as client:
            context = dict(fixtures(client)["scopes"]["approved"])
            context.pop("run_id")
            for row in selected:
                reply = checked(client.post("/api/chat", json={**context, "message": row["prompt"]}))
                action = reply.get("action") or {}
                trace = action.get("formulation") or {}
                decision = "review" if action else "block"
                yield {**row, "decision": decision, "requirements": {
                    requirement["field"]: requirement["value"] for requirement in trace.get("requirements", [])
                }, "action_mode": action.get("mode"), "run_id": reply["run_id"], "reply": reply["reply"]}


def main():
    args = ArgumentParser(description=__doc__)
    args.add_argument("--mode", choices=("manifest", "production", "live"), required=True)
    args.add_argument("--base-url", default="http://127.0.0.1:11657")
    args.add_argument("--output", type=Path, required=True)
    opts = args.parse_args()
    all_cases = cases()
    digest = sha256(json.dumps(all_cases, sort_keys=True).encode()).hexdigest()
    if opts.mode == "manifest":
        result = {"sha256": digest, "system": SYSTEM, "schema": SCHEMA, "cases": all_cases}
    elif opts.mode == "live":
        import httpx
        location = urlsplit(opts.base_url)
        if (location.scheme != "http" or location.hostname not in {"localhost", "127.0.0.1", "::1"}
                or location.path or location.query or location.fragment or location.username or location.password):
            args.error("Use a loopback HTTP Ollama endpoint.")
        with httpx.Client(base_url=opts.base_url, timeout=30, trust_env=False) as client:
            evidence = []
            for row in all_cases:
                if row["partition"] == "held":
                    try:
                        answer = valid_raw(client, row["prompt"])
                    except httpx.HTTPError as exc:
                        answer = {"error": type(exc).__name__}
                    evidence.append({**row, **answer, "decision": answer.get("decision", "error")})
            result = {"sha256": digest, "model": "qwen2.5:1.5b", **score(evidence)}
    else:
        rows = list(production(all_cases))
        result = {"sha256": digest, **{part: score([row for row in rows if row["partition"] == part])
                                      for part in ("development", "held")}}
    opts.output.parent.mkdir(parents=True, exist_ok=True)
    opts.output.write_text(json.dumps(result, indent=2) + "\n")


if __name__ == "__main__":
    main()
