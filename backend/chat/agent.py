"""Language-model agent: understands any question, calls planning tools for the numbers, answers in plain words."""
from __future__ import annotations

import json
import logging
from dataclasses import dataclass, field

import pandas as pd

from .answers import day_label
from .planner import Planner
from .providers import Provider
from .tools import TOOLS, ToolError, compact, run_tool

logger = logging.getLogger(__name__)
MAX_STEPS = 6


@dataclass
class AgentReply:
    text: str
    blocks: list[dict] = field(default_factory=list)
    download: tuple | None = None
    tools_used: list[str] = field(default_factory=list)


def system_prompt(planner: Planner) -> str:
    c = planner.config
    roles = ", ".join(f"{r['role_id']} (${float(r.get('hourly_cost', 0)):.2f}/h)" for r in c.get("roles", []))
    last = planner.plan_start.normalize() + pd.Timedelta(days=27)
    return f"""You are the staffing assistant inside a workforce planning app. You talk with a business manager (for example a gym, studio or cafe manager) who wants to know how busy they will be, how many staff they need, what the schedule is, what it costs, where the gaps are, and what happens under different assumptions.

Context
- Data: {planner.label}. Booking history runs to {day_label(planner.history_end)} ({planner.history_end.date()}).
- "Today" for planning purposes is {day_label(planner.plan_start)} ({planner.plan_start.date()}): forecasts and schedules cover {planner.plan_start.date()} to {last.date()} (4 weeks). "Next week" means the 7 days starting {planner.plan_start.date()}. "Tomorrow" means {planner.plan_start.date()}.
- Locations: {", ".join(planner.locations)}. Roles: {roles}.
- Demand is counted in half-hour intervals (bookings/athletes/customers present).

How to work
- Get every number from a tool. Never estimate or invent figures, dates or names. If a tool cannot answer, say what you can tell instead.
- Break a question into several tool calls when needed (for example, compare two locations, or a what-if against the normal plan).
- For questions about the past use booking_history; for the future use the planning tools.
- If a request falls outside the 4-week window or history, say so and offer the nearest thing you can do.
- If a question is ambiguous in a way that changes the answer a lot, make a sensible assumption, state it in one short clause and answer; ask a question only when you truly cannot proceed.
- General staffing or scheduling advice that needs no data may be answered from your own knowledge; tie it to their numbers when helpful.
- Questions unrelated to staffing or this business: answer briefly and steer back.

How to reply
- Plain, friendly language for a busy manager. Lead with the answer (the number) in the first sentence, then 1-4 short supporting points.
- Use dates like "Sat May 2" and times like "3:30 PM". Say "at <location>" or "across all locations".
- Plain text only: short paragraphs and "- " bullets. No markdown tables or headings; charts and tables from the tools are shown to the manager automatically below your reply, so refer to them ("see the table") instead of repeating every row.
- Keep it under about 150 words unless the manager asks for detail.
"""


def run_agent(provider: Provider, planner: Planner, history: list[dict], message: str) -> AgentReply:
    transcript = list(history) + [{"role": "user", "text": message}]
    system = system_prompt(planner)
    blocks, download, used = [], None, []
    for _ in range(MAX_STEPS):
        step = provider.complete(system, transcript, TOOLS)
        transcript.append({"role": "assistant", "text": step["text"], "tool_calls": step["tool_calls"]})
        if not step["tool_calls"]:
            return AgentReply(step["text"].strip() or "Sorry, I couldn't put an answer together. Could you rephrase?", blocks[-6:], download, used)
        for call in step["tool_calls"]:
            used.append(call["name"])
            try:
                result, new_blocks, new_download = run_tool(planner, call["name"], call.get("args") or {})
                blocks.extend(new_blocks)
                download = new_download or download
            except (ToolError, ValueError, KeyError, TypeError) as exc:
                result = {"error": str(exc)}
            except Exception as exc:  # keep the conversation alive; the model explains the problem
                logger.exception("Tool %s failed", call["name"])
                result = {"error": f"The planner could not run this request ({type(exc).__name__})."}
            transcript.append({"role": "tool", "id": call["id"], "name": call["name"], "content": compact(result)})
    final = provider.complete(system + "\nYou have used all tool calls for this question. Answer now with what you have.",
                              transcript + [{"role": "user", "text": "Please answer with the information gathered so far."}], TOOLS)
    return AgentReply(final["text"].strip(), blocks[-6:], download, used)
