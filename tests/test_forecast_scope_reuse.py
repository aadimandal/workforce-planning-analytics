"""Scoped results must reoptimize while preserving equivalent forecast evidence."""

from io import BytesIO
from unittest.mock import patch

from openpyxl import load_workbook
import pandas as pd
import pytest

from test_planning_engine_workflow import config, sample_demand

from backend import planning_runs as runs
from backend.persistence import LocalStore


def inputs(model="seasonal_median"):
    first_site = sample_demand()
    history = pd.concat([first_site, first_site.assign(location_id="site_b", demand_units=3)], ignore_index=True)
    settings = dict(models=[model], training_days=14, folds=1, evaluation_horizon_days=3,
                    forecast_days=2, confidence_label="Conservative")
    return history, config(), settings


@pytest.mark.parametrize("model", ["seasonal_median", "quantile_hist_gradient_boosting"])
def test_saved_forecast_narrows_after_reload_and_matches_fresh_solve(tmp_path, model):
    history, policy, settings = inputs(model)
    path = tmp_path / "reload.sqlite"
    db = LocalStore(path)
    with db.transaction() as connection:
        connection.execute("INSERT INTO workspaces VALUES(?,?,?)", ("owner", "Demo", "{}"))
    old_process = runs.BasicPlanning(runs.DurableRunStore(db))
    original = old_process.execute("owner", history, policy, settings, dataset_id="demo", revision=4)
    planner = runs.BasicPlanning(runs.DurableRunStore(LocalStore(path)))
    fresh = runs.BasicPlanning(runs.RunStore())
    expected = fresh.execute("owner", history, policy, settings, location="site_a")
    expected_cap = fresh.execute("owner", history, policy, settings, location="site_a", role="manager", role_cap=0)

    with (
        patch.object(runs, "forecast_scope", side_effect=AssertionError("Unexpected refit")),
        patch.object(runs, "make_plan", wraps=runs.make_plan) as solve,
    ):
        north = planner.execute("owner", history, policy, settings, dataset_id="demo", revision=4,
                                location="site_a", parent=original.id)
        capped = planner.execute("owner", history, policy, settings, dataset_id="demo", revision=4,
                                 location="site_a", role="manager", role_cap=0, parent=north.id)
        assert solve.call_count == 2

    for result, independent, parent in ((north, expected, original), (capped, expected_cap, north)):
        assert result.id != parent.id
        assert result.manifest["forecasting"]["reused_from_run_id"] == parent.id
        current, cold = result.result(), independent.result()
        for name in ("forecast", "forecast_diagnostics", "scorecard", "summary", "coverage", "shortages"):
            assert current[name] == cold[name]
        assert {row["location_id"] for row in current["forecast"]} == {"site_a"}
        workbook = load_workbook(BytesIO(result.workbook), data_only=True)
        cold_workbook = load_workbook(BytesIO(independent.workbook), data_only=True)
        assert list(workbook["Forecast data"].values) == list(cold_workbook["Forecast data"].values)
        assert dict(workbook["Summary"].values)["estimated_labor_cost"] == current["summary"]["estimated_labor_cost"]

    assert north.result()["summary"]["uncovered_worker_slots"] == 0
    assert capped.result()["summary"]["uncovered_worker_slots"] == 4


def test_reused_forecast_applies_new_demand_change_once():
    history, policy, settings = inputs()
    planner = runs.BasicPlanning(runs.RunStore())
    original = planner.execute("owner", history, policy, settings)
    expected = runs.BasicPlanning(runs.RunStore()).execute(
        "owner", history, policy, settings, location="site_a", demand_change_pct=50,
    )
    with patch.object(runs, "forecast_scope", side_effect=AssertionError("Unexpected refit")):
        changed = planner.execute("owner", history, policy, settings, location="site_a",
                                  demand_change_pct=50, parent=original.id)
    assert changed.result()["forecast"] == expected.result()["forecast"]
    assert changed.result()["summary"] == expected.result()["summary"]
    prior_demand = sum(row["prediction"] for row in original.result()["forecast"] if row["location_id"] == "site_a")
    assert changed.result()["summary"]["demand_units"] == pytest.approx(1.5 * prior_demand)


@pytest.mark.parametrize("change", [
    "owner", "dataset", "revision", "history", "configuration", "approval", "period",
    "protection", "parameters", "location", "wider_scope", "scaled_parent", "application_version", "runtime",
])
def test_forecast_refits_for_incompatible_source(change, monkeypatch):
    history, policy, settings = inputs("seasonal_ewma")
    planner = runs.BasicPlanning(runs.RunStore())
    approved = {"id": "approved", "forecast_days": 3}
    base = dict(owner="owner", demand=history, config=policy, settings=settings, dataset_id="demo",
                revision=4, planning_input=approved)
    parent_input, requested = dict(base), {**base, "location": "site_a"}
    if change == "owner":
        requested["owner"] = "other"
    elif change == "dataset":
        requested["dataset_id"] = "other"
    elif change == "revision":
        requested["revision"] = 5
    elif change == "history":
        requested["demand"] = history.assign(demand_units=history["demand_units"] + 1)
    elif change == "configuration":
        requested["config"] = {**policy, "closed_dates": ["2026-02-02"]}
    elif change == "approval":
        requested["planning_input"] = {**approved, "id": "new"}
    elif change == "period":
        requested["start"] = "2026-02-03"
    elif change == "protection":
        requested["confidence"] = "Typical"
    elif change == "parameters":
        requested["settings"] = {**settings, "model_parameters": {"seasonal_ewma": {"alpha": 0.8}}}
    elif change == "location":
        parent_input["location"] = "site_b"
    elif change == "wider_scope":
        parent_input["location"], requested["location"] = "site_a", None
        requested["role"], requested["role_cap"] = "manager", 0
    elif change == "scaled_parent":
        parent_input["demand_change_pct"] = 30

    parent = planner.execute(**parent_input)
    if change == "application_version":
        monkeypatch.setattr(runs, "APP_VERSION", "next")
    if change == "runtime":
        monkeypatch.setattr(runs, "FORECAST_RUNTIME", {**runs.FORECAST_RUNTIME, "scikit-learn": "next"})
    with patch.object(runs, "forecast_scope", wraps=runs.forecast_scope) as refit:
        result = planner.execute(**requested, parent=parent.id)
    assert refit.call_count == 1
    assert "reused_from_run_id" not in result.manifest["forecasting"]
