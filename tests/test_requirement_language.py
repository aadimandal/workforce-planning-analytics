"""Independent intent/solver checks for the bounded wage-review language."""
from decimal import Decimal
import json
import os
from pathlib import Path
import subprocess
import sys
from threading import Event

from fastapi.testclient import TestClient

from backend.main import app
import backend.adaptive_planning as adaptive
from test_adaptive_api import approved_data, checked, result, status


def turn(client, context, message, **more):
    payload = {**context, "message": message, "provider": {"mode": "rules"}, **more}
    reply = checked(client.post("/api/chat", json=payload))
    assert not reply["run_id"] and not reply["facts"]
    return reply


def form(action, input_id):
    fields = ("location", "budget_cents", "start_date", "horizon_days", "coverage_policy", "formulation_ref")
    return {"planning_input_id": input_id, **{key: action[key] for key in fields}}


def test_equivalent_compounds_bind_exact_cents_scope_and_source_spans():
    with TestClient(app) as client:
        workspace = checked(client.post("/api/workspaces"))["id"]
        input_id = approved_data(client, workspace)
        ctx = {"workspace_id": workspace, "planning_input_id": input_id}
        one = "At North, for Friday, the wage cap is $700.50 and require full coverage."
        two = "Limit direct labor costs to 700.50 USD on 2026-03-13 in North and cover every required shift."
        three = "At North, for Friday, the wage cap is $700.50 and allow coverage gaps."
        formulations = [turn(client, ctx, text)["action"]["formulation"] for text in (one, two, three)]
        first, second, soft = formulations
        assert first["canonical_fingerprint"] == second["canonical_fingerprint"]
        assert first["canonical_fingerprint"] != soft["canonical_fingerprint"]
        expected = {"budget_cents": (70050, "<=", "USD cents", "hard"),
                    "coverage_policy": ("require_full_coverage", "=", "policy", "hard"),
                    "start_date": ("2026-03-13", "=", "local calendar date", "hard"),
                    "horizon_days": (1, "=", "calendar days", "hard"), "location": ("north", "=", "location ID", "hard")}
        assert {row["field"]: (row["value"], row["operator"], row["units"], row["classification"])
                for row in first["requirements"]} == expected
        for trace in formulations:
            for row in trace["requirements"]:
                start, end = row["source_span"]
                assert row["source_message"][start:end] == row["source_text"]
                assert row["confirmation"] == "required"
                assert row["scope"] == {"start_date": "2026-03-13", "horizon_days": 1, "location": "north",
                                        "location_specified": True}
                assert row["entity_id"] == ("site:north" if row["field"] == "location" else f"input:{input_id}")
        assert next(row for row in soft["requirements"] if row["field"] == "coverage_policy")["classification"] == "soft"


def test_clarification_correction_and_solver_preserve_confirmed_requirements():
    with TestClient(app) as client:
        workspace = checked(client.post("/api/workspaces"))["id"]
        input_id = approved_data(client, workspace)
        ctx = {"workspace_id": workspace, "planning_input_id": input_id}
        missing = turn(client, ctx, "Plan with a payroll ceiling for Friday at North and require full coverage.")
        assert not missing.get("action") and missing["requirement_ledger"]["issue"]["missing_field"] == "budget_cents"
        assert len(missing["requirement_ledger"]["trace"]["requirements"]) == 4
        ctx["conversation_id"] = missing["conversation_id"]
        uncertain = turn(client, ctx, "700")
        assert not uncertain.get("action") and uncertain["requirement_ledger"]["status"] == "missing"
        reviewed = turn(client, ctx, "$700.50.", request_id="capture-ceiling")
        assert turn(client, ctx, "$700.50.", request_id="capture-ceiling") == reviewed
        endpoint = f"/api/workspaces/{workspace}/adaptive/proposals"
        old_form = form(reviewed["action"], input_id)
        run = result(client, client.post(endpoint, json=old_form))
        date_scope = {"start": "2026-03-13", "end": "2026-03-13", "days": 1, "location": "north"}
        assert {key: run["scope"][key] for key in date_scope} == date_scope
        wage_cents = sum(Decimal(str(row["estimated_labor_cost"])) * 100 for row in run["shifts"])
        assert 0 < wage_cents <= 70050
        assert wage_cents * 60 == run["budget"]["total_wage_cent_minutes"]
        assert run["summary"]["uncovered_worker_slots"] == 0
        assert {row["location_id"] for row in run["shifts"]} == {"north"}
        thread = f"/api/chat/conversations/{missing['conversation_id']}"
        state = checked(client.get(thread, params={"workspace_id": workspace}))["requirement_ledger"]
        assert state["status"] == "confirmed" and state["trace"] == run["run"]["formulation"]
        assert all(row["result"]["status"] == "satisfied" for row in state["trace"]["requirements"])
        corrected = turn(client, ctx, "Actually make that $650.25.")
        new = corrected["requirement_ledger"]
        assert new["revision"] == state["revision"] + 1
        assert {row["field"]: row["value"] for row in new["superseded"]} == {"budget_cents": 70050}
        rows = {row["field"]: row for row in new["trace"]["requirements"]}
        assert rows.pop("budget_cents")["confirmation"] == "required"
        assert all(row["confirmation"] == "confirmed" and row["introduced_revision"] == 1 for row in rows.values())
        assert client.post(endpoint, json=old_form).status_code == 409
        approval = f"/api/workspaces/{workspace}/adaptive/runs/{run['run_id']}/approval"
        assert client.post(approval, json={}).status_code == 409
        next_run = result(client, client.post(endpoint, json=form(corrected["action"], input_id)))
        assert next_run["budget"]["limit_cents"] == 65025
        assert next_run["scope"] == run["scope"]


def test_conflicting_unsupported_and_ambiguous_compounds_stop_the_review():
    with TestClient(app) as client:
        workspace = checked(client.post("/api/workspaces"))["id"]
        input_id = approved_data(client, workspace)
        ctx = {"workspace_id": workspace, "planning_input_id": input_id}
        original = turn(client, ctx, "Schedule next week within $6,000.")
        assert original["action"]["budget_cents"] == 600000 and original["action"]["horizon_days"] == 7
        ctx["conversation_id"] = original["conversation_id"]
        denied = (
            ("Keep Maria's weekend shifts.", "unsupported"),
            ("John cannot work Tuesday.", "unsupported"),
            ("Actually make that $6,500 and retain Maria's shifts.", "unsupported"),
            ("Actually make that $6,500 or $7,500.", "ambiguous"),
            ("Cap wages at $7,500 and require full coverage or allow shortages.", "contradictory"),
        )
        for utterance, expected in denied:
            reply = turn(client, ctx, utterance)
            ledger = reply["requirement_ledger"]
            assert ledger["status"] == expected and ledger["issue"]["source_message"] == utterance and not reply.get("action")
            assert ledger["active_formulation_id"] is None
            assert ledger["trace"]["requirements"][0]["value"] == 600000
        reply = turn(client, ctx, "Actually make that $6,500.")
        assert not reply.get("action") and "Restate" in reply["reply"]
        fresh = turn(client, ctx, "Cap wages at $6,500 for Friday at North and allow shortages.")
        assert fresh["action"]["coverage_policy"] == "allow_shortages"


def test_correction_keeps_scope_supplied_in_successful_confirmed_form():
    with TestClient(app) as client:
        workspace = checked(client.post("/api/workspaces"))["id"]
        input_id = approved_data(client, workspace)
        ctx = {"workspace_id": workspace, "planning_input_id": input_id}
        original = turn(client, ctx, "The hard budget is $700.50.")
        route = f"/api/workspaces/{workspace}/adaptive/proposals"
        prior_scope = {"location": "north", "start_date": "2026-03-13", "horizon_days": 1,
                       "coverage_policy": "allow_shortages"}
        initial = {"planning_input_id": input_id, "budget_cents": 70050,
                   "formulation_ref": original["action"]["formulation_ref"], **prior_scope}
        result(client, client.post(route, json=initial))
        assert client.post(route, json={**initial, "location": "south"}).status_code == 422
        corrected = turn(client, ctx, "Actually make that $650.25.", conversation_id=original["conversation_id"])["action"]
        assert {key: corrected[key] for key in prior_scope} == prior_scope
        assert corrected["formulation"]["retained_review_values"] == prior_scope
        implicit = turn(client, ctx, "Cap wages at $650.25 for Friday at North and allow coverage gaps.")["action"]
        assert corrected["formulation"]["canonical_fingerprint"] == implicit["formulation"]["canonical_fingerprint"]
        assert client.post(route, json={**form(corrected, input_id), "coverage_policy": "require_full_coverage"}).status_code == 422


def test_additive_unsupported_employee_policy_invalidates_review_but_independent_question_does_not():
    with TestClient(app) as client:
        workspace = checked(client.post("/api/workspaces"))["id"]
        input_id = approved_data(client, workspace)
        ctx = {"workspace_id": workspace, "planning_input_id": input_id}
        original = turn(client, ctx, "Cap payroll at $700 for Friday at North and require full coverage.")
        ctx["conversation_id"] = original["conversation_id"]
        action = original["action"]
        request = form(action, input_id)
        route = f"/api/workspaces/{workspace}/adaptive/proposals"
        independent = turn(client, ctx, "What are the minimum rest rules between shifts?")
        assert not independent["intent_validation"]["ready"] and not independent.get("requirement_ledger")
        previous_run = result(client, client.post(route, json=request))

        added = "Also require a minimum rest of 12 hours between shifts."
        blocked = turn(client, ctx, added)
        assert not blocked.get("action") and not blocked["intent_validation"]["ready"]
        ledger = blocked["requirement_ledger"]
        assert ledger["status"] == "unsupported" and ledger["active_formulation_id"] is None
        assert ledger["issue"]["source_message"] == added
        assert ledger["trace"]["result_run_id"] == previous_run["run_id"]
        assert client.post(route, json=request).status_code == 409


def test_durable_requirement_ledger_recovers_between_independent_server_processes(tmp_path):
    env = {**os.environ, "WORKFORCE_AI_DB": str(tmp_path / "requirement-ledger.sqlite"), "WPA_CHAT_PROVIDER": "disabled"}
    cwd = Path(__file__).resolve().parents[1]
    before = """
import json, sys
sys.path.insert(0, 'tests')
from test_requirement_language import TestClient, app, approved_data, checked, turn
with TestClient(app) as client:
    workspace = checked(client.post('/api/workspaces'))['id']
    input_id = approved_data(client, workspace)
    ctx = {'workspace_id':workspace, 'planning_input_id':input_id}
    draft = turn(client, ctx, 'Plan with a payroll ceiling for Friday at North and require full coverage.')
    print(json.dumps({'session':client.cookies['wpa_session'], **ctx, 'conversation_id':draft['conversation_id']}))
"""
    after = """
import json, sys
sys.path.insert(0, 'tests')
from test_requirement_language import TestClient, app, turn, form, result
ctx = json.loads(sys.stdin.read())
with TestClient(app) as client:
    client.cookies.set('wpa_session', ctx.pop('session'))
    reply = turn(client, ctx, '$650.25')
    action = reply['action']
    assert (action['budget_cents'], action['start_date'], action['location']) == (65025, '2026-03-13', 'north')
    route = f"/api/workspaces/{ctx['workspace_id']}/adaptive/proposals"
    run = result(client, client.post(route, json=form(action,ctx['planning_input_id'])))
    print(json.dumps({'revision': reply['requirement_ledger']['revision'], 'limit':run['budget']['limit_cents']}))
"""
    saved = subprocess.run([sys.executable, "-c", before], cwd=cwd, env=env, capture_output=True, timeout=40)
    assert saved.returncode == 0, saved.stderr.decode()
    restored = subprocess.run([sys.executable, "-c", after], cwd=cwd, env=env, input=saved.stdout,
                              capture_output=True, timeout=40)
    assert restored.returncode == 0, restored.stderr.decode()
    assert json.loads(restored.stdout) == {"revision": 2, "limit": 65025}


def test_correction_blocks_publication_of_an_inflight_older_result(monkeypatch):
    solved, resume = Event(), Event()
    actual_make_plan = adaptive.make_plan

    def held_plan(*args, **kwargs):
        plan = actual_make_plan(*args, **kwargs)
        solved.set()
        assert resume.wait(10)
        return plan

    monkeypatch.setattr(adaptive, "make_plan", held_plan)
    with TestClient(app) as client:
        workspace = checked(client.post("/api/workspaces"))["id"]
        input_id = approved_data(client, workspace)
        ctx = {"workspace_id": workspace, "planning_input_id": input_id}
        original = turn(client, ctx, "Cap payroll at $700 for Friday at North and require full coverage.")
        route = f"/api/workspaces/{workspace}/adaptive/proposals"
        job = client.post(route, json=form(original["action"], input_id))
        try:
            assert solved.wait(10)
            corrected = turn(client, ctx, "Actually make that $650.", conversation_id=original["conversation_id"])
            assert corrected["action"]["budget_cents"] == 65000
        finally:
            resume.set()
        failure = status(client, job)
        assert failure["status"] == "failed" and "no longer current" in failure["error"]
        assert client.get(f"/api/jobs/{failure['id']}/results").status_code == 409
