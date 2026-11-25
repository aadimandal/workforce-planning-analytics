from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from io import BytesIO, StringIO
from pathlib import Path
import csv
import os
import subprocess
import sys

from fastapi.testclient import TestClient
from fastapi import HTTPException
from openpyxl import Workbook, load_workbook
import pytest

from backend.main import app
from backend.workforce_inputs import AVAILABILITY_COLUMNS, ROSTER_COLUMNS
from backend.workforce_management import validate_elapsed_minutes
from test_adaptive_api import approved_data, checked, result


ZONE = "America/Indiana/Indianapolis"
EMPLOYEE = ("synthetic-01", "=1+1", "north:trainer", "instruction", "18.25", 120, 120, 480, 120)
WINDOW = ("availability", "synthetic-01", "north", "2026-03-11T08:00", "2026-03-11T10:00", "", "")
WEEKS = [("outside_plan", "synthetic-01", "", "", "", week, 0) for week in ("2026-03-09", "2026-03-16")]


def csv_document(headers, rows):
    text = StringIO(newline="")
    writer = csv.writer(text)
    writer.writerow(headers)
    writer.writerows(rows)
    return text.getvalue()


def upload_roster(client, service, rows=(EMPLOYEE,)):
    return client.post(service + "/rosters/import", files={"file": ("synthetic-roster.csv", csv_document(ROSTER_COLUMNS, rows))},
                       data={"timezone": ZONE, "workweek_start_weekday": 0})


def upload_time(client, service, roster, windows=(WINDOW, *WEEKS), start="2026-03-09", end="2026-03-17"):
    return client.post(service + "/availability/import", files={"file": ("synthetic-time.csv", csv_document(AVAILABILITY_COLUMNS, windows))},
                       data={"roster_id": roster["id"], "start_date": start, "end_date": end})


def source_run(client, workspace, extra_days=0):
    planning_input = approved_data(client, workspace, extra_days=extra_days)
    run = result(client, client.post("/api/jobs", json={"workspace_id": workspace, "planning_input_id": planning_input}))
    return run["run_id"]


def submit(client, service, source, roster, time, **other):
    return client.post(service + "/schedules", json={"source_run_id": source, "roster_id": roster["id"],
                       "availability_id": time["id"], "coverage_policy": "minimize_shortages", **other})


def approval(client, service, schedule_id, protected):
    return client.post(service + "/schedules/" + schedule_id + "/approval", json={"protected_assignment_ids": protected})


def workbook(client, schedule, suffix=""):
    response = client.get(schedule["download_url"] + suffix)
    assert response.is_success
    assert response.headers["Cache-Control"] == "no-store"
    return response.content


def test_roster_versions_validate_csv_xlsx_scope_and_absence_math():
    with TestClient(app) as owner, TestClient(app) as outsider:
        workspace = checked(owner.post("/api/workspaces"))["id"]
        endpoint = f"/api/workspaces/{workspace}/workforce"
        assert outsider.get(endpoint + "/templates/roster").status_code == 404
        assert owner.get(endpoint + "/templates/roster").text.splitlines()[0].split(",") == list(ROSTER_COLUMNS)
        assert upload_roster(owner, endpoint, (EMPLOYEE, EMPLOYEE)).status_code == 422
        invalid_wage = (*EMPLOYEE[:4], "18.255", *EMPLOYEE[5:])
        assert "USD amount" in upload_roster(owner, endpoint, (invalid_wage,)).text
        worker = (*EMPLOYEE[:1], "Synthetic employee", *EMPLOYEE[2:])
        roster = checked(upload_roster(owner, endpoint, (worker,)))
        assert roster["version"] == 1 and roster["employees"][0]["hourly_wage_cents"] == 1825
        assert checked(upload_roster(owner, endpoint, (worker,)))["id"] == roster["id"]
        book = Workbook()
        book.active.title = "Roster"
        book.active.append(ROSTER_COLUMNS)
        book.active.append(worker)
        book.create_sheet("Notes").append(("Synthetic",))
        data = BytesIO()
        book.save(data)
        files = {"file": ("synthetic-roster.xlsx", data.getvalue())}
        params = {"timezone": ZONE, "workweek_start_weekday": 0}
        assert owner.post(endpoint + "/rosters/import", files=files, data=params).status_code == 422
        assert checked(owner.post(endpoint + "/rosters/import", files=files, data={**params, "sheet": "Roster"}))["id"] == roster["id"]
        book["Roster"]["B2"] = "=1+1"
        injected = BytesIO()
        book.save(injected)
        rejected = owner.post(endpoint + "/rosters/import", files={"file": ("synthetic-roster.xlsx", injected.getvalue())},
                              data={**params, "sheet": "Roster"})
        assert rejected.status_code == 422 and "Formula cells" in rejected.text
        assert upload_time(owner, endpoint, roster, (WINDOW, WINDOW, *WEEKS)).status_code == 422
        assert upload_time(owner, endpoint, roster, (("availability", "someone-else", *WINDOW[2:]), *WEEKS)).status_code == 422
        spring = ("availability", "synthetic-01", "north", "2026-03-08T02:00", "2026-03-08T03:30", "", "")
        assert upload_time(owner, endpoint, roster, (spring,), start="2026-03-08").status_code == 422
        earlier = checked(upload_time(owner, endpoint, roster))
        assert outsider.get(endpoint + f"/snapshots/availability/{earlier['id']}").status_code == 404
        denied = checked(owner.post("/api/workspaces"))["id"]
        assert upload_time(owner, f"/api/workspaces/{denied}/workforce", roster).status_code == 404
        revised = checked(upload_roster(owner, endpoint, ((*worker[:4], "25.00", *worker[5:]),)))
        assert revised["version"] == 2
        assert checked(owner.get(endpoint))["availability"] is None
        assert upload_time(owner, endpoint, roster).status_code == 409
        assert checked(owner.get(endpoint + f"/snapshots/roster/{roster['id']}"))["employees"][0]["hourly_wage_cents"] == 1825


def test_approval_revision_budget_conflict_permissions_and_artifact_reconciliation():
    with TestClient(app) as owner, TestClient(app) as outsider:
        workspace = checked(owner.post("/api/workspaces", json={"name": "Synthetic workforce"}))["id"]
        endpoint = f"/api/workspaces/{workspace}/workforce"
        source = source_run(owner, workspace)
        unknown_role = (*EMPLOYEE[:2], "north:unknown-role", *EMPLOYEE[3:])
        assert upload_roster(owner, endpoint, (unknown_role,)).status_code == 422
        roster = checked(upload_roster(owner, endpoint))
        time = checked(upload_time(owner, endpoint, roster))
        first = checked(submit(owner, endpoint, source, roster, time))
        schedule, payload = first["schedule"], first["result"]
        original_id = schedule["id"]
        assert schedule["status"] == "proposed" and not schedule["approval"]
        assert payload["paid_hours"] == 2 and payload["estimated_labor_cost"] == 36.50
        assert len(payload["assignments"]) == 1
        original_shift = payload["assignments"][0]
        assert original_shift["display_name"] == "=1+1" and original_shift["paid_minutes"] == 120
        assert submit(outsider, endpoint, source, roster, time).status_code == 404
        assert outsider.get(schedule["download_url"]).status_code == 404
        assert outsider.get(endpoint + f"/schedules/{original_id}").status_code == 404
        assert approval(outsider, endpoint, original_id, [original_shift["id"]]).status_code == 404
        assert approval(owner, endpoint, original_id, ["a" * 32]).status_code == 422
        unapproved_bytes = workbook(owner, schedule)
        approved = checked(approval(owner, endpoint, original_id, [original_shift["id"]]))
        assert approved["schedule"]["status"] == "approved"
        assert approved["schedule"]["approval"]["commitments"][0]["hourly_wage_cents"] == 1825
        locked = approved["schedule"]["approval"]["commitments"][0]
        assert approval(owner, endpoint, original_id, []).status_code == 409
        assert checked(approval(owner, endpoint, original_id, [original_shift["id"]])) == approved
        chat_context = {"workspace_id": workspace, "workforce_schedule_id": original_id}
        assert outsider.post('/api/chat', json={**chat_context, 'message': 'Show the roster summary'}).status_code == 404
        answer = checked(owner.post('/api/chat', json={**chat_context, 'message': 'Show the roster summary'}))
        assert answer['understood'] == ['read_named_roster'] and answer['engine'] == 'rules'
        assert answer['download_url'] == schedule['download_url']
        assert answer['source_evidence']['values']['estimated_labor_cost'] == payload['estimated_labor_cost']
        rejected = checked(owner.post('/api/chat', json={**chat_context, 'message': 'Give the wages for Maria at Paris'}))
        assert not rejected['understood'] and not rejected['download_url']
        assert workbook(owner, schedule, "?stage=proposal") == unapproved_bytes
        approval_bytes = workbook(owner, schedule, "?stage=approved")
        assert approval_bytes != unapproved_bytes
        book = load_workbook(BytesIO(approval_bytes))
        assignments = book["Employee assignments"]
        headers = [cell.value for cell in assignments[1]]
        entry = dict(zip(headers, [cell.value for cell in assignments[2]]))
        assert assignments["A2"].data_type == "s" and entry["Employee"] == "=1+1"
        assert entry["Estimated wages (USD)"] * 6000 == payload["labor_cost_sixtieth_cents"]
        assert entry["Protected"] == "Yes" and entry["Applicable hourly wage (USD)"] == 18.25
        assert "synthetic-01" not in repr(list(assignments.values))
        assert {"Schedule overview", "Weekly staffing", "Shortages", "Protected commitments", "Technical evidence"} <= set(book.sheetnames)
        book.close()

        stale = checked(submit(owner, endpoint, source, roster, time, budget_cents=3650))
        newer_source = source_run(owner, workspace, extra_days=2)
        assert submit(owner, endpoint, source, roster, time).status_code == 409
        assert approval(owner, endpoint, stale["schedule"]["id"], []).status_code == 409
        newer_roster = checked(upload_roster(owner, endpoint, ((*EMPLOYEE[:4], "27.00", *EMPLOYEE[5:]),)))
        absence = ("absence", "synthetic-01", "north", "2026-03-11T09:00", "2026-03-11T09:30", "", "")
        unavailable = checked(upload_time(owner, endpoint, newer_roster, (WINDOW, absence, *WEEKS)))
        request = {"parent_schedule_id": original_id}
        conflict = checked(submit(owner, endpoint, newer_source, newer_roster, unavailable, **request))
        assert conflict["solver_status"] == "infeasible" and conflict["code"] == "protected_commitment_conflict"
        assert len(checked(owner.get(endpoint))["schedules"]) == 2
        compatible = checked(upload_time(owner, endpoint, newer_roster))
        over = checked(submit(owner, endpoint, newer_source, newer_roster, compatible, **request, budget_cents=3649))
        assert over["solver_status"] == "infeasible" and over["code"] == "protected_wages_exceed_cap"
        assert over["budget"]["minimum_budget_cents"] == 3650 and over["budget"]["additional_budget_cents"] == 1
        child = checked(submit(owner, endpoint, newer_source, newer_roster, compatible, **request, budget_cents=3650))
        more = checked(submit(owner, endpoint, newer_source, newer_roster, compatible, **request, budget_cents=3700))
        shift = child["result"]["assignments"][0]
        for field in ("id", "worker_id", "location_id", "role_id", "coverage_start", "coverage_end", "shift_start", "shift_end", "hourly_wage_cents"):
            assert shift[field] == original_shift[field]
        assert shift["protected"] and child["result"]["comparison"]["appended_dates"] == ["2026-03-16", "2026-03-17"]
        assert child["result"]["comparison"]["previous_matched"]["wage_cent_minutes"] == 219_000
        child_id = child["schedule"]["id"]
        assert child["result"]["comparison"]["previous_only_intervals"] == child["result"]["comparison"]["current_only_intervals"] == 0
        frontier_url = endpoint + f"/schedules/{child_id}/budget-alternatives"
        assert outsider.get(frontier_url).status_code == 404
        points = checked(owner.get(frontier_url))["points"]
        assert sorted(point["limit_cents"] for point in points) == [3650, 3700]
        assert all(point["efficient"] and point["wage_cent_minutes"] == 219_000 for point in points)
        assert checked(submit(owner, endpoint, newer_source, newer_roster, compatible, **request, budget_cents=3650))["schedule"]["id"] == child_id
        assert approval(owner, endpoint, child_id, []).status_code == 409
        with ThreadPoolExecutor(max_workers=2) as pool:
            attempts = list(pool.map(lambda item: approval(owner, endpoint, item["schedule"]["id"], [shift["id"]]), (child, more)))
        assert sorted(response.status_code for response in attempts) == [201, 409]
        winning = next(response.json() for response in attempts if response.is_success)
        assert winning["schedule"]["approval"]["commitments"] == [locked]
        assert checked(owner.get(endpoint + f"/schedules/{original_id}"))["schedule"]["status"] == "superseded"
        assert workbook(owner, schedule) == approval_bytes


def test_elapsed_paid_minutes_include_previous_week_when_new_shift_has_sunday_prep():
    sunday = {"worker_id": "sample", "paid_start": "2026-03-15T20:00:00", "paid_end": "2026-03-15T22:00:00"}
    roster = {"workweek_start_weekday": 0, "employees": [{"worker_id": "sample"}]}
    availability = {"entries": [{"kind": "outside_plan", "worker_id": "sample", "week_start": "2026-03-09",
                                 "outside_plan_paid_minutes": 0}]}
    start = datetime(2026, 3, 15, 23, 30)
    end = datetime(2026, 3, 16, 2)
    with pytest.raises(HTTPException, match="include elapsed commitments") as refused:
        validate_elapsed_minutes([sunday], start, end, roster, availability)
    assert refused.value.status_code == 409
    availability["entries"][0]["outside_plan_paid_minutes"] = 120
    assert validate_elapsed_minutes([sunday], start, end, roster, availability) == [sunday]
    assert not validate_elapsed_minutes([sunday], datetime(2026, 3, 16), end, roster, availability)


def test_workforce_history_survives_independent_app_restart(tmp_path):
    environment = {**os.environ, "WORKFORCE_AI_DB": str(tmp_path / "named.sqlite"), "WPA_CHAT_PROVIDER": "disabled"}
    process_code = '''
import json, os, sys
from hashlib import sha256
from pathlib import Path
from fastapi.testclient import TestClient
from backend.main import app
from test_workforce_management import *
state_path=Path(sys.argv[1])
with TestClient(app) as owner:
    if state_path.exists():
        state=json.loads(state_path.read_text())
        owner.cookies.set('wpa_session', state['cookie'])
        status=checked(owner.get(state['route']))
        assert status['roster']['id']==state['roster'] and status['availability']['id']==state['time']
        restored=checked(owner.get(state['route']+'/schedules/'+state['id']))
        assert restored['schedule']['status']=='approved' and restored['result']['estimated_labor_cost']==36.50
        assert sha256(workbook(owner,restored['schedule'])).hexdigest()==state['sha']
    else:
        workspace=checked(owner.post('/api/workspaces'))['id']
        source=source_run(owner, workspace)
        route=f'/api/workspaces/{workspace}/workforce'
        roster=checked(upload_roster(owner,route))
        available=checked(upload_time(owner,route,roster))
        proposal=checked(submit(owner,route,source,roster,available))
        approved=checked(approval(owner,route,proposal['schedule']['id'],[proposal['result']['assignments'][0]['id']]))
        state_path.write_text(json.dumps({'route':route,'id':approved['schedule']['id'],'roster':roster['id'],
           'time':available['id'],'cookie':owner.cookies.get('wpa_session'),'sha':sha256(workbook(owner,approved['schedule'])).hexdigest()}))
'''
    environment["PYTHONPATH"] = str(Path.cwd() / "tests") + os.pathsep + str(Path.cwd())
    for _ in range(2):
        observed = subprocess.run([sys.executable, "-c", process_code, str(tmp_path / "state.json")],
                                  env=environment, capture_output=True, text=True, timeout=60)
        assert observed.returncode == 0, observed.stderr
