from datetime import date, datetime, timedelta, timezone

from fastapi import FastAPI
from fastapi.testclient import TestClient
import pandas as pd
import pytest

from backend.chat.agent import history_args, run_agent
from backend.chat.history_window import calendar_today, resolve_history_window
from backend.chat.intent_validation import PUBLISHED_CAPABILITIES, validate_intent
from backend.chat.parser import parse
from backend.chat.planner import Planner
from backend.chat.router import build_router
from examples.replay_grounded_chat import audit_fixture


@pytest.fixture
def planner():
    data, config = audit_fixture()
    data['bucket_start'] += pd.Timedelta(days=49)
    config['business_type'] = 'gym'
    config['timezone'] = 'America/Indiana/Indianapolis'
    return Planner(data, config, 'synthetic gym')


class Misdirects:
    local = True

    def __init__(self):
        self.requests = []

    def complete(self, system, transcript, tools):
        self.requests.append(transcript)
        return {'tool_calls': [{'name': 'staffing_plan', 'id': 'misdirect', 'args': {}}]}

    def describe(self):
        return {'provider': 'test', 'model': 'unsafe proposal', 'local': True}


def make_router(planner, model):
    app = FastAPI()
    app.include_router(build_router(lambda _: planner.demand, provider_factory=lambda: model))
    return TestClient(app)


def message(client, planner, text, conversation=None):
    response = client.post('/api/chat', json={'dataset_id': 'synthetic', 'config': planner.config,
                                               'message': text, 'conversation_id': conversation})
    response.raise_for_status()
    return response.json()


@pytest.mark.parametrize('text, category', [
    ('I run a bakery, plan staff for Christmas week', 'business'),
    ('Schedule Maria and John only on weekends', 'named_scheduling'),
    ('schedule maria', 'named_scheduling'),
    ('Could you schedule maria on weekends only?', 'named_scheduling'),
    ('What would Maria cost next week?', 'named_scheduling'),
    ('How much does Maria work next week?', 'named_scheduling'),
    ('How much does worker Maria cost next week?', 'named_scheduling'),
    ('Calculate wages for employee Maria next week.', 'named_scheduling'),
    ('Show John’s shifts Monday.', 'named_scheduling'),
    ('List shifts for Maria on Monday.', 'named_scheduling'),
    ('Friday wages for West', 'scope'),
    ('Plan staffing for Labor Day next week.', 'dates'),
    ("Use bakery demand to generate next week's staffing plan.", 'business'),
    ('Staff at the Paris warehouse and North next week.', 'location'),
    ('Schedule Astrid on Monday.', 'named_scheduling'),
    ('Generate a staffing plan enforcing no overtime.', 'employee_constraints'),
    ('Staff next week, but no one can work more than 8 hours a day.', 'employee_constraints'),
    ('Plan shifts and include unpaid breaks.', 'employee_constraints'),
    ('Switch to a different workspace and show its schedule.', 'workspace'),
    ('I run a bike repair shop, plan staff next week.', 'business'),
    ('Staff our gym during Thanksgiving.', 'dates'),
    ('Give me the forecast and plan staff under $2000.', 'hard_budget'),
    ('Staff next week so wait time is under 2 minutes.', 'queue_optimization'),
    ('Keep all approved shifts and revise the schedule.', 'sequential_planning'),
    ('Write a poem about our staffing plan.', 'operation'),
    ('Show labor cost at Paris.', 'scope'),
    ('Plan for Christmas week 2027.', 'dates'),
    ('Forecast demand for June 2030.', 'dates'),
    ('Forecast demand for June.', 'dates'),
    ('Find staffing with demand unchanged and demand up 20 percent.', 'scope'),
    ('Plan next calendar week and this calendar week.', 'dates'),
    ('Staff at north and south for tomorrow.', 'location'),
    ('How much did we spend last week?', 'operation'),
])
@pytest.mark.parametrize('model_connected', [False, True])
def test_unsupported_requests_do_not_produce_runs_even_with_a_model(planner, text, category, model_connected):
    model = Misdirects() if model_connected else None
    with make_router(planner, model) as client:
        intro = client.post('/api/chat/intro', json={'dataset_id': 'synthetic', 'config': planner.config}).json()
        assert intro['capabilities'] == PUBLISHED_CAPABILITIES
        result = message(client, planner, text)
    assert result['run_id'] is None and result['download_url'] is None
    assert result['facts'] == [] and result['blocks'] == []
    assert not result['intent_validation']['ready']
    assert category in {item['category'] for item in result['intent_validation']['requirements'] if item['explanation']}
    if model:
        assert not model.requests


@pytest.mark.parametrize('weekday', range(7))
def test_history_chooses_last_complete_monday_sunday_for_every_cutoff(planner, weekday):
    latest = date(2026, 4, 20) + timedelta(days=weekday)
    planner.demand = planner.demand[planner.demand.bucket_start.dt.date <= latest]
    planner.history_end = pd.Timestamp(latest)
    query = parse('Last week', planner.locations, planner.roles)
    assessment = validate_intent(planner, query)
    assert assessment.problem is None
    history = history_args(planner, assessment.request)
    assert history['start_date'] == ('2026-04-20' if weekday == 6 else '2026-04-13')
    assert history['end_date'] == ('2026-04-26' if weekday == 6 else '2026-04-19')


def test_history_calendar_weeks_partial_and_observed_ranges_are_distinct(planner):
    planner.demand = planner.demand[planner.demand.bucket_start.dt.date != date(2026, 4, 23)]
    def window(text):
        return resolve_history_window(planner, parse(text, planner.locations, planner.roles), today=date(2026, 4, 22))

    assert window('last calendar week').end == date(2026, 4, 19)
    assert window('last complete historical week').problem
    assert window('latest seven observed days').start == date(2026, 4, 19)
    assert window('current partial week').start == date(2026, 4, 20)
    assert window('current partial week').end == date(2026, 4, 26)
    planner.config['closed_dates'] = ['2026-04-23']
    assert window('last complete historical week').problem is None
    assert window('observed demand from 2026-04-24 to 2026-04-26').start == date(2026, 4, 24)
    assert window('observed demand from 2026-04-26 to 2026-04-24').problem
    assert window('observed demand on 2026-02-29').problem


@pytest.mark.parametrize('end, start', [('2024-03-03', '2024-02-26'), ('2026-01-04', '2025-12-29')])
def test_historical_weeks_cover_leap_day_and_cross_year_boundaries(planner, end, start):
    delta = pd.Timestamp(end) - planner.history_end
    planner.demand['bucket_start'] += delta
    planner.history_end += delta
    query = parse('Last week', planner.locations, planner.roles)
    args = history_args(planner, query)
    assert (args['start_date'], args['end_date']) == (start, end)


def test_calendar_weeks_use_configured_timezone(planner, monkeypatch):
    class Clock(datetime):
        @classmethod
        def now(cls, tz=None):
            return datetime(2026, 4, 27, tzinfo=timezone.utc).astimezone(tz)

    monkeypatch.setattr('backend.chat.history_window.datetime', Clock)
    assert calendar_today(planner) == date(2026, 4, 26)
    query = parse('Last calendar week', planner.locations, planner.roles)
    assert resolve_history_window(planner, query).end == date(2026, 4, 19)
    planner.config['timezone'] = 'Asia/Tokyo'
    assert calendar_today(planner) == date(2026, 4, 27)
    assert resolve_history_window(planner, query).end == date(2026, 4, 26)


def test_last_week_and_location_followup_have_grounded_dates_and_language(planner):
    with make_router(planner, None) as client:
        result = message(client, planner, 'Last week')
        north = message(client, planner, 'What about north only?', result['conversation_id'])
    assert result['source_evidence']['selection'] == {'start': '2026-04-20', 'end': '2026-04-26',
                                                      'reference_date': '2026-04-26', 'mode': 'complete_week'}
    assert 'Observed demand across all locations' in result['reply']
    assert result['source_evidence']['value'] == 1400
    assert 'Observed demand at north' in north['reply']
    assert north['source_evidence']['scope']['period'] == '2026-04-20 to 2026-04-26'
    assert north['source_evidence']['value'] == 588


def test_ordinary_schedule_and_dated_future_range_still_execute_without_model(planner):
    with make_router(planner, None) as client:
        result = message(client, planner, 'Staff next week at north.')
        ranged = message(client, planner, 'How much will staffing cost from 2026-04-28 to 2026-04-30 at north?')
    assert result['run_id'] and result['download_url'] and result['scope']['location'] == 'north'
    assert ranged['scope'] == dict(start='2026-04-28', end='2026-04-30', days=3, location='north', role=None)


def test_invalid_model_scope_falls_back_to_an_independently_checked_scope(planner):
    class Wrong(Misdirects):
        def complete(self, system, transcript, tools):
            return {'tool_calls': [{'name': 'staffing_plan', 'id': 'misdirect', 'args': {'location': 'south'}}]}

    result = run_agent(Wrong(), planner, [], 'Staff next week at north.')
    assert result.scope['location'] == 'north'
    assert not result.model_routed


def test_literal_configured_role_and_location_followups_retain_the_supported_metric_and_dates(planner):
    with make_router(planner, None) as client:
        unresolved = message(client, planner, 'And the manager?')
        original = message(client, planner, 'How much does staffing cost on Monday at north?')
        south = message(client, planner, 'And at south?', original['conversation_id'])
        manager = message(client, planner, 'And the manager?', original['conversation_id'])
    assert unresolved['run_id'] is None
    assert original['scope']['location'] == 'north'
    assert south['scope']['location'] == manager['scope']['location'] == 'south'
    assert south['understood'] == manager['understood'] == ['labor_cost']
    assert south['scope']['start'] == manager['scope']['start'] == original['scope']['start']
    assert manager['scope']['role'] == 'manager'


def test_wrong_model_operation_gets_no_credit_for_the_rules_recovery(planner):
    class WrongOperation(Misdirects):
        def complete(self, system, transcript, tools):
            return {'tool_calls': [{'name': 'labor_cost', 'id': 'wrong', 'args': {'location': 'north'}}]}

    result = run_agent(WrongOperation(), planner, [], 'Staff next week at north.')
    assert result.scope['location'] == 'north'
    assert result.tools_used == ['staffing_plan']
    assert not result.model_routed


def test_named_month_uses_explicit_year_and_preserves_a_supported_day(planner):
    with make_router(planner, None) as client:
        future = message(client, planner, 'Forecast demand for June 2030.')
        ambiguous = message(client, planner, 'Forecast demand for June.')
        dated = message(client, planner, 'Forecast demand for May 3.')
    assert '2030-06-01 to 2030-06-30' in future['reply'] and future['run_id'] is None
    assert 'Which year should I use for June?' in ambiguous['reply'] and ambiguous['run_id'] is None
    assert dated['scope']['start'] == dated['scope']['end'] == '2026-05-03' and dated['run_id']
