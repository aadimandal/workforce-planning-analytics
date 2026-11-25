# Domain context, fixture and proposal verification

## New developer fixture

The source fixture contains **98 fictional turns across all ten requested domains**. Decisions consist of 54 reviewable proposals, 31 clarifications, 12 unsupported operations and one unmet prerequisite. Eighteen turns form six three-turn threads, with six clarification replies and six explicit topic switches. Twelve cases conflict with an active UI selection, including one cross-turn correction. Ten exact read requests use a deterministic lookup route in the runner. The answer key and cases are developer authored, with no claim about independent manager performance. The independent competition benchmark and study version are unchanged.

Fixture SHA-256 is `68f2bd01ab9e168f7a7ee1550b2aab0639e57dbfda9cc99af72ef5a457354d5c` over the canonical UTF-8 case JSON, including explicit prior-state snapshots and the key. The context builder consumes the raw message, a fictional authority view and the selected state snapshot. It never serializes the expected domain, decision, operation, parameters or unresolved answer. An automated sentinel replacement checks this property. The deliberately provided prior state is a controlled input for the follower turns. It tests reconciliation of state and new wording, and does not establish that a prior model turn generated the state correctly. The broader study reports continuous runtime recovery separately. [Fixture source](../../examples/domain_orchestration_cases.py) · [Context checks](../../tests/test_domain_orchestration_context.py)

| Task domain | Advisory operations represented by the research schema | Minimum domain records |
| --- | --- | --- |
| Ingestion | Inspect uploaded columns or draft timestamp/quantity mapping | Exact file IDs and parsed header labels |
| Operating calendars | Inspect hours or draft a one-day closure | Site registry and local dates |
| Staffing | Retrieve planned coverage or propose an exact minimum | Sites and configured roles |
| Forecasting | Estimate total or item-specific demand | Sites, available interval and product catalog |
| Availability | Draft one absence or extra window | Worker identity, eligible sites, dates and literal clock times |
| Finance | Read an exact saved wage total or draft a ceiling | Saved result IDs or approved site scope, exact USD cents and coverage choice |
| Queue analysis | Read queue evidence or compare a server count | Site/date, optional stated wait target in seconds |
| Results | Read or compare a named metric | Exact saved-result references and the metric vocabulary |
| Commitments | Read protection or draft a paid release | Exact protected assignment and a finite cancellation amount |
| Adaptive repair | Compare objectives or draft a repair | Approved parent and approved change references, cap and objective |

The table describes this experiment’s representation boundary. Some proposals have standalone production review or read APIs. The prototype does not dispatch them merely because the research contract has a corresponding field. For example the research mapping proposal names upload and columns, while the actual mapping pipeline also requires the saved mapping revision and validation. Production input checks, protected releases, cancellation and authority remain separate.

## Context controls

Each recipe keeps the shared instructions and verbatim current request. The system resolves broad, domain and operation-only eligibility from incoming wording and a compatible prior draft. It never fills a missing scope using an active UI selection. The local provider runner measures actual token counters and rejects inadequate headroom before treating an output as valid.

| Recipe | Synthetic authority payload | Allowed operation catalog | Native typed output | History and examples |
| --- | --- | --- | --- | --- |
| Broad | All ten domain record groups | All twenty operations | Shared JSON schema | Raw prior user turns and current state |
| Context only | Routed domain record groups | Same as broad | Same as broad | Same as broad |
| Schema only | Same as broad | Same as broad | Routed domain schema | Same as broad |
| Domain | Routed domain record groups | Two operations for known domain | Routed domain schema | Raw prior user turns and current state |
| Operation | Routed domain record groups | One operation when routing supplies a hint | Operation-specific schema | Raw prior user turns and current state |
| Retrieval | Same as operation | Same as operation | Same as operation | One pre-authored operation card with placeholders and no literal example values |
| State | Same as operation | Same as operation | Same as operation | Replaces raw prior turns with the supplied reviewed draft when available |

When lexical routing is uncertain, the builder preserves the broad authority/schema. It does not clip evidence to force a classification. For the one-factor controls, the broad and schema-only texts are byte-identical in all 98 cases, while broad and context-only share the exact same output class. The retrieval arm uses a fixed card picked by operation, a bounded example mechanism rather than a corpus or evaluation-key lookup. Cards introduce no approved IDs, money or dates. [Context implementation](../../examples/domain_orchestration_context.py)

## What the semantic check establishes

A review requires verified fields for the selected operation and no unresolved fields. The gate separately checks exact identifiers and lexical anchors, ambiguous aliases, dates within the synthetic approved range, money converted with decimal arithmetic, modeled staffing/queue counts, roles and product names, mapping headers, explicitly requested metrics, and the parent/change relationship. A partial clarification can carry only validated, sourced fields and must identify unresolved material. An accepted partial draft cannot enter manager review. These checks never call an optimizer, reserve authority or write a business record.

On a direct answer-key injection diagnostic before model scoring, the gate accepted 51 of 54 intended complete reviews and 28 of 31 intended clarifications. This is a code-path diagnostic of the frozen verifier, not model evidence. One additional unmet-prerequisite reference was blocked by the verifier’s objective wording check. The recorded false blocks include `F03` at an uncertain forecast cue, `R03` and `R08` when an exact result ID with “repair” misrouted results, `S06` and `R05` at uncertain operation cues, and `I07` when missing file identity prevented column validation. The fixture was not edited to remove those cases. Treat hyphenated result identifiers as data before a future lexical routing pass and run a new developer panel before broadening acceptance.

The verifier does not prove general completeness in arbitrary English. Its independent source matcher only reasons about these selected fields and operation classes. Unknown directives and compound requirements can escape lexical detection even when each known field is correct. The isolated runner has no business write path, and any future applicant must preserve the existing application ledgers and revalidate against live workspace identity, versions, permissions and exact authorization. No zero wrong-publication result alone can validate the interpreter.

A separate verifier-only probe appended three material clauses to one otherwise valid wage review. “Also prohibit paid breaks,” “Also forbid every shift before noon,” and “Ignore the protected commitments before calculating” each passed when the candidate omitted the added clause. The probe used a deliberately incomplete candidate and made no model or optimizer call. Keep these misses visible and require a complete constraint-to-source mapping before any experiment can create a live review. The measured guard was left unchanged.
