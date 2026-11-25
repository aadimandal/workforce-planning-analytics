"""Verified comparison privileges, hard requirements and independent integer oracle."""
import pytest
from fastapi.testclient import TestClient

from backend.main import app
from examples.edelman_local_frontier import SEEDS, verify_case
from examples.edelman_research_demo import approve_input, complete, confirm, roster_inputs
from test_workforce_management import checked, workbook


@pytest.mark.parametrize("seed", SEEDS)
def test_frontier_matches_independent_enumeration(seed):
    verify_case(seed)


def test_frontier_requires_exact_confirmations_and_leaves_approved_roster_unchanged():
    with TestClient(app) as owner, TestClient(app) as guest:
        workspace, input_id, workspace_path = approve_input(owner)
        job = complete(owner, owner.post("/api/jobs", json={"workspace_id": workspace, "planning_input_id": input_id}))
        source = checked(owner.get(f"/api/jobs/{job['id']}/results"))
        path = workspace_path + "/workforce"
        roster_id, availability_id = roster_inputs(owner, path)
        original = checked(owner.post(path + "/schedules", json={"source_run_id": source["run_id"], "roster_id": roster_id,
                                 "availability_id": availability_id, "coverage_policy": "required", "budget_cents": 31500}))
        parent = original["schedule"]["id"]
        exact, preserved = [row["id"] for row in original["result"]["assignments"][:2]]
        approved = checked(owner.post(f"{path}/schedules/{parent}/approval", json={"protected_assignment_ids": [exact, preserved]}))
        before = workbook(owner, approved["schedule"])
        change_path, release_path = path + "/availability-changes", path + "/commitment-releases"
        change = checked(owner.post(change_path, json={"parent_schedule_id": parent, "worker_id": "maria", "operation": "unavailable",
                                                        "start": "2026-02-05T00:00", "end": "2026-02-06T00:00"}))
        request = {"availability_change_id": change["id"]}
        frontier = path + "/repair-frontier"
        assert guest.post(frontier, json=request).status_code == 404
        assert owner.post(frontier, json=request).status_code == 409
        confirmed = confirm(owner, change_path, change)
        assert confirmed["id"] == change["id"]
        blocked = checked(owner.post(frontier, json=request))
        assert blocked["points"][0]["code"] == "protected_commitment_conflict"
        release = checked(owner.post(release_path, json={"availability_change_id": change["id"], "reason": "Demo exact release",
                                                          "assignments": [{"assignment_id": exact, "cancellation_pay_cents": 1125}]}))
        request["release_id"] = release["id"]
        assert owner.post(frontier, json=request).status_code == 409
        confirm(owner, release_path, release)
        still_capped = checked(owner.post(frontier, json=request))
        assert still_capped["approved_parent_budget_cents"] == still_capped["hard_budget_cents"] == 31500
        assert still_capped["points"][0]["minimum_wage_cent_minutes"] == 33125 * 60
        verified = checked(owner.post(frontier, json={**request, "budget_cents": 33125, "maximum_assignment_edits": 2}))
        assert verified["source_run_id"] == source["run_id"] and verified["outstanding_wage_cent_minutes"] == 1125 * 60
        assert verified["protected_assignments"] == 1 and verified["required_full_coverage"]
        assert len(verified["points"]) == 6
        assert all(point["wage_cent_minutes"] == 33125 * 60 and point["assignment_edits"] == 2
                   and point["uncovered_worker_intervals"] == 0 for point in verified["points"])
        stopped = checked(owner.post(frontier, json={**request, "budget_cents": 33125, "maximum_assignment_edits": 1}))
        assert stopped["points"][-1]["code"] == "assignment_limit_infeasible"
        unchanged = checked(owner.get(path))["schedules"]
        assert [row["id"] for row in unchanged] == [parent]
        assert unchanged[0]["status"] == "approved"
        assert workbook(owner, approved["schedule"]) == before
