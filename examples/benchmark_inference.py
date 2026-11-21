"""Reproducible synthetic catalog, timing and M/M/1 checks. Run from the repository root."""

from time import perf_counter
import json

import sys
from datetime import timedelta
import pandas as pd

from inference_workflows import configuration, capacity_fixture, run, DAY, ROOT

sys.path.insert(0, str(ROOT / "src"))
from planning_engine.period_demand import Columns
from planning_engine.period_config import Configuration, validate_config
from planning_engine.transaction_timing import timing_evidence
from planning_engine.service_queue import simulate
from planning_engine.inference_contract import Queue


def benchmark():
    cfg = configuration()
    catalog = {
        f"sku_{i:03}": dict(group="sandwich" if i % 2 else "salad", codes=[f"sku_{i:03}"]) for i in range(300)
    }
    for group in ("sandwich", "salad"):
        cfg["product_groups"][group]["values"] = [k for k, v in catalog.items() if v["group"] == group]
    cfg["period_types"]["lunch"]["policy"]["mixes"]["food"]["products"] = catalog
    raw = pd.DataFrame(
        [
            dict(
                location="downtown",
                timestamp=f"{DAY - timedelta(days=i + 1)} 11:00:00",
                product=k,
                quantity=1,
                receipt=str(j),
                type="counter",
            )
            for i in range(28)
            for j, k in enumerate(catalog)
        ]
    )
    start = perf_counter()
    plan, _ = run(cfg, raw)
    first = perf_counter()
    timing = timing_evidence(
        validate_config(Configuration.model_validate(configuration())),
        capacity_fixture(),
        Columns(timestamp="timestamp", location="location"),
        "checkout",
        DAY - timedelta(days=9),
        DAY - timedelta(days=1),
    )
    second = perf_counter()
    mm1 = simulate(
        [15] * 120,
        [1] * 120,
        1800,
        Queue(arrivals="poisson", service="exponential", service_seconds=60, replications=20, seed=182),
    )
    return dict(
        catalog_products=300,
        source_lines=len(raw),
        api_seconds=round(first - start, 3),
        product_bucket_forecasts=len(plan["product_mix"][0]["forecast"]),
        calibration_days=plan["product_mix"][0]["calibration_days"],
        capacity_seconds=round(second - first, 3),
        plateaus=[p["rate"] for p in timing["derived_capacity"][0]["plateaus"]],
        simulation_seconds=round(perf_counter() - second, 3),
        mm1_wait_seconds=mm1["mean_wait_started_seconds"],
        mm1_mean_queue=mm1["mean_queue"],
        mm1_utilization=mm1["utilization"],
    )


if __name__ == "__main__":
    print(json.dumps(benchmark(), indent=2))
