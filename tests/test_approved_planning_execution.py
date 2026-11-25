from io import BytesIO
import json
import os
from pathlib import Path
import subprocess
import sys
from threading import Event
from time import monotonic, sleep
from unittest.mock import patch

from fastapi.testclient import TestClient
from openpyxl import load_workbook

from backend.main import app, run_planning_workflow
from examples.replay_grounded_chat import audit_fixture


def checked(response):
    assert response.is_success, response.text
    return response.json()


def prepared(client):
    demand, config = audit_fixture()
    config["backtest_settings"]["forecast_days"] = 7
    workspace = checked(client.post("/api/workspaces", json={"name": "Synthetic planning lab"}))["id"]
    uploaded = checked(client.post("/api/datasets", params={"workspace_id": workspace},
                       files={"file": ("interval-demand.csv", demand.to_csv(index=False), "text/csv")}))
    activated = checked(client.post(f"/api/workspaces/{workspace}/activate",
                        json={"dataset_id": uploaded["id"], "config": config}))
    context = {
        "dataset_id": uploaded["id"], "dataset_revision": activated["revision"],
        "configuration_version": activated["config_version"], "timezone": "America/Indiana/Indianapolis",
        "demand_definition": "Training bookings accepted during each open interval",
        "demand_units": "bookings",
        "observation_windows": [{"location_id": site, "start_date": "2026-01-12", "end_date": "2026-03-08"}
                                for site in ("north", "south")],
    }
    return workspace, context, config


def approve(client, workspace, context):
    route = f"/api/workspaces/{workspace}/planning-inputs"
    preview = checked(client.post(route + "/assess", json=context))
    assert preview["ready"], preview
    return checked(client.post(route, json={**context, "reviewed_fingerprint": preview["fingerprint"]}))


def wait_for_job(client, identifier):
    deadline = monotonic() + 30
    while monotonic() < deadline:
        value = checked(client.get(f"/api/jobs/{identifier}"))
        if value["status"] in {"completed", "failed"}:
            return value
        sleep(.05)
    raise AssertionError("The controlled synthetic planning job did not finish.")


def test_approved_input_propagates_in_run_chat_scenarios_and_workbook():
    with TestClient(app) as owner, TestClient(app) as outsider:
        workspace, context, config = prepared(owner)
        input_record = approve(owner, workspace, context)
        selection = {"workspace_id": workspace, "planning_input_id": input_record["id"]}
        assert outsider.post("/api/jobs", json=selection).status_code == 404
        assert owner.post("/api/jobs", json={**selection, "config": config}).status_code == 422
        assert owner.post("/api/jobs", json={"workspace_id": workspace}).status_code == 409
        job = checked(owner.post("/api/jobs", json=selection))["id"]
        assert wait_for_job(owner, job)["status"] == "completed"
        run = checked(owner.get(f"/api/jobs/{job}/results"))
        linked_input = run["run"]["planning_input"]
        assert linked_input["id"] == input_record["id"]
        assert linked_input["fingerprint"] == input_record["fingerprint"]
        assert run["summary"]["demand_units"] == 1400

        question = "For next week across all locations, give me demand, wages and paid hours."
        answer = checked(owner.post("/api/chat", json={**selection, "run_id": run["run_id"], "message": question}))
        assert answer["run_id"] == run["run_id"] and answer["planning_input_id"] == input_record["id"]
        north = checked(owner.post("/api/chat", json={**selection, "run_id": run["run_id"],
                        "conversation_id": answer["conversation_id"], "message": "What about north only that same week?"}))
        assert north["planning_input_id"] == input_record["id"]
        facts = {fact["metric"]: fact["value"] for fact in north["facts"]}
        assert tuple(facts[key] for key in ("demand_units", "paid_hours", "estimated_labor_cost")) == (588, 101, 2014)
        original_workbook = owner.get(answer["download_url"]).content
        with BytesIO(original_workbook) as stream:
            workbook = load_workbook(stream, read_only=True)
            try:
                assert json.loads(dict(workbook["Planning run"].values)["planning_input"]) == linked_input
            finally:
                workbook.close()
        comparison = checked(owner.post(f"/api/runs/{run['run_id']}/comparison"))["id"]
        assert wait_for_job(owner, comparison)["status"] == "completed"
        cautious = checked(owner.get(f"/api/jobs/{comparison}/scenarios/Cautious"))
        assert cautious["run"]["parent_run_id"] == run["run_id"]
        assert cautious["run"]["planning_input"] == linked_input
        for message in ("I cannot spend more than $5,000 next week.",
                        "Keep all previously approved shifts unchanged.",
                        "Forecast demand and schedule staff to maintain a five-minute waiting-time target."):
            blocked = checked(owner.post("/api/chat", json={**selection, "message": message}))
            assert blocked["facts"] == [] and blocked["run_id"] is None

        config["roles"][0]["hourly_cost"] += 1
        changed = checked(owner.put(f"/api/workspaces/{workspace}/configuration",
                          json={"config": config, "expected_version": context["configuration_version"]}))
        assert owner.post("/api/jobs", json=selection).status_code == 409
        assert owner.post("/api/chat", json={**selection, "message": question}).status_code == 409
        advanced = approve(owner, workspace, {**context, "configuration_version": changed["config_version"]})
        assert advanced["id"] != input_record["id"] and advanced["version"] == input_record["version"] + 1
        assert owner.get(answer["download_url"]).content == original_workbook


def test_run_publication_rechecks_input_inside_the_commit():
    with TestClient(app) as client:
        workspace, context, config = prepared(client)
        record = approve(client, workspace, context)
        entered, proceed = Event(), Event()

        def interrupted(*args, **kwargs):
            entered.set()
            assert proceed.wait(20)
            return run_planning_workflow(*args, **kwargs)

        with patch("backend.main.run_planning_workflow", interrupted):
            job = checked(client.post("/api/jobs", json={"workspace_id": workspace,
                                "planning_input_id": record["id"]}))["id"]
            try:
                assert entered.wait(10)
                config["roles"][0]["hourly_cost"] += 1
                checked(client.put(f"/api/workspaces/{workspace}/configuration",
                        json={"config": config, "expected_version": context["configuration_version"]}))
            finally:
                proceed.set()
            status = wait_for_job(client, job)
        assert status["status"] == "failed" and status["stage"] == "Inputs changed"
        assert checked(client.get(f"/api/workspaces/{workspace}/runs"))["runs"] == []


def test_approved_input_and_scoped_conversation_resume_in_a_fresh_process(tmp_path):
    root = Path(__file__).resolve().parents[1]
    env = {**os.environ, "WORKFORCE_AI_DB": str(tmp_path / "restart.sqlite"), "WPA_CHAT_PROVIDER": "disabled"}
    initial = """
from hashlib import sha256
import json, sys
sys.path.insert(0, 'tests')
from test_approved_planning_execution import TestClient, app, prepared, approve, checked
with TestClient(app) as client:
    workspace, context, _ = prepared(client)
    approved = approve(client, workspace, context)
    scope = {'workspace_id': workspace, 'planning_input_id': approved['id']}
    turn = checked(client.post('/api/chat', json={**scope, 'message': 'What will next week cost at north?'}))
    assert turn['scope']['location'] == 'north'
    workbook = client.get(turn['download_url'])
    workbook.raise_for_status()
    print(json.dumps({'scope': scope, 'conversation': turn['conversation_id'], 'url': turn['download_url'],
                      'sha256': sha256(workbook.content).hexdigest(), 'session': client.cookies['wpa_session']}))
"""
    restored = """
from hashlib import sha256
import json, sys
sys.path.insert(0, 'tests')
from test_approved_planning_execution import TestClient, app, checked
state = json.loads(sys.stdin.read())
with TestClient(app) as client:
    client.cookies.set('wpa_session', state['session'])
    scope = state['scope']
    workspace = checked(client.get('/api/workspaces/' + scope['workspace_id']))
    assert workspace['planning_input']['id'] == scope['planning_input_id']
    workbook = client.get(state['url'])
    workbook.raise_for_status()
    assert sha256(workbook.content).hexdigest() == state['sha256']
    turn = checked(client.post('/api/chat', json={**scope, 'conversation_id': state['conversation'], 'message': 'And Saturday?'}))
    assert turn['scope']['location'] == 'north' and turn['scope']['days'] == 1
    assert turn['planning_input_id'] == scope['planning_input_id']
"""
    first = subprocess.run([sys.executable, "-c", initial], cwd=root, env=env, capture_output=True, timeout=35)
    assert first.returncode == 0, first.stderr.decode()
    second = subprocess.run([sys.executable, "-c", restored], input=first.stdout, cwd=root, env=env,
                            capture_output=True, timeout=35)
    assert second.returncode == 0, second.stderr.decode()
