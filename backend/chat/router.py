"""Chat API: a manager asks in plain words, the planning engine answers."""
from __future__ import annotations

import logging
import os
from pathlib import Path
from threading import Lock
from typing import Any, Callable
from functools import partial
import re
from uuid import uuid4

import pandas as pd
from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import Response
from pydantic import BaseModel, Field

from backend.planning_runs import fingerprint
from .answers import answer, day_label, resolve_window

from .answers import Reply, money, number
from .adaptive import BUDGET as ADAPTIVE_BUDGET, REPLAN, answer_adaptive, describe as describe_adaptive, proposal_handoff
from .workforce import answer_workforce, describe_workforce
from .availability import availability_reply, availability_request
from .budget_formulation import CEILING_CUE, reviewed_budget, unquantified_wage_ceiling
from .intent_validation import IntentValidation, PUBLISHED_CAPABILITIES, Requirement, fixed_source_problem, validate_intent
from .parser import Query, parse
from .conversations import ConversationHistory
from .material_integrity import budget_scope_comparison, forecast_review, release_review, unsupported_queue
from .model_policy import ChatModels, ModelPreference
from .workflows import ATTACHMENT, blocked_workflow, combined_request, execute_workflow, unsupported_constraint
from .providers import Provider, load_env_file, provider_from_env
from .requirement_language import advance_ledger, interpret_budget_turn, replace_wage_requirement
from .planner import Planner

ROOT = Path(__file__).resolve().parents[2]
SAMPLE = ROOT / "data" / "sample" / "synthetic_demand_16_weeks.csv"
DEMO_CONFIG = {
    "bucket_minutes": 30,
    "operating_hours": {**{str(d): "14:00-20:00" for d in range(5)}, "5": "10:00-16:00", "6": "10:00-16:00"},
    "closed_weekdays": [], "closed_dates": [], "closed_date_ranges": [], "special_operating_hours": {},
    "roles": [{"role_id": "manager", "hourly_cost": 25.0, "maximum_headcount": 1},
              {"role_id": "trainer", "hourly_cost": 18.0, "maximum_headcount": 6}],
    "coverage_rules": [{"role_id": "manager", "type": "static", "minimum_headcount": 1},
                       {"role_id": "trainer", "type": "ratio", "demand_units_per_worker": 4}],
    "fixed_coverage_windows": [], "location_overrides": {},
    "shift_constraints": {"minimum_hours": 2.0, "maximum_hours": 8.0, "start_increment_minutes": 30,
                          "pre_shift_buffer_minutes": 15, "post_shift_buffer_minutes": 15},
    "backtest_settings": {"metric": "wape", "training_days": 56, "folds": 2, "evaluation_horizon_days": 7, "forecast_days": 7, "models": ["seasonal_median", "seasonal_ewma", "holt_winters"]},
}
logger = logging.getLogger(__name__)
WORKFORCE_REVIEW = re.compile(r"\s*(?:please )?(?:assign|schedule) (?:named employees|actual employees|real employees|employees|my employees)"
                              r"(?: (?:based on|using|according to) (?:their |the |approved |current )*(?:availability|roster))?[.!?]?\s*", re.I)
ADD_EMPLOYEE_POLICY = re.compile(
    r"(?:please\s+)?(?:(?:(?:and\s+)?also|and)\s+(?:please\s+)?"
    r"(?:require|enforce|include|add|apply|impose|ensure)|add)\b", re.I,
)
GUIDED_START = (
    ("absence", re.compile(r"\s*(?:start|open|review) (?:an? |the )?(?:guided )?(?:employee absence|absence|disruption)(?: review)?[.!?]?\s*", re.I)),
    ("wage", re.compile(r"\s*(?:check|start|open|review) (?:an? |the )?(?:guided )?(?:labor budget|wage budget|hard budget|budget)(?: review)?[.!?]?\s*", re.I)),
    ("forecast", re.compile(r"\s*(?:check|start|open|review) (?:an? |the )?(?:guided )?forecast scope(?: review)?[.!?]?\s*", re.I)),
)
STUDIO_READS = frozenset({"help", "data", "acknowledgment", "history", "settings"})


class ChatContext(BaseModel):
    dataset_id: str | None = None
    workspace_id: str | None = None
    revision: int | None = None
    dataset_name: str | None = None
    config: dict | None = None
    settings: dict | None = None
    run_id: str | None = None
    planning_input_id: str | None = None
    adaptive_run_id: str | None = None
    workforce_schedule_id: str | None = Field(default=None, pattern=r'^[a-f0-9]{32}$')
    operational_workspace_id: str | None = None
    operational_run_id: str | None = None


class ChatIntro(ChatContext):
    provider: ModelPreference | None = None


class ChatRequest(ChatIntro):
    message: str
    conversation_id: str | None = None
    request_id: str | None = Field(default=None, min_length=1, max_length=100)


class ConversationUpdate(BaseModel):
    workspace_id: str | None = None
    title: str | None = Field(default=None, min_length=1, max_length=80)
    archived: bool | None = None


def synthetic_source(context):
    return all(getattr(context, key) is None for key in (
        "dataset_id", "planning_input_id", "dataset_name", "config", "settings", "revision", "run_id",
        "workforce_schedule_id", "adaptive_run_id", "operational_workspace_id", "operational_run_id",
    ))


def build_router(dataset_lookup: Callable[[str], Any], provider_factory: Callable[[], Provider | None] = provider_from_env,
                 *, resolve_plan=None, authorize=None, operational=None, conversation_db=None, workspace_access=None,
                 canonical_source=None, adaptive_result=None, capabilities=None, business_context=None,
                 workforce_result=None, workforce_changes=None) -> APIRouter:
    router = APIRouter(prefix="/api/chat", tags=["chat"])
    planners, conversations, local_books = {}, {}, {}
    lock = Lock()
    turn_locks = [Lock() for _ in range(64)]
    threads = ConversationHistory(conversation_db) if conversation_db else None
    studio_only = os.environ.get("WPA_DECISION_STUDIO_ONLY") == "1" or os.environ.get("WPA_BUSINESS_PILOT") == "1"
    if not studio_only:
        load_env_file()
    models = ChatModels(None if studio_only else provider_factory(), allow_external=not studio_only)
    capabilities = capabilities or PUBLISHED_CAPABILITIES
    sample = pd.read_csv(SAMPLE, parse_dates=["bucket_start"])

    def owner(request: Request, response: Response):
        token = getattr(request.state, "session_token", None) or request.cookies.get("wpa_session")
        if not token:  # Standalone router hosts without the app's workspace middleware.
            token = uuid4().hex
            response.set_cookie("wpa_session", token, httponly=True, samesite="lax")
        return token

    def verify_workspace(ctx, token):
        wid = ctx.operational_workspace_id or ctx.workspace_id
        if ctx.workspace_id and ctx.operational_workspace_id and ctx.workspace_id != ctx.operational_workspace_id:
            raise HTTPException(404, "The operational run is unavailable in this workspace.")
        if wid is not None and workspace_access is not None:
            workspace_access.require(token, wid)
        return wid

    def planner_for(ctx, token):
        if ctx.planning_input_id and any(value is not None for value in (ctx.dataset_id, ctx.revision, ctx.config, ctx.settings)):
            raise HTTPException(422, "An approved planning input already defines the data and forecast settings.")
        if ctx.planning_input_id and canonical_source is None:
            raise HTTPException(422, "Approved planning input is unavailable.")
        approved = canonical_source(ctx.workspace_id, ctx.planning_input_id, token) if canonical_source else None
        if os.environ.get("WPA_BUSINESS_PILOT") == "1" and not approved:
            raise HTTPException(409, "Approve the canonical planning input before using pilot forecast or chat analysis.")
        if approved:
            record, frame = approved
            dataset_id, revision = record["dataset_id"], record["dataset_revision"]
            config, settings = record["config"], record["settings"]
            label = "your approved planning input, version " + str(record["version"])
        elif ctx.dataset_id:
            if ctx.config is not None and not ctx.config.get("roles"):
                raise HTTPException(422, "Set up roles in Business configuration first.")
            frame = (authorize(ctx.workspace_id, ctx.dataset_id, ctx.revision, ctx.config, token)
                     if authorize else dataset_lookup(ctx.dataset_id))
            if frame is None:
                raise HTTPException(404, "That dataset is unavailable. Activate it on Import data.")
            if not ctx.config or not ctx.config.get("roles"):
                raise HTTPException(422, "Set up roles in Business configuration first.")
            config, label = ctx.config, f"your data ({ctx.dataset_name or 'imported dataset'})"
            dataset_id, revision, settings = ctx.dataset_id, ctx.revision, ctx.settings
        else:
            if ctx.run_id and not (ctx.workspace_id and resolve_plan):
                raise HTTPException(422, "Select the workspace or dataset for the requested run.")
            frame, config, label = sample, DEMO_CONFIG, "the built-in sample gym data (two sites, made-up numbers)"
            dataset_id, revision, settings = None, ctx.revision, None
        identity = [token, dataset_id, ctx.workspace_id, revision, config, settings, ctx.run_id, label]
        if approved:
            identity.append(ctx.planning_input_id)
        key = fingerprint(identity)
        with lock:
            if key in planners:
                return planners[key], key
        resolver = None
        if resolve_plan:
            source = {"planning_input_id": ctx.planning_input_id} if approved else {}
            resolver = partial(resolve_plan, dataset_id=dataset_id, workspace_id=ctx.workspace_id, revision=revision,
                               config=config, settings=settings if dataset_id else config["backtest_settings"],
                               session_token=token, run_id=ctx.run_id, sample_demand=None if dataset_id else frame, **source)
        try:
            planner = Planner(frame, config, label, resolve=resolver, settings=settings)
            if approved:
                planner.approved_horizon = settings['forecast_days']
                planner.config['timezone'] = record['timezone']
                planner.business_type = next((item['value'] for item in record['confirmed_operational_requirements']
                                              if item['field'] == 'business_type' and item['status'] == 'confirmed'), None)
            if ctx.run_id and resolver:
                source = resolver(start=None, days=None, location=None)
                scope, assumptions = source["scope"], source["run"]["assumptions"]
                planner.initial_query = Query(intent="summary", date=scope["start"], days=scope["days"],
                                              location=scope["location"], role=scope["role"], confidence=assumptions["confidence"],
                                              demand_change_pct=assumptions.get("demand_change_pct"),
                                              units_per_worker=assumptions.get("units_per_worker"), role_cap=assumptions.get("role_cap"))
            else:
                planner.initial_query = Query(intent="summary", start_offset=0, days=planner.settings["forecast_days"])
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc
        with lock:
            planners[key] = planner
            if len(planners) > 20:
                planners.pop(next(iter(planners)))
        return planner, key

    def describe(planner):
        return {"label": planner.label, "history_end": str(planner.history_end.date()), "plan_start": str(planner.plan_start.date()),
                "plan_start_label": day_label(planner.plan_start), "locations": planner.locations, "roles": planner.roles}

    def op_target(ctx):
        if bool(ctx.operational_workspace_id) != bool(ctx.operational_run_id):
            raise HTTPException(422, "Select an operational workspace and a completed run together.")
        if ctx.operational_run_id and (ctx.dataset_id or ctx.run_id or ctx.planning_input_id):
            raise HTTPException(422, "Select one planning source for this question.")
        if ctx.operational_run_id and operational is None:
            raise HTTPException(422, "Operational planning queries are unavailable on this server.")
        return bool(ctx.operational_run_id)

    def op_describe(result):
        scope = result.get("scope", {})
        return {"label": "the selected operational planning run", "history_end": scope.get("start") or "",
                "plan_start": scope.get("start") or "", "plan_start_label": scope.get("start") or "",
                "locations": [scope["location"]] if scope.get("location") else [], "roles": []}

    def intro(ctx, token):
        verify_workspace(ctx, token)
        if selected := workforce_source(ctx, token):
            return {'reply':'Ask about the selected employee roster.', 'suggestions':[], 'ai':None,
                    'data':describe_workforce(selected), 'capabilities':capabilities}
        if selected := adaptive_source(ctx, token):
            return {"reply": "Ask about this saved planning proposal.", "suggestions": [], "ai": None,
                    "data": describe_adaptive(selected), "capabilities": capabilities}
        if op_target(ctx):
            result = operational(ctx.operational_workspace_id, ctx.operational_run_id, token, "summary")
            return {"reply": "Ask about this operational plan.", "suggestions": [], "ai": None, "data": op_describe(result), "capabilities": capabilities}
        planner, _ = planner_for(ctx, token)
        reply = answer(planner, parse("help", planner.locations, planner.roles))
        selected, status = models.intro(ctx.provider, synthetic_source(ctx))
        result = {"reply": reply.text, "suggestions": reply.suggestions, "data": describe(planner),
                  "ai": selected.describe() if selected else None, "capabilities": capabilities}
        if status:
            result["model_status"] = status
        return result

    def adaptive_source(ctx, token):
        if not ctx.adaptive_run_id:
            return None
        if not ctx.workspace_id or not adaptive_result or any(
            getattr(ctx, field) is not None for field in
            ("dataset_id", "config", "settings", "run_id", "planning_input_id", "operational_run_id", "operational_workspace_id")
        ):
            raise HTTPException(422, "Select only one saved adaptive plan in its workspace.")
        return adaptive_result(ctx.workspace_id, ctx.adaptive_run_id, token)

    def workforce_source(ctx, token):
        if not ctx.workforce_schedule_id:
            return None
        if not ctx.workspace_id or not workforce_result or any(
            getattr(ctx, field) is not None for field in
            ('dataset_id', 'config', 'settings', 'run_id', 'planning_input_id', 'adaptive_run_id', 'operational_run_id', 'operational_workspace_id')
        ):
            raise HTTPException(422, 'Select only the saved employee roster and its workspace.')
        return workforce_result(ctx.workspace_id, ctx.workforce_schedule_id, token)

    @router.get("/providers")
    def model_catalog():
        return models.catalog()

    @router.post("/intro")
    def post_intro(ctx: ChatIntro, request: Request, response: Response):
        return intro(ctx, owner(request, response))

    @router.get("/intro")
    def get_intro(request: Request, response: Response):
        if request.query_params:
            raise HTTPException(422, "Use POST /api/chat/intro for uploaded dataset context.")
        return intro(ChatIntro(), owner(request, response))

    @router.post("")
    def chat(payload: ChatRequest, request: Request, response: Response):
        message = payload.message.strip()
        if not message or len(message) > 1000:
            raise HTTPException(422, "Type a question of up to 1,000 characters.")
        token = owner(request, response)
        workspace = verify_workspace(payload, token)
        saved_workforce = workforce_source(payload, token)
        saved_adaptive = adaptive_source(payload, token)
        op = op_target(payload)
        if saved_workforce:
            key = fingerprint([token, workspace, payload.workforce_schedule_id, 'workforce'])
        elif saved_adaptive:
            key = fingerprint([token, workspace, payload.adaptive_run_id, "adaptive"])
        elif op:
            key = fingerprint([token, payload.operational_workspace_id, payload.operational_run_id])
        else:
            planner, key = planner_for(payload, token)
        cid = payload.conversation_id or uuid4().hex
        request_identity = [key, message, payload.conversation_id]
        if payload.provider:
            request_identity.append(payload.provider.model_dump(mode="json"))
        request_key = fingerprint(request_identity)
        guard = payload.conversation_id or (token, workspace, payload.request_id or cid)
        with turn_locks[hash(guard) % len(turn_locks)]:
            expected = None
            if threads is not None:
                cached = threads.replay(token, workspace, payload.request_id, request_key)
                if cached is not None:
                    return cached
            if payload.conversation_id and threads is not None:
                conv, saved_key, expected = threads.state(token, workspace, cid)
            elif payload.conversation_id:
                conv = conversations.get(cid)
                if conv is None or conv["owner"] != token:
                    raise HTTPException(404, "Conversation unavailable.")
                saved_key = conv["source"]
            else:
                conv, saved_key = {"previous": None, "history": []}, key
            if saved_key != key:
                raise HTTPException(409, "The selected source has changed. Start a new conversation.")
            workflow = []
            used_model = model_status = None
            action = None
            intent = None
            ledger_update = None
            integrity = None
            guided = None
            scoped_reviews = conv.setdefault("material_reviews", {})
            try:
                starter = next((name for name, pattern in GUIDED_START if pattern.fullmatch(message)), None)
                if starter:
                    source_id = payload.workforce_schedule_id if starter == "absence" else payload.planning_input_id
                    if workspace and source_id:
                        guided = {"kind": starter, "source_id": source_id}
                        reviewed = Reply("Open the guided review to select the required fields from the approved source."), None
                    else:
                        reviewed = Reply("Select the approved roster for an absence review or approve the planning input for a budget or forecast review."), None
                else:
                    locations = planner.locations if not (saved_workforce or saved_adaptive or op) else ()
                    reviewed = (unsupported_queue(message, key, locations) or
                                release_review(message, key, scoped_reviews.get("protected_release"), saved_workforce))
                    if not reviewed and not (saved_workforce or saved_adaptive or op) and (payload.planning_input_id or not studio_only):
                        reviewed = ((budget_scope_comparison(message, planner, key) if payload.planning_input_id and not studio_only else None)
                                    or forecast_review(message, planner, key, scoped_reviews.get("demand_forecast"),
                                                       approved_source=bool(payload.planning_input_id)))
            except (ValueError, KeyError, TypeError, ArithmeticError) as exc:
                logger.warning("A source-bound review failed verification: %s", type(exc).__name__)
                reviewed = Reply("The proposed decision did not reconcile to the reviewed source. No planning result was saved."), None
            if reviewed:
                reply, integrity = reviewed
                if integrity:
                    scoped_reviews[integrity["operation"]] = integrity
                    if integrity["operation"] == "budget_scope_comparison" and conv.get("budget_requirement_ledger"):
                        ledger_update = advance_ledger(conv["budget_requirement_ledger"], "ambiguous", message, problem=reply.text)
                if saved_workforce:
                    data = describe_workforce(saved_workforce)
                elif saved_adaptive:
                    data = describe_adaptive(saved_adaptive)
                elif op:
                    data = op_describe({})
                else:
                    if reply.query:
                        conv["previous"] = reply.query
                    data = describe(planner)
            elif saved_workforce:
                if workforce_changes and availability_request(message):
                    if studio_only:
                        guided = {"kind": "absence", "source_id": payload.workforce_schedule_id, "statement": message}
                        reply = Reply("Review the employees, sites and absence dates before preparing an availability change.")
                    else:
                        reply, action = availability_reply(workforce_changes, workspace, token, payload.workforce_schedule_id, message)
                else:
                    reply, action = answer_workforce(saved_workforce, message)
                data = describe_workforce(saved_workforce)
            elif saved_adaptive:
                data = describe_adaptive(saved_adaptive)
                problem = fixed_source_problem(message, data['locations'], data['roles'])
                if problem:
                    reply = Reply(problem)
                elif unquantified_wage_ceiling(message):
                    reply = Reply("What exact USD wage cap should this review use?")
                else:
                    reply, action = answer_adaptive(saved_adaptive, message)
            elif op and studio_only:
                reply, data = Reply("Open the selected operational plan in Results to review its saved calculations."), op_describe({})
            elif op:
                selected = conv.get("op_run", payload.operational_run_id)
                problem = fixed_source_problem(message, operational=True)
                reply, meta = ((Reply(problem), {}) if problem else
                               operational_answer(operational, payload.operational_workspace_id, selected, token, message))
                if reply.run_id:
                    conv["op_run"] = reply.run_id
                data = op_describe(meta)
            else:
                planner = planner.with_parent(conv.get("last_run_id"))
                previous = conv["previous"] or planner.initial_query
                q = parse(message, planner.locations, planner.roles, previous)
                own_data = bool(payload.dataset_id or payload.planning_input_id)
                ledger = conv.get("budget_requirement_ledger")
                budget = None
                try:
                    budget = interpret_budget_turn(message, planner.locations, ledger)
                    handoff = None if budget else proposal_handoff(message, payload.run_id or conv.get("last_run_id"))
                    workforce_review = WORKFORCE_REVIEW.fullmatch(message) and workspace and capabilities.get('named_scheduling') == 'review'
                    handled = set()
                    if workforce_review:
                        handled.add('named_scheduling')
                    if handoff and payload.planning_input_id:
                        if REPLAN.search(message):
                            handled.add('sequential_planning')
                        if ADAPTIVE_BUDGET.search(message):
                            handled.add('hard_budget')
                    if own_data and not payload.planning_input_id and business_context and workspace:
                        # Workspace metadata stays local and is never included in a model request.
                        planner.business_type = business_context(workspace, token)
                    if not budget:
                        intent = validate_intent(planner, q, capabilities=capabilities, handled=handled, uploaded=own_data,
                                                 has_context=conv['previous'] is not None)
                        q = intent.request
                    if budget and not payload.planning_input_id:
                        reply = Reply("Review and approve current demand before calculating a hard-budget proposal.")
                    elif budget and budget.problem:
                        pending = ledger.get("trace") if ledger and ledger["status"] == "missing" else None
                        retained = pending if budget.status == "missing" else None
                        ledger_update = advance_ledger(ledger, budget.status, message, trace=retained, problem=budget.problem)
                        reply = Reply(budget.problem)
                    elif budget and not budget.correction and (previous.role or any(value is not None for value in
                                      (previous.demand_change_pct, previous.units_per_worker, previous.role_cap))):
                        reply = Reply("This conversation has a role or scenario assumption. Start a budget review from the approved baseline.")
                    elif budget:
                        def existing_scope():
                            run = planner.resolve(start=None, days=None, location=None)["run"]
                            if (run["scope"]["role"] or run["assumptions"]["confidence"] != planner.settings["confidence_label"]
                                or any(run["assumptions"].get(key) is not None
                                       for key in ("demand_change_pct", "units_per_worker", "role_cap"))):
                                raise ValueError("The selected schedule uses assumptions that require separate review.")
                            return run

                        source = existing_scope if planner.resolve and (payload.run_id or conv.get("last_run_id")) else None
                        if budget.correction:
                            trace = replace_wage_requirement(ledger["trace"], budget.correction, message)
                        else:
                            _, trace = reviewed_budget(message, budget.draft, planner, payload.planning_input_id,
                                                       selected_schedule=source)
                        values = {**trace.get("retained_review_values", {}),
                                  **{row["field"]: row["value"] for row in trace["requirements"]}}
                        if "budget_cents" not in values:
                            problem = "What exact USD wage cap should this review use? I’ve kept the scope and coverage you supplied."
                            ledger_update = advance_ledger(ledger, "missing", message, trace=trace, problem=problem)
                            reply = Reply(problem)
                        else:
                            ledger_update = advance_ledger(ledger, "proposed", message, trace=trace)
                            if budget.correction and ledger["status"] != "missing":
                                reply = Reply("I updated the paid-wage cap. Review the cap, scope and coverage before calculating.")
                            else:
                                reply = Reply("Review the exact paid-wage cap, scope and coverage policy before calculating.")
                            action = {"kind": "adaptive_review", "mode": "budget", "parent_run_id": None, **values}
                            intent = IntentValidation(q, tuple(Requirement(key, str(value), "supported") for key, value in values.items()))
                            if threads is not None:
                                action["formulation"] = ledger_update["trace"]
                                action["formulation_ref"] = {"conversation_id": cid, "formulation_id": trace["id"]}
                    elif (ledger and ledger["active_formulation_id"] and ADD_EMPLOYEE_POLICY.match(message)
                          and any(item.category == "employee_constraints" and item.explanation for item in intent.requirements)):
                        problem = "This wage review cannot enforce the added employee policy. Review it through the employee scheduling workflow before calculating."
                        ledger_update = advance_ledger(ledger, "unsupported", message, problem=problem)
                        reply = Reply(problem)
                    elif workforce_changes and availability_request(message) and not studio_only:
                        reply, action = availability_reply(workforce_changes, workspace, token, None, message)
                        if not workspace:
                            action = None
                    elif intent.problem:
                        if combined_request(message):
                            workflow = blocked_workflow(q, own_data)
                        reply = Reply(intent.problem)
                    elif workforce_review:
                        reply = Reply('Open Employee rosters to confirm the staffing plan, roster and availability. You can then calculate and review a named proposal.')
                        action = {'mode': 'workforce'}
                    elif handoff and payload.planning_input_id:
                        reply, action = handoff
                        if action and (q.role or (q.location and action['mode'] == 'rolling') or any(
                            value is not None for value in (q.demand_change_pct, q.units_per_worker, q.role_cap)
                        )):
                            reply = Reply('Review this scenario against the approved scope first. This chat review cannot carry the requested role, location or demand adjustment into the same proposal.')
                            action = None
                        if action and q.explicit_time:
                            start, days, _ = resolve_window(planner, q)
                            action.update(start_date=str(start.date()), horizon_days=days)
                        if action and q.location:
                            action['location'] = q.location
                        if action and action['mode'] == 'budget' and 'budget_cents' in action:
                            reply = Reply('State one exact direct-wage cap, such as “The hard budget is $500 for Monday.” '
                                          'Review any other requirements in the workspace before calculating.')
                            action = None
                    elif handoff and not own_data:
                        reply = Reply("Review and approve current demand before calculating a replan or hard-budget proposal.")
                    elif studio_only and (not q.recognized or q.intent not in STUDIO_READS or combined_request(message)):
                        if payload.planning_input_id and q.intent in {"forecast", "peak"}:
                            guided = {"kind": "forecast", "source_id": payload.planning_input_id, "statement": message}
                        reply = Reply("Choose the guided forecast or budget review to confirm the site, dates and operation before calculating. "
                                      "Use Employee rosters for a schedule change or open Results to read a saved plan.")
                    elif combined_request(message):
                        reply, workflow = execute_workflow(planner, q, own_data)
                    elif not own_data and ATTACHMENT.search(message.casefold()):
                        reply = Reply("Upload and activate the spreadsheet as planning demand before I calculate from it.")
                    elif reason := unsupported_constraint(message):
                        reply = Reply(reason)
                    else:
                        visible = [{"role":turn["role"], "text":turn["text"]}
                                   for turn in conv["history"] if turn.get("model_visible")]
                        reply, used_model, model_status = models.answer(payload.provider, synthetic_source(payload),
                            planner, visible, q, conv["previous"])
                except (ValueError, KeyError, TypeError, ArithmeticError) as exc:
                    if payload.planning_input_id and (budget or CEILING_CUE.search(message)):
                        ledger_update = advance_ledger(ledger, "unsupported", message, problem=str(exc))
                    reply = Reply(f"I couldn't complete the requested planning operation. {exc}")
                except HTTPException:
                    raise
                except Exception:
                    logger.exception("Planning operation failed")
                    reply = Reply("The planning operation failed. No verified result is available for this question.")
                if intent is None and (budget or ledger_update):
                    state = "unsupported" if payload.planning_input_id else "missing"
                    if ledger_update:
                        state = ledger_update["status"]
                    intent = IntentValidation(q, (Requirement("hard_budget", "paid-wage review", state, reply.text),))
                if reply.query:
                    conv["previous"] = reply.query
                if reply.run_id:
                    conv["last_run_id"] = reply.run_id
                if reply.run_id in planner.local_runs:
                    run = planner.local_runs[reply.run_id]
                    local_books[run.id] = (token, run.workbook)
                    reply.download_url = f"/api/chat/workbooks/{run.id}"
                data = describe(planner)
            model_visible = bool(intent and not intent.problem and not action)
            conv["history"] = (conv["history"] + [{"role":"user", "text":message, "model_visible":model_visible},
                                                  {"role":"assistant", "text":reply.text, "model_visible":model_visible}])[-12:]
            result = {"conversation_id": cid, "reply": reply.text, "blocks": reply.blocks,
                      "suggestions": reply.suggestions, "download_url": reply.download,
                      "data": data, "understood": reply.tools_used, "engine": "ai" if used_model else "rules",
                      "run_id": reply.run_id, "facts": reply.facts, "scope": reply.scope,
                      "assumptions": reply.assumptions, "source_evidence": reply.source_evidence,
                      "ai": used_model.describe() if used_model else None, "workflow": workflow}
            if model_status:
                result["model_status"] = model_status
            if reply.run_id and payload.planning_input_id:
                result["planning_input_id"] = payload.planning_input_id
            if reply.run_id and saved_adaptive:
                result["planning_input_id"] = saved_adaptive["run"]["planning_input"]["id"]
            if action:
                result["action"] = action
            if intent:
                result["intent_validation"] = intent.as_dict()
            if integrity:
                result["material_integrity"] = integrity
                forecast_excluded = studio_only and any(row["field"] == "operation" and row["negated"]
                                                        for row in integrity["requirements"])
                if payload.planning_input_id and integrity["operation"] == "demand_forecast" and not integrity["ready"] and not forecast_excluded:
                    guided = {"kind": "forecast", "source_id": payload.planning_input_id, "statement": message}
                    if threads is not None:
                        guided["conversation_ref"] = {"conversation_id": cid, "review_id": uuid4().hex}
            if payload.workforce_schedule_id and not action and not integrity and availability_request(message) and not reply.run_id:
                guided = {"kind": "absence", "source_id": payload.workforce_schedule_id, "statement": message}
            if payload.planning_input_id and ledger_update and not action:
                guided = {"kind": "wage", "source_id": payload.planning_input_id, "statement": message}
            if workspace and guided:
                result["guided_start"] = guided
            if ledger_update:
                conv["budget_requirement_ledger"] = ledger_update
                result["requirement_ledger"] = ledger_update
            if threads is not None:
                context_keys = ChatContext.model_fields.keys()
                context = payload.model_dump(include=set(context_keys), exclude_none=True)
                return threads.append(token, workspace, cid, key, context, expected, conv, message, result,
                                      payload.request_id, request_key)
            conversations[cid] = {**conv, "source": key, "owner": token}
            return result

    def history_owner(request, response, workspace_id):
        if threads is None:
            raise HTTPException(404, "Conversation history is unavailable.")
        token = owner(request, response)
        if workspace_access is not None and workspace_id is not None:
            workspace_access.require(token, workspace_id)
        return token

    @router.get("/conversations")
    def list_conversations(request: Request, response: Response, workspace_id: str | None = None,
                           q: str = "", archived: bool = False):
        token = history_owner(request, response, workspace_id)
        if len(q) > 100:
            raise HTTPException(422, "Search terms may contain up to 100 characters.")
        return {"conversations": threads.list(token, workspace_id, archived, q.strip())}

    @router.get("/conversations/{identifier}")
    def read_conversation(identifier: str, request: Request, response: Response, workspace_id: str | None = None):
        token = history_owner(request, response, workspace_id)
        return threads.detail(token, workspace_id, identifier)

    @router.patch("/conversations/{identifier}")
    def update_conversation(identifier: str, patch: ConversationUpdate, request: Request, response: Response):
        token = history_owner(request, response, patch.workspace_id)
        title = " ".join(patch.title.split()) if patch.title is not None else None
        if title == "" or (title is None and patch.archived is None):
            raise HTTPException(422, "Provide a title or archive setting.")
        return threads.update(token, patch.workspace_id, identifier, title, patch.archived)

    @router.delete("/conversations/{identifier}", status_code=204)
    def delete_conversation(identifier: str, request: Request, response: Response, workspace_id: str | None = None):
        token = history_owner(request, response, workspace_id)
        threads.delete(token, workspace_id, identifier)

    @router.get("/workbooks/{run_id}")
    def workbook(run_id: str, request: Request, response: Response):
        token = owner(request, response)
        entry = local_books.get(run_id)
        if not entry or entry[0] != token:
            raise HTTPException(404, "Workbook unavailable.")
        return Response(entry[1], media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                        headers={"Content-Disposition": 'attachment; filename="staffing_plan.xlsx"'})

    return router


def operational_answer(resolver, workspace, run_id, token, message):
    """Route supported operating-policy questions without guessing a changed scope."""
    text = message.lower()
    cap = None
    if re.search(r"\b(saturday|sunday|monday|tuesday|wednesday|thursday|friday|tomorrow|location|north|south|days?|weeks?|months?|percent)\b|%|\d{4}-\d\d", text):
        return Reply("This operational preview has a fixed date range, location and demand assumption. Select or create a preview for the requested scope."), {}
    if re.search(r"reduce|set|cap|restrict|limit", text):
        m = re.search(r"checkout(?: staff(?:ing)?| workers?| servers?)?(?: down)? (?:to|at) (one|two|three|zero|\d+)\b", text)
        if not m:
            return Reply("Which whole-number checkout staffing cap should the operational preview use?"), {}
        word = m[1]
        cap = int(word) if word.isdigit() else {"zero": 0, "one": 1, "two": 2, "three": 3}[word]
        operation = "checkout_cap"
    elif "cheapest" in text or "lowest cost" in text:
        operation = "cheapest"
    elif re.search(r"short|missing|gaps|coverage", text):
        operation = "shortage"
    elif re.search(r"summary|cost|wages|wait|hours|staff|demand|schedule", text):
        operation = "summary"
    else:
        return Reply("Ask about the selected run’s cost, modeled wait, coverage shortage, or checkout staffing cap."), {}
    try:
        result = resolver(workspace, run_id, token, operation, cap=cap)
    except ValueError as exc:
        return Reply(str(exc)), {}
    facts = [{**f, "run_id": result["run_id"], "scope": result["scope"]} for f in result["facts"]]
    values = {f["metric"]: f["value"] for f in facts}
    lines = [result["summary"]]
    if "estimated_labor_cost" in values and "paid_hours" in values:
        lines.append(f"Estimated wages are {money(values['estimated_labor_cost'])} for {number(values['paid_hours'])} paid hours.")
    if "uncovered_worker_slots" in values:
        lines.append(f"Coverage has {number(values['uncovered_worker_slots'])} uncovered worker-slots.")
    if "mean_wait_started_seconds" in values:
        lines.append(f"Under this run’s queue assumptions, modeled mean wait among customers who start service is "
                     f"{number(values['mean_wait_started_seconds'])} seconds.")
    if result.get("service_target_status"):
        lines.append(f"Modeled service target status: {result['service_target_status']}.")
    reply = Reply(" ".join(lines), run_id=result["run_id"], scope=result["scope"], facts=facts,
                  assumptions=result.get("assumptions", {}), downloadable=bool(result.get("download_url")),
                  download_url=result.get("download_url"), tools_used=[operation])
    return reply, result
