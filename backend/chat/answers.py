"""Build chat replies (text, tables, charts) from a planning query."""
from __future__ import annotations

import math
from dataclasses import dataclass, field

import pandas as pd

from backend.planning_runs import METRIC_UNITS
from forecast_candidates import MODELS
from .parser import Query
from .planner import Planner

LEVEL_TEXT = {"Typical": "a typical week", "Cautious": "a busier-than-usual week (80th percentile)",
              "Conservative": "a very busy week (90th percentile)"}


@dataclass
class Reply:
    text: str
    blocks: list[dict] = field(default_factory=list)
    suggestions: list[str] = field(default_factory=list)
    downloadable: bool = False
    run_id: str | None = None
    download_url: str | None = None
    facts: list[dict] = field(default_factory=list)
    assumptions: dict = field(default_factory=dict)
    scope: dict = field(default_factory=dict)
    query: Query | None = None
    tools_used: list[str] = field(default_factory=list)
    model_routed: bool = False
    rejected_proposal: bool = False
    model_status: str | None = None
    source_evidence: dict = field(default_factory=dict)

    @property
    def download(self):
        return self.download_url if self.downloadable else None


def day_label(ts) -> str:
    return pd.Timestamp(ts).strftime("%a %b %d").replace(" 0", " ")


def money(value: float) -> str:
    return "$" + number(value, 2)


def number(value, precision=6):
    return f"{float(value):,.{precision}f}".rstrip("0").rstrip(".")


def clock(ts) -> str:
    return pd.Timestamp(ts).strftime("%I:%M %p").lstrip("0").replace(":00 ", " ")


def model_label(name: str) -> str:
    return getattr(MODELS.get(name), "label", name)


def resolve_window(planner: Planner, q: Query) -> tuple[pd.Timestamp, int, str | None]:
    """Return (start day, number of days, problem message or None)."""
    start = planner.plan_start
    if q.date:
        text = q.date
        if text.startswith("--"):
            month, day = map(int, text[2:].split("-"))
            year = start.year if (month, day) >= (start.month, start.day) else start.year + 1
            text = f"{year:04d}-{month:02d}-{day:02d}"
        try:
            target = pd.Timestamp(text).normalize()
        except ValueError:
            return start, q.days or 1, f"I couldn't read the date '{q.date}'."
        if target < start:
            return start, 1, (f"{day_label(target)} is already in your booking history, which runs to {day_label(planner.history_end)}. "
                              f"I plan from {day_label(start)} onward.")
        start = target
    elif q.weekday is not None:
        start = start + pd.Timedelta(days=(q.weekday - start.dayofweek) % 7)
    elif q.start_offset:
        start = start + pd.Timedelta(days=q.start_offset)
    days = q.days or 7
    if (start - planner.plan_start).days + days > 28:
        return start, days, (f"I can plan up to four weeks ahead: {day_label(planner.plan_start)} to "
                             f"{day_label(planner.plan_start + pd.Timedelta(days=27))}.")
    return start, days, None


def window_text(start, days) -> str:
    if days == 1:
        return day_label(start)
    return f"{day_label(start)} – {day_label(start + pd.Timedelta(days=days - 1))}"


def where_text(planner: Planner, location: str | None) -> str:
    if location:
        return f" at {location}"
    return "" if len(planner.locations) == 1 else f" across {len(planner.locations)} locations"


def scenario_note(q: Query, planner: Planner) -> str:
    bits = []
    if q.demand_change_pct is not None:
        bits.append(f"demand {'+' if q.demand_change_pct > 0 else ''}{q.demand_change_pct:g}%")
    if q.units_per_worker:
        role = q.role or next((r["role_id"] for r in planner.config.get("coverage_rules", []) if r.get("type") == "ratio"), "worker")
        bits.append(f"one {role} per {q.units_per_worker:g}")
    if q.role_cap is not None:
        bits.append(f"{q.role} staffing capped at {q.role_cap}")
    return f" (what-if: {', '.join(bits)})" if bits else ""


# Summaries ------------------------------------------------------------------------------------
def daily_staff(result: dict) -> pd.DataFrame:
    shifts = result["plan"]["shifts"].copy()
    coverage = result["plan"]["coverage"].copy()
    if shifts.empty:
        return pd.DataFrame(columns=["day", "role_id", "people", "hours", "cost", "peak"])
    shifts["day"] = pd.to_datetime(shifts["coverage_start"]).dt.normalize()
    shifts["hours"] = shifts["paid_hours"] * shifts["headcount"]
    by_day = shifts.groupby(["day", "role_id"], as_index=False).agg(people=("headcount", "sum"), hours=("hours", "sum"),
                                                                    cost=("estimated_labor_cost", "sum"))
    coverage["bucket_start"] = pd.to_datetime(coverage["bucket_start"])
    at_once = coverage.groupby(["bucket_start", "role_id"], as_index=False)["scheduled_headcount"].sum()
    at_once["day"] = at_once["bucket_start"].dt.normalize()
    peak = at_once.groupby(["day", "role_id"], as_index=False)["scheduled_headcount"].max().rename(columns={"scheduled_headcount": "peak"})
    return by_day.merge(peak, on=["day", "role_id"], how="left")


def daily_demand(result: dict) -> pd.DataFrame:
    f = result["forecast"].copy()
    f["day"] = f["bucket_start"].dt.normalize()
    return f.groupby("day", as_index=False)["prediction"].sum()


def recent_same_weekday(planner: Planner, location: str | None) -> pd.Series:
    d = planner.demand
    if location:
        d = d[d["location_id"].astype(str) == location]
    d = d[d["bucket_start"] >= planner.history_end - pd.Timedelta(days=27)]
    totals = d.groupby(d["bucket_start"].dt.normalize())["demand_units"].sum()
    return totals.groupby(totals.index.dayofweek).mean()


def bars(title: str, labels: list[str], series: list[dict], unit: str = "") -> dict:
    return {"type": "bars", "title": title, "labels": labels, "series": series, "unit": unit}


def table(title: str, columns: list[str], rows: list[list]) -> dict:
    return {"type": "table", "title": title, "columns": columns, "rows": rows}


# Answers ----------------------------------------------------------------------------------
def answer(planner: Planner, q: Query) -> Reply:
    if q.problem:
        return Reply(q.problem)
    if q.intent == "help":
        return help_reply(planner)
    if q.intent == "data":
        reply = data_reply(planner)
        reply.source_evidence = {"kind": "dataset description", "fingerprint": planner.dataset_fingerprint,
                                 "scope": {"locations": planner.locations, "through": str(planner.history_end.date())},
                                 "observed_records": len(planner.demand)}
        return reply
    start, days, problem = resolve_window(planner, q)
    if problem:
        return Reply(problem, suggestions=["How many staff do I need next week?"])
    confidence = q.confidence or planner.settings.get("confidence_label", "Typical")
    if q.intent in ("compare", "cheapest"):
        return compare_reply(planner, q, start, days)
    result = planner.plan(start, days, confidence, q.location, q.demand_change_pct, q.units_per_worker, q.role, q.role_cap)
    if q.intent == "accuracy":
        reply = accuracy_reply(result)
    elif result["forecast"].empty:
        reply = Reply("The business is closed throughout this scope. The plan has no open forecast intervals or scheduled shifts.", downloadable=True)
    else:
        handler = {"forecast": forecast_reply, "staffing": staffing_reply, "schedule": schedule_reply, "cost": cost_reply,
                   "gaps": gaps_reply, "peak": peak_reply, "download": download_reply, "summary": summary_reply}[q.intent]
        reply = handler(planner, q, result)
    attach_run(reply, result, q)
    if q.demand_change_pct is not None or q.units_per_worker is not None or q.role_cap is not None:
        base = planner.plan(start, days, confidence, q.location, role=q.role)
        delta = result["summary"]["estimated_labor_cost"] - base["summary"]["estimated_labor_cost"]
        hours = result["summary"]["paid_hours"] - base["summary"]["paid_hours"]
        reply.text += (f"\n\nCompared with the normal plan, that is {hours:+,.2f} paid hours and "
                       f"{'+' if delta >= 0 else '−'}{money(abs(delta))} in labor.")
        for fact in facts_for(base):
            reply.facts.append({**fact, "comparison": "unchanged assumptions"})
    if confidence != "Typical":
        reply.text += f"\n\nPlanned for {LEVEL_TEXT[confidence]}."
    return reply


def facts_for(result):
    return [{"run_id": result["run_id"], "scope": result["scope"], "metric": metric, "value": result["summary"][metric],
             "unit": unit} for metric, unit in METRIC_UNITS.items() if metric in result["summary"]]


def attach_run(reply, result, q):
    reply.run_id = result["run_id"]
    reply.download_url = result["download_url"]
    reply.downloadable = bool(reply.download_url)
    reply.scope = result["scope"]
    reply.query = q
    reply.assumptions = {key: getattr(q, key) for key in ("demand_change_pct", "units_per_worker", "role_cap")
                         if getattr(q, key) is not None}
    reply.facts = facts_for(result)
    if q.intent == "accuracy":
        selection = result["selection"]
        scored = selection["scorecard"].set_index("model_name").loc[selection["model_name"]]
        for metric, unit in (("mae","demand units per interval"), ("wape","fraction of observed demand")):
            if pd.notna(scored[metric]):
                reply.facts.append({"run_id": reply.run_id, "scope": {**reply.scope, "evaluation": "historical backtest"},
                                    "metric": metric, "unit": unit, "value": float(scored[metric])})
    for block in reply.blocks:
        block.update(run_id=reply.run_id, scope=reply.scope)


def summary_reply(planner, q, result):
    s = result["summary"]
    return Reply(f"For {window_text(result['start'], result['days'])}{where_text(planner, q.location)}"
                 f"{scenario_note(q, planner)}, expected demand is {number(s['demand_units'])} units. "
                 f"Estimated labor is {money(s['estimated_labor_cost'])} for {number(s['paid_hours'])} paid hours.",
                 downloadable=True)


def help_reply(planner: Planner) -> Reply:
    roles = planner.roles[-1] if planner.roles else "staff"
    return Reply(
        "Hi! I plan staffing from your booking history. Ask me in your own words, for example:\n"
        f"• How many {roles}s do I need next week?\n• What will Saturday look like?\n• Show me Monday's schedule\n"
        "• Where are the gaps next week?\n• How much will next week cost?\n• What if bookings go up 20%?\n"
        "• Compare typical vs a busy week\n• How accurate is the forecast?\n\n"
        f"I'm using {planner.label}, which runs to {day_label(planner.history_end)}, so I plan from {day_label(planner.plan_start)}.",
        suggestions=["How many staff do I need next week?", "Where are the gaps next week?", "What if bookings go up 20%?"])


def data_reply(planner: Planner) -> Reply:
    d = planner.demand
    first, last = d["bucket_start"].min(), planner.history_end
    weeks = ((last - first.normalize()).days + 1) / 7
    return Reply(f"I'm using {planner.label}: {len(d):,} interval records from {day_label(first)} to {day_label(last)} "
                 f"(about {weeks:.0f} weeks) for {', '.join(planner.locations)}. Roles: {', '.join(planner.roles)}. "
                 "To use your own bookings, upload them on Import data and choose Use this dataset.",
                 suggestions=["How accurate is the forecast?", "How many staff do I need next week?"])


def accuracy_reply(result: dict) -> Reply:
    acc = result["selection"]
    card = acc["scorecard"].sort_values(acc["metric"])
    best = card.loc[card["model_name"].eq(acc["model_name"])].iloc[0]
    rows = [[model_label(r.model_name), f"{r.wape:.1%}", f"{r.mae:.2f}"] for r in card.itertuples()]
    return Reply(f"I tested each forecasting method on past weeks it hadn't seen. The best was {model_label(acc['model_name'])}: "
                 f"its daily-interval forecasts were off by {best['wape']:.0%} of demand on average (about {best['mae']:.1f} units per interval). "
                 "If you want fewer understaffed moments, ask me to plan for a busy week.",
                 [table("Forecast test on held-back weeks", ["Method", "Error (WAPE)", "Avg miss per interval"], rows)],
                 ["Compare typical vs a busy week", "How many staff do I need next week?"])


def forecast_reply(planner: Planner, q: Query, result: dict) -> Reply:
    daily = daily_demand(result)
    recent = recent_same_weekday(planner, q.location)
    total = daily["prediction"].sum()
    f = result["forecast"]
    hourly = f.groupby("bucket_start")["prediction"].sum()
    peak_time = hourly.idxmax()
    text = (f"For {window_text(result['start'], result['days'])}{where_text(planner, q.location)}{scenario_note(q, planner)}, "
            f"I expect {number(total)} bookings in total. The busiest interval starts {day_label(peak_time)} at {clock(peak_time)} "
            f"(about {hourly.max():.0f}).")
    rows = []
    for r in daily.itertuples():
        usual = recent.get(r.day.dayofweek)
        change = f"{(r.prediction / usual - 1):+.0%}" if usual else "–"
        rows.append([day_label(r.day), number(r.prediction), number(usual) if usual is not None and pd.notna(usual) else "–", change])
    blocks = [bars("Expected bookings per day", [day_label(d) for d in daily["day"]],
                   [{"name": "Expected", "values": [float(v) for v in daily["prediction"]]},
                    {"name": "Recent average", "values": [float(recent.get(d.dayofweek, 0)) for d in daily["day"]]}])]
    if len(rows) > 1:
        blocks.append(table("Bookings by day", ["Day", "Expected", "Recent same weekday", "Change"], rows))
    else:
        by_slot = f.groupby("bucket_start")["prediction"].sum()
        blocks = [bars(f"Expected demand by interval, {day_label(result['start'])}", [clock(t) for t in by_slot.index],
                       [{"name": "Expected", "values": [float(v) for v in by_slot]}])]
    return Reply(text, blocks, ["How many staff do I need for that?", "Where are the gaps?", "What if bookings go up 20%?"])


def staffing_reply(planner: Planner, q: Query, result: dict) -> Reply:
    staff = daily_staff(result)
    if q.role:
        staff = staff[staff["role_id"] == q.role]
    if staff.empty:
        gaps = result["summary"]["uncovered_worker_slots"]
        if gaps:
            return Reply(f"No shifts could be scheduled. Coverage is short by {number(gaps)} worker-slots.")
        return Reply("There are no scheduled shifts for this scope.")
    roles = [r for r in planner.roles if r in set(staff["role_id"])]
    per_role = staff.groupby("role_id").agg(people=("people", "sum"), hours=("hours", "sum"), peak=("peak", "max"))
    parts = [f"{int(per_role.loc[r, 'peak'])} {r}{'s' if per_role.loc[r, 'peak'] != 1 else ''}" for r in roles]
    cost = staff["cost"].sum()
    if result["days"] == 1:
        lead = (f"On {day_label(result['start'])}{where_text(planner, q.location)}{scenario_note(q, planner)} you need "
                f"{int(staff['people'].sum())} shifts ({staff['hours'].sum():,.1f} paid hours). Peak simultaneous staffing by role is {', '.join(parts)}.")
    else:
        per_day = staff.groupby("day")["people"].sum()
        lead = (f"For {window_text(result['start'], result['days'])}{where_text(planner, q.location)}{scenario_note(q, planner)} you need "
                f"{per_day.min():.0f}–{per_day.max():.0f} shifts a day ({number(staff['hours'].sum())} paid hours in total). "
                f"Peak simultaneous staffing by role is {', '.join(parts)}.")
    lead += f" Estimated labor: {money(cost)}."
    shortage = result["plan"]["weighted_shortage"]
    if shortage > 0:
        lead += " Some staffing intervals cannot be fully covered with the staff limits you set — ask me \"where are the gaps\"."
    days = sorted(staff["day"].unique())
    rows = []
    for d in days:
        day = staff[staff["day"] == d].set_index("role_id")
        rows.append([day_label(d)] + [f"{int(day.loc[r, 'people'])} shift{'s' if int(day.loc[r, 'people']) != 1 else ''}, up to {int(day.loc[r, 'peak'])} at once" if r in day.index else "–" for r in roles]
                    + [f"{day['hours'].sum():.1f}", money(day['cost'].sum())])
    blocks = [table("Staff needed by day", ["Day"] + [r.title() for r in roles] + ["Paid hours", "Cost"], rows)]
    if len(days) > 1:
        blocks.insert(0, bars("Shifts needed per day", [day_label(d) for d in days],
                              [{"name": r.title(), "values": [int(staff[(staff.day == d) & (staff.role_id == r)]["people"].sum()) for d in days]} for r in roles]))
    return Reply(lead, blocks, [f"Show the schedule for {day_label(days[0])}", "What if bookings go up 20%?", "Compare typical vs a busy week"],
                 downloadable=True)


def schedule_reply(planner: Planner, q: Query, result: dict) -> Reply:
    shifts = result["plan"]["shifts"].copy()
    if q.role and not shifts.empty:
        shifts = shifts[shifts["role_id"] == q.role]
    if shifts.empty:
        return Reply(f"There are no scheduled shifts. The period has {number(result['summary']['uncovered_worker_slots'])} uncovered worker-slots.")
    shifts = shifts.sort_values(["location_id", "role_id", "shift_start"]) if result["days"] <= 2 else shifts.sort_values(["coverage_start", "location_id", "role_id", "shift_start"])
    if result["days"] > 2:
        text = (f"Here is the shift plan for {window_text(result['start'], result['days'])}{where_text(planner, q.location)}: "
                f"{int(shifts['headcount'].sum())} shifts, {number((shifts['paid_hours'] * shifts['headcount']).sum())} paid hours, {money(shifts['estimated_labor_cost'].sum())}. "
                "Ask about one day to see its shifts in detail, or download the Excel schedule.")
        rows = [[day_label(d), int(g["headcount"].sum()), f"{clock(g['shift_start'].min())}", f"{clock(g['shift_end'].max())}",
                 f"{(g['paid_hours'] * g['headcount']).sum():.1f}"]
                for d, g in shifts.groupby(pd.to_datetime(shifts["coverage_start"]).dt.normalize())]
        blocks = [table("Shifts per day", ["Day", "Shifts", "First start", "Last finish", "Paid hours"], rows)]
        return Reply(text, blocks, [f"Show the schedule for {day_label(result['start'])}", "Download the Excel schedule"], downloadable=True)
    rows = [[day_label(s.coverage_start), s.location_id, s.role_id, f"{clock(s.shift_start)} – {clock(s.shift_end)}",
             int(s.headcount), f"{s.paid_hours:g}", money(s.estimated_labor_cost)] for s in shifts.itertuples()]
    text = (f"{len(rows)} shift line{'s' if len(rows) != 1 else ''} for {window_text(result['start'], result['days'])}{where_text(planner, q.location)}"
            f"{scenario_note(q, planner)}. Shift times include any configured paid setup and handover.")
    blocks = [{"type": "timeline", "title": "Shifts", "items": [
        {"label": f"{s.role_id}{' ×' + str(int(s.headcount)) if s.headcount > 1 else ''}{' · ' + s.location_id if len(planner.locations) > 1 else ''}",
         "start": pd.Timestamp(s.shift_start).isoformat(), "end": pd.Timestamp(s.shift_end).isoformat(), "group": s.role_id}
        for s in shifts.itertuples()]},
        table("Shift list", ["Day", "Location", "Role", "Shift", "People", "Paid hours", "Cost"], rows)]
    return Reply(text, blocks, ["Where are the gaps?", "Download the Excel schedule", "What if bookings go up 20%?"], downloadable=True)


def cost_reply(planner: Planner, q: Query, result: dict) -> Reply:
    staff = daily_staff(result)
    total = result["summary"]["estimated_labor_cost"]
    bookings = result["forecast"]["prediction"].sum()
    by_role = staff.groupby("role_id").agg(hours=("hours", "sum"), cost=("cost", "sum"))
    text = (f"Labor for {window_text(result['start'], result['days'])}{where_text(planner, q.location)}{scenario_note(q, planner)} "
            f"comes to about {money(total)} for {number(staff['hours'].sum())} paid hours"
            + (f", or {money(total / bookings)} per expected booking." if bookings > 0 else "."))
    rows = [[r.title(), f"{by_role.loc[r, 'hours']:.1f}", money(by_role.loc[r, 'cost'])] for r in planner.roles if r in by_role.index]
    blocks = [table("Cost by role", ["Role", "Paid hours", "Cost"], rows)]
    if result["days"] > 1:
        per_day = staff.groupby("day")["cost"].sum()
        blocks.insert(0, bars("Labor cost per day", [day_label(d) for d in per_day.index], [{"name": "Cost", "values": [float(v) for v in per_day]}], "$"))
    blocks.append({"type": "note", "text": "Uses the hourly costs in Business configuration, including paid setup and handover time. Taxes and benefits are not included."})
    return Reply(text, blocks, ["Compare typical vs a busy week", "What if bookings drop 10%?"], downloadable=True)


def gaps_reply(planner: Planner, q: Query, result: dict) -> Reply:
    cov = result["plan"]["coverage"].copy()
    cov["bucket_start"] = pd.to_datetime(cov["bucket_start"])
    bucket_h = int(planner.config.get("bucket_minutes", 30)) / 60
    short = cov[cov["shortage_headcount"] > 0]
    extra = cov.assign(idle=(cov["scheduled_headcount"] - cov["required_headcount"]).clip(lower=0))
    extra = extra[extra["idle"] > 0]
    idle_hours = (extra["idle"] * bucket_h).sum()
    idle_cost = (extra["idle"] * bucket_h * extra["hourly_cost"]).sum()

    f = result["forecast"].copy()
    f["slot"] = f["bucket_start"].dt.floor("h")
    by_hour = f.groupby("slot")["prediction"].sum()
    typical = by_hour.groupby(by_hour.index.dayofweek).transform("median")
    quiet = (by_hour / typical.replace(0, math.nan)).sort_values().head(5)

    lines = []
    total_short = result["summary"]["uncovered_worker_slots"]
    fixed_short = result["summary"]["fixed_shortage_slots"]
    if total_short == 0:
        lines.append("The schedule meets the modeled coverage requirements for this scope.")
    else:
        lines.append(f"The schedule has {number(total_short)} uncovered worker-slots in total. "
                     f"Fixed-window requirements have {number(fixed_short)} shortage slots before overlap accounting.")
    if not short.empty:
        lines.append(f"{len(short)} ordinary role/location intervals are short-staffed ({short['shortage_headcount'].sum():.0f} staff-intervals missing), "
                     "under the configured staffing constraints.")
    lines.append(f"Scheduled staff exceed ordinary role requirements by {idle_hours:,.1f} hours "
                 f"({money(idle_cost)} in wages). Some of these hours can contribute to shared fixed coverage.")
    if len(quiet):
        lines.append("The table also lists the quietest forecast hours.")
    blocks = []
    if not short.empty:
        rows = [[day_label(r.bucket_start), clock(r.bucket_start), r.location_id, r.role_id, int(r.required_headcount), int(r.scheduled_headcount)]
                for r in short.sort_values("bucket_start").head(20).itertuples()]
        blocks.append(table("Short-staffed intervals", ["Day", "Time", "Location", "Role", "Needed", "Scheduled"], rows))
    fixed = result["plan"]["fixed_coverage"]
    if not fixed.empty:
        fixed = fixed[fixed["shortage_headcount"] > 0]
        if not fixed.empty:
            rows = [[day_label(r.bucket_start), clock(r.bucket_start), r.location_id, r.window_id,
                     ", ".join(r.eligible_roles), r.minimum_headcount, r.shortage_headcount]
                    for r in fixed.sort_values("bucket_start").head(20).itertuples()]
            blocks.append(table("Unmet fixed coverage", ["Day", "Time", "Location", "Window", "Eligible roles", "Minimum", "Missing"], rows))
    if not extra.empty:
        idle_day = extra.groupby([extra["bucket_start"].dt.normalize(), "role_id"])["idle"].sum() * bucket_h
        rows = [[day_label(d), role, f"{h:.1f}"] for (d, role), h in idle_day.sort_values(ascending=False).head(10).items()]
        blocks.append(table("Most idle staff time", ["Day", "Role", "Idle hours"], rows))
    if len(quiet):
        rows = [[day_label(t), f"{clock(t)} – {clock(t + pd.Timedelta(hours=1))}", f"{by_hour[t]:.0f}", f"{typical[t]:.0f}"] for t in quiet.index]
        blocks.append(table("Booking gaps: quietest hours", ["Day", "Hour", "Expected bookings", "Typical for that day"], rows))
    return Reply(f"For {window_text(result['start'], result['days'])}{where_text(planner, q.location)}: " + " ".join(lines), blocks,
                 ["How many staff do I need next week?", "Compare typical vs a busy week"])


def peak_reply(planner: Planner, q: Query, result: dict) -> Reply:
    f = result["forecast"]
    by_slot = f.groupby("bucket_start")["prediction"].sum()
    top = by_slot.sort_values(ascending=False).head(5)
    daily = daily_demand(result).sort_values("prediction", ascending=False)
    best = daily.iloc[0]
    staff = daily_staff(result)
    staff_day = staff[staff["day"] == best["day"]]
    text = (f"The busiest day is {day_label(best['day'])} with about {best['prediction']:,.0f} bookings; it needs "
            f"{int(staff_day['people'].sum())} shifts. The busiest interval starts {day_label(top.index[0])} at {clock(top.index[0])} (about {top.iloc[0]:.0f} bookings).")
    rows = [[day_label(t), clock(t), f"{v:.0f}"] for t, v in top.items()]
    return Reply(text, [table("Busiest forecast intervals", ["Day", "Time", "Expected bookings"], rows)],
                 [f"Show the schedule for {day_label(best['day'])}", "Where are the gaps?"])


def compare_reply(planner: Planner, q: Query, start, days) -> Reply:
    rows, cost, runs = [], {}, {}
    for level in ("Typical", "Cautious", "Conservative"):
        result = planner.plan(start, days, level, q.location, q.demand_change_pct, q.units_per_worker, q.role, q.role_cap)
        runs[level] = result
        cost[level] = result["summary"]["estimated_labor_cost"]
        rows.append([level, LEVEL_TEXT[level], number(result["summary"]["paid_hours"]), money(cost[level]),
                     number(result["summary"]["uncovered_worker_slots"])])
    if q.intent == "cheapest":
        full = {level: run.get("whole_plan_summary", run["summary"]) for level, run in runs.items()}
        feasible = [level for level, summary in full.items() if summary["coverage_status"] == "covered"]
        if feasible:
            level = min(feasible, key=lambda choice: full[choice]["estimated_labor_cost"])
            text = (f"The lowest-wage fully covered plan among the three protection levels is {level}. "
                    f"Total modeled wages across all roles are {money(full[level]['estimated_labor_cost'])}.")
        else:
            level = "Typical"
            text = "None of the three tested protection levels meets all staffing requirements."
    else:
        level = "Typical"
        extra = cost["Conservative"] - cost["Typical"]
        text = (f"For {window_text(start, days)}{where_text(planner, q.location)}, estimated labor changes by {money(extra)} "
                "from Typical to Conservative. Each level targets a different percentile of interval demand.")
    reply = Reply(text, [table("Protection levels", ["Level", "Plans for", "Paid hours", "Cost", "Uncovered worker-slots"], rows),
                         bars("Labor cost by protection level", list(cost), [{"name": "Cost", "values": list(cost.values())}], "$")],
                  ["Plan next week for a busy week", "How accurate is the forecast?"])
    attach_run(reply, runs[level], q)
    reply.facts = [{**f, "comparison": choice} for choice, run in runs.items() for f in facts_for(run)]
    if q.intent == "cheapest" and q.role:
        for choice, run in runs.items():
            summary = run.get("whole_plan_summary", run["summary"])
            reply.facts.append({"run_id": run["run_id"], "metric": "whole_plan_estimated_labor_cost",
                                "value": summary["estimated_labor_cost"], "unit": "USD",
                                "comparison": choice, "scope": {**run["scope"], "role": None}})
    for block in reply.blocks:
        block["run_ids"] = {choice: run["run_id"] for choice, run in runs.items()}
    return reply


def download_reply(planner: Planner, q: Query, result: dict) -> Reply:
    return Reply(f"Here is the Excel schedule for {window_text(result['start'], result['days'])}{where_text(planner, q.location)}.",
                 [], ["Where are the gaps?"], downloadable=True)
