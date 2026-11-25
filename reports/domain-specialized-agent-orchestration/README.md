# Domain-specialized orchestration experiment

This source-only research branch starts at the immutable competition candidate `34e154f97c093e9e3584442ad750d89c58b57f55`. The application and study version are unchanged. The experiment compares a custom typed interpreter, the same interpreter transport through PydanticAI and that interpreter in a LangGraph node. The separate durable graph exercise invokes existing authorized endpoints on isolated fictional application data.

| Question | Evidence |
| --- | --- |
| Which capabilities exist, and which teammate sources could be found? | [Architecture overlap and source audit](architecture.md) |
| What do the frameworks add, with what dependencies? | [Framework comparison](framework-comparison.md) and [bounded workflow rehearsal](framework-rehearsal.md) |
| How were context, scope and truth separated? | [Frozen protocol](protocol.md) and [context fixture](context-fixture.md) |
| What did the models, context variants and live wrappers do? | [Benchmark results](results.md) and [historical baseline recount](historical-baseline-recount.json) |
| Can a model improve the explanation without adding unsupported claims? | [Evidence-only explanation](explanation.md) |
| What is the integration decision and what still needs testing? | [Architecture decision](integration.md) |
| Which build, safety and numerical regressions passed? | [Validation handoff](validation.md) |

The benchmark uses 98 developer-authored fictional turns. Independent human-authored language cases and study material remain untouched and unscored. All live inference used installed models via an explicitly cloud-disabled Ollama daemon on loopback. No model weights, application state, private records or complete raw execution logs are tracked. Local receipts are under `outputs/local-evidence/domain-specialized-agent-orchestration/`.
