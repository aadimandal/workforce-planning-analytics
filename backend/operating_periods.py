"""Versioned operational planning routes sharing the existing upload and workspace lifecycle."""
import hashlib
import json
from datetime import date, datetime
from typing import Annotated, Literal
from uuid import uuid4

import pandas as pd
from fastapi import APIRouter, HTTPException
from fastapi.responses import JSONResponse, Response
from pydantic import Field, field_validator

from planning_engine.period_config import (Configuration, Contract, DeadlineWorkV1, Id, Instance, Mode, WorkCompletionResultV1,
                                           Problem, calendar, constraints, require, validate_config)
from planning_engine.period_demand import Columns, Observation, forecast_measures, prepare, validate_columns
from planning_engine.period_export import workbook
from planning_engine.period_plan import records, resolve, solve


class Horizon(Contract):
    start: date
    end: date


class Proposal(Horizon):
    revision: int
    configuration: Configuration
    raw_id: str | None = None
    candidate_revision: int | None = None


class Approval(Contract):
    revision: int
    approved: Literal[True]

    @field_validator("approved", mode="before")
    @classmethod
    def explicit_approval(cls, value):
        if value is not True:
            raise ValueError("Applying a proposal requires explicit approval.")
        return value


class Preparation(Contract):
    revision: int
    candidate_revision: int
    raw_id: str
    columns: Columns
    complete_observations: list[Observation] = Field(min_length=1)


class Activation(Contract):
    revision: int
    candidate_id: str
    candidate_revision: int


class Value(Contract):
    period_id: str
    measure_id: Id
    bucket_start: datetime
    prediction: Annotated[float, Field(ge=0)]


class Comparison(Contract):
    period_id: str
    role: Id


class Preview(Horizon):
    revision: int
    proposal_id: str | None = None
    origin: Literal["hypothetical", "historical", "forecast"] = "hypothetical"
    values: list[Value] | None = None
    dataset_id: str | None = None
    dataset_revision: int | None = None
    compare: Comparison | None = None
    destination_ids: list[str] | None = None
    forecast_through: date | None = None
    workbook_measure: Id | None = None


class ResolvedInput(Contract):
    destination: str
    rule: Id
    term: int
    sources: list[str]


class Resolution(Contract):
    destinations: list[str]
    periods: list[Instance]
    dependencies: list[ResolvedInput]


class Impact(Contract):
    revision: int
    changes: list[dict]
    affected_periods: list[str]
    affected_locations: list[Id]
    affected_dates: list[date]
    affected_roles: list[Id]
    affected_measures: list[Id]
    resolved: Resolution
    warnings: list[dict]
    requires_approval: bool


class Proposed(Impact):
    id: str


class ContinuityResult(Contract):
    period_id: str
    role_id: Id
    policy: Mode
    full_slots: int
    required: int
    shortage: int


class PlanResult(Contract):
    status: Literal["covered", "shortage"]
    paid_hours: float
    labor_cost: float
    weighted_shortage: float
    shifts: list[dict]
    coverage: list[dict]
    fixed_coverage: list[dict]
    continuity: list[ContinuityResult]
    trace: list[dict]
    warnings: list[dict]


class PreviewResult(Contract):
    id: str
    revision: int
    dataset_revision: int | None
    origin: Literal["hypothetical", "historical", "forecast"]
    workbook_measure: Id | None
    plan: PlanResult
    comparisons: dict[Mode, PlanResult]
    resolved: Resolution
    warnings: list[dict]
    demand: list[dict]
    scorecard: list[dict]


def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, default=str).encode()).hexdigest()


def classification(cfg, p, measure_ids=None):
    measures = {mid: cfg.measures[mid].model_dump(exclude={"forecast"})
                for mid in (p.policy.measures if measure_ids is None else measure_ids)}
    groups = set(p.policy.exclude_groups)
    for m in measures.values():
        groups.update(m["include_groups"] + m["exclude_groups"])
    return dict(slot=[p.slot.start, p.slot.end, p.slot.period_type], measures=measures, excluded=p.policy.exclude_groups,
                groups={gid: cfg.product_groups[gid].model_dump() for gid in sorted(groups)})


def history_signature(cfg, spans):
    relevant = {p.id: classification(cfg, p) for s in spans for p in calendar(cfg, s.start, s.end) if p.location == s.location}
    return digest([cfg.bucket_minutes, relevant])


def identities(cfg, resolved):
    destinations, periods, sources = resolved
    identities = {}
    for p in periods:
        local = classification(cfg, p)
        local.update(policy=p.policy.model_dump(mode="json"), bucket=cfg.bucket_minutes,
                     roles={r: cfg.roles[r].model_dump() for r in set(p.policy.roles) | {v.role for v in p.policy.rules.values()}
                            | {r for w in p.policy.fixed_windows.values() for r in w.roles}},
                     forecasts={m: cfg.measures[m].forecast.model_dump() for m in p.policy.measures})
        identities[p.id] = digest(local)
    inputs = {}
    by_id = {p.id: p for p in destinations}
    for (dest, rid, i), matches in sources.items():
        mid = by_id[dest].policy.rules[rid].inputs[i].measure
        for m in matches:
            inputs.setdefault(dest, []).append((rid, i, m.id, digest(classification(cfg, m, [mid])),
                                                digest(cfg.measures[mid].forecast.model_dump())))
    return {p.id: digest([identities[p.id], sorted(inputs.get(p.id, []))]) for p in destinations}


def describe(resolved):
    ds, periods, sources = resolved
    return dict(destinations=[p.id for p in ds], periods=[p.model_dump(mode="json") for p in periods],
                dependencies=[dict(destination=dest, rule=rid, term=i, sources=[p.id for p in matches])
                              for (dest, rid, i), matches in sources.items()])


def diff(old, new, path=()):
    if isinstance(old, dict) and isinstance(new, dict):
        return [item for k in sorted(old.keys() | new.keys()) for item in diff(old.get(k), new.get(k), (*path, k))]
    return [] if old == new else [dict(path=list(path), before=old, after=new)]


def install(app, lock, workspaces, raw_datasets, raw_owners, raw_generations):
    router = APIRouter(prefix="/api/operations/v1")
    proposals, candidates, results = {}, {}, {}

    @app.exception_handler(Problem)
    async def operation_problem(request, exc):
        return JSONResponse(status_code=422, content={"detail": exc.detail})

    def state(wid, revision=None):
        w = workspaces.get(wid)
        if w is None:
            raise HTTPException(404, dict(code="unknown_workspace", message="Unknown workspace."))
        if revision is not None and revision != w.get("policy_revision", 0):
            raise HTTPException(409, dict(code="stale_revision", message="Reload the current configuration and review the change again."))
        return w

    def cfg_for(wid, revision, proposal_id=None):
        w = state(wid, revision)
        cfg = w.get("operational_config")
        if proposal_id:
            proposal = proposals.get((wid, proposal_id))
            if not proposal or proposal.revision != revision:
                raise HTTPException(409, dict(code="stale_proposal", message="Create a proposal against the current revision."))
            cfg = proposal.configuration
        require(cfg is not None, "missing_configuration", "Approve a configuration or select a current proposal.")
        return cfg

    @router.get("/capabilities")
    def capabilities():
        return dict(version=1, configuration_schema=Configuration.model_json_schema(),
                    dependency_types=["cross_period_headcount"], source_selectors=["same_date", "date_offset"],
                    destination_selectors=["effective_scheduled_period"], cardinality=["one", "all"],
                    aggregation=["sum", "maximum"], transformations=["fixed", "ratio", "weighted_ratio", "threshold"],
                    scope=["business", "period_type", "location_type", "scheduled_period", "weekday", "date"],
                    continuity=["flexible", "core_full_period", "everyone_full_period"],
                    combination=["max_with_core", "core_plus_variable", "dedicated"],
                    work_completion={"supported": False, "reserved_contract": DeadlineWorkV1.model_json_schema(),
                                     "reserved_result": WorkCompletionResultV1.model_json_schema()},
                    unsupported=["paid_through_closure", "overnight", "overlapping_periods", "next_matching", "previous_matching",
                                 "cross_location_source", "named_workers", "deadline_optimization"],
                    coverage_windows=["whole_period", "aligned_subinterval"])

    base = "/workspaces/{wid}"

    @router.get(base + "/configuration")
    def current(wid: str):
        with lock:
            w = state(wid)
            cfg = w.get("operational_config")
            return dict(revision=w.get("policy_revision", 0), configuration=cfg.model_dump(mode="json", exclude_unset=True) if cfg else None)

    def check_proposal_source(wid, payload):
        require((payload.raw_id is None) == (payload.candidate_revision is None), "source_revision",
                "Include both the raw file and its candidate revision to validate source columns.")
        if payload.raw_id is not None:
            w = state(wid)
            if raw_owners.get(payload.raw_id) != wid:
                raise HTTPException(404, "Unknown raw dataset.")
            if w["candidate_revision"] != payload.candidate_revision or raw_generations[payload.raw_id] != w["source_generation"]:
                raise HTTPException(409, "The source used for this proposal has changed.")
            validate_columns(raw_datasets[payload.raw_id], payload.configuration)

    def assess(wid, payload):
        with lock:
            before = state(wid, payload.revision).get("operational_config")
            check_proposal_source(wid, payload)
        cfg = validate_config(payload.configuration)
        new = resolve(cfg, payload.start, payload.end) if calendar(cfg, payload.start, payload.end) else ([], [], {})
        prior = {}
        earlier_periods = []
        if before and calendar(before, payload.start, payload.end):
            try:
                old_resolution = resolve(before, payload.start, payload.end)
                prior = identities(before, old_resolution)
                earlier_periods = old_resolution[0]
            except Problem:
                prior = {p.id: None for p in calendar(before, payload.start, payload.end)}
        after = identities(cfg, new)
        affected = sorted(k for k in after.keys() | prior.keys() if k not in after or k not in prior or after[k] != prior[k])
        affected_roles, affected_measures = set(), set()
        for period in earlier_periods + new[0]:
            if period.id in affected:
                affected_roles.update(period.policy.roles)
                affected_roles.update(r.role for r in period.policy.rules.values())
                affected_roles.update(role for w in period.policy.fixed_windows.values() for role in w.roles)
                affected_measures.update(period.policy.measures)
                affected_measures.update(t.measure for r in period.policy.rules.values() for t in r.inputs)
        warnings = []
        for p in new[0]:
            limits = constraints(cfg, p.policy)
            start, end = pd.Timestamp(f"{p.day} {p.slot.start}"), pd.Timestamp(f"{p.day} {p.slot.end}")
            paid = (end-start).total_seconds()/3600 + (limits.pre_shift_buffer_minutes + limits.post_shift_buffer_minutes)/60
            for role, policy in p.policy.roles.items():
                if policy.continuity != "flexible" and (not limits.minimum_hours <= paid <= limits.maximum_hours or
                        (start.hour * 60 + start.minute) % limits.start_increment_minutes):
                    warnings.append(dict(code="full_shift_unavailable", period=p.id, role=role, paid_hours=paid))
        return dict(revision=payload.revision, changes=diff(before.model_dump(mode="json", exclude_unset=True) if before else {},
                                                            cfg.model_dump(mode="json", exclude_unset=True)),
                    affected_periods=affected, affected_locations=sorted({p.split("/")[0] for p in affected}),
                    affected_dates=sorted({p.split("/")[1] for p in affected}), resolved=describe(new),
                    affected_roles=sorted(affected_roles), affected_measures=sorted(affected_measures),
                    warnings=warnings, requires_approval=True)

    @router.post(base + "/validate", response_model=Impact)
    def validate(wid: str, payload: Proposal):
        return assess(wid, payload)

    @router.post(base + "/proposals", status_code=201, response_model=Proposed)
    def propose(wid: str, payload: Proposal):
        impact = assess(wid, payload)
        identifier = uuid4().hex
        with lock:
            state(wid, payload.revision)
            check_proposal_source(wid, payload)
            proposals[wid, identifier] = payload
        return {**impact, "id": identifier}

    @router.post(base + "/proposals/{identifier}/apply")
    def apply(wid: str, identifier: str, payload: Approval):
        with lock:
            cfg = cfg_for(wid, payload.revision, identifier)
            check_proposal_source(wid, proposals[wid, identifier])
            w = state(wid)
            w.update(operational_config=cfg, policy_revision=payload.revision+1)
            proposals.pop((wid, identifier))
        return dict(revision=payload.revision+1)

    @router.get(base + "/periods", response_model=Resolution)
    def periods(wid: str, revision: int, start: date, end: date, proposal_id: str | None = None):
        with lock:
            cfg = cfg_for(wid, revision, proposal_id)
        return describe(resolve(cfg, start, end)) if calendar(cfg, start, end) else describe(([], [], {}))

    @router.post(base + "/prepare")
    def prepare_candidate(wid: str, payload: Preparation):
        with lock:
            cfg = cfg_for(wid, payload.revision)
            w = state(wid)
            if raw_owners.get(payload.raw_id) != wid:
                raise HTTPException(404, "Unknown raw dataset.")
            if raw_generations[payload.raw_id] != w["source_generation"] or payload.candidate_revision != w["candidate_revision"]:
                raise HTTPException(409, "Source or mapping has changed.")
            raw = raw_datasets[payload.raw_id]
        data = prepare(raw, cfg, payload.columns, payload.complete_observations)
        signature = history_signature(cfg, payload.complete_observations)
        identifier = uuid4().hex
        with lock:
            w = state(wid, payload.revision)
            if payload.candidate_revision != w["candidate_revision"]:
                raise HTTPException(409, "Source or mapping changed during preparation.")
            candidates[wid, identifier] = (data, payload, signature)
        return dict(id=identifier, rows=len(data), preview=records(data.head(100)))

    @router.post(base + "/activate")
    def activate(wid: str, payload: Activation):
        with lock:
            cfg = cfg_for(wid, payload.revision)
            candidate = candidates.get((wid, payload.candidate_id))
            if not candidate:
                raise HTTPException(404, "Unknown candidate.")
        _, prepared, signature = candidate
        current_signature = history_signature(cfg, prepared.complete_observations)
        with lock:
            w = state(wid, payload.revision)
            if (prepared.candidate_revision != payload.candidate_revision or w["candidate_revision"] != payload.candidate_revision
                    or signature != current_signature):
                raise HTTPException(409, "Candidate is stale. Prepare again.")
            w.update(active=payload.candidate_id, replacement_pending=False, revision=w["revision"]+1)
            return dict(dataset_id=w["active"], dataset_revision=w["revision"])

    def snapshot(wid, payload):
        w = state(wid, payload.revision)
        cfg = cfg_for(wid, payload.revision, payload.proposal_id)
        if payload.origin == "hypothetical":
            require(payload.values is not None and payload.dataset_id is None, "value_source", "Hypothetical previews require explicit values.")
            return cfg, None
        require(payload.values is None and payload.dataset_id is not None, "value_source", "Use an activated dataset for historical or forecast demand.")
        candidate = candidates.get((wid, payload.dataset_id))
        if not candidate or w["active"] != payload.dataset_id or w["replacement_pending"] or w["revision"] != payload.dataset_revision:
            raise HTTPException(409, "Confirm the current operational dataset.")
        return cfg, candidate

    @router.post(base + "/preview", response_model=PreviewResult)
    def preview(wid: str, payload: Preview):
        with lock:
            cfg, candidate = snapshot(wid, payload)
        data = None
        if candidate is not None:
            data, prepared, signature = candidate
            if signature != history_signature(cfg, prepared.complete_observations):
                raise HTTPException(409, "Observation calendar or classification changed. Prepare the source again.")
        resolved = resolve(cfg, payload.start, payload.end, payload.destination_ids)
        require(payload.workbook_measure is None or payload.workbook_measure in cfg.measures, "unknown_measure", "Unknown workbook measure.")
        scores, warnings = pd.DataFrame(), []
        if payload.origin == "forecast":
            destinations, periods, sources = resolved
            require(payload.forecast_through is None or max(p.day for p in periods) <= payload.forecast_through,
                    "forecast_horizon", "A scheduled destination or required source exceeds the forecast horizon.")
            requested = {(p.id, mid) for p in destinations for mid in p.policy.measures}
            by_id = {p.id: p for p in destinations}
            for (destination, rid, index), matches in sources.items():
                mid = by_id[destination].policy.rules[rid].inputs[index].measure
                requested.update((p.id, mid) for p in matches)
            forecast, scores, warnings = forecast_measures(cfg, data, periods, requested)
        elif payload.origin == "historical":
            forecast = data.loc[data.period_id.isin([p.id for p in resolved[1]])].rename(columns={"demand_units": "prediction"})
        else:
            forecast = pd.DataFrame([v.model_dump() for v in payload.values], columns=list(Value.model_fields))
            lookup = {p.id: p for p in resolved[1]}
            forecast["location_id"] = forecast.period_id.map(lambda k: lookup[k].location if k in lookup else None)
        plan = solve(cfg, resolved, forecast, payload.origin)
        comparisons = {}
        if payload.compare:
            c = payload.compare
            require(any(r["period_id"] == c.period_id and r["role_id"] == c.role for r in plan["continuity"]),
                    "unknown_comparison", "Select a scheduled destination and applicable role.")
            for mode in ("flexible", "core_full_period", "everyone_full_period"):
                comparisons[mode] = solve(cfg, resolved, forecast, payload.origin, {(c.period_id, c.role): mode})
        identifier = uuid4().hex
        result = dict(id=identifier, revision=payload.revision, dataset_revision=payload.dataset_revision, origin=payload.origin,
                      workbook_measure=payload.workbook_measure, plan=plan, comparisons=comparisons, resolved=describe(resolved),
                      warnings=warnings, demand=records(forecast), scorecard=records(scores))
        with lock:
            snapshot(wid, payload)
            results[wid, identifier] = result
        return result

    @router.get(base + "/previews/{identifier}/workbook")
    def download(wid: str, identifier: str, scenario: Mode | None = None):
        with lock:
            result = results.get((wid, identifier))
        if not result:
            raise HTTPException(404, "Unknown preview.")
        if scenario:
            if scenario not in result["comparisons"]:
                raise HTTPException(404, "Unknown comparison.")
            result = {**result, "plan": result["comparisons"][scenario]}
        return Response(workbook(result), media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                        headers={"Content-Disposition": 'attachment; filename="operating-period-plan.xlsx"'})

    app.include_router(router)
