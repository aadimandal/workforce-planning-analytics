"""Compare forecast calibration and staffing on the four frozen synthetic cases.

Run from the repository root with:
    python -m examples.benchmark_forecast_calibration --out outputs/forecast-calibration
"""

from argparse import ArgumentParser
from hashlib import sha256
from math import ceil, floor
from pathlib import Path
from time import perf_counter
import json

import numpy as np
import pandas as pd

from examples.benchmark_workforce_cases import CASES, inputs
from forecast_candidates import rolling_backtest_models, score_forecast
from forecast_confidence import apply_confidence
from planning_engine.workflow import make_plan


KEYS = ["location_id", "bucket_start"]
HORIZON = 7
TUNING_ORIGINS = (14, 21)
CALIBRATION_ORIGINS = (28, 35)
POINT_MODELS = {
    "seasonal_median": ("seasonal_median", {}),
    "prior_week": ("seasonal_ewma", {"seasonal_ewma": {"alpha": 1.0}}),
    "seasonal_ewma_035": ("seasonal_ewma", {"seasonal_ewma": {"alpha": 0.35}}),
    "seasonal_ewma_060": ("seasonal_ewma", {"seasonal_ewma": {"alpha": 0.60}}),
}
# Freeze both partitions of the published fixtures before comparing candidates.
FROZEN_INPUTS = {
    "retail": (
        "51e45cd4cdb85f85907efb14949e02e522fdc8be9ecef90dcbd68557e6c5e9a6",
        "e5b5adbd3f54e4dc6a04cbd925d8bc630588ba6e9554ad33f125fe4d763ea823",
    ),
    "warehouse": (
        "33a47a032b0ebb7f2c14baea37540e11851d25ee024017ae20409aff3a93b2e9",
        "ef71ea6e83db16aac9d381ff885d334e88a645a19e39dcd29d73a9dcf5f2c431",
    ),
    "call-center": (
        "1f9f7daccc9175cf6a7370e41eb9cb8516df2f1b132cfdb1c4907e5f38a76360",
        "0ce0a7b63418f4f76cd5359f09ac765d78ae9bcaf42a9bc7ac8d657755f684bb",
    ),
    "appointments": (
        "136ce631b04459a4045cc98b929d1d335df87fdee958cc1a1bd237be663fb7b3",
        "97f20a20031b817b9c9dbf373f035c8bf1fedc8f564bd261a77f49d678cc0328",
    ),
}


def checksum(frame):
    csv = frame.to_csv(index=False, date_format="%Y-%m-%dT%H:%M:%S")
    return sha256(csv.encode()).hexdigest()


def align(observations, predictions):
    """Require exactly the same unique time/location keys in both tables."""
    observed = observations.set_index(KEYS).sort_index()
    predicted = predictions.set_index(KEYS).sort_index()
    if not observed.index.is_unique or not predicted.index.is_unique:
        raise ValueError("Forecast and observed calendars need unique location/interval keys.")
    if not observed.index.equals(predicted.index):
        raise ValueError("Forecast and observed calendars have different location/interval keys.")
    return observed.join(predicted)


def fit_point(history, config, candidate):
    model, parameters = POINT_MODELS[candidate]
    return score_forecast(history, config, model, HORIZON, model_parameters=parameters)


def rolling_residuals(history, config, candidate, origins):
    first_date = history["bucket_start"].min().normalize()
    dates = history["bucket_start"].dt.normalize()
    folds = []
    for number, days in enumerate(origins, start=1):
        origin = first_date + pd.Timedelta(days=days)
        training = history[dates < origin]
        validation = history[(dates >= origin) & (dates < origin + pd.Timedelta(days=HORIZON))]
        scored = align(validation, fit_point(training, config, candidate))
        folds.append(scored.reset_index().assign(
            residual=scored["demand_units"].to_numpy() - scored["prediction"].to_numpy(),
            fold=number, origin=str(origin.date()),
            training_intervals=len(training),
        ))
    return pd.concat(folds, ignore_index=True)


def residual_bounds(residuals, method):
    errors = residuals["residual"].to_numpy()
    if method == "empirical":
        return tuple(float(x) for x in np.quantile(errors, (0.10, 0.90)))
    ascending = residuals.sort_values("residual", kind="stable")
    if method == "pooled":
        values = ascending["residual"].to_numpy()
        count = len(values)
        return float(values[floor((count + 1) * 0.10) - 1]), float(values[ceil((count + 1) * 0.90) - 1])
    if method == "recent_weighted":
        weights = ascending["fold"].cumsum().to_numpy()
        values = ascending["residual"].to_numpy()
        return tuple(float(values[np.searchsorted(weights, q * weights[-1])]) for q in (0.10, 0.90))
    raise ValueError(f"Unknown calibration method: {method}")


def fit_forecasts(history, config):
    """Select and calibrate from history. This function never receives final demand."""
    tuning = {
        candidate: rolling_residuals(history, config, candidate, TUNING_ORIGINS)
        for candidate in POINT_MODELS
    }
    tuning_mae = {name: float(scores["residual"].abs().mean()) for name, scores in tuning.items()}
    selected = min(tuning_mae, key=lambda name: (tuning_mae[name], name))
    selected_history = rolling_residuals(history, config, selected, CALIBRATION_ORIGINS)
    reference_history, _ = rolling_backtest_models(
        history, ["seasonal_median"], horizon_days=HORIZON, folds=2, min_training_days=21,
    )
    reference_history = reference_history.assign(residual=reference_history["actual"] - reference_history["prediction"])
    points = {name: fit_point(history, config, name) for name in {"seasonal_median", selected}}
    variants = (
        ("published_reference", "seasonal_median", reference_history, "empirical"),
        ("median_pooled", "seasonal_median", reference_history, "pooled"),
        ("selected_pooled", selected, selected_history, "pooled"),
        ("selected_recent_weighted", selected, selected_history, "recent_weighted"),
    )
    forecasts, adjustments = {}, {}
    for label, candidate, residuals, method in variants:
        lower, upper = residual_bounds(residuals, method)
        adjustments[label] = [lower, upper]
        point = points[candidate]
        if label == "published_reference":
            high = apply_confidence(point, reference_history, "seasonal_median", "Conservative")["prediction"]
        else:
            high = (point["prediction"] + upper).clip(lower=0)
        forecasts[label] = point.rename(columns={"prediction": "point_prediction"}).assign(
            prediction_q10=(point["prediction"] + lower).clip(lower=0),
            prediction_q90=high,
        )
    return forecasts, {
        "selected_model": selected,
        "tuning_mae": tuning_mae,
        "tuning_intervals_per_candidate": len(next(iter(tuning.values()))),
        "calibration_intervals": len(selected_history),
        "calibration_bounds": adjustments,
    }


def score_policy(case, config, forecast, holdout, peak_threshold):
    apples = align(holdout, forecast)
    actual = apples["demand_units"]
    point_error = apples["point_prediction"] - actual
    upper_error = actual - apples["prediction_q90"]
    covered = upper_error.le(0)
    peak = actual.ge(peak_threshold)
    horizon_day = (apples.index.get_level_values("bucket_start").normalize()
                   - holdout["bucket_start"].min().normalize()).days + 1
    upper = forecast[KEYS + ["prediction_q90"]].rename(columns={"prediction_q90": "prediction"})
    plan, _ = make_plan(upper, config, include_workbook=False)
    if plan["solver_status"] != "optimal" or plan["coverage_status"] != "covered":
        raise AssertionError("The fitted staffing plan must be feasible for the risk forecast.")
    coverage = plan["coverage"]
    lead = coverage[coverage["role_id"].eq("lead")]
    if not lead["scheduled_headcount"].eq(1).all() or len(lead) != len(holdout):
        raise AssertionError("The fixed lead requirement must hold in every interval.")
    staff = coverage[coverage["role_id"].eq(case.role)][KEYS + ["scheduled_headcount"]]
    staffing = align(holdout, staff)
    missing = (np.ceil(actual / case.capacity) - staffing["scheduled_headcount"]).clip(lower=0).astype(int)
    shifts = plan["shifts"]
    paid_hours = float((shifts["headcount"] * shifts["paid_hours"]).sum())
    wages = float((shifts["headcount"] * shifts["paid_hours"]
                   * shifts["role_id"].map({case.role: case.wage, "lead": 30})).sum())
    if not (np.isclose(wages, plan["estimated_labor_cost"]) and np.isclose(paid_hours, plan["paid_hours"])):
        raise AssertionError("Selected shifts do not reconcile to optimizer wage or hours totals.")
    return {
        "intervals": len(actual),
        "point_mae": float(point_error.abs().mean()),
        "point_rmse": float(np.sqrt(point_error.pow(2).mean())),
        "point_wape": float(point_error.abs().sum() / actual.sum()) if actual.sum() else None,
        "point_bias": float(point_error.mean()),
        "q90_covered_intervals": int(covered.sum()),
        "q90_coverage": float(covered.mean()),
        "q90_pinball": float(np.maximum(0.90 * upper_error, -0.10 * upper_error).mean()),
        "mean_q10_q90_width": float((apples["prediction_q90"] - apples["prediction_q10"]).mean()),
        "central_interval_coverage": float((covered & actual.ge(apples["prediction_q10"])).mean()),
        "peak_intervals": int(peak.sum()),
        "peak_q90_covered_intervals": int((peak & covered).sum()),
        "peak_point_mae": float(point_error[peak].abs().mean()) if peak.any() else None,
        "q90_coverage_days_1_to_3": float(covered[horizon_day <= 3].mean()),
        "q90_coverage_days_4_to_7": float(covered[horizon_day >= 4].mean()),
        "modeled_labor_cost": wages,
        "paid_hours": paid_hours,
        "uncovered_worker_intervals": int(missing.sum()),
        "staffed_intervals": int(missing.eq(0).sum()),
    }, apples.assign(
        horizon_day=horizon_day, demand_peak=peak, q90_covered=covered,
        scheduled_headcount=staffing["scheduled_headcount"], missing_worker_intervals=missing,
    ).reset_index()


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, required=True)
    out = parser.parse_args().out
    out.mkdir(parents=True, exist_ok=True)
    results = {}
    for case in CASES:
        started = perf_counter()
        history, holdout, config = inputs(case)
        fingerprints = checksum(history), checksum(holdout)
        if fingerprints != FROZEN_INPUTS[case.id]:
            raise ValueError(f"Frozen observations changed for {case.id}.")
        forecasts, report = fit_forecasts(history, config)
        summaries, details = {}, []
        peak_threshold = float(history["demand_units"].quantile(0.75))
        for name, forecast in forecasts.items():
            stats, rows = score_policy(case, config, forecast, holdout, peak_threshold)
            summaries[name] = stats
            details.append(rows.assign(policy=name))
        pd.concat(details, ignore_index=True).to_csv(out / f"{case.id}-intervals.csv", index=False)
        results[case.id] = {
            **report, "demand_definition": case.measure, "peak_threshold": peak_threshold,
            "history_sha256": fingerprints[0], "holdout_sha256": fingerprints[1],
            "seconds": round(perf_counter() - started, 3), "policies": summaries,
        }
    receipt = {
        "split": {
            "initial_training": ["2026-01-05", "2026-01-18"],
            "tuning": ["2026-01-19", "2026-02-01"],
            "calibration": ["2026-02-02", "2026-02-15"],
            "holdout": ["2026-02-16", "2026-02-22"],
            "interval_minutes": 30,
            "horizon_days": HORIZON,
        },
        "cases": results,
    }
    rendered = json.dumps(receipt, indent=2, allow_nan=False)
    (out / "forecast-calibration.json").write_text(rendered + "\n", encoding="utf-8")
    print(rendered)


if __name__ == "__main__":
    main()
