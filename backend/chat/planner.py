"""Run forecasts and staffing plans for chat questions, with caching.

One backtest picks the forecasting model for a dataset and configuration. After
that, each question only re-scores the forecast window, applies the protection
level and any what-if change, and solves the shift plan (about a second).
"""
from __future__ import annotations

import hashlib
import json
from copy import deepcopy
from threading import Lock

import pandas as pd

from forecast_candidates import MODELS, rolling_backtest_models, score_forecast, select_best_model
from forecast_confidence import apply_confidence
from planning_engine.workflow import make_plan

FAST_MODELS = ["seasonal_median", "seasonal_ewma", "holt_winters"]
HORIZON = 28


def fingerprint(*parts) -> str:
    return hashlib.sha256(json.dumps(parts, sort_keys=True, default=str).encode()).hexdigest()[:16]


class Planner:
    """Forecast + plan for one demand dataset and one configuration."""

    def __init__(self, demand: pd.DataFrame, config: dict, label: str):
        self.demand = demand.copy()
        self.demand["bucket_start"] = pd.to_datetime(self.demand["bucket_start"])
        self.config = deepcopy(config)
        self.label = label
        self.history_end = self.demand["bucket_start"].max().normalize()
        self.plan_start = self.history_end + pd.Timedelta(days=1)
        self.locations = sorted(map(str, self.demand["location_id"].unique()))
        self.roles = [str(r["role_id"]) for r in self.config.get("roles", [])]
        self._selection = None
        self._base = None
        self._plans: dict[str, dict] = {}
        self._lock = Lock()

    # Forecast model -------------------------------------------------------------------------
    def selection(self) -> dict:
        with self._lock:
            if self._selection is None:
                saved = self.config.get("backtest_settings", {})
                models = [m for m in saved.get("models", FAST_MODELS) if m in MODELS and m != "quantile_hist_gradient_boosting"] or FAST_MODELS
                days = (self.history_end - self.demand["bucket_start"].min().normalize()).days + 1
                training = max(14, min(int(saved.get("training_days", 56)), days - 14))
                folds = 2 if days >= training + 14 else 1
                parameters = saved.get("model_parameters", {})
                predictions, scorecard = rolling_backtest_models(self.demand, models, 7, folds, training,
                                                                 lambda *args: None, model_parameters=parameters)
                metric = saved.get("metric", "wape")
                self._selection = {"model_name": select_best_model(scorecard, metric), "metric": metric,
                                   "scorecard": scorecard, "predictions": predictions, "model_parameters": parameters}
            return self._selection

    def base_forecast(self) -> pd.DataFrame:
        selection = self.selection()
        with self._lock:
            if self._base is None:
                self._base = score_forecast(self.demand, self.config, selection["model_name"], HORIZON,
                                            model_parameters=selection.get("model_parameters"))
                self._base["bucket_start"] = pd.to_datetime(self._base["bucket_start"])
            return self._base

    # Plans --------------------------------------------------------------------------------
    def plan(self, start: pd.Timestamp, days: int, confidence: str = "Typical", location: str | None = None,
             demand_change_pct: float | None = None, units_per_worker: float | None = None, role: str | None = None) -> dict:
        key = fingerprint(str(start), days, confidence, location, demand_change_pct, units_per_worker, role)
        if key in self._plans:
            return self._plans[key]
        selection = self.selection()
        forecast = apply_confidence(self.base_forecast(), selection["predictions"], selection["model_name"], confidence)
        end = start + pd.Timedelta(days=days)
        forecast = forecast[(forecast["bucket_start"] >= start) & (forecast["bucket_start"] < end)]
        if location:
            forecast = forecast[forecast["location_id"].astype(str) == location]
        forecast = forecast.copy()
        if demand_change_pct:
            forecast["prediction"] = (forecast["prediction"] * (1 + demand_change_pct / 100)).clip(lower=0)
        config = deepcopy(self.config)
        if units_per_worker:
            target = role or next((r["role_id"] for r in config.get("coverage_rules", []) if r.get("type") == "ratio"), None)
            for rule in config.get("coverage_rules", []):
                if rule.get("type") == "ratio" and rule.get("role_id") == target:
                    rule["demand_units_per_worker"] = float(units_per_worker)
        if forecast.empty:
            raise ValueError("The business is closed for the whole period asked about.")
        plan, _ = make_plan(forecast, config, include_workbook=False)
        result = {"forecast": forecast, "plan": plan, "start": start, "days": days, "confidence": confidence,
                  "location": location, "model": selection["model_name"]}
        self._plans[key] = result
        if len(self._plans) > 40:
            self._plans.pop(next(iter(self._plans)))
        return result

    def accuracy(self) -> dict:
        selection = self.selection()
        card = selection["scorecard"].copy()
        return {"model": selection["model_name"], "metric": selection["metric"], "scorecard": card}
