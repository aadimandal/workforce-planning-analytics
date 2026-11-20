# Refactor implementation report

## Dataset loading and review

The import screen now shows the selected filename, file size, elapsed time, and current operation in a reusable Luna-style status window. During transfer, the percentage uses browser-reported multipart request bytes. The file size is displayed separately because the request includes form data overhead. Once the transfer finishes, the window shows an indeterminate indicator until FastAPI responds. Users who prefer reduced motion see a stationary segment.

Canonical uploads read and validate records in one request. Raw uploads return source columns and a preview, then a separate request checks the selected date and time columns. Building demand validates the mapping and prepares the candidate in one request. The interface groups those server operations and displays accepted and rejected counts from the completed response. A candidate still requires explicit activation. Failed replacements preserve the active dataset and block planning until the manager explicitly chooses how to proceed.

The browser coverage includes a throttled upload to real FastAPI, held responses during date interpretation and preparation, duplicate submission attempts, warning counts, stale candidate invalidation, network loss, malformed files, and retry after an activation error. It also checks progress accessibility attributes, elapsed-time cleanup, reduced motion, and the status window at 390 pixels. Transport tests cover unknown transfer lengths and timeouts. The computational modules and dataset revision protocol are unchanged.

Verification for this change passed all 59 Python tests, 14 frontend tests, 10 Chromium tests, the TypeScript check and the Vite production build.

## Final acceptance verification

The Windows acceptance run passed 54 Python tests in 59.1 seconds, 9 frontend model tests, the TypeScript check and Vite production build, and all 5 real Chromium tests in 44.2 seconds. The [acceptance checklist](final-handoff/08_FINAL_ACCEPTANCE_CHECKLIST.md) records the fixtures and acceptance criteria. The [feature tracker](FEATURE_PARITY_TRACKER.md) gives the evidence for all 41 audited features.

**Configuration.** Managers can edit calendar exceptions for an individual location and resume shared settings separately for closed dates, date ranges and special hours. Configuration inspection rejects invalid dates, reversed ranges and invalid forecast parameters. With both schemas present, the original legacy definitions retain precedence. Export also preserves the original shadowed arrays and extension fields. Browser tests complete an import, wage edit, download, reimport and planning run for each schema.

**Computational behavior.** Direct Python and FastAPI runs match on forecast values and objective values across all five candidates, including Holt-Winters and direct P90 quantiles. Fixtures cover unavoidable role shortages, shift limits, paid buffers, equal-cost alternatives, and failures at each solver stage. Workbook comparisons use the exact scenario selected in the interface. Break assignment and overtime remain manager responsibilities under the audited model. The forecasting, optimization and workbook implementations in `src` match the reconciled baseline at `238f541`.

**Browser verification.** The earlier desktop-control timeout occurred while waiting for the control session. Playwright now starts isolated FastAPI and Vite processes, checks readiness, and exercises the real UI with synthetic data. The tests cover imports, activation, conflict recovery, configuration portability, plan generation, schedule filters, all three scenario downloads, and recovery from failed replacements. A filter selector exposed by a failed test was corrected to target the accessible combobox. Reruns passed. The [README](../../README.md#run-acceptance-tests) gives the commands and failure-artifact location.

**Remaining differences.** The full held-out forecast chart and model disagreement ranking are available in Streamlit. React uses portable configuration files, while the named server-file library and the private Coffee Shop launcher remain in Streamlit. Workspaces, jobs and server mapping revisions last for the current API process. Browser upload coverage uses synthetic CSV and Python tests cover first-sheet XLSX handling. Desktop and narrow-screen checks sampled the risk controls and keyboard focus.

## Earlier checkpoints

The following entries record the state at each earlier checkpoint.

Baseline commit `238f541` preserves the audited engine and documentation on the feature branch. See `docs/RECONCILIATION.md` for divergences from main and the 36-test baseline.

An initial FastAPI adapter accepts canonical CSV/XLSX demand, runs `planning_engine.workflow.run_planning_workflow` in a worker thread, and retrieves its results and original workbook. `tests/test_api_workflow.py` exercises this path (1 passing test). The adapter is incomplete: raw export mapping, scenario comparisons, configuration validation, full typed contracts, error detail, parity tests, concurrency limits and production hardening remain outstanding.

An initial React/TypeScript/Vite interface now supports canonical upload, basic raw mapping, operating hours, selected role/shift settings, confidence selection, planning, results and scenario summaries. It uses live API calls and retains the existing Excel output. The frontend builds; it has not been browser-tested end-to-end. It does not yet expose all existing configuration and forecast controls, config import/export, scenario selection, or the complete schedule experience. Role renaming does not automatically rename matching coverage rules. Do not use this interface as a replacement for the audited app yet.

Verification on this working tree: 38 Python tests passed in 4.659 seconds with normal Windows temporary-file permissions; `npm run build` passed outside the sandbox after Vite's subprocess was blocked inside it. The two API tests exercise canonical upload, raw mapping, invalid inputs, planning, comparison and workbook download, but do not establish complete mathematical parity. The 41-feature tracker, dedicated optimizer parity tests, frontend tests and end-to-end browser test remain outstanding. Do not treat this work as a completed migration. The ignored Coffee Shop workbook is required for its baseline demo test and has not been cleared for redistribution.

Local startup, after installing the original `requirements.txt` and `backend/requirements.txt` with pip: from the project root run `python -m uvicorn backend.main:app --reload`; in `frontend`, run `npm install` and `npm run dev`. The API stores uploaded data and job results in memory for the server process. Restarting it clears them.

## Import safety work in progress

The API now creates local workspaces, marks replacement attempts pending, requires explicit dataset activation, checks workspace revision and preparation fingerprints at job submission, and snapshots the dataset/configuration into each job. React prompts for dataset confirmation or explicit reuse after a replacement. The raw mapper provides parsed-date previews and requires confirmation for detected ambiguous slash dates; out-of-hours examples are shown in the UI. The original demand/forecast/optimizer modules remain unchanged. These changes are not a finished import workflow: detailed rejected-row reports, import metadata, mapping/config persistence, concurrent replacement stress tests, and browser verification remain outstanding. In-memory workspaces are local process state and do not provide authentication or durable persistence.

Latest verification: 39 Python tests passed with normal Windows temporary-file access; `npm run build` passed. No browser end-to-end or computational parity suite has been run. `FEATURE_PARITY_TRACKER.md` lists the audit IDs but explicitly does not assert migration parity. The wider configuration controls, scenario selection and workbook generation, schedule review, and complete UX remain incomplete.

## Subsequent work

Candidate validations now carry a workspace candidate revision; mapping changes invalidate the candidate through the API, and activation checks the candidate revision and preparation fingerprint. Existing active datasets can be explicitly reused. A rejected-row preview is derived from the existing builder's validation mask, checks its count against the builder, and shows up to 100 parsed records with reasons. Record numbers are pandas parsed-record positions, not guaranteed physical line numbers. An initial versioned mapping JSON save/load control uses local browser storage and exact column checks. These changes need browser and concurrency testing; the report currently has no pagination or download, and a single mapping is stored per browser origin.

Verification: 40 Python tests passed after import reporting changes; frontend build passed after the initial mapping controls. Browser, mapping round-trip and computational parity tests have not been run. Configuration controls, schedule and scenario selection, parity tracker completion and end-to-end verification remain outstanding.

The rejection endpoint now supports server-side reason/search filters, 50-row pages and a complete CSV download. Totals in the paginated response count individual issues; the import summary counts rejected records, so a record with multiple reasons contributes once to the latter. Values beginning with spreadsheet formula characters are prefixed with an apostrophe in CSV downloads; API previews retain the original value. Tests include 135 rejected records and stale report revisions. Parsed-record numbers are not guaranteed physical file line numbers. Reports remain in process memory and are available while the corresponding raw candidate and revision remain current. The full suite passed 41 tests before the CSV safety adjustment, and all five focused API tests passed after it; the frontend build passed. Browser verification, mapping round-trip/concurrent edit safeguards, full configuration, detailed schedule and scenario-specific exports remain unfinished.

## Mapping and configuration checkpoint

Mapping profiles have in-memory API storage, revision-checked updates, exact-column compatibility inspection and portable JSON export. A stale write returns HTTP 409; the React interface offers reload of the server version. API tests exercise profile round-trip, stale revision and incompatible columns. The server does not persist profiles across restart; JSON export is necessary for durable reuse. Browser-level mapping round-trip and concurrent-tab behavior remain unverified.

The React role editor now exposes role caps and static/ratio/threshold rule fields, updates shared rule names when a role is renamed, and exposes shift start spacing. This is not complete configuration parity: calendar exceptions, location overrides, fixed windows, adding/removing roles and rules, advanced forecasting options, and configuration import/export remain outstanding. Unknown advanced settings and `role_definitions` have not been verified through React round trips. Break and overtime constraints do not exist in the audited optimizer.

The full Python suite passed 42 tests and the TypeScript check / production build passed after this checkpoint. No browser tests or end-to-end parity tests were run. The milestone is incomplete.

## Holt-Winters integration in progress

The audited `holt_winters_forecast` remains unchanged. It fits `statsmodels` additive weekly seasonality with no trend and optimized parameters for each location/clock with at least 14 consecutive daily observations, and falls back to the seasonal median for short, gapped or failed fits. React advanced settings now expose the existing candidate list, including Holt-Winters, and existing backtest controls. `test_holt_winters_preservation.py` verifies fit arguments and short/gapped fallback; `test_holt_winters_direct_and_api_workflows_match` compares direct/API forecasts, confidence, P90, cost and shortage for one synthetic case, and compares automatic selection against a two-candidate direct run. The full suite passed 47 tests and the frontend build passed. Browser execution and the wider refactor remain incomplete.

## Configuration import checkpoint

`POST /api/config/inspect` validates a subset of calendar, shift and coverage settings against existing engine helpers and returns the original configuration with an effective-role preview. React provides JSON selection, explicit application for current-schema configurations, and JSON export. Unknown top-level fields are retained through the current-schema form. Legacy `role_definitions` are inspected and displayed as a warning but cannot yet be applied in React, to avoid edits being silently overridden by legacy precedence. This is not full validation: for example, all location override and backtest combinations are not exhaustively checked. Configuration round-trip execution and browser tests remain outstanding, as do several calendar, fixed-window and advanced controls.

Verification: 43 Python tests passed and the React type check/production build passed. No browser tests were run. The configuration-management milestone remains incomplete.

## Later configuration progress

The earlier configuration checkpoint above describes historical limitations. The current editor can apply legacy definitions and edit roles, rules, shared calendars, fixed coverage and location-specific hours and rules. Legacy edits preserve definition precedence, and partial forecast and shift settings use the original defaults. API inspection validates each location's hours and coverage rules. A synthetic API round-trip test exercises a legacy role, closure, special hours, fixed window and location rule against the direct Python workflow. The latest complete Python run passed 50 tests; eight frontend model tests and the production build passed. Full import/edit/export/reimport browser verification, complete validation, mapping recovery and the remaining refactor work are still open.

## Schedule and scenario progress

The results page includes a filterable role coverage grid. Mapping conflicts offer reload or saving current edits as a new profile. Scenario comparison now returns each scenario's forecast, coverage and shifts, and can generate its workbook with the existing Python writer. A direct/API test compares synthetic scenario forecasts, objective values and workbook cell values for Typical, Cautious and Conservative. The full Python suite passed 50 tests, nine frontend model tests passed and the production build passed. Browser control timed out, so no browser verification is claimed; the remaining acceptance work is open.
