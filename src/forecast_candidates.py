#!/usr/bin/env python3
"""Comparable demand-forecast candidates and leak-free rolling backtests.

The module deliberately keeps the forecasting interface small: every model
accepts historical canonical demand and a future calendar, then returns one
non-negative prediction for every location/time bucket.  This lets models be
compared on identical rolling-origin folds.
"""
from __future__ import annotations

import argparse
from collections.abc import Callable
import json
from pathlib import Path

import numpy as np
import pandas as pd

from forecast_baseline import add_time_features, load_bucket_minutes, read_demand, seasonal_median_forecast
from planning_calendar import is_closed_date, staffed_window


ForecastFunction = Callable[[pd.DataFrame, pd.DataFrame], pd.DataFrame]


def _future_calendar(frame: pd.DataFrame) -> pd.DataFrame:
    return frame[["location_id", "bucket_start"]].copy()


def _nonnegative(result: pd.DataFrame) -> pd.DataFrame:
    result = result[["location_id", "bucket_start", "prediction"]].copy()
    result["prediction"] = pd.to_numeric(result["prediction"], errors="coerce").fillna(0.0).clip(lower=0.0)
    return result.sort_values(["location_id", "bucket_start"]).reset_index(drop=True)


def seasonal_ewma_forecast(training: pd.DataFrame, future_calendar: pd.DataFrame,
                           alpha: float = 0.35) -> pd.DataFrame:
    """Exponentially weight recent observations within each weekday/time slot."""
    if not 0 < alpha <= 1:
        raise ValueError("EWMA alpha must be greater than 0 and no greater than 1.")
    train = add_time_features(training).sort_values("bucket_start")
    future = add_time_features(_future_calendar(future_calendar))

    def latest_ewma(values: pd.Series) -> float:
        return float(values.ewm(alpha=alpha, adjust=False).mean().iloc[-1])

    by_slot = (train.groupby(["location_id", "weekday", "clock"])["demand_units"]
               .apply(latest_ewma).rename("prediction").reset_index())
    by_location = (train.groupby("location_id")["demand_units"].apply(latest_ewma)
                   .rename("location_ewma").reset_index())
    result = future.merge(by_slot, on=["location_id", "weekday", "clock"], how="left")
    result = result.merge(by_location, on="location_id", how="left")
    result["prediction"] = result["prediction"].fillna(result["location_ewma"])
    result["prediction"] = result["prediction"].fillna(float(train["demand_units"].median()))
    return _nonnegative(result)


def holt_winters_forecast(training: pd.DataFrame, future_calendar: pd.DataFrame) -> pd.DataFrame:
    """Fit a weekly seasonal Holt-Winters model for every location/clock slot.

    Daily series are used instead of flattening a business calendar, so closed
    hours never become artificial observations. Sparse series fall back to the
    required seasonal-median benchmark.
    """
    try:
        from statsmodels.tsa.holtwinters import ExponentialSmoothing
    except ImportError as error:  # pragma: no cover - exercised only without optional package
        raise ImportError("Holt-Winters requires statsmodels. Install requirements.txt.") from error

    fallback = seasonal_median_forecast(training, future_calendar).set_index(["location_id", "bucket_start"])
    train = add_time_features(training).copy()
    future = add_time_features(_future_calendar(future_calendar)).copy()
    train["date"] = train["bucket_start"].dt.normalize()
    future["date"] = future["bucket_start"].dt.normalize()
    values: dict[tuple[str, str], pd.Series] = {}
    for key, group in train.groupby(["location_id", "clock"]):
        series = group.set_index("date")["demand_units"].sort_index()
        # Daily seasonality needs at least two complete seven-day cycles.
        if len(series) >= 14 and series.index.to_series().diff().dropna().eq(pd.Timedelta(days=1)).all():
            try:
                fitted = ExponentialSmoothing(series.asfreq("D"), trend=None, seasonal="add", seasonal_periods=7).fit(optimized=True)
                horizon = int((future[future["location_id"].eq(key[0])]["date"].max() - series.index.max()).days)
                if horizon > 0:
                    index = pd.date_range(series.index.max() + pd.Timedelta(days=1), periods=horizon, freq="D")
                    values[key] = pd.Series(fitted.forecast(horizon).to_numpy(), index=index)
            except (ValueError, np.linalg.LinAlgError):
                pass

    predictions = []
    for row in future.itertuples(index=False):
        forecast = values.get((row.location_id, row.clock))
        value = forecast.get(row.date, np.nan) if forecast is not None else np.nan
        if pd.isna(value):
            value = fallback.loc[(row.location_id, row.bucket_start), "prediction"]
        predictions.append(value)
    future["prediction"] = predictions
    return _nonnegative(future)


def _hgb_features(calendar: pd.DataFrame, history: pd.DataFrame) -> pd.DataFrame:
    """Calendar plus known-only lag features; future lags are filled recursively."""
    frame = _future_calendar(calendar).copy()
    frame["weekday"] = frame["bucket_start"].dt.dayofweek
    frame["minute_of_day"] = frame["bucket_start"].dt.hour * 60 + frame["bucket_start"].dt.minute
    frame["week_of_year"] = frame["bucket_start"].dt.isocalendar().week.astype(int)
    known = history.set_index(["location_id", "bucket_start"])["demand_units"].to_dict()
    for lag_days in (1, 7, 14):
        frame[f"lag_{lag_days}d"] = [known.get((row.location_id, row.bucket_start - pd.Timedelta(days=lag_days)), np.nan)
                                      for row in frame.itertuples(index=False)]
    return frame


def hgb_forecast(training: pd.DataFrame, future_calendar: pd.DataFrame) -> pd.DataFrame:
    """Poisson histogram gradient boosting with calendar and lag features."""
    try:
        from sklearn.ensemble import HistGradientBoostingRegressor
    except ImportError as error:  # pragma: no cover - exercised only without optional package
        raise ImportError("HGB requires scikit-learn. Install requirements.txt.") from error

    train_features = _hgb_features(training, training)
    train_features["demand_units"] = training["demand_units"].to_numpy()
    feature_columns = ["weekday", "minute_of_day", "week_of_year", "lag_1d", "lag_7d", "lag_14d"]
    # The model learns only rows with realised history. Future slots are scored
    # chronologically below, adding its own prior predictions as lag values.
    model = HistGradientBoostingRegressor(loss="poisson", max_iter=150, max_leaf_nodes=15,
                                          l2_regularization=1.0, random_state=42)
    model.fit(train_features[feature_columns], train_features["demand_units"])
    history = training.copy()
    output = []
    for bucket in _future_calendar(future_calendar).sort_values(["bucket_start", "location_id"]).itertuples(index=False):
        one = pd.DataFrame({"location_id": [bucket.location_id], "bucket_start": [bucket.bucket_start]})
        features = _hgb_features(one, history)
        prediction = float(model.predict(features[feature_columns])[0])
        output.append({"location_id": bucket.location_id, "bucket_start": bucket.bucket_start, "prediction": prediction})
        history = pd.concat([history, pd.DataFrame({"location_id": [bucket.location_id], "bucket_start": [bucket.bucket_start], "demand_units": [prediction]})], ignore_index=True)
    return _nonnegative(pd.DataFrame(output))


MODELS: dict[str, ForecastFunction] = {
    "seasonal_median": seasonal_median_forecast,
    "seasonal_ewma": seasonal_ewma_forecast,
    "holt_winters": holt_winters_forecast,
    "hist_gradient_boosting": hgb_forecast,
}


def build_future_calendar(demand: pd.DataFrame, config: dict, days: int,
                          start_date: str | None = None) -> pd.DataFrame:
    """Build the next open-hour calendar for every location in historical demand."""
    if days <= 0:
        raise ValueError("days must be positive.")
    bucket_minutes = int(config["bucket_minutes"])
    operating_hours = config["operating_hours"]
    last_date = demand["bucket_start"].max().normalize()
    first_date = pd.Timestamp(start_date).normalize() if start_date else last_date + pd.Timedelta(days=1)
    if first_date <= last_date:
        raise ValueError("start-date must be after the latest historical demand date.")
    rows = []
    for date in pd.date_range(first_date, periods=days, freq="D"):
        for location_id in sorted(demand["location_id"].unique()):
            if is_closed_date(date, config, location_id):
                continue
            start, end = staffed_window(date, config, location_id)
            for bucket_start in pd.date_range(start, end - pd.Timedelta(minutes=bucket_minutes),
                                              freq=f"{bucket_minutes}min"):
                rows.append({"location_id": location_id, "bucket_start": bucket_start})
    return pd.DataFrame(rows).drop_duplicates(["location_id", "bucket_start"]).sort_values(["location_id", "bucket_start"]).reset_index(drop=True)


def score_forecast(demand: pd.DataFrame, config: dict, model_name: str,
                   days: int, start_date: str | None = None) -> pd.DataFrame:
    """Train a selected model on all demand and forecast its next open buckets."""
    if model_name not in MODELS:
        raise ValueError(f"Unknown forecasting model: {model_name}")
    calendar = build_future_calendar(demand, config, days, start_date)
    forecast = MODELS[model_name](demand, calendar)
    forecast["model_name"] = model_name
    return forecast[["location_id", "bucket_start", "prediction", "model_name"]]


def select_best_model(scorecard: pd.DataFrame, metric: str) -> str:
    """Return the lowest-scoring model, breaking exact ties by model name."""
    if metric not in {"mae", "wape"}:
        raise ValueError("selection metric must be 'mae' or 'wape'.")
    ranked = scorecard.dropna(subset=[metric]).sort_values([metric, "model_name"])
    if ranked.empty:
        raise ValueError(f"No candidate has a usable {metric} score.")
    return str(ranked.iloc[0]["model_name"])


def rolling_backtest_models(demand: pd.DataFrame, model_names: list[str], horizon_days: int = 7,
                            folds: int = 3, min_training_days: int = 28,
                            progress: Callable[[int, int, str, int, int], None] | None = None) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Score named candidates against exactly the same chronological folds."""
    unknown = sorted(set(model_names) - set(MODELS))
    if unknown:
        raise ValueError(f"Unknown forecasting model(s): {', '.join(unknown)}")
    dated = demand.assign(date=demand["bucket_start"].dt.normalize())
    dates = sorted(dated["date"].unique())
    required_dates = min_training_days + horizon_days * folds
    if len(dates) < required_dates:
        raise ValueError(f"Need at least {required_dates} observed dates for {folds} folds; found {len(dates)}.")
    all_predictions = []
    completed, total = 0, len(model_names) * folds
    for fold, start in enumerate(range(len(dates) - horizon_days * folds, len(dates), horizon_days), start=1):
        test_dates = dates[start:start + horizon_days]
        training = dated[dated["date"] < test_dates[0]].drop(columns="date")
        actual = dated[dated["date"].isin(test_dates)].drop(columns="date")
        for name in model_names:
            predicted = MODELS[name](training, _future_calendar(actual))
            combined = actual.merge(predicted, on=["location_id", "bucket_start"], validate="one_to_one")
            combined = combined.rename(columns={"demand_units": "actual"})
            combined["model_name"] = name
            combined["fold"] = fold
            all_predictions.append(combined)
            completed += 1
            if progress:
                progress(completed, total, name, fold, folds)
    predictions = pd.concat(all_predictions, ignore_index=True)
    error = (predictions["actual"] - predictions["prediction"]).abs()
    predictions = predictions.assign(absolute_error=error)
    scorecard = (predictions.groupby("model_name", as_index=False)
                 .agg(observations=("actual", "size"), mae=("absolute_error", "mean"),
                      absolute_error=("absolute_error", "sum"), actual_total=("actual", "sum")))
    scorecard["wape"] = np.where(scorecard["actual_total"] > 0,
                                  scorecard["absolute_error"] / scorecard["actual_total"], np.nan)
    return predictions, scorecard.drop(columns=["absolute_error", "actual_total"])


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", required=True, type=Path)
    parser.add_argument("--config", required=True, type=Path)
    parser.add_argument("--out", required=True, type=Path)
    parser.add_argument("--mode", choices=["backtest", "score"], default="backtest")
    parser.add_argument("--models", nargs="+", default=list(MODELS), help="Candidates for backtest mode")
    parser.add_argument("--model", default="seasonal_ewma", help="Selected model for score mode")
    parser.add_argument("--select-best", action="store_true", help="Backtest candidates and select one for score mode")
    parser.add_argument("--selection-metric", choices=["mae", "wape"], default="wape")
    parser.add_argument("--days", type=int, default=7, help="Future calendar days for score mode")
    parser.add_argument("--start-date", help="First future date (YYYY-MM-DD) for score mode")
    parser.add_argument("--horizon-days", type=int, default=7)
    parser.add_argument("--folds", type=int, default=3)
    parser.add_argument("--min-training-days", type=int, default=28)
    args = parser.parse_args()
    demand = read_demand(args.input, load_bucket_minutes(args.config))
    config = json.loads(args.config.read_text(encoding="utf-8"))
    args.out.mkdir(parents=True, exist_ok=True)
    if args.mode == "backtest":
        predictions, scorecard = rolling_backtest_models(demand, args.models, args.horizon_days, args.folds, args.min_training_days)
        predictions.to_csv(args.out / "candidate_backtest_predictions.csv", index=False)
        scorecard.to_csv(args.out / "candidate_backtest_metrics.csv", index=False)
        print(f"Wrote candidate-model backtest results to {args.out.resolve()}")
    else:
        model_name = args.model
        if args.select_best:
            predictions, scorecard = rolling_backtest_models(
                demand, args.models, args.horizon_days, args.folds, args.min_training_days
            )
            model_name = select_best_model(scorecard, args.selection_metric)
            predictions.to_csv(args.out / "candidate_backtest_predictions.csv", index=False)
            scorecard.to_csv(args.out / "candidate_backtest_metrics.csv", index=False)
            selection = {
                "selection_metric": args.selection_metric,
                "selected_model": model_name,
                "scorecard": scorecard.to_dict(orient="records"),
            }
            (args.out / "model_selection.json").write_text(json.dumps(selection, indent=2), encoding="utf-8")
        forecast = score_forecast(demand, config, model_name, args.days, args.start_date)
        forecast.to_csv(args.out / "forecast.csv", index=False)
        print(f"Wrote {len(forecast)} future forecast rows using {model_name} to {args.out.resolve()}")


if __name__ == "__main__":
    main()
