import sys
import unittest
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from planning_engine.workflow import compare_planning_protection, run_planning_workflow  # noqa: E402


def sample_demand(days: int = 28) -> pd.DataFrame:
    rows = []
    for day in pd.date_range("2026-01-05", periods=days, freq="D"):
        for minute, value in ((0, 4), (30, 8)):
            rows.append({"location_id": "site_a", "bucket_start": day + pd.Timedelta(hours=14, minutes=minute),
                         "demand_units": value + day.dayofweek})
    return pd.DataFrame(rows)


def config() -> dict:
    return {
        "bucket_minutes": 30,
        "operating_hours": {str(day): "14:00-15:00" for day in range(7)},
        "roles": [{"role_id": "manager", "hourly_cost": 25, "maximum_headcount": 1},
                  {"role_id": "worker", "hourly_cost": 20, "maximum_headcount": 4}],
        "coverage_rules": [{"role_id": "manager", "type": "static", "minimum_headcount": 1},
                           {"role_id": "worker", "type": "ratio", "demand_units_per_worker": 5}],
        "shift_constraints": {"minimum_hours": 1, "maximum_hours": 2, "start_increment_minutes": 30},
    }


class PlanningEngineWorkflowTest(unittest.TestCase):
    def test_runs_workflow_and_compares_protection_without_streamlit(self):
        settings = {"models": ["seasonal_median"], "metric": "wape", "folds": 1,
                    "training_days": 14, "evaluation_horizon_days": 7,
                    "forecast_days": 1, "confidence_label": "Typical"}
        progress = []
        selection, run = run_planning_workflow(sample_demand(), config(), settings,
                                               lambda percent, label: progress.append((percent, label)))
        self.assertEqual(selection["model_name"], "seasonal_median")
        self.assertTrue(run["workbook"].startswith(b"PK"))
        self.assertEqual(progress[-1][0], 100)

        summary, scenarios = compare_planning_protection(sample_demand(), config(), selection,
                                                          lambda *_: None)
        self.assertEqual(summary["Planning protection"].tolist(), ["Typical", "Cautious", "Conservative"])
        self.assertEqual(set(scenarios), {"Typical", "Cautious", "Conservative"})
        self.assertTrue(all("workbook" not in scenario for scenario in scenarios.values()))


if __name__ == "__main__":
    unittest.main()
