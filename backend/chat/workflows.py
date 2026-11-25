"""Controlled compound analytical requests over the existing planning engine."""

from dataclasses import replace
import re
from typing import Literal

from pydantic import BaseModel

from .answers import Reply, answer
from .intent_validation import validate_intent
from .tools import ToolError, execute_tool


class WorkflowStep(BaseModel):
    operation: str
    label: str
    status: Literal["completed", "blocked", "failed", "skipped"]
    run_id: str | None = None


FORECAST = re.compile(r"\b(?:forecast|predict|project)\b")
STAFFING = re.compile(r"\b(?:staff(?:ing)?|schedule|roster|shifts?)\b")
PEAKS = re.compile(r"\b(?:busiest|peak|rush)\b")


def combined_request(message):
    text = message.casefold()
    return bool(FORECAST.search(text) and STAFFING.search(text)
                and re.search(r"\b(?:and|then|followed by|using that|from that)\b", text))


def execute_workflow(planner, query, uploaded, *, validation=None):
    validation = validation or validate_intent(planner, query, uploaded=uploaded)
    query = validation.request
    steps = []

    def step(operation, label, status, run_id=None):
        steps.append(WorkflowStep(operation=operation, label=label, status=status, run_id=run_id).model_dump())

    def skip_plan():
        step("forecast", "Forecast demand", "skipped")
        step("staffing", "Calculate staffing", "skipped")

    blocked_categories = {item.category for item in validation.requirements if item.explanation}
    if blocked_categories & {'scope', 'workspace', 'business', 'dates', 'operation'}:
        step('scope', 'Resolve planning scope', 'blocked')
        skip_plan()
        return Reply(validation.problem), steps
    if 'input' in blocked_categories:
        step('input', 'Check active uploaded demand', 'blocked')
        skip_plan()
        return Reply(validation.problem), steps
    step('input', 'Check active demand and configuration' if uploaded else 'Check synthetic example inputs', 'completed')
    if validation.problem:
        step('constraints', 'Check requested staffing constraints', 'blocked')
        skip_plan()
        return Reply(validation.problem), steps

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
