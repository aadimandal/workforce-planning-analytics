"""Workspace-scoped proposals and approval for anonymous adaptive plans."""
from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
import json
import platform
from typing import Literal
from uuid import uuid4

import pandas as pd
from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, ConfigDict, Field

from backend.planning_runs import (
    PLAN_TABLES, PlanningRun, dumps, fingerprint, forecast_scope, planning_scope, records, run_manifest, summarize,
)
from backend.session_access import actor
from backend.decision_verification import (
    DecisionMismatch, verify_completed_role_status, verify_saved_wage_result, verify_wage_result,
)
from backend.role_verification import role_input_context, verify_role_plan, verify_role_source, verify_saved_role
from backend.verification_receipts import bind_receipt, require_bound_receipt, verification_summary
from backend.chat.budget_formulation import confirm_budget, solved_budget
from backend.chat.conversations import ConversationHistory
from planning_engine.run_export import with_run_metadata
from planning_engine.workflow import compile_role_plan, make_plan, solver_config, write_plan_workbook
from staffing_optimizer import StaffingInfeasible


class DemandAdjustment(BaseModel):
    model_config = ConfigDict(extra="forbid")
    day: date
    percent: float = Field(ge=-100, le=1000, allow_inf_nan=False, strict=True)


class BudgetFormulationReference(BaseModel):
    model_config = ConfigDict(extra="forbid")
    conversation_id: str = Field(pattern=r"^[a-f0-9]{32}$")
    formulation_id: str = Field(pattern=r"^[a-f0-9]{32}$")


class ProposalRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    planning_input_id: str = Field(min_length=1, max_length=100)
    parent_run_id: str | None = Field(default=None, min_length=1, max_length=100)
    start_date: date | None = None
    horizon_days: int | None = Field(default=None, strict=True, ge=1, le=366)
    cadence_days: int | None = Field(default=None, strict=True, ge=1, le=366)
    protect_days: int = Field(default=0, strict=True, ge=0, le=366)
    location: str | None = Field(default=None, min_length=1, max_length=100)
    budget_cents: int | None = Field(default=None, strict=True, ge=0, le=1_000_000_000_00)
    coverage_policy: Literal["require_full_coverage", "allow_shortages"] = "require_full_coverage"
    prefer_existing: bool = Field(default=False, strict=True)
    demand_adjustment: DemandAdjustment | None = None
    formulation_ref: BudgetFormulationReference | None = None


class ApprovalRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    protected_through: date | None = None


SCHEMA = (
    """CREATE TABLE IF NOT EXISTS adaptive_approvals (
        run_id TEXT PRIMARY KEY REFERENCES planning_runs(id) ON DELETE CASCADE,
        workspace_id TEXT NOT NULL REFERENCES workspaces(id) ON DELETE CASCADE,
        approval TEXT NOT NULL
    )""",
    """CREATE TRIGGER IF NOT EXISTS immutable_adaptive_approval BEFORE UPDATE ON adaptive_approvals
       BEGIN SELECT RAISE(ABORT, 'Approved shift commitments are immutable'); END""",
    """CREATE TABLE IF NOT EXISTS adaptive_heads (
        root_run_id TEXT PRIMARY KEY REFERENCES planning_runs(id) ON DELETE CASCADE,
        current_run_id TEXT NOT NULL REFERENCES planning_runs(id) ON DELETE CASCADE,
        workspace_id TEXT NOT NULL REFERENCES workspaces(id) ON DELETE CASCADE
    )""",
)


class AdaptivePlanning:
    def __init__(self, db, runs, access, inputs, read_run, input_ref, validate_inputs):
        self.db = db
        self.runs = runs
        self.access = access
        self.inputs = inputs
        self.read_run = read_run
        self.input_ref = input_ref
        self.validate_inputs = validate_inputs
        self.conversations = ConversationHistory(db)
        with db.transaction() as conn:
            for statement in SCHEMA:
                conn.execute(statement)

    def owned_run(self, workspace, run_id, token):
        self.access.require(token, workspace)
        run = self.read_run(run_id, token)
        if run.owner != workspace:
            raise HTTPException(404, "Planning run is unavailable in this workspace.")
        return run

    def selected_result(self, workspace, run_id, token):
        run = self.owned_run(workspace, run_id, token)
        if run.manifest["kind"] != "adaptive":
            raise HTTPException(422, "Select a completed adaptive planning proposal.")
        return run.result()

    def frontier(self, workspace, run_id, token):
        with self.db.transaction(write=False) as conn:
            anchor = self.owned_run(workspace, run_id, token)
            basis = anchor.manifest.get("budget_comparison_fingerprint")
            if not basis:
                raise HTTPException(422, "Choose a saved budget-constrained proposal.")
            rows = conn.execute(
                """SELECT id, manifest, json_extract(result,'$.summary') summary FROM planning_runs
                   WHERE workspace_id=? AND json_extract(manifest,'$.budget_comparison_fingerprint')=?
                   ORDER BY rowid DESC LIMIT 24""", (workspace, basis)).fetchall()
            points = []
            for row in rows:
                budget = json.loads(row["manifest"])["budget"]
                summary = json.loads(row["summary"])
                points.append({"run_id": row["id"], "limit_cents": budget["limit_cents"],
                               "wage_cent_minutes": budget["total_wage_cent_minutes"],
                               "weighted_shortage": summary["weighted_shortage"],
                               "uncovered_worker_intervals": summary["uncovered_worker_slots"]})
        def score(point):
            return point["wage_cent_minutes"], point["weighted_shortage"]

        for point in points:
            wages, shortage = score(point)
            point["efficient"] = not any(w <= wages and s <= shortage and (w < wages or s < shortage)
                                         for w, s in map(score, points))
        return {"scope": anchor.manifest["scope"], "metric": "weighted_shortage", "points": sorted(points, key=score)}

    def approval(self, workspace, run_id):
        row = self.db.one("SELECT approval FROM adaptive_approvals WHERE workspace_id=? AND run_id=?", (workspace, run_id))
        return json.loads(row["approval"]) if row else None

    def head(self, workspace, root):
        row = self.db.one("SELECT current_run_id FROM adaptive_heads WHERE workspace_id=? AND root_run_id=?", (workspace, root))
        return row["current_run_id"] if row else None

    def status(self, workspace, run_id, token):
        with self.db.transaction(write=False):
            run = self.owned_run(workspace, run_id, token)
            manifest = run.manifest
            approval = self.approval(workspace, run_id)
            root = (manifest.get("adaptive") or {}).get("root_run_id") or run_id
            verification = verification_summary(manifest.get("decision_verification"), "role_capacity", run.result())
            return {"run_id": run_id, "status": "approved" if approval else "proposed",
                    "approval": approval, "current_run_id": self.head(workspace, root),
                    "eligible": bool(manifest.get("planning_input") and manifest["kind"] in {"basic", "adaptive"}
                                     and manifest["scope"].get("role") is None and verification["verification_eligible"]),
                    **verification}

    def approve(self, workspace, run_id, token, payload):
        with self.db.transaction() as conn:
            run = self.owned_run(workspace, run_id, token)
            manifest = run.manifest
            evidence = manifest.get("planning_input")
            if not evidence or manifest["kind"] not in {"basic", "adaptive"} or manifest["scope"].get("role") is not None:
                raise HTTPException(422, "Approve commitments on a complete role-capacity plan from an approved planning input.")
            locked = payload.protected_through.isoformat() if payload.protected_through else None
            previous = self.approval(workspace, run_id)
            if previous:
                if previous["protected_through"] == locked:
                    try:
                        require_bound_receipt(manifest.get("decision_verification"), "role_capacity", run.result())
                    except ValueError as error:
                        raise HTTPException(409, "This historical approval has no current bound verification receipt. Review a newly calculated proposal.") from error
                    return previous
                raise HTTPException(409, "This plan's approval is immutable. Review a new proposal to change commitments.")
            if (formulation := manifest.get("formulation")) and formulation.get("conversation_id"):
                self.conversations.require_current_budget(token, workspace, formulation)
            approved = self.inputs.require_current(workspace, evidence["id"])
            policy = manifest.get("adaptive") or {}
            parent_run = self.owned_run(workspace, manifest["parent_run_id"], token) if policy and manifest.get("parent_run_id") else None
            try:
                verify_role_source(manifest, approved)
                if parent_run:
                    parent_approval = self.approval(workspace, parent_run.id)
                    if (not parent_approval or policy.get("parent_approval_id") != parent_approval["id"]
                            or policy.get("root_run_id") != parent_approval["root_run_id"]):
                        raise DecisionMismatch("The revision has no exact current parent approval basis.")
                    required = parent_approval.get("protected_through")
                    first_unobserved = (pd.Timestamp(max(window["end_date"] for window in approved["observation_windows"]))
                                        + pd.Timedelta(days=1)).date().isoformat()
                    if required and required >= first_unobserved and (
                            not policy.get("protected_through") or policy["protected_through"] < required):
                        raise DecisionMismatch("The revision omitted an unelapsed protected parent prefix.")
                verification = verify_saved_role(run.result(), manifest, approved["config"],
                    sorted(window["location_id"] for window in approved["observation_windows"]),
                    input_reference=self.input_ref(approved), parent=parent_run.result() if parent_run else None)
            except (DecisionMismatch, KeyError, TypeError, ValueError, AttributeError) as error:
                raise HTTPException(409, "The saved role decision failed independent approval verification.") from error
            scope = manifest["scope"]
            if locked and not scope["start"] <= locked <= scope["end"]:
                raise HTTPException(422, "The last protected date must lie inside the approved plan.")
            revision = manifest.get("adaptive") or {}
            inherited = revision.get("protected_through")
            if inherited and (locked is None or locked < inherited):
                raise HTTPException(409, "This revision must retain its existing protected commitment dates.")
            parent = manifest.get("parent_run_id") if revision else None
            root = revision.get("root_run_id") or run_id
            if parent and self.head(workspace, root) != parent:
                raise HTTPException(409, "Another proposal has already replaced this parent. Use the current approved plan.")
            approval = {"id": uuid4().hex, "workspace_id": workspace, "run_id": run_id, "root_run_id": root,
                        "parent_run_id": parent, "planning_input_id": evidence["id"], "protected_through": locked,
                        "approved_at": datetime.now(timezone.utc).isoformat(), "decision_verification": verification}
            conn.execute("INSERT INTO adaptive_approvals VALUES(?,?,?)", (run_id, workspace, dumps(approval)))
            conn.execute("INSERT INTO adaptive_heads VALUES(?,?,?) ON CONFLICT(root_run_id) "
                         "DO UPDATE SET current_run_id=excluded.current_run_id",
                         (root, run_id, workspace))
            return approval

    def prepare(self, workspace, token, request):
        with self.db.transaction(write=False):
            self.access.require(token, workspace)
            approved, demand = self.inputs.resolve(workspace, request.planning_input_id)
            parent = self.owned_run(workspace, request.parent_run_id, token) if request.parent_run_id else None
            parent_approval = self.approval(workspace, parent.id) if parent else None
            if parent and (not parent_approval or self.head(workspace, parent_approval["root_run_id"]) != parent.id):
                raise HTTPException(409, "Select the current approved parent with reviewed shift commitments.")
            old_input = self.inputs.get(workspace, parent.manifest["planning_input"]["id"]) if parent else None
        if not parent and request.budget_cents is None:
            raise HTTPException(422, "Choose an approved parent to revise or provide an explicit hard wage budget.")
        if not parent and (request.protect_days or request.prefer_existing):
            raise HTTPException(422, "A proposal without a parent has no existing shifts to protect or retain.")
        config, settings = approved["config"], approved["settings"]
        location = request.location
        locations = sorted(demand.location_id.unique().tolist())
        if parent:
            old_scope = parent.manifest["scope"]
            if request.location is not None and request.location != old_scope["location"]:
                raise HTTPException(422, "Use the parent's location scope for a matched revision.")
            location = old_scope["location"]
            old_locations = {window["location_id"] for window in old_input["observation_windows"]}
            if (any(old_input[key] != approved[key] for key in ("timezone", "bucket_minutes", "demand_units", "demand_definition"))
                    or (not location and set(locations) != old_locations)):
                raise HTTPException(422, "The revised input must use the same time resolution, timezone, demand semantics and location scope.")
            if max(window["end_date"] for window in approved["observation_windows"]) < max(
                    window["end_date"] for window in old_input["observation_windows"]):
                raise HTTPException(422, "The reviewed observation cutoff cannot move earlier than the parent's cutoff.")
        days = request.horizon_days or settings["forecast_days"]
        if days > 366:
            raise HTTPException(422, "Choose an adaptive horizon of at most 366 days.")
        try:
            origin, start, scope = planning_scope(demand, request.start_date, days, location, None, solver_config(config))
        except (ValueError, OverflowError) as exc:
            raise HTTPException(422, str(exc)) from exc
        if (start - origin).days + days > settings["forecast_days"]:
            raise HTTPException(422, "The requested dates exceed the forecast horizon approved with this input.")
        first, last = date.fromisoformat(scope["start"]), date.fromisoformat(scope["end"])
        if request.demand_adjustment and not first <= request.demand_adjustment.day <= last:
            raise HTTPException(422, "The dated demand adjustment must fall within the proposal.")

        protected_until = None
        budget_cents = request.budget_cents
        if parent:
            old_first, old_last = map(date.fromisoformat, (old_scope["start"], old_scope["end"]))
            parent_manifest = parent.manifest
            previous_policy = parent_manifest.get("adaptive") or {}
            if previous_policy.get("coverage_policy") == "require_full_coverage" and request.coverage_policy != "require_full_coverage":
                raise HTTPException(422, "The approved parent requires full coverage. This revision must keep that requirement.")
            if budget_cents is None and parent_manifest.get("budget"):
                if (first, last) != (old_first, old_last):
                    raise HTTPException(422, "Enter an explicit hard wage cap for the revised dates.")
                budget_cents = parent_manifest["budget"]["limit_cents"]
            previous_lock = (date.fromisoformat(parent_approval["protected_through"])
                             if parent_approval["protected_through"] else None)
            if previous_lock and previous_lock >= origin.date():
                first_pending = max(origin.date(), old_first)
                if first > first_pending or last < previous_lock:
                    raise HTTPException(409, "The proposal would omit unelapsed approved commitments. Include those dates.")
                protected_until = previous_lock
            if request.protect_days:
                additional = first + timedelta(days=request.protect_days - 1)
                protected_until = max(protected_until or additional, additional)
            if protected_until and (first < old_first or protected_until > old_last or protected_until > last):
                raise HTTPException(422, "Protected dates must form a prefix covered by both the parent and proposal.")
        self.validate_inputs(demand, config, settings)
        policy = {
            "root_run_id": parent_approval["root_run_id"] if parent_approval else None,
            "parent_approval_id": parent_approval["id"] if parent_approval else None,
            "observation_cutoff_date": (origin.date() - timedelta(days=1)).isoformat(),
            "cadence_days": request.cadence_days,
            "next_review_on": (first + timedelta(days=request.cadence_days)).isoformat() if request.cadence_days else None,
            "protected_through": protected_until.isoformat() if protected_until else None,
            "protected_days": (protected_until - first).days + 1 if protected_until else 0,
            "coverage_policy": request.coverage_policy,
            "budget_cents": budget_cents,
            "prefer_existing": request.prefer_existing,
            "demand_adjustment": request.demand_adjustment.model_dump(mode="json") if request.demand_adjustment else None,
            "locations": [location] if location else locations,
        }
        formulation = None
        if request.formulation_ref:
            trace = self.conversations.budget_formulation(token, workspace, request.formulation_ref)
            formulation = confirm_budget(trace, request, scope, policy)
            if formulation is None:
                raise HTTPException(422, "The reviewed form changes a requirement from chat. Review it as a separate proposal.")
        return approved, demand, parent, origin, start, scope, policy, formulation

    def execute(self, workspace, token, prepared, progress, *, guided=None):
        from planning_engine.rolling import compare_plans, replan

        approved, demand, parent, origin, start, scope, policy, formulation = prepared
        reference = self.input_ref(approved)
        config, settings = approved["config"], approved["settings"]
        parent_id = parent.id if parent else None
        runtime = {"python": platform.python_version(), "system": platform.system(), "machine": platform.machine()}
        identity = {"adaptive_version": 1, "scope": scope, "input": reference, "policy": policy,
                    "parent_run_id": parent_id, "runtime": runtime}
        if formulation:
            identity["formulation_id"] = formulation["id"]
        if guided:
            identity["guided_review"] = guided["fingerprint"]
        key = fingerprint(identity)
        solved_formulation = None

        def guard():
            self.access.require(token, workspace)
            self.inputs.require_current(workspace, approved["id"])
            if parent and self.head(workspace, policy["root_run_id"]) != parent_id:
                raise HTTPException(409, "Another plan was approved while the proposal was being calculated.")
            if formulation:
                self.conversations.require_current_budget(token, workspace, formulation)

        def publish_guard():
            guard()
            if solved_formulation:
                self.conversations.confirm_current_budget(token, workspace, solved_formulation)

        def compute():
            nonlocal solved_formulation
            selection, forecast = forecast_scope(demand, config, settings, origin, start, scope, progress)
            if forecast.empty:
                raise ValueError("No open forecast intervals are available inside this proposal.")
            if adjustment := policy["demand_adjustment"]:
                mask = forecast["bucket_start"].dt.strftime("%Y-%m-%d").eq(adjustment["day"])
                if not mask.any():
                    raise ValueError("No open forecast intervals exist on the adjusted date.")
                forecast.loc[mask, "prediction"] *= 1 + adjustment["percent"] / 100
            options = {"budget_cents": policy["budget_cents"],
                       "require_full_coverage": policy["coverage_policy"] == "require_full_coverage"}
            revision = None
            previous = None
            if parent:
                previous = parent.result()
                plan, revision = replan(previous, forecast, config, start=scope["start"], days=scope["days"],
                                        protected_days=policy["protected_days"], progress=progress,
                                        prefer_existing=policy["prefer_existing"], locations=tuple(policy["locations"]), **options)
            else:
                try:
                    plan, _ = make_plan(forecast, config, progress, include_workbook=False, **options)
                except StaffingInfeasible as error:
                    if formulation:
                        error.details["formulation_id"] = formulation["id"]
                    raise
            run_id = uuid4().hex
            assumptions = {"confidence": settings["confidence_label"], "coverage_policy": policy["coverage_policy"],
                           "demand_adjustment": policy["demand_adjustment"], "budget_cents": policy["budget_cents"]}
            manifest = run_manifest(run_id, "adaptive", approved["dataset_fingerprint"], solver_config(config), scope,
                                    {"selected_model": selection["model_name"], "settings": settings,
                                     "parameters": selection["model_parameters"]}, assumptions,
                                    dataset_id=approved["dataset_id"], revision=approved["dataset_revision"], parent=parent_id)
            manifest.update(planning_input=reference, adaptive=policy, execution_runtime=runtime)
            summary = summarize(plan, forecast)
            if formulation:
                solved_formulation = {**solved_budget(formulation, scope, policy, plan, summary), "result_run_id": run_id}
                manifest["formulation"] = solved_formulation
            if guided:
                manifest["guided_review"] = guided
            approved_locations = sorted(window["location_id"] for window in approved["observation_windows"])
            manifest["input_locations"] = approved_locations
            decision_metrics = verify_role_plan(plan, forecast, config, scope, approved_locations,
                                                policy=policy, parent=previous, timezone=approved["timezone"])
            tables = {name: records(plan[name]) for name in PLAN_TABLES}
            result = {"run_id": run_id, "run": manifest, "scope": scope, "summary": summary,
                      "dataset_id": approved["dataset_id"], "dataset_revision": approved["dataset_revision"],
                      "config": config, "model": selection["model_name"], "status": plan["status"],
                      "forecast": records(forecast), "scorecard": records(selection["scorecard"]),
                      "forecast_diagnostics": selection["scorecard"].attrs.get("diagnostics", []),
                      "download_url": f"/api/runs/{run_id}/workbook", "revision": revision, "budget": plan.get("budget"),
                      **summary, **tables}
            sheets = {"Forecast data": result["forecast"], "Role shifts": tables["shifts"],
                      "Ordinary coverage": tables["coverage"], "Fixed coverage": tables["fixed_coverage"],
                      "Shortages": tables["shortages"]}
            if formulation:
                sheets["Requirement trace"] = manifest["formulation"]["requirements"]
            if guided:
                sheets["Guided inputs"] = [{"field": field, **row} for field, row in guided["evidence"].items()]
            if revision:
                root = self.owned_run(workspace, policy["root_run_id"], token)
                original = (revision if root.id == parent_id else
                            compare_plans(root.result(), result, locations=tuple(policy["locations"])))
                result["original_comparison"] = original["comparison"]
                sheets["Baseline forecast"] = previous["forecast"]
                sheets["Revision comparison"] = [revision["comparison"]]
                sheets["Original comparison"] = [original["comparison"]]
                sheets["Shift changes"] = revision["shift_changes"]
                sheets["Matched wages"] = revision["matched_wage_rows"]
            if plan.get("budget"):
                manifest["budget"] = plan["budget"]
                manifest["budget_comparison_fingerprint"] = fingerprint([
                    reference, scope, parent_id, policy["parent_approval_id"], policy["protected_through"],
                    policy["coverage_policy"], policy["prefer_existing"], fingerprint(forecast), runtime,
                ])
            receipt = bind_receipt("role_capacity", result,
                                   role_input_context(manifest, config, approved_locations, previous),
                                   decision_metrics, eligible=decision_metrics["eligible_for_approval"])
            result["decision_verification"] = manifest["decision_verification"] = receipt
            sheets["Decision verification"] = [{"check": key, "value": value} for key, value in receipt.items()]
            progress(94, "Writing the immutable proposal workbook")
            book = with_run_metadata(write_plan_workbook(forecast, plan), manifest, summary, sheets)
            return PlanningRun(run_id, workspace, dumps(manifest), dumps(result), book)

        guard()
        return self.runs.execute(workspace, key, compute, commit_guard=publish_guard)


def install_adaptive(app, service, submit_job, job_response):
    router = APIRouter(prefix="/api/workspaces/{workspace}/adaptive", tags=["adaptive planning"])

    @router.post("/proposals", response_model=job_response, status_code=202)
    def propose(workspace: str, payload: ProposalRequest, http: Request):
        token = actor(http)
        ready = service.prepare(workspace, token, payload)
        return submit_job(workspace, token, lambda progress: {"run_id": service.execute(workspace, token, ready, progress).id})

    @router.get("/runs/{run_id}/approval")
    def get_approval(workspace: str, run_id: str, http: Request):
        return service.status(workspace, run_id, actor(http))

    @router.post("/runs/{run_id}/approval", status_code=201)
    def approve_run(workspace: str, run_id: str, payload: ApprovalRequest, http: Request):
        return service.approve(workspace, run_id, actor(http), payload)

    @router.get("/runs/{run_id}/budget-frontier")
    def budget_frontier(workspace: str, run_id: str, http: Request):
        return service.frontier(workspace, run_id, actor(http))

    app.include_router(router)
