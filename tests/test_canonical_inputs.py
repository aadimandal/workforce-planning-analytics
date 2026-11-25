"""Canonical planning input evidence and concurrency with the published ingestion paths."""
from concurrent.futures import ThreadPoolExecutor
from datetime import date
from io import BytesIO
import sqlite3

import pandas as pd
import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient
from openpyxl import Workbook

from backend.main import app, preparation_fingerprint
from backend.canonical_inputs import PlanningInputRequest, PlanningInputs
from backend.persistence import LocalStore, store
from test_planning_engine_workflow import config, sample_demand


def require(response):
    assert response.is_success, response.text
    return response.json()


def settings():
    policy = config()
    policy["backtest_settings"] = {"models": ["seasonal_median"], "training_days": 14, "folds": 1,
                                    "evaluation_horizon_days": 7, "forecast_days": 3, "metric": "mae"}
    return policy


def request_for(dataset, activated, *, start="2026-01-05", end="2026-02-08", **extra):
    return PlanningInputRequest(dataset_id=dataset, dataset_revision=activated["revision"],
                                configuration_version=activated["config_version"], timezone="America/Indiana/Indianapolis",
                                demand_definition="items sold", demand_units="items", observation_windows=[
                                    {"location_id": "site_a", "start_date": start, "end_date": end}
                                ], **extra)


def active_aggregate(client, frame, policy):
    workspace = require(client.post("/api/workspaces"))["id"]
    uploaded = require(client.post("/api/datasets", params={"workspace_id": workspace},
                                   files={"file": ("synthetic.csv", frame.to_csv(index=False))}))
    activated = require(client.post(f"/api/workspaces/{workspace}/activate",
                                    json={"dataset_id": uploaded["id"], "config": policy}))
    return workspace, request_for(uploaded["id"], activated)


def codes(assessment):
    return {issue["code"] for issue in assessment["blockers"]}


def test_aggregate_keeps_real_zero_and_blocks_absent_interval_even_after_attestation():
    inputs = PlanningInputs(store, preparation_fingerprint)
    frame = sample_demand(35)
    frame.loc[0, "demand_units"] = 0
    with TestClient(app) as client:
        workspace, request = active_aggregate(client, frame, settings())
        preview = inputs.assess(workspace, request)
        assert preview["ready"]
        assert preview["coverage"]["explicit_zero_intervals"] == 1
        assert preview["coverage"]["capture_attested_zero_intervals"] == 0
        approval = inputs.approve(workspace, request, preview["fingerprint"])
        assert approval["confirmed_mapping"]["timestamp_column"] == "bucket_start"
        assert approval["forecast_horizon_days"] == 3
        assert approval["version"] == 1
        assert inputs.approve(workspace, request, preview["fingerprint"]) == approval
        reopened = PlanningInputs(LocalStore(store.path), preparation_fingerprint)
        restored, demand = reopened.resolve(workspace, approval["id"])
        assert restored == approval
        assert demand.demand_units.tolist() == frame.demand_units.tolist()
        with store.transaction() as conn:
            with pytest.raises(sqlite3.IntegrityError, match="immutable"):
                conn.execute("UPDATE approved_planning_inputs SET observations='{}' WHERE id=?", (approval["id"],))
        other = require(client.post("/api/workspaces"))["id"]
        with pytest.raises(HTTPException) as missing:
            reopened.get(other, approval["id"])
        assert missing.value.status_code == 404

        incomplete, missing_request = active_aggregate(client, frame.iloc[1:], settings())
        missing_request.observation_windows[0].complete_capture = True
        blocked = inputs.assess(incomplete, missing_request)
        assert codes(blocked) == {"missing_open_intervals"}
        assert blocked["coverage"]["missing_intervals"] == 1
        assert blocked["coverage"]["sample_missing"][0]["bucket_start"] == "2026-01-05T14:00:00"
        assert blocked["fingerprint"] is None


def test_same_base_concurrent_reviews_do_not_supersede_one_another():
    inputs = PlanningInputs(store, preparation_fingerprint)
    with TestClient(app) as client:
        workspace, first = active_aggregate(client, sample_demand(35), settings())
        second = first.model_copy(update={"demand_definition": "sold items"})
        candidates = [(r, inputs.assess(workspace, r)["fingerprint"]) for r in (first, second)]

        def approve(candidate):
            try:
                return inputs.approve(workspace, *candidate)
            except HTTPException as error:
                return error.status_code

        with ThreadPoolExecutor(max_workers=2) as executor:
            records = list(executor.map(approve, candidates))
        assert records.count(409) == 1
        old = inputs.latest(workspace)
        assert old["version"] == 1
        corrected = first.model_copy(update={"demand_definition": "units purchased"})
        new = inputs.approve(workspace, corrected, inputs.assess(workspace, corrected)["fingerprint"])
        assert new["version"] == 2
        assert inputs.get(workspace, old["id"]) == old
        with pytest.raises(HTTPException) as stale:
            inputs.require_current(workspace, old["id"])
        assert stale.value.status_code == 409
        assert inputs.resolve(workspace)[0] == new

        policy = settings()
        policy["roles"][1]["hourly_cost"] = 21
        require(client.put(f"/api/workspaces/{workspace}/configuration",
                           json={"expected_version": first.configuration_version, "config": policy}))
        with pytest.raises(HTTPException) as stale:
            inputs.require_current(workspace, new["id"])
        assert stale.value.status_code == 409


def test_upgrade_preserves_workspace_version_and_rechecks_grant_before_commit(tmp_path):
    legacy = LocalStore(tmp_path / "existing.sqlite")
    with legacy.transaction() as conn:
        conn.execute("INSERT INTO workspaces VALUES(?,?,?)", ("original", "Existing workspace", "{}"))
        assert conn.execute("SELECT 1 FROM sqlite_master WHERE name='approved_planning_inputs'").fetchone() is None
    assert legacy.save_config("original", "basic", settings()) == 1
    upgraded = PlanningInputs(legacy, preparation_fingerprint)
    assert upgraded.latest("original") is None
    assert legacy.config("original") == (1, settings())
    with legacy.transaction() as conn:
        assert conn.execute("PRAGMA foreign_key_check").fetchall() == []

    inputs = PlanningInputs(store, preparation_fingerprint)
    with TestClient(app) as client:
        workspace, request = active_aggregate(client, sample_demand(35), settings())
        token = inputs.assess(workspace, request)["fingerprint"]

        def lost_grant():
            raise HTTPException(404, "Workspace not found.")

        with pytest.raises(HTTPException) as missing:
            inputs.approve(workspace, request, token, authorize=lost_grant)
        assert missing.value.status_code == 404
        assert inputs.latest(workspace) is None
        saved = inputs.approve(workspace, request, token)
        assert require(client.get(f"/api/workspaces/{workspace}"))["planning_input"]["id"] == saved["id"]
        assert client.delete(f"/api/workspaces/{workspace}").status_code == 204
        assert inputs.latest(workspace) is None


def test_confirmed_requirements_must_be_supported_and_applied():
    inputs = PlanningInputs(store, preparation_fingerprint)
    with TestClient(app) as client:
        workspace, request = active_aggregate(client, sample_demand(35), settings())
        path = f"/api/workspaces/{workspace}/business/proposals"
        old = inputs.approve(workspace, request, inputs.assess(workspace, request)["fingerprint"])
        proposal = require(client.post(path, json={"message": "Workers earn $21. Our weekly labor budget is $900."}))
        require(client.post(f"{path}/{proposal['id']}/confirm"))
        with pytest.raises(HTTPException) as stale:
            inputs.resolve(workspace, old["id"])
        assert stale.value.status_code == 409
        review = inputs.assess(workspace, request)
        assert codes(review) == {"unapplied_requirement", "unsupported_requirement"}
        assert any("budget" in row["message"].lower() for row in review["blockers"])
        assert any("worker" in row["message"].lower() for row in review["blockers"])


def event_book():
    book = Workbook()
    book.active.title = "Notes"
    book.active.append(["note"])
    book.active.append(["This sheet contains no observations."])
    tab = book.create_sheet("Observations")
    tab.append(["when", "site", "units", "other"])
    for i, day in enumerate(pd.date_range("2026-01-05", periods=35)):
        tab.append([(day + pd.Timedelta(hours=14)).to_pydatetime(), "site_a", 0 if i == 0 else 5, 6])
    stream = BytesIO()
    book.save(stream)
    return stream.getvalue()


def test_selected_sheet_mapping_attests_absence_without_reusing_legacy_dense_zeros():
    inputs = PlanningInputs(store, preparation_fingerprint)
    with TestClient(app) as client:
        workspace = require(client.post("/api/workspaces"))["id"]
        path = f"/api/workspaces/{workspace}"
        start, end = date(2026, 1, 5), date(2026, 2, 8)
        files = {"file": ("synthetic-events.xlsx", event_book())}
        attachment = require(client.post(path + "/files", params={"sheet": "Observations"}, files=files))
        raw = require(client.post("/api/raw-datasets", params={"workspace_id": workspace, "sheet": "Observations"},
                                  files=files))
        policy = settings()
        candidate = require(client.post("/api/datasets/map", json={
            "raw_id": raw["id"], "workspace_id": workspace, "config": policy,
            "timestamp_column": "when", "location_column": "site", "quantity_column": "units",
            "candidate_revision": raw["candidate_revision"]
        }))
        activated = require(client.post(path + "/activate", json={"dataset_id": candidate["id"], "config": policy}))
        request = request_for(candidate["id"], activated, source_file_id=attachment["id"], mapping_revision=1)
        assert codes(inputs.assess(workspace, request)) == {"unconfirmed_mapping", "unconfirmed_observation_capture"}
        mapping_path = f"{path}/files/{attachment['id']}/mapping"
        for i, words in enumerate(("when is the order timestamp", "site is the store ID", "units is demand units")):
            require(client.post(mapping_path, json={"sheet": "Observations", "revision": i, "message": words}))
        request.mapping_revision = 3
        assert codes(inputs.assess(workspace, request)) == {"unconfirmed_observation_capture"}
        request.observation_windows[0].complete_capture = True
        review = inputs.assess(workspace, request)
        assert review["ready"], review
        assert review["coverage"]["explicit_zero_intervals"] == 1
        assert review["coverage"]["capture_attested_zero_intervals"] == 35
        approval = inputs.approve(workspace, request, review["fingerprint"])
        _, demand = inputs.resolve(workspace, approval["id"])
        assert demand.demand_units.sum() == 34 * 5
        assert approval["sheet"] == "Observations"
        assert approval["observation_windows"][0]["start_date"] == start.isoformat()
        assert approval["observation_windows"][0]["end_date"] == end.isoformat()
        assert approval["quality_findings"]["source_rows"] == 35
        require(client.post(mapping_path, json={"sheet": "Observations", "revision": 3,
                                               "message": "other is demand units"}))
        with pytest.raises(HTTPException) as stale:
            inputs.require_current(workspace, approval["id"])
        assert stale.value.status_code == 409
        assert codes(inputs.assess(workspace, request)) == {"unconfirmed_mapping"}


def test_validated_wall_times_fail_closed_when_open_during_clock_transition():
    inputs = PlanningInputs(store, preparation_fingerprint)
    policy = settings()
    policy["operating_hours"] = dict.fromkeys(policy["operating_hours"], "01:00-03:00")
    buckets = [
        ("site_a", day + pd.Timedelta(minutes=minute), 1)
        for day in pd.date_range("2026-02-10", periods=35)
        for minute in (60, 90, 120, 150)
    ]
    frame = pd.DataFrame(buckets, columns=["location_id", "bucket_start", "demand_units"])
    with TestClient(app) as client:
        workspace, request = active_aggregate(client, frame, policy)
        request.observation_windows[0].start_date = date(2026, 2, 10)
        request.observation_windows[0].end_date = date(2026, 3, 16)
        reviewed = inputs.assess(workspace, request)
        assert codes(reviewed) == {"unsupported_local_time"}
        assert reviewed["coverage"]["unsupported_local_intervals"] == 2
