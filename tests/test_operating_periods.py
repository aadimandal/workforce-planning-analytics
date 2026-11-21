"""Deterministic operating-period acceptance tests. All quantities and transactions are synthetic."""
import copy
from datetime import date, timedelta
import json
import unittest
from unittest.mock import patch

import pandas as pd

from backend.main import ROOT
from planning_engine.period_config import Configuration, Problem, calendar, validate_config
from planning_engine.period_demand import Columns, Observation, forecast_measures, prepare
from planning_engine.period_plan import resolve, solve


DAY = date(2026, 1, 16)
PREP = f"downtown/{DAY}/prep"
LUNCH = f"downtown/{DAY}/lunch"


def example():
    return json.loads((ROOT / "configs/examples/restaurant_periods.json").read_text())


def configured(raw):
    return validate_config(Configuration.model_validate(raw))


def transactions(start=DAY, days=1):
    rows = []
    for n in range(days):
        d = start + timedelta(days=n)
        for loc in ("downtown", "north"):
            rows.extend(dict(timestamp=f"{d} 11:00", location=loc, receipt="001", product=item, quantity=q)
                        for item, q in (("sandwich", 80), ("salad", 40), ("bottle", 100)))
    return pd.DataFrame(rows)


def history(cfg, start=DAY, days=1):
    spans = [Observation(location=loc, start=start, end=start+timedelta(days=days-1)) for loc in cfg.locations]
    return prepare(transactions(start, days), cfg, Columns(timestamp="timestamp", location="location"), spans)


def subset(cfg, selected=(PREP,)):
    return resolve(cfg, DAY, DAY, selected)


def demand(cfg, resolved):
    data = history(cfg)
    return data.loc[data.period_id.isin([p.id for p in resolved[1]])].rename(columns={"demand_units": "prediction"})


class PeriodPlanning(unittest.TestCase):
    def setUp(self):
        self.raw = example()
        self.cfg = configured(self.raw)

    def failure(self, code, callback):
        with self.assertRaises(Problem) as caught:
            callback()
        self.assertEqual(caught.exception.detail["code"], code)

    def test_calendar_coverage_observed_zero_and_classification(self):
        planned = calendar(self.cfg, DAY, DAY)
        self.assertEqual(len(planned), 5)
        data = history(self.cfg)
        self.assertFalse(data.bucket_start.dt.hour.eq(10).any())
        self.assertEqual(data.bucket_start.min(), pd.Timestamp(f"{DAY} 11:00"))
        grouped = data[data.period_id.eq(LUNCH)].groupby("measure_id").demand_units.sum().to_dict()
        self.assertEqual(grouped, {"orders": 1, "salad": 40, "sandwich": 80, "drinks": 100})
        self.assertEqual(data.query("measure_id == 'orders' and location_id == 'downtown'").demand_units.eq(0).sum(), 13)
        self.raw["period_types"]["lunch"]["policy"]["exclude_groups"] = ["bottle"]
        self.raw["measures"]["lines"] = {"unit": "rows", "operation": "count_rows", "exclude_groups": ["salad"]}
        d = history(configured(self.raw))
        self.assertEqual(d.loc[d.measure_id.eq("drinks"), "demand_units"].sum(), 0)
        self.assertEqual(d.loc[d.measure_id.eq("lines"), "demand_units"].sum(), 2)
        self.assertTrue(d.bucket_start.dt.date.eq(DAY).all())

    def test_invalid_raw_data_never_silently_zero(self):
        cfg = self.cfg
        spans = [Observation(location=l, start=DAY, end=DAY) for l in cfg.locations]
        cols = Columns(timestamp="timestamp", location="location")
        raw = transactions().astype(str)
        self.failure("unknown_column", lambda: prepare(raw.drop(columns="product"), cfg, cols, spans))
        raw.loc[0, "quantity"] = "bad"
        self.failure("invalid_measure_value", lambda: prepare(raw, cfg, cols, spans))
        raw.loc[0, "timestamp"] = f"{DAY} 10:30"
        self.failure("closed_bucket", lambda: prepare(raw, cfg, cols, spans))
        self.failure("unobserved_date", lambda: prepare(transactions(DAY+timedelta(days=1)), cfg, cols, spans))
        raw = transactions()
        raw.loc[1, "timestamp"] = f"{DAY} 11:30"
        self.failure("ambiguous_transaction_bucket", lambda: prepare(raw, cfg, cols, spans))

    def test_split_schedule_inheritance_and_exceptions(self):
        cfg = self.raw
        cfg["locations"]["downtown"]["overrides"] = {"prep": {"roles": {"cook": {"core": 2}}}}
        special = dict(id="special", period_type="prep", start="08:00", end="10:00", policy={"roles": {"cook": {"core": 3}}})
        cfg["locations"]["downtown"]["exceptions"] = {DAY.isoformat(): [special]}
        cfg["locations"]["north"]["closed"] = [{"start": DAY.isoformat(), "end": DAY.isoformat()}]
        c = configured(cfg)
        p, = calendar(c, DAY, DAY)
        self.assertEqual((p.slot.id, p.policy.roles["cook"].core, p.provenance["roles.cook"]), ("special", 3, "scheduled_period"))
        p = calendar(c, DAY+timedelta(days=1), DAY+timedelta(days=1))[0]
        self.assertEqual(p.policy.roles["cook"].core, 2)
        self.assertEqual(p.provenance["rules.lunch_prep"], "period_type")

    def test_grid_overlap_adjacency_and_overnight(self):
        raw = self.raw
        lunch = raw["locations"]["downtown"]["schedule"][1]
        lunch["start"] = "11:15"
        self.failure("bucket_alignment", lambda: configured(raw))
        raw["bucket_minutes"] = 15
        self.assertEqual(configured(raw).bucket_minutes, 15)
        lunch["start"] = "09:45"
        self.failure("period_overlap", lambda: configured(raw))
        lunch["start"] = "10:00"
        configured(raw)
        lunch["end"] = "07:00"
        self.failure("period_order", lambda: configured(raw))

    def test_source_resolved_once_and_shortage_then_cost(self):
        resolved = subset(self.cfg)
        d = demand(self.cfg, resolved)
        r = solve(self.cfg, resolved, d, "historical")
        self.assertEqual([v["required_headcount"] for v in r["coverage"]], [2]*4)
        self.assertEqual((r["paid_hours"], r["labor_cost"], r["weighted_shortage"]), (4, 80, 0))
        trace, = r["trace"]
        self.assertEqual([t["sum"] for t in trace["inputs"]], [80, 40])
        self.assertEqual(trace["source_workload"], 120)
        self.assertIsNone(trace["bucket_workload"])
        self.assertEqual(trace["policy_source"], "period_type")
        self.assertGreaterEqual(r["continuity"][0]["full_slots"], 1)
        self.assertEqual(r["status"], "covered")
        self.raw["roles"]["cook"]["maximum_headcount"] = 1
        cfg = configured(self.raw)
        r = solve(cfg, subset(cfg), d, "historical")
        self.assertEqual((r["weighted_shortage"], r["labor_cost"], r["status"]), (4, 40, "shortage"))

    def test_offset_multiple_sources_maximum_and_partial_window(self):
        raw = self.raw
        rule = raw["period_types"]["prep"]["policy"]["rules"]["lunch_prep"]
        for t in rule["inputs"]:
            t["source"].update(selector="date_offset", day_offset=1, cardinality="all")
        rule.update(aggregation="maximum", window={"start": "09:00", "end": "10:00"}, combination="core_plus_variable")
        sched = raw["locations"]["downtown"]["schedule"]
        sched.append({**sched[1], "id": "late", "start": "15:00", "end": "16:00"})
        c = configured(raw)
        ds, all_periods, refs = subset(c)
        self.assertEqual(len(all_periods), 3)
        matches = refs[PREP, "lunch_prep", 0]
        self.assertEqual(len(matches), 2)
        self.assertTrue(all(p.day == DAY+timedelta(days=1) for p in matches))
        d = history(c, DAY+timedelta(days=1))
        d = d[d.period_id.isin([p.id for p in matches])].rename(columns={"demand_units":"prediction"})
        d.loc[d.period_id.str.endswith("/late") & d.measure_id.eq("sandwich"), "prediction"] = 20
        result = solve(c, (ds, all_periods, refs), d, "hypothetical")
        self.assertEqual([row["required_headcount"] for row in result["coverage"]], [1, 1, 3, 3])
        self.assertEqual(result["paid_hours"], 4)
        self.failure("missing_forecast", lambda: solve(c, (ds, all_periods, refs), d.iloc[1:].query("measure_id != 'salad'"), "hypothetical"))

    def test_selector_failures_units_and_dependency_cycles(self):
        raw = self.raw
        self.failure("missing_destination", lambda: subset(self.cfg, ["nowhere"]))
        prep_rules = raw["period_types"]["prep"]["policy"]["rules"]
        term = prep_rules["lunch_prep"]["inputs"][0]
        term["source"]["order"] = "before_destination"
        self.failure("temporal_order", lambda: subset(configured(raw)))
        term["source"]["order"] = "after_destination"
        location = raw["locations"]["downtown"]
        location["exceptions"] = {str(DAY): [dict(id="prep", period_type="prep", start="08:00", end="10:00")]}
        self.failure("missing_source", lambda: subset(configured(raw)))
        del location["exceptions"]
        location["schedule"].append({**location["schedule"][1], "id":"late", "start":"15:00", "end":"16:00"})
        self.failure("ambiguous_source", lambda: subset(configured(raw)))
        location["schedule"].pop()
        prep_rules["lunch_prep"]["inputs"].append(copy.deepcopy(term))
        self.failure("duplicate_source", lambda: configured(raw))
        prep_rules["lunch_prep"]["inputs"].pop()
        raw["period_types"]["prep"]["policy"]["measures"] = ["orders"]
        raw["period_types"]["lunch"]["policy"]["rules"]["loop"] = dict(role="cashier", kind="ratio", combination="max_with_core",
                            units_per_worker=10, inputs=[dict(measure="orders", source=dict(period_type="prep"))])
        self.failure("dependency_cycle", lambda: subset(configured(raw), [PREP, LUNCH]))
        self.failure("dependency_cycle", lambda: subset(configured(raw), [PREP]))
        raw["measures"]["salad"]["unit"] = "minutes"
        self.failure("incompatible_units", lambda: configured(raw))

    def test_core_peak_only_and_everyone_full_period(self):
        raw = self.raw
        policy = raw["period_types"]["prep"]["policy"]
        policy["rules"]["lunch_prep"]["window"] = {"start":"09:30", "end":"10:00"}
        c = configured(raw)
        resolved = subset(c)
        d = demand(c, resolved)
        core = solve(c, resolved, d, "historical")
        self.assertEqual(core["paid_hours"], 2.5)
        self.assertEqual(core["continuity"][0]["full_slots"], 1)
        all_roles = solve(c, resolved, d, "historical", {(PREP, "cook"): "everyone_full_period"})
        self.assertEqual((all_roles["paid_hours"], all_roles["continuity"][0]["full_slots"]), (4, 2))
        policy["shift"] = {"maximum_hours":1}
        c = configured(raw)
        broken = solve(c, subset(c), d, "historical")
        self.assertTrue(all(r["shortage_headcount"] == 0 for r in broken["coverage"]))
        self.assertEqual((broken["status"], broken["weighted_shortage"], broken["continuity"][0]["shortage"]), ("shortage", 1, 1))
        policy["shift"] = {"minimum_hours":2.5, "maximum_hours":2.5, "post_shift_buffer_minutes":30}
        c = configured(raw)
        buffered = solve(c, subset(c), d, "historical")
        self.assertEqual((buffered["paid_hours"], buffered["labor_cost"], buffered["status"]), (5, 100, "covered"))
        self.assertTrue(all(s["shift_end"].startswith(f"{DAY}T10:30") for s in buffered["shifts"]))

    def test_forecast_pooling_chronology_confidence_and_horizon(self):
        c = self.cfg
        d = history(c, DAY-timedelta(days=15), 17)
        # Include observations beyond the plan origin; they cannot be used to train or calibrate.
        d.loc[d.bucket_start.dt.date >= DAY, "demand_units"] = 99999
        resolved = resolve(c, DAY, DAY)
        with patch("planning_engine.period_demand.rolling_backtest_models", wraps=__import__("forecast_candidates").rolling_backtest_models) as backtest:
            predicted, scores, warnings = forecast_measures(c, d, resolved[1])
        self.assertEqual(backtest.call_count, 4)
        for call in backtest.call_args_list:
            self.assertLess(call.args[0].bucket_start.max().date(), DAY)
        self.assertEqual(set(predicted.confidence_quantile), {.9})
        self.assertEqual(set(scores.partition), {"pooled"})
        self.assertEqual(warnings, [])
        self.assertEqual(solve(c, resolved, predicted, "forecast")["weighted_shortage"], 0)
        self.raw["measures"]["orders"]["forecast"]["partition"] = "period_type"
        _, boards, _ = forecast_measures(configured(self.raw), d, resolved[1])
        self.assertEqual(set(boards.loc[boards.measure_id.eq("orders"), "partition"]), {"lunch", "dinner"})
        self.failure("insufficient_history", lambda: forecast_measures(c, d[d.bucket_start >= pd.Timestamp(DAY-timedelta(days=2))], resolved[1]))

    def test_next_day_forecast_cannot_train_on_prep_day(self):
        rule = self.raw["period_types"]["prep"]["policy"]["rules"]["lunch_prep"]
        for t in rule["inputs"]:
            t["source"].update(selector="date_offset", day_offset=1)
        c = configured(self.raw)
        resolved = subset(c)
        d = history(c, DAY-timedelta(days=12), 14)
        d.loc[d.bucket_start.dt.date >= DAY, "demand_units"] = 99999
        with patch("planning_engine.period_demand.rolling_backtest_models", wraps=__import__("forecast_candidates").rolling_backtest_models) as backtest:
            values, _, _ = forecast_measures(c, d, resolved[1])
        self.assertTrue(all(call.args[0].bucket_start.max().date() < DAY for call in backtest.call_args_list))
        self.assertEqual({s.day for s in resolved[1]}, {DAY, DAY+timedelta(days=1)})
        self.assertEqual(solve(c, resolved, values, "forecast")["labor_cost"], 80)

    def test_linked_fixed_minimum_threshold_and_shared_window(self):
        policy = self.raw["period_types"]["prep"]["policy"]
        rule = policy["rules"]["lunch_prep"]
        rule.update(kind="fixed", inputs=rule["inputs"][:1], headcount=2)
        del rule["units_per_worker"]
        policy["fixed_windows"] = {"opening":dict(start="08:00",end="08:30",roles=["cook","cashier"],headcount=3)}
        c = configured(self.raw)
        r = solve(c, subset(c), demand(c,subset(c)), "historical")
        self.assertEqual(r["labor_cost"],87.5)
        self.assertEqual(r["fixed_coverage"][0]["shortage_headcount"],0)
        rule.update(kind="threshold", threshold=81, headcount=3)
        c = configured(self.raw)
        r = solve(c, subset(c), demand(c,subset(c)), "historical")
        self.assertTrue(all(row["required_headcount"]==1 for row in r["coverage"] if row["role_id"]=="cook"))
        self.assertTrue(all(n==0 for n in r["trace"][0]["headcount"]))

    def test_overlap_requires_explicit_workload_and_distinct_roles(self):
        self.raw["measures"]["salad"]["include_groups"] = ["sandwich"]
        self.failure("overlapping_measures", lambda: configured(self.raw))
        for p, rid in (("prep","lunch_prep"),("lunch","pack_items")):
            self.raw["period_types"][p]["policy"]["rules"][rid]["allow_overlapping_measures"] = True
        configured(self.raw)
        self.raw["period_types"]["lunch"]["policy"]["rules"]["pack_items"]["role"] = "cashier"
        self.failure("dedicated_role_conflict", lambda: configured(self.raw))

    def test_zero_cap_reports_shortage_and_no_selected_shifts(self):
        self.raw["roles"]["cook"]["maximum_headcount"] = 0
        c = configured(self.raw)
        r = solve(c, subset(c), demand(c,subset(c)), "historical")
        self.assertEqual((r["status"], r["shifts"], r["weighted_shortage"]), ("shortage", [], 9))
