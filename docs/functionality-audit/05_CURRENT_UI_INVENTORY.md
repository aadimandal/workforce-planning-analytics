# Current UI inventory

Entry point: `app.py`, Streamlit, five sidebar pages: Home, Staffing plan, Forecast review, Methodology, Manager tutorial.

## Home

- Load named local JSON config or upload JSON config; invalid JSON is displayed and stops processing.
- Choose Coffee Shop demo, raw sales/booking CSV/XLSX, or canonical-demand CSV/XLSX; only first Excel worksheet is read.
- Configure bucket length, paid buffers, operating hours, recurring/date/range closures, special hours, roles, rules, fixed windows/eligible roles, per-location hours/rules, and shift constraints.
- Raw-export mapper selects timestamp/date-time interpretation, location handling, count-versus-quantity demand, preview, validation, and standardized-demand download.
- Save named config locally or download JSON. Uploaded business data are held in Streamlit session state, not intentionally saved by this action.
- Evaluate approved models; choose metrics/folds/training/forecast horizon/confidence; create plan; compare protection levels; choose a comparison plan.

## Staffing plan

Displays completed plan status, costs/shortage summaries, day/location schedule grid, and Excel download. Labels such as `barista 1` represent anonymous role slots, not workers.

## Forecast review

Displays selected model scorecard, forecast results, and model/confidence explanation. It depends on a prior completed run.

## Methodology and Manager tutorial

Static explanatory screens. They do not change model state.

## UI gaps

No named-staff input, availability upload, run history, server-side persistence, API, user authentication, cancellation, or background-job management. CLI-only data-preparation, forecast-only, plan-from-forecast, synthetic-data, and legacy baseline workflows are not exposed.
