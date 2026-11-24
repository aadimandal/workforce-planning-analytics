"""Resolve forecast relationships first, compile headcounts, then use the shared two-stage optimizer."""
from collections import defaultdict
from datetime import timedelta
from decimal import Decimal, ROUND_CEILING
from graphlib import CycleError, TopologicalSorter

import pandas as pd

from staffing_optimizer import optimize
from .period_config import Problem, calendar, constraints, require, validate_addition


def applicable(rule, period):
    return ((rule.weekdays is None or period.day.weekday() in rule.weekdays)
            and (rule.dates is None or period.day in rule.dates))


def resolve(cfg, start, end, destination_ids=None):
    scheduled = calendar(cfg, start, end)
    destinations = scheduled
    if destination_ids is not None:
        destinations = [p for p in scheduled if p.id in destination_ids]
        require(len(destinations) == len(destination_ids), "missing_destination",
                "Each requested destination must identify one scheduled period in the selected dates.")
    require(destinations, "empty_calendar", "No destination periods within the requested dates.")
    all_periods = {p.id: p for p in destinations}
    by_day = defaultdict(list)
    for p in scheduled:
        by_day[p.day].append(p)
    sources, graph = {}, defaultdict(set)
    for p in destinations:
        for rid, rule in p.policy.rules.items():
            if not applicable(rule, p):
                continue
            used = defaultdict(set)
            for i, term in enumerate(rule.inputs):
                s = term.source
                if not s:
                    continue
                day = p.day + timedelta(days=s.day_offset)
                if day not in by_day:
                    by_day[day] = calendar(cfg, day, day)
                matches = [other for other in by_day[day] if other.location == p.location and other.slot.period_type == s.period_type]
                require(matches, "missing_source", "No matching source on the configured date.",
                        destination=p.id, rule=rid, source_type=s.period_type, date=str(day))
                require(s.cardinality == "all" or len(matches) == 1, "ambiguous_source", "Expected exactly one source period.",
                        destination=p.id, rule=rid, matches=[m.id for m in matches])
                for m in matches:
                    require(m.id != p.id, "dependency_cycle", "A cross-period rule refers to itself.", rule=rid)
                    require(term.measure in m.policy.measures, "unavailable_measure", "Source period does not supply this measure.",
                            source=m.id, measure=term.measure)
                    require(term.measure not in used[m.id], "duplicate_source", "Source measure would be counted twice.", rule=rid)
                    for other in used[m.id]:
                        validate_addition(cfg, rid, rule, other, term.measure)
                    require(s.order == "any" or (s.order == "before_destination" and (m.day, m.slot.end) <= (p.day, p.slot.start))
                            or (s.order == "after_destination" and (m.day, m.slot.start) >= (p.day, p.slot.end)),
                            "temporal_order", "Source does not satisfy the declared temporal relationship.", source=m.id, destination=p.id)
                    used[m.id].add(term.measure)
                    graph[p.id].add(m.id)
                    all_periods[m.id] = m
                sources[p.id, rid, i] = matches
    # A destination-only preview can still refer to a source whose own rule points back.
    # Inspect reachable edges on the resolved calendar, without expanding staffing recursively.
    inspect = [p for p in all_periods.values() if p.id not in graph]
    examined = set(graph)
    while inspect:
        source_period = inspect.pop()
        if source_period.id in examined:
            continue
        examined.add(source_period.id)
        for rule in source_period.policy.rules.values():
            if not applicable(rule, source_period):
                continue
            for term in rule.inputs:
                if term.source:
                    day = source_period.day + timedelta(days=term.source.day_offset)
                    for other in by_day.get(day, []):
                        if other.location == source_period.location and other.slot.period_type == term.source.period_type:
                            graph[source_period.id].add(other.id)
                            if other.id not in examined:
                                inspect.append(other)
    try:
        tuple(TopologicalSorter(graph).static_order())
    except CycleError as exc:
        raise Problem("dependency_cycle", "Resolved periods form a cycle.", periods=exc.args[1]) from exc
    return destinations, list(all_periods.values()), sources


def transform(rule, demand):
    if rule.kind == "fixed":
        return rule.headcount
    if rule.kind == "threshold":
        return rule.headcount if demand >= Decimal(str(rule.threshold)) else 0
    return int((demand / Decimal(str(rule.units_per_worker))).to_integral_value(rounding=ROUND_CEILING))


def compile_period(cfg, p, sources, values, origin, workload=None, station_floors=None):
    buckets = p.buckets(cfg)
    shared, extras, trace = defaultdict(int), defaultdict(int), []
    for rid, rule in p.policy.rules.items():
        if not applicable(rule, p):
            continue
        active = [ts for ts in buckets if not rule.window or rule.window.start <= ts.strftime("%H:%M") < rule.window.end]
        terms = []
        totals = [Decimal(0)] * len(active)
        for i, term in enumerate(rule.inputs):
            coefficient = Decimal(str(term.coefficient))
            periods = sources.get((p.id, rid, i))
            if periods:
                demand = []
                for m in periods:
                    series = series_for(values, m, term.measure, cfg)
                    demand.extend(series)
                    terms.append(term_trace(cfg, m, term, series, rule.aggregation))
                aggregate = sum(demand) if rule.aggregation == "sum" else max(demand)
                totals = [v + coefficient * aggregate for v in totals]
            else:
                series = series_for(values, p, term.measure, cfg)
                terms.append(term_trace(cfg, p, term, series, "per_bucket"))
                local = dict(zip(buckets, series))
                totals = [v + coefficient * local[ts] for v, ts in zip(totals, active)]
        protection = (workload or {}).get((p.id,rid))
        if protection:
            totals = [Decimal(str(amount)) for amount in protection["quantities"]]
        counts = [transform(rule, amount) for amount in totals]
        for ts, count in zip(active, counts):
            key = (rule.role, ts)
            if rule.combination == "max_with_core":
                shared[key] = max(shared[key], count)
            else:
                extras[key] += count
        cross_period = any(t.source is not None for t in rule.inputs)
        trace.append(dict(period_id=p.id, period_type=p.slot.period_type, role_id=rule.role, rule_id=rid,
                          origin=origin, policy_source=p.provenance.get(f"rules.{rid}"), inputs=terms,
                          risk_basis="joint_product_workload" if protection else ("measure_specific" if origin == "forecast" else None),
                          workload_protection=protection,
                          transformation=rule.model_dump(mode="json", exclude_none=True), rounding="ceiling" if "ratio" in rule.kind else "none",
                          buckets=[ts.isoformat() for ts in active],
                          source_workload=float(totals[0]) if cross_period else None,
                          bucket_workload=None if cross_period else [float(v) for v in totals], headcount=counts))
    rows = []
    roles = set(p.policy.roles) | {rule.role for rule in p.policy.rules.values()} | {
        role for w in p.policy.fixed_windows.values() for role in w.roles}
    floors = (station_floors or {}).get(p.id,{})
    roles.update(floors)
    for role in sorted(roles):
        settings = cfg.roles[role]
        core = p.policy.roles[role].core if role in p.policy.roles else 0
        for ts in buckets:
            key = role, ts
            total = max(core, shared[key]) + extras[key]
            if role in floors:
                total = max(total, floors[role]["minimum"])
            rows.append(dict(location_id=p.location, role_id=role, bucket_start=ts, required_headcount=total,
                             core=core, variable=total-core, hourly_cost=settings.hourly_cost, shortage_weight=settings.shortage_weight,
                             maximum_headcount=settings.maximum_headcount))
    trace.extend(dict(period_id=p.id,role_id=role,origin="queue_service_level",**floor) for role,floor in floors.items())
    return pd.DataFrame(rows), trace


def series_for(values, p, measure, cfg):
    keys = [(p.id, measure, ts) for ts in p.buckets(cfg)]
    require(all(k in values for k in keys), "missing_forecast", "Required measure buckets are missing.",
            source=p.id, measure=measure)
    return [values[k] for k in keys]


def term_trace(cfg, p, term, series, aggregation):
    measure = cfg.measures[term.measure]
    return dict(source_period=p.id, measure=term.measure, unit=measure.unit, coefficient=term.coefficient,
                sum=float(sum(series)), maximum=float(max(series)), bucket_count=len(series), aggregation=aggregation,
                include_groups=measure.include_groups, exclude_groups=measure.exclude_groups,
                period_exclusions=p.policy.exclude_groups)


def records(frame):
    import json
    return json.loads(frame.to_json(orient="records", date_format="iso", double_precision=15))


def solve(cfg, resolved, predictions, origin, overrides=None, *, workload=None, station_floors=None):
    destinations, periods, sources = resolved
    allowed = {p.id: p for p in periods}
    values = {}
    for row in predictions.itertuples(index=False):
        key = (row.period_id, row.measure_id, pd.Timestamp(row.bucket_start))
        period = allowed.get(row.period_id)
        require(period is not None and row.measure_id in period.policy.measures, "unexpected_measure",
                "Value references a period or measure outside this preview.", period=row.period_id)
        stamp = key[2]
        require(stamp.tz is None and stamp.date() == period.day and period.slot.start <= stamp.strftime("%H:%M") < period.slot.end
                and stamp == stamp.floor(f"{cfg.bucket_minutes}min"), "unexpected_bucket", "Value outside source grid.")
        require(key not in values, "duplicate_bucket", "Duplicate source measure bucket.")
        value = Decimal(str(row.prediction))
        require(value.is_finite() and value >= 0, "invalid_demand", "Demand must be finite and nonnegative.")
        values[key] = value
    result = dict(shifts=[], coverage=[], fixed_coverage=[], shortages=[], continuity=[], trace=[], warnings=[],
                  period_solver_status=[], paid_hours=0.0, active_hours=0.0, labor_cost=0.0, weighted_shortage=0.0,
                  ordinary_shortage_slots=0, fixed_shortage_slots=0, uncovered_worker_slots=0, continuity_shortage=0)
    for p in destinations:
        req, trace = compile_period(cfg, p, sources, values, origin, workload, station_floors)
        result["trace"].extend(trace)
        if req.empty:
            continue
        buckets = p.buckets(cfg)
        stop = buckets[-1] + pd.Timedelta(minutes=cfg.bucket_minutes)
        full_roles, fixed = set(), []
        for wid, w in p.policy.fixed_windows.items():
            for ts in buckets:
                if w.start <= ts.strftime("%H:%M") < w.end:
                    fixed.append(dict(location_id=p.location, bucket_start=ts, coverage_until=ts + pd.Timedelta(minutes=cfg.bucket_minutes),
                                      window_id=wid, constraint_type="fixed_window", minimum_headcount=w.headcount, eligible_roles=w.roles))
        for role in req.role_id.unique():
            base = p.policy.roles.get(role)
            mode = (overrides or {}).get((p.id, role), base.continuity if base else "flexible")
            if mode == "everyone_full_period":
                full_roles.add(role)
            if base and base.core and mode != "flexible":
                fixed.append(dict(location_id=p.location, bucket_start=buckets[0], coverage_until=stop,
                                  window_id=f"core/{role}", constraint_type="continuity", minimum_headcount=base.core, eligible_roles=[role]))
        plan = optimize(req, constraints(cfg, p.policy), pd.DataFrame(fixed), full_period_roles=frozenset(full_roles))
        shifts, coverage = plan["shifts"], plan["coverage"]
        result["period_solver_status"].append({"period_id": p.id, "solver_status": plan["solver_status"],
                                                "coverage_status": plan["coverage_status"]})
        for metric in ("weighted_shortage", "paid_hours", "active_hours", "ordinary_shortage_slots", "fixed_shortage_slots",
                       "uncovered_worker_slots", "continuity_shortage"):
            result[metric] += plan[metric]
        result["labor_cost"] += plan["estimated_labor_cost"]
        coverage = coverage.merge(req[["role_id", "bucket_start", "core", "variable"]], on=["role_id", "bucket_start"], validate="one_to_one")
        for role in req.role_id.unique():
            base = p.policy.roles.get(role)
            mode = (overrides or {}).get((p.id, role), base.continuity if base else "flexible")
            n = int(shifts.loc[shifts.role_id.eq(role) & shifts.coverage_start.eq(buckets[0]) & shifts.coverage_end.eq(stop), "headcount"].sum())
            required = base.core if base and mode != "flexible" else 0
            missing = max(0, required-n)
            result["continuity"].append(dict(period_id=p.id, role_id=role, policy=mode, full_slots=n, required=required, shortage=missing))
            if missing or (mode == "everyone_full_period" and coverage.loc[coverage.role_id.eq(role), "shortage_headcount"].any()):
                result["warnings"].append(dict(code="full_period_shortfall", period=p.id, role=role))
        for key, frame in (("shifts", shifts), ("coverage", coverage), ("fixed_coverage", plan["fixed_coverage"]),
                           ("shortages", plan["shortages"])):
            result[key].extend(records(frame.assign(period_id=p.id, period_type=p.slot.period_type)))
    result["status"] = "shortage" if result["uncovered_worker_slots"] or result["continuity_shortage"] else "covered"
    return result
