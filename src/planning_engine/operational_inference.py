"""Connect allocation scenarios and queue service targets to the standard forecasting and staffing paths."""

from collections import defaultdict
import numpy as np
import pandas as pd

from .period_config import require
from .period_demand import forecast_measures
from .period_plan import applicable
from .product_mix import evaluate, projection
from .service_queue import simulate


def allocated_forecast(cfg, history, raw, prepared, periods, requested, compare_methods=()):
    base = set(requested)
    specs = defaultdict(list)
    for p in periods:
        for name, mix in p.policy.mixes.items():
            if not any((p.id, mid) in requested for mid in mix.outputs + [mix.parent]):
                continue
            base.add((p.id, mix.parent))
            base.difference_update((p.id, mid) for mid in mix.outputs)
            partition = (
                p.slot.period_type if cfg.measures[mix.parent].forecast.partition == "period_type" else "pooled"
            )
            specs[name, mix.model_dump_json(), partition].append(p)
    forecast, scores, warnings = forecast_measures(cfg, history, periods, base)
    reports, paths, extra = [], {}, []
    for (name, _, partition), instances in specs.items():
        mix = instances[0].policy.mixes[name]
        target = forecast[
            forecast.period_id.isin([p.id for p in instances]) & forecast.measure_id.eq(mix.parent)
        ].copy()
        shared = {}
        cutoff = min(p.day for p in periods)
        report, draws = evaluate(cfg, name, mix, raw, prepared, history, target, cutoff, shared)
        report["strategy_comparison"] = {}
        for method in dict.fromkeys(compare_methods):
            alternative = mix.model_copy(update={"method": method})
            comparison = (
                report
                if method == mix.method
                else evaluate(
                    cfg, name, alternative, raw, prepared, history, target, cutoff, shared, metrics_only=True
                )[0]
            )
            report["strategy_comparison"][method] = comparison["selection_metrics"]
        report.pop("selection_metrics")
        report.update(
            id=name, partition=partition, provenance={p.id: p.provenance["mixes." + name] for p in instances}
        )
        reports.append(report)
        leaf = np.array([r["protected_allocation"] for r in report["forecast"]]).reshape(len(target), -1)
        point = np.array([r["point"] for r in report["forecast"]]).reshape(len(target), -1)
        report["output_products"] = {}
        for mid in mix.outputs:
            mask = projection(cfg, mix, report["products"], mid)
            report["output_products"][mid] = [sku for sku, included in zip(report["products"], mask) if included]
            child = target[["period_id", "location_id", "bucket_start", "period_type", "confidence_label"]].copy()
            child = child.assign(
                measure_id=mid,
                prediction=leaf @ mask,
                point_prediction=point @ mask,
                model_name="allocation/" + name,
                confidence_source="allocation_of_protected_parent",
            )
            for key, draw in draws.items():
                paths[key[0], mid, key[1]] = (len(reports) - 1, draw @ mask)
            extra.append(child)
        report["joint_scenarios"] = [
            dict(period_id=pid, bucket_start=ts.isoformat(), units=draw.tolist(), totals=draw.sum(axis=1).tolist())
            for (pid, ts), draw in draws.items()
        ]
    return pd.concat([forecast, *extra], ignore_index=True), scores, warnings, reports, paths


def protected_workloads(cfg, resolved, paths, quantile, rule_ids=None):
    """Transform whole joint draws first, then take one quantile of the combined rule workload."""
    if quantile is None:
        return {}
    result = {}
    destinations, _, sources = resolved
    for p in destinations:
        for rid, rule in p.policy.rules.items():
            if rule_ids is not None and rid not in rule_ids:
                continue
            if not rule.inputs or not applicable(rule, p):
                continue
            active = [
                t
                for t in p.buckets(cfg)
                if not rule.window or rule.window.start <= t.strftime("%H:%M") < rule.window.end
            ]
            terms = []
            pools = set()
            missing = False
            for i, term in enumerate(rule.inputs):
                matched = sources.get((p.id, rid, i))
                keys = (
                    [(s.id, term.measure, t) for s in matched for t in s.buckets(cfg)]
                    if matched
                    else [(p.id, term.measure, t) for t in active]
                )
                if not all(k in paths for k in keys):
                    missing = True
                    continue
                pools.update(paths[k][0] for k in keys)
                samples = np.stack([paths[k][1] for k in keys])
                if matched:
                    samples = (samples.sum(axis=0) if rule.aggregation == "sum" else samples.max(axis=0))[None, :]
                terms.append(term.coefficient * samples)
            if terms:
                require(
                    not missing and len(pools) == 1,
                    "joint_scope",
                    "A protected rule needs a single common product scenario ensemble.",
                    rule=rid,
                )
                combined = sum(terms)
                quantities = np.quantile(combined, quantile, axis=1, method="higher")
                if len(quantities) == 1:
                    quantities = np.repeat(quantities, len(active))
                result[p.id, rid] = dict(
                    quantile=quantile, draws=combined.shape[1], quantities=quantities.tolist()
                )
    require(
        rule_ids is None or set(rule_ids) == {rid for _, rid in result},
        "joint_scope",
        "Selected workload rules need joint scenario inputs.",
    )
    return result


def queue_requirements(cfg, destinations, forecast):
    lookup = {
        (r.period_id, r.measure_id, pd.Timestamp(r.bucket_start)): r.prediction for r in forecast.itertuples()
    }
    chains = defaultdict(list)
    for p in sorted(destinations, key=lambda p: (p.location, p.day, p.slot.start)):
        for name, s in p.policy.stations.items():
            group = chains[p.location, name]
            join = False
            if group and s.assumptions.boundary == "carry_adjacent":
                prev = group[-1][-1]
                join = prev.day == p.day and prev.slot.end == p.slot.start and prev.policy.stations[name] == s
            if join:
                group[-1].append(p)
            else:
                group.append([p])
    analyses, floors = {}, defaultdict(dict)
    budget = 0
    for (_, name), groups in chains.items():
        for periods in groups:
            s = periods[0].policy.stations[name]
            keys = [(p.id, s.measure, t) for p in periods for t in p.buckets(cfg)]
            require(
                all(k in lookup for k in keys),
                "missing_station_demand",
                "Station forecast is incomplete.",
                station=name,
            )
            volume = [lookup[k] for k in keys]
            q = s.assumptions
            candidates = sorted(set(q.server_candidates))
            budget += (
                (sum(volume) * q.customers_per_unit * q.attempted_demand_multiplier + q.initial_queue)
                * q.replications
                * (len(candidates) + 2)
            )
            require(
                budget < 2_000_000, "queue_limit", "Reduce total simulation volume across candidate capacities."
            )
            width = 60 * cfg.bucket_minutes
            profiles = {
                n: simulate(volume, [n] * len(keys), width, q)
                for n in sorted(set(candidates + [q.active_servers]))
            }
            chosen = next((n for n in candidates if profiles[n]["target_met"]), max(candidates))
            key = periods[0].id + "/" + name
            analyses[key] = dict(
                station=name,
                period_ids=[p.id for p in periods],
                role=s.role,
                measure=s.measure,
                provenance=periods[0].provenance["stations." + name],
                assumptions=q.model_dump(),
                arrival_basis="assumed_from_demand_volume",
                volume=volume,
                base_servers=q.active_servers,
                capacities=profiles,
                recommended_capacity=chosen if profiles[chosen]["target_met"] else None,
                compiled_capacity=chosen,
                candidate_target_met=profiles[chosen]["target_met"],
                interpretation="forward simulation conditional on arrivals, service and capacity",
            )
            for p in periods:
                floors[p.id][s.role] = dict(
                    minimum=chosen,
                    station=name,
                    rule_id="station/" + name,
                    policy_source=p.provenance["stations." + name],
                    candidate_target_met=profiles[chosen]["target_met"],
                )
    return analyses, floors


def check_schedule(cfg, destinations, analyses, plan):
    periods = {p.id: p for p in destinations}
    coverage = {
        (r["period_id"], r["role_id"], pd.Timestamp(r["bucket_start"])): r["scheduled_headcount"]
        for r in plan["coverage"]
    }
    result = {}
    for key, a in analyses.items():
        ps = [periods[pid] for pid in a["period_ids"]]
        s = ps[0].policy.stations[a["station"]]
        actual = [coverage[p.id, s.role, t] for p in ps for t in p.buckets(cfg)]
        result[key] = dict(servers=actual, **simulate(a["volume"], actual, cfg.bucket_minutes * 60, s.assumptions))
    return result
