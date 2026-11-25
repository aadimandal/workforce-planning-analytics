from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta
from io import BytesIO
import os
from pathlib import Path
import subprocess
import sys
from time import monotonic, sleep

import pandas as pd
from fastapi.testclient import TestClient
from openpyxl import load_workbook

from backend.chat.parser import parse
from backend.chat.adaptive import proposal_handoff
from backend.main import app
from examples.replay_grounded_chat import audit_fixture


def checked(response):
    assert response.is_success, response.text
    return response.json()


def approved_data(client, workspace, extra_days=0):
    frame, config = audit_fixture()
    config["backtest_settings"]["forecast_days"] = 7
    new = []
    for i in range(extra_days):
        day = datetime(2026, 3, 9, 8) + timedelta(days=i)
        for site, base in (("north", 6), ("south", 10)):
            new.extend((site, day + timedelta(minutes=30 * slot), base + (i % 7) + slot % 4) for slot in range(8))
    if new:
        frame = pd.concat([frame, pd.DataFrame(new, columns=frame.columns)], ignore_index=True)
    uploaded = checked(client.post("/api/datasets", params={"workspace_id": workspace},
                       files={"file": ("synthetic-demand.csv", frame.to_csv(index=False), "text/csv")}))
    route = f"/api/workspaces/{workspace}"
    active = checked(client.post(route + "/activate", json={"dataset_id": uploaded["id"], "config": config}))
    end = frame.bucket_start.max().date().isoformat()
    values = {"dataset_id": uploaded["id"], "dataset_revision": active["revision"],
              "configuration_version": active["config_version"], "timezone": "America/Indiana/Indianapolis",
              "demand_units": "bookings", "demand_definition": "Synthetic training bookings per interval",
              "observation_windows": [{"location_id": site, "start_date": "2026-01-12", "end_date": end}
                                      for site in ("north", "south")]}
    assessed = checked(client.post(route + "/planning-inputs/assess", json=values))
    assert assessed["ready"], assessed
    record = checked(client.post(route + "/planning-inputs", json={**values, "reviewed_fingerprint": assessed["fingerprint"]}))
    return record["id"]


def status(client, request):
    job = checked(request)
    end = monotonic() + 50
    while job["status"] in {"queued", "running"} and monotonic() < end:
        sleep(.05)
        job = checked(client.get(f"/api/jobs/{job['id']}"))
    return job


def result(client, request):
    job = status(client, request)
    assert job["status"] == "completed", job
    return checked(client.get(f"/api/jobs/{job['id']}/results"))


def test_replan_with_refreshed_observations_preserves_paid_shifts_and_parent_race():
    with TestClient(app) as owner, TestClient(app) as outsider:
        workspace = checked(owner.post("/api/workspaces", json={"name": "Synthetic adaptive training"}))["id"]
        initial_input = approved_data(owner, workspace)
        root = result(owner, owner.post("/api/jobs", json={"workspace_id": workspace, "planning_input_id": initial_input}))
        route = f"/api/workspaces/{workspace}/adaptive"
        parent_id = root["run_id"]
        initial_workbook = owner.get(root["download_url"]).content
        approval_url = route + f"/runs/{parent_id}/approval"
        assert outsider.post(approval_url, json={"protected_through": "2026-03-12"}).status_code == 404
        checked(owner.post(approval_url, json={"protected_through": "2026-03-12"}))
        live = approved_data(owner, workspace, 2)
        draft = {"planning_input_id": live, "parent_run_id": parent_id, "cadence_days": 7,
                 "coverage_policy": "allow_shortages",
                 "demand_adjustment": {"day": "2026-03-12", "percent": 100.0}}
        assert owner.post(route + "/proposals", json={**draft, "start_date":"2026-03-12", "horizon_days":6}).status_code == 409
        child = result(owner, owner.post(route + "/proposals", json=draft))
        assert child["run"]["parent_run_id"] == parent_id and child["run"]["planning_input"]["id"] == live
        assert child["run"]["adaptive"]["root_run_id"] == parent_id
        assert child["revision"]["protected_dates"] == ["2026-03-11", "2026-03-12"]
        assert child["revision"]["appended_dates"] == ["2026-03-16", "2026-03-17"]
        assert child["revision"]["elapsed_dates"] == ["2026-03-09", "2026-03-10"]
        protected = set(child["revision"]["protected_dates"])
        keys = ("location_id", "role_id", "coverage_start", "coverage_end", "shift_start", "shift_end",
                "headcount", "paid_hours", "active_hours", "estimated_labor_cost")
        def shifts(plan):
            return sorted(tuple(row[k] for k in keys) for row in plan["shifts"] if row["coverage_start"][:10] in protected)
        assert shifts(root) == shifts(child)
        assert child["revision"]["protected_shortage_worker_intervals"] > 0
        wage_delta = sum(row["wage_change"] for row in child["revision"]["matched_wage_rows"])
        assert abs(child["revision"]["comparison"]["matched"]["delta"]["modeled_wages"] - wage_delta) < 1e-9
        assert owner.get(root["download_url"]).content == initial_workbook
        with BytesIO(owner.get(child["download_url"]).content) as data:
            book = load_workbook(data, read_only=True)
            assert {"Baseline forecast", "Matched wages", "Shift changes", "Revision comparison"}.issubset(book.sheetnames)
            book.close()
        assert result(owner, owner.post(route + "/proposals", json=draft))["run_id"] == child["run_id"]
        other = result(owner, owner.post(route + "/proposals", json={**draft, "demand_adjustment":None}))
        with ThreadPoolExecutor(max_workers=2) as pool:
            responses = list(pool.map(lambda rid: owner.post(route + f"/runs/{rid}/approval",
                              json={"protected_through": "2026-03-12"}), (child["run_id"], other["run_id"])))
        assert sorted(r.status_code for r in responses) == [201, 409]

        read = checked(owner.post("/api/chat", json={"workspace_id": workspace, "adaptive_run_id": child["run_id"],
                                                     "message":"Compare this proposal with my original plan."}))
        assert read["run_id"] == child["run_id"] and read["facts"]
        assert [block["title"] for block in read["blocks"]] == ["Matched operating periods", "Appended operating periods"]
        review = checked(owner.post("/api/chat", json={"workspace_id": workspace, "adaptive_run_id": child["run_id"],
                                                        "message":"Bookings increased by 20% for Saturday."}))
        assert review["action"]["demand_adjustment"] == {"day":"2026-03-14", "percent":20.0}
        assert review["run_id"] is None and review["facts"] == []
        assert outsider.get(route + f"/runs/{child['run_id']}/approval").status_code == 404


def test_budget_proposals_return_proven_infeasibility_and_matched_frontier():
    with TestClient(app) as client:
        workspace = checked(client.post("/api/workspaces"))["id"]
        input_id = approved_data(client, workspace)
        route = f"/api/workspaces/{workspace}/adaptive"
        request = {"planning_input_id": input_id, "budget_cents": 0}
        infeasible = status(client, client.post(route + "/proposals", json=request))
        assert infeasible["status"] == "infeasible"
        assert infeasible["infeasibility"]["minimum_budget_cents"] == 445100
        assert client.get(f"/api/jobs/{infeasible['id']}/results").status_code == 409
        decision = {"workspace_id": workspace, "planning_input_id": input_id,
                    "message": "I cannot spend more than $4,000 next week."}
        reply = checked(client.post("/api/chat", json=decision))
        assert reply["action"]["budget_cents"] == 400000 and not reply["facts"]
        soft = {**request, "coverage_policy": "allow_shortages"}
        low = result(client, client.post(route + "/proposals", json=soft))
        upper = result(client, client.post(route + "/proposals", json={**soft, "budget_cents": 400000}))
        assert low["budget"]["total_wage_cent_minutes"] == 0
        assert upper["budget"]["total_wage_cent_minutes"] <= 60 * 400000
        assert upper["summary"]["weighted_shortage"] < low["summary"]["weighted_shortage"]
        frontier = checked(client.get(route + f"/runs/{upper['run_id']}/budget-frontier"))
        assert [point["run_id"] for point in frontier["points"]] == [low["run_id"], upper["run_id"]]
        assert all(point["efficient"] for point in frontier["points"])


def test_expected_payroll_selects_labor_cost_without_demand_summary():
    locations, roles = ["north", "south"], ["trainer", "manager"]
    payroll = parse("What is the expected payroll for all sites on Friday?", locations, roles)
    both = parse("Give me expected demand and payroll for all sites on Friday.", locations, roles)
    assert payroll.intent == "cost" and both.intent == "summary"


def test_budget_handoff_preserves_punctuation_and_blocks_ambiguous_or_malformed_amounts():
    assert proposal_handoff("I cannot spend more than $500.00.")[1]["budget_cents"] == 50000
    assert proposal_handoff("I cannot spend more than $5,000.")[1]["budget_cents"] == 500000
    for message in ("The hard budget might be $425.00 or $510.00.",
                    "I cannot spend more than $12.345.", "The hard budget is $5k."):
        reply, handoff = proposal_handoff(message)
        assert handoff is None and not reply.facts


def test_chat_budget_formulation_binds_solver_and_workbook():
    with TestClient(app) as client, TestClient(app) as outsider:
        workspace = checked(client.post("/api/workspaces"))["id"]
        planning_input_id = approved_data(client, workspace)
        context = {"workspace_id": workspace, "planning_input_id": planning_input_id}
        route = f"/api/workspaces/{workspace}/adaptive/proposals"
        for text in (
            "The hard budget is -$4,000.",
            "The hard budget is $4,000 and every shift must have a break.",
            "The hard budget is $4,000 but we must spend at least $4,500.",
            "The hard budget is $4,000 and require two cashiers every evening.",
            "The hard budget is $4,000 in Canadian dollars.",
            "The hard budget is $4,000 for today.",
            "The hard budget is $4,000 for tomorrow.",
            "I cannot spend more than $4,000 on this schedule.",
        ):
            blocked = checked(client.post("/api/chat", json={**context, "message": text}))
            assert not blocked.get("action") and not blocked["run_id"], blocked

        def compile_cap(statement):
            reply = checked(client.post("/api/chat", json={**context, "message": statement}))
            action = reply["action"]
            assert action["formulation"]["source"]["statement"] == statement
            assert action["formulation"]["requirements"][0]["confirmation"] == "required"
            assert reply["run_id"] is None
            return action["formulation_ref"]

        request = {"planning_input_id": planning_input_id, "budget_cents": 400000,
                   "formulation_ref": compile_cap("The hard budget is $4,000.")}
        assert outsider.post(route, json=request).status_code == 404
        assert client.post(route, json={**request, "budget_cents": 445100}).status_code == 422
        failure = status(client, client.post(route, json=request))["infeasibility"]
        assert failure["formulation_id"] == request["formulation_ref"]["formulation_id"]
        assert failure["minimum_budget_cents"] == 445100 and failure["additional_budget_cents"] == 45100
        assert failure["diagnosis"]["budget_increase_can_help"] is True

        revised = {**request, "budget_cents": 445100,
                   "formulation_ref": compile_cap("The hard budget is $4,451.")}
        plan = result(client, client.post(route, json=revised))
        trace = plan["run"]["formulation"]
        assert trace["id"] == revised["formulation_ref"]["formulation_id"]
        cap = trace["requirements"][0]
        assert cap["confirmation"] == "confirmed"
        assert cap["result"] == {"status": "satisfied", "actual_wage_cent_minutes": 26706000,
                                 "maximum_wage_cent_minutes": 26706000}
        assert plan["summary"]["uncovered_worker_slots"] == 0
        workbook = load_workbook(BytesIO(client.get(plan["download_url"]).content), read_only=True)
        try:
            assert list(workbook["Requirement trace"].values)[1][:2] == ("budget_cents", 445100)
        finally:
            workbook.close()


def test_budget_reference_keeps_exact_selected_schedule_scope():
    with TestClient(app) as client:
        workspace = checked(client.post("/api/workspaces"))["id"]
        input_id = approved_data(client, workspace)
        context = {"workspace_id": workspace, "planning_input_id": input_id}
        calculation = checked(client.post("/api/chat", json={**context,
                              "message": "Show staffing at the North site from 2026-03-11 through 2026-03-12."}))
        source = checked(client.get("/api/runs/" + calculation["run_id"]))
        assert (source["scope"]["start"], source["scope"]["days"], source["scope"]["location"]) == ("2026-03-11", 2, "north")
        reply = checked(client.post("/api/chat", json={**context, "run_id": source["run_id"],
                               "message": "We cannot spend more than $8,000 on this schedule."}))
        action = reply["action"]
        assert action["formulation"]["source"]["run_id"] == source["run_id"]
        assert (action["start_date"], action["horizon_days"], action["location"]) == ("2026-03-11", 2, "north")
        assert not reply["run_id"]
        changed = checked(client.post("/api/chat", json={**context, "run_id": source["run_id"],
                                 "message": "We cannot spend more than $8,000 on this schedule for Monday."}))
        assert not changed.get("action") and not changed["run_id"]


def test_replan_preserves_approved_hard_budget_and_coverage():
    with TestClient(app) as client:
        workspace = checked(client.post("/api/workspaces"))["id"]
        input_id = approved_data(client, workspace)
        route = f"/api/workspaces/{workspace}/adaptive"
        chosen = {"planning_input_id": input_id, "budget_cents": 500000}
        parent = result(client, client.post(route + "/proposals", json=chosen))
        checked(client.post(route + f"/runs/{parent['run_id']}/approval", json={"protected_through":"2026-03-09"}))
        replan = {"planning_input_id": input_id, "parent_run_id": parent["run_id"]}
        assert client.post(route + "/proposals", json={**replan, "coverage_policy":"allow_shortages"}).status_code == 422
        assert client.post(route + "/proposals", json={**replan, "horizon_days":5}).status_code == 422
        child = result(client, client.post(route + "/proposals", json=replan))
        assert child["budget"]["limit_cents"] == 500000
        assert child["budget"]["require_full_coverage"] is True
        assert child["revision"]["protected_dates"] == ["2026-03-09"]


def test_approval_lineage_and_workbook_survive_separate_server_processes(tmp_path):
    env = {**os.environ, "WORKFORCE_AI_DB":str(tmp_path / "restart.sqlite"), "WPA_CHAT_PROVIDER":"disabled"}
    cwd = Path(__file__).resolve().parents[1]
    before = """
from hashlib import sha256
import json, sys
sys.path.insert(0, 'tests')
from test_adaptive_api import TestClient, app, approved_data, checked, result
with TestClient(app) as client:
    workspace = checked(client.post('/api/workspaces'))['id']
    input_id = approved_data(client, workspace)
    base = result(client, client.post('/api/jobs',json={'workspace_id':workspace,'planning_input_id':input_id}))
    route = '/api/workspaces/' + workspace + '/adaptive'
    body = {'protected_through':'2026-03-10'}
    checked(client.post(route+'/runs/'+base['run_id']+'/approval',json=body))
    child = result(client,client.post(route+'/proposals',json={'parent_run_id':base['run_id'],'planning_input_id':input_id}))
    checked(client.post(route+'/runs/'+child['run_id']+'/approval',json=body))
    page = client.get(child['download_url'])
    page.raise_for_status()
    print(json.dumps({'session':client.cookies['wpa_session'],'route':route,'workspace':workspace,
          'run':child['run_id'],'root':base['run_id'],'input_id':input_id,'hash':sha256(page.content).hexdigest()}))
"""
    after = """
from hashlib import sha256
import json,sys
sys.path.insert(0, 'tests')
from test_adaptive_api import TestClient, app, checked, result
state = json.loads(sys.stdin.read())
with TestClient(app) as client:
    client.cookies.set('wpa_session',state['session'])
    runs = state['route']+'/runs/'
    approval = checked(client.get(runs+state['run']+'/approval'))
    assert approval['status']=='approved' and approval['current_run_id']==state['run']
    assert approval['approval']['root_run_id']==state['root']
    assert approval['approval']['protected_through']=='2026-03-10'
    workbook = client.get('/api/runs/'+state['run']+'/workbook')
    workbook.raise_for_status()
    assert sha256(workbook.content).hexdigest()==state['hash']
    evolved = result(client,client.post(state['route']+'/proposals',
             json={'parent_run_id':state['run'],'planning_input_id':state['input_id']}))
    assert evolved['run']['parent_run_id']==state['run'] and evolved['run']['adaptive']['root_run_id']==state['root']
    assert evolved['original_comparison']['matched']['delta']['modeled_wages']==0
"""
    old = subprocess.run([sys.executable,"-c",before],cwd=cwd,env=env,capture_output=True,timeout=40)
    assert old.returncode == 0, old.stderr.decode()
    new = subprocess.run([sys.executable,"-c",after],input=old.stdout,cwd=cwd,env=env,capture_output=True,timeout=40)
    assert new.returncode == 0, new.stderr.decode()
