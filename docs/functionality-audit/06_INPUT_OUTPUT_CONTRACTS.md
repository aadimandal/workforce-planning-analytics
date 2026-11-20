# Input and output contracts

## Canonical demand

Required columns: `location_id` (non-null string), `bucket_start` (parseable local timestamp), `demand_units` (nonnegative numeric). Keys `(location_id,bucket_start)` are unique. Timestamp minute/second must align to the configured bucket. This is enforced by `forecast_baseline.validate_demand`.

## Raw upload

CSV/XLSX first sheet only. UI configuration identifies timestamp, optional time, optional location, optional quantity, parse format, and day-first setting. Invalid raw rows are dropped and counted; an empty usable result errors. Raw demand outside the configured calendar stops standardized-demand production.

## Joined-detail standardized-prep input

CSV only. Mapped columns must supply location, session ID, start/end, registration ID, attendance status, and event type. Times must parse and end after start; identity fields must be complete. See `prepare_standardized_demand.validate_config` and `prepare`.

## Forecast and plan structures

Forecast rows use `location_id,bucket_start,prediction,model_name`; confidence paths additionally carry point prediction, label, quantile, adjustment, and source. Requirements add `role_id,required_headcount,hourly_cost,shortage_weight,maximum_headcount`. Shifts provide coverage and paid start/end, paid hours, headcount, and estimated labor cost. Coverage records scheduled and shortage headcount.

## Files

`plan_staffing.build_plan` writes `role_requirements.csv`, `proposed_role_shifts.csv`, `coverage_by_role_bucket.csv`, `fixed_coverage_report.csv`, `staffing_schedule.xlsx`, and `plan_summary.json`. Candidate forecast CLI writes forecast/backtest CSVs and optional `model_selection.json`. Workbook sheets are weekly, with day/location schedule grids.

Compatibility requirement: preserve field names and anonymous role-slot interpretation for downstream consumers until a versioned replacement contract is agreed.
