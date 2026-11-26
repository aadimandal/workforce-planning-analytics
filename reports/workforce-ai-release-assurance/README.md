# Release assurance assessment

November 26, 2026. Local branch `feat/workforce-ai-release-assurance` starts from validated security checkpoint `4920ceff0a07f0bc123866f12cb3f592182ba8bb`. The exact delivered candidate commit and ZIP digest are recorded in `TEAM-CANDIDATE.json`, the checksum sidecar and the final local delivery receipt. Frozen competition study `34e154f97c093e9e3584442ad750d89c58b57f55` remains unchanged.

The sprint strengthens the existing model-disabled, local single-user workflow. It adds actual parser termination, supported numerical cancellation, minimized transactional audit receipts, consistent backup restoration and stronger approval checks. Synthetic testing remains the recommended destination. Real data requires a separately authorized pilot, a verified protected device and the scoped acceptance described below. No complete-security, regulatory-compliance, realized-savings or external-penetration-test claim is made.

| Deliverable | Actual implementation and evidence |
| --- | --- |
| Fresh review and new findings | [Independent review](independent-review.md) records the confirmed duplicate-header mismatch, cancellation races, worker bootstrap failure, IPC supervision gap, audit clock edge and diagnostic privacy correction. It distinguishes prior-checkpoint findings from defects caught while developing the new controls. |
| Isolated file processing | [Parser assessment](parser-isolation.md). Every FastAPI CSV/XLSX intake uses bounded JSON from a supervised child with format allowlists, temporary-file controls and platform-specific limits. The CLI/Streamlit direct reader remains separate. |
| Meaningful cancellation | [Cancellation verification](cancellation.md). Browser controls, owned lifecycle states, actual subprocess termination, transactional publication, concurrent/repeated cancellation, deletion and restart checks. Synchronous named/forecast routes and running multi-policy comparisons remain outside interactive cancellation. |
| Audit and artifact receipts | [Audit design and recovery](audit-and-recovery.md). Transactional categories, opaque local actor references, budget/release/approval/cancellation metadata, capped rejection logging, integrity checks and explicit retention. Hash chains have no independent external trust anchor. |
| Data lifecycle and consequential decisions | [Lifecycle and safety](data-lifecycle-and-safety.md). Storage inventory, deletion cascades, retained session mappings and audit receipts, secure-erasure limits, source/approval validation and remaining verification gaps. |
| Backup and restoration | [Recovery evidence](audit-and-recovery.md). SQLite online backup, new destination only, private permissions, integrity/FK/lineage/artifact checks and exact approved roster/workbook recovery in a fresh interpreter. |
| Trust, authentication and encryption | [Trust assessment](trust-and-encryption.md). Actual bearer authority, same-account trust, device prerequisites and a separate established-OIDC architecture for any future shared service. No homemade shared authentication or custom cryptography was introduced. |
| Independent OS and partner acceptance | [Partner packet](partner-and-platform.md). Minimal fields, device/export/retention agreement, incident reporting and Windows/Linux checklists. Independent platform execution and named partner participation remain pending. |
| Source distribution and dependencies | [Distribution procedure](distribution.md). Exact committed source, file/archive hashes, constraints, inventories, updated advisory checks, package exclusions, local launch and extracted validation. |
| Fresh numerical, security and application checks | [Regression evidence](regression.md). Final receipts preserve the original 89 cases, new focused controls, full application/browser checks, frozen protocol checks and the flagship financial references. Intermediate failures remain distinguished from final results. |

## Current processing boundaries

```mermaid
flowchart LR
    B[Private local browser] --> G[Loopback host and origin gate]
    G --> A[Authorized FastAPI services]
    A -->|Original CSV or XLSX| P[Bounded parser child]
    P -->|Validated scalar JSON| A
    A <-->|Trusted numerical arguments and results| N[Cancellable numerical child]
    A -->|Transactional validated records| D[(Private SQLite and audit receipts)]
    A --> R[Immutable proposal and workbook]
    R --> M[Explicit manager review]
    M -->|Current evidence and approval guards| D
```

The parser has no authority-database handle and the numerical child receives no authority-database path. The parent remains the authority for validation, persistence and approval. These are ordinary process boundaries with documented OS limitations. The diagram represents the supported local FastAPI workflow; standalone legacy modes retain their separate scope.

## Feature classification

| Major capability | Assessment within this release |
| --- | --- |
| Supported FastAPI parser isolation and failure recovery | Working in tested macOS workflows. Linux address-space limits and Windows behavior await execution. Process separation is not an OS sandbox. |
| Interactive basic/adaptive/guided wage cancellation | Working in tested workflows, including real computation and publication races. |
| Cancellation on every expensive route | Partially working. Synchronous routes and already-running three-policy comparisons retain their documented bounds. |
| Transactional local audit and offline retention | Working in focused local tests. Individual human identity and an independent integrity anchor are missing. |
| Consistent offline restore and financial workbook reconciliation | Working in the defined synthetic recovery drill. Real partner procedures and independent platform acceptance are unverified. |
| Workspace deletion and stale-reference denial | Working at ordinary application endpoints. Physical erasure, exported copies and old backups are outside that guarantee. |
| Independent financial approval verification | Partially working. Named schedules and unparented hard-cap role proposals have independent recounts. Basic and parented anonymous role plans retain narrower checks, as detailed in the safety assessment. |
| Shared manager/viewer/admin authentication and tenant isolation | Missing implementation. Future architecture documented, shared release blocked. |
| Application-level database encryption | Missing by design in this sprint. Mature OS encryption is a device requirement and its status on the development host remains unverified. |
| Independent Windows/Linux and external penetration testing | Unverified and pending. |

## Release recommendation and residual risks

| Deployment class | Recommendation |
| --- | --- |
| 1. Synthetic local testing | Ready after the final source/package checks. Use the documented single-process, loopback-bound, model-disabled profile and fictional fixtures. |
| 2. Authorized local shadow-pilot data | Conditional and not cleared for ingestion by this engineering report alone. Name the manager/custodian, approve fields and uses, verify device encryption and access controls, complete actual-device recovery/acceptance, and use a small de-identified snapshot in the independently verified named-schedule workflow. Manually reconcile the existing schedule. Keep publication and employee communication with the business. Broader anonymous approval paths require their remaining verification work. |
| 3. Shared multi-user deployment | Not ready. Genuine identity, workspace ownership, roles, field-level authorization, HTTPS, revocation, tenant isolation and independent verification remain required. |
| 4. Public internet deployment | Not ready. Shared-service controls, mature abuse/resource isolation, operations and an independent deployment/security assessment are missing. |

There is no confirmed unresolved critical or high finding in the tested synthetic single-owner profile. Native parser/numerical libraries retain the OS account's privileges. macOS has no hard parser resident-memory cap and Windows lacks the POSIX resource controls. Source-defined custom forecast callbacks can execute in the parent. Same-account malware or a privileged extension can bypass the local browser model. Ambient OS crash/backup behavior, orphan cleanup after a forced parent kill, real-scale performance, personal accountability and secure physical erasure remain outside the demonstrated guarantees.

A separate historical CP-SAT dependency cache has one high-severity protobuf advisory. It is excluded from the source package's installed runtime and required launch path, whose 65 packages had zero advisory matches. The broader research-test inventory records the finding and its compatible-upgrade requirement. Do not enable that old cache for partner data. [Dependency scopes and actual findings](distribution.md)

The next assurance work should extend independent recount to every approvable anonymous revision and give synchronous named repair/frontier operations explicit cancellable job semantics, followed by independent execution on the intended pilot device. This is separate from introducing a shared service. Model providers, Gemini and hosted CI stayed disabled. No confidential Sogility records or real business data were accessed. No remote push or merge occurred. Additional expenditure was **$0**.
