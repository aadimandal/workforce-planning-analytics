"""Evaluate fixed-shift demand policies under identical modeled expenditure."""
from __future__ import annotations

import argparse
from hashlib import sha256
import json
from math import ceil
from pathlib import Path
from time import perf_counter

import numpy as np

from examples.edelman_research_external_forecast import POLICIES, load_source

ROOT = Path(__file__).resolve().parents[1]
PROTOCOL = ROOT / "reports/edelman-breakthrough/external-protocol.md"
WEEKS = range(12, 36)
LOOKBACK = 12
HOURS_PER_WEEK = 168
BLOCK_HOURS = 4
PERCENTS = (100, 115, 130)
WAGE = 20
SEVERE = 2
POLICY_NAMES = ("seasonal_naive", "four_week_mean", "empirical_q80", "scenario_mean_loss")


def open_mask(key):
    hours = np.arange(HOURS_PER_WEEK) % 24
    return np.ones(HOURS_PER_WEEK, dtype=bool) if key == "seoul" else (hours >= 8) & (hours < 20)


def loss_curves(scenarios, maximum):
    levels = np.arange(1, maximum + 1)
    return np.maximum(scenarios[..., None] - levels, 0).sum(axis=(0, 2))


def allocate(loss, budget):
    """Choose the globally largest marginal gains with stable prefix-respecting ties."""
    blocks, levels = loss.shape
    additions = budget - blocks
    gains = loss[:, :-1] - loss[:, 1:]
    if not (0 <= additions <= blocks * (levels - 1) and np.all(gains >= 0)
            and np.all(gains[:, 1:] <= gains[:, :-1])):
        raise ValueError("The exact separable budget algorithm requires decreasing marginal gains.")
    choices = sorted((-gains[block, level], level, block)
                     for block in range(blocks) for level in range(levels - 1))
    allocation = np.ones(blocks, dtype=int)
    for _, level, block in choices[:additions]:
        assert allocation[block] == level + 1
        allocation[block] += 1
    return allocation


def verify_optimum(loss, allocation, budget):
    """Exchange certificate for an integer separable convex objective."""
    assert allocation.sum() == budget
    before = loss[np.arange(len(allocation)), allocation - 1].sum()
    for donor, capacity in enumerate(allocation):
        if capacity == 1:
            continue
        for target, staff in enumerate(allocation):
            if staff == loss.shape[1] or donor == target:
                continue
            swap = before + loss[donor, capacity - 2] - loss[donor, capacity - 1]
            swap += loss[target, staff] - loss[target, staff - 1]
            assert swap >= before


def exact_small_dp(loss, budget):
    """Enumerate the cumulative budget states independently of marginal allocation."""
    incumbents = {0: 0}
    for costs in loss:
        reduced = {}
        for current, total_cost in incumbents.items():
            for count, cost in enumerate(costs, 1):
                value = current + count
                if value <= budget:
                    objective = total_cost + cost
                    reduced[value] = min(reduced.get(value, float("inf")), objective)
        incumbents = reduced
    return incumbents[budget]


def modeled_inputs(history):
    return {
        "seasonal_naive": history[-1:],
        "four_week_mean": ((history[-4:].sum(axis=0, keepdims=True) + 3) // 4),
        "empirical_q80": np.quantile(history, .8, axis=0, method="higher", keepdims=True),
        "scenario_mean_loss": history,
    }


def plan(history, pct):
    blocks = history.shape[1]
    average_cost = history.sum() * pct / (len(history) * BLOCK_HOURS * 100)
    budget = max(blocks, ceil(average_cost))
    inputs = modeled_inputs(history)
    maximum = max(int(history.max()), ceil(budget / blocks))
    allocation = {}
    for name, scenario in inputs.items():
        loss = loss_curves(scenario, maximum)
        row = allocate(loss, budget)
        verify_optimum(loss, row, budget)
        allocation[name] = row
    return budget, allocation


def blocked_bootstrap(values):
    n, length = len(values), 4
    rng = np.random.default_rng(20261125)
    starts = rng.integers(0, n - length + 1, size=(10_000, ceil(n / length)))
    draws = (starts[..., None] + np.arange(length)).reshape(10_000, -1)[:, :n]
    return np.quantile(values[draws].mean(axis=1), (.025, .975)).tolist()


def summarize(rows):
    results = {}
    for pct in PERCENTS:
        baseline = [r["shortage_worker_hours"] for r in rows
                    if r["budget_percent"] == pct and r["policy"] == "seasonal_naive"]
        for policy in POLICY_NAMES:
            group = [r for r in rows if r["budget_percent"] == pct and r["policy"] == policy]
            shortages = np.array([r["shortage_worker_hours"] for r in group])
            differences = shortages - baseline
            hourly = np.asarray([v for r in group for v in r["hourly_shortage"]])
            positive = hourly[hourly > 0]
            results[f"{pct}:{policy}"] = {
                "weeks": len(group),
                "total_wages": sum(r["wages"] for r in group),
                "open_hours": len(hourly),
                "shortage_hours": int(shortages.sum()),
                "severe_hours": int((hourly >= SEVERE).sum()),
                "severe_hours_percent": float(100 * (hourly >= SEVERE).mean()),
                "worst_hour": int(hourly.max()),
                "hourly_shortage_p90": int(np.quantile(hourly, .9, method="higher")),
                "positive_hourly_shortage_p90": int(np.quantile(positive, .9, method="higher")) if len(positive) else 0,
                "mean_paired_weekly_shortage_difference_vs_naive": float(differences.mean()),
                "paired_weekly_block_bootstrap_interval": blocked_bootstrap(differences),
                "better_tied_worse_weeks_vs_naive": [int((differences < 0).sum()), int((differences == 0).sum()),
                                                    int((differences > 0).sum())],
            }
    return results


def run_source(key, path):
    source, metadata = load_source(key, path)
    values = source["demand_units"].to_numpy(dtype=int).reshape(-1, HOURS_PER_WEEK)
    mask = open_mask(key)
    capacity = POLICIES[key]["capacity"]
    observed = values[:, mask]
    workers = (observed + capacity - 1) // capacity
    demand_blocks = workers.reshape(len(values), -1, BLOCK_HOURS)
    result = []
    for week in WEEKS:
        history = demand_blocks[week - LOOKBACK:week]
        planned = [(pct, *plan(history, pct)) for pct in PERCENTS]
        actual = demand_blocks[week]
        origin = source.iloc[HOURS_PER_WEEK * week]["bucket_start"].isoformat()
        for pct, budget, policies in planned:
            for policy, staff in policies.items():
                shortage = np.maximum(actual - staff[:, None], 0)
                result.append({
                    "dataset": key, "week": week, "origin": origin,
                    "budget_percent": pct, "policy": policy, "paid_worker_hours": budget * BLOCK_HOURS,
                    "wages": budget * BLOCK_HOURS * WAGE, "staff_per_block": staff.tolist(),
                    "actual_workers_per_hour": actual.flatten().tolist(),
                    "hourly_shortage": shortage.flatten().tolist(),
                    "shortage_worker_hours": int(shortage.sum()),
                })
    for week in WEEKS:
        for pct in PERCENTS:
            group = [r for r in result if r["week"] == week and r["budget_percent"] == pct]
            assert len(set(r["wages"] for r in group)) == 1 and len(group) == len(POLICY_NAMES)
    return {"metadata": metadata, "comparisons": summarize(result), "rows": result}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--seoul", required=True, type=Path)
    parser.add_argument("--retail", required=True, type=Path)
    parser.add_argument("--out", required=True, type=Path)
    args = parser.parse_args()
    started = perf_counter()
    oracle = np.array([[8, 4, 1, 0], [7, 4, 2, 1], [5, 1, 0, 0]])
    for budget in range(3, 13):
        check = allocate(oracle, budget)
        assert oracle[np.arange(3), check - 1].sum() == exact_small_dp(oracle, budget)
    datasets = {key: run_source(key, path) for key, path in (("seoul", args.seoul), ("retail", args.retail))}
    result = {
        "protocol_sha256": sha256(PROTOCOL.read_bytes()).hexdigest(),
        "source_sha256": sha256(Path(__file__).read_bytes()).hexdigest(),
        "seconds": perf_counter() - started, "small_dynamic_program_checks": 10,
        "exchange_certificates": sum(len(data["rows"]) for data in datasets.values()),
        "datasets": datasets,
    }
    args.out.parent.mkdir(parents=True, exist_ok=True)
    with args.out.open("x") as stream:
        json.dump(result, stream, indent=2)
        stream.write("\n")
    print({key: data["comparisons"]["115:scenario_mean_loss"] for key, data in datasets.items()})


if __name__ == "__main__":
    main()
