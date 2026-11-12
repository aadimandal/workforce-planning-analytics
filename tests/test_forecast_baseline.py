import sys
import unittest
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from forecast_baseline import read_demand, rolling_backtest, seasonal_median_forecast  # noqa: E402


def sample_demand(days: int = 49) -> pd.DataFrame:
    rows = []
    for day in pd.date_range("2026-01-05", periods=days, freq="D"):
        for minute, value in ((0, 4), (30, 8)):
            bucket = day + pd.Timedelta(hours=14, minutes=minute)
            rows.append({"location_id": "site_a", "bucket_start": bucket, "demand_units": value + day.dayofweek})
    return pd.DataFrame(rows)


class ForecastBaselineTest(unittest.TestCase):
    def test_uses_same_weekday_and_time_median(self):
        demand = sample_demand(days=14)
        future = pd.DataFrame({"location_id": ["site_a"], "bucket_start": [pd.Timestamp("2026-01-19 14:30:00")]})
        result = seasonal_median_forecast(demand, future)
        self.assertEqual(result.loc[0, "prediction"], 8.0)

    def test_backtest_returns_metrics_and_fold_predictions(self):
        predictions, scorecard = rolling_backtest(sample_demand(), horizon_days=7, folds=2, min_training_days=28)
        self.assertEqual(predictions["fold"].nunique(), 2)
        self.assertEqual(len(scorecard), 1)
        self.assertEqual(scorecard.loc[0, "model_name"], "seasonal_weekday_time_median")
        self.assertEqual(scorecard.loc[0, "mae"], 0.0)

    def test_rejects_duplicate_canonical_keys(self):
        with self.assertRaisesRegex(ValueError, "duplicate location/time buckets"):
            duplicated = pd.concat([sample_demand(days=1), sample_demand(days=1)], ignore_index=True)
            path = ROOT / "data" / "sample" / "_temporary_duplicate_demand.csv"
            duplicated.to_csv(path, index=False)
            try:
                read_demand(path, bucket_minutes=30)
            finally:
                path.unlink(missing_ok=True)


if __name__ == "__main__":
    unittest.main()
