"""Deterministic typed requirements for the reviewed direct-wage planning lane."""
from dataclasses import dataclass
from hashlib import sha256
import json
import re
from typing import Literal
from uuid import uuid4

from pydantic import BaseModel

from .budget_formulation import (
    CEILING_CUE, COVERAGE, FIELD_METADATA, MONEY, NORMALIZE, BudgetLanguage, Clause,
    parse_budget_language, parse_partial_budget, unquantified_wage_ceiling, wage_amount,
)


Field = Literal["budget_cents", "start_date", "horizon_days", "location", "coverage_policy"]
Kind = Literal["paid_wage_ceiling", "planning_start", "planning_duration", "site_scope", "coverage_policy"]
Status = Literal["proposed", "missing", "ambiguous", "contradictory", "unsupported", "confirmed"]

KINDS: dict[Field, Kind] = {
    "budget_cents": "paid_wage_ceiling", "start_date": "planning_start", "horizon_days": "planning_duration",
    "location": "site_scope", "coverage_policy": "coverage_policy",
}
BLOCKING = {"ambiguous", "contradictory", "unsupported"}
CORRECTION = re.compile(
    r"(?:(?:actually|instead)[, ]+)?(?:make|change|revise|update|set) "
    r"(?:that|it|(?:the |our )?(?:hard |paid-wage |wage |payroll )?(?:budget|cap|ceiling))"
    r"(?: to| at)? ", re.I,
)
BUDGET_CORRECTION = re.compile(
    r"(?:(?:actually|instead)[, ]+(?:make|change|revise|update|set)\b|"
    r"(?:make|change|revise|update) (?:that|it|(?:the |our )?(?:hard |paid-wage |wage |payroll )?(?:budget|cap|ceiling))\b)",
    re.I,
)
ADDITIONAL_REQUIREMENT = re.compile(
    r"(?:also |and )?(?:(?:keep|protect|retain|preserve|honor)\b.*\b(?:shifts?|commitments?|assignments?)\b|"
    r"\b[\w'’-]+(?: [\w'’-]+){0,3} (?:cannot|can't|can not|must not|no longer can) work\b|"
    r"\b[\w'’-]+(?: [\w'’-]+){0,3} is unavailable\b)", re.I,
)
COMPOUND_WAGE_CUE = re.compile(r"\b(?:no more than|at most|within|under|below)\s+(?:USD\b|US\$|\$)", re.I)


class RequirementScope(BaseModel):
    start_date: str | None = None
    horizon_days: int | None = None
    location: str | None = None
    location_specified: bool


class TypedRequirement(BaseModel):
    field: Field
    value: int | str | None
    source_text: str
    units: str
    classification: Literal["hard", "soft"]
    implementation: str
    validation: Literal["supported"] = "supported"
    confirmation: Literal["required", "confirmed"] = "required"
    operator: Literal["<=", "="]
    kind: Kind
    entity_id: str
    scope: RequirementScope
    source_message: str
    source_span: tuple[int, int]
    introduced_revision: int


@dataclass(frozen=True)
class BudgetTurn:
    draft: BudgetLanguage | None = None
    correction: Clause | None = None
    problem: str | None = None
    status: Status | None = None


def interpret_budget_turn(message, locations, ledger):
    """Consume a complete supported turn, or request clarification without solver dispatch."""
    view = message.translate(NORMALIZE).rstrip(".?! \t\r\n")
    waiting = ledger and ledger["status"] == "missing" and ledger.get("trace")
    correction = CORRECTION.match(view) if ledger else None
    if correction or waiting:
        amount = MONEY.fullmatch(view, correction.end() if correction else 0)
        if amount:
            if ledger["status"] in BLOCKING:
                return BudgetTurn(problem="Restate the complete wage, scope and coverage requirements to resolve the open issue.",
                                  status=ledger["status"])
            if ledger.get("trace"):
                try:
                    return BudgetTurn(correction=wage_amount(message, amount))
                except ValueError as error:
                    return BudgetTurn(problem=str(error), status="unsupported")
            return BudgetTurn(problem="State the wage cap together with its full scope and coverage policy.",
                              status="missing")
    budget_cue = (CEILING_CUE.search(view) or COMPOUND_WAGE_CUE.search(view) or
                  (ledger and BUDGET_CORRECTION.match(view)))
    if budget_cue and all(pattern.search(view) for pattern in COVERAGE.values()):
        return BudgetTurn(problem="The coverage requirements conflict. Choose full coverage or permission for staffing gaps.",
                          status="contradictory")
    if draft := parse_budget_language(message, locations):
        return BudgetTurn(draft=draft)
    if draft := parse_partial_budget(message, locations):
        return BudgetTurn(draft=draft)
    if unquantified_wage_ceiling(message):
        return BudgetTurn(problem="What exact USD wage cap should this review use? State the complete request with the cap.",
                          status="missing")
    if waiting and re.fullmatch(r"(?:[\d.,]+|(?:\$|USD)\s*[^ ]+)", view, re.I):
        return BudgetTurn(problem="Enter one exact USD wage cap with up to two decimal places, such as $725.14.",
                          status="missing")
    if budget_cue:
        if len(list(MONEY.finditer(view))) > 1:
            return BudgetTurn(problem="The message contains multiple USD amounts. Which single hard paid-wage cap applies?",
                              status="ambiguous")
        return BudgetTurn(problem="This wage review could not bind every clause. State one exact USD ceiling, its date and site scope, and one coverage policy.",
                          status="unsupported")
    if ledger and ledger.get("trace") and ADDITIONAL_REQUIREMENT.match(view):
        return BudgetTurn(problem="The wage review cannot include employee availability or protected assignments. Review those requirements in Employee rosters before scheduling.",
                          status="unsupported")
    return None


def canonical_trace(trace, revision):
    retained = trace.get("retained_review_values", {})
    values = {**retained, **{row["field"]: row["value"] for row in trace["requirements"]}}
    scope = RequirementScope(start_date=values.get("start_date"), horizon_days=values.get("horizon_days"),
                             location=values.get("location"), location_specified="location" in values)

    def normalized(field, value):
        units, implementation = FIELD_METADATA[field]
        site = value if field == "location" else None
        return {"kind": KINDS[field], "entity_id": f"site:{site}" if site is not None else f"input:{trace['planning_input_id']}",
                "operator": "<=" if field == "budget_cents" else "=", "value": value, "units": units,
                "classification": "soft" if field == "coverage_policy" and value == "allow_shortages" else "hard",
                "scope": scope.model_dump(mode="json"), "implementation": implementation}

    requirements = []
    for row in trace["requirements"]:
        field = row["field"]
        requirement = TypedRequirement(
            **{**row, **normalized(field, row["value"]),
               "source_message": row.get("source_message", trace["source"]["statement"]),
               "introduced_revision": row.get("introduced_revision", revision)}
        )
        requirements.append(requirement.model_dump(mode="json"))
    canonical = [normalized(field, values[field]) for field in sorted(values)]
    identity = json.dumps({"requirements": canonical, "planning_input_id": trace["planning_input_id"]},
                          ensure_ascii=False, separators=(",", ":"), sort_keys=True)
    return {**trace, "schema_version": 2, "ledger_revision": revision, "requirements": requirements,
            "canonical_fingerprint": sha256(identity.encode()).hexdigest()}


def replace_wage_requirement(trace, amount, message):
    units, implementation = FIELD_METADATA["budget_cents"]
    replacement = {"field": "budget_cents", "value": amount.value, "source_text": amount.source_text,
                   "source_span": list(amount.span), "source_message": message, "operator": "<=", "units": units,
                   "classification": "hard", "implementation": implementation}
    unchanged = [row for row in trace["requirements"] if row["field"] != "budget_cents"]
    prior_form = trace.get("confirmed_form_values", trace.get("retained_review_values", {}))
    retained = {key: value for key, value in prior_form.items() if key in trace["review_fields"] and key != "budget_cents"}
    return {"id": uuid4().hex, "source": {**trace["source"], "statement": message},
            "planning_input_id": trace["planning_input_id"], "model": trace["model"],
            "requirements": [replacement, *unchanged], "retained_review_values": retained,
            "review_fields": [key for key in trace["review_fields"] if key != "budget_cents"]}


def advance_ledger(prior, status: Status, message, *, trace=None, problem=None):
    revision = prior["revision"] + 1 if prior else 1
    old_trace = prior.get("trace") if prior else None
    ledger = {"schema_version": 1, "revision": revision, "status": status, "trace": old_trace if status in BLOCKING else None,
              "active_formulation_id": None}
    if trace:
        ledger["trace"] = canonical_trace(trace, revision)
        if status == "proposed":
            ledger["active_formulation_id"] = trace["id"]
    if problem:
        ledger["issue"] = {"status": status, "source_message": message, "source_span": [0, len(message)],
                           "explanation": problem, "missing_field": "budget_cents" if status == "missing" else None}
    if old_trace and trace:
        retained = {row["field"] for row in ledger["trace"]["requirements"]
                    if row["introduced_revision"] < revision}
        ledger["superseded"] = [{**row, "status": "superseded"} for row in old_trace["requirements"]
                                if row["field"] not in retained]
    return ledger
