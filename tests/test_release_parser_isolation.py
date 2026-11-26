"""Real parser child-process limits and lossless normalized table boundaries."""
from datetime import date, datetime, time, timedelta
from io import BytesIO
import json
import os
from pathlib import Path
import subprocess
import sys
from time import perf_counter

from fastapi.testclient import TestClient
from openpyxl import Workbook
from pandas.testing import assert_frame_equal
import pytest

from backend.main import app, store
import isolated_tabular
from tabular_input import read_upload, read_upload_isolated


def as_workbook():
    book = Workbook()
    book.active.append(["label", "amount", "when", "clock", "duration", "flag"])
    book.active.append(["José O'Neil", 12.5, datetime(2026, 2, 5, 8, 30), time(8, 30), timedelta(hours=2), True])
    book.active.append(["=literal-text", -3, None, None, None, False])
    book.active["A3"].data_type = "s"
    output = BytesIO()
    book.save(output)
    return output.getvalue()


@pytest.mark.parametrize("name,content,dtype", [
    ("synthetic.csv", b"worker_id,note,qty\n001,original text,2\n002,,0\n", str),
    ("synthetic.csv", b"location_id,demand_units\nstudio,2\n", {"location_id": "string"}),
    ("synthetic.xlsx", as_workbook(), None),
    ("synthetic.xlsx", as_workbook(), str),
])
def test_isolated_reader_preserves_existing_table_and_type_semantics(name, content, dtype):
    direct, names, selected = read_upload(name, content, dtype=dtype)
    parsed, isolated_names, isolated_selected = read_upload_isolated(name, content, dtype=dtype)
    assert_frame_equal(parsed, direct)
    assert (names, selected) == (isolated_names, isolated_selected)


def test_process_environment_network_and_file_boundary_are_exercised(tmp_path, monkeypatch):
    outside = tmp_path / "synthetic-business-record.txt"
    outside.write_text("synthetic private record", encoding="utf-8")
    private = tmp_path / "worker"
    private.mkdir(mode=0o700)
    monkeypatch.setenv("WPA_PARSER_SECRET_CANARY", "synthetic-env-value")
    source = str(Path(isolated_tabular.__file__).resolve().parent)
    script = "\n".join([
        "import sys,os,json,socket,subprocess",
        f"sys.path.insert(0,{source!r})",
        "from pathlib import Path",
        "from tabular_worker import install_limits",
        "limits=install_limits(Path.cwd())",
        "def denied(call):",
        "    try: call()",
        "    except PermissionError: return True",
        "    return False",
        f"read_denied=denied(lambda:Path({str(outside)!r}).read_text())",
        "connect_denied=denied(lambda:socket.create_connection(('127.0.0.1',9)))",
        "dns_denied=denied(lambda:socket.getaddrinfo('example.invalid',80))",
        "child_denied=denied(lambda:subprocess.Popen([sys.executable,'-c','pass']))",
        "Path('inside.txt').write_text('synthetic normalized output')",
        "print(json.dumps({'env_absent':'WPA_PARSER_SECRET_CANARY' not in os.environ,",
        "'read_denied':read_denied,'connect_denied':connect_denied,'dns_denied':dns_denied,",
        "'child_denied':child_denied,'private_mode':Path('inside.txt').stat().st_mode & 0o777,'pid':os.getpid(),'limits':limits}))",
    ])
    result = subprocess.run([sys.executable, "-I", "-B", "-c", script], cwd=private,
                            env=isolated_tabular.worker_environment(private), capture_output=True, text=True, timeout=5)
    assert result.returncode == 0, result.stderr
    receipt = json.loads(result.stdout)
    assert receipt["pid"] != os.getpid()
    assert all(receipt[field] for field in ("env_absent", "read_denied", "connect_denied", "dns_denied", "child_denied"))
    if os.name == "posix":
        assert receipt["private_mode"] == 0o600
        assert receipt["limits"]["cpu_seconds"] == 12 and receipt["limits"]["file_bytes"] == 64 * 1024 * 1024
    if sys.platform.startswith("linux"):
        assert receipt["limits"]["address_space_bytes"] == 1536 * 1024 * 1024


def test_timeout_kills_actual_process_cleans_temporary_data_and_recovers(tmp_path, monkeypatch):
    slow = tmp_path / "slow.py"
    slow.write_text("import time; time.sleep(10)", encoding="utf-8")
    original_worker = isolated_tabular.WORKER
    original_popen = isolated_tabular.subprocess.Popen
    processes = []

    def capture(*args, **kwargs):
        process = original_popen(*args, **kwargs)
        processes.append((process, Path(kwargs["cwd"])))
        return process

    monkeypatch.setattr(isolated_tabular.subprocess, "Popen", capture)
    monkeypatch.setattr(isolated_tabular, "WORKER", slow)
    monkeypatch.setattr(isolated_tabular, "PARSER_SECONDS", .05)
    started = perf_counter()
    with pytest.raises(ValueError, match="timed out"):
        read_upload_isolated("synthetic.csv", b"x\n1")
    assert perf_counter() - started < 3
    assert processes[0][0].poll() is not None and not processes[0][1].exists()
    monkeypatch.setattr(isolated_tabular, "WORKER", original_worker)
    monkeypatch.setattr(isolated_tabular, "PARSER_SECONDS", 20)
    assert read_upload_isolated("synthetic.csv", b"x\n1")[0].iloc[0, 0] == "1"


@pytest.mark.parametrize("code,message", [
    ("raise SystemExit(7)", "stopped"),
    ("from pathlib import Path; Path('output.json').write_text('x'*50)", "64 MiB"),
    ("from pathlib import Path; Path('output.json').write_text('not json')", "invalid result"),
    ("from pathlib import Path; Path('output.json').symlink_to('request.json')", "unsafe output"),
])
def test_failed_or_untrusted_worker_output_cannot_become_a_table(tmp_path, monkeypatch, code, message):
    worker = tmp_path / "failed.py"
    worker.write_text(code, encoding="utf-8")
    monkeypatch.setattr(isolated_tabular, "WORKER", worker)
    monkeypatch.setattr(isolated_tabular, "MAX_OUTPUT_BYTES", 20 if message == "64 MiB" else 64 * 1024 * 1024)
    with pytest.raises(ValueError, match=message):
        read_upload_isolated("synthetic.csv", b"x\n1")


def test_simultaneous_parser_admission_is_bounded():
    isolated_tabular.PARSER_SLOTS.acquire()
    isolated_tabular.PARSER_SLOTS.acquire()
    try:
        with pytest.raises(ValueError, match="Two file parsers"):
            read_upload_isolated("synthetic.csv", b"x\n1")
    finally:
        isolated_tabular.PARSER_SLOTS.release()
        isolated_tabular.PARSER_SLOTS.release()


@pytest.mark.parametrize("value", ({"type": "python", "value": "print('synthetic')"},
                                   {"type": "datetime", "value": "not-a-date"}, float("nan")))
def test_parent_revalidates_child_cell_types_without_dynamic_execution(value):
    response = {"columns": ["value"], "rows": [[value]], "sheets": [], "selected": None}
    with pytest.raises(ValueError):
        isolated_tabular.validated_response(response)


def protected_state():
    with store.transaction(write=False) as connection:
        tables = [row[0] for row in connection.execute("SELECT name FROM sqlite_master WHERE type='table' ORDER BY name")]
        return [(table, tuple(tuple(row) for row in connection.execute('SELECT * FROM "' + table + '" ORDER BY rowid')))
                for table in tables if not table.startswith("sqlite_") and table != "audit_events"]


def test_real_api_parser_timeout_preserves_active_import_and_all_database_records(tmp_path, monkeypatch):
    with TestClient(app) as client:
        workspace = client.post("/api/workspaces", json={"name": "Isolated parser failure fixture"}).json()["id"]
        route = "/api/raw-datasets?workspace_id=" + workspace
        first = client.post(route, files={"file": ("original.csv", b"x\n1", "text/csv")})
        assert first.status_code == 200
        before = protected_state()
        events_before = store.one("SELECT count(*) FROM audit_events")[0]
        slow = tmp_path / "slow.py"
        slow.write_text("import time; time.sleep(10)", encoding="utf-8")
        monkeypatch.setattr(isolated_tabular, "WORKER", slow)
        monkeypatch.setattr(isolated_tabular, "PARSER_SECONDS", .05)
        response = client.post(route, files={"file": ("replacement.csv", b"x\n2", "text/csv")})
        assert response.status_code == 422 and "timed out" in response.text
        assert protected_state() == before
        assert store.one("SELECT count(*) FROM audit_events")[0] == events_before + 1
        event = store.one("SELECT category,details FROM audit_events ORDER BY sequence DESC LIMIT 1")
        assert event["category"] == "security_rejection" and json.loads(event["details"]) == {"status": 422}
