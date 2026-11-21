"""Run a synthetic cross-period staffing preview against a local Workforce Planning API."""
import argparse
import json
from pathlib import Path
from urllib.request import Request, urlopen


def demonstrate(base_url):
    def post(route, payload):
        request = Request(base_url.rstrip("/") + route, data=json.dumps(payload).encode(),
                          headers={"Content-Type": "application/json"}, method="POST")
        with urlopen(request, timeout=60) as response:
            return json.load(response)

    config = Path(__file__).resolve().parents[1] / "configs/examples/restaurant_periods.json"
    workspace = post("/api/workspaces", {})
    base = "/api/operations/v1/workspaces/" + workspace["id"]
    day = "2026-01-16"
    prep = f"downtown/{day}/prep"
    lunch = f"downtown/{day}/lunch"
    horizon = dict(start=day, end=day, revision=0)
    proposal = post(base + "/proposals", {**horizon, "configuration": json.loads(config.read_text())})
    values = [
        dict(period_id=lunch, measure_id=measure, bucket_start=f"{day}T{hour:02d}:{minute:02d}:00",
             prediction=quantity if (hour, minute) == (11, 0) else 0)
        for measure, quantity in (("sandwich", 80), ("salad", 40))
        for hour in (11, 12, 13) for minute in (0, 30)
    ]
    preview = post(base + "/preview", {**horizon, "proposal_id": proposal["id"], "origin": "hypothetical",
                                       "values": values, "destination_ids": [prep], "compare": {"period_id": prep, "role": "cook"}})
    plan = preview["plan"]
    return dict(source=lunch, destination=prep, food_items=plan["trace"][0]["source_workload"],
                cooks_by_half_hour=plan["trace"][0]["headcount"], paid_hours=plan["paid_hours"],
                labor_cost=plan["labor_cost"], weighted_shortage=plan["weighted_shortage"],
                continuity=plan["continuity"], workbook=base_url + base + "/previews/" + preview["id"] + "/workbook")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--api", default="http://127.0.0.1:8000")
    print(json.dumps(demonstrate(parser.parse_args().api), indent=2))
