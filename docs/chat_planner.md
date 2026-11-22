# Ask the planner (chat)

The first page of the React app. A manager types a question in plain words, and the backend runs the real forecast and shift optimizer and answers with text, charts, tables and an Excel download.

## What you can ask

| Ask something like | You get |
|---|---|
| How many trainers do I need next week? | Shifts per day, most staff at once, paid hours, cost |
| What will Saturday look like? / How busy will site b be tomorrow? | Expected bookings by day or half hour vs the recent average |
| Show me Monday's schedule | Shift timeline + shift list (Excel download) |
| Where are the gaps next week? | Short-staffed half hours, idle staff time, quietest booking hours |
| How much will the next 2 weeks cost? | Labor cost by day and role, cost per booking |
| What if bookings go up 20%? / Each trainer can handle 5 athletes | Re-planned answer + difference from the normal plan |
| Compare typical vs a busy week | Cost and hours at Typical / Cautious / Conservative |
| What are the busiest times? | Busiest day and half hours |
| How accurate is the forecast? | Backtest error of each method |

Follow-ups keep the context ("and Friday?", "what about site_a?"). Plans cover up to four weeks after the last day of booking history.

## Data

- No dataset loaded: uses the built-in made-up sample gym data (two sites).
- After **Import data → Use this dataset**, the chat uses that dataset and the roles, costs and rules in **Business configuration**.

## Turn on the AI (understands any question)

Without an AI model, the chat uses built-in question rules: common questions work, unusual wording may not. With a model connected, the manager can ask anything. The model decides which planning tools to run (several if needed), and the planning engine supplies every number. The model only writes the explanation.

**Option A: local model with Ollama** (free; nothing leaves the computer, so it is fine for real data)
1. Install Ollama from ollama.com and run `ollama pull qwen2.5:7b` (about 5 GB; needs 8 GB+ RAM).
2. Copy `.env.example` to `.env` (it already selects Ollama).
3. Restart the backend. The chat bar shows "AI: local model qwen2.5:7b".

**Option B: Claude** (best answers; needs an API key from console.anthropic.com)
1. In `.env` set `WPA_CHAT_PROVIDER=anthropic` and `ANTHROPIC_API_KEY=...`.
2. Restart the backend. The chat bar shows "AI: Claude".

**Data rule (course AI policy):** with an online model, the AI is used for the sample data only. For uploaded (real) data the chat falls back to the built-in rules, unless `WPA_CHAT_EXTERNAL_REAL_DATA=1` is set after the partner and instructor approve. A local model has no such limit. If the AI service fails, the chat answers with the rules and says so.

Tools available to the model (`backend/chat/tools.py`):
- `staffing_plan`, `shift_schedule`, `demand_forecast`, `labor_cost`, `coverage_gaps`, `busiest_times`
- `compare_protection_levels`, `forecast_accuracy`
- `booking_history`: past bookings by day, weekday, hour, week, month or location
- `planning_settings`

## How it works

`backend/chat/`:
- `parser.py`: turns the question into a structured query (question type, dates, location, role, protection level, what-if). It is rule based and runs locally.
- `planner.py`: backtests once to pick the forecasting method, then re-plans in about a second per question (cached).
- `answers.py`: builds the reply text, charts and tables from the plan.
- `router.py`: `POST /api/chat`, `GET /api/chat/intro`, `GET /api/chat/{id}/workbook`.
- `agent.py`: runs the AI model with the planning tools and writes the reply.
- `providers.py`: Claude, and Ollama or other OpenAI-compatible servers. Settings are read from `.env`.
- `tools.py`: the tools the model can call.

Tests: `tests/test_chat.py`, `tests/test_chat_ai.py` (scripted model, both API formats, fallback, data rule), `frontend/tests/chat-model.test.mjs`.
