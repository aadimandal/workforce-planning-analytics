"""Local API for the audited planning workflow."""
from __future__ import annotations

import json
import logging
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from threading import Lock
from uuid import uuid4

import pandas as pd
from fastapi import FastAPI, File, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import Response
from pydantic import BaseModel

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from forecast_baseline import validate_demand
from demand_builder import build_demand
from planning_engine.workflow import run_planning_workflow, compare_planning_protection
from tabular_input import read_uploaded_table

app = FastAPI(title="Workforce Planning API")
app.add_middleware(CORSMiddleware, allow_origins=["http://localhost:5173", "http://127.0.0.1:5173"], allow_methods=["*"], allow_headers=["*"])
executor = ThreadPoolExecutor(max_workers=1)
lock = Lock()
jobs: dict[str, dict] = {}
datasets: dict[str, pd.DataFrame] = {}
raw_datasets: dict[str, pd.DataFrame] = {}
logger = logging.getLogger(__name__)


class PlanRequest(BaseModel):
    dataset_id: str
    config: dict
    settings: dict


class JobStatus(BaseModel):
    id: str
    status: str
    stage: str
    error: str | None = None


class MappingRequest(BaseModel):
    raw_id: str
    config: dict
    timestamp_column: str
    time_column: str | None = None
    location_column: str | None = None
    quantity_column: str | None = None
    default_location: str = "main_location"
    datetime_format: str = "Auto-detect mixed formats"
    day_first: bool = False


def records(frame: pd.DataFrame) -> list[dict]:
    return json.loads(frame.to_json(orient="records", date_format="iso"))


@app.get("/api/health")
def health():
    return {"status": "ok"}


@app.get("/api/config/default")
def default_config():
    return json.loads((ROOT / "configs" / "coffee_shop_demo.json").read_text(encoding="utf-8"))


@app.post("/api/raw-datasets")
async def upload_raw(file: UploadFile = File(...)):
    if Path(file.filename or "").suffix.lower() not in {".csv", ".xlsx"}:
        raise HTTPException(400, "Choose a CSV or XLSX file.")
    content = await file.read(25 * 1024 * 1024 + 1)
    if len(content) > 25 * 1024 * 1024:
        raise HTTPException(413, "File exceeds the 25 MB limit.")
    try:
        raw = read_uploaded_table(file.filename, content, dtype=str)
        if raw.empty:
            raise ValueError("The file contains no rows.")
    except (ValueError, KeyError) as exc:
        raise HTTPException(422, str(exc)) from exc
    identifier = uuid4().hex
    with lock:
        raw_datasets[identifier] = raw
    return {"id": identifier, "columns": list(raw.columns), "rows": len(raw), "preview": records(raw.head(20))}


@app.post("/api/datasets/map")
def map_dataset(request: MappingRequest):
    with lock:
        raw = raw_datasets.get(request.raw_id)
    if raw is None:
        raise HTTPException(404, "Raw dataset not found; upload it again.")
    try:
        result = build_demand(raw, request.timestamp_column, int(request.config["bucket_minutes"]), request.config,
                              request.location_column, request.quantity_column, request.default_location,
                              request.datetime_format, request.day_first, request.time_column)
        if not result["issues"].empty:
            return {"id": None, "issues": records(result["issues"].head(100)), "invalid_rows": result["invalid_rows"]}
        demand = validate_demand(result["demand"], int(request.config["bucket_minutes"]))
    except (ValueError, KeyError, TypeError) as exc:
        raise HTTPException(422, str(exc)) from exc
    identifier = uuid4().hex
    with lock:
        datasets[identifier] = demand
    return {"id": identifier, "rows": len(demand), "locations": sorted(demand.location_id.unique().tolist()),
            "preview": records(demand.head(20)), "issues": [], "invalid_rows": result["invalid_rows"]}


@app.post("/api/datasets")
async def upload(file: UploadFile = File(...), bucket_minutes: int = 30):
    if Path(file.filename or "").suffix.lower() not in {".csv", ".xlsx"}:
        raise HTTPException(400, "Choose a CSV or XLSX file.")
    content = await file.read(25 * 1024 * 1024 + 1)
    if len(content) > 25 * 1024 * 1024:
        raise HTTPException(413, "File exceeds the 25 MB limit.")
    try:
        demand = validate_demand(read_uploaded_table(file.filename, content, dtype={"location_id": "string"}), bucket_minutes)
    except (ValueError, KeyError) as exc:
        raise HTTPException(422, str(exc)) from exc
    identifier = uuid4().hex
    with lock:
        datasets[identifier] = demand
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
    except Exception:
        logger.exception("Planning job failed")
        with lock:
            jobs[identifier].update(status="failed", stage="Failed", error="Planning failed. Check the input and configuration; see server logs for details.")


@app.post("/api/jobs", response_model=JobStatus, status_code=202)
def start_job(request: PlanRequest):
    with lock:
        demand = datasets.get(request.dataset_id)
        if demand is None:
            raise HTTPException(404, "Dataset not found; upload it again.")
        identifier = uuid4().hex
        jobs[identifier] = {"id": identifier, "status": "queued", "stage": "Queued", "error": None}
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
    return {"model": selection["model_name"], "scorecard": records(selection["scorecard"]), "forecast": records(result["forecast"]),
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
        jobs[comparison_id] = {"id": comparison_id, "status": "queued", "stage": "Queued", "error": None}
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
