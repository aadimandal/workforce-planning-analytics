# Validation, security and remaining scope

The fresh verification used local macOS arm64, Python 3.12.14, Node 24.11.1, Chromium and synthetic fixtures. The Python environment installed both declared requirements files and pytest. The frontend installed the locked JavaScript dependencies with `npm ci` against the local package cache. This report counts reruns against the advanced sprint separately from the published checkpoint's handover.

| Gate | Fresh result |
| --- | --- |
| Full Python suite | 277 passed, 25 subtests passed, zero skipped or failed, 5,167 warnings, 73.40 seconds. |
| TypeScript and Vite | Production build passed. |
| JavaScript | 22 passed, zero skipped or failed. |
| Chromium | 16 workflows passed in 83.49 seconds, with zero failures, skips or retries. Includes the missing-interval, approval and recovery journey. |
| Optimizer and operational inference | 84 focused tests passed, including all 48 seeded independent oracle cases. Included in the full Python gate. |
| Forecast calibration | 18 focused tests passed, including exact reference reproduction and leakage checks. The separate four-case run evaluates 224 held-out intervals. |
| Ollama | Actual local model replays and a FastAPI/SQLite application replay. The structured model correctly routed 18/22 eligible prompts against 8/22 native. Each method passed 31/32 end-to-end cases. The inherited six-turn replay passed with three accepted structured routes. |
| CLI sample pipeline | Four commands passed. Sample forecast selected seasonal EWMA for 224 intervals, the staffing CLI returned an optimal role-capacity plan, and the historical check reported 15 INFO, 15 PASS and one warning. |
| Independent numerical reconciliation | The North, coffee, restaurant, $20 optimizer and two-slot fixed-window results reproduced. A separate approved coffee XLSX reconciled demand from its forecast sum and wages and hours from its exported shift rows. |

The Python suite contains checks for a fresh process restoring an approved version, the same workbook bytes, and North-only context. A controlled asynchronous solve tested a revision change during execution. The outdated computation failed and the store published zero results for that workspace. Browser coverage includes reload, keyboard navigation and reduced motion. The test evidence includes human-inspected desktop and mobile views. [Desktop readiness](screenshots/planning-readiness-desktop.png) · [Mobile readiness](screenshots/planning-readiness-mobile.png)

One intermediate browser rerun showed that the reload test could finish on a response from the earlier activation. The test now waits for activation to finish and pairs the restored response with a request observed after that wait. The final run passed the stricter check.

Tests emitted dependency deprecations and candidate forecast fit or frequency warnings. Forecast experiments preserve negative results. The short, deliberately trending synthetic series provide comparative evidence for the tested data shapes. They cannot estimate realized commercial savings or validate a general service promise.

## Security and data handling

- Publication review covered the outgoing commit history and objects before access changed. Academic attribution and test fixture labels were preserved. The evidence package omits local databases, browser grants, private provider settings, caches and model weights.
- Planning input assessment and artifact reads require the same workspace grant as the existing API. Verified joins bind a raw attachment's fingerprint, selected worksheet and revision to the prepared input. The readiness code matches explicit observations to the approved operating grid. Unsupported policy, changed mappings and stale approvals block new operations. Spreadsheet input and exported text protections still run.
- SQLite creates the new table and immutable-update trigger additively. Approval rechecks the workspace grant and the source revision under the write transaction. Run publication rechecks the approved input inside its own write transaction. Workspace deletion cascades to stored approvals. Historical workbook access remains scoped to the workspace.
- For the new approved-input route, uploaded data is treated as private data by the same provider gate. Structured Ollama routing is loopback-only and uses a bounded classification schema. The server decides permitted operations and owns the numerical result. Uploaded cell text stays outside the model prompt. Hosted user identities, tenant encryption and multi-worker process recovery remain separate work.

## Execution boundaries

The fresh gates used one local server process and the supported basic role-capacity workflow. The restaurant uses the separate operational engine. Structured routing was benchmarked on a single cached local model. No stronger model was downloaded. Broad free-form requirement extraction, universal tool orchestration, UI token streaming, all-sector end-to-end journeys, named rosters, rolling replans and exact hard financial constraints remain pending. Hosted CI, Windows startup, Safari, independent manager studies and production-sized stress tests were outside this run.

Build protected sequential planning on the new input and run provenance first. The acceptance fixture should freeze published work, add new observations, optimize only editable periods, and show savings or increases on identical date, location and role scope. It should also isolate new-period cost and reject incompatible histories. [Operations research specification](operations-research.md)
