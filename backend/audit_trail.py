"""Minimized local event receipts for committed decisions and security outcomes."""
from contextlib import contextmanager
from contextvars import ContextVar
from datetime import datetime, timezone
from hashlib import sha256
import json
import re
import sqlite3
from time import monotonic
from urllib.parse import parse_qs


ACTOR = ContextVar("workforce_audit_actor", default=None)
IDENTIFIER = re.compile(r"^[a-f0-9]{32}$")
HASH = re.compile(r"^[a-f0-9]{64}$")
ZERO = "0" * 64
MAX_AUDIT_EVENTS = 100_000
MAX_REJECTION_EVENTS_PER_MINUTE = 60
SCHEMA = """
CREATE TABLE IF NOT EXISTS audit_events (
    sequence INTEGER PRIMARY KEY AUTOINCREMENT,
    occurred_at TEXT NOT NULL, category TEXT NOT NULL,
    workspace_ref TEXT, resource_ref TEXT, configuration_revision INTEGER,
    run_ref TEXT, actor_scope TEXT NOT NULL, actor_ref TEXT,
    details TEXT NOT NULL, previous_hash TEXT NOT NULL, event_hash TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS audit_state (
    singleton INTEGER PRIMARY KEY CHECK(singleton=1), base_hash TEXT NOT NULL
);
INSERT OR IGNORE INTO audit_state VALUES(1, '""" + ZERO + "');\n"


def canonical(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False)


def reference(value):
    return value if isinstance(value, str) and IDENTIFIER.fullmatch(value) else None


@contextmanager
def local_actor(session_digest):
    token = ACTOR.set(session_digest if isinstance(session_digest, str) and HASH.fullmatch(session_digest) else None)
    try:
        yield
    finally:
        ACTOR.reset(token)


def minimized_details(value):
    source = json.loads(value) if isinstance(value, str) else value or {}
    result = {}
    for name in ("budget_cents", "previous_budget_cents", "cancellation_total_cents", "bytes", "status"):
        item = source.get(name)
        if type(item) is int and 0 <= item <= 10**14:
            result[name] = item
    for name in ("record_sha256", "workbook_sha256"):
        item = source.get(name)
        if isinstance(item, str) and HASH.fullmatch(item):
            result[name] = item
    return result


def append_event(connection, category, workspace=None, resource=None, revision=None, run=None, details=None):
    if not isinstance(category, str) or not re.fullmatch(r"[a-z_]{1,50}", category):
        raise ValueError("Invalid audit event category.")
    if connection.execute("SELECT count(*) FROM audit_events").fetchone()[0] >= MAX_AUDIT_EVENTS:
        raise ValueError("Local audit retention needs attention before further operations.")
    actor = ACTOR.get()
    entry = {"occurred_at": datetime.now(timezone.utc).isoformat(), "category": category,
             "workspace_ref": reference(workspace), "resource_ref": reference(resource),
             "configuration_revision": revision if type(revision) is int and revision >= 0 else None,
             "run_ref": reference(run), "actor_scope": "local_bearer_session" if actor else "local_process",
             "actor_ref": actor, "details": canonical(minimized_details(details))}
    last = connection.execute("SELECT event_hash FROM audit_events ORDER BY sequence DESC LIMIT 1").fetchone()
    previous = last[0] if last else connection.execute("SELECT base_hash FROM audit_state WHERE singleton=1").fetchone()[0]
    digest = sha256((previous + canonical(entry)).encode()).hexdigest()
    connection.execute("INSERT INTO audit_events(occurred_at,category,workspace_ref,resource_ref,configuration_revision,run_ref,"
                       "actor_scope,actor_ref,details,previous_hash,event_hash) VALUES(?,?,?,?,?,?,?,?,?,?,?)",
                       (*entry.values(), previous, digest))
    return 1


def digest_value(value):
    return sha256(value if isinstance(value, bytes) else str(value).encode()).hexdigest()


def release_total(content):
    return sum(row.get("cancellation_pay_cents", 0) for row in json.loads(content).get("commitments", []))


def bind_functions(connection):
    connection.create_function("wpa_audit", 6, lambda *values: append_event(connection, *values))
    connection.create_function("wpa_digest", 1, digest_value, deterministic=True)
    connection.create_function("wpa_release_total", 1, release_total, deterministic=True)


# Every SQL identifier and JSON selector in this registry is developer-owned.
TRIGGERS = {
    "workspaces": [("insert", "INSERT", "1", "'workspace_created',NEW.id,NEW.id,NULL,NULL,'{}'"),
                   ("delete", "DELETE", "1", "'workspace_deleted',OLD.id,NULL,NULL,NULL,'{}'")],
    "configurations": [("insert", "INSERT", "1", "'configuration_saved',NEW.workspace_id,NULL,NEW.version,NULL,'{}'")],
    "uploads": [("insert", "INSERT", "1", "'data_imported',NEW.workspace_id,NEW.id,NULL,NULL,json_object('bytes',length(NEW.original))")],
    "datasets": [("insert", "INSERT", "1", "'normalized_data_saved',NEW.workspace_id,NEW.id,NULL,NULL,'{}'")],
    "approved_planning_inputs": [("insert", "INSERT", "1", "'planning_input_approved',NEW.workspace_id,NEW.id,"
        "json_extract(NEW.record,'$.configuration_version'),NULL,'{}'")],
    "planning_runs": [("insert", "INSERT", "1", "'planning_run_saved',NEW.workspace_id,NEW.id,"
        "json_extract(NEW.manifest,'$.planning_input.configuration_version'),NEW.id,"
        "json_object('record_sha256',wpa_digest(NEW.result),'workbook_sha256',wpa_digest(NEW.workbook),"
        "'budget_cents',json_extract(NEW.manifest,'$.adaptive.budget_cents'))")],
    "workforce_snapshots": [("insert", "INSERT", "1", "'workforce_imported',NEW.workspace_id,NEW.id,NULL,NULL,'{}'")],
    "workforce_schedules": [("insert", "INSERT", "1", "'named_schedule_proposed',NEW.workspace_id,NEW.id,"
        "json_extract(NEW.provenance,'$.planning_input.configuration_version'),json_extract(NEW.body,'$.source_run_id'),"
        "json_object('record_sha256',wpa_digest(NEW.result),'workbook_sha256',wpa_digest(NEW.workbook),"
        "'budget_cents',json_extract(NEW.body,'$.budget_cents'))")],
    "workforce_approvals": [("insert", "INSERT", "1", "'named_schedule_approved',"
        "(SELECT workspace_id FROM workforce_schedules WHERE id=NEW.schedule_id),NEW.schedule_id,"
        "(SELECT json_extract(provenance,'$.planning_input.configuration_version') FROM workforce_schedules WHERE id=NEW.schedule_id),"
        "(SELECT json_extract(body,'$.source_run_id') FROM workforce_schedules WHERE id=NEW.schedule_id),"
        "json_object('record_sha256',json_extract(NEW.approval,'$.result_fingerprint'),'workbook_sha256',wpa_digest(NEW.workbook))")],
    "adaptive_approvals": [("insert", "INSERT", "1", "'planning_run_approved',NEW.workspace_id,NEW.run_id,NULL,NEW.run_id,'{}'")],
    "workforce_change_reviews": [("insert", "INSERT", "1", "CASE WHEN NEW.kind='release' THEN 'commitment_release_reviewed' ELSE 'availability_reviewed' END,"
        "NEW.workspace_id,NEW.id,NULL,json_extract(NEW.content,'$.source_run_id'),'{}'")],
    "workforce_change_approvals": [("insert", "INSERT", "1", "CASE WHEN (SELECT kind FROM workforce_change_reviews WHERE id=NEW.review_id)='release' "
        "THEN 'commitment_release_approved' ELSE 'availability_approved' END,"
        "(SELECT workspace_id FROM workforce_change_reviews WHERE id=NEW.review_id),NEW.review_id,NULL,"
        "(SELECT json_extract(content,'$.source_run_id') FROM workforce_change_reviews WHERE id=NEW.review_id),"
        "json_object('cancellation_total_cents',wpa_release_total((SELECT content FROM workforce_change_reviews WHERE id=NEW.review_id)))")],
    "guided_decisions": [("budget", "UPDATE", "NEW.kind='wage' AND json_extract(OLD.record,'$.fields.budget_cents') IS NOT json_extract(NEW.record,'$.fields.budget_cents')",
        "'budget_review_changed',NEW.workspace_id,NEW.id,"
        "(SELECT json_extract(record,'$.configuration_version') FROM approved_planning_inputs WHERE id=NEW.source_id),NULL,"
        "json_object('budget_cents',json_extract(NEW.record,'$.fields.budget_cents'),"
        "'previous_budget_cents',json_extract(OLD.record,'$.fields.budget_cents'))")],
    "workspace_items": [("job_created", "INSERT", "NEW.kind='job'", "'job_queued',NEW.workspace_id,NEW.id,NULL,NULL,'{}'"),
        ("job", "UPDATE", "NEW.kind='job' AND json_extract(NEW.content,'$.status') IS NOT json_extract(OLD.content,'$.status')",
        "CASE json_extract(NEW.content,'$.status') WHEN 'cancel_requested' THEN 'job_cancel_requested' WHEN 'cancelled' THEN 'job_cancelled' "
        "WHEN 'completed' THEN 'job_completed' WHEN 'failed' THEN 'job_failed' WHEN 'timed_out' THEN 'job_timed_out' ELSE 'job_status_changed' END,"
        "NEW.workspace_id,NEW.id,NULL,json_extract(NEW.content,'$.run_id'),'{}'")],
}


def install_transaction_triggers(connection):
    tables = {row[0] for row in connection.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    for table, variants in TRIGGERS.items():
        if table not in tables:
            continue
        for suffix, operation, condition, values in variants:
            connection.execute(f"CREATE TRIGGER IF NOT EXISTS audit_{table}_{suffix} AFTER {operation} ON {table} "
                               f"WHEN {condition} BEGIN SELECT wpa_audit({values}); END")


def verify_chain(connection):
    connection.row_factory = sqlite3.Row
    previous = connection.execute("SELECT base_hash FROM audit_state WHERE singleton=1").fetchone()[0]
    count = 0
    for row in connection.execute("SELECT * FROM audit_events ORDER BY sequence"):
        entry = dict(row)
        supplied = entry.pop("event_hash")
        recorded_previous = entry.pop("previous_hash")
        entry.pop("sequence")
        expected = sha256((previous + canonical(entry)).encode()).hexdigest()
        if supplied != expected or recorded_previous != previous:
            raise ValueError("The local audit chain does not reconcile.")
        previous = supplied
        count += 1
    return {"events": count, "head_sha256": previous}


def verify_artifact_receipts(connection):
    """Compare retained receipts with objects still present in this local database."""
    tables = {row[0] for row in connection.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    verified = 0
    for category, table, identity, record_table in (
        ("planning_run_saved", "planning_runs", "id", "planning_runs"),
        ("named_schedule_proposed", "workforce_schedules", "id", "workforce_schedules"),
        ("named_schedule_approved", "workforce_approvals", "schedule_id", "workforce_schedules"),
    ):
        if table not in tables:
            if connection.execute("SELECT 1 FROM audit_events e JOIN workspaces w ON w.id=e.workspace_ref WHERE e.category=? LIMIT 1",
                                  (category,)).fetchone():
                raise ValueError("A retained audit receipt references a missing analytical artifact in a live workspace.")
            continue
        query = (f'SELECT e.details,a.workbook,r.result FROM audit_events e JOIN workspaces w ON w.id=e.workspace_ref '
                 f'LEFT JOIN "{table}" a ON a."{identity}"=e.resource_ref '
                 f'LEFT JOIN "{record_table}" r ON r.id=e.resource_ref WHERE e.category=?')
        for row in connection.execute(query, (category,)):
            details = json.loads(row[0])
            if row[1] is None or row[2] is None:
                raise ValueError("A retained audit receipt references a missing analytical artifact in a live workspace.")
            if details.get("workbook_sha256") != digest_value(row[1]) or details.get("record_sha256") != digest_value(row[2]):
                raise ValueError("An analytical artifact disagrees with its retained audit receipt.")
            verified += 1
    return {"retained_artifact_receipts_checked": verified}


def retain_since(connection, cutoff):
    """Remove an old prefix and retain its digest as a local continuity marker."""
    rows = []
    for row in connection.execute("SELECT sequence,event_hash,occurred_at FROM audit_events ORDER BY sequence"):
        # Wall clocks can move backwards. Only an uninterrupted old prefix may
        # be removed without deleting a newer receipt or breaking the chain.
        if row[2] >= cutoff:
            break
        rows.append(row[:2])
    if not rows:
        return 0
    last, digest = rows[-1]
    connection.execute("DELETE FROM audit_events WHERE sequence<=?", (last,))
    connection.execute("UPDATE audit_state SET base_hash=? WHERE singleton=1", (digest,))
    return len(rows)


class AuditHTTP:
    """Record only categorized outcomes, never browser headers, bodies or full URLs."""
    def __init__(self, app, store):
        self.app = app
        self.store = store
        self.rejection_minute = None
        self.rejection_count = 0

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http" or not scope["path"].startswith("/api/"):
            return await self.app(scope, receive, send)
        path = scope["path"]

        def record(category, status):
            parts = path.strip("/").split("/")
            workspace = parts[2] if len(parts) > 2 and parts[1] == "workspaces" else None
            if not workspace:
                workspace = parse_qs(scope.get("query_string", b"").decode("utf-8", "replace")).get("workspace_id", [None])[0]
            resource = next((part for part in reversed(parts) if reference(part)), None)
            run, revision = None, None
            if category == "artifact_exported" and resource:
                if len(parts) > 2 and parts[1] == "jobs":
                    row = self.store.one("SELECT workspace_id,json_extract(content,'$.run_id') FROM workspace_items WHERE kind='job' AND id=?", (resource,))
                    if row:
                        workspace, run = row[0], row[1]
                else:
                    row = self.store.one("SELECT workspace_id,json_extract(manifest,'$.planning_input.configuration_version') FROM planning_runs WHERE id=?", (resource,))
                    if row:
                        workspace, revision, run = row[0], row[1], resource
                    else:
                        row = self.store.one("SELECT workspace_id,json_extract(body,'$.source_run_id'),"
                                             "json_extract(provenance,'$.planning_input.configuration_version') FROM workforce_schedules WHERE id=?", (resource,))
                        if row:
                            workspace, run, revision = row
            actor = scope.get("state", {}).get("session_token")
            if actor and not self.store.one("SELECT 1 FROM sessions WHERE id=?", (actor,)):
                actor = None
            with local_actor(actor), self.store.transaction() as connection:
                append_event(connection, category, workspace, resource, revision, run, details={"status": status})

        async def capture(message):
            if message["type"] == "http.response.start":
                status = message["status"]
                rejected = status in {400, 401, 403, 404, 408, 413, 415, 422, 428, 429, 504, 507}
                if rejected:
                    minute = int(monotonic() // 60)
                    if self.rejection_minute != minute:
                        self.rejection_minute, self.rejection_count = minute, 0
                    if self.rejection_count < MAX_REJECTION_EVENTS_PER_MINUTE:
                        self.rejection_count += 1
                        try:
                            record("security_rejection", status)
                        except (sqlite3.Error, ValueError, OSError):
                            pass  # Reject safely even when local audit storage is unavailable.
                elif scope["method"] == "GET" and status == 200 and any(part in path for part in ("/workbook", "/original", ".csv", ".xlsx")):
                    record("artifact_exported", status)
            await send(message)
        await self.app(scope, receive, capture)


def install_audit(app, store):
    app.add_middleware(AuditHTTP, store=store)
