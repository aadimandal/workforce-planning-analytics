"""Independent small-instance stability oracle and reviewed publication acceptance."""
from datetime import datetime, timedelta
from io import BytesIO
from itertools import product

import pandas as pd
import pytest
from fastapi.testclient import TestClient
from openpyxl import load_workbook

from backend.decision_verification import changed_shift_minutes
from backend.main import app
from examples.edelman_research_demo import approve_input, complete, confirm, roster_inputs
from planning_engine.named import NamedRoster, ProtectedShift, solve_named
from staffing_optimizer import ShiftConstraints
from test_workforce_management import checked, workbook


START = datetime(2026, 2, 5, 8)
HOUR = timedelta(hours=1)
SITES = ("north", "south")
WAGES = {"a": 1000, "b": 1900, "c": 2300}
PRIOR = {("a", "north", 0), ("b", "south", 0), ("a", "north", 1)}


def reference(key):
    worker, site, hour = key
    stamp = START + hour * HOUR
    return ProtectedShift(worker_id=worker, location_id=site, role_id="service", coverage_start=stamp,
                          coverage_end=stamp + HOUR, paid_start=stamp, paid_end=stamp + HOUR,
                          hourly_wage_cents=WAGES[worker])


def test_time_disruption_separates_role_edits_and_overlapping_paid_ranges():
    def assignment(worker, role, start, end):
        first, last = (START + timedelta(minutes=value) for value in (start, end))
        return worker, "north", role, first, last, first, last

    previous = {assignment("a", "service", 0, 60), assignment("a", "service", 60, 120),
                assignment("b", "service", 0, 60)}
    current = {assignment("a", "service", 30, 150), assignment("b", "manager", 0, 60)}
    assert changed_shift_minutes(previous, current) == 60


@pytest.mark.parametrize("shock", range(8))
def test_worker_and_retained_limits_match_independent_enumeration(shock):
    cells = [("north", 0), ("south", 0), ("north", 1)]
    missing = {("b", "south", 0)}
    if shock % 2:
        missing.add(("a", "north", 1))
    if shock >= 4:
        missing.update({("a", "south", 0), ("c", "north", 1)})
    candidates = [(worker, site, hour) for worker, (site, hour) in product(WAGES, cells)
                  if (worker, site, hour) not in missing]
    locks = {("a", "north", 0)} if shock % 3 == 0 else set()
    strict = shock % 2 == 0
    budget = 3000 + shock * 450
    cancellation = 75
    roster = NamedRoster.model_validate({"timezone": "UTC", "workweek_start_weekday": 0,
        "coverage_policy": "required" if strict else "minimize_shortages",
        "protected_shifts": [reference(key) for key in locks],
        "workers": [{"worker_id": worker, "eligibility": [{"location_id": site, "role_id": "service"} for site in SITES],
            "availability": [{"location_id": site, "start": START + hour * HOUR, "end": START + (hour + 1) * HOUR}
                             for member, site, hour in candidates if member == worker],
            "hourly_wage_cents": cents, "minimum_paid_shift_minutes": 60, "maximum_paid_shift_minutes": 60,
            "maximum_weekly_paid_minutes": 120, "outside_plan_paid_minutes": [
                {"week_start": "2026-02-02", "outside_plan_paid_minutes": 0}]}
                    for worker, cents in WAGES.items()]})
    requirements = pd.DataFrame([{"location_id": site, "role_id": "service", "bucket_start": START + hour * HOUR,
                                   "required_headcount": 1, "maximum_headcount": 1, "hourly_cost": 10, "shortage_weight": 1}
                                  for site, hour in cells])
    constraints = ShiftConstraints(60, 1, 1, 60)

    expected = []
    for bits in product((False, True), repeat=len(candidates)):
        chosen = {key for key, bit in zip(candidates, bits) if bit}
        pay = sum(WAGES[worker] for worker, _, _ in chosen) + cancellation
        staffed = {(site, hour) for _, site, hour in chosen}
        if (len({(worker, hour) for worker, _, hour in chosen}) != len(chosen) or len(staffed) != len(chosen)
                or not locks <= chosen or pay > budget or strict and len(staffed) != len(cells)):
            continue
        changes = chosen ^ PRIOR
        expected.append((len(cells) - len(staffed), len({worker for worker, _, _ in changes}),
                         len(changes), pay, len(chosen & PRIOR)))

    for worker_first, employee_cap, retained in ((True, None, None),
            *((False, cap, None) for cap in range(4)),
            *((False, None, target) for target in range(5)),
            (False, 2, 1)):
        eligible = [row for row in expected if (employee_cap is None or row[1] <= employee_cap)
                    and (retained is None or row[4] >= retained)]
        result = solve_named(requirements, roster, constraints, budget_cents=budget,
                             repair_reference=tuple(map(reference, PRIOR)), outstanding_wage_cent_minutes=cancellation * 60,
                             worker_first=worker_first, cost_first=not worker_first, maximum_affected_employees=employee_cap,
                             minimum_retained_assignments=retained)
        if not eligible:
            assert result["solver_status"] == "infeasible"
            continue
        assert result["solver_status"] == "optimal"
        changes = result["repair"]
        actual = result["uncovered_worker_slots"], result["affected_employees"], changes["changed_assignments"], result["total_wage_cent_minutes"] // 60
        order = (0, 1, 2, 3) if worker_first else (0, 3, 2)
        assert tuple(actual[index] for index in order) == min(tuple(row[index] for index in order) for row in eligible)
        assert employee_cap is None or result["affected_employees"] <= employee_cap
        assert retained is None or changes["preserved_assignments"] >= retained


def test_price_targets_reconcile_before_publish_and_protect_the_unrelated_shift():
    with TestClient(app) as owner:
        workspace, input_id, workspace_path = approve_input(owner)
        job = complete(owner, owner.post("/api/jobs", json={"workspace_id": workspace, "planning_input_id": input_id}))
        source = checked(owner.get(f"/api/jobs/{job['id']}/results"))
        path = workspace_path + "/workforce"
        roster, availability = roster_inputs(owner, path)
        request = {"source_run_id": source["run_id"], "roster_id": roster, "availability_id": availability,
                   "coverage_policy": "required", "budget_cents": 31500}
        original = checked(owner.post(path + "/schedules", json=request))
        parent = original["schedule"]["id"]
        affected, unrelated = [row["id"] for row in original["result"]["assignments"][:2]]
        approved = checked(owner.post(f"{path}/schedules/{parent}/approval",
                                      json={"protected_assignment_ids": [affected, unrelated]}))
        before = workbook(owner, approved["schedule"])
        changes, releases = path + "/availability-changes", path + "/commitment-releases"
        statement = "Employee ID maria cannot work 2026-02-05."
        guided = checked(owner.post(workspace_path + "/guided-decisions", json={"kind": "absence", "source_id": parent,
                                                                               "statement": statement}))
        guide_path = f"{workspace_path}/guided-decisions/{guided['id']}"
        guided = checked(owner.patch(guide_path, json={"revision": guided["revision"], "changes": {}, "separate_scope": True}))
        handoff = checked(owner.post(guide_path + "/review", json={"revision": guided["revision"]}))["handoff"]
        draft = checked(owner.get(f"{changes}/{handoff['review_id']}"))
        change = confirm(owner, changes, draft)
        release = checked(owner.post(releases, json={"availability_change_id": change["id"], "reason": "Confirmed absence",
                    "assignments": [{"assignment_id": affected, "cancellation_pay_cents": 1125}]}))
        confirm(owner, releases, release)
        scope = {"availability_change_id": change["id"], "release_id": release["id"], "budget_cents": 33125}
        low_cap = checked(owner.post(path + "/repair-frontier", json={**scope, "budget_cents": 31500}))
        assert len(low_cap["points"]) == 1
        floor = low_cap["points"][0]
        assert floor["solver_status"] == "infeasible" and floor["minimum_wage_witness_reconciled"]
        assert floor["minimum_wage_cent_minutes"] == 33125 * 60
        frontier = checked(owner.post(path + "/repair-frontier",
                            json={**scope, "include_stability": True, "maximum_affected_employees": 2,
                                  "minimum_retained_assignments": len(original["result"]["assignments"]) - 1}))
        points = {row["kind"]: row for row in frontier["points"]}
        for name in ("minimum_affected_employees", "affected_employee_limit", "retained_assignment_minimum"):
            row = points[name]
            assert row["solver_status"] == "optimal" and row["independently_reconciled"]
            assert row["wage_cent_minutes"] == 33125 * 60 and row["additional_wage_cent_minutes"] == 0
            assert row["affected_employees"] == 2 and row["assignment_edits"] == 2
            assert row["changed_shift_minutes"] > 0 and row["uncovered_worker_intervals"] == 0
        bounded = checked(owner.post(path + "/repair-frontier", json={**scope, "maximum_affected_employees": 1}))
        assert bounded["points"][-1]["code"] == "stability_limit_infeasible"
        assert [row["id"] for row in checked(owner.get(path))["schedules"]] == [parent]
        assert workbook(owner, approved["schedule"]) == before

        proposal = {**request, **scope, "availability_id": change["approval"]["availability_id"],
                     "parent_schedule_id": parent, "repair_objective": "minimum_affected_employees"}
        selected = checked(owner.post(path + "/schedules", json={**proposal, "maximum_affected_employees": 2}))
        assert selected["result"]["decision_verification"]["affected_employees"] == 2
        assert selected["provenance"]["guided_review"] == handoff["specification"]
        selected_record = selected["schedule"]
        checked(owner.post(f"{path}/schedules/{selected_record['id']}/approval", json={"protected_assignment_ids": [unrelated]}))
        result_book = load_workbook(BytesIO(workbook(owner, selected_record)), data_only=True)
        summary = dict(result_book["Repair summary"].values)
        assert summary["Objective"] == "Fewest affected employees" and summary["Affected employees"] == 2
        assert summary["Maximum affected employees"] == 2
        assert summary["Changed paid shift minutes"] == selected["result"]["repair"]["changed_shift_minutes"]
        trace = dict(result_book["Technical evidence"].values)
        assert trace["Original guided statement"] == statement
        assert trace["Guided requirements fingerprint"] == handoff["specification"]["fingerprint"]
        absence = list(result_book["Guided requirements"].values)[1]
        assert absence == ("maria", "unavailable", "All approved locations", datetime(2026, 2, 5),
                           datetime(2026, 2, 6), change["approval"]["availability_id"])
        assert len(checked(owner.get(path))["schedules"]) == 2
        result_book.close()
