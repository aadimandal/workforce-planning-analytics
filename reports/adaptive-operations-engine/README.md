# Adaptive operations engine

Purdue University · INFORMS Edelman competition project · Faculty advisor Professor Prateek Jaiswal

## Executive summary

Workforce AI now revises anonymous staffing plans from approved observations. It keeps approved shifts and paid commitments on the protected dates, recomputes coverage against the updated forecast, and saves a separate proposal. It reports changes on matching dates and accounts for appended work separately. The manager can approve one replacement of an active parent and continue its lineage after restart.

The same application enforces a hard direct-wage cap in the anonymous optimizer. A manager can require full coverage or explicitly authorize shortages. Infeasibility carries a structured reason and, when coverage is possible at a higher budget, an independently solved minimum. A saved-proposal comparison ranks evaluated budgets by wages and weighted shortage. The named-roster engine is a separate opt-in experimental API.

The local branch `feat/adaptive-operations-engine` starts from `ea16989c432a6c0d9e42cb1a1ef60fe77b99a31d`. The team checkpoint is `feat/workforce-ai-platform` at `3ce5d4a7fa86cbe89f054a5f3ce6571fda0ebab0`. This sprint used local computation, cached packages and one cached Ollama model. The workflow used no hosted CI, paid API, cloud service, remote publication, or confidential client records. [Prior handover](../intelligent-planning-engine/README.md) · [Published platform handover](../workforce-ai-platform/README.md) · [Analytical foundation](../analytical-trust-foundation/README.md)

## Run locally

Use Python 3.12 and Node.js 24. From the repository root, create a virtual environment and build the app.

```sh
python3.12 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt -r backend/requirements.txt pytest
npm --prefix frontend ci
npm --prefix frontend run build
python -m uvicorn backend.main:app --host 127.0.0.1 --port 8000
```

Open [Workforce AI](http://127.0.0.1:8000). The default SQLite file is `outputs/local/workforce.sqlite`. Set `WORKFORCE_AI_DB` to a private path for each independent replay. Preserve the browser profile and hostname when testing restart. The app supports one Uvicorn process for local runs. [Cross-platform notes and validation](validation.md)

1. Upload synthetic demand, review mappings and observation windows, and approve a planning input in **Data library**.
2. Generate a plan, then set **Protect shifts through** and approve the commitments in **Saved plans**. The chosen date is inclusive.
3. Activate and approve the refreshed data, then reopen the current approved parent. Select **Propose a replan**. Review the start, horizon, optional additional protection, cadence, and coverage policy. A dated demand change is an explicit stress scenario.
4. Review the proposed schedule and its protected and matched-date effects. Compare with the original approval, download the workbook, or ask about the saved proposal in chat. Approve the child when it should become the current plan.
5. For a hard budget, ask “I cannot spend more than $5,000 next week” with an approved planning input. Chat opens a review with the recognized amount. Set the dates and coverage policy, then calculate. The **Generate plan** page offers the same review. Calculate multiple caps on identical scope and open **Compare tested budgets** from a saved proposal.

Budget and protection changes require an explicit review. A cap entered in a standalone adaptive proposal applies to that proposal's selected dates and modeled direct wages. Confirmed budgets in the original business-intake ledger remain outside the basic planning input contract. The separate restaurant operational planner continues to model conditional station waiting. [Team setup](../intelligent-planning-engine/team-collaboration.md) · [Desktop proposal](screenshots/adaptive-proposal-desktop.png) · [Mobile budget result](screenshots/hard-budget-mobile.png)

## Architecture

```mermaid
flowchart LR
    C[Current approved observations] --> F[Forecast on the chosen calendar]
    P[Current approved parent] --> L[Protected shifts and paid obligations]
    F --> R[Replan or hard-budget solve]
    L --> R
    R --> I[Immutable proposal and workbook]
    I --> A[Manager approval]
    A --> P
    I --> V[Saved-plan details and grounded chat]
    C --> N[Separate experimental named roster preview]
```

The API records an immutable result with the approved input, configuration, observation cutoff, selected model, parent approval, original lineage, dates, scope, policy, and run/runtime provenance. The approval ledger stores the reviewed lock separately. An atomic current-head check makes approval a compare-and-set against the parent. The run request key includes the parent, approval identity, approved input and scope. Repeated identical computations reuse the same run.

Forecasts and staffing use the current approved configuration. The prior observation cutoff cannot move backward. A requested start must follow the last fully observed date and stay inside the approved forecast horizon. An adaptive horizon may span up to 366 days subject to that approved limit. Revision protection uses whole operating dates. The paid endpoints, including buffers crossing midnight, stay intact and are attributed to the active operating date. Changed open intervals or incompatible caps on protected dates block the revision. Location filtering follows the parent scope, and comparison requires the same role catalog, time resolution and demand semantics.

The comparison reconciles wages by date, location and role. Coverage compares common location-time intervals and flags changed grids. Appended dates are separate. The workbook includes the previous forecast, new forecast, matched wages, exact shift changes and both comparison bases. A schedule preference can retain the prior editable pattern when it still achieves the verified shortage and wage optimum. A review cadence records a suggested next review date for the manager. The local engine does not schedule background replans. [Sequential formulation and six synthetic cases](rolling-math.md)

## Hard-budget formulation

For candidate shift \(j\), let \(x_j\) be integer headcount, \(m_j\) paid minutes and \(r_j\) integer USD cents per hour. The shared cap is

```text
sum(r_j × m_j × x_j) + committed wage cent-minutes ≤ 60 × budget cents
```

The same row applies across all selected locations and in each lexicographic solve. The exact paid-minute coefficients include preparation and cleanup buffers. The anonymous workflow models contiguous active coverage and supported buffers. Named break, gap and overtime policies require separate modeling.

In required-coverage mode, ordinary and fixed floors have zero allowable shortfall. In explicitly authorized shortage mode, the first objective minimizes weighted shortfall under the cap, and the second minimizes pay at that optimum. Protected shifts and costs are fixed. A replan inherits required coverage and retains an approved cap for the same dates. Changed dates require an explicit cap. A strict infeasibility result shows a minimum feasible whole-cent budget only when the same coverage and constraints are feasible without that cap. A solver interruption remains an execution failure.

A finite oracle verified a paid $9.375 shift fails a $9.37 cap and first fits $9.38. A strict shared two-site cap of $30 needs $38 for full coverage. With shortages authorized, the same $30 cap allows a $20 plan with two weighted shortages. A separate locked-cost boundary rejects an excess of one sixtieth of a cent. The budget comparison reports the efficient outcomes among tested same-basis proposals. Weighted shortages are solver preferences and physical uncovered worker-intervals are recorded separately. [Optimizer](../../src/staffing_optimizer.py) · [Independent budget oracle](../../tests/test_hard_budget_oracle.py)

## AI, forecasts and industry scope

- Local structured Ollama routing accepted **18 of 22** eligible frozen model proposals, compared with **8 of 22** native. All three modes passed 32 frozen application cases after the payroll fix. In 16 additional application prompts, each live mode accepted **one of three** eligible proposals. Thirteen adaptive and safety cases used deterministic review or blocking. [AI evaluation](ai-evaluation.md)
- The previous frozen forecasting study reproduced **177/224** reference Q90 coverage and **186/224** with selected pooled calibration. On separately specified synthetic challenges the reference covered **298/356**, pooled **312/356**, and per-horizon calibration **314/356**. The latter traded $860 in extra wages for 19 fewer uncovered worker-intervals. All four appointment peaks remained uncovered by every Q90 forecast. The production default remains the validated reference. [Forecasting methods and negative results](forecasting.md)
- The six adaptive cases demonstrate role-capacity decisions for coffee, restaurant, retail, warehouse, call center and appointments. Examples preserve an unfavorable retail replan with higher modeled wages and identical coverage, and a cheaper restaurant replan with added shortages. Specific calibrated warehouse backlog, call routing, and restaurant service guarantees require their own constraints and evidence. [Adaptive benchmarks](rolling-math.md)
- The named preview assigns real proposed worker IDs supplied in the typed roster. It enforces eligibility, skills, availability, paid-time nonoverlap across sites, shift lengths, weekly paid-minute limits and declared protected assignments at their original rates. The experimental API reads a current approved basic result and returns a no-store preview. Named workbooks, persistence, chat handoff, travel, overtime, breaks, minimum rest and fairness are outside the preview. [Named optimization and independent oracle](named-scheduling.md)

## Remaining work

Extend decision-time source versioning to preserve availability and booking snapshots. At present a replan uses the latest approved completed observations and optional declared stress adjustment. Arrivals known at decision time and future booking cancellations require an independent event-time and knowledge-time contract before financial or service improvement can be claimed.

The next implementation priority is to bring an approved named roster into rolling commitments. Freeze the roster, paid obligations and incoming availability alongside the approved input. Carry exact named assignments forward in an immutable proposal, enforce the same hard wage cap, and compare matched hours and wages with an independent small-case oracle. Keep the anonymous workflow available while the named integration proves recovery and privacy.

See [complete validation and security findings](validation.md), [the exact changed-file inventory](changed-files.txt), and the packaged JSON, logs, synthetic workbooks and patch.
