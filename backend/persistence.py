"""Transactional, local-only storage for the planner's inputs and analytical artifacts."""
from __future__ import annotations

from contextlib import contextmanager
from datetime import date, datetime
from hashlib import sha256
import json
import os
from pathlib import Path
import sqlite3
from threading import local

import pandas as pd

from backend.audit_trail import SCHEMA as AUDIT_SCHEMA, bind_functions, install_transaction_triggers


def _encode(value):
    if isinstance(value, (datetime, date)):
        return value.isoformat()
    if hasattr(value, "item"):
        return value.item()
    raise TypeError(f"Cannot store {type(value).__name__} as JSON")


def encode(value):
    return json.dumps(value, allow_nan=False, ensure_ascii=False, separators=(",", ":"), default=_encode)


def frame_payload(frame):
    # Keep original precision and text identifiers. Only declared datetime columns
    # should be parsed on restore, including columns whose names happen to be dates.
    values = frame.astype(object).where(frame.notna(), None)
    return {"columns": list(frame.columns), "rows": values.values.tolist(),
            "datetimes": [col for col in frame if pd.api.types.is_datetime64_any_dtype(frame[col])]}


def restore_frame(payload):
    frame = pd.DataFrame(payload["rows"], columns=payload["columns"])
    for col in payload["datetimes"]:
        frame[col] = pd.to_datetime(frame[col], format="ISO8601")
    return frame


SCHEMA = """
CREATE TABLE IF NOT EXISTS sessions (id TEXT PRIMARY KEY, expires REAL NOT NULL);
CREATE TABLE IF NOT EXISTS workspaces (id TEXT PRIMARY KEY, name TEXT NOT NULL, state TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS grants (
    session_id TEXT NOT NULL REFERENCES sessions ON DELETE CASCADE,
    workspace_id TEXT NOT NULL REFERENCES workspaces ON DELETE CASCADE,
    PRIMARY KEY(session_id,workspace_id)
);
CREATE TABLE IF NOT EXISTS transfers (
    code TEXT PRIMARY KEY, workspace_id TEXT NOT NULL REFERENCES workspaces ON DELETE CASCADE, expires REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS configurations (
    workspace_id TEXT NOT NULL REFERENCES workspaces ON DELETE CASCADE, domain TEXT NOT NULL, version INTEGER NOT NULL,
    content TEXT NOT NULL, PRIMARY KEY(workspace_id,domain,version)
);
CREATE TABLE IF NOT EXISTS uploads (
    id TEXT PRIMARY KEY, workspace_id TEXT NOT NULL REFERENCES workspaces ON DELETE CASCADE, generation INTEGER NOT NULL,
    filename TEXT NOT NULL, sheet TEXT, sha256 TEXT NOT NULL, original BLOB NOT NULL, raw_frame TEXT
);
CREATE TABLE IF NOT EXISTS datasets (
    id TEXT PRIMARY KEY, workspace_id TEXT NOT NULL REFERENCES workspaces ON DELETE CASCADE,
    upload_id TEXT NOT NULL REFERENCES uploads ON DELETE CASCADE, metadata TEXT NOT NULL, frame TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS mapping_profiles (
    id TEXT PRIMARY KEY, owner TEXT NOT NULL REFERENCES sessions ON DELETE CASCADE, entry TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS workspace_items (
    workspace_id TEXT NOT NULL REFERENCES workspaces ON DELETE CASCADE, kind TEXT NOT NULL,
    id TEXT NOT NULL, content TEXT NOT NULL, PRIMARY KEY(kind,id)
);
CREATE INDEX IF NOT EXISTS workspace_item_owner ON workspace_items(workspace_id,kind);
CREATE TABLE IF NOT EXISTS planning_runs (
    id TEXT PRIMARY KEY, workspace_id TEXT REFERENCES workspaces ON DELETE CASCADE,
    session_id TEXT REFERENCES sessions ON DELETE CASCADE, request_key TEXT,
    manifest TEXT NOT NULL, result TEXT NOT NULL, workbook BLOB NOT NULL, selection TEXT NOT NULL,
    CHECK ((workspace_id IS NULL) != (session_id IS NULL)),
    UNIQUE(workspace_id,request_key), UNIQUE(session_id,request_key)
);
CREATE INDEX IF NOT EXISTS planning_run_owner ON planning_runs(workspace_id);
CREATE TRIGGER IF NOT EXISTS immutable_run BEFORE UPDATE ON planning_runs
BEGIN SELECT RAISE(ABORT,'Completed planning runs are immutable'); END;
"""


class LocalStore:
    def __init__(self, path):
        self.path = Path(path).expanduser()
        self.path.parent.mkdir(parents=True, mode=0o700, exist_ok=True)
        if self.path.is_symlink():
            raise ValueError("The local database must be a regular file.")
        descriptor = os.open(self.path, os.O_CREAT | os.O_WRONLY | getattr(os, "O_NOFOLLOW", 0), 0o600)
        if hasattr(os, "fchmod"):
            os.fchmod(descriptor, 0o600)
        os.close(descriptor)
        self._local = local()
        db = self.connect()
        try:
            version = db.execute("PRAGMA user_version").fetchone()[0]
            if version not in (0, 1):
                raise RuntimeError(f"Unsupported Workforce AI database version {version}.")
            db.execute("PRAGMA journal_mode=WAL")
            db.executescript("BEGIN IMMEDIATE;\n" + SCHEMA + AUDIT_SCHEMA + "\nPRAGMA user_version=1; COMMIT;")
        finally:
            db.close()

    def connect(self):
        for path in (self.path, Path(str(self.path) + "-wal"), Path(str(self.path) + "-shm")):
            if path.is_symlink():
                raise ValueError("Local database files must be regular files.")
            if os.name == "posix":
                try:
                    descriptor = os.open(path, os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0))
                except FileNotFoundError:
                    continue  # SQLite can remove an idle WAL between connections.
                try:
                    os.fchmod(descriptor, 0o600)
                finally:
                    os.close(descriptor)
        db = sqlite3.connect(self.path, timeout=15, isolation_level=None)
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA foreign_keys=ON")
        db.execute("PRAGMA secure_delete=ON")
        bind_functions(db)
        return db

    @contextmanager
    def transaction(self, *, write=True):
        current = getattr(self._local, "db", None)
        if current is not None:
            yield current
            return
        db = self.connect()
        self._local.db = db
        try:
            from job_cancellation import ACTIVE_JOB
            control = ACTIVE_JOB.get()
            guarded = write and control and getattr(control, "guard_transactions", False)
            if guarded:
                control.check_persistence()
            db.execute("BEGIN IMMEDIATE" if write else "BEGIN")
            if write:
                install_transaction_triggers(db)
            yield db
            if guarded:
                control.check_persistence()
            db.commit()
        except BaseException:
            db.rollback()
            raise
        finally:
            self._local.db = None
            db.close()

    def one(self, sql, params=()):
        with self.transaction(write=False) as db:
            return db.execute(sql, params).fetchone()

    def workspace(self, wid):
        row = self.one("SELECT state FROM workspaces WHERE id=?", (wid,))
        return json.loads(row[0]) if row else None

    def save_workspace(self, wid, state):
        with self.transaction() as db:
            if not db.execute("UPDATE workspaces SET state=? WHERE id=?", (encode(state), wid)).rowcount:
                raise KeyError("Workspace no longer exists")

    def config(self, wid, domain="basic"):
        row = self.one("SELECT version,content FROM configurations WHERE workspace_id=? AND domain=? "
                       "ORDER BY version DESC LIMIT 1", (wid, domain))
        return (row["version"], json.loads(row["content"])) if row else (0, None)

    def save_config(self, wid, domain, config):
        with self.transaction() as db:
            version, previous = self.config(wid, domain)
            if previous != config or domain == "operational":
                version += 1
                db.execute("INSERT INTO configurations VALUES(?,?,?,?)", (wid, domain, version, encode(config)))
            return version

    def save_upload(self, identifier, wid, generation, filename, sheet, content, frame=None):
        with self.transaction() as db:
            db.execute("INSERT INTO uploads VALUES(?,?,?,?,?,?,?,?)",
                       (identifier, wid, generation, Path(filename.replace("\\", "/")).name, sheet,
                        sha256(content).hexdigest(), content, encode(frame_payload(frame)) if frame is not None else None))

    def raw_info(self, identifier):
        return self.one("SELECT workspace_id,generation,filename,sheet,sha256 FROM uploads WHERE id=?", (identifier,))

    def raw(self, identifier):
        row = self.one("SELECT raw_frame FROM uploads WHERE id=?", (identifier,))
        return restore_frame(json.loads(row[0])) if row and row[0] is not None else None

    def save_dataset(self, identifier, upload_id, metadata, frame):
        with self.transaction() as db:
            db.execute("INSERT INTO datasets VALUES(?,?,?,?,?)",
                       (identifier, metadata["workspace_id"], upload_id, encode(metadata), encode(frame_payload(frame))))

    def dataset(self, identifier):
        row = self.one("SELECT frame FROM datasets WHERE id=?", (identifier,))
        return restore_frame(json.loads(row[0])) if row else None

    def metadata(self, identifier):
        row = self.one("SELECT metadata FROM datasets WHERE id=?", (identifier,))
        return json.loads(row[0]) if row else None

    def put_item(self, wid, kind, identifier, item):
        with self.transaction() as db:
            db.execute("INSERT INTO workspace_items VALUES(?,?,?,?) ON CONFLICT(kind,id) DO UPDATE SET "
                       "content=excluded.content WHERE workspace_items.workspace_id=excluded.workspace_id",
                       (wid, kind, identifier, encode(item)))

    def item(self, wid, kind, identifier):
        row = self.one("SELECT content FROM workspace_items WHERE workspace_id=? AND kind=? AND id=?",
                       (wid, kind, identifier))
        return json.loads(row[0]) if row else None

    def job(self, identifier):
        row = self.one("SELECT content FROM workspace_items WHERE kind='job' AND id=?", (identifier,))
        return json.loads(row[0]) if row else None

    def update_job(self, identifier, **changes):
        with self.transaction():
            job = self.job(identifier)
            if job:
                self.put_item(job["workspace_id"], "job", identifier, {**job, **changes})

    def interrupt_jobs(self):
        # The supported local server has one process. A stopped process cannot
        # resume its worker thread, so expose a retryable terminal state.
        with self.transaction() as db:
            for row in db.execute("SELECT id FROM workspace_items WHERE kind='job' "
                                  "AND json_extract(content,'$.status') IN ('queued','running','cancel_requested')").fetchall():
                job = self.job(row["id"])
                if job["status"] == "cancel_requested":
                    self.update_job(row["id"], status="cancelled", stage="Cancellation confirmed after restart", error=None)
                else:
                    self.update_job(row["id"], status="failed", stage="Interrupted",
                                    error="The server stopped before this job finished. Submit the plan again.")


default_path = Path(__file__).resolve().parents[1] / "outputs" / "local" / "workforce.sqlite"
store = LocalStore(os.environ.get("WORKFORCE_AI_DB", default_path))
