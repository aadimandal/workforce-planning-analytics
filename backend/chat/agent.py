"""Models propose operations. Only a successful server operation can produce a planning answer."""
from __future__ import annotations

import json
from dataclasses import replace

from .answers import Reply, answer, day_label, resolve_window
from .history_window import resolve_history_window
from .intent_validation import MULTIPLE_LOCATIONS, validate_intent
from .parser import Query, parse
from .planner import Planner
from .providers import Provider
from .tools import INTENT, TOOLS, ProposalFormatError, ToolError, _match, execute_tool, validate_call

MAX_STEPS = 4
NAMES = {intent: name for name, intent in INTENT.items()}


def system_prompt(planner: Planner) -> str:
    return (f"Route the manager's question to the analytical tools. Return tool calls for requested operations. "
            f"The server renders the final answer. Use only scope and assumptions requested by the manager. "
            f"Planning starts {planner.plan_start.date()}, after history through {day_label(planner.history_end)}. "
            f"Locations: {', '.join(planner.locations)}. Roles: {', '.join(planner.roles)}. "
            "Use plan_summary for demand, wages and paid hours together. Use booking_history for past demand. "
            "A coverage gap counts worker-slots. Do not infer unique employee counts.")


def history_args(planner, q):
    text = q.raw.lower()
    window = resolve_history_window(planner, q)
    if window.problem:
        raise ToolError(window.problem)
    group = next((key for key in ('weekday', 'month', 'week', 'hour', 'location') if 'by ' + key in text), q.history_group or 'day')
    q.history_range, q.history_group = (str(window.start), str(window.end)), group
    args = dict(start_date=str(window.start), end_date=str(window.end), group_by=group)
    if q.location:
        args["location"] = q.location
    return args


def rules_reply(planner, q):
    assessment = validate_intent(planner, q)
    if assessment.problem:
        return Reply(assessment.problem)
    q = assessment.request
    if q.intent == 'acknowledgment':
        return Reply('You’re welcome.')
    if not q.recognized:
        return Reply("Would you like a staffing comparison for each location? Select its scope before planning.")
    if q.intent == 'history':
        window = resolve_history_window(planner, q)
        reply, _ = execute_tool(planner, 'booking_history', history_args(planner, q))
        reference = 'calendar reference' if window.mode == 'calendar_week' else 'latest observed date'
        reply.text += f' I used {window.label}, {window.start} to {window.end} ({reference} {window.reference}).'
        reply.source_evidence['selection'] = {'mode': window.mode, 'reference_date': str(window.reference),
                                              'start': str(window.start), 'end': str(window.end)}
        reply.tools_used, reply.query = ['booking_history'], q
        return reply
    reply = answer(planner, q)
    if reply.run_id:
        reply.tools_used = [NAMES.get(q.intent, q.intent)]
    return reply


def combine(replies):
    primary = next((reply for reply in replies if reply.run_id), replies[0])
    combined = replace(primary, text="\n\n".join(r.text for r in replies),
                       blocks=[block for r in replies for block in r.blocks],
                       facts=[fact for r in replies for fact in r.facts],
                       tools_used=[tool for r in replies for tool in r.tools_used])
    return combined


def matches_scope(planner, query, args, multiple):
    if 'location' in args and (query.location is not None or not multiple):
        if _match(args['location'], planner.locations, 'location') != query.location:
            return False
    if 'role' in args and _match(args['role'], planner.roles, 'role') != query.role:
        return False
    if 'when' in args:
        model_window = parse(args['when'], planner.locations, planner.roles)
        if resolve_window(planner, model_window)[:2] != resolve_window(planner, query)[:2]:
            return False
    return all(arg not in args or args[arg] == getattr(query, field) for arg, field in (
        ('protection', 'confidence'), ('demand_change_pct', 'demand_change_pct'), ('units_per_worker', 'units_per_worker'),
    ))


def run_agent(provider: Provider, planner: Planner, history: list[dict], message: str, query: Query | None = None) -> Reply:
    assessment = validate_intent(planner, query or parse(message, planner.locations, planner.roles))
    if assessment.problem:
        return Reply(assessment.problem)
    q = assessment.request
    if q.intent in {'history', 'help', 'data'}:
        return rules_reply(planner, q)
    transcript = list(history) + [{"role": "user", "text": message}]
    if q.intent == 'acknowledgment':
        provider.complete(system_prompt(planner), transcript, [])
        return rules_reply(planner, q)
    results, seen = [], set()
    multiple = bool(MULTIPLE_LOCATIONS.search(message))
    for _ in range(MAX_STEPS):
        step = provider.complete(system_prompt(planner), transcript, TOOLS)
        calls = step.get("tool_calls")
        if not calls:
            break
        if not isinstance(calls, list) or len(calls) > 8:
            return Reply("The model proposed an invalid set of analytical operations. Please rephrase the question.")
        transcript.append({"role": "assistant", "text": "", "tool_calls": calls})
        advanced = False
        for c in calls:
            try:
                name, args = c["name"], c["args"]
                try:
                    validate_call(planner, name, args)
                except ToolError as exc:
                    return Reply(f"The model proposed invalid tool arguments. {exc}", rejected_proposal=isinstance(exc, ProposalFormatError))
                expected = NAMES.get(q.intent)
                if not multiple and q.recognized and expected and name != expected:
                    return rules_reply(planner, q)
                if name in INTENT and not matches_scope(planner, q, args, multiple):
                    return rules_reply(planner, q)
                # Only an operation grounded in the manager's resolved scope can run.
                chosen = name
                context = q
                if multiple and name in INTENT and args.get("location"):
                    context = replace(q, location=_match(args["location"], planner.locations, "location"))
                elif name in INTENT and q.recognized and q.intent in NAMES:
                    chosen = NAMES[q.intent]
                if name == "booking_history":
                    if q.intent != "history" and q.recognized and not multiple:
                        chosen = NAMES.get(q.intent)
                        if not chosen:
                            raise ToolError("The requested metric needs a different analytical operation.")
                    else:
                        args = history_args(planner, q)
                if name == "planning_settings" and q.recognized and q.intent in NAMES:
                    chosen = NAMES[q.intent]
                if q.intent == "history":
                    chosen, args = "booking_history", history_args(planner, q)
                if chosen in INTENT:
                    args = {}
                key = (chosen, context.location, json.dumps(args, sort_keys=True))
                if key in seen:
                    continue
                reply, payload = execute_tool(planner, chosen, args, context=context)
                reply.tools_used = [chosen]
                if reply.query is None:
                    reply.query = q
                results.append(reply)
                seen.add(key)
                advanced = True
                transcript.append({"role": "tool", "id": c["id"], "name": name,
                                   "content": json.dumps({"operation": chosen, "run_id": reply.run_id,
                                                          "summary": payload.get("summary", reply.text)}, default=str)})
            except (ValueError, KeyError, TypeError) as exc:
                return Reply(f"I couldn't complete the requested operation. {exc}")
        if not advanced or (q.recognized and not multiple):
            break
    if not results:
        # A no-call model may still be handled by the independently resolved rules.
        return rules_reply(planner, q)
    combined = combine(results)
    combined.model_routed = True
    return combined
