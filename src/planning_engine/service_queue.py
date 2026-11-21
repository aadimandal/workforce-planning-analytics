"""Finite-horizon shared FCFS queue. All outputs are conditional on the supplied assumptions."""

from collections import Counter, deque
import heapq
import time

import numpy as np

from .period_config import require


def arrivals_and_service(volume, width, q, rng, budget):
    arrival = [0.0] * q.initial_queue
    for b, units in enumerate(volume):
        mean = units * q.customers_per_unit * q.attempted_demand_multiplier
        if q.arrivals == "overdispersed" and mean:
            mean = rng.gamma(q.arrival_dispersion, mean / q.arrival_dispersion)
        if q.arrivals in ("poisson", "overdispersed"):
            n = rng.poisson(mean)
            require(n + len(arrival) <= budget, "queue_limit", "Generated arrivals exceed the event budget.")
            offsets = np.sort(rng.uniform(0, width, n))
        else:
            n = int(np.floor(mean) + (rng.random() < mean % 1))
            require(n + len(arrival) <= budget, "queue_limit", "Generated arrivals exceed the event budget.")
            offsets = np.zeros(n) if q.arrivals == "scheduled_batch" else (np.arange(n) + 0.5) * width / max(1, n)
        arrival.extend(b * width + offsets)
    mean = np.full(len(arrival), q.service_seconds, float)
    if q.service_group_weights:
        u = rng.random(len(mean))
        lower = 0.0
        for group, weight in sorted(q.service_group_weights.items()):
            mean[(u >= lower) & (u < lower + weight)] = q.service_group_seconds[group]
            lower += weight
    if q.service == "constant":
        service = mean
    elif q.service == "uniform":
        service = rng.uniform(q.uniform_min_seconds, q.uniform_max_seconds, len(mean))
    elif q.service == "exponential":
        service = rng.exponential(mean)
    else:
        sigma = np.sqrt(np.log1p(q.service_cv**2))
        service = rng.lognormal(np.log(mean) - sigma * sigma / 2, sigma)
    return np.array(arrival), service


def trajectory(arrival, service, capacity, width, threshold, observations=()):
    end = len(capacity) * width
    first = np.full(len(arrival), np.nan)
    remaining = service.copy()
    completions = []
    by_bucket = np.zeros(len(capacity), int)
    waiting, paused, running = deque(), [], []
    durations = Counter()
    area = busy = congested = 0.0
    at = i = b = 0
    next_boundary = 0.0
    observed = {}
    busy_at = {}
    observation_times = deque(sorted({float(t) for t in observations if 0 <= t < end}))
    while at < end:
        nxt = min(
            arrival[i] if i < len(arrival) else np.inf,
            running[0][0] if running else np.inf,
            next_boundary,
            observation_times[0] if observation_times else np.inf,
            end,
        )
        dt = nxt - at
        length = len(waiting) + len(paused)
        durations[length] += dt
        area += dt * length
        congested += dt * (length > threshold)
        busy += dt * len(running)
        at = nxt
        while running and running[0][0] <= at:
            _, customer = heapq.heappop(running)
            completions.append(at)
            by_bucket[min(int(at // width), len(capacity) - 1)] += 1
        if at == end:
            break
        if at == next_boundary:
            b = int(at // width)
            next_boundary = (b + 1) * width
            while len(running) > capacity[b]:
                item = max(running)
                running.remove(item)
                heapq.heapify(running)
                finish, customer = item
                remaining[customer] = finish - at
                heapq.heappush(paused, customer)
        while i < len(arrival) and arrival[i] <= at:
            waiting.append(i)
            i += 1
        while len(running) < capacity[b] and (paused or waiting):
            customer = heapq.heappop(paused) if paused else waiting.popleft()
            if np.isnan(first[customer]):
                first[customer] = at
            heapq.heappush(running, (at + remaining[customer], customer))
        if observation_times and observation_times[0] == at:
            observation_times.popleft()
            observed[at] = len(waiting) + len(paused)
            busy_at[at] = int(capacity[b] > 0 and len(running) == capacity[b])
    return dict(
        area=area,
        busy=busy,
        congested=congested,
        durations=durations,
        first=first,
        waiting=len(waiting) + len(paused),
        in_service=len(running),
        completions=completions,
        by_bucket=by_bucket,
        observed=observed,
        busy_at=busy_at,
    )


def simulate(volume, capacity, width, q, observations=(), timing=None):
    volume = np.asarray(volume, float)
    capacity = np.asarray(capacity)
    require(
        len(volume) == len(capacity)
        and 0 < len(volume) <= 672
        and np.isfinite(volume).all()
        and min(volume) >= 0
        and width > 0
        and np.all(capacity >= 0)
        and np.all(capacity == np.floor(capacity)),
        "queue_input",
        "Supply aligned nonnegative arrival volumes and server counts.",
    )
    expected = (
        sum(volume) * q.customers_per_unit * q.attempted_demand_multiplier + q.initial_queue
    ) * q.replications
    require(
        expected <= q.max_events, "queue_limit", "Reduce the horizon, arrival volume or simulation replications."
    )
    deadline = time.monotonic() + q.runtime_seconds
    rng = np.random.default_rng(q.seed)
    durations = Counter()
    waits, completion_gaps, replications = [], [], []
    observed = Counter()
    busy_at = Counter()
    wait_at = Counter()
    wait_n = Counter()
    buckets = np.zeros(len(volume))
    burst_rates = []
    end = width * len(volume)
    n_arrived = n_exceeded = n_waited = n_censored = 0
    for _ in range(q.replications):
        require(time.monotonic() < deadline, "queue_timeout", "Simulation exceeded its configured runtime.")
        arrival, service = arrivals_and_service(volume, width, q, rng, q.max_events - n_arrived)
        path = trajectory(arrival, service, capacity, width, q.max_queue, observations)
        first = path["first"]
        started = np.isfinite(first)
        measured = first[started] - arrival[started]
        waits.extend(measured)
        censored = int((~started).sum())
        n_censored += censored
        n_arrived += len(first)
        n_exceeded += int((measured > q.wait_target_seconds).sum())
        n_waited += int((measured > 0).sum()) + censored
        durations.update(path["durations"])
        completion_gaps.extend(np.diff(path["completions"]))
        if timing:
            import pandas as pd
            from .transaction_timing import bursts

            start = pd.Timestamp("2000-01-01")
            events = [{"time": start + pd.Timedelta(seconds=t)} for t in path["completions"] if t < end]
            burst_rates.extend(
                b["rate_per_hour"] for b in bursts(events, start, start + pd.Timedelta(seconds=end), timing)
            )
        observed.update(path["observed"])
        busy_at.update(path["busy_at"])
        for t in observations:
            idx = started & (arrival >= t) & (arrival < t + width)
            wait_at[t] += sum(first[idx] - arrival[idx])
            wait_n[t] += idx.sum()
        buckets += path["by_bucket"]
        replications.append(
            dict(
                mean_queue=path["area"] / end,
                utilization=path["busy"] / max(1.0, sum(capacity) * width),
                congestion_minutes=path["congested"] / 60,
                served=len(path["completions"]),
                remaining_waiting=path["waiting"],
                in_service_at_close=path["in_service"],
            )
        )
    metrics = {k: float(np.mean([r[k] for r in replications])) for k in replications[0]}
    levels = np.array(sorted(durations))
    cdf = np.cumsum([durations[k] for k in levels]) / (end * q.replications)
    metrics.update(
        queue_quantiles={
            str(p): int(levels[min(len(levels) - 1, np.searchsorted(cdf, p))]) for p in (0.5, 0.8, 0.9, 0.95)
        },
        wait_quantiles_seconds={
            str(p): float(np.quantile(waits, p)) if waits else None for p in (0.5, 0.8, 0.9, 0.95)
        },
        mean_wait_started_seconds=float(np.mean(waits)) if waits else None,
        probability_wait=n_waited / max(1, n_arrived),
        wait_exceedance_lower=n_exceeded / max(1, n_arrived),
        wait_exceedance_upper=(n_exceeded + n_censored) / max(1, n_arrived),
        censored_unstarted=n_censored,
        queue_risk=metrics["congestion_minutes"] * 60 / end,
        arrivals=n_arrived / q.replications,
        abandoned=0,
        completions_per_bucket=(buckets / q.replications).tolist(),
        queue_at_observations={str(k): v / q.replications for k, v in observed.items()},
        all_servers_busy_at_observations={str(k): v / q.replications for k, v in busy_at.items()},
        wait_at_observations={str(k): wait_at[k] / wait_n[k] if wait_n[k] else None for k in observations},
    )
    from .transaction_timing import distribution

    metrics["completion_gaps"] = distribution(completion_gaps)
    require(time.monotonic() < deadline, "queue_timeout", "Simulation exceeded its configured runtime.")
    if timing:
        metrics["sustained_windows_per_replication"] = len(burst_rates) / q.replications
        metrics["median_burst_rate"] = float(np.median(burst_rates)) if burst_rates else None
    metrics["target_met"] = bool(
        metrics["wait_exceedance_upper"] <= q.max_wait_exceedance
        and metrics["queue_risk"] <= q.max_queue_risk
        and (
            q.max_mean_wait_seconds is None
            or (not n_censored and (metrics["mean_wait_started_seconds"] or 0) <= q.max_mean_wait_seconds)
        )
        and (q.max_congestion_minutes is None or metrics["congestion_minutes"] <= q.max_congestion_minutes)
    )
    return metrics
