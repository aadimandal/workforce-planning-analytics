"""Replay the public synthetic studio story through one private local workspace."""
from argparse import ArgumentParser
from datetime import date, timedelta
from io import BytesIO
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from time import monotonic, sleep

from fastapi.testclient import TestClient
from openpyxl import load_workbook

from examples.benchmark_adaptive_dialogue import checked

FIRST = date(2026, 2, 5)
LAST = FIRST + timedelta(days=6)


def dates(first, count):
    return [first + timedelta(days=offset) for offset in range(count)]


def studio_demand():
    rows = ["location_id,bucket_start,demand_units"]
    rows.extend(f"studio,{day} {hour},8" for day in dates(date(2026, 1, 1), 35)
                for hour in ("08:00", "08:30", "09:00", "09:30"))
    return "\n".join(rows) + "\n"


def studio_config():
    return {
        "bucket_minutes": 30, "operating_hours": {str(day): "08:00-10:00" for day in range(7)},
        "roles": [{"role_id": "coach", "hourly_cost": 18, "maximum_headcount": 3}],
        "coverage_rules": [{"role_id": "coach", "type": "ratio", "demand_units_per_worker": 10}],
        "fixed_coverage_windows": [],
        "shift_constraints": {"minimum_hours": 2.5, "maximum_hours": 2.5, "start_increment_minutes": 30,
                              "pre_shift_buffer_minutes": 15, "post_shift_buffer_minutes": 15},
        "backtest_settings": {"models": ["seasonal_median"], "metric": "mae", "folds": 1, "training_days": 14,
                              "evaluation_horizon_days": 7, "forecast_days": 7},
    }


def approve_input(client):
    workspace = checked(client.post("/api/workspaces", json={"name": "Synthetic studio demo"}))["id"]
    path = f"/api/workspaces/{workspace}"
    dataset = checked(client.post("/api/datasets", params={"workspace_id": workspace},
                                files={"file": ("studio.csv", studio_demand(), "text/csv")}))
    activated = checked(client.post(path + "/activate", json={"dataset_id": dataset["id"], "config": studio_config()}))
    review = {"dataset_id": dataset["id"], "dataset_revision": activated["revision"],
              "configuration_version": activated["config_version"], "timezone": "America/Indiana/Indianapolis",
              "demand_units": "bookings", "demand_definition": "Synthetic studio bookings",
              "observation_windows": [{"location_id": "studio", "start_date": "2026-01-01", "end_date": "2026-02-04"}]}
    assess_path = path + "/planning-inputs"
    assessment = checked(client.post(assess_path + "/assess", json=review))
    assert assessment["ready"]
    approved = checked(client.post(assess_path, json={**review, "reviewed_fingerprint": assessment["fingerprint"]}))
    return workspace, approved["id"], path


def complete(client, response):
    job = checked(response)
    deadline = monotonic() + 30
    while job["status"] in {"queued", "running"}:
        if monotonic() > deadline:
            raise TimeoutError("The local demo calculation did not complete.")
        sleep(.04)
        job = checked(client.get("/api/jobs/" + job["id"]))
    return job


def cap_from_chat(client, context, path, cents):
    reply = checked(client.post("/api/chat", json={**context,
                    "message": f"The hard budget is ${cents / 100:.2f} and require full coverage."}))
    action = reply["action"]
    assert reply["run_id"] is None and action["budget_cents"] == cents
    values = {"planning_input_id": context["planning_input_id"], "budget_cents": cents,
              "coverage_policy": action["coverage_policy"], "formulation_ref": action["formulation_ref"]}
    return complete(client, client.post(path + "/adaptive/proposals", json=values))


def roster_inputs(client, path):
    from backend.workforce_inputs import AVAILABILITY_COLUMNS, ROSTER_COLUMNS

    roster_rows = [",".join(ROSTER_COLUMNS)]
    availability_rows = [",".join(AVAILABILITY_COLUMNS)]
    for identifier, name, wage in (("maria", "Maria Reed", 18), ("jordan", "Jordan Green", 20)):
        roster_rows.append(f"{identifier},{name},studio:coach,coaching,{wage}.00,150,150,1500,0")
        availability_rows.extend(f"availability,{identifier},studio,{day}T07:45,{day}T10:15,,"
                                 for day in dates(FIRST, 7))
        availability_rows.extend(f"outside_plan,{identifier},,,,{week},0" for week in ("2026-02-02", "2026-02-09"))
    roster = checked(client.post(path + "/rosters/import",
                    files={"file": ("roster.csv", "\n".join(roster_rows), "text/csv")},
                    data={"timezone": "America/Indiana/Indianapolis", "workweek_start_weekday": 0}))
    availability = checked(client.post(path + "/availability/import",
                          files={"file": ("availability.csv", "\n".join(availability_rows), "text/csv")},
                          data={"roster_id": roster["id"], "start_date": str(FIRST), "end_date": str(LAST)}))
    return roster["id"], availability["id"]


def confirm(client, path, review):
    return checked(client.post(f"{path}/{review['id']}/approval",
                               json={"reviewed_fingerprint": review["review_fingerprint"]}))


def demo(client):
    workspace, input_id, path = approve_input(client)
    context = {"workspace_id": workspace, "planning_input_id": input_id}
    failed = cap_from_chat(client, context, path, 31499)
    assert failed["status"] == "infeasible" and failed["infeasibility"]["minimum_budget_cents"] == 31500
    assert client.get(f"/api/jobs/{failed['id']}/results").status_code == 409
    funded = cap_from_chat(client, context, path, 31500)
    assert funded["status"] == "completed"
    source = checked(client.get(f"/api/jobs/{funded['id']}/results"))
    assert source["summary"]["uncovered_worker_slots"] == 0
    assert source["budget"]["total_wage_cent_minutes"] == 31500 * 60
    role_workbook = client.get(source["download_url"])
    role_workbook.raise_for_status()
    with BytesIO(role_workbook.content) as buffer:
        book = load_workbook(buffer, read_only=True)
        assert list(book["Requirement trace"].values)[1][:2] == ("budget_cents", 31500)
        book.close()

    path += "/workforce"
    roster_id, availability_id = roster_inputs(client, path)
    conditions = {"source_run_id": source["run_id"], "roster_id": roster_id, "availability_id": availability_id,
                  "coverage_policy": "required", "budget_cents": 31500}
    initial = checked(client.post(path + "/schedules", json=conditions))
    schedule = initial["schedule"]["id"]
    locks = [assignment["id"] for assignment in initial["result"]["assignments"][:2]]
    checked(client.post(f"{path}/schedules/{schedule}/approval", json={"protected_assignment_ids": locks}))
    chat = checked(client.post("/api/chat", json={"workspace_id": workspace, "workforce_schedule_id": schedule,
                           "message": "Maria cannot work 2026-02-05."}))
    changes = path + "/availability-changes"
    pending = checked(client.get(f"{changes}/{chat['action']['review_id']}"))
    assert pending["impact"]["protected_commitments"][0]["id"] == locks[0]
    applied = confirm(client, changes, pending)
    releases = path + "/commitment-releases"
    release = checked(client.post(releases, json={"availability_change_id": applied["id"], "reason": "Synthetic absence",
                      "assignments": [{"assignment_id": locks[0], "cancellation_pay_cents": 1125}]}))
    approved_release = confirm(client, releases, release)
    proposal = {**conditions, "parent_schedule_id": schedule, "availability_id": applied["approval"]["availability_id"],
                "availability_change_id": applied["id"], "release_id": approved_release["id"],
                "repair_objective": "minimum_disruption"}
    boundary = checked(client.post(path + "/schedules", json={**proposal, "budget_cents": 33124}))
    assert boundary["solver_status"] == "infeasible" and boundary["budget"]["minimum_budget_cents"] == 33125
    outcomes = {}
    for objective in ("minimum_disruption", "lowest_cost"):
        reply = checked(client.post(path + "/schedules", json={**proposal, "budget_cents": 33125,
                                     "repair_objective": objective}))
        result = reply["result"]
        assert result["total_wage_cent_minutes"] == 33125 * 60 and result["uncovered_worker_slots"] == 0
        assert locks[1] in {assignment["id"] for assignment in result["assignments"]}
        workbook = client.get(reply["schedule"]["download_url"])
        workbook.raise_for_status()
        with BytesIO(workbook.content) as buffer:
            book = load_workbook(buffer, read_only=True)
            assert "Protected commitments" in book.sheetnames
            book.close()
        outcomes[objective] = {"wage_cents": result["total_wage_cent_minutes"] // 60,
                               "uncovered_worker_intervals": result["uncovered_worker_slots"],
                               "repair": result["repair"]}
    prior = checked(client.get(f"{path}/schedules/{schedule}"))
    assert prior["schedule"]["status"] == "approved"
    return {"scope": {"location": "studio", "first": str(FIRST), "last": str(LAST)},
            "required_budget_rejected_cents": 31499, "required_budget_proven_minimum_cents": 31500,
            "named_parent_approved": True, "original_retained": True,
            "confirmed_cancellation_pay_cents": 1125, "minimum_repair_budget_cents": 33125,
            "repair_outcomes": outcomes, "trace_and_workbooks_reconciled": True}


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    with TemporaryDirectory(prefix="edelman-demo-") as directory:
        os.environ.update(WPA_CHAT_PROVIDER="disabled", WORKFORCE_AI_DB=str(Path(directory) / "local.sqlite"))
        from backend.main import app
        with TestClient(app) as client:
            evidence = demo(client)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(evidence, indent=2) + "\n")


if __name__ == "__main__":
    main()
