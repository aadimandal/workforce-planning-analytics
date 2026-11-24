"""Replay the November audit against a genuine local Ollama model and the application API.

Run from the repository root with `python -m examples.replay_grounded_chat`. Output is JSON.
The local Ollama instance must have qwen2.5:7b or the chosen WPA_CHAT_MODEL installed.
"""
from datetime import datetime, timedelta
from io import BytesIO
import json
import os
import time
from unittest.mock import patch
from urllib.parse import urlparse

import pandas as pd


def audit_fixture():
    first = datetime(2026, 1, 12, 8)
    rows = [(loc, first + timedelta(days=day, minutes=30 * slot), base + day % 7 + slot % 4)
            for day in range(56) for loc, base in [("north", 6), ("south", 10)] for slot in range(8)]
    config = {
        "bucket_minutes": 30, "operating_hours": {str(d): "08:00-12:00" for d in range(7)},
        "roles": [{"role_id": "trainer", "hourly_cost": 18, "maximum_headcount": 8},
                  {"role_id": "manager", "hourly_cost": 25, "maximum_headcount": 1}],
        "coverage_rules": [{"role_id": "trainer", "type": "ratio", "demand_units_per_worker": 5},
                           {"role_id": "manager", "type": "static", "minimum_headcount": 1}],
        "fixed_coverage_windows": [],
        "shift_constraints": {"minimum_hours": 2, "maximum_hours": 4, "start_increment_minutes": 30},
        "backtest_settings": {"training_days": 28, "folds": 2, "models": ["seasonal_median"], "metric": "mae"},
    }
    return pd.DataFrame(rows, columns=["location_id", "bucket_start", "demand_units"]), config


def main():
    os.environ["WPA_CHAT_PROVIDER"] = "ollama"
    endpoint = os.environ.get("WPA_CHAT_BASE_URL", "http://127.0.0.1:11434/v1")
    if urlparse(endpoint).hostname not in ("localhost", "127.0.0.1", "::1"):
        raise ValueError("This replay expects a loopback Ollama service.")
    from fastapi.testclient import TestClient
    from backend.main import app
    from backend.chat.providers import OpenAICompatibleProvider
    from backend.planning_runs import effective_settings

    raw_responses = []
    original = OpenAICompatibleProvider.complete

    def trace(instance, *args):
        output = original(instance, *args)
        raw_responses.append(output)
        return output

    with TestClient(app) as client, patch.object(OpenAICompatibleProvider, "complete", trace):
        def checked(response):
            response.raise_for_status()
            return response.json()

        data, config = audit_fixture()
        workspace = checked(client.post("/api/workspaces"))["id"]
        dataset = checked(client.post("/api/datasets", params={"workspace_id": workspace},
                          files={"file": ("synthetic.csv", BytesIO(data.to_csv(index=False).encode()), "text/csv")}))["id"]
        revision = checked(client.post(f"/api/workspaces/{workspace}/activate", json={"dataset_id": dataset, "config": config}))["revision"]
        context = dict(workspace_id=workspace, dataset_id=dataset, revision=revision, config=config, settings=effective_settings(config))
        job = checked(client.post("/api/jobs", json=context))["id"]
        deadline = time.monotonic() + 120
        while time.monotonic() < deadline:
            status = checked(client.get(f"/api/jobs/{job}"))
            if status["status"] == "completed":
                break
            if status["status"] == "failed":
                raise RuntimeError(status["error"])
            time.sleep(0.1)
        dashboard = checked(client.get(f"/api/jobs/{job}/results"))
        context["run_id"] = dashboard["run_id"]
        conversation = None
        exchanges = []
        for question in ("For next week across all locations, use the planner to give me the total expected demand, total labor cost and paid hours.",
                         "What about north only, for that same week? Give me those same three numbers.",
                         "And Saturday?", "Increase bookings by 20%.", "How many workers are missing?",
                         "Show me labor cost for the non-existent Paris location next week."):
            before = len(raw_responses)
            started = time.monotonic()
            reply = checked(client.post("/api/chat", json={**context, "conversation_id": conversation, "message": question}))
            exchanges.append(dict(question=question, seconds=round(time.monotonic() - started, 3), model_responses=raw_responses[before:], application_reply=reply))
            conversation = reply["conversation_id"]
        print(json.dumps(dict(model=os.environ.get("WPA_CHAT_MODEL", "qwen2.5:7b"), dashboard=dashboard["summary"],
                              dashboard_run_id=dashboard["run_id"], exchanges=exchanges), indent=2))
        if not raw_responses:
            raise RuntimeError("No response from a live model.")
        for i, expected in enumerate(((1400, 4451, 225.5), (588, 2014, 101))):
            facts = {fact["metric"]: fact["value"] for fact in exchanges[i]["application_reply"]["facts"]}
            actual = tuple(facts[key] for key in ("demand_units", "estimated_labor_cost", "paid_hours"))
            if actual != expected:
                raise AssertionError((i, actual, expected))
        assert exchanges[0]["application_reply"]["run_id"] == dashboard["run_id"]
        assert exchanges[1]["application_reply"]["run_id"] != dashboard["run_id"]
        saturday, scenario, coverage = [exchanges[i]["application_reply"] for i in (2, 3, 4)]
        assert saturday["scope"]["location"] == "north" and saturday["scope"]["days"] == 1
        assert scenario["assumptions"]["demand_change_pct"] == 20
        assert scenario["run_id"] == coverage["run_id"] and scenario["run_id"] != saturday["run_id"]
        assert {f["metric"]: f["value"] for f in scenario["facts"] if f["run_id"] == scenario["run_id"]}["demand_units"] == 120
        assert not exchanges[-1]["application_reply"]["facts"]



if __name__ == "__main__":
    main()
