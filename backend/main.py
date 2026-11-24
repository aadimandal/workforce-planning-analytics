"""Local API for the audited planning workflow."""
from __future__ import annotations

import json
import hashlib
import csv
import io
import logging
import tempfile
from datetime import date
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from threading import Lock
from uuid import uuid4
from zipfile import BadZipFile

import pandas as pd
from fastapi import FastAPI, File, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import Response
from pydantic import BaseModel

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from forecast_baseline import validate_demand
from forecast_candidates import MODELS, default_models, validate_parameters
from demand_builder import build_demand, combine_date_and_time, detect_datetime_format, parse_datetime, FORMAT_OPTIONS
from planning_engine.workflow import run_planning_workflow, compare_planning_protection, solver_config, write_plan_workbook
from coverage_rules import load_role_config, compile_requirements, compile_fixed_coverage
from staffing_optimizer import ShiftConstraints
from tabular_input import read_uploaded_table
from backend.operating_periods import install as install_operating_periods

app = FastAPI(title="Workforce Planning API")
app.add_middleware(CORSMiddleware, allow_origins=["http://localhost:5173", "http://127.0.0.1:5173"], allow_methods=["*"], allow_headers=["*"])
executor = ThreadPoolExecutor(max_workers=1)
lock = Lock()
jobs: dict[str, dict] = {}
datasets: dict[str, pd.DataFrame] = {}
raw_datasets: dict[str, pd.DataFrame] = {}
raw_owners: dict[str, str] = {}
raw_generations: dict[str, int] = {}
rejection_reports: dict[tuple[str, int], list[dict]] = {}
dataset_meta: dict[str, dict] = {}
workspaces: dict[str, dict] = {}
mapping_profiles: dict[str, dict] = {}
install_operating_periods(app, lock, workspaces, raw_datasets, raw_owners, raw_generations)
logger = logging.getLogger(__name__)


class PlanRequest(BaseModel):
    dataset_id: str
    workspace_id: str
    revision: int
    config: dict
    settings: dict


class JobStatus(BaseModel):
    id: str
    status: str
    stage: str
    error: str | None = None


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
    invalid_quantity = quantity.isna() | quantity.lt(0) if quantity is not None else pd.Series(False, index=raw.index)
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
def create_mapping(profile: MappingProfile):
    validate_profile(profile)
    identifier = uuid4().hex
    entry = {"id": identifier, "revision": 1, "profile": profile.model_dump()}
    with lock:
        mapping_profiles[identifier] = entry
    return entry


@app.get("/api/mappings/{identifier}")
def get_mapping(identifier: str):
    with lock:
        entry = mapping_profiles.get(identifier)
        if entry is None:
            raise HTTPException(404, "Saved mapping not found; import its JSON file.")
        return dict(entry)


@app.put("/api/mappings/{identifier}")
def update_mapping(identifier: str, update: MappingUpdate):
    validate_profile(update.profile)
    with lock:
        entry = mapping_profiles.get(identifier)
        if entry is None:
            raise HTTPException(404, "Saved mapping not found; import its JSON file.")
        if update.revision != entry["revision"]:
            raise HTTPException(409, "Mapping changed in another session. Reload the saved version before editing.")
        entry = {"id": identifier, "revision": entry["revision"] + 1, "profile": update.profile.model_dump()}
        mapping_profiles[identifier] = entry
        return dict(entry)


@app.post("/api/mappings/{identifier}/check")
def check_mapping(identifier: str, raw_id: str, workspace_id: str):
    with lock:
        entry = mapping_profiles.get(identifier)
        raw = raw_datasets.get(raw_id)
        if entry is None or raw is None or raw_owners.get(raw_id) != workspace_id:
            raise HTTPException(404, "Mapping or source dataset not found.")
        columns = set(raw.columns)
        mapping = entry["profile"]["mapping"]
    missing = [value for key, value in mapping.items() if key in {"timestamp_column", "time_column", "location_column", "quantity_column"} and value and value not in columns]
    return {"compatible": not missing, "missing_columns": missing, "match_type": "exact"}


@app.post("/api/workspaces")
def create_workspace():
    identifier = uuid4().hex
    with lock:
        workspaces[identifier] = {"active": None, "revision": 0, "candidate_revision": 0, "source_generation": 0, "replacement_pending": False}
    return {"id": identifier, "revision": 0}


@app.post("/api/workspaces/{identifier}/replacement")
def begin_replacement(identifier: str):
    with lock:
        workspace = workspaces.get(identifier)
        if workspace is None:
            raise HTTPException(404, "Workspace not found; reload the application.")
        workspace["replacement_pending"] = True
        workspace["revision"] += 1
        workspace["candidate_revision"] += 1
        workspace["source_generation"] += 1
        return dict(workspace)


@app.post("/api/workspaces/{identifier}/invalidate-candidate")
def invalidate_candidate(identifier: str):
    with lock:
        workspace = workspaces.get(identifier)
        if workspace is None:
            raise HTTPException(404, "Workspace not found; reload the application.")
        workspace["candidate_revision"] += 1
        return {"candidate_revision": workspace["candidate_revision"]}


@app.post("/api/workspaces/{identifier}/activate")
def activate_dataset(identifier: str, action: WorkspaceAction):
    with lock:
        workspace = workspaces.get(identifier)
        if workspace is None:
            raise HTTPException(404, "Workspace not found; reload the application.")
        if action.dataset_id not in datasets or dataset_meta[action.dataset_id]["workspace_id"] != identifier:
            raise HTTPException(404, "Validated dataset not found.")
        if action.dataset_id != workspace["active"] and dataset_meta[action.dataset_id]["candidate_revision"] != workspace["candidate_revision"]:
            raise HTTPException(409, "Candidate settings changed; validate the dataset again.")
        metadata = dataset_meta[action.dataset_id]
        if metadata["fingerprint"] != preparation_fingerprint(action.config, metadata["source"]):
            raise HTTPException(409, "Dataset preparation settings changed; validate again.")
        workspace.update(active=action.dataset_id, replacement_pending=False, revision=workspace["revision"] + 1)
        return dict(workspace)


@app.get("/api/health")
def health():
    return {"status": "ok"}


@app.get("/api/forecast/models")
def forecast_models(dataset_id: str | None = None):
    training = datasets.get(dataset_id) if dataset_id else None
    if dataset_id and training is None:
        raise HTTPException(404, "Unknown demand dataset.")
    return [candidate.describe(key, training) for key, candidate in MODELS.items()]


@app.get("/api/config/default")
def default_config():
    return json.loads((ROOT / "configs" / "coffee_shop_demo.json").read_text(encoding="utf-8"))


class ConfigImport(BaseModel):
    config: dict


def check_calendar(settings):
    def date_key(value):
        day = date.fromisoformat(value)
        if day.isoformat() != value:
            raise ValueError(f"Use YYYY-MM-DD for calendar date {value}.")

    def window(value):
        start, end = (pd.Timedelta(part + ":00") for part in value.split("-"))
        if not pd.Timedelta(0) <= start < end <= pd.Timedelta(days=1):
            raise ValueError(f"Invalid operating window {value}.")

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
    try:
        effective = solver_config(source)
        bucket = int(effective["bucket_minutes"])
        if not isinstance(effective.get("operating_hours"), dict):
            raise ValueError("Provide operating hours for all seven weekdays.")
        check_calendar(effective)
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
            check_calendar(override)
            if "coverage_rules" in override and (not isinstance(override["coverage_rules"], list) or not override["coverage_rules"]):
                raise ValueError(f"Location '{location}' needs at least one coverage rule.")
        shift = effective.get("shift_constraints", {})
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
        compile_requirements(forecast, roles, rules, effective.get("location_overrides"))
        compile_fixed_coverage(forecast, effective.get("fixed_coverage_windows", []), roles)
    except (ValueError, TypeError, KeyError, AttributeError) as exc:
        raise HTTPException(422, f"Invalid configuration: {exc}") from exc
    return {"config": source, "effective_roles": effective["roles"], "effective_rules": effective["coverage_rules"],
            "legacy_role_definitions": isinstance(source.get("role_definitions"), dict)}


@app.post("/api/raw-datasets")
async def upload_raw(workspace_id: str, file: UploadFile = File(...)):
    replacement = begin_replacement(workspace_id)
    if Path(file.filename or "").suffix.lower() not in {".csv", ".xlsx"}:
        raise HTTPException(400, "Choose a CSV or XLSX file.")
    content = await file.read(25 * 1024 * 1024 + 1)
    if len(content) > 25 * 1024 * 1024:
        raise HTTPException(413, "File exceeds the 25 MB limit.")
    try:
        raw = read_uploaded_table(file.filename, content, dtype=str)
        if raw.empty:
            raise ValueError("The file contains no rows.")
    except BadZipFile as exc:
        raise HTTPException(422, "Invalid Excel workbook. Open the file and export it again as XLSX or CSV.") from exc
    except (ValueError, KeyError) as exc:
        raise HTTPException(422, str(exc)) from exc
    identifier = uuid4().hex
    with lock:
        if workspaces[workspace_id]["source_generation"] != replacement["source_generation"]:
            raise HTTPException(409, "A newer import superseded this file.")
        raw_datasets[identifier] = raw
        raw_owners[identifier] = workspace_id
        raw_generations[identifier] = replacement["source_generation"]
    return {"id": identifier, "columns": list(raw.columns), "rows": len(raw), "preview": records(raw.head(20)), "candidate_revision": replacement["candidate_revision"]}


@app.post("/api/datasets/map")
def map_dataset(request: MappingRequest):
    with lock:
        raw = raw_datasets.get(request.raw_id)
        workspace = workspaces.get(request.workspace_id)
        if workspace is None or request.candidate_revision != workspace["candidate_revision"] or raw_generations.get(request.raw_id) != workspace["source_generation"]:
            raise HTTPException(409, "Candidate settings changed; validate the dataset again.")
    if raw is None or raw_owners.get(request.raw_id) != request.workspace_id:
        raise HTTPException(404, "Raw dataset not found; upload it again.")
    try:
        values = raw[request.timestamp_column] if not request.time_column else combine_date_and_time(raw[request.timestamp_column], raw[request.time_column])
        _, ambiguous = detect_datetime_format(values)
        if ambiguous and not request.date_order_confirmed:
            raise ValueError("Ambiguous slash dates: confirm the date order before preparing demand.")
        result = build_demand(raw, request.timestamp_column, int(request.config["bucket_minutes"]), request.config,
                              request.location_column, request.quantity_column, request.default_location,
                              request.datetime_format, request.day_first, request.time_column)
        rejected = rejected_rows(raw, request)
        if len(rejected) != result["invalid_rows"]:
            raise RuntimeError("Import diagnostics do not match the engine's rejected row count.")
        with lock:
            if workspaces[request.workspace_id]["candidate_revision"] != request.candidate_revision:
                raise HTTPException(409, "Candidate settings changed during validation.")
            rejection_reports[(request.raw_id, request.candidate_revision)] = rejected
        if not result["issues"].empty:
            return {"id": None, "issues": records(result["issues"].head(100)), "invalid_rows": result["invalid_rows"],
                    "total_rows": len(raw), "accepted_rows": len(raw) - len(rejected), "rejected_preview": rejected[:100]}
        demand = validate_demand(result["demand"], int(request.config["bucket_minutes"]))
    except (ValueError, KeyError, TypeError) as exc:
        raise HTTPException(422, str(exc)) from exc
    identifier = uuid4().hex
    with lock:
        if workspaces[request.workspace_id]["candidate_revision"] != request.candidate_revision:
            raise HTTPException(409, "Candidate settings changed during validation.")
        datasets[identifier] = demand
        dataset_meta[identifier] = {"source": "raw", "workspace_id": request.workspace_id, "candidate_revision": request.candidate_revision, "fingerprint": preparation_fingerprint(request.config, "raw")}
    return {"id": identifier, "rows": len(demand), "locations": sorted(demand.location_id.unique().tolist()),
            "preview": records(demand.head(20)), "issues": [], "invalid_rows": result["invalid_rows"],
            "total_rows": len(raw), "accepted_rows": len(raw) - len(rejected), "rejected_preview": rejected[:100]}


def report_rows(raw_id: str, workspace_id: str, candidate_revision: int, reason: str, search: str) -> list[dict]:
    with lock:
        if raw_owners.get(raw_id) != workspace_id:
            raise HTTPException(404, "Import report not found.")
        if workspace_id not in workspaces or workspaces[workspace_id]["candidate_revision"] != candidate_revision:
            raise HTTPException(409, "Import report is stale; validate again.")
        report = rejection_reports.get((raw_id, candidate_revision))
        if report is None:
            raise HTTPException(404, "Import report not found.")
    query = search.casefold().strip()
    rows = [{"record_number": row["record_number"], "column": item["column"], "value": item["value"],
             "reason": item["reason"], "category": "excluded", "blocking": False}
            for row in report for item in row["reasons"]]
    return [row for row in rows if (not reason or row["reason"] == reason) and
            (not query or query in " ".join(str(v) for v in row.values()).casefold())]


@app.get("/api/raw-datasets/{raw_id}/rejections")
def get_rejections(raw_id: str, workspace_id: str, candidate_revision: int, reason: str = "", search: str = "", page: int = 1, page_size: int = 50):
    if page < 1 or not 1 <= page_size <= 100:
        raise HTTPException(422, "Page must be positive and page size must be between 1 and 100.")
    rows = report_rows(raw_id, workspace_id, candidate_revision, reason, search)
    return {"total": len(rows), "page": page, "page_size": page_size, "items": rows[(page-1)*page_size:page*page_size]}


@app.get("/api/raw-datasets/{raw_id}/rejections.csv")
def download_rejections(raw_id: str, workspace_id: str, candidate_revision: int):
    rows = report_rows(raw_id, workspace_id, candidate_revision, "", "")
    output = io.StringIO(newline="")
    writer = csv.DictWriter(output, fieldnames=["record_number", "column", "value", "reason", "category", "blocking"])
    writer.writeheader()
    for row in rows:
        safe = dict(row)
        value = str(safe["value"])
        if value.lstrip().startswith(("=", "+", "-", "@")):
            safe["value"] = "'" + value
        writer.writerow(safe)
    return Response(output.getvalue(), media_type="text/csv", headers={"Content-Disposition": 'attachment; filename="rejected_records.csv"'})


@app.post("/api/datasets/date-preview")
def date_preview(request: MappingRequest):
    with lock:
        raw = raw_datasets.get(request.raw_id)
        workspace = workspaces.get(request.workspace_id)
    if raw is None or raw_owners.get(request.raw_id) != request.workspace_id or workspace is None or raw_generations.get(request.raw_id) != workspace["source_generation"]:
        raise HTTPException(404, "Raw dataset not found; upload it again.")
    try:
        values = raw[request.timestamp_column] if not request.time_column else combine_date_and_time(raw[request.timestamp_column], raw[request.time_column])
        detected, ambiguous = detect_datetime_format(values)
        parsed = parse_datetime(values.head(5), request.datetime_format, request.day_first)
        return {"detected_format": detected, "ambiguous": ambiguous, "formats": list(FORMAT_OPTIONS),
                "preview": [{"source": str(source), "parsed": None if pd.isna(value) else str(value)}
                            for source, value in zip(values.head(5), parsed)]}
    except (ValueError, KeyError, TypeError) as exc:
        raise HTTPException(422, str(exc)) from exc


@app.post("/api/datasets")
async def upload(workspace_id: str, file: UploadFile = File(...), bucket_minutes: int = 30):
    replacement = begin_replacement(workspace_id)
    if Path(file.filename or "").suffix.lower() not in {".csv", ".xlsx"}:
        raise HTTPException(400, "Choose a CSV or XLSX file.")
    content = await file.read(25 * 1024 * 1024 + 1)
    if len(content) > 25 * 1024 * 1024:
        raise HTTPException(413, "File exceeds the 25 MB limit.")
    try:
        demand = validate_demand(read_uploaded_table(file.filename, content, dtype={"location_id": "string"}), bucket_minutes)
    except BadZipFile as exc:
        raise HTTPException(422, "Invalid Excel workbook. Open the file and export it again as XLSX or CSV.") from exc
    except (ValueError, KeyError) as exc:
        raise HTTPException(422, str(exc)) from exc
    identifier = uuid4().hex
    with lock:
        if workspaces[workspace_id]["candidate_revision"] != replacement["candidate_revision"]:
            raise HTTPException(409, "A newer import or settings change superseded this candidate.")
        datasets[identifier] = demand
        dataset_meta[identifier] = {"source": "canonical", "workspace_id": workspace_id, "candidate_revision": replacement["candidate_revision"], "fingerprint": preparation_fingerprint({"bucket_minutes": bucket_minutes}, "canonical")}
    return {"id": identifier, "rows": len(demand), "locations": sorted(demand.location_id.unique().tolist()), "preview": records(demand.head(20))}


def run_job(identifier: str, demand: pd.DataFrame, request: PlanRequest):
    def progress(_percent, label):
        with lock:
            jobs[identifier].update(status="running", stage=label)
    try:
        selection, result = run_planning_workflow(demand, request.config, request.settings, progress)
        with lock:
            jobs[identifier].update(status="completed", stage="Complete", selection=selection, result=result,
                                    demand=demand, config=request.config)
    except (ValueError, ImportError) as error:
        logger.info("Planning job validation failed: %s", error)
        with lock:
            jobs[identifier].update(status="failed", stage="Failed", error=str(error))
    except Exception:
        logger.exception("Planning job failed")
        with lock:
            jobs[identifier].update(status="failed", stage="Failed", error="Planning failed. Check the input and configuration; see server logs for details.")


@app.post("/api/jobs", response_model=JobStatus, status_code=202)
def start_job(request: PlanRequest):
    settings = request.settings
    if settings.get("metric") not in {"mae", "wape"}:
        raise HTTPException(422, "Choose MAE or WAPE for forecast evaluation.")
    saved = request.config.get("backtest_settings", {})
    if not isinstance(saved, dict):
        raise HTTPException(422, "Forecast settings must be an object.")
    selected = settings.setdefault("models", saved.get("models", default_models()))
    if not isinstance(selected, list) or not selected or any(not isinstance(name, str) or name not in MODELS for name in selected):
        raise HTTPException(422, "Choose at least one supported forecasting method.")
    try:
        validate_parameters(settings.setdefault("model_parameters", saved.get("model_parameters", {})))
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    try:
        if any(int(settings[key]) <= 0 for key in ("folds", "training_days", "evaluation_horizon_days", "forecast_days")):
            raise ValueError()
    except (KeyError, TypeError, ValueError):
        raise HTTPException(422, "Forecast horizons, folds and training days must be positive whole numbers.")
    if settings.get("confidence_label") not in {"Typical", "Cautious", "Conservative"}:
        raise HTTPException(422, "Choose a supported planning protection level.")
    with lock:
        demand = datasets.get(request.dataset_id)
        if demand is None:
            raise HTTPException(404, "Dataset not found; upload it again.")
        workspace = workspaces.get(request.workspace_id)
        if workspace is None or workspace["active"] != request.dataset_id or workspace["revision"] != request.revision or workspace["replacement_pending"]:
            raise HTTPException(409, "Confirm the active dataset before planning.")
        for key in selected:
            reason = MODELS[key].ineligible_reason(demand)
            if reason:
                raise HTTPException(422, f"{MODELS[key].label}: {reason}")
        metadata = dataset_meta[request.dataset_id]
        if metadata["fingerprint"] != preparation_fingerprint(request.config, metadata["source"]):
            raise HTTPException(409, "Dataset preparation settings changed; rebuild or revalidate the dataset.")
        identifier = uuid4().hex
        jobs[identifier] = {"id": identifier, "status": "queued", "stage": "Queued", "error": None,
                            "dataset_id": request.dataset_id, "workspace_id": request.workspace_id,
                            "dataset_revision": request.revision}
    executor.submit(run_job, identifier, demand.copy(), request)
    return jobs[identifier]


@app.get("/api/jobs/{identifier}", response_model=JobStatus)
def job_status(identifier: str):
    with lock:
        job = jobs.get(identifier)
        if job is None:
            raise HTTPException(404, "Job not found.")
        return dict(job)


@app.get("/api/jobs/{identifier}/results")
def job_results(identifier: str):
    with lock:
        job = jobs.get(identifier)
        if job is None:
            raise HTTPException(404, "Job not found.")
        if job["status"] != "completed":
            raise HTTPException(409, "Results are not ready.")
        selection, result = job["selection"], job["result"]
    plan = result["plan"]
    return {"model": selection["model_name"], "scorecard": records(selection["scorecard"]),
            "forecast_diagnostics": selection["scorecard"].attrs.get("diagnostics", []), "forecast": records(result["forecast"]),
            "dataset_id": job["dataset_id"], "dataset_revision": job["dataset_revision"], "config": job["config"],
            "status": plan["status"], "weighted_shortage": plan["weighted_shortage"], "estimated_labor_cost": plan["estimated_labor_cost"],
            "coverage": records(plan["coverage"]), "shifts": records(plan["shifts"])}


@app.get("/api/jobs/{identifier}/workbook")
def workbook(identifier: str):
    with lock:
        job = jobs.get(identifier)
        if job is None:
            raise HTTPException(404, "Job not found.")
        if job["status"] != "completed":
            raise HTTPException(409, "Workbook is not ready.")
        content = job["result"]["workbook"]
    return Response(content, media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", headers={"Content-Disposition": 'attachment; filename="staffing_schedule.xlsx"'})


@app.post("/api/jobs/{identifier}/comparison", response_model=JobStatus, status_code=202)
def start_comparison(identifier: str):
    with lock:
        original = jobs.get(identifier)
        if original is None:
            raise HTTPException(404, "Job not found.")
        if original["status"] != "completed" or "selection" not in original:
            raise HTTPException(409, "Complete a planning run first.")
        comparison_id = uuid4().hex
        jobs[comparison_id] = {"id": comparison_id, "status": "queued", "stage": "Queued", "error": None,
                               "parent_job_id": identifier}
    def run():
        def progress(_percent, label):
            with lock:
                jobs[comparison_id].update(status="running", stage=label)
        try:
            summary, scenarios = compare_planning_protection(original["demand"], original["config"], original["selection"], progress)
            with lock:
                jobs[comparison_id].update(status="completed", stage="Complete", summary=records(summary), scenarios=scenarios)
        except Exception:
            logger.exception("Comparison job failed")
            with lock:
                jobs[comparison_id].update(status="failed", stage="Failed", error="Comparison failed; see server logs for details.")
    executor.submit(run)
    return jobs[comparison_id]


@app.get("/api/jobs/{identifier}/comparison")
def comparison_results(identifier: str):
    with lock:
        job = jobs.get(identifier)
        if job is None:
            raise HTTPException(404, "Job not found.")
        if job["status"] != "completed" or "summary" not in job:
            raise HTTPException(409, "Comparison results are not ready.")
        return {"summary": job["summary"]}


def comparison_scenario(identifier: str, label: str):
    with lock:
        job = jobs.get(identifier)
        if job is None:
            raise HTTPException(404, "Comparison not found.")
        if job["status"] != "completed" or "scenarios" not in job:
            raise HTTPException(409, "Comparison results are not ready.")
        scenario = job["scenarios"].get(label)
        if scenario is None:
            raise HTTPException(404, "Planning protection scenario not found.")
        return job["parent_job_id"], scenario


@app.get("/api/jobs/{identifier}/scenarios/{label}")
def scenario_results(identifier: str, label: str):
    parent_id, scenario = comparison_scenario(identifier, label)
    plan = scenario["plan"]
    return {"comparison_id": identifier, "parent_job_id": parent_id, "label": label,
            "forecast": records(scenario["forecast"]), "status": plan["status"],
            "weighted_shortage": plan["weighted_shortage"], "estimated_labor_cost": plan["estimated_labor_cost"],
            "coverage": records(plan["coverage"]), "shifts": records(plan["shifts"])}


@app.get("/api/jobs/{identifier}/scenarios/{label}/workbook")
def scenario_workbook(identifier: str, label: str):
    _, scenario = comparison_scenario(identifier, label)
    content = write_plan_workbook(scenario["forecast"], scenario["plan"])
    return Response(content, media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                    headers={"Content-Disposition": f'attachment; filename="staffing_schedule_{label.lower()}.xlsx"'})


from backend.chat import build_router as build_chat_router  # noqa: E402

app.include_router(build_chat_router(dataset_lookup=datasets.get))


# Serve the built React app (frontend/dist) from this server, so one command runs everything:
#   python -m uvicorn backend.main:app --port 8000   ->   http://localhost:8000
# API routes above are matched first; the mount only answers other paths.
_FRONTEND = ROOT / "frontend" / "dist"
if (_FRONTEND / "index.html").is_file():
    from fastapi.staticfiles import StaticFiles  # noqa: E402

    app.mount("/", StaticFiles(directory=_FRONTEND, html=True), name="frontend")
