"""Transactional audit and recovery checks with fictional approved workforce decisions."""
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from hashlib import sha256
import json
import os
from pathlib import Path
import sqlite3
import subprocess
import sys
from types import SimpleNamespace

from fastapi.testclient import TestClient
import pytest

from backend.audit_trail import append_event, local_actor, retain_since, verify_chain
from backend.main import app, store
from backend.persistence import LocalStore
from examples.workforce_backup import copy_snapshot, read_connection, verified_inventory, verify_file
from test_workforce_changes import absences, confirm, scenario
from test_workforce_management import approval, checked, submit, workbook


def events(connection, workspace=None):
    query = "SELECT * FROM audit_events"
    values = ()
    if workspace:
        query += " WHERE workspace_ref=?"
        values = (workspace,)
    return [dict(row) for row in connection.execute(query + " ORDER BY sequence", values)]


def synthetic_process_environment(**settings):
    environment = {key: os.environ[key] for key in ("PATH", "SYSTEMROOT", "TEMP", "TMP", "TMPDIR") if key in os.environ}
    root = Path(__file__).resolve().parents[1]
    environment.update(PYTHONPATH=os.pathsep.join((str(root), str(root / "src"))),
                       OMP_NUM_THREADS="1", OPENBLAS_NUM_THREADS="1", PYTHONNOUSERSITE="1",
                       WPA_CHAT_PROVIDER="disabled", WPA_GEMINI_ENABLED="0", **settings)
    return environment


def test_committed_configuration_and_import_events_rollback_with_business_state(tmp_path):
    local = LocalStore(tmp_path / "state.sqlite")
    workspace = "1" * 32
    with local.transaction() as connection:
        connection.execute("INSERT INTO workspaces VALUES(?,?,?)", (workspace, "Private name canary", "{}"))
    with pytest.raises(RuntimeError), local.transaction() as connection:
        connection.execute("INSERT INTO configurations VALUES(?,?,?,?)", (workspace, "basic", 1, '{"private":"canary"}'))
        raise RuntimeError("Synthetic interrupted transaction")
    with local.transaction(write=False) as connection:
        rows = events(connection)
        assert [row["category"] for row in rows] == ["workspace_created"]
        assert connection.execute("SELECT count(*) FROM configurations").fetchone()[0] == 0
        assert "Private name canary" not in json.dumps(rows) and "private" not in json.dumps(rows)
        assert verify_chain(connection)["events"] == 1


def test_audit_chain_and_local_actor_refs_survive_concurrent_commits_and_detect_tampering(tmp_path):
    local = LocalStore(tmp_path / "state.sqlite")
    actor = "a" * 64

    def save(index):
        with local_actor(actor), local.transaction() as connection:
            connection.execute("INSERT INTO workspaces VALUES(?,?,?)", (f"{index:032x}", "Synthetic", "{}"))

    with ThreadPoolExecutor(max_workers=4) as executor:
        list(executor.map(save, range(16)))
    with local.transaction(write=False) as connection:
        assert verify_chain(connection)["events"] == 16
        assert {row["actor_scope"] for row in events(connection)} == {"local_bearer_session"}
        assert {row["actor_ref"] for row in events(connection)} == {actor}
    with local.transaction() as connection:
        connection.execute("UPDATE audit_events SET category='corrupted' WHERE sequence=1")
    with local.transaction(write=False) as connection, pytest.raises(ValueError, match="does not reconcile"):
        verify_chain(connection)


def test_minimized_audit_retention_removes_old_prefix_without_claiming_independent_anchor(tmp_path):
    local = LocalStore(tmp_path / "state.sqlite")
    with local.transaction() as connection:
        append_event(connection, "synthetic_old")
    cutoff = datetime.now(timezone.utc).isoformat()
    with local.transaction() as connection:
        append_event(connection, "synthetic_new")
        assert retain_since(connection, cutoff) == 1
        assert verify_chain(connection)["events"] == 1
        assert events(connection)[0]["category"] == "synthetic_new"


def test_retention_preserves_newer_receipts_when_wall_clock_moves_backwards(tmp_path, monkeypatch):
    local = LocalStore(tmp_path / "clock-jump.sqlite")
    now = datetime.now(timezone.utc)
    with local.transaction() as connection:
        for age, category in ((40, "old_prefix"), (0, "current"), (39, "old_after_clock_jump")):
            with monkeypatch.context() as clock:
                clock.setattr("backend.audit_trail.datetime", SimpleNamespace(now=lambda zone: now - timedelta(days=age)))
                append_event(connection, category)
        assert retain_since(connection, (now - timedelta(days=30)).isoformat()) == 1
        assert [row["category"] for row in events(connection)] == ["current", "old_after_clock_jump"]
        assert verify_chain(connection)["events"] == 2


def test_offline_cli_prunes_only_old_audit_receipts_and_keeps_continuity(tmp_path, monkeypatch):
    path = tmp_path / "retention.sqlite"
    local = LocalStore(path)
    earlier = datetime.now(timezone.utc) - timedelta(days=40)
    with monkeypatch.context() as clock:
        clock.setattr("backend.audit_trail.datetime", SimpleNamespace(now=lambda zone: earlier))
        with local.transaction() as connection:
            append_event(connection, "synthetic_old")
    with local.transaction() as connection:
        append_event(connection, "synthetic_current")
    output = subprocess.check_output([sys.executable, "-m", "examples.workforce_backup", "prune-audit", str(path), "--days", "30"],
                                     text=True, env=synthetic_process_environment())
    result = json.loads(output)
    assert result["removed_events"] == 1 and result["audit"]["events"] == 1
    assert verify_file(path)["verification"]["audit"]["events"] == 1


def test_security_rejections_and_exports_record_outcomes_without_payloads(monkeypatch):
    monkeypatch.setattr("backend.audit_trail.monotonic", lambda: 1234567)
    with TestClient(app) as client:
        identifier = checked(client.post("/api/workspaces", json={"name": "Private operator name"}))["id"]
        with store.transaction(write=False) as connection:
            before = connection.execute("SELECT count(*) FROM audit_events").fetchone()[0]
        rejected = client.post("/api/workspaces", json={"name": "Secret payload canary"}, headers={"Origin": "https://untrusted.invalid"})
        assert rejected.status_code == 403
        with store.transaction(write=False) as connection:
            rows = events(connection)
            assert len(rows) == before + 1
            assert rows[-1]["category"] == "security_rejection" and json.loads(rows[-1]["details"]) == {"status": 403}
            assert rows[-1]["actor_scope"] == "local_process" and rows[-1]["actor_ref"] is None
            assert "Secret payload canary" not in json.dumps(rows)
            assert "Private operator name" not in json.dumps(rows)
        assert client.delete("/api/workspaces/" + identifier).status_code == 204
        with store.transaction(write=False) as connection:
            assert events(connection, identifier)[-1]["category"] == "workspace_deleted"
            assert verify_chain(connection)["events"] > 0


def test_hostile_rejection_logs_are_bounded_without_allowing_business_mutation(monkeypatch):
    monkeypatch.setattr("backend.audit_trail.monotonic", lambda: 2345678)
    monkeypatch.setattr("backend.audit_trail.MAX_REJECTION_EVENTS_PER_MINUTE", 2)
    with TestClient(app) as client:
        before = store.one("SELECT count(*) FROM workspaces")[0]
        audit_before = store.one("SELECT count(*) FROM audit_events")[0]
        for _ in range(6):
            assert client.post("/api/workspaces", json={"name": "Must not exist"}, headers={"Origin": "https://untrusted.invalid"}).status_code == 403
        assert store.one("SELECT count(*) FROM workspaces")[0] == before
        assert store.one("SELECT count(*) FROM audit_events")[0] == audit_before + 2


def test_full_audit_capacity_rolls_back_consequential_business_mutation(tmp_path, monkeypatch):
    local = LocalStore(tmp_path / "limited.sqlite")
    monkeypatch.setattr("backend.audit_trail.MAX_AUDIT_EVENTS", 1)
    with local.transaction() as connection:
        connection.execute("INSERT INTO workspaces VALUES(?,?,?)", ("1" * 32, "Synthetic", "{}"))
    with pytest.raises(sqlite3.OperationalError), local.transaction() as connection:
        connection.execute("INSERT INTO workspaces VALUES(?,?,?)", ("2" * 32, "Must roll back", "{}"))
    assert local.one("SELECT count(*) FROM workspaces")[0] == 1


def test_financial_approvals_audit_and_snapshot_restore_reconcile_exact_workbooks(tmp_path):
    with TestClient(app) as owner:
        path, source, roster, _, parent, assignments = scenario(owner)
        workspace = path.split("/")[3]
        guide_path = f"/api/workspaces/{workspace}/guided-decisions"
        source_result = checked(owner.get("/api/runs/" + source))
        guide = checked(owner.post(guide_path, json={"kind": "wage", "source_id": source_result["run"]["planning_input"]["id"],
                                                    "statement": "Private budget wording canary"}))
        checked(owner.patch(guide_path + "/" + guide["id"], json={"revision": guide["revision"],
                             "changes": {"budget_cents": 6599}, "separate_scope": False}))
        change = checked(owner.post(path + "/availability-changes", json=absences(parent)))
        applied = checked(confirm(owner, path + "/availability-changes", change))
        release = checked(owner.post(path + "/commitment-releases", json={"availability_change_id": change["id"],
            "reason": "Synthetic release", "assignments": [{"assignment_id": assignments["synthetic-01"]["id"], "cancellation_pay_cents": 1200}]}))
        checked(confirm(owner, path + "/commitment-releases", release))
        available = {"id": applied["approval"]["availability_id"]}
        repaired = checked(submit(owner, path, source, roster, available, parent_schedule_id=parent["schedule"]["id"],
            availability_change_id=change["id"], release_id=release["id"], repair_objective="minimum_disruption", budget_cents=6600))
        final = checked(approval(owner, path, repaired["schedule"]["id"], [assignments["synthetic-02"]["id"]]))
        exact_book = workbook(owner, final["schedule"])
        final_id = final["schedule"]["id"]
        with store.transaction(write=False) as connection:
            rows = events(connection, workspace)
            expected = {"configuration_saved", "data_imported", "planning_run_saved", "workforce_imported",
                        "named_schedule_proposed", "named_schedule_approved", "availability_reviewed", "availability_approved",
                        "commitment_release_reviewed", "commitment_release_approved", "artifact_exported", "budget_review_changed"}
            assert expected <= {row["category"] for row in rows}
            pay = [row for row in rows if row["category"] == "commitment_release_approved"]
            assert len(pay) == 1 and json.loads(pay[0]["details"])["cancellation_total_cents"] == 1200
            assert rows[-1]["category"] == "artifact_exported"
            assert "Maria Demo" not in json.dumps(rows) and "Synthetic release" not in json.dumps(rows)
            assert "Private budget wording canary" not in json.dumps(rows)
            assert verify_chain(connection)["events"] > 0
        snapshot = tmp_path / "backups" / "verified.sqlite"
        backup = copy_snapshot(store.path, snapshot)
        assert backup["verification"]["audit"]["events"] > 0
        assert backup["verification"]["workforce_lineage"]["approvals"] >= 2
        assert any(row["reference"] == final_id and row["sha256"] == sha256(exact_book).hexdigest()
                   for row in backup["verification"]["workbooks"] if row["table"] == "workforce_approvals")
        restored = tmp_path / "restore" / "new.sqlite"
        recovery = copy_snapshot(snapshot, restored)
        assert recovery["verification"] == backup["verification"]
        assert verify_file(restored)["verification"] == backup["verification"]
        with pytest.raises(ValueError, match="never overwritten"):
            copy_snapshot(snapshot, restored)
        script = """import hashlib,json,sys
from fastapi.testclient import TestClient
from backend.main import app
with TestClient(app) as client:
    client.cookies.set('wpa_session',sys.argv[1])
    roster=client.get(sys.argv[2]).raise_for_status().json()
    book=client.get(roster['schedule']['download_url']).raise_for_status().content
    assert roster['schedule']['status']=='approved'
    assert roster['result']['total_modeled_wage_cost']==66
    assert hashlib.sha256(book).hexdigest()==sys.argv[3]
print(json.dumps({'approved_roster_restored':True,'exact_workbook_restored':True}))
"""
        output = subprocess.check_output([sys.executable, "-c", script, owner.cookies["wpa_session"], path + "/schedules/" + final_id,
                                          sha256(exact_book).hexdigest()], text=True,
            env=synthetic_process_environment(WORKFORCE_AI_DB=str(restored)))
        assert json.loads(output) == {"approved_roster_restored": True, "exact_workbook_restored": True}
        corrupt = tmp_path / "corrupted.sqlite"
        copy_snapshot(snapshot, corrupt)
        with sqlite3.connect(corrupt) as connection:
            immutable = connection.execute("SELECT sql FROM sqlite_schema WHERE type='trigger' AND name='immutable_workforce_approvals'").fetchone()[0]
            connection.execute("DROP TRIGGER immutable_workforce_approvals")
            connection.execute("UPDATE workforce_approvals SET workbook=? WHERE schedule_id=?", (b"Synthetic corrupted artifact", final_id))
            connection.execute(immutable)
        with pytest.raises(ValueError, match="disagrees with its retained audit receipt"):
            verify_file(corrupt)
        lineage_corrupt = tmp_path / "invalid-lineage.sqlite"
        copy_snapshot(snapshot, lineage_corrupt)
        with sqlite3.connect(lineage_corrupt) as connection:
            connection.execute("UPDATE workforce_heads SET root_schedule_id=? WHERE current_schedule_id=?", (final_id, final_id))
        with pytest.raises(ValueError, match="lineage does not reconcile"):
            verify_file(lineage_corrupt)
        if os.name == "posix":
            assert snapshot.stat().st_mode & 0o777 == 0o600 and snapshot.parent.stat().st_mode & 0o777 == 0o700


def test_failed_or_nonapplication_backup_cleans_new_destination(tmp_path):
    invalid = tmp_path / "invalid.sqlite"
    with sqlite3.connect(invalid) as connection:
        connection.execute("CREATE TABLE unrelated(value TEXT)")
    output = tmp_path / "new.sqlite"
    with pytest.raises(ValueError, match="application schema"):
        copy_snapshot(invalid, output)
    assert not output.exists()
    assert invalid.exists()


def test_cancellation_restart_audit_distinguishes_confirmed_cancel_from_interrupted_failure(tmp_path):
    local = LocalStore(tmp_path / "restart.sqlite")
    workspace, cancelled, failed = "1" * 32, "2" * 32, "3" * 32
    with local.transaction() as connection:
        connection.execute("INSERT INTO workspaces VALUES(?,?,?)", (workspace, "Synthetic", "{}"))
    local.put_item(workspace, "job", cancelled, {"id": cancelled, "workspace_id": workspace, "status": "queued"})
    local.update_job(cancelled, status="cancel_requested")
    local.put_item(workspace, "job", failed, {"id": failed, "workspace_id": workspace, "status": "running"})
    local.interrupt_jobs()
    assert local.job(cancelled)["status"] == "cancelled" and local.job(failed)["status"] == "failed"
    with local.transaction(write=False) as connection:
        assert {"job_cancel_requested", "job_cancelled", "job_failed"} <= {row["category"] for row in events(connection)}
