"""Authorized chat history, restart recovery and compound analytical receipts."""

from concurrent.futures import ThreadPoolExecutor
import json
import os
from pathlib import Path
import subprocess
import sys

from fastapi.testclient import TestClient

from backend.main import app


def test_workspace_dialogue_is_private_searchable_and_idempotent():
    with TestClient(app) as owner, TestClient(app) as other:
        first = owner.post("/api/workspaces", json={"name": "First studio"}).json()["id"]
        second = owner.post("/api/workspaces", json={"name": "Second studio"}).json()["id"]
        request = {"workspace_id": first, "message": "Hello", "request_id": "one-user-turn"}
        with ThreadPoolExecutor(max_workers=2) as pool:
            replies = list(pool.map(lambda _: owner.post("/api/chat", json=request).json(), range(2)))
        assert replies[0] == replies[1]
        cid = replies[0]["conversation_id"]
        route = f"/api/chat/conversations/{cid}"
        filtered = owner.get("/api/chat/conversations", params={"workspace_id": first, "q": "hello"}).json()
        assert [item["id"] for item in filtered["conversations"]] == [cid]
        assert owner.get("/api/chat/conversations", params={"workspace_id": second}).json()["conversations"] == []
        assert other.get(route, params={"workspace_id": first}).status_code == 404
        assert owner.get(route, params={"workspace_id": second}).status_code == 404
        assert owner.post("/api/chat", json={**request, "message": "A different request"}).status_code == 409
        assert owner.patch(route, json={"workspace_id": first, "title": "Hours review", "archived": True}).is_success
        assert owner.get("/api/chat/conversations", params={"workspace_id": first}).json()["conversations"] == []
        archived = owner.get("/api/chat/conversations", params={"workspace_id": first, "archived": True}).json()
        assert archived["conversations"][0]["title"] == "Hours review"
        assert owner.post("/api/chat", json={"workspace_id": first, "conversation_id": cid, "message": "Hello"}).status_code == 409
        assert owner.patch(route, json={"workspace_id": first, "archived": False}).is_success
        snapshot = owner.get(route, params={"workspace_id": first}).json()
        assert snapshot["messages"][0] == {"role": "user", "text": "Hello"}
        assert len(snapshot["messages"]) == 2
        assert owner.delete(route, params={"workspace_id": first}).status_code == 204
        assert owner.get(route, params={"workspace_id": first}).status_code == 404


def test_compound_workflow_reuses_verified_planning_result_and_blocks_unsupported_requirements():
    with TestClient(app) as client:
        workspace = client.post("/api/workspaces").json()["id"]
        question = "Forecast demand and create a staffing plan for the next three days."
        answer = client.post("/api/chat", json={"workspace_id": workspace, "message": question}).json()
        assert answer["run_id"], answer
        assert answer["scope"]["days"] == 3
        results = client.get("/api/runs/" + answer["run_id"]).json()
        facts = {fact["metric"]: fact["value"] for fact in answer["facts"]}
        assert facts["estimated_labor_cost"] == results["summary"]["estimated_labor_cost"]
        assert answer["workflow"][1]["run_id"] == answer["workflow"][2]["run_id"] == answer["run_id"]
        assert client.get(answer["download_url"]).is_success
        followup = client.post("/api/chat", json={"workspace_id": workspace, "message":
            "Forecast demand and create a staffing plan that meets the service target."}).json()
        assert followup["facts"] == [] and followup["run_id"] is None
        assert [step["status"] for step in followup["workflow"]] == ["completed", "blocked", "skipped", "skipped"]
        missing = client.post("/api/chat", json={"workspace_id": workspace, "message":
            "Analyze this spreadsheet and forecast demand then create a staffing plan."}).json()
        assert missing["workflow"][0]["status"] == "blocked", missing
        assert missing["facts"] == []


def test_fresh_interpreter_resumes_context_and_reopens_saved_artifact(tmp_path):
    db = tmp_path / "planner.sqlite"
    env = {**os.environ, "WORKFORCE_AI_DB": str(db), "WPA_CHAT_PROVIDER": "disabled"}
    root = Path(__file__).resolve().parents[1]
    initial = """import json
from fastapi.testclient import TestClient
from backend.main import app
with TestClient(app) as client:
    workspace = client.post('/api/workspaces', json={'name':'Synthetic studio'}).json()['id']
    result = client.post('/api/chat', json={'workspace_id':workspace, 'message':'How much does Monday cost at site_a?'}).json()
    print(json.dumps({'workspace':workspace, 'cookie':client.cookies['wpa_session'], 'result':result}))
"""
    resumed = """import json,sys
from fastapi.testclient import TestClient
from backend.main import app
state=json.loads(sys.stdin.read())
workspace=state['workspace']
first=state['result']
with TestClient(app) as client:
    client.cookies.set('wpa_session', state['cookie'])
    route='/api/chat/conversations/'+first['conversation_id']
    conversation=client.get(route,params={'workspace_id':workspace}).json()
    original=client.get(first['download_url'])
    second=client.post('/api/chat', json={'workspace_id':workspace,'conversation_id':first['conversation_id'],'message':'And Saturday?'}).json()
    print(json.dumps({'count':len(conversation['messages']),'original':original.status_code,'answer':second}))
"""
    first = subprocess.run([sys.executable, "-c", initial], env=env, cwd=root, capture_output=True, text=True, check=True, timeout=40)
    loaded = json.loads(first.stdout)
    assert loaded["result"]["scope"]["location"] == "site_a"
    second = subprocess.run([sys.executable, "-c", resumed], env=env, cwd=root, capture_output=True, text=True,
                            input=first.stdout, check=True, timeout=40)
    recovered = json.loads(second.stdout)
    assert recovered["count"] == 2 and recovered["original"] == 200
    assert recovered["answer"]["scope"]["location"] == "site_a"
    assert recovered["answer"]["scope"]["days"] == 1
    assert recovered["answer"]["scope"]["start"] != loaded["result"]["scope"]["start"]
