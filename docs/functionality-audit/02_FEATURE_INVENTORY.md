# Feature inventory

Evidence status: **T** = directly covered by named tests; **S** = source-supported, not separately executed; **U** = uncertain/partial. UI means Streamlit `app.py`; CLI means a Python module `main()`.

| ID | Category | Capability and purpose | Access / entry point | Inputs, outputs, and evidence | Status / migration requirement |
|---|---|---|---|---|---|
| DATA-01 | Input | Read CSV or first XLSX worksheet | UI/`tabular_input.read_uploaded_table` | bytes + filename -> DataFrame; rejects other suffixes | T; preserve |
| DATA-02 | Input | Canonical demand validation | UI/CLI/`forecast_baseline.validate_demand` | requires `location_id,bucket_start,demand_units`; rejects missing, negative, duplicate, misaligned values | T; preserve exactly |
| DATA-03 | Input | Raw timestamp format detection | UI/`demand_builder.detect_datetime_format` | samples 100 values; flags ambiguous slash dates | T; preserve |
| DATA-04 | Input | Separate date/time support | UI/`combine_date_and_time` | removes Excel midnight suffix before concatenating | T; preserve |
| DATA-05 | Data | Raw export to dense demand calendar | UI/`build_demand` | counts rows or sums quantity; returns demand, issues, invalid-row count | T; preserve |
| DATA-06 | Data | Outside-hours blocking during raw preparation | UI/`build_demand` | returns issues instead of a usable demand table when observed demand is outside calendar | T; preserve |
| DATA-07 | Data | Joined-detail standardized demand preparation | CLI/`prepare_standardized_demand.prepare` | CSV detail + mapping config -> canonical demand, open calendar, QA artifacts | T; preserve |
| DATA-08 | Data | Synthetic two-site demand generation | CLI/`generate_synthetic_demand.generate_demand` | start date/weeks/seed -> canonical 30-minute demand | T; optional demo |
| CAL-01 | Calendar | Shared/override operating hours | UI/`planning_calendar.staffed_window` | weekday `HH:MM-HH:MM`, optional location override | S; preserve |
| CAL-02 | Calendar | Weekday/date/range closures and special hours | UI/`is_closed_date` | special hours override closures | T via forecast-calendar test; preserve |
| CAL-03 | Calendar | Future open-bucket calendar | UI/CLI/`forecast_candidates.build_future_calendar` | observed locations + future days/start date -> open buckets | T; preserve |
| FCST-01 | Forecast | Seasonal weekday/time median baseline | UI/CLI/`seasonal_median_forecast` | same location/weekday/clock; location then global fallback | T; preserve |
| FCST-02 | Forecast | Seasonal EWMA candidate | UI/CLI/`seasonal_ewma_forecast` | recency-weighted same slot history | T; preserve |
| FCST-03 | Forecast | Holt-Winters candidate | UI/CLI/`holt_winters_forecast` | optional statsmodels path; fallback behavior in source | S; preserve |
| FCST-04 | Forecast | Point histogram gradient boosting candidate | UI/CLI/`hgb_forecast` | calendar/lags; scikit-learn dependency | S; preserve |
| FCST-05 | Forecast | Direct q50/q80/q90 histogram gradient boosting | UI/CLI/`quantile_hgb_forecast` | recursive q50 lag feed; quantile monotonicity enforced | T calibration reporting; preserve |
| FCST-06 | Forecast | Rolling-origin candidate evaluation | UI/CLI/`rolling_backtest_models` | shared chronological folds; MAE, WAPE, predictions | T; preserve |
| FCST-07 | Forecast | Lowest-score selection | UI/CLI/`select_best_model` | MAE/WAPE; deterministic model-name tie break | T; preserve |
| FCST-08 | Forecast | Planning confidence | UI/CLI/`apply_confidence` | P50/P80/P90; direct quantile else residual quantile uplift | T; preserve |
| COV-01 | Coverage | Static role requirement | UI/`compile_requirements` | fixed nonnegative headcount per role/bucket | T; preserve |
| COV-02 | Coverage | Ratio role requirement | UI/`compile_requirements` | ceiling(prediction / units-per-worker) | T; preserve |
| COV-03 | Coverage | Threshold role requirement | UI/`compile_requirements` | minimum when demand >= threshold | T; preserve |
| COV-04 | Coverage | Per-location rule replacement | UI/`compile_requirements` | override replaces shared rule list, not merges it | T; preserve |
| COV-05 | Coverage | Fixed coverage window | UI/`compile_fixed_coverage` | weekday/time window + eligible roles; one role can satisfy it | T; preserve |
| OPT-01 | Optimization | Candidate role shifts | internal/`candidate_shifts` | contiguous same-day eligible bucket segments, start increment, duration bounds | S; preserve |
| OPT-02 | Optimization | Paid shift buffers | UI/internal/`ShiftConstraints` | pre/post buffers increase paid hours, not demand coverage | T via candidate test; preserve |
| OPT-03 | Optimization | Role/location headcount cap | internal/`optimize` | coverage constrained by configured maximum headcount | S; preserve |
| OPT-04 | Optimization | Stage-one weighted shortage minimization | internal/`optimize` | MILP shortage variables; fixed coverage shortage weight 1 | T basic optimizer; preserve exactly |
| OPT-05 | Optimization | Stage-two labor-cost minimization | internal/`optimize` | fixes optimal shortage tolerance then minimizes paid-hours × role cost | T basic optimizer; preserve exactly |
| OPT-06 | Optimization | Infeasible candidate reporting | internal/`optimize` | returns `NO_FEASIBLE_SHIFTS`, full shortages, empty shifts | T; preserve |
| WF-01 | Workflow | Full plan orchestration | UI/internal/`run_planning_workflow` | backtest -> select -> forecast -> confidence -> plan -> workbook | T; preserve |
| WF-02 | Workflow | Protection scenario comparison | UI/internal/`compare_planning_protection` | solves Typical/Cautious/Conservative separately | T; preserve |
| CFG-01 | Configuration | Save/load/download local JSON configuration | UI/`app.py` | save excludes business upload/path; local `configs/saved` | S; preserve or replace explicitly |
| CFG-02 | Configuration | `role_definitions` compatibility translation | internal/`solver_config` | UI schema -> `roles` + `coverage_rules` | S; preserve/migrate |
| OUT-01 | Export | Excel role-slot staffing workbook | UI/CLI/`schedule_workbook.write_schedule_workbook` | weekly tabs, daily/location grids, anonymous role labels | S; preserve columns/layout compatibility |
| OUT-02 | Export | Plan output files | CLI/`plan_staffing.build_plan` | requirements, shifts, coverage, fixed coverage CSVs; xlsx; summary JSON | T; preserve |
| UI-01 | UI | Home configuration and import | UI/`app.py` Home | three input modes, mapping, config controls | S; preserve workflow |
| UI-02 | UI | Forecast review | UI/`app.py` Forecast review | scorecard, forecasts, diagnostics/model explanations | S; preserve |
| UI-03 | UI | Staffing-plan review | UI/`app.py` Staffing plan | scenario compare/select, daily grid, Excel download | S; preserve |
| UI-04 | UI | Methodology/tutorial pages | UI/`app.py` | explanatory manager-facing content | S; optional content migration |
| LEG-01 | Legacy | Baseline analytics pipeline | CLI/`baseline_pipeline.main` | source discovery, historical coverage/financial analysis; separate path | U; needs product decision |

Not implemented: named employee assignment, availability, overtime, breaks, consecutive-days rules, payroll integration, authentication, API, multi-user persistence, direct ingestion of vendor-specific raw exports, and automatic recurring exports.
