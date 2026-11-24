"""Acceptance checks for empirical allocation, timing evidence and queue-aware staffing."""

from datetime import timedelta
from io import BytesIO
from types import SimpleNamespace
import unittest

import numpy as np
import pandas as pd
from openpyxl import load_workbook
from pydantic import ValidationError
from fastapi.testclient import TestClient

from backend.main import app
from examples.inference_workflows import DAY, LUNCH, PREP, configuration, restaurant, capacity_fixture
from planning_engine.period_config import Configuration, Problem, calendar, validate_config
from planning_engine.period_demand import Columns
from planning_engine.inference_contract import Mix, Queue
from planning_engine.product_mix import estimate, joint, apportion
from planning_engine.service_queue import simulate, trajectory
from planning_engine.transaction_timing import timing_evidence
from planning_engine.operational_inference import queue_requirements, check_schedule


class ProductAllocation(unittest.TestCase):
    def setUp(self):
        self.raw = configuration()["period_types"]["lunch"]["policy"]["mixes"]["food"]
        self.raw.update(
            context=["location", "weekday"],
            window_days=2,
            min_context_units=1,
            prior={"source": "explicit", "strength": 10, "known_on": "2020-01-01", "weights": {"turkey": 1.0}},
        )
        self.ids = ["chicken", "salad", "turkey"]
        self.rows = pd.DataFrame(
            {
                "bucket_start": pd.to_datetime(["2026-01-20", "2026-01-31", "2026-02-02"]),
                "location_id": ["downtown"] * 3,
                "period_type": ["lunch"] * 3,
            }
        )
        self.counts = np.array([[0, 50, 0], [10, 0, 0], [0, 9000, 0]], float)
        self.row = SimpleNamespace(bucket_start=pd.Timestamp(DAY), location_id="downtown", period_type="lunch")

    def fit(self):
        return estimate(Mix.model_validate(self.raw), self.ids, self.rows, self.counts, self.row, DAY)

    def test_all_estimators_and_context_fallback(self):
        share, _, trace = self.fit()
        np.testing.assert_allclose(share, [0.5, 0, 0.5])
        self.assertEqual(trace["context"], {"location": "downtown"})
        self.assertEqual(trace["prior_end"], "2026-01-31")
        self.raw["prior"]["strength"] = 30
        np.testing.assert_allclose(self.fit()[0], [0.25, 0, 0.75])
        self.raw["method"] = "historical"
        np.testing.assert_allclose(self.fit()[0], [1 / 6, 5 / 6, 0])
        self.raw["method"] = "rolling"
        np.testing.assert_allclose(self.fit()[0], [1, 0, 0])
        self.raw.update(method="exponential", half_life_days=1)
        self.assertGreater(self.fit()[0][0], 0.99)

    def test_known_at_availability_new_sku_and_replacements(self):
        self.raw["prior"] = {"source": "comparable", "strength": 20}
        self.raw["products"]["turkey"].update(comparable="chicken", codes=["old", "new"], label="Turkey")
        self.assertGreater(self.fit()[0][2], 0)
        self.raw["products"]["chicken"]["availability"] = [dict(start="2026-01-28", known_on="2026-02-02")]
        self.assertGreater(self.fit()[0][0], 0)
        self.raw["products"]["chicken"]["availability"][0]["known_on"] = "2026-01-28"
        self.assertEqual(self.fit()[0][0], 0)
        self.raw["products"]["salad"]["available_months"] = [3]
        self.assertEqual(self.fit()[0].tolist(), [0, 0, 1])
        self.raw["products"]["turkey"]["codes"].append("salad")
        with self.assertRaises(ValidationError):
            self.fit()

    def test_reconciliation_and_paired_residuals(self):
        shares = np.array([0.5, 0.5])
        for total in [0, 0.2, 0.5, 1, 3.9, 120]:
            values = apportion(total, shares, True)
            self.assertEqual(sum(values), np.floor(total + 0.5))
            self.assertTrue((values >= 0).all())
        np.testing.assert_allclose(
            joint(100, shares, [True, True], (20, np.array([0.25, -0.25])), False), [90, 30]
        )
        np.testing.assert_allclose(
            joint(100, shares, [True, True], (-20, np.array([-0.25, 0.25])), False), [20, 60]
        )

    def test_denominator_and_units(self):
        cfg = configuration()
        mix = cfg["period_types"]["lunch"]["policy"]["mixes"]["food"]
        mix["parent"] = "orders"
        with self.assertRaisesRegex(Problem, "conversion"):
            validate_config(Configuration.model_validate(cfg))
        mix["units_per_parent"] = 2
        validate_config(Configuration.model_validate(cfg))


class QueueScience(unittest.TestCase):
    def test_exact_one_server_batch_and_boundary_censoring(self):
        q = Queue(arrivals="scheduled_batch", service_seconds=60, wait_target_seconds=30, replications=2)
        one = simulate([3], [1], 180, q)
        self.assertEqual((one["served"], one["remaining_waiting"], one["mean_wait_started_seconds"]), (3, 0, 60))
        self.assertAlmostEqual(one["mean_queue"], 1)
        self.assertAlmostEqual(one["utilization"], 1)
        self.assertAlmostEqual(one["wait_exceedance_upper"], 2 / 3)
        stopped = simulate([3], [0], 180, q)
        self.assertEqual(
            (stopped["censored_unstarted"], stopped["remaining_waiting"], stopped["served"]), (6, 3, 0)
        )
        self.assertFalse(stopped["target_met"])
        self.assertIsNone(stopped["mean_wait_started_seconds"])
        self.assertEqual(simulate([3], [3], 180, q)["mean_wait_started_seconds"], 0)

    def test_capacity_change_and_paused_service(self):
        p = trajectory(np.array([0.0, 0.0, 1.0]), np.array([80.0, 120.0, 20.0]), [2, 0, 1], 60, 0)
        self.assertEqual(p["completions"], [140.0])
        self.assertEqual((p["waiting"], p["in_service"]), (1, 1))
        self.assertEqual(p["busy"], 180)
        q = Queue(arrivals="even", service_seconds=20, initial_queue=2)
        result = simulate([0], [1], 60, q)
        self.assertEqual(result["served"], 2)

    def test_distributions_sensitivity_and_budget(self):
        for method in ("constant", "lognormal", "uniform", "exponential"):
            q = Queue(
                service=method,
                service_seconds=90,
                uniform_min_seconds=60,
                uniform_max_seconds=120,
                arrivals="overdispersed",
                replications=10,
                seed=42,
            )
            a = simulate([10, 8], [1, 1], 600, q)
            self.assertEqual(a, simulate([10, 8], [1, 1], 600, q))
            self.assertGreaterEqual(
                a["wait_exceedance_upper"], simulate([10, 8], [4, 4], 600, q)["wait_exceedance_upper"]
            )
        with self.assertRaisesRegex(Problem, "volume"):
            simulate([1000], [1], 60, Queue(service_seconds=30, max_events=100))

    def test_stationary_mm1_benchmark(self):
        # lambda=30/hour, mu=60/hour, rho=.5, Wq=60 seconds, Lq=.5.
        q = Queue(arrivals="poisson", service="exponential", service_seconds=60, replications=20, seed=182)
        r = simulate([15] * 120, [1] * 120, 1800, q)
        self.assertAlmostEqual(r["utilization"], 0.5, delta=0.025)
        self.assertAlmostEqual(r["mean_wait_started_seconds"], 60, delta=8)
        self.assertAlmostEqual(r["mean_queue"], 0.5, delta=0.075)

    def test_timing_quality_and_unfiltered_predecessors(self):
        raw = configuration()
        policy = raw["period_types"]["lunch"]["policy"]
        station = policy["stations"]["checkout"]
        station["measure"] = "sandwich"
        cfg = validate_config(Configuration.model_validate(raw))
        rows = restaurant(1)
        rows.loc[1, "timestamp"] = rows.loc[0, "timestamp"]
        rows.loc[2, "product"] = "salad"
        rows.loc[3, "product"] = "turkey"
        rows.loc[4, "type"] = "online"
        rows = pd.concat([rows, rows.iloc[[3]], rows.iloc[[0]].assign(timestamp="invalid")], ignore_index=True)
        result = timing_evidence(
            cfg,
            rows,
            Columns(timestamp="timestamp", location="location"),
            "checkout",
            DAY - timedelta(days=1),
            DAY,
        )
        self.assertEqual(result["observed"]["invalid_timestamps"], 1)
        day, empty = result["observed"]["periods"]
        self.assertEqual(day["timeline"][-1]["full_sequence_gap_seconds"], 1)
        self.assertEqual(day["station_gaps"]["median"], 1.5)
        self.assertEqual(day["repeated_id_lines"], 1)
        self.assertTrue(day["batch_suspected"])
        self.assertEqual(empty["coverage"], "no_completions_coverage_unknown")
        self.assertEqual(day["bursts"], [])

    def test_capacity_levels_anchors_and_arrival_limited_counterexample(self):
        cfg = configuration()
        s = cfg["period_types"]["lunch"]["policy"]["stations"]["checkout"]
        s["timing"] = {"rate_candidates": [10, 20, 40], "min_days": 2}
        s["assumptions"]["server_candidates"] = [1, 2, 3, 4, 5, 6]
        cols = Columns(timestamp="timestamp", location="location")

        def inspect(negative=False):
            return timing_evidence(
                validate_config(Configuration.model_validate(cfg)),
                capacity_fixture(negative),
                cols,
                "checkout",
                DAY - timedelta(days=9),
                DAY - timedelta(days=1),
            )["derived_capacity"][0]

        initial = inspect()
        self.assertGreater(capacity_fixture().synthetic_wait_seconds.max(), 0)
        self.assertEqual(capacity_fixture(True).synthetic_wait_seconds.max(), 0)
        self.assertEqual([p["rate"] for p in initial["plateaus"]], [20, 40, 60])
        alternatives = initial["conditional_capacity_hypotheses"]
        self.assertEqual(alternatives[0]["penalized_loss"], alternatives[1]["penalized_loss"])
        self.assertEqual(initial, inspect(True))
        self.assertIn("arrival_limited_with_constant_staff", initial["competing_explanations"])
        s["observations"] = [
            dict(
                location="downtown",
                at=f"{DAY - timedelta(days=9)}T11:30:00",
                kind="servers",
                value=1,
                provenance="staffing_record",
            )
        ]
        anchored = inspect()["conditional_capacity_hypotheses"]
        self.assertEqual(anchored[0]["per_server_rate"], 20)
        self.assertLess(anchored[0]["penalized_loss"], anchored[1]["penalized_loss"])

    def test_adjacent_queue_carry_and_closure_reset(self):
        raw = configuration()
        s = raw["period_types"]["lunch"]["policy"]["stations"]["checkout"]
        s["assumptions"].update(boundary="carry_adjacent", service_seconds=600)
        slots = raw["locations"]["downtown"]["schedule"]
        slots[:] = [
            dict(slots[1], id=str(i), start=start, end=end)
            for i, (start, end) in enumerate([("11:00", "11:30"), ("11:30", "12:00"), ("13:00", "13:30")])
        ]
        cfg = validate_config(Configuration.model_validate(raw))
        dest = calendar(cfg, DAY, DAY)
        frame = pd.DataFrame(
            [
                dict(period_id=p.id, bucket_start=p.buckets(cfg)[0], measure_id="orders", prediction=v)
                for p, v in zip(dest, [6, 0, 0])
            ]
        )
        curves, _ = queue_requirements(cfg, dest, frame)
        self.assertEqual([len(c["period_ids"]) for c in curves.values()], [2, 1])
        coverage = [
            dict(period_id=p.id, bucket_start=p.buckets(cfg)[0], role_id="cashier", scheduled_headcount=n)
            for p, n in zip(dest, [1, 1, 0])
        ]
        validated = check_schedule(cfg, dest, curves, dict(coverage=coverage))
        self.assertEqual([r["served"] for r in validated.values()], [6, 0])


class InferenceAPI(unittest.TestCase):
    def setUp(self):
        self.client = TestClient(app)
        self.addCleanup(self.client.close)
        self.wid = self.client.post("/api/workspaces").json()["id"]
        self.base = "/api/operations/v1/workspaces/" + self.wid
        self.cfg = configuration()
        self.span = dict(start=str(DAY), end=str(DAY))
        self.query = None

    def post(self, path, body, status=200):
        response = self.client.post(self.base + path, json=body)
        self.assertEqual(response.status_code, status, response.text[:1500])
        return response.json()

    def setup_source(self, raw):
        proposal = self.post("/proposals", dict(**self.span, revision=0, configuration=self.cfg), 201)
        self.post("/proposals/" + proposal["id"] + "/apply", dict(approved=True, revision=0))
        upload = self.client.post(
            "/api/raw-datasets",
            params={"workspace_id": self.wid},
            files={"file": ("orders.csv", raw.to_csv(index=False), "text/csv")},
        ).json()
        self.source = dict(
            raw_id=upload["id"],
            revision=1,
            candidate_revision=upload["candidate_revision"],
            columns=dict(timestamp="timestamp", location="location"),
        )
        p = self.post(
            "/prepare",
            dict(
                **self.source,
                complete_observations=[
                    dict(
                        location="downtown", start=str(DAY - timedelta(days=28)), end=str(DAY - timedelta(days=1))
                    )
                ],
            ),
        )
        active = self.post(
            "/activate",
            dict(revision=1, candidate_revision=self.source["candidate_revision"], candidate_id=p["id"]),
        )
        self.query = dict(
            **self.span,
            revision=1,
            **active,
            origin="forecast",
            destination_ids=[PREP, LUNCH],
            joint_workload_quantile=0.9,
            joint_workload_rules=["lunch_prep"],
        )

    def test_allocation_to_both_roles_workbook_and_postsolve(self):
        self.setup_source(restaurant())
        result = self.post(
            "/preview",
            {**self.query, "compare_share_methods": ["historical", "rolling", "exponential", "bayesian"]},
        )
        (mix,) = result["product_mix"]
        self.assertEqual(len(mix["strategy_comparison"]), 4)
        self.assertEqual(
            {r["product"]: r["point"] for r in mix["forecast"][:3]}, {"chicken": 40, "turkey": 40, "salad": 40}
        )
        for sample in mix["joint_scenarios"]:
            np.testing.assert_array_equal(np.sum(sample["units"], axis=1), sample["totals"])
        self.assertTrue(all(row["reconciliation_error"] == 0 for row in mix["backtest"]))
        self.assertEqual(mix["backtest"][0]["prior_calibration_days"], 0)
        self.assertEqual(mix["calibration_samples"], sum(r["split"] == "calibration" for r in mix["backtest"]))
        self.assertTrue(all(r["split"] == "strategy_comparison" for r in mix["strategy_comparison"]["bayesian"]))
        stats = [r for r in mix["metrics"] if r["interval_samples"]]
        self.assertTrue(stats and all(r["interval_coverage"] == 1 and r["interval_width"] == 0 for r in stats))
        self.assertEqual(result["plan"]["weighted_shortage"], 0)
        self.assertEqual(result["plan"]["labor_cost"], 255)
        self.assertEqual(result["plan"]["paid_hours"], 15.5)
        self.assertEqual(result["plan"]["trace"][0]["risk_basis"], "joint_product_workload")
        self.assertGreaterEqual(result["plan"]["continuity"][0]["full_slots"], 1)
        key = LUNCH + "/checkout"
        self.assertEqual(result["queue_recommendations"][key]["recommended_capacity"], 3)
        self.assertTrue(result["plan"]["queue_validation"][key]["target_met"])
        self.cfg["roles"]["cashier"]["maximum_headcount"] = 1
        draft = self.post("/proposals", dict(**self.span, revision=1, configuration=self.cfg), 201)
        limited = self.post("/preview", {**self.query, "proposal_id": draft["id"]})
        self.assertFalse(limited["plan"]["queue_validation"][key]["target_met"])
        self.assertEqual(limited["plan"]["weighted_shortage"], 12)
        for preview, cost, wait in ((result, 255, 60), (limited, 165, 300)):
            plan = preview["plan"]
            self.assertEqual(plan["labor_cost"], cost)
            self.assertEqual(plan["queue_validation"][key]["mean_wait_started_seconds"], wait)
            download = self.client.get(self.base + "/previews/" + preview["id"] + "/workbook")
            self.assertEqual(download.status_code, 200)
            with BytesIO(download.content) as stream:
                book = load_workbook(stream, read_only=True, data_only=True)
                try:
                    def rows(sheet):
                        values = iter(book[sheet].values)
                        columns = next(values)
                        return [dict(zip(columns, row)) for row in values]
                    shifts = rows("Role shifts")
                    paid = sum((pd.Timestamp(s["shift_end"]) - pd.Timestamp(s["shift_start"])).total_seconds()
                               * s["headcount"] / 3600 for s in shifts)
                    active = sum((pd.Timestamp(s["coverage_end"]) - pd.Timestamp(s["coverage_start"])).total_seconds()
                                 * s["headcount"] / 3600 for s in shifts)
                    wages = sum(s["headcount"] * s["paid_hours"] * self.cfg["roles"][s["role_id"]]["hourly_cost"]
                                for s in shifts)
                    self.assertEqual((paid, active, wages), (plan["paid_hours"], plan["active_hours"], cost))
                    self.assertEqual(sum(s["estimated_labor_cost"] for s in shifts), cost)
                    self.assertEqual(rows("Queue service targets")[0]["conditional_mean_wait_started_seconds"], wait)
                    self.assertEqual(dict(book["Planning run"].values)["Run ID"], preview["run_id"])
                finally:
                    book.close()
        self.assertEqual(self.client.get(self.base + "/configuration").json()["revision"], 1)
        self.assertEqual(self.client.get(self.base + "/previews/" + result["id"] + "/workbook").status_code, 200)
        listing = self.client.get(self.base + "/previews").json()
        self.assertEqual([run["id"] for run in listing], [result["id"]])
        saved_url = self.base + "/previews/" + result["id"]
        saved = self.client.get(saved_url).json()
        self.assertEqual(saved["result"], result)
        self.assertEqual(saved["source"]["raw_id"], self.source["raw_id"])
        other = self.client.post("/api/workspaces").json()["id"]
        self.assertEqual(self.client.get(saved_url.replace(self.wid, other)).status_code, 404)
        self.post("/proposals/" + draft["id"] + "/apply", dict(approved=True, revision=1))
        self.assertEqual(self.client.get(saved_url).json(), saved)
        self.post("/preview", self.query, 409)
        observed = str(DAY - timedelta(days=1))
        timing = self.client.get(saved_url + "/timing", params=dict(start=observed, end=observed, station_id="checkout"))
        self.assertEqual(timing.status_code, 200, timing.text[:1500])
        self.assertEqual(timing.json()["observed"]["periods"][0]["counts"], 6)

    def test_calibration_preview_and_stale_source(self):
        self.setup_source(restaurant())
        day = str(DAY - timedelta(days=1))
        s = self.cfg["period_types"]["lunch"]["policy"]["stations"]["checkout"]
        s["observations"] = [
            dict(
                kind="waiting",
                at=day + "T11:00:01",
                location="downtown",
                value=2,
                reliability=0.5,
                provenance="direct_measurement",
            )
        ]
        draft = self.post("/proposals", dict(**self.span, revision=1, configuration=self.cfg), 201)
        request = dict(
            **self.source,
            start=day,
            end=day,
            station_id="checkout",
            proposal_id=draft["id"],
            compare_simulation=True,
        )
        evidence = self.post("/timing", request)
        (comparison,) = evidence["conditional_comparison"]
        self.assertEqual(comparison["observed_period_total"], 6)
        self.assertEqual(comparison["observations"][0]["observation"]["value"], 2)
        self.assertIsNotNone(comparison["observations"][0]["difference"])
        self.client.post("/api/workspaces/" + self.wid + "/replacement")
        self.post("/timing", request, 409)
        self.post("/preview", self.query, 409)

    def test_changing_mix_paired_uncertainty_and_leakage(self):
        raw = restaurant()
        day = DAY - timedelta(days=3)
        future = raw.timestamp.str[:10] >= str(day)
        raw.loc[future & raw["product"].eq("salad"), "quantity"] = 60
        raw.loc[future & raw["product"].eq("turkey"), "quantity"] = 10
        self.setup_source(raw)
        result = self.post("/preview", self.query)
        mix = result["product_mix"][0]
        held = [r for r in mix["backtest"] if r["bucket_start"].startswith(str(day) + "T11:00")]
        self.assertEqual(held[0]["forecast_by_product"], [40, 40, 40])
        samples = np.array(mix["joint_scenarios"][0]["units"])
        self.assertGreater(np.ptp(samples.sum(axis=1)), 0)
        self.assertLess(np.corrcoef(samples[:, 1], samples[:, 2])[0, 1], 0)
        self.assertEqual(result["plan"]["trace"][0]["headcount"], [3] * 4)

    def test_voids_group_totals_and_scoped_proposal_impact(self):
        self.cfg["product_groups"]["reversals"] = dict(column="type", values=["refund", "void", "return"])
        for mid in ("food", "sandwich", "salad"):
            self.cfg["measures"][mid]["exclude_groups"] = ["reversals"]
        raw = restaurant()
        reversal = raw.iloc[[0]].assign(type="refund", quantity=-5000)
        self.setup_source(pd.concat([raw, reversal], ignore_index=True))
        result = self.post("/preview", self.query)
        (mix,) = result["product_mix"]
        groups = {r["group"]: r for r in mix["groups"] if r["bucket_start"].endswith("11:00:00")}
        self.assertEqual(groups["sandwich"]["point"], 80)
        self.assertEqual(groups["salad"]["p90"], 40)
        prior = self.cfg["period_types"]["lunch"]["policy"]["mixes"]["food"]
        prior["prior"] = dict(source="explicit", weights={"salad": 1}, known_on="2025-01-01", strength=10000)
        draft = self.post("/proposals", dict(**self.span, revision=1, configuration=self.cfg), 201)
        self.assertEqual(set(draft["affected_periods"]), {PREP, LUNCH})
        other = self.post("/preview", {**self.query, "proposal_id": draft["id"]})
        first = other["product_mix"][0]["groups"][:2]
        self.assertEqual(sum(r["point"] for r in first), 120)
        self.assertGreater(next(r["point"] for r in first if r["group"] == "salad"), 40)
        self.assertEqual(self.client.get(self.base + "/configuration").json()["revision"], 1)
