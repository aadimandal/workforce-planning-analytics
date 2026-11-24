"""Reviewable natural-language setup with optimistic revisions and explicit solver scope."""
from __future__ import annotations

from copy import deepcopy
from math import isfinite
import re
from typing import Literal
from uuid import uuid4
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from fastapi import HTTPException, Request
from pydantic import BaseModel, Field

from backend.dataset_profile import install_files
from backend.session_access import actor

# The labels and units appear verbatim during review. Only selected fields can
# be translated into the basic planner after a separate configuration review.
BASIC_ROLE = 'Basic planner, matching role in a reviewed configuration'
REFERENCE = 'Business context only'
FIELDS = {
    'business_type': ('Business type', '', REFERENCE),
    'location_count': ('Locations', 'locations', REFERENCE),
    'operating_hours': ('Recurring opening window', 'local time', 'Basic calendar, subject to holiday closures and site overrides'),
    'pre_shift_buffer_minutes': ('Paid preparation before shift', 'minutes/shift', 'Basic anonymous role-shift planner'),
    'post_shift_buffer_minutes': ('Paid cleanup after shift', 'minutes/shift', 'Basic anonymous role-shift planner'),
    'service_rate': ('Observed service rate', 'customers/worker-hour', 'Service model calibration evidence; the basic solver needs a demand coverage rule'),
    'role': ('Employee role', '', REFERENCE),
    'location': ('Location', '', REFERENCE),
    'timezone': ('Local timezone', 'IANA zone', 'Data interpretation; confirm local timestamps before mapping'),
    'hourly_cost': ('Hourly wage', 'USD/paid hour', BASIC_ROLE),
    'minimum_headcount': ('Minimum coverage', 'workers per open interval', BASIC_ROLE),
    'maximum_headcount': ('Maximum staffing', 'workers per role per interval', BASIC_ROLE),
    'demand_units_per_worker': ('Demand coverage ratio', 'demand units/worker/interval', BASIC_ROLE),
    'maximum_hours': ('Maximum paid shift length', 'paid hours/shift', 'Basic anonymous role-shift planner'),
    'forecast_days': ('Planning horizon', 'days', 'Basic forecast and staffing planner'),
    'wait_target': ('Customer wait target', 'minutes', 'Operational queue scenario needs measured arrivals, service times and a specified wait metric'),
    'labor_budget': ('Labor budget', 'USD/week', 'Review against estimated wages; budget is not enforced by the basic optimizer'),
    'objective': ('Business objective', '', REFERENCE),
    'location_calendar': ('Location opening exception', '', 'Requires per-location calendar and exact opening times'),
    'demand_definition': ('Demand measure', '', 'Confirm the corresponding source column and observation coverage'),
    'individual_policy': ('Employee policy', '', 'Named employee assignments, breaks, eligibility and rest are unsupported by the basic planner'),
}
BUSINESSES = {'coffee shop': 'coffee shop', 'cafe': 'coffee shop', 'café': 'coffee shop', 'restaurant': 'restaurant',
              'retail store': 'retail store', 'warehouse': 'warehouse', 'call center': 'call center',
              'sports facility': 'sports facility', 'appointment clinic': 'appointment clinic', 'gym': 'gym', 'sports facilities': 'sports facility'}
WEEKDAYS = ('monday', 'tuesday', 'wednesday', 'thursday', 'friday', 'saturday', 'sunday')
NUMBERS = dict(zip('zero one two three four five six seven eight nine ten eleven twelve'.split(), range(13)))
NUMBER = r'(?:-?\d+(?:\.\d+)?|' + '|'.join(NUMBERS) + ')'
ROLE = r"[a-z][a-z '-]{0,45}?"


class Requirement(BaseModel):
    field: str
    subject: str = ''
    label: str
    value: str | float | int
    unit: str
    support: str
    status: Literal['proposed', 'confirmed'] = 'proposed'
    source: str


class Proposal(BaseModel):
    changes: list[Requirement]
    issues: list[str]
    questions: list[str]
    summary: str


class BusinessMessage(BaseModel):
    message: str = Field(min_length=1, max_length=3500, pattern=r'\S')


class ConfigPreview(BaseModel):
    revision: int = Field(ge=1)
    config: dict


def _number(value):
    return NUMBERS[value] if value in NUMBERS else float(value)


def _role(value):
    value = value.strip().lower()
    if value.endswith('ies'):
        return value[:-3] + 'y'
    return value[:-1] if value.endswith('s') and not value.endswith(('ss', 'us')) else value


def _make(key, value, source, subject=''):
    label, unit, support = FIELDS[key]
    return Requirement(field=key, subject=subject, label=label, value=value, unit=unit, support=support, source=source)


def _extract(clause):
    """Match whole, explicit clauses so conditional and negated statements cannot apply in part."""
    s = re.sub(r'^(?:actually|also|please)[, ]+', '', clause.strip(), flags=re.I).strip().lower()
    def match(expr):
        return re.fullmatch(expr, s)
    def make(key, value, role=''):
        return _make(key, value, clause, role)
    types = '|'.join(BUSINESSES)
    m = match(r'(?:i|we) (?:run|own|operate|manage|have) (?:a |an |(' + NUMBER + r') )?(' + types + r')(?:s|ies)?')
    if m:
        result = [make('business_type', BUSINESSES[m[2]])]
        if m[1] or re.search(r'\b(?:a|an)\b', s):
            result.append(make('location_count', _number(m[1]) if m[1] else 1))
        return result
    m = match(r'(?:we (?:have|employ)|(?:our |the )?roles (?:are|include)) (.+)')
    if m:
        names = [v.strip() for v in re.split(r',?\s+and\s+|\s*,\s*', m[1])]
        if all(re.fullmatch(ROLE, name) and len(name.split()) <= 3 for name in names) and not re.search(r'\b(?:no|not|a|an|one|two|three|four|five|zero|need|only|budget|labor|employees?|locations?|hours?|stores?|if|unless|are|earn|paid|for)\b', m[1]):
            return [make('role', _role(v), _role(v)) for v in names]
    m = match(r'(?:our |the )?locations (?:are|include) (.+)')
    if m:
        values = [v.strip() for v in re.split(r',?\s+and\s+|\s*,\s*', m[1])]
        if all(re.fullmatch(r"[\w][\w '-]{0,40}", v) for v in values):
            return [make('location', v, v) for v in values]
    m = re.fullmatch(r'(?:our |the )?time\s?zone (?:is )?([A-Za-z_]+(?:/[A-Za-z_+-]+){0,2})', clause, re.I)
    if m:
        try:
            return [make('timezone', ZoneInfo(m[1]).key)]
        except ZoneInfoNotFoundError as exc:
            raise ValueError('Provide an IANA timezone such as America/Indiana/Indianapolis.') from exc
    m = match(r'(' + ROLE + r') (?:earn|earns|make|makes|are paid|is paid) (?:usd\s*|\$)(' + NUMBER + r')(?: (?:an hour|per hour|hourly)|/h(?:r|our)?)?')
    if m and not re.search(r'\b(?:no|not|if|unless|except|and|or|only)\b', m[1]):
        return [make('hourly_cost', _number(m[2]), _role(m[1]))]
    m = match(r'(?:change |set )?(?:the )?(minimum|maximum)(?: number)? (?:of )?(' + ROLE + r') (?:to|is|at) (' + NUMBER + r')')
    if m:
        return [make(m[1] + '_headcount', _number(m[3]), _role(m[2]))]
    m = match(r'(?:we (?:need|allow) )?(at least|at most) (' + NUMBER + r') (' + ROLE + r')(?: per (?:open )?interval)?')
    if m:
        return [make('minimum_headcount' if m[1] == 'at least' else 'maximum_headcount', _number(m[2]), _role(m[3]))]
    m = match(r'(?:one|1) (' + ROLE + r') per (' + NUMBER + r') (?:orders|units|calls|items|customers) per (?:planning )?interval')
    if m:
        return [make('demand_units_per_worker', _number(m[2]), _role(m[1]))]
    m = match(r'(?:(?:maximum|max)(?: paid)? shift (?:length )?(?:is |of )?|(?:never schedule (?:an employee|anyone) for more than ))(' + NUMBER + r') hours(?: per (?:paid )?shift)?')
    if m:
        if 'employee' in s or 'anyone' in s:
            if not s.endswith('shift'):
                raise ValueError('Is this an hours limit per paid shift, day or week? The basic planner supports a maximum per paid shift.')
        return [make('maximum_hours', _number(m[1]))]
    m = match(r'(?:plan for |(?:the |our )?planning horizon (?:is |of )?)(' + NUMBER + r') (days?|weeks?)')
    if m:
        return [make('forecast_days', _number(m[1]) * (7 if m[2].startswith('week') else 1))]
    m = match(r'(?:i want to |we want to |our goal is to )?(?:reduce|lower|minimize|cut) (?:our )?labor costs?')
    if m:
        return [make('objective', 'Reduce labor costs')]
    m = match(r'(?:keep |maintain )?(?:customer )?(?:wait|waiting)(?: times?)? (?:under|below|less than) (' + NUMBER + r') minutes?')
    if m:
        return [make('wait_target', _number(m[1]))]
    m = match(r'(?:our |the )?(?:weekly labor budget (?:is |of )?\$('+NUMBER+r')|labor budget (?:is |of )?\$(' + NUMBER + r') (?:per week|weekly))')
    if m:
        return [make('labor_budget', _number(m[1] or m[2]))]
    if match(r'only the [a-z][a-z -]{0,38} (?:store|shop|site) opens? on (?:monday|tuesday|wednesday|thursday|friday|saturday|sunday)s?'):
        return [make('location_calendar', clause)]
    m = match(r'(?:we |our stores |our sites )?(?:are open|open) (every day|daily|weekdays|weekends|(?:' + '|'.join(WEEKDAYS) + r')s?) (?:from )?(\d{1,2}:\d{2}) (?:to|until) (\d{1,2}:\d{2})')
    if m:
        times = []
        for clock in (m[2], m[3]):
            hour, minute = (int(value) for value in clock.split(':'))
            if hour > 23 or minute > 59:
                raise ValueError('Use valid local opening and closing times in 24-hour HH:MM format.')
            times.append(f'{hour:02}:{minute:02}')
        if times[0] >= times[1]:
            raise ValueError('The basic daily calendar needs a closing time later on the same day.')
        if m[1] in {'every day', 'daily'}:
            days = WEEKDAYS
        elif m[1] == 'weekdays':
            days = WEEKDAYS[:5]
        elif m[1] == 'weekends':
            days = WEEKDAYS[5:]
        else:
            days = (m[1].rstrip('s'),)
        return [make('operating_hours', '-'.join(times), day) for day in days]
    m = match(r'paid (preparation before|cleanup after) (?:each |every )?shift (?:is|takes) (' + NUMBER + r') minutes?')
    if m:
        return [make('pre_shift_buffer_minutes' if m[1].startswith('preparation') else 'post_shift_buffer_minutes', _number(m[2]))]
    m = match(r'(?:one|a|each) (' + ROLE + r') (?:serves|handles) (' + NUMBER + r') customers per hour')
    if m:
        return [make('service_rate', _number(m[2]), _role(m[1]))]
    m = match(r'(?:we measure demand (?:in|as)|(?:our )?demand unit is) ([a-z][a-z -]{0,60})')
    if m:
        return [make('demand_definition', m[1])]
    if re.search(r'\b(?:breaks?|availability|eligible|skills?|overtime|employee schedule|rest period)\b', s):
        return [make('individual_policy', clause, s[:80])]
    return []


def _merge(base, changes):
    keyed = {(r.field, r.subject): r for r in base}
    keyed.update({(r.field, r.subject): r for r in changes})
    return list(keyed.values())


def _questions(requirements):
    fields = {(r.field, r.subject) for r in requirements}
    if not fields:
        return ['What kind of business do you run, and which roles need staffing?']
    questions = []
    roles = [r.subject for r in requirements if r.field == 'role']
    missing_wages = [role for role in roles if ('hourly_cost', role) not in fields]
    if missing_wages:
        questions.append('What hourly wage in USD should I use for ' + ', '.join(missing_wages) + '?')
    if ('wait_target', '') in fields:
        questions.append('Does your wait target apply to the mean or a percentile, and do you have observed arrival and service durations?')
    elif any(r.field == 'location_calendar' for r in requirements):
        questions.append('What are the exact opening and closing times for each affected site and weekday?')
    elif not roles and not any(r.field == 'hourly_cost' for r in requirements):
        questions.append('Which employee roles do you need to staff?')
    elif not any(r.field in {'minimum_headcount', 'demand_units_per_worker'} for r in requirements):
        questions.append('What minimum coverage or demand units per worker per planning interval should each role have?')
    elif ('demand_definition', '') not in fields:
        questions.append('What counts as one demand unit in your historical records?')
    return questions[:2]


def propose(message: str, confirmed_requirements=()) -> Proposal:
    base = [Requirement.model_validate(r) for r in confirmed_requirements]
    changes, issues, seen = [], [], {}
    clauses = re.split(r'(?<=[^\d])[.!?]\s*|[.!?](?=\s|$)|[;\n]+|\s+but\s+|\s+and\s+(?=keep\b)', message, flags=re.I)
    for clause in (s.strip(' .!?') for s in clauses if s.strip(' .!?')):
        try:
            extracted = _extract(clause)
        except ValueError as exc:
            issues.append(str(exc))
            continue
        if not extracted:
            issues.append(f'I could not encode “{clause[:150]}”. Restate this as a single business fact, role wage, coverage rule or planning horizon.')
        for item in extracted:
            if isinstance(item.value, (int, float)):
                integral = item.field in {'location_count', 'minimum_headcount', 'maximum_headcount', 'forecast_days', 'pre_shift_buffer_minutes', 'post_shift_buffer_minutes'}
                if (not isfinite(item.value) or item.value < 0 or item.field in {'location_count', 'maximum_hours', 'forecast_days', 'demand_units_per_worker', 'wait_target', 'service_rate'} and item.value == 0
                        or integral and not float(item.value).is_integer()):
                    issues.append(f'{item.label} needs a valid {"whole number" if integral else "amount"} in {item.unit}.')
                    continue
                if item.field == 'maximum_hours' and item.value > 24 or item.field == 'forecast_days' and item.value > 366:
                    issues.append(f'{item.label} exceeds the supported review range.')
                    continue
                if integral:
                    item.value = int(item.value)
            key = (item.field, item.subject)
            if key in seen and seen[key] != item.value:
                issues.append(f'The message gives conflicting values for {item.subject} {item.label.lower()}.')
            elif key not in seen:
                changes.append(item)
            seen[key] = item.value
    combined = _merge(base, changes)
    data = {(r.field, r.subject): r.value for r in combined}
    for item in combined:
        if item.field == 'minimum_headcount' and item.value > data.get(('maximum_headcount', item.subject), float('inf')):
            issues.append(f'The minimum staffing for {item.subject} exceeds its maximum.')
    questions = _questions(combined)
    summary = ('Review these proposed business requirements before saving.' if not issues else 'Clarification is needed before this proposal can be saved.')
    if changes:
        summary += ' Confirmation saves the business setup. Planning settings are reviewed separately.'
    return Proposal(changes=changes, issues=list(dict.fromkeys(issues)), questions=questions, summary=summary)


def planning_preview(config, requirements):
    """Propose edits to an existing role configuration without mutating the active one."""
    draft = deepcopy(config)
    roles = {r['role_id'].casefold(): r for r in draft.get('roles', [])}
    applied, excluded = [], []
    for req in requirements:
        key, role, value = req.field, req.subject, req.value
        title = f'{req.label} ({role})' if role else req.label
        if key == 'operating_hours':
            day = WEEKDAYS.index(role)
            if day in [int(d) for d in draft.get('closed_weekdays', [])] or any(
                    'operating_hours' in ov or 'closed_weekdays' in ov for ov in draft.get('location_overrides', {}).values()):
                excluded.append(f'{title}: review conflicting weekly closures or site calendars first.')
                continue
            draft['operating_hours'][str(day)] = value
        elif key in {'forecast_days', 'maximum_hours', 'pre_shift_buffer_minutes', 'post_shift_buffer_minutes'}:
            section = 'backtest_settings' if key == 'forecast_days' else 'shift_constraints'
            draft.setdefault(section, {})[key] = value
        elif key in {'hourly_cost', 'maximum_headcount', 'minimum_headcount', 'demand_units_per_worker'}:
            if draft.get('role_definitions') is not None:
                excluded.append(f'{title}: use the legacy role definitions editor.')
                continue
            if role not in roles or sum(r['role_id'].casefold() == role for r in draft['roles']) != 1:
                excluded.append(f'{title}: create or identify the matching role in the planning configuration.')
                continue
            if key in {'hourly_cost', 'maximum_headcount'}:
                roles[role][key] = value
            else:
                if any('coverage_rules' in ov for ov in draft.get('location_overrides', {}).values()):
                    excluded.append(f'{title}: review site-specific coverage overrides first.')
                    continue
                rule_type = 'static' if key == 'minimum_headcount' else 'ratio'
                matching = [r for r in draft['coverage_rules'] if r.get('role_id') == roles[role]['role_id'] and r.get('type') == rule_type]
                if len(matching) > 1:
                    excluded.append(f'{title}: multiple {rule_type} rules require individual review.')
                    continue
                if matching:
                    matching[0][key] = value
                else:
                    draft['coverage_rules'].append({'role_id': roles[role]['role_id'], 'type': rule_type, key: value})
        else:
            excluded.append(f'{title}: {req.support}.')
            continue
        applied.append(f'{title}: {value} {req.unit}')
    return {'config': draft, 'applied': applied, 'excluded': excluded}


def install_intake(app, access, store):
    install_files(app, access, store)
    domain = 'business-intake'

    def current(workspace_id):
        revision, records = store.config(workspace_id, domain)
        requirements = [Requirement.model_validate(r) for r in records or []]
        return {'revision': revision, 'requirements': [r.model_dump() for r in requirements], 'questions': _questions(requirements)}

    @app.get('/api/workspaces/{workspace_id}/business')
    def get_business(workspace_id: str, request: Request):
        access.require(actor(request), workspace_id)
        return current(workspace_id)

    @app.post('/api/workspaces/{workspace_id}/business/proposals', status_code=201)
    def proposal(workspace_id: str, payload: BusinessMessage, request: Request):
        access.require(actor(request), workspace_id)
        saved = current(workspace_id)
        draft = propose(payload.message, saved['requirements'])
        identifier = uuid4().hex
        body = {'id': identifier, 'base_revision': saved['revision'], **draft.model_dump()}
        with store.transaction():
            access.require(actor(request), workspace_id)
            store.put_item(workspace_id, 'intake-proposal', identifier, body)
        return body

    @app.post('/api/workspaces/{workspace_id}/business/proposals/{proposal_id}/confirm')
    def confirm(workspace_id: str, proposal_id: str, request: Request):
        access.require(actor(request), workspace_id)
        with store.transaction():
            saved = current(workspace_id)
            body = store.item(workspace_id, 'intake-proposal', proposal_id)
            if not body:
                raise HTTPException(404, 'Unknown business proposal in this workspace.')
            if 'confirmed_revision' in body:
                if saved['revision'] == body['confirmed_revision']:
                    return saved
                raise HTTPException(409, 'This confirmed proposal has been superseded. Review the current business setup.')
            if saved['revision'] != body['base_revision']:
                raise HTTPException(409, 'Business setup changed. Submit this correction against the current revision.')
            if body['issues'] or not body['changes']:
                raise HTTPException(422, 'Resolve the identified questions or contradictions and submit a new proposal.')
            changes = [Requirement.model_validate({**r, 'status': 'confirmed'}) for r in body['changes']]
            merged = _merge([Requirement.model_validate(r) for r in saved['requirements']], changes)
            body['confirmed_revision'] = store.save_config(workspace_id, domain, [r.model_dump() for r in merged])
            store.put_item(workspace_id, 'intake-proposal', proposal_id, body)
            return current(workspace_id)

    @app.post('/api/workspaces/{workspace_id}/business/planning-config')
    def preview(workspace_id: str, payload: ConfigPreview, request: Request):
        from backend.main import ConfigImport, inspect_config
        access.require(actor(request), workspace_id)
        saved = current(workspace_id)
        if payload.revision != saved['revision']:
            raise HTTPException(409, 'The business setup changed. Reload the setup before previewing.')
        inspect_config(ConfigImport(config=payload.config))
        candidate = planning_preview(payload.config, [Requirement.model_validate(r) for r in saved['requirements']])
        inspect_config(ConfigImport(config=candidate['config']))
        return {**candidate, 'revision': saved['revision']}
