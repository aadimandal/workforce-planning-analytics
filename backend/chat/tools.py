"""Tools the language model can call. Every number comes from the planning engine or the booking history.

Each tool returns (result_for_model, blocks_for_screen, download). The model reads
the compact JSON result; the manager sees the charts and tables.
"""
from __future__ import annotations

import json
import math
from dataclasses import replace

import pandas as pd

from backend.planning_runs import fingerprint
from .answers import Reply, answer, bars, clock, day_label, number, resolve_window, table
from .parser import Query, parse
from .planner import Planner

WHEN = {"type": "string", "description": "Time period in plain words, e.g. 'next week', 'saturday', 'tomorrow', 'next 3 days', "
                                          "'the weekend', 'next 2 weeks', or a date 'YYYY-MM-DD'. Defaults to next week."}
LOCATION = {"type": "string", "description": "One location ID from the context, or omit for all locations."}
ROLE = {"type": "string", "description": "One role from the context, or omit for all roles."}
PROTECTION = {"type": "string", "enum": ["Typical", "Cautious", "Conservative"],
              "description": "Typical = median demand; Cautious = busier than usual (80th percentile); Conservative = very busy (90th percentile)."}
CHANGE = {"type": "number", "description": "What-if: percent change in demand, e.g. 20 for +20%, -10 for -10%."}
RATIO = {"type": "number", "description": "What-if: how many customers/athletes one worker of the demand-driven role can handle."}


def _schema(**props):
    return {"type": "object", "properties": props, "required": [], "additionalProperties": False}


TOOLS = [
    {"name": "staffing_plan", "description": "How many staff are needed: shifts per day, most staff at once, paid hours and cost, by day and role. "
                                             "Runs the forecast and the shift optimizer.",
     "input_schema": _schema(when=WHEN, location=LOCATION, role=ROLE, protection=PROTECTION, demand_change_pct=CHANGE, units_per_worker=RATIO)},
    {"name": "shift_schedule", "description": "The optimized shift list (start/end times, role, location, headcount, cost). "
                                              "Use one or two days for a detailed timeline; longer periods give a per-day summary.",
     "input_schema": _schema(when=WHEN, location=LOCATION, role=ROLE, protection=PROTECTION, demand_change_pct=CHANGE, units_per_worker=RATIO)},
    {"name": "demand_forecast", "description": "Expected bookings/demand per day (or per half hour for a single day), compared with the recent average.",
     "input_schema": _schema(when=WHEN, location=LOCATION, protection=PROTECTION, demand_change_pct=CHANGE)},
    {"name": "labor_cost", "description": "Labor cost and paid hours by day and role, and cost per expected booking.",
     "input_schema": _schema(when=WHEN, location=LOCATION, protection=PROTECTION, demand_change_pct=CHANGE, units_per_worker=RATIO)},
    {"name": "coverage_gaps", "description": "Short-staffed half hours, idle (scheduled but not needed) staff time, and the quietest booking hours "
                                             "where more bookings would need no extra staff.",
     "input_schema": _schema(when=WHEN, location=LOCATION, protection=PROTECTION, demand_change_pct=CHANGE, units_per_worker=RATIO)},
    {"name": "busiest_times", "description": "Busiest day and busiest half hours in the period.",
     "input_schema": _schema(when=WHEN, location=LOCATION, protection=PROTECTION)},
    {"name": "compare_protection_levels", "description": "Cost, paid hours and uncovered intervals when planning for a typical, busier or very busy week.",
     "input_schema": _schema(when=WHEN, location=LOCATION, demand_change_pct=CHANGE, units_per_worker=RATIO)},
    {"name": "forecast_accuracy", "description": "How accurate each forecasting method was on held-back past weeks, and which one is used.",
     "input_schema": _schema()},
    {"name": "booking_history", "description": "Facts about PAST bookings from the history: totals and averages grouped by day, weekday, hour, week, "
                                               "month or location, plus the busiest day and half hour. Use for any question about what already happened.",
     "input_schema": _schema(
         start_date={"type": "string", "description": "YYYY-MM-DD, default 28 days before the end of history."},
         end_date={"type": "string", "description": "YYYY-MM-DD, default the last day of history."},
         location=LOCATION,
         group_by={"type": "string", "enum": ["day", "weekday", "hour", "week", "month", "location"], "description": "Default day."})},
    {"name": "planning_settings", "description": "Current roles, hourly costs, staffing rules, opening hours and shift limits used by the planner.",
     "input_schema": _schema()},
]

TOOLS.extend([
    {"name": "plan_summary", "description": "Expected demand, direct wages and paid hours for one plan.",
     "input_schema": _schema(when=WHEN, location=LOCATION, role=ROLE, protection=PROTECTION, demand_change_pct=CHANGE, units_per_worker=RATIO)},
    {"name": "cheapest_feasible", "description": "Compare fully covered alternatives at the supported protection levels.",
     "input_schema": _schema(when=WHEN, location=LOCATION)},
])
SCHEMAS = {tool["name"]: tool["input_schema"]["properties"] for tool in TOOLS}

INTENT = {"plan_summary": "summary", "cheapest_feasible": "cheapest", "staffing_plan": "staffing", "shift_schedule": "schedule", "demand_forecast": "forecast", "labor_cost": "cost",
          "coverage_gaps": "gaps", "busiest_times": "peak", "compare_protection_levels": "compare", "forecast_accuracy": "accuracy"}


class ToolError(ValueError):
    pass


class ProposalFormatError(ToolError):
    """Malformed model proposal; a separately resolved user request may still be valid."""


def _match(value, options, kind):
    if not value or str(value).strip().lower() in ("all", "all locations" if kind == "location" else "all roles"):
        return None
    norm = lambda s: str(s).lower().replace("_", " ").replace("-", " ").strip()
    for option in options:
        if norm(option) == norm(value) or norm(option).rstrip("s") == norm(value).rstrip("s"):
            return option
    raise ToolError(f"Unknown {kind}. Available choices are {', '.join(options)}.")


def _for_model(reply: Reply) -> dict:
    out = {"summary": reply.text}
    for block in reply.blocks:
        if block["type"] == "table":
            out.setdefault("tables", []).append({"title": block["title"], "columns": block["columns"], "rows": block["rows"][:40]})
        elif block["type"] == "timeline":
            out["shift_count"] = len(block["items"])
        elif block["type"] == "note":
            out["note"] = block["text"]
    return out


def validate_call(planner, name, args):
    if name not in SCHEMAS:
        raise ToolError("That analytical operation is unavailable.")
    if not isinstance(args, dict):
        raise ProposalFormatError("The model supplied malformed tool arguments.")
    schema = SCHEMAS[name]
    if set(args) - schema.keys():
        raise ProposalFormatError("The requested tool has unsupported arguments.")
    for key, value in args.items():
        if schema[key]["type"] == "number":
            if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
                raise ToolError(f"{key} must be a finite number.")
        elif not isinstance(value, str) or not value.strip():
            raise ProposalFormatError(f"{key} must be a nonempty string.")
        if "enum" in schema[key] and value not in schema[key]["enum"]:
            raise ToolError(f"Unknown {key}.")
    if "units_per_worker" in args and args["units_per_worker"] <= 0:
        raise ToolError("Units per worker must be positive.")
    if "demand_change_pct" in args and args["demand_change_pct"] < -100:
        raise ToolError("Demand cannot decrease below zero.")
    if "location" in args:
        _match(args["location"], planner.locations, "location")
    if "role" in args:
        _match(args["role"], planner.roles, "role")
    if "when" in args:
        time = parse(args["when"], planner.locations, planner.roles)
        if not time.explicit_time or time.problem:
            raise ToolError(time.problem or "Which future date or period do you mean?")
        _, _, problem = resolve_window(planner, time)
        if problem:
            raise ToolError(problem)


def execute_tool(planner, name, args, context=None):
    validate_call(planner, name, args)
    if name == "booking_history":
        result, blocks, _ = booking_history(planner, **args)
        if "error" in result:
            raise ToolError(result["error"])
        location_label = "across all locations" if result["location"] == "all" else f"at {result['location']}"
        reply = Reply(f"Observed demand {location_label} from {result['range']} totaled "
                      f"{number(result['total_bookings'])} units across {result['days']} observed days.", blocks)
        reply.source_evidence = {"kind": "observed booking history", "fingerprint": planner.dataset_fingerprint,
                                 "scope": {"location": result["location"], "period": result["range"]},
                                 "metric": "observed_demand", "value": result["total_bookings"], "unit": "demand units"}
        return reply, result
    if name == "planning_settings":
        result = planning_settings(planner)
        reply = Reply("These are the configured wage rates and role limits.",
                     [table("Configured roles", ["Role", "Hourly wage (USD)", "Maximum workers"],
                            [[r["role_id"], r["hourly_cost"], r.get("maximum_headcount", "No limit")] for r in result["roles"]])])
        reply.source_evidence = {"kind": "business configuration", "fingerprint": fingerprint(planner.config),
                                 "scope": {"roles": planner.roles}}
        return reply, result
    # The manager's words/state authorize all planning scope and scenario changes.
    # Direct tool callers use the same checked schema to construct a new scope.
    if context is None:
        q = parse(args.get("when", "next week"), planner.locations, planner.roles)
        q = replace(q, intent=INTENT[name], location=_match(args.get("location"), planner.locations, "location"),
                    role=_match(args.get("role"), planner.roles, "role"), confidence=args.get("protection"),
                    demand_change_pct=args.get("demand_change_pct"), units_per_worker=args.get("units_per_worker"))
    else:
        q = replace(context, intent=INTENT[name])
    reply = answer(planner, q)
    if not reply.run_id:
        raise ToolError(reply.text)
    result = _for_model(reply)
    result.update(run_id=reply.run_id, period={"start": reply.scope["start"], "days": reply.scope["days"]})
    return reply, result


def run_tool(planner: Planner, name: str, args: dict):
    try:
        reply, result = execute_tool(planner, name, args)
    except ToolError as exc:
        if "four weeks" in str(exc):
            return {"error": str(exc)}, [], None
        raise
    return result, reply.blocks, reply.download_url if reply.downloadable else None


def booking_history(planner: Planner, start_date=None, end_date=None, location=None, group_by="day"):
    d = planner.demand
    end = pd.Timestamp(end_date).normalize() if end_date else planner.history_end
    start = pd.Timestamp(start_date).normalize() if start_date else end - pd.Timedelta(days=27)
    first = d["bucket_start"].min().normalize()
    if start > end:
        raise ToolError("start_date is after end_date.")
    if end < first or start > planner.history_end:
        raise ToolError(f"History covers {first.date()} to {planner.history_end.date()}.")
    loc = _match(location, planner.locations, "location")
    d = d[(d["bucket_start"] >= start) & (d["bucket_start"] < end + pd.Timedelta(days=1))]
    if loc:
        d = d[d["location_id"].astype(str) == loc]
    if d.empty:
        return {"error": "No bookings in that range."}, [], None
    start, end = max(start, first), min(end, planner.history_end)
    units = d["demand_units"]
    daily = units.groupby(d["bucket_start"].dt.normalize()).sum()
    slot = units.groupby(d["bucket_start"]).sum()
    group_by = group_by if group_by in ("day", "weekday", "hour", "week", "month", "location") else "day"
    if group_by == "day":
        series, label, value_name = daily, day_label, "Bookings"
    elif group_by == "weekday":
        series = daily.groupby(daily.index.dayofweek).mean()
        series.index = [["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"][i] for i in series.index]
        label, value_name = str, "Average bookings per day"
    elif group_by == "hour":
        per = units.groupby([d["bucket_start"].dt.normalize(), d["bucket_start"].dt.hour]).sum()
        series = per.groupby(level=1).mean()
        label, value_name = (lambda h: clock(pd.Timestamp(2000, 1, 1, int(h)))), "Average bookings in that hour"
    elif group_by == "week":
        series = daily.groupby(daily.index.to_period("W-SUN").start_time).sum()
        label, value_name = (lambda t: "Week of " + day_label(t)), "Bookings"
    elif group_by == "month":
        series = daily.groupby(daily.index.to_period("M").start_time).sum()
        label, value_name = (lambda t: pd.Timestamp(t).strftime("%b %Y")), "Bookings"
    else:
        series = units.groupby(d["location_id"].astype(str)).sum()
        label, value_name = str, "Bookings"
    rows = [[label(k), round(float(v), 1)] for k, v in series.items()]
    summary = {"range": f"{start.date()} to {min(end, planner.history_end).date()}", "location": loc or "all",
               "total_bookings": float(units.sum()), "days": int(len(daily)),
               "average_per_day": round(float(daily.mean()), 1),
               "busiest_day": f"{day_label(daily.idxmax())} ({daily.max():.0f})",
               "quietest_day": f"{day_label(daily.idxmin())} ({daily.min():.0f})",
               "busiest_half_hour": f"{day_label(slot.idxmax())} {clock(slot.idxmax())} ({slot.max():.0f})",
               "grouped_by": group_by, "rows": rows[:60]}
    blocks = [bars(f"Past bookings by {group_by}", [r[0] for r in rows][:60], [{"name": value_name, "values": [r[1] for r in rows][:60]}])]
    if len(rows) > 1:
        blocks.append(table(f"Past bookings by {group_by}", [group_by.title(), value_name], rows[:60]))
    return summary, blocks, None


def planning_settings(planner: Planner) -> dict:
    c = planner.config
    names = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]
    return {"roles": c.get("roles", []), "coverage_rules": c.get("coverage_rules", []),
            "fixed_coverage_windows": c.get("fixed_coverage_windows", []),
            "opening_hours": {names[int(k)]: v for k, v in c.get("operating_hours", {}).items()},
            "closed_weekdays": [names[int(d)] for d in c.get("closed_weekdays", [])],
            "shift_limits": c.get("shift_constraints", {}), "interval_minutes": c.get("bucket_minutes", 30),
            "rule_meaning": "static = fixed minimum headcount; ratio = one worker per N units of demand; threshold = minimum once demand passes a level. "
                            "Requirements take the largest rule per role and half hour."}


def compact(result: dict) -> str:
    return json.dumps(result, default=str)[:12000]
