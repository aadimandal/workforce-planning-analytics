# Partner security statement and platform acceptance

This packet is prepared for a proposed single-site training-facility shadow pilot independent of Sogility. The facility, decision owner, data custodian, device, operating week and permitted-use agreement must be named by the human project team before any real records are supplied. No partner participation or real-data result is asserted here.

## Information for the facility manager

Workforce AI compares possible responses to employee absences. The facility keeps control of its staffing decisions. A manager reviews the selected people, dates, staffing requirements, budget and protected commitments, then explicitly authorizes any release, applicable cancellation pay and final proposed roster. The application records and exports that reviewed decision. Publishing schedules and communicating with employees remain the facility's responsibility.

| Question | Answer for the proposed local pilot |
| --- | --- |
| What information is needed? | Historical demand by site and local time, current requirements and roles, an independently reconciled approved schedule, employee scheduling IDs, relevant qualifications, availability, work limits, approved wage rates or stated assumptions, protected commitments and applicable cancellation amounts. |
| What should be left out? | Contact details, home addresses, medical or family reasons for absence, payroll bank details, identity documents and unrelated HR notes. The facility can supply a scheduling code instead of an employee name. |
| Where is it stored? | On the designated computer in a local SQLite database. The default path is `outputs/local/workforce.sqlite`; the pilot should select its own private `WORKFORCE_AI_DB` path. Uploaded originals, normalized records, conversations, decisions and workbook copies can all be stored there. Parsing and computation may create short-lived files in private temporary directories. |
| Does the application send the business information to AI services? | The required model-disabled profile enforces disabled providers on the server. It requires no external AI credentials. Application runtime traffic is assessed separately from authorized software installation and public dependency-advisory checks. Monitoring covers defined workflows and cannot establish the behavior of every other process or browser extension on the computer. |
| Are employee codes anonymous? | Codes reduce unnecessary identification. A schedule, qualification, wage or availability pattern can still identify a person. Keep the code-to-name mapping with the facility and describe the data as de-identified or pseudonymous where appropriate. |
| What does an audit record establish? | It links an operation to local workspace, version and decision references. The present browser-session mechanism does not establish an individual person's identity. Local integrity checks help detect inconsistencies relative to the retained evidence. A privileged person able to rewrite all local records can also rewrite local integrity metadata. |
| How can records be removed? | Delete the workspace through its menu and verify that its old links cannot reopen records. Session-owned reusable mappings and session metadata remain, along with minimized audit receipts subject to manual retention. Retiring a dedicated pilot requires separate authorized disposal of its database and browser profile. Downloaded workbooks, backup files, device snapshots and recipient copies must be removed separately by their custodian. Physical recovery of deleted storage cannot be ruled out. |
| How are copies protected? | Use a private account, OS disk encryption, a locked managed device and approved local storage. Treat workbook exports and backup snapshots as sensitive records with their own permissions and deletion dates. Avoid automatic cloud-synchronization folders unless the facility separately authorizes that service. |
| What happens if something is wrong? | Pause operational use and report the candidate version, affected decision reference and observed problem to the project owner and facility custodian. Preserve the original records privately. The project owner coordinates technical triage. The facility retains operational decisions and determines applicable notifications with its responsible advisors. The manager reviews any replacement decision before using it. |

The pilot should begin with synthetic files, then a small authorized de-identified snapshot on a protected device. Match the baseline schedule exactly before comparing repairs. Record unsupported requirements and unresolved solver outcomes. The existing app imports roster and availability records, so an existing assigned schedule still needs exact reconstruction and independent reconciliation. The release does not establish employment-law or privacy-regulation compliance, measured productivity, realized savings or complete security. [Prior partner data checklist](../edelman-external-validation/faculty-and-pilot.md) · [Data handling and incidents](../workforce-ai-security-and-privacy/privacy-and-incidents.md)

Before receiving records, complete a short local agreement identifying the site and week, authorized fields and uses, device and operator, data custodian, allowed exports, access list, backup location, deletion deadline and incident contact. The facility may veto any proposed alternative and stop the shadow pilot. Formal research data collection requires the applicable faculty and institutional decisions first.

Authorized local shadow-pilot data remains conditional on that written authorization, verified encryption and account access on the actual device and backup volume, and an actual-device recovery and acceptance drill. Its analytical scope is the independently recounted **named-employee proposal and repair workflow**, with current roster, availability and planning evidence, an exactly reconciled baseline, explicitly represented coverage requirements, and separate reviewed releases, cancellation pay and final approval. The facility must name its decision owner and designated operator outside the application. The local bearer session does not establish their human identities. Basic plans and parented anonymous role revisions still lack a universal independent recount and require further verification before inclusion in the approved pilot. Shared and public deployment remain outside release readiness. [Decision-safety limits](data-lifecycle-and-safety.md) · [Trust and device requirements](trust-and-encryption.md)

## Independent platform acceptance

Windows and Linux acceptance are **pending independent execution**. The tests below must run on the teammate's actual OS, architecture, browser and filesystem. macOS evidence and source inspection cannot establish that these platforms enforce identical process, permission or termination controls.

Start from the audited source ZIP. Verify its SHA-256 against a separately trusted checksum and record `TEAM-CANDIDATE.json`'s full commit. A matching checksum establishes correspondence to that checksum. It supplies no independent assurance of software quality or the checksum publisher's trustworthiness.

Use Python 3.12 and Node.js 24. Follow the [secure local installation](../workforce-ai-security-and-privacy/launch.md) and [candidate distribution instructions](distribution.md), using this candidate's release instructions and constraints. The required runtime settings are `WPA_DECISION_STUDIO_ONLY=1`, `WPA_CHAT_PROVIDER=disabled`, `WPA_GEMINI_ENABLED=0` and `WPA_GEMINI_FREE_TIER_VERIFIED=0`. Set `WORKFORCE_AI_DB` to a new disposable path for platform acceptance. Bind Uvicorn to `127.0.0.1` and use `--no-proxy-headers`.

For Linux, activate the virtual environment and run these source tests from the package root. Source-wide tests cover legacy application modes with `WPA_DECISION_STUDIO_ONLY=0` while providers remain disabled. Restore the mandatory runtime value of `1` afterward. The built-browser security configuration starts its own disposable model-disabled Decision Studio server.

```sh
export PYTHONPATH="$PWD/src" PYTEST_DISABLE_PLUGIN_AUTOLOAD=1
export WPA_CHAT_PROVIDER=disabled WPA_GEMINI_ENABLED=0 WPA_GEMINI_FREE_TIER_VERIFIED=0
export WPA_DECISION_STUDIO_ONLY=0 OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1
python -m pytest -q tests/test_security_boundary.py tests/test_security_files.py \
  tests/test_security_isolation.py tests/test_security_secret_scan.py
python -m pytest -q tests/test_release_parser_isolation.py tests/test_release_audit_backup.py \
  tests/test_release_cancellation.py tests/test_release_numerical_worker.py \
  tests/test_release_request_consistency.py tests/test_release_operational_safety.py
export WPA_DECISION_STUDIO_ONLY=1
npm --prefix frontend run build
npm --prefix frontend run test:e2e -- --config=playwright.security.config.ts
```

For Chromium on Linux, install the browser and the system libraries using the package's Playwright setup instructions. A missing browser library is an installation failure to record. Cancellation tests must preserve and check the prior approved state and distinguish work that completed first from confirmed cancellation.

After creating only synthetic data in `outputs/platform-review/workforce.sqlite`, stop the manual test server and run a recovery drill with new destination names:

```sh
python -m examples.workforce_backup backup outputs/platform-review/workforce.sqlite \
  outputs/platform-review/backup.sqlite --receipt outputs/platform-review/backup-receipt.json
python -m examples.workforce_backup verify outputs/platform-review/backup.sqlite
python -m examples.workforce_backup restore outputs/platform-review/backup.sqlite \
  outputs/platform-review/restored.sqlite --receipt outputs/platform-review/restore-receipt.json
```

The same commands work as one-line PowerShell commands. Existing destinations must be rejected. Run the restored copy with a separate `WORKFORCE_AI_DB` path and check its approved roster, source versions and workbook hashes against the backup receipt. Recovery also needs the original local browser authority or a separately authorized access transfer. Keep the original database and backup until the drill is reconciled. A deliberately restored old backup can contain data deleted after that backup was taken, so the custodian must include backups in the retention policy.

On Windows PowerShell, activate the virtual environment so its `Scripts` directory is on PATH, then use the same source-test profile and paths. Restore runtime mode `1` before launching the application. The independent acceptance result must distinguish unavailable OS controls and skipped tests.

```powershell
$env:PYTHONPATH = Join-Path $PWD "src"
$env:PYTEST_DISABLE_PLUGIN_AUTOLOAD = "1"
$env:WPA_CHAT_PROVIDER = "disabled"
$env:WPA_GEMINI_ENABLED = "0"
$env:WPA_GEMINI_FREE_TIER_VERIFIED = "0"
$env:WPA_DECISION_STUDIO_ONLY = "0"
$env:OMP_NUM_THREADS = "1"
$env:OPENBLAS_NUM_THREADS = "1"
python -m pytest -q tests/test_security_boundary.py tests/test_security_files.py tests/test_security_isolation.py tests/test_security_secret_scan.py
python -m pytest -q tests/test_release_parser_isolation.py tests/test_release_audit_backup.py tests/test_release_cancellation.py tests/test_release_numerical_worker.py tests/test_release_request_consistency.py tests/test_release_operational_safety.py
$env:WPA_DECISION_STUDIO_ONLY = "1"
npm.cmd --prefix frontend run build
npm.cmd --prefix frontend run test:e2e -- --config=playwright.security.config.ts
```

With the manually launched local server running on port 8000, inspect its listener and the selected disposable database.

```powershell
Get-NetTCPConnection -LocalPort 8000 -State Listen
Get-Acl (Join-Path $PWD "outputs\platform-review\workforce.sqlite") | Format-List
```

Use the actual database path selected for the test. Review its directory, backup and temporary-file ACLs as well. Windows ACLs need direct assessment. A POSIX mode reported by a library does not establish effective Windows permissions.

| Acceptance item | Evidence the teammate records |
| --- | --- |
| Loopback binding | On Linux inspect `ss -ltnp` where available. On Windows inspect `Get-NetTCPConnection`. Record that the process listens on `127.0.0.1`, with no wildcard or LAN listener. |
| Browser-origin and Host restrictions | Execute the dedicated local boundary and built-browser security tests. Record response refusal, protected-state checks and the test configuration. |
| Unsupported files and isolated parser | Run the allowlist, workbook and parser-isolation cases. Record worker startup, output/timeout behavior, cleanup, unsupported OS controls and preserved business state. |
| Database permissions | On Linux use `stat -c '%a %n'` for the database and existing sidecars in the disposable folder, expecting private file modes. Review the private parent directory. On Windows examine effective ACLs. |
| Workspace separation | Run stranger, wrong-workspace, warm-cache and deleted-workspace cases. Verify that the unaffected workspace survives. |
| Model-disabled operation | Confirm `/api/chat/providers` reports rules with both providers disabled. Retain the synthetic no-network test outcome and its monitoring limits. |
| Approval and cancellation | Run the current approval and cancellation tests. Confirm distinct terminal outcomes, actual worker-stop behavior where supported and unchanged prior approvals. When work finishes first, record that outcome. |
| Audit, deletion and recovery | Run the audit/recovery cases and a consistent backup into a new private file. Restore into a new disposable path. Verify configuration versions, approved roster lineage, audit checks and workbook digest. Preserve the original source database. |
| Workbook safety and numerical reference | Run the full synthetic flagship and inspect the approved workbook. Expect $315 initial floor, $320 named budget, $355 repair including $20 cancellation pay, zero uncovered intervals and the unrelated protected assignment. |

Record the exact package SHA and archive hash, OS version, architecture, filesystem, Python/Node/browser versions, encryption setting, execution date, test command, result, any skipped case and local receipt location. Keep traces synthetic or deliberately redacted. Mark a control unverified when the platform cannot enforce it. Installation, process limits and cancellation are especially sensitive to OS differences.

The teammate returns a result for each item as pass, fail or unverified, with the observed reason and evidence. Report a wrong write, leaked record, unapproved schedule, budget mismatch or failure to stop work as a release issue. The project owner decides whether a failed platform is excluded or needs remediation. No independent Windows or Linux pass is recorded by this document.
