"""Controlled compound analytical requests over the existing planning engine."""

from dataclasses import replace
import re
from typing import Literal

from pydantic import BaseModel

from .answers import Reply, answer
from .tools import ToolError, execute_tool


class WorkflowStep(BaseModel):
    operation: str
    label: str
    status: Literal["completed", "blocked", "failed", "skipped"]
    run_id: str | None = None


FORECAST = re.compile(r"\b(?:forecast|predict|project)\b")
STAFFING = re.compile(r"\b(?:staff(?:ing)?|schedule|roster|shifts?)\b")
ATTACHMENT = re.compile(r"\b(?:this|attached|uploaded|my)\s+(?:(?:sales|booking|transaction|demand)\s+)?"
                        r"(?:file|spreadsheet|workbook|csv|xlsx|upload|data)\b")
PEAKS = re.compile(r"\b(?:busiest|peak|rush)\b")


def combined_request(message):
    text = message.casefold()
    return bool(FORECAST.search(text) and STAFFING.search(text)
                and re.search(r"\b(?:and|then|followed by|using that|from that)\b", text))


def unsupported_constraint(message):
    text = message.casefold()
    if re.search(r"(?:\b(?:under|within|below|cap|maximum|hard)\b.{0,35}\b(?:budget|spend)\b"
                 r"|\bbudget\b.{0,25}(?:\$|at most)|\b(?:spend|cost)\b.{0,30}\b(?:less than|at most|under)\b"
                 r"|\b(?:cannot|can't|must not|never)\s+(?:spend|pay)\b"
                 r"|\b(?:no more than|at most|budget ceiling)\s*\$\s*\d)", text):
        return "This planner estimates wages and compares valid alternatives. It cannot enforce a labor budget as a hard constraint."
    if re.search(r"\b(?:service target|service[- ]level target|sla)\b"
                 r"|\b(?:wait|waiting)\b.{0,35}\b(?:under|below|within|at most|target|guarantee)\b", text):
        return "A service-target calculation needs a configured operational station, arrival and service assumptions, and a selected operational run."
    if re.search(r"\b(?:named employees?|worker availability|employee availability|overtime|break requirements|minimum rest)\b", text):
        return "This planner calculates staffing by role. It cannot enforce individual worker availability, overtime, breaks or rest."
    if re.search(r"\b(?:keep|preserve|protect|lock)\b.{0,35}\b(?:approved|confirmed|committed)\b.{0,24}\b(?:shifts?|schedule)\b", text):
        return "This planner retains earlier runs for review. It cannot keep approved shifts fixed during a recalculation."
    return None


def blocked_workflow(query, uploaded):
    if query.problem:
        steps = [('scope', 'Resolve planning scope', 'blocked')]
    elif not uploaded and ATTACHMENT.search(query.raw.casefold()):
        steps = [('input', 'Check active uploaded demand', 'blocked')]
    else:
        steps = [('input', 'Check active demand and configuration' if uploaded else 'Check synthetic example inputs', 'completed'),
                 ('constraints', 'Check requested staffing constraints', 'blocked')]
    steps += [('forecast', 'Forecast demand', 'skipped'), ('staffing', 'Calculate staffing', 'skipped')]
    return [WorkflowStep(operation=operation, label=label, status=status).model_dump() for operation, label, status in steps]


def execute_workflow(planner, query, uploaded):
    steps = []

    def step(operation, label, status, run_id=None):
        steps.append(WorkflowStep(operation=operation, label=label, status=status, run_id=run_id).model_dump())

    def skip_plan():
        step("forecast", "Forecast demand", "skipped")
        step("staffing", "Calculate staffing", "skipped")

    if query.problem:
        step("scope", "Resolve planning scope", "blocked")
        skip_plan()
        return Reply(query.problem), steps
    if not uploaded and ATTACHMENT.search(query.raw.casefold()):
        step("input", "Check active uploaded demand", "blocked")
        skip_plan()
        return Reply("Upload and activate the spreadsheet as planning demand before I forecast it or calculate staffing."), steps
    step("input", "Check active demand and configuration" if uploaded else "Check synthetic example inputs", "completed")
    if reason := unsupported_constraint(query.raw):
        step("constraints", "Check requested staffing constraints", "blocked")
        skip_plan()
        return Reply(reason), steps

    observed = None
    if PEAKS.search(query.raw.casefold()):
        try:
            arguments = {"group_by": "hour"}
            if query.location is not None:
                arguments["location"] = query.location
            observed, _ = execute_tool(planner, "booking_history", arguments)
            step("observed_demand", "Summarize observed demand by hour", "completed")
        except ToolError:
            step("observed_demand", "Summarize observed demand by hour", "failed")
    try:
        reply = answer(planner, replace(query, intent="summary", recognized=True))
    except (ValueError, ArithmeticError) as error:
        step("planning", "Forecast demand and calculate staffing", "failed")
        return Reply(f"I couldn't complete this workflow. {error}"), steps
    if not reply.run_id:
        step("planning", "Forecast demand and calculate staffing", "blocked")
        return reply, steps

    step("forecast", "Forecast demand", "completed", reply.run_id)
    step("staffing", "Calculate staffing", "completed", reply.run_id)
    if reply.download:
        step("workbook", "Prepare schedule workbook", "completed", reply.run_id)
    reply.tools_used = [item["operation"] for item in steps if item["status"] == "completed"]
    if observed:
        reply.text = observed.text + "\n\n" + reply.text
        reply.blocks = observed.blocks + reply.blocks
        reply.source_evidence = observed.source_evidence
    return reply, steps
