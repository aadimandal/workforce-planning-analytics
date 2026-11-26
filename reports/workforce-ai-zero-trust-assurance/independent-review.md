# Separate automated adversarial review

This pass reviewed the new assurance implementation on `feat/workforce-ai-zero-trust-assurance`, starting from `0f346f194cbddd2da0fe6dbd6ef5867c29816e5c`. The reviewer was a separate automated agent that had not authored the production controls. It inspected the new pilot gateway, request/session ordering, mathematical receipts and recounts, authoritative named-approval reconstruction, worker boundaries and offline restoration path. Reproductions and new regression assertions were developed separately from the controls' authors. Production fixes were implemented by the primary and mathematical-verification agents.

This is development-team automated review. It is not an external professional penetration test, independent Windows/Linux execution, complete ASVS assessment or certification. All execution used a new disposable database, fictional records, the patched production interpreter and disabled providers. No owner's active database, real credential, confidential Sogility record or third-party infrastructure was tested.

## Confirmed finding IR-01 — conflicting workspace references bypassed a pilot condition

**Severity: medium.** The same authorized local browser owned two synthetic workspaces. Workspace A had an active pilot attestation. Workspace B had valid approved planning input but an expired attestation. The ordinary `POST /api/jobs` for B correctly returned 428. Adding `?workspace_id=A` while retaining JSON `workspace_id=B` returned 202.

The pilot gateway had selected the query workspace, while the application handler selected the JSON workspace. Direct inspection of the disposable database found **one new job and one new immutable planning run in expired B**, with the job completed. Ordinary result polling for B remained blocked with 428. This was a genuine scoped-pilot policy bypass. It did not demonstrate cross-session access, another person's identity compromise or access to a workspace the bearer did not already own.

The correction reconciles path, query and body workspace references and applicable dataset, planning-input, run, snapshot, conversation and change-review owners. Conflicting or unavailable references fail closed before invocation. The independent regression exercises eight request/reference combinations plus a dataset/query combination, and compares the exact protected database state after each rejection. A matching active-workspace dataset request remains supported.

Evidence is retained locally in `independent-query-baseline.json` and `tests/test_zero_trust_independent.py::test_conflicting_workspace_references_cannot_borrow_another_attestation`. The baseline reproduction's first attempt tried to poll through the correctly blocked API, then the reviewer inspected only its own disposable database to establish the completed job/run counts. No blocked result read is represented as a successful authorization test.

## Confirmed finding IR-02 — the closed-scope shortcut skipped protected commitments

**Severity: medium mathematical-verification control gap.** A genuine one-assignment parent result was bound to a valid local receipt. A deliberately incorrect child changed that operating date to closed, supplied an empty forecast and zero-result plan, and declared the date protected. The independent role verifier returned `eligible_for_approval=true` and `verified_protected=0`, despite the parent's paid assignment.

The early empty-forecast return occurred before protected-prefix, parent and calendar checks. This showed that the verifier itself could accept an intentionally incorrect result. The ordinary rolling engine already rejects the conflicting calendar; this review did **not** demonstrate an ordinary API request silently removing a protected assignment. The gap mattered because the independent verifier is intended to detect a defect in that engine or its returned output.

Protected-prefix consistency, parent receipt, protected operating-grid identity, policy inheritance and retained-assignment checks now execute before the closed-scope return. Unexpected or inconsistent closed-result budget claims are rejected as well. The separate regression requires rejection of the protected omission while retaining acceptance of a legitimate zero-cost closed scope with no protected assignments.

Evidence is `independent-closed-parent-baseline.json` and `test_closed_scope_cannot_erase_a_protected_paid_parent_assignment`. The first post-fix regression fixture omitted the parent's forecast field, which the strengthened validator correctly required. That incomplete fixture produced a KeyError rather than establishing the intended rejection. The fixture was completed with the genuine parent forecast; the invalid child and its assertion were retained.

## Confirmed finding IR-03 — loopback Host validation did not check the connection peer

**Severity: low configuration-defense gap.** A purely in-process ASGI test supplied a synthetic non-loopback peer and a loopback Host header. In the pilot profile, the request returned 200 and created one workspace. No actual external connection occurred. The documented `--host 127.0.0.1` launch would not have accepted a remote TCP connection, so this finding does not establish exposure in that correctly launched configuration. It showed missing defense against an accidental wider bind.

The outer local-security boundary now checks the actual peer before header processing and session creation. Non-loopback, absent and invalid peer addresses are refused. Ordinary IPv4 loopback, IPv6 loopback and IPv4-mapped IPv6 loopback are recognized. The explicit Starlette in-process transport exception is not a browser-supplied header.

The new independent regression uses four synthetic non-loopback/invalid peers, checks 403 and an unchanged protected-state digest after each, then verifies three loopback forms still reach the public health endpoint. The original workspace-creation baseline is retained in `independent-peer-baseline.json`. A same-account local relay can still present as a loopback process; unrestricted local processes and administrators remain outside this protection. Reverse-proxy and shared deployment remain unsupported.

## Additional publication-lifetime hardening

Source review also observed that the initial pilot check authorized a request at admission while the initial request control only enforced its numerical deadline. The implementation now rechecks the active attestation and its identity before consequential synchronous commits and asynchronous publication. Captured expiry also supports prompt numerical termination. This is a policy-lifetime correction discovered during this review; no separate before-fix end-to-end exploitation result is claimed for it.

The independent test creates and approves a valid parent, pauses a new revision immediately before immutable publication, expires the synthetic attestation, then releases the computation. The child reaches a failed/timed-out/cancelled terminal state without publishing its result. The exact protected database state, approved parent and current approval head remain unchanged. Job lifecycle changes and minimized audit events are excluded deliberately from the protected-state digest. Their terminal outcome is asserted separately.

## Confirmed finding IR-04 — numeric overflow escaped the central JSON policy

**Severity: low input-boundary gap.** Following a review question from the release owner, the separate reviewer reproduced a nested JSON exponent issue against a fresh marked pilot database. A finite ignored extra field returned 200 and created one workspace. Both positive and negative overflow exponents in that same ignored field also returned 200 and each created another workspace. The pilot JSON decoder rejected explicit nonfinite constants but had not rejected a syntactically valid exponent that Python converted to infinity.

The tested extra field was ignored by the endpoint. No financial calculation, saved nonfinite number or confidentiality disclosure was demonstrated. The consequence was that a request outside the stated finite-JSON policy could reach a persistent operation. The correction adds a finite-value check to JSON float parsing before endpoint validation. The independent regression tests four nested overflow spellings, requires 400 and an identical protected-state digest and workspace count after each, and retains three finite controls, including an extreme exponent representing zero.

The baseline is `independent-exponent-baseline.json`. Its first attempt completed the synthetic requests but failed before receipt creation because the reviewer used an incorrect path when hashing the source file. A second execution used another fresh database and recorded the complete reproduction. No failed receipt attempt is counted as a passing regression.

The unchanged-state assertions use an established bearer session. A separate cookie-less first-request check after the fix returned 400 and created no workspace, but it did create one empty session and set its cookie (`independent-invalid-first-session.json`). Session bootstrap occurs before JSON admission in the current design. Source inspection shows that this session insertion does not grant workspace access or establish a real-world identity. This minimized bootstrap metadata, like permitted rejection audit metadata, can therefore change on rejection. The review does not claim that every malformed first request produces zero database writes; the consequential property is that it produces no workspace, workspace grant or planning decision.

## Fresh cases and actual results

The reviewer added **13 focused cases** in [the independent regression](../../tests/test_zero_trust_independent.py):

- One combined workspace/reference scenario covering nine denied combinations and an active positive control.
- One paused-publication expiry scenario preserving an approved parent.
- One peer-boundary scenario covering four refused peers and three accepted loopback forms.
- One finite-JSON boundary scenario covering four overflow refusals, three finite controls and protected-state comparison.
- Eight bounded, seeded role-output mutations whose assignment rates, coverage price columns and aggregate totals were changed consistently with one another. Every result was rejected against the independently supplied approved wage rates. This tests more than an inconsistency between the optimizer's own totals.
- One protected-assignment omission through the closed-scope branch, with a valid empty-scope positive control.

The post-remediation focused run passed **13/13 in 9.00 seconds**, with no failure or skip reported. It ran using `/private/tmp/workforce-zero-production-g9pyralg/venv/bin/python`, `PYTHONPATH=src`, disabled providers, one-thread numerical libraries and disabled unrelated pytest plugin autoload. End-to-end subprocesses inherited only required path/temporary-directory settings and explicit synthetic configuration. Their Python socket observers recorded no connection attempt. This is finite application-level observation, not a permanent OS-wide zero-egress guarantee.

`independent-final-thirteen.log`, its JUnit XML and `independent-thirteen-receipt.json` record that run and the fixed pilot/test file hashes. It used the pilot fix in the working tree over commit `ac6bc9659aed3a1db9e69765261653c10a87c713`; exact packaged-source acceptance is a separate later receipt. Earlier receipts include the preceding 12 cases passing in 8.28 seconds, eight pure mathematical cases passing in 1.44 seconds, two policy combinations passing in 6.90 seconds, and the explicitly described incomplete-fixture failures. None substitutes for exact-package validation. Aggregate application, browser and package acceptance are recorded by the release owner separately.

The credential-scan supplement documents the independently inspected synthetic database, sidecar, embedded workbook and backup coverage, positive canary controls, and metadata-only public-key triage: [credential and artifact coverage](credential-and-artifact-coverage.md).

## Other inspected controls and remaining scope

Read-only review of the restore implementation found an appropriate separation between an official untrusted-source restore and the trusted internal copy helper. The public restore command requires the SHA-256 from a separately retained trusted owner receipt before SQLite parsing, refuses sidecars, validates developer-owned schema definitions, restricts SQLite operations and creates a new destination. The restored source/version/lineage/financial/artifact receipts are then checked. Supplying both an attacker-controlled database and its attacker-controlled checksum does not authenticate it. Local hashes cannot protect against a privileged actor rewriting all evidence. The backup author's broader fault tests remain their own evidence, rather than being relabeled as independently authored tests here.

Mathematical receipt hashes are integrity bindings, not a substitute for recounting assignments or checking authoritative inputs. The inspected approval paths perform both. Solver optimality remains explicitly reported by the solver; these feasibility recounts do not independently prove a global optimum.

### Final input-domain and recovery follow-up

A subsequent read-only pass inspected application checkpoint `eb28a2c10dc508572d45e607a9ec704199a2ab07`. Basic and adaptive results now retain their complete input-location domain. Receipt reconstruction checks that declaration against the independently resolved source domain, and the consequential role/named paths check it against approved observation windows. A scoped or empty closed-date forecast is therefore not used to guess which original locations existed. Dataset-less exploratory calculations retain numerical output but are marked ineligible for consequential approval.

The reviewed restore classification distinguishes complete authoritative bindings from declaration-only exploration and historical nonconsequential results whose original domain was not retained. The latter classifications carry explicit warnings and are not counted as fully reconstructed authoritative input contexts. Before permitting the limited missing-source classifications, restore follows dependencies backward from anonymous/named approvals and both approval-head tables. The inspected edges cover run parent, reused forecast, adaptive root, named source run, named parent and named root. An unavailable exploratory source reachable through those edges is refused. Existing schema, financial, lineage and artifact-receipt checks remain separate prerequisites.

This follow-up found no additional confirmed bypass in the inspected changes. It was source inspection, not a new independently authored recovery mutation suite or a numerical re-solve. The recovery and mathematics authors' focused test results remain attributed to their own receipts. Exact-package test execution, when recorded separately, reruns the selected shipped suites without changing that authorship distinction.

### IR-05 — authenticate the exact restored bytes

A final focused check of the unchanged official restore entry point at `eb28a2c10dc508572d45e607a9ec704199a2ab07` confirmed a **medium, conditional integrity gap**. Its first and last digest checks authenticated the source pathname at those instants; SQLite copying could read a different internally valid snapshot between them. A deterministic, bounded simulation using two fictional databases returned success with a different database restored while the source pathname still matched the owner's trusted digest. The actual receipt is `independent-backup-swap-baseline.json`. It records that the restored content differed and passed internal verification; source digest agreement did not establish the identity of the parsed bytes.

This requires another writer able to replace the accepted input path during restoration. The recommended private, owner-controlled backup directory materially reduces that exposure. No actual other-UID, network-share, privileged-host or confidential-data attack was performed. The CLI accepted readable regular files without proving that their directory excluded other writers, so the implementation needed an exact-byte boundary rather than relying only on that operating recommendation.

The recovery author changed the official restore path to copy bounded bytes into a new private temporary file while hashing, require the separately trusted digest, close the writer, and pass only that authenticated stage to SQLite. The source descriptor must be regular and match the observed file identity; no-follow/nonblocking flags are used where supported. Staging is byte/time bounded and its owned directory is cleaned on normal success and exceptions. Same-account/administrator interference and forced OS termination remain outside the guarantee. Benign file-change, mismatch, cleanup and bound regressions belong to the recovery author's final receipt; they are not added to the earlier 13 independently authored pytest cases. Final aggregate and exact-package validation remain separately attributed.

File parsing returns bounded scalar JSON and retains its format allowlist, controlled temporary paths and Python-level restrictions. Numerical workers use trusted application-generated private IPC. The numerical pickle protocol is not exposed as an uploaded format or public socket. A compromised native worker or installed dependency retains the OS account's capabilities; ordinary process separation and Python hooks do not establish a complete OS sandbox. This pass did not attempt native memory-corruption exploits or privileged host attacks.

No additional confirmed critical/high issue was found in this bounded inspection of the supported model-disabled local workflow after the reported corrections. That conclusion does not cover unknown native defects, arbitrary same-account processes, unsafe operator device configuration, real-scale behavior, independent platform behavior or shared/public deployment. The release owner's technical restrictions and outstanding human acceptance conditions remain necessary.
