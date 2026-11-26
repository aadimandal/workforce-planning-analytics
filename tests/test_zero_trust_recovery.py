"""Bounded, harmless untrusted-backup and fail-closed audit regressions."""
from contextlib import closing
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
import sqlite3
import subprocess
import sys

from fastapi.testclient import TestClient
from openpyxl import Workbook
import pytest

from backend.audit_trail import verify_artifact_receipts
from backend.main import app, store
from backend.persistence import LocalStore
from backend.verification_receipts import bind_receipt, role_context
from examples.workforce_backup import copy_snapshot, file_digest, read_connection, restore_snapshot, validate_schema, verified_result_bindings, verify_file, verify_workbook_content
from test_release_audit_backup import synthetic_process_environment
from test_workforce_changes import absences, confirm, scenario
from test_workforce_management import approval, checked, submit


@pytest.fixture
def source(tmp_path):
    local = LocalStore(tmp_path / "source" / "synthetic.sqlite")
    with local.transaction() as db:
        db.execute("INSERT INTO workspaces VALUES(?,?,?)", ("1" * 32, "Synthetic backup", "{}"))
    return local


def alter(path, statement, parameters=()):
    with closing(sqlite3.connect(path)) as db, db:
        db.execute(statement, parameters)


def change_json(path, table, field, identifier, key, update):
    with closing(sqlite3.connect(path)) as db, db:
        trigger = db.execute("SELECT name,sql FROM sqlite_schema WHERE type='trigger' AND name=?", ("immutable_" + table,)).fetchone()
        if trigger:
            db.execute('DROP TRIGGER "' + trigger[0] + '"')
        value = json.loads(db.execute(f'SELECT "{field}" FROM "{table}" WHERE "{identifier}"=?', (key,)).fetchone()[0])
        update(value)
        db.execute(f'UPDATE "{table}" SET "{field}"=? WHERE "{identifier}"=?', (json.dumps(value, sort_keys=True, separators=(",", ":")), key))
        if trigger:
            db.execute(trigger[1])


@pytest.mark.parametrize("version", [0, 2, 1000])
def test_incompatible_version_is_rejected_without_source_or_destination_mutation(source, tmp_path, version):
    candidate = tmp_path / "candidate.sqlite"
    copy_snapshot(source.path, candidate)
    alter(candidate, f"PRAGMA user_version={version}")
    before = file_digest(candidate)
    destination = tmp_path / "restored.sqlite"
    with pytest.raises(ValueError, match="schema version"):
        copy_snapshot(candidate, destination)
    assert file_digest(candidate) == before
    assert not destination.exists()


@pytest.mark.parametrize("ddl", [
    "CREATE VIEW synthetic_extra_view AS SELECT 1 AS value",
    "CREATE TABLE synthetic_extra_table(value TEXT)",
    "ALTER TABLE workspaces ADD COLUMN unsupported TEXT",
    "DROP TRIGGER immutable_run",
    "DROP TABLE mapping_profiles",
])
def test_unknown_or_missing_schema_program_is_rejected_before_business_queries(source, tmp_path, ddl):
    candidate = tmp_path / "candidate.sqlite"
    copy_snapshot(source.path, candidate)
    alter(candidate, ddl)
    before = file_digest(candidate)
    destination = tmp_path / "restored.sqlite"
    with pytest.raises(ValueError, match="schema"):
        copy_snapshot(candidate, destination)
    assert file_digest(candidate) == before
    assert not destination.exists()


def test_virtual_table_is_not_an_allowed_backup_object(source, tmp_path):
    candidate = tmp_path / "virtual.sqlite"
    copy_snapshot(source.path, candidate)
    alter(candidate, "CREATE VIRTUAL TABLE synthetic_search USING fts5(value)")
    with pytest.raises(ValueError, match="schema"):
        verify_file(candidate)


def test_changed_known_trigger_cannot_pass_a_name_only_allowlist(source, tmp_path):
    candidate = tmp_path / "changed-trigger.sqlite"
    copy_snapshot(source.path, candidate)
    alter(candidate, "DROP TRIGGER immutable_run")
    alter(candidate, "CREATE TRIGGER immutable_run BEFORE UPDATE ON planning_runs BEGIN SELECT 1; END")
    with pytest.raises(ValueError, match="schema definition"):
        verify_file(candidate)


@pytest.mark.parametrize("value", ['{"step":{"a":1,"a":2}}', '{"amount":NaN}',
                                 '{"nested":{"amount":1e999}}', '{"nested":{"amount":-1e999}}', '[]'])
def test_ambiguous_nonfinite_or_wrong_shape_json_cannot_enter_restored_runtime(source, tmp_path, value):
    candidate = tmp_path / "json.sqlite"
    copy_snapshot(source.path, candidate)
    alter(candidate, "UPDATE workspaces SET state=?", (value,))
    with pytest.raises(ValueError, match="JSON record"):
        verify_file(candidate)


def test_confirmed_business_intake_survives_verified_backup_and_owner_hash_restore(tmp_path):
    with TestClient(app) as client:
        workspace = checked(client.post("/api/workspaces", json={"name": "Synthetic intake recovery"}))["id"]
        path = f"/api/workspaces/{workspace}/business"
        proposal = checked(client.post(path + "/proposals", json={"message": "Managers earn $20 per hour."}))
        confirmed = checked(client.post(path + f"/proposals/{proposal['id']}/confirm"))
        assert confirmed["revision"] == 1 and confirmed["requirements"][0]["status"] == "confirmed"
        snapshot, destination = tmp_path / "intake.sqlite", tmp_path / "restored.sqlite"
        receipt = copy_snapshot(store.path, snapshot)
        restored = restore_snapshot(snapshot, destination, expected_sha256=receipt["sha256"])
        assert restored["verification"]["tables"] == receipt["verification"]["tables"]
        with closing(read_connection(destination)) as db:
            row = db.execute("SELECT version,content FROM configurations WHERE workspace_id=? AND domain='business-intake'",
                             (workspace,)).fetchone()
            assert row[0] == confirmed["revision"] and json.loads(row[1]) == confirmed["requirements"]


@pytest.mark.parametrize("domain,content", [
    ("basic", "[]"), ("operational", "[]"), ("business-intake", "{}"),
    ("business-intake", "[1]"), ("business-intake", '[{"field":"hourly_cost"}]'),
    ("business-intake", '[{"field":"hourly_cost","field":"role"}]'),
    ("business-intake", '[{"value":NaN}]'),
])
def test_intake_list_exception_cannot_relax_other_domains_or_json_validation(source, tmp_path, domain, content):
    with source.transaction() as db:
        db.execute("INSERT INTO configurations VALUES(?,?,?,?)", ("1" * 32, domain, 1, content))
    before = file_digest(source.path)
    destination = tmp_path / "rejected.sqlite"
    with pytest.raises(ValueError, match="JSON record"):
        copy_snapshot(source.path, destination)
    assert file_digest(source.path) == before and not destination.exists()


def historical_binding_fixture(local, identifier, *, declared=False, eligible=False, parent=None, reused=None, changed=False):
    """Minimal receipt-policy fixture; it makes no claim of a numerical solve."""
    manifest = {"id": identifier, "kind": "basic", "configuration": {}, "scope": {"location": "site_a"},
                "dataset_id": None, "dataset_fingerprint": "synthetic-unretained-input", "parent_run_id": parent,
                "forecasting": {"reused_from_run_id": reused} if reused else {}}
    if declared:
        manifest["input_locations"] = ["site_a", "site_b"]
    result = {"run_id": identifier, "run": manifest, "forecast": [{"location_id": "site_a"}]}
    receipt = bind_receipt("role_capacity", result, role_context(manifest, ["site_a", "site_b"]), {}, eligible=eligible)
    manifest["decision_verification"] = result["decision_verification"] = receipt
    if changed:
        result["synthetic_after_binding_change"] = True
    book, output = Workbook(), BytesIO()
    book.active.append(["Synthetic receipt-classification fixture"])
    book.save(output)
    with local.transaction() as db:
        db.execute("INSERT INTO planning_runs VALUES(?,?,?,?,?,?,?,?)", (identifier, "1" * 32, None, identifier,
                   json.dumps(manifest), json.dumps(result), output.getvalue(), "{}"))


@pytest.mark.parametrize("declared", [False, True])
def test_sourceless_exploration_restores_with_explicit_unverified_classification(source, tmp_path, declared):
    historical_binding_fixture(source, "a" * 32, declared=declared)
    receipt = copy_snapshot(source.path, tmp_path / "exploratory.sqlite")
    verified = receipt["verification"]["verification_bindings"]
    assert verified["version_3_bound_results_checked"] == 0 and verified["warnings"]
    assert verified["historical_input_context_unavailable"] == int(not declared)
    assert verified["exploratory_declared_contexts_without_source"] == int(declared)
    restored = restore_snapshot(tmp_path / "exploratory.sqlite", tmp_path / "restored.sqlite", expected_sha256=receipt["sha256"])
    assert restored["verification"]["verification_bindings"] == verified


@pytest.mark.parametrize("fault", ["eligible", "changed_result"])
def test_missing_input_cannot_hide_approval_eligibility_or_invalid_self_binding(source, fault):
    historical_binding_fixture(source, "synthetic-exploration", eligible=fault == "eligible", changed=fault == "changed_result")
    with closing(read_connection(source.path)) as db, pytest.raises(ValueError):
        verified_result_bindings(db, validate_schema(db))


@pytest.mark.parametrize("dependency", ["adaptive_approval", "adaptive_head", "transitive_run", "reused_forecast",
                                        "named_descendant", "named_head"])
def test_unavailable_input_refuses_every_consequential_dependency_path(source, dependency):
    from backend.adaptive_planning import SCHEMA as ADAPTIVE_SCHEMA
    from backend.workforce_management import SCHEMA as WORKFORCE_SCHEMA
    historical_binding_fixture(source, "unknown-source")
    for identifier, parent, reused in (("child", "unknown-source" if dependency == "transitive_run" else None,
                                      "unknown-source" if dependency == "reused_forecast" else None),
                                     ("grandchild", "child" if dependency == "transitive_run" else None, None)):
        historical_binding_fixture(source, identifier, declared=True, parent=parent, reused=reused)
    schema = WORKFORCE_SCHEMA if dependency.startswith("named") else ADAPTIVE_SCHEMA
    with source.transaction() as db:
        for statement in schema:
            db.execute(statement)
    with source.transaction() as db:
        if dependency == "adaptive_head":
            db.execute("INSERT INTO adaptive_heads VALUES(?,?,?)", ("unknown-source", "child", "1" * 32))
        elif not dependency.startswith("named"):
            target = {"transitive_run": "grandchild", "reused_forecast": "child"}.get(dependency, "unknown-source")
            db.execute("INSERT INTO adaptive_approvals VALUES(?,?,?)", (target, "1" * 32, "{}"))
        else:
            for identifier, source_id, parent in (("root-schedule", "unknown-source", None), ("child-schedule", "child", "root-schedule")):
                body = {"source_run_id": source_id, "parent_schedule_id": parent, "root_schedule_id": "root-schedule"}
                db.execute("INSERT INTO workforce_schedules VALUES(?,?,?,?,?,?,?)", (identifier, "1" * 32, identifier,
                           json.dumps(body), "{}", "{}", b"synthetic policy fixture"))
            if dependency == "named_head":
                db.execute("INSERT INTO workforce_heads VALUES(?,?)", ("root-schedule", "child-schedule"))
            else:
                db.execute("INSERT INTO workforce_approvals VALUES(?,?,?)", ("child-schedule", "{}", b"synthetic policy fixture"))
    with closing(read_connection(source.path)) as db, pytest.raises(ValueError, match="binding or input reference"):
        verified_result_bindings(db, validate_schema(db))


@pytest.mark.parametrize("mode", ["adaptive_scoped", "basic_scoped", "basic_closed"])
def test_real_scoped_or_closed_result_recovers_full_input_location_domain(tmp_path, mode):
    from backend.main import planner
    from test_adaptive_api import approved_data, result as completed
    from test_planning_engine_workflow import config, sample_demand
    import pandas as pd
    with TestClient(app) as client:
        workspace = checked(client.post("/api/workspaces", json={"name": "Synthetic scoped recovery"}))["id"]
        if mode == "adaptive_scoped":
            approved = approved_data(client, workspace)
            result = completed(client, client.post(f"/api/workspaces/{workspace}/adaptive/proposals", json={
                "planning_input_id": approved, "horizon_days": 1, "location": "north", "budget_cents": 1_000_000,
                "coverage_policy": "allow_shortages"}))
            expected = ["north", "south"]
        else:
            first = sample_demand()
            demand = pd.concat([first, first.assign(location_id="site_b")], ignore_index=True)
            configuration = config()
            if mode == "basic_closed":
                configuration["closed_dates"] = [(demand.bucket_start.max().normalize() + pd.Timedelta(days=1)).date().isoformat()]
            uploaded = checked(client.post("/api/datasets", params={"workspace_id": workspace},
                files={"file": ("synthetic.csv", demand.to_csv(index=False), "text/csv")}))
            active = checked(client.post(f"/api/workspaces/{workspace}/activate", json={"dataset_id": uploaded["id"], "config": configuration}))
            settings = {"models": ["seasonal_median"], "training_days": 14, "folds": 1,
                        "evaluation_horizon_days": 3, "forecast_days": 1, "confidence_label": "Typical"}
            result = planner.execute(workspace, demand, configuration, settings, dataset_id=uploaded["id"],
                revision=active["revision"], location="site_a" if mode == "basic_scoped" else None).result()
            expected = ["site_a", "site_b"]
        assert result["run"]["input_locations"] == expected
        assert not result["forecast"] if mode == "basic_closed" else len({row["location_id"] for row in result["forecast"]}) == 1
        receipt = copy_snapshot(store.path, tmp_path / "scoped.sqlite")
        assert receipt["verification"]["verification_bindings"]["version_3_bound_results_checked"] >= 1
        if mode == "basic_scoped":
            # Rebind a false declaration self-consistently in a disposable copy.
            # The independently stored source domain must still reject it.
            with closing(sqlite3.connect(tmp_path / "scoped.sqlite")) as db, db:
                trigger = db.execute("SELECT sql FROM sqlite_schema WHERE name='immutable_run'").fetchone()[0]
                db.execute("DROP TRIGGER immutable_run")
                manifest = result["run"]
                manifest["input_locations"] = ["site_a"]
                forged = bind_receipt("role_capacity", result, role_context(manifest, ["site_a"]), {}, eligible=False)
                manifest["decision_verification"] = result["decision_verification"] = forged
                db.execute("UPDATE planning_runs SET manifest=?,result=? WHERE id=?", (json.dumps(manifest), json.dumps(result), result["run_id"]))
                db.execute(trigger)
            with closing(read_connection(tmp_path / "scoped.sqlite")) as db, pytest.raises(ValueError):
                verified_result_bindings(db, validate_schema(db))


def test_pilot_marker_survives_recovery_and_other_application_ids_are_refused(source, tmp_path):
    original = tmp_path / "pilot.sqlite"
    copy_snapshot(source.path, original)
    alter(original, "PRAGMA application_id=1464877392")
    restored = tmp_path / "pilot-restored.sqlite"
    receipt = copy_snapshot(original, restored)
    assert receipt["verification"]["application_id"] == 0x57504150
    assert verify_file(restored)["verification"]["application_id"] == 0x57504150
    alter(original, "PRAGMA application_id=12345")
    with pytest.raises(ValueError, match="application identifier"):
        verify_file(original)


def test_readonly_backup_connection_denies_sql_mutation_attach_and_unapproved_functions(source):
    before = file_digest(source.path)
    with closing(read_connection(source.path)) as db:
        assert db.execute("PRAGMA query_only").fetchone()[0] == 1
        assert db.execute("PRAGMA trusted_schema").fetchone()[0] == 0
        for statement in ("UPDATE workspaces SET name='changed'", "ATTACH DATABASE ':memory:' AS extra", "SELECT sqlite_version()"):
            with pytest.raises(sqlite3.DatabaseError):
                db.execute(statement)
    assert file_digest(source.path) == before


def test_interrupted_copy_cleans_owned_outputs_and_preserves_last_valid_source(source, tmp_path):
    before = file_digest(source.path)
    destination = tmp_path / "interrupted" / "new.sqlite"
    with pytest.raises(ValueError, match="time or size limit"):
        copy_snapshot(source.path, destination, seconds=-1)
    assert file_digest(source.path) == before
    assert all(not Path(str(destination) + suffix).exists() for suffix in ("", "-journal", "-wal", "-shm"))
    assert copy_snapshot(source.path, destination)["verification"]["tables"]["workspaces"]["rows"] == 1


def test_existing_destination_namespace_and_corrupted_backup_are_preserved(source, tmp_path):
    destination = tmp_path / "new.sqlite"
    journal = Path(str(destination) + "-journal")
    journal.write_bytes(b"Synthetic existing journal canary")
    with pytest.raises(ValueError, match="never overwritten"):
        copy_snapshot(source.path, destination)
    assert journal.read_bytes() == b"Synthetic existing journal canary" and not destination.exists()
    corrupted = tmp_path / "corrupted.sqlite"
    corrupted.write_bytes(b"Synthetic non-SQLite backup")
    before = file_digest(corrupted)
    with pytest.raises((ValueError, sqlite3.DatabaseError)):
        copy_snapshot(corrupted, tmp_path / "rejected.sqlite")
    assert file_digest(corrupted) == before and not (tmp_path / "rejected.sqlite").exists()


def test_restore_requires_separately_trusted_owner_digest_before_sqlite_parsing(source, tmp_path, monkeypatch):
    valid = tmp_path / "owner.sqlite"
    copy_snapshot(source.path, valid)
    expected = file_digest(valid)
    changed = tmp_path / "changed.sqlite"
    copy_snapshot(valid, changed)
    alter(changed, "UPDATE workspaces SET name='Different synthetic owner snapshot'")
    # The changed file is internally consistent, but does not match the owner
    # checksum. Its own newly supplied checksum would establish no provenance.
    verify_file(changed)
    with monkeypatch.context() as block:
        block.setattr("examples.workforce_backup.read_connection", lambda _path: (_ for _ in ()).throw(AssertionError("Must not parse a mismatched file")))
        with pytest.raises(ValueError, match="trusted owner checksum"):
            restore_snapshot(changed, tmp_path / "refused.sqlite", expected_sha256=expected)
    assert not (tmp_path / "refused.sqlite").exists()
    result = restore_snapshot(valid, tmp_path / "restored.sqlite", expected_sha256=expected)
    assert result["trusted_source_sha256"] == expected
    assert result["verification"]["tables"]["workspaces"]["rows"] == 1


def test_restore_cli_refuses_omitted_owner_checksum_and_sidecars(source, tmp_path):
    target = tmp_path / "never-created.sqlite"
    process = subprocess.run([sys.executable, "-m", "examples.workforce_backup", "restore", str(source.path), str(target)],
                             env=synthetic_process_environment(), capture_output=True, text=True)
    assert process.returncode == 2 and "--expected-sha256" in process.stderr
    assert not target.exists()
    valid = tmp_path / "offline.sqlite"
    copy_snapshot(source.path, valid)
    expected = file_digest(valid)
    Path(str(valid) + "-wal").write_bytes(b"Synthetic sidecar canary")
    with pytest.raises(ValueError, match="offline snapshot"):
        restore_snapshot(valid, target, expected_sha256=expected)
    assert not target.exists()


def test_restore_parses_only_authenticated_private_stage_after_benign_source_replacement(source, tmp_path, monkeypatch):
    import examples.workforce_backup as backup
    valid, destination = tmp_path / "original.sqlite", tmp_path / "restored.sqlite"
    receipt = copy_snapshot(source.path, valid)
    original_read, parsed = backup.read_connection, []

    def inspect_stage(path):
        staged = Path(path)
        assert staged != valid and file_digest(staged) == receipt["sha256"]
        if sys.platform != "win32":
            assert staged.stat().st_mode & 0o777 == 0o600
            assert staged.parent.stat().st_mode & 0o777 == 0o700
        parsed.append(staged)
        # A harmless replacement of the input name cannot change the bytes parsed.
        replacement = tmp_path / "benign-replacement"
        replacement.write_bytes(b"Synthetic replacement after authentication")
        replacement.replace(valid)
        return original_read(staged)

    monkeypatch.setattr(backup, "read_connection", inspect_stage)
    restored = restore_snapshot(valid, destination, expected_sha256=receipt["sha256"])
    assert len(parsed) == 1 and not parsed[0].parent.exists()
    assert restored["verification"] == receipt["verification"]
    assert valid.read_bytes() == b"Synthetic replacement after authentication"


@pytest.mark.parametrize("failure", ["wrong_digest", "deadline", "stream_growth", "parse_interruption"])
def test_restore_stage_authentication_bounds_and_failure_cleanup(source, tmp_path, monkeypatch, failure):
    import examples.workforce_backup as backup
    valid, destination = tmp_path / "original.sqlite", tmp_path / "refused.sqlite"
    receipt = copy_snapshot(source.path, valid)
    directories, parsed = [], []
    original_temporary = backup.TemporaryDirectory

    def capture_directory(*args, **kwargs):
        temporary = original_temporary(*args, **kwargs)
        directories.append(Path(temporary.name))
        return temporary

    def forbidden_parse(path):
        parsed.append(Path(path))
        if failure == "parse_interruption":
            raise OSError("Synthetic parser interruption after authenticated staging")
        raise AssertionError("Unauthenticated bytes must never reach SQLite")

    monkeypatch.setattr(backup, "TemporaryDirectory", capture_directory)
    monkeypatch.setattr(backup, "read_connection", forbidden_parse)
    expected = receipt["sha256"]
    if failure == "wrong_digest":
        expected = "0" * 64
    elif failure == "deadline":
        ticks = iter((0, 1))
        monkeypatch.setattr(backup, "monotonic", lambda: next(ticks))
        monkeypatch.setattr(backup, "RESTORE_STAGE_SECONDS", .5)
    elif failure == "stream_growth":
        original_fstat, identity = backup.os.fstat, valid.stat()
        monkeypatch.setattr(backup, "MAX_SNAPSHOT_BYTES", identity.st_size + 8)

        def grow_after_open(descriptor):
            metadata = original_fstat(descriptor)
            if (metadata.st_dev, metadata.st_ino) == (identity.st_dev, identity.st_ino):
                with valid.open("ab") as output:
                    output.write(b"Synthetic bounded source growth")
            return metadata

        monkeypatch.setattr(backup.os, "fstat", grow_after_open)
    error = OSError if failure == "parse_interruption" else ValueError
    with pytest.raises(error):
        restore_snapshot(valid, destination, expected_sha256=expected)
    assert directories and all(not path.exists() for path in directories)
    assert len(parsed) == int(failure == "parse_interruption") and not destination.exists()


@pytest.mark.parametrize("existing", ["destination", "destination_sidecar"])
def test_authenticated_restore_preserves_existing_destination_and_sidecar(source, tmp_path, existing):
    valid, destination = tmp_path / "original.sqlite", tmp_path / "existing.sqlite"
    receipt = copy_snapshot(source.path, valid)
    protected = destination if existing == "destination" else Path(str(destination) + "-wal")
    protected.write_bytes(b"Synthetic pre-existing owner file")
    before = file_digest(valid)
    with pytest.raises(ValueError, match="never overwritten"):
        restore_snapshot(valid, destination, expected_sha256=receipt["sha256"])
    assert protected.read_bytes() == b"Synthetic pre-existing owner file" and file_digest(valid) == before
    if existing == "destination_sidecar":
        assert not destination.exists()


def test_artifact_xml_check_rejects_formula_without_evaluating_it():
    book = Workbook()
    book.active.append(["Synthetic literal", 2])
    output = BytesIO()
    book.save(output)
    verify_workbook_content(output.getvalue())
    book.active.append(["=1+1"])
    output = BytesIO()
    book.save(output)
    with pytest.raises(ValueError, match="active or unsupported"):
        verify_workbook_content(output.getvalue())


def financial_repair(client):
    path, source, roster, _, parent, assignments = scenario(client)
    change = checked(client.post(path + "/availability-changes", json=absences(parent)))
    applied = checked(confirm(client, path + "/availability-changes", change))
    release = checked(client.post(path + "/commitment-releases", json={"availability_change_id": change["id"],
        "reason": "Synthetic backup drill", "assignments": [{"assignment_id": assignments["synthetic-01"]["id"], "cancellation_pay_cents": 1200}]}))
    checked(confirm(client, path + "/commitment-releases", release))
    repaired = checked(submit(client, path, source, roster, {"id": applied["approval"]["availability_id"]},
        parent_schedule_id=parent["schedule"]["id"], availability_change_id=change["id"], release_id=release["id"],
        repair_objective="minimum_disruption", budget_cents=6600))
    return path, repaired, release, assignments


@pytest.mark.parametrize("fault", ["proposal_row", "whole_feature_group"])
def test_retained_receipt_detects_missing_proposal_artifact_in_live_workspace(tmp_path, fault):
    with TestClient(app) as client:
        path, repaired, _, _ = financial_repair(client)
        snapshot = tmp_path / "snapshot.sqlite"
        copy_snapshot(store.path, snapshot)
        if fault == "proposal_row":
            alter(snapshot, "DELETE FROM workforce_schedules WHERE id=?", (repaired["schedule"]["id"],))
        else:
            for table in ("workforce_approvals", "workforce_heads", "workforce_schedules", "workforce_snapshots",
                          "workforce_change_approvals", "workforce_change_reviews"):
                alter(snapshot, 'DROP TABLE "' + table + '"')
        with closing(read_connection(snapshot)) as db, pytest.raises(ValueError, match="missing analytical artifact"):
            verify_artifact_receipts(db)
        with pytest.raises(ValueError, match="missing analytical artifact"):
            verify_file(snapshot)


@pytest.mark.parametrize("fault", ["missing_release", "changed_obligation", "changed_configuration", "changed_approval_hash", "changed_source_bytes", "changed_normalized_data"])
def test_recovery_rejects_financial_or_configuration_disagreement_and_keeps_valid_copy(tmp_path, fault):
    with TestClient(app) as client:
        path, repaired, release, assignments = financial_repair(client)
        final = checked(approval(client, path, repaired["schedule"]["id"], [assignments["synthetic-02"]["id"]]))
        valid = tmp_path / "valid.sqlite"
        expected = copy_snapshot(store.path, valid)
        before = file_digest(valid)
        corrupted = tmp_path / "mutation.sqlite"
        copy_snapshot(valid, corrupted)
        identifier = final["schedule"]["id"]
        if fault == "missing_release":
            alter(corrupted, "DELETE FROM workforce_change_approvals WHERE review_id=?", (release["id"],))
        elif fault == "changed_obligation":
            change_json(corrupted, "workforce_schedules", "provenance", "id", identifier,
                        lambda value: value["cancellation_obligations"][0].update(cancellation_pay_cents=1201))
        elif fault == "changed_configuration":
            workspace = path.split("/")[3]
            alter(corrupted, "UPDATE configurations SET content='{}' WHERE workspace_id=? AND domain='basic'", (workspace,))
        elif fault == "changed_approval_hash":
            change_json(corrupted, "workforce_approvals", "approval", "schedule_id", identifier,
                        lambda value: value.update(result_fingerprint="0" * 64))
        elif fault == "changed_source_bytes":
            alter(corrupted, "UPDATE uploads SET original=? WHERE workspace_id=?", (b"Synthetic corrupted source bytes", path.split("/")[3]))
        else:
            with closing(sqlite3.connect(corrupted)) as db, db:
                key, encoded = db.execute("SELECT id,frame FROM datasets WHERE workspace_id=?", (path.split("/")[3],)).fetchone()
                frame = json.loads(encoded)
                column = frame["columns"].index("demand_units")
                frame["rows"][0][column] += 1
                db.execute("UPDATE datasets SET frame=? WHERE id=?", (json.dumps(frame), key))
        with pytest.raises(ValueError, match="reconcile|receipt|binding|reference|disagree"):
            copy_snapshot(corrupted, tmp_path / "refused.sqlite")
        assert not (tmp_path / "refused.sqlite").exists()
        assert file_digest(valid) == before
        assert verify_file(valid)["verification"] == expected["verification"]


def test_failed_audit_prevents_approval_and_export_without_changing_last_approved_state(monkeypatch):
    with TestClient(app, raise_server_exceptions=False) as client:
        path, repaired, _, assignments = financial_repair(client)
        proposal_id = repaired["schedule"]["id"]
        with store.transaction(write=False) as db:
            before = [(row[0], sha256(row[1].encode()).hexdigest(), sha256(row[2]).hexdigest()) for row in
                      db.execute("SELECT schedule_id,approval,workbook FROM workforce_approvals ORDER BY schedule_id")]
            heads = [tuple(row) for row in db.execute("SELECT * FROM workforce_heads ORDER BY root_schedule_id")]
            cap = db.execute("SELECT count(*) FROM audit_events").fetchone()[0]
        monkeypatch.setattr("backend.audit_trail.MAX_AUDIT_EVENTS", cap)
        response = approval(client, path, proposal_id, [assignments["synthetic-02"]["id"]])
        assert response.status_code == 500
        response = client.get(repaired["schedule"]["download_url"])
        assert response.status_code == 500
        assert not response.content.startswith(b"PK")
        with store.transaction(write=False) as db:
            after = [(row[0], sha256(row[1].encode()).hexdigest(), sha256(row[2]).hexdigest()) for row in
                     db.execute("SELECT schedule_id,approval,workbook FROM workforce_approvals ORDER BY schedule_id")]
            assert after == before
            assert [tuple(row) for row in db.execute("SELECT * FROM workforce_heads ORDER BY root_schedule_id")] == heads
