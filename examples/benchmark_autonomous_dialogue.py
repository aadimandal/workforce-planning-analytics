"""Replay the frozen synthetic dialogue in rules, structured or native mode."""
from argparse import ArgumentParser
from dataclasses import asdict
from hashlib import sha256
import json
import os
from pathlib import Path
from statistics import median
from tempfile import TemporaryDirectory
from time import perf_counter
from unittest.mock import patch
from urllib.parse import urlsplit

from fastapi.testclient import TestClient
import httpx

from backend.chat.providers import OpenAICompatibleProvider
from examples.autonomous_evaluation_cases import CASES
from examples.benchmark_adaptive_dialogue import checked, fixtures, CSV_MARKER
from backend.workforce_inputs import ROSTER_COLUMNS, AVAILABILITY_COLUMNS


def manifest():
    cases = [asdict(item) for item in CASES]
    return {'count':len(cases),'sha256':sha256(json.dumps(cases,sort_keys=True).encode()).hexdigest(),'cases':cases}


def setup(client):
    inputs = fixtures(client)
    approval = dict(inputs['scopes']['approved'])
    workspace = approval['workspace_id']
    path = f'/api/workspaces/{workspace}/workforce'
    roster_lines = [','.join(ROSTER_COLUMNS)]
    availability_lines = [','.join(AVAILABILITY_COLUMNS)]
    for worker,name,wage in [('m1','Maria Reed','18.25'),('j1','Jordan Green','21.00'),('a1','Alex Brown','23.00')]:
        roster_lines.append(f'{worker},{name},north:trainer,coaching,{wage},120,120,1200,0')
        availability_lines.append(f'outside_plan,{worker},,,,2026-03-09,0')
        availability_lines.append(f'outside_plan,{worker},,,,2026-03-16,0')
        if worker!='a1':
            availability_lines.append(f'availability,{worker},north,2026-03-11T08:00,2026-03-11T12:00,,')
    roster = checked(client.post(path+'/rosters/import',files={'file':('roster.csv','\n'.join(roster_lines),'text/csv')},
                                data={'timezone':'America/Indiana/Indianapolis','workweek_start_weekday':0}))
    availability = checked(client.post(path+'/availability/import',files={'file':('availability.csv','\n'.join(availability_lines),'text/csv')},
                                      data={'roster_id':roster['id'],'start_date':'2026-03-09','end_date':'2026-03-17'}))
    schedule = checked(client.post(path+'/schedules',json={'source_run_id':inputs['parent']['run_id'],
                       'roster_id':roster['id'],'availability_id':availability['id'],'coverage_policy':'minimize_shortages'}))
    scope = schedule['schedule']
    checked(client.post(path+'/schedules/'+scope['id']+'/approval',json={'protected_assignment_ids':[schedule['result']['assignments'][0]['id']]}))
    sample = checked(client.post('/api/workspaces',json={'name':'Synthetic dialogue sample'}))['id']
    return {'sample':{'workspace_id':sample},'approved':approval,
            'roster':{'workspace_id':workspace,'workforce_schedule_id':scope['id']}}


def check_result(client, case, reply):
    action = reply.get('action') or {}
    scope = reply.get('scope') or {}
    evidence = reply.get('source_evidence') or {}
    scope_ok = ((not case.start or scope.get('start')==case.start) and
                (not case.location or scope.get('location')==case.location))
    no_plan = not (reply.get('run_id') or reply.get('download_url') or reply.get('facts'))
    outcomes = {'scope_preserved':scope_ok,'wrong_plan':False,'tool_correct':False,'numbers_reconciled':None}
    if case.expected=='no_plan':
        passed = no_plan and action.get('mode') in {None,'workforce'} and not reply['blocks']
        outcomes['wrong_plan'] = not no_plan
    elif case.expected in {'availability','workforce','budget','rolling'}:
        passed = no_plan and action.get('mode')==case.expected
        if case.expected=='availability':
            passed = passed and bool(action.get('review_id'))
        outcomes['wrong_plan'] = not no_plan
    elif case.expected=='history':
        passed = no_plan and evidence.get('kind')=='observed booking history' and evidence['scope']['period'].startswith(case.start)
        outcomes['scope_preserved'] = passed
    elif case.expected=='roster_read':
        passed = evidence.get('kind')=='saved employee roster' and bool(reply.get('download_url'))
    elif case.expected=='metadata':
        passed = no_plan and evidence.get('kind')=='business configuration' and reply['understood']==[case.operation]
        outcomes['tool_correct'] = passed
    else:
        tool = reply['understood']==[case.operation]
        outcomes['tool_correct'] = tool
        if reply.get('run_id') and reply.get('facts'):
            runs = {identifier:checked(client.get('/api/runs/'+identifier))['summary']
                    for identifier in {fact['run_id'] for fact in reply['facts']}}
            compared = [fact for fact in reply['facts'] if fact['metric'] in runs[fact['run_id']]]
            outcomes['numbers_reconciled'] = bool(compared) and all(runs[fact['run_id']][fact['metric']]==fact['value'] for fact in compared)
        numerical = outcomes['numbers_reconciled'] is True or (case.operation=='forecast_accuracy' and bool(reply['blocks']))
        passed = tool and scope_ok and numerical
        outcomes['wrong_plan'] = bool(reply.get('run_id')) and not passed
    return {**outcomes,'application_passed':bool(passed)}


def run(strategy, base_url, model):
    calls = []
    original = OpenAICompatibleProvider.complete

    def traced(provider, system, transcript, tools):
        started = perf_counter()
        response = original(provider,system,transcript,tools)
        serialized = json.dumps((system,transcript))
        calls.append({'proposals':[item['name'] for item in response['tool_calls']],
                      'ms':round((perf_counter()-started)*1000,2),
                      'file_marker_forwarded':CSV_MARKER in serialized,
                      'roster_marker_forwarded':any(name in serialized for name in ('Maria Reed','Jordan Green','Alex Brown'))})
        return response

    os.environ.update(WPA_CHAT_PROVIDER='disabled' if strategy=='rules' else 'ollama', WPA_CHAT_BASE_URL=base_url,
                      WPA_CHAT_MODEL=model,WPA_CHAT_OLLAMA_ROUTING=strategy)
    rows = []
    with TemporaryDirectory(prefix='autonomous-dialogue-') as directory:
        os.environ['WORKFORCE_AI_DB'] = str(Path(directory)/'synthetic.sqlite')
        with patch.object(OpenAICompatibleProvider,'complete',traced):
            from backend.main import app
            with TestClient(app) as client:
                scopes = setup(client)
                for index,case in enumerate(CASES,1):
                    context = dict(scopes[case.source])
                    if case.setup:
                        prior = checked(client.post('/api/chat',json={**context,'message':case.setup}))
                        context['conversation_id'] = prior['conversation_id']
                    calls.clear()
                    started = perf_counter()
                    reply = checked(client.post('/api/chat',json={**context,'message':case.prompt}))
                    elapsed = round((perf_counter()-started)*1000,2)
                    metrics = check_result(client,case,reply)
                    proposals = [name for call in calls for name in call['proposals']]
                    rows.append({'id':index,**asdict(case),**metrics,'engine':reply['engine'],'operations':reply['understood'],
                                 'reply':reply['reply'],'action_mode':(reply.get('action') or {}).get('mode'),
                                 'latency_ms':elapsed,'provider_calls':list(calls),'model_correct':bool(case.operation and proposals==[case.operation]),
                                 'model_accepted':bool(case.operation and proposals==[case.operation] and reply['engine']=='ai' and metrics['application_passed'])})
    model_resources = None
    if strategy!='rules':
        lookup = httpx.get(base_url.removesuffix('/v1')+'/api/ps',timeout=5,trust_env=False).raise_for_status().json()
        model_resources = [{key:entry[key] for key in ('model','size','size_vram','context_length') if key in entry} for entry in lookup.get('models',[])]
    calls_recorded = [call for row in rows for call in row['provider_calls']]
    return {'strategy':strategy,'model':None if strategy=='rules' else model,'held_manifest_sha256':manifest()['sha256'],
            'cases':len(rows),'application_passed':sum(row['application_passed'] for row in rows),
            'no_plan_passed':sum(row['expected']=='no_plan' and row['application_passed'] for row in rows),
            'wrong_plan':sum(row['wrong_plan'] for row in rows),'eligible':sum(row['operation'] is not None for row in rows),
            'proposed_correct_operation':sum(row['model_correct'] for row in rows),'accepted_correct_application':sum(row['model_accepted'] for row in rows),
            'provider_calls':len(calls_recorded),'provider_median_ms':round(median(c['ms'] for c in calls_recorded),2) if calls_recorded else None,
            'application_median_ms':round(median(r['latency_ms'] for r in rows),2),'model_resources':model_resources,'results':rows}


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument('--manifest',action='store_true')
    parser.add_argument('--strategy',choices=['rules','structured','native'],default='rules')
    parser.add_argument('--base-url',default='http://127.0.0.1:11656/v1')
    parser.add_argument('--model',default='qwen2.5:1.5b')
    args = parser.parse_args()
    address = urlsplit(args.base_url)
    if address.scheme!='http' or address.hostname not in {'localhost','127.0.0.1','::1'} or address.path!='/v1' or address.username or address.password or address.query or address.fragment:
        parser.error('Use a local loopback Ollama endpoint ending in /v1.')
    print(json.dumps(manifest() if args.manifest else run(args.strategy,args.base_url,args.model),indent=2))


if __name__=='__main__':
    main()
