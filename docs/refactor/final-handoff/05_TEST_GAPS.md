# Tests and verification gaps

## Executed

`python -m unittest discover -s tests -v` (normal Windows temp access): 43 passed, 0 failed/errors, 7.158 s. `npm run build` (frontend): TypeScript and Vite passed. `npm ls @playwright/test playwright --depth=0`: no direct dependency installed; no browser run. Normal Windows temp access was needed because prior sandbox runs had five permission errors. The ignored workbook is present locally; a clean checkout lacks it and `test_coffee_demo_config.py` checks for it.

## Existing evidence

`tests/test_api_workflow.py` covers canonical upload/run/workbook signature, raw mapping, rejection counts/paging/download, date ambiguity, mapping CAS, config inspection and basic scenario summary. The baseline suite tests forecast candidates, confidence, coverage, candidate shifts/optimizer basics, planning workflow, data prep and CLI output files. This does not demonstrate equality between original and API paths or UI behavior.

## Required tests

- Browser/component: mapping export/import after restart; concurrent edits/conflict recovery; candidate invalidation; configuration current/legacy round trip; date/role navigation; scenario selection and correct downloads; loading/error/accessibility.
- API: concurrent replacement/race conditions; invalid workbook/CSV parsing and size, all-invalid input, report pagination and formula-safe CSV; config invalid nested values and full legacy/advanced preservation; job/config snapshot and ownership; error and restart paths.
- Computational parity: call `run_planning_workflow` directly and through API using identical synthetic inputs; compare prepared data, forecasts/quantiles/P90 confidence, requirements, objective, cost, coverage and constraints. For multiple optima compare invariants, not exact schedules. Preserve lexicographic two-stage objective and 1e-6 tolerance.
- Optimizer: unavoidable shortages, cost vs shortage, multiple optima, failed solver, duration and paid buffers. Break/overtime constraints do not exist; test their absence rather than inventing them.
- Workbook: compare worksheet names, cells, values, number formats, fills, formulas and bytes' semantic contents with `openpyxl`, including scenario exports once implemented.
- Clean checkout: run with redistributable synthetic fixtures, explicitly handle missing licensed workbook without claiming original-data parity.
