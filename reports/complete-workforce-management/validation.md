# Reproducibility, security, and local acceptance

All sprint computation took place locally on November 24, 2026 in America/Indiana/Indianapolis. The host was macOS 27.0.1 arm64 with Python 3.12.14, Node 24.11.1, SQLite 3.53.1, SciPy 1.18.1, NumPy 2.5.5 and pandas 3.1.1. Chromium was installed from the prior local browser cache. The published and development gates used independent SQLite databases. The development installation used cached wheels and an offline clean Node install. `pip check` reported no broken requirements and `npm ci` installed 73 packages. The bundled constraints remain optional for other platforms. No hosted workflow, paid model API, cloud compute, remote push or confidential project data was used.

## Local release gates

| Check | Workforce management | Published hotfix |
| --- | --- | --- |
| Full Python regression | 635 passed and 25 subtests passed in 122.22 seconds, with 5,641 warnings and zero skips | 331 passed and 25 subtests passed in 78.45 seconds |
| TypeScript, Vite and JS | Production build succeeded and 22 tests passed | Production build succeeded and 22 tests passed |
| Complete Chromium gate | 20 workflows passed | 16 workflows passed |
| Chromium against built assets | 2 production workflows passed in 5.1 seconds, repeated from the full gate | 1 production P0 workflow passed in 2.7 seconds, repeated from the full gate |
| Sample CLI smoke gate | 4 commands completed | 4 commands completed |
| Operating systems | macOS arm64 | macOS arm64 |

The analytical tests are included in the Python totals. The original 48 anonymous exhaustive cases, 48 anonymous budget policy checks, and 48 experimental named cases remained in the suite. The integrated module adds 112 seeded strict or soft budget checks with independent enumeration. The underlying oracle verified 48 optima and 64 infeasibilities, including 15 uncapped minima. The six exported industry workbooks were independently reconciled. A separate experimental preview verified that a required two-hour assignment with one hour of prior time cannot fit a 179-minute daily cap and fits at 180 minutes. [Mathematical checks](mathematics.md) · [Integration receipts](roster-workflow.md)

The first focused chat gate and the first full Python gate found two older tests that expected unrelated or acknowledgment prompts to be sent to the provider. The final tests strengthen the guard by requiring no provider call or artifact for those prompts. The conversational memory check now uses a supported scoped follow-up, verifies the previous model-visible turn and checks the exact changed Saturday. The final release preserves the earlier full-gate failure in the evidence archive. The final development browser run places dependencies inside the test checkout so Vite can serve the bundled typeface. The production bundle contains the intended font resources.

On the published hotfix, the first full Chromium pass observed an inherited spreadsheet reload timing failure. An unchanged-source focused production rerun passed, followed by all 16 workflows on the unchanged source. The published archive preserves both outcomes. The integrated roster table stays horizontally scrollable on narrow screens so the full paid endpoints and protection column remain available.

## Recomputed reference analyses

| Reference | Observed |
| --- | --- |
| North | 588 demand units, 101 paid hours and $2,014 modeled wages. |
| Coffee | 297 demand units, 165 paid hours and $3,354 modeled wages. |
| Restaurant queue | $255 wages and 60-second conditional mean wait among customers who start service. Under the tight cap, $165 wages and 300 seconds conditional mean wait. |
| Original optimizer and fixed coverage | $20 feasible solution. The constrained variant reports exactly two uncovered fixed-window worker-intervals. |
| Anonymous rolling reference | Five matching dates each cost $3,340, with 35 new uncovered worker-intervals on protected dates. Two appended dates cost $1,111. Workbook wage reconciliation passed. |
| Anonymous hard cap | The $4,000 strict cap is infeasible and the proved minimum is $4,451. Explicitly permitting shortages gives $3,994.50 and 31 uncovered worker-intervals. |
| Named roster hard cap | A protected two-hour assignment at $18.25/h costs $36.50 even after its active roster rate changes to $27/h. A $36.49 cap fails. A $36.50 proposal with shortages explicitly authorized preserves the commitment. An overlapping absence blocks the revision. |
| Named browser receipt | Seven synthetic assignments cost $315 for 17.5 paid hours including buffers. A $314.99 strict cap proves a $315 minimum. Approval preserves one selected exact commitment, and chat and Excel read the same artifact. |
| Forecast baselines | Frozen Q90 replay retained 177/224 → 186/224. The prior adaptive holdout replay retained 298/356 → 314/356 and missed the four original appointment peaks. The new experiment uses a different holdout. |

The sample preparation produced standardized data. The seven-day forecast emitted 224 `seasonal_ewma` rows and staffing returned `OPTIMAL_ROLE_LEVEL_CAPACITY_PLAN`. The historical report recorded 15 informational checks, 15 passes and one warning. On the tested host, dependency warnings include inherited statsmodels convergence and time-index warnings and pandas deprecations. The receipts preserve them or report their counts.

## Security and reliability

| Boundary | What the local verification exercised |
| --- | --- |
| Workspace separation | Owned access is required for workforce imports, snapshots, schedules, approvals, alternatives, chat and workbook bytes. Cross-workspace and unauthenticated synthetic probes were denied. The local cookie and shared-machine filesystem define the current security boundary. |
| Version and approval integrity | Latest compatible input, roster and availability are checked again under the approval transaction. A scope or snapshot change makes a previously computed proposal stale. Competing approvals advance a single lineage head. Previously approved or proposed exports retain their own bytes. |
| Private workforce records | Imports retain validated fields, permitted worksheet names and file fingerprints. Saved roster chat reads a verified aggregate and its local artifact. Employee tables stay out of provider requests. Blocked and review-only conversation turns are removed from later provider context. |
| Uploaded content | Only the named template fields are interpreted. XLSX parsing goes through the existing formula and external-link checks. A literal formula-shaped display name in CSV was exported as cell text. The prior synthetic injection marker was absent at the live provider boundary. |
| Money, availability and exact commitments | Solver tests check rates, paid intervals and budget in integer cent-minutes. Unproven time-limited output has no minimum-cost assertion. Retained exact shifts are revalidated against absences, scope, calendars and employee policies before a solve. |
| Recovery and retention | Independent interpreter restart preserved schedules and workbook bytes. Worksheet data is separate from chat. Workspace deletion uses relational cascades, while local file backups, SQLite storage and OS-level retention require separate owner management. |

Current evidence covers a local workspace server. Hosted authentication, role-based managerial permissions, authenticated external notification, shared-server encryption, per-employee deletion across immutable historical artifacts, a durable multi-worker queue and sustained load acceptance remain open. Data from the synthetic evidence should remain separate from any future authorized operational data.

## Teammate acceptance

Windows and Linux were unavailable for execution. Use the platform commands in the [launch guide](README.md#launch-locally), a clean environment and the same fixture hashes. Nivedita can run the Linux acceptance below, and Windows teammates can use `npm.cmd` with PowerShell. Activate the virtual environment or add its interpreter directory to `PATH` before running Playwright, since the browser suite launches `python` itself. Linux Chromium needs its system libraries. Local browser provision is `npx playwright install --only-shell chromium` from `frontend` when a compatible browser cache is absent.

1. Record OS, architecture, local time zone, `python -m pip list --format=json`, Node and Chromium versions. Check dependencies with `python -m pip check`. Build and launch with `WPA_CHAT_PROVIDER=disabled` and an isolated `WORKFORCE_AI_DB`.
2. Run `python -m pytest -q`, `npm --prefix frontend test` and `npm --prefix frontend run test:e2e`. Run the four sample commands from the [repository workflow](../../.github/workflows/tests.yml) as local CLI commands.
3. Reproduce the [three QA prompts](intent-validation.md#niveditas-teammate-check). Check that blocked attempts leave no run and no workbook, then run a valid scoped question. Replay the [named coffee, counter and retail examples](roster-workflow.md#reproducible-synthetic-lifecycle) and inspect one workbook in the local spreadsheet viewer.
4. Check exact input hashes, status, integer feasibility, budgets, protected assignment endpoints and paid wage accounting. Compare alternative optimal schedules on objective and constraint residuals since legitimate ties can choose different editable assignments. Use an absolute tolerance of `1e-8` for near-zero forecast arithmetic on identical inputs. Inspect any forecast result that crosses an integer staffing threshold independently. Compare workbook cells rather than serialization metadata across operating systems.
5. Stop and restart the app with the same database and browser profile. Reopen the approved roster, confirm the same protection and workbook, and construct a revision. Review the evidence archive’s production browser config when independently checking built assets.
