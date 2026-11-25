"""Prepare a fresh fictional challenge workspace on an isolated local server."""
from argparse import ArgumentParser
import json
import os
from pathlib import Path
from urllib.parse import urlencode, urlsplit

import httpx

from examples.benchmark_adaptive_dialogue import checked
from examples.edelman_grand_workflow import import_workers
from examples.edelman_research_demo import FIRST, approve_input, complete


def seed(client, fixture):
    workspace, approved, path = approve_input(client)
    bundle = {"fixture": fixture, "workspace_id": workspace, "planning_input_id": approved}
    try:
        if fixture == "studio-roster":
            params = {"planning_input_id": approved, "location": "studio", "start_date": str(FIRST),
                      "horizon_days": 7, "coverage_policy": "require_full_coverage", "budget_cents": 32000}
            job = complete(client, client.post(path + "/adaptive/proposals", json=params))
            source = checked(client.get(f"/api/jobs/{job['id']}/results"))
            roster, availability = import_workers(client, path + "/workforce")
            schedules = path + "/workforce/schedules"
            candidate = checked(client.post(schedules, json={
                "source_run_id": source["run_id"], "roster_id": roster, "availability_id": availability,
                "coverage_policy": "required", "budget_cents": 32000,
            }))
            schedule = candidate["schedule"]["id"]
            assignments = sorted(candidate["result"]["assignments"], key=lambda row: row["shift_start"])
            protected = [row["id"] for row in assignments[:3]]
            approved_roster = checked(client.post(f"{schedules}/{schedule}/approval",
                                                 json={"protected_assignment_ids": protected}))
            if approved_roster["schedule"]["status"] != "approved":
                raise ValueError("The fictional roster fixture could not be approved")
            bundle.update({"schedule_id": schedule, "protected_assignment_ids": protected})
        code = checked(client.post(path + "/access-transfer"))["code"]
        return {**bundle, "private_browser_url": str(client.base_url)
                + "?" + urlencode({"workspace": workspace}) + "#" + urlencode({"access": code})}
    except (Exception, KeyboardInterrupt):
        client.delete(path)
        raise


def private_open(path, flags):
    return os.open(path, flags, 0o600)


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--fixture", required=True, choices=("studio-wage", "studio-roster"))
    parser.add_argument("--base-url", default="http://127.0.0.1:8000", help="Isolated local test server")
    parser.add_argument("--out", required=True, type=Path, help="A new private file outside the repository")
    args = parser.parse_args()
    address = urlsplit(args.base_url)
    if (address.scheme != "http" or address.hostname not in {"127.0.0.1", "::1", "localhost"}
            or address.username or address.password or address.path not in {"", "/"}
            or address.query or address.fragment):
        parser.error("Use a direct HTTP loopback URL for the isolated server")
    with open(args.out, "x", encoding="utf-8", opener=private_open) as output:
        with httpx.Client(base_url=args.base_url, trust_env=False, timeout=30) as client:
            output.write(json.dumps(seed(client, args.fixture), indent=2) + "\n")


if __name__ == "__main__":
    main()
