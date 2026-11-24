"""Synthetic operational-inference examples. Run from the repository root with the backend dependencies."""

import json
import heapq
import sys
from datetime import date, timedelta
from pathlib import Path
from urllib.parse import urlencode

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
DAY = date(2026, 2, 1)
PREP = f"downtown/{DAY}/prep"
LUNCH = f"downtown/{DAY}/lunch"


def configuration():
    cfg = json.loads((ROOT / "configs/examples/restaurant_periods.json").read_text())
    cfg["locations"].pop("north")
    cfg["product_groups"]["sandwich"]["values"] = ["turkey", "chicken"]
    cfg["measures"]["food"] = {**cfg["measures"]["sandwich"], "include_groups": ["sandwich", "salad"]}
    mix = dict(
        parent="food",
        unit="items",
        sku_column="product",
        quantity_column="quantity",
        outputs=["sandwich", "salad"],
        products={
            k: dict(group=g, codes=[k])
            for k, g in (("chicken", "sandwich"), ("turkey", "sandwich"), ("salad", "salad"))
        },
        draws=16,
        folds=4,
    )
    station = dict(
        name="Checkout",
        role="cashier",
        measure="orders",
        transaction_id="receipt",
        transaction_type_column="type",
        delayed_types=["online"],
        assumptions=dict(
            arrivals="scheduled_batch",
            service_seconds=120,
            server_candidates=[1, 2, 3],
            replications=3,
            wait_target_seconds=120,
            max_wait_exceedance=0,
        ),
    )
    lunch = cfg["period_types"]["lunch"]["policy"]
    lunch.update(mixes={"food": mix}, stations={"checkout": station})
    return cfg


def restaurant(days=28):
    rows = []
    for n in range(days):
        day = DAY - timedelta(days=days - n)
        for i, (product, quantity) in enumerate(
            [("turkey", 40), ("chicken", 40), ("salad", 20), ("salad", 20), ("bottle", 15), ("bottle", 15)]
        ):
            rows.append(
                dict(
                    location="downtown",
                    timestamp=f"{day} 11:00:{i:02d}",
                    product=product,
                    quantity=quantity,
                    receipt=str(i),
                    type="counter",
                )
            )
    return pd.DataFrame(rows)


def capacity_fixture(arrival_limited=False):
    """Three repeated speeds. Busy servers take 180 s; in the negative control three servers receive sparse arrivals."""
    rows = []
    for i in range(9):
        day = DAY - timedelta(days=9 - i)
        level = i % 3 + 1
        n = 3 if arrival_limited else level
        # Saturated runs have an opening backlog and staggered service starts.
        # The control sends one arrival just in time to produce each same completion.
        servers = [-180.0 if arrival_limited else -180.0 + k * 180 / level for k in range(n)]
        heapq.heapify(servers)
        for j in range(60 * level):
            arrival = j * 180 / level - 180.0 if arrival_limited else -360.0
            started = max(arrival, heapq.heappop(servers))
            finished = started + 180.0
            heapq.heappush(servers, finished)
            stamp = pd.Timestamp(f"{day} 11:00") + pd.Timedelta(seconds=finished)
            rows.append(
                dict(
                    location="downtown",
                    timestamp=stamp.isoformat(),
                    receipt=str(j),
                    product="turkey",
                    quantity=1,
                    type="counter",
                    synthetic_servers=n,
                    synthetic_wait_seconds=started - arrival,
                )
            )
    return pd.DataFrame(rows)


def run(config=None, transactions=None, api=None, explorer=False):
    from fastapi.testclient import TestClient
    from httpx import Client
    from backend.main import app

    with Client(base_url=api, timeout=120) if api else TestClient(app) as client:
        wid = client.post("/api/workspaces").json()["id"]
        base = "/api/operations/v1/workspaces/" + wid

        def post(route, payload):
            r = client.post(base + route, json=payload)
            r.raise_for_status()
            return r.json()

        span = dict(start=str(DAY), end=str(DAY))
        proposal = post(
            "/proposals", dict(**span, revision=0, configuration=config if config is not None else configuration())
        )
        post("/proposals/" + proposal["id"] + "/apply", dict(revision=0, approved=True))
        rows = restaurant() if transactions is None else transactions
        upload = client.post(
            "/api/raw-datasets",
            params={"workspace_id": wid},
            files={"file": ("orders.csv", rows.to_csv(index=False), "text/csv")},
        ).json()
        source = dict(
            raw_id=upload["id"],
            candidate_revision=upload["candidate_revision"],
            columns=dict(timestamp="timestamp", location="location"),
            revision=1,
        )
        observed = dict(start=str(DAY - timedelta(days=28)), end=str(DAY - timedelta(days=1)))
        timing = post("/timing", dict(**source, **observed, station_id="checkout"))
        candidate = post("/prepare", dict(**source, complete_observations=[dict(location="downtown", **observed)]))
        active = post(
            "/activate",
            dict(revision=1, candidate_revision=source["candidate_revision"], candidate_id=candidate["id"]),
        )
        result = post(
            "/preview",
            dict(
                **span,
                revision=1,
                **active,
                origin="forecast",
                destination_ids=[PREP, LUNCH],
                joint_workload_quantile=0.9,
                joint_workload_rules=["lunch_prep"],
            ),
        )
        if explorer:
            handoff = client.post(f"/api/workspaces/{wid}/access-transfer")
            handoff.raise_for_status()
            query = urlencode({"workspace": wid, "preview": result["id"]})
            fragment = urlencode({"access": handoff.json()["code"]})
            print(f"http://127.0.0.1:5173/?{query}#{fragment}")
        return result, timing


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--api", help="Optional base URL of a running local FastAPI server")
    parser.add_argument("--explorer", action="store_true", help="Create a browsable completed run with repeated throughput levels")
    args = parser.parse_args()
    if args.explorer and not args.api:
        parser.error("--explorer needs --api pointing to the running planner")
    transactions = None
    if args.explorer:
        regular = restaurant()
        cutoff = str(DAY - timedelta(days=9))
        transactions = pd.concat([regular.loc[regular.timestamp.str[:10] < cutoff], capacity_fixture()[regular.columns]])
    result, timing = run(api=args.api, transactions=transactions, explorer=args.explorer)
    print(
        json.dumps(
            dict(
                paid_hours=result["plan"]["paid_hours"],
                labor_cost=result["plan"]["labor_cost"],
                shortage=result["plan"]["weighted_shortage"],
                queue_target_met=next(iter(result["plan"]["queue_validation"].values()))["target_met"],
                products=result["product_mix"][0]["forecast"][:3],
                observed_days=len(timing["observed"]["periods"]),
            ),
            indent=2,
        )
    )
