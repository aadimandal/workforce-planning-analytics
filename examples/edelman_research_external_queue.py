"""Evaluate modeled fulfillment capacity on held retail invoice demand."""
from __future__ import annotations

import argparse
from collections import defaultdict
from hashlib import file_digest
import json
from math import ceil, exp, log1p, sqrt
from pathlib import Path
from time import perf_counter

import numpy as np
import pandas as pd

from planning_engine.service_queue import trajectory


WIDTH = 3600
TARGET_SECONDS = 600
TARGET_RATE = .90
SERVICE_MEANS = (120, 180, 240)
NOMINAL_MEAN = 180
OPEN_HOURS_PER_WEEK = 84
REPLICATIONS = 32
SEED = 20261125
WAGE = 20
BUDGET_EXTRA_HOURS = 10


def stationary_probability(rate, servers):
    """Probability that an M/M/c stationary wait is within the service target."""
    mean_service_rate = WIDTH / NOMINAL_MEAN
    load = rate / mean_service_rate
    utilization = load / servers
    if utilization >= 1:
        return 0.0
    if load == 0:
        return 1.0
    # Erlang B recurrence, transformed to Erlang C without large factorials.
    blocking = 1.0
    for server in range(1, servers + 1):
        product = load * blocking
        blocking = product / (server + product)
    waited = blocking / (1 - utilization + utilization * blocking)
    return 1 - waited * exp(-(servers * mean_service_rate - rate) * TARGET_SECONDS / WIDTH)


def interval_staffing(rate):
    first_stable = int(rate // (WIDTH / NOMINAL_MEAN)) + 1
    for servers in range(first_stable, first_stable + 25):
        if stationary_probability(rate, servers) >= TARGET_RATE:
            return servers
    raise RuntimeError("The stationary staffing search exhausted its range.")


def capacity_policies(week):
    floor = week["bucket_start"].dt.hour.between(8, 19).to_numpy(dtype=int)
    if floor.sum() != OPEN_HOURS_PER_WEEK:
        raise ValueError("Each test week must contain exactly 84 open intervals.")
    point = week["prediction"].to_numpy()
    cautious = week["prediction_q90"].to_numpy()
    throughput = .75 * WIDTH / NOMINAL_MEAN
    budget = floor.copy()
    remaining = np.maximum(point - budget * throughput, 0) * floor
    for _ in range(BUDGET_EXTRA_HOURS):
        gains = np.minimum(remaining, throughput)
        hour = int(gains.argmax())
        if gains[hour] == 0:
            break
        budget[hour] += 1
        remaining[hour] -= gains[hour]
    return {
        "minimum": floor,
        "demand": np.maximum(floor, np.ceil(point / throughput).astype(int)) * floor,
        "budget": budget,
        "service_target": np.array([interval_staffing(rate) if opened else 0
                                    for rate, opened in zip(point, floor)]),
        "uncertainty_aware": np.array([interval_staffing(rate) if opened else 0
                                       for rate, opened in zip(cautious, floor)]),
    }


def random_inputs(counts, rng):
    total = counts.sum()
    hours = np.repeat(np.arange(len(counts)), counts)
    draws = rng.uniform(0, WIDTH, total) + hours * WIDTH
    arrivals = np.sort(draws)
    sigma = sqrt(log1p(.8**2))
    duration_multipliers = rng.lognormal(-sigma * sigma / 2, sigma, total)
    return arrivals, duration_multipliers


def verify_constant_capacity(arrivals, durations, hours, servers):
    """Check the event simulator using an independent earliest-worker FCFS recurrence."""
    horizon = hours * WIDTH
    worker_end = np.zeros(servers)
    starts = []
    finishes = []
    for arrival, duration in zip(arrivals, durations):
        worker = int(worker_end.argmin())
        start = max(arrival, worker_end[worker])
        end = start + duration
        worker_end[worker] = end
        starts.append(start if start < horizon else np.nan)
        if end <= horizon:
            finishes.append(end)
    simulated = trajectory(arrivals, durations, np.full(hours, servers), WIDTH, 0)
    np.testing.assert_allclose(starts, simulated["first"], equal_nan=True)
    np.testing.assert_allclose(sorted(finishes), simulated["completions"])


def summarize(rows, waits):
    results = []
    for (mean, name), group in rows.groupby(["service_mean_seconds", "policy"]):
        pooled = np.concatenate(waits[(mean, name)])
        duration_bands = group.groupby("replication")[["in_target", "arrivals"]].sum()
        replication_rates = duration_bands["in_target"] / duration_bands["arrivals"]
        imported = group["arrivals"].sum()
        completion = group["completed"].sum()
        wages = group[["week", "wages"]].drop_duplicates()["wages"].sum()
        results.append({
            "service_mean_seconds": int(mean),
            "policy": name,
            "wages_over_8_weeks": int(wages),
            "total_modeled_arrivals": int(imported),
            "started_in_target": int(group["in_target"].sum()),
            "total_started": int(group["started"].sum()),
            "completed": int(completion),
            "starts_within_target_fraction": float(group["in_target"].sum() / imported),
            "open_calendar_upper_bound_fraction": float(group["open_calendar_upper_bound"].sum() / imported),
            "replicate_rate_p05": float(replication_rates.quantile(.05)),
            "replicate_rate_p95": float(replication_rates.quantile(.95)),
            "mean_wait_seconds": float(pooled.mean()),
            "median_wait_seconds": float(np.quantile(pooled, .5)),
            "p90_wait_seconds": float(np.quantile(pooled, .90)),
            "p95_wait_seconds": float(np.quantile(pooled, .95)),
            "completed_per_open_hour": float(completion / (len(group) * OPEN_HOURS_PER_WEEK)),
            "mean_waiting_or_paused_at_week_end": float(group["waiting_or_paused"].mean()),
            "mean_in_service_at_week_end": float(group["in_service"].mean()),
            "mean_total_uncompleted_at_week_end": float(
                (group["waiting_or_paused"] + group["in_service"]).mean()
            ),
        })
    for row in results:
        frontier = [other for other in results if other["service_mean_seconds"] == row["service_mean_seconds"]]
        values = (
            row["wages_over_8_weeks"],
            -row["starts_within_target_fraction"],
            row["mean_total_uncompleted_at_week_end"],
        )
        row["nondominated"] = True
        for alternative in frontier:
            alternatives = (
                alternative["wages_over_8_weeks"],
                -alternative["starts_within_target_fraction"],
                alternative["mean_total_uncompleted_at_week_end"],
            )
            if all(new <= old for new, old in zip(alternatives, values)) and alternatives != values:
                row["nondominated"] = False
                break
    return results


def run(forecasts):
    data = pd.read_csv(forecasts, parse_dates=["bucket_start"])
    data = data.loc[data["model_name"].eq("frozen_validation_selector")].sort_values("bucket_start")
    if data["week"].nunique() != 8 or len(data) != 1344 or set(data["location_id"]) != {"retail"}:
        raise ValueError("Provide the frozen eight-week retail forecast evaluation CSV.")
    assert abs(stationary_probability(10, 1) - (1 - .5 * exp(-10 / 6))) < 1e-12
    rng = np.random.default_rng(SEED)
    rows, checks = [], 1
    waits = defaultdict(list)
    for week, history in data.groupby("week"):
        capacities = capacity_policies(history)
        counts = history["actual"].to_numpy(dtype=int)
        if len(counts) != 168 or (counts < 0).any():
            raise ValueError("Each modeled week must contain 168 nonnegative interval counts.")
        for replication in range(REPLICATIONS):
            arrivals, duration_multipliers = random_inputs(counts, rng)
            local_seconds = arrivals % (24 * WIDTH)
            open_calendar_bound = int(
                ((local_seconds >= 8 * WIDTH - TARGET_SECONDS) & (local_seconds < 20 * WIDTH)).sum()
            )
            if replication == 0:
                for servers in (1, 3):
                    verify_constant_capacity(arrivals, duration_multipliers * NOMINAL_MEAN, len(counts), servers)
                    checks += 1
            for service_mean in SERVICE_MEANS:
                durations = duration_multipliers * service_mean
                for policy, staffing in capacities.items():
                    path = trajectory(arrivals, durations, staffing, WIDTH, 0)
                    started = np.isfinite(path["first"])
                    measured = path["first"][started] - arrivals[started]
                    completed = len(path["completions"])
                    assert len(arrivals) == completed + path["waiting"] + path["in_service"]
                    assert (measured >= 0).all()
                    in_target = int((measured <= TARGET_SECONDS).sum())
                    assert in_target <= open_calendar_bound
                    waits[(service_mean, policy)].append(measured)
                    rows.append({
                        "week": week,
                        "replication": replication,
                        "policy": policy,
                        "service_mean_seconds": service_mean,
                        "arrivals": len(arrivals),
                        "in_target": in_target,
                        "open_calendar_upper_bound": open_calendar_bound,
                        "started": len(measured),
                        "completed": completed,
                        "waiting_or_paused": path["waiting"],
                        "in_service": path["in_service"],
                        "wages": WAGE * staffing.sum(),
                    })
    frame = pd.DataFrame(rows)
    return frame, summarize(frame, waits), checks


def plot_frontier(summary, path):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from matplotlib.ticker import FuncFormatter, PercentFormatter

    fig, ax = plt.subplots(figsize=(8, 4.7), layout="constrained")
    for duration, color in zip(SERVICE_MEANS, ("#66656b", "#155f91", "#9c5215")):
        points = sorted({
            (row["wages_over_8_weeks"], row["starts_within_target_fraction"])
            for row in summary if row["service_mean_seconds"] == duration
        })
        x, y = zip(*points)
        ax.scatter(x, y, color=color, s=38, label=f"{duration // 60}-minute service")
    ax.axhline(TARGET_RATE, linewidth=1, linestyle="--", color="#464953", label="90% objective")
    ax.set(title="Modeled cost and ten-minute service starts",
           xlabel="Eight-week modeled wages", ylabel="Share of all modeled arrivals")
    ax.xaxis.set_major_formatter(FuncFormatter(lambda value, _: f"${value:,.0f}"))
    ax.yaxis.set_major_formatter(PercentFormatter(xmax=1))
    ax.set_ylim(.49, 1.02)
    ax.grid(axis="y", color="#e0e5eb")
    ax.legend(loc="lower right", frameon=False)
    uncertainty = next(row for row in summary if row["policy"] == "uncertainty_aware"
                       and row["service_mean_seconds"] == max(SERVICE_MEANS))
    ax.annotate("Uncertainty-aware",
                xy=(uncertainty["wages_over_8_weeks"], uncertainty["starts_within_target_fraction"]),
                xytext=(-8, -18),
                textcoords="offset points", ha="right", fontsize=9, color="#684015")
    fig.savefig(path, dpi=180)
    plt.close(fig)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--forecasts", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    options = parser.parse_args()
    options.out.mkdir(parents=True, exist_ok=True)
    began = perf_counter()
    rows, summary, checks = run(options.forecasts)
    protocol = Path(__file__).resolve().parents[1] / "reports/edelman-research-and-impact/external-queue-protocol.md"
    with protocol.open("rb") as source:
        protocol_hash = file_digest(source, "sha256").hexdigest()
    with options.forecasts.open("rb") as source:
        forecast_hash = file_digest(source, "sha256").hexdigest()
    robust = [
        policy for policy in sorted({row["policy"] for row in summary})
        if all(row["starts_within_target_fraction"] >= TARGET_RATE for row in summary
               if row["policy"] == policy and row["service_mean_seconds"] >= NOMINAL_MEAN)
    ]
    output = {
        "forecast_evaluation_sha256": forecast_hash,
        "protocol_sha256": protocol_hash,
        "independent_arithmetic_checks": checks,
        "arrival_conservation_checks": len(rows),
        "robust_policies": robust,
        "summary": summary,
        "elapsed_seconds": perf_counter() - began,
    }
    rows.to_csv(options.out / "queue-replications.csv", index=False)
    (options.out / "queue-summary.json").write_text(
        json.dumps(output, indent=2, allow_nan=False) + "\n", encoding="utf-8"
    )
    plot_frontier(summary, options.out / "queue-frontier.png")
    print(json.dumps({key: value for key, value in output.items() if key != "summary"}, indent=2))


if __name__ == "__main__":
    main()
