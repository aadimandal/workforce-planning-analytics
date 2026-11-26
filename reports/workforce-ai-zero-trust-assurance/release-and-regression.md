# Release gates, execution evidence and residual risks

This assessment is scoped to one local backend process, a private browser/account, model-disabled inference and the protected canonical role/named shadow workflow. Evidence date: 2026-11-26, macOS development host. All application data was synthetic. The historical baseline counts are not substituted for fresh results. Exact logs, JUnit XML, redacted scanner metadata and final delivery identity are retained in `outputs/local-evidence/workforce-ai-zero-trust-assurance/`; those local outputs are deliberately excluded from source distribution.

## Fifteen gate decisions

“Pass, scoped” means the described implementation and bounded local evidence satisfy that engineering gate. It does not establish universal security or authorize a business to provide data. Human and platform gates remain pending.

| Gate | Decision | Evidence / remaining condition |
| --- | --- | --- |
| 1 Threat model | Pass, scoped | Actual boundaries, eight adversary/error categories, OWASP mappings and 36-control test matrix. Privileged local attackers excluded explicitly. |
| 2 Central boundary | Pass, scoped | 106 live method/path entries: 60 allowed, 46 denied. Unknown pilot routes default deny. Workspace/object references, peer/host/origin, session authority and attestation checked server-side. |
| 3 Mathematical approval verification | Pass, scoped | Basic, unparented/parented adaptive and named decisions independently recounted and bound; unsupported/projection/legacy/limit cases refused for new consequential approval. Mutation suite and transactional-state checks. |
| 4 File processing | Pass, scoped | CSV/XLSX allowlist, bounded JSON-only parser protocol, minimized environment, canary/interrupt/duplicate-import checks. Native-code compromise and a complete OS sandbox are not established. |
| 5 Secrets / network | Scoped evidence only | Release-specific scans and finite no-egress observations; disabled server-side providers. No permanent host-wide zero-egress claim. Final source/bundle/archive and synthetic artifact receipts accompany delivery. |
| 6 Failure / cancellation | Pass for supported operations | Real child termination, cancellation/publication ordering, restart and atomic failure tests. Synchronous calculation has a supervised numerical bound, not universal immediate cancellation. |
| 7 Privacy lifecycle | Technical inventory complete; operator gate pending | Minimized pilot fields and pseudonymous-label requirement; deletion checks. Human retention deadlines, independently retained copies and actual permissions require action. |
| 8 Recovery / audit | Pass, scoped | Strict known schema, owner-trusted digest before untrusted restore, exclusive new destination, independent financial/lineage/artifact checks, failed-audit rollback. Local hashes are not privileged tamper proof. |
| 9 Supply chain | Conditional, restricted | Legacy high-severity protobuf environment refused and replaced compatibly. Fresh metadata scans and six SBOMs. Two moderate npm installer findings remain in fixed trusted pre-data build use; 1/44 research proof comparisons unverified and excluded from pilot assurance. |
| 10 User safety | Pass for represented scope | Proposal/approval and wage/payroll distinctions, verified/shortage/uncertain labels, manager confirmation; no schedule publication or employee notifications. Unrepresented mandatory rules stop a pilot workflow. |
| 11 Independent adversarial review | Pass, scoped automated review | Separate reviewer: 13 regression cases plus follow-up backup-boundary review, five confirmed findings, protected-state checks and eight seeded self-consistent repricing mutations. The additional restore finding has its own regression evidence; it is not added to the 13-case receipt. Not a professional penetration test. |
| 12 Protected pilot | Technical profile implemented; authorization pending | Dedicated marked DB, downgrade refusal, 14 attestations, current review period, bounded inputs, disabled models, allowed workflow only. Human truth of statements not certified. |
| 13 Windows / Linux acceptance | **Pending** | Exact cold-install, source/browser, filesystem/resource and recovery packet prepared. No independent execution on either OS is claimed. |
| 14 Release criteria | Conditional for future shadow use | No known unresolved critical/high reachable issue is accepted in the supported pilot. Confidential ingestion remains blocked by unmet human/device/platform conditions; shared/public scope excluded. This is not a claim of absence of undiscovered vulnerabilities. |
| 15 Reproducible release | Exact-candidate receipt governs final acceptance | Frozen eight-file integrity/six browser checks, passing final source regressions and exact flagship. Deterministic ZIP recreation, independent extracted-source execution, build comparison and final SHA/checksum are recorded separately after the final documentation commit. |

## Consequential computations and cancellation inventory

| Operation | Expected scale / bound | Persistence and cancellation |
| --- | --- | --- |
| CSV/XLSX intake | Typical small files complete in seconds; at most two workers, 20-second supervisor wall deadline, 64 MiB normalized output; POSIX CPU 12 seconds and file-size limits; Linux requests 1.5 GiB address space. | Candidate records commit only after complete parse/validation. No interactive import handle; terminate/timeout cleanup and interrupted-import unchanged-state checks. Windows/macOS limitations remain explicit. |
| Basic forecast / adaptive queued plan / guided wage calculation | Bounded pilot inputs; at most four actual queued/running callbacks; normal fixture seconds, supported child stages under 180-second job deadline. One numerical thread. | Real asynchronous cancellation; no immutable run/completed receipt until atomic publication. Completed-first remains completed; cancel-first cannot publish. |
| Synchronous named solve / repair / supported scoped calculation | At most 40 people, 2 sites, 8 roles, 10,000 demand observations, 14 forecast days; supervised pilot numerical deadline 60 seconds. Typical flagship seconds. | No interactive cancellation ID. Child deadline and attestation pre-commit guards prevent late publication. Parent model construction, serialization and OS I/O are not universally preemptible; bounded inputs reduce exposure. |
| Approval / release confirmation | Short SQLite transaction plus independent recount of the bounded saved result. | Explicit manager action; recheck current version, head, release authority, verification and attestation before commit. Audit failure rolls back. No automatic retry implies approval. |
| Exports / source snapshots / offline restore | Bounded workbook/archive structures; offline DB limit 768 MiB, SQL/value/query/copy limits documented in recovery report. | Audit recorded before successful export. Restore creates a new namespace only and cleans its own failed output. No interactive browser cancellation; native filesystem/SQLite work is not a hard real-time guarantee. |
| Operational, frontier and running multi-policy experiments | Different multi-stage formulations and partial artifact boundaries. | Denied by the pilot allowlist. Their ordinary synthetic availability is not clearance for business use. |
| Custom source-registered forecast callbacks | Trusted application code, not upload-registerable. | No safe general preemption of arbitrary in-process callbacks. Not a license to install an unreviewed callback in the pilot. |

Fault cases cover parser/worker termination, blocked IPC, actual solver/deadline expiry, backend restart, cancellation immediately before run persistence, completed-first cancellation, duplicate submissions, concurrent approval/head replacement, stale confirmation, audit-capacity failure, failed transactions and expiry/revocation immediately before publication. State assertions retain approved parents, heads, exact workbooks and obligation ledgers; no incomplete result is described as approved.

## Fresh execution receipts

The final whole suite passed on application/test checkpoint `afe7eb75e97de399beaa0348c3a318ab8aefe5a3`. The later documentation-inclusive package must contain identical application/test bytes; its exact identity and extraction outcome are recorded separately. [Structured regression receipt](regression-summary.json)

| Execution | Actual result / receipt |
| --- | --- |
| Final complete Python suite | **1,339 passed, 25 subtests passed**, 0 failures/errors/skips, 7,265 warnings, 557.30 seconds; `python-final-candidate.log` and `.xml`. JUnit's 1,364 count includes the 25 subtests and is not an additional test total. |
| JavaScript unit tests | 22 passed on the latest frontend; `javascript-release.log`. |
| Frontend production build | Passed after the explicit source-unavailable label, with patched Node/npm; `frontend-build-release.log`. |
| Development browser matrix | 35 passed on the final interface and input-domain code, 2.7 minutes; `browser-development-accepted.log`. |
| Built competition/security/cancellation workflows | 3 passed, 16.4 seconds; `browser-built-final.log`. |
| Protected pilot flagship browser | 1 passed, 15.4 seconds; `pilot-browser-final.log`. |
| Frozen study | All eight protected protocol files matched the frozen SHA; independent archived build and six study browser cases passed, 12.1 seconds. `frozen-integrity.json`, `frozen-build.log`, `frozen-browser.log`. |
| Math/chat/saved-table compatibility | 104 tests plus 8 subtests passed, 49.82 seconds; `math-chat-regression-second.log`. |
| Final input-domain / source-promotion closure | 75 passed, 17.59 seconds, including all 72 dedicated verifier cases; `math-input-domain-second.log`. Recovery/intake/audit integration passed 78 cases, including all 52 recovery cases, in 56.80 seconds; `recovery-domain-final.log`. |
| Complete pre-staging checkpoint | 1,332 tests plus 25 subtests passed at `eb28a2c10dc508572d45e607a9ec704199a2ab07`, 7,265 warnings, 600.30 seconds; `python-full-release.log`. This predates the final official-restore authentication fix. |
| Final restore-staging closure | 85 passed, including all 59 recovery cases, 119 upstream warnings, 49.88 seconds; `recovery-stage-final.log`. A separate reviewer inspected exact-byte authentication ordering and cleanup; `independent-restore-staging-inspection.json`. |
| Parser/network focused | 111 passed, 66.39 seconds; strengthened complete subprocess case passed separately. `parser-network-final.log`, `parser-complete-protocol-case.log`. |
| Pilot plus separate adversarial review | Earlier 22 passed, 17.51 seconds; `pilot-independent-final.log`. After the exponent-overflow correction, the separate reviewer passed 13/13 in 9.00 seconds; `independent-thirteen-receipt.json`. |
| Boundary plus cancellation | 31 passed, 16.49 seconds; `pilot-boundary-integration.log`. |
| Dependency guard and research/oracles | 28 policy cases passed in both new environments; 116 research/oracle checks passed, 4.19 seconds. |
| Bounded new CP-SAT replay | 44 comparisons: 43 proven agreements, 0 disagreements, 1 unverified at 12-second proof limit. Same $458.02 incumbent does not prove optimality; strict all-proven gate did not pass. |

Initial whole-suite failures are retained: `python-full-first.log` ended after 3 failed / 254 passed / 21 subtests. A new verification workbook sheet required a meaningful updated export assertion, and canonical saved-frame column/type restoration needed correction. The completed next attempt (`python-full-final.log`) had 9 failed / 1,286 passed / 25 subtests in 491.06 seconds. All nine failures arose because the stricter recovery JSON check rejected a legitimate confirmed business-intake requirement list. A narrow domain-aware correction and actual confirmation→backup→trusted-reference restore regression passed in a 65-case focused run. The next complete attempt at `ac6bc9659aed3a1db9e69765261653c10a87c713` (`python-full-accepted.log`, despite its provisional filename) had 10 failed / 1,295 passed / 25 subtests in 497.63 seconds. It exposed a second compatibility defect: recovery reconstructed selected/forecast locations instead of the original bound input domain. Exact authoritative-domain reconstruction, future immutable declarations and explicitly nonconsequential classification of unavailable historical context address that defect. Failed attempts are not counted as successful acceptance.

The first later browser attempt (`browser-development-release.log`) was interrupted after a fixture path resolved outside the repository because the runner was launched from the repository root. The suite expects `cwd=frontend`. The corrected command passed all 35 cases; no application assertion was relaxed to correct that invocation error.

## Credential and distribution evidence

Scanners operate only on the requested Git history, source/build snapshot and new synthetic release artifacts. They do not open or copy the owner's active database or unrelated private files. Findings are retained with rule/category, location, line and commit, without matched values. Gitleaks and a separate bounded supplemental scanner inspect overlapping representations; neither establishes that every private value is recognizable as a credential.

Source triage identified two generic-pattern candidates: ordinary prose and the independently confirmed source SHA-256 in the endpoint inventory. These are not active credentials. Evidence scans also identified npm's public registry signature-verification keys; public verification keys are not private signing credentials. Historical widget identifier candidates remain distinct from newly introduced exposure. No scanner rule was disabled to make those reports pass. Final synthetic database/export/backup and exact-package scan outcomes are recorded in the delivery evidence rather than assumed from source-only scanning.

The [separate artifact-coverage supplement](credential-and-artifact-coverage.md) records a stable 290-file synthetic scan, embedded workbook inspection, bounded extraction exceptions and positive controls. Nineteen intentionally seeded canary detections belong to that scanner-positive-control experiment; they are not real credentials or silently suppressed findings. The actual pilot workbook also passed 67 separate artifact checks: exact assignment wages $335 plus $20 cancellation pay equal $355, and all 28 declared ordinary coverage intervals independently recount to zero shortage. The workbook alone does not contain the complete parent/input contexts, so it cannot independently certify the complete three-employee/four-edit parent difference or original source binding. Full API/browser checks supply that additional evidence; the artifact review states its limits. `flagship-workbook-independent.json` retains the workbook hash and exact calculations.

Application-specific inspection additionally found 74 cookie-bearing trace records for two temporary synthetic local sessions. Those are genuine local bearer artifacts kept private and excluded from source distribution; activity was not tested. They are not counted as cloud-key false positives or suppressed to obtain a zero-finding statement. No real owner credential exposure was identified. See `independent-local-session-trace-audit.json` and the supplement's exact scope.

The source packager reads the clean committed Git tree, allowlists known source/documentation paths and six fixed synthetic fixtures, excludes databases, outputs, environment files, caches, model weights and installed runtimes, and audits every included entry. It creates a deterministic ZIP, per-file SHA-256 manifest, exact branch/commit, frozen study SHA and outer checksum. A second creation must produce identical bytes. Verification independently checks duplicate/unknown entries, allowed paths, file hashes and content policy. Extracted-source tests, a fresh frontend install/build and protected browser checks supply additional acceptance; they do not authenticate a checksum received from an untrusted sender. Keep the owner's receipt separately trusted.

## Residual risk register and deployment decisions

| Risk / limitation | Required disposition |
| --- | --- |
| Same-account malware, OS administrator or compromised browser extension can read local authority/data | Private dedicated account/browser and actual device protection; this application is not a security boundary against those attackers. |
| Parser/numerical workers are ordinary processes with trusted native dependencies; numerical IPC uses private trusted pickle | No uploaded pickle, public IPC or untrusted callback registration. Native compromise/complete OS isolation remains outside the claim; public ingestion unsupported. |
| No verified device encryption; Windows ACL/termination and Linux acceptance pending | Obtain actual device assessment and independent returned platform results before confidential ingestion. No OS settings were changed during development. |
| Two moderate npm vendor advisories in the verified installer | Fixed trusted lockfile/build commands before partner data, no arbitrary patterns/packages/exec, no Node runtime server; reassess when compatible fixed installer exists. Do not label the installer vulnerability-free. |
| One new research comparison lacks optimum proof | Preserve FEASIBLE result as unverified; no optimum claim or reliance on that research route for pilot approval. |
| Statistical forecast error and incomplete business rules | Partner-specific backtesting and explicit manager review; no causal, forecast-quality or employment-law certification from feasible schedules. |
| Anonymous capacity is not employee-level feasibility | Use verified named workflow when availability/work rules matter; stop if mandatory requirements cannot be represented. |
| Attestations, opaque IDs and hashes do not establish consent, anonymity, identity or authentic origin | Written partner scope, human custodian and separately trusted backup/distribution references are mandatory. |
| Local audit chain and DB/application marker can be rewritten by a privileged actor | Treat as consistency/scope evidence; no tamper-proof or tenant-security claim. |
| Retained backups, downloads, audit/session metadata and OS snapshots survive ordinary logical deletion | Separate custodians, retention deadlines and retirement procedure; no physical-erasure promise or automatic deletion scheduler. |
| Parent construction, workbook I/O and native storage cannot always be interrupted instantly | Small explicit pilot limits and single-process supervised deployment. Measure real partner scale; refuse unsupported expansion. |
| Finite network probes do not cover every future dependency/process path | Providers remain server-disabled, with loopback binding, exact-origin pilot checks and CSP `connect-src 'self'`; repeat assessment for any change. Inline styles and data/blob images remain permitted. |

| Release category | Recommendation |
| --- | --- |
| Synthetic local testing | Supported within the documented profile and limits. Verify the exact-candidate delivery receipt before accepting a distributed archive. |
| Authorized local shadow pilot | Conditional technical candidate only. Complete written permissions, institutional/device/custodian checks, independent OS acceptance and synthetic recovery drill first; human manager retains operational control. |
| Confidential business-data ingestion | **Not cleared** by this development run; unmet human/device/platform conditions remain blockers. |
| Shared multi-user deployment | **Unsupported**; no user roles, tenant isolation or multi-process authority/cancellation design. |
| Public internet deployment | **Unsupported**; no public deployment hardening or OS sandbox assurance. |

Human actions: Nivedita/teammates run the exact Windows/Linux packet and return actual results; the owner retains the source/checksum and backup references securely; the business and faculty identify the permitted fields, custodian, dates, institutional requirements and incident contact; an authorized operator assesses actual device protection and completes the synthetic restore drill. Any failed scoped release criterion requires remediation or backend exclusion. No push is authorized by this local delivery. Additional expenditure remains **$0**.
