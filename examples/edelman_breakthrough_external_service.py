"""Compare matched modeled retail waits using the fixed-budget capacity schedules."""
from __future__ import annotations

import argparse
from collections import defaultdict
from hashlib import sha256
import json
from pathlib import Path
from time import perf_counter

import numpy as np

from examples.edelman_breakthrough_external_forecast import (
    BLOCK_HOURS, HOURS_PER_WEEK, blocked_bootstrap, open_mask,
)
from examples.edelman_research_external_forecast import load_source
from examples.edelman_research_external_queue import TARGET_SECONDS, WIDTH, random_inputs, verify_constant_capacity
from planning_engine.service_queue import trajectory

ROOT = Path(__file__).resolve().parents[1]
PROTOCOL = ROOT / "reports/edelman-breakthrough/external-service-protocol.md"
MEAN_SECONDS = (900, 1200, 1500)
REPLICATIONS = 16
SEED = 20261125


def compare(weeks, masks, raw_volumes):
    rng = np.random.default_rng(SEED)
    rows = []
    waits = defaultdict(list)
    for week, selected in sorted(weeks.items()):
        spans = {row["policy"]: np.zeros(HOURS_PER_WEEK, dtype=int) for row in selected}
        assert len(selected) == 4 and len(spans) == 4 and len(set(row["wages"] for row in selected)) == 1
        for row in selected:
            spans[row["policy"]][masks] = np.repeat(row["staff_per_block"], BLOCK_HOURS)
            assert spans[row["policy"]].sum() == row["paid_worker_hours"]
        observed = raw_volumes[week]
        for replication in range(REPLICATIONS):
            arrivals, multipliers = random_inputs(observed, rng)
            if replication == 0:
                for capacity in (1, 3):
                    verify_constant_capacity(arrivals, multipliers * 1200, HOURS_PER_WEEK, capacity)
            for seconds in MEAN_SECONDS:
                duration = seconds * multipliers
                for row in selected:
                    policy = row["policy"]
                    result = trajectory(arrivals, duration, spans[policy], WIDTH, 0)
                    first = result["first"]
                    started = np.isfinite(first)
                    delays = first[started] - arrivals[started]
                    completed = len(result["completions"])
                    remaining = result["waiting"] + result["in_service"]
                    assert completed + remaining == len(arrivals) and min(delays, default=0) >= 0
                    waits[seconds, policy].extend(delays.tolist())
                    rows.append({
                        "week": week, "policy": policy, "service_mean_seconds": seconds,
                        "replication": replication, "assumed_wages": row["wages"],
                        "arrivals": len(arrivals), "started": int(started.sum()),
                        "started_inside_target": int((delays <= TARGET_SECONDS).sum()),
                        "completed": completed, "unfinished_at_week_end": remaining,
                    })
    return rows, waits


def summarize(rows, waits):
    result = {}
    grouped = defaultdict(list)
    for row in rows:
        grouped[row["service_mean_seconds"], row["policy"]].append(row)
    for (seconds, policy), reports in grouped.items():
        weekly = defaultdict(list)
        baseline = defaultdict(list)
        for row in reports:
            weekly[row["week"]].append(row)
        for row in grouped[seconds, "seasonal_naive"]:
            baseline[row["week"]].append(row)

        def start_rate(group):
            return sum(row["started_inside_target"] for row in group) / sum(row["arrivals"] for row in group)

        differences = np.array([start_rate(weekly[week]) - start_rate(baseline[week]) for week in sorted(weekly)])
        result[f"{seconds}:{policy}"] = {
            "replicated_policy_paths": len(reports),
            "wages_for_all_weeks": sum(stack[0]["assumed_wages"] for stack in weekly.values()),
            "mean_unfinished_at_close": float(np.mean([row["unfinished_at_week_end"] for row in reports])),
            "completed_per_open_hour": sum(row["completed"] for row in reports) / (len(reports) * 84),
            "share_of_all_arrivals_started_within_10_minutes": start_rate(reports),
            "p95_wait_minutes_among_started": float(np.quantile(waits[seconds, policy], .95) / 60),
            "mean_paired_weekly_share_difference_vs_naive": float(differences.mean()),
            "paired_weekly_block_bootstrap_interval": blocked_bootstrap(differences),
        }
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--retail", type=Path, required=True)
    parser.add_argument("--forecast", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    started = perf_counter()
    forecast_data = json.loads(args.forecast.read_text())
    counts, metadata = load_source("retail", args.retail)
    rows = forecast_data["datasets"]["retail"]["rows"]
    weeks = defaultdict(list)
    for row in rows:
        if row["budget_percent"] == 115:
            weeks[row["week"]].append(row)
    assert len(weeks) == 24
    all_volume = counts["demand_units"].to_numpy(dtype=int).reshape(-1, HOURS_PER_WEEK)
    mask = open_mask("retail")
    output, waits = compare(weeks, mask, all_volume)
    summary = {
        "seconds": perf_counter() - started, "primary_model_inputs": metadata,
        "forecast_receipt_sha256": sha256(args.forecast.read_bytes()).hexdigest(),
        "protocol_sha256": sha256(PROTOCOL.read_bytes()).hexdigest(),
        "source_sha256": sha256(Path(__file__).read_bytes()).hexdigest(),
        "service_means_seconds": MEAN_SECONDS, "replications": REPLICATIONS,
        "trajectory_count": len(output), "constant_capacity_cross_checks": len(weeks) * 2,
        "comparisons": summarize(output, waits), "rows": output,
    }
    with args.out.open("x") as file:
        file.write(json.dumps(summary, indent=2) + "\n")
    print(json.dumps(summary["comparisons"], indent=2))


if __name__ == "__main__":
    main()
