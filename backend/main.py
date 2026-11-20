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
from pydantic import BaseModel, Field

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from forecast_baseline import validate_demand
from planning_engine.workflow import run_planning_workflow
from tabular_input import read_uploaded_table

app = FastAPI(title="Workforce Planning API")
app.add_middleware(CORSMiddleware, allow_origins=["http://localhost:5173", "http://127.0.0.1:5173"], allow_methods=["*"], allow_headers=["*"])
executor = ThreadPoolExecutor(max_workers=1)
lock = Lock()
jobs: dict[str, dict] = {}
datasets: dict[str, pd.DataFrame] = {}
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


def records(frame: pd.DataFrame) -> list[dict]:
    return json.loads(frame.to_json(orient="records", date_format="iso"))


@app.get("/api/health")
def health():
    return {"status": "ok"}


@app.get("/api/config/default")
def default_config():
    return json.loads((ROOT / "configs" / "coffee_shop_demo.json").read_text(encoding="utf-8"))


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
            jobs[identifier].update(status="completed", stage="Complete", selection=selection, result=result)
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
