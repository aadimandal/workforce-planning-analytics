# Local verification and team acceptance

The tested host was macOS 27.0.1 arm64 with Python 3.12.14, Node 24.11.1, SciPy 1.18.1, pandas 3.1.1 and the cached Chromium browser. Python installed cleanly from local wheels with the existing macOS reference constraints and passed `pip check`. A fresh `npm ci --offline` installed 73 packages. The ordinary local setup retains the Node lockfile. Linux and Windows were unavailable for execution. [Reference constraints](../adaptive-operations-engine/python-macos-arm64.txt)

## Release checks

| Gate | Fresh result |
| --- | --- |
| Development Python | 792 passed and 25 subtests passed in 163.82 seconds, with 5,666 warnings and zero skips |
| Release build and JavaScript | TypeScript/Vite build passed and all 22 tests passed |
| Complete development Chromium | 20 of 21 passed on the serialized run. The remaining coffee test exceeded its 15-second wait for the North chat response. |
| Chromium against the production build | Three passed in 14.7 seconds, including the full availability and repair lifecycle and the exact conversational QA replay |
| Portable local acceptance | Passed startup, exact historical fallback, database and workbook recovery across two servers. All 36 core tests passed. Local Ollama 0.40.18 responded to its loopback version check. |
| Four CLI commands | Preparation, 224-row `seasonal_ewma` forecast, optimal role capacity, and historical analysis |
| Exact published hotfix | 331 Python tests + 25 subtests, 22 JS, 16 Chromium, two production targeted workflows, four local CLI jobs |
| Reload timing reproduction | Exact hotfix had 5 failures in 20 attempts. The separated activation/reload response test passed 20/20 on the integrated branch and 20/20 when applied as a test-only hotfix overlay. |

The spreadsheet issue was in test synchronization. The original URL-only wait sometimes captured the previous page’s in-flight activation response, before the new document had produced a request. The freshness test waits for activation and binds the reload assertion to the new request. Fresh browser artifacts and sanitized timings are in the local evidence packages. [Publication audit and reproduction](publication.md)

The first concurrent development run passed 791 Python tests and 25 subtests, with one inherited historical CLI child exceeding its 60-second test limit. The first Chromium run passed 18 of 21. The failures were the coffee protection control, the legacy scenario selector and the raw-mapping control. The coffee trace recorded the successful comparison response about 89 seconds after submission, near the browser’s deadline. The release rerun isolates Python and Chromium from the model and other experiments and reuses the local Matplotlib font cache. The North follow-up still timed out. Its inherited path performs a new full backtest for the changed location before filtering, and the numerical forecast and solver modules on that path are unchanged from the base. No application or validation timeout was lengthened. Both sets of receipts are retained.

An isolated second run of the unchanged coffee test also timed out on the North reply. In a separate scratch diagnostic with more time for responses and the same numerical and UI assertions, the complete coffee workflow passed. The saved all-sites lookup took 318 ms, the North recalculation 12.534 seconds, the cap scenario 12.671 seconds, and the subsequent saved-gap lookup 462 ms. This diagnostic verifies numerical reconciliation and shows the latency margin. The checked-in regression still has its original 15-second bound.

## Numerical and lifecycle acceptance

| Reference | Result |
| --- | --- |
| North synthetic baseline | 588 demand units, 101 paid hours, $2,014 modeled wages |
| Coffee synthetic baseline | 297 demand units, 165 paid hours, $3,354 modeled wages |
| Restaurant queue baseline | $255 and 60 seconds conditional mean wait, $165 and 300 seconds in the tight-cap case |
| Exact anonymous cap | $4,451 full-coverage minimum, $3,994.50 under $4,000 after explicit shortage permission |
| Exact named commitment | Two paid hours retained a $36.50 cost after the active rate rose from $18.25 to $27/hour. The $36.49 cap failed. |
| Authorized emergency release | $54 in retained assignment wages plus $12 in confirmed cancellation pay. The exact cap was $66 and $65.99 was infeasible. An unrelated commitment survived approval. |
| End-to-end production repair | The proposed Thursday absence affected one lock and four coverage checks. The $331.24 cap failed. At $331.25 the replacement met coverage, held six exact assignments, made one removal and one addition, and included $11.25 cancellation pay. The unrelated lock survived approval. |
| Independent integrated repair and rest | 120 new seeded comparisons, 58 optimal and 62 infeasible, with 51 verified minimum budgets. Existing solvers remain covered by their independent oracles. |

The protected emergency workbook was opened as sheet values and rendered on this Mac with LibreOffice. The approved overview, release ledger, exact protected interval and discharged obligations were checked over 26 rendered pages. The release reason fixture with a leading equals sign was verified as worksheet text. Excel application was unavailable. [Workbook and lifecycle proof](workforce-change-lifecycle.md)

## Privacy and security boundary

- The local session and workspace boundary protect scheduling artifacts, availability snapshots and review IDs. Cross-workspace requests and stale data are rejected. Availability and approval tests exercised concurrent compare-and-swap and fresh process recovery. A newly approved availability version leaves the existing approved roster intact.
- Parent source, operating scope, worker identities, timestamps, paid obligations and exact declared cancellation amounts are enforced by the approved IDs and optimizer. A rejected or interrupted solve does not advance the approved schedule. The model never sees the imported workforce sheets or creates release decisions. The new dialogue probes confirm that a user’s invocation of a tool name cannot bypass validation.
- The trusted scope is a local planning server. Hosted authentication, a durable multi-worker release job queue, legal compliance review and workplace operations downstream of approval remain outside this release. Data needed for approvals may contain sensitive employment information. The team source package excludes local databases, traces, model caches, raw conversations and complete evidence.

## Independent Linux and Windows checklist

1. Apply the correct local patch at the exact base recorded in the package. Keep a separate working tree. Use the [launch commands](README.md#launch-locally). Activate the Python environment before starting Playwright so its child process resolves the correct interpreter. Install Chromium and its system dependencies through the platform’s supported setup if it is absent.
2. Run `python -m examples.verify_local_acceptance`, then `python -m pytest -q`, `npm --prefix frontend test`, and `npm --prefix frontend run test:e2e`. On Windows, `npm.cmd` avoids the PowerShell shim. The acceptance helper records actual runtime versions and uses a fresh database. It optionally checks cached Ollama on loopback and explicitly verifies the model-disabled app.
3. Run the exact three published QA prompts in the [Nivedita protocol](publication.md). Then open an approved named roster, preview one availability change, select one exact protected assignment, confirm cancellation pay, prove the infeasible margin and reopen the accepted workbook after restart.
4. Use identical fixture hashes and compare exact integer constraints, paid-minute accounting, cancellation cents, approved commitments, solver status and the objective vector. Compare editable assignments by feasibility and objective rather than identity on tied optima. For near-zero forecast floating values on identical inputs use `1e-8` absolute tolerance. Independently inspect any value near a staffing threshold. Verify workbook content and avoid comparing archive timestamps between systems.
5. Report the actual OS, architecture, interpreter, package lock and versions, Chromium and optional Ollama version, failing cases and reproduction steps. The local acceptance receipt proves the checks only on the machine that produced it.
