# Validation and reproduction

The production regression ran against competition candidate `34e154f97c093e9e3584442ad750d89c58b57f55`. The research branch adds no production backend, frontend, engine, application dependency or study changes. The app's full existing Python suite passed 903 tests and 25 subtests. A clean checkout built its UI with a separate offline npm install and passed 22 Node tests, 33 development Chromium workflows, 11 built-app workflows and six dedicated built study rehearsals. The synthetic studio numerical receipt was byte-identical to the competition receipt. The bounded oracle matched 119 frontier points. The restricted INRC-II replay matched 30 exact min-cost-flow optima. The additional experimental Python suite passed 15 tests, including 6 framework, 6 context and 3 explanation checks.

| Gate | Local receipt beneath `outputs/local-evidence/domain-specialized-agent-orchestration/` |
| --- | --- |
| Frozen Python and research suites | `logs/python.xml`, `logs/python.log`, `logs/research.xml` and `logs/research.log` |
| Node and offline production build | `logs/javascript.log`, `logs/build.log`, `logs/dependencies.log` |
| Standard, built and study browsers | `logs/browser-development.json`, `logs/browser-built.json`, `logs/browser-study.json` |
| Exact optimization and studio workflow | `frontier.json`, `inrc2.json`, `flagship.json` |
| Historical local model calls | `historical/` and `logs/historical-local.log` |
| Matched and additional research | `live/plan.json`, `live/*-rows.jsonl`, `live-recount.json`, `extras.json`, `explanation.json` |
| Current assistant | `production-rules-proper-scope.json` and per-model panel receipts |
| Checkpoint and local-only controls | `frameworks/tests.xml`, `frameworks/framework-footprint.json`, `logs/local-sockets-and-rss.log` |

The controlled model client rejects non-loopback origins, credentials, fragments and redirects and disables inherited proxies. It verifies the daemon reports cloud disabled and only calls installed tags that have no remote alias. No model code path can submit an approval. Framework tracing and telemetry are explicitly disabled, and the workflow tests block network sockets. The runner samples operating-system sockets during local inference and records provider-reported input and output tokens. These are experiment-level checks, with no claim of OS-wide network observability. OSS packages can be installed in a separate research environment. The normal product dependencies are unchanged.

## Reproduction

Start the existing cached Ollama binary with `OLLAMA_HOST=127.0.0.1:11673` and `OLLAMA_NO_CLOUD=1` and point it at the already installed models. Keep Gemini disabled. Use the project's Python requirements and a separate dependency target for optional research frameworks. Never point the scripts at a live workforce workspace.

```sh
python -m pip install --target /tmp/domain-frameworks 'pydantic-ai-slim==2.75.0' 'langgraph==1.2.24' 'langgraph-checkpoint-sqlite==3.1.3'
export PYTHONPATH=/tmp/domain-frameworks
export WPA_GEMINI_ENABLED=0 OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1
evidence=/tmp/edelman-orchestration
python -m pytest -q tests/test_domain_orchestration_{frameworks,context,explain}.py
python -m examples.domain_orchestration_live --out "$evidence/live"
python -m examples.domain_orchestration_analysis recount --input "$evidence/live" --out "$evidence/live-recount.json"
python -m examples.domain_orchestration_analysis extras --out "$evidence/extras.json"
python -m examples.domain_orchestration_baseline --out "$evidence/production-rules.json"
```

The historical replay uses `examples.edelman_local_benchmark --mode held` with one pinned model at a time. The explanation probe reads the local fresh flagship and frontier receipts. See [explanation instructions](explanation.md) and [framework lifecycle reproduction](framework-rehearsal.md). Runtime, memory and model-token results apply to this arm64 configuration. The underlying application emits existing Pandas, Starlette and statistical convergence warnings. No experimental result was promoted to the competition or study release.

The research branch is `feat/domain-specialized-agent-orchestration`. The final full commit, study-candidate identity, git status check and receipt hashes are in the local `research-manifest.json`. Model calls and package installation were permitted only for this local experiment and did not alter the frozen application release.
