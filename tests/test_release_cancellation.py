"""Cancellation races, actual numerical worker termination and publication integrity."""
from hashlib import sha256
import json
from threading import Event
from concurrent.futures import ThreadPoolExecutor
from time import monotonic, sleep

from fastapi.testclient import TestClient
import numpy as np
import pytest

from backend.main import app, store, queued_job, submit_job, job_controls, runs, complete_job
from backend.persistence import LocalStore
from backend.session_access import digest
from examples.edelman_research_demo import approve_input, complete
from job_cancellation import ACTIVE_JOB, numerical_call


def protected(workspace):
    with store.transaction(write=False) as connection:
        rows=[]
        for table in ("workspaces", "configurations", "uploads", "datasets", "planning_runs"):
            for row in connection.execute(f"SELECT * FROM {table} WHERE {'id' if table == 'workspaces' else 'workspace_id'}=? ORDER BY rowid", (workspace,)):
                rows.append([value.hex() if isinstance(value,bytes) else value for value in row])
    return sha256(json.dumps(rows,sort_keys=True).encode()).hexdigest()


def terminal(client, identifier):
    deadline=monotonic()+20
    while monotonic()<deadline:
        response=client.get('/api/jobs/'+identifier)
        response.raise_for_status()
        job=response.json()
        if job['status'] not in {'queued','running','cancel_requested'}:
            return job
        sleep(.02)
    raise AssertionError('Job did not reach a terminal state.')


def test_queued_cancel_is_owned_idempotent_and_cannot_produce_results():
    with TestClient(app) as owner, TestClient(app) as stranger:
        workspace=owner.post('/api/workspaces',json={'name':'Synthetic cancellation'}).json()['id']
        identifier=queued_job(workspace)
        before=protected(workspace)
        assert stranger.post('/api/jobs/'+identifier+'/cancel',json={}).status_code==404
        for _ in range(2):
            assert owner.post('/api/jobs/'+identifier+'/cancel',json={}).json()['status']=='cancelled'
        assert owner.get('/api/jobs/'+identifier+'/results').status_code==409
        assert owner.get('/api/jobs/'+identifier+'/workbook').status_code==409
        assert protected(workspace)==before


def test_running_numerical_worker_is_terminated_by_cancel():
    with TestClient(app) as client:
        workspace=client.post('/api/workspaces',json={'name':'Synthetic numerical cancellation'}).json()['id']
        token=digest(client.cookies['wpa_session'])
        before=protected(workspace)

        def calculate(progress):
            from scipy.optimize import Bounds, LinearConstraint
            from scipy.sparse import coo_matrix
            progress(1,'Starting bounded numerical worker')
            # A deterministic bounded maximum independent set instance. Unlike
            # an unconstrained positive-cost model this remains busy after the
            # child's explicit dispatch acknowledgement and import completion.
            rng=np.random.default_rng(20261126)
            pairs=np.transpose(np.where(np.triu(rng.random((500,500))<.08,k=1)))
            row=np.repeat(np.arange(len(pairs)),2)
            matrix=coo_matrix((np.ones(len(row)),(row,pairs.ravel())),shape=(len(pairs),500)).tocsc()
            result=numerical_call('milp',(-np.ones(500),),{'integrality':np.ones(500),
                'bounds':Bounds(0,1),'constraints':LinearConstraint(matrix,-np.inf,1), 'options':{'time_limit':20}},None)
            return {'objective':float(result.fun)}

        identifier=submit_job(workspace,token,calculate)['id']
        until=monotonic()+10
        control=None
        while monotonic()<until:
            control=job_controls.controls.get(identifier)
            if control and control.worker and control.worker.started.is_set():
                break
            sleep(.005)
        assert control and control.worker
        assert control.worker.started.is_set()
        process=control.worker.process
        sleep(.2)
        assert process.is_alive()
        assert client.get('/api/jobs/'+identifier).json()['status']=='running'
        response=client.post('/api/jobs/'+identifier+'/cancel',json={})
        assert response.json()['status']=='cancel_requested'
        assert terminal(client,identifier)['status']=='cancelled'
        process.join(timeout=3)
        assert not process.is_alive()
        assert protected(workspace)==before


def test_cancel_wins_before_immutable_run_insert(monkeypatch):
    with TestClient(app) as client:
        workspace,input_id,_=approve_input(client)
        before=protected(workspace)
        reached,release=Event(),Event()
        original=runs.publish

        def paused(run,*args,**kwargs):
            reached.set()
            assert release.wait(20)
            return original(run,*args,**kwargs)

        monkeypatch.setattr(runs,'publish',paused)
        job=client.post('/api/jobs',json={'workspace_id':workspace,'planning_input_id':input_id}).json()
        try:
            assert reached.wait(20)
            assert client.post('/api/jobs/'+job['id']+'/cancel',json={}).json()['status']=='cancel_requested'
        finally:
            release.set()
        assert terminal(client,job['id'])['status']=='cancelled'
        assert protected(workspace)==before


def test_completed_job_wins_late_cancel_and_preserves_workbook():
    with TestClient(app) as client:
        workspace,input_id,_=approve_input(client)
        created=client.post('/api/jobs',json={'workspace_id':workspace,'planning_input_id':input_id})
        job=complete(client,created)
        assert job['status']=='completed',job
        before=protected(workspace)
        book=client.get('/api/jobs/'+job['id']+'/workbook').content
        assert client.post('/api/jobs/'+job['id']+'/cancel',json={}).json()['status']=='completed'
        assert client.get('/api/jobs/'+job['id']+'/workbook').content==book
        assert protected(workspace)==before


def test_total_job_timeout_is_distinct_and_leaves_no_plan(monkeypatch):
    from backend import job_control
    monkeypatch.setattr(job_control,'JOB_SECONDS',0)
    with TestClient(app) as client:
        workspace=client.post('/api/workspaces',json={'name':'Synthetic timeout'}).json()['id']
        before=protected(workspace)
        token=digest(client.cookies['wpa_session'])
        identifier=submit_job(workspace,token,lambda progress:{'unexpected':True})['id']
        assert terminal(client,identifier)['status']=='timed_out'
        assert protected(workspace)==before


def test_queued_cancellation_cannot_be_restarted_by_a_delayed_claim(monkeypatch):
    with TestClient(app) as client:
        workspace=client.post('/api/workspaces',json={'name':'Synthetic claim race'}).json()['id']
        identifier=queued_job(workspace)
        before=protected(workspace)
        reached,release=Event(),Event()
        called=[]
        original=job_controls.create

        def delayed(value):
            reached.set()
            assert release.wait(10)
            return original(value)

        monkeypatch.setattr(job_controls,'create',delayed)
        with ThreadPoolExecutor(1) as pool:
            future=pool.submit(complete_job,identifier,lambda progress:called.append(True) or {})
            assert reached.wait(10)
            assert client.post('/api/jobs/'+identifier+'/cancel',json={}).json()['status']=='cancelled'
            release.set()
            future.result(timeout=10)
        assert not called
        assert client.get('/api/jobs/'+identifier).json()['status']=='cancelled'
        assert protected(workspace)==before


def test_concurrent_repeated_cancellation_and_new_submission():
    with TestClient(app) as client:
        workspace=client.post('/api/workspaces',json={'name':'Synthetic repeated requests'}).json()['id']
        identifier=queued_job(workspace)
        before=protected(workspace)
        with ThreadPoolExecutor(4) as pool:
            statuses=list(pool.map(lambda _:client.post('/api/jobs/'+identifier+'/cancel',json={}).json()['status'], range(8)))
        assert statuses==['cancelled']*8
        fresh=queued_job(workspace)
        assert fresh!=identifier
        assert client.post('/api/jobs/'+fresh+'/cancel',json={}).json()['status']=='cancelled'
        assert protected(workspace)==before


def test_restart_terminalizes_pending_states_without_changing_completed_artifact(tmp_path):
    db=LocalStore(tmp_path/'restart'/'local.sqlite')
    with db.transaction() as connection:
        connection.execute("INSERT INTO workspaces(id,name,state) VALUES(?,?,?)",('synthetic','Synthetic restart','{}'))
    for state in ('queued','running','cancel_requested','completed'):
        db.put_item('synthetic','job',state,{'id':state,'workspace_id':'synthetic','status':state,'run_id':'stable'})
    db.interrupt_jobs()
    assert db.job('queued')['status']==db.job('running')['status']=='failed'
    assert db.job('cancel_requested')['status']=='cancelled'
    assert db.job('completed')=={'id':'completed','workspace_id':'synthetic','status':'completed','run_id':'stable'}


def test_workspace_deleted_during_job_cannot_be_recreated():
    with TestClient(app) as client:
        workspace=client.post('/api/workspaces',json={'name':'Synthetic deleted calculation'}).json()['id']
        reached,release=Event(),Event()

        def calculate(progress):
            reached.set()
            assert release.wait(10)
            return {'run_id':'must-not-appear'}

        identifier=submit_job(workspace,digest(client.cookies['wpa_session']),calculate)['id']
        assert reached.wait(10)
        control=job_controls.controls[identifier]
        assert client.delete('/api/workspaces/'+workspace).status_code==204
        assert control.cancel.is_set()
        release.set()
        until=monotonic()+10
        while identifier in job_controls.controls and monotonic()<until:
            sleep(.01)
        assert identifier not in job_controls.controls
        assert store.workspace(workspace) is None
        assert store.job(identifier) is None
        assert client.get('/api/jobs/'+identifier).status_code==404


def test_exception_after_committed_publication_preserves_completed_receipt(monkeypatch):
    with TestClient(app) as client:
        workspace,input_id,_=approve_input(client)
        original=runs.publish

        def publish_then_fail(run,*args,**kwargs):
            result=original(run,*args,**kwargs)
            raise ValueError('Synthetic post-publication exception')

        monkeypatch.setattr(runs,'publish',publish_then_fail)
        job=client.post('/api/jobs',json={'workspace_id':workspace,'planning_input_id':input_id}).json()
        saved=terminal(client,job['id'])
        assert saved['status']=='completed',saved
        assert store.job(job['id'])['run_id']
        assert client.get('/api/jobs/'+job['id']+'/workbook').status_code==200
        assert client.post('/api/jobs/'+job['id']+'/cancel',json={}).json()['status']=='completed'
