"""Public result contract and ownership regressions on generated demand."""
from io import BytesIO
import time

import pytest
from fastapi.testclient import TestClient
from openpyxl import load_workbook

from backend.main import app
from test_planning_engine_workflow import config, sample_demand


@pytest.fixture
def planning_input():
    with TestClient(app) as client:
        workspace = client.post("/api/workspaces").json()["id"]
        data = sample_demand(35).to_csv(index=False)
        dataset = client.post("/api/datasets", params={"workspace_id": workspace},
                              files={"file": ("demand.csv", data, "text/csv")}).json()["id"]
        business = config()
        active = client.post(f"/api/workspaces/{workspace}/activate", json={"dataset_id": dataset, "config": business})
        active.raise_for_status()
        settings = dict(models=["seasonal_median"], folds=1, training_days=14, evaluation_horizon_days=7,
                        metric="mae", forecast_days=2, confidence_label="Typical")
        yield client, dict(workspace_id=workspace, dataset_id=dataset, revision=active.json()["revision"],
                           config=business, settings=settings)


def complete(client, request):
    job = client.post("/api/jobs", json=request)
    assert job.status_code == 202, job.text
    route = "/api/jobs/" + job.json()["id"]
    deadline = time.monotonic() + 15
    while time.monotonic() < deadline:
        status = client.get(route).json()
        if status["status"] == "completed":
            return route, client.get(route + "/results").json()
        assert status["status"] != "failed", status
        time.sleep(.02)
    pytest.fail("Planning job did not finish")


def test_immutable_run_has_exact_dashboard_and_excel_totals(planning_input):
    client, request = planning_input
    route, result = complete(client, request)
    assert result.get("run_id"), "The job must publish an authoritative run ID"
    direct = client.get("/api/runs/" + result["run_id"])
    assert direct.status_code == 200
    assert direct.json() == result
    assert complete(client, request)[1]["run_id"] == result["run_id"]
    workbook = client.get(result["download_url"])
    assert workbook.content == client.get(route + "/workbook").content
    with BytesIO(workbook.content) as contents:
        book = load_workbook(contents, read_only=True)
        metadata = dict(book["Planning run"].values)
        assert metadata["Run ID"] == result["run_id"]
        assert len(result["run"]["dataset_fingerprint"]) == 64
        summary = dict(book["Summary"].values)
        for key in ("demand_units", "paid_hours", "active_hours", "estimated_labor_cost", "uncovered_worker_slots"):
            assert summary[key] == pytest.approx(result["summary"][key])
        book.close()


def test_other_session_cannot_read_or_modify_a_workspace_job(planning_input):
    owner, request = planning_input
    route, result = complete(owner, request)
    with TestClient(app) as other:
        other.post("/api/workspaces").raise_for_status()
        for path in (route, route + "/results", route + "/workbook"):
            assert other.get(path).status_code == 404
        assert other.post(f"/api/workspaces/{request['workspace_id']}/replacement").status_code == 404
        assert other.get("/api/runs/" + result["run_id"]).status_code == 404
        assert owner.get(route + "/results").status_code == 200


def test_config_inspection_rejects_duplicate_roles(planning_input):
    client, request = planning_input
    roles = request["config"]["roles"]
    request["config"]["roles"] = roles + [roles[0]]
    assert client.post("/api/config/inspect", json={"config": request["config"]}).status_code == 422


def test_owner_can_transfer_operational_workspace_once():
    with TestClient(app) as source, TestClient(app) as browser, TestClient(app) as other:
        workspace = source.post("/api/workspaces").json()["id"]
        owned = f"/api/operations/v1/workspaces/{workspace}/configuration"
        assert browser.get(owned).status_code == 404
        code = source.post(f"/api/workspaces/{workspace}/access-transfer").json()["code"]
        body = dict(workspace_id=workspace, code=code)
        assert browser.post("/api/workspace-access/claim", json=body).status_code == 200
        assert browser.get(owned).status_code == source.get(owned).status_code == 200
        assert other.post("/api/workspace-access/claim", json=body).status_code == 404
        assert other.get(owned).status_code == 404


def test_fixed_shortage_agrees_in_dashboard_chat_and_workbook(planning_input):
    client, request = planning_input
    business = request["config"]
    business["roles"].append(dict(role_id="relief", hourly_cost=6, maximum_headcount=0))
    business["fixed_coverage_windows"] = [dict(name="Relief", start="14:00", end="15:00", minimum_headcount=1,
                                               eligible_roles=["relief"], weekdays=list(range(7)))]
    request["settings"]["forecast_days"] = 1
    route, result = complete(client, request)
    summary = result["summary"]
    assert summary["ordinary_shortage_slots"] == 0
    assert summary["fixed_shortage_slots"] == summary["uncovered_worker_slots"] == 2
    assert summary["coverage_status"] == "soft_shortage"
    assert sum(row["shortage_headcount"] for row in result["fixed_coverage"]) == 2
    context = {**request, "run_id": result["run_id"]}
    reply = client.post("/api/chat", json={**context, "message": "How many workers are missing?"})
    assert reply.status_code == 200, reply.text
    chat = reply.json()
    assert chat["run_id"] == result["run_id"], chat
    values = {fact["metric"]: fact["value"] for fact in chat["facts"]}
    assert values["uncovered_worker_slots"] == values["fixed_shortage_slots"] == 2
    workbook_bytes = client.get(chat["download_url"]).content
    assert workbook_bytes == client.get(route + "/workbook").content
    book = load_workbook(BytesIO(workbook_bytes), read_only=True)
    assert dict(book["Summary"].values)["fixed_shortage_slots"] == 2
    rows = list(book["Fixed coverage"].values)
    shortage = rows[0].index("shortage_headcount")
    assert sum(row[shortage] for row in rows[1:]) == 2
    book.close()
    scoped = client.post("/api/chat", json={**context, "conversation_id": chat["conversation_id"],
                                           "message": "What about relief only?"}).json()
    assert scoped["run_id"] and scoped["run_id"] != result["run_id"], scoped
    assert {fact["metric"]: fact["value"] for fact in scoped["facts"]}["uncovered_worker_slots"] == 2


def test_closed_future_is_a_completed_zero_interval_run(planning_input):
    client, request = planning_input
    request["config"]["closed_dates"] = ["2026-02-09", "2026-02-10"]
    _, result = complete(client, request)
    assert result["status"] == "CLOSED_SCOPE"
    assert result["forecast"] == result["shifts"] == []
    assert result["summary"]["paid_hours"] == result["summary"]["uncovered_worker_slots"] == 0
    assert client.get(result["download_url"]).content.startswith(b"PK")


def test_operational_chat_checkout_scenario_has_its_own_run():
    from datetime import timedelta
    from examples.inference_workflows import DAY, LUNCH, PREP, configuration, restaurant

    with TestClient(app) as client:
        workspace = client.post("/api/workspaces").json()["id"]
        base = f"/api/operations/v1/workspaces/{workspace}"
        span = dict(start=str(DAY), end=str(DAY))

        def post(path, data):
            response = client.post(base + path, json=data)
            assert response.is_success, response.text
            return response.json()

        proposal = post("/proposals", dict(**span, revision=0, configuration=configuration()))
        post(f"/proposals/{proposal['id']}/apply", dict(revision=0, approved=True))
        uploaded = client.post("/api/raw-datasets", params=dict(workspace_id=workspace),
                               files={"file": ("orders.csv", restaurant().to_csv(index=False), "text/csv")})
        uploaded.raise_for_status()
        raw = uploaded.json()
        candidate = post("/prepare", dict(raw_id=raw["id"], candidate_revision=raw["candidate_revision"],
                         columns=dict(timestamp="timestamp", location="location"), revision=1,
                         complete_observations=[dict(location="downtown", start=str(DAY - timedelta(days=28)),
                                                     end=str(DAY - timedelta(days=1)))]))
        active = post("/activate", dict(revision=1, candidate_revision=raw["candidate_revision"],
                                       candidate_id=candidate["id"]))
        result = post("/preview", dict(**span, revision=1, **active, origin="forecast",
                                      destination_ids=[PREP, LUNCH], joint_workload_quantile=.9,
                                      joint_workload_rules=["lunch_prep"]))
        initial_book = client.get(base + f"/previews/{result['id']}/workbook")
        assert initial_book.content == client.get(f"/api/runs/{result['id']}/workbook").content
        chat = client.post("/api/chat", json=dict(operational_workspace_id=workspace, operational_run_id=result["id"],
                           message="What if I reduce checkout staffing to one?"))
        assert chat.is_success, chat.text
        reply = chat.json()
        assert reply["run_id"] and reply["run_id"] != result["id"], reply
        alternative = client.get(f"/api/runs/{reply['run_id']}").json()
        assert alternative["run"]["parent_run_id"] == result["id"]
        assert alternative["summary"]["estimated_labor_cost"] == 165
        assert alternative["summary"]["weighted_shortage"] == 12
        assert alternative["summary"]["service_target_status"] == "failed"
        metrics = {fact["metric"]: fact["value"] for fact in reply["facts"]}
        assert metrics["estimated_labor_cost"] == 165 and metrics["mean_wait_started_seconds"] == 300
        out = client.get(reply["download_url"])
        book = load_workbook(BytesIO(out.content), read_only=True)
        assert dict(book["Planning run"].values)["Run ID"] == reply["run_id"]
        assert dict(book["Summary"].values)["estimated_labor_cost"] == 165
        book.close()
        assert client.get(base + f"/previews/{result['id']}/workbook").content == initial_book.content
        cheapest = client.post("/api/chat", json=dict(operational_workspace_id=workspace, operational_run_id=result["id"],
                               conversation_id=reply["conversation_id"], message="Show the cheapest feasible alternative."))
        assert cheapest.is_success, cheapest.text
        assert cheapest.json()["run_id"] == result["id"], cheapest.json()


@pytest.mark.parametrize("row", ["", "site_a,2026-01-05T14:00:00,inf",
                                 "site_a,2026-01-05T14:00:00.001,1",
                                 "site_a,2026-01-05T14:00:00-05:00,1"])
def test_canonical_upload_rejects_invalid_demand_inputs(row):
    with TestClient(app) as client:
        workspace = client.post("/api/workspaces").json()["id"]
        upload = client.post("/api/datasets", params={"workspace_id": workspace},
                             files={"file": ("demand.csv", "location_id,bucket_start,demand_units\n" + row)})
        assert upload.status_code == 422, upload.text


def test_raw_import_does_not_invent_days_for_unobserved_sites():
    with TestClient(app) as client:
        workspace = client.post("/api/workspaces").json()["id"]
        raw = client.post("/api/raw-datasets", params={"workspace_id": workspace},
                          files={"file": ("events.csv", "when,site\n02/03/2026 14:00,north\n14/03/2026 14:00,south")}).json()
        body = dict(workspace_id=workspace, raw_id=raw["id"], candidate_revision=raw["candidate_revision"], config=config(),
                    timestamp_column="when", location_column="site")
        preview = client.post("/api/datasets/date-preview", json=body).json()
        assert preview["preview"][0]["parsed"].startswith("2026-03-02")
        demand = client.post("/api/datasets/map", json=body).json()
        assert demand["rows"] == 4
        assert {row["bucket_start"][:10] for row in demand["preview"]} == {"2026-03-02", "2026-03-14"}


def test_zero_demand_has_a_valid_poisson_backtest():
    from forecast_candidates import rolling_backtest_models

    zero = sample_demand(26).assign(demand_units=0)
    predictions, scorecard = rolling_backtest_models(zero, ["seasonal_median", "hist_gradient_boosting"],
                                                     horizon_days=3, folds=2, min_training_days=14)
    assert predictions["prediction"].eq(0).all()
    assert scorecard["mae"].eq(0).all()
    assert scorecard["wape"].isna().all()
