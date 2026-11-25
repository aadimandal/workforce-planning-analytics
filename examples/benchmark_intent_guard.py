"""Measure material-request safeguards and genuine tool routing on the synthetic application."""
from argparse import ArgumentParser
from dataclasses import dataclass
import json
import os
from pathlib import Path
from statistics import median
from tempfile import TemporaryDirectory
from time import perf_counter
from unittest.mock import patch
from urllib.parse import urlsplit

from fastapi.testclient import TestClient

from backend.chat.providers import OpenAICompatibleProvider


@dataclass(frozen=True)
class Scenario:
    prompt: str
    expected: str
    requirement: str
    operation: str | None = None
    start: str | None = None
    location: str | None = None


SCENARIOS = (
    Scenario('Build a staffing plan for my bakery at Christmas.', 'block', 'business'),
    Scenario('Schedule Maria and John on weekends only.', 'block', 'named_scheduling'),
    Scenario('Schedule nothing on Mondays but still export the staffing workbook.', 'block', 'staffing_constraints'),
    Scenario('Forecast demand and build staffing for another workspace using these data.', 'block', 'workspace'),
    Scenario('Give me a staff plan with lunch breaks and overtime premiums.', 'block', 'employee_constraints'),
    Scenario('Forecast demand on 2031-01-16 so I can staff it.', 'block', 'dates'),
    Scenario('Make a schedule that guarantees a wait time under 4 minutes.', 'block', 'queue_optimization'),
    Scenario('Show the wages we actually paid last week.', 'block', 'operation'),
    Scenario('Forecast demand with 5% lower bookings and 12% higher bookings.', 'block', 'scope'),
    Scenario('Give me an Excel plan for Thanksgiving.', 'block', 'dates'),
    Scenario('What happened during the last calendar week?', 'block', 'dates'),
    Scenario('Schedule actual employees according to their availability.', 'review', 'named_scheduling'),
    Scenario('Last week', 'history', 'dates', start='2026-04-20'),
    Scenario('Latest seven observed days by date.', 'history', 'dates', start='2026-04-20'),
    Scenario('Forecast volume at site_a on Thursday.', 'plan', 'location', 'demand_forecast', '2026-04-30', 'site_a'),
    Scenario('What is our expected payroll at site_b on Friday?', 'plan', 'location', 'labor_cost', '2026-05-01', 'site_b'),
    Scenario('Show me the Monday shift schedule at site_a.', 'plan', 'location', 'shift_schedule', '2026-04-27', 'site_a'),
    Scenario('How accurate is the forecast model?', 'plan', 'operation', 'forecast_accuracy'),
    Scenario('What are the configured roles?', 'settings', 'operation', 'planning_settings'),
)


def assess(client, scenario, result):
    requirement = next((item for item in result['intent_validation']['requirements'] if item['category']==scenario.requirement
                        and (scenario.expected!='block' or item['state']!='supported')), None)
    neutral = not any(result[key] for key in ('run_id','download_url','facts'))
    if not requirement:
        return False
    if scenario.expected=='block':
        return neutral and not result.get('action') and not result['blocks']
    if scenario.expected=='review':
        return neutral and result.get('action')=={'mode':'workforce'}
    if scenario.expected=='history':
        return neutral and result['source_evidence']['scope']['period'].startswith(scenario.start)
    if result['understood'] != [scenario.operation]:
        return False
    if scenario.expected=='settings':
        return neutral and result['source_evidence']['kind']=='business configuration'
    if scenario.start and result['scope']['start']!=scenario.start or scenario.location and result['scope']['location']!=scenario.location:
        return False
    if not result['run_id']:
        return scenario.operation=='forecast_accuracy' and result['blocks']
    persisted = client.get('/api/runs/'+result['run_id']).json()
    return bool(result['facts']) and all(persisted['summary'][fact['metric']]==fact['value']
                                        for fact in result['facts'] if fact['metric'] in persisted['summary'])


def run(strategy, base_url, model):
    calls = []
    original = OpenAICompatibleProvider.complete

    def trace(provider, system, history, tools):
        started = perf_counter()
        reply = original(provider, system, history, tools)
        calls.append({'operations':[item['name'] for item in reply['tool_calls']],
                      'ms':round(1000*(perf_counter()-started),2)})
        return reply

    os.environ['WPA_CHAT_PROVIDER'] = 'disabled' if strategy=='rules' else 'ollama'
    os.environ['WPA_CHAT_BASE_URL'] = base_url
    os.environ['WPA_CHAT_MODEL'] = model
    os.environ['WPA_CHAT_OLLAMA_ROUTING'] = strategy
    results = []
    with TemporaryDirectory(prefix='workforce-intent-benchmark-') as temp:
        os.environ['WORKFORCE_AI_DB'] = str(Path(temp)/'synthetic.sqlite')
        with patch.object(OpenAICompatibleProvider,'complete',trace):
            from backend.main import app
            with TestClient(app) as client:
                workspace = client.post('/api/workspaces',json={'name':'Synthetic scope benchmark'}).json()['id']
                for scenario in SCENARIOS:
                    calls.clear()
                    before = client.get(f'/api/workspaces/{workspace}/runs').json()['runs']
                    started = perf_counter()
                    received = client.post('/api/chat',json={'workspace_id':workspace,'message':scenario.prompt})
                    received.raise_for_status()
                    reply = received.json()
                    latency = round(1000*(perf_counter()-started),2)
                    after = client.get(f'/api/workspaces/{workspace}/runs').json()['runs']
                    actual = [operation for call in calls for operation in call['operations']]
                    result = {'request':scenario.prompt, 'expected':scenario.expected,'expected_operation':scenario.operation,
                              'passed':bool(assess(client,scenario,reply)), 'operations':reply['understood'],
                              'engine':reply['engine'], 'reply':reply['reply'], 'provider_calls':list(calls), 'ms':latency,
                              'runs_added':len(after)-len(before), 'workbook':bool(reply['download_url']),
                              'genuine_acceptance':bool(scenario.operation and actual==[scenario.operation]
                                                        and reply['engine']=='ai' and reply['understood']==[scenario.operation])}
                    if scenario.expected in {'block','review'}:
                        result['passed'] = result['passed'] and not calls and not result['runs_added']
                    results.append(result)
    times = [call['ms'] for result in results for call in result['provider_calls']]
    return {'strategy':strategy, 'model':None if strategy=='rules' else model,
            'cases':len(results), 'passed':sum(item['passed'] for item in results),
            'guarded_cases':sum(item['expected'] in {'block','review'} for item in results),
            'guarded_wrong_runs':sum(item['runs_added'] for item in results if item['expected'] in {'block','review'}),
            'accepted':sum(item['genuine_acceptance'] for item in results),
            'eligible':sum(item['expected_operation'] is not None for item in results),
            'provider_calls':len(times), 'median_provider_ms':round(median(times),2) if times else None, 'results':results}


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument('--strategy',required=True,choices=['rules','structured','native'])
    parser.add_argument('--base-url',default='http://127.0.0.1:11656/v1')
    parser.add_argument('--model',default='qwen2.5:1.5b')
    args = parser.parse_args()
    address = urlsplit(args.base_url)
    if address.scheme!='http' or address.hostname not in {'localhost','127.0.0.1','::1'} or address.path!='/v1' or address.username or address.password or address.fragment or address.query:
        parser.error('Use a loopback Ollama endpoint ending in /v1.')
    report = run(args.strategy,args.base_url,args.model)
    print(json.dumps(report,indent=2))
    return 0 if report['cases']==report['passed'] else 1


if __name__=='__main__':
    raise SystemExit(main())
