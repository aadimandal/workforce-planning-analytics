# Assistant architecture and evaluation

## What executes

| Request | Server behavior | Returned evidence |
| --- | --- | --- |
| Describe or correct a business requirement | A deterministic, bounded grammar proposes typed values and units. The user confirms the proposal against its source revision. A separately reviewed configuration can incorporate supported changes. | Revision, proposed or confirmed field state, contradictions, missing details and support status |
| Profile and prepare an attached spreadsheet | The local reader validates the file and profiles a worksheet. Confirmed mappings and the original source are both retained. The standard data workflow validates a mapped candidate before activation. | Worksheet, quality indicators, mapping revision, source hash and prepared dataset fingerprint |
| Forecast and calculate staffing in one turn | Resolve date/location/role, check active demand and supported constraints, optionally summarize observed demand, then use the canonical planning run for forecasts, staffing and workbook. | Typed workflow steps with actual completion, blocked, skipped or failure states. Completed steps link to a matching planning run. |
| Ask about one planning result or change a supported assumption | Resolve user scope or ask for clarification. The parser and optional provider select a registered operation. Typed arguments are matched to allowed roles, locations and settings. The API renders the planner's structured result. | Run ID, scope, assumptions, facts, coverage and authorized workbook. Supported demand scenarios retain their own run. |
| Review a selected operational run | Use the corresponding deterministic run-scoped query and supported scenario operations. | Cost, capacity or conditional queue metrics from the selected plan and its compared alternatives |

The basic chat registry contains history, planning settings, forecast/peak, staffing, schedules, labor costs, shortages and comparable scope queries. It caps provider rounds and operation proposals. The model sees a constrained tool interface, the allowed planning scope, the current question and at most 12 recent user/assistant messages. The server discards numerical model prose and validates each tool proposal. The server can use built-in rules for an independently resolved question when the provider is unavailable, terse, or returns a malformed proposal. A validation failure without independent scope produces clarification or a reported failure. [Tool registry](../../backend/chat/tools.py) · [Provider handling](../../backend/chat/agent.py)

The application persists completed analytical turns with their context and exact response. The APIs allow workspace-scoped listing/search, reopening, rename, archive/restore and deletion. A completed retry with the same request ID and scope replays the saved reply. A reused request ID with different inputs is rejected. A client can inspect a thread after its active data changes, while new calculations require a current scope. Deletion removes the conversation and leaves separately saved workspace runs available. [Chat API and durable context](../../backend/chat/router.py)

The composer reports real upload progress and waiting state. Workflow step receipts summarize completed server work. Stop waiting ends the browser wait and can leave server computation in flight. The implementation does not yet stream tokens or cooperatively cancel an active solve. File and business records survive restart through their workspace views. Their inline intake cards are transient. No model extracts business facts from spreadsheet cell text. [Compound workflow](../../backend/chat/workflows.py) · [Intake contracts](intake.md)

## Model boundary

The app supports a local/default rules path and configurable OpenAI-compatible and Anthropic provider bridges. The live test used Ollama's loopback OpenAI-compatible endpoint. Persisted conversations and operator-typed messages have the potential to contain sensitive information. By default external providers are blocked for uploaded planning datasets. A server operator can explicitly opt in with `WPA_CHAT_EXTERNAL_REAL_DATA=1`. A model receiving a sample-scoped chat can still see sensitive text the user types manually. Attachment bytes and worksheet previews stay in the local intake path. Use the built-in or local provider for confidential input. Third-party provider behavior was covered with HTTP stubs.

## Reproducible checks

```sh
python -m pytest -q tests/test_chat_grounding.py tests/test_chat_ai.py \
  tests/test_master_conversations.py tests/test_business_intake.py \
  tests/test_dataset_profile.py tests/test_local_persistence.py
WORKFORCE_AI_DB=/tmp/workforce-ai-replay.sqlite WPA_CHAT_MODEL=qwen2.5:1.5b \
  WPA_CHAT_BASE_URL=http://127.0.0.1:11434/v1 python -m examples.replay_grounded_chat
```

The deterministic tests cover independent numerical expectations, malformed arguments, mismatched tool selection, injected instructions, contradictory business policies, missing requirements, concurrent submissions, cross-workspace reads, active file mapping, stale or denied application and fresh-interpreter recovery. Provider stubs exercise accepted model tool calls, provider timeouts, out-of-scope calls and controlled failure paths. Intake runs a documented English grammar. No live extraction model was evaluated.

### Live Ollama observations

The six-turn replay uses 896 completely synthetic half-hour observations across two sites. Ollama 0.40.18 ran `qwen2.5:1.5b` locally. The replay asserts the full and North-only totals, the Saturday scope, a fresh +20% scenario, same-run coverage and rejection of an unknown location. The second run retained the raw synthetic model trace alongside the application response in the evidence package.

| Turn | Expected application behavior | Observed application response |
| --- | --- | --- |
| All locations next week | Use the dashboard scenario | Same run with 1,400 units, $4,451 and 225.5 paid hours |
| North only | Recompute the same week for one site | 588 units, $2,014 and 101 paid hours |
| Saturday | Keep North and narrow to one day | 100 units, $316 and 16 paid hours |
| Bookings +20% | Create a scoped scenario with a separate run | 120 units, $370 and 19 paid hours |
| Missing workers | Retrieve comparable shortage evidence | Same +20% run, zero ordinary and fixed worker-interval shortages |
| Unknown Paris location | Return a scope error without facts | Listed North and South, with no planning facts |

Five turns reached the live model and the invalid location was screened before a call. The observed model proposed one malformed operation and returned prose for the four remaining model calls. The application accepted zero live-model tool proposals in this replay and used its built-in analytical routing for the five valid requests. The model prose included incorrect scope or quantities. All six application-level checks passed. The cold first request took 4.525 seconds end to end. Subsequent model-backed requests took 0.438–1.414 seconds. Median over all six requests was 0.867 seconds and the screened request took 0.030 seconds. Ollama reported 1,169,371,954 bytes of loaded model allocation with 4,096 context tokens. This is the runtime's model allocation figure. Peak process and system memory were outside the measurement. Broader language coverage, reliable model tool selection and comparisons between local models remain unverified. The earlier V1 7B replay is separate historical evidence. [Replay and expectations](../../examples/replay_grounded_chat.py) · [V1 evaluation](../analytical-trust-foundation/README.md)
