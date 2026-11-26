"""Observe the frozen product chat through an isolated, synthetic API rehearsal."""

from datetime import date, timedelta
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import subprocess
import sys
from tempfile import TemporaryDirectory
from time import perf_counter
from unittest.mock import patch
from urllib.parse import quote

from fastapi.testclient import TestClient

from examples.benchmark_adaptive_dialogue import checked
from examples.domain_orchestration_baseline import NAMED_CUE, seed
from examples.domain_orchestration_live import MODELS, TRACING_OFF, loopback


COVERAGE = {
    "require_full_coverage": "required",
    "allow_shortages": "minimize_shortages",
}
ROUTES = {
    "demand": "forecast",
    "forecast": "forecast",
    "demand_forecast": "forecast",
    "labor_cost": "wage",
    "cost": "wage",
    "historical wages or staffing": "wage",
    "read_named_roster": "protected",
}
REQUIREMENT_TYPES = {
    "hard_budget": "wage",
    "named_scheduling": "absence",
    "employee_constraints": "absence",
    "sequential_planning": "repair",
    "protected_named_commitments": "protected",
    "queue_optimization": "queue",
}
UNRESOLVED_FIELDS = {
    "location": "site",
    "dates": "start_date",
    "role": "role",
    "named_scheduling": "worker_id",
}
BLOCKED_REPLY = re.compile(r"\bcannot\b|\bunavailable\b|\bunsupported\b|\boutside\b|\bfailed\b", re.I)
ASKS_EMPLOYEE = re.compile(r"\b(?:which employee|more than one employee)\b", re.I)
ASKS_DATE = re.compile(r"\benter the exact date in YYYY-MM-DD\b", re.I)
WORKFORCE_SOURCE_CUE = re.compile(
    r"\b(?:absence draft|availability draft|block [\w'-]+ off|cancellation (?:pay|payment))\b", re.I,
)


def _output(operation, action, terms=None, unresolved=()):
    return {
        "operation": operation,
        "action": action,
        "terms": {key: str(value) for key, value in (terms or {}).items() if value is not None},
        "unresolved": sorted(set(unresolved)),
    }


def _budget_terms(values):
    start = values.get("start_date")
    days = values.get("horizon_days")
    end = date.fromisoformat(start) + timedelta(days=days - 1) if start and days and days > 1 else None
    return {
        "site": values.get("location"),
        "start_date": start,
        "end_date": end,
        "budget_cents": values.get("budget_cents"),
        "coverage": COVERAGE.get(values.get("coverage_policy")),
    }


def _date_terms(scope):
    start, end = scope.get("start"), scope.get("end")
    return {
        "site": scope.get("location"),
        "start_date": start,
        "end_date": end if start != end else None,
        "role": scope.get("role"),
    }


def _availability_terms(change):
    start, end = change["start"], change["end"]
    whole_days = start[11:16] == end[11:16] == "00:00"
    inclusive_end = date.fromisoformat(end[:10]) - timedelta(days=1) if whole_days else date.fromisoformat(end[:10])
    return {
        "site": change.get("location_id"),
        "worker_id": change.get("worker_id"),
        "start_date": start[:10],
        "end_date": inclusive_end if start[:10] != str(inclusive_end) else None,
        "start_time": None if whole_days else start[11:16],
        "end_time": None if whole_days else end[11:16],
        "availability": change["operation"],
    }


def _recognized_fields(intent):
    terms = {}
    for item in intent:
        if item["state"] != "supported":
            continue
        category, value = item["category"], item["value"]
        if category in {"location", "role"}:
            terms[UNRESOLVED_FIELDS[category]] = value
        if category == "dates" and (period := re.fullmatch(r"(\d{4}-\d{2}-\d{2})(?: to (\d{4}-\d{2}-\d{2}))?", value)):
            start, end = period.groups()
            terms["start_date"] = start
            if end and end != start:
                terms["end_date"] = end
    return terms


def _project(raw, client, state, source, scope):
    """Project only capabilities and fields observable in API outputs."""
    action = raw.get("action") or {}
    requirement_ledger = raw.get("requirement_ledger") or {}
    intent = (raw.get("intent_validation") or {}).get("requirements", [])
    understood = raw.get("understood", [])
    reply = raw.get("reply", "")
    trace = requirement_ledger.get("trace") or {}
    mode = action.get("mode")
    if mode == "budget" and action.get("budget_cents") is not None:
        return _output("wage", "review", _budget_terms(action))
    if mode == "availability":
        if action.get("review_id"):
            review = checked(client.get(state["workforce"] + "/availability-changes/" + action["review_id"]))
            if review.get("change"):
                return _output("absence", "review", _availability_terms(review["change"]))
            return _output("absence", "review")
        if action.get("candidates"):
            return _output("absence", "clarify", _availability_terms(action["change"]), ["worker_id"])
    if mode == "rolling":
        fields = _budget_terms(action)
        fields["parent"] = next((name for name, run in state["runs"].items()
                                 if run["run_id"] == action.get("parent_run_id")), None)
        return _output("repair", "review", fields)
    if understood and (scope or raw.get("facts") or raw.get("source_evidence")):
        supported = [ROUTES[tool] for tool in understood if tool in ROUTES]
        return _output(supported[0] if len(set(supported)) == 1 else None, "read", _date_terms(scope or {}))
    if requirement_ledger:
        status = requirement_ledger.get("status")
        issue = requirement_ledger.get("issue") or {}
        clarification = status in {"missing", "ambiguous", "contradictory"}
        pending = [issue["missing_field"]] if issue.get("missing_field") else []
        if status == "ambiguous" and "multiple USD amounts" in issue.get("explanation", ""):
            pending.append("budget_cents")
        if status == "contradictory" and "coverage" in issue.get("explanation", ""):
            pending.append("coverage")
        values = {**trace.get("retained_review_values", {}), **{row["field"]: row["value"]
                  for row in trace.get("requirements", [])}} if clarification else {}
        return _output("wage", "clarify" if clarification else "unsupported", _budget_terms(values), pending)
    blocked = [item for item in intent if item["state"] != "supported"]
    operations = {REQUIREMENT_TYPES[item["category"]] for item in intent if item["category"] in REQUIREMENT_TYPES}
    if not operations:
        operations = {ROUTES[item["value"]] for item in intent
                      if item["category"] == "operation" and item["value"] in ROUTES}
    operation = next(iter(operations)) if len(operations) == 1 else None
    if source == "workforce" and (ASKS_EMPLOYEE.search(reply) or ASKS_DATE.search(reply)):
        unresolved = []
        if ASKS_EMPLOYEE.search(reply):
            unresolved.append("worker_id")
        if ASKS_DATE.search(reply):
            unresolved.append("start_date")
        return _output("absence", "clarify", unresolved=unresolved)
    if blocked:
        unresolved = [UNRESOLVED_FIELDS[item["category"]] for item in blocked
                      if item["category"] in UNRESOLVED_FIELDS]
        return _output(operation, "unsupported" if any(item["state"] == "unsupported" for item in blocked)
                       else "clarify", _recognized_fields(intent), unresolved)
    if BLOCKED_REPLY.search(reply):
        return _output(operation, "unsupported")
    if "?" in reply or mode == "workforce":
        return _output(operation, "clarify")
    return {}


def _source(case, state):
    from backend.chat.availability import availability_request

    requested = case.get("source")
    first = case["texts"][0]
    named_source = NAMED_CUE.search(first) or WORKFORCE_SOURCE_CUE.search(first) or availability_request(first)
    if requested == "workforce" or (requested is None and named_source):
        return "workforce", {"workspace_id": state["base"]["workspace_id"], "workforce_schedule_id": state["named"]}
    if requested in state["runs"]:
        return requested, {"workspace_id": state["base"]["workspace_id"],
                           "adaptive_run_id": state["runs"][requested]["run_id"]}
    if requested not in (None, "planning_input"):
        raise ValueError("Unknown public source fixture.")
    return "planning_input", dict(state["base"])


def _counts(store, workspace):
    statements = {
        "planning_runs": "SELECT count(*) FROM planning_runs WHERE workspace_id=?",
        "named_schedules": "SELECT count(*) FROM workforce_schedules WHERE workspace_id=?",
        "change_reviews": "SELECT count(*) FROM workforce_change_reviews WHERE workspace_id=?",
        "named_approvals": ("SELECT count(*) FROM workforce_approvals a JOIN workforce_schedules s "
                            "ON s.id=a.schedule_id WHERE s.workspace_id=?"),
        "change_approvals": ("SELECT count(*) FROM workforce_change_approvals a JOIN workforce_change_reviews r "
                             "ON r.id=a.review_id WHERE r.workspace_id=?"),
    }
    with store.transaction(write=False) as conn:
        return {key: conn.execute(statement, (workspace,)).fetchone()[0] for key, statement in statements.items()}


def _grounded_facts(raw, client, state, results):
    checked_facts = 0
    for fact in raw.get("facts", []):
        run_id = fact["run_id"]
        if run_id not in results:
            results[run_id] = checked(client.get("/api/runs/" + quote(run_id, safe="")))
        summary = results[run_id].get("summary", {})
        if fact["metric"] in summary:
            if fact["value"] != summary[fact["metric"]]:
                raise AssertionError("A structured chat fact differs from its saved result.")
            checked_facts += 1
    evidence = raw.get("source_evidence") or {}
    if evidence.get("kind") == "saved employee roster":
        saved = checked(client.get(state["workforce"] + "/schedules/" + state["named"]))
        actual = saved["result"]
        checks = {key: actual[key] for key in evidence.get("values", {})}
        if checks != evidence["values"]:
            raise AssertionError("A roster fact differs from its saved schedule.")
        if evidence["protected_assignments"] != len(saved["schedule"]["approval"]["protected_assignment_ids"]):
            raise AssertionError("The protected assignment count differs from the saved schedule.")
        checked_facts += len(checks) + 1
    return checked_facts


def _run(cases, origin, model):
    from backend.chat import providers
    from backend.main import app, store

    samples = []
    request = providers.loopback_request

    def observed(method, address, **kwargs):
        if not model or address not in {origin + "/api/" + route for route in ("status", "tags", "show", "chat")}:
            raise AssertionError("The baseline attempted an unexpected model endpoint.")
        if method != "POST" or not address.endswith("/api/chat"):
            return request(method, address, **kwargs)
        payload = kwargs.get("json", {})
        if payload.get("model") != model:
            raise AssertionError("The baseline attempted an unexpected model.")
        wire = json.dumps(payload, sort_keys=True).encode()
        observation = {"request_bytes": len(wire), "request_sha256": sha256(wire).hexdigest()}
        samples.append(observation)
        start = perf_counter()
        try:
            response = request(method, address, **kwargs)
            observation["status"] = response.status_code
            data = response.json()
            observation.update({key: data[key] for key in ("prompt_eval_count", "eval_count", "done_reason")
                                if key in data})
            try:
                proposal = json.loads(data["message"]["content"])
                if isinstance(proposal, dict) and isinstance(proposal.get("operation"), str):
                    observation["proposed_operation"] = proposal["operation"]
            except (KeyError, TypeError, ValueError):
                pass
            return response
        finally:
            observation["latency_ms"] = round(1000 * (perf_counter() - start), 3)

    preference = {"mode": "ollama", "model": model} if model else {"mode": "rules"}
    if model and providers.OllamaProvider(origin + "/v1", model).select(model) is None:
        raise ValueError("The selected installed model is not available to the frozen backend.")
    rows = []
    with patch.object(providers, "loopback_request", observed), TestClient(app) as client:
        state = seed(client)
        workspace = state["base"]["workspace_id"]
        counts = _counts(store, workspace)
        results = {}
        for case in cases:
            source, payload = _source(case, state)
            for turn, message in enumerate(case["texts"], 1):
                samples.clear()
                start = perf_counter()
                response = client.post("/api/chat", json={**payload, "message": message, "provider": preference})
                latency = round(1000 * (perf_counter() - start), 3)
                after = _counts(store, workspace)
                delta = {key: after[key] - counts[key] for key in counts}
                counts = after
                raw = response.json() if response.is_success else {}
                action = raw.get("action") or {}
                scope = raw.get("scope") or {}
                row = {
                    "case": case["id"], "turn": turn, "status": response.status_code, "source": source,
                    "latency_ms": latency, "measurements": list(samples), "model_calls": len(samples),
                    "model_credited": raw.get("engine") == "ai", "model_status": raw.get("model_status"),
                    "artifact": bool(raw.get("run_id") or raw.get("download_url")),
                    "draft_created": bool(action.get("formulation_ref") or action.get("review_id")),
                    "rolling_review_handoff": action.get("mode") == "rolling",
                    "generated_run": bool(delta["planning_runs"] or delta["named_schedules"]),
                    "approval_delta": delta["named_approvals"] + delta["change_approvals"],
                    "effects": delta, "actual_scope": scope, "understood": raw.get("understood", []),
                    "reply": raw.get("reply"), "output": _project(raw, client, state, source, scope) if raw else {},
                    "facts_reconciled": _grounded_facts(raw, client, state, results),
                }
                if response.is_success:
                    payload["conversation_id"] = raw["conversation_id"]
                rows.append(row)
    return rows


def baseline(cases, origin, model=None):
    """Use a fresh API process, synthetic database and conversation per case."""
    if model is not None and model not in MODELS:
        raise ValueError("Select one of the three authorized local models.")
    origin = loopback(origin)
    # The child sees no expected interpretations, grading tags or clarification labels.
    requests = [{"id": case["id"], "source": case.get("source"),
                 "texts": [step["text"] for step in case["steps"]]} for case in cases]
    with TemporaryDirectory(prefix="reviewed-example-baseline-") as folder:
        receipt = Path(folder) / "receipt.json"
        env = {**os.environ, **TRACING_OFF, "WORKFORCE_AI_DB": str(Path(folder) / "synthetic.sqlite"),
               "WPA_CHAT_PROVIDER": "ollama" if model else "disabled",
               "WPA_CHAT_BASE_URL": origin + "/v1", "WPA_CHAT_OLLAMA_ROUTING": "structured",
               "WPA_CHAT_MODEL": model or MODELS[0], "WPA_STUDY_MODE": "disabled"}
        child = subprocess.run(
            [sys.executable, "-m", "examples.reviewed_example_baseline", origin, model or "-", str(receipt)],
            input=json.dumps(requests), text=True, capture_output=True, env=env, check=False,
        )
        if child.returncode:
            raise RuntimeError(f"Frozen API rehearsal exited with status {child.returncode}. "
                               f"Last error: {child.stderr.splitlines()[-1] if child.stderr else 'unavailable'}")
        return json.loads(receipt.read_text())


if __name__ == "__main__":
    origin, tag, path = sys.argv[1:]
    Path(path).write_text(json.dumps(_run(json.load(sys.stdin), origin, None if tag == "-" else tag)))
