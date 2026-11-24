# Workforce AI product handover

Purdue University · Mitchell E. Daniels, Jr. School of Business · MS Business Analytics and Information Management · Faculty advisor Professor Prateek Jaiswal · INFORMS Edelman development project.

Workforce AI takes a manager from a business description and a spreadsheet to an editable planning configuration and a reproducible staffing decision. The manager can reopen the conversation, inspect the supporting forecast and coverage, compare a supported alternative, and download the exact workbook. Every linked planning figure comes from the analytical engine.

The product branch `feat/workforce-ai-platform` starts at the accepted V1 commit `1228da341261089b94785be5fe5e58e8950cf633`. It preserves Cole and Nivedita's React, FastAPI, Ollama and analytical work from `feat/ai-chat-redesign` at `9ed90bc9747f633192ab58defa373fc7680243af`, plus the V1 optimizer corrections, immutable planning contracts and independent benchmarks. All new demonstrations use synthetic records. [V1 technical handover](../analytical-trust-foundation/README.md)

## Start the application

Use Python 3.12 and Node.js 24. The commands below install both Python requirements files and build the React client. FastAPI serves the built interface and API on the same loopback address.

  ```sh
  python3.12 -m venv .venv
  source .venv/bin/activate
  python -m pip install -r requirements.txt -r backend/requirements.txt
  npm --prefix frontend ci
  npm --prefix frontend run build
  python -m uvicorn backend.main:app --host 127.0.0.1 --port 8000
  ```

Open [Workforce AI](http://127.0.0.1:8000). Keep the same browser profile and hostname to reopen a workspace. The default database is `outputs/local/workforce.sqlite`. An optional `WORKFORCE_AI_DB` path gives a separate local environment. Start one Uvicorn worker. Use FastAPI's [API console](http://127.0.0.1:8000/docs) or [machine-readable contracts](http://127.0.0.1:8000/openapi.json) while the server is running. For frontend development and validation commands see the [repository README](../../README.md).

The default built-in planner supports the documented analytical prompts without a model service. To enable a model you already have in local Ollama, start Ollama with a loopback bind and restart FastAPI with `WPA_CHAT_PROVIDER=ollama`, `WPA_CHAT_MODEL` set to its installed tag and `WPA_CHAT_BASE_URL=http://127.0.0.1:11434/v1`. Provider configuration belongs in local environment variables. No model install is required for the interactive demo.

## Manager walkthrough

1. **Create a workspace.** Open the workspace selector and choose **Create workspace**. Start a conversation or select an existing one. Search titles and conversation text, and use the thread menu to rename, archive, restore or delete.
2. **Describe the operation.** Choose **Set up my business** and enter “I run three coffee shops. We have managers, baristas and cashiers. Managers earn $25 per hour.” Read the missing-information questions and confirm the facts you recognize. In **Team & rules**, review existing roles, preview supported updates, apply the draft and save it separately. For the exact synthetic coffee plan, load `configs/coffee_shop_demo.json` and retain its rates and policies. [Configuration and support status](intake.md)
3. **Inspect the source.** Attach `data/sample/coffee_shop_sales.xlsx` and ask to profile it. Review the worksheet, columns, missing values, duplicate counts and mappings. Correct mappings in words. Open **Prepare demand data**, review the selected columns, choose the date format, build the candidate and explicitly activate it. The coffee fixture uses `transaction_date`, `transaction_time`, `store_location`, `transaction_qty` and **Year-month-day with seconds**. The attached original remains in the workspace's data library. [File contracts and provenance](intake.md)
4. **Run supported analysis.** Ask “Forecast demand and create a staffing plan for the next three days.” Expand the workflow receipt and planning assumptions, open the result and download its workbook. Try “What about north only, for those same days?” or “Increase bookings by 20%.” A changed scenario has its own run. Under **Saved plans**, reopen an earlier run even after generating a different one.
5. **Reopen work.** Navigate back to the assistant or restart the server. With the existing browser grant, open the same workspace and saved chat to resume an unchanged analytical scope. Business proposals and file profiles can be reopened through their respective records. [Restart and deletion behavior](persistence.md)

The default sample is a synthetic two-site training business. The interface labels it as sample data. Phrases referring to a spreadsheet in the compound forecasting workflow require an active uploaded demand dataset. For the product-mix and queue example, use the [operational results explorer](../../docs/operational-inference/RESULTS_EXPLORER.md).

## Architecture

```mermaid
flowchart LR
    UI[React assistant and analytical views] --> API[FastAPI workspace and session boundary]
    API --> I[Intake, confirmation and mapping]
    API --> C[Conversation context and validated tools]
    C <--> L[Optional Ollama or approved provider]
    I --> D[Validated planning inputs]
    C --> D
    D --> B[Basic forecast and role-capacity MILP]
    D --> P[Operational periods, mix and queue analysis]
    B --> R[Immutable runs and workbooks]
    P --> R
    I --> S[(SQLite)]
    C --> S
    D --> S
    R --> S
    R --> UI
```

The browser holds navigation preferences and one session grant. The API checks workspace access before resolving an uploaded dataset, thread, scenario or workbook. Basic planning validates configuration and forecasts interval demand. The operational API compiles dated periods, workflows, product and station definitions, then uses the same optimization primitives. SQLite holds originals, mapped demand, scoped conversations, configuration revisions, artifacts, and run provenance. The assistant and result views retrieve the authoritative run through that boundary. [Persistence and API contracts](persistence.md) · [Forecast, staffing, service and financial methods](analytics.md) · [Advanced configuration schema](../../docs/backend-multi-measure/README.md)

| Developer entry point | Responsibility |
| --- | --- |
| `frontend/src/main.tsx`, `studio-shell.tsx`, `chat-panel.tsx` | Workspace restoration, navigable artifacts, conversation UI and confirmed intake handoffs |
| `backend/main.py`, `operating_periods.py` | Basic and advanced API contracts, job execution, configuration and run resolution |
| `backend/chat` | Bounded intent routing, provider adapters, controlled tool execution and response evidence |
| `backend/business_intake.py`, `dataset_profile.py`, `src/tabular_input.py` | Proposal ledger, source profiling, worksheet/mapping intake and tabular input limits |
| `backend/persistence.py`, `session_access.py`, `planning_runs.py` | Local persistence, workspace grants, scoped runs and exact workbook retrieval |
| `src/planning_engine`, `src/forecast_candidates.py`, `src/staffing_optimizer.py` | Deterministic forecasting, optimization, allocation, queues and exports |

Use a fresh temporary database when developing against synthetic fixtures. The legacy Streamlit application (`streamlit run app.py`) and sample CLI scripts remain standalone planning pathways. Their output should be interpreted with their own configuration, assumptions and provenance. [Historical baseline and CLI guides](../../README.md)

## Feature status and continuation

| Milestone | Status | Implemented and verified scope | Remaining scope |
| --- | --- | --- | --- |
| A · Conversational product | Working for local planning | Responsive assistant, persistent workspaces and analytical threads, search and lifecycle, composer and spreadsheet attachment, linked results and Excel | Full accessibility audit, broader rich text/math, typed streaming and reopenable intake cards inside the original conversation |
| B · Business and data understanding | Partially working | Bounded English onboarding, explicit confirmation and config draft, selected worksheet profiler, reviewed mappings, validated candidate activation | Free-form and conditional policy extraction, joins, explicit observation windows in basic import, richer automatic multi-industry configuration |
| C · Analytical assistant | Partially working | Verified numerical replies and scopes, protected inputs, deterministic forecast-and-staff workflow, immutable supported scenarios, same-run Excel | General typed workflow graph, implementation of additional scenario constraints, cooperative cancellation, streaming model response, typed cross-tool handoff from intake |
| D · Operational intelligence | Partially working | Preserved multiperiod/forecast/queue engine, six synthetic cases across basic and operational planning paths, chronological comparisons and limited capacity benchmarks | Commercial validation, calibrated arrivals/services, demand hierarchy at broader levels, independent warehouse backlog and call-center routing/abandonment models |
| E · Adaptive and financial intelligence | Partial for wages and modeled trade-offs. Adaptive planning is missing | Modeled paid hours, wages and scenario deltas, restaurant service/cost comparison | Commitment protection, rolling updates, decision-time booking snapshots, same-scope budget frontiers, overtime, payroll and contribution inputs |
| F · Competition evidence | Partially working | Independent small-case oracle, controlled browser/API and provider execution, security checks, six synthetic demonstrations and local runtime evidence | Independent manager study, prospective data, model comparisons, stress tests, hosted QA and cross-device verification |

The next engineering task is a versioned analytical-input contract that binds confirmed mappings, explicit observed intervals and approved configuration into a single immutable, workspace-scoped workflow. It should carry upload → profile → mapping → readiness → activation → forecast → staffing as individually inspectable typed operations. Its acceptance case is a fresh manager workspace that produces a plan and workbook from a reviewed file after restart, then rejects a missing observation interval, stale revision and unsupported hard constraint without producing planning facts.

Use these guides to verify the implementation and hand over the next build. [Development and checks](progress.md) · [Assistant and model evidence](assistant.md) · [Industry fixtures and benchmark](benchmarks.md) · [Browser screenshots](screenshots.md) · [Exact changed-file inventory](changed-files.txt)
