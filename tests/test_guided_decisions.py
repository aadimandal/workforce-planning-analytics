from io import BytesIO
import json
import os
import subprocess
import sys

from fastapi.testclient import TestClient
from openpyxl import load_workbook
import pytest

from backend.main import app, store
from examples.domain_orchestration_baseline import seed
from examples.reviewed_example_baseline import _counts
from examples.edelman_research_demo import complete


@pytest.fixture
def fixture():
    with TestClient(app) as client:
        context = seed(client)
        workspace = context["base"]["workspace_id"]
        yield client, context, f"/api/workspaces/{workspace}/guided-decisions"


def value(response, code=200):
    assert response.status_code == code, response.text
    return response.json()


def begin(client, url, kind, source, statement=""):
    return value(client.post(url, json={"kind": kind, "source_id": source, "statement": statement}), 201)


def edit(client, url, draft, fields=None, separate=False):
    return client.patch(url + "/" + draft["id"], json={"revision": draft["revision"], "changes": fields or {},
                                                       "separate_scope": separate})


def review(client, url, draft):
    return client.post(url + "/" + draft["id"] + "/review", json={"revision": draft["revision"]})


def test_dated_forecast_recovery_keeps_scope_after_topic_switch(fixture):
    client, context, path = fixture
    workspace = context["base"]["workspace_id"]
    before = _counts(store, workspace)
    text = "Can you forecast desk demand there for 2026-02-05?"
    initial = value(client.post("/api/chat", json={**context["base"], "message": text}))
    assert initial["guided_start"]["statement"] == text
    draft = value(client.post(path, json=initial["guided_start"]), 201)
    assert draft["fields"] == {"start_date": "2026-02-05", "end_date": "2026-02-05", "role": "desk", "location": None}
    assert set(draft["pending"]) == {"location", "original_statement"}
    assert review(client, path, draft).status_code == 422
    value(client.post("/api/chat", json={**context["base"], "conversation_id": initial["conversation_id"],
                                          "message": "Show me the configured roles."}))
    patched = value(edit(client, path, draft, {"location": "south"}))
    assert patched["evidence"]["role"] == draft["evidence"]["role"]
    assert review(client, path, patched).status_code == 422
    accepted = value(edit(client, path, patched, separate=True))
    assert edit(client, path, patched, {"location": "north"}).status_code == 409
    done = value(review(client, path, accepted))
    assert done["handoff"]["verification"]["ready"]
    assert done["handoff"]["evidence"]["scope"] == {
        "start": "2026-02-05", "end": "2026-02-05", "location": "south", "role": "desk", "days": 1}
    assert value(review(client, path, accepted)) == done
    assert _counts(store, workspace) == before


def test_wage_revision_calculates_checked_spec_and_exact_floor(fixture):
    client, context, path = fixture
    source = context["base"]["planning_input_id"]
    text = "At North on 2026-02-05 I need full coverage under $84.99."
    draft = begin(client, path, "wage", source, text)
    assert draft["fields"]["budget_cents"] == 8499
    assert review(client, path, draft).status_code == 422
    approved = value(edit(client, path, draft, separate=True))
    queued = value(review(client, path, approved))
    assert value(review(client, path, approved))["handoff"]["job_id"] == queued["handoff"]["job_id"]
    failed = complete(client, client.get("/api/jobs/" + queued["handoff"]["job_id"]))
    assert failed["status"] == "infeasible" and failed["infeasibility"]["minimum_budget_cents"] == 8500
    revised = value(client.post(path + "/" + draft["id"] + "/revision", json={"revision": approved["revision"]}), 201)
    assert revised["revises"] == {"id": approved["id"], "revision": approved["revision"]}
    corrected = value(edit(client, path, revised, {"budget_cents": 8500}, separate=True))
    assert corrected["evidence"]["location"] == draft["evidence"]["location"]
    queued = value(review(client, path, corrected))
    job_id = queued["handoff"]["job_id"]
    assert complete(client, client.get("/api/jobs/" + job_id))["status"] == "completed"
    result = value(client.get("/api/jobs/" + job_id + "/results"))
    assert result["summary"]["estimated_labor_cost"] == 85
    assert result["run"]["guided_review"]["canonical"] == queued["handoff"]["specification"]["canonical"]
    assert result["run"]["guided_review"]["revises"] == revised["revises"]
    assert result["run"]["decision_verification"]["remaining_wage_cent_minutes"] == 0
    workbook = load_workbook(BytesIO(client.get(result["download_url"]).content), read_only=True)
    assert "Guided inputs" in workbook.sheetnames and "Decision verification" in workbook.sheetnames


def test_absence_ambiguity_unresolved_language_and_stale_source(fixture):
    client, context, path = fixture
    source = context["named"]
    workspace = context["base"]["workspace_id"]
    initial = value(client.post("/api/chat", json={"workspace_id": workspace, "workforce_schedule_id": source,
                                                  "message": "Start a disruption review."}))
    assert initial["guided_start"] == {"kind": "absence", "source_id": source}
    draft = begin(client, path, "absence", source, "Lee cannot work 2026-02-05.")
    assert draft["fields"]["absences"][0]["worker_id"] is None
    assert review(client, path, draft).status_code == 422
    valid = begin(client, path, "absence", source,
                  "Employee ID maria cannot work 2026-02-05; Employee ID jordan cannot work 2026-02-06.")
    approved = value(edit(client, path, valid, separate=True))
    before = _counts(store, workspace)
    opened = value(review(client, path, approved))
    assert value(review(client, path, approved)) == opened
    resource = context["workforce"] + "/availability-changes/" + opened["handoff"]["review_id"]
    review_record = value(client.get(resource))
    assert review_record["status"] == "proposed" and review_record["approval"] is None
    assert len(review_record["impact"]["protected_commitments"]) == 2
    assert review_record["guided_review"]["canonical"] == opened["handoff"]["specification"]["canonical"]
    after = _counts(store, workspace)
    assert after["change_reviews"] == before["change_reviews"] + 1
    assert after["change_approvals"] == before["change_approvals"]
    value(client.post(resource+"/approval", json={"reviewed_fingerprint": review_record["review_fingerprint"]}), 201)
    assert edit(client, path, draft, separate=True).status_code == 409


def test_draft_reopens_from_a_fresh_process(fixture):
    client, context, path = fixture
    source = context["base"]["planning_input_id"]
    draft = begin(client, path, "forecast", source)
    draft = value(edit(client, path, draft, {"location":"north", "start_date":"2026-02-05"}))
    script = ('import json,sys; from fastapi.testclient import TestClient; from backend.main import app; '
              'client=TestClient(app); client.cookies.set("wpa_session",sys.argv[1]); '
              'result=client.get(sys.argv[2],params={"kind":"forecast","source_id":sys.argv[3]}); '
              'result.raise_for_status(); print(json.dumps(result.json()))')
    output = subprocess.check_output([sys.executable, "-c", script, client.cookies["wpa_session"], path, source],
                                     text=True, env={**os.environ, "WPA_CHAT_PROVIDER":"disabled"})
    recovered = json.loads(output)[0]
    assert recovered["id"] == draft["id"] and recovered["fields"] == draft["fields"]
    with TestClient(app) as stranger:
        assert stranger.get(path, params={"kind":"forecast","source_id":source}).status_code == 404
