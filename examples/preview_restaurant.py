"""Run a synthetic cross-period staffing preview against a local Workforce Planning API."""
import argparse
import json
from http.cookiejar import CookieJar
from pathlib import Path
from urllib.request import HTTPCookieProcessor, Request, build_opener


def demonstrate(base_url, workbook_path=None):
    opener = build_opener(HTTPCookieProcessor(CookieJar()))

    def post(route, payload):
        request = Request(base_url.rstrip("/") + route, data=json.dumps(payload).encode(),
                          headers={"Content-Type": "application/json"}, method="POST")
        with opener.open(request, timeout=60) as response:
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
    workbook_url = base_url.rstrip("/") + base + "/previews/" + preview["id"] + "/workbook"
    output = Path(workbook_path or f"restaurant-{preview['id']}.xlsx")
    with opener.open(workbook_url, timeout=60) as response:
        output.write_bytes(response.read())
    return dict(source=lunch, destination=prep, food_items=plan["trace"][0]["source_workload"],
                cooks_by_half_hour=plan["trace"][0]["headcount"], paid_hours=plan["paid_hours"],
                labor_cost=plan["labor_cost"], weighted_shortage=plan["weighted_shortage"],
                continuity=plan["continuity"], workbook=workbook_url, workbook_file=str(output.resolve()))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--api", default="http://127.0.0.1:8000")
    parser.add_argument("--workbook", type=Path, help="Local destination for the authenticated workbook download")
    args = parser.parse_args()
    print(json.dumps(demonstrate(args.api, args.workbook), indent=2))
