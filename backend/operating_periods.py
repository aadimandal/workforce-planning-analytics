"""Versioned operational planning routes sharing the existing upload and workspace lifecycle."""
import hashlib
import json
from datetime import date, datetime, timezone
from copy import deepcopy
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
from planning_engine.inference_contract import Method
from planning_engine.operational_inference import allocated_forecast, protected_workloads, queue_requirements, check_schedule
from planning_engine.product_mix import ESTIMATORS
from planning_engine.transaction_timing import timing_evidence
from backend.persistence import frame_payload, restore_frame
from backend.planning_runs import METRIC_UNITS, PlanningRun, dumps, fingerprint, run_manifest
from planning_engine.run_export import with_run_metadata
from backend.inference_api import TimingRequest, TimingResult, MixReport, QueueMetrics, QueueRecommendation, calibrate_timing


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
    compare_share_methods: list[Method] = []
    joint_workload_quantile: Literal[0.5,0.8,0.9] | None = None
    joint_workload_rules: list[Id] | None = None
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
    run_id: str | None = None
    active_hours: float = 0
    ordinary_shortage_slots: int = 0
    fixed_shortage_slots: int = 0
    uncovered_worker_slots: int = 0
    continuity_shortage: int = 0
    shortages: list[dict] = []
    period_solver_status: list[dict] = []
    service_target_status: Literal["met","failed"] | None = None
    queue_validation: dict[str,QueueMetrics] = {}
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
    run_id: str
    product_mix: list[MixReport] = []
    queue_recommendations: dict[str,QueueRecommendation] = {}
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


class PreviewSummary(Horizon):
    id: str
    created_at: datetime
    revision: int
    origin: str


class PreparedSource(Contract):
    raw_id: str
    candidate_revision: int
    columns: Columns
    observations: list[Observation]


class SavedPreview(Contract):
    created_at: datetime
    result: PreviewResult
    # Keep sparse policy documents sparse. Materializing schema defaults changes inheritance.
    configuration: dict
    request: dict
    source: PreparedSource | None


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
                            | {r for w in p.policy.fixed_windows.values() for r in w.roles} | {s.role for s in p.policy.stations.values()}},
                     forecasts={m: cfg.measures[m].forecast.model_dump() for m in p.policy.measures})
        identities[p.id] = digest(local)
    inputs = {}
    by_id = {p.id: p for p in destinations}
    for (dest, rid, i), matches in sources.items():
        mid = by_id[dest].policy.rules[rid].inputs[i].measure
        for m in matches:
            allocated=[(mix.model_dump(mode="json"),cfg.measures[mix.parent].model_dump(mode="json"))
                       for mix in m.policy.mixes.values() if mid in mix.outputs]
            inputs.setdefault(dest, []).append((rid, i, m.id, digest(classification(cfg, m, [mid])),
                                                digest([cfg.measures[mid].forecast.model_dump(),allocated])))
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


def operational_run(owner, result, config, source_hash, scope, forecasting, assumptions, dataset_id, parent):
    run_id = result["run_id"]
    plan = result["plan"]
    summary = {metric: plan[metric] for metric in ("paid_hours", "active_hours", "ordinary_shortage_slots",
               "fixed_shortage_slots", "uncovered_worker_slots", "continuity_shortage", "weighted_shortage")}
    summary.update(estimated_labor_cost=plan["labor_cost"], coverage_status=plan["status"],
                   service_target_status=plan["service_target_status"], solver_status=plan["period_solver_status"])
    manifest = run_manifest(run_id, "operational", source_hash, config, scope, forecasting, assumptions,
                            dataset_id=dataset_id, revision=result["dataset_revision"], parent=parent,
                            warnings=[*result["warnings"], *plan["warnings"]])
    payload = {**result, "run": manifest, "scope": scope, "summary": summary,
               "download_url": f"/api/runs/{run_id}/workbook"}
    content = with_run_metadata(workbook(result), manifest, summary, {"Shortages": plan["shortages"]})
    return PlanningRun(run_id, owner, dumps(manifest), dumps(payload), content)


def install(app, store, run_store, access):
    router = APIRouter(prefix="/api/operations/v1")

    def configuration(wid):
        _, policy = store.config(wid, "operational")
        return Configuration.model_validate(policy) if policy is not None else None

    def proposal(wid, identifier):
        item = store.item(wid, "proposal", identifier)
        return Proposal.model_validate(item) if item is not None else None

    def source_info(wid, raw_id):
        info = store.raw_info(raw_id)
        if not info or info["workspace_id"] != wid:
            raise HTTPException(404, "Unknown raw dataset.")
        return info

    def candidate_for(wid, identifier):
        item = store.item(wid, "candidate", identifier)
        if item is None:
            return None
        return restore_frame(item["frame"]), Preparation.model_validate(item["preparation"]), item["signature"]


    @app.exception_handler(Problem)
    async def operation_problem(request, exc):
        return JSONResponse(status_code=422, content={"detail": exc.detail})

    def state(wid, revision=None):
        w = store.workspace(wid)
        if w is None:
            raise HTTPException(404, dict(code="unknown_workspace", message="Unknown workspace."))
        if revision is not None and revision != w.get("policy_revision", 0):
            raise HTTPException(409, dict(code="stale_revision", message="Reload the current configuration and review the change again."))
        return w

    def cfg_for(wid, revision, proposal_id=None):
        state(wid, revision)
        cfg = configuration(wid)
        if proposal_id:
            selected = proposal(wid, proposal_id)
            if not selected or selected.revision != revision:
                raise HTTPException(409, dict(code="stale_proposal", message="Create a proposal against the current revision."))
            cfg = selected.configuration
        require(cfg is not None, "missing_configuration", "Approve a configuration or select a current proposal.")
        return cfg

    @router.get("/capabilities")
    def capabilities():
        return dict(version=1, configuration_schema=Configuration.model_json_schema(),
                    product_mix={"version":1,"estimators":sorted(ESTIMATORS),"uncertainty":"paired_out_of_sample_residual_blocks"},
                    queue={"version":1,"discipline":"shared_fcfs","historical_queue_observed":False,
                           "boundaries":["stop_at_close","carry_adjacent"],"abandonment_supported":False},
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

    @router.post(base+"/timing",response_model=TimingResult)
    def timing(wid: str, payload: TimingRequest):
        def source():
            cfg=cfg_for(wid,payload.revision,payload.proposal_id)
            w=state(wid)
            info = source_info(wid, payload.raw_id)
            if payload.candidate_revision!=w["candidate_revision"] or info["generation"]!=w["source_generation"]:
                raise HTTPException(409,"Timing source or mapping changed.")
            return cfg,store.raw(payload.raw_id)
        with store.transaction(write=False):
            cfg,raw=source()
        evidence=timing_evidence(cfg,raw,payload.columns,payload.station_id,payload.start,payload.end)
        evidence["conditional_comparison"]=calibrate_timing(cfg,payload,evidence) if payload.compare_simulation else []
        with store.transaction(write=False):
            source()
        return evidence

    @router.get(base + "/configuration")
    def current(wid: str):
        with store.transaction(write=False):
            w = state(wid)
            cfg = configuration(wid)
            return dict(revision=w.get("policy_revision", 0), configuration=cfg.model_dump(mode="json", exclude_unset=True) if cfg else None)

    def check_proposal_source(wid, payload):
        require((payload.raw_id is None) == (payload.candidate_revision is None), "source_revision",
                "Include both the raw file and its candidate revision to validate source columns.")
        if payload.raw_id is not None:
            w = state(wid)
            info = source_info(wid, payload.raw_id)
            if w["candidate_revision"] != payload.candidate_revision or info["generation"] != w["source_generation"]:
                raise HTTPException(409, "The source used for this proposal has changed.")
            validate_columns(store.raw(payload.raw_id), payload.configuration)

    def assess(wid, payload):
        with store.transaction(write=False):
            state(wid, payload.revision)
            before = configuration(wid)
            check_proposal_source(wid, payload)
        cfg = validate_config(payload.configuration)
        new = resolve(cfg, payload.start, payload.end) if calendar(cfg, payload.start, payload.end) else ([], [], {})
        if payload.raw_id is not None:
            columns=set(store.raw(payload.raw_id).columns)
            for p in new[1]:
                fields={v for m in p.policy.mixes.values() for v in (m.sku_column,m.quantity_column)}
                fields.update(v for s in p.policy.stations.values() for v in (s.transaction_id,s.transaction_type_column) if v)
                require(fields<=columns,"unknown_column","Missing inference source fields.",columns=sorted(fields-columns))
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
                affected_roles.update(s.role for s in period.policy.stations.values())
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
        with store.transaction():
            state(wid, payload.revision)
            check_proposal_source(wid, payload)
            store.put_item(wid, "proposal", identifier, payload.model_dump(mode="json", exclude_unset=True))
        return {**impact, "id": identifier}

    @router.post(base + "/proposals/{identifier}/apply")
    def apply(wid: str, identifier: str, payload: Approval):
        with store.transaction() as db:
            cfg = cfg_for(wid, payload.revision, identifier)
            check_proposal_source(wid, proposal(wid, identifier))
            w = state(wid)
            w["policy_revision"] = store.save_config(wid, "operational", cfg.model_dump(mode="json", exclude_unset=True))
            store.save_workspace(wid, w)
            db.execute("DELETE FROM workspace_items WHERE workspace_id=? AND kind='proposal' AND id=?", (wid, identifier))
        return dict(revision=payload.revision+1)

    @router.get(base + "/periods", response_model=Resolution)
    def periods(wid: str, revision: int, start: date, end: date, proposal_id: str | None = None):
        with store.transaction(write=False):
            cfg = cfg_for(wid, revision, proposal_id)
        return describe(resolve(cfg, start, end)) if calendar(cfg, start, end) else describe(([], [], {}))

    @router.post(base + "/prepare")
    def prepare_candidate(wid: str, payload: Preparation):
        with store.transaction(write=False):
            cfg = cfg_for(wid, payload.revision)
            w = state(wid)
            info = source_info(wid, payload.raw_id)
            if info["generation"] != w["source_generation"] or payload.candidate_revision != w["candidate_revision"]:
                raise HTTPException(409, "Source or mapping has changed.")
            raw = store.raw(payload.raw_id)
        data = prepare(raw, cfg, payload.columns, payload.complete_observations)
        signature = history_signature(cfg, payload.complete_observations)
        identifier = uuid4().hex
        with store.transaction():
            w = state(wid, payload.revision)
            if payload.candidate_revision != w["candidate_revision"]:
                raise HTTPException(409, "Source or mapping changed during preparation.")
            store.put_item(wid, "candidate", identifier,
                           {"frame": frame_payload(data), "preparation": payload.model_dump(mode="json"), "signature": signature})
        return dict(id=identifier, rows=len(data), preview=records(data.head(100)))

    @router.post(base + "/activate")
    def activate(wid: str, payload: Activation):
        with store.transaction(write=False):
            cfg = cfg_for(wid, payload.revision)
            candidate = candidate_for(wid, payload.candidate_id)
            if not candidate:
                raise HTTPException(404, "Unknown candidate.")
        _, prepared, signature = candidate
        current_signature = history_signature(cfg, prepared.complete_observations)
        with store.transaction():
            w = state(wid, payload.revision)
            if (prepared.candidate_revision != payload.candidate_revision or w["candidate_revision"] != payload.candidate_revision
                    or signature != current_signature):
                raise HTTPException(409, "Candidate is stale. Prepare again.")
            w.update(active=payload.candidate_id, replacement_pending=False, revision=w["revision"]+1)
            store.save_workspace(wid, w)
            return dict(dataset_id=w["active"], dataset_revision=w["revision"])

    def snapshot(wid, payload):
        w = state(wid, payload.revision)
        cfg = cfg_for(wid, payload.revision, payload.proposal_id)
        if payload.origin == "hypothetical":
            require(payload.values is not None and payload.dataset_id is None, "value_source", "Hypothetical previews require explicit values.")
            return cfg, None
        require(payload.values is None and payload.dataset_id is not None, "value_source", "Use an activated dataset for historical or forecast demand.")
        candidate = candidate_for(wid, payload.dataset_id)
        if not candidate or w["active"] != payload.dataset_id or w["replacement_pending"] or w["revision"] != payload.dataset_revision:
            raise HTTPException(409, "Confirm the current operational dataset.")
        return cfg, candidate

    @router.post(base + "/preview", response_model=PreviewResult)
    def preview(wid: str, payload: Preview):
        return calculate_preview(wid, payload)

    def calculate_preview(wid, payload, *, role_override=None, parent=None):
        with store.transaction(write=False):
            cfg, candidate = snapshot(wid, payload)
        if role_override:
            role, cap = role_override
            cfg = cfg.model_copy(deep=True)
            cfg.roles[role].maximum_headcount = cap
            validate_config(cfg)
        data = None
        if candidate is not None:
            data, prepared, signature = candidate
            if signature != history_signature(cfg, prepared.complete_observations):
                raise HTTPException(409, "Observation calendar or classification changed. Prepare the source again.")
        resolved = resolve(cfg, payload.start, payload.end, payload.destination_ids)
        require(payload.workbook_measure is None or payload.workbook_measure in cfg.measures, "unknown_measure", "Unknown workbook measure.")
        scores, warnings = pd.DataFrame(), []
        reports, paths = [], {}
        require(payload.origin=="forecast" or (not payload.compare_share_methods and payload.joint_workload_quantile is None),
                "mix_origin","Product backtesting and joint protection require forecast mode.")
        if payload.origin == "forecast":
            destinations, periods, sources = resolved
            require(payload.forecast_through is None or max(p.day for p in periods) <= payload.forecast_through,
                    "forecast_horizon", "A scheduled destination or required source exceeds the forecast horizon.")
            requested = {(p.id, mid) for p in destinations for mid in p.policy.measures}
            by_id = {p.id: p for p in destinations}
            for (destination, rid, index), matches in sources.items():
                mid = by_id[destination].policy.rules[rid].inputs[index].measure
                requested.update((p.id, mid) for p in matches)
            if any(p.policy.mixes for p in periods):
                forecast,scores,warnings,reports,paths=allocated_forecast(cfg,data,store.raw(prepared.raw_id),
                    prepared,periods,requested,payload.compare_share_methods)
            else:
                forecast, scores, warnings = forecast_measures(cfg, data, periods, requested)
        elif payload.origin == "historical":
            forecast = data.loc[data.period_id.isin([p.id for p in resolved[1]])].rename(columns={"demand_units": "prediction"})
        else:
            forecast = pd.DataFrame([v.model_dump() for v in payload.values], columns=list(Value.model_fields))
            lookup = {p.id: p for p in resolved[1]}
            forecast["location_id"] = forecast.period_id.map(lambda k: lookup[k].location if k in lookup else None)
        require(payload.joint_workload_rules is None or payload.joint_workload_quantile is not None,"joint_scope","Select a workload quantile.")
        workload=protected_workloads(cfg,resolved,paths,payload.joint_workload_quantile,payload.joint_workload_rules)
        queues,floors=queue_requirements(cfg,resolved[0],forecast)
        def run_plan(overrides=None):
            plan=solve(cfg,resolved,forecast,payload.origin,overrides,workload=workload,station_floors=floors)
            if queues:
                plan["queue_validation"]=check_schedule(cfg,resolved[0],queues,plan)
                missed=[key for key,m in plan["queue_validation"].items() if not m["target_met"]]
                plan["service_target_status"]="failed" if missed else "met"
                plan["warnings"].extend(dict(code="scheduled_service_target_missed",station_scope=key) for key in missed)
            return plan
        plan = run_plan()
        comparisons = {}
        if payload.compare:
            c = payload.compare
            require(any(r["period_id"] == c.period_id and r["role_id"] == c.role for r in plan["continuity"]),
                    "unknown_comparison", "Select a scheduled destination and applicable role.")
            for mode in ("flexible", "core_full_period", "everyone_full_period"):
                comparisons[mode] = run_plan({(c.period_id, c.role): mode})
        identifier = uuid4().hex
        plan["run_id"] = identifier
        for alternate in comparisons.values():
            alternate["run_id"] = uuid4().hex
        result = dict(id=identifier, run_id=identifier, revision=payload.revision, dataset_revision=payload.dataset_revision, origin=payload.origin,
                      workbook_measure=payload.workbook_measure, plan=plan, comparisons=comparisons, resolved=describe(resolved),
                      warnings=warnings, demand=records(forecast), scorecard=records(scores),product_mix=reports,queue_recommendations=queues)
        response = PreviewResult.model_validate(result)
        serialized = response.model_dump(mode="json")
        inputs = payload.model_dump(mode="json", exclude_none=True)
        configured = cfg.model_dump(mode="json", exclude_unset=True)
        source = None
        if candidate is not None:
            source = dict(raw_id=prepared.raw_id, candidate_revision=prepared.candidate_revision,
                          columns=prepared.columns.model_dump(mode="json"),
                          observations=[s.model_dump(mode="json") for s in prepared.complete_observations])
        source_hash = fingerprint({"source": source, "records": records(store.raw(prepared.raw_id))}
                                  if source else inputs.get("values", []))
        scope = {"start": str(payload.start), "end": str(payload.end), "days": (payload.end - payload.start).days + 1,
                 "locations": sorted({p.location for p in resolved[0]}), "period_ids": list(serialized["resolved"]["destinations"]),
                 "source_period_ids": [p.id for p in resolved[1]], "location": None, "role": None}
        algorithms = {"settings_by_measure": {name: measure.forecast.model_dump(mode="json")
                                             for name, measure in cfg.measures.items()},
                      "selected_models": sorted(set(forecast["model_name"].dropna())) if "model_name" in forecast else [],
                      "scorecard": serialized["scorecard"]}
        assumptions = {"origin": payload.origin, "policy_revision": payload.revision,
                       "joint_workload_quantile": payload.joint_workload_quantile,
                       "role_cap": {"role": role_override[0], "maximum": role_override[1]} if role_override else None,
                       "service_metrics": "Conditional simulation under the configured arrival and service assumptions."}
        canonical = [operational_run(wid, serialized, configured, source_hash, scope, algorithms, assumptions,
                                     payload.dataset_id, parent)]
        for mode, alternate in serialized["comparisons"].items():
            revised = {**serialized, "id": alternate["run_id"], "run_id": alternate["run_id"], "plan": alternate,
                       "comparisons": {}}
            canonical.append(operational_run(wid, revised, configured, source_hash, scope, algorithms,
                                             {**assumptions, "continuity_scenario": mode}, payload.dataset_id, identifier))
        with store.transaction():
            snapshot(wid, payload)
            for item in canonical:
                run_store.publish(item)
            store.put_item(wid, "preview", identifier, dict(result=serialized, request=inputs, configuration=configured,
                           source=source, created_at=canonical[0].manifest["created_at"]))
        return response

    @router.get(base + "/previews", response_model=list[PreviewSummary])
    def completed(wid: str):
        with store.transaction(write=False) as db:
            state(wid)
            rows = db.execute("SELECT id, json_extract(content,'$.created_at') created_at, "
                              "json_extract(content,'$.request') request FROM workspace_items "
                              "WHERE workspace_id=? AND kind='preview' ORDER BY rowid DESC", (wid,))
            return [dict(id=row["id"], created_at=row["created_at"], start=request["start"], end=request["end"],
                         revision=request["revision"], origin=request["origin"])
                    for row in rows for request in (json.loads(row["request"]),) if "proposal_id" not in request]

    @router.get(base + "/previews/{identifier}", response_model=SavedPreview)
    def reopen(wid: str, identifier: str):
        with store.transaction(write=False):
            item = store.item(wid, "preview", identifier)
            if item is None:
                raise HTTPException(404, "Unknown preview.")
            return item

    @router.get(base + "/previews/{identifier}/timing", response_model=TimingResult)
    def saved_timing(wid: str, identifier: str, station_id: Id, start: date, end: date):
        item = reopen(wid, identifier)
        source = item["source"]
        require(source is not None, "missing_source", "This run has no prepared transaction source.")
        raw = store.raw(source["raw_id"])
        evidence = timing_evidence(Configuration.model_validate(item["configuration"]), raw,
                                   Columns.model_validate(source["columns"]), station_id, start, end)
        return {**evidence, "conditional_comparison": []}

    @router.get(base + "/previews/{identifier}/workbook")
    def download(wid: str, identifier: str, scenario: Mode | None = None):
        result = reopen(wid, identifier)["result"]
        if scenario and scenario not in result["comparisons"]:
            raise HTTPException(404, "Unknown comparison.")
        run_id = result["comparisons"][scenario]["run_id"] if scenario else result["run_id"]
        return Response(run_store.get(run_id).workbook,
                        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                        headers={"Content-Disposition": 'attachment; filename="operating-period-plan.xlsx"'})

    def chat_operation(workspace_id, run_id, session_token, operation, cap=None):
        access.require(session_token, workspace_id)
        run = run_store.get(run_id)
        if run is None or run.owner != workspace_id or run.manifest["kind"] != "operational":
            raise HTTPException(404, "Operational planning run not found.")
        original = run.result()
        if operation == "checkout_cap":
            if type(cap) is not int or cap < 0:
                raise ValueError("Use a nonnegative whole-number cap for checkout staffing.")
            stations = list(original["queue_recommendations"].values())
            selected = [item for item in stations if item["station"].casefold() == "checkout"] or stations
            roles = {item["role"] for item in selected}
            if len(roles) != 1 or len({item["station"] for item in selected}) != 1:
                raise ValueError("Open an operational run with one identifiable checkout station.")
            role = roles.pop()
            policy = run.manifest["configuration"]["roles"][role]
            if policy.get("maximum_headcount") is not None and cap > policy["maximum_headcount"]:
                raise ValueError("The requested cap exceeds the configured maximum.")
            saved = reopen(workspace_id, run_id)
            revised = calculate_preview(workspace_id, Preview.model_validate(saved["request"]),
                                        role_override=(role, cap), parent=run_id)
            run = run_store.get(revised.id)
        elif operation == "cheapest":
            evaluated = [run, *(run_store.get(plan["run_id"]) for plan in original["comparisons"].values())]
            parent_id = run.manifest["parent_run_id"]
            if parent_id:
                parent = run_store.get(parent_id)
                if parent and parent.owner == workspace_id:
                    evaluated.append(parent)
            feasible = [candidate for candidate in evaluated if candidate.result()["plan"]["status"] == "covered"
                        and candidate.result()["plan"]["service_target_status"] != "failed"]
            if not feasible:
                raise ValueError("None of the evaluated alternatives meets all staffing and service requirements.")
            run = min(feasible, key=lambda candidate: candidate.result()["summary"]["estimated_labor_cost"])
        elif operation not in {"summary", "shortage"}:
            raise ValueError("Choose an operational summary, shortages, checkout scenario or an alternative comparison.")
        result, manifest = run.result(), run.manifest
        facts = [{"metric": key, "value": value, "unit": METRIC_UNITS[key]}
                 for key, value in result["summary"].items() if key in METRIC_UNITS]
        if len(result["plan"]["queue_validation"]) == 1:
            queue = next(iter(result["plan"]["queue_validation"].values()))
            if queue["mean_wait_started_seconds"] is not None:
                facts.append({"metric": "mean_wait_started_seconds", "value": queue["mean_wait_started_seconds"], "unit": "seconds"})
        notes = {"checkout_cap": "Checkout scenario under the stated staffing cap.",
                 "cheapest": "Lowest estimated wage cost among evaluated alternatives that met staffing and modeled service targets."}
        return {"run_id": run.id, "scope": manifest["scope"], "facts": facts,
                "summary": notes.get(operation, "Operational planning results for the selected run."),
                "coverage_status": result["plan"]["status"], "service_target_status": result["plan"]["service_target_status"],
                "download_url": run.download_url, "assumptions": manifest["assumptions"]}

    app.include_router(router)
    return chat_operation
