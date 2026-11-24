"""Exercise the disk-backed API across two independent, sequential Python interpreters."""
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from hashlib import sha256
import json
import os
from pathlib import Path
import sqlite3
import subprocess
import sys

from fastapi.testclient import TestClient
import pytest


def api(response):
    assert response.is_success, response.text[:1000]
    return response.json()


def digest(data):
    return sha256(data).hexdigest()


def seed(path):
    from backend.main import app, queued_job
    from test_operating_periods import DAY, example, transactions
    from test_planning_engine_workflow import config, sample_demand
    from test_planning_runs import complete

    with TestClient(app) as client:
        wid = api(client.post("/api/workspaces", json={"name": "Synthetic shop"}))["id"]
        workspace_path = f"/api/workspaces/{wid}"
        data = sample_demand(35).to_csv(index=False).encode()
        dataset = api(client.post("/api/datasets", params={"workspace_id": wid}, files={"file": ("demand.csv", data)}))
        business = config()
        activated = api(client.post(workspace_path + "/activate", json={"dataset_id": dataset["id"], "config": business}))
        request = dict(workspace_id=wid, dataset_id=dataset["id"], revision=activated["revision"], config=business,
                       settings=dict(models=["seasonal_median"], training_days=14, folds=1, evaluation_horizon_days=7,
                                     forecast_days=2))
        job, result = complete(client, request)
        expected_book = digest(client.get(result["download_url"]).content)
        mapping = api(client.post("/api/mappings", json={"name": "Synthetic orders", "mapping": {"timestamp_column": "when"}}))
        code = api(client.post(workspace_path + "/access-transfer"))["code"]
        pending = queued_job(wid)
        op_workspace = api(client.post("/api/workspaces", json={"name": "Synthetic restaurant"}))["id"]
        op = f"/api/operations/v1/workspaces/{op_workspace}"
        proposal = api(client.post(op + "/proposals", json=dict(revision=0, start=str(DAY), end=str(DAY), configuration=example())))
        api(client.post(op + "/proposals/" + proposal["id"] + "/apply", json={"revision": 0, "approved": True}))
        start = DAY - timedelta(days=14)
        raw = api(client.post("/api/raw-datasets", params={"workspace_id": op_workspace},
                              files={"file": ("orders.csv", transactions(start, 14).to_csv(index=False))}))
        prep = dict(revision=1, candidate_revision=raw["candidate_revision"], raw_id=raw["id"],
                    columns={"timestamp": "timestamp", "location": "location"},
                    complete_observations=[dict(location=site, start=str(start), end=str(DAY - timedelta(days=1)))
                                           for site in example()["locations"]])
        candidate = api(client.post(op + "/prepare", json=prep))
        active = api(client.post(op + "/activate", json=dict(revision=1, candidate_revision=raw["candidate_revision"],
                                                             candidate_id=candidate["id"])))
        query = dict(revision=1, start=str(DAY), end=str(DAY), origin="forecast", **active)
        preview = api(client.post(op + "/preview", json=query))
        op_book = client.get(op + "/previews/" + preview["id"] + "/workbook")
        assert op_book.is_success
        state = dict(cookie=client.cookies.get("wpa_session"), workspace=wid, request=request, run=result["run_id"],
                     job=job, pending=pending, mapping=mapping["id"], transfer=code, book=expected_book,
                     upload_sha=digest(data), operational=op, op_workspace=op_workspace, op_run=preview["id"],
                     op_book=digest(op_book.content), query=query)
        path.write_text(json.dumps(state))


def recover(path):
    from backend.main import app
    from backend.persistence import store
    from test_planning_runs import complete

    saved = json.loads(path.read_text())
    wid, request = saved["workspace"], saved["request"]
    workspace = f"/api/workspaces/{wid}"
    with TestClient(app) as owner, TestClient(app) as stranger:
        owner.cookies.set("wpa_session", saved["cookie"])
        assert {w["id"] for w in api(owner.get("/api/workspaces"))["workspaces"]} == {wid, saved["op_workspace"]}
        restored = api(owner.get(workspace))
        assert restored["dataset"]["id"] == restored["active"] == request["dataset_id"]
        assert restored["dataset"]["filename"] == "demand.csv" and restored["dataset"]["rows"] > 0
        assert restored["config"] == request["config"] and restored["revision"] == request["revision"]
        assert api(owner.get("/api/mappings/" + saved["mapping"]))["profile"]["name"] == "Synthetic orders"
        assert api(owner.get("/api/jobs/" + saved["pending"]))["stage"] == "Interrupted"
        assert api(owner.get(saved["job"] + "/results"))["run_id"] == saved["run"]
        assert api(owner.get(workspace + "/runs"))["runs"][0]["id"] == saved["run"]
        assert digest(owner.get("/api/runs/" + saved["run"] + "/workbook").content) == saved["book"]
        assert complete(owner, request)[1]["run_id"] == saved["run"]
        with store.transaction() as db:
            original = db.execute("SELECT sha256,original FROM uploads WHERE id=?", (request["dataset_id"],)).fetchone()
            assert original["sha256"] == digest(original["original"]) == saved["upload_sha"]
            with pytest.raises(sqlite3.IntegrityError, match="immutable"):
                db.execute("UPDATE planning_runs SET workbook=X'00' WHERE id=?", (saved["run"],))

        op = saved["operational"]
        assert api(owner.get(op + "/configuration"))["revision"] == 1
        assert saved["op_run"] in {p["id"] for p in api(owner.get(op + "/previews"))}
        assert digest(owner.get(op + "/previews/" + saved["op_run"] + "/workbook").content) == saved["op_book"]
        assert api(owner.post(op + "/preview", json=saved["query"]))["plan"]["status"] == "covered"
        assert api(stranger.get("/api/workspaces"))["workspaces"] == []
        assert stranger.delete(workspace).status_code == 404
        for route in (workspace, workspace + "/runs", saved["job"], "/api/mappings/" + saved["mapping"],
                      "/api/runs/" + saved["run"] + "/workbook", op + "/previews"):
            assert stranger.get(route).status_code == 404, route
        assert api(stranger.post("/api/workspaces"))["id"] != wid
        # A digest taken from storage cannot be presented as a valid cookie.
        with TestClient(app) as forged:
            forged.cookies.set("wpa_session", digest(saved["cookie"].encode()))
            assert forged.get(workspace).status_code == 404
        transfer = {"workspace_id": wid, "code": saved["transfer"]}
        api(stranger.post("/api/workspace-access/claim", json=transfer))
        assert stranger.post("/api/workspace-access/claim", json=transfer).status_code == 404
        assert stranger.get(op + "/previews").status_code == 404

        # A revision authorizes one competing configuration edit.
        version = restored["config_version"]
        def change(wage):
            config = {**request["config"], "roles": [{**role, "hourly_cost": wage} for role in request["config"]["roles"]]}
            return owner.put(workspace + "/configuration", json={"expected_version": version, "config": config}).status_code
        with ThreadPoolExecutor(max_workers=2) as pool:
            assert sorted(pool.map(change, [20, 21])) == [200, 409]
        stale_activation = {"dataset_id": request["dataset_id"], "config": request["config"], "expected_config_version": version}
        assert owner.post(workspace + "/activate", json=stale_activation).status_code == 409
        assert api(owner.get(workspace))["config_version"] == version + 1
        assert api(owner.get(saved["job"] + "/results"))["config"] == request["config"]

        assert owner.delete(workspace).status_code == 204
        assert stranger.get(workspace).status_code == 404
        assert owner.get(saved["job"]).status_code == 404
        assert owner.get("/api/runs/" + saved["run"] + "/workbook").status_code == 404
        assert owner.get(op + "/previews").status_code == 200
        with store.transaction() as db:
            for table in ("configurations", "uploads", "datasets", "workspace_items", "planning_runs", "grants", "transfers"):
                assert db.execute(f"SELECT COUNT(*) FROM {table} WHERE workspace_id=?", (wid,)).fetchone()[0] == 0


def test_workspace_inputs_results_and_grants_survive_restart(tmp_path):
    root = Path(__file__).resolve().parents[1]
    env = {**os.environ, "WORKFORCE_AI_DB": str(tmp_path / "test.sqlite"), "PYTHONPATH": os.pathsep.join(map(str, [root, root / "src"]))}
    for phase in ("seed", "recover"):
        subprocess.run([sys.executable, __file__, phase, str(tmp_path / "test-state.json")], cwd=root, env=env,
                       check=True, timeout=120)


if __name__ == "__main__":
    {"seed": seed, "recover": recover}[sys.argv[1]](Path(sys.argv[2]))
