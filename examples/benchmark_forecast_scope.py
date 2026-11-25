"""Profile the bundled synthetic coffee workflow through the local ASGI API."""
from __future__ import annotations

import argparse
from collections import defaultdict
from contextlib import ExitStack
from functools import wraps
import json
from pathlib import Path
import platform
from tempfile import TemporaryDirectory
import time
from unittest.mock import patch

from fastapi.testclient import TestClient


def result(response):
    response.raise_for_status()
    return response.json()


def profile():
    import backend.main as api
    import backend.planning_runs as runs
    from planning_engine import workflow

    root = api.ROOT
    config = json.loads((root / "configs/coffee_shop_demo.json").read_text())
    content = (root / "data/sample/coffee_shop_sales.xlsx").read_bytes()
    stages = defaultdict(list)

    def tracked(function, label):
        @wraps(function)
        def call(*args, **kwargs):
            started = time.perf_counter()
            try:
                return function(*args, **kwargs)
            finally:
                stages[label].append(time.perf_counter() - started)
        return call

    def measure(operation):
        stages.clear()
        started = time.perf_counter()
        value = operation()
        elapsed = time.perf_counter() - started
        return value, {"elapsed_seconds": elapsed, "stages": {
            label: {"calls": len(times), "seconds": sum(times)} for label, times in sorted(stages.items())
        }}

    def prepare(client):
        workspace = result(client.post("/api/workspaces"))["id"]
        raw = result(client.post("/api/raw-datasets", params={"workspace_id": workspace},
                                files={"file": ("coffee.xlsx", content)}))
        mapping = config["input_mapping"]
        mapped = result(client.post("/api/datasets/map", json={
            "workspace_id": workspace, "raw_id": raw["id"], "candidate_revision": raw["candidate_revision"],
            "config": config, **{key: mapping[key] for key in (
                "timestamp_column", "time_column", "location_column", "quantity_column", "datetime_format", "day_first"
            )},
        }))
        dataset = mapped["id"]
        revision = result(client.post(f"/api/workspaces/{workspace}/activate", json={
            "dataset_id": dataset, "config": config,
        }))["revision"]
        return {"workspace_id": workspace, "dataset_id": dataset, "revision": revision, "config": config,
                "settings": config["backtest_settings"]}

    def dashboard(client, context):
        job = result(client.post("/api/jobs", json=context))["id"]
        route = f"/api/jobs/{job}"
        deadline = time.monotonic() + 180
        while time.monotonic() < deadline:
            state = result(client.get(route))
            if state["status"] == "completed":
                return result(client.get(route + "/results"))
            if state["status"] != "queued" and state["status"] != "running":
                raise RuntimeError(state)
            time.sleep(0.05)
        raise TimeoutError("Coffee dashboard job did not complete")

    def send(client, context, message, previous=None):
        payload = {"message": message, **context}
        if previous:
            payload["conversation_id"] = previous["conversation_id"]
        reply = result(client.post("/api/chat", json=payload))
        if not reply["run_id"]:
            raise RuntimeError(reply)
        return reply

    def measures(answer):
        return {row["metric"]: row["value"] for row in answer["facts"] if row["run_id"] == answer["run_id"]}

    with ExitStack() as stack:
        for module, function, label in (
            (api, "active_input", "read_active_input"),
            (api, "validate_inputs", "validate_inputs"),
            (workflow, "rolling_backtest_models", "dashboard_backtest"),
            (workflow, "score_forecast", "dashboard_forecast"),
            (runs, "rolling_backtest_models", "scope_backtest"),
            (runs, "score_forecast", "scope_forecast"),
            (workflow, "optimize", "optimize"),
            (workflow, "write_plan_workbook", "dashboard_write_workbook"),
            (runs, "write_plan_workbook", "scope_write_workbook"),
            (runs, "with_run_metadata", "write_workbook_metadata"),
            (runs.DurableRunStore, "get", "read_saved_run"),
            (runs.DurableRunStore, "publish", "publish_run"),
        ):
            stack.enter_context(patch.object(module, function, tracked(getattr(module, function), label)))
        client = stack.enter_context(TestClient(api.app))
        context = prepare(client)
        plan, dashboard_timing = measure(lambda: dashboard(client, context))
        selected = {**context, "run_id": plan["run_id"]}
        summary, saved_timing = measure(lambda: send(
            client, selected, "Give me total demand, labor cost and paid hours for the next 3 days.",
        ))
        north, inherited_timing = measure(lambda: send(client, selected, "What about the North location?", summary))
        cap, cap_timing = measure(lambda: send(client, selected, "What if I reduce shift lead staffing to zero?", north))
        gaps, gaps_timing = measure(lambda: send(client, selected, "How many workers are missing?", cap))
        assert plan["run_id"] == summary["run_id"]
        assert north["run_id"] != summary["run_id"] and cap["run_id"] != north["run_id"]
        assert gaps["run_id"] == cap["run_id"]
        rows = [row for row in plan["forecast"] if row["location_id"] == "North"]
        shifts = [row for row in plan["shifts"] if row["location_id"] == "North"]
        assert all(row["scope"]["location"] == "North" for row in north["facts"])
        values = measures(north)
        assert values["demand_units"] == sum(row["prediction"] for row in rows)
        assert values["estimated_labor_cost"] == sum(row["estimated_labor_cost"] for row in shifts)
        assert values["paid_hours"] == sum(row["paid_hours"] * row["headcount"] for row in shifts)
        assert measures(gaps)["uncovered_worker_slots"] == len(rows) == 90
        assert client.get(summary["download_url"]).content == client.get(plan["download_url"]).content

        fresh_context = prepare(client)
        cold, cold_timing = measure(lambda: send(
            client, fresh_context, "Give me total demand, labor cost and paid hours for the next 3 days at North.",
        ))
        repeated, repeated_timing = measure(lambda: send(
            client, fresh_context, "Give me total demand, labor cost and paid hours for the next 3 days at North.", cold,
        ))
        assert measures(cold) == measures(repeated) == values
        assert cold["run_id"] == repeated["run_id"]
        return {"schema_version": 1, "platform": platform.platform(), "python": platform.python_version(),
                "forecast_runtime": runs.FORECAST_RUNTIME,
                "status": "passed", "timings": {"dashboard": dashboard_timing, "saved_summary": saved_timing,
                    "north_no_parent": cold_timing, "north_inherited": inherited_timing,
                    "north_saved_repeat": repeated_timing, "north_lead_cap": cap_timing, "saved_gaps": gaps_timing},
                "checks": {"all_sites": measures(summary), "north": values, "north_lead_cap": measures(gaps)}}


def main():
    import os
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    arguments = parser.parse_args()
    with TemporaryDirectory(prefix="workforce-scope-profile-") as state:
        os.environ["WORKFORCE_AI_DB"] = str(Path(state) / "isolated.sqlite")
        os.environ["WPA_CHAT_PROVIDER"] = "disabled"
        evidence = profile()
    arguments.output.parent.mkdir(parents=True, exist_ok=True)
    arguments.output.write_text(json.dumps(evidence, indent=2) + "\n")
    print(arguments.output)


if __name__ == "__main__":
    main()
