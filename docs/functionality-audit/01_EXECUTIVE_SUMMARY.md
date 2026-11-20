# Executive summary

## Scope and evidence

Audited repository: `workforce-planning-analytics-main` (working tree inspected 2026-11-20). This audit is static-analysis-led and does not change application behavior. The Streamlit application, reusable modules, CLI entry points, JSON examples, documentation, and 13 test modules were inspected. The displayed portion of the test run showed 17 passing tests before the 30-second command limit; the suite was not conclusively observed to finish.

## Actual application

This is a local, role-level workforce-capacity planner. It transforms demand data into a forecast, applies role coverage rules, solves a two-stage mixed-integer shift plan, and presents/downloads an Excel schedule. It does **not** assign named people, manage availability, enforce breaks/overtime, persist runs, or expose an HTTP API.

The primary entry point is `app.py` (Streamlit). The reusable orchestration layer is `src/planning_engine/workflow.py`. CLI entry points support data preparation, forecasting, demand generation, and staffing-plan creation.

## Major capabilities

- CSV/XLSX ingestion through a demo, raw-export mapping, or canonical-demand path.
- 15-, 30-, or 60-minute local-time demand buckets, operating calendars, closures, and location overrides.
- Five forecast candidates, rolling-origin model selection, and Typical/P50, Cautious/P80, and Conservative/P90 planning protection.
- Static, ratio, threshold, and fixed-window role coverage requirements.
- Minimum-shortage then minimum-labor-cost role-level shift optimization with paid pre/post-shift buffers.
- Excel schedule workbook, role requirements, coverage, shifts, summary JSON, and UI downloads.

## Key findings

1. The intended workflow is implemented: `tabular_input/demand_builder -> forecast_candidates/forecast_confidence -> coverage_rules/staffing_optimizer -> planning_engine.workflow -> schedule_workbook/UI`.
2. `role_definitions` is a compatibility-only UI schema translated to the computational `roles` and `coverage_rules` schema by `solver_config`; preserve this bridge or migrate saved configs first.
3. `src/baseline_pipeline.py` is a substantial separate, legacy/analyst CLI workflow and is not imported by the Streamlit app. Its future status requires a product decision.
4. The app has no database, FastAPI service, authentication, run history, background worker, or named-employee roster.
5. The UI exposes most manager configuration, but direct CLI pathways and the legacy pipeline are not UI-accessible.

## Migration readiness

The core computational modules are reasonably separable for FastAPI because `workflow.py`, `coverage_rules.py`, `staffing_optimizer.py`, and forecast modules accept/return pandas structures. API adapters must define serialization, run isolation, workbook delivery, validation error mapping, and timezone behavior. Do not carry Streamlit session state into the API contract.

## Highest risks

- Losing the two-stage optimization objective (minimize weighted shortage before labor cost).
- Treating role slots in output workbooks as named employees.
- Changing fallback confidence behavior for non-quantile forecast models.
- Breaking saved configuration compatibility or location override replacement semantics.
- Treating local timestamps as UTC: the app explicitly expects local business time and does no conversion.

See `02_FEATURE_INVENTORY.md` and `10_MIGRATION_PRESERVATION_CHECKLIST.md` for feature-level preservation work.
