# Computational engine

## Demand and calendar

`demand_builder.build_demand` parses selected local timestamps, counts rows or sums a quantity, floors to the selected bucket, and constructs every open location/time bucket from observed minimum through maximum date. Missing observed buckets become zero demand. Observed demand outside that calendar returns an issue report rather than a plan.

`prepare_standardized_demand.prepare` is a separate CLI path for an already joined detail export. It validates mapped source columns, filters attendance statuses/event types, de-duplicates `(location_id, session_id, registration_id)`, expands sessions across overlapping buckets, and writes canonical demand/open-calendar/QA outputs.

## Forecasting

`forecast_candidates.MODELS` exposes five candidates. All selection backtests use identical chronological folds. `select_best_model` chooses the lowest MAE or WAPE, resolving ties lexicographically by model name. Forecasts only include future open buckets created by `build_future_calendar`.

`apply_confidence` replaces the point forecast with a direct model quantile for quantile HGB when available. Other models add the selected empirical residual quantile from their backtest. It clips predictions at zero and records source, quantile, adjustment, and label.

## Coverage

`compile_requirements` produces role/location/bucket rows. Static rules emit a constant count, ratio rules use `ceil(prediction / demand_units_per_worker)`, and threshold rules emit `minimum_headcount` at/above the threshold. Multiple rules for a role/bucket reduce to the maximum. `compile_fixed_coverage` separately creates eligible-role fixed-window requirements.

## Optimization

`staffing_optimizer.optimize` enumerates within-day, contiguous candidate shifts for each role/location. A shift covers core coverage buckets only; pre/post buffers add paid time but not coverage.

The MILP has integer candidate-shift quantities plus shortage variables. Stage 1 minimizes weighted shortages for normal role requirements and unit-weight shortages for fixed windows. Stage 2 constrains shortage to the Stage-1 optimum plus `1e-6`, then minimizes candidate paid-hours × configured role cost. Candidate quantities are bounded by per-role/location peak requirement/fixed-window need and configured maximum headcount. Solver failure raises `RuntimeError`; no candidates return `NO_FEASIBLE_SHIFTS` with shortages.

## Explicit non-features

No named-worker variables, staff availability, break rules, overtime, travel, skill matching, maximum consecutive days, or payroll-rule calculations are in this formulation. Do not migrate them as hidden functionality.

## Orchestration

`run_planning_workflow` performs backtest, selection, forecast, confidence adjustment, plan creation, and workbook production. `compare_planning_protection` repeats forecast/plan creation for all three confidence labels without generating duplicate workbooks.
