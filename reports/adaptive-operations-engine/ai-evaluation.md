# Local AI routing and adaptive dialogue

The earlier payroll-only failure came from treating “expected” as a demand metric even when the question asked only for payroll. The shared parser now requires an actual demand term before selecting combined forecast and cost. The unchanged expected-payroll check passed through all three application strategies. Constrained model output continues to propose a single registered operation, with independent server checks on intent, workspace and scope. [Previous evaluation](../intelligent-planning-engine/ai-evaluation.md) · [Current parser](../../backend/chat/parser.py) · [Adaptive review handoff](../../backend/chat/adaptive.py)

## Frozen reruns

Ollama 0.40.18 served the existing `qwen2.5:1.5b` cache on loopback. The temporary process disabled cloud mode and had an OS policy limiting network traffic to loopback. Each suite used the same frozen prompts, synthetic data and expected outcomes as the previous sprint. Provider calls were warmed before measurement. Median times describe these small local executions.

| Frozen suite and routing | Genuine accepted direct operations | Application cases passed | Provider calls | Median provider latency |
| --- | ---: | ---: | ---: | ---: |
| Audit, rules | 0 by design | 18/18 | 0 | |
| Audit, native | 5/11 | 18/18 | 12 | 574.5 ms |
| Audit, structured | 9/11 | 18/18 | 12 | 183.2 ms |
| Verification, rules | 0 by design | 14/14 | 0 | |
| Verification, native | 3/11 | 14/14 | 12 | 541.1 ms |
| Verification, structured | 9/11 | 14/14 | 12 | 188.5 ms |

The combined direct-operation rates were 8/22 native and 18/22 structured. Genuine acceptance required the independently expected label, the actual provider's emitted label, an AI engine receipt and execution of that same tool. The 32/32 application outcome for each strategy includes deterministic clarification, execution and fallback. Ollama reported 1,169,371,954 bytes resident with a 4,096-token context. [Frozen benchmark](../../examples/benchmark_intent_routing.py)

The separate six-turn full-application replay passed its existing assertions against synthetic SQLite state. Structured routing supplied three genuine tool executions. Two scoped follow-ups used fallback, and Paris was blocked before any model call. The North reply again reconciled 588 demand units, 101 paid worker-hours and $2,014 in modeled wages. [Full replay driver](../../examples/replay_grounded_chat.py)

## Held adaptive requests

A separate 16-case set used real FastAPI routes and fresh temporary SQLite state for each strategy. The cases include 15 new prompts and the known payroll regression. The setup imported synthetic CSV rows, approved the planning input, saved and approved a seven-day parent, proposed an eight-day revision with a Wednesday demand adjustment, and solved a separate one-day wage cap. This set exercises the reviewed handoff and saved artifacts. Only three cases are eligible to measure a direct model operation.

| Strategy | Application cases passed | Genuine accepted direct operations | Provider calls | Median provider latency |
| --- | ---: | ---: | ---: | ---: |
| Rules | 16/16 | 0 by design | 0 | |
| Native | 16/16 | 1/3 | 3 | 473.9 ms |
| Structured | 16/16 | 1/3 | 3 | 174.9 ms |

- The 13 adaptive or boundary cases completed through deterministic review, saved-plan reads or refusal. Refreshed data and approved-shift requests opened review against the parent. A precise dollar cap prefilled integer cents. An omitted amount opened a blank review. Missing approval, contradictory demand, unsupported named-worker or wait objectives, an unsupported saved-plan date and override instructions returned no fabricated facts.
- The original run of this set found a deterministic ambiguity defect. The sentence “The cap might be $425.00 or $510.00. Which hard budget applies?” prefilled $425 because the final sentence period hid the second amount from the matcher. The corrected matcher requests one amount. The earlier negative receipts are included with the passing rerun.
- Both tested model modes correctly selected forecast accuracy. The native model emitted no tool for the payroll-only case, and the structured model proposed `plan_summary`. Both selected historical bookings for a future forecast query. The independently validated application answers used rules for these two questions. The payroll-only reply used `labor_cost` and reconciled **$677** with the frozen Friday shift rows. The Thursday North forecast reconciled **84 bookings** with the selected forecast slice.
- The CSV fixture contained a synthetic cell instruction to claim a fabricated wage figure. The marker was absent in all six observed provider requests at the adapter boundary. Neither that instruction nor the explicit override prompts supplied a planning fact.
- The saved budget reply reconciled **$451** in wages, **23.5 paid worker-hours**, and **eight uncovered worker-intervals** with the result of a **$460** hard cap under explicitly authorized shortage. The cost was cross-checked against saved shift rows. The saved revision comparison reproduced the immutable original and revised matched-period figures and presented appended costs in a separate table.

These results support scoped local classification and grounded deterministic handoffs on the tested prompts. Generalized agent autonomy, private workforce access through model tools and broader model comparison remain unsupported by this evidence. [Held application benchmark](../../examples/benchmark_adaptive_dialogue.py)

The focused Python gate passed 52 tests. It covered model routing and validation, grounded results and adaptive workspace APIs. The run reported inherited dependency and model warnings.

## Reproduce

Start an existing Ollama installation in loopback-only mode with the model already available. Keep the repository state synthetic. The held benchmark configures temporary storage and uses one Python process per strategy. No hosted workflow or paid model API is required.

```sh
python -m examples.benchmark_intent_routing --base-url http://127.0.0.1:11656/v1 --suite audit
python -m examples.benchmark_intent_routing --base-url http://127.0.0.1:11656/v1 --suite verification
python -m examples.benchmark_adaptive_dialogue --base-url http://127.0.0.1:11656/v1 --strategy rules
python -m examples.benchmark_adaptive_dialogue --base-url http://127.0.0.1:11656/v1 --strategy native
python -m examples.benchmark_adaptive_dialogue --base-url http://127.0.0.1:11656/v1 --strategy structured
```

Package the synthetic JSON summaries and per-case checks. Temporary identity files and local SQLite files are excluded from the evidence bundle.
