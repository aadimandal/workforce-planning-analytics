"""Synthetic regressions for coverage floors, costs, and solver evidence."""
import sys
from pathlib import Path

import pandas as pd
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from planning_engine.workflow import make_plan
from planning_scenarios import scenario_summary
from staffing_optimizer import ShiftConstraints, optimize


def counterexample(cap=None):
    return {
        "bucket_minutes": 60,
        "roles": [{"role_id": "Senior", "hourly_cost": 30, "maximum_headcount": cap},
                  {"role_id": "Associate", "hourly_cost": 10, "maximum_headcount": cap}],
        "coverage_rules": [{"role_id": "Senior", "type": "static", "minimum_headcount": 0}],
        "fixed_coverage_windows": [{"name": "Open", "start": "09:00", "end": "11:00",
                                    "eligible_roles": ["Senior", "Associate"], "minimum_headcount": 1}],
        "shift_constraints": {"minimum_hours": 1, "maximum_hours": 1},
    }


def forecast():
    return pd.DataFrame({"location_id": "Site", "bucket_start": pd.date_range("2026-01-05 09:00", periods=2, freq="h"),
                         "prediction": 0.0, "confidence_source": "synthetic"})


def test_fixed_only_associate_is_eligible_without_dummy_rule():
    plan, _ = make_plan(forecast(), counterexample(), include_workbook=False)
    assert plan["estimated_labor_cost"] == 20
    assert set(plan["shifts"].role_id) == {"Associate"}


def test_fixed_only_shortage_reaches_scenario_and_plan_ledger():
    plan, _ = make_plan(forecast(), counterexample(cap=0), include_workbook=False)
    summary = scenario_summary("Typical", forecast(), plan)
    assert plan["weighted_shortage"] == 2
    assert summary["Uncovered worker-slots"] == 2
    assert plan["fixed_coverage"].shortage_headcount.tolist() == [1, 1]
    assert plan["coverage_status"] == "soft_shortage"
    assert plan["solver_status"] == "optimal"
    assert plan["ordinary_shortage_slots"] == 0
    assert plan["fixed_shortage_slots"] == plan["uncovered_worker_slots"] == 2


def test_window_only_policy_can_plan_a_shift_over_its_whole_day():
    config = counterexample()
    config["coverage_rules"] = []
    config["shift_constraints"] = {"minimum_hours": 2, "maximum_hours": 2}
    config["fixed_coverage_windows"][0]["start"] = "10:00"
    plan, _ = make_plan(forecast(), config, include_workbook=False)
    assert plan["estimated_labor_cost"] == 20
    assert plan["fixed_coverage"].scheduled_headcount.tolist() == [1]


def ordinary():
    return forecast().assign(role_id="Senior", required_headcount=1, maximum_headcount=3,
                             hourly_cost=10.0, shortage_weight=1.0)


def test_bucket_specific_caps_dont_restrict_other_shifts():
    req = ordinary().assign(required_headcount=[1, 3], maximum_headcount=[1, 3])
    plan = optimize(req, ShiftConstraints(60, 1, 1, 60))
    assert plan["coverage"].scheduled_headcount.tolist() == [1, 3]


def test_small_weights_preserve_lexicographic_priority():
    req = ordinary().assign(shortage_weight=5e-7)
    plan = optimize(req, ShiftConstraints(60, 1, 1, 60))
    assert plan["coverage"].shortage_headcount.sum() == 0
    assert plan["weighted_shortage"] == 0
    assert plan["shifts"].estimated_labor_cost.sum() == 20


def test_shared_and_disjoint_shortages_count_physical_workers_once():
    # One additional A would cover the A minimum and the AB window. One B
    # would cover the residual AB floor and BC. A separate D is still needed.
    req = pd.concat([ordinary().iloc[:1].assign(role_id=role, maximum_headcount=0,
                                               required_headcount=int(role == "A"))
                     for role in "ABCD"], ignore_index=True)
    fixed = pd.DataFrame({"location_id": "Site", "bucket_start": req.bucket_start[0],
                          "window_id": ["ab", "bc", "d"], "eligible_roles": [list("AB"), list("BC"), ["D"]],
                          "minimum_headcount": [2, 1, 1]})
    plan = optimize(req, ShiftConstraints(60, 1, 1, 60), fixed)
    assert plan["weighted_shortage"] == 5
    assert plan["ordinary_shortage_slots"] == 1
    assert plan["fixed_shortage_slots"] == 4
    assert plan["uncovered_worker_slots"] == 3
    assert plan["shortages"].uncovered_worker_slots.tolist() == [3]


@pytest.mark.parametrize("changes", [
    {"hourly_cost": [10, 11]}, {"maximum_headcount": ["bad", 1]},
    {"hourly_cost": float("inf")}, {"bucket_start": pd.to_datetime(["2026-01-05 09:00:00.001", "2026-01-05 10:00:00.000"])},
])
def test_invalid_grid_wage_or_capacity_cannot_be_silently_reinterpreted(changes):
    with pytest.raises(ValueError):
        optimize(ordinary().assign(**changes), ShiftConstraints(60, 1, 1, 60))


def test_zero_arrivals_can_choose_zero_servers_when_policy_permits():
    from datetime import date
    from planning_engine.operational_inference import queue_requirements
    from planning_engine.period_config import Configuration, validate_config
    from planning_engine.period_plan import resolve

    assumptions = {"service_seconds": 10, "replications": 1, "active_servers": 0}
    station = {"name": "Phones", "measure": "calls", "role": "operator", "assumptions": assumptions}
    config = {"version": 1, "bucket_minutes": 60, "roles": {"operator": {"hourly_cost": 20}},
              "measures": {"calls": {"unit": "calls", "operation": "count_rows"}},
              "period_types": {"open": {"name": "Open", "policy": {"stations": {"phones": station}}}},
              "locations": {"Site": {"schedule": [{"id": "open", "period_type": "open", "start": "09:00",
                                                   "end": "11:00", "weekdays": [0]}]}}}
    for permitted, expected in ((None, 0), ([1, 2], 1), ([0, 2], 0)):
        if permitted is not None:
            assumptions["server_candidates"] = permitted
        policy = validate_config(Configuration.model_validate(config))
        period, = resolve(policy, date(2026, 1, 5), date(2026, 1, 5))[0]
        values = pd.DataFrame({"period_id": period.id, "measure_id": "calls",
                               "bucket_start": period.buckets(policy), "prediction": 0})
        reports, floors = queue_requirements(policy, [period], values)
        report, = reports.values()
        assert report["capacities"][0]["target_met"]
        assert report["recommended_capacity"] == floors[period.id]["operator"]["minimum"] == expected


@pytest.mark.parametrize("field,value", [("minimum_headcount", 1.5), ("minimum_headcount", -0.5)])
def test_fractional_headcounts_are_rejected_before_rounding(field, value):
    cfg = counterexample()
    cfg["coverage_rules"][0][field] = value
    with pytest.raises(ValueError):
        make_plan(forecast(), cfg, include_workbook=False)


def test_tiny_wage_difference_selects_cheapest_eligible_role():
    cfg = counterexample()
    cfg["roles"][0]["hourly_cost"] = 0.000000051
    cfg["roles"][1]["hourly_cost"] = 0.000000049
    plan, _ = make_plan(forecast(), cfg, include_workbook=False)
    assert plan["estimated_labor_cost"] == pytest.approx(0.000000098, abs=1e-14)


def test_positive_small_weight_cannot_be_spent_on_cost_after_an_unavoidable_gap():
    data = ordinary().assign(required_headcount=[1, 1], maximum_headcount=[0, 1],
                             shortage_weight=[1, 5e-7])
    plan = optimize(data, ShiftConstraints(60, 1, 1, 60))
    assert plan["weighted_shortage"] == 1
    assert plan["coverage"].shortage_headcount.tolist() == [1, 0]


def test_zero_weight_keeps_real_shortages_visible():
    plan = optimize(ordinary().assign(shortage_weight=0), ShiftConstraints(60, 1, 1, 60))
    assert plan["weighted_shortage"] == plan["estimated_labor_cost"] == 0
    assert plan["coverage_status"] == "soft_shortage"
    assert plan["uncovered_worker_slots"] == 2


def test_streamlit_grids_use_active_shift_times_and_physical_shortages():
    from streamlit.testing.v1 import AppTest

    source = forecast().assign(bucket_start=pd.date_range("2026-01-05", periods=2, freq="30min"), prediction=[1, 0])
    cfg = counterexample(cap=1)
    cfg["bucket_minutes"] = 30
    cfg["shift_constraints"] = {"minimum_hours": 1, "maximum_hours": 1, "pre_shift_buffer_minutes": 30}
    cfg["roles"][1]["maximum_headcount"] = 0
    cfg["coverage_rules"] = [{"role_id": "Senior", "type": "ratio", "demand_units_per_worker": 1}]
    cfg["fixed_coverage_windows"] = [{"name": "Desk", "start": "00:00", "end": "01:00",
                                      "minimum_headcount": 1, "eligible_roles": ["Associate"]}]
    plan, workbook = make_plan(source, cfg)
    app = AppTest.from_file(str(Path(__file__).resolve().parents[1] / "app.py")).run()
    app.session_state["run"] = {"forecast": source, "plan": plan, "workbook": workbook}
    next(radio for radio in app.radio if radio.label == "App pages").set_value("Staffing plan").run()
    assert not app.exception
    grid = app.dataframe[0].value
    assert grid["Senior 1"].tolist() == ["Senior", ""]
    assert grid["Uncovered worker-slots"].tolist() == [1, 1]
    assert grid["Ordinary shortage"].tolist() == [0, 0]
    assert next(metric.value for metric in app.metric if metric.label == "Uncovered worker-slots") == "2"


def test_sub_bucket_fixed_window_cannot_vanish_between_grid_points():
    cfg = counterexample()
    cfg["fixed_coverage_windows"][0].update(start="09:05", end="09:25")
    with pytest.raises(ValueError, match="align"):
        make_plan(forecast(), cfg, include_workbook=False)
