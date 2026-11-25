"""Replay structured entry and conversation through the same local planner, then repair a named schedule."""
from argparse import ArgumentParser
from hashlib import sha256
from io import BytesIO
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory

from fastapi.testclient import TestClient
from openpyxl import load_workbook

from examples.benchmark_adaptive_dialogue import checked
from examples.edelman_research_demo import FIRST, LAST, approve_input, complete, confirm, dates, studio_config, studio_demand


def solve(client, path, values):
    job = complete(client, client.post(path + "/adaptive/proposals", json=values))
    results_path = f"/api/jobs/{job['id']}/results"
    if job["status"] == "infeasible":
        assert client.get(results_path).status_code == 409
        return {"status": "infeasible", "minimum_budget_cents": job["infeasibility"]["minimum_budget_cents"]}, None
    assert job["status"] == "completed", job
    result = checked(client.get(results_path))
    fingerprint = sha256(json.dumps({key: result[key] for key in ("forecast", "shifts")},
                                    sort_keys=True).encode()).hexdigest()
    return {"status": "completed", "wages_cent_minutes": result["budget"]["total_wage_cent_minutes"],
            "uncovered_worker_intervals": result["summary"]["uncovered_worker_slots"],
            "scope": result["scope"], "forecast_and_shifts_sha256": fingerprint}, result


def workbook_rows(client, url, names):
    response = client.get(url)
    response.raise_for_status()
    with BytesIO(response.content) as buffer:
        book = load_workbook(buffer, read_only=True, data_only=False)
        try:
            return {name: list(book[name].values) for name in names}
        finally:
            book.close()


def compare_entry_methods(client, workspace, input_id, path):
    context = {"workspace_id": workspace, "planning_input_id": input_id, "provider": {"mode": "rules"}}
    structured = {"planning_input_id": input_id, "coverage_policy": "require_full_coverage", "location": "studio",
                  "start_date": str(FIRST), "horizon_days": 7}
    transcript = "At studio, cap payroll at 314.99 USD from 2026-02-05 to 2026-02-11 and require full coverage."
    pairs = []
    for message, cap in ((transcript, 31499), ("Actually make that $315.00.", 31500)):
        if pairs:
            context["conversation_id"] = conversation_id
        reply = checked(client.post("/api/chat", json={**context, "message": message}))
        assert reply["run_id"] is None, reply
        conversation_id = reply["conversation_id"]
        action = reply["action"]
        expected = {**structured, "budget_cents": cap}
        observed = {key: action[key] for key in expected if key != "planning_input_id"}
        assert expected == {"planning_input_id": input_id, **observed}, action
        manual, _ = solve(client, path, expected)
        conversational, source = solve(client, path, {**observed, "planning_input_id": input_id,
                                                       "formulation_ref": action["formulation_ref"]})
        assert manual == conversational
        pairs.append({"message": message, "normalized_inputs": {key: value for key, value in expected.items()
                                                               if key != "planning_input_id"},
                      "structured_result": manual, "conversation_result": conversational})
    assert pairs[0]["conversation_result"]["minimum_budget_cents"] == 31500
    assert pairs[1]["conversation_result"]["wages_cent_minutes"] == 31500 * 60
    rows = workbook_rows(client, source["download_url"], ("Requirement trace",))["Requirement trace"]
    field, value = rows[0].index("field"), rows[0].index("value")
    assert any((row[field], row[value]) == ("budget_cents", 31500) for row in rows[1:])
    return pairs, source


def worker_tables():
    from backend.workforce_inputs import AVAILABILITY_COLUMNS, ROSTER_COLUMNS

    roster = [",".join(ROSTER_COLUMNS)]
    availability = [",".join(AVAILABILITY_COLUMNS)]
    workers = (("maria", "Maria Reed", 18), ("jordan", "Jordan Green", 20), ("riley", "Riley King", 24))
    for identifier, name, wage in workers:
        roster.append(f"{identifier},{name},studio:coach,coaching,{wage}.00,150,150,1500,0")
        for day in dates(FIRST, 7):
            if identifier == "maria" and str(day) == "2026-02-06":
                continue
            availability.append(f"availability,{identifier},studio,{day}T07:45,{day}T10:15,,")
        for week in ("2026-02-02", "2026-02-09"):
            availability.append(f"outside_plan,{identifier},,,,{week},0")
    return "\n".join(roster) + "\n", "\n".join(availability) + "\n"


def import_workers(client, path):
    roster, availability = worker_tables()
    imported = checked(client.post(path + "/rosters/import",
        files={"file": ("staff.csv", roster, "text/csv")},
        data={"timezone": "America/Indiana/Indianapolis", "workweek_start_weekday": 0}))
    windows = checked(client.post(path + "/availability/import",
        files={"file": ("availability.csv", availability, "text/csv")},
        data={"roster_id": imported["id"], "start_date": str(FIRST), "end_date": str(LAST)}))
    return imported["id"], windows["id"]


def named_repair(client, workspace, source, path):
    roster, availability = import_workers(client, path)
    schedules = path + "/schedules"
    changes = path + "/availability-changes"
    releases = path + "/commitment-releases"
    values = {"source_run_id": source["run_id"], "roster_id": roster, "availability_id": availability,
              "coverage_policy": "required", "budget_cents": 32000}
    parent = checked(client.post(schedules, json=values))
    parent_id = parent["schedule"]["id"]
    first, second, preserve = sorted(parent["result"]["assignments"], key=lambda row: row["shift_start"])[:3]
    assert [row["worker_id"] for row in (first, second, preserve)] == ["maria", "jordan", "maria"]
    assert parent["result"]["budget"]["total_wage_cent_minutes"] == 32000 * 60
    approval = checked(client.post(f"{schedules}/{parent_id}/approval",
                                   json={"protected_assignment_ids": [row["id"] for row in (first, second, preserve)]}))
    assert approval["schedule"]["status"] == "approved"
    statement = "Employee ID maria cannot work 2026-02-05; Employee ID jordan cannot work 2026-02-06."
    reply = checked(client.post("/api/chat", json={"workspace_id": workspace, "workforce_schedule_id": parent_id,
                           "provider": {"mode": "rules"}, "message": statement}))
    assert reply["run_id"] is None
    review = checked(client.get(f"{changes}/{reply['action']['review_id']}"))
    assert {row["id"] for row in review["impact"]["protected_commitments"]} == {first["id"], second["id"]}
    assert checked(client.get(path))["availability"]["id"] == availability
    applied = confirm(client, changes, review)
    assert checked(client.get(path))["availability"]["version"] == 2
    repair = {**values, "parent_schedule_id": parent_id, "availability_id": applied["approval"]["availability_id"],
              "availability_change_id": review["id"], "repair_objective": "minimum_disruption"}
    conflict = checked(client.post(schedules, json=repair))
    assert conflict["code"] == "protected_commitment_conflict"
    exact = [{"assignment_id": row["id"], "cancellation_pay_cents": cents}
             for row, cents in ((first, 1125), (second, 875))]
    release = checked(client.post(releases, json={"availability_change_id": review["id"],
                                                 "reason": "Two synthetic staff absences", "assignments": exact}))
    confirm(client, releases, release)
    repair = {**repair, "release_id": release["id"]}
    below = checked(client.post(schedules, json={**repair, "budget_cents": 35499}))
    assert below["solver_status"] == "infeasible" and below["budget"]["minimum_budget_cents"] == 35500
    comparison = {}
    for objective in ("minimum_disruption", "lowest_cost"):
        child = checked(client.post(schedules, json={**repair, "repair_objective": objective, "budget_cents": 35500}))
        result = child["result"]
        assert result["uncovered_worker_slots"] == 0 and result["total_wage_cent_minutes"] == 35500 * 60
        assert result["repair"]["changed_assignments"] == 4
        comparison[objective] = {"wages_cents": result["total_wage_cent_minutes"] // 60,
                                 "uncovered_worker_intervals": result["uncovered_worker_slots"],
                                 "assignment_edits": result["repair"]["changed_assignments"]}
        if objective == "minimum_disruption":
            chosen = child["schedule"]

    assert checked(client.get(f"{schedules}/{parent_id}"))["schedule"]["status"] == "approved"
    approved = checked(client.post(f"{schedules}/{chosen['id']}/approval",
                                   json={"protected_assignment_ids": [preserve["id"]]}))["schedule"]
    rows = workbook_rows(client, approved["download_url"],
                         ("Schedule overview", "Released commitments", "Protected commitments", "Availability requirements"))
    assert dict(rows["Schedule overview"])["Total modeled wage cost including cancellation pay (USD)"] == 355
    assert len(rows["Released commitments"]) == 3 and len(rows["Protected commitments"]) == 2
    assert {row[7] for row in rows["Availability requirements"][1:]} == {"maria", "jordan"}
    assert {row[8] for row in rows["Availability requirements"][1:]} == {clause.strip() for clause in statement.split(";")}
    assert all(row[0] == statement and row[-1] == applied["approval"]["availability_id"]
               for row in rows["Availability requirements"][1:])
    assert checked(client.get(f"{releases}/{release['id']}"))["status"] == "applied"
    return {"parent_wages_cents": 32000, "affected_workers": ["maria", "jordan"], "published_availability_versions": 1,
            "protected_release_required": True, "authorized_cancel_pay_cents": [1125, 875],
            "repair_minimum_cents": 35500, "repair_cases": comparison, "unrelated_commitments_preserved": 1,
            "workbook_reconciled": True}


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--out", required=True, type=Path)
    parser.add_argument("--fixtures", action="store_true", help="Write the four fictional studio input files instead of running the workflow.")
    args = parser.parse_args()
    with TemporaryDirectory(prefix="edelman-grand-workflow-") as directory:
        os.environ.update(WPA_CHAT_PROVIDER="disabled", WPA_GEMINI_ENABLED="0", WORKFORCE_AI_DB=str(Path(directory) / "local.sqlite"))
        from backend.main import app
        if args.fixtures:
            roster, availability = worker_tables()
            args.out.mkdir(parents=True, exist_ok=True)
            for name, content in {"studio.csv": studio_demand(), "configuration.json": json.dumps(studio_config(), indent=2) + "\n",
                                  "studio-roster.csv": roster, "studio-availability.csv": availability}.items():
                (args.out / name).write_text(content, encoding="utf-8")
            return
        with TestClient(app) as client:
            workspace, input_id, path = approve_input(client)
            pairs, source = compare_entry_methods(client, workspace, input_id, path)
            evidence = {"kind": "synthetic engineering replay; zero participants",
                        "same_optimizer_pairs": pairs, "named_repair": named_repair(client, workspace, source, path + "/workforce")}
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(evidence, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
