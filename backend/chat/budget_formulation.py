"""Translate a bounded set of wage-cap requests into reviewable solver inputs."""
import re
from uuid import uuid4

from .adaptive import MONEY


PREFIX = re.compile(
    r"(?:please\s+)?(?:(?:i|we)\s+(?:cannot|can't|must not)\s+(?:spend|pay)\s+more than"
    r"|(?:the\s+|our\s+)?(?:(?:hard|maximum)\s+)?(?:(?:labor|labour|wage)\s+)?budget\s*(?:is|of|:)"
    r"|(?:use|set)\s+(?:a\s+)?hard (?:wage |labor )?budget of"
    r"|(?:spend|pay)\s+(?:no more than|at most))\s*",
    re.I,
)
TAIL = re.compile(
    r"(?:\s+on (?P<schedule>the|this) schedule)?"
    r"(?:\s+(?:for |on |from )?(?P<dates>"
    r"next week|"
    r"monday|tuesday|wednesday|thursday|friday|saturday|sunday|"
    r"\d{4}-\d{2}-\d{2}(?:\s+(?:to|through)\s+\d{4}-\d{2}-\d{2})?))?"
    r"(?:\s+(?:at|for|across) (?:the )?(?P<place>[\w -]+?)(?: location| site)?)?"
    r"(?:\s*[,;]?\s+and (?P<coverage>require full coverage|allow shortages))?[.!?]*",
    re.I,
)


def reviewed_budget(message, action, query, input_id, selected_schedule=None):
    """Reject residual language before handing an exact cap to the review form."""
    amount = MONEY.search(message)
    if amount is None or not PREFIX.fullmatch(message[:amount.start()]):
        return None
    match = TAIL.fullmatch(message[amount.end():])
    if match is None:
        return None
    place = match['place']
    if place and place.casefold() not in {'all locations', 'all sites'}:
        if query.location is None or place.casefold().replace(' ', '_') != query.location.casefold().replace(' ', '_'):
            return None
    if bool(match['dates']) != bool(query.explicit_time):
        return None
    if not place or place.casefold() in {'all locations', 'all sites'}:
        action.pop('location', None)
    data_source = {'kind': 'chat', 'statement': message}
    if match['schedule'] and selected_schedule:
        run = selected_schedule()
        scope = run['scope']
        normalized_scope = {'start_date': scope['start'], 'horizon_days': scope['days'], 'location': scope['location']}
        explicit = ['start_date', 'horizon_days'] if match['dates'] else []
        if place:
            explicit.append('location')
        if any(action.get(key) != normalized_scope[key] for key in explicit):
            return None
        action.update(normalized_scope)
        data_source['run_id'] = run['id']
    elif match['schedule'] and match['schedule'].casefold() == 'this':
        return None
    if match['coverage']:
        action['coverage_policy'] = ('require_full_coverage' if match['coverage'].casefold() == 'require full coverage'
                                     else 'allow_shortages')
    fields = {
        'budget_cents': ('USD cents', 'hard', 'staffing_optimizer.optimize paid-wage upper bound'),
        'start_date': ('local calendar date', 'hard', 'planning_runs.planning_scope interval selection'),
        'horizon_days': ('calendar days', 'hard', 'planning_runs.planning_scope interval selection'),
        'location': ('location ID', 'hard', 'planning_runs.forecast_scope location selection'),
        'coverage_policy': ('policy', 'hard', 'staffing_optimizer.optimize coverage bounds and shortage objective'),
    }
    bound = {key: action[key] for key in fields if key in action}
    if place and 'location' not in bound:
        bound['location'] = None
    return {
        'id': uuid4().hex, 'schema_version': 1, 'planning_input_id': input_id,
        'source': data_source,
        'model': {'decision_variables': 'integer headcounts per candidate role shift',
                  'objective': 'minimize direct paid wages after any explicitly authorized weighted shortages'},
        'requirements': [{'field': key, 'value': value, 'units': fields[key][0], 'classification': fields[key][1],
                          'implementation': fields[key][2], 'validation': 'supported',
                          'confirmation': 'required'} for key, value in bound.items()],
        'review_fields': [key for key in fields if key not in bound],
    }


def confirm_budget(trace, request, scope, policy):
    reviewed = {'budget_cents': policy['budget_cents'], 'start_date': scope['start'], 'horizon_days': scope['days'],
                'location': scope['location'], 'coverage_policy': policy['coverage_policy']}
    if (request.parent_run_id or request.demand_adjustment or trace['planning_input_id'] != request.planning_input_id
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
