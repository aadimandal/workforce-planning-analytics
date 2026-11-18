import sys
import unittest
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from coverage_rules import compile_fixed_coverage, compile_requirements  # noqa: E402


class CoverageRulesTest(unittest.TestCase):
    def test_compiles_static_ratio_and_threshold_rules(self):
        forecast = pd.DataFrame({
            "location_id": ["site_a", "site_a"],
            "bucket_start": ["2026-01-05 14:00:00", "2026-01-05 14:30:00"],
            "prediction": [4, 9],
        })
        roles = {
            "manager": {"hourly_cost": 25},
            "trainer": {"hourly_cost": 16},
            "cashier": {"hourly_cost": 15},
        }
        rules = [
            {"role_id": "manager", "type": "static", "minimum_headcount": 1},
            {"role_id": "trainer", "type": "ratio", "demand_units_per_worker": 4},
            {"role_id": "cashier", "type": "threshold", "threshold": 8, "minimum_headcount": 2},
        ]
        result = compile_requirements(forecast, roles, rules)
        required = result.pivot(index="bucket_start", columns="role_id", values="required_headcount")
        self.assertEqual(required.loc[pd.Timestamp("2026-01-05 14:00:00"), "manager"], 1)
        self.assertEqual(required.loc[pd.Timestamp("2026-01-05 14:30:00"), "trainer"], 3)
        self.assertEqual(required.loc[pd.Timestamp("2026-01-05 14:00:00"), "cashier"], 0)
        self.assertEqual(required.loc[pd.Timestamp("2026-01-05 14:30:00"), "cashier"], 2)

    def test_compiles_fixed_coverage_for_eligible_roles(self):
        forecast = pd.DataFrame({"location_id": ["site_a", "site_a", "site_a"],
                                 "bucket_start": ["2026-01-05 13:30:00", "2026-01-05 14:00:00", "2026-01-05 14:30:00"],
                                 "prediction": [0, 0, 0]})
        roles = {"manager": {"hourly_cost": 25}, "trainer": {"hourly_cost": 16}}
        result = compile_fixed_coverage(forecast, [{"name": "opening", "start": "13:30", "end": "14:30",
                                                    "minimum_headcount": 1, "eligible_roles": ["manager", "trainer"]}], roles)
        self.assertEqual(result["bucket_start"].tolist(), [pd.Timestamp("2026-01-05 13:30:00"), pd.Timestamp("2026-01-05 14:00:00")])
        self.assertEqual(result.loc[0, "eligible_roles"], ("manager", "trainer"))

    def test_location_override_replaces_shared_coverage_rules(self):
        forecast = pd.DataFrame({"location_id": ["site_a", "site_b"], "bucket_start": ["2026-01-05 14:00:00"] * 2, "prediction": [4, 4]})
        roles = {"manager": {"hourly_cost": 25}, "trainer": {"hourly_cost": 16}}
        shared = [{"role_id": "manager", "type": "static", "minimum_headcount": 1}]
        result = compile_requirements(forecast, roles, shared, {"site_b": {"coverage_rules": [{"role_id": "trainer", "type": "ratio", "demand_units_per_worker": 4}]}})
        self.assertEqual(set(result[result["location_id"].eq("site_a")]["role_id"]), {"manager"})
        self.assertEqual(set(result[result["location_id"].eq("site_b")]["role_id"]), {"trainer"})
