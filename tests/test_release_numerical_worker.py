"""Numerical subprocess bootstrap and transfer cancellation, using synthetic data."""
from pathlib import Path
import json
import os
import pickle
import struct
import subprocess
import sys
from threading import Event, Timer
from time import monotonic

import numpy as np
import pytest
from scipy.optimize import Bounds

import job_cancellation as jobs


class Control:
    def __init__(self, seconds=10):
        self.interruptible = True
        self.worker = None
        self.cancel = Event()
        self.deadline = monotonic() + seconds

    def check(self):
        if self.cancel.is_set():
            raise jobs.JobCancelled()
        if monotonic() >= self.deadline:
            raise jobs.JobTimedOut()


def track_workers(monkeypatch):
    instances = []
    original = jobs.NumericalWorker

    def construct():
        worker = original()
        instances.append(worker)
        return worker

    monkeypatch.setattr(jobs, "NumericalWorker", construct)
    return instances


def test_real_numerical_subprocess_reuses_process_and_signals_dispatch():
    control = Control()
    try:
        with jobs.job_scope(control):
            result = jobs.cancellable_milp(np.array([1.]), integrality=np.ones(1), bounds=Bounds(2, 3))
            assert result.success and result.fun == 2
            worker = control.worker
            assert worker.started.is_set() and worker.process.is_alive()
            result = jobs.cancellable_milp(np.array([2.]), integrality=np.ones(1), bounds=Bounds(2, 3))
            assert result.success and result.fun == 4
            assert control.worker is worker and worker.started.is_set()
    finally:
        if control.worker:
            directory = control.worker.temporary.name
            control.worker.close()
            assert not Path(directory).exists()


def test_subprocess_never_reimports_caller_or_interrupts_authority_database(tmp_path):
    marker, database, script = (tmp_path / name for name in ("startup-count.txt", "authority.sqlite", "caller.py"))
    script.write_text('''from pathlib import Path
import json, os
marker=Path(os.environ["RELEASE_STARTUP_MARKER"])
marker.write_text(marker.read_text()+"startup\\n" if marker.exists() else "startup\\n")
from backend.main import store
from job_cancellation import JobCancelled,job_scope,cancellable_milp
from threading import Event
import numpy as np
from scipy.optimize import Bounds
class Control:
    interruptible=True
    worker=None
    def check(self): pass
workspace,identifier="1"*32,"2"*32
with store.transaction() as db:
    db.execute("INSERT OR IGNORE INTO workspaces VALUES(?,?,?)",(workspace,"Synthetic authority","{}"))
store.put_item(workspace,"job",identifier,{"id":identifier,"workspace_id":workspace,"status":"running"})
control=Control()
try:
    with job_scope(control):
        result=cancellable_milp(np.ones(1),integrality=np.ones(1),bounds=Bounds(2,3))
    assert result.fun==2
    assert store.job(identifier)["status"]=="running"
    assert marker.read_text().splitlines()==["startup"]
    print(json.dumps({"caller_import_count":1,"authority_job_preserved":True}))
finally:
    if control.worker: control.worker.close()
''', encoding="utf-8")
    repository = Path(__file__).resolve().parents[1]
    environment = jobs.worker_environment(tmp_path)
    environment.update({"WORKFORCE_AI_DB": str(database), "RELEASE_STARTUP_MARKER": str(marker),
                        "PYTHONPATH": os.pathsep.join((str(repository), str(repository / "src"))),
                        "WPA_CHAT_PROVIDER": "disabled", "WPA_GEMINI_ENABLED": "0"})
    result = subprocess.run([sys.executable, str(script)], env=environment, cwd=tmp_path,
                            capture_output=True, text=True, timeout=25)
    assert result.returncode == 0, "Synthetic bootstrap subprocess did not complete."
    assert json.loads(result.stdout) == {"caller_import_count": 1, "authority_job_preserved": True}


def test_environment_is_clean_before_worker_python_startup(tmp_path, monkeypatch):
    probe = tmp_path / "environment_probe.py"
    probe.write_text('''import os,pickle,struct,sys
payload=pickle.dumps(("ok",{"credential_absent":"WPA_RELEASE_CREDENTIAL_CANARY" not in os.environ,
    "database_absent":"WORKFORCE_AI_DB" not in os.environ,
    "pythonpath_absent":"PYTHONPATH" not in os.environ,"private_home":os.environ["HOME"]==os.getcwd(),
    "isolated":sys.flags.isolated,"bytecode_disabled":sys.dont_write_bytecode}),protocol=5)
sys.stdout.buffer.write(struct.pack("!Q",len(payload))+payload)
sys.stdout.buffer.flush()
''', encoding="utf-8")
    monkeypatch.setattr(jobs, "WORKER", probe)
    monkeypatch.setenv("WPA_RELEASE_CREDENTIAL_CANARY", "synthetic-not-a-real-credential")
    monkeypatch.setenv("WORKFORCE_AI_DB", str(tmp_path / "private.sqlite"))
    monkeypatch.setenv("PYTHONPATH", str(tmp_path / "untrusted-pythonpath"))
    worker = jobs.NumericalWorker()
    try:
        assert worker.connection.poll(5)
        status, observed = pickle.loads(worker.connection.recv_bytes(jobs.MAX_RESULT_BYTES))
        assert status == "ok"
        assert observed == {"credential_absent": True, "database_absent": True, "pythonpath_absent": True,
                            "private_home": True, "isolated": 1, "bytecode_disabled": True}
    finally:
        worker.close()


def test_oversized_input_is_refused_and_worker_is_reaped(monkeypatch):
    instances = track_workers(monkeypatch)
    monkeypatch.setattr(jobs, "MAX_RESULT_BYTES", 1024)
    control = Control()
    with jobs.job_scope(control), pytest.raises(ValueError, match="inputs exceed"):
        jobs.numerical_call("milp", (b"x" * 1025,), {}, None)
    assert control.worker is None
    assert len(instances) == 1 and not instances[0].process.is_alive()


def test_oversized_output_header_is_refused_before_payload_allocation(tmp_path, monkeypatch):
    script = tmp_path / "oversized_output.py"
    script.write_text('import struct,sys,time\nsys.stdout.buffer.write(struct.pack("!Q",64*1024*1024+1))\nsys.stdout.buffer.flush()\ntime.sleep(30)\n', encoding="utf-8")
    monkeypatch.setattr(jobs, "WORKER", script)
    worker = jobs.NumericalWorker()
    try:
        assert worker.connection.poll(5)
        with pytest.raises(ValueError, match="output exceeds"):
            worker.connection.recv_bytes(jobs.MAX_RESULT_BYTES)
    finally:
        worker.close()
    assert not worker.process.is_alive()


def test_cancel_terminates_worker_during_blocked_input_transfer(tmp_path, monkeypatch):
    script = tmp_path / "not_reading.py"
    script.write_text("import time\ntime.sleep(30)\n", encoding="utf-8")
    monkeypatch.setattr(jobs, "WORKER", script)
    instances = track_workers(monkeypatch)
    control = Control()
    timer = Timer(.2, control.cancel.set)
    started = monotonic()
    timer.start()
    try:
        with jobs.job_scope(control), pytest.raises(jobs.JobCancelled):
            jobs.numerical_call("milp", (b"x" * (8 * 1024 * 1024),), {}, None)
    finally:
        timer.cancel()
    assert monotonic() - started < 4
    assert control.worker is None and not instances[0].process.is_alive()
    assert not Path(instances[0].temporary.name).exists()


def test_timeout_terminates_worker_during_partial_result_transfer(tmp_path, monkeypatch):
    script = tmp_path / "partial_result.py"
    script.write_text('''import struct,sys,time
def exact(size):
    result=b""
    while len(result)<size: result+=sys.stdin.buffer.read(size-len(result))
    return result
size=struct.unpack("!Q",exact(8))[0]
exact(size)
sys.stdout.buffer.write(struct.pack("!Q",100000)+b"x")
sys.stdout.buffer.flush()
time.sleep(30)
''', encoding="utf-8")
    monkeypatch.setattr(jobs, "WORKER", script)
    instances = track_workers(monkeypatch)
    control = Control(seconds=.3)
    started = monotonic()
    with jobs.job_scope(control), pytest.raises(jobs.JobTimedOut):
        jobs.numerical_call("milp", (1,), {}, None)
    assert monotonic() - started < 4
    assert control.worker is None and not instances[0].process.is_alive()
    assert not Path(instances[0].temporary.name).exists()
