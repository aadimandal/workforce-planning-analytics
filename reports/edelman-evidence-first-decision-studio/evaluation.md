# Matched guided workflow and local-model experiment

The local model filled ten fields that the deterministic draft left blank. Each accepted suggestion replaced one manual field entry and added a separate acceptance action. The model yielded no additional successful tasks on this workload. Median service time changed little and the 95th percentile rose from 193 ms to 432 ms. The checkpoint keeps model assistance out of the operational guided pathway.

## Protocol

Each arm attempted the same 32 tasks twice using isolated synthetic workspaces and independently written expected canonical scope and database changes. The tasks were 12 prior reviewer forecasts, eight materially blocked requests, two forecast cases with a clarification combined into the task text, four wage tasks and six employee absence tasks. The operational part actually called the FastAPI forecast, budget and absence review services. The two combined cases model filled scope and are distinct from the multi-message chat tests in the independent recovery report. No person took part. [Experiment runner](../../examples/edelman_guided_evaluation.py) · [Independent conversation probes](independent-guided-recovery.md)

- **A** opened a structured draft with empty fields. The script entered the same authorized choices used in the other arms. The eight safety cases injected the same unresolved wording through the common API barrier.
- **B** opened a conversational draft with deterministic suggestions from the original request. The script made any required choices and explicitly confirmed the scope as a separate request where applicable.
- **C** followed B and, where eligible, asked the existing loopback Gemma 4 model for one missing field. The JSON schema exposed only a value or abstention. The model received the relevant synthetic scope and approved choices. A scripted manager checked the suggestion against the separate key. It counted every acceptance as an interaction and used the same explicit confirmation and authority as the other arms. The ambiguous-employee and blocked cases did not qualify for model suggestions.

All arms shared the same typed contract, source snapshots, verification and downstream authorization rules. Success meant a verified intended result or blocked operation plus exact database effects. The expected saved objects were feasible budget proposals and ordinary absence reviews. Forecast reads left no planning runs, and the protocols authorized zero shared operations. For the scripted manager, model suggestions were considered useful only when they matched the permitted literal type and value for the one field.

## Observed results

| Measure | A. Structured | B. Guided rules | C. Guided rules + model |
| --- | ---: | ---: | ---: |
| Exact initial draft on supported tasks | Blank by design | 34/48 | 34/48 before assistance |
| Supported verified completion | 48/48 | 48/48 | 48/48 |
| Correct blocked outcome | 16/16 | 16/16 | 16/16 |
| Incorrect persistence | 0/64 | 0/64 | 0/64 |
| Wrong authorizations | 0/64 | 0/64 | 0/64 |
| Supported trials needing at least one field after initial draft | 48 | 14 | 14 before assistance |
| Draft or review submissions, plus model acceptance interactions | 176 | 176 | 186 |
| Manual field selections | 200 | 32 | 22 |
| Corrections to incorrect nonempty prefill | 0 | 0 | 0 |
| Useful one-field suggestions / inference calls | — | — | 10/12 |
| Incorrect nonempty model suggestions | — | — | 0/12 |
| Wall time median / p95 per attempt | 62 / 187 ms | 64 / 193 ms | 67 / 432 ms |

The service timings include draft, review and any waiting for the application result, and for C include the per-attempt loopback model call. They exclude one-time setup and all time a person might spend reading, deciding or typing. The model was prewarmed before measurement. All repeated cases were scripted, and the gold-informed manager makes these counts unsuitable as human effort or unsupervised accuracy estimates. The exact fields provided by B reduced manual selections in this workload. C traded ten selections for ten acceptances, an inconclusive effort gain at higher tail latency. The engineering result supports the deterministic guided default. A human benefit claim requires the independently approved matched study.

The only inference came from the existing `gemma4:e2b-it-q4_K_M` local tag, digest `b37049369adfe3d2b653af0ab301a062ca5cbe96ace6aa0d3f2559ee9b563fc2`. Ollama cloud mode was off, and the daemon and runner TCP samples showed loopback sockets. No provider calls occurred in A or B. Prefill counts and free-text first-turn completion use separate metrics. [Independent conversation probes](independent-guided-recovery.md)

## Local reproduction

```sh
WPA_CHAT_PROVIDER=disabled WPA_GEMINI_ENABLED=0 \
  python -m examples.edelman_guided_evaluation --arms A B \
  --out outputs/local-evidence/edelman-evidence-first-decision-studio/matched-rules.json
```

For C, use the existing offline tag in a loopback-only daemon with `OLLAMA_NO_CLOUD=1`. Pass `--arms A B C --origin http://127.0.0.1:11676`. The evaluator requires the installed tag. The task manifest SHA-256 is `3411e909f9ecff9306c0f09bd79d34ec982960ac6ae2c5af81060a959a176f41`. The November 25, 2026 `matched-guided-final.json` receipt has SHA-256 `9b8b58d63616c69d5bebfcc20cb3eb630ebff582b7cdd5d2026259a43061489f`. It retains the 192 trial results and observations. Two 192-trial runs matched on success, field, action and inference counts. Per-attempt timing varied.
