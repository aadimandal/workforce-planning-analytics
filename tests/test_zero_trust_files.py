"""Fresh bounded parser-protocol and concurrent intake failure checks."""
from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
from io import BytesIO
import json
from threading import Barrier
from zipfile import ZipFile, ZIP_DEFLATED

from fastapi.testclient import TestClient
from openpyxl import Workbook
import pytest

import backend.main as main
import isolated_tabular as protocol
import tabular_input
from examples.edelman_research_demo import approve_input, studio_demand


def response(value, *, excel=False):
    return {"columns": ["value"], "rows": [[value]], "sheets": ["Sheet"] if excel else [],
            "selected": "Sheet" if excel else None}


@pytest.mark.parametrize("excel", [False, True])
def test_parent_enforces_original_format_cell_limit_even_for_compromised_worker(excel, monkeypatch):
    monkeypatch.setattr(tabular_input, "MAX_CSV_FIELD_CHARS", 8)
    monkeypatch.setattr(tabular_input, "MAX_XLSX_TEXT_CHARS", 4)
    maximum = 4 if excel else 8
    kind = ".xlsx" if excel else ".csv"
    assert protocol.validated_response(response("x" * maximum, excel=excel), source_format=kind)[1] == [["x" * maximum]]
    with pytest.raises(ValueError, match="oversized text"):
        protocol.validated_response(response("x" * (maximum + 1), excel=excel), source_format=kind)


@pytest.mark.parametrize("cell", [2**1025, {"type": "timedelta", "value": True},
    {"type": "timedelta", "value": float("inf")}, {"type": "timedelta", "value": "1"},
    {"type": [], "value": "synthetic"}, {"type": "date", "value": True},
    {"type": "date", "value": "20260205"}, {"type": "datetime", "value": "x" * 65}])
def test_parent_typed_scalar_guards_fail_as_validation_errors(cell):
    with pytest.raises(ValueError):
        protocol.validated_response(response(cell))


@pytest.mark.parametrize("kind,excel", [(".xlsx", False), (".csv", True)])
def test_worker_cannot_change_input_format_to_bypass_worksheet_or_text_policy(kind, excel):
    with pytest.raises(ValueError, match="worksheet metadata"):
        protocol.validated_response(response("synthetic", excel=excel), source_format=kind)


def test_duplicate_worker_json_keys_are_rejected_in_actual_child_protocol(tmp_path, monkeypatch):
    worker = tmp_path / "ambiguous.py"
    worker.write_text("from pathlib import Path\nPath('output.json').write_text('{\"ok\":true,\"ok\":true,\"columns\":[\"value\"],\"rows\":[[\"synthetic\"]],\"sheets\":[],\"selected\":null}')\n")
    monkeypatch.setattr(protocol, "WORKER", worker)
    with pytest.raises(ValueError, match="invalid result"):
        tabular_input.read_upload_isolated("synthetic.csv", b"value\n1")


def workbook():
    book = Workbook()
    book.active.append(["location_id", "bucket_start", "demand_units"])
    book.active.append(["studio", "2026-01-01 08:00", 8])
    stream = BytesIO()
    book.save(stream)
    return stream.getvalue()


def linked_workbook():
    stream = BytesIO()
    with ZipFile(BytesIO(workbook())) as original, ZipFile(stream, "w", ZIP_DEFLATED) as changed:
        for entry in original.infolist():
            changed.writestr(entry.filename, original.read(entry.filename))
        changed.writestr("xl/worksheets/_rels/sheet1.xml.rels",
            '<Relationships><Relationship Target="https://example.invalid/synthetic" TargetMode="External"/></Relationships>')
    return stream.getvalue()


def protected_state():
    digest = sha256()
    with main.store.transaction(write=False) as db:
        for (table,) in db.execute("SELECT name FROM sqlite_schema WHERE type='table' ORDER BY name"):
            if table.startswith(("sqlite_", "audit_")):
                continue
            digest.update(table.encode())
            for row in db.execute('SELECT * FROM "' + table + '" ORDER BY rowid'):
                for value in row:
                    data = value if isinstance(value, bytes) else json.dumps(value, sort_keys=True, ensure_ascii=False).encode()
                    digest.update(len(data).to_bytes(8, "big"))
                    digest.update(data)
    return digest.hexdigest()


@pytest.mark.parametrize("name,data,mime", [
    ("duplicate.csv", b"location_id,bucket_start,demand_units,demand_units\nstudio,2026-01-01 08:00,8,8\n", "text/csv"),
    ("encoding.CSV", b"location_id,bucket_start,demand_units\n\xff,2026-01-01 08:00,8\n", "text/csv"),
    ("case.csv", b"Location_ID,bucket_start,demand_units\nstudio,2026-01-01 08:00,8\n", "text/csv"),
    ("encrypted.xlsx", b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1Synthetic encrypted-container marker", "application/octet-stream"),
    ("linked.xlsx", linked_workbook(), "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"),
    ("mismatch.xlsx", workbook(), "text/csv"),
])
def test_fresh_file_combinations_preserve_active_business_state(name, data, mime):
    with TestClient(main.app) as client:
        workspace, _, _ = approve_input(client)
        before = protected_state()
        rejected = client.post('/api/datasets', params={'workspace_id': workspace}, files={'file': (name, data, mime)})
        assert rejected.status_code == 422
        assert protected_state() == before


def test_reduced_sparse_grid_limit_rejects_tiny_fixture_without_large_allocation(monkeypatch):
    monkeypatch.setattr(tabular_input, "MAX_CELLS", 4)
    with pytest.raises(ValueError, match="dimensions"):
        tabular_input.read_upload("synthetic.xlsx", workbook())


def test_two_simultaneous_duplicate_imports_have_one_candidate_winner_and_unchanged_active_config(monkeypatch):
    with TestClient(main.app) as client:
        workspace, _, _ = approve_input(client)
        before = main.store.workspace(workspace)
        config = main.store.config(workspace)
        count = main.store.one("SELECT count(*) FROM datasets WHERE workspace_id=?", (workspace,))[0]
        barrier = Barrier(2)
        original = main.read_upload

        def synchronized(*args, **kwargs):
            parsed = original(*args, **kwargs)
            barrier.wait(timeout=10)
            return parsed

        monkeypatch.setattr(main, "read_upload", synchronized)
        def upload(_index):
            return client.post('/api/datasets', params={'workspace_id': workspace},
                files={'file': ('same.csv', studio_demand(), 'text/csv')})
        with ThreadPoolExecutor(max_workers=2) as pool:
            results = list(pool.map(upload, range(2)))
        assert sorted(item.status_code for item in results) == [200, 409]
        current = main.store.workspace(workspace)
        assert current['active'] == before['active']
        assert current['candidate_revision'] == before['candidate_revision'] + 1
        assert current['revision'] == before['revision'] + 1
        assert main.store.config(workspace) == config
        assert main.store.one("SELECT count(*) FROM datasets WHERE workspace_id=?", (workspace,))[0] == count + 1


def test_failure_after_normalized_child_return_cannot_begin_authoritative_import(monkeypatch):
    with TestClient(main.app) as client:
        workspace, _, _ = approve_input(client)
        before = protected_state()
        original = main.read_upload

        def interrupted(*args, **kwargs):
            original(*args, **kwargs)
            raise ValueError("Synthetic interruption after normalization")

        monkeypatch.setattr(main, "read_upload", interrupted)
        failed = client.post('/api/datasets', params={'workspace_id': workspace},
            files={'file': ('replacement.csv', studio_demand(), 'text/csv')})
        assert failed.status_code == 422 and protected_state() == before
