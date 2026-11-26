# Credential and synthetic-artifact coverage supplement

This is a separate automated review of release-specific scanner coverage. It is not a professional penetration test or a claim that every credential format is detectable. The reviewer used only the explicitly authorized synthetic tree `/private/tmp/workforce-zero-validation-2ykb65pp`, a new synthetic scanner-control directory and the new redacted release evidence. The owner's active database, personal environment configuration and actual credentials were not opened. No candidate was tested against a provider. Reports contain categories and locations, never matched values or excerpts.

## Retained synthetic data and workbook coverage

The stable inventory scan covered **290 files / 42,213,624 raw bytes**: 179 SQLite databases, 98 SQLite sidecars, seven JSON files and six text files. Every selected raw file was pattern-scanned. New temporary copies included existing sidecars, allowing committed WAL content to be read without changing a source database.

The scanner opened only those private copies with the restore reader's restricted read-only SQLite connection. It compared table definitions with the developer-owned schema manifest and queried only matching ordinary tables. It inspected **14,521 text/BLOB cells** and **117 embedded ZIP workbooks**, representing 117 unique archives and **2,249 archive entries**. This matters because scanning SQLite raw bytes alone does not expose compressed workbook XML. Standalone CSV/XLSX/ZIP formats were included in the selection policy; none existed in this retained-tree inventory. Database-shaped backup copies were included as SQLite artifacts.

There were **zero recognized credential candidates and zero size/archive/source-change limits** in this stable scan. There were two explicit content-extraction exceptions: the deliberately corrupt `corrupted.sqlite` fixture from each of two test runs could not be queried. Their raw bytes were still scanned. Thirty-eight table definitions did not match the trusted manifest and were not executed or queried; they included research checkpoint tables and intentionally changed/extra/virtual-table fixtures. Their raw database bytes were scanned, but compressed content in such unsupported tables is not claimed to have been extracted. No arbitrary uploaded SQL, schema program or virtual table was executed to improve scan coverage.

A separate supplemental scan covered **36 generated synthetic environment/probe-script fixtures / 5,384 bytes**, including both `synthetic.env` files, with zero candidates or limits. Extensionless node compilation caches, generated JavaScript caches and Python bytecode are outside this application-data inventory. Source, frontend bundle, log, Git-history and distributed-package scans are separate release-owner receipts; this database scan does not stand in for them.

The first artifact-scanner attempt encountered an ephemeral parser file removed during live validation and stopped. The corrected live scan recorded one changing source database rather than claiming a stable snapshot. Both are retained. The stable repeat above occurred after that full test process ended and recorded no source changes. Temporary outputs can later be removed or replaced; these counts describe this receipt's retained inventory, not every historical byte ever written.

Evidence under `outputs/local-evidence/workforce-ai-zero-trust-assurance/`:

- `independent-synthetic-artifact-scan.json` and `independent-synthetic-artifact-scan-stable.log`: stable inventory, per-database hashes, query/extraction coverage, exceptions and findings.
- `independent-synthetic-artifact-scan-live.json` and the earlier scan logs: explicitly limited live attempts.
- `independent-synthetic-environment-scan.json`: the additional generated environment and script files.
- `independent_artifact_scan.py`: the coverage implementation, excluded from source distribution with the other local evidence.

## Controlled positive checks

A new, entirely synthetic positive-control directory tested the same coverage routine against an intentionally invalid credential-shaped marker. The fixtures comprised a standalone workbook, a trusted-schema SQLite table containing both text and compressed workbook cells, a second committed row retained in WAL, and a SQLite backup copy. The scanner extracted both committed rows from the sidecar-aware database copy and both rows from the backup, recognized the standalone and embedded workbook markers, and emitted **19 metadata-only candidate records** with zero limits. Repeated raw/text/compressed representations explain why the count exceeds the number of marker sources.

These are deliberate scanner canaries, not active credentials. The marker was generated locally, was not used for authentication and was never sent anywhere. Its value does not appear in the scanner receipt. The `fixture_marker` flag is triage metadata: it does not suppress findings or exempt every marked string from distribution review. Evidence is `independent-credential-canary-controls.json`.

## Public verification material and other generic candidates

Gitleaks' two evidence candidates were independently mapped, by JSON field and line metadata only, to the `key` values in npm's public registry verification-key response. Both records declare ECDSA public-verification key types; the corresponding signature-verification receipt reports all inspected package signatures verified. These public verification keys are not private signing keys or active API credentials. No private key material was identified in those candidates. The separate receipt is `gitleaks-evidence-public-key-triage.json`; matched values and excerpts remain omitted.

The release owner's final source snapshot had two different generic-pattern candidates: explanatory prose and an independently checked source-file SHA-256 in the endpoint inventory. Historical widget identifiers and newly tracked report candidates must retain their own history triage; the existence of false positives is not a basis to report zero scanner alerts. No rule was disabled to hide these candidates.

These checks establish bounded pattern and compressed-representation coverage. They cannot establish credential validity, recognize every confidential business value, prove absence of unknown secrets, erase retained copies, or protect against a privileged process rewriting data and receipts together. Any actual active-credential candidate would still require redacted owner review and distribution blocking pending owner-led revocation or rotation.

## Application-specific browser-session artifacts

After the final 1,339-case run, the release owner reran the same coverage implementation on the stable retained synthetic tree. This repeat covered **612 files / 1,420,241,838 raw bytes**, including 364 SQLite files and 229 sidecars; **1,002,152 text/BLOB cells**, 10,442 embedded ZIP cells, 680 unique embedded archives and 196,272 archive entries. It reported zero recognized credential findings, zero size/archive/source-change limits and zero changed source files. Five deliberate non-SQLite/corrupt fixture files could not be queried; their raw bytes were scanned. Forty-eight unsupported table definitions were not queried or executed. The separate receipt is `synthetic-artifact-final.json` and its `.log`. This repeat was executed by the release owner, not relabeled as independently authored review.

A separate reviewer inspected three retained failed/interrupted browser trace ZIPs and fourteen plain artifact JSON files for this application's `wpa_session` format. It found **74 parsed cookie-bearing records representing two distinct temporary synthetic session values**, with no scan limits. Values and token hashes were not emitted. These are actual local bearer artifacts, not cloud-key false positives. Their activity was not tested or replayed; no owner browser profile or database was opened.

All records belonged to the disposable synthetic browser workflow. The trace paths are Git-ignored and excluded from the source package's allowed release contents; output paths and ZIP artifacts are additionally refused by the packager. The task's local evidence directory is owner-private on the tested POSIX host. Retain those diagnostics privately and exclude them from team source distribution. Real-business browser traces would need separate protected handling and minimization. Generic cloud-secret scan results cannot be used to claim that browser traces contain no authentication material.

The metadata-only receipt is `independent-local-session-trace-audit.json`. This supplemental inspection does not establish credential expiry or permanent absence of other session representations.
