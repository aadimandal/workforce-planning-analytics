"""Reproduce the frozen UCI external-demand forecast experiment."""
from __future__ import annotations

import argparse
from hashlib import file_digest
from importlib.metadata import version
import io
import json
import os
from pathlib import Path
import platform
import subprocess
from time import perf_counter
from zipfile import ZipFile

os.environ.setdefault("OMP_NUM_THREADS", "1")
os.environ.setdefault("OPENBLAS_NUM_THREADS", "1")

import numpy as np
import pandas as pd

from forecast_baseline import validate_demand
from forecast_candidates import MODELS, QUANTILE_HGB_MODEL, default_models
from forecast_confidence import apply_confidence


KEYS = ["location_id", "bucket_start"]
TARGET_HOURS = 52 * 7 * 24
HOURS_PER_WEEK = 7 * 24
WAGE = 20
SOURCE_HASHES = {
    "seoul": "139e9908f0a3544bb222386855c9ce107e96467306bb8e4ce936aab59e7baac4",
    "retail": "f5385cbb54bbebf7196389109c6b0621faab0c304e3702548165e71c84aede8b",
}
POLICIES = {
    "seoul": {"start": "2017-12-01", "capacity": 100},
    "retail": {"start": "2010-12-02", "capacity": 3},
}


def load_seoul(archive):
    with archive.open("SeoulBikeData.csv") as stream:
        raw = pd.read_csv(stream, encoding="latin-1", usecols=[
            "Date", "Hour", "Rented Bike Count", "Functioning Day",
        ])
    bucket = pd.to_datetime(raw["Date"], format="%d/%m/%Y") + pd.to_timedelta(raw["Hour"], unit="h")
    series = pd.Series(raw["Rented Bike Count"].values, index=bucket)
    metadata = {
        "source_rows": len(raw),
        "missing_in_used_columns": {column: int(count) for column, count in raw.isna().sum().items()},
        "labeled_nonfunctioning_hours": int(raw["Functioning Day"].eq("No").sum()),
    }
    return series.sort_index(), metadata


def load_retail(archive):
    with archive.open("Online Retail.xlsx") as stream:
        raw = pd.read_excel(io.BytesIO(stream.read()), usecols=["InvoiceNo", "InvoiceDate", "Quantity"])
    canceled = raw["InvoiceNo"].astype("string").str.upper().str.startswith("C")
    qualifies = ~canceled.fillna(True) & raw["Quantity"].gt(0) & raw["InvoiceDate"].notna()
    sales = raw.loc[qualifies, ["InvoiceNo", "InvoiceDate"]].copy()
    times_by_invoice = sales.groupby("InvoiceNo")["InvoiceDate"]
    ranges = times_by_invoice.agg(["min", "max"])
    buckets = ranges["min"].dt.floor("h")
    series = buckets.value_counts().sort_index()
    metadata = {
        "source_rows": len(raw),
        "missing_in_used_columns": {column: int(count) for column, count in raw.isna().sum().items()},
        "canceled_line_rows": int(canceled.sum()),
        "nonpositive_line_rows": int(raw["Quantity"].le(0).sum()),
        "qualifying_line_rows": len(sales),
        "qualifying_distinct_invoices": len(buckets),
        "invoices_with_conflicting_times": int(ranges["min"].ne(ranges["max"]).sum()),
        "invoices_with_times_in_different_hours": int(buckets.ne(ranges["max"].dt.floor("h")).sum()),
        "distinct_recorded_invoice_hours": len(series),
    }
    return series, metadata


def load_source(key, path):
    with path.open("rb") as stream:
        checksum = file_digest(stream, "sha256").hexdigest()
    if checksum != SOURCE_HASHES[key]:
        raise ValueError(f"Unexpected SHA-256 for {key}: {checksum}")
    with ZipFile(path) as archive:
        series, metadata = {"seoul": load_seoul, "retail": load_retail}[key](archive)
    calendar = pd.date_range(POLICIES[key]["start"], periods=TARGET_HOURS, freq="h")
    metadata.update(
        source_sha256=checksum,
        first_source_hour=series.index.min().isoformat(),
        last_source_hour=series.index.max().isoformat(),
        first_cohort_hour=calendar.min().isoformat(),
        last_cohort_hour=calendar.max().isoformat(),
        cohort_hours_missing_before_aggregation=int(len(calendar.difference(series.index))),
    )
    if key == "seoul" and metadata["cohort_hours_missing_before_aggregation"]:
        raise ValueError("The Seoul cohort contains missing hours.")
    if not series.index.is_unique:
        raise ValueError(f"The {key} source contains duplicate hours after aggregation.")
    values = series.reindex(calendar, fill_value=0).to_numpy()
    demand = pd.DataFrame({"location_id": key, "bucket_start": calendar, "demand_units": values})
    return validate_demand(demand, 60), metadata


def compute_week(history, actual, names):
    results = []
    for name in names:
        started = perf_counter()
        if name == "seasonal_naive":
            forecasts = actual[KEYS].copy()
            forecasts["prediction"] = history["demand_units"].tail(HOURS_PER_WEEK).to_numpy()
        else:
            forecasts = MODELS[name].forecast(history, actual[KEYS], {})
        merged = actual.rename(columns={"demand_units": "actual"}).merge(
            forecasts, on=KEYS, validate="one_to_one",
        )
        if len(merged) != HOURS_PER_WEEK:
            raise ValueError(f"{name} did not produce the full comparison calendar.")
        results.append(merged.assign(model_name=name, wall_seconds=perf_counter() - started))
    return pd.concat(results, ignore_index=True)


def mae_by_model(rows):
    return (rows.assign(absolute_error=(rows["prediction"] - rows["actual"]).abs())
            .groupby("model_name")["absolute_error"].mean().sort_index().sort_values(kind="stable"))


def selected_result(rows, prior, name):
    forecast = rows.loc[rows["model_name"].eq(name)].copy()
    # Concatenation adds null columns for the candidates which lack direct quantiles.
    for label, column in (("Cautious", "prediction_q80"), ("Conservative", "prediction_q90")):
        forecast[column] = apply_confidence(forecast, prior, name, label)["prediction"]
    forecast["chosen_model"] = name
    forecast["model_name"] = "production_selector"
    return forecast


def frozen_result(rows, chosen, adjustments):
    forecast = rows.loc[rows["model_name"].eq(chosen)].copy()
    for column, value in adjustments.items():
        forecast[column] = (forecast["prediction"] + value).clip(lower=0)
    forecast["chosen_model"] = chosen
    forecast["model_name"] = "frozen_validation_selector"
    return forecast


def metrics(rows, threshold, capacity):
    all_stats = []
    for name, group in rows.groupby("model_name"):
        actual = group["actual"].to_numpy()
        peak = actual >= threshold
        actual_workers = np.ceil(actual / capacity)
        for column, protection in (("prediction", None), ("prediction_q80", 0.80), ("prediction_q90", 0.90)):
            if column not in group or group[column].isna().all():
                continue
            predicted = group[column].to_numpy()
            if not np.isfinite(predicted).all():
                raise ValueError(f"Incomplete forecast for {name}/{column}.")
            residual = actual - predicted
            plan = np.ceil(predicted / capacity)
            all_stats.append({
                "model_name": name,
                "protection": protection,
                "observations": len(group),
                "actual_total": int(actual.sum()),
                "peak_threshold": float(threshold),
                "peak_observations": int(peak.sum()),
                "mae": float(np.abs(residual).mean()),
                "wape": float(np.abs(residual).sum() / actual.sum()),
                "bias_fraction": float(-residual.sum() / actual.sum()),
                "peak_mae": float(np.abs(residual[peak]).mean()),
                "peak_mean_shortfall": float(residual[peak].clip(min=0).mean()),
                "peak_coverage": float((residual[peak] <= 0).mean()),
                "empirical_lower_tail_coverage": float((residual <= 0).mean()),
                "pinball_loss": (
                    None if protection is None
                    else float(np.maximum(protection * residual, (protection - 1) * residual).mean())
                ),
                "modeled_worker_hours": int(plan.sum()),
                "modeled_cost_dollars": int(plan.sum() * WAGE),
                "modeled_uncovered_worker_hours": int((actual_workers - plan).clip(min=0).sum()),
            })
    return all_stats


def run_source(key, path):
    demand, metadata = load_source(key, path)
    names = ["seasonal_naive", *default_models()]
    assert QUANTILE_HGB_MODEL in names
    positive = demand.iloc[:36 * HOURS_PER_WEEK]["demand_units"]
    threshold = np.quantile(positive[positive > 0], .90)
    frame_list = []
    for week in range(36, 52):
        start, end = week * HOURS_PER_WEEK, (week + 1) * HOURS_PER_WEEK
        started = perf_counter()
        prediction = compute_week(demand.iloc[:start], demand.iloc[start:end], names)
        frame_list.append(prediction.assign(week=week))
        print(f"{key} week {week + 1}/52 {perf_counter() - started:.2f}s", flush=True)
    predicted = pd.concat(frame_list, ignore_index=True)
    validation = predicted[predicted["week"].between(36, 39)]
    scores = mae_by_model(validation)
    winner = str(scores.index[0])
    calibration = predicted[predicted["week"].between(40, 43) & predicted["model_name"].eq(winner)]
    residual = calibration["actual"] - calibration["prediction"]
    adjustments = {
        "prediction_q80": float(np.quantile(residual, .80)),
        "prediction_q90": float(np.quantile(residual, .90)),
    }
    outputs = []
    choices = {}
    for week in range(44, 52):
        base = predicted[predicted["week"].eq(week)]
        prior = predicted[predicted["week"].eq(week - 1)]
        production_name = str(mae_by_model(prior.loc[prior["model_name"].isin(default_models())]).index[0])
        choices[str(week)] = production_name
        outputs.extend([base, selected_result(base, prior, production_name),
                        frozen_result(base, winner, adjustments)])
    final = pd.concat(outputs, ignore_index=True)
    metadata.update(
        validation_mae=scores.to_dict(),
        frozen_model=winner,
        frozen_residual_adjustment=adjustments,
        production_weekly_selection=choices,
        evaluation_begin=final["bucket_start"].min().isoformat(),
        evaluation_end=final["bucket_start"].max().isoformat(),
        metrics=metrics(final, threshold, POLICIES[key]["capacity"]),
    )
    durations = (predicted.groupby(["model_name", "week"])["wall_seconds"].first()
                 .groupby("model_name").agg(["sum", "median", "max"]))
    metadata["model_timing_seconds"] = durations.to_dict(orient="index")
    return metadata, final


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--seoul", required=True, type=Path)
    parser.add_argument("--retail", required=True, type=Path)
    parser.add_argument("--out", required=True, type=Path)
    arguments = parser.parse_args()
    arguments.out.mkdir(parents=True, exist_ok=True)
    root = Path(__file__).resolve().parents[1]
    protocol = root / "reports/edelman-research-and-impact/external-forecast-protocol.md"
    with protocol.open("rb") as stream:
        protocol_hash = file_digest(stream, "sha256").hexdigest()
    amendment = protocol.with_name("external-forecast-amendment.md")
    with amendment.open("rb") as stream:
        amendment_hash = file_digest(stream, "sha256").hexdigest()
    run = {
        "git_head": subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=root, text=True).strip(),
        "platform": platform.platform(),
        "python": platform.python_version(),
        "dependencies": {name: version(name) for name in ["numpy", "pandas", "scikit-learn", "statsmodels", "openpyxl"]},
        "threads": {name: os.environ[name] for name in ["OMP_NUM_THREADS", "OPENBLAS_NUM_THREADS"]},
        "protocol_sha256": protocol_hash,
        "amendment_sha256": amendment_hash,
        "sources": {},
    }
    started = perf_counter()
    for key in POLICIES:
        metadata, final = run_source(key, getattr(arguments, key))
        run["sources"][key] = metadata
        final.to_csv(arguments.out / f"{key}-evaluation.csv", index=False)
        (arguments.out / f"{key}-summary.json").write_text(
            json.dumps(metadata, indent=2, allow_nan=False) + "\n", encoding="utf-8",
        )
    run["elapsed_seconds"] = perf_counter() - started
    (arguments.out / "summary.json").write_text(json.dumps(run, indent=2, allow_nan=False) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
