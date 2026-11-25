"""Opt-in, workspace-scoped roster previews. Input and assignments stay ephemeral."""

from pathlib import Path
from tempfile import TemporaryDirectory
from threading import BoundedSemaphore
from typing import Annotated

import pandas as pd
import scipy
from fastapi import HTTPException, Request
from pydantic import Field, StringConstraints, field_validator

from backend.planning_runs import dumps, fingerprint, frame, records
from backend.session_access import actor
from coverage_rules import compile_fixed_coverage, compile_requirements, load_role_config
from planning_engine.named import NamedRoster, PolicyInput, solve_named
from staffing_optimizer import ShiftConstraints


class NamedScheduleRequest(PolicyInput):
    experimental: bool = Field(strict=True)
    run_id: Annotated[str, StringConstraints(pattern=r"^[a-f0-9]{32}$")]
    roster: NamedRoster

    @field_validator("experimental")
    @classmethod
    def require_opt_in(cls, value):
        if not value:
            raise ValueError("Explicitly opt in to the experimental named roster preview.")
        return value


def compile_named_source(source):
    manifest = source.manifest
    config = manifest["configuration"]
    forecast = frame(source.result()["forecast"])
    if forecast.empty:
        raise ValueError("Choose a planning run with open forecast intervals.")
    with TemporaryDirectory() as directory:
        saved = Path(directory) / "settings.json"
        saved.write_text(dumps(config), encoding="utf-8")
        roles, rules = load_role_config(saved)
    fixed_windows = config.get("fixed_coverage_windows", [])
    requirements = compile_requirements(
        forecast, roles, rules, config.get("location_overrides"), fixed_windows=fixed_windows,
    )
    bucket = config["bucket_minutes"]
    fixed = compile_fixed_coverage(forecast, fixed_windows, roles, bucket_minutes=bucket)
    shift = config.get("shift_constraints", {})
    constraints = ShiftConstraints(
        bucket, shift.get("minimum_hours", 2), shift.get("maximum_hours", 8),
        shift.get("start_increment_minutes", bucket), shift.get("pre_shift_buffer_minutes", 0),
        shift.get("post_shift_buffer_minutes", 0),
    )
    return forecast, requirements, fixed, constraints


def named_preview(source, roster):
    manifest = source.manifest
    forecast, requirements, fixed, constraints = compile_named_source(source)
    result = solve_named(requirements, roster, constraints, fixed)
    normalized_roster = roster.model_dump(mode="json")
    for worker in normalized_roster["workers"]:
        worker["skills"].sort()
    for skills in normalized_roster["required_skills_by_role"].values():
        skills.sort()
    return {
        **{name: records(table) if isinstance(table, pd.DataFrame) else table for name, table in result.items()},
        "mode": "experimental_preview",
        "scope": manifest["scope"],
        "provenance": {
            "source_run_id": source.id,
            "planning_input": manifest["planning_input"],
            "forecast_fingerprint": fingerprint(forecast),
            "roster_fingerprint": fingerprint(normalized_roster),
            "currency": "USD",
            "paid_time_basis": "exact_regular_rate_per_minute",
            "solver": "scipy.optimize.milp (HiGHS)",
            "scipy_version": scipy.__version__,
        },
    }


def install_named_scheduling(app, access, read_run, guard_input):
    capacity = BoundedSemaphore(1)

    @app.post("/api/workspaces/{workspace_id}/named-schedules/preview")
    def experimental_named_schedule(workspace_id: str, payload: NamedScheduleRequest, request: Request):
        token = actor(request)
        access.require(token, workspace_id)
        source = read_run(payload.run_id, token)
        if source.owner != workspace_id:
            raise HTTPException(404, "Planning run not found in this workspace.")
        manifest = source.manifest
        evidence = manifest.get("planning_input")
        if manifest["kind"] != "basic" or not evidence or manifest["scope"].get("role") is not None:
            raise HTTPException(422, "Choose a basic planning run with an approved input and all applicable roles.")
        if payload.roster.timezone != evidence.get("timezone"):
            raise HTTPException(422, "Use the approved planning input's timezone for the experimental roster.")
        guard_input(workspace_id, evidence["id"], token)
        if not capacity.acquire(blocking=False):
            raise HTTPException(409, "A named roster preview is running. Try again when it finishes.")
        try:
            result = named_preview(source, payload.roster)
            guard_input(workspace_id, evidence["id"], token)
            return result
        except ValueError as error:
            raise HTTPException(422, str(error)) from error
        finally:
            capacity.release()
