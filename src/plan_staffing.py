#!/usr/bin/env python3
"""Compile forecast demand into a two-stage role-level staffing plan."""
from __future__ import annotations

import argparse
import json
from pathlib import Path

import pandas as pd

from coverage_rules import compile_fixed_coverage, compile_requirements, load_role_config
from staffing_optimizer import ShiftConstraints, optimize
from schedule_workbook import write_schedule_workbook


def build_plan(forecast_path: Path, config_path: Path, out_dir: Path) -> dict:
    config = json.loads(config_path.read_text(encoding="utf-8"))
    forecast = pd.read_csv(forecast_path)
    roles, rules = load_role_config(config_path)
    requirements = compile_requirements(forecast, roles, rules, config.get("location_overrides"),
                                        fixed_windows=config.get("fixed_coverage_windows", []))
    fixed_coverage = compile_fixed_coverage(forecast, config.get("fixed_coverage_windows", []), roles,
                                            bucket_minutes=int(config["bucket_minutes"]))
    shift = config.get("shift_constraints", {})
    result = optimize(requirements, ShiftConstraints(
        bucket_minutes=int(config["bucket_minutes"]),
        minimum_hours=float(shift.get("minimum_hours", 2.0)),
        maximum_hours=float(shift.get("maximum_hours", 8.0)),
        start_increment_minutes=int(shift.get("start_increment_minutes", config["bucket_minutes"])),
        pre_shift_buffer_minutes=int(shift.get("pre_shift_buffer_minutes", 0)),
        post_shift_buffer_minutes=int(shift.get("post_shift_buffer_minutes", 0)),
    ), fixed_coverage)
    out_dir.mkdir(parents=True, exist_ok=True)
    requirements.to_csv(out_dir / "role_requirements.csv", index=False)
    result["shifts"].to_csv(out_dir / "proposed_role_shifts.csv", index=False)
    result["coverage"].to_csv(out_dir / "coverage_by_role_bucket.csv", index=False)
    result["fixed_coverage"].to_csv(out_dir / "fixed_coverage_report.csv", index=False)
    result["shortages"].to_csv(out_dir / "shortages_by_bucket.csv", index=False)
    write_schedule_workbook(out_dir / "staffing_schedule.xlsx", forecast, result["coverage"], result["shifts"])
    summary = {key: result[key] for key in (
        "status", "solver_status", "coverage_status", "weighted_shortage", "estimated_labor_cost",
        "paid_hours", "active_hours", "ordinary_shortage_slots", "fixed_shortage_slots", "uncovered_worker_slots",
    )}
    summary["plan_type"] = "ROLE_LEVEL_CAPACITY_PLAN"
    (out_dir / "plan_summary.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
    return summary


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--forecast", required=True, type=Path, help="CSV with location_id, bucket_start, prediction")
    parser.add_argument("--config", required=True, type=Path, help="Business JSON configuration")
    parser.add_argument("--out", required=True, type=Path, help="Output directory")
    args = parser.parse_args()
    summary = build_plan(args.forecast, args.config, args.out)
    print(f"Wrote {summary['plan_type']} to {args.out.resolve()} ({summary['status']})")


if __name__ == "__main__":
    main()
