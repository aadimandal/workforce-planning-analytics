# Live zero-cost formulation results

One already installed model completed the full experiment. Qwen2.5 1.5B Q4_K_M on Ollama 0.40.18 was called 176 times on scored synthetic prompts, plus a separate development transport check and warm-up. All scored calls ran on loopback using the same model digest, generation seed, temperature, 4,096 context and 180 output-token cap. No hosted inference, model downloads, new credits or incremental API or infrastructure charges were incurred. These compare response formats on one local model. A cross-model performance ranking requires an approved additional local model download or authorized free-tier setup. [Protocol](zero-cost-formulation-protocol.md) · [Hardware and candidate downloads](zero-cost-local-models.md)

## Genuine model proposals

| Prompt set and raw approach | Exact | Exact supported | Unsupported review | Field precision | Field recall | Supported with material omission | Median and p95 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 60 historical held amount variants, original direct JSON | 0/60 | 0/22 | 9/38 | 19/134 | 19/50 | 17/22 | 641 / 901 ms |
| 60 historical held amount variants, typed review card | 0/60 | 0/22 | 38/38 | 42/256 | 42/50 | 6/22 | 623 / 681 ms |
| 28 new language requests, original direct JSON | 0/28 | 0/10 | 5/18 | 4/56 | 4/27 | 10/10 | 559 / 618 ms |
| 28 new language requests, typed review card | 1/28 | 1/10 | 18/18 | 24/115 | 24/27 | 2/10 | 617 / 691 ms |

Both formats returned parseable shapes on all scored cases. Semantic failures remained pervasive. The direct control reproduced the prior result exactly on historical amounts. The card recovered more explicit fields and missed fewer requested values, but almost always populated unstated scope and coverage. It proposed review for every unsupported case. The raw runner never invoked the solver. Median measured generation throughput ranged from 77 to 87 tokens per second across arms. Server memory is separately measured. These latency numbers are per-model HTTP round-trip times on one Mac and include no browser or solver time.

This result rejects deploying either raw format as an authorizer of wage caps or schedule assumptions on Qwen2.5 1.5B. Keep the verified compiler and approved model-independent calculation path. A successful parse, a function-calling capability flag or a shape-constrained response does not establish understanding. Even a stronger model requires separate acceptance thresholds for unsupported user requirements and exact mathematical formulation.

## Guarded application and discovered regression

| Prompt set | Exact before / after | Wrong plan before / after | Clarified or blocked without a correct review after |
| --- | ---: | ---: | ---: |
| 60 historical held amount variants | 60/60 → 60/60 | 0/60 → 0/60 | 38 |
| 28 new language requests | 18/28 → 18/28 | 11/28 → 0/28 | 28 |

The first discovery run returned an ordinary labor-cost plan for eight unsupported and three otherwise expressible cap paraphrases. The app had recognized wages but missed the monetary constraint in these forms. Examples included "firm ceiling of $2,150.01 on direct wages", "the staffing wage limit at South is $457.00", and "limit payroll to $413.12 with an extra ten minutes of paid meal coverage". The intent layer now treats currency expressions outside the reviewed budget workflow as unresolved monetary requirements. The model and solver are bypassed until the sentence can enter the exact approved review path. Ten additional paraphrases and two controls ran through the actual app test. The pre-fix result is retained.

Safety improved on the same discovery cases. New positive formulation coverage remained **0/10**, and those ten requests need a supported rephrase or manual review. Named constraints and soft preferences are included only as negative tests here. Positive employee identity resolution, multi-step workflow execution, new model superiority, human effectiveness and a measured increase in production formulation accuracy remain open. [Intent gate](../../backend/chat/intent_validation.py) · [Fresh regression](../../tests/test_money_constraint_guard.py)

## Release routing and fallback

The separate 112-request synthetic dialogue replay exercised the actual FastAPI application and its underlying analytical engines, with an isolated SQLite workspace for each arm. The local daemon reported cloud disabled and the only installed generation model, Qwen2.5 1.5B. The rules arm made zero model calls. Both model arms used that same tag. The structured classifier sends a single operation label through the existing scope and tool validation. Native mode permits typed proposals with the same mathematical result validation.

| Mode | Correct application outcomes | Wrong plans | Raw correct model selection | Accepted correct model selection | Model calls, median call latency |
| --- | ---: | ---: | ---: | ---: | ---: |
| Rules only | 111/112 | 0/112 | n/a | n/a | 0 |
| Local structured | 111/112 | 0/112 | 22/29 | 22/29 | 34, 186 ms |
| Local native | 111/112 | 0/112 | 12/29 | 6/29 | 34, 580 ms |

All eight follow-ups passed in each mode. The same April 2026 history case was withheld because observations end on April 26, and the frozen harness counted it as the single nonpass each time. All 66 expected no-plan cases passed in all arms. The two model arms had zero observed synthetic upload or roster marker forwarding across 68 calls. Their application median response times of 6.57 ms and 6.77 ms include many requests handled before model invocation. The rules median was 6.27 ms. Use the per-call figures to compare inference cost, while the application figures reflect the early guards.

Choose deterministic retrieval for fixed verified results. Keep structured local routing as the optional language model path and do not promote native routing or unguarded formulation from this experiment. Structured routing contributes a correct accepted tool label on most of the 29 eligible cases, with identical complete application pass counts to rules alone. A more capable model needs to improve independent requirement exactness or workflow completion before increasing orchestration complexity.

## Reproduce and inspect

`outputs/local-evidence/edelman-research-and-impact/zero-cost/` contains the frozen manifest, development and live generations, both guarded run receipts, exact model artifact metadata, loaded-memory snapshot and targeted tests. The model script accepts multiple installed tags for a subsequent comparable run. It now requires a loopback server that affirmatively reports cloud disabled. The original evidence was recorded on a server started with `OLLAMA_NO_CLOUD=1` and independently confirmed through its status endpoint. The enforcement update did not change the prompts, case manifest, generation settings or scoring.

The application routing receipts are `routing-{rules,structured,native}.json`. `routing-snapshot.json` records the 108 source and synthetic fixture files and their individual hashes. The snapshot aggregate starts `0d651c7ea1df`. The subsequent safety refinement distinguishes currency from a mass unit when the message uses the word “pounds”. The frozen dialogues contain no prompts using that unit. [Routing harness](../../examples/benchmark_autonomous_dialogue.py)
