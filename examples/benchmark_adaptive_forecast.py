"""Test forecast calibration on three predeclared synthetic operating regimes."""

from argparse import ArgumentParser
from dataclasses import asdict, dataclass
from pathlib import Path
from time import perf_counter
import json

import numpy as np
import pandas as pd

from examples.benchmark_forecast_calibration import KEYS, align, checksum, residual_bounds
from forecast_baseline import seasonal_median_forecast
from forecast_candidates import seasonal_ewma_forecast
from planning_engine.workflow import make_plan
from sklearn.feature_extraction import DictVectorizer
from sklearn.linear_model import PoissonRegressor
from sklearn.pipeline import make_pipeline


START = pd.Timestamp("2026-04-06")
BUCKET_MINUTES = 30
HORIZON = 14
SELECTION = (42, 56)
CALIBRATION = (70, 84, 98)
FINAL = 112
MODELS = ("seasonal_median", "seasonal_ewma_055", "poisson_calendar")


@dataclass(frozen=True)
class Case:
    name: str
    locations: tuple[str, ...]
    opening_hour: int
    intervals: int
    weekdays: int
    role: str
    wage: int
    capacity: int
    seed: int


CASES = (
    Case("rising_retail", ("store",), 9, 6, 6, "associate", 22, 7, 48107),
    Case("shifting_warehouse", ("east", "west"), 7, 8, 7, "picker", 26, 11, 51929),
    Case("intermittent_appointments", ("clinic",), 10, 6, 5, "coach", 24, 4, 62309),
)

# Hashes of the four independently generated observation partitions. The
# generators, split boundaries and candidate methods were fixed before scoring.
FROZEN_INPUTS = {
    "rising_retail": [
        "c3936de80fca0f4989c76fd5532898f5ddf664d93c1d20b1b3981f8da9ff5252",
        "3b42c91c5cf28b92abb9d03b5041aaf716828d4a34c206b29d00ed3312f6cacf",
        "a768ccb476a009c57ac30b71f7eb35c49f863e2f1b6e5f76fa9650e25a5e65d4",
        "1dc2e71a292231f3b46f74e89df358ef42cbce4a7843e882364a5cec49d30833",
    ],
    "shifting_warehouse": [
        "9e34a2c886c67803d430f4e72f2df40b2f97f8e60cc7b7ac480f8e7125422e29",
        "1122048185dcc945525f1605082d6e6ba3df3abbed32f17108a813c5f37700e7",
        "6e7da5366ccca7dc4bfa3ad3f7c1e080c425744abf54fa8c90c938a4873099f9",
        "5bb24dc05567aa426eb3981791d7caa85d52a55bafb7ae7ae3204b3d4cd824ed",
    ],
    "intermittent_appointments": [
        "9710ef33af9501f31a82f507a384e3a609d3337b07890d42d1250a337ba4847b",
        "804c8057579cdcaba33b94a886c753fc94c7ea316d8e0284f6f1e1cd011e080f",
        "6879ec8d258c1681e1b36d488a503ae3295863a5901aeba9f731b453e593761f",
        "d7bde2bd18512cc282841a464163c0765713b00b63f49c7fb0ff7179b325e3c2",
    ],
}


def grid(case, start_day, stop_day):
    rows = [
        (site, START + pd.Timedelta(days=day, hours=case.opening_hour, minutes=BUCKET_MINUTES * slot))
        for site in case.locations for day in range(start_day, stop_day)
        if (START + pd.Timedelta(days=day)).day_of_week < case.weekdays
        for slot in range(case.intervals)
    ]
    return pd.DataFrame(rows, columns=KEYS)


def observations(case):
    rng = np.random.Generator(np.random.PCG64(case.seed))
    frame = grid(case, 0, FINAL + HORIZON)
    counts = []
    for row in frame.itertuples(index=False):
        time = row.bucket_start
        day = (time.normalize() - START).days
        slot = (time.hour * 60 + time.minute - case.opening_hour * 60) // BUCKET_MINUTES
        if case.name == "rising_retail":
            intraday = (5, 10, 13, 14, 11, 9)[slot]
            value = rng.poisson(intraday + 0.12 * day + (4 if time.day_of_week == 5 else 0))
        elif case.name == "shifting_warehouse":
            early = (25, 39, 42, 37, 29, 21, 18, 16)
            late = (17, 21, 29, 39, 46, 50, 39, 32)
            blend = min(1, max(0, (day - 56) / 35))
            if row.location_id == "west":
                blend *= 0.35
            rate = early[slot] * (1 - blend) + late[slot] * blend
            # An independent final-origin disruption is withheld from training.
            rate += 7 if day >= FINAL and row.location_id == "east" and slot >= 5 else 0
            value = rng.poisson(rate * (0.75 if time.day_of_week >= 5 else 1))
        else:
            occupancy = (0.18, 0.22, 0.32, 0.38, 0.31, 0.18)[slot]
            size = 2 + rng.poisson(3 if time.day_of_week == 4 else 1.8)
            value = size if rng.random() < occupancy else 0
        counts.append(int(value))
    return frame.assign(demand_units=counts)


def parts(frame):
    day = (frame["bucket_start"].dt.normalize() - START).dt.days
    return {name: frame.loc[day.ge(lo) & day.lt(hi)].reset_index(drop=True)
            for name, lo, hi in (("training", 0, SELECTION[0]), ("selection", SELECTION[0], CALIBRATION[0]),
                                 ("calibration", CALIBRATION[0], FINAL), ("final", FINAL, FINAL + HORIZON))}


def poisson_features(frame):
    return [{
        "location": row.location_id,
        "weekday_site": f"{row.location_id}/{row.bucket_start.day_of_week}",
        "clock_site": f"{row.location_id}/{row.bucket_start:%H:%M}",
        "elapsed_weeks": (row.bucket_start.normalize() - START).days / 7,
    } for row in frame.itertuples(index=False)]


def point_forecast(history, future, model):
    if model == "seasonal_median":
        return seasonal_median_forecast(history, future)[KEYS + ["prediction"]]
    if model == "seasonal_ewma_055":
        return seasonal_ewma_forecast(history, future, alpha=0.55)
    if model != "poisson_calendar":
        raise ValueError(f"Unknown point model {model}.")
    if history["demand_units"].eq(0).all():
        return future.assign(prediction=0.0)
    names = DictVectorizer(sparse=False)
    model = make_pipeline(names, PoissonRegressor(alpha=0.05, max_iter=500))
    model.fit(poisson_features(history), history["demand_units"])
    return future.assign(prediction=model.predict(poisson_features(future)))


def residuals(case, history, model, origins):
    folds = []
    for origin in origins:
        cutoff = START + pd.Timedelta(days=origin)
        stop = cutoff + pd.Timedelta(days=HORIZON)
        training = history[history["bucket_start"].lt(cutoff)]
        actual = history[history["bucket_start"].ge(cutoff) & history["bucket_start"].lt(stop)]
        future = grid(case, origin, origin + HORIZON)
        matched = align(actual, point_forecast(training, future, model)).reset_index()
        day = (matched["bucket_start"].dt.normalize() - cutoff).dt.days + 1
        folds.append(matched.assign(horizon_day=day, residual=matched["demand_units"] - matched["prediction"]))
    return pd.concat(folds, ignore_index=True)


def fit_policies(case, history):
    cutoff = START + pd.Timedelta(days=FINAL)
    if history["bucket_start"].ge(cutoff).any():
        raise ValueError("The fit phase accepts only pre-holdout history.")
    tuning = {candidate: float(residuals(case, history, candidate, SELECTION)["residual"].abs().mean())
              for candidate in MODELS}
    best = min(tuning, key=lambda model: (tuning[model], model))
    candidates = {model: residuals(case, history, model, CALIBRATION) for model in dict.fromkeys(("seasonal_median", best))}
    fixed = residual_bounds(candidates["seasonal_median"], "empirical")
    fitted = candidates[best]
    pooled = residual_bounds(fitted, "pooled")
    early = residual_bounds(fitted[fitted["horizon_day"].le(7)], "pooled")
    late = residual_bounds(fitted[fitted["horizon_day"].gt(7)], "pooled")
    future = grid(case, FINAL, FINAL + HORIZON)
    reference_point = point_forecast(history, future, "seasonal_median")
    challenger_point = point_forecast(history, future, best)
    policies = {}
    for label, point, first, second in (("median_reference", reference_point, fixed, fixed),
                                         ("selected_pooled", challenger_point, pooled, pooled),
                                         ("selected_by_horizon", challenger_point, early, late)):
        one_week = point["bucket_start"].lt(cutoff + pd.Timedelta(days=7))
        policies[label] = point.rename(columns={"prediction": "point_prediction"}).assign(
            prediction_q10=(point["prediction"] + np.where(one_week, first[0], second[0])).clip(lower=0),
            prediction_q90=(point["prediction"] + np.where(one_week, first[1], second[1])).clip(lower=0),
        )
    return policies, {"selected": best, "tuning_mae": tuning, "reference_adjustment": fixed,
                      "selected_pooled_adjustment": pooled, "early_adjustment": early, "late_adjustment": late,
                      "calibration_observations": len(fitted)}


def business_config(case):
    final_minute = case.opening_hour * 60 + case.intervals * BUCKET_MINUTES
    hours = f"{case.opening_hour:02}:00-{final_minute // 60:02}:{final_minute % 60:02}"
    return {
        "bucket_minutes": BUCKET_MINUTES, "operating_hours": {str(day): hours for day in range(7)},
        "closed_weekdays": list(range(case.weekdays, 7)),
        "roles": [{"role_id": case.role, "hourly_cost": case.wage, "maximum_headcount": 16},
                  {"role_id": "lead", "hourly_cost": 32, "maximum_headcount": 1}],
        "coverage_rules": [{"role_id": case.role, "type": "ratio", "demand_units_per_worker": case.capacity},
                           {"role_id": "lead", "type": "static", "minimum_headcount": 1}],
        "shift_constraints": {"minimum_hours": 1, "maximum_hours": 4, "start_increment_minutes": 30},
    }


def score(case, forecast, holdout, peak_threshold):
    upper = forecast[KEYS + ["prediction_q90"]].rename(columns={"prediction_q90": "prediction"})
    plan, _ = make_plan(upper, business_config(case), include_workbook=False)
    if plan["solver_status"] != "optimal" or plan["coverage_status"] != "covered":
        raise AssertionError("The staffing plan must cover the forecast under the common policy.")
    lead = plan["coverage"][plan["coverage"]["role_id"].eq("lead")]
    if len(lead) != len(holdout) or not lead["scheduled_headcount"].eq(1).all():
        raise AssertionError("The fixed lead must be present throughout the matched horizon.")
    staff = plan["coverage"].loc[plan["coverage"]["role_id"].eq(case.role), KEYS + ["scheduled_headcount"]]
    matched = align(holdout, forecast.merge(staff, on=KEYS, validate="one_to_one")).reset_index()
    actual = matched["demand_units"]
    point_error = matched["point_prediction"] - actual
    upper_error = actual - matched["prediction_q90"]
    covered = upper_error.le(0)
    peak = actual.ge(peak_threshold) & actual.gt(0)
    horizon_day = (matched["bucket_start"].dt.normalize() - (START + pd.Timedelta(days=FINAL))).dt.days + 1
    missing = (np.ceil(actual / case.capacity) - matched["scheduled_headcount"]).clip(lower=0).astype(int)
    shifts = plan["shifts"]
    paid = (shifts["shift_end"] - shifts["shift_start"]) / pd.Timedelta(hours=1) * shifts["headcount"]
    wages = float((paid * shifts["role_id"].map({case.role: case.wage, "lead": 32})).sum())
    if not (np.isclose(wages, plan["estimated_labor_cost"]) and np.isclose(paid.sum(), plan["paid_hours"])):
        raise AssertionError("Recomputed wages or paid hours disagree with the solver result.")
    stats = {
        "intervals": len(matched), "mae": float(point_error.abs().mean()),
        "rmse": float(np.sqrt(point_error.pow(2).mean())),
        "wape": float(point_error.abs().sum() / actual.sum()) if actual.sum() else None,
        "bias": float(point_error.mean()), "q90_covered_intervals": int(covered.sum()),
        "q90_coverage": float(covered.mean()),
        "q90_pinball": float(np.maximum(0.90 * upper_error, -0.10 * upper_error).mean()),
        "mean_band_width": float((matched["prediction_q90"] - matched["prediction_q10"]).mean()),
        "central_coverage": float((covered & actual.ge(matched["prediction_q10"])).mean()),
        "peak_intervals": int(peak.sum()), "peak_q90_covered_intervals": int((peak & covered).sum()),
        "first_week_coverage": float(covered[horizon_day.le(7)].mean()),
        "second_week_coverage": float(covered[horizon_day.gt(7)].mean()),
        "staffed_intervals": int(missing.eq(0).sum()), "uncovered_worker_intervals": int(missing.sum()),
        "paid_hours": float(paid.sum()), "modeled_labor_cost": wages,
    }
    return stats, matched.assign(horizon_day=horizon_day, q90_covered=covered, demand_peak=peak,
                                 uncovered_worker_intervals=missing)


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path)
    parser.add_argument("--fingerprints", action="store_true")
    args = parser.parse_args()
    if args.out is None and not args.fingerprints:
        parser.error("--out is required when evaluating outcomes")
    frames = {case.name: parts(observations(case)) for case in CASES}
    hashes = {name: [checksum(frame) for frame in values.values()] for name, values in frames.items()}
    if args.fingerprints:
        print(json.dumps(hashes, indent=2))
        return
    if hashes != FROZEN_INPUTS:
        raise ValueError("A frozen synthetic benchmark partition has changed.")
    args.out.mkdir(parents=True, exist_ok=True)
    results = {}
    for case in CASES:
        started = perf_counter()
        partitions = frames[case.name]
        history = pd.concat([partitions[key] for key in ("training", "selection", "calibration")], ignore_index=True)
        forecasts, selection = fit_policies(case, history)
        threshold = float(history.loc[history["demand_units"].gt(0), "demand_units"].quantile(0.75))
        scores, details = {}, []
        for label, forecast in forecasts.items():
            scores[label], matched = score(case, forecast, partitions["final"], threshold)
            details.append(matched.assign(policy=label))
        results[case.name] = {
            "definition": asdict(case), "partition_hashes": hashes[case.name],
            "partition_intervals": {name: len(frame) for name, frame in partitions.items()},
            "history_zero_fraction": float(history["demand_units"].eq(0).mean()),
            "final_zero_fraction": float(partitions["final"]["demand_units"].eq(0).mean()),
            "peak_threshold": threshold, "fit": selection, "policies": scores,
            "seconds": round(perf_counter() - started, 3),
        }
        pd.concat(details).to_csv(args.out / f"{case.name}-intervals.csv", index=False)
    receipt = json.dumps({"start": str(START.date()), "selection_origins": SELECTION,
                          "calibration_origins": CALIBRATION, "holdout_origin": FINAL,
                          "horizon_days": HORIZON, "cases": results}, indent=2, allow_nan=False)
    (args.out / "adaptive-forecast.json").write_text(receipt + "\n", encoding="utf-8")
    print(receipt)


if __name__ == "__main__":
    main()
