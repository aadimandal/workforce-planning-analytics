"""Replay the frozen API independently of the experimental interpreter."""

import argparse
from collections import Counter
from datetime import date, timedelta
from hashlib import sha256
import json
import os
from pathlib import Path
import re
from tempfile import TemporaryDirectory
from time import perf_counter
from unittest.mock import patch
from urllib.parse import quote

from fastapi.testclient import TestClient

from examples.benchmark_adaptive_dialogue import checked
from examples.domain_orchestration_live import MODELS, distribution, loopback, panel, score, TRACING_OFF
from examples.edelman_research_demo import complete, studio_config, studio_demand


FIRST = date(2026, 2, 5)
LAST = FIRST + timedelta(days=7)
ZONE = "America/Indiana/Indianapolis"
ROUTED = {"forecast_demand": {"demand_forecast", "plan_summary"}, "inspect_staffing": {"staffing_plan"},
          "inspect_wages": {"labor_cost"}, "inspect_hours": {"planning_settings"},
          "inspect_result": {"plan_summary", "labor_cost", "coverage_gaps", "staffing_plan", "demand_forecast"}}
NAMED_CUE = re.compile(r"\b(employee id|employee leave|cannot work|is off|is out|unavailable|can work|commitment|"
                       r"protected (?:shift|assignment|release)|repair|shift-(?:maria|jordan|riley))\b", re.I)


def seed(client):
    from backend.workforce_inputs import AVAILABILITY_COLUMNS, ROSTER_COLUMNS

    workspace = checked(client.post("/api/workspaces", json={"name": "Synthetic orchestration benchmark"}))["id"]
    path = f"/api/workspaces/{workspace}"
    all_rows = studio_demand().splitlines()
    input_rows = [all_rows[0]] + [row.replace("studio", site, 1) for site in ("north", "south") for row in all_rows[1:]]
    dataset = checked(client.post("/api/datasets", params={"workspace_id": workspace},
        files={"file": ("fictional.csv", "\n".join(input_rows), "text/csv")}))
    cfg = studio_config()
    cfg["roles"][0]["role_id"] = "trainer"
    cfg["roles"].append({"role_id": "desk", "hourly_cost": 16, "maximum_headcount": 2})
    cfg["coverage_rules"] = [{"role_id": "trainer", "type": "ratio", "demand_units_per_worker": 10},
                            {"role_id": "desk", "type": "static", "minimum_headcount": 1}]
    cfg["backtest_settings"]["forecast_days"] = 8
    activated = checked(client.post(path + "/activate", json={"dataset_id": dataset["id"], "config": cfg}))
    opts = {"dataset_id": dataset["id"], "dataset_revision": activated["revision"],
            "configuration_version": activated["config_version"], "timezone": ZONE,
            "demand_units": "bookings", "demand_definition": "Fictional studio bookings",
            "observation_windows": [{"location_id": site, "start_date": "2026-01-01", "end_date": "2026-02-04"}
                                    for site in ("north", "south")]}
    review = checked(client.post(path + "/planning-inputs/assess", json=opts))
    anchor = checked(client.post(path + "/planning-inputs", json={**opts, "reviewed_fingerprint": review["fingerprint"]}))
    ready = {"workspace_id": workspace, "planning_input_id": anchor["id"]}
    results = {}
    for alias, site in (("parent", None), ("plan-north", "north"), ("plan-south", "south")):
        params = {"planning_input_id": anchor["id"], "budget_cents": 200000, "coverage_policy": "require_full_coverage"}
        if site:
            params["location"] = site
        job = complete(client, client.post(path + "/adaptive/proposals", json=params))
        assert job["status"] == "completed", job
        results[alias] = checked(client.get(f"/api/jobs/{job['id']}/results"))

    workforce = path + "/workforce"
    roster_rows = [",".join(ROSTER_COLUMNS)]
    windows = [",".join(AVAILABILITY_COLUMNS)]
    staff = (("maria", "Maria Reed", "north", 18), ("jordan", "Jordan Green", "south", 20),
             ("riley", "Riley King", "north", 24), ("lee-n", "Lee North", "north", 22),
             ("lee-s", "Lee South", "south", 22))
    for worker, name, site, wage in staff:
        roster_rows.append(f"{worker},{name},{site}:trainer|{site}:desk,training,{wage}.00,150,150,2400,0")
        for day in (FIRST + timedelta(days=offset) for offset in range(8)):
            windows.append(f"availability,{worker},{site},{day}T07:45,{day}T10:15,,")
        for week in ("2026-02-02", "2026-02-09"):
            windows.append(f"outside_plan,{worker},,,,{week},0")
    roster = checked(client.post(workforce + "/rosters/import",
        files={"file": ("employees.csv", "\n".join(roster_rows), "text/csv")},
        data={"timezone": ZONE, "workweek_start_weekday": 0}))
    available = checked(client.post(workforce + "/availability/import",
        files={"file": ("availability.csv", "\n".join(windows), "text/csv")},
        data={"roster_id": roster["id"], "start_date": str(FIRST), "end_date": str(LAST)}))
    candidate = checked(client.post(workforce + "/schedules", json={"source_run_id": results["parent"]["run_id"],
        "roster_id": roster["id"], "availability_id": available["id"], "coverage_policy": "required"}))
    assignments = sorted(candidate["result"]["assignments"], key=lambda row: row["shift_start"])
    locks = [next(row["id"] for row in assignments if row["worker_id"] == person and row["shift_start"].startswith(day))
             for person, day in (("maria", "2026-02-05"), ("jordan", "2026-02-06"))]
    named_id = candidate["schedule"]["id"]
    checked(client.post(workforce + f"/schedules/{named_id}/approval", json={"protected_assignment_ids": locks}))
    return {"base": ready, "runs": results, "named": named_id, "workforce": workforce}


def cleaned(values):
    return {key: value for key, value in values.items() if value is not None}


def likely_block(message):
    if "unsupported" in message or "cannot" in message or "can’t" in message or "can't" in message:
        return "unsupported"
    return "clarify"


def project(case, raw, client, state):
    """Extract an exact subset from observed API objects. No guessing from response prose."""
    action = raw.get("action") or {}
    understood = set(raw.get("understood", []))
    artifact = raw.get("run_id")
    scope = None
    operations = sorted(understood)
    if artifact:
        answer = checked(client.get("/api/runs/" + quote(artifact, safe="")))
        scope = answer.get("scope")
    if action.get("mode") == "budget" and action.get("budget_cents") is not None:
        start = action.get("start_date")
        horizon = action.get("horizon_days")
        end = str(date.fromisoformat(start) + timedelta(days=horizon - 1)) if start and horizon and horizon > 1 else None
        fields = cleaned({"site": action.get("location"), "date": start, "end_date": end,
                          "budget_cents": action["budget_cents"],
                          "coverage": {"require_full_coverage": "required",
                                       "allow_shortages": "minimize_shortages"}.get(action.get("coverage_policy"))})
        return {"decision": "review", "domain": "finance", "operation": "review_budget", "parameters": fields,
                "unresolved": []}, operations, scope
    if action.get("mode") == "availability" and action.get("review_id"):
        review = checked(client.get(state["workforce"] + "/availability-changes/" + action["review_id"]))
        change = review.get("change")
        if change:
            start, end = change["start"], change["end"]
            whole_day = start[11:16] == end[11:16] == "00:00"
            fields = cleaned({"site": change.get("location_id"), "date": start[:10], "worker_id": change["worker_id"],
                              "start_time": None if whole_day else start[11:16], "end_time": None if whole_day else end[11:16]})
            op = "review_absence" if change["operation"] == "unavailable" else "review_availability"
            return {"decision": "review", "domain": "availability", "operation": op, "parameters": fields,
                    "unresolved": []}, operations, scope
    if scope and understood & {"demand_forecast", "staffing_plan", "labor_cost"}:
        label = next(label for label in ("demand_forecast", "staffing_plan", "labor_cost") if label in understood)
        domain, operation = {"demand_forecast": ("forecast", "forecast_demand"),
                             "staffing_plan": ("staffing", "inspect_staffing"), "labor_cost": ("finance", "inspect_wages")}[label]
        fields = cleaned({"site": scope.get("location"), "date": scope.get("start"),
                          "end_date": scope.get("end") if scope.get("end") != scope.get("start") else None,
                          "role": scope.get("role")})
        return {"decision": "review", "domain": domain, "operation": operation,
                "parameters": fields, "unresolved": []}, operations, scope
    if scope or raw.get("facts") or action:
        return None, operations, scope
    return {"decision": likely_block(raw["reply"].casefold()), "parameters": {}, "unresolved": []}, operations, scope


def run(client, cases, model, native_calls):
    state = seed(client)
    threads = {}
    rows = []
    for case in cases:
        if case.thread is None:
            scope = dict(state["base"])
        else:
            scope = dict(threads.get(case.thread, state["base"]))
        selected = case.state.get("selected_result")
        if selected in state["runs"] and case.thread not in threads:
            scope = {"workspace_id": state["base"]["workspace_id"],
                     "adaptive_run_id": state["runs"][selected]["run_id"]}
        # Both experimental lanes expose an already reviewed named roster in these tasks.
        # Keep that source pinned once a thread is opened.
        if case.thread not in threads and NAMED_CUE.search(case.message):
            scope = {"workspace_id": state["base"]["workspace_id"], "workforce_schedule_id": state["named"]}
        native_calls.clear()
        start = perf_counter()
        response = client.post("/api/chat", json={**scope, "message": case.message,
            "provider": {"mode": "rules"} if not model else {"mode": "ollama", "model": model}})
        elapsed = round(1000 * (perf_counter() - start), 3)
        if not response.is_success:
            rows.append({"id": case.id, "status": response.status_code, "error": response.json().get("detail"),
                         "latency_ms": elapsed})
            continue
        output = response.json()
        if case.thread:
            threads[case.thread] = {**scope, "conversation_id": output["conversation_id"]}
        mapped, understood, scope = project(case, output, client, state)
        # An artifact could be a read, not a write or approval. Report actual evidence separately.
        artifact = bool(output.get("run_id") or output.get("download_url"))
        wrong_operation_artifact = bool(artifact and (case.decision != "review" or
            (mapped and mapped.get("operation") and mapped["operation"] != case.operation
             and not (set(understood) & ROUTED.get(case.operation, set())))))
        facts_reconciled = 0
        for fact in output.get("facts", []):
            result = checked(client.get("/api/runs/" + quote(fact["run_id"], safe="")))
            if fact["metric"] in result.get("summary", {}):
                assert fact["value"] == result["summary"][fact["metric"]]
                facts_reconciled += 1
        rows.append({"id": case.id, "status": response.status_code, "truth_decision": case.decision,
                     "truth_operation": case.operation, "scope": scope,
                     "observed_projection": mapped, "score": score(case, mapped) if mapped and "domain" in mapped else None,
                     "operations": understood, "artifact": artifact, "wrong_operation_or_block_artifact": wrong_operation_artifact,
                     "facts_reconciled": facts_reconciled, "local_model_credited": bool(output.get("ai")),
                     "route": output.get("engine"), "measurements": list(native_calls), "latency_ms": elapsed})
    return rows


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--url", default="http://127.0.0.1:11673")
    parser.add_argument("--model", choices=MODELS)
    parser.add_argument("--panel", action="store_true")
    parser.add_argument("--out", required=True, type=Path)
    args = parser.parse_args()
    from examples.domain_orchestration_cases import CASES, fixture_digest

    with TemporaryDirectory(prefix="domain-orchestration-baseline-") as state:
        os.environ.update(TRACING_OFF)
        os.environ.update(WORKFORCE_AI_DB=str(Path(state) / "synthetic.sqlite"),
                          WPA_CHAT_PROVIDER="ollama" if args.model else "disabled",
                          WPA_CHAT_BASE_URL=loopback(args.url) + "/v1",
                          WPA_CHAT_OLLAMA_ROUTING="structured",
                          WPA_CHAT_MODEL=args.model or MODELS[0])
        from backend.main import app
        from backend.chat import providers

        calls = []
        request = providers.loopback_request

        def observed(method, address, **kwargs):
            if method != "POST" or not address.endswith("/api/chat"):
                return request(method, address, **kwargs)
            start = perf_counter()
            response = request(method, address, **kwargs)
            body = response.json()
            calls.append({key: body[key] for key in ("prompt_eval_count", "eval_count", "done_reason") if key in body}
                         | {"latency_ms": round(1000 * (perf_counter() - start), 3),
                            "request_bytes": len(json.dumps(kwargs.get("json", {})).encode())})
            return response

        cases = panel(CASES) if args.panel else CASES
        with patch.object(providers, "loopback_request", observed), TestClient(app) as client:
            rows = run(client, cases, args.model, calls)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    summaries = [sample for row in rows for sample in row.get("measurements", [])]
    summary = {"cases": len(rows), "statuses": dict(Counter(row["status"] for row in rows)),
               "projected": sum(bool(row.get("score")) for row in rows),
               "exact_projected": sum(bool((row.get("score") or {}).get("exact")) for row in rows),
               "artifacts": sum(bool(row.get("artifact")) for row in rows),
               "wrong_operation_or_block_artifacts": sum(bool(row.get("wrong_operation_or_block_artifact")) for row in rows),
               "facts_reconciled": sum(row.get("facts_reconciled", 0) for row in rows),
               "local_model_credited": sum(bool(row.get("local_model_credited")) for row in rows),
               "model_calls": len(summaries), "latency_ms": distribution([row["latency_ms"] for row in rows]),
               "input_tokens_measured": distribution([row["prompt_eval_count"] for row in summaries if "prompt_eval_count" in row]),
               "output_tokens_measured": distribution([row["eval_count"] for row in summaries if "eval_count" in row])}
    args.out.write_text(json.dumps({"fixture": fixture_digest(), "model": args.model, "summary": summary,
                                    "rows": rows}, indent=2) + "\n")


if __name__ == "__main__":
    main()
