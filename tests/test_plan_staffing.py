import json
import sys
import tempfile
import unittest
from pathlib import Path

import pandas as pd
from openpyxl import load_workbook

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from plan_staffing import build_plan  # noqa: E402


class PlanStaffingTest(unittest.TestCase):
    def test_writes_role_level_plan_outputs(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            forecast_path = root / "forecast.csv"
            pd.DataFrame({
                "location_id": ["site_a"] * 4,
                "bucket_start": pd.date_range("2026-01-05 14:00:00", periods=4, freq="30min"),
                "prediction": [4, 4, 4, 4],
            }).to_csv(forecast_path, index=False)
            config = {
                "bucket_minutes": 30,
                "roles": [{"role_id": "trainer", "hourly_cost": 20}],
                "coverage_rules": [{"role_id": "trainer", "type": "ratio", "demand_units_per_worker": 4}],
                "shift_constraints": {"minimum_hours": 1, "maximum_hours": 2},
            }
            config_path = root / "config.json"
            config_path.write_text(json.dumps(config), encoding="utf-8")
            out = root / "plan"
            summary = build_plan(forecast_path, config_path, out)
            self.assertEqual(summary["status"], "OPTIMAL_ROLE_LEVEL_CAPACITY_PLAN")
            self.assertEqual(summary["weighted_shortage"], 0.0)
            self.assertTrue((out / "role_requirements.csv").exists())
            self.assertTrue((out / "proposed_role_shifts.csv").exists())
            self.assertTrue((out / "coverage_by_role_bucket.csv").exists())
            workbook_path = out / "staffing_schedule.xlsx"
            self.assertTrue(workbook_path.exists())
            workbook = load_workbook(workbook_path, data_only=True)
            self.assertEqual(workbook.sheetnames, ["Week of 2026-01-05"])
            self.assertEqual(workbook.active["A2"].value, "Time")
            self.assertIn("Raw forecast", [cell.value for cell in workbook.active[2]])


if __name__ == "__main__":
    unittest.main()
