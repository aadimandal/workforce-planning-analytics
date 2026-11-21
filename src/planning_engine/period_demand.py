"""Prepare observed measure series and forecast scheduled source and destination buckets."""
from datetime import date

import numpy as np
import pandas as pd

from demand_builder import combine_date_and_time
from forecast_candidates import MODELS, rolling_backtest_models, select_best_model
from forecast_confidence import apply_confidence

from .period_config import Contract, Id, Problem, calendar, require


class Observation(Contract):
    location: Id
    start: date
    end: date


class Columns(Contract):
    timestamp: str
    time: str | None = None
    location: str | None = None
    default_location: Id | None = None
    timestamp_format: str = "ISO8601"


def validate_columns(raw, cfg, columns=None):
    fields = {g.column for g in cfg.product_groups.values()}
    fields.update(m.column for m in cfg.measures.values())
    if columns is not None:
        fields.update([columns.timestamp, columns.time, columns.location])
    missing = (fields - {None}) - set(raw.columns)
    require(not missing, "unknown_column", "Required source columns are missing.", columns=sorted(missing))


def source_coordinates(data, cfg, columns):
    require(bool(columns.location) != bool(columns.default_location), "location_mapping", "Supply a location column or one default location.")
    stamps = data[columns.timestamp] if not columns.time else combine_date_and_time(data[columns.timestamp], data[columns.time])
    require(columns.timestamp_format == "ISO8601" or "%" in columns.timestamp_format,
            "timestamp_format", "Use ISO8601 or an explicit date/time format.")
    try:
        times = pd.to_datetime(stamps, format=columns.timestamp_format, errors="coerce")
    except (ValueError, TypeError) as exc:
        raise Problem("invalid_timestamp", str(exc)) from exc
    require(pd.api.types.is_datetime64_any_dtype(times) and times.dt.tz is None,
            "invalid_timestamp", "Timestamps must be valid local wall times using the declared format.")
    locations = data[columns.location] if columns.location else pd.Series(columns.default_location, index=data.index)
    require(locations.isin(cfg.locations).all(), "unknown_location", "Rows contain unknown or missing locations.")
    return locations, times

def group_masks(cfg, data):
    return {gid: data[g.column].astype("string").isin(g.values) for gid, g in cfg.product_groups.items()}


def qualifying(index, groups, measure, period_exclusions):
    def matches(ids):
        mask = pd.Series(False, index=index)
        for gid in ids:
            mask |= groups[gid]
        return mask
    mask = ~matches([*period_exclusions, *measure.exclude_groups])
    return mask & matches(measure.include_groups) if measure.include_groups else mask


def prepare(raw, cfg, columns, observations):
    validate_columns(raw, cfg, columns)
    data = raw.reset_index(drop=True)
    locations, times = source_coordinates(data, cfg, columns)
    require(times.notna().all(), "invalid_timestamp", "Some rows have missing or invalid timestamps.")
    keys = pd.DataFrame({"location_id": locations, "bucket_start": times.dt.floor(f"{cfg.bucket_minutes}min")})
    groups = group_masks(cfg, data)

    # A declared complete location/date is the only evidence for filling an open bucket with zero.
    covered = set()
    instances = {}
    for span in observations:
        require(span.location in cfg.locations, "unknown_location", "Unknown observation location.")
        for p in calendar(cfg, span.start, span.end):
            if p.location == span.location:
                instances[p.id] = p
        covered.update((span.location, day.date()) for day in pd.date_range(span.start, span.end))
    require(all((loc, ts.date()) in covered for loc, ts in zip(locations, times)),
            "unobserved_date", "Source rows fall outside the declared complete observation dates.")
    grid_rows = [(p.location, ts, p.id, p.slot.period_type) for p in instances.values() for ts in p.buckets(cfg)]
    grid = pd.DataFrame(grid_rows, columns=["location_id", "bucket_start", "period_id", "period_type"])
    require(len(grid) > 0, "empty_calendar", "Observation dates contain no open periods.")
    joined = keys.merge(grid, how="left", sort=False, validate="many_to_one")
    require(joined.period_id.notna().all(), "closed_bucket", "Source contains activity outside operating periods.",
            rows=(joined.index[joined.period_id.isna()] + 2).tolist()[:20])
    results, distinct_keys = [], {}
    # Group shared classifications across instances; classify each source line once per applicable measure.
    policies = {}
    for p in instances.values():
        signature = (tuple(p.policy.measures), tuple(p.policy.exclude_groups))
        policies.setdefault(signature, []).append(p.id)
    for (measures, excluded), pids in policies.items():
        base = joined.period_id.isin(pids)
        buckets = grid[grid.period_id.isin(pids)]
        for mid in measures:
            m = cfg.measures[mid]
            mask = base & qualifying(data.index, groups, m, excluded)
            rows = joined.loc[mask, ["location_id", "bucket_start"]].copy()
            by = ["location_id", "bucket_start"]
            if m.operation == "count_rows":
                values = rows.groupby(by).size()
            else:
                rows["value"] = data.loc[mask, m.column]
                require(rows.value.notna().all() and rows.value.astype(str).str.strip().ne("").all(),
                        "invalid_measure_value", "A contributing row lacks a value.", measure=mid)
                if m.operation == "sum":
                    rows["value"] = pd.to_numeric(rows.value, errors="coerce")
                    require(np.isfinite(rows.value).all() and rows.value.ge(0).all(), "invalid_measure_value",
                            "Summed quantities must be finite and nonnegative.", measure=mid)
                    values = rows.groupby(by).value.sum()
                else:
                    distinct_keys.setdefault(mid, []).append(rows.drop_duplicates())
                    values = rows.groupby(by).value.nunique()
            result = buckets.merge(values.rename("demand_units"), on=by, how="left")
            results.append(result.assign(demand_units=result.demand_units.fillna(0), measure_id=mid))
    for mid, frames in distinct_keys.items():
        events = pd.concat(frames)
        # Summing bucket-level transaction counts is only safe with a unique event bucket.
        events["day"] = events.bucket_start.dt.date
        require(not events.duplicated(["location_id", "day", "value"]).any(), "ambiguous_transaction_bucket",
                "One transaction contributes in multiple buckets on the same local date. Map its event timestamp.", measure=mid)
    require(results, "no_measures", "No measures enabled in observed periods.")
    return pd.concat(results, ignore_index=True)


def forecast_measures(cfg, history, periods, requested=None):
    rows = [(p.location, ts, p.id, p.slot.period_type, mid)
            for p in periods for mid in p.policy.measures if requested is None or (p.id, mid) in requested
            for ts in p.buckets(cfg)]
    future = pd.DataFrame(rows, columns=["location_id", "bucket_start", "period_id", "period_type", "measure_id"])
    outputs, scores, warnings = [], [], []
    keys = ["location_id", "bucket_start"]
    for mid, frame in future.groupby("measure_id", sort=True):
        settings = cfg.measures[mid].forecast
        partitions = frame.groupby("period_type") if settings.partition == "period_type" else [("pooled", frame)]
        for group, target in partitions:
            training = history.loc[history.measure_id.eq(mid)]
            if settings.partition == "period_type":
                training = training.loc[training.period_type.eq(group)]
            cutoff = pd.Timestamp(min(p.day for p in periods))
            training = training.loc[training.bucket_start < cutoff, keys + ["demand_units"]]
            require(set(target.location_id) <= set(training.location_id), "missing_history", "Location lacks observed training data.", measure=mid)
            dates = sorted(training.bucket_start.dt.normalize().unique())
            count = settings.horizon_days * settings.folds
            require(len(dates) >= settings.min_training_days + count, "insufficient_history",
                    "Too few observed dates for the requested folds.", measure=mid, partition=group, dates=len(dates))
            eligible = []
            for name in settings.candidates:
                # Check training partitions independently. Realized validation demand never enters a fit.
                reason = MODELS[name].ineligible_reason(training)
                for index in range(len(dates)-count, len(dates), settings.horizon_days):
                    reason = reason or MODELS[name].ineligible_reason(training[training.bucket_start < dates[index]])
                if reason:
                    warnings.append(dict(code="ineligible_model", model=name, measure=mid, reason=reason))
                else:
                    eligible.append(name)
            require(eligible, "no_eligible_models", "No candidate is eligible on the first training fold.", measure=mid)
            try:
                tested, board = rolling_backtest_models(training, eligible, settings.horizon_days, settings.folds,
                                                        settings.min_training_days, model_parameters=settings.parameters)
                best = select_best_model(board, settings.metric)
                prediction = MODELS[best].forecast(training, target[keys], settings.parameters.get(best, {}))
                result = apply_confidence(prediction, tested, best, settings.confidence)
            except ValueError as exc:
                raise Problem("forecast_failed", str(exc), measure=mid, partition=group) from exc
            scores.append(board.assign(measure_id=mid, partition=group, selected=board.model_name.eq(best)))
            outputs.append(target.merge(result, on=keys, validate="one_to_one").assign(model_name=best))
    return (pd.concat(outputs, ignore_index=True) if outputs else future.assign(prediction=[]),
            pd.concat(scores, ignore_index=True) if scores else pd.DataFrame(), warnings)
