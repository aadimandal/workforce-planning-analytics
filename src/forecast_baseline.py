#!/usr/bin/env python3
"""Seasonal baseline forecasting and rolling-origin evaluation.

This intentionally small first forecast module predicts each location/time
bucket with the historical median for the same weekday and clock time. It is
the benchmark that every later forecast model must beat.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

import numpy as np
import pandas as pd


REQUIRED_COLUMNS = {"location_id", "bucket_start", "demand_units"}


def read_demand(path: Path, bucket_minutes: int) -> pd.DataFrame:
    return validate_demand(pd.read_csv(path), bucket_minutes)


def validate_demand(demand: pd.DataFrame, bucket_minutes: int) -> pd.DataFrame:
    """Validate a canonical demand frame from either a file or an app upload."""
    missing = sorted(REQUIRED_COLUMNS - set(demand.columns))
    if missing:
        raise ValueError(f"Demand input missing: {', '.join(missing)}")
    if type(bucket_minutes) is not int or bucket_minutes <= 0 or 60 % bucket_minutes:
        raise ValueError("Bucket size must be a positive whole divisor of 60 minutes.")
    if demand.empty:
        raise ValueError("The file contains no demand rows.")
    demand = demand[list(REQUIRED_COLUMNS)].copy()
    demand["bucket_start"] = pd.to_datetime(demand["bucket_start"], errors="coerce")
    demand["demand_units"] = pd.to_numeric(demand["demand_units"], errors="coerce")
    if demand[["location_id", "bucket_start", "demand_units"]].isna().any().any():
        raise ValueError("Demand input contains missing or invalid values.")
    if not np.isfinite(demand["demand_units"]).all() or (demand["demand_units"] < 0).any():
        raise ValueError("demand_units must be finite and non-negative.")
    if not pd.api.types.is_datetime64_any_dtype(demand["bucket_start"]) or demand["bucket_start"].dt.tz is not None:
        raise ValueError("Use local business timestamps without timezone offsets.")
    demand["location_id"] = demand["location_id"].astype(str).str.strip()
    if demand["location_id"].eq("").any():
        raise ValueError("Provide a location for each demand row.")
    if demand.duplicated(["location_id", "bucket_start"]).any():
        raise ValueError("Demand input contains duplicate location/time buckets.")
    if ((demand["bucket_start"].dt.minute % bucket_minutes != 0) |
            (demand["bucket_start"].dt.second != 0) |
            (demand["bucket_start"].dt.microsecond != 0) |
            (demand["bucket_start"].dt.nanosecond != 0)).any():
        raise ValueError("Demand timestamps are not aligned to the configured bucket size.")
    demand["location_id"] = demand["location_id"].astype(str)
    return demand.sort_values(["location_id", "bucket_start"]).reset_index(drop=True)


def add_time_features(frame: pd.DataFrame) -> pd.DataFrame:
    result = frame.copy()
    result["weekday"] = result["bucket_start"].dt.dayofweek
    result["clock"] = result["bucket_start"].dt.strftime("%H:%M")
    return result


def seasonal_median_forecast(training: pd.DataFrame, future_calendar: pd.DataFrame) -> pd.DataFrame:
    """Forecast future buckets using same-location weekday/time medians.

    A location-wide median is used only when a particular weekday/time bucket
    has no history; this keeps sparse-history behavior explicit and stable.
    """
    if training.empty:
        raise ValueError("Training demand is empty.")
    train = add_time_features(training)
    future = add_time_features(future_calendar[["location_id", "bucket_start"]])
    by_slot = (train.groupby(["location_id", "weekday", "clock"], as_index=False)
               .agg(prediction=("demand_units", "median")))
    by_location = (train.groupby("location_id", as_index=False)
                   .agg(location_median=("demand_units", "median")))
    forecast = future.merge(by_slot, on=["location_id", "weekday", "clock"], how="left")
    forecast = forecast.merge(by_location, on="location_id", how="left")
    forecast["prediction"] = forecast["prediction"].fillna(forecast["location_median"])
    forecast["prediction"] = forecast["prediction"].fillna(float(train["demand_units"].median()))
    return forecast[["location_id", "bucket_start", "prediction"]].sort_values(
        ["location_id", "bucket_start"]
    ).reset_index(drop=True)


def metrics(predictions: pd.DataFrame) -> pd.DataFrame:
    error = (predictions["actual"] - predictions["prediction"]).abs()
    actual_total = float(predictions["actual"].sum())
    return pd.DataFrame([{
        "model_name": "seasonal_weekday_time_median",
        "observations": int(len(predictions)),
        "mae": float(error.mean()),
        "wape": float(error.sum() / actual_total) if actual_total else None,
    }])


def rolling_backtest(demand: pd.DataFrame, horizon_days: int = 7,
                     folds: int = 3, min_training_days: int = 28) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Evaluate final rolling windows without allowing future demand into training."""
    demand = demand.copy()
    demand["date"] = demand["bucket_start"].dt.normalize()
    dates = sorted(demand["date"].unique())
    required_dates = min_training_days + horizon_days * folds
    if len(dates) < required_dates:
        raise ValueError(
            f"Need at least {required_dates} observed dates for {folds} folds; found {len(dates)}."
        )
    rows = []
    first_test_index = len(dates) - horizon_days * folds
    for fold, start_index in enumerate(range(first_test_index, len(dates), horizon_days), start=1):
        test_dates = dates[start_index:start_index + horizon_days]
        train = demand[demand["date"] < test_dates[0]].drop(columns="date")
        actual = demand[demand["date"].isin(test_dates)].drop(columns="date")
        predicted = seasonal_median_forecast(train, actual[["location_id", "bucket_start"]])
        fold_rows = actual.merge(predicted, on=["location_id", "bucket_start"], validate="one_to_one")
        fold_rows = fold_rows.rename(columns={"demand_units": "actual"})
        fold_rows["fold"] = fold
        rows.append(fold_rows)
    predictions = pd.concat(rows, ignore_index=True)
    return predictions, metrics(predictions)


def load_bucket_minutes(config_path: Path) -> int:
    config = json.loads(config_path.read_text(encoding="utf-8"))
    bucket_minutes = int(config["bucket_minutes"])
    if bucket_minutes <= 0 or 60 % bucket_minutes != 0:
        raise ValueError("bucket_minutes must be a positive divisor of 60.")
    return bucket_minutes


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", required=True, type=Path, help="Canonical demand.csv")
    parser.add_argument("--config", required=True, type=Path, help="Business JSON configuration")
    parser.add_argument("--out", required=True, type=Path, help="Output directory")
    parser.add_argument("--horizon-days", type=int, default=7)
    parser.add_argument("--folds", type=int, default=3)
    parser.add_argument("--min-training-days", type=int, default=28)
    args = parser.parse_args()
    if args.horizon_days <= 0 or args.folds <= 0 or args.min_training_days <= 0:
        raise ValueError("horizon-days, folds, and min-training-days must be positive.")
    demand = read_demand(args.input, load_bucket_minutes(args.config))
    predictions, scorecard = rolling_backtest(
        demand,
        horizon_days=args.horizon_days,
        folds=args.folds,
        min_training_days=args.min_training_days,
    )
    args.out.mkdir(parents=True, exist_ok=True)
    predictions.to_csv(args.out / "backtest_predictions.csv", index=False)
    scorecard.to_csv(args.out / "backtest_metrics.csv", index=False)
    print(f"Wrote baseline backtest results to {args.out.resolve()}")


if __name__ == "__main__":
    main()
