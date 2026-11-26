"""Synthetic API safety checks with exact protected-state comparisons.

These exercise publication and approval boundaries, beyond the verifier's unit
fixtures. Faults are injected into a local solver return value, never a model.
"""
import json
from copy import deepcopy
from dataclasses import replace
from hashlib import sha256

from fastapi.testclient import TestClient
import pytest

from backend.main import adaptive, app, store, workforce
import backend.workforce_management as workforce_module
from backend.planning_runs import dumps
from backend.decision_verification import verify_saved_wage_result
from test_adaptive_api import checked, result as job_result
from test_workforce_management import (
    EMPLOYEE, WINDOW, WEEKS, approval, source_run, submit, upload_roster, upload_time,
)


def protected_state():
    """Compare all application records and artifact bytes; allow minimized audit writes."""
    with store.transaction(write=False) as connection:
        tables = [row[0] for row in connection.execute(
            "SELECT name FROM sqlite_master WHERE type='table' ORDER BY name")
            if row[0] not in {"audit_events", "audit_state", "sqlite_sequence", "sessions"}]
        assert all(table.replace("_", "").isalnum() for table in tables)
        state = {}
        for table in tables:
            digest, count = sha256(), 0
            for row in connection.execute(f'SELECT * FROM "{table}" ORDER BY rowid'):
                digest.update(b"row")
                for cell in row:
                    value = b"B" + cell if isinstance(cell, bytes) else b"J" + json.dumps(cell, sort_keys=True).encode()
                    digest.update(len(value).to_bytes(8, "big"))
                    digest.update(value)
                count += 1
            state[table] = (count, digest.hexdigest())
        return state


def last_audit_sequence():
    return store.one("SELECT coalesce(max(sequence),0) FROM audit_events")[0]


def assert_rejected_unchanged(response, expected_status, before, audit_sequence):
    assert response.status_code == expected_status, response.text
    assert protected_state() == before
    with store.transaction(write=False) as connection:
        events = connection.execute(
            "SELECT category,details FROM audit_events WHERE sequence>? ORDER BY sequence",
            (audit_sequence,)).fetchall()
    if expected_status == 409:
        # The audit policy records malformed/unauthorized requests. A normal
        # business-evidence conflict does not enter that security event stream.
        assert not events
    else:
        assert len(events) == 1
        assert events[0]["category"] == "security_rejection"
        assert json.loads(events[0]["details"]) == {"status": expected_status}


@pytest.fixture
def proposal():
    with TestClient(app) as client:
        workspace = checked(client.post("/api/workspaces", json={"name": "Synthetic release safety"}))["id"]
        service = f"/api/workspaces/{workspace}/workforce"
        source = source_run(client, workspace)
        roster = checked(upload_roster(client, service))
        availability = checked(upload_time(client, service, roster))
        named = checked(submit(client, service, source, roster, availability, budget_cents=3650))
        assert named["result"]["estimated_labor_cost"] == 36.5
        assert len(named["result"]["assignments"]) == 1
        yield client, workspace, service, source, roster, availability, named


@pytest.mark.parametrize("variant", ("duplicate_assignment", "changed_budget", "unreviewed_result"))
def test_approval_rejects_duplicate_or_additional_instructions_atomically(proposal, variant):
    client, _, service, _, _, _, named = proposal
    assignment = named["result"]["assignments"][0]["id"]
    payload = {"protected_assignment_ids": [assignment]}
    if variant == "duplicate_assignment":
        payload["protected_assignment_ids"] *= 2
    elif variant == "changed_budget":
        payload["budget_cents"] = 0
    else:
        payload["result"] = {"solver_status": "optimal", "estimated_labor_cost": 0}
    before, audit_sequence = protected_state(), last_audit_sequence()
    response = client.post(service + f"/schedules/{named['schedule']['id']}/approval", json=payload)
    assert_rejected_unchanged(response, 422, before, audit_sequence)
    stored = checked(client.get(service + f"/schedules/{named['schedule']['id']}"))
    assert stored["schedule"]["status"] == "proposed" and stored["schedule"]["approval"] is None
    assert stored["result"] == named["result"]


@pytest.mark.parametrize("changed_input", ("roster", "availability"))
def test_approval_refuses_newer_workforce_evidence_without_changing_saved_proposal(proposal, changed_input):
    client, _, service, _, roster, _, named = proposal
    if changed_input == "roster":
        revised = checked(upload_roster(client, service, ((*EMPLOYEE[:4], "19.00", *EMPLOYEE[5:]),)))
    else:
        # A later-day absence does not affect the draft's selected shift, but it
        # still creates a new evidence version that must be explicitly reviewed.
        absence = ("absence", "synthetic-01", "north", "2026-03-16T08:00", "2026-03-16T08:30", "", "")
        revised = checked(upload_time(client, service, roster, (WINDOW, absence, *WEEKS)))
    assert revised["version"] == 2
    before, audit_sequence = protected_state(), last_audit_sequence()
    selected = [row["id"] for row in named["result"]["assignments"]]
    response = approval(client, service, named["schedule"]["id"], selected)
    assert_rejected_unchanged(response, 409, before, audit_sequence)
    stored = checked(client.get(service + f"/schedules/{named['schedule']['id']}"))
    assert stored == named


@pytest.mark.parametrize("solver_status", ("infeasible", "solver_limit", "solver_error"))
def test_unresolved_solver_returns_cannot_create_approvable_schedules(proposal, monkeypatch, solver_status):
    client, _, service, source, roster, availability, _ = proposal
    monkeypatch.setattr(workforce_module, "solve_named", lambda *args, **kwargs: {
        "solver_status": solver_status, "code": "synthetic_unresolved", "reason": "Synthetic local solver outcome"})
    before = protected_state()
    response = submit(client, service, source, roster, availability, budget_cents=3700)
    outcome = checked(response)
    assert outcome["solver_status"] == solver_status
    assert "schedule" not in outcome and "download_url" not in outcome
    assert protected_state() == before


@pytest.mark.parametrize("fault", ("employee_identity", "wage_total", "budget_total", "coverage_count"))
def test_solver_result_is_independently_checked_before_any_proposal_is_saved(proposal, monkeypatch, fault):
    client, _, service, source, roster, availability, _ = proposal
    original = workforce_module.solve_named
    calls = []

    def inconsistent(*args, **kwargs):
        result = original(*args, **kwargs)
        assert result["solver_status"] == "optimal"
        calls.append(fault)
        if fault == "employee_identity":
            result["shifts"].loc[result["shifts"].index[0], "worker_id"] = "synthetic-unknown"
        elif fault == "wage_total":
            result["labor_cost_sixtieth_cents"] += 1
        elif fault == "budget_total":
            result["budget"]["total_wage_cent_minutes"] += 1
        else:
            result["coverage"].loc[result["coverage"].index[0], "scheduled_headcount"] += 1
        return result

    monkeypatch.setattr(workforce_module, "solve_named", inconsistent)
    before, audit_sequence = protected_state(), last_audit_sequence()
    response = submit(client, service, source, roster, availability, budget_cents=3700)
    assert_rejected_unchanged(response, 409, before, audit_sequence)
    assert calls == [fault]
    assert "verification failed before saving" in response.text


def test_workspace_delete_removes_attachment_and_conversation_but_retains_session_mapping_and_receipts(proposal):
    client, workspace, service, source, _, _, named = proposal
    file = checked(client.post(f"/api/workspaces/{workspace}/files", files={
        "file": ("synthetic-extra.csv", b"day,quantity\n2026-03-11,2\n", "text/csv")}))
    mapping = checked(client.post("/api/mappings", json={
        "name": "Synthetic reusable columns", "mapping": {"timestamp_column": "day", "quantity_column": "quantity"}}))
    conversation = checked(client.post("/api/chat", json={
        "workspace_id": workspace, "workforce_schedule_id": named["schedule"]["id"],
        "message": "Show the roster summary."}))["conversation_id"]
    assert store.one("SELECT count(*) FROM chat_turns WHERE conversation_id=?", (conversation,))[0] > 0
    selected = [row["id"] for row in named["result"]["assignments"]]
    approved = checked(approval(client, service, named["schedule"]["id"], selected))
    assert approved["schedule"]["status"] == "approved"
    other = checked(client.post("/api/workspaces", json={"name": "Synthetic preserved workspace"}))["id"]
    before_other = checked(client.get(f"/api/workspaces/{other}"))
    audit_sequence = last_audit_sequence()
    assert client.delete(f"/api/workspaces/{workspace}").status_code == 204
    with store.transaction(write=False) as connection:
        assert connection.execute("PRAGMA foreign_key_check").fetchone() is None
        # Enumerate all tables directly scoped to a workspace, rather than a
        # hand-maintained subset that could miss a newly introduced feature.
        for row in connection.execute("SELECT name FROM sqlite_master WHERE type='table'"):
            table = row[0]
            assert table.replace("_", "").isalnum()
            columns = {column[1] for column in connection.execute(f'PRAGMA table_info("{table}")')}
            if "workspace_id" in columns:
                assert connection.execute(f'SELECT count(*) FROM "{table}" WHERE workspace_id=?', (workspace,)).fetchone()[0] == 0, table
        assert connection.execute("SELECT count(*) FROM chat_turns WHERE conversation_id=?", (conversation,)).fetchone()[0] == 0
        assert connection.execute("SELECT count(*) FROM workforce_approvals WHERE schedule_id=?", (named["schedule"]["id"],)).fetchone()[0] == 0
        assert connection.execute("SELECT count(*) FROM intake_file_mappings WHERE file_id=?", (file["id"],)).fetchone()[0] == 0
        deletion = connection.execute("SELECT category,workspace_ref FROM audit_events WHERE sequence>?", (audit_sequence,)).fetchall()
        assert [(row[0], row[1]) for row in deletion] == [("workspace_deleted", workspace)]
        assert connection.execute("SELECT count(*) FROM audit_events WHERE workspace_ref=?", (workspace,)).fetchone()[0] > 1
    routes = (f"/api/workspaces/{workspace}/files/{file['id']}/original",
              f"/api/chat/conversations/{conversation}?workspace_id={workspace}",
              named["schedule"]["download_url"], f"/api/runs/{source}/workbook")
    for route in routes:
        response = client.get(route)
        assert response.status_code == 404 and not response.content.startswith(b"PK")
    assert checked(client.get("/api/mappings/" + mapping["id"])) == mapping
    assert checked(client.get(f"/api/workspaces/{other}")) == before_other


@pytest.mark.parametrize("fault", (None, "solver_status", "shift_wages"))
def test_ordinary_adaptive_hard_cap_is_recounted_before_save_and_approval(proposal, monkeypatch, fault):
    client, workspace, _, _, _, _, named = proposal
    input_id = named["provenance"]["planning_input"]["id"]
    saved = job_result(client, client.post(f"/api/workspaces/{workspace}/adaptive/proposals", json={
        "planning_input_id": input_id, "budget_cents": 500000, "coverage_policy": "allow_shortages"}))
    assert not saved["run"].get("formulation") and not saved["run"].get("guided_review")
    assert saved["run"]["decision_verification"]["total_wage_cent_minutes"] == saved["budget"]["total_wage_cent_minutes"]
    verify_saved_wage_result(saved, saved["run"], saved["config"])
    identifier = saved["run_id"]
    route = f"/api/workspaces/{workspace}/adaptive/runs/{identifier}/approval"
    if fault:
        read_original = adaptive.read_run

        def altered_read(run_id, token):
            run = read_original(run_id, token)
            if run_id != identifier:
                return run
            body = run.result()
            if fault == "solver_status":
                body["summary"]["solver_status"] = body["solver_status"] = "solver_limit"
            else:
                assert body["shifts"]
                # Alter only the saved analytical row. Displayed totals remain
                # internally consistent with each other, requiring a recount.
                body["shifts"][0]["estimated_labor_cost"] += 0.01
            return replace(run, result_json=dumps(body))

        monkeypatch.setattr(adaptive, "read_run", altered_read)
    before, audit_sequence = protected_state(), last_audit_sequence()
    response = client.post(route, json={"protected_through": None})
    if fault:
        assert_rejected_unchanged(response, 409, before, audit_sequence)
        assert "independent approval verification" in response.text
    else:
        approved = checked(response)
        assert approved["run_id"] == identifier
        assert checked(client.post(route, json={"protected_through": None})) == approved


def test_named_approval_requires_completed_saved_solver_status(proposal, monkeypatch):
    client, _, service, _, _, _, named = proposal
    identifier = named["schedule"]["id"]
    original = workforce.schedule

    def altered_schedule(workspace, schedule_id):
        body = original(workspace, schedule_id)
        if schedule_id == identifier:
            body = deepcopy(body)
            body["result"]["solver_status"] = "solver_limit"
        return body

    monkeypatch.setattr(workforce, "schedule", altered_schedule)
    before, audit_sequence = protected_state(), last_audit_sequence()
    response = approval(client, service, identifier, [named["result"]["assignments"][0]["id"]])
    assert_rejected_unchanged(response, 409, before, audit_sequence)
    assert "no completed, approvable solver outcome" in response.text
