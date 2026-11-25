from fastapi.testclient import TestClient

from backend.main import app
from test_approved_planning_execution import approve, checked, prepared, wait_for_job


def test_named_preview_remains_scoped_and_does_not_publish_people():
    with TestClient(app) as owner, TestClient(app) as outside:
        workspace, context, config = prepared(owner)
        approval = approve(owner, workspace, context)
        job = checked(owner.post("/api/jobs", json={"workspace_id": workspace, "planning_input_id": approval["id"]}))
        assert wait_for_job(owner, job["id"])["status"] == "completed"
        source = checked(owner.get(f"/api/jobs/{job['id']}/results"))
        run_id = source["run_id"]
        endpoint = f"/api/workspaces/{workspace}/named-schedules/preview"
        person = {
            "worker_id": "synthetic-trainer",
            "eligibility": [{"location_id": "north", "role_id": "trainer"}],
            "availability": [{"location_id": "north", "start": "2026-03-09T08:00", "end": "2026-03-09T10:00"}],
            "hourly_wage_cents": 1800,
            "minimum_paid_shift_minutes": 120, "maximum_paid_shift_minutes": 120,
            "maximum_weekly_paid_minutes": 180,
            "outside_plan_paid_minutes": [{"week_start": "2026-03-09", "outside_plan_paid_minutes": 60}],
        }
        commitment = {
            "worker_id": person["worker_id"], "location_id": "north", "role_id": "trainer",
            "coverage_start": "2026-03-09T08:00", "coverage_end": "2026-03-09T10:00",
            "paid_start": "2026-03-09T08:00", "paid_end": "2026-03-09T10:00", "hourly_wage_cents": 1950,
        }
        request = {"experimental": True, "run_id": run_id, "roster": {
            "timezone": context["timezone"], "workweek_start_weekday": 0, "coverage_policy": "minimize_shortages",
            "workers": [person], "protected_shifts": [commitment],
        }}
        assert outside.post(endpoint, json=request).status_code == 404
        another = checked(owner.post("/api/workspaces", json={"name": "Isolation check"}))["id"]
        assert owner.post(f"/api/workspaces/{another}/named-schedules/preview", json=request).status_code == 404
        assert owner.post(endpoint, json={**request, "experimental": False}).status_code == 422
        assert owner.post(endpoint, json={**request, "experimental": 1}).status_code == 422
        preview = owner.post(endpoint, json=request)
        assert preview.headers["cache-control"] == "no-store"
        result = checked(preview)
        assert result["mode"] == "experimental_preview" and result["experimental"] is True
        assert result["provenance"]["source_run_id"] == run_id
        assert result["provenance"]["planning_input"]["id"] == approval["id"]
        assert result["solver_status"] == "optimal" and result["coverage_status"] == "soft_shortage"
        assert result["paid_hours"] == 2 and result["estimated_labor_cost"] == 39
        assert result["shifts"][0]["worker_id"] == person["worker_id"]
        assert result["shifts"][0]["protected"] is True
        assert result["shifts"][0]["shift_start"] == "2026-03-09T08:00:00"
        assert result["weekly_paid_minutes"][0]["total"] == 180
        assert person["worker_id"] not in owner.get(f"/api/jobs/{job['id']}/results").text
        assert len(checked(owner.get(f"/api/workspaces/{workspace}/runs"))["runs"]) == 1
        strict = checked(owner.post(endpoint, json={**request, "roster": {
            **request["roster"], "coverage_policy": "required",
        }}))
        assert strict["solver_status"] == "infeasible" and "shifts" not in strict

        config["roles"][0]["hourly_cost"] += 1
        checked(owner.put(f"/api/workspaces/{workspace}/configuration",
                          json={"config": config, "expected_version": context["configuration_version"]}))
        assert owner.post(endpoint, json=request).status_code == 409
