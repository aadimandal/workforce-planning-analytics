"""Independently check the rolling date, shift, and budget ledgers."""
from __future__ import annotations

from copy import deepcopy
import json
from pathlib import Path
import sys

import pandas as pd
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from planning_engine.rolling import RollingConflict, compare_plans, replan
from planning_engine.workflow import make_plan
from staffing_optimizer import StaffingInfeasible


START = "2026-01-05"


def settings(hours="06:00-07:00", wage=10, **shift):
    return {
        "bucket_minutes": 30,
        "operating_hours": dict.fromkeys(map(str, range(7)), hours),
        "roles": [{"role_id": "server", "hourly_cost": wage, "maximum_headcount": 8}],
        "coverage_rules": [{"role_id": "server", "type": "ratio", "demand_units_per_worker": 1}],
        "shift_constraints": {"minimum_hours": 1, "maximum_hours": 1, "start_increment_minutes": 30, **shift},
    }


def demand(capacity, *, start=START, clock="06:00"):
    """Two identical half-hours per day and site, avoiding forecast assumptions."""
    rows = []
    for day, sites in enumerate(capacity):
        for location, heads in sites.items():
            for offset in (0, 30):
                stamp = pd.Timestamp(start) + pd.Timedelta(days=day) + pd.Timedelta(clock + ":00")
                rows.append((location, stamp + pd.Timedelta(minutes=offset), heads))
    return pd.DataFrame(rows, columns=["location_id", "bucket_start", "prediction"])


def stored(plan, forecast, config, *, start=START, days, location=None):
    return {
        "scope": {"start": start, "end": (pd.Timestamp(start) + pd.Timedelta(days=days - 1)).date().isoformat(),
                  "days": days, "location": location, "role": None},
        "forecast": json.loads(forecast.to_json(orient="records", date_format="iso")),
        "shifts": json.loads(plan["shifts"].to_json(orient="records", date_format="iso", double_precision=15)),
        "shortages": json.loads(plan["shortages"].to_json(orient="records", date_format="iso")),
        "config": deepcopy(config),
    }


def baseline(values, *, config=None, clock="06:00", start=START):
    config = config or settings()
    forecast = demand(values, start=start, clock=clock)
    plan, _ = make_plan(forecast, config, include_workbook=False)
    return stored(plan, forecast, config, start=start, days=len(values))


def site_days(values):
    return [{"shop": count} for count in values]


def test_multisite_protection_updates_shortages_with_exact_parent_shifts_and_cost_scope():
    parent = baseline([{"north": 1, "south": 1}, {"north": 1, "south": 1}])
    updated = demand([{"north": 3, "south": 1}, {"north": 2, "south": 1}, {"north": 3, "south": 1}])
    plan, evidence = replan(parent, updated, settings(), start=START, days=3, protected_days=1)
    assert plan["estimated_labor_cost"] == 90
    assert plan["paid_hours"] == 9
    assert evidence["protected_shortage_worker_intervals"] == 4
    assert evidence["protected_shift_rows"] == 2
    assert evidence["protected_dates"] == ["2026-01-05"]
    assert evidence["editable_dates"] == ["2026-01-06", "2026-01-07"]
    assert evidence["appended_dates"] == ["2026-01-07"]
    assert evidence["matched_dates"] == ["2026-01-05", "2026-01-06"]
    assert evidence["comparison"]["matched"]["previous"]["modeled_wages"] == 40
    assert evidence["comparison"]["matched"]["updated"]["modeled_wages"] == 50
    assert evidence["comparison"]["matched"]["delta"]["modeled_wages"] == 10
    assert evidence["comparison"]["matched"]["delta"]["shortage_worker_intervals"] == 4
    assert evidence["comparison"]["appended"]["modeled_wages"] == 40
    assert sum(row["wage_change"] for row in evidence["matched_wage_rows"]) == 10
    assert {row["operating_date"] for row in evidence["shift_changes"]} == {"2026-01-06", "2026-01-07"}
    assert [row["headcount"] for row in parent["shifts"]] == [1, 1, 1, 1]
    assert plan["shifts"].groupby(plan["shifts"].coverage_start.dt.date).headcount.sum().tolist() == [2, 3, 4]


def test_whole_locked_horizon_keeps_previous_rate_and_paid_minutes_across_midnight():
    policy = settings("00:00-01:00", minimum_hours=2, maximum_hours=2,
                      pre_shift_buffer_minutes=30, post_shift_buffer_minutes=30)
    parent = baseline(site_days([1]), config=policy, clock="00:00")
    updated_policy = deepcopy(policy)
    updated_policy["roles"][0]["hourly_cost"] = 25
    plan, evidence = replan(parent, demand(site_days([0]), clock="00:00"), updated_policy,
                            start=START, days=1, protected_days=1)
    assert plan["status"] == "FIXED_COMMITMENT_PLAN"
    assert plan["solver_status"] == "not_required"
    assert plan["estimated_labor_cost"] == 20
    assert plan["paid_hours"] == 2 and plan["active_hours"] == 1
    assert plan["shifts"].iloc[0].shift_start.isoformat() == "2026-01-04T23:30:00"
    assert evidence["comparison"]["matched"]["delta"]["modeled_wages"] == 0
    assert not evidence["shift_changes"]


def test_editable_reduction_is_allowed_while_locked_shortages_recompute_fixed_floors():
    old = settings()
    old["fixed_coverage_windows"] = [{"name": "all", "start": "06:00", "end": "07:00",
                                      "minimum_headcount": 1, "eligible_roles": ["server"]}]
    parent = baseline(site_days([1, 3]), config=old)
    revised = deepcopy(old)
    revised["fixed_coverage_windows"][0]["minimum_headcount"] = 2
    plan, evidence = replan(parent, demand(site_days([2, 0])), revised,
                            start=START, days=2, protected_days=1)
    assert plan["estimated_labor_cost"] == 30
    assert plan["fixed_shortage_slots"] == plan["ordinary_shortage_slots"] == 2
    assert plan["uncovered_worker_slots"] == evidence["protected_shortage_worker_intervals"] == 2
    assert evidence["comparison"]["matched"]["delta"]["modeled_wages"] == -10


def test_editable_calendar_changes_use_only_common_buckets_for_coverage_comparison():
    parent = baseline(site_days([1, 1]))
    policy = settings()
    policy["closed_dates"] = ["2026-01-06"]
    plan, evidence = replan(parent, demand(site_days([1])), policy, start=START, days=2, protected_days=1)
    assert plan["estimated_labor_cost"] == 10
    matched = evidence["comparison"]["matched"]
    assert matched["common_buckets"] == 2
    assert matched["previous_only_buckets"] == 2 and matched["updated_only_buckets"] == 0
    assert matched["delta"]["modeled_wages"] == -10
    assert matched["delta"]["forecast_units"] == 0


def test_parent_and_original_comparisons_after_consecutive_replans():
    parent = baseline(site_days([1] * 8))
    first_start = "2026-01-06"
    old_update = demand(site_days([1] * 3 + [2] * 6), start=first_start)
    first, _ = replan(parent, old_update, settings(), start=first_start, days=9, protected_days=3)
    next_parent = stored(first, old_update, settings(), start=first_start, days=9)
    next_start = "2026-01-12"
    new_update = demand(site_days([2, 3, 3, 3, 3, 3, 3, 3]), start=next_start)
    second, evidence = replan(next_parent, new_update, settings(), start=next_start, days=8, protected_days=1)
    final = stored(second, new_update, settings(), start=next_start, days=8)
    original = compare_plans(parent, final)
    assert evidence["matched_dates"] == ["2026-01-12", "2026-01-13", "2026-01-14"]
    assert original["matched_dates"] == ["2026-01-12"]
    assert original["comparison"]["matched"]["previous"]["modeled_wages"] == 10
    assert original["comparison"]["matched"]["updated"]["modeled_wages"] == 20
    assert original["comparison"]["appended"]["modeled_wages"] == 210
    assert evidence["comparison"]["appended"]["modeled_wages"] == 150
    assert len(original["elapsed_dates"]) == 7


@pytest.mark.parametrize("obstacle,code", [
    ("closed", "protected_calendar_conflict"),
    ("capacity", "staffing_cap_conflict"),
    ("paid-buffer", "shift_rule_conflict"),
    ("missing-bucket", "forecast_calendar_mismatch"),
    ("protect-appended", "protected_scope_conflict"),
])
def test_protected_or_misaligned_changes_are_blocked(obstacle, code):
    parent = baseline(site_days([1, 1]))
    policy = settings()
    updated = demand(site_days([1, 1]))
    kwargs = dict(start=START, days=2, protected_days=1)
    if obstacle == "closed":
        policy["closed_dates"] = [START]
        updated = updated[updated.bucket_start.dt.day == 6]
    elif obstacle == "capacity":
        policy["roles"][0]["maximum_headcount"] = 0
    elif obstacle == "paid-buffer":
        policy["shift_constraints"].update(pre_shift_buffer_minutes=30)
    elif obstacle == "missing-bucket":
        updated = updated.iloc[:-1]
    else:
        kwargs.update(days=3, protected_days=3)
    with pytest.raises(RollingConflict) as caught:
        replan(parent, updated, policy, **kwargs)
    assert caught.value.details["code"] == code


def test_optimal_prior_editable_pattern_can_be_retained():
    parent = baseline(site_days([1, 1]))
    optimized, evidence = replan(parent, demand(site_days([1, 1])), settings(),
                                 start=START, days=2, protected_days=1, prefer_existing=True)
    assert evidence["previous_editable_pattern_retained"]
    assert optimized["estimated_labor_cost"] == 20
    assert not evidence["shift_changes"]


def test_editable_staffing_cap_change_is_respected_without_reducing_protected_headcount():
    parent = baseline([{"north": 1, "south": 1}])
    policy = settings()
    policy["roles"][0]["maximum_headcount"] = 0
    updated = demand([{"north": 2, "south": 1}, {"north": 1, "south": 1}])
    plan, _ = replan(parent, updated, policy, start=START, days=2, protected_days=0)
    assert plan["estimated_labor_cost"] == 0
    assert plan["uncovered_worker_slots"] == 10


def test_change_preference_never_retains_a_hard_shortage_when_its_weight_is_zero():
    policy = settings(minimum_hours=.5, maximum_hours=.5)
    before = demand(site_days([1]))
    before.loc[1, "prediction"] = 0
    prior, _ = make_plan(before, policy, include_workbook=False)
    parent = stored(prior, before, policy, days=1)
    policy["roles"][0]["shortage_weight"] = 0
    after = demand(site_days([0]))
    after.loc[1, "prediction"] = 1
    plan, evidence = replan(parent, after, policy, start=START, days=1, protected_days=0,
                            prefer_existing=True, require_full_coverage=True)
    assert plan["uncovered_worker_slots"] == 0 and plan["estimated_labor_cost"] == 5
    assert plan["shifts"].iloc[0].coverage_start.isoformat() == "2026-01-05T06:30:00"
    assert not evidence["previous_editable_pattern_retained"]


def test_budget_includes_exact_protected_cost_and_authorized_shortages():
    policy = settings("06:00-06:30", wage=19.25, minimum_hours=.5, maximum_hours=.5)
    forecast = demand(site_days([1, 1])).iloc[::2]
    parent_plan, _ = make_plan(forecast, policy, include_workbook=False)
    parent = stored(parent_plan, forecast, policy, days=2)
    with pytest.raises(StaffingInfeasible) as out:
        replan(parent, forecast, policy, start=START, days=2, protected_days=1,
               budget_cents=962, require_full_coverage=False)
    assert out.value.details["code"] == "protected_budget"
    assert out.value.details["minimum_budget_cents"] == 963
    plan, evidence = replan(parent, forecast, policy, start=START, days=2, protected_days=1,
                            budget_cents=963, require_full_coverage=False)
    assert plan["estimated_labor_cost"] == 9.625
    assert plan["budget"]["total_wage_cent_minutes"] == 57_750
    assert plan["uncovered_worker_slots"] == 1
    assert evidence["protected_shortage_worker_intervals"] == 0


def test_hard_coverage_cannot_change_the_protected_headcount():
    parent = baseline(site_days([1, 1]))
    with pytest.raises(StaffingInfeasible) as out:
        replan(parent, demand(site_days([2, 1])), settings(), start=START, days=2, protected_days=1,
               budget_cents=4_000, require_full_coverage=True)
    assert out.value.details["code"] == "protected_coverage"
    assert out.value.details["protected_shortage_worker_intervals"] == 2


def test_strict_minimum_budget_includes_editable_coverage_after_priced_encumbrance():
    parent = baseline(site_days([1, 1]))
    with pytest.raises(StaffingInfeasible) as out:
        replan(parent, demand(site_days([1, 1])), settings(), start=START, days=2, protected_days=1,
               budget_cents=900, require_full_coverage=True)
    assert out.value.details["minimum_budget_cents"] == 2_000
