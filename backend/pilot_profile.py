"""Restricted, owner-operated shadow-pilot scope and explicit operator attestations."""
from datetime import datetime, timedelta, timezone
from hashlib import sha256
import json
from math import isfinite
import os
from pathlib import Path
import re
import sqlite3
from threading import Event
from time import monotonic
from urllib.parse import parse_qs
from uuid import uuid4

from fastapi import HTTPException, Request
from pydantic import BaseModel, ConfigDict, Field, model_validator
from starlette.responses import JSONResponse

from backend.audit_trail import append_event
from backend.session_access import actor
from job_cancellation import JobTimedOut, job_scope


APPLICATION_ID = 0x57504150
POLICY_VERSION = 1
SCOPE = "canonical_role_and_named_shadow_v1"
REQUEST_SECONDS = 60
CONFIRMATIONS = (
    "partner_authorization", "data_use_permission", "institutional_requirements",
    "protected_device", "disk_encryption_verified", "private_account_and_browser",
    "pseudonymous_employee_ids", "irrelevant_personal_fields_excluded",
    "unsupported_work_rules_reviewed", "retention_and_deletion", "export_handling",
    "backup_protection", "incident_response", "shadow_only_no_publication",
)
ID = r"[a-f0-9]{32}"


def enabled():
    return os.environ.get("WPA_BUSINESS_PILOT") == "1"


def startup_profile_values(path):
    """Read only launch settings; provider loading cannot change DB/profile later."""
    if not path.is_file():
        return {}
    values = {}
    for line in path.read_text(encoding="utf-8").splitlines():
        if line.strip().startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        if key.strip() in {"WPA_BUSINESS_PILOT", "WPA_DECISION_STUDIO_ONLY", "WORKFORCE_AI_DB"}:
            values[key.strip()] = value.strip().strip('"').strip("'")
    return values


def validate_configuration(config):
    if not enabled():
        return
    settings = config.get("backtest_settings", {})
    if not isinstance(settings, dict) or not isinstance(config.get("roles", []), list):
        raise HTTPException(422, "Use structured pilot roles and forecast settings.")
    models = settings.get("models", ["seasonal_median"])
    if not isinstance(models, list) or len(config.get("roles", [])) > 8 or len(models) > 3:
        raise HTTPException(422, "The pilot supports up to eight roles and three forecasting methods.")
    for name, maximum in (("folds", 3), ("forecast_days", 14)):
        value = settings.get(name, 1 if name == "folds" else 7)
        if type(value) is not int or not 1 <= value <= maximum:
            raise HTTPException(422, f"Pilot {name.replace('_', ' ')} must be from 1 to {maximum}.")


def preflight_database():
    """Refuse accidental activation on an ordinary database before app imports it."""
    if "WPA_BUSINESS_PILOT" not in os.environ and "WPA_DECISION_STUDIO_ONLY" not in os.environ:
        for key, value in startup_profile_values(Path(__file__).resolve().parents[1] / ".env").items():
            os.environ.setdefault(key, value)
    if enabled() or os.environ.get("WPA_DECISION_STUDIO_ONLY") == "1":
        from examples.research_runtime_security import require_safe_protobuf_runtime
        require_safe_protobuf_runtime()
    if not enabled():
        value = os.environ.get("WORKFORCE_AI_DB")
        candidate = Path(value) if value else Path(__file__).resolve().parents[1] / "outputs/local/workforce.sqlite"
        if candidate.is_file() and not candidate.is_symlink():
            try:
                with sqlite3.connect(candidate.resolve().as_uri() + "?mode=ro&immutable=1", uri=True) as connection:
                    marked = connection.execute("PRAGMA application_id").fetchone()[0] == APPLICATION_ID
            except sqlite3.Error:
                marked = False
            if marked:
                raise RuntimeError("A pilot database can only be opened with WPA_BUSINESS_PILOT=1. Unprotected downgrade is refused.")
        return False
    value = os.environ.get("WORKFORCE_AI_DB", "")
    path = Path(value)
    default = Path(__file__).resolve().parents[1] / "outputs/local/workforce.sqlite"
    if (not value or not path.is_absolute() or path.suffix.lower() not in {".sqlite", ".sqlite3", ".db"}
            or path.resolve() == default.resolve() or path.is_symlink()):
        raise RuntimeError("The pilot requires an explicit, separate absolute SQLite database path.")
    if not path.exists():
        return True
    if not path.is_file():
        raise RuntimeError("The pilot database must be a regular file.")
    try:
        # Read only the header pragma. Do not initialize or migrate an owner DB.
        with sqlite3.connect(path.as_uri() + "?mode=ro&immutable=1", uri=True) as connection:
            recognized = connection.execute("PRAGMA application_id").fetchone()[0] == APPLICATION_ID
    except sqlite3.Error:
        recognized = False
    if not recognized:
        raise RuntimeError("An existing non-pilot database cannot be opened in the pilot profile. Choose a new path.")
    return False


class PilotPolicyExpired(JobTimedOut):
    """A running operation lost the pilot authority it was admitted under."""


def require_workspace_attestation(database, workspace):
    if not enabled():
        return None
    record = database.item(workspace, "pilot_attestation", workspace)
    if (not record or record.get("policy_version") != POLICY_VERSION or record.get("workflow_scope") != SCOPE
            or record.get("valid_until", "") <= datetime.now(timezone.utc).isoformat()):
        raise PilotPolicyExpired("The pilot conditions expired or were revoked before this operation could commit.")
    return record


class PilotAttestation(BaseModel):
    model_config = ConfigDict(extra="forbid")
    agreement_ref: str = Field(pattern=r"^[A-Za-z0-9][A-Za-z0-9._/-]{2,79}$")
    device_ref: str = Field(pattern=r"^[A-Za-z0-9][A-Za-z0-9._/-]{2,79}$")
    custodian_ref: str = Field(pattern=r"^[A-Za-z0-9][A-Za-z0-9._/-]{2,79}$")
    workflow_scope: str = Field(default=SCOPE, pattern="^" + SCOPE + "$")
    retention_days: int = Field(strict=True, ge=1, le=30)
    confirmations: list[str] = Field(min_length=len(CONFIRMATIONS), max_length=len(CONFIRMATIONS))

    @model_validator(mode="after")
    def complete(self):
        if set(self.confirmations) != set(CONFIRMATIONS):
            raise ValueError("Confirm every required pilot condition exactly once.")
        return self


class RequestControl:
    """A numerical deadline, plus a pre-commit guard for synchronous pilot work."""
    interruptible = True
    guard_transactions = True

    def __init__(self, database=None, workspace=None, attestation=None):
        self.deadline = monotonic() + REQUEST_SECONDS
        self.cancel = Event()
        self.worker = None
        self.database, self.workspace, self.attestation = database, workspace, attestation

    def check(self):
        if self.attestation and self.attestation["valid_until"] <= datetime.now(timezone.utc).isoformat():
            raise PilotPolicyExpired("The admitted pilot conditions expired during calculation.")
        if self.cancel.is_set() or monotonic() >= self.deadline:
            raise JobTimedOut("The synchronous pilot calculation exceeded its numerical time limit.")

    def publish(self, _run_id):
        self.check_persistence()

    def check_persistence(self):
        self.check()
        if self.workspace and self.attestation:
            current = require_workspace_attestation(self.database, self.workspace)
            if current["id"] != self.attestation["id"]:
                raise PilotPolicyExpired("The pilot conditions changed during this operation. Review and retry.")

    def close(self):
        if self.worker:
            self.worker.close()
            self.worker = None


class PilotProfile:
    def __init__(self, store, access):
        self.db, self.access = store, access

    def initialize(self, fresh):
        if enabled() and fresh:
            with self.db.transaction() as connection:
                if connection.execute("SELECT count(*) FROM workspaces").fetchone()[0]:
                    raise RuntimeError("Only a newly initialized empty database may become a pilot database.")
                connection.execute(f"PRAGMA application_id={APPLICATION_ID}")
                append_event(connection, "pilot_profile_initialized", details={"status": "restricted"})

    def status(self, workspace, token):
        self.access.require(token, workspace)
        record = self.db.item(workspace, "pilot_attestation", workspace)
        active = bool(record and record.get("policy_version") == POLICY_VERSION
                      and record.get("workflow_scope") == SCOPE
                      and record.get("valid_until", "") > datetime.now(timezone.utc).isoformat())
        return {"enabled": enabled(), "active": active, "policy_version": POLICY_VERSION,
                "workflow_scope": SCOPE, "required_confirmations": CONFIRMATIONS,
                "attestation": record,
                "notice": "Operator attestations do not certify consent, institutional approval or device security."}

    def attest(self, workspace, token, payload):
        if not enabled():
            raise HTTPException(409, "Start the explicitly restricted pilot profile before recording a pilot attestation.")
        with self.db.transaction() as connection:
            self.access.require(token, workspace)
            now = datetime.now(timezone.utc)
            identifier = uuid4().hex
            record = {**payload.model_dump(), "id": identifier, "policy_version": POLICY_VERSION,
                      "attested_at": now.isoformat(), "valid_until": (now + timedelta(days=payload.retention_days)).isoformat(),
                      "authority": "local_browser_session_operator_attestation"}
            self.db.put_item(workspace, "pilot_attestation_history", identifier, record)
            self.db.put_item(workspace, "pilot_attestation", workspace, record)
            digest = sha256(json.dumps(record, sort_keys=True).encode()).hexdigest()
            append_event(connection, "pilot_scope_attested", workspace, identifier,
                         details={"record_sha256": digest})
        return self.status(workspace, token)

    def require(self, workspace, token):
        if not self.status(workspace, token)["active"]:
            raise HTTPException(428, "Complete or renew the workspace's pilot conditions before using business data.")

    def workspace_for(self, path, query, body):
        parts = path.strip("/").split("/")
        references = []

        def workspace_ref(value):
            if not isinstance(value, str) or not re.fullmatch(ID, value):
                raise HTTPException(422, "Use a valid opaque workspace reference.")
            references.append(value)

        def object_ref(table, identifier, *, key="id", extra=""):
            if not isinstance(identifier, str) or not re.fullmatch(ID, identifier):
                raise HTTPException(422, "Use a valid opaque object reference.")
            # All identifiers/SQL fragments below are fixed developer constants.
            row = self.db.one(f'SELECT workspace_id FROM "{table}" WHERE "{key}"=?' + extra, (identifier,))
            if not row or row[0] is None:
                raise HTTPException(404, "The selected pilot object is unavailable.")
            workspace_ref(row[0])

        if len(parts) > 2 and parts[:2] == ["api", "workspaces"]:
            workspace_ref(parts[2])
        elif len(parts) > 2 and parts[1] in {"runs", "jobs", "raw-datasets"}:
            identifier = parts[2]
            if parts[1] == "runs":
                object_ref("planning_runs", identifier)
            elif parts[1] == "jobs":
                object_ref("workspace_items", identifier, extra=" AND kind='job'")
            else:
                object_ref("uploads", identifier)
        query_workspace = query.get("workspace_id", [None])[0]
        body_workspace = body.get("workspace_id") if isinstance(body, dict) else None
        for value in (query_workspace, body_workspace):
            if value is not None:
                workspace_ref(value)

        nested = (
            (r"/api/workspaces/" + ID + r"/planning-inputs/(" + ID + r")", "approved_planning_inputs"),
            (r"/api/workspaces/" + ID + r"/adaptive/runs/(" + ID + r")(?:/.*)?", "planning_runs"),
            (r"/api/workspaces/" + ID + r"/workforce/schedules/(" + ID + r")(?:/.*)?", "workforce_schedules"),
            (r"/api/workspaces/" + ID + r"/workforce/snapshots/(?:roster|availability)/(" + ID + r")", "workforce_snapshots"),
            (r"/api/workspaces/" + ID + r"/workforce/(?:availability-changes|commitment-releases)/(" + ID + r")(?:/.*)?", "workforce_change_reviews"),
            (r"/api/workspaces/" + ID + r"/guided-decisions/(" + ID + r")(?:/.*)?", "guided_decisions"),
        )
        for pattern, table in nested:
            if match := re.fullmatch(pattern, path):
                object_ref(table, match[1])
        if path.startswith("/api/chat/conversations/"):
            object_ref("chat_conversations", parts[3])
        objects = {
            "dataset_id": "datasets", "raw_id": "uploads", "planning_input_id": "approved_planning_inputs",
            "source_run_id": "planning_runs", "run_id": "planning_runs", "parent_run_id": "planning_runs",
            "adaptive_run_id": "planning_runs", "workforce_schedule_id": "workforce_schedules",
            "parent_schedule_id": "workforce_schedules", "roster_id": "workforce_snapshots",
            "availability_id": "workforce_snapshots", "availability_change_id": "workforce_change_reviews",
            "release_id": "workforce_change_reviews", "conversation_id": "chat_conversations",
        }
        for field, table in objects.items():
            supplied = [value for value in (query.get(field, [None])[0], body.get(field)) if value is not None]
            if len(supplied) == 2 and supplied[0] != supplied[1]:
                raise HTTPException(404, "The selected object references disagree.")
            if supplied:
                object_ref(table, supplied[0])
        if body.get("source_id") is not None:
            kind = body.get("kind")
            if kind not in {"wage", "forecast", "absence"}:
                raise HTTPException(422, "Select the explicit kind of guided pilot review.")
            object_ref("workforce_schedules" if kind == "absence" else "approved_planning_inputs", body["source_id"])
        if len(set(references)) > 1:
            raise HTTPException(404, "The selected workspace and object references disagree.")
        return references[0] if references else None


# Explicit allowlist. Unlisted routes, including future endpoints, remain denied.
WORKSPACE_ACTIONS = {
    "GET": (r"", r"/runs", r"/planning-inputs/" + ID,
            r"/pilot-attestation", r"/adaptive/runs/" + ID + r"/approval",
            r"/workforce", r"/workforce/snapshots/(?:roster|availability)/" + ID,
            r"/workforce/templates/(?:roster|availability)",
            r"/workforce/schedules/" + ID + r"(?:/workbook)?",
            r"/workforce/(?:availability-changes|commitment-releases)/" + ID,
            r"/guided-decisions"),
    "POST": (r"/pilot-attestation", r"/planning-inputs(?:/assess)?", r"/replacement",
             r"/invalidate-candidate", r"/activate", r"/adaptive/proposals",
             r"/adaptive/runs/" + ID + r"/approval",
             r"/workforce/(?:rosters|availability)/import", r"/workforce/schedules",
             r"/workforce/schedules/" + ID + r"/approval",
             r"/workforce/(?:availability-changes|availability-change-batches|commitment-releases)",
             r"/workforce/(?:availability-changes|commitment-releases)/" + ID + r"/approval",
             r"/guided-decisions", r"/guided-decisions/" + ID + r"/(?:review|revision)"),
    "PUT": (r"/configuration",), "PATCH": (r"", r"/guided-decisions/" + ID), "DELETE": (r"",),
}
OTHER_ACTIONS = {
    "GET": (r"/api/(?:health|config/default|chat/providers|forecast/models|security/profile|workspaces)",
            r"/api/jobs/" + ID + r"(?:/(?:results|workbook))?", r"/api/runs/" + ID + r"(?:/workbook)?",
            r"/api/chat/(?:intro|conversations(?:/" + ID + r")?)"),
    "POST": (r"/api/(?:workspaces|config/inspect|datasets|jobs|chat|chat/intro)", r"/api/jobs/" + ID + r"/cancel"),
    "PATCH": (r"/api/chat/conversations/" + ID,), "DELETE": (r"/api/chat/conversations/" + ID,),
}


def permitted(method, path):
    match = re.fullmatch(r"/api/workspaces/(" + ID + r")(.*)", path)
    patterns = WORKSPACE_ACTIONS.get(method, ()) if match else OTHER_ACTIONS.get(method, ())
    value = match[2] if match else path
    return any(re.fullmatch(pattern, value) for pattern in patterns)


def no_duplicate_keys(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("Repeated JSON field names are not supported.")
        result[key] = value
    return result


class PilotBoundary:
    def __init__(self, app, profile):
        self.app, self.profile = app, profile

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http" or not enabled() or not scope["path"].startswith("/api/"):
            return await self.app(scope, receive, send)
        path, method = scope["path"], scope["method"]
        buffered = None
        control = None
        try:
            if self.profile.db.one("PRAGMA application_id")[0] != APPLICATION_ID:
                raise HTTPException(503, "Restart using a dedicated pilot database before enabling this profile.")
            if not permitted(method, path):
                raise HTTPException(403, "This operation is outside the independently verified local pilot scope.")
            query = parse_qs(scope.get("query_string", b"").decode("utf-8", "strict"), keep_blank_values=True)
            if any(len(values) != 1 for values in query.values()):
                raise HTTPException(400, "Repeated query parameters are not supported in the pilot profile.")
            content_type = dict(scope.get("headers", ())).get(b"content-type", b"").split(b";", 1)[0].strip().lower()
            body = {}
            if method in {"POST", "PUT", "PATCH", "DELETE"} and content_type == b"application/json":
                chunks = []
                while True:
                    message = await receive()
                    if message["type"] == "http.disconnect":
                        return
                    chunks.append(message.get("body", b""))
                    if not message.get("more_body"):
                        break
                buffered = b"".join(chunks)
                def reject_constant(_value):
                    raise ValueError("Nonfinite JSON values are not supported.")
                def finite_float(value):
                    number = float(value)
                    if not isfinite(number):
                        raise ValueError("Nonfinite JSON values are not supported.")
                    return number
                body = json.loads(buffered, object_pairs_hook=no_duplicate_keys, parse_constant=reject_constant,
                                  parse_float=finite_float) if buffered else {}
                if not isinstance(body, dict):
                    raise HTTPException(422, "Supply a JSON object for this operation.")
            token = scope.get("state", {}).get("session_token", "")
            workspace = self.profile.workspace_for(path, query, body)
            if workspace is None and re.fullmatch(r"/api/(?:jobs|runs)/" + ID + r"(?:/.*)?", path):
                raise HTTPException(404, "The selected pilot artifact is unavailable.")
            shell = bool(re.fullmatch(r"/api/workspaces/" + ID, path))
            attestation = path.endswith("/pilot-attestation")
            public = path in {"/api/health", "/api/security/profile", "/api/workspaces", "/api/config/default",
                              "/api/config/inspect", "/api/chat/providers", "/api/forecast/models"} and not workspace
            if not public:
                if not workspace:
                    raise HTTPException(422, "Select an authorized pilot workspace for this operation.")
                self.profile.access.require(token, workspace)
                if not shell and not attestation:
                    self.profile.require(workspace, token)
            if body.get("operational_run_id") or body.get("operational_workspace_id"):
                raise HTTPException(403, "Operational research results are outside the protected pilot scope.")
            if method == "POST" and path == "/api/jobs" and not body.get("planning_input_id"):
                raise HTTPException(422, "Pilot calculations require an explicitly approved canonical planning input.")
            if path.endswith("/workforce/schedules") and body.get("source_run_id"):
                row = self.profile.db.one("SELECT workspace_id,json_extract(manifest,'$.kind') FROM planning_runs WHERE id=?",
                                          (body["source_run_id"],))
                if not row or row[0] != workspace or row[1] not in {"basic", "adaptive"}:
                    raise HTTPException(403, "Pilot rosters require an independently verified canonical role plan.")

            delivered = False

            async def replay():
                nonlocal delivered
                if buffered is not None and not delivered:
                    delivered = True
                    return {"type": "http.request", "body": buffered, "more_body": False}
                return await receive()

            admitted = None if public or shell or attestation else require_workspace_attestation(self.profile.db, workspace)
            control = RequestControl(self.profile.db, workspace, admitted)
            with job_scope(control):
                await self.app(scope, replay if buffered is not None else receive, send)
        except HTTPException as error:
            await JSONResponse({"detail": error.detail}, status_code=error.status_code)(scope, receive, send)
        except (ValueError, UnicodeError, RecursionError):
            await JSONResponse({"detail": "The pilot request contains invalid or ambiguous structured data."}, status_code=400)(scope, receive, send)
        except PilotPolicyExpired:
            await JSONResponse({"detail": "Pilot conditions changed or expired. Review the saved operation status, renew the conditions and retry."}, status_code=428)(scope, receive, send)
        except JobTimedOut:
            await JSONResponse({"detail": "The pilot calculation timed out. No incomplete decision is eligible for approval."}, status_code=504)(scope, receive, send)
        finally:
            if control:
                control.close()


def install(app, profile):
    @app.get("/api/security/profile")
    def profile_summary():
        return {"business_pilot": enabled(), "single_user_local_only": True, "models_disabled": enabled(),
                "policy_version": POLICY_VERSION, "workflow_scope": SCOPE,
                "numerical_deadline_seconds": REQUEST_SECONDS,
                "unsupported": ["shared deployment", "external inference", "operational/research approvals",
                                "multi-policy/frontier calculations", "generic file attachments and raw mappings"]}

    @app.get("/api/workspaces/{workspace}/pilot-attestation")
    def status(workspace: str, http: Request):
        return profile.status(workspace, actor(http))

    @app.post("/api/workspaces/{workspace}/pilot-attestation")
    def attest(workspace: str, payload: PilotAttestation, http: Request):
        return profile.attest(workspace, actor(http), payload)
