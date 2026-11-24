# Ask the planner

The React chat can use the built-in synthetic gym, the active uploaded dataset and business configuration, or a selected operational preview. Basic planning questions run the same forecasting and scheduling service as Generate plan. Open the planning run details below an answer for its scope, assumptions, units and metric values. The Excel link belongs to that immutable run.

| Question | Analytical operation |
|---|---|
| Give me total demand, labor cost and paid hours next week. | Retrieve or compute the matching planning run and display its summary. |
| What about north only? And Saturday? | Carry the previous measure and assumptions forward and resolve the new location or date. |
| Increase bookings by 20%. | Apply a demand assumption, solve again and show the difference from the unchanged plan for that scope. |
| How many trainers on Saturday? Show those shifts. | Show the selected role’s scheduled headcounts, shifts, paid hours and wages. The solver continues to enforce simultaneous business requirements. |
| How many workers are missing? | Read the coverage ledger. Worker-slots count missing active staffing in intervals. They do not identify distinct employees. Fixed-window and ordinary shortages can overlap. |
| Compare typical vs a busy week. Show the cheapest feasible alternative. | Solve the three configured protection levels and compare direct wages and coverage. A lowest-cost claim is limited to the fully covered alternatives evaluated. Protection percentiles apply to individual demand intervals. |
| How were bookings last month? | Aggregate observed source records over the previous calendar month, intersected with available history. |
| What if I reduce checkout staffing to one? | In the basic planner, set a cap on an identifiable configured role. In an operational preview, create a checkout-policy scenario and report conditional modeled service outcomes. |

A change to the dataset, active revision, forecasting settings, configuration or selected dashboard run starts a new browser conversation. A change expressed in the conversation carries forward the applicable dates, role, site, protection and assumptions. “Use the normal plan” resets demand and staffing overrides. Name the location or role when the planner asks for clarification. Basic chat supports up to four weeks after the last historical observation.

## Model configuration

With no provider configured, the built-in parser handles the supported questions. With a provider configured, the model proposes calls to analytical tools. The server validates the call and resolves its scope using the user’s question and saved conversation state. Application code formats the answer from structured evidence. A recognizably scoped request can still run through the built-in parser if the model returns prose or the connection fails. Failed analytical tools cannot produce successful planning facts.

For local Ollama, install Ollama, run `ollama pull qwen2.5:7b`, copy `.env.example` to `.env` and restart FastAPI. For Anthropic, set `WPA_CHAT_PROVIDER=anthropic`, `ANTHROPIC_API_KEY` and the desired `WPA_CHAT_MODEL`. An OpenAI-compatible provider can use `WPA_CHAT_PROVIDER=openai`, `WPA_CHAT_BASE_URL`, `OPENAI_API_KEY` and `WPA_CHAT_MODEL`. Uploaded data uses an external provider only when the existing course approval process permits setting `WPA_CHAT_EXTERNAL_REAL_DATA=1`. The browser badge describes the configured provider. The individual answer identifies the route that handled that turn.

## API and reproduction

- `POST /api/chat/intro` accepts the chat source in its JSON body. `GET /api/chat/intro` describes the public synthetic sample.
- `POST /api/chat` accepts a message, optional conversation ID and source context. An uploaded source requires the workspace, activated dataset, revision and configuration. The dashboard also sends its forecast settings and selected run ID. Operational questions carry the operational workspace and run ID.
- Planning responses include `run_id`, `scope`, `assumptions`, `facts`, verified tool names in `understood`, and optional server-rendered charts, tables and workbook URL. Facts include their metric, value, unit, scope and run ID. A scenario comparison can reference several runs. Read the run ID on each fact before aggregating. Historical observations and configuration lookups carry input fingerprints in `source_evidence`.
- Production workbook links use `GET /api/runs/{run_id}/workbook`. A workspace session owns access to its runs and a conversation belongs to one browser session. Chat history and sessions are local process memory.
- `python -m pytest -q tests/test_chat.py tests/test_chat_ai.py tests/test_chat_grounding.py` runs the routing, security, application-formatting and numerical regression checks.
- With the local Ollama model available, `python -m examples.replay_grounded_chat > chat-replay.json` executes the synthetic audit workflow against a real model. The file includes its proposed calls, per-turn timings and the application’s rendered facts. Run this command from the repository root.
