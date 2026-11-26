# Privacy, retention and incident response

The application stores business data on the operator's computer. The default path is `outputs/local/workforce.sqlite`, with SQLite WAL and shared-memory files beside it when present. `WORKFORCE_AI_DB` can select a dedicated private database before startup. New storage directories use mode 0700 and the database uses mode 0600 on POSIX. Windows requires an appropriate private user-directory ACL. Application-level encryption at rest is absent. Use operating-system full-disk encryption and protect account access.

| Data | Need and location | Retention or deletion |
| --- | --- | --- |
| Worker ID, optional display name, eligibility, rates and hours limits | Named assignment and cost calculations, local roster snapshots | Prefer pseudonymous IDs. Keep contact details, medical explanations and unrelated HR fields out of imports. |
| Availability and paid-time ledgers | Enforce work windows and hours, local snapshots | Keep only dates and durations needed by the decision. Reasons for absence are unnecessary. |
| Demand, configuration, imported originals and rejected-row details | Reproducible forecasting and source review, local uploads and datasets | The operator sets a retention window appropriate to the authorized pilot. Delete obsolete workspaces and separately remove exports and backups. |
| Conversations and guided selections | Recover review context, bind explicit changes and provenance | Free text may contain sensitive information. Use short scheduling facts and pseudonymous IDs. Delete a conversation or workspace through the application. |
| Forecasts, rosters, releases, pay obligations, approvals and workbook blobs | Reconciliation and audit, local records | Approved history persists with its source. Workspace deletion removes application records through FK cascades. Follow the partner's authorized retention and incident hold instructions. |
| Browser data | HttpOnly bearer cookie, workspace/mapping IDs, theme and provider choice | API keys are absent from supported browser storage. Use the same browser to reopen local workspaces. Clear browser state when disposing of a test profile. |
| Diagnostics | Local server console, test traces, research receipts and screenshots | Run synthetic tests in disposable databases. Real debugging needs a deliberately redacted receipt. CLI access logs may include identifiers and must be retained privately. |
| Downloaded exports and backups | Operator-selected external files | Deleting the workspace cannot delete already downloaded files, copied ZIPs, backup snapshots or recipient copies. Assign a custodian and deletion deadline. |

SQLite uses `secure_delete` and foreign keys. Deleted pages, WAL contents, SSD behavior, OS snapshots and backups prevent a guaranteed forensic-erasure claim. Startup marks interrupted asynchronous jobs failed so an incomplete run cannot appear approved. Keep the original backup intact when investigating corruption, then restore a copy with the same source and approval records in an isolated environment. Recovery needs the browser cookie or an authorized workspace transfer. Loss of both can make records inaccessible through the UI.

The team profile sends no model requests and collects no application analytics. Optional local inference in another profile uses an installed local model through loopback with cloud features disabled and proxies/redirects disabled. Neither conversation training nor automatic schedule publication occurs in this release. Dependency installations and public advisory queries are separate development traffic.

## Incident procedure

The project owner leads incident decisions, the local operator contains the application, a technical reviewer preserves and examines evidence, and the partner data custodian decides allowed use and notification with the appropriate institutional contacts. No automated external notification is authorized.

| Event | Immediate containment and evidence | Recovery and owner action |
| --- | --- | --- |
| Exposed credential | Stop publication or distribution of affected artifacts. Record location, category, commit/package hash and access window without displaying the value. Preserve a private copy under incident access control. | Owner revokes or rotates through the provider. Verify expiry and scope, review logs, then rescan artifacts. History rewriting requires separate authorization. |
| Unexpected traffic | Stop the process and disconnect its network access if needed. Preserve redacted connection metadata, profile and package digest. | Review provider env and dependencies, rebuild a clean local environment and rerun no-egress cases before restart. |
| Unauthorized read or export | Suspend the affected session or local app. Preserve grant, artifact, access and source identifiers. Avoid copying exposed contents into issue reports. | Review authorization, determine affected records, expire access and ask the owner/custodian to decide notification. |
| Corrupt records or incorrect approved schedule | Pause operational use. Preserve the original database, WAL and relevant workbooks under restricted access. Record the exact source, approvals and error. | Independently reconcile a restored copy. The manager reviews and authorizes any replacement plan and communicates operational changes through the organization's process. |
| Malicious upload | Stop parsing and preserve the hash, rejection status and source receipt privately. Keep the original isolated. | Review parser limits and state deltas. Delete or retain the unsafe specimen according to the incident hold. Revalidate approved input before use. |
| Compromised dependency | Stop the affected runtime, preserve lockfiles, package versions, hashes and advisory IDs. | Rebuild from a trusted source with a reviewed fix, rerun security and mathematical tests, and obtain owner authorization before redistributing. |

Before an authorized shadow pilot, the partner and faculty owner agree data fields, permitted uses, storage device, access list, retention, backups, withdrawal handling and the treatment of reports. The partner retains every real staffing decision. Employment-law compliance, human productivity and real financial effects require separately authorized evidence.
