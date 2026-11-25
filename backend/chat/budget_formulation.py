"""Compile fully understood paid-wage requests into the existing review path."""
from dataclasses import dataclass
from datetime import date, timedelta
from decimal import Decimal
import re
from uuid import uuid4

from .parser import MONTHS, WEEKDAYS


NUMBER = r"(?:[0-9]{1,3}(?:,[0-9]{3})+|[0-9]+)(?:\.[0-9]{1,2})?"
MONEY = re.compile(
    rf"(?<![\w.,+\-])(?:(?:US\$|USD\s+|\$)\s*(?P<prefix>{NUMBER})(?:\s+USD\b)?"
    rf"|(?P<suffix>{NUMBER})\s+(?:USD|U\.?S\.? dollars)\b)(?![\w]|[.,][0-9])", re.I,
)
DAY = r"[0-9]{4}-[0-9]{2}-[0-9]{2}"
NAMED_DATE = (
    r"(?:jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|jun(?:e)?|jul(?:y)?|"
    r"aug(?:ust)?|sep(?:tember)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?) [0-9]{1,2},? [0-9]{4}"
)
ISO_SPAN = rf"(?:{DAY}(?: (?:to|through) {DAY})?|between {DAY} and {DAY})"
PERIOD = rf"(?:{ISO_SPAN}|{NAMED_DATE}|next week|(?:the )?first planning week|{'|'.join(WEEKDAYS)})"
WHEN = re.compile(rf"(?:(?:for|on|from|during|over) )?(?P<value>{PERIOD})\b", re.I)
ALL_LOCATIONS = r"(?:all|every|both) (?:sites?|locations?|stores?)"
COVERAGE = {
    "require_full_coverage": re.compile(
        r"(?:and |with )?(?:require full coverage|full coverage required|keep full coverage|"
        r"cover (?:every|all) required shifts?|cover every staffing requirement|"
        r"meet (?:all|every) staffing (?:floor|requirement)s?|no uncovered (?:demand|shifts))\b", re.I,
    ),
    "allow_shortages": re.compile(
        r"(?:and |with )?(?:allow|permit|accept) (?:staffing shortages|shortages|coverage gaps|uncovered demand)\b", re.I,
    ),
}
FINANCE = (
    r"(?:total )?(?:(?:paid )?wage bills?|(?:direct |paid |employee )?wages?|"
    r"(?:direct |paid )?(?:labor|labour) costs?|employee pay|payroll|(?:direct )?(?:labor|labour|wage) spend(?:ing)?)"
)
CAP = r"(?:budget|ceiling|cap|limit)"
UPPER = r"(?:no more than|at most|at or below)"
POLITE = r"(?:please |could you |can you |would you )?"
DETERMINER = r"(?:(?:the|our|a) )?"
COMPARATOR = (
    rf"(?:must (?:not|never) (?:exceed|go (?:over|above))|cannot (?:exceed|go (?:over|above))|"
    rf"can't (?:exceed|go (?:over|above))|(?:must|can) (?:be|stay) {UPPER}|"
    rf"(?:cannot|can't) be more than)"
)
COMMAND = re.compile(
    rf"{POLITE}(?:(?:cap|limit|keep) {DETERMINER}{FINANCE})\b", re.I,
)
CAP_LABEL = re.compile(
    rf"{POLITE}(?:(?:use|set|apply|enforce) )?{DETERMINER}(?:hard |maximum |firm |staffing )?"
    rf"(?:(?:{FINANCE}|labor|labour) )?{CAP}\b", re.I,
)
MAX_FINANCIAL = re.compile(rf"{DETERMINER}(?:maximum|hard limit on) {FINANCE}\b", re.I)
WAGE_LABEL = re.compile(rf"{DETERMINER}{FINANCE}\b", re.I)
SPENDING = re.compile(
    rf"{POLITE}(?:(?:i|we) )?(?:(?:cannot|can't|must not|do not|don't) (?:spend|pay) more than"
    rf"|(?:spend|pay) {UPPER})", re.I,
)
GENERIC_MAXIMUM = re.compile(
    r"(?:(?:i|we) )?(?:cannot|can't|must not|do not|don't) (?:exceed|go (?:over|above))", re.I,
)
LATE_MAXIMUM = re.compile(rf"{POLITE}(?:use|spend|pay)", re.I)
SCHEDULE_CAP = re.compile(rf"{POLITE}(?:plan|schedule)(?: staffing)?\b", re.I)
SCHEDULE_CAP_END = re.compile(r"within", re.I)
CAP_END = re.compile(rf"(?:is|of|:|=|<=|{UPPER})", re.I)
COMMAND_END = re.compile(rf"(?:at(?: or below)?|to(?: {UPPER})?|{UPPER}|<=)", re.I)
WAGE_END = re.compile(rf"(?:{COMPARATOR}|{UPPER}|<=)", re.I)
WAGE_LEDGER = re.compile(rf"(?:on|in|for) {DETERMINER}{FINANCE}\b", re.I)
CEILING_CUE = re.compile(
    rf"\b(?:{FINANCE} (?:hard |firm |strict )?{CAP}|"
    rf"(?:cap|limit) {DETERMINER}{FINANCE}|{FINANCE} {COMPARATOR}|"
    rf"(?:hard|firm|strict|binding) (?:(?:{FINANCE}|labor|labour) )?{CAP})\b", re.I,
)
SCHEDULE = re.compile(
    r"(?:on|for|against|using) (?P<value>the|this|current|selected) (?:schedule|plan)\b", re.I,
)
SEPARATORS = re.compile(r"[\s,;.]*")
NORMALIZE = str.maketrans({"’": "'", "−": "-", "\xa0": " "})
PARTIAL_LEAD = re.compile(rf"{POLITE}(?:plan|schedule)(?: staffing)? (?:with|using|under) ", re.I)


@dataclass(frozen=True)
class Clause:
    value: str | int | None
    source_text: str
    span: tuple[int, int]


@dataclass(frozen=True)
class BudgetLanguage:
    amount: Clause | None
    period: Clause | None
    location: Clause | None
    coverage: Clause | None
    schedule: Clause | None


def unquantified_wage_ceiling(message):
    view = message.translate(NORMALIZE)
    return bool(CEILING_CUE.search(view) and not MONEY.search(view))


def _location_rule(locations):
    aliases = {}
    for location in locations:
        for form in {location.casefold(), re.sub(r"[-_]+", " ", location.casefold())}:
            aliases.setdefault(form, set()).add(location)
    alternatives = [re.escape(form) for form in sorted(aliases, key=lambda form: (-len(form), form))]
    sites = rf"(?:{ALL_LOCATIONS}|{'|'.join(alternatives)})" if alternatives else ALL_LOCATIONS
    pattern = re.compile(
        rf"(?:at|in|for|across) (?:(?:the|our) )?(?P<value>{sites})(?: (?:location|site|store))?(?![\w-])", re.I,
    )
    return pattern, aliases


def _scope(message, view, start, end, clauses, location_rule, *, with_policy=False):
    location_pattern, aliases = location_rule
    while start < end:
        start = SEPARATORS.match(view, start, end).end()
        if start == end:
            break
        kind, match = "period", WHEN.match(view, start, end)
        if not match:
            kind, match = "location", location_pattern.match(view, start, end)
        if not match and with_policy:
            for policy, pattern in COVERAGE.items():
                if match := pattern.match(view, start, end):
                    kind = "coverage"
                    break
        if not match:
            break
        if kind in clauses:
            raise ValueError("Give one date window, one location scope and one coverage policy for this review.")
        if kind == "coverage":
            value = policy
        else:
            value = match["value"].casefold()
            if kind == "location":
                known = aliases.get(value)
                if known and re.fullmatch(ALL_LOCATIONS, value):
                    raise ValueError("Choose an exact site ID to disambiguate the requested location scope.")
                if known and len(known) != 1:
                    raise ValueError("Use the exact configured location ID to resolve this scope.")
                value = next(iter(known)) if known else None
                if match["value"].casefold().startswith("both ") and len(set().union(*aliases.values())) != 2:
                    raise ValueError("Choose one location or explicitly select all configured locations.")
        clauses[kind] = Clause(value, message[start:match.end()], (start, match.end()))
        start = match.end()
    return start


def parse_budget_language(message, locations) -> BudgetLanguage | None:
    """Return a proposal only if all non-punctuation text has a supported meaning."""
    view = message.translate(NORMALIZE)
    amounts = list(MONEY.finditer(view))
    if len(amounts) != 1:
        return None
    amount = amounts[0]
    location_rule = _location_rule(locations)
    clauses = {}
    start = _scope(message, view, 0, amount.start(), clauses, location_rule)
    head = view[start:amount.start()].strip()
    cursor = SEPARATORS.match(view, amount.end()).end()
    if SPENDING.fullmatch(head):
        pass
    elif GENERIC_MAXIMUM.fullmatch(head):
        ledger = WAGE_LEDGER.match(view, cursor)
        if not ledger:
            return None
        cursor = ledger.end()
    elif LATE_MAXIMUM.fullmatch(head):
        tail_max = re.match(rf"{UPPER}\b", view[cursor:], re.I)
        if not tail_max:
            return None
        cursor = SEPARATORS.match(view, cursor + tail_max.end()).end()
        ledger = WAGE_LEDGER.match(view, cursor)
        if not ledger:
            return None
        cursor = ledger.end()
    else:
        for label, operator in ((COMMAND, COMMAND_END), (CAP_LABEL, CAP_END),
                                (MAX_FINANCIAL, CAP_END), (WAGE_LABEL, WAGE_END),
                                (SCHEDULE_CAP, SCHEDULE_CAP_END)):
            if match := label.match(view, start, amount.start()):
                heading = clauses.copy()
                after_label = _scope(message, view, match.end(), amount.start(), heading, location_rule)
                if operator.fullmatch(view[after_label:amount.start()].strip()):
                    clauses = heading
                    break
        else:
            return None

    ledger = WAGE_LEDGER.match(view, SEPARATORS.match(view, cursor).end())
    if ledger:
        cursor = ledger.end()
    schedule = SCHEDULE.match(view, SEPARATORS.match(view, cursor).end())
    if schedule:
        clauses["schedule"] = Clause(schedule["value"].casefold(), message[schedule.start():schedule.end()],
                                     schedule.span())
        cursor = schedule.end()
    # End-of-sentence marks may finish the request, but never stand in for words.
    end = len(view.rstrip("?! \t\r\n"))
    if _scope(message, view, cursor, end, clauses, location_rule, with_policy=True) != end:
        return None
    return BudgetLanguage(wage_amount(message, amount),
                          **{key: clauses.get(key) for key in ("period", "location", "coverage", "schedule")})


def wage_amount(message, match):
    dollars = (match["prefix"] or match["suffix"]).replace(",", "")
    cents = int(Decimal(dollars) * 100)
    if cents > 100_000_000_000:
        raise ValueError("Enter a budget no greater than one billion dollars for the selected planning scope.")
    return Clause(cents, message[match.start():match.end()], match.span())


def parse_partial_budget(message, locations):
    """Capture scope only if a known wage-ceiling request consumes the entire turn."""
    if not unquantified_wage_ceiling(message):
        return None
    view = message.translate(NORMALIZE)
    end = len(view.rstrip("?! \t\r\n"))
    location_rule = _location_rule(locations)
    clauses = {}
    start = _scope(message, view, 0, end, clauses, location_rule)
    if lead := PARTIAL_LEAD.match(view, start, end):
        start = lead.end()
    for label in (CAP_LABEL, COMMAND, MAX_FINANCIAL):
        if match := label.match(view, start, end):
            parsed = clauses.copy()
            if _scope(message, view, match.end(), end, parsed, location_rule, with_policy=True) == end:
                return BudgetLanguage(None, parsed.get("period"), parsed.get("location"), parsed.get("coverage"), None)
    return None


def _period_dates(period, origin):
    if period in {"next week", "the first planning week", "first planning week"}:
        return origin, origin + timedelta(days=6)
    if period in WEEKDAYS:
        day = origin + timedelta(days=(WEEKDAYS.index(period) - origin.weekday()) % 7)
        return day, day
    if dates := re.findall(DAY, period):
        first, last = date.fromisoformat(dates[0]), date.fromisoformat(dates[-1])
        return first, last
    month, day, year = period.replace(",", "").split()
    day = date(int(year), MONTHS[month[:3]], int(day))
    return day, day


FIELD_METADATA = {
    "budget_cents": ("USD cents", "staffing_optimizer.optimize paid-wage upper bound"),
    "start_date": ("local calendar date", "planning_runs.planning_scope interval selection"),
    "horizon_days": ("calendar days", "planning_runs.planning_scope interval selection"),
    "location": ("location ID", "planning_runs.forecast_scope location selection"),
    "coverage_policy": ("policy", "staffing_optimizer.optimize coverage bounds and shortage objective"),
}


def reviewed_budget(message, draft, planner, input_id, selected_schedule=None):
    """Bind exact scope and attach source-level proof to the existing review form."""
    source = {"kind": "chat", "statement": message}
    values = {}
    excerpts = {}
    if draft.amount:
        values["budget_cents"] = draft.amount.value
        excerpts["budget_cents"] = draft.amount
    if draft.period:
        origin = planner.plan_start.date()
        try:
            first, last = _period_dates(draft.period.value, origin)
        except (ValueError, OverflowError) as error:
            raise ValueError("Enter a valid date or date range inside the approved planning window.") from error
        available_end = origin + timedelta(days=planner.approved_horizon - 1)
        if not origin <= first <= last <= available_end:
            raise ValueError(f"Choose dates inside the approved planning window from {origin} through {available_end}.")
        values.update(start_date=str(first), horizon_days=(last - first).days + 1)
        excerpts.update({key: draft.period for key in ("start_date", "horizon_days")})
    if draft.location:
        values["location"] = draft.location.value
        excerpts["location"] = draft.location
    if draft.schedule:
        if selected_schedule:
            run = selected_schedule()
            scope = run["scope"]
            bound = {"start_date": scope["start"], "horizon_days": scope["days"], "location": scope["location"]}
            if any(key in values and values[key] != value for key, value in bound.items()):
                raise ValueError("The requested scope differs from the selected schedule. Confirm the scope in a separate proposal.")
            values.update(bound)
            for key in bound:
                excerpts.setdefault(key, draft.schedule)
            source["run_id"] = run["id"]
        elif draft.schedule.value != "the":
            raise ValueError("Select the schedule that the wage cap should apply to.")
    if draft.coverage:
        values["coverage_policy"] = draft.coverage.value
        excerpts["coverage_policy"] = draft.coverage
    requirements = [
        {"field": key, "value": value, "source_text": excerpts[key].source_text,
         "source_span": list(excerpts[key].span), "units": FIELD_METADATA[key][0],
         "classification": "soft" if key == "coverage_policy" and value == "allow_shortages" else "hard",
         "implementation": FIELD_METADATA[key][1], "validation": "supported",
         "confirmation": "required", **({"operator": "<="} if key == "budget_cents" else {})}
        for key, value in values.items()
    ]
    trace = {
        "id": uuid4().hex, "schema_version": 1, "planning_input_id": input_id, "source": source,
        "model": {"decision_variables": "integer headcounts per candidate role shift",
                  "objective": "minimize direct paid wages after any explicitly authorized weighted shortages"},
        "requirements": requirements, "review_fields": [key for key in FIELD_METADATA if key not in values],
    }
    return values, trace


def confirm_budget(trace, request, scope, policy):
    reviewed = {'budget_cents': policy['budget_cents'], 'start_date': scope['start'], 'horizon_days': scope['days'],
                'location': scope['location'], 'coverage_policy': policy['coverage_policy']}
    pinned = trace.get('confirmed_form_values', trace.get('retained_review_values', {}))
    if (request.parent_run_id or request.demand_adjustment or trace['planning_input_id'] != request.planning_input_id
            or any(reviewed[key] != value for key, value in pinned.items())
            or any(reviewed[row['field']] != row['value'] for row in trace['requirements'])):
        return None
    return {**trace, 'requirements': [{**row, 'confirmation': 'confirmed'} for row in trace['requirements']],
            'confirmed_scope': scope, 'confirmed_form_values': reviewed}


def solved_budget(trace, scope, policy, plan, summary):
    evidence = {
        'budget_cents': {'actual_wage_cent_minutes': plan['budget']['total_wage_cent_minutes'],
                         'maximum_wage_cent_minutes': 60 * policy['budget_cents']},
        'start_date': {'start': scope['start']},
        'horizon_days': {'days': scope['days'],
                         'end': scope['end']},
        'location': {'locations': policy['locations']},
        'coverage_policy': {'policy': policy['coverage_policy'],
                            'uncovered_worker_intervals': summary['uncovered_worker_slots']},
    }
    return {**trace, 'requirements': [{**row, 'result': {'status': 'satisfied', **evidence[row['field']]}}
                                      for row in trace['requirements']]}
