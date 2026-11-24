"""Four reproducible role-capacity cases that complement the coffee and restaurant demos.

Run from the repository root with python -m examples.benchmark_workforce_cases --out outputs/industry-cases.
The same seven held-out days score every policy. All observations are invented.
"""

from argparse import ArgumentParser
from dataclasses import asdict, dataclass
from math import ceil
from pathlib import Path
from time import perf_counter
import json
import sys

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from forecast_confidence import CONFIDENCE_LEVELS
from planning_engine.workflow import compare_planning_protection, run_planning_workflow


@dataclass(frozen=True)
class Case:
    id: str
    measure: str
    role: str
    wage: int
    capacity: int
    peaks: tuple[int, ...]
    weekend_delta: int
    seed: int
    limitation: str


CASES = (
    Case("retail", "completed transactions per half hour", "associate", 19, 8,
         (9, 12, 15, 20, 17, 12, 10, 8), 5, 32, "Served demand cannot identify missed sales or stockout effects."),
    Case("warehouse", "released order lines per half hour", "picker", 24, 17,
         (25, 34, 42, 49, 46, 36, 31, 27), -7, 83, "Capacity proxy without equipment sequencing, backlog deadlines or overnight work."),
    Case("call-center", "attempted inbound calls per half hour", "agent", 23, 10,
         (12, 17, 26, 31, 29, 21, 16, 10), -8, 81, "Demand-to-role ratio only. No routing, abandonment or service guarantee."),
    Case("appointments", "simultaneous attendees per half hour", "coach", 28, 6,
         (5, 8, 11, 17, 21, 18, 14, 9), 7, 19, "Anonymous roles without instructor skill, availability or room assignments."),
)

SETTINGS = dict(models=["seasonal_median"], folds=2, training_days=21, evaluation_horizon_days=7,
                metric="mae", forecast_days=7, confidence_label="Typical")


def inputs(case):
    random = np.random.default_rng(case.seed)
    start = pd.Timestamp("2026-01-05 08:00")
    history = pd.DataFrame([
        (case.id, start + pd.Timedelta(days=day, minutes=30 * bucket),
         max(0, peak + (case.weekend_delta if day % 7 >= 5 else 0)
             + int(random.integers(-3, 4)) + day // 14))
        for day in range(49) for bucket, peak in enumerate(case.peaks)
    ], columns=["location_id", "bucket_start", "demand_units"])
    # A duty lead is mandatory and earns a fixed rate. The demand-driven role has a cap.
    config = dict(
        bucket_minutes=30,
        operating_hours=dict.fromkeys(map(str, range(7)), "08:00-12:00"),
        roles=[dict(role_id=case.role, hourly_cost=case.wage, maximum_headcount=8),
               dict(role_id="lead", hourly_cost=30, maximum_headcount=1)],
        coverage_rules=[dict(role_id=case.role, type="ratio", demand_units_per_worker=case.capacity),
                        dict(role_id="lead", type="static", minimum_headcount=1)],
        shift_constraints=dict(minimum_hours=2, maximum_hours=4, start_increment_minutes=30),
        backtest_settings=SETTINGS.copy(),
    )
    return history.iloc[:336].copy(), history.iloc[336:].copy(), config


def evaluate(case, train, test, config):
    start = perf_counter()
    selection, run = run_planning_workflow(train, config, SETTINGS, lambda *_: None)
    _, scenarios = compare_planning_protection(train, config, selection, lambda *_: None)
    seconds = perf_counter() - start
    actuals = test.set_index("bucket_start")["demand_units"]
    expected = run["forecast"].set_index("bucket_start")["prediction"].reindex(actuals.index)
    prior_week = train.tail(len(test))["demand_units"].to_numpy()
    peak = actuals >= train["demand_units"].quantile(.75)
    if expected.isna().any():
        raise AssertionError("The model must forecast every open holdout interval.")
    errors = expected - actuals
    demand_people = np.ceil(actuals / case.capacity)
    constant = ceil(train["demand_units"].mean() / case.capacity)
    static_missing = int((demand_people - constant).clip(lower=0).sum())
    policies = [{"policy": "fixed historical mean", "modeled_wages": 28 * (constant * case.wage + 30),
                 "held_out_worker_intervals_missing": static_missing}]
    for level, scenario in scenarios.items():
        plan = scenario["plan"]
        if not plan["coverage"].loc[lambda rows: rows.role_id.eq("lead"), "scheduled_headcount"].eq(1).all():
            raise AssertionError("The benchmark compares policies that all meet lead coverage.")
        scheduled = plan["coverage"].loc[lambda rows: rows.role_id.eq(case.role)].set_index("bucket_start")["scheduled_headcount"]
        scheduled = scheduled.reindex(actuals.index)
        if scheduled.isna().any():
            raise AssertionError("Every held-out interval needs a staffing result.")
        missing = int((demand_people - scheduled).clip(lower=0).sum())
        shifts = plan["shifts"]
        independent_cost = sum(row.headcount * row.paid_hours * {case.role:case.wage, "lead":30}[row.role_id]
                               for row in shifts.itertuples(index=False))
        if not np.isclose(independent_cost, plan["estimated_labor_cost"]):
            raise AssertionError("Exported labor costs disagree with scheduled shifts.")
        risk_forecast = scenario["forecast"].set_index("bucket_start")["prediction"].reindex(actuals.index)
        error = actuals - risk_forecast
        quantile = CONFIDENCE_LEVELS[level]
        policies.append({
            "policy": level, "modeled_wages": round(float(independent_cost), 2),
            "held_out_worker_intervals_missing": missing,
            "nominal_protection": quantile,
            "empirical_coverage": round(float((error <= 0).mean()), 3),
            "pinball_loss": round(float(np.maximum(quantile * error, (quantile - 1) * error).mean()), 3),
        })
    return dict(
        case=case.id, training_intervals=len(train), holdout_intervals=len(test),
        holdout_days=7, model=selection["model_name"],
        holdout_mae=round(float(errors.abs().mean()), 3),
        previous_week_holdout_mae=round(float((actuals - prior_week).abs().mean()), 3),
        holdout_rmse=round(float(np.sqrt((errors ** 2).mean())), 3),
        holdout_wape=round(float(errors.abs().sum() / actuals.sum()), 4),
        holdout_bias=round(float(errors.mean()), 3),
        peak_intervals=int(peak.sum()), peak_mae=round(float(errors[peak].abs().mean()), 3),
        execution_seconds=round(seconds, 4), policies=policies,
    )


def main():
    args = ArgumentParser(description=__doc__)
    args.add_argument("--out", type=Path, required=True)
    folder = args.parse_args().out
    folder.mkdir(exist_ok=True, parents=True)
    results = []
    for case in CASES:
        train, test, config = inputs(case)
        destination = folder / case.id
        destination.mkdir(exist_ok=True)
        train.to_csv(destination / "training.csv", index=False)
        test.to_csv(destination / "holdout.csv", index=False)
        (destination / "business.json").write_text(json.dumps(config, indent=2), encoding="utf-8")
        (destination / "description.json").write_text(json.dumps(asdict(case), indent=2), encoding="utf-8")
        results.append(evaluate(case, train, test, config))
    report = json.dumps(results, indent=2)
    (folder / "benchmark.json").write_text(report, encoding="utf-8")
    print(report)


if __name__ == "__main__":
    main()
