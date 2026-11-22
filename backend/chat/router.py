"""Chat API: a manager asks in plain words, the planning engine answers."""
from __future__ import annotations

import json
import logging
from pathlib import Path
from threading import Lock
from typing import Any, Callable
from uuid import uuid4

import pandas as pd
from fastapi import APIRouter, HTTPException
from fastapi.responses import Response
from pydantic import BaseModel

from planning_engine.workflow import write_plan_workbook
from .answers import answer, day_label
import os

from .agent import run_agent
from .answers import Reply, resolve_window
from .parser import parse
from .providers import Provider, provider_from_env
from .planner import Planner, fingerprint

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
    "backtest_settings": {"metric": "wape", "training_days": 56, "models": ["seasonal_median", "seasonal_ewma", "holt_winters"]},
}
logger = logging.getLogger(__name__)


class ChatRequest(BaseModel):
    message: str
    conversation_id: str | None = None
    dataset_id: str | None = None
    dataset_name: str | None = None
    config: dict | None = None


FOLLOW_UPS = {
    "staffing_plan": ["Show me the schedule for the busiest day", "What if bookings go up 15%?"],
    "shift_schedule": ["Where are the gaps?", "How much will this cost?"],
    "demand_forecast": ["How many staff do I need for that?", "How does that compare with last month?"],
    "labor_cost": ["How could I lower the cost?", "Compare typical vs a busy week"],
    "coverage_gaps": ["How can I fill the quiet hours?", "Show the schedule for the quietest day"],
    "booking_history": ["What should I expect next week?", "Which weekday is usually busiest?"],
}


def ai_allowed(provider: Provider | None, own_data: bool) -> tuple[bool, str]:
    """External AI services are used with the sample data only, unless explicitly allowed (course AI policy)."""
    if provider is None:
        return False, ""
    if own_data and not provider.local and os.environ.get("WPA_CHAT_EXTERNAL_REAL_DATA") != "1":
        return False, ("Note: the online AI is switched off for your own booking data, so I used the built-in question rules. "
                       "Use a local model (Ollama) to chat freely about real data.")
    return True, ""


def build_router(dataset_lookup: Callable[[str], Any], provider_factory: Callable[[], Provider | None] = provider_from_env) -> APIRouter:
    router = APIRouter(prefix="/api/chat", tags=["chat"])
    planners: dict[str, Planner] = {}
    conversations: dict[str, dict] = {}
    lock = Lock()
    provider = provider_factory()

    def planner_for(dataset_id: str | None, config: dict | None, name: str | None) -> Planner:
        if dataset_id:
            frame = dataset_lookup(dataset_id)
            if frame is None:
                raise HTTPException(404, "That dataset is no longer loaded. Import it again on Import data.")
            if not config or not config.get("roles"):
                raise HTTPException(422, "Set up roles in Business configuration first.")
            key, label = fingerprint(dataset_id, config), f"your data ({name or 'imported dataset'})"
        else:
            frame, config, key, label = None, DEMO_CONFIG, "sample", "the built-in sample gym data (two sites, made-up numbers)"
        with lock:
            if key not in planners:
                if frame is None:
                    frame = pd.read_csv(SAMPLE, parse_dates=["bucket_start"])
                planners[key] = Planner(frame, config, label)
                if len(planners) > 8:
                    planners.pop(next(iter(planners)))
            return planners[key]

    def describe(planner: Planner) -> dict:
        return {"label": planner.label, "history_end": str(planner.history_end.date()), "plan_start": str(planner.plan_start.date()),
                "plan_start_label": day_label(planner.plan_start), "locations": planner.locations, "roles": planner.roles}

    @router.post("")
    def chat(request: ChatRequest):
        message = request.message.strip()
        if not message:
            raise HTTPException(422, "Type a question.")
        if len(message) > 1000:
            raise HTTPException(422, "Please keep questions under 1,000 characters.")
        planner = planner_for(request.dataset_id, request.config, request.dataset_name)
        with lock:
            conversation = conversations.setdefault(request.conversation_id or uuid4().hex[:12], {"previous": None, "download": None})
            conversation_id = next(k for k, v in conversations.items() if v is conversation)
        same = conversation.get("planner") is planner
        previous = conversation["previous"] if same else None
        history = conversation.get("history", []) if same else []
        use_ai, note = ai_allowed(provider, bool(request.dataset_id))
        engine, suggestions, download, understood = "rules", [], None, []
        text, blocks = None, []
        if use_ai:
            try:
                result = run_agent(provider, planner, history, message)
                text, blocks, engine, understood = result.text, result.blocks, "ai", result.tools_used
                if result.download:
                    conversation["download"] = (planner, *result.download)
                    download = f"/api/chat/{conversation_id}/workbook"
                suggestions = FOLLOW_UPS.get(result.tools_used[-1] if result.tools_used else "", [])
            except Exception as exc:  # network, key, quota or format problems: answer with the rules instead
                logger.warning("AI chat unavailable, using rules: %s", exc)
                note = "Note: the AI service didn't respond, so I answered with the built-in question rules."
        if text is None:
            q = parse(message, planner.locations, planner.roles, previous)
            try:
                reply = answer(planner, q)
            except ValueError as exc:
                reply = Reply(f"I couldn't work that out: {exc}", suggestions=["How many staff do I need next week?"])
            text, blocks, suggestions, understood = reply.text, reply.blocks, reply.suggestions, q.understood
            conversation["previous"] = q
            if reply.downloadable:
                start, days, problem = resolve_window(planner, q)
                if not problem:
                    conversation["download"] = (planner, start, days, q.confidence or "Typical", q.location, q.demand_change_pct, q.units_per_worker, q.role)
                    download = f"/api/chat/{conversation_id}/workbook"
            if note:
                text += "\n\n" + note
        conversation["planner"] = planner
        conversation["history"] = (history + [{"role": "user", "text": message}, {"role": "assistant", "text": text}])[-16:]
        return {"conversation_id": conversation_id, "reply": text, "blocks": blocks, "suggestions": suggestions,
                "download_url": download, "data": describe(planner), "understood": understood, "engine": engine,
                "ai": provider.describe() if provider and engine == "ai" else None}

    @router.get("/intro")
    def intro(dataset_id: str | None = None, dataset_name: str | None = None, config: str | None = None):
        planner = planner_for(dataset_id, json.loads(config) if config else None, dataset_name)
        q = parse("help", planner.locations, planner.roles)
        reply = answer(planner, q)
        use_ai, _ = ai_allowed(provider, bool(dataset_id))
        text = reply.text
        if use_ai:
            text = text.replace("Ask me in your own words, for example:", "Ask me anything about staffing, schedules, costs or bookings, in your own words. For example:")
        return {"reply": text, "suggestions": reply.suggestions, "data": describe(planner),
                "ai": provider.describe() if use_ai else None}

    @router.get("/{conversation_id}/workbook")
    def workbook(conversation_id: str):
        conversation = conversations.get(conversation_id)
        if not conversation or not conversation.get("download"):
            raise HTTPException(404, "Ask for a plan first, then download it.")
        planner, start, days, *rest = conversation["download"]
        result = planner.plan(start, days, *rest)
        content = write_plan_workbook(result["forecast"], result["plan"])
        name = f"staffing_plan_{start.date()}_{days}d.xlsx"
        return Response(content, media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                        headers={"Content-Disposition": f'attachment; filename="{name}"'})

    return router
