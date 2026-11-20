# Feature preservation tracker

Baseline test status below describes the audited path, not React/API parity. All migration dispositions remain incomplete until verified end to end.

| ID | Behavior | Baseline entry point | Evidence from audit | Migration status |
|---|---|---|---|---|
| DATA-01 | Read CSV or first XLSX worksheet | UI/`tabular_input.read_uploaded_table` | bytes + filename -> DataFrame; rejects other suffixes | Baseline tests only; migration parity not verified |
| DATA-02 | Canonical demand validation | UI/CLI/`forecast_baseline.validate_demand` | requires `location_id,bucket_start,demand_units`; rejects missing, negative, duplicate, misaligned values | Baseline tests only; migration parity not verified |
| DATA-03 | Raw timestamp format detection | UI/`demand_builder.detect_datetime_format` | samples 100 values; flags ambiguous slash dates | Baseline tests only; migration parity not verified |
| DATA-04 | Separate date/time support | UI/`combine_date_and_time` | removes Excel midnight suffix before concatenating | Baseline tests only; migration parity not verified |
| DATA-05 | Raw export to dense demand calendar | UI/`build_demand` | counts rows or sums quantity; returns demand, issues, invalid-row count | Baseline tests only; migration parity not verified |
| DATA-06 | Outside-hours blocking during raw preparation | UI/`build_demand` | returns issues instead of a usable demand table when observed demand is outside calendar | Baseline tests only; migration parity not verified |
| DATA-07 | Joined-detail standardized demand preparation | CLI/`prepare_standardized_demand.prepare` | CSV detail + mapping config -> canonical demand, open calendar, QA artifacts | Baseline tests only; migration parity not verified |
| DATA-08 | Synthetic two-site demand generation | CLI/`generate_synthetic_demand.generate_demand` | start date/weeks/seed -> canonical 30-minute demand | Baseline tests only; migration parity not verified |
| CAL-01 | Shared/override operating hours | UI/`planning_calendar.staffed_window` | weekday `HH:MM-HH:MM`, optional location override | Partial: React forms and API inspection exist; browser interaction and complete parity unverified |
| CAL-02 | Weekday/date/range closures and special hours | UI/`is_closed_date` | special hours override closures | Partial: React shared calendar controls and API/direct workflow test; browser interaction unverified |
| CAL-03 | Future open-bucket calendar | UI/CLI/`forecast_candidates.build_future_calendar` | observed locations + future days/start date -> open buckets | Baseline tests only; migration parity not verified |
| FCST-01 | Seasonal weekday/time median baseline | UI/CLI/`seasonal_median_forecast` | same location/weekday/clock; location then global fallback | Baseline tests only; migration parity not verified |
| FCST-02 | Seasonal EWMA candidate | UI/CLI/`seasonal_ewma_forecast` | recency-weighted same slot history | Baseline tests only; migration parity not verified |
| FCST-03 | Holt-Winters candidate | UI/CLI/`holt_winters_forecast` | `test_holt_winters_preservation.py` checks additive weekly fit arguments and short/gapped fallback; `test_holt_winters_direct_and_api_workflows_match` compares direct/API forecast, P90 confidence, cost, shortage and selected model for Holt-Winters versus median | Partial: React advanced candidate control builds; browser execution and broader edge cases remain unverified |
| FCST-04 | Point histogram gradient boosting candidate | UI/CLI/`hgb_forecast` | calendar/lags; scikit-learn dependency | Not verified |
| FCST-05 | Direct q50/q80/q90 histogram gradient boosting | UI/CLI/`quantile_hgb_forecast` | recursive q50 lag feed; quantile monotonicity enforced | Not verified |
| FCST-06 | Rolling-origin candidate evaluation | UI/CLI/`rolling_backtest_models` | shared chronological folds; MAE, WAPE, predictions | Baseline tests only; migration parity not verified |
| FCST-07 | Lowest-score selection | UI/CLI/`select_best_model` | MAE/WAPE; deterministic model-name tie break | Baseline tests only; migration parity not verified |
| FCST-08 | Planning confidence | UI/CLI/`apply_confidence` | P50/P80/P90; direct quantile else residual quantile uplift | Baseline tests only; migration parity not verified |
| COV-01 | Static role requirement | UI/`compile_requirements` | fixed nonnegative headcount per role/bucket | Incomplete: React field added; no browser/parity test |
| COV-02 | Ratio role requirement | UI/`compile_requirements` | ceiling(prediction / units-per-worker) | Incomplete: React field added; no browser/parity test |
| COV-03 | Threshold role requirement | UI/`compile_requirements` | minimum when demand >= threshold | Incomplete: React field added; no browser/parity test |
| COV-04 | Per-location rule replacement | UI/`compile_requirements` | override replaces shared rule list, not merges it | Partial: React editor, API validation and direct/API workflow fixture; browser interaction unverified |
| COV-05 | Fixed coverage window | UI/`compile_fixed_coverage` | weekday/time window + eligible roles; one role can satisfy it | Partial: React editor and direct/API workflow fixture; browser interaction unverified |
| OPT-01 | Candidate role shifts | internal/`candidate_shifts` | contiguous same-day eligible bucket segments, start increment, duration bounds | Not verified |
| OPT-02 | Paid shift buffers | UI/internal/`ShiftConstraints` | pre/post buffers increase paid hours, not demand coverage | Not verified |
| OPT-03 | Role/location headcount cap | internal/`optimize` | coverage constrained by configured maximum headcount | Not verified |
| OPT-04 | Stage-one weighted shortage minimization | internal/`optimize` | MILP shortage variables; fixed coverage shortage weight 1 | Not verified |
| OPT-05 | Stage-two labor-cost minimization | internal/`optimize` | fixes optimal shortage tolerance then minimizes paid-hours Ã— role cost | Not verified |
| OPT-06 | Infeasible candidate reporting | internal/`optimize` | returns `NO_FEASIBLE_SHIFTS`, full shortages, empty shifts | Baseline tests only; migration parity not verified |
| WF-01 | Full plan orchestration | UI/internal/`run_planning_workflow` | backtest -> select -> forecast -> confidence -> plan -> workbook | Baseline tests only; migration parity not verified |
| WF-02 | Protection scenario comparison | UI/internal/`compare_planning_protection` | solves Typical/Cautious/Conservative separately | Partial: direct/API forecasts, objectives and workbook cell values compared for all three synthetic scenarios; React interaction unverified |
| CFG-01 | Save/load/download local JSON configuration | UI/`app.py` | save excludes business upload/path; local `configs/saved` | Incomplete: React current-schema JSON import/export added; browser and execution round-trip untested |
| CFG-02 | `role_definitions` compatibility translation | internal/`solver_config` | UI schema -> `roles` + `coverage_rules` | Partial: React editing and API execution tests exist; browser round trip remains unverified |
| OUT-01 | Excel role-slot staffing workbook | UI/CLI/`schedule_workbook.write_schedule_workbook` | weekly tabs, daily/location grids, anonymous role labels | Not verified |
| OUT-02 | Plan output files | CLI/`plan_staffing.build_plan` | requirements, shifts, coverage, fixed coverage CSVs; xlsx; summary JSON | Baseline tests only; migration parity not verified |
| UI-01 | Home configuration and import | UI/`app.py` Home | three input modes, mapping, config controls | Not verified |
| UI-02 | Forecast review | UI/`app.py` Forecast review | scorecard, forecasts, diagnostics/model explanations | Not verified |
| UI-03 | Staffing-plan review | UI/`app.py` Staffing plan | scenario compare/select, daily grid, Excel download | Partial: role coverage grid, scenario selection and scenario-specific workbook routes exist; browser interaction remains unverified |
| UI-04 | Methodology/tutorial pages | UI/`app.py` | explanatory manager-facing content | Not verified |
| LEG-01 | Baseline analytics pipeline | CLI/`baseline_pipeline.main` | source discovery, historical coverage/financial analysis; separate path | Not verified |

