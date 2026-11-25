# Live experiment results

## What changed and what stayed fixed

The experiment used 98 fictional prompts across ten domains, including six three-turn threads. The authors supplied synthetic context and separate scoring labels. Held prompt families were not reviewed by independent humans. The frozen competition application was tested on its real local API as arm A. Arms B, C and D were isolated proposals with the same native payload per case. Domain prompts were identical across those three wrappers. B used Pydantic validation directly, C used a PydanticAI FunctionModel with a single output tool and zero retries, and D invoked that same route in a LangGraph node. None of the 98 interpretation cases invoked a payroll or schedule approval. A separate graph rehearsal demonstrated an explicit authorized endpoint crossing. [Protocol](protocol.md) · [Fixture and controls](context-fixture.md) · [Approval rehearsal](framework-rehearsal.md)

The provider context allocation was 8,192 tokens, with a 280-token output allowance, temperature 0, seed 412 and thinking off. The packet's nominal policy metadata is 4,096. The runner refused oversized prompts under a conservative UTF-8-length preflight and reserved output and template headroom. It recorded Ollama's measured prompt and generation counts separately from byte counts. No material field or prior authority was silently clipped. Two native JSON-only samples reached the output limit and were scored as failures.

## Historical replication

Independent recount of the preserved 46 prompts recovered guarded rules at 37/46 exact and 18/21 eligible reviews, and the selected learned parser at 22/46 exact and 8/21 eligible reviews. Rerunning the active corrected normalizer on these known cases produced 40/46 and 20/21 for guarded rules, with the selected learner still at 22/46 and 8/21. These figures test the original corpus and its corrected scorer variant. [Recount and checksums](historical-baseline-recount.json)

The fresh local rerun generated 216 responses from the three existing models. Every direct and evidence-constrained arm was again 0/36 exact. Incorrect review on the 20 ineligible cases was respectively 10/7 for Qwen2.5, 16/17 for Qwen3 and 5/11 for Gemma. A separate historical 12-case operational regression passed all known outcomes. Reproducing that result does not establish general framing accuracy.

## What the framework changed

Each model completed 16 native cases through each wrapper. All 48 three-arm comparisons sent identical native payload hashes and produced identical normalized proposals. Each arm made one request per case.

| Model | Exact for each of B, C, D | Exact among 12 eligible reviews | Incorrect raw review per arm | Input / output token median | B median / p95 | C median / p95 | D median / p95 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Qwen2.5 1.5B | 3/16 | 3/12 | 13 | 596 / 62.5 | 831 / 1,219 ms | 780 / 1,778 ms | 887 / 1,213 ms |
| Qwen3 4B | 2/16 | 2/12 | 12 | 577 / 54.5 | 1,773 / 2,518 ms | 1,777 / 2,508 ms | 1,595 / 3,005 ms |
| Gemma 4 E2B | 8/16 | 8/12 | 7 | 614 / 65 | 980 / 1,415 ms | 948 / 1,470 ms | 992 / 1,275 ms |

The held outcomes match production-style envelope checks for B/C/D. They do not imply that retries or broad framework tooling improve the output. In an isolated no-inference benchmark, B/C/D median warm overhead was 0.054, 2.751 and 3.319 ms. Their measured median peak process RSS was 31.6, 72.2 and 105.2 MiB. The live combined benchmark process peaked at about 111 MiB. Ollama model allocation and total model process RSS are separate. Sampled Ollama runner peak RSS was approximately 3,616 MiB. [Wrapper footprint and checkpoint results](framework-rehearsal.md)

## Context, schemas and accuracy

The context ablation uses the same 16 prompts and Qwen2.5. Rows with narrower context can also narrow schema unless indicated.

| Context | Exact | Exact eligible | Median measured input tokens | Median / p95 elapsed | Incorrect raw reviews | Missing reference fields |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Broad context and schema | 1/16 | 1/12 | 1,181 | 1,812 / 2,249 ms | 15 | 13 |
| Domain context and schema | 3/16 | 3/12 | 596 | 831 / 1,219 ms | 13 | 6 |
| Operation context and schema | 4/16 | 4/12 | 583 | 843 / 1,329 ms | 12 | 5 |
| Operation plus reviewed examples | 7/16 | 7/12 | 622 | 1,032 / 1,330 ms | 9 | 2 |
| Verified structured-state view | 4/16 | 4/12 | 579 | 899 / 1,251 ms | 12 | 5 |
| Domain context, JSON-only wire constraints | 0/16 | 0/12 | 596 | 720 / 3,318 ms | 0 emitted | 42 |

The nominal zero incorrect JSON-only reviews occurred because all 16 failed to produce a valid typed proposal. Fourteen were rejected by validation and two reached the output limit. Under the domain, operation and retrieval schemas responses could be structurally valid and materially wrong. Retrieval reduced omissions on this developer panel, and its source examples were separate reviewed patterns. This is a candidate for independent testing.

On all 98 turns the hybrid custom domain benchmark was **24/98 exact**. It made 88 model calls and separately projected ten exact reads without inference. Of the 88 model-only turns, 14 were complete and exact. Among eligible review requests the aggregate was 24/54, including 17/43 on first attempts and 7/11 on continuations supplied with controlled prior snapshots. The model-only score was 14/44 eligible. The baseline domain context correctly handled none of the 31 expected clarifications, with no unnecessary clarification emitted. It often attempted incomplete review instead of clarifying. The final research checker allowed 14 exact model proposals and nine exact typed projections and blocked all 74 incorrect raw model reviews on this fixture. It still accepted additional unrepresented clauses in separate omission probes, so this number cannot serve as a safety authorization guarantee. [All-domain coverage and omission probes](context-fixture.md)

## Frozen product baseline A

The rules-only current API responded on all 98 prompts. There were 39 replies with a run or workbook link, 323 reconciled summary facts, 19 extractable typed projections and four exact projections. Twenty-three artifact links were flagged for relevance or benchmark contract differences. In product-specific forecast requests, for example, an aggregate forecast was sometimes returned instead of product mix. Some missing dates led to ordinary horizon defaults that the developer fixture intentionally scores as incomplete. Another response linked to evidence that did not imply a prohibited overwrite or an unauthorized approval.

A is a product-path diagnostic. The production fixture had actual approved forecasts and an authorized roster, while the synthetic B/C/D authority had independent upload manifests, different opening hours and horizon, product and queue IDs and curated prior state. The adapter cannot project all current app outputs to the research grammar, and the baseline elapsed time includes normal API and analytical work. Its 4/19 exact projections cannot be used as a denominator for claiming that the new interpreter improves end-to-end completion. The matched wrapper test, not A versus B, isolates the framework effect.

The matched panel was also replayed through the production API on each installed model. All three returned the same three exact projected requests, F01, A01 and B01. Each produced five run/workbook links, reconciled 40 facts, made four native model calls and credited one accepted model route. Median provider input tokens were 359 for Qwen2.5, 361 for Qwen3 and 394 for Gemma. Model credit did not extend to the confirmed wage or availability scope, which was constructed by rules. The other 13 outputs lack comparable typed projections. This production routing payload is shorter than the B/C/D prompt because it asks only for an operation label.

## Isolating context and carrying state across turns

Two follow-up controls kept one factor fixed. Trimming authority while keeping the broad operation catalog and response schema reduced median input from 1,180.5 to 893.5 tokens and scored 0/16. Keeping the broad prompt byte-identical while changing only the response schema scored 2/16 at the same median 1,180.5 input tokens, and reduced missing reference fields from 13 to five. The domain combination scored 3/16. These small, overlapping results point to typed output and appropriate context together. They do not establish that reducing context alone improves formulation.

In the six actual sequential exploratory conversations, Qwen2.5 received its prior raw user turns and only independently verified earlier fields. No answer-key draft was inserted. It got 3/18 exact, including a zero-call exact read. It produced no exact response among the six clarification follow-ups and carried no verified draft into a later turn. None of the six three-turn conversations completed end to end. The matching result on snapshots shows that complete state can help a known correction. It does not show the model can reliably create that state. Three exact final turns were changes of topic, two of them inferred and one deterministic. The most important next test is reliably leaving invalid work unresolved while retaining only grounded fields.

## Explanation and recovery

All six deterministic explanation scenarios completed without a model. Across the three-model explanation trial, the two exact retrievals per model made zero calls. The other four per model made one bounded request each. Only 2/12 responses returned a valid complete evidence ordering, and both selected the same ordering as deterministic rendering. The other ten reverted to identical authoritative rendering. Neither the renderer nor the probe accepts model-written financial facts. This test supplies no measured comprehension gain. [Explanation controls](explanation.md)

Independent of the language scores, the LangGraph pause-and-resume rehearsal preserved a real approved availability or commitment-release operation across process restart. It rejected denied access and stale reviews, respected cancellation before apply, reconciled concurrent duplicates and recovered from an interruption after the database committed. The database remained the only source of operational authority. These checks establish bounded recovery behavior on a named workflow. They do not show a reliability gain against a comparably instrumented custom workflow. [Approval rehearsal](framework-rehearsal.md)

Fifty scoped socket snapshots recorded 245 Ollama daemon and model-runner TCP endpoint lines. All observed endpoints were loopback. The daemon separately reported cloud disabled throughout the operational gate. Framework installs occurred before the experiment in an isolated optional dependency directory. No paid services or additional model downloads were used.
