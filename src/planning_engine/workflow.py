"""Reusable planning workflows for Streamlit now and an API worker later."""
from __future__ import annotations

import json
import tempfile
from collections.abc import Callable
from pathlib import Path

import pandas as pd

from coverage_rules import compile_fixed_coverage, compile_requirements, load_role_config
from forecast_candidates import default_models, rolling_backtest_models, score_forecast, select_best_model
from forecast_confidence import CONFIDENCE_LEVELS, apply_confidence
from planning_scenarios import scenario_summary
from schedule_workbook import write_schedule_workbook
from staffing_optimizer import ShiftConstraints, optimize

ProgressCallback = Callable[[int, str], None]


def solver_config(config: dict) -> dict:
    """Translate the manager-facing role table into the solver's role schema."""
    result = dict(config)
    definitions = config.get("role_definitions")
    if not isinstance(definitions, dict):
        return result
    roles, rules = [], []
    for definition in definitions.values():
        name = str(definition.get("name", "")).strip()
        if not name:
            continue
        roles.append({"role_id": name, "hourly_cost": definition.get("hourly_cost"),
                      "maximum_headcount": definition.get("maximum_headcount"),
                      "shortage_weight": definition.get("shortage_weight", 1)})
        rules.append({"role_id": name, "type": definition.get("rule_type", "static"),
                      "minimum_headcount": definition.get("minimum_headcount"),
                      "demand_units_per_worker": definition.get("demand_units_per_worker"),
                      "threshold": definition.get("threshold")})
    result["roles"], result["coverage_rules"] = roles, rules
    return result


def write_plan_workbook(forecast: pd.DataFrame, plan: dict) -> bytes:
    """Create the manager workbook after a plan has already been solved."""
    with tempfile.TemporaryDirectory() as temp:
        workbook_path = Path(temp) / "staffing_schedule.xlsx"
        write_schedule_workbook(workbook_path, forecast, plan["coverage"], plan["shifts"])
        return workbook_path.read_bytes()


def make_plan(forecast: pd.DataFrame, config: dict, progress: ProgressCallback | None = None,
              include_workbook: bool = True, *, budget_cents: int | None = None,
              require_full_coverage: bool | None = None,
              committed_wage_cent_minutes: int = 0) -> tuple[dict, bytes | None]:
    """Turn a demand forecast into a role-level plan and optional workbook."""
    config = solver_config(config)
    with tempfile.TemporaryDirectory() as temp:
        if progress:
            progress(10, "Preparing staffing requirements")
        config_path = Path(temp) / "config.json"
        config_path.write_text(json.dumps(config), encoding="utf-8")
        roles, rules = load_role_config(config_path)
        requirements = compile_requirements(forecast, roles, rules, config.get("location_overrides"),
                                            fixed_windows=config.get("fixed_coverage_windows", []))
        fixed_coverage = compile_fixed_coverage(forecast, config.get("fixed_coverage_windows", []), roles,
                                                bucket_minutes=int(config["bucket_minutes"]))
        if progress:
            progress(40, "Solving the staffing plan")
        shift = config.get("shift_constraints", {})
        plan = optimize(requirements, ShiftConstraints(
            bucket_minutes=int(config["bucket_minutes"]), minimum_hours=float(shift.get("minimum_hours", 2)),
            maximum_hours=float(shift.get("maximum_hours", 8)), start_increment_minutes=int(shift.get("start_increment_minutes", config["bucket_minutes"])),
            pre_shift_buffer_minutes=int(shift.get("pre_shift_buffer_minutes", 0)), post_shift_buffer_minutes=int(shift.get("post_shift_buffer_minutes", 0)),
        ), fixed_coverage, budget_cents=budget_cents, require_full_coverage=require_full_coverage,
            committed_wage_cent_minutes=committed_wage_cent_minutes)
        if not include_workbook:
            if progress:
                progress(100, "Staffing plan ready")
            return plan, None
        if progress:
            progress(85, "Writing the Excel schedule")
        workbook = write_plan_workbook(forecast, plan)
        if progress:
            progress(100, "Staffing plan ready")
        return plan, workbook


def run_planning_workflow(demand: pd.DataFrame, config: dict, settings: dict,
                          progress: ProgressCallback, *, budget_cents: int | None = None,
                          require_full_coverage: bool | None = None) -> tuple[dict, dict]:
    """Backtest, select, forecast, and solve one saved planning configuration."""
    def show_backtest_progress(completed, total, model_name, fold, fold_total):
        progress(5 + int(60 * completed / total), f"Evaluating {model_name} — period {fold} of {fold_total}")

    saved = config.get("backtest_settings", {})
    models = settings.get("models", saved.get("models", default_models()))
    parameters = settings.get("model_parameters", saved.get("model_parameters", {}))
    predictions, scorecard = rolling_backtest_models(
        demand, models, int(settings["evaluation_horizon_days"]),
        int(settings["folds"]), int(settings["training_days"]), show_backtest_progress, model_parameters=parameters,
    )
    progress(67, "Selecting the best model")
    selection = {"model_name": select_best_model(scorecard, settings["metric"]), "metric": settings["metric"],
                 "scorecard": scorecard, "predictions": predictions,
                 "model_parameters": parameters,
                 "horizon_days": int(settings["forecast_days"]),
                 "confidence_label": settings["confidence_label"]}
    progress(72, "Creating the selected forecast")
    forecast = score_forecast(demand, config, selection["model_name"], selection["horizon_days"],
                              model_parameters=selection.get("model_parameters"))
    progress(78, "Applying the planning confidence")
    forecast = apply_confidence(forecast, predictions, selection["model_name"], selection["confidence_label"])

    def show_plan_progress(percent, label):
        progress(78 + int(percent * 0.22), label)

    plan, workbook = make_plan(forecast, config, show_plan_progress, budget_cents=budget_cents,
                               require_full_coverage=require_full_coverage)
    return selection, {"forecast": forecast, "plan": plan, "workbook": workbook}


def compare_planning_protection(demand: pd.DataFrame, config: dict, selection: dict,
                                progress: ProgressCallback) -> tuple[pd.DataFrame, dict]:
    """Solve the selected model at q50, q80, and q90 without duplicate exports."""
    progress(3, "Creating forecast scenarios")
    base_forecast = score_forecast(demand, config, selection["model_name"], selection["horizon_days"],
                              model_parameters=selection.get("model_parameters"))
    scenarios, summaries = {}, []
    labels = list(CONFIDENCE_LEVELS)
    for index, label in enumerate(labels):
        forecast = apply_confidence(base_forecast, selection["predictions"], selection["model_name"], label)

        def show_plan_progress(percent, detail, scenario_index=index, scenario_label=label):
            completed = scenario_index * 100 + percent
            progress(5 + int(94 * completed / (len(labels) * 100)), f"{scenario_label}: {detail}")

        plan, _ = make_plan(forecast, config, show_plan_progress, include_workbook=False)
        scenarios[label] = {"forecast": forecast, "plan": plan}
        summaries.append(scenario_summary(label, forecast, plan))
    progress(100, "Protection comparison ready")
    return pd.DataFrame(summaries), scenarios
