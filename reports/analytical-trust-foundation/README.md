# Edelman V1 Analytical Trust Foundation

**INFORMS competition project · Purdue University · 24 November 2026**
**Local branch** `feat/analytical-trust-foundation`
**Audited baseline** `feat/ai-chat-redesign` at `9ed90bc9747f633192ab58defa373fc7680243af`

The dashboard, assistant and workbook now refer to a completed analytical run by ID. Each run retains its validated inputs, scope, forecast, staffing decisions, coverage and costs. The assistant uses a model to select an analytical operation and renders the vetted result with backend templates. Synthetic V1 validation covered the basic planner, the coffee workflow, the advanced restaurant workflow and the documented local Ollama model. The work used the general-purpose repository and synthetic records.

## Defects reproduced and corrected

| Baseline failure | Cause | V1 behavior and evidence |
| --- | --- | --- |
| North follow-up returned 700 units and $2,225 against 588 and $2,014 | The model received previous answer text and could answer from it without executing a scoped tool. | The archived response reproduced verbatim with a scripted model in the red test. A new run on the audited model reproduced 700 units without tools and guessed $2,100. V1's live run returned 588 units, $2,014 and 101 paid hours for North. The same week across sites returned 1,400 units, $4,451 and 225.5 hours. |
| Numeric answer after zero or unsuccessful tools | Free-form provider text was accepted as the answer. Attempted tools were marked as used before success. | Provider prose is discarded. A validated tool or a separately executed rules operation produces structured facts. Invalid, ambiguous and unsupported requests can return an explanation without analytical facts. Deterministic tests cover absent, failed and out-of-scope tool calls. |
| Fixed shortage of two shown as zero | The basic workflow dropped fixed-window output and its summary counted ordinary requirements only. | The plan retains ordinary and fixed requirement rows, the physical-shortage ledger and the shortage objective. One two-slot cap-zero window reports two across the API, chat and workbook. |
| $60 schedule where $20 was feasible | Candidate enumeration used only ordinary coverage roles. A role eligible only for a shared window had no shift candidates. | Candidate roles include those eligible for fixed windows. The production solver and an independent oracle find $20 with the eligible Associate. |
| Missing coffee workbook | The project depended on an ignored local workbook. | An explicitly allowed, wholly synthetic workbook is generated from source and passes the saved configuration. The browser and Streamlit use it through their normal paths. |
| Native-select keyboard assertion | Focusing the closed select and pressing End depended on platform-specific browser behavior. Plain HTML reproduced it in macOS Chromium. | Playwright uses keyboard focus, option type-ahead and blur, then verifies the value persists in the application. |
| Eight CI Python collection errors | The workflow installed the root requirements and omitted FastAPI and other backend dependencies. | A clean environment installs both requirements files. CI runs Python and the sample pipeline, TypeScript production build, JavaScript tests and Playwright. |

[Optimization evidence and mathematical details](optimization.md) · [Clean setup and browser evidence](reproducibility.md) · [Assistant contract](../../docs/chat_planner.md)

## Architecture

```mermaid
flowchart TD
    Data[Validated data and business policy] --> Scope[Dataset revision and requested scope]
    UI[Dashboard or operational explorer] --> Scope
    Chat[Assistant intent and validated tool] --> Scope
    Scope --> Basic[Basic forecast and shift optimization]
    Scope --> Ops[Operating periods and service simulation]
    Basic --> Run[Immutable planning run]
    Ops --> Run
    Run --> Browser[Summary, charts and coverage tables]
    Run --> Facts[Assistant facts with run ID, scope and units]
    Run --> Excel[Workbook with run metadata and coverage ledger]
```

Sessions own basic workspaces, datasets, historical runs, and exports. An operational CLI can issue a single-use browser handoff with a ten-minute lifetime. The code travels in the URL fragment and is removed before the app loads the workspace. IDs and the ordinary links for reopening results carry no access grant by themselves. The session and result stores live in the running process. The React and FastAPI workflows use these canonical runs. The legacy Streamlit and offline CLI still run independently and can export a local weekly schedule. [Session and handoff implementation](../../backend/session_access.py) · [Dashboard and API routes](../../backend/main.py) · [Operational API](../../backend/operating_periods.py)

### Planning-run schema

| Section | Stored fields |
| --- | --- |
| Identity | Run ID, kind, schema/application version, creation time, optional parent run ID, immutable workbook path. |
| Dataset and policy | Dataset ID, revision, SHA-256 of canonical inputs, validated configuration including calendar, costs and staffing constraints. Operational fingerprints cover the source mapping, declared observation spans and source records or hypothetical input values. |
| Scope and assumptions | Inclusive planning dates, location, optional role or operational destination IDs, source periods, protection, demand/capacity changes, and queue simulation assumptions where applicable. |
| Forecast | Model selection, method settings and parameters, runtime versions, diagnostics and forecast rows. Operational runs also retain demand measures, product and group allocation, and their forecast diagnostics when present. |
| Optimization | Solver evidence, role shifts, ordinary and fixed coverage, continuity where applicable, weighted shortage objective and physical shortage ledger with units. |
| Financial and service | Paid/active worker-hours and estimated wages. Operational runs also retain station assumptions, queue metrics, service checks and relevant warnings. |
| Export | Workbook bytes published with the run. Download URLs are stable for that run. Excel includes identity, summary, assumptions, schedules and analytical detail. |

The same validated configuration, settings, dataset revision, scope and assumptions reuse the basic result. A read-only role view filters a solved plan and includes the ordinary and eligible shared obligations in view. The workbook distinguishes those facts from whole-plan totals. Location, horizon, demand assumptions or staffing policy changes establish a new scope and calculate the corresponding run. Matching concurrent basic requests share one calculation. A rejected or unfinished job has no workbook to retrieve. Operational alternatives have their own run IDs. [Run storage and execution](../../backend/planning_runs.py) · [Workbook metadata](../../src/planning_engine/run_export.py)

## Optimization and verification

The integer solver selects anonymous role-shift counts. Shift availability, paid-length bounds, start grid and role caps are hard constraints. It minimizes the weighted shortfall of ordinary requirements and shared windows, then minimizes wages at that shortage optimum. A valid model can return an optimal soft-shortage solution. Hard input contradictions fail validation. Invalid or unsuccessful solver runs produce no analytical artifact.

A scheduled worker contributes to its assigned role and any fixed window for which that role is eligible. Each contractual deficit remains visible. The physical ledger calculates remaining additional heads after ordinary gaps are filled, accounting for overlap across eligible pools. Hours use selected headcount times active or paid duration. Wages use paid duration and configured hourly rates. [Formulation and overlap](../../docs/scheduling_methodology.md)

The test oracle enumerates attendance patterns and small feasible rosters independently of candidate compilation and the production MILP. It scores wages and soft shortages with exact rational values and separately enumerates physical shortage adjustments. It reconciled 48 fixed seeds and explicit wage, shared-role and location cases. A separate named-availability example shows why these anonymous plans are capacity recommendations. An employee-level roster is outside V1. [Oracle source](../../tests/test_optimizer_oracle.py) · [Full optimization handover](optimization.md)

## Assistant and product checks

The assistant validates the user's scope together with proposed tool arguments. The planner derives facts from successful computations or retrieves them from a compatible completed run. Each fact includes the exact metric, value, unit, scope and run ID. The UI can reopen a scoped assistant result in the same dashboard. The model cannot write the answer, select a different site from an independently resolved request, or submit a policy change. Observed histories and configuration lookups cite their source fingerprint and scope. Operational chat can report selected results, replay a temporary checkout cap, and choose the least-cost feasible option among the runs actually evaluated.

| Workflow | Verified result |
| --- | --- |
| Two-site staffing and North follow-up | 1,400 units, $4,451 and 225.5 hours overall. North scoped to 588 units, $2,014 and 101 hours. Matched rows and workbook bytes at the same scope. |
| Coffee browser and Streamlit | 126 synthetic days in the standard workbook. The three-day default plan forecast 297 units, 165 paid hours and $3,354 with zero weighted shortage. Browser checks compare ordinary coverage, all three protection scenarios, the scoped North follow-up and immutable downloads. A barista cap of zero exposed a 90 worker-interval shortage. |
| Restaurant preparation | 120 forecast lunch items produce two cooks in each of four prep buckets, four paid hours and $80 in the standalone preview. |
| Restaurant checkout comparison | $255 and 15.5 paid hours with three checkout servers and 60 seconds of modeled mean wait among starts. Capping checkout at one produces $165, 9.5 paid hours, 12 weighted shortfalls and 300 seconds of modeled mean wait among starts. The shadow scenario has its own run and workbook. |
| Failed or ambiguous conversation | Verified tool execution is required for numerical planning replies. Unsupported source changes, stale inputs, inappropriate reuse and failed tools were covered by deterministic tests. The live replay used Ollama's documented `qwen2.5:7b`. |

## Validation and reproducibility

| Check | Final local result |
| --- | --- |
| Clean dependency installation | Both Python requirements files installed in a new Python 3.12.14 environment. `pip check` found no broken requirements. The locked npm install and pinned Chromium install succeeded. |
| Complete Python suite | 213 tests and 25 subtests passed. The suite includes independent MILP enumeration, API access/scope, XLSX reconciliation, deterministic assistant grounding, and both operational and legacy workflow tests. |
| React production build | TypeScript and Vite passed with Node 24.11.1. The production browser smoke opened the app from FastAPI and downloaded the workbook for a canonical run. |
| JavaScript unit tests | 22 passed. |
| Playwright with Chromium | 12 passed. The suite includes native keyboard navigation, coffee through dashboard/chat, and browser transfer and proposal approval in the restaurant explorer. |
| Pipeline and local model | All four CI sample commands exited successfully. Ollama's documented model passed the six-turn synthetic replay. |

The tests emitted dependency and model-fit warnings, including pandas deprecation warnings and Holt–Winters convergence warnings on some losing coffee candidates. The selected seasonal median and the downstream coffee schedule reconciled. These results reproduce the workflow locally. Hosted GitHub Actions, Windows and load limits require separate verification.

Use Python 3.12 and Node 24 in a clean checkout of the local development commit. Run:

```sh
python -m pip install -r requirements.txt -r backend/requirements.txt pytest
python -m pytest -q
cd frontend
npm ci
npm run build
npm test
npx playwright install chromium --only-shell
npm run test:e2e
```

Generate or validate the synthetic coffee workbook with `python src/generate_coffee_demo.py --out /tmp/coffee-synthetic.xlsx` and `python -m pytest -q tests/test_coffee_demo_config.py`. The browser test imports the generated workbook through the application. The restaurant replay uses `examples/preview_restaurant.py` and `examples/inference_workflows.py`. The exact audited two-site fixture and live Ollama replay are generated by `examples/replay_grounded_chat.py`. See the individual guides for the command arguments and loopback startup. [Installation guide](../../README.md) · [Synthetic inputs](../../data/README.md) · [Live model replay example](../../examples/replay_grounded_chat.py)

## Remaining limitations and V2 priorities

- **Persistence and deployment.** The isolated browser-session boundary protects local workspaces during a single process lifetime. Before shared hosting, add authenticated organizational tenancy, durable run storage, resource quotas, controlled deletion, and an external worker queue. The Windows launcher and production load and recovery remain unverified.
- **Observation semantics.** The simple raw workflow fills open buckets within each site's observed date span. It still assumes capture was complete inside that span. Use v1 declared complete observations when missingness matters, and add explicit observation coverage and freshness to basic ingestion. WAPE remains undefined when held-out demand is zero. MAE supports zero-volume backtests.
- **Workforce and finance.** Plans represent role capacity. Add named availability, skills, breaks, rest, overtime and assignment when the team has authorized data and validated policies. Extend wage costs into loaded payroll and independently justified service economics.
- **Operational analytics.** Checkout forecasts and service waits are conditional on modeling assumptions. Validate against independently observed arrivals, service times and a held-out business outcome. The assistant explains a fixed operational preview and supports checkout-cap scenarios within it. Broader operational date/location changes require a new preview.
- **Model evaluation.** Use a larger fixed dialogue suite and independent pre/post staffing outcome measurements. Verify hosted providers and production-scale behavior before extending the deployment beyond local demonstrations.

[Exact changed-file inventory](changed-files.txt)
