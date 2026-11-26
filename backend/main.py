"""Local API for the audited planning workflow."""
from __future__ import annotations

import json
import hashlib
import csv
import io
import logging
import tempfile
import math
from datetime import date
import sys
from pathlib import Path
from uuid import uuid4
from zipfile import BadZipFile

import pandas as pd
from openpyxl import Workbook
from fastapi import FastAPI, File, HTTPException, Request, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import Response
from pydantic import BaseModel, Field

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from backend.pilot_profile import PilotBoundary, PilotPolicyExpired, PilotProfile, enabled as pilot_enabled, install as install_pilot, preflight_database, validate_configuration as validate_pilot_configuration
_NEW_PILOT_DATABASE = preflight_database()
from forecast_baseline import validate_demand
from forecast_candidates import MODELS, default_models, validate_parameters
from demand_builder import build_demand, combine_date_and_time, detect_datetime_format, parse_datetime, FORMAT_OPTIONS
from planning_engine.workflow import run_planning_workflow, solver_config
from planning_scenarios import scenario_summary
from planning_calendar import outside_operating_hours
from coverage_rules import load_role_config, compile_requirements, compile_fixed_coverage
from staffing_optimizer import ShiftConstraints, StaffingInfeasible
from tabular_input import read_upload_isolated as read_upload
from workbook_text import append_values
from backend.canonical_inputs import PlanningInputs, PlanningInputRequest
from backend.operating_periods import install as install_operating_periods
from backend.planning_runs import BasicPlanning, DurableRunStore, effective_settings, fingerprint
from backend.session_access import SessionAccess, actor
from backend.persistence import store, encode
from backend.local_security import LocalSecurity
from backend.job_control import JobControls
from backend.job_executor import BoundedExecutor
from backend.audit_trail import install_audit
from job_cancellation import JobCancelled, JobTimedOut, check_cancelled, job_scope

app = FastAPI(title="Workforce Planning API", docs_url=None, redoc_url=None, openapi_url=None)
app.add_middleware(CORSMiddleware, allow_origins=["http://localhost:5173", "http://127.0.0.1:5173"], allow_methods=["*"], allow_headers=["*"], allow_credentials=True)
access = SessionAccess(store)
pilot = PilotProfile(store, access)
pilot.initialize(_NEW_PILOT_DATABASE)
app.add_middleware(PilotBoundary, profile=pilot)
app.middleware("http")(access.middleware)
app.add_middleware(LocalSecurity, database_path=store.path)
install_audit(app, store)
runs = DurableRunStore(store)
planner = BasicPlanning(runs)
planning_inputs = PlanningInputs(store, lambda config, source: preparation_fingerprint(config, source))
executor = BoundedExecutor(max_workers=1, capacity=4)
job_controls = JobControls(store)
store.interrupt_jobs()
logger = logging.getLogger(__name__)


class PlanRequest(BaseModel):
    workspace_id: str
    dataset_id: str | None = None
    revision: int | None = None
    config: dict | None = None
    settings: dict | None = None
    planning_input_id: str | None = None


class PlanningInputApproval(PlanningInputRequest):
    reviewed_fingerprint: str = Field(pattern=r"^[a-f0-9]{64}$")


class JobStatus(BaseModel):
    id: str
    status: str
    stage: str
    error: str | None = None
    infeasibility: dict | None = None
    cancellation_supported: bool = True


class MappingRequest(BaseModel):
    raw_id: str
    workspace_id: str
    config: dict
    timestamp_column: str
    time_column: str | None = None
    location_column: str | None = None
    quantity_column: str | None = None
    default_location: str = "main_location"
    datetime_format: str = "Auto-detect mixed formats"
    day_first: bool = False
    date_order_confirmed: bool = False
    candidate_revision: int | None = None


def records(frame: pd.DataFrame) -> list[dict]:
    return json.loads(frame.to_json(orient="records", date_format="iso"))


def preparation_fingerprint(config: dict, source: str) -> str:
    keys = ["bucket_minutes"]
    if source == "raw":
        keys += ["operating_hours", "closed_weekdays", "closed_dates", "closed_date_ranges", "special_operating_hours", "location_overrides"]
    values = {key: config.get(key) for key in keys}
    # Coverage-rule overrides do not affect demand preparation.
    if source == "raw" and isinstance(values.get("location_overrides"), dict):
        values["location_overrides"] = {location: {k: v for k, v in override.items() if k != "coverage_rules"}
                                        for location, override in values["location_overrides"].items()}
    return hashlib.sha256(json.dumps(values, sort_keys=True, default=str).encode()).hexdigest()


def rejected_rows(raw: pd.DataFrame, request: MappingRequest) -> list[dict]:
    """Describe the same invalid-row mask used by build_demand; never change it."""
    timestamps = raw[request.timestamp_column] if not request.time_column else combine_date_and_time(raw[request.timestamp_column], raw[request.time_column])
    invalid_time = parse_datetime(timestamps, request.datetime_format, request.day_first).isna()
    invalid_location = raw[request.location_column].fillna("").astype(str).str.strip().eq("") if request.location_column else pd.Series(False, index=raw.index)
    quantity = pd.to_numeric(raw[request.quantity_column], errors="coerce") if request.quantity_column else None
    invalid_quantity = ~quantity.map(math.isfinite) | quantity.lt(0) if quantity is not None else pd.Series(False, index=raw.index)
    invalid = invalid_time | invalid_location | invalid_quantity
    result = []
    for position in invalid.to_numpy().nonzero()[0]:
        reasons = []
        if invalid_time.iloc[position]:
            reasons.append({"column": request.timestamp_column, "value": str(timestamps.iloc[position]), "reason": "Invalid date or time"})
        if invalid_location.iloc[position]:
            reasons.append({"column": request.location_column, "value": str(raw[request.location_column].iloc[position]), "reason": "Missing location"})
        if invalid_quantity.iloc[position]:
            reasons.append({"column": request.quantity_column, "value": str(raw[request.quantity_column].iloc[position]), "reason": "Quantity must be a nonnegative number"})
        result.append({"record_number": int(position) + 1, "reasons": reasons})
    return result


class WorkspaceAction(BaseModel):
    dataset_id: str | None = None
    config: dict
    expected_config_version: int | None = None


class MappingProfile(BaseModel):
    version: int = 1
    name: str
    mapping: dict[str, str | None]
    dateFormat: str = "Auto-detect mixed formats"
    dayFirst: bool = False


class MappingUpdate(BaseModel):
    revision: int
    profile: MappingProfile


def validate_profile(profile: MappingProfile):
    if profile.version != 1 or not profile.name.strip() or not profile.mapping.get("timestamp_column"):
        raise HTTPException(422, "A version 1 mapping, name and timestamp column are required.")
    if profile.dateFormat not in FORMAT_OPTIONS:
        raise HTTPException(422, "Unsupported date format.")


@app.post("/api/mappings", status_code=201)
def create_mapping(profile: MappingProfile, http: Request):
    validate_profile(profile)
    identifier = uuid4().hex
    entry = {"id": identifier, "revision": 1, "profile": profile.model_dump()}
    with store.transaction() as db:
        db.execute("INSERT INTO mapping_profiles VALUES(?,?,?)", (identifier, actor(http), encode(entry)))
    return entry


@app.get("/api/mappings/{identifier}")
def get_mapping(identifier: str, http: Request):
    row = store.one("SELECT entry FROM mapping_profiles WHERE id=? AND owner=?", (identifier, actor(http)))
    if not row:
        raise HTTPException(404, "Saved mapping not found; import its JSON file.")
    return json.loads(row["entry"])


@app.put("/api/mappings/{identifier}")
def update_mapping(identifier: str, update: MappingUpdate, http: Request):
    validate_profile(update.profile)
    with store.transaction() as db:
        entry = get_mapping(identifier, http)
        if update.revision != entry["revision"]:
            raise HTTPException(409, "Mapping changed in another session. Reload the saved version before editing.")
        entry = {"id": identifier, "revision": entry["revision"] + 1, "profile": update.profile.model_dump()}
        db.execute("UPDATE mapping_profiles SET entry=? WHERE id=? AND owner=?", (encode(entry), identifier, actor(http)))
    return entry


def owned_upload(raw_id, workspace_id):
    info = store.raw_info(raw_id)
    if not info or info["workspace_id"] != workspace_id:
        raise HTTPException(404, "Raw dataset not found; upload it again.")
    return info


@app.post("/api/mappings/{identifier}/check")
def check_mapping(identifier: str, raw_id: str, workspace_id: str, http: Request):
    access.require(actor(http), workspace_id)
    with store.transaction(write=False):
        entry = get_mapping(identifier, http)
        owned_upload(raw_id, workspace_id)
        raw = store.raw(raw_id)
        if raw is None:
            raise HTTPException(404, "Source dataset not found.")
        columns = set(raw.columns)
        mapping = entry["profile"]["mapping"]
    missing = [value for key, value in mapping.items() if key in {"timestamp_column", "time_column", "location_column", "quantity_column"} and value and value not in columns]
    return {"compatible": not missing, "missing_columns": missing, "match_type": "exact"}


class WorkspaceName(BaseModel):
    name: str


def validated_name(name):
    if not name.strip() or len(name.strip()) > 120:
        raise HTTPException(422, "Use a workspace name from 1 to 120 characters.")
    return name.strip()


@app.post("/api/workspaces")
def create_workspace(http: Request, payload: WorkspaceName | None = None):
    identifier = uuid4().hex
    state = dict(active=None, revision=0, candidate_revision=0, source_generation=0, replacement_pending=False)
    with store.transaction() as db:
        name = validated_name(payload.name) if payload else "My workspace"
        db.execute("INSERT INTO workspaces VALUES(?,?,?)", (identifier, name, encode(state)))
        access.add(actor(http), identifier)
    return {"id": identifier, "name": name, **state}


@app.get("/api/workspaces")
def list_workspaces(http: Request):
    with store.transaction(write=False) as db:
        rows = db.execute("SELECT w.id,name,state FROM workspaces w JOIN grants g ON g.workspace_id=w.id "
                          "WHERE g.session_id=? ORDER BY w.rowid", (actor(http),))
        return {"workspaces": [{"id": row["id"], "name": row["name"], **json.loads(row["state"])} for row in rows]}


@app.get("/api/workspaces/{identifier}")
def workspace_detail(identifier: str, http: Request):
    with store.transaction(write=False):
        access.require(actor(http), identifier)
        row = store.one("SELECT name,state FROM workspaces WHERE id=?", (identifier,))
        state = json.loads(row["state"])
        version, config = store.config(identifier)
        metadata = store.metadata(state["active"])
        dataset = None
        if metadata:
            dataset = {"id": state["active"], "source_kind": metadata["source"],
                       "source_fingerprint": metadata["input_sha256"], **metadata["description"]}
        approved = planning_inputs.latest(identifier)
        if pilot_enabled() and not pilot.status(identifier, actor(http))["active"]:
            return {"id": identifier, "name": row["name"], "active": None, "revision": state["revision"],
                    "candidate_revision": state["candidate_revision"], "source_generation": state["source_generation"],
                    "replacement_pending": False, "config_version": 0, "config": None, "dataset": None, "planning_input": None}
        return {"id": identifier, "name": row["name"], **state, "config_version": version, "config": config, "dataset": dataset,
                "planning_input": input_reference(approved) if approved else None}


@app.post("/api/workspaces/{identifier}/planning-inputs/assess")
def assess_planning_input(identifier: str, payload: PlanningInputRequest, http: Request):
    with store.transaction(write=False):
        access.require(actor(http), identifier)
        return planning_inputs.assess(identifier, payload)


@app.post("/api/workspaces/{identifier}/planning-inputs", status_code=201)
def approve_planning_input(identifier: str, payload: PlanningInputApproval, http: Request):
    token = actor(http)
    access.require(token, identifier)
    request = PlanningInputRequest.model_validate(payload.model_dump(exclude={"reviewed_fingerprint"}))
    return planning_inputs.approve(identifier, request, payload.reviewed_fingerprint,
                                   authorize=lambda: access.require(token, identifier))


@app.get("/api/workspaces/{identifier}/planning-inputs/{input_id}")
def get_planning_input(identifier: str, input_id: str, http: Request):
    with store.transaction(write=False):
        access.require(actor(http), identifier)
        return planning_inputs.get(identifier, input_id)


@app.patch("/api/workspaces/{identifier}")
def rename_workspace(identifier: str, payload: WorkspaceName, http: Request):
    with store.transaction() as db:
        access.require(actor(http), identifier)
        name = validated_name(payload.name)
        db.execute("UPDATE workspaces SET name=? WHERE id=?", (name, identifier))
    return {"id": identifier, "name": name}


@app.delete("/api/workspaces/{identifier}", status_code=204)
def delete_workspace(identifier: str, http: Request):
    with store.transaction() as db:
        access.require(actor(http), identifier)
        job_controls.cancel_workspace(identifier)
        db.execute("DELETE FROM workspaces WHERE id=?", (identifier,))
    return Response(status_code=204)


@app.get("/api/workspaces/{identifier}/runs")
def workspace_runs(identifier: str, http: Request):
    with store.transaction(write=False) as db:
        access.require(actor(http), identifier)
        rows = db.execute("SELECT id, json_extract(manifest,'$.kind') kind, json_extract(manifest,'$.created_at') created_at, "
                          "json_extract(manifest,'$.scope') scope, json_extract(manifest,'$.parent_run_id') parent_run_id "
                          ", json_extract(manifest,'$.planning_input.id') planning_input_id "
                          "FROM planning_runs WHERE workspace_id=? ORDER BY rowid DESC", (identifier,))
        return {"runs": [{**row, "scope": json.loads(row["scope"])} for row in rows]}


class WorkspaceConfig(BaseModel):
    config: dict
    expected_version: int


@app.put("/api/workspaces/{identifier}/configuration")
def save_workspace_configuration(identifier: str, payload: WorkspaceConfig, http: Request):
    with store.transaction():
        access.require(actor(http), identifier)
        if payload.expected_version != store.config(identifier)[0]:
            raise HTTPException(409, "Configuration changed. Reload before editing.")
        inspect_config(ConfigImport(config=payload.config))
        version = store.save_config(identifier, "basic", payload.config)
    return {"config": payload.config, "config_version": version}


class WorkspaceClaim(BaseModel):
    workspace_id: str
    code: str


@app.post("/api/workspaces/{identifier}/access-transfer")
def create_transfer(identifier: str, http: Request):
    return {"code": access.create_transfer(actor(http), identifier)}


@app.post("/api/workspace-access/claim")
def claim_transfer(claim: WorkspaceClaim, http: Request):
    access.claim(actor(http), claim.workspace_id, claim.code)
    return {"workspace_id": claim.workspace_id}


@app.post("/api/workspaces/{identifier}/replacement")
def begin_replacement(identifier: str, http: Request):
    access.require(actor(http), identifier)
    return replace_dataset(identifier)


def workspace_state(identifier):
    workspace = store.workspace(identifier)
    if workspace is None:
        raise HTTPException(404, "Workspace not found; reload the application.")
    return workspace


def replace_dataset(identifier: str):
    with store.transaction():
        workspace = workspace_state(identifier)
        workspace["replacement_pending"] = True
        workspace["revision"] += 1
        workspace["candidate_revision"] += 1
        workspace["source_generation"] += 1
        store.save_workspace(identifier, workspace)
        return dict(workspace)


@app.post("/api/workspaces/{identifier}/invalidate-candidate")
def invalidate_candidate(identifier: str, http: Request):
    with store.transaction():
        access.require(actor(http), identifier)
        workspace = workspace_state(identifier)
        workspace["candidate_revision"] += 1
        store.save_workspace(identifier, workspace)
        return {"candidate_revision": workspace["candidate_revision"]}


@app.post("/api/workspaces/{identifier}/activate")
def activate_dataset(identifier: str, action: WorkspaceAction, http: Request):
    with store.transaction():
        access.require(actor(http), identifier)
        workspace = workspace_state(identifier)
        if action.expected_config_version is not None and action.expected_config_version != store.config(identifier)[0]:
            raise HTTPException(409, "Configuration changed. Reload before activating this dataset.")
        metadata = store.metadata(action.dataset_id)
        if not metadata or metadata["workspace_id"] != identifier:
            raise HTTPException(404, "Validated dataset not found.")
        if action.dataset_id != workspace["active"] and metadata["candidate_revision"] != workspace["candidate_revision"]:
            raise HTTPException(409, "Candidate settings changed; validate the dataset again.")
        if metadata["fingerprint"] != preparation_fingerprint(action.config, metadata["source"]):
            raise HTTPException(409, "Dataset preparation settings changed; validate again.")
        inspect_config(ConfigImport(config=action.config))
        workspace.update(active=action.dataset_id, replacement_pending=False, revision=workspace["revision"] + 1)
        store.save_workspace(identifier, workspace)
        version = store.save_config(identifier, "basic", action.config)
        return {**workspace, "config_version": version}


@app.get("/api/health")
def health():
    return {"status": "ok"}


@app.get("/api/forecast/models")
def forecast_models(http: Request, dataset_id: str | None = None):
    with store.transaction(write=False):
        metadata = store.metadata(dataset_id) if dataset_id else None
        training = store.dataset(dataset_id) if metadata and access.allows(actor(http), metadata["workspace_id"]) else None
    if dataset_id and training is None:
        raise HTTPException(404, "Unknown demand dataset.")
    return [candidate.describe(key, training) for key, candidate in MODELS.items()]


@app.get("/api/config/default")
def default_config():
    config = json.loads((ROOT / "configs" / "coffee_shop_demo.json").read_text(encoding="utf-8"))
    if pilot_enabled():
        config.setdefault("backtest_settings", {}).update(models=["seasonal_median"], folds=1, forecast_days=7)
    return config


class ConfigImport(BaseModel):
    config: dict


def check_calendar(settings, bucket):
    def date_key(value):
        day = date.fromisoformat(value)
        if day.isoformat() != value:
            raise ValueError(f"Use YYYY-MM-DD for calendar date {value}.")

    def window(value):
        start, end = (pd.Timedelta(part + ":00") for part in value.split("-"))
        if not pd.Timedelta(0) <= start < end <= pd.Timedelta(days=1):
            raise ValueError(f"Invalid operating window {value}.")
        width = pd.Timedelta(minutes=bucket)
        if start % width or end % width:
            raise ValueError(f"Operating window {value} must align to the demand interval.")

    if "operating_hours" in settings:
        hours = settings["operating_hours"]
        for weekday in range(7):
            window(hours[str(weekday)])
    for key in ("closed_weekdays", "closed_dates", "closed_date_ranges"):
        if key in settings and not isinstance(settings[key], list):
            raise ValueError(f"{key} must be a list.")
    for weekday in settings.get("closed_weekdays", []):
        if str(weekday) not in {"0", "1", "2", "3", "4", "5", "6"}:
            raise ValueError(f"Invalid closed weekday {weekday}.")
    for day in settings.get("closed_dates", []):
        date_key(day)
    for period in settings.get("closed_date_ranges", []):
        if date.fromisoformat(period["start"]) > date.fromisoformat(period["end"]):
            raise ValueError("The last closed date precedes the first closed date.")
    for day, hours in settings.get("special_operating_hours", {}).items():
        date_key(day)
        window(hours)


@app.post("/api/config/inspect")
def inspect_config(payload: ConfigImport):
    """Validate engine-facing settings without replacing or normalizing the source document."""
    source = payload.config
    validate_pilot_configuration(source)
    try:
        effective = solver_config(source)
        bucket = effective["bucket_minutes"]
        if type(bucket) is not int or bucket <= 0 or 60 % bucket:
            raise ValueError("The bucket size must be a positive whole divisor of 60 minutes.")
        if not isinstance(effective.get("operating_hours"), dict):
            raise ValueError("Provide operating hours for all seven weekdays.")
        check_calendar(effective, bucket)
        settings = effective.get("backtest_settings", {})
        if not isinstance(settings, dict):
            raise ValueError("Forecast settings must be an object.")
        for key in ("folds", "training_days", "forecast_days", "evaluation_horizon_days"):
            if key in settings and (type(settings[key]) is not int or settings[key] < 1):
                raise ValueError(f"{key} must be a positive whole number.")
        validate_parameters(settings.get("model_parameters", {}))
        models = settings.get("models", default_models())
        if not isinstance(models, list) or not models or any(model not in MODELS for model in models):
            raise ValueError("Select at least one supported forecasting method.")
        if settings.get("metric", "wape") not in ("wape", "mae") or settings.get("confidence_label", "Typical") not in ("Typical", "Cautious", "Conservative"):
            raise ValueError("Unknown forecast metric or planning protection level.")
        overrides = effective.get("location_overrides", {})
        if not isinstance(overrides, dict):
            raise ValueError("Location overrides must be an object.")
        for location, override in overrides.items():
            if not isinstance(override, dict):
                raise ValueError(f"Location '{location}' settings must be an object.")
            check_calendar(override, bucket)
            if "coverage_rules" in override and (not isinstance(override["coverage_rules"], list) or not override["coverage_rules"]):
                raise ValueError(f"Location '{location}' needs at least one coverage rule.")
        roles = effective["roles"]
        labels = [role["role_id"] for role in roles]
        if any(not isinstance(label, str) or not label.strip() or label.strip() != label for label in labels):
            raise ValueError("Role IDs must be nonempty with no surrounding spaces.")
        if len(set(labels)) != len(labels):
            raise ValueError("Each role ID must be unique.")
        for role in roles:
            cap = role.get("maximum_headcount")
            if cap is not None and (type(cap) is not int or cap < 0):
                raise ValueError("Role caps must be nonnegative whole numbers.")
            wage = role.get("hourly_cost")
            if isinstance(wage, bool) or not isinstance(wage, (int, float)) or not math.isfinite(wage) or wage < 0:
                raise ValueError("Role hourly costs must be finite nonnegative numbers.")
        fixed_windows = effective.get("fixed_coverage_windows", [])
        coverage = [effective["coverage_rules"], *(override["coverage_rules"] for override in overrides.values()
                                                   if "coverage_rules" in override), fixed_windows]
        for ruleset in coverage:
            for rule in ruleset:
                minimum = rule.get("minimum_headcount")
                if minimum is not None and (type(minimum) is not int or minimum < 0):
                    raise ValueError("Minimum staffing must be a nonnegative whole number.")
        shift = effective.get("shift_constraints", {})
        for key in ("start_increment_minutes", "pre_shift_buffer_minutes", "post_shift_buffer_minutes"):
            if key in shift and type(shift[key]) is not int:
                raise ValueError("Start increments and buffers must use whole minutes.")
        ShiftConstraints(bucket_minutes=bucket, minimum_hours=float(shift.get("minimum_hours", 2)),
                         maximum_hours=float(shift.get("maximum_hours", 8)),
                         start_increment_minutes=int(shift.get("start_increment_minutes", bucket)),
                         pre_shift_buffer_minutes=int(shift.get("pre_shift_buffer_minutes", 0)),
                         post_shift_buffer_minutes=int(shift.get("post_shift_buffer_minutes", 0))).validate()
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "config.json"
            path.write_text(json.dumps(effective), encoding="utf-8")
            roles, rules = load_role_config(path)
        forecast = pd.DataFrame([{"location_id": location, "bucket_start": pd.Timestamp("2026-01-05"), "prediction": 0.0}
                                 for location in {"validation", *map(str, overrides)}])
        compile_requirements(forecast, roles, rules, effective.get("location_overrides"), fixed_windows=fixed_windows)
        compile_fixed_coverage(forecast, fixed_windows, roles, bucket_minutes=bucket)
    except (ValueError, TypeError, KeyError, AttributeError) as exc:
        raise HTTPException(422, f"Invalid configuration: {exc}") from exc
    return {"config": source, "effective_roles": effective["roles"], "effective_rules": effective["coverage_rules"],
            "legacy_role_definitions": isinstance(source.get("role_definitions"), dict)}


@app.post("/api/raw-datasets")
def upload_raw(workspace_id: str, http: Request, file: UploadFile = File(...), sheet: str | None = None):
    access.require(actor(http), workspace_id)
    previous_generation = workspace_state(workspace_id)["source_generation"]
    if Path(file.filename or "").suffix.lower() not in {".csv", ".xlsx"}:
        raise HTTPException(400, "Choose a CSV or XLSX file.")
    content = file.file.read(25 * 1024 * 1024 + 1)
    if len(content) > 25 * 1024 * 1024:
        raise HTTPException(413, "File exceeds the 25 MB limit.")
    try:
        raw, _, selected_sheet = read_upload(file.filename, content, dtype=str, sheet=sheet, content_type=file.content_type)
        if raw.empty:
            raise ValueError("The file contains no rows.")
    except BadZipFile as exc:
        raise HTTPException(422, "Invalid Excel workbook. Open the file and export it again as XLSX or CSV.") from exc
    except (ValueError, KeyError) as exc:
        raise HTTPException(422, str(exc)) from exc
    identifier = uuid4().hex
    with store.transaction():
        access.require(actor(http), workspace_id)
        if workspace_state(workspace_id)["source_generation"] != previous_generation:
            raise HTTPException(409, "A newer import superseded this file.")
        replacement = replace_dataset(workspace_id)
        store.save_upload(identifier, workspace_id, replacement["source_generation"], file.filename,
                          selected_sheet, content, raw)
    return {"id": identifier, "columns": list(raw.columns), "rows": len(raw), "preview": records(raw.head(20)), "candidate_revision": replacement["candidate_revision"]}


@app.post("/api/datasets/map")
def map_dataset(request: MappingRequest, http: Request):
    access.require(actor(http), request.workspace_id)
    with store.transaction(write=False):
        info = owned_upload(request.raw_id, request.workspace_id)
        raw = store.raw(request.raw_id)
        workspace = workspace_state(request.workspace_id)
        if request.candidate_revision != workspace["candidate_revision"] or info["generation"] != workspace["source_generation"]:
            raise HTTPException(409, "Candidate settings changed; validate the dataset again.")
    if raw is None:
        raise HTTPException(404, "Raw dataset not found; upload it again.")
    try:
        values = raw[request.timestamp_column] if not request.time_column else combine_date_and_time(raw[request.timestamp_column], raw[request.time_column])
        detected, ambiguous = detect_datetime_format(values)
        if ambiguous and not request.date_order_confirmed:
            raise ValueError("Ambiguous slash dates: confirm the date order before preparing demand.")
        if not ambiguous and request.datetime_format == "Auto-detect mixed formats":
            request = request.model_copy(update={"datetime_format": detected})
        result = build_demand(raw, request.timestamp_column, int(request.config["bucket_minutes"]), request.config,
                              request.location_column, request.quantity_column, request.default_location,
                              request.datetime_format, request.day_first, request.time_column)
        rejected = rejected_rows(raw, request)
        if len(rejected) != result["invalid_rows"]:
            raise RuntimeError("Import diagnostics do not match the engine's rejected row count.")
        with store.transaction():
            if workspace_state(request.workspace_id)["candidate_revision"] != request.candidate_revision:
                raise HTTPException(409, "Candidate settings changed during validation.")
            store.put_item(request.workspace_id, "rejections", f"{request.raw_id}:{request.candidate_revision}", rejected)
        if not result["issues"].empty:
            return {"id": None, "issues": records(result["issues"].head(100)), "invalid_rows": result["invalid_rows"],
                    "total_rows": len(raw), "accepted_rows": len(raw) - len(rejected), "rejected_preview": rejected[:100]}
        demand = validate_demand(result["demand"], int(request.config["bucket_minutes"]))
    except (ValueError, KeyError, TypeError) as exc:
        raise HTTPException(422, str(exc)) from exc
    identifier = uuid4().hex
    with store.transaction():
        if workspace_state(request.workspace_id)["candidate_revision"] != request.candidate_revision:
            raise HTTPException(409, "Candidate settings changed during validation.")
        description = dataset_description(demand, info["filename"], info["sheet"])
        metadata = {"source": "raw", "workspace_id": request.workspace_id, "candidate_revision": request.candidate_revision,
                    "fingerprint": preparation_fingerprint(request.config, "raw"), "content_fingerprint": fingerprint(demand),
                    "mapping": request.model_dump(), "input_sha256": info["sha256"], "description": description}
        store.save_dataset(identifier, request.raw_id, metadata, demand)
    return {"id": identifier, "rows": len(demand), "locations": sorted(demand.location_id.unique().tolist()),
            "preview": records(demand.head(20)), "issues": [], "invalid_rows": result["invalid_rows"],
            "total_rows": len(raw), "accepted_rows": len(raw) - len(rejected), "rejected_preview": rejected[:100],
            "filename": info["filename"], "sheet": info["sheet"], "source_fingerprint": info["sha256"], "source_kind": "raw"}


def report_rows(raw_id: str, workspace_id: str, candidate_revision: int, reason: str, search: str) -> list[dict]:
    with store.transaction(write=False):
        owned_upload(raw_id, workspace_id)
        if workspace_state(workspace_id)["candidate_revision"] != candidate_revision:
            raise HTTPException(409, "Import report is stale; validate again.")
        report = store.item(workspace_id, "rejections", f"{raw_id}:{candidate_revision}")
        if report is None:
            raise HTTPException(404, "Import report not found.")
    query = search.casefold().strip()
    rows = [{"record_number": row["record_number"], "column": item["column"], "value": item["value"],
             "reason": item["reason"], "category": "excluded", "blocking": False}
            for row in report for item in row["reasons"]]
    return [row for row in rows if (not reason or row["reason"] == reason) and
            (not query or query in " ".join(str(v) for v in row.values()).casefold())]


@app.get("/api/raw-datasets/{raw_id}/rejections")
def get_rejections(raw_id: str, workspace_id: str, candidate_revision: int, http: Request, reason: str = "", search: str = "", page: int = 1, page_size: int = 50):
    if page < 1 or not 1 <= page_size <= 100:
        raise HTTPException(422, "Page must be positive and page size must be between 1 and 100.")
    access.require(actor(http), workspace_id)
    rows = report_rows(raw_id, workspace_id, candidate_revision, reason, search)
    return {"total": len(rows), "page": page, "page_size": page_size, "items": rows[(page-1)*page_size:page*page_size]}


@app.get("/api/raw-datasets/{raw_id}/rejections.csv")
def download_rejections(raw_id: str, workspace_id: str, candidate_revision: int, http: Request):
    access.require(actor(http), workspace_id)
    rows = report_rows(raw_id, workspace_id, candidate_revision, "", "")
    output = io.StringIO(newline="")
    writer = csv.DictWriter(output, fieldnames=["record_number", "column", "value", "reason", "category", "blocking"])
    writer.writeheader()
    for row in rows:
        safe = dict(row)
        for key in ("column", "value"):
            value = str(safe[key])
            if value.lstrip().startswith(("=", "+", "-", "@")):
                safe[key] = "'" + value
        writer.writerow(safe)
    return Response(output.getvalue(), media_type="text/csv", headers={"Content-Disposition": 'attachment; filename="rejected_records.csv"'})


@app.get("/api/raw-datasets/{raw_id}/rejections.xlsx")
def download_rejections_workbook(raw_id: str, workspace_id: str, candidate_revision: int, http: Request):
    access.require(actor(http), workspace_id)
    rows = report_rows(raw_id, workspace_id, candidate_revision, "", "")
    book = Workbook(write_only=True)
    sheet = book.create_sheet("Rejected records")
    columns = ("record_number", "column", "value", "reason", "category", "blocking")
    append_values(sheet, columns)
    for row in rows:
        append_values(sheet, (row[name] for name in columns))
    output = io.BytesIO()
    book.save(output)
    return Response(output.getvalue(), media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                    headers={"Content-Disposition": 'attachment; filename="rejected_records.xlsx"'})


@app.post("/api/datasets/date-preview")
def date_preview(request: MappingRequest, http: Request):
    access.require(actor(http), request.workspace_id)
    with store.transaction(write=False):
        info = owned_upload(request.raw_id, request.workspace_id)
        raw = store.raw(request.raw_id)
        workspace = workspace_state(request.workspace_id)
    if raw is None or info["generation"] != workspace["source_generation"]:
        raise HTTPException(404, "Raw dataset not found; upload it again.")
    try:
        values = raw[request.timestamp_column] if not request.time_column else combine_date_and_time(raw[request.timestamp_column], raw[request.time_column])
        detected, ambiguous = detect_datetime_format(values)
        selected = detected if not ambiguous and request.datetime_format == "Auto-detect mixed formats" else request.datetime_format
        parsed = parse_datetime(values.head(5), selected, request.day_first)
        return {"detected_format": detected, "ambiguous": ambiguous, "formats": list(FORMAT_OPTIONS),
                "preview": [{"source": str(source), "parsed": None if pd.isna(value) else str(value)}
                            for source, value in zip(values.head(5), parsed)]}
    except (ValueError, KeyError, TypeError) as exc:
        raise HTTPException(422, str(exc)) from exc


def dataset_description(demand, filename, sheet):
    return {"rows": len(demand), "locations": sorted(demand.location_id.unique().tolist()),
            "preview": records(demand.head(20)), "filename": filename, "sheet": sheet}


@app.post("/api/datasets")
def upload(workspace_id: str, http: Request, file: UploadFile = File(...), bucket_minutes: int = 30, sheet: str | None = None):
    access.require(actor(http), workspace_id)
    previous_revision = workspace_state(workspace_id)["candidate_revision"]
    if Path(file.filename or "").suffix.lower() not in {".csv", ".xlsx"}:
        raise HTTPException(400, "Choose a CSV or XLSX file.")
    content = file.file.read(25 * 1024 * 1024 + 1)
    if len(content) > 25 * 1024 * 1024:
        raise HTTPException(413, "File exceeds the 25 MB limit.")
    try:
        uploaded, worksheets, selected_sheet = read_upload(file.filename, content, dtype={"location_id": "string"}, sheet=sheet,
                                                 content_type=file.content_type)
        if pilot_enabled() and (set(uploaded.columns) != {"location_id", "bucket_start", "demand_units"} or len(worksheets) > 1):
            raise ValueError("Pilot demand imports require one worksheet and exactly location_id, bucket_start and demand_units.")
        demand = validate_demand(uploaded, bucket_minutes)
        if pilot_enabled() and (len(demand) > 10_000 or demand.location_id.nunique() > 2):
            raise ValueError("Pilot demand is limited to 10,000 observations across at most two sites.")
    except BadZipFile as exc:
        raise HTTPException(422, "Invalid Excel workbook. Open the file and export it again as XLSX or CSV.") from exc
    except (ValueError, KeyError) as exc:
        raise HTTPException(422, str(exc)) from exc
    identifier = uuid4().hex
    with store.transaction():
        access.require(actor(http), workspace_id)
        if workspace_state(workspace_id)["candidate_revision"] != previous_revision:
            raise HTTPException(409, "A newer import or settings change superseded this candidate.")
        replacement = replace_dataset(workspace_id)
        store.save_upload(identifier, workspace_id, replacement["source_generation"], file.filename, selected_sheet, content)
        info = store.raw_info(identifier)
        description = dataset_description(demand, info["filename"], selected_sheet)
        metadata = {"source": "canonical", "workspace_id": workspace_id, "candidate_revision": replacement["candidate_revision"],
                    "fingerprint": preparation_fingerprint({"bucket_minutes": bucket_minutes}, "canonical"),
                    "content_fingerprint": fingerprint(demand), "input_sha256": info["sha256"], "description": description}
        store.save_dataset(identifier, identifier, metadata, demand)
    return {"id": identifier, "source_kind": "canonical", "source_fingerprint": info["sha256"], **description}


def active_input(dataset_id, workspace_id, revision, config, session_token):
    with store.transaction(write=False):
        access.require(session_token, workspace_id)
        metadata = store.metadata(dataset_id)
        if metadata is None or metadata["workspace_id"] != workspace_id:
            raise HTTPException(404, "Dataset not found; upload it again.")
        workspace = workspace_state(workspace_id)
        if workspace["active"] != dataset_id or workspace["revision"] != revision or workspace["replacement_pending"]:
            raise HTTPException(409, "Confirm the active dataset before planning.")
        if metadata["fingerprint"] != preparation_fingerprint(config, metadata["source"]):
            raise HTTPException(409, "Dataset preparation settings changed; rebuild or revalidate the dataset.")
        return store.dataset(dataset_id), metadata["content_fingerprint"]


def validate_inputs(demand, config, settings):
    inspect_config(ConfigImport(config=config))
    for model in settings["models"]:
        reason = MODELS[model].ineligible_reason(demand)
        if reason:
            raise HTTPException(422, f"{MODELS[model].label}: {reason}")
    if not outside_operating_hours(demand, config).empty:
        raise HTTPException(422, "Historical demand includes intervals outside the configured operating hours.")


def authorize_chat(workspace_id, dataset_id, revision, config, session_token):
    access.require(session_token, workspace_id)
    if not isinstance(config, dict):
        raise HTTPException(422, "Set up the business configuration before asking about uploaded demand.")
    inspect_config(ConfigImport(config=config))
    demand, _ = active_input(dataset_id, workspace_id, revision, config, session_token)
    return demand


def input_reference(record):
    return {"id": record["id"], "version": record["version"], "fingerprint": record["fingerprint"],
            "dataset_id": record["dataset_id"], "dataset_revision": record["dataset_revision"],
            "configuration_version": record["configuration_version"], "forecast_days": record["settings"]["forecast_days"],
            "timezone": record["timezone"], "demand_units": record["demand_units"]}


def selected_input(workspace_id, identifier, token):
    if not workspace_id:
        if identifier:
            raise HTTPException(422, "Select the workspace for this approved planning input.")
        return None
    with store.transaction(write=False):
        access.require(token, workspace_id)
        if identifier:
            return planning_inputs.resolve(workspace_id, identifier)
        if planning_inputs.latest(workspace_id):
            raise HTTPException(409, "Select the current approved planning input before calculating.")
    return None


def guard_input(workspace_id, identifier, token):
    access.require(token, workspace_id)
    planning_inputs.require_current(workspace_id, identifier)


def read_run(identifier, token):
    with store.transaction(write=False):
        row = store.one("SELECT workspace_id,session_id FROM planning_runs WHERE id=?", (identifier,))
        if not row or (row["session_id"] != token and not access.allows(token, row["workspace_id"])):
            raise HTTPException(404, "Planning run not found.")
        return runs.get(identifier)


def resolve_plan(dataset_id, workspace_id, revision, config, settings, start, days, location, role=None,
                 confidence=None, demand_change_pct=None, units_per_worker=None, role_cap=None, run_id=None,
                 session_token=None, sample_demand=None, planning_input_id=None):
    guard = (lambda: selected_input(workspace_id, None, session_token)) if workspace_id else None
    data_hash = None
    owner = workspace_id or session_token
    reference = None
    canonical = selected_input(workspace_id, planning_input_id, session_token)
    if canonical:
        approved, demand = canonical
        dataset_id, revision = approved["dataset_id"], approved["dataset_revision"]
        config, settings = approved["config"], approved["settings"]
        data_hash = approved["dataset_fingerprint"]
        reference = input_reference(approved)
        guard = lambda: guard_input(workspace_id, approved["id"], session_token)
    elif dataset_id is None:
        if workspace_id is not None:
            access.require(session_token, workspace_id)
        if sample_demand is None:
            raise HTTPException(422, "Choose an active dataset or the built-in synthetic sample.")
        demand = sample_demand
    else:
        demand, data_hash = active_input(dataset_id, workspace_id, revision, config, session_token)
        def guard():
            with store.transaction(write=False):
                selected_input(workspace_id, None, session_token)
                active_input(dataset_id, workspace_id, revision, config, session_token)
    settings = effective_settings(config, settings)
    validate_inputs(demand, config, settings)
    if run_id:
        source = read_run(run_id, session_token)
        manifest = source.manifest
        if (source.owner != owner or manifest["kind"] != "basic" or manifest["dataset_id"] != dataset_id
                or manifest["dataset_revision"] != revision
                or manifest.get("planning_input") != reference
                or source.result()["config"] != config):
            raise HTTPException(409, "The selected run belongs to a different dataset or business configuration.")
        previous = manifest["forecasting"]["settings"]
        method_inputs = ("models", "model_parameters", "training_days", "evaluation_horizon_days", "folds", "metric")
        if any(settings[key] != previous[key] for key in method_inputs):
            raise HTTPException(409, "Forecast settings changed. Start a new plan or reselect the previous settings.")
        if all(value is None for value in (start, days, location, role, confidence, demand_change_pct, units_per_worker, role_cap)):
            return source.chat_result()
    run = planner.execute(owner, demand, config, settings, dataset_id=dataset_id, revision=revision, start=start,
                          days=days, location=location, role=role, confidence=confidence, demand_change_pct=demand_change_pct,
                          units_per_worker=units_per_worker, role_cap=role_cap, parent=run_id,
                          commit_guard=guard, dataset_fingerprint=data_hash, planning_input=reference,
                          base_workflow=run_planning_workflow)
    return run.chat_result()


def queued_job(workspace_id, **details):
    identifier = uuid4().hex
    with store.transaction() as connection:
        workspace_state(workspace_id)
        pending = connection.execute("SELECT count(*) FROM workspace_items WHERE kind='job' "
                                     "AND json_extract(content,'$.status') IN ('queued','running','cancel_requested')").fetchone()[0]
        if pending >= 4:
            raise HTTPException(429, "Four calculations are already pending. Wait for a result before submitting another.")
        store.put_item(workspace_id, "job", identifier, dict(id=identifier, workspace_id=workspace_id, status="queued",
                                                            stage="Queued", error=None, cancellation_supported=True, **details))
    return identifier


def job_progress(identifier):
    def update(_percent, label):
        with store.transaction():
            check_cancelled()
            store.update_job(identifier, status="running", stage=label)
    return update


def complete_job(identifier, compute):
    control = job_controls.create(identifier)
    if control is None:
        return
    try:
        with job_scope(control):
            control.check()
            result = compute(job_progress(identifier))
            with store.transaction():
                current = store.job(identifier)
                if not current or current["status"] == "cancel_requested":
                    raise JobCancelled("Cancellation confirmed.")
                if current["status"] != "completed":
                    control.check()
                    from backend.pilot_profile import require_workspace_attestation
                    require_workspace_attestation(store, current["workspace_id"])
                store.update_job(identifier, status="completed", stage="Complete", **result)
    except JobCancelled:
        job_controls.forget(identifier)
        finish_job_error(identifier, status="cancelled", stage="Cancellation confirmed", error=None)
    except PilotPolicyExpired:
        job_controls.forget(identifier)
        finish_job_error(identifier, status="failed", stage="Pilot conditions changed",
                         error="Renew the pilot conditions and submit a new calculation. Previously committed results remain historical.")
    except JobTimedOut:
        job_controls.forget(identifier)
        finish_job_error(identifier, status="timed_out", stage="Timed out", error="The calculation exceeded the local time limit.")
    except Exception as error:
        fail_job(identifier, error)
    finally:
        job_controls.forget(identifier)


def finish_job_error(identifier, **details):
    with store.transaction():
        current = store.job(identifier)
        # The immutable analytical run and completed job commit together. A
        # later input change or exception cannot revoke that historical receipt.
        if current and current["status"] != "completed":
            store.update_job(identifier, **details)


def fail_job(identifier, error):
    try:
        raise error
    except StaffingInfeasible as error:
        finish_job_error(identifier, status="infeasible", stage="No feasible plan",
                         error=str(error), infeasibility=error.details)
    except HTTPException as error:
        finish_job_error(identifier, status="failed", stage="Inputs changed",
                         error=error.detail if isinstance(error.detail, str) else "Review the current planning input.")
    except (ValueError, ImportError) as error:
        logger.info("Planning job validation failed: %s", error)
        finish_job_error(identifier, status="failed", stage="Failed", error=str(error))
    except Exception:
        logger.exception("Planning job failed")
        finish_job_error(identifier, status="failed", stage="Failed",
                         error="Planning failed. Check the input and configuration; see server logs for details.")


def submit_job(workspace_id, token, compute):
    with store.transaction():
        identifier = queued_job(workspace_id)
        executor.submit(complete_job, identifier, compute)
        return read_job(identifier, token)


@app.post("/api/jobs", response_model=JobStatus, status_code=202)
def start_job(request: PlanRequest, http: Request):
    token = actor(http)
    canonical = selected_input(request.workspace_id, request.planning_input_id, token)
    reference = None
    guard = lambda: selected_input(request.workspace_id, None, token)
    dataset_id, revision, config = request.dataset_id, request.revision, request.config
    if canonical:
        if any(value is not None for value in (dataset_id, revision, config, request.settings)):
            raise HTTPException(422, "An approved planning input already defines the dataset, configuration and forecast settings.")
        approved, demand = canonical
        dataset_id, revision, config = approved["dataset_id"], approved["dataset_revision"], approved["config"]
        settings, data_hash = approved["settings"], approved["dataset_fingerprint"]
        reference = input_reference(approved)
        guard = lambda: guard_input(request.workspace_id, approved["id"], token)
    else:
        if dataset_id is None or revision is None or config is None or request.settings is None:
            raise HTTPException(422, "Supply an approved planning input or choose a dataset with current settings.")
        demand, data_hash = active_input(dataset_id, request.workspace_id, revision, config, token)
        try:
            settings = effective_settings(config, request.settings)
        except ValueError as error:
            raise HTTPException(422, str(error)) from error
    validate_inputs(demand, config, settings)
    def calculate(progress):
        run = planner.execute(request.workspace_id, demand, config, settings, dataset_id=dataset_id,
                              revision=revision, dataset_fingerprint=data_hash, progress=progress,
                              planning_input=reference, commit_guard=guard,
                              base_workflow=run_planning_workflow)
        return {"run_id": run.id}

    with store.transaction():
        identifier = queued_job(request.workspace_id)
        executor.submit(complete_job, identifier, calculate)
        return read_job(identifier, actor(http))


def read_job(identifier, token):
    with store.transaction(write=False):
        job = store.job(identifier)
        if job is None or not access.allows(token, job["workspace_id"]):
            raise HTTPException(404, "Job not found.")
        return dict(job)


@app.post("/api/jobs/{identifier}/cancel", response_model=JobStatus)
def cancel_job(identifier: str, http: Request):
    return job_controls.request(identifier, lambda: read_job(identifier, actor(http)))


def job_run(identifier, token):
    job = read_job(identifier, token)
    if job["status"] == "infeasible":
        raise HTTPException(409, job["infeasibility"])
    if job["status"] != "completed" or "run_id" not in job:
        raise HTTPException(409, "Results are not ready.")
    return read_run(job["run_id"], token)


def downloadable(run, filename="staffing_schedule.xlsx"):
    return Response(run.workbook, media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                    headers={"Content-Disposition": f'attachment; filename="{filename}"'})


@app.get("/api/runs/{identifier}")
def canonical_result(identifier: str, http: Request):
    return read_run(identifier, actor(http)).result()


@app.get("/api/runs/{identifier}/workbook")
def canonical_workbook(identifier: str, http: Request):
    return downloadable(read_run(identifier, actor(http)))


@app.get("/api/jobs/{identifier}", response_model=JobStatus)
def job_status(identifier: str, http: Request):
    return read_job(identifier, actor(http))


@app.get("/api/jobs/{identifier}/results")
def job_results(identifier: str, http: Request):
    return job_run(identifier, actor(http)).result()


@app.get("/api/jobs/{identifier}/workbook")
def workbook(identifier: str, http: Request):
    return downloadable(job_run(identifier, actor(http)))


@app.post("/api/jobs/{identifier}/comparison", response_model=JobStatus, status_code=202)
def start_comparison(identifier: str, http: Request):
    token = actor(http)
    return compare_run(job_run(identifier, token), token, identifier)


@app.post("/api/runs/{identifier}/comparison", response_model=JobStatus, status_code=202)
def start_run_comparison(identifier: str, http: Request):
    token = actor(http)
    return compare_run(read_run(identifier, token), token)


def compare_run(original, token, job_id=None):
    manifest = original.manifest
    if manifest["kind"] != "basic" or not store.metadata(manifest["dataset_id"]):
        raise HTTPException(422, "Compare protection on a basic run created from an uploaded dataset.")
    scope = manifest["scope"]
    assumptions = manifest["assumptions"]
    result = original.result()
    reference = manifest.get("planning_input")
    canonical = selected_input(original.owner, reference["id"] if reference else None, token)
    guard = lambda: selected_input(original.owner, None, token)
    if canonical:
        approved, demand = canonical
        guard = lambda: guard_input(original.owner, approved["id"], token)
    else:
        demand = store.dataset(manifest["dataset_id"])
    def calculate(progress):
        scenarios, summary = {}, []
        for label in ("Typical", "Cautious", "Conservative"):
            run = planner.execute(original.owner, demand, result["config"], manifest["forecasting"]["settings"],
                                  dataset_id=manifest["dataset_id"], revision=manifest["dataset_revision"],
                                  dataset_fingerprint=manifest["dataset_fingerprint"], start=scope["start"], days=scope["days"],
                                  location=scope["location"], role=scope["role"], confidence=label, parent=original.id,
                                  demand_change_pct=assumptions["demand_change_pct"], role_cap=assumptions["role_cap"],
                                  units_per_worker=assumptions["units_per_worker"], base_workflow=run_planning_workflow,
                                  progress=progress, planning_input=reference, commit_guard=guard)
            facts = run.chat_result()
            summary.append({**scenario_summary(label, facts["forecast"], facts["plan"]), "Run ID": run.id})
            scenarios[label] = run.id
        return {"summary": summary, "scenarios": scenarios}

    with store.transaction():
        comparison_id = queued_job(original.owner, parent_job_id=job_id)
        store.update_job(comparison_id, cancellation_supported=False)
        executor.submit(complete_job, comparison_id, calculate)
        return read_job(comparison_id, token)


@app.get("/api/jobs/{identifier}/comparison")
def comparison_results(identifier: str, http: Request):
    job = read_job(identifier, actor(http))
    if job["status"] != "completed" or "summary" not in job:
        raise HTTPException(409, "Comparison results are not ready.")
    return {"summary": job["summary"]}


def comparison_scenario(identifier, label, token):
    job = read_job(identifier, token)
    if job["status"] != "completed" or "scenarios" not in job:
        raise HTTPException(409, "Comparison results are not ready.")
    if label not in job["scenarios"]:
        raise HTTPException(404, "Planning protection scenario not found.")
    return job["parent_job_id"], read_run(job["scenarios"][label], token)


@app.get("/api/jobs/{identifier}/scenarios/{label}")
def scenario_results(identifier: str, label: str, http: Request):
    parent_id, run = comparison_scenario(identifier, label, actor(http))
    return {**run.result(), "comparison_id": identifier, "parent_job_id": parent_id, "label": label}


@app.get("/api/jobs/{identifier}/scenarios/{label}/workbook")
def scenario_workbook(identifier: str, label: str, http: Request):
    _, run = comparison_scenario(identifier, label, actor(http))
    return downloadable(run, f"staffing_schedule_{label.lower()}.xlsx")


from backend.chat import build_router as build_chat_router  # noqa: E402
from backend.business_intake import install_intake  # noqa: E402
from backend.adaptive_planning import AdaptivePlanning, install_adaptive  # noqa: E402
from backend.named_scheduling import install_named_scheduling  # noqa: E402
from backend.workforce_management import install_workforce  # noqa: E402
from backend.guided_decisions import GuidedDecisions, install_guided_decisions  # noqa: E402
from backend.study_mode import install_study_mode  # noqa: E402

install_intake(app, access, store)
install_pilot(app, pilot)
install_study_mode(app)
adaptive = AdaptivePlanning(store, runs, access, planning_inputs, read_run, input_reference, validate_inputs)
install_adaptive(app, adaptive, submit_job, JobStatus)
install_named_scheduling(app, access, read_run, guard_input)
workforce = install_workforce(app, store, access, read_run, planning_inputs)
guided_decisions = GuidedDecisions(store, access, adaptive, workforce)
install_guided_decisions(app, guided_decisions, submit_job)
operational_chat = install_operating_periods(app, store, runs, access)


def confirmed_business_type(workspace, token):
    with store.transaction(write=False):
        access.require(token, workspace)
        _, records = store.config(workspace, 'business-intake')
    return next((item['value'] for item in records or [] if item['field'] == 'business_type' and item['status'] == 'confirmed'), None)


def authorized_roster_result(workspace, identifier, token):
    with store.transaction(write=False):
        access.require(token, workspace)
        return workforce.schedule(workspace, identifier)


running_capabilities = {'role_capacity': 'supported', 'named_scheduling': 'review', 'named_approval': 'supported',
                        'protected_named_commitments': 'review', 'hard_budget': 'review', 'sequential_planning': 'review',
                        'queue_modeling': 'supported', 'queue_optimization': 'unavailable', 'employee_constraints': 'review',
                        'availability_change': 'review', 'commitment_release': 'review', 'schedule_repair': 'review'}
app.include_router(build_chat_router(dataset_lookup=store.dataset, resolve_plan=resolve_plan, authorize=authorize_chat,
                                     operational=operational_chat, conversation_db=store, workspace_access=access,
                                     canonical_source=selected_input, adaptive_result=adaptive.selected_result,
                                     capabilities=running_capabilities, business_context=confirmed_business_type,
                                     workforce_result=authorized_roster_result, workforce_changes=workforce.changes))


# Serve the built React app (frontend/dist) from this server, so one command runs everything:
#   python -m uvicorn backend.main:app --port 8000   ->   http://localhost:8000
# API routes above are matched first; the mount only answers other paths.
_FRONTEND = ROOT / "frontend" / "dist"
if (_FRONTEND / "index.html").is_file():
    from fastapi.staticfiles import StaticFiles  # noqa: E402

    app.mount("/", StaticFiles(directory=_FRONTEND, html=True), name="frontend")
