"""Durable, workspace-scoped named schedules and exact commitment approvals."""
from collections import defaultdict
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta, timezone
from hashlib import sha256
from io import StringIO
from threading import BoundedSemaphore
from typing import Annotated, Literal
from uuid import uuid4
import csv
import json

import pandas as pd
import scipy
from fastapi import APIRouter, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import Response
from pydantic import Field, ValidationError, model_validator

from backend.decision_verification import DecisionMismatch, verify_named_result
from backend.role_verification import table as verified_table, verify_role_source
from backend.verification_receipts import bind_receipt, named_context, require_bound_receipt, verification_summary
from backend.named_scheduling import compile_named_source
from backend.planning_runs import PlanningRun, dumps, fingerprint, records
from backend.session_access import actor
from backend.workforce_changes import Identifier, WorkforceChanges, add_workforce_change_routes
from backend.workforce_export import build_workforce_workbook
from backend.workforce_inputs import (MAX_IMPORT_BYTES, TEMPLATES, parse_availability, parse_roster, validate_roster_scope,
                                      validation_message, worker_profiles)
from planning_engine.frontier import calculate_repair_frontier
from planning_engine.workflow import solver_config
from staffing_optimizer import shortage_ledger, validate_fixed_coverage, validate_requirements
from planning_engine.named import MAX_BUDGET_CENTS, MAX_CHOICES, NamedRoster, PolicyInput, ProtectedShift, solve_named, split_by_week


Kind = Literal["roster", "availability"]
MediaType = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"


class ScheduleRequest(PolicyInput):
    source_run_id: Identifier
    roster_id: Identifier
    availability_id: Identifier
    parent_schedule_id: Identifier | None = None
    budget_cents: Annotated[int, Field(ge=0, le=MAX_BUDGET_CENTS, strict=True)] | None = None
    coverage_policy: Literal["required", "minimize_shortages"] = "required"
    availability_change_id: Identifier | None = None
    release_id: Identifier | None = None
    repair_objective: Literal["minimum_disruption", "lowest_cost", "minimum_affected_employees"] | None = None
    maximum_affected_employees: Annotated[int, Field(ge=0, le=2 * MAX_CHOICES, strict=True)] | None = None
    minimum_retained_assignments: Annotated[int, Field(ge=0, le=MAX_CHOICES, strict=True)] | None = None

    @model_validator(mode="after")
    def repair_scope(self):
        if (self.availability_change_id is None) != (self.repair_objective is None) or (
                self.release_id is not None and self.availability_change_id is None):
            raise ValueError("A release or explicit repair objective requires a confirmed availability change and its parent.")
        if self.availability_change_id is not None and self.parent_schedule_id is None:
            raise ValueError("Select the exact approved parent schedule for repair.")
        if self.availability_change_id is None and (
            self.maximum_affected_employees is not None or self.minimum_retained_assignments is not None
        ):
            raise ValueError("A stability target requires a confirmed availability change and its approved parent.")
        return self


class ApprovalRequest(PolicyInput):
    protected_assignment_ids: tuple[Identifier, ...] = Field(max_length=250)


class RepairFrontierRequest(PolicyInput):
    availability_change_id: Identifier
    release_id: Identifier | None = None
    budget_cents: Annotated[int, Field(ge=0, le=MAX_BUDGET_CENTS, strict=True)] | None = None
    maximum_assignment_edits: Annotated[int, Field(ge=0, le=2 * MAX_CHOICES, strict=True)] | None = None
    include_stability: bool = False
    maximum_affected_employees: Annotated[int, Field(ge=0, le=2 * MAX_CHOICES, strict=True)] | None = None
    minimum_retained_assignments: Annotated[int, Field(ge=0, le=MAX_CHOICES, strict=True)] | None = None


@dataclass(frozen=True)
class ScheduleContext:
    source: PlanningRun
    scope: dict
    evidence: dict
    roster: dict
    availability: dict
    previous: dict | None
    basis: dict
    cutoff: str
    change: dict | None
    pending: list
    elapsed: list
    budget: int | None
    obligations: list
    outstanding: int


SCHEMA = (
    """CREATE TABLE IF NOT EXISTS workforce_snapshots (
        id TEXT PRIMARY KEY, workspace_id TEXT NOT NULL REFERENCES workspaces(id) ON DELETE CASCADE,
        kind TEXT NOT NULL CHECK (kind IN ('roster', 'availability')), version INTEGER NOT NULL,
        snapshot TEXT NOT NULL, UNIQUE (workspace_id, kind, version)
    )""",
    """CREATE TABLE IF NOT EXISTS workforce_schedules (
        id TEXT PRIMARY KEY, workspace_id TEXT NOT NULL REFERENCES workspaces(id) ON DELETE CASCADE,
        request_key TEXT NOT NULL, body TEXT NOT NULL, result TEXT NOT NULL, provenance TEXT NOT NULL,
        workbook BLOB NOT NULL, UNIQUE (workspace_id, request_key)
    )""",
    """CREATE TABLE IF NOT EXISTS workforce_approvals (
        schedule_id TEXT PRIMARY KEY REFERENCES workforce_schedules(id) ON DELETE CASCADE,
        approval TEXT NOT NULL, workbook BLOB NOT NULL
    )""",
    """CREATE TABLE IF NOT EXISTS workforce_heads (
        root_schedule_id TEXT PRIMARY KEY REFERENCES workforce_schedules(id) ON DELETE CASCADE,
        current_schedule_id TEXT NOT NULL REFERENCES workforce_schedules(id) ON DELETE CASCADE
    )""",
    *[f"""CREATE TRIGGER IF NOT EXISTS immutable_{table} BEFORE UPDATE ON {table}
           BEGIN SELECT RAISE(ABORT, 'Workforce versions and evidence are immutable'); END"""
      for table in ("workforce_snapshots", "workforce_schedules", "workforce_approvals")],
)


def named_diagnosis(failure):
    status, code = failure["solver_status"], failure["code"]
    if status != "infeasible":
        return {"conclusion": "undetermined"}
    descriptions = {
        "protected_commitment_conflict": "An exact approved assignment conflicts with the current scope or workforce evidence.",
        "protected_wages_exceed_cap": "Protected assignment wages alone exceed the cap.",
        "committed_obligations_exceed_cap": "Protected assignment wages and confirmed cancellation pay exceed the cap.",
        "budget_infeasible": "The wage cap conflicts with the selected coverage policy and hard roster constraints.",
        "workforce_infeasible": "The roster and staffing requirements are infeasible before the wage cap can provide a remedy.",
    }
    diagnosis = {
        "conclusion": "proven_infeasible",
        "conflicting_group": descriptions.get(code, failure["reason"]),
        "unchanged_constraints": "Protected commitments, employee eligibility and approved work limits",
    }
    if failure.get("budget", {}).get("minimum_budget_cents") is not None:
        diagnosis["proof"] = "The solver established the minimum paid wages under the selected policy."
    elif failure.get("work_time_conflicts"):
        diagnosis["proof"] = "Approved outside-plan paid time already exceeds the recorded working-time limit."
    elif capacity := failure.get("capacity_evidence"):
        if capacity["findings"]:
            diagnosis["proof"] = "At least one required interval exceeds a proved upper bound on usable staffing."
        else:
            diagnosis["proof"] = "The joint model is infeasible. Individual interval bounds did not isolate the conflict."
    return diagnosis


def verified_guided_review(change):
    if not change or not (trace := change.get("guided_review")):
        return None

    def absence_key(row):
        return (row["worker_id"], row["operation"], row["location_id"],
                datetime.fromisoformat(row["start"]), datetime.fromisoformat(row["end"]))

    canonical = trace["canonical"]
    confirmed = change.get("changes") or [change["change"]]
    source_revision = fingerprint([change["parent_approval_id"], change["roster_id"], change["availability_id"]])
    if (trace["fingerprint"] != fingerprint({key: value for key, value in trace.items() if key != "fingerprint"})
            or trace["source_id"] != change["parent_schedule_id"]
            or trace["source_revision"] != source_revision
            or canonical["parent_schedule_id"] != change["parent_schedule_id"]
            or {absence_key(row) for row in canonical["changes"]} != {absence_key(row) for row in confirmed}):
        raise HTTPException(409, "The guided requirements do not reconcile to the confirmed availability change.")
    return trace


def now():
    return datetime.now(timezone.utc).isoformat()


def public_url(workspace, schedule_id):
    return f"/api/workspaces/{workspace}/workforce/schedules/{schedule_id}/workbook"


def material_scope(approved, manifest):
    scope = manifest["scope"]
    return {"timezone": approved["timezone"], "bucket_minutes": approved["bucket_minutes"],
            "demand_definition": approved["demand_definition"], "demand_units": approved["demand_units"],
            "role_ids": sorted(role["role_id"] for role in approved["config"]["roles"]),
            "locations": [scope["location"]] if scope["location"] else
            sorted(entry["location_id"] for entry in approved["observation_windows"])}


def assignment_key(row):
    return fingerprint([row[key] for key in ("worker_id", "location_id", "role_id", "coverage_start", "coverage_end",
                                            "shift_start", "shift_end", "hourly_wage_cents")])[:32]


def exact_commitment(row, schedule, approval_id):
    return {"id": row["id"], "worker_id": row["worker_id"], "location_id": row["location_id"], "role_id": row["role_id"],
            "coverage_start": row["coverage_start"], "coverage_end": row["coverage_end"], "paid_start": row["shift_start"],
            "paid_end": row["shift_end"], "paid_minutes": row["paid_minutes"], "hourly_wage_cents": row["hourly_wage_cents"],
            "source_schedule_id": schedule["id"], "source_run_id": schedule["source_run_id"],
            "approval_id": approval_id, "commitment_version": uuid4().hex}


def solver_shift(row, *, prior_assignment=False):
    item = {key: row[key] for key in ("worker_id", "role_id", "location_id", "coverage_start", "coverage_end", "hourly_wage_cents")}
    item["paid_start"] = row["shift_start" if prior_assignment else "paid_start"]
    item["paid_end"] = row["shift_end" if prior_assignment else "paid_end"]
    return item


def add_reconciliation(prior, current, previous_scope, current_scope):
    def dates(scope):
        return {day.date().isoformat() for day in pd.date_range(scope["start"], scope["end"])}

    def coordinates(result):
        return {(row["location_id"], row["bucket_start"]) for row in result["shortages"]}

    def totals(result, selected, common=None):
        rows = [row for row in result["assignments"] if row["coverage_start"][:10] in selected]
        shortages = sum(row["uncovered_worker_slots"] for row in result["shortages"] if row["bucket_start"][:10] in selected
                        and (common is None or (row["location_id"], row["bucket_start"]) in common))
        return {"assignments": len(rows), "wage_cent_minutes": sum(row["labor_cost_sixtieth_cents"] for row in rows),
                "paid_minutes": sum(row["paid_minutes"] for row in rows), "uncovered_worker_slots": shortages}

    previous, updated = dates(previous_scope), dates(current_scope)
    matched, appended = previous & updated, updated - previous
    then = {key for key in coordinates(prior) if key[1][:10] in matched}
    current_grid = {key for key in coordinates(current) if key[1][:10] in matched}
    common = then & current_grid
    original_ids = {row["id"] for row in prior["assignments"] if row["coverage_start"][:10] in matched}
    revised_ids = {row["id"] for row in current["assignments"] if row["coverage_start"][:10] in matched}
    return {"matched_dates": sorted(matched), "appended_dates": sorted(appended),
            "previous_matched": totals(prior, matched, common), "current_matched": totals(current, matched, common),
            "appended": totals(current, appended), "common_intervals": len(common),
            "previous_only_intervals": len(then - current_grid), "current_only_intervals": len(current_grid - then),
            "removed_assignment_ids": sorted(original_ids - revised_ids), "added_assignment_ids": sorted(revised_ids - original_ids)}


class Workforce:
    def __init__(self, db, access, read_run, inputs):
        self.db, self.access, self.read_run, self.inputs = db, access, read_run, inputs
        self.capacity = BoundedSemaphore(1)
        with db.transaction() as conn:
            for instruction in SCHEMA:
                conn.execute(instruction)
        self.changes = WorkforceChanges(self)

    def latest(self, workspace, kind):
        row = self.db.one("SELECT snapshot FROM workforce_snapshots WHERE workspace_id=? AND kind=? ORDER BY version DESC LIMIT 1",
                          (workspace, kind))
        return json.loads(row["snapshot"]) if row else None

    def snapshot(self, workspace, kind, identifier):
        row = self.db.one("SELECT snapshot FROM workforce_snapshots WHERE workspace_id=? AND kind=? AND id=?",
                          (workspace, kind, identifier))
        if row is None:
            raise HTTPException(404, "Workforce snapshot not found in this workspace.")
        return json.loads(row["snapshot"])

    def save_snapshot(self, workspace, token, kind, content, source):
        with self.db.transaction() as conn:
            self.access.require(token, workspace)
            latest = self.latest(workspace, kind)
            if kind == "availability":
                if self.latest(workspace, "roster")["id"] != content["roster_id"]:
                    raise HTTPException(409, "The active roster changed. Import availability against the latest roster version.")
            elif approved := self.inputs.latest(workspace):
                validate_roster_scope(content, self.inputs.require_current(workspace, approved["id"]))
            content_hash = fingerprint(content)
            if latest and latest["fingerprint"] == content_hash:
                return latest
            record = {**content, "id": uuid4().hex, "version": latest["version"] + 1 if latest else 1,
                      "fingerprint": content_hash, "created_at": now(), "source": source}
            conn.execute("INSERT INTO workforce_snapshots VALUES(?,?,?,?,?)",
                         (record["id"], workspace, kind, record["version"], dumps(record)))
            return record

    def schedule(self, workspace, identifier):
        row = self.db.one("SELECT body, result, provenance FROM workforce_schedules WHERE workspace_id=? AND id=?",
                          (workspace, identifier))
        if row is None:
            raise HTTPException(404, "Named schedule not found in this workspace.")
        result, provenance = json.loads(row["result"]), json.loads(row["provenance"])
        body = self.with_status(json.loads(row["body"]), result)
        return {"schedule": body, "result": result, "provenance": provenance}

    def with_status(self, body, result):
        found = self.db.one("SELECT approval FROM workforce_approvals WHERE schedule_id=?", (body["id"],))
        approval = json.loads(found["approval"]) if found else None
        current = self.head(body["root_schedule_id"])
        lifecycle = ("approved" if current == body["id"] else "superseded") if approval else "proposed"
        return {**body, "status": lifecycle, "approval": approval, "current_schedule_id": current,
                **verification_summary(result.get("decision_verification"), "named_schedule", result)}

    def head(self, root):
        found = self.db.one("SELECT current_schedule_id FROM workforce_heads WHERE root_schedule_id=?", (root,))
        return found["current_schedule_id"] if found else None

    def active_inputs(self, workspace, roster_id, availability_id):
        roster = self.snapshot(workspace, "roster", roster_id)
        availability = self.snapshot(workspace, "availability", availability_id)
        if (self.latest(workspace, "roster")["id"] != roster_id or self.latest(workspace, "availability")["id"] != availability_id or
                availability["roster_id"] != roster_id):
            raise HTTPException(409, "Review the current roster and availability imported for that exact roster version.")
        return roster, availability

    def list_workspace(self, workspace, token):
        with self.db.transaction(write=False) as conn:
            self.access.require(token, workspace)
            roster, availability = self.latest(workspace, "roster"), self.latest(workspace, "availability")
            rows = conn.execute("SELECT body,result FROM workforce_schedules WHERE workspace_id=? ORDER BY rowid DESC LIMIT 100",
                                (workspace,)).fetchall()
            return {"roster": roster, "availability": availability if availability and availability["roster_id"] == roster["id"] else None,
                    "schedules": [self.with_status(json.loads(row["body"]), json.loads(row["result"])) for row in rows]}

    def budget_alternatives(self, workspace, token, identifier):
        with self.db.transaction(write=False) as conn:
            self.access.require(token, workspace)
            anchor = self.schedule(workspace, identifier)["schedule"]
            if anchor["budget_cents"] is None:
                raise HTTPException(422, "Choose a saved named proposal with an explicit hard wage cap.")
            basis = ("source_run_id", "roster_id", "availability_id", "parent_schedule_id", "coverage_policy", "release_id")
            query = " AND ".join(f"json_extract(body,'$.{key}') IS ?" for key in basis)
            rows = conn.execute(f"SELECT id, body, result FROM workforce_schedules WHERE workspace_id=? "
                                "AND json_extract(body,'$.budget_cents') IS NOT NULL AND " + query +
                                " ORDER BY rowid DESC LIMIT 24", (workspace, *(anchor.get(key) for key in basis))).fetchall()
            points = []
            for row in rows:
                result = json.loads(row["result"])
                points.append({"schedule_id": row["id"], "limit_cents": json.loads(row["body"])["budget_cents"],
                               "wage_cent_minutes": result.get("total_wage_cent_minutes", result["labor_cost_sixtieth_cents"]),
                               "weighted_shortage": result["weighted_shortage"],
                               "uncovered_worker_intervals": result["uncovered_worker_slots"]})
        def criteria(point):
            return point["wage_cent_minutes"], point["weighted_shortage"]

        for point in points:
            wage, shortage = criteria(point)
            point["efficient"] = not any(w <= wage and s <= shortage and (w < wage or s < shortage) for w, s in map(criteria, points))
        return {"scope": anchor["scope"], "metric": "weighted_shortage", "points": sorted(points, key=criteria)}

    def check_current_parent(self, parent):
        if parent and (not parent["approval"] or self.head(parent["root_schedule_id"]) != parent["id"]):
            raise HTTPException(409, "Choose the current approved named schedule as the revision parent.")

    def setup(self, workspace, token, spec):
        with self.db.transaction(write=False):
            self.access.require(token, workspace)
            source = self.read_run(spec.source_run_id, token)
            if source.owner != workspace:
                raise HTTPException(404, "Forecast run not found in this workspace.")
            manifest = source.manifest
            evidence = manifest.get("planning_input")
            if manifest["kind"] not in {"basic", "adaptive"} or not evidence or manifest["scope"].get("role") is not None:
                raise HTTPException(422, "Choose a saved role-capacity run from an approved input using all applicable roles.")
            approved = self.inputs.require_current(workspace, evidence["id"])
            try:
                require_bound_receipt(manifest.get("decision_verification"), "role_capacity", source.result())
                verify_role_source(manifest, approved)
                if manifest["configuration"] != solver_config(approved["config"]):
                    raise ValueError("The source run changes the approved staffing configuration.")
            except (ValueError, DecisionMismatch) as error:
                raise HTTPException(409, "Use a newly verified source run with the approved staffing configuration.") from error
            roster, availability = self.active_inputs(workspace, spec.roster_id, spec.availability_id)
            parent = self.schedule(workspace, spec.parent_schedule_id) if spec.parent_schedule_id else None
            self.check_current_parent(parent["schedule"] if parent else None)
            if parent:
                try:
                    receipt = require_bound_receipt(parent["result"].get("decision_verification"), "named_schedule", parent["result"])
                    if (parent["provenance"].get("decision_verification") != receipt
                            or parent["schedule"]["approval"].get("result_fingerprint") != fingerprint(parent["result"])):
                        raise ValueError("The parent result differs from its approved verification evidence.")
                except ValueError as error:
                    raise HTTPException(409, "The parent needs a current bound verification receipt before consequential revision.") from error
        scope = manifest["scope"]
        if availability["start_date"] > scope["start"] or availability["end_date"] < scope["end"]:
            raise HTTPException(422, "Select an availability snapshot covering every date of the forecast run.")
        validate_roster_scope(roster, approved)
        basis = material_scope(approved, manifest)
        cutoff = max(entry["end_date"] for entry in approved["observation_windows"])
        return source, manifest, roster, availability, parent, basis, cutoff

    def get_locks(self, previous, scope, basis, cutoff, roster, spec, released=()):
        if not previous:
            return [], [], spec.budget_cents
        earlier = previous["schedule"]
        if (previous["provenance"]["scope_basis"] != basis or earlier["scope"]["location"] != scope["location"] or
                roster["workweek_start_weekday"] != previous["provenance"]["workweek_start_weekday"]):
            raise HTTPException(422, "Use the same locations, role catalog, workweek, timezone, resolution and demand definition as the parent.")
        if cutoff < previous["provenance"]["observation_cutoff"] or scope["start"] < earlier["scope"]["start"]:
            raise HTTPException(422, "The observation cutoff and the revision period cannot go backward.")
        if earlier["coverage_policy"] == "required" and spec.coverage_policy != "required":
            raise HTTPException(422, "The approved parent requires full coverage. A revision cannot relax that requirement.")
        budget = spec.budget_cents
        if budget is None and earlier["budget_cents"] is not None:
            if any(scope[key] != earlier["scope"][key] for key in ("start", "end")):
                raise HTTPException(422, "Enter an explicit budget for the changed dates of this budgeted schedule.")
            budget = earlier["budget_cents"]
        first_unobserved = datetime.combine(date.fromisoformat(cutoff) + timedelta(days=1), time())
        pending, elapsed = [], list(previous["provenance"].get("elapsed_commitments", []))
        for item in earlier["approval"]["commitments"]:
            if item["id"] in released:
                continue
            if datetime.fromisoformat(item["paid_end"]) <= first_unobserved:
                elapsed.append(item)
            elif not scope["start"] <= item["coverage_start"][:10] <= scope["end"]:
                raise HTTPException(409, "The revised forecast would omit an unelapsed approved assignment. Include that assignment's date.")
            else:
                pending.append(item)
        return pending, elapsed, budget

    def prepare_schedule(self, workspace, token, spec):
        source, manifest, roster, availability, previous, basis, cutoff = self.setup(workspace, token, spec)
        scope = manifest["scope"]
        with self.db.transaction(write=False):
            change, release = self.changes.repair_context(workspace, spec, previous)
        released = {item["assignment_id"] for item in release["commitments"]} if release else set()
        pending, elapsed, budget = self.get_locks(previous, scope, basis, cutoff, roster, spec, released)
        evidence = manifest["planning_input"]
        historical_costs = previous["provenance"].get("cancellation_obligations", []) if previous else []
        if any(item["cancellation_pay_cents"] for item in historical_costs) and any(
            scope[key] != previous["schedule"]["scope"][key] for key in ("start", "end")
        ):
            raise HTTPException(422, "Keep the same budget dates while this approved schedule has recorded cancellation pay.")
        obligations = historical_costs + ([{**entry, "release_id": release["id"], "reason": release["reason"],
                                           "release_approval_id": release["approval"]["id"]}
                                          for entry in release["commitments"]] if release else [])
        self.validate_obligations(workspace, obligations, previous["schedule"]["root_schedule_id"] if previous else None)
        outstanding = sum(item["cancellation_pay_cents"] * 60 for item in obligations)
        if outstanding > 60 * MAX_BUDGET_CENTS:
            raise HTTPException(422, "Keep cumulative cancellation obligations within the supported wage range.")
        return ScheduleContext(source, scope, evidence, roster, availability, previous, basis, cutoff,
                               change, pending, elapsed, budget, obligations, outstanding)

    def validate_obligations(self, workspace, obligations, root):
        """Reconcile every amount to its exact independently retained release approval."""
        seen = set()
        for obligation in obligations:
            key = obligation.get("release_id"), obligation.get("assignment_id")
            if None in key or key in seen:
                raise HTTPException(409, "Cancellation obligations need unique exact authorized release references.")
            seen.add(key)
            release = self.changes.read(workspace, "release", key[0])
            event = release.get("approval")
            body = {name: value for name, value in release.items()
                    if name not in {"id", "created_at", "review_fingerprint", "status", "approval", "revision"}}
            if (not event or release.get("root_schedule_id") != root
                    or event.get("review_fingerprint") != release["review_fingerprint"]
                    or fingerprint(body) != release["review_fingerprint"]):
                raise HTTPException(409, "A cancellation obligation has no intact approved release in this lineage.")
            entries = {row["assignment_id"]: row for row in release["commitments"]}
            entry = entries.get(key[1])
            expected = {**entry, "release_id": release["id"], "reason": release["reason"],
                        "release_approval_id": event["id"]} if entry else None
            approved_parent = self.db.one("SELECT approval FROM workforce_approvals WHERE schedule_id=?", (release["parent_schedule_id"],))
            parent_approval = json.loads(approved_parent["approval"]) if approved_parent else None
            if (obligation != expected or not parent_approval
                    or not (parent_approval["id"] == release["parent_approval_id"] == event.get("parent_approval_id"))
                    or next((row for row in parent_approval["commitments"] if row["id"] == key[1]), None) != entry["original"]):
                raise HTTPException(409, "Cancellation pay or its exact original approved commitment changed.")

    @contextmanager
    def solver_slot(self):
        if not self.capacity.acquire(blocking=False):
            raise HTTPException(409, "A named schedule is being calculated. Try again when it finishes.")
        try:
            yield
        finally:
            self.capacity.release()

    def prepare_model(self, context, coverage_policy):
        workforce = NamedRoster.model_validate({
            "timezone": context.roster["timezone"], "workweek_start_weekday": context.roster["workweek_start_weekday"],
            "workers": worker_profiles(context.roster, context.availability), "coverage_policy": coverage_policy,
            "protected_shifts": [solver_shift(row) for row in context.pending],
        })
        forecast, requirements, fixed, constraints = compile_named_source(context.source)
        paid_start = forecast["bucket_start"].min() - pd.Timedelta(minutes=constraints.pre_shift_buffer_minutes)
        paid_end = forecast["bucket_start"].max() + pd.Timedelta(minutes=constraints.bucket_minutes + constraints.post_shift_buffer_minutes)
        elapsed = validate_elapsed_minutes(context.elapsed, paid_start.to_pydatetime(), paid_end.to_pydatetime(),
                                           context.roster, context.availability)
        return forecast, requirements, fixed, constraints, workforce, elapsed

    @staticmethod
    def verification_context(context, spec, elapsed, identifier):
        previous = context.previous["schedule"] if context.previous else None
        return named_context(context.source.id, context.source.result(), context.evidence, context.roster,
            context.availability, context.scope, spec.coverage_policy, context.budget,
            context.pending, elapsed, context.obligations,
            parent_id=previous["id"] if previous else None,
            parent_approval_id=previous["approval"]["id"] if previous else None,
            repair_objective=spec.repair_objective, maximum_affected_employees=spec.maximum_affected_employees,
            minimum_retained_assignments=spec.minimum_retained_assignments, proposal_id=identifier)

    def verify_saved_schedule(self, workspace, token, identifier, found):
        schedule, result, provenance = found["schedule"], found["result"], found["provenance"]
        if schedule.get("id") != identifier:
            raise DecisionMismatch("The named proposal identity changed.")
        spec = ScheduleRequest.model_validate({key: schedule[key] for key in ScheduleRequest.model_fields if key in schedule})
        context = self.prepare_schedule(workspace, token, spec)
        forecast, requirements, fixed, constraints, workforce, elapsed = self.prepare_model(context, spec.coverage_policy)
        expected = {"planning_input": context.evidence, "scope_basis": context.basis,
            "observation_cutoff": context.cutoff, "workweek_start_weekday": context.roster["workweek_start_weekday"],
            "forecast_fingerprint": fingerprint(forecast), "requirements_fingerprint": fingerprint(requirements),
            "roster_fingerprint": context.roster["fingerprint"], "availability_fingerprint": context.availability["fingerprint"],
            "retained_commitments": context.pending, "elapsed_commitments": elapsed,
            "cancellation_obligations": context.obligations}
        if any(provenance.get(key, [] if isinstance(value, list) else None) != value for key, value in expected.items()):
            raise DecisionMismatch("The named proposal provenance differs from its authoritative sources.")
        if schedule["scope"] != context.scope or schedule["budget_cents"] != context.budget:
            raise DecisionMismatch("The saved named scope or wage cap differs from the reviewed sources.")
        input_context = self.verification_context(context, spec, elapsed, identifier)
        receipt = require_bound_receipt(result.get("decision_verification"), "named_schedule", result, input_context)
        if provenance.get("decision_verification") != receipt:
            raise DecisionMismatch("The named result and provenance carry different verification receipts.")
        names = {row["worker_id"]: row["display_name"] for row in context.roster["employees"]}
        for row in result["assignments"]:
            if row.get("id") != assignment_key(row) or row.get("display_name") != names.get(row.get("worker_id")):
                raise DecisionMismatch("A named assignment identity or employee label changed.")
        if set(schedule["inherited_assignment_ids"]) != {row["id"] for row in context.pending}:
            raise DecisionMismatch("The saved named proposal changed its inherited commitments.")
        reported = dict(result)
        reported["shifts"] = verified_table(result["assignments"])
        ordinary = validate_requirements(requirements, constraints)
        floors = validate_fixed_coverage(fixed, constraints)
        reported["coverage"] = verified_table(result["coverage"], [*ordinary.columns, "scheduled_headcount", "shortage_headcount"])
        reported["fixed_coverage"] = verified_table(result["fixed_coverage"], [*floors.columns, "scheduled_headcount", "shortage_headcount"])
        ledger = shortage_ledger(reported["coverage"], reported["fixed_coverage"])
        reported["shortages"] = verified_table(result["shortages"], ledger.columns).reindex(columns=ledger.columns)
        reference = self.repair_reference(context.previous) if spec.repair_objective else None
        metrics = verify_named_result(reported, requirements, fixed, constraints, workforce, context.budget,
            context.obligations, repair_reference=reference,
            maximum_affected_employees=spec.maximum_affected_employees,
            minimum_retained_assignments=spec.minimum_retained_assignments)
        return bind_receipt("named_schedule", result, input_context, metrics)

    @staticmethod
    def repair_reference(previous):
        return tuple(ProtectedShift.model_validate(solver_shift(row, prior_assignment=True))
                     for row in previous["result"]["assignments"])

    def repair_frontier(self, workspace, token, request):
        with self.db.transaction(write=False):
            self.access.require(token, workspace)
            change = self.changes.read(workspace, "availability", request.availability_change_id)
            if not change["approval"]:
                raise HTTPException(409, "Confirm the availability change before comparing repair trade-offs.")
            parent = self.schedule(workspace, change["parent_schedule_id"])["schedule"]
            if parent["coverage_policy"] != "required":
                raise HTTPException(422, "Compare repair trade-offs only for a parent that requires full coverage.")
            spec = ScheduleRequest(source_run_id=change["source_run_id"], roster_id=change["roster_id"],
                                   availability_id=change["approval"]["availability_id"],
                                   parent_schedule_id=change["parent_schedule_id"], coverage_policy="required",
                                   availability_change_id=change["id"], release_id=request.release_id,
                                   budget_cents=request.budget_cents, repair_objective="minimum_disruption")
            context = self.prepare_schedule(workspace, token, spec)
        with self.solver_slot():
            _, requirements, fixed, constraints, workforce, _ = self.prepare_model(context, spec.coverage_policy)
            prior = self.repair_reference(context.previous)

            def verify_result(result, *, verification_budget_cents=context.budget, **limits):
                return verify_named_result(result, requirements, fixed, constraints, workforce, verification_budget_cents,
                                           context.obligations, repair_reference=prior, **limits)

            try:
                comparison = calculate_repair_frontier(
                    requirements, workforce, constraints, fixed, prior=prior, budget_cents=context.budget,
                    outstanding_wage_cent_minutes=context.outstanding, maximum_assignment_edits=request.maximum_assignment_edits,
                    include_stability=request.include_stability, maximum_affected_employees=request.maximum_affected_employees,
                    minimum_retained_assignments=request.minimum_retained_assignments, verify=verify_result,
                )
            except DecisionMismatch as error:
                raise HTTPException(409, f"Named decision verification failed during comparison. {error}") from error
        with self.db.transaction(write=False):
            self.fresh(workspace, token, spec, context.evidence["id"], parent)
            self.changes.repair_context(workspace, spec, context.previous)
        return {**comparison, "scope": context.scope, "parent_schedule_id": parent["id"],
                "approved_parent_budget_cents": parent["budget_cents"],
                "availability_change_id": change["id"], "release_id": spec.release_id,
                "source_run_id": context.source.id, "planning_input_id": context.evidence["id"]}

    def propose(self, workspace, token, spec):
        context = self.prepare_schedule(workspace, token, spec)
        source, scope, evidence = context.source, context.scope, context.evidence
        roster, availability, previous = context.roster, context.availability, context.previous
        basis, cutoff, change = context.basis, context.cutoff, context.change
        pending, budget, obligations, outstanding = context.pending, context.budget, context.obligations, context.outstanding
        guided_review = verified_guided_review(change)
        request = spec.model_dump(mode="json", exclude={"budget_cents"})
        stability_limits = {
            key: getattr(spec, key) for key in ("maximum_affected_employees", "minimum_retained_assignments")
            if getattr(spec, key) is not None
        }
        for key in ("availability_change_id", "release_id", "repair_objective",
                    "maximum_affected_employees", "minimum_retained_assignments"):
            if request[key] is None:
                del request[key]
        identity = fingerprint([request, budget])
        existing = self.db.one("SELECT id FROM workforce_schedules WHERE workspace_id=? AND request_key=?", (workspace, identity))
        if existing:
            return self.schedule(workspace, existing["id"])
        with self.solver_slot():
            forecast, requirements, fixed, constraints, workforce, elapsed = self.prepare_model(context, spec.coverage_policy)
            options = {"budget_cents": budget}
            if outstanding:
                options["outstanding_wage_cent_minutes"] = outstanding
            repair_reference = self.repair_reference(previous) if spec.repair_objective else None
            if spec.repair_objective:
                options.update(repair_reference=repair_reference, cost_first=spec.repair_objective == "lowest_cost",
                               worker_first=spec.repair_objective == "minimum_affected_employees", **stability_limits)
            solved = solve_named(requirements, workforce, constraints, fixed, **options)
        with self.db.transaction(write=False):
            self.fresh(workspace, token, spec, evidence["id"], previous["schedule"] if previous else None)
        if solved["solver_status"] != "optimal":
            failure = {key: value for key, value in solved.items() if key != "experimental"}
            failure["diagnosis"] = named_diagnosis(failure)
            return failure
        try:
            decision_check = verify_named_result(solved, requirements, fixed, constraints, workforce, budget, obligations,
                                                 repair_reference=repair_reference, **stability_limits)
        except DecisionMismatch as error:
            raise HTTPException(409, f"Named decision verification failed before saving the proposal. {error}") from error

        result = json.loads(dumps({name: records(value) if isinstance(value, pd.DataFrame) else value for name, value in solved.items()
                                  if name != "experimental"}))
        result["status"] = "OPTIMAL_NAMED_SCHEDULE"
        display_names = {row["worker_id"]: row["display_name"] for row in roster["employees"]}
        result["assignments"] = [{**row, "id": assignment_key(row), "display_name": display_names[row["worker_id"]]}
                                 for row in result.pop("shifts")]
        if change or obligations:
            result.update(outstanding_wage_cent_minutes=outstanding,
                          total_wage_cent_minutes=result["labor_cost_sixtieth_cents"] + outstanding,
                          total_modeled_wage_cost=(result["labor_cost_sixtieth_cents"] + outstanding) / 6000)
        if previous:
            result["comparison"] = add_reconciliation(previous["result"], result, previous["schedule"]["scope"], scope)
        if change:
            result["repair_objective"] = spec.repair_objective
            result["repair"].update(**stability_limits, employees_with_assignment_changes=decision_check["affected_employees"],
                                    changed_shift_minutes=decision_check["changed_shift_minutes"],
                                    affected_employee_ids=sorted({row["worker_id"] for row in change["impact"]["affected_assignments"]}),
                                    additional_modeled_wages_cent_minutes=result["labor_cost_sixtieth_cents"] + outstanding
                                    - previous["result"].get("total_wage_cent_minutes", previous["result"]["labor_cost_sixtieth_cents"]))
        result["decision_verification"] = decision_check
        identifier = uuid4().hex
        schedule = {"id": identifier, "source_run_id": source.id, "parent_schedule_id": spec.parent_schedule_id,
                    "root_schedule_id": previous["schedule"]["root_schedule_id"] if previous else identifier,
                    "roster_id": roster["id"], "availability_id": availability["id"], "scope": scope, "budget_cents": budget,
                    "coverage_policy": spec.coverage_policy, "created_at": now(), "download_url": public_url(workspace, identifier),
                    "inherited_assignment_ids": [row["id"] for row in pending], "parent_approval_id": previous["schedule"]["approval"]["id"] if previous else None}
        if change:
            schedule.update(availability_change_id=change["id"], release_id=spec.release_id,
                            repair_objective=spec.repair_objective, **stability_limits)
        if set(schedule["inherited_assignment_ids"]) != {row["id"] for row in result["assignments"] if row["protected"]}:
            raise RuntimeError("A named proposal could not reconcile exact prior commitments.")
        provenance = {"planning_input": evidence, "scope_basis": basis, "observation_cutoff": cutoff,
                      "workweek_start_weekday": roster["workweek_start_weekday"], "forecast_fingerprint": fingerprint(forecast),
                      "requirements_fingerprint": fingerprint(requirements), "roster_fingerprint": roster["fingerprint"],
                      "availability_fingerprint": availability["fingerprint"], "solver": "scipy.optimize.milp (HiGHS)",
                      "decision_verification": decision_check,
                      "scipy_version": scipy.__version__, "retained_commitments": pending, "elapsed_commitments": elapsed}
        if obligations:
            provenance["cancellation_obligations"] = obligations
        if change and change.get("formulation"):
            provenance["availability_formulation"] = change["formulation"]
        if guided_review:
            provenance["guided_review"] = guided_review
        receipt = bind_receipt("named_schedule", result, self.verification_context(context, spec, elapsed, identifier), decision_check)
        result["decision_verification"] = provenance["decision_verification"] = receipt
        workbook = build_workforce_workbook(schedule, result, provenance, roster)
        with self.db.transaction() as conn:
            self.fresh(workspace, token, spec, evidence["id"], previous["schedule"] if previous else None)
            conn.execute("INSERT OR IGNORE INTO workforce_schedules VALUES(?,?,?,?,?,?,?)",
                         (identifier, workspace, identity, dumps(schedule), dumps(result), dumps(provenance), workbook))
            saved = conn.execute("SELECT id FROM workforce_schedules WHERE workspace_id=? AND request_key=?", (workspace, identity)).fetchone()
            return self.schedule(workspace, saved["id"])

    def fresh(self, workspace, token, spec, input_id, parent):
        self.access.require(token, workspace)
        self.inputs.require_current(workspace, input_id)
        self.active_inputs(workspace, spec.roster_id, spec.availability_id)
        self.check_current_parent(parent)

    def approve(self, workspace, token, identifier, options):
        selected = set(options.protected_assignment_ids)
        if len(selected) != len(options.protected_assignment_ids):
            raise HTTPException(422, "Each protected assignment may be selected once.")
        with self.db.transaction() as conn:
            self.access.require(token, workspace)
            found = self.schedule(workspace, identifier)
            schedule, result, provenance = found["schedule"], found["result"], found["provenance"]
            previous = schedule["approval"]
            if previous:
                if selected == set(previous["protected_assignment_ids"]):
                    try:
                        require_bound_receipt(result.get("decision_verification"), "named_schedule", result)
                    except ValueError as error:
                        raise HTTPException(409, "This historical approval has no current bound verification receipt. Review a newly calculated proposal.") from error
                    return found
                raise HTTPException(409, "The existing approval is immutable. Propose a new schedule to add commitments.")
            if result.get("solver_status") != "optimal" or result.get("status") != "OPTIMAL_NAMED_SCHEDULE":
                raise HTTPException(409, "The saved named proposal has no completed, approvable solver outcome.")
            roster, _ = self.active_inputs(workspace, schedule["roster_id"], schedule["availability_id"])
            self.inputs.require_current(workspace, provenance["planning_input"]["id"])
            if schedule["parent_schedule_id"] and schedule["current_schedule_id"] != schedule["parent_schedule_id"]:
                raise HTTPException(409, "Another approved plan has superseded the proposal's parent. Review a new revision.")
            if release_id := schedule.get("release_id"):
                release = self.changes.read(workspace, "release", release_id)
                if release["status"] != "approved" or release["parent_schedule_id"] != schedule["parent_schedule_id"]:
                    raise HTTPException(409, "The exact commitment release is unavailable for this repair.")
            assignments = {row["id"]: row for row in result["assignments"]}
            if selected - assignments.keys():
                raise HTTPException(422, "Selected commitments must belong to this exact proposal.")
            inherited = {row["id"]: row for row in provenance["retained_commitments"]}
            if inherited.keys() - selected:
                raise HTTPException(409, "This revision must retain all unelapsed protected assignments.")
            try:
                verification = self.verify_saved_schedule(workspace, token, identifier, found)
            except (DecisionMismatch, ValueError, KeyError, TypeError, AttributeError) as error:
                raise HTTPException(409, "The saved named decision failed independent approval verification.") from error
            approval_id = uuid4().hex
            approval = {"id": approval_id, "approved_at": now(), "protected_assignment_ids": sorted(selected),
                        "commitments": [inherited.get(key) or exact_commitment(assignments[key], schedule, approval_id) for key in sorted(selected)],
                        "approval_method": "authorized workspace session", "schedule_id": identifier, "roster_id": schedule["roster_id"],
                        "availability_id": schedule["availability_id"], "planning_input_id": provenance["planning_input"]["id"],
                        "result_fingerprint": fingerprint(result), "decision_verification": verification}
            if schedule.get("availability_change_id"):
                approval.update(availability_change_id=schedule["availability_change_id"], release_id=schedule["release_id"])
            workbook = build_workforce_workbook(schedule, result, provenance, roster, approval=approval)
            conn.execute("INSERT INTO workforce_approvals VALUES(?,?,?)", (identifier, dumps(approval), workbook))
            conn.execute("INSERT INTO workforce_heads VALUES(?,?) ON CONFLICT(root_schedule_id) "
                         "DO UPDATE SET current_schedule_id=excluded.current_schedule_id", (schedule["root_schedule_id"], identifier))
            return self.schedule(workspace, identifier)


def validate_elapsed_minutes(elapsed, paid_start, paid_end, roster, availability):
    # Explicit outside-plan minutes must include provable prior paid commitments
    # in weeks that still overlap the new planning dates.
    weekday = roster["workweek_start_weekday"]
    weeks = {week for week, _ in split_by_week(paid_start, paid_end, weekday)}
    workers = {person["worker_id"] for person in roster["employees"]}
    ledger = defaultdict(int)
    relevant = []
    supplied = {(row["worker_id"], date.fromisoformat(row["week_start"])): row["outside_plan_paid_minutes"]
                for row in availability["entries"] if row["kind"] == "outside_plan"}
    for row in elapsed:
        splits = [(week, minutes) for week, minutes in split_by_week(datetime.fromisoformat(row["paid_start"]),
                  datetime.fromisoformat(row["paid_end"]), weekday) if week in weeks]
        if splits:
            relevant.append(row)
        if row["worker_id"] in workers:
            for week, minutes in splits:
                ledger[row["worker_id"], week] += minutes
    if any(supplied.get(key, 0) < minutes for key, minutes in ledger.items()):
        raise HTTPException(409, "Outside-plan paid time must include elapsed commitments in each workweek that overlaps the revision.")
    return relevant


def install_workforce(app, db, access, read_run, planning_inputs):
    service = Workforce(db, access, read_run, planning_inputs)
    router = APIRouter(prefix="/api/workspaces/{workspace}/workforce")

    @router.get("")
    def status(workspace: str, request: Request):
        return service.list_workspace(workspace, actor(request))

    @router.get("/snapshots/{kind}/{identifier}")
    def snapshot(workspace: str, kind: Kind, identifier: Identifier, request: Request):
        access.require(actor(request), workspace)
        return service.snapshot(workspace, kind, identifier)

    @router.get("/templates/{kind}")
    def template(workspace: str, kind: Kind, request: Request):
        access.require(actor(request), workspace)
        stream = StringIO(newline="")
        header, rows = TEMPLATES[kind]
        writer = csv.writer(stream)
        writer.writerow(header)
        writer.writerows(rows)
        return Response(stream.getvalue(), media_type="text/csv", headers={"Content-Disposition": f'attachment; filename="{kind}-template.csv"'})

    @router.post("/rosters/import", status_code=201)
    def import_roster(workspace: str, request: Request, file: Annotated[UploadFile, File()],
                      timezone: Annotated[str, Form(max_length=100)], workweek_start_weekday: Annotated[int, Form(ge=0, le=6)],
                      sheet: Annotated[str | None, Form(max_length=100)] = None):
        token = actor(request)
        access.require(token, workspace)
        content = file.file.read(MAX_IMPORT_BYTES + 1)
        try:
            roster, selected = parse_roster(file.filename, content, sheet, timezone, workweek_start_weekday,
                                            content_type=file.content_type)
            return service.save_snapshot(workspace, token, "roster", roster, {"sha256": sha256(content).hexdigest(), "sheet": selected})
        except ValueError as error:
            raise HTTPException(422, str(error)) from error

    @router.post("/availability/import", status_code=201)
    def import_availability(workspace: str, request: Request, file: Annotated[UploadFile, File()],
                            roster_id: Annotated[Identifier, Form()], start_date: Annotated[date, Form()], end_date: Annotated[date, Form()],
                            sheet: Annotated[str | None, Form(max_length=100)] = None):
        token = actor(request)
        access.require(token, workspace)
        roster = service.snapshot(workspace, "roster", roster_id)
        content = file.file.read(MAX_IMPORT_BYTES + 1)
        try:
            availability, selected = parse_availability(file.filename, content, sheet, roster, start_date, end_date,
                                                        content_type=file.content_type)
            return service.save_snapshot(workspace, token, "availability", {**availability, "roster_id": roster_id},
                                         {"sha256": sha256(content).hexdigest(), "sheet": selected})
        except ValueError as error:
            raise HTTPException(422, str(error)) from error

    @router.post("/schedules")
    def propose(workspace: str, spec: ScheduleRequest, request: Request):
        try:
            return service.propose(workspace, actor(request), spec)
        except ValidationError as error:
            raise HTTPException(422, validation_message(error)) from error
        except ValueError as error:
            raise HTTPException(422, str(error)) from error

    @router.post("/repair-frontier")
    def repair_frontier(workspace: str, spec: RepairFrontierRequest, request: Request):
        try:
            return service.repair_frontier(workspace, actor(request), spec)
        except ValidationError as error:
            raise HTTPException(422, validation_message(error)) from error
        except ValueError as error:
            raise HTTPException(422, str(error)) from error

    @router.get("/schedules/{identifier}")
    def detail(workspace: str, identifier: Identifier, request: Request):
        with db.transaction(write=False):
            access.require(actor(request), workspace)
            return service.schedule(workspace, identifier)

    @router.post("/schedules/{identifier}/approval", status_code=201)
    def approve(workspace: str, identifier: Identifier, options: ApprovalRequest, request: Request):
        return service.approve(workspace, actor(request), identifier, options)

    @router.get("/schedules/{identifier}/budget-alternatives")
    def budget_alternatives(workspace: str, identifier: Identifier, request: Request):
        return service.budget_alternatives(workspace, actor(request), identifier)

    @router.get("/schedules/{identifier}/workbook")
    def workbook(workspace: str, identifier: Identifier, request: Request, stage: Literal["proposal", "approved"] | None = None):
        with db.transaction(write=False):
            access.require(actor(request), workspace)
            found = db.one("SELECT s.workbook AS proposal, a.workbook AS approved FROM workforce_schedules s "
                           "LEFT JOIN workforce_approvals a ON s.id=a.schedule_id WHERE s.workspace_id=? AND s.id=?", (workspace, identifier))
        if found is None or (stage == "approved" and found["approved"] is None):
            raise HTTPException(404, "The requested named workbook was not found in this workspace.")
        selected = found["proposal"] if stage == "proposal" else (found["approved"] or found["proposal"])
        return Response(selected, media_type=MediaType, headers={"Content-Disposition": 'attachment; filename="employee-schedule.xlsx"'})

    add_workforce_change_routes(router, service.changes)
    app.include_router(router)
    return service
