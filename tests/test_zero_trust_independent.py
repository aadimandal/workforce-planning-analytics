"""Separate automated review: combined scope, publication and self-consistent faults."""
from copy import deepcopy
import json
import os
from pathlib import Path
import random
import subprocess
import sys

import pandas as pd
import pytest


BOOTSTRAP = r'''
import sys,json,hashlib,time
from threading import Event
sys.path.insert(0,'tests')
from zero_trust_pilot_probe import app,store,attest,seed,attempts
from backend.main import runs
from fastapi.testclient import TestClient

def protected(workspace):
    digest=hashlib.sha256()
    with store.transaction(write=False) as db:
        tables=[row[0] for row in db.execute("SELECT name FROM sqlite_schema WHERE type='table' ORDER BY name")
                if not row[0].startswith(('sqlite_','audit_'))]
        for table in tables:
            for row in db.execute(f'SELECT * FROM "{table}" ORDER BY rowid'):
                if table=='workspace_items' and row[1]=='job':
                    continue
                for value in row:
                    body=value if isinstance(value,bytes) else json.dumps(value,sort_keys=True).encode()
                    digest.update(len(body).to_bytes(8,'big'));digest.update(body)
    return digest.hexdigest()

def terminal(identifier):
    until=time.monotonic()+20
    while time.monotonic()<until:
        value=store.job(identifier)
        if value and value['status'] not in {'queued','running','cancel_requested'}:
            return value
        time.sleep(.01)
    raise AssertionError('Synthetic worker did not reach its bounded terminal state.')
'''


def run_profile_probe(tmp_path, code):
    root=Path(__file__).resolve().parents[1]
    environment={key:os.environ[key] for key in ('PATH','SYSTEMROOT','SystemRoot','TEMP','TMP','TMPDIR') if key in os.environ}
    environment.update(PYTHONPATH=str(root/'src'),WORKFORCE_AI_DB=str(tmp_path/'pilot.sqlite'),WPA_BUSINESS_PILOT='1',
        WPA_CHAT_PROVIDER='disabled',WPA_GEMINI_ENABLED='0',WPA_GEMINI_FREE_TIER_VERIFIED='0',
        OMP_NUM_THREADS='1',OPENBLAS_NUM_THREADS='1',PYTEST_DISABLE_PLUGIN_AUTOLOAD='1')
    result=subprocess.run([sys.executable,'-c',BOOTSTRAP+code+'\nassert not attempts\n'],cwd=root,env=environment,
                          capture_output=True,text=True,timeout=60)
    if result.returncode:
        (tmp_path/'synthetic-independent-diagnostic.log').write_text(result.stderr[-20000:],encoding='utf-8')
    assert result.returncode==0, f'Independent disposable scenario failed; synthetic diagnostics are retained at {tmp_path}.'
    return json.loads(result.stdout)


def test_conflicting_workspace_references_cannot_borrow_another_attestation(tmp_path):
    receipt=run_profile_probe(tmp_path,r'''
with TestClient(app) as client:
    a=client.post('/api/workspaces',json={'name':'Synthetic active'}).json()['id'];attest(client,a)
    b=client.post('/api/workspaces',json={'name':'Synthetic expired'}).json()['id'];attest(client,b)
    input_a,input_b=seed(client,a),seed(client,b)
    record=store.item(b,'pilot_attestation',b)
    store.put_item(b,'pilot_attestation',b,{**record,'valid_until':'2000-01-01T00:00:00+00:00'})
    baseline=protected(b)
    queries=[a,b,'c'*32,None]
    bodies=[(a,input_b),(b,input_b)]
    tested=0
    for query in queries:
        for workspace,source in bodies:
            suffix='?workspace_id='+query if query else ''
            response=client.post('/api/jobs'+suffix,json={'workspace_id':workspace,'planning_input_id':source})
            assert response.status_code in {400,403,404,409,422,428},response.status_code
            assert protected(b)==baseline
            tested+=1
    data_b=store.workspace(b)['active']
    response=client.get('/api/forecast/models',params={'workspace_id':a,'dataset_id':data_b})
    assert response.status_code in {400,403,404,409,428}
    assert protected(b)==baseline
    assert client.get('/api/forecast/models',params={'workspace_id':a,'dataset_id':store.workspace(a)['active']}).status_code==200
    print(json.dumps({'rejected_combinations':tested+1,'protected_state_unchanged':True}))
''')
    assert receipt=={'rejected_combinations':9,'protected_state_unchanged':True}


def test_attestation_expiry_at_publication_preserves_an_approved_parent(tmp_path):
    receipt=run_profile_probe(tmp_path,r'''
with TestClient(app) as client:
    workspace=client.post('/api/workspaces',json={'name':'Synthetic publication boundary'}).json()['id'];attest(client,workspace)
    source=seed(client,workspace)
    route='/api/workspaces/'+workspace+'/adaptive'
    response=client.post(route+'/proposals',json={'planning_input_id':source,'budget_cents':31500})
    assert response.status_code==202,response.text
    first=terminal(response.json()['id']);assert first['status']=='completed',first
    parent=first['run_id']
    approved=client.post(route+'/runs/'+parent+'/approval',json={})
    assert approved.status_code==201,approved.text
    reached,release=Event(),Event()
    original=runs.publish
    def paused(run,*args,**kwargs):
        reached.set()
        assert release.wait(15)
        return original(run,*args,**kwargs)
    runs.publish=paused
    try:
        response=client.post(route+'/proposals',json={'planning_input_id':source,'parent_run_id':parent,'budget_cents':32000})
        assert response.status_code==202,response.text
        identifier=response.json()['id']
        assert reached.wait(15)
        record=store.item(workspace,'pilot_attestation',workspace)
        store.put_item(workspace,'pilot_attestation',workspace,{**record,'valid_until':'2000-01-01T00:00:00+00:00'})
        before=protected(workspace)
    finally:
        release.set();runs.publish=original
    final=terminal(identifier)
    assert final['status'] in {'failed','timed_out','cancelled'},final
    assert protected(workspace)==before
    assert store.one('SELECT current_run_id FROM adaptive_heads WHERE root_run_id=?',(parent,))[0]==parent
    assert store.one('SELECT count(*) FROM adaptive_approvals WHERE workspace_id=?',(workspace,))[0]==1
    print(json.dumps({'rejected_before_commit':True,'approved_parent_preserved':True,'terminal_state':final['status']}))
''')
    assert receipt['rejected_before_commit'] and receipt['approved_parent_preserved']


def test_non_loopback_peer_cannot_borrow_a_loopback_host_header(tmp_path):
    receipt=run_profile_probe(tmp_path,r'''
before=protected(None)
rejected=0
for peer in ('198.51.100.17','192.0.2.44','2001:db8::17','not-a-peer-address'):
    with TestClient(app,base_url='http://127.0.0.1:8000',client=(peer,43123)) as client:
        response=client.post('/api/workspaces',json={'name':'Synthetic peer boundary'})
        assert response.status_code==403,response.status_code
    assert protected(None)==before
    rejected+=1
accepted=0
for peer in ('127.0.0.1','::1','::ffff:127.0.0.1'):
    with TestClient(app,base_url='http://127.0.0.1:8000',client=(peer,43123)) as client:
        assert client.get('/api/health').status_code==200
    assert protected(None)==before
    accepted+=1
print(json.dumps({'non_loopback_rejected':rejected,'loopback_forms_accepted':accepted,'protected_state_unchanged':True}))
''')
    assert receipt=={'non_loopback_rejected':4,'loopback_forms_accepted':3,'protected_state_unchanged':True}


def test_nested_ignored_json_cannot_hide_nonfinite_exponents(tmp_path):
    receipt=run_profile_probe(tmp_path,r'''
with TestClient(app) as client:
    # Even extras ignored by the endpoint must pass the central JSON boundary.
    for token in ('1e3','0e999','-1e-999'):
        response=client.post('/api/workspaces',content='{"name":"Synthetic finite control","ignored":{"nested":['+token+']}}',
                             headers={'Content-Type':'application/json'})
        assert response.status_code==200,response.status_code
    before=protected(None)
    count=store.one('SELECT count(*) FROM workspaces')[0]
    for token in ('1e999','-1e999','1.0e+309','-1.0E+309'):
        response=client.post('/api/workspaces',content='{"name":"Synthetic invalid exponent","ignored":{"nested":['+token+']}}',
                             headers={'Content-Type':'application/json'})
        assert response.status_code==400,response.status_code
        assert protected(None)==before
        assert store.one('SELECT count(*) FROM workspaces')[0]==count
    print(json.dumps({'finite_controls':3,'overflow_rejections':4,'protected_state_unchanged':True}))
''')
    assert receipt=={'finite_controls':3,'overflow_rejections':4,'protected_state_unchanged':True}


@pytest.mark.parametrize('seed',range(8))
def test_self_consistent_repriced_role_output_still_cannot_override_approved_rates(seed):
    from backend.decision_verification import DecisionMismatch
    from backend.role_verification import verify_role_plan
    from planning_engine.workflow import make_plan
    rng=random.Random(20261126+seed)
    rates=[9.99,17.39,22.01,119999.99]
    role_rates={f'role-{index}':rng.choice(rates) for index in range(1+rng.randrange(3))}
    config={'bucket_minutes':60,'operating_hours':{str(day):'08:00-10:00' for day in range(7)},
        'roles':[{'role_id':role,'hourly_cost':rate,'maximum_headcount':2} for role,rate in role_rates.items()],
        'coverage_rules':[{'role_id':role,'type':'static','minimum_headcount':1} for role in role_rates],
        'fixed_coverage_windows':[],'shift_constraints':{'minimum_hours':1,'maximum_hours':2,'start_increment_minutes':60}}
    forecast=pd.DataFrame([{'location_id':'synthetic','bucket_start':pd.Timestamp('2026-02-02T08:00')+pd.Timedelta(hours=i),'prediction':1.0} for i in range(2)])
    scope={'start':'2026-02-02','end':'2026-02-02','days':1,'location':None,'role':None}
    plan,_=make_plan(forecast,config,include_workbook=False)
    verify_role_plan(plan,forecast,config,scope,['synthetic'])
    invalid=deepcopy(plan)
    role=invalid['shifts'].iloc[0]['role_id']
    mask=invalid['shifts'].role_id.eq(role)
    replacement=role_rates[role]+rng.choice((.01,.17,1.25))
    invalid['shifts'].loc[mask,'hourly_cost']=replacement
    invalid['shifts'].loc[mask,'estimated_labor_cost']=invalid['shifts'].loc[mask,'paid_hours']*invalid['shifts'].loc[mask,'headcount']*replacement
    invalid['coverage'].loc[invalid['coverage'].role_id.eq(role),'hourly_cost']=replacement
    invalid['estimated_labor_cost']=float(invalid['shifts'].estimated_labor_cost.sum())
    # The returned rows, coverage policy columns and total now agree with one
    # another. Only comparison with the independent approved rate detects this.
    with pytest.raises(DecisionMismatch,match='approved wage rate'):
        verify_role_plan(invalid,forecast,config,scope,['synthetic'])


def test_closed_scope_cannot_erase_a_protected_paid_parent_assignment():
    from backend.decision_verification import DecisionMismatch
    from backend.planning_runs import empty_plan, records
    from backend.role_verification import verify_role_plan
    from backend.verification_receipts import bind_receipt
    from planning_engine.workflow import make_plan
    config={'bucket_minutes':60,'operating_hours':{str(day):'08:00-09:00' for day in range(7)},
        'roles':[{'role_id':'desk','hourly_cost':20,'maximum_headcount':1}],
        'coverage_rules':[{'role_id':'desk','type':'static','minimum_headcount':1}],
        'fixed_coverage_windows':[],'shift_constraints':{'minimum_hours':1,'maximum_hours':1,'start_increment_minutes':60}}
    forecast=pd.DataFrame([{'location_id':'synthetic','bucket_start':pd.Timestamp('2026-02-02T08:00'),'prediction':1.0}])
    scope={'start':'2026-02-02','end':'2026-02-02','days':1,'location':None,'role':None}
    prior,_=make_plan(forecast,config,include_workbook=False)
    metrics=verify_role_plan(prior,forecast,config,scope,['synthetic'])
    assert len(prior['shifts'])==1
    parent={'shifts':records(prior['shifts']),'forecast':records(forecast),'run':{}}
    parent['run']['decision_verification']=bind_receipt('role_capacity',parent,{},metrics)
    closed=deepcopy(config);closed['closed_dates']=[scope['start']]
    policy={'locations':['synthetic'],'coverage_policy':'require_full_coverage','budget_cents':None,
            'protected_days':1,'protected_through':scope['end']}
    with pytest.raises(DecisionMismatch):
        verify_role_plan(empty_plan(),forecast.iloc[:0],closed,scope,['synthetic'],policy=policy,parent=parent)
    valid=verify_role_plan(empty_plan(),forecast.iloc[:0],closed,scope,['synthetic'])
    assert valid['eligible_for_approval'] and valid['verified_wage_cent_minutes']==0
