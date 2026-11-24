from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy

from fastapi.testclient import TestClient
import pytest

from backend.main import app
from backend.business_intake import planning_preview, propose


COFFEE = ('I run three coffee shops. We have managers, baristas and cashiers. '
          'I want to reduce labor costs but keep customer waiting times below five minutes.')


def business():
    client = TestClient(app)
    workspace = client.post('/api/workspaces').json()['id']
    return client, f'/api/workspaces/{workspace}/business'


def draft(client, path, message):
    response = client.post(path + '/proposals', json={'message': message})
    assert response.status_code == 201, response.text
    result = response.json()
    return result, path + '/proposals/' + result['id'] + '/confirm'


def test_business_requirements_and_clarifications():
    result = propose(COFFEE)
    fields = {(c.field, c.subject): c for c in result.changes}
    assert fields['location_count', ''].value == 3
    assert fields['wait_target', ''].value == 5
    assert fields['wait_target', ''].unit == 'minutes'
    assert fields['business_type', ''].value == 'coffee shop'
    assert {c.value for c in result.changes if c.field == 'role'} == {'manager', 'cashier', 'barista'}
    assert not result.issues and all(c.status == 'proposed' for c in result.changes)
    assert not any(c.field == 'hourly_cost' for c in result.changes)
    assert len(result.questions) == 2 and 'service durations' in ' '.join(result.questions)
    policy = propose('Only the downtown store opens on Sundays.').changes[0]
    assert policy.field == 'location_calendar' and 'opening times' in policy.support


@pytest.mark.parametrize('statement', [
    'Managers do not earn $30.', 'Set the minimum of baristas to -2.', 'At most 2.5 cashiers.',
    'Managers earn $25 per week.', 'Managers earn $25 if they work Sunday.',
    'Cashiers earn $21 or $23.', 'Plan for 900 days.', 'Never schedule an employee for more than eight hours.',
    'Minimum of managers is 2. Maximum of managers is 1.', 'Managers earn $20. Managers earn $24.',
])
def test_ambiguous_or_contradictory_policy_cannot_be_confirmed(statement):
    assert propose(statement).issues


def test_proposal_review_idempotency_scope_and_correction():
    client, path = business()
    old, accept = draft(client, path, 'Managers earn $20 per hour.')
    assert client.get(path).json()['revision'] == 0
    assert TestClient(app).post(accept).status_code == 404
    _, stale = draft(client, path, 'Managers earn $31 per hour.')
    result = client.post(accept).json()
    assert result['revision'] == 1 and result['requirements'][0]['status'] == 'confirmed'
    assert client.post(accept).json() == result
    assert client.post(stale).status_code == 409
    correction, accept2 = draft(client, path, 'Actually, managers earn $25.')
    assert correction['base_revision'] == 1
    assert client.post(accept2).json()['requirements'][0]['value'] == 25
    assert client.post(accept).status_code == 409
    _, bad = draft(client, path, 'Cashiers earn -$10.')
    assert client.post(bad).status_code == 422
    assert client.get(path).json()['revision'] == 2


def test_only_one_concurrent_proposal_can_replace_the_same_revision():
    client, path = business()
    proposals = [draft(client, path, f'Baristas earn ${n}.')[1] for n in (20, 24)]
    with ThreadPoolExecutor(max_workers=2) as pool:
        statuses = list(pool.map(lambda url: client.post(url).status_code, proposals))
    assert sorted(statuses) == [200, 409]


def test_planning_projection_reuses_solver_validation_and_source_roles():
    client, path = business()
    _, accept = draft(client, path, 'Baristas earn $20. Set the minimum of baristas to three. Maximum shift length is eight hours. Plan for one week. Cashiers earn $22. Keep wait under five minutes.')
    assert client.post(accept).json()['revision'] == 1
    config = client.get('/api/config/default').json()
    snapshot = deepcopy(config)
    result = client.post(path + '/planning-config', json={'revision': 1, 'config': config})
    assert result.status_code == 200, result.text
    preview = result.json()
    assert len(preview['applied']) == 4 and len(preview['excluded']) == 2
    role = next(r for r in preview['config']['roles'] if r['role_id'] == 'barista')
    assert role['hourly_cost'] == 20 and preview['config']['backtest_settings']['forecast_days'] == 7
    assert any(r.get('minimum_headcount') == 3 and r['role_id'] == 'barista' for r in preview['config']['coverage_rules'])
    assert client.get('/api/config/default').json() == snapshot
    assert client.post(path + '/planning-config', json={'revision': 2, 'config': config}).status_code == 409
    config['shift_constraints']['minimum_hours'] = 12
    assert client.post(path + '/planning-config', json={'revision': 1, 'config': config}).status_code == 422
    config = {'roles': [{'role_id': 'barista'}], 'coverage_rules': [], 'location_overrides': {'West': {'coverage_rules': []}}}
    with_override = planning_preview(config, propose('Set the minimum of baristas to three.').changes)
    assert not with_override['applied'] and with_override['excluded']


def test_operating_hours_paid_buffers_and_service_evidence():
    result = propose('We open weekdays from 07:30 to 18:00. Paid preparation before each shift takes 15 minutes. Paid cleanup after each shift takes 30 minutes. Each barista serves 20 customers per hour.')
    assert not result.issues
    hours = {r.subject: r.value for r in result.changes if r.field == 'operating_hours'}
    assert len(hours) == 5 and hours['monday'] == '07:30-18:00' and 'sunday' not in hours
    config = TestClient(app).get('/api/config/default').json()
    revised = planning_preview(config, result.changes)
    assert revised['config']['operating_hours']['3'] == '07:30-18:00'
    assert revised['config']['shift_constraints']['post_shift_buffer_minutes'] == 30
    assert 'calibration' in revised['excluded'][0] and len(revised['applied']) == 7
    assert propose('We open daily from 21:00 to 02:00.').issues
    assert propose('We open weekdays from 88:30 to 19:30.').issues
