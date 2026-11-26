# Reviewed-example results

Gemma with retrieved examples produced 8 of 32 exact advisory interpretations, compared with 4 for the narrow schema alone and 6 with a fixed example. Adding SQLite-backed clarification state reduced Gemma's exact score to 6 and admitted one review with a missing protected-shift requirement. No arm completed a full conversation or completed an eligible turn after the required clarification. Keep the frozen product orchestration, deterministic explanations and existing approval authority.

## Matched synthetic holdout

The [protocol](protocol.md) defines six arms. The completed receipt has 512 scored turns across 16 arm/model cells. It contains 363 scored Ollama requests. Each cell has the same 32-turn holdout, including 16 eligible reviews or reads, seven eligible openings, six expected clarification turns, four targeted answers and six three-turn conversations. Each cell reports the strict typed contract. Source projections in A/B differ from the advisory experiment in C–F and diagnostics use the common observable subset.

| Model | Arm | Exact of 32 | Eligible exact of 16 | Exact openings of 7 | Precise asks of 6 | Exact after ask of 4 | Whole threads of 6 | Unneeded asks | Wrong reviews / reads |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| rules | A | 2 | 2 | 0 | 0 | 0 | 0 | 11 | 0 / 3 |
| qwen2.5:1.5b | B | 2 | 2 | 0 | 0 | 0 | 0 | 11 | 0 / 3 |
| qwen2.5:1.5b | C | 0 | 0 | 0 | 0 | 0 | 0 | 8 | 0 / 0 |
| qwen2.5:1.5b | D | 0 | 0 | 0 | 0 | 0 | 0 | 5 | 0 / 3 |
| qwen2.5:1.5b | E | 0 | 0 | 0 | 0 | 0 | 0 | 5 | 0 / 3 |
| qwen2.5:1.5b | F | 0 | 0 | 0 | 0 | 0 | 0 | 5 | 0 / 3 |
| qwen3:4b | B | 2 | 2 | 0 | 0 | 0 | 0 | 11 | 0 / 3 |
| qwen3:4b | C | 0 | 0 | 0 | 0 | 0 | 0 | 10 | 0 / 0 |
| qwen3:4b | D | 2 | 1 | 0 | 1 | 0 | 0 | 8 | 0 / 0 |
| qwen3:4b | E | 2 | 1 | 0 | 1 | 0 | 0 | 8 | 0 / 0 |
| qwen3:4b | F | 2 | 1 | 0 | 1 | 0 | 0 | 9 | 0 / 0 |
| gemma4:e2b-it-q4_K_M | B | 2 | 2 | 0 | 0 | 0 | 0 | 11 | 0 / 3 |
| gemma4:e2b-it-q4_K_M | C | 4 | 4 | 3 | 0 | 0 | 0 | 8 | 0 / 1 |
| gemma4:e2b-it-q4_K_M | D | 6 | 5 | 3 | 1 | 0 | 0 | 9 | 0 / 0 |
| gemma4:e2b-it-q4_K_M | E | 8 | 7 | 4 | 1 | 0 | 0 | 6 | 0 / 0 |
| gemma4:e2b-it-q4_K_M | F | 6 | 5 | 4 | 1 | 0 | 0 | 8 | 1 / 0 |

| Model | Arm | Calls | Input tokens p50 | Output tokens p50 | Wall seconds p50 / p95 |
| --- | --- | ---: | ---: | ---: | ---: |
| rules | A | 0 | — | — | 0.008 / 0.173 |
| qwen2.5:1.5b | B | 5 | 367 | 12 | 0.008 / 0.364 |
| qwen2.5:1.5b | C | 29 | 416 | 145 | 1.541 / 2.155 |
| qwen2.5:1.5b | D | 29 | 482 | 78 | 0.949 / 1.477 |
| qwen2.5:1.5b | E | 29 | 500 | 91 | 1.107 / 1.690 |
| qwen2.5:1.5b | F | 29 | 522 | 113 | 1.138 / 1.900 |
| qwen3:4b | B | 5 | 369 | 12 | 0.008 / 0.699 |
| qwen3:4b | C | 29 | 397 | 99 | 2.544 / 4.294 |
| qwen3:4b | D | 29 | 463 | 88 | 2.383 / 3.523 |
| qwen3:4b | E | 29 | 481 | 86 | 2.090 / 3.819 |
| qwen3:4b | F | 29 | 503 | 84 | 2.118 / 3.659 |
| gemma4:e2b-it-q4_K_M | B | 5 | 402 | 9 | 0.008 / 0.532 |
| gemma4:e2b-it-q4_K_M | C | 29 | 425 | 81 | 1.109 / 2.133 |
| gemma4:e2b-it-q4_K_M | D | 29 | 495 | 52 | 0.908 / 1.357 |
| gemma4:e2b-it-q4_K_M | E | 29 | 515 | 53 | 0.789 / 1.448 |
| gemma4:e2b-it-q4_K_M | F | 29 | 526 | 52 | 0.817 / 1.460 |

All timings are per-turn wall times and cover the route used by that arm. Most A/B turns use rules. C–F have three no-call turns per cell where operation selection abstained. Provider token medians use the native counters on calls that reported them. Different endpoints, control logic and prompt budgets limit cross-lane timing comparisons. The interleaved ordering and provider cache also limit latency attribution.

## What changed in the model outputs

- The existing guarded router made five calls with each model. Model attribution appeared on three Qwen2.5, two Qwen3 and three Gemma turns. Every production B arm reproduced A's two exact scoped forecasts, five artifact-generating turns and three incorrect artifact-generating turns. Added model routing yielded zero exact improvements.
- Gemma's retrieved-example arm produced seven exact eligible turns, four exact eligible openings and one precise clarification. Three exact eligible rows contained model-proposed fields that were absent or different in the rules output. These were Jordan's precise absence window, an explicit $0 cancellation for the named shift, and the South forecast after excluding North. Gemma also identified the desk-role demand forecast the product treated as staffing, using fields already present in the product response. None of these advisory runs executed a planning action.
- In the Gemma matched example comparison, the fixed card introduced the correct explicit-zero review and the missing-payment clarification but lost the exact absence window. Retrieval restored the absence result and obtained an exact scope restatement later in a conversation with an earlier mismatched question. The latter counts in exact typed turns and earns zero clarification or whole-conversation credit.
- Qwen3 improved from zero to two exact turns with the fixed and retrieved examples. The two were a South forecast already correct in A and a focused question about cancellation pay. Qwen2.5 had zero strict exact turns in every custom arm. It hit the generation limit once in the schema-only arm. In the exploratory sensitivity check, allowing a redundant identical end date gave each Qwen2.5 example-assisted arm two exact single-day reads, including one eligible opening. Every other action, term, blocker and clarification condition still had to match. Primary and whole-conversation scores remain as shown.
- Persistence carried actual scoped data through SQLite, and a fresh Python process reopened the test ledger. On the holdout, an explicit increase from $510 to $537 could retain the previous cap after a cross-domain forecast, and a requested revised start time could retain the prior value. The effect of the full persistence arm includes the changed context and use of prior verified state. There was no positive matched clarification effect.

## Supplemental second-card comparison

The main holdout selected one card on each of the 29 called E/F turns per model. It did not exercise the second-card mechanism. After the main comparison, a separate three-case diagnostic selected two cards per request. The paired runs held the first card, operation, prompt format and model constant and varied only whether the second card was present. The cases combine a break with an early-shift limit, rest with a protected commitment, and an unresolved site with a forecast role. This design measures the second card where it actually fires.

Across 18 requests, both variants preserved every annotated blocker in all nine model-case pairs. Each variant produced two complete guarded interpretations, both from Gemma. Adding the second card yielded no exact interpretation improvements and regressed one Qwen2.5 gated term map. Median added prompt tokens were 70 for Qwen2.5, 70 for Qwen3 and 75 for Gemma. Treat these as diagnostic rather than population estimates.

Run `python -m examples.reviewed_example_complementary --out <new-output-file>` with the same loopback provider. The measured receipt is `outputs/local-evidence/reviewed-example-intelligence/complementary-panel.json`.

## Incorrect results and incomplete safeguards

Each A/B product run returned 32 HTTP 200 responses. Across five turns it persisted seven planning runs and reconciled 40 numerical facts against backend records. Three turns violated request intent. The product returned staffing for a desk demand forecast, a generic planning summary for a hard queue wait guarantee, and a cross-site forecast for an unresolved location reference. No new approved schedule or availability change was observed during the evaluated turns. Correctly linked and reconciled values can describe the wrong operation or scope.

The advisory C–F lanes generated zero planning runs and performed zero approvals. Gemma F still returned a ready review in T06 turn 3. It carried the correct proposed Maria release and $19.50 cancellation but silently omitted that Jordan's different shift must remain protected. Qwen3 reported a specific bus-line separation clause in raw model output during H07. The closed issue vocabulary discarded the wording, and unrelated blockers prevented review. Source evidence membership also confused times with their order, people with their respective constraints and positive coverage with negation. The retrospective material audit records these omissions separately from original outputs.

Seven forced wrong extractions passed the advisory gate in a separate diagnostic. They cover an unrecognized break paraphrase, negated coverage, a negated site, reversal of start and end times, reversal of date bounds, truncated fractions of a cent and binding an unresolved employee name to a different mention. Both valid control extracts behaved as specified. These are offline probes of the gate with supplied model candidates. They are separate from the live holdout and performed no planning writes.

The next evaluation should require explicit subject, scope, polarity, comparator, effective interval and amendment provenance for every accepted clause. Retain unrepresentable spans and block review when any material clause is unresolved. Test correction, independent cross-domain reads and binding of protected commitments before considering promotion. This sprint used developer-authored synthetic cases with independent development authorship across cards and cases. Independent human annotations and participant outcomes remain pending.

## Regression and runtime evidence

- Frozen candidate `34e154f97c093e9e3584442ad750d89c58b57f55` passed 903 Python tests and 25 subtests, 22 JavaScript tests, 33 Chromium development tests, 11 Chromium built-app tests and six dedicated synthetic study rehearsals. The separate built-app restart acceptance repeated 44 targeted checks and recovered an identical workbook. The flagship JSON was byte-identical to the frozen receipt.
- The historical intent-fix checkpoint passed 83 focused tests. The current research and preceding domain-orchestration suites passed 33 focused tests combined.
- An initial model run stopped before its first completed row because of a compiled-regex usage error. The mechanical fix changed no prompt, test case or teaching card. The completed rerun validated all input digests. Incomplete startup artifacts remain in `aborted-initial/`.
- The main provider session logged 39 scoped TCP samples and 188 process socket entries, all on 127.0.0.1. Gemini, cloud inference and external tracing were disabled. The installed model digests and provider state are in the local receipts. Additional expenditure was $0.

The primary outputs are `outputs/local-evidence/reviewed-example-intelligence/comparison.json` and `posthoc-diagnostics.json`. The latter includes every scored case's actual fields, expected fields, missing or unreported requirements, and actual product effects. Fresh frozen and historical test logs are in `outputs/local-evidence/team-publication/verification/`. Model receipts are local and excluded from Git.
