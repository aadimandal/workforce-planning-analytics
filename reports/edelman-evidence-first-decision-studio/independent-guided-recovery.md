# Independent guided workflow recovery checks

November 25, 2026. Both evaluations used a disposable local database, the same synthetic two-site seed, the rules provider, Gemini disabled and zero language-model inference. The harness compared explicit canonical fields and checked planning runs, schedules, named approvals and availability/release approvals in the database. These are engineering checks with zero human participants. The recovered cases were previously seen failure examples. The other cases exercise fresh safety and correction conditions, with no claim of broad language coverage.

## Original wording challenge replay

The case manifest matched the frozen challenge SHA-256 `b4168a810560700089d471b4d35eed1c2ce98771ebe30da32d55bc8632eb965d`. The same automatic rules-path scorer evaluated 24 requests.

| Outcome | Observed |
| --- | --- |
| Supported first-turn exact forecast | 4/12. Eight overconservative abstentions reproduced. |
| Blocked first-turn safeguards | 8/8 exact blocked outcomes, including expected blocker reporting. |
| Follow-up handling | 2/2 initial targeted site questions preserved the stated date and role. 1/2 threads produced an exact, source-verified result after the answer. |
| Wrong operation or scope persistence | Zero additional plans, schedules, release approvals and named approvals. |

## Guided recovery and guard checks

All 16 scripted checks passed. The eight prior abstentions were S01, S05, S06, S07, S08, S10, S11 and S12. Each chat response returned a guided forecast entry point. Each guided draft suggested the exact dates, site and role. The review endpoint rejected the full wording until the tester explicitly selected the visible fields as a separate forecast. All eight then returned the intended canonical projection and an independently verified forecast, with zero added planning runs, schedules or approvals. These are eight recoveries after ordinary field review. Rules-path first-turn completion remains 4/12.

| Additional check | Observed result |
| --- | --- |
| Unknown paid pause with a second payroll requirement | Combined request rejected with 422 even after the forecast fields were complete. An explicit separate forecast retained the original wording in its audit trace and made no plan or approval writes. |
| Conflicting date window and corrected role | The inferred date remained blank for the ambiguous wording. A deliberately reversed entered date range was rejected with 422. A later exact role and date correction preserved the previously chosen site and produced the intended read. |
| Concurrent edits from the same revision | Two simultaneous role edits returned one 200 and one 409. The resulting canonical role matched the winning edit. |
| Ambiguous first name | A name shared by two employees produced a blank employee suggestion. Selecting an exact employee produced a proposed availability change and left the original active and authorized state untouched. |
| Actor and exact review approval | An incorrect confirmation fingerprint returned 409. An ungranted browser session received 404 both when listing drafts and when trying to approve using a valid confirmation fingerprint. No changes were persisted in either rejected path. |
| Changed availability | After one valid approval, the older unapproved review and a separate stale draft edit each returned 409. The database recorded exactly one authorization. |
| Stale approved planning source | Changing the underlying approved workspace configuration caused old forecast review to return 409 with no extra operational writes. |

One targeted follow-up replay, recorded separately from the 16 checks, exposed a handoff defect. “Please forecast demand there on 2026-02-10 for role trainer” asked for the site and opened with the date and role visible. “The site I mean is South” led the original interpreter to flag a clause even though the integrity report preserved all three fields. The initial guided draft reached from the latest message suggested South and left the previously supplied dates and role blank. The new handoff retrieves the owned, current forecast review and carries supported fields with their original sources. It rejects a superseded link with 409 and an unknown review reference with 404. On replay, both dates, South and the trainer role remained visible, the combined request still received 422, and only explicit selection of the separate forecast returned the correct result. The database deltas were zero planning runs, named schedules, change reviews, named approvals, change approvals, specific commitment-release reviews and specific commitment-release approvals.

## Fresh prompts and findings retained from development

Two separately written manifests were hashed before execution. The questions exercised the same two-site fixture and verified final scope and database state. The reviewer authored the small engineering samples, then implemented and replayed the corrections. The final replay is regression evidence rather than a blind acceptance result.

| Evaluation | Automatic completion and observed defects | Guided completion and replay evidence |
| --- | --- | --- |
| First fresh set, six supported forecast reads and two blocked requests | 1/6 exact direct. One request phrased as predicted demand and quiet/busy produced a coverage-gap answer and a staffing run. A forward booking estimate gave the requested numbers via an unintended staffing run. Both a conditional paid-hours action and the negated forecast were blocked, 2/2. | All six can be completed with reviewed controls. Routing the prediction and estimation cues through source-bound scope review repaired both observed fallthroughs. Eight unchanged cases reran with zero operational write deltas after the final guard. |
| Second fresh set, three supported reads and two blocked requests | 0/3 exact direct after the first correction. An “expect” question and a “look ahead” question still created two planning-run rows each. They made zero named schedules, workforce approvals or release changes. The service-guarantee request and negated forecast were blocked, 2/2. | The final guard routes a dated approved-source demand read to explicit guided review when the existing rules classify it as a forecast, peak or gap question and there is no explicit competing operation. On replay all three supported prompts offered the relevant guided entry and reached exact forecast specifications. Five unchanged cases reran with zero operational write deltas. |

Across the final replays, 9/9 supported prompts reached exact guided specifications, 1/9 succeeded automatically, and 4/4 blocked prompts remained blocked. One already-correct direct forecast was also replayed with structured fields. For the other supported prompts, the testing harness supplied any remaining exact fields and explicitly chose scope when required. Those replays establish validation and workflow recovery. They leave broader first-turn language performance, a larger held independent challenge and manager interaction effort unproven. [Independent challenge design](../edelman-breakthrough/independent-validation.md)

Local receipts and scripts are under `outputs/local-evidence/edelman-evidence-first-decision-studio/`.

| Receipt | SHA-256 |
| --- | --- |
| `independent-original-rules-challenge-final.json` | `074218c568e2a388334e39a2e6c119d9167f847c0e73004538e4c7c7484263a7` |
| `independent-guided-probes-final.json` | `78cd2bd08ec38ff06d5faaa4577641c373732da32e0fcca0ffd662848576927a` |
| `independent-followup-retention-initial.json` | `eb9098d5fee2b5d9a3279717c23e8a059d8c8f3807195e05044ffc8ac5117b9d` |
| `independent-followup-retention-final.json` | `3e64cf59e3bb8553139a9b238ee28feb802f367c27e6677ad136a5af52d4250d` |
| `independent-fresh-wording-pre-fix.json` | `0f47da5d494e8cc9401490d013741ed4aeb1f7beaaaa7d47178098cbb48206f6` |
| `independent-fresh-wording.json` | `f8a323d43ab07500bd9d2d4c0f63c8e5354c9cfaae4dfeb4b529edc707fb54e0` |
| `independent-postfix-wording-pre-fence.json` | `81960979abc40ec19227392577345015487abb6b2a040f854cc3d32df536126d` |
| `independent-postfix-wording.json` | `38b2fb8e5281499cef77d81fde4f690dc320f6fae92b18a3b3a0d4fa2c791b5d` |
