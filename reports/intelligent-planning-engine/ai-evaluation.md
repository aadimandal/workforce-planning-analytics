# Local model and intent routing evidence

## What failed at the published checkpoint

The model proposed one native tool call during the six-turn audit. Its operation was `plan_summary`, but it supplied null for the optional location and role fields. The schema allowed those strings to be omitted and rejected null. The other four model calls returned prose. A sixth request was blocked because Paris was outside the dataset. All six application checks passed through deterministic routing or a deterministic block. [Published assistant evidence](../workforce-ai-platform/assistant.md)

The Ollama adapter successfully carried requests and replies. The disagreements were about whether to emit a tool call, how to represent optional arguments, and which operation represented the question. A free-form response from the model could never supply a numerical result.

## Routing changes

Loopback Ollama uses its `/api/chat` structured output mode. The contract permits an object with a single operation from the existing registry or `clarify`. The model receives the current question, up to two prior user turns and, when available, the previous validated planning operation. Computed assistant prose, prospective estimates and uploaded rows are omitted from that context. Workspace access, planning scope, scenario parameters and current approvals stay with the application. If the operation disagrees with the independently resolved request, the application uses the existing deterministic reply. If an accepted tool fails, it returns no completed analytics.

This mode uses the same validated tool handlers as the published application. Both modes retain the pre-existing structured compound workflow for independently supported steps, outside the model classification probe. The mode handles a single operation per model request. General orchestration of configuration extraction, dataset profiling, forecasting and service evaluation still requires typed capabilities and dependency checks for those operations.

The OpenAI-compatible and Anthropic transport contracts are preserved. A local operator can set `WPA_CHAT_OLLAMA_ROUTING=native` to use Ollama's native compatibility-mode tool calling. The server's request validation applies to both modes. [Operation gate](../../backend/chat/agent.py) · [Provider adapter](../../backend/chat/providers.py)

## Executed comparison

The development Mac is an Apple M1 Pro with 10 cores, 16 GiB unified memory and 627 GiB available on the data volume when checked. The existing Ollama cache contained only `qwen2.5:1.5b` in Q4_K_M quantization, 986,061,892 bytes on disk. Ollama 0.40.18 reported 1,169,371,954 bytes resident at 4,096 context tokens. This is the runtime allocation, which excludes peak system memory. A temporary loopback daemon ran with cloud access disabled, using the existing cache. There were no additional downloads or paid model calls.

The fixed audit set has 18 requests, including 11 supported direct operations, one deterministic compound workflow and six requests that should return no facts. The 14-case verification set has 11 supported direct operations and three blocked or unrelated cases. It was written before the final instructional update and scored once afterward. All strategies used the same two-site synthetic data and independent expected scopes. Five audit turns and five verification turns preserved conversation state. A short warm-up ran outside the timed requests and strategy order alternated by case.

| Suite and mode | Correct model proposals accepted | Application cases passed | Provider calls | Median provider time | Median application time |
| --- | ---: | ---: | ---: | ---: | ---: |
| Audit, deterministic | 0 by design | 18/18 | 0 | | 28.3 ms |
| Audit, native | 6/11 | 18/18 | 12 | 482.1 ms | 402.8 ms |
| Audit, structured | 9/11 | 18/18 | 12 | 181.8 ms | 203.4 ms |
| Verification, deterministic | 0 by design | 13/14 | 0 | | 82.2 ms |
| Verification, native | 2/11 | 13/14 | 12 | 542.2 ms | 567.5 ms |
| Verification, structured | 9/11 | 13/14 | 12 | 183.3 ms | 259.8 ms |

A correct accepted proposal required the independently labeled operation to be the actual model response and the server to execute it with an AI receipt. The native engine may correct a model's proposed operation using the deterministic request, which this metric does not credit. Application checks measure grounded scope, operation, benchmark values where specified and absence of numerical facts in clarification cases. Total application time includes deterministic requests that skipped the provider, and some performed new planning computations.

The first live iteration of the constrained contract accepted six of 11 audit operations. Clarifying the boundary between a date-specific demand forecast and a peak query, distinguishing cost-only from combined totals, and including a previous validated operation improved that count. Two brief audit follow-ups and a paraphrased date-only follow-up still received the wrong operation from the model and used independent deterministic routing. The verification question “What is the expected payroll for all sites on Friday?” exposed one shared parser defect. “Expected” is misread as a separate demand request, so the system returns a combined forecast and wages. The actual payroll figure remains grounded and the operation-level check correctly fails.

The initial structured mode proposed a registered planning operation for an unrelated astronomy request. The current mode abstained on that audit case, yet proposed an unrelated operation on a chemistry instruction in the verification set. The application refused both unrelated requests in the absence of a supported user intent, and all nine clarification cases returned without numerical facts in every mode. These checks demonstrate bounded classification and safe fallback on one model and two synthetic suites. Business requirement extraction by the model, file interpretation, generalized multi-step autonomy and improvements from larger models remain unmeasured.

A separate execution of the original six-turn replay against the full FastAPI app and a fresh SQLite database passed all six assertions. Structured mode supplied three accepted operations. The two scope-only follow-ups used deterministic routing and still reproduced North's 588 demand units, 101 paid hours and $2,014 in modeled wages. Paris was blocked before the provider call.

## Reproduce

Install the repository dependencies and run Ollama with the model already installed. The benchmark refuses external provider addresses.

```sh
python -m examples.benchmark_intent_routing --model qwen2.5:1.5b --suite audit
python -m examples.benchmark_intent_routing --model qwen2.5:1.5b --suite verification
WPA_CHAT_MODEL=qwen2.5:1.5b python -m examples.replay_grounded_chat
python -m pytest -q tests/test_intelligent_routing.py tests/test_chat_ai.py tests/test_chat_grounding.py
```

The focused regression passed 46 tests in 12.45 seconds. It covers malformed outputs, injected scope and assumptions, prior operation context, numerical provenance, unavailable providers and safe loopback selection. The raw synthetic traces include replies, emitted labels, application decisions and a per-call timeline.
