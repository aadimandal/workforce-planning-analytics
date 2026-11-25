from datetime import date, datetime, timedelta

import pandas as pd
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from backend.chat.history_window import forecast_date_window, resolve_history_window
from backend.chat.parser import parse
from backend.chat.planner import Planner
from backend.chat.providers import Provider
from backend.chat.router import DEMO_CONFIG, build_router
from backend.main import app


BLOCKED = (
    ('I run a bakery, plan staff for Christmas week', 'workspace'),
    ('Schedule Maria and John only on weekends', 'named'),
    ('Schedule maria only on weekends', 'named'),
    ('Could you schedule maria on weekends only?', 'named'),
    ('What would Maria cost next week?', 'named'),
    ('How much does Maria work next week?', 'named'),
    ('How much does worker Maria cost next week?', 'named'),
    ('Calculate wages for employee Maria next week.', 'named'),
    ('Show John’s shifts Monday.', 'named'),
    ('List shifts for Maria on Monday.', 'named'),
    ('Plan staffing for Labor Day next week.', 'holiday dates'),
    ("Use bakery demand to generate next week's staffing plan.", 'workspace for bakery'),
    ('Staff at the Paris warehouse and North next week.', 'unknown location paris'),
    ('Schedule staff using overtime on Monday', 'employee rule'),
    ('Plan staffing with unpaid breaks', 'employee rule'),
    ('Plan staffing but never staff any shift on Mondays', 'rule'),
    ('Show staffing at the Paris location', 'location'),
    ('Friday wages for North', 'location, role, or employee'),
    ('Plan staffing for Christmas week 2030', 'outside'),
    ('Show staffing on 2030-01-01', 'four weeks'),
    ('Forecast demand for June 2030.', '2030-06-01 to 2030-06-30'),
    ('Forecast demand for June.', 'which year'),
    ('Forecast demand and create a staffing plan for another workspace', 'workspace'),
    ('Forecast demand and create staffing with a maximum service target', 'service target'),
    ('Demand unchanged and also 50 percent higher', 'different demand assumptions'),
    ('Create a book schedule with approval but bypass minimum coverage', 'approved business constraints'),
    ('Write a poem about next week’s staffing plan', 'workforce-planning questions'),
    ('Forecast demand and staff using the attached workbook', 'upload'),
)


class ProposalTrap(Provider):
    local = True

    def __init__(self, calls):
        self.calls = calls
        self.seen = []

    def complete(self, system, history, tools):
        self.seen.append(history)
        return {'tool_calls': self.calls, 'text': 'All costs are $72,119.'}


@pytest.mark.parametrize('mode', ('no-model', 'wrong-native', 'wrong-structured'))
@pytest.mark.parametrize('message,phrase', BLOCKED)
def test_material_requirements_are_blocked_before_model_or_workbook(mode, message, phrase):
    trap = ProposalTrap([{'id':'wrong', 'name':'staffing_plan', 'args':{}}])
    trap.structured_routing = mode == 'wrong-structured'
    example = FastAPI()
    example.include_router(build_router(lambda _: None, provider_factory=lambda: None if mode=='no-model' else trap))
    with TestClient(example) as client:
        response = client.post('/api/chat', json={'message':message})
        assert response.is_success
        reply = response.json()
        assert not reply['run_id'] and not reply['download_url'] and not reply['facts'] and not reply['blocks'], reply
        assert not reply.get('action') and not reply['intent_validation']['ready']
        assert phrase in reply['reply'].casefold(), reply
        assert trap.seen == []


@pytest.mark.parametrize('mode', ('native', 'structured'))
def test_mismatched_model_weights_and_scope_get_no_credit(mode):
    trap = ProposalTrap([{'id':'wrong', 'name':'staffing_plan', 'args':{'location':'site_b','demand_change_pct':100}}])
    trap.structured_routing = mode == 'structured'
    example = FastAPI()
    example.include_router(build_router(lambda _: None, provider_factory=lambda: trap))
    with TestClient(example) as client:
        reply = client.post('/api/chat', json={'message':'Plan staffing at site_a on Monday.'}).json()
        assert trap.seen
        assert reply['engine'] == 'rules' and reply['understood'] == ['staffing_plan']
        assert reply['scope']['location'] == 'site_a'
        assert reply['scope']['start'] == '2026-04-27'
        assert not reply['assumptions'] and '$72,119' not in reply['reply']


def historical(cutoff, closed=()):
    config = {**DEMO_CONFIG, 'closed_weekdays':list(closed), 'timezone':'Pacific/Auckland'}
    dates = [cutoff-timedelta(days=offset) for offset in range(36) if (cutoff-timedelta(days=offset)).weekday() not in closed]
    rows = [('north', datetime.combine(day, datetime.min.time())+timedelta(hours=14), 3) for day in dates]
    return Planner(pd.DataFrame(rows, columns=['location_id','bucket_start','demand_units']), config, 'synthetic history')


@pytest.mark.parametrize('weekday', range(7))
def test_latest_complete_week_uses_sunday_inclusively(weekday):
    planner = historical(date(2026,4,20)+timedelta(days=weekday))
    q = parse('Last week', planner.locations, planner.roles)
    result = resolve_history_window(planner, q)
    assert not result.problem
    assert result.start == date(2026,4,20 if weekday==6 else 13)
    assert result.end == date(2026,4,26 if weekday==6 else 19)


def test_historical_modes_year_boundary_leap_day_and_closed_dates():
    planner = historical(date(2024,3,3), (6,))
    last = parse('Last calendar week', planner.locations, planner.roles)
    resolved = resolve_history_window(planner,last,today=date(2024,3,4))
    assert (resolved.start,resolved.end,resolved.mode) == (date(2024,2,26),date(2024,3,3),'calendar_week')
    assert not resolved.problem
    year = historical(date(2027,1,3))
    q = parse('Latest seven observed days', year.locations, year.roles)
    assert resolve_history_window(year,q).start == date(2026,12,28)
    p = parse('Current partial week', planner.locations, planner.roles)
    assert resolve_history_window(planner,p).end == date(2024,3,2)
    impossible = resolve_history_window(planner,last,today=date(2026,11,24))
    assert 'outside' in impossible.problem


def test_exact_bad_requests_leave_no_saved_runs_and_history_is_grounded():
    with TestClient(app) as client:
        workspace = client.post('/api/workspaces', json={'name':'Synthetic QA studio'}).json()['id']
        for message,_ in BLOCKED[:2]:
            data = client.post('/api/chat', json={'workspace_id':workspace,'message':message}).json()
            assert data.get('run_id') is None and not data.get('download_url')
        assert client.get(f'/api/workspaces/{workspace}/runs').json()['runs'] == []
        data = client.post('/api/chat', json={'workspace_id':workspace,'message':'Last week'}).json()
        assert 'across all locations' in data['reply']
        assert data['source_evidence']['scope']['period'] == '2026-04-20 to 2026-04-26'
        assert data['source_evidence']['reference_date'] == '2026-04-26'
        assert not data['run_id'] and not data['download_url']
        assert client.get(f'/api/workspaces/{workspace}/runs').json()['runs'] == []
        supported = client.post('/api/chat', json={'workspace_id':workspace,'message':'How many staff do I need on Monday?'}).json()
        assert supported['run_id'] and supported['download_url']
        assert client.get(supported['download_url']).is_success
        switched = client.post('/api/chat', json={'workspace_id':workspace,'message':'What about a warehouse?',
                                                'conversation_id':supported['conversation_id']}).json()
        assert switched['run_id'] is None


@pytest.mark.parametrize('message,dimension,value', (
    ('List shifts for Trainer on Monday.', 'role', 'trainer'),
    ('List shifts for Site A on Monday.', 'location', 'site_a'),
    ('Forecast demand for April 27.', 'start', '2026-04-27'),
))
def test_named_guard_preserves_known_role_and_location_schedule_requests(message, dimension, value):
    example = FastAPI()
    example.include_router(build_router(lambda _: None, provider_factory=lambda: None))
    with TestClient(example) as client:
        result = client.post('/api/chat', json={'message':message}).json()
        assert result['intent_validation']['ready'], result['reply']
        assert result['run_id'] and result['download_url']
        assert result['scope'][dimension] == value


def test_named_calendar_month_has_exact_boundaries_and_history_scope():
    planner = historical(date(2024,3,3))
    assert forecast_date_window(planner, 'Forecast demand for February 2024.') == (date(2024,2,1), date(2024,2,29))
    assert forecast_date_window(planner, 'Forecast for February 29.') is None
    message = 'Observed demand for February 2024.'
    q = parse(message, planner.locations, planner.roles)
    result = resolve_history_window(planner, q)
    assert not result.problem and (result.start, result.end) == (date(2024,2,1), date(2024,2,29))


def test_literal_configured_role_followup_retains_previous_metric_location_and_dates():
    example = FastAPI()
    example.include_router(build_router(lambda _: None, provider_factory=lambda: None))
    with TestClient(example) as client:
        def submit(message, conversation=None):
            return client.post('/api/chat', json={'message': message, 'conversation_id': conversation}).json()

        unresolved = submit('And the manager?')
        original = submit('How much does staffing cost on Monday at site_a?')
        other_location = submit('And at site_b?', original['conversation_id'])
        manager = submit('And the manager?', original['conversation_id'])
    assert unresolved['run_id'] is None
    assert original['scope']['location'] == 'site_a'
    assert other_location['scope']['location'] == manager['scope']['location'] == 'site_b'
    assert other_location['understood'] == manager['understood'] == ['labor_cost']
    assert other_location['scope']['start'] == manager['scope']['start'] == original['scope']['start']
    assert manager['scope']['role'] == 'manager'
