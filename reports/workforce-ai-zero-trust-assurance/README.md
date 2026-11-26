# Restricted business shadow-pilot security closure

Assessment date: 2026-11-26. Local branch: `feat/workforce-ai-zero-trust-assurance`. Baseline: `0f346f194cbddd2da0fe6dbd6ef5867c29816e5c`. Frozen study: `34e154f97c093e9e3584442ad750d89c58b57f55`, preserved. First implementation checkpoint: `23956f1db1f85bd979bf402996abb7ca670a9460`. Final application/test checkpoint: `afe7eb75e97de399beaa0348c3a318ab8aefe5a3`. The later source package's `TEAM-CANDIDATE.json` and separately retained delivery receipt identify the exact documentation-inclusive commit and every distributed file; this document cannot include its own final Git hash without self-reference.

The candidate supports synthetic local testing and provides a restricted technical profile for a later authorized local shadow pilot. **Confidential ingestion is not cleared.** Actual partner permissions, institutional review, device encryption, recovery practices and independent Windows/Linux execution remain human release gates. Shared multi-user and public internet deployment are unsupported. This is scoped engineering evidence, including a separate automated reviewer, not security certification or a professional penetration test.

## What changed and what was discovered

| Finding | Actual impact and disposition |
| --- | --- |
| Incomplete anonymous decision verification | Known high analytical-integrity release blocker. Basic and parented approvals now require independent assignment recount, exact input/result binding and transactional revalidation. Projections, stale records, unauthorized shortages and unproved incumbents cannot become new approvals. |
| Protected wages omitted in uncapped strict revision proof | Confirmed baseline $45 displayed wages / $25 proof, including a protected $20 shift. Corrected to $45 / $45. This was a financial-provenance defect, not a demonstrated numeric-cap bypass. |
| Large-value relative tolerance | Baseline verifier accepted a one-cent reporting error at $12 million. Fixed absolute display comparisons and exact budget accounting reject it. |
| Recovery accepted arbitrary persistent schema | Baseline accepted a harmless extra view and trigger. A trusted 86-object schema manifest now rejects unknown/modified objects before business queries. Official untrusted restore additionally requires a separately trusted owner digest. |
| Missing retained artifacts | Recovery's inner join/missing-table skip could omit an object from receipt checks. Missing objects and missing feature-table groups now fail reconciliation. |
| Restore authenticated a mutable pathname | Separate review confirmed an accepted source path could supply different internally valid bytes during copying while matching the trusted digest before and afterward. This conditional medium integrity gap requires another writer controlling that path; no other-user or network-share attack was performed. Official restore now authenticates a new private staged copy before SQLite opens it. |
| Conflicting workspace references in the initial new pilot boundary | Separate automated review reproduced a query/body scope mismatch admitting an expired workspace's job. Every discovered object/workspace reference must now agree; rejection preserves protected state. |
| Closed-scope check in the initial new verifier | Separate reviewer found an early return that skipped protected-parent checks. The ordinary rolling engine already refused the case; the independent verifier now also rejects it. |
| Connection-peer omission | Host/origin validation alone lacked peer defense if launch binding was wrong. Nonloopback ASGI peers are now refused; the controlled case was synthetic, not an attack against another machine. |
| Parser parent protocol gap | Parent validation accepted values beyond XLSX cell limits and malformed typed values even though the real child was stricter. Parent and child now enforce the bounded protocol. |
| JSON exponent overflow | Separate review confirmed nested `1e999` values in ignored pilot request fields could pass the boundary and create a workspace. Central finite-float decoding now refuses them. The offline JSON verifier received the same correction. The demonstrated gap did not change wages or obligations. |
| Vulnerable research/tool environments | Legacy protobuf 6.31.1 is refused. New compatible production/research environments and checked runtime guards replace accidental cache use. Node, npm and pip installers were refreshed. Two moderate npm vendor advisories remain under restricted build-only use; see the dependency report. |
| Legitimate recovery compatibility failures during fresh regression | Strict validation initially rejected supported saved-table encodings and confirmed-intake JSON. Positive end-to-end recovery cases and narrow, schema-aware corrections preserve strict ambiguity and arithmetic checks. Intermediate failures remain in the local receipts. |
| Location-domain reconstruction in offline verification | A broader run exposed valid multi-site/closed-scope histories being rejected because recovery used forecasted or selected locations rather than the domain originally bound. Producers now retain the declared domain and recovery reconstructs authoritative source locations. Source-less exploratory evidence is separately classified and cannot support consequential approvals. |

Full reproduction conditions, severity justification, exact limitations and test paths are in the linked reports. Some findings were defense gaps in new code caught during this closure; they are not presented as historical exploits. No remote SQL-upload endpoint, actual external disclosure or numeric hard-budget bypass was demonstrated.

## Required deliverable map

| # | Deliverable | Authoritative artifact |
| --- | --- | --- |
| 1 | Threat model | [Threats and boundaries](threat-model-and-boundaries.md) |
| 2 | Central boundary / endpoint inventory | [Live route inventory](endpoint-inventory.json), [pilot implementation](../../backend/pilot_profile.py) |
| 3 | Threat-to-control-to-test evidence | [36-control matrix](threat-control-test-matrix.csv) |
| 4 | Independent mathematical verification | [Method and workflow coverage](mathematical-verification.md), [role recount](../../backend/role_verification.py), [receipts](../../backend/verification_receipts.py) |
| 5 | Invalid-result rejection | [Dedicated verification cases](../../tests/test_zero_trust_verification.py), [separate reviewer](../../tests/test_zero_trust_independent.py) |
| 6 | Parser isolation | [Parser and network assessment](parser-and-network.md) |
| 7 | Credential / network audit | [Database, archive and credential coverage](credential-and-artifact-coverage.md), [release evidence](release-and-regression.md), [network limits](parser-and-network.md) |
| 8 | Cancellation / failure injection | [Operation inventory and release gates](release-and-regression.md), [prior cancellation implementation](../workforce-ai-release-assurance/cancellation.md) |
| 9 | Complete lifecycle / deletion | [Authoritative storage inventory](privacy-and-partner.md) |
| 10 | Backup and restoration | [Untrusted recovery and financial reconciliation](recovery-and-audit.md) |
| 11 | Dependency remediation | [Affected versions, applicability and provenance](dependencies.md), [production pins](production-constraints.txt), [research pins](research-constraints.txt) |
| 12 | SBOMs | [Production Python](production-python-sbom.cdx.json), [research Python](research-python-sbom.cdx.json), [optional frameworks](research-framework-sbom.cdx.json), [frontend](javascript-sbom.cdx.json), [npm installer](build-installer-sbom.cdx.json), [pip installer](pip-installer-sbom.cdx.json) |
| 13 | Operational user safety | [Manager explanation and restrictions](privacy-and-partner.md), [verification labels](../../frontend/src/verification-status.tsx) |
| 14 | Independent adversarial findings | [Separate automated review](independent-review.md) |
| 15 | Protected pilot configuration | [Profile, attestations and enforceable limits](privacy-and-partner.md), [backend](../../backend/pilot_profile.py), [browser panel](../../frontend/src/pilot-panel.tsx) |
| 16 | Independent Windows/Linux acceptance | [Exact instructions and blank result template](platform-acceptance.md) |
| 17 | Partner-facing privacy statement | [Business statement, human duties and incident response](privacy-and-partner.md) |
| 18 | Fresh regressions | [Actual results and intermediate failures](release-and-regression.md), [structured source regression summary](regression-summary.json) |
| 19 | Residual risks | [Scoped register](release-and-regression.md) |
| 20 | Release-blocking decisions | [Fifteen gates and five deployment categories](release-and-regression.md) |

## Supported behavior and restrictions

| Major feature | Status in the restricted pilot |
| --- | --- |
| Canonical demand intake, versioned approval, bounded local forecasts | Working in synthetic tests; forecast validity for an actual partner remains unverified. |
| Anonymous role plans and protected role revisions | Working with complete assignment recount; role capacity does not prove employee-level feasibility. |
| Named roster, availability, protected repair and exact cancellation obligations | Working for the represented schema and bounded scope; manager approval is explicit. |
| Independent result/input binding and final approval transaction | Working; feasibility/accounting verification is separate from reliance on solver-reported optimality. |
| Authorized shortages | Working only with explicit supported policy and distinct verification label; never disguised as full coverage. |
| Synchronous bounded planning | Partially working for cancellation: supervised numerical deadline and persistence guards, no interactive handle. |
| Supported asynchronous planning | Working cancellation, restart and atomic publication within the tested single-process design. |
| Safe CSV/XLSX processing and values-only exports | Working within tested limits; process isolation is not a complete OS sandbox. |
| Restore and minimized local audit | Working for trusted-reference offline recovery; no privileged-attacker-proof origin or tamper guarantee. |
| General attachments, raw mapping, operational/research approval, frontier and multi-policy experiments | Excluded server-side. They remain separate synthetic development capabilities. |
| External model inference and credential-based providers | Disabled server-side; no models downloaded. |
| Independent Windows/Linux acceptance and actual device protection | Unverified; executable packet prepared for teammates. |
| Automatic legal compliance, full employment-rule coverage, physical erasure, automatic retention deletion | Missing or unsupported; do not infer them from successful optimization or attestations. |
| Shared identities/roles, tenant isolation and public deployment | Unsupported. |

Use the [current installation and secure launch packet](platform-acceptance.md), including exact patched tool versions, separate marked database, loopback binding and model-disabled startup. A marked pilot database cannot be reopened in an ordinary unprotected profile. Fourteen confirmations are operator statements; their acceptance does not certify consent or device security.

All work used authorized local application endpoints, disposable synthetic records and public dependency metadata. No Sogility records, owner database, credentials or OS security settings were changed. No push, merge, hosted Action, external inference, paid service or model download was performed. Additional expenditure: **$0**.
