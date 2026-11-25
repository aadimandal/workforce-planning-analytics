from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from io import BytesIO
import os
from pathlib import Path
import subprocess
import sys
from zoneinfo import ZoneInfo

from fastapi import HTTPException
from fastapi.testclient import TestClient
from openpyxl import load_workbook
import pytest

from backend.main import app
from backend.workforce_changes import AvailabilityChangeRequest, changed_entries, impact_of
from test_workforce_management import EMPLOYEE, WINDOW, WEEKS, approval, checked, source_run, submit, upload_roster, upload_time, workbook


MARIA = ("synthetic-01", "Maria Demo", *EMPLOYEE[2:])
BEN = ("synthetic-02", "Ben Demo", *EMPLOYEE[2:4], "27.00", *EMPLOYEE[5:])
BEN_THURSDAY = ("availability", "synthetic-02", "north", "2026-03-12T08:00", "2026-03-12T10:00", "", "")


def scenario(client, extra=BEN):
    workspace = checked(client.post("/api/workspaces", json={"name": "Synthetic repair"}))["id"]
    endpoint = f"/api/workspaces/{workspace}/workforce"
    source = source_run(client, workspace)
    roster = checked(upload_roster(client, endpoint, (MARIA, extra)))
    available = checked(upload_time(client, endpoint, roster, (WINDOW, BEN_THURSDAY, *WEEKS,
        *((kind, "synthetic-02", *fields) for kind, _, *fields in WEEKS))))
    proposal = checked(submit(client, endpoint, source, roster, available))
    assigned = {row["worker_id"]: row for row in proposal["result"]["assignments"]}
    assert set(assigned) == {"synthetic-01", "synthetic-02"}
    parent = checked(approval(client, endpoint, proposal["schedule"]["id"], [item["id"] for item in assigned.values()]))
    return endpoint, source, roster, available, parent, assigned


def absences(parent, **changes):
    return {"parent_schedule_id": parent["schedule"]["id"], "employee_name": "maria", "operation": "unavailable",
            "start": "2026-03-11T00:00", "end": "2026-03-12T00:00", **changes}


def confirm(owner, route, review):
    return owner.post(f"{route}/{review['id']}/approval", json={"reviewed_fingerprint": review["review_fingerprint"]})


def test_review_requires_identity_scope_confirmation_and_never_changes_parent():
    with TestClient(app) as owner, TestClient(app) as other:
        endpoint, _, roster, availability, parent, assigned = scenario(owner, extra=("synthetic-02", "Maria Example", *BEN[2:]))
        route = endpoint + "/availability-changes"
        draft = absences(parent)
        before = workbook(owner, parent["schedule"])
        assert other.post(route, json=draft).status_code == 404
        duplicate = owner.post(route, json=draft)
        assert duplicate.status_code == 422
        assert [row["worker_id"] for row in duplicate.json()["detail"]["candidates"]] == ["synthetic-01", "synthetic-02"]
        assert owner.post(route, json={**draft, "employee_name": "Unknown worker"}).json()["detail"]["code"] == "unknown_employee"
        fixed = {**draft, "employee_name": None, "worker_id": "synthetic-01"}
        assert owner.post(route, json={**fixed, "location_id": "south"}).json()["detail"]["code"] == "unknown_location"
        assert owner.post(route, json={**fixed, "start": "2026-03-08T00:00"}).json()["detail"]["code"] == "outside_review_window"
        assert owner.post(route, json={**fixed, "start": "2026-03-11T00:00Z"}).status_code == 422
        review = checked(owner.post(route, json=fixed))
        assert review["status"] == "proposed" and review["change"]["worker_id"] == "synthetic-01"
        assert review["roster_id"] == roster["id"] and review["availability_id"] == availability["id"]
        assert [row["id"] for row in review["impact"]["affected_assignments"]] == [assigned["synthetic-01"]["id"]]
        assert review["impact"]["protected_commitments"] == [next(row for row in parent["schedule"]["approval"]["commitments"]
                                                                   if row["worker_id"] == "synthetic-01")]
        assert review["impact"]["coverage_risk"] and review["impact"]["protected_wages_cent_minutes"] == 219_000
        assert review["impact"]["proposed_availability"] == [] and "entries" not in review
        retry = checked(owner.post(route, json=fixed))
        assert retry["id"] == review["id"]
        assert checked(owner.get(endpoint))["availability"]["id"] == availability["id"]
        assert other.get(f"{route}/{review['id']}").status_code == 404
        assert confirm(other, route, review).status_code == 404
        assert owner.post(f"{route}/{review['id']}/approval", json={"reviewed_fingerprint": "a" * 64}).status_code == 409
        applied = checked(confirm(owner, route, review))
        assert checked(confirm(owner, route, review))["approval"] == applied["approval"]
        assert applied["status"] == "approved" and applied["approval"]["availability_id"] != availability["id"]
        saved = checked(owner.get(endpoint))
        assert saved["availability"]["source"]["availability_change_id"] == review["id"]
        assert len(saved["schedules"]) == 1 and saved["schedules"][0]["status"] == "approved"
        assert workbook(owner, parent["schedule"]) == before


def test_competing_availability_confirmations_use_compare_and_swap():
    with TestClient(app) as owner:
        endpoint, _, _, _, parent, _ = scenario(owner)
        route = endpoint + "/availability-changes"
        one = checked(owner.post(route, json=absences(parent)))
        two = checked(owner.post(route, json=absences(parent, start="2026-03-11T08:30", end="2026-03-11T09:00")))
        with ThreadPoolExecutor(max_workers=2) as pool:
            results = list(pool.map(lambda review: confirm(owner, route, review), [one, two]))
        assert sorted(row.status_code for row in results) == [201, 409]
        assert checked(owner.get(endpoint))["availability"]["version"] == 2
        assert len(checked(owner.get(endpoint))["schedules"]) == 1


def test_atomic_absences_are_reviewed_and_published_as_one_snapshot():
    with TestClient(app) as owner, TestClient(app) as other:
        endpoint, source, roster, availability, parent, assigned = scenario(owner)
        route = endpoint + "/availability-changes"
        batch = endpoint + "/availability-change-batches"
        first = {"worker_id": "synthetic-01", "operation": "unavailable",
                 "start": "2026-03-11T00:00", "end": "2026-03-12T00:00"}
        second = {**first, "worker_id": "synthetic-02", "start": "2026-03-12T00:00", "end": "2026-03-13T00:00"}
        spec = {"parent_schedule_id": parent["schedule"]["id"], "changes": [first, second]}
        assert other.post(batch, json=spec).status_code == 404
        invalid = {**spec, "changes": [first, {**second, "worker_id": "unknown"}]}
        assert owner.post(batch, json=invalid).json()["detail"]["code"] == "unknown_employee"
        duplicate = {**spec, "changes": [first, {**second, "worker_id": None, "employee_name": "Maria"}]}
        assert owner.post(batch, json=duplicate).json()["detail"]["code"] == "duplicate_employee"
        assert checked(owner.get(endpoint))["availability"]["id"] == availability["id"]
        review = checked(owner.post(batch, json=spec))
        assert checked(owner.post(batch, json={**spec, "changes": [second, first]}))["id"] == review["id"]
        assert review["status"] == "proposed" and len(review["changes"]) == 2
        assert {row["id"] for row in review["impact"]["protected_commitments"]} == {row["id"] for row in assigned.values()}
        assert all(not value["proposed_availability"] for value in review["impact"]["availability_by_worker"].values())
        assert checked(owner.get(endpoint))["availability"]["id"] == availability["id"]
        conflict = checked(owner.post(route, json=absences(parent)))
        approved = checked(confirm(owner, route, review))
        assert confirm(owner, route, conflict).status_code == 409
        assert checked(confirm(owner, route, review))["approval"] == approved["approval"]
        assert checked(owner.get(endpoint))["availability"]["version"] == 2
        reply = checked(submit(owner, endpoint, source, roster, {"id": approved["approval"]["availability_id"]},
                               parent_schedule_id=parent["schedule"]["id"], availability_change_id=review["id"],
                               repair_objective="minimum_disruption"))
        assert reply["code"] == "protected_commitment_conflict"


def test_combined_coverage_risk_counts_identical_intervals_for_distinct_workers():
    begin, end = "2026-03-11T08:00:00", "2026-03-11T10:00:00"
    assignment = {"location_id": "north", "role_id": "coach", "shift_start": begin, "shift_end": end,
                  "coverage_start": begin, "coverage_end": end}
    parent = {
        "schedule": {"approval": {"commitments": []}, "budget_cents": None, "coverage_policy": "required"},
        "provenance": {"observation_cutoff": "2026-03-10"},
        "result": {
            "assignments": [{**assignment, "id": worker, "worker_id": worker} for worker in ("one", "two")],
            "coverage": [{"location_id": "north", "role_id": "coach", "bucket_start": begin,
                          "required_headcount": 2, "scheduled_headcount": 2, "shortage_headcount": 0}],
            "fixed_coverage": [{"location_id": "north", "eligible_roles": ["coach"], "bucket_start": begin,
                                "minimum_headcount": 1, "scheduled_headcount": 2, "shortage_headcount": 0}],
        },
    }
    roster = {"employees": [{"worker_id": worker} for worker in ("one", "two")]}
    entries = [{"kind": "availability", "worker_id": worker, "location_id": "north", "start": begin, "end": end}
               for worker in ("one", "two")]
    changes = {worker: AvailabilityChangeRequest(parent_schedule_id="a" * 32, worker_id=worker,
                                                start=datetime.fromisoformat(begin), end=datetime.fromisoformat(end),
                                                operation="unavailable") for worker in ("one", "two")}
    risk = impact_of(parent, roster, {"entries": entries}, {"entries": []}, changes)["coverage_risk"]
    assert [(row["lost_assignments"], row["additional_shortage_headcount"]) for row in risk] == [(2, 2), (2, 1)]


def test_chat_availability_provenance_survives_confirmation_and_repair_workbook():
    with TestClient(app) as owner:
        endpoint, source, roster, availability, parent, assigned = scenario(owner)
        route = endpoint + "/availability-changes"
        statement = "Employee ID synthetic-01 is unavailable on 2026-03-11 from 08:30 to 09:00 at North."
        reply = checked(owner.post("/api/chat", json={
            "workspace_id": endpoint.split("/")[3], "workforce_schedule_id": parent["schedule"]["id"],
            "message": statement, "provider": {"mode": "rules"},
        }))
        assert not reply["run_id"] and not reply["facts"]
        review = checked(owner.get(f"{route}/{reply['action']['review_id']}"))
        assert review["formulation"]["source"]["statement"] == statement
        fields = {item["field"]: item["value"] for item in review["formulation"]["requirements"]}
        assert fields == {"worker_id": "synthetic-01", "operation": "unavailable", "location_id": "north",
                          "start": "2026-03-11T08:30:00", "end": "2026-03-11T09:00:00"}
        assert checked(owner.get(endpoint))["availability"]["id"] == availability["id"]
        applied = checked(confirm(owner, route, review))
        active = {"id": applied["approval"]["availability_id"]}
        assert all(row["confirmation"] == "confirmed" and row["result"]["availability_id"] == active["id"]
                   for row in applied["formulation"]["requirements"])
        options = {"parent_schedule_id": parent["schedule"]["id"], "availability_change_id": review["id"],
                   "repair_objective": "minimum_disruption"}
        denied = checked(submit(owner, endpoint, source, roster, active, **options))
        assert denied["code"] == "protected_commitment_conflict"
        releases = endpoint + "/commitment-releases"
        release = checked(owner.post(releases, json={"availability_change_id": review["id"], "reason": "Synthetic absence",
            "assignments": [{"assignment_id": assigned["synthetic-01"]["id"], "cancellation_pay_cents": 1200}]}))
        checked(confirm(owner, releases, release))
        repair = checked(submit(owner, endpoint, source, roster, active, release_id=release["id"], **options))
        assert {row["worker_id"] for row in repair["result"]["assignments"]} == {"synthetic-02"}
        book = load_workbook(BytesIO(workbook(owner, repair["schedule"])), read_only=True)
        try:
            rows = list(book["Availability requirements"].values)
            assert all(row[0] == statement and row[-1] == active["id"] for row in rows[1:])
        finally:
            book.close()


def test_confirmed_release_budget_repair_and_application_preserve_unrelated_commitment():
    with TestClient(app) as owner, TestClient(app) as other:
        endpoint, source, roster, _, parent, assigned = scenario(owner)
        route = endpoint + "/availability-changes"
        releases = endpoint + "/commitment-releases"
        proposal = checked(owner.post(route, json=absences(parent)))
        exact = assigned["synthetic-01"]["id"]
        unrelated = assigned["synthetic-02"]["id"]
        specification = {"availability_change_id": proposal["id"], "reason": "=no employee scheduled",
                         "assignments": [{"assignment_id": exact, "cancellation_pay_cents": 1200}]}
        assert owner.post(releases, json=specification).status_code == 409
        changed = checked(confirm(owner, route, proposal))
        active = {"id": changed["approval"]["availability_id"]}
        options = {"parent_schedule_id": parent["schedule"]["id"], "availability_change_id": changed["id"],
                   "repair_objective": "minimum_disruption"}
        blocked = checked(submit(owner, endpoint, source, roster, active, **options))
        assert blocked["code"] == "protected_commitment_conflict"
        assert other.post(releases, json=specification).status_code == 404
        assert owner.post(releases, json={**specification, "assignments": [{"assignment_id": exact}]}).status_code == 422
        assert owner.post(releases, json={**specification, "assignments": [{"assignment_id": unrelated,
            "cancellation_pay_cents": 0}]}).json()["detail"]["code"] == "unrelated_commitment"
        release = checked(owner.post(releases, json=specification))
        assert release["status"] == "proposed" and release["outstanding_wage_cent_minutes"] == 72_000
        saved_change = f"{route}/{changed['id']}"
        assert checked(owner.get(saved_change))["latest_release"]["id"] == release["id"]
        alternate = checked(owner.post(releases, json={**specification, "reason": "Confirm a different quote",
                                 "assignments": [{"assignment_id": exact, "cancellation_pay_cents": 1430}]}))
        ambiguous = checked(owner.get(saved_change))
        assert ambiguous["latest_release"] is None
        assert [item["id"] for item in ambiguous["release_choices"]] == [alternate["id"], release["id"]]
        assert other.get(saved_change).status_code == 404
        assert other.get(f"{releases}/{release['id']}").status_code == 404
        assert submit(owner, endpoint, source, roster, active, **options, release_id=release["id"]).status_code == 409
        assert checked(confirm(owner, releases, release))["status"] == "approved"
        assert checked(owner.get(saved_change))["latest_release"]["id"] == release["id"]
        assert checked(owner.get(endpoint + f"/schedules/{parent['schedule']['id']}"))["schedule"]["status"] == "approved"
        capped = checked(submit(owner, endpoint, source, roster, active, **options, release_id=release["id"], budget_cents=6599))
        assert capped["solver_status"] == "infeasible" and capped["budget"]["minimum_budget_cents"] == 6600
        repairs = [checked(submit(owner, endpoint, source, roster, active, **{**options, "repair_objective": objective},
                                  release_id=release["id"], budget_cents=6600)) for objective in ("minimum_disruption", "lowest_cost")]
        chosen = repairs[0]
        assert chosen["result"]["total_wage_cent_minutes"] == 396_000
        assert chosen["result"]["estimated_labor_cost"] == 54 and chosen["result"]["total_modeled_wage_cost"] == 66
        assert chosen["result"]["budget"]["total_wage_cent_minutes"] == 396_000
        assert chosen["result"]["repair"]["preserved_assignments"] == chosen["result"]["repair"]["removed_assignments"] == 1
        assert chosen["result"]["repair"]["changed_assignments"] == 1
        assert {row["id"] for row in chosen["result"]["assignments"]} == {unrelated}
        preapproval_book = load_workbook(BytesIO(workbook(owner, chosen["schedule"])))
        assert dict(preapproval_book["Schedule overview"].values)["Total modeled wage cost including cancellation pay (USD)"] == 66
        assert preapproval_book["Released commitments"]["I2"].data_type == "s"
        assert preapproval_book["Released commitments"]["I2"].value == "=no employee scheduled"
        preapproval_book.close()
        assert approval(owner, endpoint, chosen["schedule"]["id"], []).status_code == 409
        with ThreadPoolExecutor(max_workers=2) as pool:
            replies = list(pool.map(lambda value: approval(owner, endpoint, value["schedule"]["id"], [unrelated]), repairs))
        assert sorted(reply.status_code for reply in replies) == [201, 409]
        winning = next(reply.json() for reply in replies if reply.status_code == 201)
        final = checked(owner.get(f"{releases}/{release['id']}"))
        assert final["status"] == "applied" and final["revision"] == {"schedule_id": winning["schedule"]["id"],
                                                                         "approval_id": winning["schedule"]["approval"]["id"]}
        assert checked(owner.get(saved_change))["latest_release"] == final
        earlier = next(row for row in parent["schedule"]["approval"]["commitments"] if row["id"] == unrelated)
        assert winning["schedule"]["approval"]["commitments"] == [earlier]
        carry = checked(submit(owner, endpoint, source, roster, active, parent_schedule_id=winning["schedule"]["id"]))
        assert carry["result"]["total_modeled_wage_cost"] == 66
        assert carry["provenance"]["cancellation_obligations"] == winning["provenance"]["cancellation_obligations"]


def test_weekends_only_splits_real_local_days_and_retains_other_worker():
    request = AvailabilityChangeRequest(parent_schedule_id="a" * 32, worker_id="employee", operation="weekends_only",
                                        start="2026-03-13T00:00", end="2026-03-17T00:00")
    overnight = {"kind": "availability", "worker_id": "employee", "location_id": "north",
                 "start": "2026-03-13T22:00:00", "end": "2026-03-16T02:00:00"}
    other = {**overnight, "worker_id": "coworker"}
    result = changed_entries([overnight, other], request, "employee", ZoneInfo("America/Indiana/Indianapolis"))
    assert result[0] == other
    assert (datetime.fromisoformat(result[1]["start"]), datetime.fromisoformat(result[1]["end"])) == (
        datetime(2026, 3, 14), datetime(2026, 3, 16))


def test_added_time_respects_existing_absence_and_cross_location_nonoverlap():
    zone = ZoneInfo("America/Indiana/Indianapolis")
    spec = AvailabilityChangeRequest(parent_schedule_id="b" * 32, worker_id="employee", operation="available",
                                    start="2026-03-13T10:00", end="2026-03-13T13:00", location_id="north")
    previous = {"kind": "availability", "worker_id": "employee", "location_id": "north",
                "start": "2026-03-13T08:00:00", "end": "2026-03-13T10:00:00"}
    expected = {**previous, "end": "2026-03-13T13:00:00"}
    assert changed_entries([previous], spec, "employee", zone) == [expected]
    conflicts = {**previous, "location_id": "south", "end": "2026-03-13T10:30:00"}
    with pytest.raises(HTTPException) as rejected:
        changed_entries([previous, conflicts], spec, "employee", zone)
    assert rejected.value.detail["code"] == "overlapping_availability"
    absent = {**conflicts, "kind": "absence", "location_id": None}
    with pytest.raises(HTTPException) as rejected:
        changed_entries([previous, absent], spec, "employee", zone)
    assert rejected.value.detail["code"] == "existing_absence"


def test_approved_change_release_and_repair_restore_in_a_fresh_process(tmp_path):
    script = '''
import json
from hashlib import sha256
from pathlib import Path
import sys
from fastapi.testclient import TestClient
from test_workforce_changes import app, scenario, absences, confirm, checked, submit, approval, workbook
receipt = Path(sys.argv[1])
with TestClient(app) as owner:
    if receipt.exists():
        saved = json.loads(receipt.read_text())
        owner.cookies.set('wpa_session', saved['cookie'])
        base = saved['route']
        release = checked(owner.get(base + '/commitment-releases/' + saved['release']))
        change = checked(owner.get(base + '/availability-changes/' + saved['change']))
        repair = checked(owner.get(base + '/schedules/' + saved['repair']))
        assert release['status'] == 'applied' and release['revision']['schedule_id'] == saved['repair']
        assert change['status'] == 'approved' and change['approval']['availability_id'] == repair['schedule']['availability_id']
        assert change['latest_release'] == release
        assert repair['schedule']['status'] == 'approved' and repair['result']['total_modeled_wage_cost'] == 66
        assert sha256(workbook(owner, repair['schedule'])).hexdigest() == saved['sha']
    else:
        base, source, roster, _, parent, assignments = scenario(owner)
        endpoint = base + '/availability-changes'
        change = checked(confirm(owner, endpoint, checked(owner.post(endpoint, json=absences(parent)))))
        endpoint = base + '/commitment-releases'
        releases = [{'assignment_id': assignments['synthetic-01']['id'], 'cancellation_pay_cents': 1200}]
        release = checked(owner.post(endpoint, json={'availability_change_id': change['id'], 'reason': 'Synthetic illness', 'assignments': releases}))
        checked(confirm(owner, endpoint, release))
        proposed = checked(submit(owner, base, source, roster, {'id':change['approval']['availability_id']},
                    parent_schedule_id=parent['schedule']['id'], availability_change_id=change['id'],
                    release_id=release['id'], repair_objective='minimum_disruption', budget_cents=6600))
        approved = checked(approval(owner, base, proposed['schedule']['id'], [assignments['synthetic-02']['id']]))
        receipt.write_text(json.dumps({'route':base, 'cookie':owner.cookies.get('wpa_session'), 'release':release['id'],
                            'change':change['id'], 'repair':approved['schedule']['id'],
                            'sha':sha256(workbook(owner, approved['schedule'])).hexdigest()}))
'''
    repo = Path.cwd()
    environment = {**os.environ, "PYTHONPATH": os.pathsep.join(map(str, (repo / "tests", repo))),
                   "WORKFORCE_AI_DB": str(tmp_path / "restart.sqlite"), "WPA_CHAT_PROVIDER": "disabled"}
    for _ in range(2):
        result = subprocess.run([sys.executable, "-c", script, str(tmp_path / "state.json")], env=environment, cwd=repo,
                                capture_output=True, text=True, timeout=45)
        assert result.returncode == 0, result.stderr
