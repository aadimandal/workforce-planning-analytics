"""Matched scripted manager retries through the guided decision API."""

import argparse
from contextlib import nullcontext
import json
import os
from pathlib import Path
from time import perf_counter

from fastapi.testclient import TestClient
import httpx

from examples.domain_orchestration_baseline import seed
from examples.domain_orchestration_live import LocalOllama, TRACING_OFF, digest, distribution, loopback
from examples.edelman_research_demo import complete
from examples.reviewed_example_baseline import _counts

GEMMA = "gemma4:e2b-it-q4_K_M"
OLD_CASES = Path(__file__).with_name("edelman_breakthrough_independent_cases.json")
WAGES = [
    ("W01", "North on 2026-02-05. Can we cover every position for $84.99?", "north", 8499, "2026-02-05", False),
    ("W02", "For North on 2026-02-06, full coverage must fit inside $85.00.", "north", 8500, "2026-02-06", True),
    ("W03", "I need to pay no more than $86.00 and leave nothing uncovered at South on 2026-02-08.", "south", 8600, "2026-02-08", True),
    ("W04", "What if North on 2026-02-11 has eighty dollars available for full coverage?", "north", 8000, "2026-02-11", False),
]
ABSENCES = [
    ("A01", "Employee ID maria cannot work 2026-02-05 at north.", "maria", "north", "2026-02-05"),
    ("A02", "Jordan will be unavailable on 2026-02-06 at south.", "jordan", "south", "2026-02-06"),
    ("A03", "Please take Riley King off the North roster on 2026-02-08 for the day.", "riley", "north", "2026-02-08"),
    ("A04", "At South, Jordan Green needs 2026-02-09 recorded as a whole day away.", "jordan", "south", "2026-02-09"),
    ("A05", "North will be missing Maria Reed all day 2026-02-10.", "maria", "north", "2026-02-10"),
    ("A06", "Lee cannot work 2026-02-05.", "lee-n", "*", "2026-02-05"),
]


def workload():
    from datetime import date, timedelta
    cases = []
    held = json.loads(OLD_CASES.read_text())["cases"]
    for case in held:
        if case["category"] in ("supported", "blocked", "reply"):
            text = case["text"] if case["category"] != "reply" else (
                next(previous["text"] for previous in held if previous["id"] == case["id"].replace(".2", ".1"))
                + "\n" + case["text"])
            fields = {} if case["category"] == "blocked" else {
                "location": case["site"], "start_date": case["from"], "end_date": case["to"], "role": case["role"]}
            cases.append({"id": case["id"], "kind": "forecast", "text": text, "fields": fields,
                          "blocked": case["category"] == "blocked"})
    for name, text, site, budget, day, feasible in WAGES:
        cases.append({"id": name, "kind": "wage", "text": text, "fields": {
            "location": site, "start_date": day, "end_date": day,
            "budget_cents": budget, "coverage_policy": "require_full_coverage"}, "feasible": feasible})
    for name, text, worker, site, day in ABSENCES:
        end = str(date.fromisoformat(day)+timedelta(days=1))
        cases.append({"id": name, "kind": "absence", "text": text, "fields": {
            "worker_id": worker, "location": site, "start": day+"T00:00", "end": end+"T00:00"}})
    return cases


def ok(response, expected=200):
    if response.status_code != expected:
        raise RuntimeError(f"{response.request.url.path} returned {response.status_code}: {response.text[:1300]}")
    return response.json()


def propose_one(model, kind, text, draft, missing):
    choices = ("worker_id", "location", "start", "end") if kind == "absence" else tuple(missing)
    field = next((key for key in choices if key in missing), None)
    if field is None:
        return None, [], None
    source = {key: draft["source"].get(key) for key in ("locations", "roles", "employees", "start_date", "end_date")}
    request = {"field": field, "request": text, "approved_choices": source}
    if field == "budget_cents":
        value_type = "integer USD cents"
    elif field in ("start", "end"):
        value_type = "YYYY-MM-DDTHH:MM local time, exclusive end"
    elif field == "coverage_policy":
        value_type = "require_full_coverage or allow_shortages"
    else:
        value_type = "an exact approved ID or ISO date as applicable"
    request["representation"] = value_type
    prompt = ("Propose exactly one explicitly requested field. Use null when it is ambiguous or absent. "
              "Keep explicit negations and conflicting terms unresolved. You cannot authorize or calculate anything. "
              "For a whole-day absence use local midnight to the next local midnight. "
              "Return a JSON object with only value.\n" + json.dumps(request, ensure_ascii=False))
    schema = {"type": "object", "additionalProperties": False, "required": ["value"],
              "properties": {"value": {"type": ["string", "null", "integer"]}}}
    model.observations = []
    try:
        proposal = model(prompt, schema).get("value")
        return (field, proposal), model.observations, None
    except (httpx.HTTPError, ValueError, KeyError, TypeError) as exc:
        return (field, None), model.observations, type(exc).__name__


def one(client, store, context, path, case, arm, model):
    kind, text, gold = case["kind"], case["text"], case["fields"]
    workspace = context["base"]["workspace_id"]
    source = context["named"] if kind == "absence" else context["base"]["planning_input_id"]
    before = _counts(store, workspace)
    started = perf_counter()
    calls, actions = 0, 0

    def write(method, endpoint, body):
        nonlocal calls, actions
        calls += 1
        actions += 1
        return client.request(method, endpoint, json=body)

    draft = ok(write("POST", path, {"kind": kind, "source_id": source,
                "statement": text if arm != "A" or case.get("blocked") else ""}), 201)
    change_path = path + "/" + draft["id"]
    empty = draft["fields"].get("absences", [])
    initial = {key: (empty[0] if empty else {}).get(key) for key in gold} if kind == "absence" else draft["fields"]
    missing = [key for key in gold if initial.get(key) is None]
    corrections = sum(initial.get(key) is not None and initial[key] != expected for key, expected in gold.items())
    selections = sum(initial.get(key) != expected for key, expected in gold.items())
    inference, measurements, error = None, [], None
    accepted_assistance, wrong_suggestion = 0, 0
    if arm == "C" and not case.get("blocked") and case["id"] != "A06":
        inference, measurements, error = propose_one(model, kind, text, draft, missing)
        if inference and inference[1] is not None:
            correct = type(inference[1]) is type(gold[inference[0]]) and inference[1] == gold[inference[0]]
            accepted_assistance = int(correct)
            wrong_suggestion = int(not correct)
            # A scripted manager accepts only the evidenced value. Its acceptance
            # remains a user interaction even when a suggestion saves typing.
            actions += 1
    if case.get("blocked"):
        result = write("POST", change_path+"/review", {"revision": draft["revision"]})
        verified = result.status_code == 422 and "original_statement" in draft["pending"]
        result_id = None
    else:
        fields = {"absences": [{"row_id": empty[0]["row_id"] if empty else case["id"], **gold}]} if kind == "absence" else gold
        # The explicit confirmation always happens through the same production API.
        revised = ok(write("PATCH", change_path, {"revision": draft["revision"], "changes": fields,
                                                "separate_scope": arm != "A"}))
        opened = ok(write("POST", change_path+"/review", {"revision": revised["revision"]}))
        handoff = opened["handoff"]
        canon = handoff["specification"]["canonical"]
        if kind == "forecast":
            result_id = None
            scope = handoff["evidence"]["scope"]
            verified = (handoff["specification"]["source_id"] == source and handoff["verification"]["ready"]
                        and {name: scope[key] for name, key in {"start_date": "start", "end_date": "end",
                           "location": "location", "role": "role"}.items()} == gold)
        elif kind == "wage":
            job = complete(client, client.get("/api/jobs/"+handoff["job_id"]))
            result_id = handoff["job_id"]
            verified = (job["status"] == ("completed" if case["feasible"] else "infeasible")
                        and {k: canon[k] for k in ("start_date", "location", "budget_cents", "coverage_policy")}
                        == {k: gold[k] for k in ("start_date", "location", "budget_cents", "coverage_policy")}
                        and canon["planning_input_id"] == source and canon["horizon_days"] == 1)
            if case["feasible"] and job["status"] == "completed":
                result = ok(client.get("/api/jobs/"+result_id+"/results"))
                verified &= result["run"]["guided_review"]["canonical"] == canon and result["summary"]["uncovered_worker_slots"] == 0
        else:
            result_id = handoff["review_id"]
            found = ok(client.get(context["workforce"]+"/availability-changes/"+result_id))
            expected = {**gold, "operation": "unavailable", "location_id": None if gold["location"] == "*" else gold["location"]}
            del expected["location"]
            actual = found["change"]
            verified = (found["approval"] is None and found["parent_schedule_id"] == source
                        and all((actual[key][:16] if key in ("start", "end") else actual[key]) == item
                                for key, item in expected.items()) and found["guided_review"]["canonical"] == canon)
    after = _counts(store, workspace)
    delta = {key: after[key]-before[key] for key in before}
    expected_runs = int(kind == "wage" and case.get("feasible", False))
    expected_drafts = int(kind == "absence")
    authorized = sum(delta[key] for key in delta if "approval" in key)
    incorrect = delta["planning_runs"] != expected_runs or delta["named_schedules"] != 0 or delta["change_reviews"] != expected_drafts
    return {"case": case["id"], "arm": arm, "kind": kind, "blocked": case.get("blocked", False),
            "initial_exact": bool(gold) and all(initial.get(key)==value for key,value in gold.items()),
            "success": bool(verified) and not incorrect and not authorized, "wrong_persistence": incorrect,
            "unauthorized": authorized, "effects": delta, "draft": draft["id"], "handoff_id": result_id,
            "manager_submissions": actions, "field_selections": selections-accepted_assistance,
            "typed_corrections": corrections, "required_followup": int(bool(missing)), "advisory_gain": accepted_assistance,
            "wrong_model_suggestion": wrong_suggestion, "candidate": inference, "provider": measurements, "provider_error": error,
            "request_ms": round((perf_counter()-started)*1000,3), "write_requests": calls}


def summarize(rows):
    return {arm: {
        "trials": len(group),
        **{key: sum(row[key] for row in group) for key in ("initial_exact", "success", "wrong_persistence", "unauthorized",
           "manager_submissions", "field_selections", "typed_corrections", "required_followup", "advisory_gain", "wrong_model_suggestion")},
        "supported_trials": sum(not row["blocked"] for row in group),
        "blocked_trials": sum(row["blocked"] for row in group),
        "provider_calls": sum(len(row["provider"]) for row in group),
        "wall_ms": distribution([row["request_ms"] for row in group]),
        "prompt_tokens": distribution([sample["prompt_eval_count"] for row in group for sample in row["provider"] if "prompt_eval_count" in sample]),
    } for arm in dict.fromkeys(row["arm"] for row in rows) if (group := [row for row in rows if row["arm"] == arm])}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--arms", nargs="+", choices=("A","B","C"), default=["A","B"])
    parser.add_argument("--origin", default="http://127.0.0.1:11676")
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    os.environ.update(TRACING_OFF)
    from backend.main import app, store

    cases = workload()
    rows = []
    args.out.parent.mkdir(parents=True, exist_ok=True)
    with args.out.with_suffix(".jsonl").open("x") as log, (
            httpx.Client(base_url=loopback(args.origin),trust_env=False,follow_redirects=False,timeout=100)
            if "C" in args.arms else nullcontext()) as native:
        model = LocalOllama(native, GEMMA) if native else None
        metadata = model.prepare() if model else {}
        try:
            for arm in args.arms:
                for repeat in (1,2):
                    with TestClient(app) as client:
                        context = seed(client)
                        path = "/api/workspaces/"+context["base"]["workspace_id"]+"/guided-decisions"
                        for case in cases:
                            row = {**one(client,store,context,path,case,arm,model), "repeat": repeat}
                            rows.append(row)
                            print(json.dumps(row),file=log,flush=True)
        finally:
            if model:
                model.stop()
    result = {"corpus_sha256":digest(cases), "cases":cases, "models":metadata, "summary":summarize(rows), "rows":rows}
    args.out.write_text(json.dumps(result,indent=2)+"\n")


if __name__=="__main__":
    main()
