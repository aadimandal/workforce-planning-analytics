import sys
import unittest
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from planning_scenarios import scenario_summary  # noqa: E402


class PlanningScenariosTest(unittest.TestCase):
    def test_summarizes_cost_hours_and_coverage(self):
        forecast = pd.DataFrame({"prediction": [10.0, 20.0], "confidence_source": ["direct_model_quantile"] * 2})
        plan = {
            "status": "OPTIMAL_ROLE_LEVEL_CAPACITY_PLAN",
            "estimated_labor_cost": 120.0,
            "shifts": pd.DataFrame({"paid_hours": [4.0, 2.0], "headcount": [2, 1]}),
            "coverage": pd.DataFrame({"shortage_headcount": [0, 1]}),
        }
        summary = scenario_summary("Cautious", forecast, plan)
        self.assertEqual(summary["Forecast demand"], 30.0)
        self.assertEqual(summary["Paid labor hours"], 10.0)
        self.assertEqual(summary["Uncovered worker-slots"], 1.0)
        self.assertEqual(summary["Forecast source"], "direct_model_quantile")


if __name__ == "__main__":
    unittest.main()
