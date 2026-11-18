"""Calibrate a point forecast into a practical planning-confidence forecast."""
from __future__ import annotations

import numpy as np
import pandas as pd


CONFIDENCE_LEVELS = {"Typical": 0.50, "Cautious": 0.80, "Conservative": 0.95}


def apply_confidence(forecast: pd.DataFrame, backtest: pd.DataFrame, model_name: str, label: str) -> pd.DataFrame:
    """Apply an empirical backtest-residual quantile to the planning forecast."""
    if label not in CONFIDENCE_LEVELS:
        raise ValueError(f"Unknown confidence choice: {label}")
    residuals = backtest.loc[backtest["model_name"].eq(model_name), "actual"] - backtest.loc[backtest["model_name"].eq(model_name), "prediction"]
    adjustment = float(np.quantile(residuals.dropna(), CONFIDENCE_LEVELS[label])) if not residuals.dropna().empty else 0.0
    result = forecast.copy()
    result["point_prediction"] = result["prediction"]
    result["prediction"] = (result["prediction"] + adjustment).clip(lower=0)
    result["confidence_label"] = label
    result["confidence_quantile"] = CONFIDENCE_LEVELS[label]
    result["confidence_adjustment"] = adjustment
    return result
