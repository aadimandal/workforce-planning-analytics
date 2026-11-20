import sys
import unittest
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from staffing_optimizer import ShiftConstraints, optimize  # noqa: E402


def requirements(periods=2):
    return pd.DataFrame({
        "location_id": ["site_a"] * periods,
        "bucket_start": pd.date_range("2026-01-05 14:00:00", periods=periods, freq="30min"),
        "role_id": ["trainer"] * periods,
        "required_headcount": [1] * periods,
        "hourly_cost": [20.0] * periods,
        "shortage_weight": [1.0] * periods,
    })


class StaffingOptimizerTest(unittest.TestCase):
    def test_minimizes_cost_after_finding_zero_shortage(self):
        result = optimize(requirements(), ShiftConstraints(bucket_minutes=30, minimum_hours=1, maximum_hours=1))
        self.assertEqual(result["status"], "OPTIMAL_ROLE_LEVEL_CAPACITY_PLAN")
        self.assertEqual(result["weighted_shortage"], 0.0)
        self.assertEqual(len(result["shifts"]), 1)
        self.assertEqual(result["shifts"].loc[0, "estimated_labor_cost"], 20.0)
        self.assertEqual(result["coverage"]["shortage_headcount"].sum(), 0)

    def test_fixed_window_accepts_equivalent_optima_and_selects_lowest_cost(self):
        base = requirements().assign(required_headcount=0)
        fixed = base[["location_id", "bucket_start"]].assign(
            window_id="opening", minimum_headcount=1,
            eligible_roles=[("trainer", "coach")] * len(base),
        )
        constraints = ShiftConstraints(bucket_minutes=30, minimum_hours=1, maximum_hours=1)
        for coach_cost in (20, 40):
            with self.subTest(coach_cost=coach_cost):
                data = pd.concat([base, base.assign(role_id="coach", hourly_cost=coach_cost)], ignore_index=True)
                plan = optimize(data, constraints, fixed)
                self.assertEqual(plan["weighted_shortage"], 0)
                self.assertEqual(plan["fixed_coverage"]["scheduled_headcount"].tolist(), [1, 1])
                self.assertEqual(plan["shifts"]["headcount"].sum(), 1)
                self.assertEqual(plan["shifts"]["estimated_labor_cost"].sum(), 20)

    def test_paid_shift_buffers_add_cost_without_expanding_coverage(self):
        result = optimize(requirements(), ShiftConstraints(bucket_minutes=30, minimum_hours=1.5, maximum_hours=2,
                                                            pre_shift_buffer_minutes=15, post_shift_buffer_minutes=15))
        shift = result["shifts"].loc[0]
        self.assertEqual(shift["estimated_labor_cost"], 30.0)
        self.assertEqual(shift["coverage_start"], pd.Timestamp("2026-01-05 14:00:00"))
        self.assertEqual(shift["shift_start"], pd.Timestamp("2026-01-05 13:45:00"))
        self.assertEqual(result["coverage"]["scheduled_headcount"].tolist(), [1, 1])

    def test_returns_shortage_when_no_shift_can_meet_minimum_length(self):
        result = optimize(requirements(periods=1), ShiftConstraints(bucket_minutes=30, minimum_hours=1, maximum_hours=1))
        self.assertEqual(result["status"], "NO_FEASIBLE_SHIFTS")
        self.assertEqual(result["coverage"].loc[0, "shortage_headcount"], 1)

    def test_respects_maximum_headcount(self):
        data = requirements()
        data["required_headcount"] = 2
        data["maximum_headcount"] = 1
        result = optimize(data, ShiftConstraints(bucket_minutes=30, minimum_hours=1, maximum_hours=1))
        self.assertEqual(result["coverage"]["scheduled_headcount"].max(), 1)
        self.assertEqual(result["coverage"]["shortage_headcount"].sum(), 2)

    def test_existing_role_can_cover_fixed_window_without_double_counting(self):
        data = requirements()
        fixed = pd.DataFrame({"location_id": ["site_a"], "bucket_start": [pd.Timestamp("2026-01-05 14:00:00")],
                              "window_id": ["opening"], "minimum_headcount": [1], "eligible_roles": [("trainer",)]})
        result = optimize(data, ShiftConstraints(bucket_minutes=30, minimum_hours=1, maximum_hours=1), fixed)
        self.assertEqual(len(result["shifts"]), 1)
        self.assertEqual(result["fixed_coverage"].loc[0, "shortage_headcount"], 0)
