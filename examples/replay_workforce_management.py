"""Replay three synthetic manager workflows against the local Workforce AI API."""
from argparse import ArgumentParser
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from decimal import Decimal
from hashlib import sha256
from io import BytesIO, StringIO
from pathlib import Path
from tempfile import TemporaryDirectory
from time import monotonic, sleep
import csv
import json
import os

from fastapi.testclient import TestClient
from openpyxl import load_workbook


ZONE = "America/Indiana/Indianapolis"
FIRST = date(2026, 2, 2)


@dataclass(frozen=True)
class Case:
    id: str
    role: str
    wage_cents: int
    ratio: int
    units: str
    expected_demand: tuple[int, ...]


CASES = (
    Case("coffee", "barista", 1825, 5, "drinks", (4, 6, 6, 4)),
    Case("restaurant", "counter", 2225, 6, "orders", (5, 8, 8, 5)),
    Case("retail", "associate", 1900, 10, "transactions", (10, 17, 15, 8)),
)


def content(headers, rows):
    handle = StringIO(newline="")
    output = csv.writer(handle)
    output.writerow(headers)
    output.writerows(rows)
    return handle.getvalue()


def expect(response):
    response.raise_for_status()
    return response.json()


def approved_source(client, workspace, case, history_days):
    demand = [(case.id, f"{FIRST + timedelta(days=day)}T{clock}", amount)
              for day in range(history_days) for clock, amount in zip(("08:00", "08:30", "09:00", "09:30"), case.expected_demand)]
    file = content(("location_id", "bucket_start", "demand_units"), demand)
    data = expect(client.post("/api/datasets", params={"workspace_id": workspace}, files={"file": ("synthetic-demand.csv", file)}))
    endpoint = f"/api/workspaces/{workspace}"
    config = {"bucket_minutes": 30, "operating_hours": dict.fromkeys(map(str, range(7)), "08:00-10:00"),
              "roles": [{"role_id": case.role, "hourly_cost": case.wage_cents / 100, "maximum_headcount": 3}],
              "coverage_rules": [{"role_id": case.role, "type": "ratio", "demand_units_per_worker": case.ratio}],
              "shift_constraints": {"minimum_hours": 2, "maximum_hours": 2, "start_increment_minutes": 30},
              "backtest_settings": {"models": ["seasonal_median"], "predictive_intervals": False, "confidence_label": "Typical",
                                    "forecast_days": 7, "training_days": 21, "folds": 1, "evaluation_horizon_days": 7, "metric": "mae"}}
    active = expect(client.post(endpoint + "/activate", json={"dataset_id": data["id"], "config": config}))
    inputs = {"dataset_id": data["id"], "dataset_revision": active["revision"], "configuration_version": active["config_version"],
              "timezone": ZONE, "demand_units": case.units, "demand_definition": f"Synthetic {case.units} per half-hour",
              "observation_windows": [{"location_id": case.id, "start_date": FIRST.isoformat(),
                                       "end_date": (FIRST + timedelta(days=history_days - 1)).isoformat()}]}
    assessed = expect(client.post(endpoint + "/planning-inputs/assess", json=inputs))
    assert assessed["ready"], assessed
    accepted = expect(client.post(endpoint + "/planning-inputs", json={**inputs, "reviewed_fingerprint": assessed["fingerprint"]}))
    job = expect(client.post("/api/jobs", json={"workspace_id": workspace, "planning_input_id": accepted["id"]}))
    stop = monotonic() + 20
    while job["status"] in {"running", "queued"} and monotonic() < stop:
        sleep(.05)
        job = expect(client.get(f"/api/jobs/{job['id']}"))
    assert job["status"] == "completed", job
    return expect(client.get(f"/api/jobs/{job['id']}/results"))


def roster(client, endpoint, case, extra_wage_cents=0):
    from backend.workforce_inputs import ROSTER_COLUMNS

    employees = [(f"demo-{worker}", f"Demo worker {worker}", f"{case.id}:{case.role}", "",
                  f"{(case.wage_cents + markup) / 100:.2f}", 120, 120, 1200, "")
                 for worker, markup in ((1, extra_wage_cents), (2, 250))]
    body = content(ROSTER_COLUMNS, employees)
    return expect(client.post(endpoint + "/rosters/import", files={"file": ("synthetic-roster.csv", body)},
                              data={"timezone": ZONE, "workweek_start_weekday": 0}))


def availability(client, endpoint, case, roster_id):
    from backend.workforce_inputs import AVAILABILITY_COLUMNS

    dates = [date(2026, 3, 9) + timedelta(days=i) for i in range(9)]
    windows = [("availability", f"demo-{worker}", case.id, f"{day}T08:00", f"{day}T10:00", "", "")
               for day in dates for worker in (1, 2)]
    weekly = [("outside_plan", f"demo-{worker}", "", "", "", week, 0)
              for week in ("2026-03-09", "2026-03-16") for worker in (1, 2)]
    body = content(AVAILABILITY_COLUMNS, windows + weekly)
    return expect(client.post(endpoint + "/availability/import", files={"file": ("synthetic-availability.csv", body)},
                    data={"roster_id": roster_id, "start_date": dates[0].isoformat(), "end_date": dates[-1].isoformat()}))


def solve(client, endpoint, run, staff, time, **spec):
    start = monotonic()
    answer = expect(client.post(endpoint + "/schedules", json={"source_run_id": run["run_id"], "roster_id": staff["id"],
                                  "availability_id": time["id"], **spec}))
    return answer, monotonic() - start


def prove_workbook(client, schedule, path):
    downloaded = client.get(schedule["download_url"])
    downloaded.raise_for_status()
    path.write_bytes(downloaded.content)
    book = load_workbook(BytesIO(downloaded.content), read_only=True)
    assignments = iter(book["Employee assignments"].values)
    header = next(assignments)
    exact, planned_minutes = 0, 0
    for row in assignments:
        fields = dict(zip(header, row))
        begin, end = fields["Paid start"], fields["Paid end"]
        assert isinstance(begin, datetime) and isinstance(end, datetime)
        minutes = (end - begin) // timedelta(minutes=1)
        assert fields["Paid hours"] == minutes / 60
        exact += int(Decimal(str(fields["Applicable hourly wage (USD)"])) * 100) * minutes
        planned_minutes += minutes
    book.close()
    return {"file": path.name, "sha256": sha256(downloaded.content).hexdigest(), "wage_cent_minutes": exact,
            "paid_minutes": planned_minutes}


def replay(client, case, destination):
    workspace = expect(client.post("/api/workspaces", json={"name": f"Synthetic {case.id.title()} Demo"}))["id"]
    endpoint = f"/api/workspaces/{workspace}/workforce"
    baseline = approved_source(client, workspace, case, 35)
    staff = roster(client, endpoint, case)
    time = availability(client, endpoint, case, staff["id"])
    parent, parent_runtime = solve(client, endpoint, baseline, staff, time, coverage_policy="required")
    assert parent["result"]["uncovered_worker_slots"] == 0
    parent_id = parent["schedule"]["id"]
    locked = next(row for row in parent["result"]["assignments"] if row["worker_id"] == "demo-1" and row["coverage_start"].startswith("2026-03-11"))
    selected = {"protected_assignment_ids": [locked["id"]]}
    approved = expect(client.post(endpoint + f"/schedules/{parent_id}/approval", json=selected))
    baseline_budget_cents = parent["result"]["labor_cost_sixtieth_cents"] // 60
    strict, _ = solve(client, endpoint, baseline, staff, time, coverage_policy="required", budget_cents=baseline_budget_cents - 1)
    assert strict["solver_status"] == "infeasible" and strict["budget"]["minimum_budget_cents"] == baseline_budget_cents
    low, _ = solve(client, endpoint, baseline, staff, time, coverage_policy="minimize_shortages", budget_cents=baseline_budget_cents // 3)
    high, _ = solve(client, endpoint, baseline, staff, time, coverage_policy="minimize_shortages", budget_cents=baseline_budget_cents)
    frontier = expect(client.get(endpoint + f"/schedules/{high['schedule']['id']}/budget-alternatives"))["points"]
    assert len(frontier) == 2 and low["result"]["uncovered_worker_slots"] > high["result"]["uncovered_worker_slots"] == 0
    assert all(point["efficient"] for point in frontier)

    next_forecast = approved_source(client, workspace, case, 37)
    next_staff = roster(client, endpoint, case, extra_wage_cents=500)
    next_time = availability(client, endpoint, case, next_staff["id"])
    child, child_runtime = solve(client, endpoint, next_forecast, next_staff, next_time, parent_schedule_id=parent_id,
                                 coverage_policy="required")
    retained = next(row for row in child["result"]["assignments"] if row["id"] == locked["id"])
    assert retained["protected"] and retained["hourly_wage_cents"] == case.wage_cents
    final = expect(client.post(endpoint + f"/schedules/{child['schedule']['id']}/approval", json=selected))
    assert final["schedule"]["approval"]["commitments"] == approved["schedule"]["approval"]["commitments"]
    parent_book = prove_workbook(client, parent["schedule"], destination / f"{case.id}-approved-parent.xlsx")
    child_book = prove_workbook(client, child["schedule"], destination / f"{case.id}-approved-revision.xlsx")
    for book, data in ((parent_book, parent), (child_book, child)):
        assert book["wage_cent_minutes"] == data["result"]["labor_cost_sixtieth_cents"]
        assert book["paid_minutes"] == data["result"]["paid_hours"] * 60
    return {"case": case.id, "anonymous": baseline["summary"], "static": {"assumption": "one worker each open interval",
            "paid_minutes": 7 * 120, "wage_cent_minutes": 7 * 120 * case.wage_cents,
            "shortage_worker_intervals": sum(row["required_headcount"] > 1 for row in baseline["coverage"])},
            "parent": parent_book, "child": child_book, "proven_minimum_budget_cents": baseline_budget_cents,
            "protected_assignment": {"paid_minutes": locked["paid_minutes"], "preserved_hourly_wage_cents": retained["hourly_wage_cents"],
                                     "refreshed_hourly_wage_cents": case.wage_cents + 500},
            "budget_alternatives": frontier, "revision_comparison": child["result"]["comparison"],
            "parent_seconds": round(parent_runtime, 4), "child_seconds": round(child_runtime, 4)}


def main():
    args = ArgumentParser(description=__doc__)
    args.add_argument("--out", required=True, type=Path)
    output = args.parse_args().out
    output.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(prefix="synthetic-workforce-") as directory:
        os.environ["WORKFORCE_AI_DB"] = str(Path(directory) / "demo.sqlite")
        os.environ["WPA_CHAT_PROVIDER"] = "disabled"
        from backend.main import app

        with TestClient(app) as client:
            output.joinpath("workforce-industry-replay.json").write_text(
                json.dumps([replay(client, case, output) for case in CASES], indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
