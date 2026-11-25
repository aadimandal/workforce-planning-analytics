"""Compare static and protected rolling decisions on six illustrative role-capacity cases.

Run locally with python -m examples.benchmark_rolling_revisions --out /tmp/rolling-example.json.
Each case freezes two decision snapshots and separate actuals. No historical fit,
generalization claim, industry-specific service guarantee, or commercial data is used.
"""
from __future__ import annotations

from argparse import ArgumentParser
from dataclasses import dataclass
from fractions import Fraction
from math import ceil
from pathlib import Path
from time import perf_counter
import json
import sys

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from planning_engine.rolling import replan
from planning_engine.workflow import make_plan


START = pd.Timestamp("2026-02-02")


@dataclass(frozen=True)
class Scenario:
    industry: str
    role: str
    units_per_worker: int
    hourly_wage: int
    parent_capacity_signal: tuple[int, ...]
    revised_capacity_signal: tuple[int, ...]
    actual_capacity_demand: tuple[int, ...]
    protected_days: int


CASES = (
    Scenario("coffee shop", "barista", 5, 19, (1, 1, 2), (3, 2, 2, 1), (3, 2, 2), 1),
    Scenario("restaurant", "food preparation", 8, 22, (2, 2, 2), (2, 1, 1), (2, 2, 2), 1),
    Scenario("retail", "associate", 8, 19, (1, 1, 1), (1, 3, 1), (1, 1, 1), 1),
    Scenario("warehouse", "picker", 17, 24, (2,) * 28, (2,) * 21 + (3,) * 9, (2,) * 21 + (3,) * 7, 7),
    Scenario("call center", "agent", 10, 23, (2, 2, 1, 2), (2, 1, 2, 3), (2, 1, 2, 3), 2),
    Scenario("appointments", "coach", 6, 28, (3, 2, 2), (2, 2, 2), (2, 2, 2), 0),
)


def forecast(scenario, target):
    return pd.DataFrame([
        (scenario.industry, START + pd.Timedelta(days=day, minutes=540 + 30 * half), value * scenario.units_per_worker)
        for day, value in enumerate(target) for half in range(2)
    ], columns=["location_id", "bucket_start", "prediction"])


def business(scenario):
    return dict(
        bucket_minutes=30,
        operating_hours=dict.fromkeys(map(str, range(7)), "09:00-10:00"),
        roles=[dict(role_id=scenario.role, hourly_cost=scenario.hourly_wage, maximum_headcount=8)],
        coverage_rules=[dict(role_id=scenario.role, type="ratio", demand_units_per_worker=scenario.units_per_worker)],
        shift_constraints=dict(minimum_hours=1, maximum_hours=1, start_increment_minutes=30),
    )


def evaluate(plan, actuals, scenario):
    """Rescore from assigned shifts and realized demand, independently of coverage outputs."""
    shifts = plan["shifts"]
    matched = []
    end = START + pd.Timedelta(days=len(scenario.actual_capacity_demand))
    for shift in shifts.itertuples(index=False):
        if shift.coverage_start >= end:
            continue
        assert shift.location_id == scenario.industry and shift.role_id == scenario.role
        assert (shift.coverage_end - shift.coverage_start).total_seconds() == 3600
        assert int(shift.headcount) == shift.headcount and 0 <= shift.headcount <= 8
        matched.append(shift)
    wages = sum((scenario.hourly_wage * int(shift.headcount)
                 * Fraction(int((shift.shift_end - shift.shift_start).total_seconds()), 3600) for shift in matched), Fraction())
    deficits = []
    for row in actuals.itertuples(index=False):
        scheduled = sum(int(shift.headcount) for shift in matched if shift.coverage_start <= row.bucket_start < shift.coverage_end)
        required = ceil(row.prediction / scenario.units_per_worker)
        deficits.append(max(0, required - scheduled))
    return dict(modeled_matched_wages=float(wages), actual_shortage_worker_intervals=sum(deficits),
                fully_covered_intervals=sum(value == 0 for value in deficits))


def compare(scenario):
    policy = business(scenario)
    before = forecast(scenario, scenario.parent_capacity_signal)
    after = forecast(scenario, scenario.revised_capacity_signal)
    actuals = forecast(scenario, scenario.actual_capacity_demand)
    before_days, after_days = len(before) // 2, len(after) // 2
    assert before_days == len(actuals) // 2 and before_days <= after_days
    started = perf_counter()
    original, _ = make_plan(before, policy, include_workbook=False)
    initial_seconds = perf_counter() - started
    parent = {
        "scope": {"start": START.date().isoformat(), "end": (START + pd.Timedelta(days=before_days - 1)).date().isoformat(),
                  "days": before_days, "location": scenario.industry, "role": None},
        "config": policy, "forecast": before, "shifts": original["shifts"], "shortages": original["shortages"],
    }
    started = perf_counter()
    revised, evidence = replan(parent, after, policy, start=START, days=after_days, protected_days=scenario.protected_days)
    revision_seconds = perf_counter() - started

    static_result = evaluate(original, actuals, scenario)
    rolling_result = evaluate(revised, actuals, scenario)
    # These simple 1-hour windows have one eligible shift pattern, so the
    # optimal headcount is independently known in every editable block.
    old_heads = scenario.parent_capacity_signal
    new_heads = old_heads[:scenario.protected_days] + scenario.revised_capacity_signal[scenario.protected_days:]
    for counts, metrics in ((old_heads, static_result), (new_heads[:before_days], rolling_result)):
        assert metrics["modeled_matched_wages"] == sum(counts) * scenario.hourly_wage
        assert metrics["actual_shortage_worker_intervals"] == 2 * sum(
            max(0, expected - selected) for expected, selected in zip(scenario.actual_capacity_demand, counts)
        )
    protected, updated = evidence["comparison"]["matched"]["previous"], evidence["comparison"]["matched"]["updated"]
    assert (protected["modeled_wages"], updated["modeled_wages"]) == (
        static_result["modeled_matched_wages"], rolling_result["modeled_matched_wages"],
    )
    return dict(
        industry=scenario.industry, role=scenario.role, units_per_worker_per_half_hour=scenario.units_per_worker,
        hourly_wage=scenario.hourly_wage, matched_days=before_days, updated_days=after_days,
        protected_days=scenario.protected_days, actual_intervals=len(actuals),
        static_forecast_worker_signal=old_heads, updated_forecast_worker_signal=scenario.revised_capacity_signal,
        realized_worker_signal=scenario.actual_capacity_demand, static=static_result, rolling=rolling_result,
        appended_wages=evidence["comparison"]["appended"]["modeled_wages"],
        protected_forecast_shortage_worker_intervals=evidence["protected_shortage_worker_intervals"],
        comparisons_include_appended_periods=False,
        initial_solve_seconds=round(initial_seconds, 4), revision_seconds=round(revision_seconds, 4),
    )


def main():
    cli = ArgumentParser(description=__doc__)
    cli.add_argument("--out", type=Path, required=True)
    options = cli.parse_args()
    result = {
        "description": "Illustrative retrospective stress tests with separately authored decision snapshots and actuals.",
        "purpose": "Worker-interval shortages are rescored on the same realized dates. Appended wages are separate.",
        "cases": [compare(case) for case in CASES],
    }
    options.out.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
