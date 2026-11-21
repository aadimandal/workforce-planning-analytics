"""Observed transaction completions, sustained intervals and conditional capacity hypotheses."""

from collections import Counter, defaultdict

import numpy as np
import pandas as pd

from .period_config import calendar, require
from .period_demand import group_masks, qualifying, source_coordinates


def distribution(values):
    data = np.asarray(values, dtype=float)
    if not len(data):
        return dict(n=0)
    positive = data[data > 0]
    edges = [0, 1, 5, 15, 30, 60, 120, 300, 900, float("inf")]
    counts = np.histogram(data, edges)[0].tolist()
    return dict(
        n=len(data),
        minimum_positive=float(positive.min()) if len(positive) else None,
        p10=float(np.quantile(data, 0.1)),
        median=float(np.median(data)),
        p90=float(np.quantile(data, 0.9)),
        histogram=[
            dict(from_seconds=a, to_seconds=b if np.isfinite(b) else None, count=n)
            for a, b, n in zip(edges, edges[1:], counts)
        ],
        modal_lower_seconds=edges[int(np.argmax(counts))],
    )


def bursts(events, start, end, params):
    seconds = np.array([(e["time"] - start).total_seconds() for e in events])
    width = params.window_minutes * 60
    duration = (end - start).total_seconds()
    baseline = len(events) * 3600 / duration
    result = []
    # Fixed non-overlapping windows; require activity in both halves and a sustained span.
    for offset in range(0, int(duration) - width + 1, width):
        a, b = np.searchsorted(seconds, [offset, offset + width])
        chunk = seconds[a:b]
        if len(chunk) < params.minimum_events or (chunk[-1] - chunk[0]) < params.minimum_duration_minutes * 60:
            continue
        halves = np.histogram(chunk, [offset, offset + width / 2, offset + width])[0]
        rate = len(chunk) * 3600 / width
        if halves.min() == 0 or rate + 1e-9 < max(
            params.minimum_rate_per_hour, params.baseline_multiple * baseline
        ):
            continue
        groups = Counter(g for e in events[a:b] for g in e.get("groups", []))
        result.append(
            dict(
                start=(start + pd.Timedelta(seconds=offset)).isoformat(),
                end=(start + pd.Timedelta(seconds=offset + width)).isoformat(),
                duration_seconds=width,
                count=len(chunk),
                rate_per_hour=rate,
                half_window_counts=halves.tolist(),
                baseline_rate=baseline,
                gaps=distribution(np.diff(chunk)),
                basket_group_transactions=dict(groups),
                transaction_types=dict(Counter(t for e in events[a:b] for t in e.get("types", []))),
            )
        )
    return result


def hypotheses(bursts_by_day, station, location):
    daily = [
        {"date": str(day), "rate": float(np.median(rates)), "windows": len(rates)}
        for day, rates in sorted(bursts_by_day.items())
    ]
    clusters = []
    for d in sorted(daily, key=lambda d: d["rate"]):
        if (
            not clusters
            or abs(d["rate"] / np.median([x["rate"] for x in clusters[-1]]) - 1) > station.timing.plateau_tolerance
        ):
            clusters.append([])
        clusters[-1].append(d)
    plateaus = [
        dict(rate=float(np.median([d["rate"] for d in group])), days=len(group), dates=[d["date"] for d in group])
        for group in clusters
        if len(group) >= station.timing.min_days
    ]
    alternatives = []
    for rate in station.timing.rate_candidates:
        assignments, residuals, penalties = [], [], []
        for d in daily:
            anchors = [a for a in station.observations if a.location == location and str(a.at.date()) == d["date"]]

            def loss(n):
                return (
                    ((d["rate"] - rate * n) / max(1, d["rate"])) ** 2
                    + sum(a.reliability * (n - a.value) ** 2 for a in anchors if a.kind == "servers")
                    + sum(
                        a.reliability * ((3600 / rate - a.value) / max(1, a.value)) ** 2
                        for a in anchors
                        if a.kind == "service_seconds"
                    )
                )

            n = min(station.assumptions.server_candidates, key=lambda n: (loss(n), n))
            assignments.append(n)
            residuals.append(d["rate"] - rate * n)
            penalties.append(loss(n))
        if daily:
            score = np.mean(penalties) + 0.01 * len(set(assignments)) / len(daily)
            alternatives.append(
                dict(
                    per_server_rate=rate,
                    conditional_service_seconds=3600 / rate,
                    candidate_servers=assignments,
                    rate_residuals=residuals,
                    penalized_loss=float(score),
                )
            )
    return dict(
        daily=daily,
        plateaus=plateaus,
        evidence_days=len(daily),
        warnings=[] if plateaus else ["insufficient_repeated_capacity_levels"],
        conditional_capacity_hypotheses=sorted(alternatives, key=lambda x: x["penalized_loss"]),
        competing_explanations=[
            "arrival_limited_with_constant_staff",
            "changing_basket_mix",
            "timestamp_batching",
        ],
        identification="Completions alone cannot identify service times, staffing, arrivals or waiting.",
    )


def timing_evidence(cfg, raw, columns, station_id, start, end):
    periods = [p for p in calendar(cfg, start, end) if station_id in p.policy.stations]
    require(periods, "station_scope", "No scheduled instances enable this station.")
    source = raw.reset_index(drop=True)
    required = {columns.timestamp, columns.time, columns.location} - {None}
    for p in periods:
        s = p.policy.stations[station_id]
        required.update({s.transaction_id, s.transaction_type_column} - {None})
    required.update(g.column for g in cfg.product_groups.values())
    require(
        required <= set(source.columns),
        "unknown_column",
        "Missing timing fields.",
        columns=sorted(required - set(source.columns)),
    )
    loc, times = source_coordinates(source, cfg, columns)
    absent = source[columns.timestamp].isna() | source[columns.timestamp].astype(str).str.strip().eq("")
    masks = group_masks(cfg, source)
    reports, daily = [], defaultdict(lambda: defaultdict(list))
    day_rows = source.groupby([loc, times.dt.date]).indices
    filters = {}
    policies = {}
    for p in periods:
        s = p.policy.stations[station_id]
        begin = pd.Timestamp(f"{p.day} {p.slot.start}")
        finish = pd.Timestamp(f"{p.day} {p.slot.end}")
        day_index = pd.Index(day_rows.get((p.location, p.day), []), dtype=int)
        day_times = times.loc[day_index]
        rows = day_index[day_times.ge(begin) & day_times.lt(finish)]
        filter_key = s.measure, tuple(p.policy.exclude_groups)
        if filter_key not in filters:
            filters[filter_key] = qualifying(source.index, masks, cfg.measures[s.measure], p.policy.exclude_groups)
        qualified = filters[filter_key]
        id_col = s.transaction_id or (
            cfg.measures[s.measure].column if cfg.measures[s.measure].operation == "count_distinct" else None
        )
        measure = cfg.measures[s.measure]
        require(
            not measure.column or measure.column in source, "unknown_column", "Missing station measure column."
        )
        selected_rows = rows[qualified.loc[rows].to_numpy()]
        bins = times.loc[selected_rows].dt.floor(f"{cfg.bucket_minutes}min")
        if measure.operation == "count_rows":
            volume = bins.groupby(bins).size()
        elif measure.operation == "count_distinct":
            values = source.loc[selected_rows, measure.column]
            require(values.notna().all(), "station_value", "Station measurement includes missing transaction IDs.")
            volume = values.groupby(bins).nunique()
        else:
            values = pd.to_numeric(source.loc[selected_rows, measure.column], errors="coerce")
            require(
                np.isfinite(values).all() and values.ge(0).all(),
                "station_value",
                "Station quantities must be nonnegative and finite.",
            )
            volume = values.groupby(bins).sum()
        require(not id_col or id_col in source, "unknown_column", "Transaction ID field missing.")
        events = {}
        missing_ids = 0
        for i in rows:
            key = source.at[i, id_col] if id_col else i
            if pd.isna(key) or str(key).strip() == "":
                missing_ids += 1
                continue
            e = events.setdefault(key, dict(time=times[i], selected=False, groups=set(), types=set(), lines=0))
            require(
                e["time"] == times[i], "ambiguous_completion", "One transaction has different completion times."
            )
            e["selected"] |= bool(qualified[i])
            e["groups"].update(g for g, mask in masks.items() if mask[i])
            if s.transaction_type_column:
                e["types"].add(str(source.at[i, s.transaction_type_column]))
            e["lines"] += 1
        ordered = sorted(events.values(), key=lambda e: e["time"])
        selected = []
        previous = None
        for e in ordered:
            if e["selected"]:
                e["full_sequence_gap_seconds"] = (
                    (e["time"] - previous).total_seconds() if previous is not None else None
                )
                e["groups"], e["types"] = sorted(e["groups"]), sorted(e["types"])
                selected.append(e)
            previous = e["time"]
        stamps = [e["time"] for e in selected]
        gaps = np.array([(b - a).total_seconds() for a, b in zip(stamps, stamps[1:])])
        detected = bursts(selected, begin, finish, s.timing)
        # Keep separate scopes when assumptions or transaction populations differ.
        for burst in detected or [None]:
            context = "all"
            if burst and s.timing.capacity_context != "period":
                field = (
                    "basket_group_transactions"
                    if s.timing.capacity_context == "dominant_product_group"
                    else "transaction_types"
                )
                counts = burst[field]
                context = min(counts, key=lambda k: (-counts[k], k)) if counts else "unclassified"
            key = (p.location, p.slot.period_type, s.model_dump_json(), context)
            daily[key][p.day].extend([burst["rate_per_hour"]] if burst else [])
            policies[key] = s
        segments = defaultdict(list)
        for e in selected:
            if e["full_sequence_gap_seconds"] is not None:
                for label in (
                    ["type/" + x for x in e["types"]]
                    + ["group/" + x for x in e["groups"]]
                    + [f"basket_lines/{e['lines']}"]
                ):
                    segments[label].append(e["full_sequence_gap_seconds"])
        precision = (
            "unknown"
            if not stamps
            else "minute_or_coarser"
            if all(t.second == t.microsecond == 0 for t in stamps)
            else "second_or_coarser"
            if all(t.microsecond == 0 for t in stamps)
            else "subsecond"
        )
        for e in selected:
            e["time"] = e["time"].isoformat()
        reports.append(
            dict(
                period_id=p.id,
                location=p.location,
                weekday=p.day.weekday(),
                period_type=p.slot.period_type,
                timeline=selected,
                counts=len(selected),
                timestamp_grid=precision,
                duplicate_times=int((gaps == 0).sum()),
                measured_volume=volume.reindex(p.buckets(cfg), fill_value=0).tolist(),
                measure=s.measure,
                unit=measure.unit,
                filtered_gap_summary=distribution(gaps[gaps <= s.timing.summary_max_gap_seconds])
                if s.timing.summary_max_gap_seconds is not None
                else None,
                batch_suspected=bool((gaps == 0).any()),
                large_gaps=int((gaps > s.timing.large_gap_seconds).sum()),
                repeated_id_lines=sum(e["lines"] - 1 for e in ordered),
                missing_ids=missing_ids,
                out_of_order=int((times.loc[rows].diff().dt.total_seconds() < 0).sum()),
                possible_delayed=sum(bool(set(e["types"]) & set(s.delayed_types)) for e in selected),
                station_gaps=distribution(gaps),
                segmented_full_sequence_gaps={k: distribution(v) for k, v in segments.items()},
                coverage="activity_seen_completeness_unverified"
                if selected
                else "no_completions_coverage_unknown",
                bursts=detected,
                parameters=s.timing.model_dump(),
                provenance=p.provenance.get("stations." + station_id),
            )
        )
    capacity = []
    for key, by_day in daily.items():
        relevant = policies[key].model_copy(deep=True)
        valid_times = [
            (pd.Timestamp(f"{p.day} {p.slot.start}"), pd.Timestamp(f"{p.day} {p.slot.end}"))
            for p in periods
            if p.location == key[0] and p.slot.period_type == key[1] and p.policy.stations[station_id] == relevant
        ]
        relevant.observations = [
            a for a in relevant.observations if any(x <= pd.Timestamp(a.at) < y for x, y in valid_times)
        ]
        capacity.append(
            dict(
                location=key[0],
                period_type=key[1],
                mix_context=key[3],
                observations=[a.model_dump(mode="json") for a in relevant.observations],
                **hypotheses({d: v for d, v in by_day.items() if v}, relevant, key[0]),
            )
        )
    return dict(
        version=1,
        observed={
            "missing_timestamps": int(absent.sum()),
            "invalid_timestamps": int((times.isna() & ~absent).sum()),
            "quality_scope": "uploaded_file",
            "periods": reports,
        },
        derived_capacity=capacity,
        warnings=["Completion gaps are not measured service durations.", "A burst does not establish saturation."],
    )
