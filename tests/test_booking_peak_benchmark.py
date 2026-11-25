"""Chronological and hard-cap checks for the synthetic appointment study."""
from pathlib import Path
import sys

import pandas as pd
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from examples.benchmark_booking_peaks import (CASES, EXPOSURE, HOLDOUT_START, START, fit, generate,
                                              point_forecasts, schedules, split)


def test_booking_snapshot_contains_only_transactions_available_at_issue_time():
    grid, ledger = generate(CASES[2])
    independently_visible = {}
    for row in ledger.itertuples(index=False):
        if row.booked_at <= row.issue_time:
            independently_visible[row.bucket_start] = independently_visible.get(row.bucket_start, 0) + 1
    assert grid["known_bookings"].tolist() == [independently_visible.get(key, 0) for key in grid["bucket_start"]]
    assert ledger["booked_at"].gt(ledger["issue_time"]).any()
    assert grid["issue_time"].lt(grid["bucket_start"]).all()
    assert grid.groupby("issue_time").size().eq(30).all()
    assert grid["known_group_bookings"].le(grid["group_booked"]).all()


def test_outcomes_and_late_booking_fields_cannot_enter_prediction():
    grid, _ = generate(CASES[0])
    partitions = split(grid)
    norms, coefficient, bounds, _ = fit(partitions)
    changed = {**partitions, "holdout": partitions["holdout"].assign(actual_arrivals=1_000_000,
                                                                   known_group_bookings=1_000_000)}
    other_norms, other_coefficient, other_bounds, _ = fit(changed)
    pd.testing.assert_frame_equal(norms, other_norms)
    assert (coefficient, bounds) == (other_coefficient, other_bounds)
    assert (point_forecasts(partitions["holdout"][EXPOSURE], norms, coefficient)["calendar_plus_bookings"] ==
            point_forecasts(changed["holdout"][EXPOSURE], other_norms, other_coefficient)["calendar_plus_bookings"]).all()
    with pytest.raises(ValueError, match="knowable"):
        point_forecasts(changed["holdout"], norms, coefficient)
    contaminated = {**partitions, "training": pd.concat([partitions["training"], changed["holdout"]])}
    with pytest.raises(ValueError, match="precede the holdout"):
        fit(contaminated)


def test_weekly_cap_uses_reconciled_cost_on_a_single_issue_time():
    grid, _ = generate(CASES[1])
    first_monday = START + pd.Timedelta(days=HOLDOUT_START)
    week = grid[grid["bucket_start"].between(first_monday, first_monday + pd.Timedelta(days=5), inclusive="left")]
    predicted = week[EXPOSURE].assign(q90=15)
    scheduled, wage_ticks = schedules(predicted, 36000)
    assert wage_ticks == [36000 * 60]
    assert len(scheduled) == 30
    assert scheduled["scheduled_headcount"].sum() == 30
