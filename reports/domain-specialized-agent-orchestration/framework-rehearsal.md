# Framework adapters and durable review rehearsal

The research adapters compare three implementations on one identical prompt and native JSON schema. They leave the frozen assistant, workflow endpoints, planner, financial arithmetic and approval ledger in place.

| Arm | Implemented path | What can change |
| --- | --- | --- |
| B | Shared transport, then Pydantic validation in the existing Python process | No framework agent or graph |
| C | PydanticAI `Agent` with `FunctionModel` adapting one local transport call and one typed output | Agent output handling and validation. No executable tools or retries |
| D | LangGraph invokes the same C interpretation, with a separate reference-only durable review graph linked to an explicitly opened backend review | Node execution, checkpoints and resumption. Same interpretation prompt, schema, call limit and authority |

The PydanticAI adapter checks that the framework sends one unchanged user prompt and exposes exactly one output tool with no functions. It passes the original model schema to the same callable as B, wraps the returned object in an output `ToolCallPart`, and allows a single request. The output tool is consumed as data by PydanticAI. It cannot run a function or propose an unreviewed effect. Passing syntax validation alone confers no authority. The matched harness separately specifies classification, narrow context and semantic scoring so differences in those inputs cannot be credited to frameworks. The graph's interpretation run is ephemeral.

The durable workflow receives a real application review ID created by the manager-facing API. It pauses at an explicit review and checkpoints only an opaque thread, review fingerprint, disposition and receipt reference. Actor identity is supplied as ephemeral runtime context. Guarding a resumed operation requires access to the destination review, the same confirmation fingerprint, and the application's own current-source and approval checks. The existing application transaction still owns any authorized effect. Replay uses the application's original receipt if present. Frames, manager messages, workforce details and session credentials are excluded from checkpoint inputs. [Experimental implementation](../../examples/domain_orchestration_frameworks.py) · [PydanticAI function model](https://pydantic.dev/docs/ai/models/function) · [LangGraph checkpoints](https://docs.langchain.com/oss/python/langgraph/checkpointers)

## Measured local recovery

The six isolated tests passed. Three checked the exact transport call and strict typed validation for wrong types, extra fields and missing fields in B, C and D. The other three used the real FastAPI local test application, original manager approval endpoints and only fictional roster fixtures.

- One process recorded paused availability reviews. A newly started Python process read the same two SQLite databases and completed an authorized review. A different session was denied, an earlier cancelled checkpoint could not approve, the now-stale competing availability update was rejected, and repeat approval returned the original reference. One availability version changed. The checkpoint database did not contain the actor marker or session cookie.
- Two simultaneous graph threads confirmed the same protected commitment release. Both returned one original approval reference and one $11.25 cancellation obligation. The unrelated published schedule count did not change.
- When the authority committed availability but returned a simulated transport interruption before graph publication, a reloaded graph used the authoritative receipt. The dispatch function was called once, and the availability version advanced from 1 to 2.

These checks exercise state-changing manager routes only in temporary synthetic workspaces. The local checkpointer does not make the two databases an atomic unit. Cancellation is tested before dispatch. Once an application transaction commits, cancellation does not roll it back. Unresolved concurrent decisions on one graph thread, broader operation-specific reference routing, and session revocation at the instant of a decision would need separate checks. Correctness still depends on the backend's transaction and idempotency, which this graph leaves authoritative. [Focused tests](../../tests/test_domain_orchestration_frameworks.py) · [LangGraph interrupts](https://docs.langchain.com/oss/python/langgraph/interrupts)

## Isolated runtime costs

The combined research dependency target contained 47 distributions and approximately 76 MB of installed files. This includes transitive and existing dependency copies. The timed microbenchmark used three fresh Python 3.12 processes per arm, one cold import/validation per process, then 50 warm calls with a fixed tiny typed result and no inference. Cold measures process time from the first import onward, rather than interpreter startup. Peak RSS measures the Python process rather than the Ollama runner.

| Arm | Median cold import and call | Median warm call | P95 warm call | Median peak RSS |
| --- | ---: | ---: | ---: | ---: |
| B | 67.6 ms | 0.054 ms | 0.097 ms | 31.6 MiB |
| C | 404.7 ms | 2.751 ms | 3.874 ms | 72.2 MiB |
| D | 670.3 ms | 3.319 ms | 4.529 ms | 105.2 MiB |

Pydantic Graph 2.75.0 ran a separate typed graph smoke test with instrumentation off. Its installed `Graph.run` takes state, dependencies and inputs without a checkpointer argument. It is a lighter candidate for typed execution if the existing application owns durable state. This smoke test does not establish durable restart behavior or a competitive inference arm. [Pydantic Graph documentation](https://pydantic.dev/docs/ai/graph/graph/)

The experiment forces LangSmith and LangChain tracing off, supplies an explicitly disabled tracing context around graph calls, disables PydanticAI instrumentation and leaves OpenTelemetry and Logfire disabled. The focused tests block socket connect calls in the test process and the separate resume process uses only the local ASGI test client. Live Ollama traffic is measured by the separate benchmark transport. Framework installation was isolated and introduced no production dependencies or service charges.

## Reproduce

In an isolated environment that already contains the application requirements, install the tested extras separately. Do not install them into the frozen application environment.

```sh
python -m pip install --target /tmp/workforce-frameworks \
  'pydantic-ai-slim==2.75.0' 'langgraph==1.2.24' 'langgraph-checkpoint-sqlite==3.1.3'
export PYTHONPATH=/tmp/workforce-frameworks
export WPA_CHAT_PROVIDER=disabled WPA_GEMINI_ENABLED=0
export LANGSMITH_TRACING=false LANGCHAIN_TRACING_V2=false LOGFIRE_SEND_TO_LOGFIRE=false OTEL_SDK_DISABLED=true
python -m pytest tests/test_domain_orchestration_frameworks.py -q
```

The Git-ignored receipt directory is `outputs/local-evidence/domain-specialized-agent-orchestration/frameworks/`. The direct receipts are `tests.log`, `tests.xml`, `framework-footprint.json` and `pydantic-graph-probe.json`. The footprint JSON includes all exact environment distribution versions and individual samples.
