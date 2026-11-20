"""Choose direct quantile forecasts when available, otherwise calibrate a point forecast."""
from __future__ import annotations

import numpy as np
import pandas as pd


CONFIDENCE_LEVELS = {"Typical": 0.50, "Cautious": 0.80, "Conservative": 0.90}


def _quantile_column(quantile: float) -> str:
    return "prediction" if quantile == 0.50 else f"prediction_q{int(quantile * 100)}"


def apply_confidence(forecast: pd.DataFrame, backtest: pd.DataFrame, model_name: str, label: str) -> pd.DataFrame:
    """Apply a direct model quantile or an empirical residual-quantile fallback."""
    if label not in CONFIDENCE_LEVELS:
        raise ValueError(f"Unknown confidence choice: {label}")
    result = forecast.copy()
    result["point_prediction"] = result["prediction"]
    quantile = CONFIDENCE_LEVELS[label]
    column = _quantile_column(quantile)
    direct_quantiles = {"prediction_q80", "prediction_q90"}.issubset(result.columns)
    if direct_quantiles and column in result and result[column].notna().all():
        result["prediction"] = pd.to_numeric(result[column], errors="coerce").clip(lower=0)
        result["confidence_source"] = "direct_model_quantile"
        result["confidence_adjustment"] = result["prediction"] - result["point_prediction"]
        result["confidence_label"] = label
        result["confidence_quantile"] = quantile
        return result
    residuals = backtest.loc[backtest["model_name"].eq(model_name), "actual"] - backtest.loc[backtest["model_name"].eq(model_name), "prediction"]
    adjustment = float(np.quantile(residuals.dropna(), quantile)) if not residuals.dropna().empty else 0.0
    result["prediction"] = (result["prediction"] + adjustment).clip(lower=0)
    result["confidence_label"] = label
    result["confidence_quantile"] = quantile
    result["confidence_adjustment"] = adjustment
    result["confidence_source"] = "backtest_residual_uplift"
    return result
