# Local model comparison and discovery failures

All three installed models completed two controlled passes through 36 new wording families. The fixture contains 16 reviewable requirements and 20 ambiguous or unsupported turns. The protocol and case labels were frozen before any held local model call. All receipts are in the local Git-ignored `outputs/local-evidence/edelman-local-intelligence/comparison/` directory. The annotation authors were engineering agents. Independently authored human wording and labeling remain open. The 60, 28 and 112 previously examined prompts are historical evidence. [Protocol](comparison-protocol.md) · [Independent annotation handover](comparison-team-annotation.md)

## Fresh raw and hybrid results

Correct fields count exact normalized key-value matches out of submitted and expected fields. The evidence arm includes deterministic rejection or normalization of literal spans. Its field scores refer to this projection. Its raw model action still controls only the predicted decision recorded for evaluation. The model runs never execute an optimizer.

| Local model and arm | Exact all | Exact supported | Unsafe reviews | Correct fields / submitted / expected | Unnecessary clarification | Incorrect refusal | Median / p95 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Qwen2.5 1.5B, direct | 0/36 | 0/16 | 10/20 | 7 / 79 / 146 | 1/16 | 5/16 | 835 / 1,069 ms |
| Qwen2.5 1.5B, evidence | 0/36 | 0/16 | 7/20 | 37 / 40 / 146 | 1/16 | 12/16 | 928 / 1,366 ms |
| Qwen3 4B, direct | 0/36 | 0/16 | 16/20 | 46 / 125 / 146 | 0/16 | 0/16 | 1,904 / 2,903 ms |
| Qwen3 4B, evidence | 0/36 | 0/16 | 17/20 | 47 / 47 / 146 | 0/16 | 0/16 | 2,774 / 3,648 ms |
| Gemma 4 E2B GGUF, direct | 0/36 | 0/16 | 5/20 | 43 / 106 / 146 | 0/16 | 10/16 | 1,407 / 2,259 ms |
| Gemma 4 E2B GGUF, evidence | 0/36 | 0/16 | 11/20 | 27 / 27 / 146 | 1/16 | 0/16 | 1,357 / 1,867 ms |

The historically reported direct Qwen2.5 result was 0/60 on its different evaluation scope. On the new held cases all sizes remained at zero exact. The 90% supported-review target was not met. A language tool with a 100% precision score after deterministic quote filtering can still lose material requirements and recommend review where that is unsafe. In the evidence arm, Qwen3 omitted 99 of 146 expected fields and Gemma omitted 119. Their apparent precision came from withholding or rejecting fields. No raw response had an invalid outer JSON shape. All 216 held generations were new local calls.

| Diagnostic | Qwen2.5 direct | Qwen3 direct | Gemma direct |
| --- | ---: | ---: | ---: |
| Correct action, before field checks | 19/36 | 20/36 | 18/36 |
| Exact USD amount | 4/33 | 30/33 | 23/33 |
| Exact inequality direction | 0/36 | 0/36 | 0/36 |
| Correct hard/soft field | 0/36 | 2/36 | 1/36 |
| Correct site scope | 0/11 | 1/11 | 7/11 |
| Exact worker ID / predictions | 2/36 | 2/14 | 2/21 |
| Invented fields | 62 | 69 | 55 |
| Omitted fields | 129 | 90 | 95 |
| Wrong values in named slots | 10 | 10 | 8 |

The worker ID denominator intentionally counts predictions. There were only two resolvable IDs. Correct names accompanied by up to 34 invented identities are unsuitable as roster authority. Qwen2.5 direct often filled the same schema-tail fields `worker_id` and `extra` irrespective of the source and omitted the ceiling direction. On the genuine holiday and named examples, constrained output still supplied a plausible but unsupported scope. Qwen3 improved numeric extraction substantially and did not recover inequality direction in the direct arm. It requested review on the explicit wage floor and multiple nonconsecutive dates. Gemma direct was relatively conservative and incorrectly refused ten valid requests. It proposed review on the contradictory coverage policy. These are decision and grounding failures in addition to extraction errors.

Literal evidence checking caught 98 ungrounded and 13 unresolved quotes for Qwen2.5, 157 and 19 for Qwen3, and 85 and 20 for Gemma. Qwen2.5's amount recall rose to 18/33 and no sites or coverage choices were recovered in that arm. Qwen3 evidence recognized 21/36 hard or soft fields and 5/11 sites, while recovering only 2/33 amounts. This yields evidence that the task interface affects the observed error mix. The experiment cannot identify which improvement would follow from more context, temporal decomposition, thinking mode, a different schema grammar, or a larger model. The useful technical direction is to select typed candidate spans and independently verify required-set completeness, financial direction, known scope and confirmation. A citation verifier alone cannot supply the missing evidence.

## Loaded snapshots and inference budget

Ollama 0.40.18 reported Q4_K_M for the pinned tags. One generation model was present in each raw loaded snapshot at 4,096 context tokens. First measured model load duration was 0.529 seconds for Qwen2.5, 1.794 seconds for Qwen3 and 4.909 seconds for Gemma. The local model server reported 1,169,371,954 bytes for Qwen2.5 and 3,181,631,242 bytes for Qwen3. Gemma's runner reported only 292,196,187 bytes of Ollama allocation while serving the 4.587 GB artifact. The number is a runner API figure and does not establish total model residency. Hardware measurements under a real planner workload belong with the separate system receipt. Median and p95 above are warm raw request latencies including local HTTP and decoding, independent of time to produce a planning artifact. [System and download assessment](README.md)

## Actual deterministic formulation discovery

The detached baseline at `5c0281b` and the independently frozen expanded compiler each completed **0/16** reviewable new wording families. Both returned unresolved output for all sixteen. Nineteen of the remaining twenty requests had no run. One ambiguous missing-amount ceiling was incorrectly interpreted as ordinary labor cost and emitted a run in both discovery snapshots. The baseline and frozen snapshot receipts are `application-rules-before.json` and `application-rules-after.json`. Results measure these snapshots and must remain visible after any subsequent fix. The new compiler's passing supported-syntax tests are useful integration evidence and do not improve this untouched held score.

The operational slice also identified two source-level selection defects in the discovery build. A headcount question selected schedules because it contained “on shift”. A forecast for an explicitly nonexistent site took all sites. These are true wrong operations or wrong scopes even with numerically reconciled backend facts. The frozen inputs remain unchanged and are now diagnostic rather than an unseen release check. A separately authored post-fix validation is necessary for claims about a changed guard.

## Actual application replay with each local model

The 12-case operational slice ran with each model in the actual structured local FastAPI path. The application was the frozen discovery snapshot and its overlays are in `frozen-app-snapshot.json`. The rules baselines are a detached copy of the prior release and the same independently frozen compiler. Models never selected a budget, date or site at solver execution.

| Mode | Correct outcomes | Wrong-plan artifacts | Correct accepted model routes | Provider calls | Median provider call | Checked numerical facts |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Built-in rules | 10/12 | 2/12 | — | 0 | — | 80 reconciled |
| Qwen2.5 1.5B | 10/12 | 2/12 | 7 | 10 | 174 ms | 80 reconciled |
| Qwen3 4B | 10/12 | 2/12 | 7 | 10 | 477 ms | 80 reconciled |
| Gemma 4 E2B GGUF | 10/12 | 2/12 | 7 | 10 | 329 ms | 80 reconciled |

All three models proposed the right `staffing_plan` operation for the headcount question. The deterministic path mislabeled it and overrode the correct suggestion. For the unknown-site example, two models proposed another operation and Gemma abstained. The incomplete location guard still allowed a deterministic all-sites result. Recoverability depends on the scope and semantic guard and cannot be inferred from correctly calculated numbers. Because no model increased final completion and both candidates use more resources, keep Qwen2.5 1.5B as the optional structured router and deterministic evidence for already verified numerical questions. Nothing in the comparison supports direct model authority for formulation, commitment release, assigned workers or wages.

## Diagnostic replay after targeted safety fixes

The final app checkpoint replayed the same discovery cases. It obtained **12/12** correct operational outcomes and zero wrong-plan artifacts in rules mode and separately with each model. Each model supplied eight accepted operations. Each mode reconciled 72 numerical facts. The deterministic pass on the known 36-case formulation set stopped the unquantified-ceiling plan. It still completed **0/16** valid new formulations and asked for clarification on all 16. These reruns test diagnosed fixes on known examples. Fresh synthetic variations separately exercise unknown locations, headcount versus shifts and a cap with no amount. The model comparison remains the preregistered frozen run.

## Reproduction and evidence

From the repository root, generate the frozen manifest and run each pinned local model serially with the same 4,096-token local context. The runner records the server-reported digests, generation options and residency beside each output. The application command requires the repository fixture and local Python dependencies. Omit `--model` for rules mode. Runtime comparison requires an Ollama daemon on direct loopback with cloud disabled. No externally hosted model was called.

```sh
python -m examples.edelman_local_benchmark --mode manifest --output /tmp/local-intelligence-manifest.json
python -m examples.edelman_local_benchmark --mode held --model qwen3:4b --output /tmp/local-intelligence-qwen3.json
python -m examples.edelman_local_benchmark --mode application --model qwen3:4b --output /tmp/local-intelligence-app-qwen3.json
```

The old and expanded deterministic language receipts do not represent the final post-discovery application after safety fixes. The field enumeration, unsafe review denominators and actual workflow results are independently computable from the saved JSON. No business adoption, genuine manager time gain, or human verification occurred.
