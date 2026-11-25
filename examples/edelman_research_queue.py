"""Run a matched independent checkout simulation with preserved closing counts."""
from __future__ import annotations

import argparse
from dataclasses import dataclass
from hashlib import sha256
from heapq import heapreplace
import json
import math
from pathlib import Path
import platform

import numpy as np

VOLUMES = (14, 24, 31, 28, 35, 22, 20, 38)
BUCKET_SECONDS = 1800
WAIT_TARGET = 240
REPLICATIONS = 240
RATES = (90, 120, 150)
CLOSE = len(VOLUMES) * BUCKET_SECONDS
HOURLY_CENTS = 1800
ROOT = Path(__file__).resolve().parents[1]


@dataclass(frozen=True)
class Session:
    arrivals: int
    started_waits: tuple[float, ...]
    completed: int
    waiting_at_close: int
    in_service_at_close: int
    within_target: int

    def service_fraction(self):
        return self.within_target / self.arrivals


def stationary(load_per_hour, service_seconds, staff):
    offered_load = load_per_hour * service_seconds / 3600
    if staff <= offered_load:
        return 0, math.inf
    rho = offered_load / staff
    tail = offered_load ** staff / (math.factorial(staff) * (1 - rho))
    probability_wait = tail / (sum(offered_load ** k / math.factorial(k) for k in range(staff)) + tail)
    rate = (staff - offered_load) / service_seconds
    return 1 - probability_wait * math.exp(-rate * WAIT_TARGET), probability_wait / rate


def generate(rng, volumes):
    moments = []
    for bucket, expected in enumerate(volumes):
        customers = rng.poisson(expected)
        moments.extend(np.sort(rng.uniform(0, BUCKET_SECONDS, customers)) + bucket * BUCKET_SECONDS)
    return moments, rng.exponential(1, len(moments))


def session(arrivals, durations, staff, close, observe_from=0):
    available = [0.0] * staff
    count = completed = waiting = underway = within = 0
    waits = []
    for arrival, duration in zip(arrivals, durations, strict=True):
        start = max(arrival, available[0])
        end = start + duration
        heapreplace(available, end)
        if arrival < observe_from:
            continue
        count += 1
        if start >= close:
            waiting += 1
            continue
        waits.append(float(start - arrival))
        within += start - arrival <= WAIT_TARGET
        completed += end <= close
        underway += end > close
    if count != completed + waiting + underway or len(waits) != completed + underway:
        raise AssertionError("Customer arrivals and close states do not reconcile.")
    return Session(count, tuple(waits), int(completed), waiting, int(underway), int(within))


def validate():
    example = session([0, 0, 20], [30, 20, 20], 1, 55)
    expected = Session(3, (0, 30, 30), 2, 0, 1, 3)
    if example != expected:
        raise AssertionError("Exact three-customer service fixture differs.")
    rng = np.random.default_rng(801625)
    simulate = []
    for _ in range(24):
        times, durations = generate(rng, (30,) * 36)
        simulate.append(session(times, durations * 120, 3, 36 * BUCKET_SECONDS, 4 * BUCKET_SECONDS))
    estimate = sum(item.within_target for item in simulate) / sum(item.arrivals for item in simulate)
    means = np.mean([wait for item in simulate for wait in item.started_waits])
    reference, analytic_mean = stationary(60, 120, 3)
    if abs(reference - estimate) > 0.025 or abs(means - analytic_mean) / analytic_mean > 0.15:
        raise AssertionError(f"Simulated stationary service differs from analytic value: {estimate}, {means}")
    return {"replications": 24, "stationary_arrivals": sum(item.arrivals for item in simulate),
            "simulated_fraction_within_target": estimate, "analytic_fraction_within_target": reference,
            "simulated_conditional_mean_wait_seconds": float(means), "analytic_mean_wait_seconds": analytic_mean}


def interval(values):
    return [float(np.mean(values) - 1.96 * np.std(values, ddof=1) / math.sqrt(len(values))),
            float(np.mean(values) + 1.96 * np.std(values, ddof=1) / math.sqrt(len(values)))]


def summarize(staff, sessions):
    waits = [value for item in sessions for value in item.started_waits]
    count = sum(item.arrivals for item in sessions)
    within = sum(item.within_target for item in sessions)
    cents = HOURLY_CENTS * staff * CLOSE // 3600
    return {
        "staff": staff, "wage_per_four_hour_session_cents": cents, "arrivals": count,
        "started_by_close": len(waits), "start_within_target_by_close": within,
        "fraction_of_all_arrivals_starting_within_target_by_close": within / count,
        "mean_daily_fraction_normal_95_percent_interval": interval([item.service_fraction() for item in sessions]),
        "satisfies_synthetic_target": within / count >= 0.9,
        "mean_wait_seconds_among_started": float(np.mean(waits)),
        "median_wait_seconds_among_started": float(np.median(waits)),
        "p90_wait_seconds_among_started": float(np.quantile(waits, 0.90)),
        "completions_by_close": sum(item.completed for item in sessions),
        "still_waiting_at_close": sum(item.waiting_at_close for item in sessions),
        "in_service_at_close": sum(item.in_service_at_close for item in sessions),
    }


def experiment():
    validation = validate()
    average_arrivals_per_hour = sum(VOLUMES) * 3600 / CLOSE
    peak_arrivals_per_hour = max(VOLUMES) * 3600 / BUCKET_SECONDS

    def target(multiplier):
        return next(staff for staff in range(1, 8) if stationary(peak_arrivals_per_hour * multiplier, 120, staff)[0] >= 0.9)

    policies = {"minimum": 1, "demand_based": math.ceil(average_arrivals_per_hour * 120 / 3600) + 1,
                "budget_constrained": min(3, target(1.0)), "service_target": target(1), "arrival_stress": target(1.2)}
    rng = np.random.default_rng(801624)
    scenario_days = [generate(rng, VOLUMES) for _ in range(REPLICATIONS)]
    scenarios = {}
    for seconds in RATES:
        by_staff = {staff: [session(arrivals, scale * seconds, staff, CLOSE) for arrivals, scale in scenario_days]
                    for staff in range(1, 8)}
        service, budget = by_staff[policies["service_target"]], by_staff[policies["budget_constrained"]]
        differences = [a.service_fraction() - b.service_fraction() for a, b in zip(service, budget, strict=True)]
        scenarios[seconds] = {
            "levels": [summarize(staff, replications) for staff, replications in by_staff.items()],
            "service_target_minus_budget": {
                "pairs": len(differences), "mean_daily_fraction_difference": float(np.mean(differences)),
                "normal_95_percent_interval": interval(differences),
            },
        }
    protocol = ROOT / "reports/edelman-research-and-impact/queue-protocol.md"
    return {"schema": "synthetic-fixed-staff-fcfs-v1", "environment": {"os": platform.platform(),
             "python": platform.python_version(), "numpy": np.__version__},
            "protocol_sha256": sha256(protocol.read_bytes()).hexdigest(), "validation": validation,
            "replications": REPLICATIONS, "assumed_arrivals_per_half_hour": VOLUMES, "policies": policies,
            "scenarios_by_mean_service_seconds": scenarios}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, required=True)
    output = parser.parse_args().out
    output.parent.mkdir(parents=True, exist_ok=True)
    text = json.dumps(experiment(), indent=2)
    output.write_text(text + "\n", encoding="utf-8")
    print(text)


if __name__ == "__main__":
    main()
