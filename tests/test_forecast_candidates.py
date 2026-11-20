import sys
import unittest
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from forecast_candidates import (QUANTILE_HGB_MODEL, build_future_calendar, quantile_hgb_forecast,
                                 rolling_backtest_models, score_forecast, seasonal_ewma_forecast,
                                 select_best_model)  # noqa: E402
from planning_calendar import outside_operating_hours  # noqa: E402


def sample_demand(days: int = 28) -> pd.DataFrame:
    rows = []
    for day in pd.date_range("2026-01-05", periods=days, freq="D"):
        for minute, value in ((0, 4), (30, 8)):
            rows.append({"location_id": "site_a", "bucket_start": day + pd.Timedelta(hours=14, minutes=minute),
                         "demand_units": value + day.dayofweek})
    return pd.DataFrame(rows)


class ForecastCandidatesTest(unittest.TestCase):
    def test_ewma_uses_most_recent_seasonal_observation(self):
        training = sample_demand(14)
        training.loc[training["bucket_start"].eq(pd.Timestamp("2026-01-12 14:00")), "demand_units"] = 20
        future = pd.DataFrame({"location_id": ["site_a"], "bucket_start": [pd.Timestamp("2026-01-19 14:00")]})
        result = seasonal_ewma_forecast(training, future, alpha=0.5)
        self.assertEqual(result.loc[0, "prediction"], 12.0)

    def test_models_share_fold_windows_and_metrics(self):
        predictions, scorecard = rolling_backtest_models(sample_demand(), ["seasonal_median", "seasonal_ewma"],
                                                          horizon_days=7, folds=1, min_training_days=14)
        self.assertEqual(set(scorecard["model_name"]), {"seasonal_median", "seasonal_ewma"})
        self.assertEqual(predictions.groupby("model_name")["fold"].nunique().to_dict(),
                         {"seasonal_ewma": 1, "seasonal_median": 1})

    def test_backtest_reports_completed_model_periods(self):
        updates = []
        rolling_backtest_models(sample_demand(), ["seasonal_median", "seasonal_ewma"], horizon_days=7,
                                folds=1, min_training_days=14, progress=lambda *update: updates.append(update))
        self.assertEqual(updates, [(1, 2, "seasonal_median", 1, 1), (2, 2, "seasonal_ewma", 1, 1)])

    def test_scores_next_open_calendar_with_selected_model(self):
        config = {"bucket_minutes": 30, "operating_hours": {str(day): "14:00-15:00" for day in range(7)}}
        forecast = score_forecast(sample_demand(), config, "seasonal_ewma", days=2)
        self.assertEqual(len(forecast), 4)
        self.assertEqual(forecast["bucket_start"].min(), pd.Timestamp("2026-02-02 14:00"))
        self.assertEqual(set(forecast["model_name"]), {"seasonal_ewma"})

    def test_selects_lowest_requested_metric_with_stable_tie_break(self):
        scorecard = pd.DataFrame({
            "model_name": ["seasonal_median", "seasonal_ewma", "hist_gradient_boosting"],
            "mae": [1.0, 2.0, 1.0],
            "wape": [0.2, 0.1, 0.1],
        })
        self.assertEqual(select_best_model(scorecard, "mae"), "hist_gradient_boosting")
        self.assertEqual(select_best_model(scorecard, "wape"), "hist_gradient_boosting")

    def test_quantile_hgb_returns_ordered_direct_quantiles(self):
        training = sample_demand(35)
        future = pd.DataFrame({"location_id": ["site_a", "site_a"],
                               "bucket_start": [pd.Timestamp("2026-02-09 14:00"), pd.Timestamp("2026-02-09 14:30")]})
        forecast = quantile_hgb_forecast(training, future)
        self.assertEqual(forecast.columns.tolist(), ["location_id", "bucket_start", "prediction", "prediction_q80", "prediction_q90"])
        self.assertTrue((forecast["prediction"] <= forecast["prediction_q80"]).all())
        self.assertTrue((forecast["prediction_q80"] <= forecast["prediction_q90"]).all())

    def test_quantile_hgb_backtest_reports_pinball_and_calibration(self):
        _, scorecard = rolling_backtest_models(sample_demand(), [QUANTILE_HGB_MODEL], horizon_days=7, folds=1, min_training_days=14)
        row = scorecard.iloc[0]
        self.assertEqual(row["model_name"], QUANTILE_HGB_MODEL)
        self.assertTrue(pd.notna(row["pinball_q80"]))
        self.assertTrue(pd.notna(row["observed_exceedance_q90"]))
        self.assertTrue(pd.notna(row["calibration_gap_q50"]))

    def test_future_calendar_skips_closed_weekdays_and_dates(self):
        config = {"bucket_minutes": 30, "operating_hours": {str(day): "14:00-15:00" for day in range(7)},
                  "closed_weekdays": [5], "closed_dates": ["2026-02-03"]}
        calendar = build_future_calendar(sample_demand(), config, days=3)
        self.assertEqual(calendar["bucket_start"].dt.normalize().unique().tolist(), [pd.Timestamp("2026-02-02"), pd.Timestamp("2026-02-04")])

    def test_paid_shift_buffers_do_not_expand_demand_hours(self):
        config = {"bucket_minutes": 30, "operating_hours": {str(day): "14:00-15:00" for day in range(7)},
                  "shift_constraints": {"pre_shift_buffer_minutes": 30, "post_shift_buffer_minutes": 30}}
        demand = pd.DataFrame({"location_id": ["site_a", "site_a"],
                               "bucket_start": [pd.Timestamp("2026-02-02 13:30"), pd.Timestamp("2026-02-02 15:00")],
                               "demand_units": [1, 1]})
        self.assertEqual(len(outside_operating_hours(demand, config)), 2)

    def test_special_hours_override_regular_hours(self):
        config = {"bucket_minutes": 30, "operating_hours": {str(day): "14:00-15:00" for day in range(7)},
                  "special_operating_hours": {"2026-02-02": "10:00-11:00"}}
        calendar = build_future_calendar(sample_demand(), config, days=1)
        self.assertEqual(calendar["bucket_start"].tolist(), [pd.Timestamp("2026-02-02 10:00"), pd.Timestamp("2026-02-02 10:30")])


if __name__ == "__main__":
    unittest.main()
