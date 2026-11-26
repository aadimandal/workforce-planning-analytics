"""Source-bound requirements for bounded forecast and commitment conversations."""

from dataclasses import asdict, dataclass, field
from datetime import date
from decimal import Decimal
import math
import re

import pandas as pd

from backend.planning_runs import effective_settings, fingerprint, forecast_scope, planning_scope
from forecast_candidates import build_future_calendar
from planning_engine.workflow import make_plan
from staffing_optimizer import StaffingInfeasible
from .answers import Reply, forecast_reply, table
from .parser import Query, parse


ISO = re.compile(r"\b\d{4}-\d{2}-\d{2}\b")
FORECAST = re.compile(r"\b(?:forecast(?:ed|ing)?|predict(?:ed|ing|ion)?|project(?:ed|ing|ion)?|"
                      r"estimat(?:e|ed|es|ing|ion)|anticipate|outlook)\b", re.I)
NEGATED_FORECAST = re.compile(r"\b(?:don't|do not|never|no need to|please avoid|skip)\s+(?:the\s+)?"
                              r"(?:forecast|predict|project|estimate)\b|\b(?:need|want) no (?:\w+ ){0,2}forecast\b", re.I)
DEMAND = re.compile(r"\b(?:demand|bookings?|volume|arrivals?|orders?|visitors?)\b", re.I)
OTHER_OPERATION = re.compile(r"\b(?:wages?|payroll|paid hours|staffing (?:plan|levels?)|headcount|coverage gaps|"
                             r"what if|accuracy|how accurate|protection levels?|older|history|last (?:week|month))\b|%", re.I)
EXCLUDED_OUTPUT = re.compile(r"\b(?:do not|don't|never) (?:produce|generate|calculate|include|report|estimate) "
                             r"(?:any )?(?:staffing|payroll|wages?)(?:\s+(?:or|and)\s+(?:staffing|payroll|wages?))*\b", re.I)
REFERENCE = re.compile(r"\b(?:there|same (?:site|location|place)|that (?:site|location|place)|"
                       r"the other (?:site|location)|usual (?:site|location))\b", re.I)
ALL_SITES = re.compile(r"\b(?:all|both|every) (?:sites|locations)\b", re.I)
QUEUE = re.compile(r"\b(?:queues?|service level|wait(?:s|ing)?|waiting time|(?:be|time) in line|"
                   r"(?:start|begin) service|service start)\b", re.I)
BOUND = re.compile(r"\b(?:guarantee|maximum|min(?:imum)?|at most|no more than|more than|no longer than|"
                   r"only consider|must|shall|never|cannot|can't|under|within|SLA)\b", re.I)
WAIT_VALUE = re.compile(r"\b(\d+|one|two|three|four|five|six|seven|eight|nine|ten)\s*[- ]\s*(minutes?|seconds?)\b", re.I)
WORDS = "zero one two three four five six seven eight nine ten".split()
RELEASE = re.compile(r"\b(?:release|cancel)\b.{0,80}\b(?:shift|assignment|commitment|review)\b|"
                     r"\b(?:release review|cancellation pay)\b", re.I)
PRESERVE = re.compile(r"\b(?:keep|preserve|protect|retain|guarantee|stay(?:s)? protected|do not release|never release)\b", re.I)
ASSIGNMENT = re.compile(r"\b(?:shift-[\w-]+|[0-9a-f]{32})\b", re.I)
USD = re.compile(r"(?<![\w$+\-])\$\s*(\d+(?:,\d{3})*(?:\.\d{1,2})?)(?![\d,]|\.\d)")
NAMED_RELEASE = re.compile(r"\b(?:release|cancel)\s+(?P<name>[\w .-]+?)['’]s\s+"
                           r"(?P<day>\d{4}-\d{2}-\d{2}|monday|tuesday|wednesday|thursday|friday|saturday|sunday)\s+shift\b", re.I)
UNKNOWN = re.compile(r"\b(?:except(?:ion)?|unless|excluding|without|only if|provided|"
                     r"but|also|ensure|must|guarantee|require|with (?:a|an|any|the) |"
                     r"do not|never|because|no (?:later|earlier) than)\b", re.I)
FORECAST_TEXT = re.compile(
    r"\bi['’]d\b|\b(?:a|about|across|actually|all|and|anticipate|are|as|at|be|both|by|can|could|day|days|demand|do|"
    r"does|estimate|expected|for|forecast|from|give|have|how|many|much|i|is|in|include|it|like|look|looks|me|meant|outlook|"
    r"need|no|of|on|only|or|order|orders|output|please|predict|project|projection|provide|"
    r"revised|role|same|should|show|site|location|that|the|there|through|to|until|use|"
    r"view|volume|want|we|what|window|with|would|you|your|bookings?|arrivals|visitors)\b",
    re.I,
)
PENDING_ANSWER = re.compile(r"\s*(?:actually[, ]+|no[, ]+|use |at |for |on |make it |"
                            r"by there i meant |i meant )?(?P<value>[\w -]+?)[.!?]?\s*", re.I)
BUDGET_SCOPE = re.compile(
    r"\s*(?:for (?P<before>\d{4}-\d{2}-\d{2})[, ]+)?"
    r"(?:does|is|would) (?:the |our )?\$\s*(?P<amount>\d+(?:,\d{3})*(?:\.\d{1,2})?) "
    r"(?:wage )?(?:budget|cap|limit) (?:apply |mean |be )?"
    r"(?:per (?:site|location)|for each (?:site|location)) or (?:combined|across all (?:sites|locations))"
    r"(?: for (?P<after>\d{4}-\d{2}-\d{2}))? with full coverage[.?!]?\s*", re.I,
)


@dataclass(frozen=True)
class Clause:
    field: str
    source_statement: str
    source_span: tuple[int, int]
    requested_operation: str
    subject_id: str | None
    dates: tuple[str, str] | None
    locations: tuple[str, ...] | None
    value: object
    units: str
    relation: str
    negated: bool
    exceptions: tuple[str, ...]
    classification: str
    configuration_revision: str
    validation_status: str
    confirmation_status: str
    enforcement_reference: str | None


@dataclass
class Assessment:
    operation: str
    revision: str
    clauses: dict[str, Clause] = field(default_factory=dict)

    def add(self, field, text, match, *, value=None, units="identifier", status="supported",
            reference=None, relation="=", negated=False, exceptions=(), subject=None, classification="hard"):
        self.clauses[field] = Clause(field, text, match.span() if match else (0, len(text)), self.operation,
                                    subject, None, None, value, units, relation, negated, tuple(exceptions), classification,
                                    self.revision, status, "pending" if status != "supported" else "explicit", reference)

    def restore(self, prior):
        if prior and prior["source_revision"] == self.revision:
            self.clauses.update({row["field"]: Clause(**row) for row in prior["requirements"]})

    def receipt(self, *, formula=None, verified=None):
        dates = self.clauses.get("dates")
        place = self.clauses.get("location")
        rows = [
            {**asdict(row), "dates": dates.value if dates and dates.validation_status == "supported" else None,
             "locations": place.value if place and place.validation_status == "supported" else None}
            for row in self.clauses.values()
        ]
        return {"version": 1, "operation": self.operation, "source_revision": self.revision, "requirements": rows,
                "semantic": "bound" if all(row.validation_status == "supported" for row in self.clauses.values()) else "unresolved",
                "mathematical": formula, "operational": verified,
                "ready": bool(verified) and all(row.validation_status == "supported" for row in self.clauses.values())}


def choices(text, names):
    return [(value, match) for value in names for match in re.finditer(
        r"(?<!\w)" + r"[-_ ]+".join(map(re.escape, re.split(r"[-_ ]+", value))) + r"(?!\w)", text, re.I)]


def unsupported_queue(text, revision, sites=()):
    queue = QUEUE.search(text)
    measure = WAIT_VALUE.search(text)
    if not queue or not (BOUND.search(text) or measure):
        return None
    evidence = Assessment("queue", revision)
    parsed_sites = choices(text, sites)
    if len(parsed_sites) == 1:
        place, hit = parsed_sites[0]
        evidence.add("location", text, hit, value=[place], subject=place)
    days = list(ISO.finditer(text))
    if len(days) == 1:
        evidence.add("dates", text, days[0], value=[days[0].group()]*2, units="local calendar dates")
    raw = measure.group(1).casefold() if measure else None
    value = int(raw) if raw and raw.isdecimal() else WORDS.index(raw) if raw in WORDS else None
    units = "seconds" if measure and measure.group(2).casefold().startswith("second") else "minutes"
    direction = text[:measure.start()] if measure else text
    comparison = re.search(r"\b(?:under|below|less than|shorter than|never reach)\b", direction, re.I)
    enquiry = not BOUND.search(text) and re.search(r"\b(?:over|exceed|more than)\b", direction, re.I)
    relation = ">" if enquiry else "<" if comparison else "<="
    evidence.add("maximum_wait", text, measure or queue, value=value, units=units, relation=relation,
                 status="unsupported", subject="queue", classification="soft" if enquiry else "hard")
    return Reply("I captured the hard queue or wait requirement. Use an operational preview to compare modeled waits. This conversation cannot enforce a wait guarantee."), evidence.receipt()


def budget_scope_comparison(text, planner, revision):
    """Price clearly separate hypothetical scopes without choosing one or creating a proposal."""
    request = BUDGET_SCOPE.fullmatch(text)
    if not request:
        return None
    review = Assessment("budget_scope_comparison", revision)
    cap = int(Decimal(request["amount"].replace(",", "")) * 100)
    current_day = request["before"] or request["after"]
    review.add("budget_cents", text, USD.search(text), value=cap, units="USD cents", relation="<=")
    review.add("allocation", text, request, status="ambiguous",
               value="per location or shared across all locations")
    if not current_day or (request["before"] and request["after"]) or not 2 <= len(planner.locations) <= 6:
        review.add("dates", text, ISO.search(text), value=current_day, status="missing")
        return Reply("Choose one approved calendar date and a workspace with two to six locations to compare the two scopes."), review.receipt()
    target = date.fromisoformat(current_day)
    if not 0 <= (target - planner.plan_start.date()).days < getattr(planner, "approved_horizon", 28):
        review.add("dates", text, ISO.search(text), value=current_day, status="unsupported")
        return Reply("Choose one date in the approved planning window to compare both budget scopes."), review.receipt()
    review.add("dates", text, ISO.search(text), value=[current_day, current_day], units="local calendar dates")
    origin, start, scope = planning_scope(planner.demand, target, 1, None, None, planner.config)
    _, forecast = forecast_scope(planner.demand, planner.config, planner.settings, origin, start, scope, lambda *_: None)

    def floor(frame):
        if frame.empty:
            return 0
        try:
            result, _ = make_plan(frame, planner.config, include_workbook=False, require_full_coverage=True)
        except StaffingInfeasible:
            return None
        return result["budget"]["minimum_budget_cents"]

    floors = {site: floor(forecast.loc[forecast.location_id.eq(site)]) for site in planner.locations}
    combined = floor(forecast)
    def dollars(value):
        return "Unresolved" if value is None else f"${value / 100:,.2f}"

    def feasible(value):
        return "Unresolved" if value is None else "Feasible" if value <= cap else "Infeasible"

    rows = [["Shared across all locations", dollars(combined), dollars(cap), feasible(combined)]]
    rows.extend([f"Per location · {site}", dollars(value), dollars(cap), feasible(value)] for site, value in floors.items())
    comparison = {"shared_wage_floor_cents": combined, "site_wage_floor_cents": floors, "nonpersistent": True}
    reply = Reply("These are two separate full-coverage budget interpretations. Which scope did you intend? "
                  "Review the intended budget and scope before calculating a proposal.",
                  [table("Hypothetical budget scopes", ["Interpretation", "Minimum wages", "Cap", "Full coverage"], rows)])
    return reply, review.receipt(formula={"method": "full-coverage wage floor"}, verified=comparison)


def release_review(text, revision, prior, selected=None):
    pending_pay = prior and any(row["field"] == "cancellation_pay" and row["validation_status"] != "supported"
                                for row in prior["requirements"])
    amount_reply = pending_pay and USD.search(text) and re.search(r"\b(?:appl(?:y|ies) to|for) (?:that|the) (?:shift|assignment|release)\b", text, re.I)
    if not RELEASE.search(text) and not amount_reply and not (prior and PRESERVE.search(text)):
        return None
    review = Assessment("protected_release", revision)
    review.restore(prior)
    matches = list(ASSIGNMENT.finditer(text))
    money_matches = list(USD.finditer(text))
    preserve = PRESERVE.search(text)
    if matches and not preserve:
        identity = matches[0].group().casefold() if len(matches) == 1 else None
        status = "awaiting_confirmation" if identity else "ambiguous"
        if selected and identity:
            exact = [row for row in selected["result"]["assignments"] if row["id"] == identity]
            status = "supported" if len(exact) == 1 else "awaiting_confirmation"
        review.add("release_assignment", text, matches[0], value=identity, subject=identity, status=status)
    if named := NAMED_RELEASE.search(text):
        target = named["name"].casefold()
        day = named["day"].casefold()
        rows = selected["result"]["assignments"] if selected else ()
        candidates = [row for row in rows if target in (row["display_name"].casefold(),
                      row["display_name"].split()[0].casefold(), row["worker_id"].casefold())
                      and (row["coverage_start"][:10] == day or date.fromisoformat(
                          row["coverage_start"][:10]).strftime("%A").casefold() == day)]
        if len(candidates) == 1:
            row = candidates[0]
            review.add("release_assignment", text, named, value=row["id"], subject=row["worker_id"],
                       status="awaiting_confirmation", reference="Exact release review")
            day_value = row["coverage_start"][:10]
            review.add("dates", text, named, value=[day_value, day_value], units="local calendar dates",
                       reference="Selected approved assignment")
        else:
            review.add("release_assignment", text, named, value=named["name"], status="ambiguous")
    if "release_assignment" not in review.clauses:
        review.add("release_assignment", text, None, status="missing")
    if len(money_matches) == 1:
        hit = money_matches[0]
        value = int(Decimal(hit.group(1).replace(",", "")) * 100)
        review.add("cancellation_pay", text, hit, value=value, units="USD cents",
                   reference="Exact release review payment field")
    elif len(money_matches) > 1:
        review.add("cancellation_pay", text, None, units="USD cents", status="ambiguous")
    elif "cancellation_pay" not in review.clauses:
        review.add("cancellation_pay", text, None, units="USD cents", status="missing")
    if preserve:
        preserve_match = next((match for match in matches if match.start() > preserve.end()), None)
        review.add("retained_commitment", text, preserve_match or preserve,
                   value=preserve_match.group().casefold() if preserve_match else None,
                   subject=preserve_match.group().casefold() if preserve_match else None,
                   status="unsupported", negated=bool(re.search(r"\b(?:never|do not)\b", preserve.group(), re.I)))
    if budget := re.search(r"\b(?:original|approved|existing|same) (?:wage )?(?:budget|cap)\b", text, re.I):
        review.add("parent_budget", text, budget, value=None if not selected else selected["schedule"]["budget_cents"],
                   units="USD cents", relation="<=", status="awaiting_confirmation")
    for marker in UNKNOWN.finditer(text):
        if marker.group().casefold() not in {"also", "guarantee", "must", "do not", "never"} or not preserve:
            review.add("additional_condition", text, marker, value=text[marker.start():], status="unsupported")
            break
    pay = review.clauses["cancellation_pay"]
    if pay.validation_status == "missing":
        message = "What exact cancellation pay applies to the proposed release?"
    elif pay.validation_status == "ambiguous":
        message = "Which single cancellation amount applies to the selected assignment?"
    elif any(row.validation_status == "unsupported" for row in review.clauses.values()):
        message = "I kept the proposed release and cancellation pay. Review the additional protection or condition separately in Employee rosters before authorizing changes."
    else:
        message = f"I recorded ${pay.value / 100:,.2f} in proposed cancellation pay. Open Employee rosters to select the exact approved assignment and authorize it separately."
    return Reply(message), review.receipt()


def forecast_review(text, planner, revision, prior, *, approved_source=False):
    operation_text = EXCLUDED_OUTPUT.sub(lambda match: " "*(match.end()-match.start()), text)
    if negated := NEGATED_FORECAST.search(operation_text):
        review = Assessment("demand_forecast", revision)
        review.add("operation", text, negated, value="demand_forecast", negated=True, status="unsupported")
        return Reply("I kept the request to omit the forecast. Choose a new operation to continue."), review.receipt()
    locations = choices(text, planner.locations)
    roles = list({name: match for name, match in choices(text, planner.roles)}.items())
    dates = list(ISO.finditer(text))
    ref = REFERENCE.search(text)
    all_sites = ALL_SITES.search(text)
    output_limit = EXCLUDED_OUTPUT.search(text)
    operation = FORECAST.search(operation_text)
    demand = DEMAND.search(text)
    extra_op = OTHER_OPERATION.search(operation_text)
    if operation and demand and dates and extra_op:
        review = Assessment("demand_forecast", revision)
        review.add("operation", text, operation, value="demand_forecast", reference="forecast-only pathway")
        review.add("second_operation", text, extra_op, value=extra_op.group(), status="awaiting_confirmation")
        return Reply("I found a forecast and a second planning question. Ask for the dated demand forecast first, then review staffing or wages separately."), review.receipt()
    dated_or_targeted = bool(dates or ref or all_sites or re.search(r"\bdemand outlook\b", text, re.I))
    explicit = bool(operation and demand and dated_or_targeted)
    # An unconfirmed demand read on approved data can open scope review. It cannot fall
    # through to a legacy forecast or coverage answer that creates staffing runs.
    implicit = bool(approved_source and not explicit and dates and demand and not extra_op
                    and parse(operation_text, planner.locations, planner.roles).intent in ("forecast", "peak", "gaps"))
    initial = (explicit or implicit) and not extra_op
    named = PENDING_ANSWER.fullmatch(text) if prior else None
    correction = bool(prior and (prior["semantic"] == "unresolved" or
                                 re.search(r"\b(?:same|meant|correct|actually)\b|^\s*no,", text, re.I)))
    pending_date = prior and any(row["field"] == "dates" and row["validation_status"] == "missing"
                                 for row in prior["requirements"])
    date_answer = pending_date and dates and re.fullmatch(
        r"\s*(?:(?:use|for|on) )?\d{4}-\d{2}-\d{2}(?:\s+(?:to|through|until)\s+\d{4}-\d{2}-\d{2})?[.!?]?\s*", text, re.I)
    if not initial and not (correction and ((named and len(locations) == 1) or operation or date_answer)
                           and not extra_op):
        return None
    review = Assessment("demand_forecast", revision)
    if correction:
        review.restore(prior)

    spans = [match.span() for _, match in (*locations, *roles)]
    spans.extend(match.span() for match in FORECAST.finditer(operation_text))
    if output_limit:
        spans.append(output_limit.span())
        review.add("excluded_operation", text, output_limit, value=output_limit.group(), negated=True,
                   reference="forecast-only pathway")
    spans.extend(item.span() for item in dates)
    spans.extend(item.span() for item in (ref, all_sites) if item)
    positives, negatives = {}, {}
    for location, match in locations:
        head = text[max(0, match.start()-20):match.start()]
        negation = re.search(r"\b(?:not|excluding)\s+(?:the\s+)?$", head, re.I)
        if not negation:
            positives[location] = match
        else:
            negatives[location] = match
            span = re.search(r"\b(?:not|excluding)\s+(?:the\s+)?" + re.escape(match.group()), text, re.I)
            review.add("excluded_location:" + location, text, span or match, value=location, negated=True, subject=location,
                       reference="checked against every forecast location")
            spans.append((max(0, match.start()-20)+negation.start(), match.start()))
    if positives.keys() & negatives.keys():
        review.add("location", text, None, status="contradictory")
    elif len(positives) > 1 or (positives and all_sites):
        review.add("location", text, None, status="ambiguous")
    elif positives:
        location, match = next(iter(positives.items()))
        for field in [field for field, row in review.clauses.items()
                      if row.negated and row.value == location and field.startswith("excluded_location:")]:
            del review.clauses[field]
        review.add("location", text, match, value=[location], subject=location, reference="forecast site filter")
    elif all_sites:
        excluded = {row.value for field, row in review.clauses.items() if field.startswith("excluded_location:")}
        remaining = sorted(set(planner.locations) - excluded)
        if excluded and len(remaining) != 1:
            review.add("location", text, all_sites, value=remaining, status="unsupported")
        else:
            review.add("location", text, all_sites, value=remaining if excluded else [], reference="explicit combined scope")
    elif ref or "location" not in review.clauses:
        review.add("location", text, ref, status="missing")

    if dates:
        try:
            values = [date.fromisoformat(item.group()) for item in dates]
            acceptable = (len(values) == 1 or (len(values) == 2 and re.fullmatch(r"\s*(?:to|through|until|–|—)\s*", text[dates[0].end():dates[1].start()], re.I)))
            if not acceptable or values[-1] < values[0]:
                raise ValueError
            if not planner.plan_start.date() <= values[0] <= values[-1] < planner.plan_start.date() + pd.Timedelta(days=getattr(planner, "approved_horizon", 28)):
                review.add("dates", text, None, value=[str(values[0]), str(values[-1])], units="local calendar dates", status="unsupported")
            else:
                review.add("dates", text, re.search(r"\d{4}-\d{2}-\d{2}.*?"+re.escape(dates[-1].group()), text) if len(dates) > 1 else dates[0],
                           value=[str(values[0]), str(values[-1])], units="local calendar dates", reference="forecast calendar slice")
        except ValueError:
            review.add("dates", text, None, units="local calendar dates", status="contradictory")
    elif "dates" not in review.clauses:
        review.add("dates", text, None, units="local calendar dates", status="missing")
    if len(roles) > 1:
        review.add("role", text, None, status="ambiguous")
    elif roles:
        role, match = roles[0]
        lead = text[max(0, match.start()-30):match.start()]
        negative = re.search(r"\b(?:no|not|excluding|without)\s+(?:(?:the|role)\s+)*$", lead, re.I)
        review.add("role", text, match, value=role, subject=role, negated=bool(negative),
                   reference=None if negative else "configured staffing lens over site demand",
                   status="unsupported" if negative else "supported")
    review.add("operation", text, operation, value="demand_forecast",
               reference="forecast-only pathway", status="awaiting_confirmation" if implicit else "supported")
    remainder = list(text)
    for start, end in spans:
        remainder[start:end] = " " * (end-start)
    remaining = FORECAST_TEXT.sub(lambda match: " "*(match.end()-match.start()), "".join(remainder))
    if extra := re.search(r"[\w%$][^.!?]*", remaining):
        review.add("additional_clause", text, extra, value=text[extra.start():extra.end()].strip(), status="unsupported")

    unresolved = [row.field for row in review.clauses.values() if row.validation_status != "supported"]
    if unresolved:
        if unresolved == ["location"]:
            reply = Reply("Which location should I use? I kept the date and any role you supplied.",
                          suggestions=list(planner.locations)[:3])
        elif unresolved == ["dates"]:
            reply = Reply("Which date or date range should I forecast? Use YYYY-MM-DD for the requested dates.")
        elif implicit:
            reply = Reply("Open the guided forecast to review the requested date, role and site before calculating.")
        else:
            reply = Reply("I kept the requirements below. Resolve " + ", ".join(item.replace("_", " ") for item in unresolved)
                          + " before I calculate the forecast.")
        return reply, review.receipt()
    return verified_forecast(planner, review)


def verified_forecast(planner, review):
    clauses = review.clauses
    first, last = map(date.fromisoformat, clauses["dates"].value)
    days = (last-first).days + 1
    place = next(iter(clauses["location"].value), None)
    role = clauses["role"].value if "role" in clauses else None
    excluded = {row.value for field, row in clauses.items() if field.startswith("excluded_location:")}
    origin, start, scope = planning_scope(planner.demand, first, days, place, role, planner.config)
    formula = {"method": "forecast_scope", "first": str(first), "last": str(last), "site": place, "role_lens": role}
    if (scope["start"], scope["end"], scope["location"], scope["role"]) != (str(first), str(last), place, role):
        raise ValueError("The forecast formulation changed the bound scope.")
    settings = effective_settings(planner.config, {**planner.settings, "confidence_label": "Typical"})
    selection, frame = forecast_scope(planner.demand, planner.config, settings, origin, start, scope, lambda *_: None)
    expected = build_future_calendar(planner.demand, planner.config, (last - origin.date()).days + 1)
    expected = expected.loc[expected["bucket_start"].ge(start)]
    if place:
        expected = expected.loc[expected["location_id"].eq(place)]
    grid = lambda table: set(zip(table["location_id"], table["bucket_start"]))
    if (frame["bucket_start"].map(lambda value: first <= value.date() <= last).eq(False).any()
            or (place and not frame["location_id"].eq(place).all())
            or frame["location_id"].isin(excluded).any()
            or not frame["prediction"].map(lambda value: math.isfinite(value) and value >= 0).all()
            or frame.duplicated(["location_id", "bucket_start"]).any() or grid(frame) != grid(expected)):
        raise ValueError("The computed forecast did not reconcile to the reviewed scope and values.")
    q = Query(raw=clauses["operation"].source_statement, intent="forecast", date=str(first), days=days,
              location=place, role=role, explicit_time=True, recognized=True)
    reply = (forecast_reply(planner, q, {"forecast": frame, "start": start, "days": days}) if not frame.empty
             else Reply("The selected scope contains no open forecast intervals."))
    if role:
        reply.text += f" This is site demand used for the {role} role, measured across the selected forecast intervals."
    reply.scope, reply.tools_used, reply.query = scope, ["demand_forecast"], q
    reply.source_evidence = {"kind": "scope-verified demand forecast", "scope": scope, "fingerprint": fingerprint(frame),
                             "model": selection["model_name"], "forecast_intervals": len(frame),
                             "demand_units": float(frame["prediction"].sum())}
    return reply, review.receipt(formula=formula, verified={"scope": scope, "intervals": len(frame),
                                                           "nonnegative_finite": True, "persisted_staffing_plan": False})
