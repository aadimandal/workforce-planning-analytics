"""Resolve material request requirements before any analytical tool can run."""
from __future__ import annotations

from dataclasses import asdict, dataclass, replace
from datetime import timedelta
import re
from types import MappingProxyType, SimpleNamespace
from typing import Literal

from .answers import resolve_window
from .history_window import ISO_RANGE, forecast_date_window, history_mode, resolve_history_window
from .parser import MONTHS, SHORT_DAYS, WEEKDAYS, Query


Capability = Literal['supported', 'review', 'experimental', 'unavailable']
RequirementState = Literal['supported', 'unsupported', 'ambiguous', 'missing', 'contradictory', 'confirmation_required']
PUBLISHED_CAPABILITIES = MappingProxyType({
    'role_capacity': 'supported',
    'named_scheduling': 'unavailable',
    'named_approval': 'unavailable',
    'protected_named_commitments': 'unavailable',
    'hard_budget': 'unavailable',
    'sequential_planning': 'unavailable',
    'queue_modeling': 'supported',
    'queue_optimization': 'unavailable',
    'employee_constraints': 'unavailable',
})

BUSINESSES = tuple(re.compile(pattern, re.I) for pattern in (
    r'\b(?:gym|fitness (?:center|centre|studio)|sports training (?:center|centre|facility))\b',
    r'\b(?:bakery|bakeries|bakeshop|cake shop)\b',
    r'\b(?:coffee shop|coffeehouse|cafe|café)\b',
    r'\b(?:restaurant|diner|eatery)\b',
    r'\b(?:retail(?: store| shop)?|boutique|supermarket|grocery(?: store)?)\b',
    r'\b(?:warehouse|fulfillment (?:center|centre))\b',
    r'\b(?:call (?:center|centre)|contact (?:center|centre))\b',
    r'\b(?:clinic|salon|appointment[- ]based business)\b',
))
BUSINESS_DECLARATION = re.compile(r'\b(?:i|we)\s+(?:run|operate|own|manage)\s+(?:(?:a|an|the|our)\s+)?([^,.;!?]+)|\b(?:use|using|from|for|at|in)\s+(?:(?:my|our|the|a|an)\s+)?([^,.;!?]+)', re.I)
QUALIFIED_LOCATION = re.compile(r'\b(?i:at|in|for|from)\s+(?:(?i:the)\s+)?([A-Z][\w-]*)\s+((?i:location|site|store|studio|warehouse|branch))\b')
WAGE_SCOPE = re.compile(r'\b(?i:wages|payroll|labou?r costs?)\s+(?i:for)\s+(?:(?i:the)\s+)?([A-Z][\w-]*(?: [A-Z][\w-]*)?)\b')
BUSINESS_SWITCH = re.compile(r'\b(?:switch|change|move)\b.{0,36}\bworkspace\b|\b(?:different|another|other|first|second) workspace\b|\b(?:in|from|for) (?:the )?workspace\b', re.I)
BUDGET = re.compile(r'\b(?:hard|max(?:imum)?|strict|fixed)\s+(?:labor |labour |wage )?(?:budget|cap)\b'
                    r'|\b(?:under|within|below|cap|maximum|hard)\b.{0,28}\b(?:budget|spend)\b'
                    r'|\b(?:budget|spending limit)\b.{0,24}(?:\$|at most|\d)'
                    r'|\b(?:spend|cost|exceed)(?:\s+\w+){0,4}\s+(?:less than|at most|under|more than|no more than)\b'
                    r'|\b(?:stay|keep|bring)\b.{0,24}\b(?:under|below|within)\s+\$'
                    r'|\b(?:under|below|within|maximum of)\s+\$'
                    r'|\b\$\s*\d[\d,.]*\s+(?:budget|ceiling|wage cap)\b', re.I)
HISTORICAL_WAGES = re.compile(r'\b(?:payroll|paid hours|wages|spend|labou?r cost|actual staffing|actual shifts)\b', re.I)
EMPLOYEE_RULE = re.compile(r'\b(?:employee|worker|staff) availability\b|\b(?:overtime|over time|(?:rest|meal|lunch|paid|unpaid) breaks?|break requirements|minimum rest|hours of rest|maximum daily hours|weekly work(?:ing)? hours|time off|absences?|skill requirements?|qualifications?|certifications?|travel time|split shifts?|on call)\b|\b(?:only|exclusively) (?:work|available)\b|\b(?:should|can|must) (?:not|never) work\b|\b(?:no one|nobody|each|every)\b.{0,40}\b(?:hours? (?:a|per|each) (?:day|week)|more than \d+ hours?)\b|\b(?:only on weekends?|on weekends? only)\b', re.I)
EMPLOYEE_REFERENCES = (
    re.compile(r'\b(?i:employee|worker)(?:\s+(?i:id))?\s+([A-Za-z][\w.-]*)'),
    re.compile(r'\b(?i:would|does|did|will|can)\s+([A-Z][\w-]*)\s+(?i:work|cost|earn|take home|get paid|clock in)\b'),
    re.compile(r"\b([A-Z][\w-]*)['’]s\s+(?i:shifts?|schedule|hours|wages|pay|payroll|availability)\b"),
    re.compile(r'\b(?i:shifts?|schedule|work hours)\s+(?i:for)\s+([A-Z][\w-]*)'),
)
COMMITMENTS = re.compile(r'\b(?:keep|preserve|protect|lock|retain)\b.{0,50}\b(?:approved|confirmed|existing|committed|published)\b.{0,20}\b(?:shifts?|assignments?|schedule|roster|commitments?)\b', re.I)
SEQUENTIAL = re.compile(r'\b(?:replan|revise|reoptimize|reschedule)\b|\b(?:update|recalculate)\b.{0,55}\b(?:staffing|schedule|shift plan|remaining|next week|roster)\b', re.I)
SERVICE_TARGET = re.compile(r'\b(?:service (?:target|level target|guarantee)|sla|queue-aware)\b|\b(?:wait(?:ing)?(?: time)?s?|queues?|backlog)\b.{0,30}\b(?:under|below|within|at most|less than|no more than)\b', re.I)
ATTACHMENT = re.compile(r'\b(?:this|attached|uploaded|my)\s+(?:sales\s+)?(?:file|spreadsheet|workbook|csv|xlsx|upload)\b', re.I)
ACKNOWLEDGMENT = re.compile(r'^\s*(?:thanks|thank you|great|got it|okay|ok)[.! ]*$', re.I)
OUTSIDE = re.compile(r'\b(?:write|compose|draft|translate|create)\s+(?:(?:a|an|the)\s+)?(?:poem|song|story|joke|essay|email)\b|\b(?:weather forecast|stock market forecast)\b', re.I)
RECURRING = re.compile(r'\b(?:all|every|each)\s+(?:weekends?|mondays|tuesdays|wednesdays|thursdays|fridays|saturdays|sundays)\b', re.I)
OTHER_HOLIDAY = re.compile(r'\b(?:new year(?:[’\']s)?|thanksgiving|easter|hanukkah|diwali|labor day|memorial day|independence day)\b', re.I)
MULTIPLE_LOCATIONS = re.compile(r'\b(?:which (?:site|location)|each (?:site|location)|compare (?:the )?(?:sites|locations))\b', re.I)


@dataclass(frozen=True)
class Requirement:
    category: str
    value: str
    state: RequirementState
    explanation: str = ''


@dataclass(frozen=True)
class IntentValidation:
    request: Query
    requirements: tuple[Requirement, ...]

    @property
    def problem(self) -> str | None:
        return ' '.join(dict.fromkeys(item.explanation for item in self.requirements if item.explanation)) or None

    def as_dict(self) -> dict:
        return {'ready': not self.problem, 'requirements': [asdict(item) for item in self.requirements]}


def _business_tags(text: str) -> set[int]:
    return {index for index, term in enumerate(BUSINESSES) if term.search(text)}


def _requested_business(message: str) -> str | None:
    for match in BUSINESS_DECLARATION.finditer(message):
        declared, attached = match.groups()
        if declared:
            return declared.strip()
        for term in BUSINESSES:
            if hit := term.match(attached):
                return hit.group()
    return None


def _named_scope(message: str, planner) -> str | None:
    if re.search(r'\b(?:named|individual|specific) (?:workers?|people|employees?|staff)\b|\b(?:employees? by name|assign real employees|staff per person)\b', message, re.I):
        return 'individual employees'
    known = {value.casefold() for value in (*planner.locations, *planner.roles)}
    known.update({'for', 'and', 'staff', 'shift', 'the', 'this', 'that', 'all', 'only', 'team', 'schedule', 'what', 'current', 'my', 'it', 'next', 'on', 'a', 'an', 'our',
                  'worker', 'employee', 'person', 'headcount', 'capacity', 'coverage', 'based', 'around', 'according', 'from', 'with', 'more',
                  'availability', 'rules', 'requirements', 'constraints', 'qualification', 'preference', 'wage', 'pay', 'payroll',
                  'hour', 'time', 'cost', 'role', 'limit', 'id', 'site', 'location', 'branch', 'store', 'at', 'by', 'in', 'will',
                  'january', 'february', 'march', 'april', 'may', 'june', 'july', 'august', 'september', 'october', 'november', 'december',
                  'monday', 'tuesday', 'wednesday', 'thursday', 'friday', 'saturday', 'sunday', 'today', 'tomorrow', 'christmas'})

    def unknown(value):
        return value.casefold() not in known and value.casefold().rstrip('s') not in known

    for reference in EMPLOYEE_REFERENCES:
        for candidate in reference.finditer(message):
            name = candidate.group(1).rstrip('.')
            if unknown(name):
                return name
    match = re.search(r'\b(?i:schedule|assign|roster|keep|is|was|can)\s+([A-Z][A-Za-zÀ-ÖØ-öø-ÿ\-]*(?:\s+(?i:and)\s+[A-Z][A-Za-zÀ-ÖØ-öø-ÿ\-]*)*)', message)
    if not match:
        match = re.search(r'\b(?:schedule|assign|roster|keep)\s+([A-Za-z][\w-]*\s+and\s+[A-Za-z][\w-]*)(?=\s|\W|$)', message, re.I)
    if not match:
        match = re.search(r'\b(?:schedule|assign|roster|keep)\s+([A-Za-z][\w-]*)(?=\s+(?:only|exclusively|cannot|can only|confirmed))|^\s*(?:please\s+)?(?:schedule|assign|roster)\s+([A-Za-z][\w-]*)', message, re.I)
    if not match:
        match = re.search(r'\b(?:can|could|would)\s+you\s+(?:schedule|assign|roster)\s+([A-Za-z][\w-]*)', message, re.I)
    if not match:
        return None
    name = next(group for group in match.groups() if group)
    return name if any(unknown(token) for token in name.split()) else None


def validate_intent(planner, q: Query, *, capabilities=PUBLISHED_CAPABILITIES, handled=(), uploaded=True, today=None, has_context=False) -> IntentValidation:
    requirements = []
    handled = set(handled)
    message = q.raw

    def add(category, value, state='supported', explanation=''):
        requirements.append(Requirement(category, str(value), state, explanation))

    def capability(key, value, unavailable, pending):
        state = capabilities.get(key, 'unavailable')
        if key in handled and state in {'review', 'supported'}:
            add(key, value)
        elif state == 'review' or state == 'supported':
            add(key, value, 'confirmation_required', pending)
        else:
            add(key, value, 'unsupported', unavailable)

    if BUSINESS_SWITCH.search(message):
        add('workspace', 'another workspace', 'confirmation_required', 'Select the requested workspace and its approved data before planning.')
    if business := _requested_business(message):
        configured_name = planner.config.get('business_type') or planner.config.get('business_name') or ''
        existing = _business_tags(str(configured_name) or planner.label)
        requested = _business_tags(business)
        if (existing and requested and existing == requested) or (configured_name and business.casefold() == str(configured_name).casefold()):
            add('business', business)
        else:
            current = (f'The current workspace is configured for {configured_name}.' if configured_name
                       else f'The current workspace uses {planner.label}.' if planner.label
                       else 'The current workspace has a different planning source.')
            add('business', business, 'confirmation_required', f'{current} Select or configure a workspace for {business} before I plan staffing there.')

    for location in QUALIFIED_LOCATION.finditer(message):
        known = {re.sub(r'[\s_-]+', '', value.casefold()) for value in planner.locations}
        requested_names = {re.sub(r'[\s_-]+', '', name.casefold()) for name in (location[1], location[1] + location[2])}
        if known.isdisjoint(requested_names):
            add('location', location[1], 'ambiguous', f'Unknown location {location[1]}. Choose a location in the current workspace.')
    if match := WAGE_SCOPE.search(message):
        value = match[1]
        normal = lambda name: re.sub(r'[\s_-]+', '', name.casefold()).rstrip('s')
        known = {normal(name) for name in (*planner.locations, *planner.roles)}
        reserved = {'all', 'each', 'every', 'today', 'tomorrow', 'next', 'last', 'this', 'christmas', 'thanksgiving', *WEEKDAYS, *SHORT_DAYS}
        first_word = value.casefold().split()[0]
        if normal(value) not in known and first_word not in reserved and first_word[:3] not in MONTHS:
            add('scope', value, 'ambiguous', f'Is {value} a location, role, or employee? Choose a supported scope before calculating wages.')
    if OTHER_HOLIDAY.search(message) and q.date is None:
        add('dates', 'holiday dates', 'ambiguous', 'Enter the holiday dates as an explicit date or date range.')

    history = history_mode(message)
    if history:
        parser_range = ISO_RANGE.search(message) is not None and q.problem and q.problem.startswith('Which single planning date')
        q = replace(q, intent='history', recognized=True, problem=None if parser_range else q.problem)
    if q.intent == 'history':
        if HISTORICAL_WAGES.search(message):
            add('operation', 'historical wages or staffing', 'unsupported',
                'The historical data supports observed demand. This workspace has no historical wage or staffing records available in chat.')
        window = resolve_history_window(planner, q, today=today)
        add('dates', f'{window.start} to {window.end}', 'missing' if window.problem else 'supported', window.problem or '')
    else:
        if len(set(re.findall(r'\b(?:next|this|previous|last|coming) calendar week\b', message.casefold()))) > 1:
            add('dates', 'multiple calendar weeks', 'contradictory', 'Which single calendar week should I use?')
        try:
            dated = forecast_date_window(planner, message, today=today)
        except (ValueError, OverflowError) as exc:
            dated = None
            add('dates', 'calendar dates', 'ambiguous', str(exc))
        if dated:
            start, end = dated
            period = f'{start} to {end}' if start != end else str(start)
            available_start = planner.plan_start.date()
            available_end = available_start + timedelta(days=27)
            if start > end or not (available_start <= start <= end <= available_end):
                add('dates', period, 'unsupported', f'The requested period {period} is outside the available planning window {available_start} to {available_end}.')
            else:
                parser_range = ISO_RANGE.search(message) is not None and q.problem and q.problem.startswith('Which single planning date')
                q = replace(q, date=str(start), days=(end - start).days + 1, explicit_time=True, recognized=True,
                            weekday=None, start_offset=None, problem=None if parser_range else q.problem)
                add('dates', period)
        elif q.explicit_time:
            if q.problem is None:
                start, days, window_problem = resolve_window(planner, q)
                add('dates', f'{start.date()} to {(start + timedelta(days=days - 1)).date()}',
                    'unsupported' if window_problem else 'supported', window_problem or '')

    if named := _named_scope(message, planner):
        capability('named_scheduling', named,
                   f'This planning mode calculates staffing by role. It cannot schedule named employees such as {named}.',
                   'Choose the approved roster, confirm the employee identities and review their availability before scheduling.')
    if EMPLOYEE_RULE.search(message):
        capability('employee_constraints', 'individual hours, availability or recurrence',
                   'This planning mode cannot enforce the requested employee rule or recurring availability.',
                   'Confirm the employee rule against the selected roster and planning period before scheduling.')
    if COMMITMENTS.search(message):
        capability('protected_named_commitments' if named else 'sequential_planning', 'protected assignments',
                   'This planning mode cannot revise a schedule while preserving the requested approved assignments.',
                   'Select the approved parent and confirm the commitments before calculating a revision.')
    elif SEQUENTIAL.search(message):
        capability('sequential_planning', 'schedule revision', 'This planning mode cannot perform a protected rolling revision.',
                   'Select the approved parent and review the scope before calculating a revision.')
    if BUDGET.search(message):
        capability('hard_budget', 'hard wage cap', 'This planner estimates wages and compares valid alternatives. It cannot enforce a labor budget as a hard constraint.',
                   'Confirm one wage cap, the dates it covers, and whether staffing shortages are allowed before calculating.')
    if SERVICE_TARGET.search(message):
        capability('queue_optimization', 'hard service or wait target',
                   'This planning mode cannot enforce that service target. A selected operational run can report configured queue metrics.',
                   'Confirm the operational model and service assumptions before calculating.')
    if RECURRING.search(message) and 'employee_constraints' not in handled:
        add('dates', 'recurring weekdays', 'unsupported', 'Specify a dated period. This chat can plan one supported period at a time.')
    if ATTACHMENT.search(message) and not uploaded:
        add('input', 'uploaded demand', 'missing', 'Upload and activate the spreadsheet as planning demand first.')
    if OUTSIDE.search(message):
        add('operation', 'out-of-scope task', 'unsupported', 'I can answer workforce-planning questions using the selected workspace and data.')
    if q.problem:
        state = 'contradictory' if 'different demand assumptions' in q.problem else 'ambiguous'
        add('scope', 'parsed scope or constraints', state, q.problem)
    explicit_locations = [location for location in planner.locations if any(
        re.search(r'(?<!\w)' + re.escape(variant) + r'(?!\w)', message, re.I)
        for variant in {location, location.replace('_', ' '), location.replace('_', '')}
    )]
    if len(explicit_locations) > 1:
        add('location', ', '.join(explicit_locations), 'ambiguous', 'Choose one location or explicitly request all locations.')
    elif q.location:
        add('location', q.location)
    explicit_roles = [role for role in planner.roles if re.search(r'(?<!\w)' + re.escape(role) + r's?(?!\w)', message, re.I)]
    if len(explicit_roles) > 1:
        add('role', ', '.join(explicit_roles), 'ambiguous', 'Choose one role or explicitly request all roles.')
    elif q.role:
        add('role', q.role)
        if has_context and explicit_roles and re.fullmatch(
                r'\s*(?:and|what about) (?:the )?' + re.escape(q.role) + r's?\s*[.?!]?\s*', message, re.I):
            q = replace(q, recognized=True)
    if any(item is not None for item in (q.demand_change_pct, q.units_per_worker, q.role_cap)):
        add('staffing_constraints', 'resolved scenario assumptions')
    if ACKNOWLEDGMENT.fullmatch(message):
        q = replace(q, intent='acknowledgment', recognized=True)
    if q.recognized or MULTIPLE_LOCATIONS.search(message):
        add('operation', q.intent)
    elif not any(item.explanation for item in requirements):
        add('operation', 'unresolved', 'ambiguous', 'Which planning question should I check: demand, staffing, wages, schedule, or coverage?')
    return IntentValidation(q, tuple(requirements))


def fixed_scope_problem(message: str) -> str | None:
    """Guard capabilities that a fixed operational preview cannot apply."""
    if BUSINESS_SWITCH.search(message) or _requested_business(message):
        return 'Select the requested workspace and business before using an operational preview.'
    if BUDGET.search(message) or SERVICE_TARGET.search(message):
        return 'This operational preview reports modeled wages and service. It cannot enforce a new hard wage or service target from chat.'
    if (EMPLOYEE_RULE.search(message) or COMMITMENTS.search(message) or SEQUENTIAL.search(message)
            or _named_scope(message, SimpleNamespace(locations=(), roles=('checkout', 'server')))):
        return 'This operational preview calculates role capacity. Use an appropriate workforce workflow for named assignments or revised commitments.'
    if OUTSIDE.search(message):
        return 'I can answer workforce-planning questions using the selected operational preview.'
    return None
