"""Actual queued work remains bounded after cancellation and workspace deletion."""
from threading import Event

from fastapi import HTTPException
from fastapi.testclient import TestClient
import pytest

import backend.main as main
from backend.job_executor import BoundedExecutor
from backend.session_access import digest
from examples.edelman_research_demo import approve_input, complete


def job_counts():
    with main.store.transaction(write=False) as connection:
        jobs = connection.execute("SELECT count(*) FROM workspace_items WHERE kind='job'").fetchone()[0]
        receipts = connection.execute("SELECT count(*) FROM audit_events WHERE category='job_queued'").fetchone()[0]
    return jobs, receipts


def hold_worker(workspace, token):
    entered, release = Event(), Event()

    def blocked(_progress):
        entered.set()
        assert release.wait(20), "Synthetic queue holder was not released."
        return {}

    running = main.submit_job(workspace, token, blocked)
    assert entered.wait(5)
    queued = [main.submit_job(workspace, token, lambda _progress: {}) for _ in range(3)]
    return running, queued, release


def test_cancelled_api_jobs_do_not_release_undrained_worker_admission(monkeypatch):
    executor = BoundedExecutor(max_workers=1, capacity=4)
    monkeypatch.setattr(main, "executor", executor)
    release = None
    try:
        with TestClient(main.app) as client:
            workspace, input_id, _ = approve_input(client)
            token = digest(client.cookies["wpa_session"])
            baseline = complete(client, client.post("/api/jobs", json={"workspace_id": workspace, "planning_input_id": input_id}))
            assert baseline["status"] == "completed"
            run_id = main.store.job(baseline["id"])["run_id"]
            _, queued, release = hold_worker(workspace, token)
            for job in queued:
                response = client.post("/api/jobs/" + job["id"] + "/cancel", json={})
                assert response.status_code == 200 and response.json()["status"] == "cancelled"
            before = job_counts()
            for _ in range(8):
                with pytest.raises(HTTPException) as refusal:
                    main.submit_job(workspace, token, lambda _progress: {})
                assert refusal.value.status_code == 429
                assert job_counts() == before
            response = client.post("/api/jobs", json={"workspace_id": workspace, "planning_input_id": input_id})
            assert response.status_code == 429 and job_counts() == before
            response = client.post("/api/runs/" + run_id + "/comparison", json={})
            assert response.status_code == 429 and job_counts() == before
    finally:
        if release:
            release.set()
        executor.shutdown(wait=True)


def test_workspace_deletion_cannot_free_slots_until_actual_tasks_drain(monkeypatch):
    executor = BoundedExecutor(max_workers=1, capacity=4)
    monkeypatch.setattr(main, "executor", executor)
    release = None
    try:
        with TestClient(main.app) as client:
            workspace = client.post("/api/workspaces", json={"name": "Synthetic old queue"}).json()["id"]
            token = digest(client.cookies["wpa_session"])
            running, queued, release = hold_worker(workspace, token)
            assert client.delete("/api/workspaces/" + workspace).status_code == 204
            assert all(main.store.job(job["id"]) is None for job in [running, *queued])
            replacement = client.post("/api/workspaces", json={"name": "Synthetic new queue"}).json()["id"]
            before = job_counts()
            for _ in range(8):
                with pytest.raises(HTTPException) as refusal:
                    main.submit_job(replacement, token, lambda _progress: {})
                assert refusal.value.status_code == 429 and job_counts() == before
            release.set()
            # A barrier submitted directly to the underlying local test pool
            # proves all previously admitted WorkItems have actually drained.
            executor.pool.submit(lambda: None).result(timeout=10)
            reusable = executor.submit(lambda: "slot reused after drain")
            assert reusable.result(timeout=5) == "slot reused after drain"
            created = main.submit_job(replacement, token, lambda _progress: {})
            assert created["id"] and main.store.job(created["id"]) is not None
    finally:
        if release:
            release.set()
        executor.shutdown(wait=True)
