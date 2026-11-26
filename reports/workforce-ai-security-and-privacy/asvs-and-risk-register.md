# ASVS applicability and risk register

This is a scoped assessment against selected ASVS 5.0.0 requirements. It records observed controls, direct adversarial checks and exceptions for a local HTTP application. Full ASVS level coverage and formal certification have not been assessed. Requirement text and numbering were checked against the official v5.0.0 source. [ASVS v5.0.0](https://github.com/OWASP/ASVS/tree/v5.0.0/5.0/en)

| ASVS reference | Applicability and observed evidence | Status |
| --- | --- | --- |
| V1 1.2.1, 1.2.2 | React text rendering and structured API links. Browser canary stayed text, security headers constrained execution. | Tested examples, no complete frontend proof |
| V1 1.2.4 | Scoped parameterized SQL values, internal fixed identifiers and bounded placeholders. Direct identifier, name and payload attacks checked stored state. | Passed defined tests |
| V1 1.2.5, 1.3.2 | No runtime shell, SQL execution or Python tool exposed to chat. Model proposals go through typed tool contracts. | Source review and injection probes |
| V1 1.2.10 | Primary Excel exports force literal string types and preserve numeric fields. Legacy CSV escapes spreadsheet triggers. | Workbook fixtures and financial reconciliation |
| V1 1.3.6 | Optional Ollama accepts loopback endpoints only with proxies and redirects disabled. Team mode blocks providers before invocation. | URL tests and no-network canary run |
| V2 2.1.3, 2.2.1–2.2.3 | Required fields, dates, configured entities, workload bounds, original material clauses and source revisions are server validated. | Direct API and mathematical regressions |
| V2 2.3.1, 2.3.3, 2.3.4 | Exact releases and current confirmations, transactional writes, failed-upload rollback, stale and duplicate financial tests. | Passed defined tests |
| V3 3.2.1–3.2.2 | JSON MIME, download dispositions, nosniff, React text nodes and values-only XLSX. | Browser and API checks |
| V3 3.3.2, 3.3.4 | SameSite=Lax and HttpOnly cookies, server stores only digests. | Local browser tests |
| V3 3.3.1, 3.4.1 | Secure-cookie transport and HSTS require HTTPS. Local loopback HTTP has a documented deployment exception. | Future hosted requirement |
| V3 3.4.2–3.4.6, 3.5 | Fixed development CORS origins, separate Origin/Host check, CSP and framing/referrer controls. | Direct foreign-Origin and real browser canary checks |
| V5 5.1.1, 5.2.1–5.2.3, 5.2.5 | Supported file types, MIME/content correspondence, compressed/expanded limits, archive members, XML limits and symlinks. | Adversarial file fixtures |
| V5 5.3.1–5.3.3, 5.4.1–5.4.2 | Originals stored as database blobs. No supplied path is extracted or executed. Internal UUID references and safe download names. | Path and archive probes |
| V5 5.4.3 | No antivirus scanning or detonation service. Values-only input preflight reduces supported content. | Residual, explicitly outside coverage |
| V8 8.2.1–8.2.2, 8.3.1 | Session grants and server-side object checks for workspace, chat, runs, snapshots and exports. | Cross-session and wrong-workspace tests |
| V8 8.4.1 | Genuine multi-tenant or shared-instance authorization has not been established. | Hosted or shared use requires a new release gate |

Control descriptions and evidence are local findings. ASVS is the organizing reference. [Encoding and sanitization](https://github.com/OWASP/ASVS/blob/v5.0.0/5.0/en/0x10-V1-Encoding-and-Sanitization.md) · [Business logic](https://github.com/OWASP/ASVS/blob/v5.0.0/5.0/en/0x11-V2-Validation-and-Business-Logic.md) · [Web frontend](https://github.com/OWASP/ASVS/blob/v5.0.0/5.0/en/0x12-V3-Web-Frontend-Security.md) · [File handling](https://github.com/OWASP/ASVS/blob/v5.0.0/5.0/en/0x14-V5-File-Handling.md) · [Authorization](https://github.com/OWASP/ASVS/blob/v5.0.0/5.0/en/0x17-V8-Authorization.md)

Severity uses local impact and reachable attack conditions, with likelihood assessed qualitatively. It is an engineering rating and supplies no CVSS certification.

| ID | Finding and STRIDE threat | Initial severity and likelihood | Remediation and remaining scope |
| --- | --- | --- | --- |
| S01 | Foreign-Origin POST and hostile Host accepted by baseline. Spoofing, tampering and local request forgery. | Medium in the local deployment. The baseline reproduced unauthorized record creation. Owner-data disclosure or an owner schedule modification was not reproduced. | Host allowlist, Origin and Fetch Metadata rejection precede session middleware. Browser and direct API replays preserve state. Same-account native processes remain trusted-local threats. |
| S02 | A rejected SQL-file upload advanced candidate revision and paused the valid dataset. Tampering and availability. | Medium, easy for any authorized uploader. | Parse before replacement, transactional mutation and revision recheck. Failed uploads preserve exact workspace state. |
| S03 | ActiveX XML parts and oversized XLSX text could pass the container reader. Disclosure or execution if later served to another interpreter, and resource use. | Low, conditional downstream exposure. No code execution was observed. | OOXML part/relationship allowlists, active-content and symlink rejection, bounded cells. Literal export checks complement parsing. |
| S04 | Requests, job submissions and role MILP stages lacked complete admission/time bounds. Denial of service. | Medium in the local trust model. | Request size/concurrency limits, four pending asynchronous jobs, bounded model preparation and 20-second role MILP stages. Storage threshold leaves read/delete available. Forecast library CPU and OS resource isolation remain limited. |
| S05 | Missing global CSP/Host boundary and API documentation exposed by default. Disclosure or malicious browser context. | Low independently, compounding S01. | CSP/nosniff/referrer/frame policies, docs disabled and development bind set to loopback. |
| S06 | Existing SQLite file mode could stay permissive and final database pathname could be a symlink. Disclosure or overwrite. | Low in this local trust model, requiring filesystem access. | Enforce private database mode, reject database/WAL/SHM symlinks. OS account and private-parent ACL remain prerequisites. |
| S07 | Installer dependency advisories and sensitive local development artifacts. Supply-chain and accidental disclosure. | Installer advisory and local-only sensitive-artifact classification are in the supply report. | Patch the installer, pin tested direct dependencies, inspect SBOM and gate source publication with a redacted scanner. [Dependency and credential audit](credentials-and-dependencies.md) |

No SQL injection, arbitrary filesystem execution, cross-workspace read or unauthorized financial approval succeeded in the defined adversarial suite. That result is limited to the exercised paths and fixtures. Further testing is required for shared deployment, different operating systems, real user practices, third-party library attacks and sustained resource pressure.
