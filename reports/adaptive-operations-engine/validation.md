# Local validation and teammate replay

Validation date is November 24, 2026 in America/Indiana/Indianapolis. All data used in the new cases is synthetic. All installs, builds, tests, solver runs and model calls were local. The sprint used cached packages and the already available `qwen2.5:1.5b` model. There was no additional paid usage or hosted CI.

## Fresh release gates

| Gate | Observed result |
| --- | --- |
| Python installation | Clean Python 3.12.14 virtual environment installed offline from cached compatible wheels. `pip check` reported no broken requirements. |
| Node installation | `npm ci --offline` installed 73 packages in a clean directory using the existing lockfile. |
| Python suite | 396 passed, 25 subtests passed, 94.62 seconds, 5,271 warnings. The warnings included pandas deprecation and statsmodels frequency warnings. |
| React build and JS suite | TypeScript and Vite production build succeeded. All 22 JS tests passed. |
| Full Chromium application suite | 18 passed in 92.46 seconds. No skips, unexpected results or flaky retries. |
| Production Chromium smoke | Both adaptive workflows passed in 7.03 seconds against Uvicorn serving built assets. These are two of the 18 workflows, repeated against the production build. |
| Four reference CLI commands | Preparation exported standardized observations. Forecasting produced 224 `seasonal_ewma` rows. Staffing returned `OPTIMAL_ROLE_LEVEL_CAPACITY_PLAN`. The historical report returned 15 informational results, 15 passes and one warning. |

The separate mathematical and API gates below overlap with the full Python suite.

| Gate | Observed result |
| --- | --- |
| Inherited anonymous optimizer | All 48 seeded independent exhaustive cases passed. |
| Exact hard budget | 24 new seeded instances under both required and explicitly relaxed coverage give 48 comparisons. The budget and original trust suite passed 113 tests and two subtests. |
| Rolling optimization | 16 focused rolling tests. The combined rolling and optimizer gate passed 122 tests. |
| Experimental named roster | 55 targeted tests including 48 independent exhaustive cases. The oracle confirmed 23 optima and 25 infeasibilities. |
| Adaptive API | Six tests covered revised data, chat grounding, hard and soft coverage, budget comparison, duplicate review, competing approvals and recovery in separate processes. |
| Forecast research | 23 targeted tests, including five new tests for data freezing, chronological separation and analytical isolation. |
| AI routing and API | 52 focused Python tests. The live benchmark separates accepted model proposals, deterministic routing and application outcomes. [Model evidence](ai-evaluation.md) |

### Prior numerical references reproduced

| Reference | Fresh observation |
| --- | --- |
| North | 588 demand units, 101 paid hours and $2,014 modeled wages. |
| Coffee | 297 demand units, 165 paid hours and $3,354 modeled wages. |
| Restaurant station model | $255 wages and a 60-second conditional modeled mean wait with the base configuration. $165 and 300 seconds under the tight cap. |
| Fixed-window optimizer | $20 feasible schedule with two paid hours when staffing is permitted. Zero-capacity variant reports exactly two fixed shortages and two physical uncovered worker-intervals. |

### Actual adaptive application replay

The two-location test starts from an approved seven-day plan. A refreshed, canonically approved dataset moves the observation cutoff to March 10. The replan preserves commitments on March 11 and 12 and incorporates a doubled demand adjustment on March 12. On the five overlapping dates both plans cost $3,340 for 170 paid hours. The new forecast reveals 35 uncovered worker-intervals on protected dates. March 16 and 17 add $1,111 and 55.5 paid hours, recorded separately. The recorded proposal finished in 0.652 seconds on the test machine. The independent workbook check reconciles paid endpoints and rates to the $4,451 proposal total, and the archive includes hashes for the original and revised exports.

The same original full-coverage problem proves a $4,000 cap infeasible. Its minimum is $4,451, a $451 increase. Explicit authorization to allow shortages produces a $3,994.50 plan with 205 paid hours and 31 uncovered worker-intervals. Chat and the saved artifact use the persisted result. The production browser smoke separately confirms a fully protected $315 schedule under a demand change, exact workbook bytes after reload, an infeasible $0 cap and a distinct authorized-shortage result.

The first production run caught a partial-configuration display error. The React form now hydrates missing fields through the existing forecast settings normalizer. Independent paid-time reconciliation also caught a fixture mismatch. Scheduling two active hours plus 30 paid minutes requires a 2.5-hour paid shift, which corrected the fixture while preserving its independently derived $315 assertion. The archive retains both failure receipts and the clean full rerun. [Desktop proposal](screenshots/adaptive-proposal-desktop.png) · [Mobile budget result](screenshots/hard-budget-mobile.png)

## Security and reliability review

| Area | Exercised behavior and remaining exposure |
| --- | --- |
| Workspace and artifact access | Adaptive and named routes use the existing workspace token and run ownership check. Wrong-workspace access, stale active inputs and a missing named opt-in are rejected. The single-user local session and shared-machine filesystem determine access to the database. |
| Data integrity | Approved inputs and completed artifacts keep their versioned snapshots. Adaptive approval uses an additive insert-only ledger and an atomic current-head check. Concurrent sibling approvals produce one success and one conflict. The lineage, workbook and exact matched numbers survive reopening in a fresh process. |
| Duplicate and interrupted computation | Repeated identical requests converge to the same saved run. A solver interruption cannot produce a proof of infeasibility or a minimum-budget claim. Existing process-local job progress and queued work still call for durable job recovery if the product moves beyond one local worker. |
| File and spreadsheet handling | Reused import validation rejects formula cells and external workbook links. Output writers preserve textual worksheet values as strings. The synthetic adaptive workbook is re-read and independently reconciled. This was a code and regression review of the existing file boundary, with no claim about every spreadsheet format. |
| Named worker privacy | The preview is explicitly enabled per request, scoped to an approved basic run and returned with `Cache-Control: no-store`. The preview does not persist names or assignments in chats, saved results or exports. The caller can still retain its own inputs and responses. |
| Model isolation and numeric grounding | The synthetic spreadsheet injection marker was absent from all six held-out provider calls. Typed route checks block malformed and unsupported actions. Budget, protection and demand adjustments require review. Wages and shortages shown in result and comparative chat responses come from stored run fields. |
| Deployment boundary | Verification bound the servers to loopback. Access controls were exercised in a local browser and API client. Production-grade authentication, encrypted storage, multi-tenant deployment, retention policy and sustained load or chaos tests remain unvalidated. |

## Cross-platform teammate protocol

The actual host was macOS 27.0.1 (26A434), arm64. Python 3.12.14, Node 24, Chromium, NumPy 2.5.5, pandas 3.1.1, SciPy 1.18.1 and scikit-learn 1.9.1 were used. No Windows or Linux host was available. Keep the Node lockfile and report your exact Python package versions. The [macOS reference constraints](python-macos-arm64.txt) document the successful install and can be passed with `pip install -c` when reproducing that environment. Use only trusted local package and browser caches if working under the sprint's offline constraint.

1. Record OS, architecture, OS timezone, Python, `python -m pip list --format=json`, Node, npm and Playwright browser version. Use a clean virtual environment, a fresh local SQLite path and the loopback launch instructions. Allow ordinary filesystem writes for the workspace's SQLite files and temporary Excel exports.
2. On Windows PowerShell, create the environment with `py -3.12 -m venv .venv`. Run `.\.venv\Scripts\python.exe` directly, or activate with `.\.venv\Scripts\Activate.ps1` to put Python on `PATH` for Playwright. Use `npm.cmd` or `npx.cmd` if the shell blocks npm's PowerShell shim. On macOS and Linux use `python3.12` and the POSIX activation command in the handover. Linux Chromium needs the distribution's browser libraries before headless tests can run.
3. Run `python -m pip check`, `python -m pytest -q`, `npm --prefix frontend run build`, `npm --prefix frontend test`, and `npm --prefix frontend run test:e2e`. In `frontend`, the repository's browser provision command is `npx playwright install --only-shell chromium`. Repeat the four locally documented [CLI smoke commands](../../.github/workflows/tests.yml). Run the production browser configuration from the evidence archive using the same built assets and a fresh database.
4. With unchanged fixture hashes and seeds, compare the saved forecast rows, demand timestamps and location IDs before comparing derived requirements and staffing. Apply an absolute tolerance of `1e-8` to identical-unit floating calculations near zero. Record other floating deltas with their reference values and rerun integer requirement conversion explicitly when crossing any staffing threshold. Require exact hard-constraint compliance, integer assignments of equivalent feasible optima, exact cent-minute totals, protected paid endpoints and solver status. Compare objectives and constraint residuals when several assignments share the optimum. Keep workbook content and reproducibility checks separate from cross-platform Excel ZIP metadata.
5. Run the [forecast procedures](forecasting.md) using the frozen manifests and preserve the per-site outputs. Replay the local [AI evaluation](ai-evaluation.md) only when a compatible cached Ollama model is available, and record the model identity and context size. Rerun the deterministic path on every platform. For a discrepancy, preserve the first differing forecast, requirement or shift row and its accounting inputs before updating any expectation.

## Completion boundaries

The six industry scenarios cover anonymous rolling decisions and outcomes. The deepest application walkthrough is the two-location anonymous example with app, chat, workbook and restart verification. Named scheduling is an opt-in preview with its own independent oracle. There is no workflow spanning the UI, named allocation, budget, queue and profit for each of the six sectors. The efficient set compares actually solved same-basis cases on wages and weighted shortage. Queue, throughput, backlog, fairness and quantified schedule disruption are future dimensions. Review cadence is advice and shift protection is date-granular. See the [remaining research and next implementation task](README.md#remaining-work).
