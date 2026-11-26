# Security release gate and remediation inventory

The security gate applies to a private local operating-system account, a private browser profile and the model-disabled Decision Studio. It evaluates the documented synthetic workflows, parser limits, authorization checks and source package. Independent local testing is the intended release destination. Shared or hosted operation still requires genuine identity, authorization, TLS, operational isolation and a separate review.

## Changes implemented

| Area | Remediation | Evidence |
| --- | --- | --- |
| Browser and localhost | Allowlisted loopback Host, matching or fixed development Origin, Fetch Metadata rejection, JSON or multipart request types, headers, disabled API docs and explicit development bind. The Windows launcher uses the model-disabled mode and disables forwarded-header trust. | `backend/local_security.py`, browser security spec and direct-boundary tests |
| Request and queue pressure | Read and count the complete body before invoking mutating endpoints. JSON is limited to 2 MiB, multipart envelopes to 26 MiB, the complete body has a 15-second deadline and at most 16 requests are active per process. Four asynchronous jobs may be queued or running. | Oversized fixed and streamed payloads, body deadline and queue rollback tests |
| Storage pressure | Mutations pause at 512 MiB of database plus sidecars or below 256 MiB of free space. Reads and deletes remain available. In-flight transactions can exceed an admission threshold temporarily. | Reduced-threshold refusal and exact no-write assertion |
| Mathematical resource bounds | Role models stop at 20,000 ordinary or fixed requirements, 50,000 candidate shifts and two million coverage coefficients. Three role MILP paths have 20-second per-stage limits. Existing named-roster, frontier and employee limits remain. | Over-bound fixture, reduced-limit construction probes and injected solver-timeout tests |
| Files and exports | Extension/MIME/content checks, safer XML/ZIP parts and relationships, cell bounds, rejection before mutation with atomic replacement, literal rejection workbook. | Baseline and remediated malicious files, archive/text timings, exact database digest and typed-cell checks |
| Database filesystem | Regular private database files and sidecars, no-follow descriptor checks, secure_delete and foreign keys. Permission changes tolerate SQLite removing idle WAL files. | Permission, symlink, concurrent read/write and full browser regressions |
| Credentials and dependencies | Redacted local scan, source-package gate, two SBOMs, pip installer patched and exact tested direct dependency constraints. | Gitleaks, package-pattern checks, advisory receipts and scanner tests |
| Privacy and recovery | In-app local-storage/deletion explanation, pseudonymous pilot fields, explicit export and backup lifetime, incident roles and evidence preservation. | Guide UI and privacy/incident policy |

The request limit bounds one process. It is not a robust public rate limiter. Forecast fitting and valid maximum-size parsing still run inside application threads. There is no interactive cancellation endpoint. Stopping the process interrupts work, and startup marks incomplete asynchronous jobs failed. No partial or timed-out result is eligible for schedule approval. CPU/memory quotas, parser process isolation, disk-quota enforcement and operational-scale latency remain deployment work.

## Security test coverage

The defined adversarial coverage exercises extension and MIME disguises, SQL/executable filenames and signatures, traversal, XLSX formulas, XML entities, external links, active parts, archive size/count/path/structure, text limits and exact no-state-change rejection. It also covers SQL-shaped resource IDs, stranger and wrong-workspace reads and writes, cached downloads after workspace deletion, incorrect and stale fingerprints, duplicate or unrelated cancellation pay, retained commitments, hard-cap failure, typed tool rejection, canary disclosure, arbitrary URLs, provider flags and loopback URL confusion.

Twelve hostile HTTP prompts ran under a Python DNS/socket blockade established before importing the app. The synthetic seed, mathematical calculations, approvals and workbook read also occurred under that guard. Providers remained disabled despite client requests and synthetic provider environment flags. A separate real browser test recorded only local requests, rendered stored HTML-like text literally and tried a state-changing fetch from another origin. Application-level monitoring does not establish what every native library, other process, extension or OS service might transmit.

The complete model-disabled flagship retains the $315 initial floor, $320 approved named budget, $355 minimum repair with $20 cancellation pay, zero uncovered intervals and the unrelated protected shift. It checks the approved workbook's actual types and arithmetic. All final pass counts and exact candidate/package identity appear in the delivery receipt and tool logs in `outputs/local-evidence/workforce-ai-security-and-privacy/`.

The first broad run exposed a race introduced by checking an idle WAL pathname before chmod. A sidecar could vanish after the check, causing a request failure. The fix applies permissions through a no-follow file descriptor and tolerates missing idle sidecars. A four-thread, 32-transaction regression and the API suite passed after the correction. The failed browser traces and stopped intermediate Python run are retained as synthetic development evidence.

| Final check | Actual result and receipt |
| --- | --- |
| Full Python regression after the WAL correction | 1,059 passed and 25 subtests passed in 312.98 seconds. Pytest counted 7,790 warnings. `python-full-final.log` |
| Dedicated adversarial suite on final source | 89/89 passed in 16.45 seconds. `security-final-source.log` and `security-final-cases.xml` record each case and assertion outcome, including the final complete-body deadline check added after the full run. |
| Existing development Chromium workflows | 34/34 passed in 2.1 minutes. `browser-development-final.log` |
| Built application and browser attack | 2/2 passed, covering the complete flagship and literal stored text, security headers, foreign-origin write refusal and local request observations. `browser-built-race-fixed.log` |
| Frontend unit tests and production build | 22/22 passed. TypeScript and Vite completed. `js-tests-final.log`, `frontend-build-final.log` |
| Exact frozen competition study | Six Chromium engineering checks passed on an untouched archive of `34e154f`, and eight protocol checksums matched. `frozen-browser.log`, `frozen-checksums.log` |
| Reachable history credential audit | 107 commits, 45 refs and 1,113 blobs. Eleven generic matches were reviewed as widget identifiers. `gitleaks-all-remote-history.json`, `gitleaks-all-remote-triage.json`, `credential-all-remote-history.json` |
| Dependency audit | OSV found no advisory matches in 65 installed Python packages after the pip-only update. npm audit found none in 123 entries. `pip-audit-final.json`, `npm-audit.json` |

The security browser check requires the built FastAPI server, which supplies its browser policy. A development-server execution correctly exposed that the HTML document from Vite carries a different policy. The default browser matrix now explicitly excludes that one production-policy test, and the dedicated security configuration runs it with the real built application. Both configurations retain their other intended tests.

## Release criteria and remaining requirements

| Criterion | Evaluation |
| --- | --- |
| Active secrets in audited release files | No confirmed active external credential. A stale local Vite token remains in an excluded historical trace. Final package candidates fail closed on scanned credential formats. |
| Unauthorized external inference | Zero attempts observed under the selected Python blockade and local-only browser check. Team mode enforces disabled providers server-side. |
| Arbitrary SQL, filesystem access, uploaded execution | No successful attack in the defined probes. Dynamic SQL sites were independently inspected and values remain bound. |
| Workspace disclosure or unauthorized approval | No successful bypass in the defined direct tests. Exact protected-state hashes stayed unchanged for rejected operations. |
| Hard cap, cancellation pay and protected work | Independent small financial cases and the flagship reconcile the exact floor, obligation count and inherited protection. |
| Critical or high findings in the supported workflow | No unresolved critical or high finding identified by this review. Medium browser-origin, rejected-upload and resource findings were addressed. Findings and tested limitations remain in the register. |
| Human and cross-platform validation | External penetration test, independent manager usability, cold Linux/Windows runs, shared deployment and real business-data practices remain unperformed. |

Real-business ingestion requires written partner authority, applicable faculty/research decisions, a private and encrypted device, constrained data collection, baseline reconciliation and the partner's explicit control over decisions. The present release supports preparation and independent review of that local shadow workflow. It establishes no employment-law compliance, realized savings or universal security claim. [Privacy and incident policy](privacy-and-incidents.md) · [Independent review](independent-review.md) · [File assessment](files-and-exports.md) · [Credential and dependency audit](credentials-and-dependencies.md)

All security work used the authorized local application and disposable synthetic databases. Public advisory queries contained package names and versions. No external inference or confidential Sogility data was used, no external organization was attacked, and no branch was remotely published. Incremental expenditure was **$0**.
