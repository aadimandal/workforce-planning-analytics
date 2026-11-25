"""Guard the retrospective benchmark against drift and outcome leakage."""

import pandas as pd
import pytest

from examples.benchmark_forecast_calibration import (
    CALIBRATION_ORIGINS,
    CASES,
    FROZEN_INPUTS,
    checksum,
    fit_forecasts,
    inputs,
    rolling_residuals,
    score_policy,
)


@pytest.mark.parametrize(
    "case,covered,cost,shortage",
    list(zip(CASES, (46, 46, 45, 40), (2360, 2688, 2634, 3822), (0, 2, 3, 2))),
    ids=[case.id for case in CASES],
)
def test_frozen_fixture_and_published_reference(case, covered, cost, shortage):
    history, holdout, config = inputs(case)
    assert (checksum(history), checksum(holdout)) == FROZEN_INPUTS[case.id]
    forecasts, report = fit_forecasts(history, config)
    stats, details = score_policy(case, config, forecasts["published_reference"], holdout,
                                  history["demand_units"].quantile(0.75))
    assert (report["tuning_intervals_per_candidate"], report["calibration_intervals"], stats["intervals"]) == (112, 112, 56)
    assert (stats["q90_covered_intervals"], stats["modeled_labor_cost"],
            stats["uncovered_worker_intervals"]) == (covered, cost, shortage)
    assert details["prediction_q10"].le(details["prediction_q90"]).all()


def test_calibration_targets_cannot_change_tuning_or_same_fold_predictions():
    history, _, config = inputs(CASES[0])
    original_folds = rolling_residuals(history, config, "seasonal_median", CALIBRATION_ORIGINS)
    changed = history.copy()
    first_calibration_week = changed["bucket_start"].between(
        pd.Timestamp("2026-02-02"), pd.Timestamp("2026-02-09"), inclusive="left")
    changed.loc[first_calibration_week, "demand_units"] += 100

    altered_folds = rolling_residuals(changed, config, "seasonal_median", CALIBRATION_ORIGINS)
    first = original_folds["fold"].eq(1)
    pd.testing.assert_series_equal(original_folds.loc[first, "prediction"], altered_folds.loc[first, "prediction"])
    assert altered_folds.loc[first, "residual"].sub(original_folds.loc[first, "residual"]).eq(100).all()
    _, original = fit_forecasts(history, config)
    _, altered = fit_forecasts(changed, config)
    assert original["tuning_mae"] == altered["tuning_mae"]
    assert original["selected_model"] == altered["selected_model"]


def test_final_outcomes_do_not_change_the_forecast_or_staffing_decision():
    case = CASES[0]
    history, holdout, config = inputs(case)
    forecasts, _ = fit_forecasts(history, config)
    forecast = forecasts["selected_pooled"]
    peak_threshold = history["demand_units"].quantile(0.75)
    original, detail = score_policy(case, config, forecast, holdout, peak_threshold)
    altered, stress_detail = score_policy(case, config, forecast,
                                          holdout.assign(demand_units=holdout["demand_units"] + 100), peak_threshold)
    assert original["modeled_labor_cost"] == altered["modeled_labor_cost"]
    assert original["uncovered_worker_intervals"] < altered["uncovered_worker_intervals"]
    assert altered["q90_covered_intervals"] == 0
    pd.testing.assert_frame_equal(detail[["point_prediction", "prediction_q90", "scheduled_headcount"]],
                                  stress_detail[["point_prediction", "prediction_q90", "scheduled_headcount"]])
