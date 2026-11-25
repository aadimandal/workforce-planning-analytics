"""Verify frozen observations and chronological isolation of benchmark phases."""

import pandas as pd
import pytest

from examples.benchmark_adaptive_forecast import (
    CALIBRATION, CASES, FROZEN_INPUTS, HORIZON, START, checksum, fit_policies,
    observations, parts, residuals, score,
)


@pytest.mark.parametrize("case", CASES, ids=lambda case: case.name)
def test_independently_frozen_partitions_have_disjoint_calendars(case):
    partitions = parts(observations(case))
    assert [checksum(frame) for frame in partitions.values()] == FROZEN_INPUTS[case.name]
    for earlier, later in zip(partitions.values(), list(partitions.values())[1:]):
        assert earlier["bucket_start"].max() < later["bucket_start"].min()
    assert len(partitions["final"]) == (HORIZON // 7) * case.weekdays * case.intervals * len(case.locations)


def test_changing_a_calibration_fold_preserves_its_forecast_and_selection():
    case = CASES[0]
    partitions = parts(observations(case))
    history = pd.concat([partitions[key] for key in ("training", "selection", "calibration")], ignore_index=True)
    origin = START + pd.Timedelta(days=CALIBRATION[0])
    changed = history.copy()
    changed["demand_units"] += 1000 * changed["bucket_start"].between(
        origin, origin + pd.Timedelta(days=HORIZON), inclusive="left",
    )
    originals = residuals(case, history, "poisson_calendar", CALIBRATION[:1])
    alternatives = residuals(case, changed, "poisson_calendar", CALIBRATION[:1])
    pd.testing.assert_series_equal(originals["prediction"], alternatives["prediction"])
    assert alternatives["residual"].sub(originals["residual"]).eq(1000).all()
    _, baseline = fit_policies(case, history)
    _, updated = fit_policies(case, changed)
    assert baseline["tuning_mae"] == updated["tuning_mae"]


def test_final_observations_cannot_influence_fitting_or_roster():
    case = CASES[-1]
    data = observations(case)
    partitions = parts(data)
    history = pd.concat([partitions[key] for key in ("training", "selection", "calibration")], ignore_index=True)
    with pytest.raises(ValueError, match="pre-holdout"):
        fit_policies(case, data)
    contender, _ = fit_policies(case, history)
    forecast = contender["selected_by_horizon"]
    assert forecast["prediction_q10"].le(forecast["prediction_q90"]).all()
    holdout = partitions["final"]
    original, detail = score(case, forecast, holdout, peak_threshold=4)
    altered, stressed = score(case, forecast, holdout.assign(demand_units=holdout["demand_units"] + 100),
                             peak_threshold=4)
    assert original["modeled_labor_cost"] == altered["modeled_labor_cost"]
    assert original["uncovered_worker_intervals"] < altered["uncovered_worker_intervals"]
    assert altered["q90_covered_intervals"] == 0
    pd.testing.assert_series_equal(detail["scheduled_headcount"], stressed["scheduled_headcount"])
