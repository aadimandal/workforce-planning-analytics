"""Local-origin, request-size, job-admission and private database regressions."""
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor
import os

from fastapi.testclient import TestClient
import pytest

from backend.main import app, queued_job, store
from backend.persistence import LocalStore


def state():
    with store.transaction(write=False) as connection:
        return {name: connection.execute(f"SELECT count(*) FROM {name}").fetchone()[0]
                for name in ("workspaces", "sessions", "grants", "workspace_items", "planning_runs")}


@pytest.mark.parametrize("headers", [
    {"Origin": "https://untrusted.invalid"}, {"Origin": "null"}, {"Sec-Fetch-Site": "cross-site"},
    {"Host": "rebind.invalid:8000"}, {"Host": "127.0.0.1.evil.invalid"},
])
def test_untrusted_browser_does_not_create_a_session_or_business_record(headers):
    before = state()
    with TestClient(app) as client:
        response = client.post("/api/workspaces", json={"name": "Hostile browser canary"}, headers=headers)
    assert response.status_code in {400, 403}
    assert "set-cookie" not in response.headers
    assert state() == before


def test_local_origin_headers_and_download_headers():
    with TestClient(app, base_url="http://127.0.0.1:8000") as client:
        response = client.post("/api/workspaces", json={"name": "Local boundary fixture"},
                               headers={"Origin": "http://127.0.0.1:8000"})
        assert response.status_code == 200
        assert "httponly" in response.headers["set-cookie"].lower()
        assert "samesite=lax" in response.headers["set-cookie"].lower()
        assert response.headers["x-content-type-options"] == "nosniff"
        assert "frame-ancestors 'none'" in response.headers["content-security-policy"]
        assert response.headers["referrer-policy"] == "no-referrer"
        identifier = response.json()["id"]
        assert client.get("/api/workspaces/" + identifier, headers={"Origin": "https://untrusted.invalid"}).status_code == 403
        assert client.delete("/api/workspaces/" + identifier).status_code == 204
        assert client.get("/docs").status_code == 404
        assert client.get("/openapi.json").status_code == 404


def test_oversized_and_simple_form_requests_do_not_mutate_state():
    before = state()
    with TestClient(app) as client:
        cases = [(b"{}", {"Content-Type": "application/json", "Content-Length": str(3 * 1024 * 1024)}, 413),
                 (b'{"name":"' + b"a" * (2 * 1024 * 1024) + b'"}', {"Content-Type": "application/json"}, 413),
                 (b"name=canary", {"Content-Type": "application/x-www-form-urlencoded"}, 415)]
        for body, headers, code in cases:
            assert client.post("/api/workspaces", content=body, headers=headers).status_code == code
            assert state() == before


def test_request_gate_counts_actual_stream_bytes_without_length():
    before = state()
    with TestClient(app) as client:
        response = client.post("/api/workspaces", content=iter([b"x" * 700_000] * 4), headers={"Content-Type": "application/json"})
        assert response.status_code == 413
    assert state() == before


def test_expired_total_body_deadline_cannot_mutate_state(monkeypatch):
    before = state()
    monkeypatch.setattr("backend.local_security.BODY_SECONDS", 0)
    with TestClient(app) as client:
        assert client.post("/api/workspaces", json={"name": "Timeout canary"}).status_code == 408
    assert state() == before


def test_calculation_queue_limit_is_transactional():
    with TestClient(app) as client:
        workspace = client.post("/api/workspaces", json={"name": "Bounded job fixture"}).json()["id"]
        try:
            for _ in range(4):
                queued_job(workspace)
            before = state()
            with pytest.raises(Exception) as error:
                queued_job(workspace)
            assert getattr(error.value, "status_code", None) == 429
            assert state() == before
        finally:
            client.delete("/api/workspaces/" + workspace)


def test_storage_threshold_refuses_new_state_and_allows_deletion(monkeypatch):
    with TestClient(app) as client:
        workspace = client.post("/api/workspaces", json={"name": "Storage limit fixture"}).json()["id"]
        before = state()
        monkeypatch.setattr("backend.local_security.MAX_DATABASE_BYTES", 0)
        response = client.post("/api/workspaces", json={"name": "Must not be stored"})
        assert response.status_code == 507
        assert state() == before
        assert client.get("/api/workspaces/" + workspace).status_code == 200
        assert client.delete("/api/workspaces/" + workspace).status_code == 204


def test_database_file_permissions_and_symlink_rejection(tmp_path):
    database = tmp_path / "private" / "fixture.sqlite"
    local = LocalStore(database)
    assert local.one("PRAGMA foreign_keys")[0] == 1
    assert local.one("PRAGMA secure_delete")[0] == 1
    if os.name == "posix":
        assert database.stat().st_mode & 0o777 == 0o600
        assert database.parent.stat().st_mode & 0o777 == 0o700
        link = tmp_path / "linked.sqlite"
        link.symlink_to(database)
        with pytest.raises(ValueError, match="regular file"):
            LocalStore(link)
        wal = Path(str(database) + "-wal")
        wal.unlink(missing_ok=True)
        wal.symlink_to(tmp_path / "outside")
        with pytest.raises(ValueError, match="regular files"):
            local.connect()


def test_private_database_survives_concurrent_wal_lifecycle(tmp_path):
    local = LocalStore(tmp_path / "private" / "concurrent.sqlite")

    def write_and_read(index):
        with local.transaction() as connection:
            connection.execute("INSERT INTO workspaces VALUES(?,?,?)", (str(index), "Synthetic", "{}"))
        assert local.one("SELECT name FROM workspaces WHERE id=?", (str(index),))[0] == "Synthetic"

    with ThreadPoolExecutor(max_workers=4) as executor:
        list(executor.map(write_and_read, range(32)))
    assert local.one("SELECT count(*) FROM workspaces")[0] == 32
