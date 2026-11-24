# Operational planning backend

Use the operational API when different roles respond to different measures, a day contains several service periods, or demand in one period creates staffing in another. Existing Streamlit and React workflows continue through the original single-measure API. No conversion of saved business configurations is required.

## Architecture

| Step | Implementation | Output |
| --- | --- | --- |
| Validate and resolve configuration | `planning_engine/period_config.py` | Dated periods, effective rules, settings provenance |
| Interpret a source file | `planning_engine/period_demand.py` | Observed location, bucket, period, measure and quantity |
| Resolve workload relationships | `planning_engine/period_plan.py::resolve` | Destination instances and exact source instances needed before fitting |
| Forecast | `forecast_candidates`, `forecast_registry`, `forecast_confidence` via `forecast_measures` | Selected candidate, backtest scores and planning quantity per measure |
| Compile and solve | `period_plan.compile_period`, `staffing_optimizer.optimize` | Anonymous role requirements, shifts, shortages, continuity, costs and trace |
| Explain or export | `backend/operating_periods.py`, `period_export.py` | Revisioned previews and role-slot XLSX workbooks |

The schema version and HTTP prefix independently identify version 1 of this extension. FastAPI publishes the executable contracts at `/openapi.json`. Capability discovery also returns the full configuration JSON Schema and reserved future work-completion contracts. The local service uses one server process and stores workspaces, approved policies, validated demand, previews and completed results in SQLite. See [restart and backup behavior](../../reports/workforce-ai-platform/persistence.md).

## Read and try

- [Calendar, observation coverage and forecast scope](09_OPERATING_PERIODS.md)
- [Reusable types and inheritance](10_PERIOD_TYPES_AND_INHERITANCE.md)
- [Headcount compilation and continuity](11_CONTINUITY_AND_CORE_STAFFING.md)
- [Agent operations and validation](12_PERIOD_CONFIGURATION_API.md)
- [Cross-period selectors, units and deadlines](13_WORKLOAD_DEPENDENCIES.md)
- [Run the restaurant example against a local server](WORKED_EXAMPLE.md)
- [Verification and implementation status](VERIFICATION.md)
