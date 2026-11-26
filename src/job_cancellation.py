"""Cancellation checks and disposable numerical workers for admitted local jobs."""
from contextlib import contextmanager
from contextvars import ContextVar
import os
from pathlib import Path
import pickle
from queue import Empty, Full, Queue
import struct
import subprocess
import sys
from tempfile import TemporaryDirectory
from threading import Event, Thread


ACTIVE_JOB = ContextVar("workforce_active_job", default=None)
MAX_RESULT_BYTES = 64 * 1024 * 1024
WORKER = Path(__file__).with_name("numerical_worker.py")


class JobCancelled(Exception):
    pass


class JobTimedOut(Exception):
    pass


def check_cancelled():
    control = ACTIVE_JOB.get()
    if control:
        control.check()


@contextmanager
def job_scope(control):
    token = ACTIVE_JOB.set(control)
    try:
        yield
    finally:
        ACTIVE_JOB.reset(token)


def worker_environment(directory):
    """Construct the environment before exec, including before Python startup."""
    environment = {"PATH": os.defpath, "HOME": str(directory), "USERPROFILE": str(directory),
                   "TEMP": str(directory), "TMP": str(directory), "TMPDIR": str(directory),
                   "PYTHONUTF8": "1", "OMP_NUM_THREADS": "1", "OPENBLAS_NUM_THREADS": "1",
                   "MKL_NUM_THREADS": "1", "NUMEXPR_NUM_THREADS": "1"}
    for name in ("SYSTEMROOT", "SystemRoot", "WINDIR"):
        if name in os.environ:
            environment[name] = os.environ[name]
    return environment


class _Process:
    """Small compatibility adapter for existing job/process observers."""
    def __init__(self, process):
        self.child = process

    def is_alive(self):
        return self.child.poll() is None

    def join(self, timeout=None):
        try:
            self.child.wait(timeout=timeout)
        except subprocess.TimeoutExpired:
            pass

    def terminate(self):
        if self.is_alive():
            try:
                self.child.terminate()
            except ProcessLookupError:
                pass

    def kill(self):
        if self.is_alive():
            try:
                self.child.kill()
            except ProcessLookupError:
                pass

    @property
    def pid(self):
        return self.child.pid


class _FramedConnection:
    """Bounded binary IPC with a portable reader thread, no selectable pipe API."""
    def __init__(self, process):
        self.child = process
        self.received = Queue(maxsize=2)
        self.stopped = Event()
        self.pending = None
        self.reader = Thread(target=self._read, daemon=True)
        self.reader.start()

    def _deliver(self, item):
        while not self.stopped.is_set():
            try:
                self.received.put(item, timeout=.05)
                return
            except Full:
                continue

    def _exact(self, size):
        result = bytearray()
        while len(result) < size:
            chunk = self.child.stdout.read(min(64 * 1024, size - len(result)))
            if not chunk:
                raise EOFError("The numerical worker closed its result pipe.")
            result.extend(chunk)
        return bytes(result)

    def _read(self):
        try:
            while not self.stopped.is_set():
                size = struct.unpack("!Q", self._exact(8))[0]
                if size > MAX_RESULT_BYTES:
                    raise ValueError("Numerical worker output exceeds the local limit.")
                self._deliver(self._exact(size))
        except (EOFError, OSError, ValueError) as error:
            self._deliver(error)

    def send_bytes(self, payload):
        if len(payload) > MAX_RESULT_BYTES:
            raise ValueError("Numerical worker inputs exceed the local limit.")
        for block in (struct.pack("!Q", len(payload)), payload):
            view = memoryview(block)
            while view:
                written = self.child.stdin.write(view)
                if not written:
                    raise EOFError("The numerical worker closed its input pipe.")
                view = view[written:]

    def poll(self, timeout):
        if self.pending is None:
            try:
                self.pending = self.received.get(timeout=timeout)
            except Empty:
                return False
        return True

    def recv_bytes(self, maximum):
        value, self.pending = self.pending, None
        if value is None:
            value = self.received.get()
        if isinstance(value, BaseException):
            raise value
        if len(value) > maximum:
            raise ValueError("Numerical worker output exceeds the local limit.")
        return value

    def close(self):
        self.stopped.set()
        self.child.stdin.close()
        self.reader.join(timeout=1)
        self.child.stdout.close()


class NumericalWorker:
    def __init__(self):
        self.temporary = TemporaryDirectory(prefix="workforce-numerical-")
        directory = Path(self.temporary.name).resolve()
        if os.name == "posix":
            directory.chmod(0o700)
        self.started = Event()
        try:
            process = subprocess.Popen([sys.executable, "-I", "-B", str(WORKER)], cwd=directory,
                                       env=worker_environment(directory), stdin=subprocess.PIPE,
                                       stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                                       bufsize=0, close_fds=True)
        except OSError:
            self.temporary.cleanup()
            raise
        self.process = _Process(process)
        self.connection = _FramedConnection(process)

    def stop(self):
        self.process.terminate()
        self.process.join(timeout=.5)
        if self.process.is_alive():
            self.process.kill()
            self.process.join(timeout=2)

    def close(self):
        self.stop()
        self.connection.close()
        self.temporary.cleanup()


def numerical_call(operation, args, kwargs, direct):
    control = ACTIVE_JOB.get()
    if control is None or not control.interruptible:
        return direct(*args, **kwargs)
    control.check()
    if control.worker is None:
        control.worker = NumericalWorker()
    worker = control.worker
    worker.started.clear()
    finished = Event()

    def interrupt_transfer():
        # send_bytes/recv_bytes may block on a full or partially written pipe.
        # Killing the only other endpoint releases either blocking operation.
        while not finished.wait(.05):
            try:
                control.check()
            except (JobCancelled, JobTimedOut):
                worker.stop()
                return

    watcher = Thread(target=interrupt_transfer, daemon=True)
    watcher.start()
    try:
        payload = pickle.dumps((operation, args, kwargs), protocol=5)
        if len(payload) > MAX_RESULT_BYTES:
            raise ValueError("Numerical worker inputs exceed the local limit.")
        worker.connection.send_bytes(payload)
        while True:
            while not worker.connection.poll(.05):
                control.check()
                if not worker.process.is_alive():
                    raise ValueError("The numerical worker stopped without a result.")
            control.check()
            # Only this locally created worker writes the inherited private pipe.
            status, result = pickle.loads(worker.connection.recv_bytes(MAX_RESULT_BYTES))
            if status == "started":
                worker.started.set()
                continue
            if status != "ok":
                raise ValueError("The numerical worker failed while calculating the proposal.")
            control.check()
            return result
    except BaseException:
        worker.close()
        control.worker = None
        control.check()
        raise
    finally:
        finished.set()
        watcher.join(timeout=1)


def cancellable_milp(*args, **kwargs):
    from scipy.optimize import milp
    return numerical_call("milp", args, kwargs, milp)
