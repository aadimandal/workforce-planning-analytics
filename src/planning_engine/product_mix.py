"""Conditional product allocation and joint empirical scenarios. No SKU-level model fits."""

from collections import defaultdict
from datetime import timedelta
from dataclasses import dataclass
from collections.abc import Callable

import numpy as np
import pandas as pd

from forecast_candidates import MODELS, rolling_backtest_models
from .period_config import calendar, require
from .period_demand import group_masks, qualifying, source_coordinates


KEYS = ["location_id", "bucket_start"]


def normalize(x):
    total = x.sum()
    return x / total if total > 0 else np.zeros_like(x, dtype=float)


def apportion(total, shares, integer):
    values = normalize(np.maximum(shares, 0)) * max(0.0, total)
    if not integer:
        return values
    n = int(np.floor(max(total, 0) + 0.5))
    quotas = normalize(shares) * n
    units = np.floor(quotas).astype(int)
    units[np.argsort(-(quotas - units), kind="stable")[: n - units.sum()]] += 1
    return units


def product_matrix(cfg, raw, prepared, history, mix, origin, hierarchy_id):
    ids = sorted(mix.products)
    aliases = {code: sku for sku in ids for code in mix.products[sku].codes}
    source = raw.reset_index(drop=True)
    require(
        {mix.sku_column, mix.quantity_column} <= set(source.columns),
        "mix_columns",
        "Missing SKU or quantity column.",
    )
    loc, times = source_coordinates(source, cfg, prepared.columns)
    scoped = defaultdict(set)
    for span in prepared.complete_observations:
        if span.start >= origin:
            continue
        for p in calendar(cfg, span.start, min(span.end, origin - timedelta(days=1))):
            other = p.policy.mixes.get(hierarchy_id)
            if (
                p.location == span.location
                and other
                and other.parent == mix.parent
                and other.sku_column == mix.sku_column
                and other.quantity_column == mix.quantity_column
                and {code: k for k, product in other.products.items() for code in product.codes} == aliases
            ):
                scoped[tuple(p.policy.exclude_groups)].add(p.id)
    active = set().union(*scoped.values())
    parent = (
        history.loc[history.measure_id.eq(mix.parent) & history.period_id.isin(active)]
        .sort_values(KEYS)
        .reset_index(drop=True)
    )
    require(len(parent), "mix_history", "Aggregate observations are missing.")
    require(len(parent) * len(ids) <= 8_000_000, "mix_limit", "Reduce history length or catalog size.")
    keys = pd.DataFrame({"location_id": loc, "bucket_start": times.dt.floor(f"{cfg.bucket_minutes}min")})
    joined = keys.merge(parent[KEYS + ["period_id"]], on=KEYS, how="left", validate="many_to_one")
    masks = group_masks(cfg, source)
    keep = pd.Series(False, index=source.index)
    for exclusions, pids in scoped.items():
        keep |= joined.period_id.isin(pids) & qualifying(source.index, masks, cfg.measures[mix.parent], exclusions)
    items = keys[keep].copy()
    items["sku"] = source.loc[keep, mix.sku_column].astype("string").map(aliases)
    require(items.sku.notna().all(), "unknown_sku", "Map every qualifying code to one allocation leaf.")
    items["quantity"] = pd.to_numeric(source.loc[keep, mix.quantity_column], errors="coerce")
    require(
        np.isfinite(items.quantity).all() and items.quantity.ge(0).all(),
        "mix_quantity",
        "Exclude returns, refunds and voids using the parent measure or supply nonnegative sold quantities.",
    )
    wide = (
        items.groupby(KEYS + ["sku"])
        .quantity.sum()
        .unstack("sku")
        .reindex(index=pd.MultiIndex.from_frame(parent[KEYS]), columns=ids)
        .fillna(0)
        .to_numpy(float)
    )
    if mix.units_per_parent is None:
        require(
            np.allclose(wide.sum(axis=1), parent.demand_units),
            "mix_denominator",
            "Product quantities must reconcile to the parent.",
        )
    for mid in mix.outputs:
        observed = (
            history.loc[history.measure_id.eq(mid)]
            .set_index(KEYS)
            .demand_units.reindex(pd.MultiIndex.from_frame(parent[KEYS]))
        )
        present = observed.notna().to_numpy()
        require(
            np.allclose((wide @ projection(cfg, mix, ids, mid))[present], observed.to_numpy()[present]),
            "mix_filter",
            "Allocated leaf classification disagrees with observed workload measure.",
            measure=mid,
        )
    return parent, wide, ids


def projection(cfg, mix, ids, mid):
    m = cfg.measures[mid]
    included = {c for g in m.include_groups for c in cfg.product_groups[g].values}
    excluded = {
        c
        for g in m.exclude_groups
        if cfg.product_groups[g].column == mix.sku_column
        for c in cfg.product_groups[g].values
    }
    weights = []
    for sku in ids:
        selected = {
            ((not m.include_groups or c in included) and c not in excluded) for c in mix.products[sku].codes
        }
        require(
            len(selected) == 1,
            "mix_alias_filter",
            "All aliases of a leaf must have the same workload classification.",
            product=sku,
        )
        weights.append(int(selected.pop()))
    return np.array(weights)


def eligible(product, day, origin, loc):
    if (
        product.introduced
        and day < product.introduced
        or product.catalog_known_on
        and origin < product.catalog_known_on
        or product.locations
        and loc not in product.locations
        or product.available_months
        and day.month not in product.available_months
    ):
        return False
    active = [
        a
        for a in product.availability
        if a.known_on <= origin
        and a.start <= day
        and (a.end is None or day <= a.end)
        and (not a.locations or loc in a.locations)
    ]
    return max(active, key=lambda a: a.known_on).available if active else True


@dataclass(frozen=True)
class ShareEstimator:
    counts: Callable
    smooth: bool = False


def recent_counts(counts, ages, settings):
    return counts[ages <= settings.window_days].sum(axis=0)


ESTIMATORS = {
    "historical": ShareEstimator(lambda counts, ages, settings: counts.sum(axis=0)),
    "rolling": ShareEstimator(recent_counts),
    "exponential": ShareEstimator(
        lambda counts, ages, settings: np.exp2(-ages / settings.half_life_days) @ counts
    ),
    "bayesian": ShareEstimator(recent_counts, smooth=True),
}


def features(frame):
    return dict(
        location=frame.location_id.to_numpy(),
        period_type=frame.period_type.to_numpy(),
        weekday=frame.bucket_start.dt.weekday.to_numpy(),
        month=frame.bucket_start.dt.month.to_numpy(),
        clock=frame.bucket_start.dt.strftime("%H:%M").to_numpy(),
    )


def estimate(mix, ids, history, counts, target, origin, permitted=None):
    """Use only history strictly before the forecast origin; censor known stockout compositions."""
    stamp = pd.Timestamp(target.bucket_start)
    loc = target.location_id
    ages = (pd.Timestamp(origin) - history.bucket_start.dt.normalize()).dt.days.to_numpy()
    usable = ages > 0
    for product in mix.products.values():
        for a in product.availability:
            if a.known_on <= origin and not a.available:
                mask = history.bucket_start.dt.date.ge(a.start)
                if a.end:
                    mask &= history.bucket_start.dt.date.le(a.end)
                if a.locations:
                    mask &= history.location_id.isin(a.locations)
                usable &= ~mask.to_numpy()
    allowed = np.array([eligible(mix.products[k], stamp.date(), origin, loc) for k in ids])
    if permitted is not None:
        allowed &= permitted
    require(allowed.any(), "no_available_product", "All catalog products are unavailable.", location=loc)
    broad = counts[usable].sum(axis=0)
    group_sizes = pd.Series([mix.products[k].group for k in ids])[allowed].value_counts()
    uniform = np.array([1 / group_sizes[mix.products[k].group] if ok else 0 for k, ok in zip(ids, allowed)])
    prior = broad.copy()
    provenance = mix.prior.source
    if mix.prior.known_on and mix.prior.known_on > origin:
        provenance = "historical_before_prior_known"
    elif provenance == "explicit":
        prior = np.array([mix.prior.weights.get(k, 0) for k in ids])
    elif provenance == "group_uniform":
        prior = uniform.copy()
    elif provenance == "comparable":
        for i, k in enumerate(ids):
            other = mix.products[k].comparable
            if other and broad[i] == 0:
                prior[i] = broad[ids.index(other)]
    prior = normalize(prior * allowed)
    if prior.sum() == 0:
        prior, provenance = normalize(uniform), "group_uniform_fallback"
    ctx = dict(
        location=loc,
        weekday=stamp.weekday(),
        period_type=target.period_type,
        month=stamp.month,
        clock=stamp.strftime("%H:%M"),
    )
    keys = list(mix.context)
    fields = features(history)
    while True:
        mask = usable.copy()
        for k in keys:
            mask &= fields[k] == ctx[k]
        estimator = ESTIMATORS[mix.method]
        recent = estimator.counts(counts[mask], ages[mask], mix) * allowed
        if recent.sum() >= mix.min_context_units or not keys:
            break
        keys.pop()
    posterior = recent + mix.prior.strength * prior if estimator.smooth else recent
    shares = normalize(posterior) if posterior.sum() else prior
    dates = history.loc[usable, "bucket_start"]
    trace = dict(
        method=mix.method,
        context={k: ctx[k] for k in keys},
        prior_source=provenance,
        prior_strength=mix.prior.strength,
        prior_start=str(dates.min().date()) if len(dates) else None,
        prior_end=str(dates.max().date()) if len(dates) else None,
        prior=prior.tolist(),
        historical_share=normalize(broad).tolist(),
        recent_volume=recent.tolist(),
        availability="unknown unless explicitly configured",
    )
    return shares, allowed, trace


def joint(total, shares, allowed, sample, integer):
    delta_total, delta_share = sample
    perturbed = np.maximum(shares + delta_share, 0) * allowed
    return apportion(max(0, total + delta_total), perturbed if perturbed.sum() else shares, integer)


def scenario_errors(blocks, row, seed, n):
    """Use common day draws across forecast buckets, matching location and clock when available."""
    days = sorted(blocks)
    rng = np.random.default_rng([seed, row.bucket_start.date().toordinal()])
    selected = rng.integers(len(days), size=n)
    result = []
    slot = (row.location_id, row.bucket_start.strftime("%H:%M"))
    for index in selected:
        block = blocks[days[index]]
        error = block.get(slot)
        if error is None:
            pool = [v for (loc, _), v in block.items() if loc == row.location_id] or list(block.values())
            error = pool[rng.integers(len(pool))]
        result.append(error)
    return result


def evaluate(cfg, hierarchy_id, mix, raw, prepared, history, target, origin, shared, metrics_only=False):
    """Rolling-origin evaluation; an outer fold can use only earlier folds for selection/calibration."""
    if "matrix" not in shared:
        shared["matrix"] = product_matrix(cfg, raw, prepared, history, mix, origin, hierarchy_id)
    parent, wide, ids = shared["matrix"]
    before = parent.bucket_start < pd.Timestamp(origin)
    parent, wide = parent[before].reset_index(drop=True), wide[before]
    settings = cfg.measures[mix.parent].forecast
    aggregate = history[history.measure_id.eq(mix.parent) & history.bucket_start.lt(pd.Timestamp(origin))]
    if settings.partition == "period_type":
        types = target.period_type.unique()
        require(len(types) == 1, "mix_partition", "Evaluate each aggregate partition separately.")
        select = parent.period_type.eq(types[0])
        parent, wide = parent[select].reset_index(drop=True), wide[select]
        aggregate = aggregate[aggregate.period_type.eq(types[0])]
    required = settings.min_training_days + mix.folds * settings.horizon_days
    require(
        aggregate.bucket_start.dt.normalize().nunique() >= required,
        "mix_history",
        "Insufficient dates for independent rolling folds.",
        required=required,
    )
    if "folds" not in shared:
        outer = []
        days = sorted(aggregate.bucket_start.dt.normalize().unique())
        for number, idx in enumerate(
            range(len(days) - mix.folds * settings.horizon_days, len(days), settings.horizon_days), 1
        ):
            train = aggregate[aggregate.bucket_start < days[idx]]
            names = [m for m in settings.candidates if not MODELS[m].ineligible_reason(train)]
            require(names, "mix_models", "No eligible aggregate candidate in the training partition.")
            sample = aggregate[aggregate.bucket_start.dt.normalize() <= days[idx + settings.horizon_days - 1]]
            tested, _ = rolling_backtest_models(
                sample[KEYS + ["demand_units"]],
                names,
                settings.horizon_days,
                1,
                settings.min_training_days,
                model_parameters=settings.parameters,
            )
            outer.append(tested.assign(fold=number))
        shared["folds"] = pd.concat(outer, ignore_index=True)
    folds = shared["folds"]
    factor = mix.units_per_parent or 1.0
    lookup = {tuple(row): i for i, row in enumerate(parent[KEYS].itertuples(index=False, name=None))}
    blocks, metric_rows, held_out, counts_by_model = defaultdict(dict), [], [], defaultdict(list)
    groups = {
        g: np.array([mix.products[k].group == g for k in ids])
        for g in sorted({p.group for p in mix.products.values()})
    }
    require(
        (len(target) * mix.draws + len(folds)) * len(ids) <= 4_000_000,
        "mix_limit",
        "Reduce the calibration folds, requested buckets, draws or catalog size.",
    )
    cache = {}
    masks_by_period = {}
    parent_measure = cfg.measures[mix.parent]
    for day in set(parent.bucket_start.dt.date) | set(target.bucket_start.dt.date):
        for period in calendar(cfg, day, day):
            exclude = set(period.policy.exclude_groups) | set(parent_measure.exclude_groups)
            excluded = {
                c
                for gid in exclude
                if cfg.product_groups[gid].column == mix.sku_column
                for c in cfg.product_groups[gid].values
            }
            allowed_codes = {c for gid in parent_measure.include_groups for c in cfg.product_groups[gid].values}
            only_codes = bool(parent_measure.include_groups) and all(
                cfg.product_groups[g].column == mix.sku_column for g in parent_measure.include_groups
            )
            permitted = []
            for k in ids:
                statuses = {
                    c not in excluded and (not only_codes or c in allowed_codes) for c in mix.products[k].codes
                }
                require(
                    len(statuses) == 1, "mix_alias_filter", "A period or parent filter splits one catalog leaf."
                )
                permitted.append(statuses.pop())
            masks_by_period[period.id] = np.array(permitted)

    def fitted(row, cutoff):
        key = (cutoff, row.period_id, row.bucket_start.strftime("%H:%M") if "clock" in mix.context else None)
        if key not in cache:
            cache[key] = estimate(mix, ids, parent, wide, row, cutoff, masks_by_period[row.period_id])
        return cache[key]

    for fold, frame in folds.groupby("fold", sort=True):
        compare = fold <= mix.comparison_folds
        if metrics_only and not compare:
            break
        split = "strategy_comparison" if compare else "calibration"
        cutoff = frame.bucket_start.min().date()
        names = list(frame.model_name.unique())
        ranked = [n for n in names if counts_by_model.get(n)]
        best = min(ranked, key=lambda n: (np.mean(counts_by_model[n]), n)) if ranked else names[0]
        new_errors = []
        for r in frame[frame.model_name.eq(best)].itertuples():
            i = lookup.get((r.location_id, r.bucket_start))
            if i is None:
                continue
            row = parent.iloc[i]
            shares, allowed, _ = fitted(row, cutoff)
            total = r.prediction * factor
            point = apportion(total, shares, mix.integer)
            actual = wide[i]
            observed_share = normalize(actual)
            residual = observed_share - shares if actual.sum() else np.zeros_like(shares)
            bounds = None
            if blocks:
                outcomes = np.array(
                    [
                        joint(total, shares, allowed, error, mix.integer)
                        for error in scenario_errors(blocks, row, mix.seed, mix.draws)
                    ]
                )
                bounds = np.quantile(outcomes, [0.1, 0.9], axis=0)
            horizon = (row.bucket_start.date() - cutoff).days + 1
            held_out.append(
                dict(
                    origin=str(cutoff),
                    fold=int(fold),
                    split=split,
                    location_id=row.location_id,
                    period_type=row.period_type,
                    period_id=row.period_id,
                    bucket_start=row.bucket_start.isoformat(),
                    horizon=horizon,
                    aggregate_model=best,
                    aggregate_point=total,
                    aggregate_actual=float(actual.sum()),
                    reconciliation_error=float(point.sum() - (np.floor(total + 0.5) if mix.integer else total)),
                    forecast_by_product=point.tolist(),
                    actual_by_product=actual.tolist(),
                    observed_shares=observed_share.tolist() if actual.sum() else None,
                    estimated_shares=shares.tolist(),
                    error_by_product=(point - actual).tolist(),
                    by_group={g: dict(predicted=float(point[mask].sum()), actual=float(actual[mask].sum()),
                                      observed_share=float(observed_share[mask].sum()) if actual.sum() else None,
                                      estimated_share=float(shares[mask].sum()),
                                      error=float((point[mask] - actual[mask]).sum())) for g, mask in groups.items()},
                    prior_calibration_days=len(blocks),
                )
            )
            for j, k in enumerate(ids):
                metric_rows.append(
                    (
                        row.location_id,
                        horizon,
                        "product",
                        k,
                        point[j],
                        actual[j],
                        shares[j] - observed_share[j] if actual.sum() else np.nan,
                        float(bounds[0, j] <= actual[j] <= bounds[1, j]) if bounds is not None else np.nan,
                        bounds[1, j] - bounds[0, j] if bounds is not None else np.nan,
                        mix.products[k].error_weight,
                        split,
                    )
                )
            for g, mask in groups.items():
                lo, hi = (
                    np.quantile(outcomes[:, mask].sum(axis=1), [0.1, 0.9])
                    if bounds is not None
                    else (np.nan, np.nan)
                )
                observed = actual[mask].sum()
                metric_rows.append(
                    (
                        row.location_id,
                        horizon,
                        "group",
                        g,
                        point[mask].sum(),
                        observed,
                        (shares[mask] - observed_share[mask]).sum() if actual.sum() else np.nan,
                        float(lo <= observed <= hi) if bounds is not None else np.nan,
                        hi - lo,
                        1.0,
                        split,
                    )
                )
            new_errors.append((row.bucket_start, row.location_id, (actual.sum() - total, residual)))
        if not compare:
            for stamp, location, error in new_errors:
                blocks[stamp.date()][location, stamp.strftime("%H:%M")] = error
        for name, sub in frame.groupby("model_name"):
            counts_by_model[name].extend(abs(sub.prediction - sub.actual).tolist())
    require(
        metric_rows and (metrics_only or blocks),
        "mix_history",
        "Missing observations in the required allocation folds.",
    )
    metrics = pd.DataFrame(
        metric_rows,
        columns=[
            "location",
            "horizon",
            "level",
            "id",
            "pred",
            "actual",
            "share_error",
            "covered",
            "width",
            "weight",
            "split",
        ],
    )
    metrics["bias"] = metrics.pred - metrics.actual
    metrics["ae"] = abs(metrics.bias)
    metrics["share_error"] = abs(metrics.share_error)
    metrics["weighted_loss"] = metrics.ae * metrics.weight
    metrics["change"] = metrics.groupby(["location", "level", "id"]).pred.diff().abs()
    summary = metrics.groupby(["split", "location", "horizon", "level", "id"], as_index=False).agg(
        mae=("ae", "mean"),
        bias=("bias", "mean"),
        observations=("ae", "size"),
        absolute_error=("ae", "sum"),
        actual=("actual", "sum"),
        share_mae=("share_error", "mean"),
        interval_coverage=("covered", "mean"),
        interval_width=("width", "mean"),
        interval_samples=("covered", "count"),
        mean_absolute_prediction_change=("change", "mean"),
        operational_weighted_loss=("weighted_loss", "mean"),
    )
    summary["wape"] = summary.absolute_error / summary.actual.replace(0, np.nan)
    from .period_plan import records

    selection_metrics = records(summary[summary.split.eq("strategy_comparison")])
    if metrics_only:
        return dict(selection_metrics=selection_metrics), {}
    summary = summary[summary.split.eq("calibration")]
    # A common ordered day draw preserves the paired total/mix errors and within-day clock structure where available.
    forecast, scenarios, details, group_forecast = [], {}, [], []
    for row in target.itertuples():
        shares, allowed, trace = fitted(row, origin)
        point_total = row.point_prediction * factor
        point = apportion(point_total, shares, mix.integer)
        # A separate coherent allocation of the protected parent is available for planning.
        protected = apportion(row.prediction * factor, shares, mix.integer)
        samples = []
        for error in scenario_errors(blocks, row, mix.seed, mix.draws):
            samples.append(joint(point_total, shares, allowed, error, mix.integer))
        paths = np.array(samples)
        scenarios[row.period_id, row.bucket_start] = paths
        quantiles = np.quantile(paths, [0.5, 0.8, 0.9], axis=0)
        for g, mask in groups.items():
            p50, p80, p90 = np.quantile(paths[:, mask].sum(axis=1), [0.5, 0.8, 0.9])
            group_forecast.append(
                dict(
                    period_id=row.period_id,
                    bucket_start=row.bucket_start.isoformat(),
                    group=g,
                    point=float(point[mask].sum()),
                    share=float(shares[mask].sum()),
                    historical_share=float(np.asarray(trace["historical_share"])[mask].sum()),
                    prior_share=float(np.asarray(trace["prior"])[mask].sum()),
                    protected_allocation=float(protected[mask].sum()),
                    p50=float(p50),
                    p80=float(p80),
                    p90=float(p90),
                )
            )
        for j, sku in enumerate(ids):
            forecast.append(
                dict(
                    period_id=row.period_id,
                    bucket_start=row.bucket_start.isoformat(),
                    product=sku,
                    group=mix.products[sku].group,
                    point=float(point[j]),
                    share=float(shares[j]),
                    historical_share=trace["historical_share"][j],
                    prior_share=trace["prior"][j],
                    protected_allocation=float(protected[j]),
                    p50=float(quantiles[0, j]),
                    p80=float(quantiles[1, j]),
                    p90=float(quantiles[2, j]),
                )
            )
        details.append(
            dict(
                period_id=row.period_id,
                bucket_start=row.bucket_start.isoformat(),
                aggregate_model=row.model_name,
                parent=mix.parent,
                unit=mix.unit,
                units_per_parent=factor,
                parent_point=point_total,
                parent_planning=row.prediction * factor,
                confidence=row.confidence_label,
                **trace,
            )
        )
    return dict(
        products=ids,
        forecast=forecast,
        groups=group_forecast,
        trace=details,
        backtest=held_out,
        metrics=records(summary),
        selection_metrics=selection_metrics,
        calibration_samples=sum(len(block) for block in blocks.values()),
        calibration_days=len(blocks),
        warnings=["unverified_product_availability"] + (["sparse_tail_calibration"] if len(blocks) < 30 else []),
    ), scenarios
