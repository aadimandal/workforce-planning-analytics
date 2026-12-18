# Workforce AI

**Conversational demand forecasting and workforce planning.**

**A collective project by Nivedita Patil, Cole Bailey, Omkar Kulkarni and Aaditya Mandal, Purdue University.** Project-level attribution recognizes the team's combined work; Git history retains individual contribution records.

Workforce AI is a general-purpose platform developed separately from the original workforce planning application and the confidential client application. The original Streamlit workflow and research below remain available as reference; they do not replace the current Workforce AI release instructions or authorize client-data ingestion.

The React application opens in the assistant. Use it to review business requirements, inspect a spreadsheet, or ask a planning question. Workspaces, chat history, and verified planning artifacts persist in a local SQLite database. See the [product handover](reports/workforce-ai-platform/README.md) for the manager walkthrough, architecture, validation, and supported operations.

The intelligent planning sprint adds a readiness review that ties observed intervals, confirmed mappings and approved settings to the resulting plan. See the [sprint handover](reports/intelligent-planning-engine/README.md) for the published checkpoint, team setup, the approved-input workflow and benchmark results.

The [adaptive operations handover](reports/adaptive-operations-engine/README.md) covers protected replans, hard wage budgets, the experimental named roster API and their local validation.

The [workforce management handover](reports/complete-workforce-management/README.md) covers named employee imports, exact assignment approvals, budgeted revisions, and the conversational intent checks prompted by independent QA.

The [autonomous operations handover](reports/autonomous-operations-assistant/README.md) covers employee availability reviews, exact commitment release, minimum-disruption repairs, and the portable local acceptance command.

## Try the React and FastAPI planner locally

The current [zero-trust assurance dossier](reports/workforce-ai-zero-trust-assurance/README.md) defines the restricted business shadow-pilot candidate, patched installation constraints, independent decision verification, residual risks and pending human/platform gates. Use its [acceptance and launch instructions](reports/workforce-ai-zero-trust-assurance/platform-acceptance.md) for that profile. Ordinary development examples below use synthetic data; they are not a clearance to ingest confidential records.

The [release assurance dossier](reports/workforce-ai-release-assurance/README.md) covers isolated file processing, interactive cancellation, local audit receipts, backup recovery, partner data handling and the remaining release gates. Use its current scope and limitations when assessing this candidate.

For the model-disabled Decision Studio candidate, use the [secure local launch](reports/workforce-ai-security-and-privacy/launch.md) and [teammate acceptance guide](reports/edelman-external-validation/teammate-acceptance.md). They include the local validation mode, synthetic training-studio workflow, exact numerical checks and Linux and Windows test instructions.

Use Python 3.12 and Node.js 24 to match CI. From the repository root, run `python -m venv .venv`. Activate it with `.\.venv\Scripts\Activate.ps1` (PowerShell) or `source .venv/bin/activate` (macOS/Linux). Then install the analytical and API packages and start the server.

```powershell
python -m pip install -r requirements.txt -r backend/requirements.txt
python -m uvicorn backend.main:app --host 127.0.0.1 --port 8000
```

In a second terminal at the repository root, start the interface. On Windows PowerShell, use `npm.cmd` and `npx.cmd` if script execution is restricted.

```powershell
cd frontend
npm ci
npm run dev -- --host 127.0.0.1 --port 5173 --strictPort
```

Open [the local planner](http://127.0.0.1:5173). The Planning guide covers importing demand, configuring roles, generating a plan, and comparing scenario workbooks. Use the same browser profile and server hostname to reopen local workspaces. The default database is `outputs/local/workforce.sqlite`. Set `WORKFORCE_AI_DB` to use a different path. An interrupted job must be submitted again.

To run the Coffee Shop example in React, apply `configs/coffee_shop_demo.json` in **Team & rules**. In **Data**, upload `data/sample/coffee_shop_sales.xlsx` as a raw export. Choose `transaction_date`, `transaction_time`, `store_location` and `transaction_qty` for the four mapping fields, then select **Year-month-day with seconds**. Choose **Build demand**, **Use this dataset**, then **Run plan**. The preset forecasts three days for North and South. Ask for total demand, labor cost and paid hours for the next three days to review the same scope in chat.

See the [forecast candidate guide](docs/forecast-candidates.md) for model configuration, eligibility, and instructions for adding a forecasting method.

The [operational planning API](docs/backend-multi-measure/README.md) supports split schedules, multiple demand measures and staffing driven by another period. Try the [synthetic restaurant preview](docs/backend-multi-measure/WORKED_EXAMPLE.md) against the same FastAPI server.

The backend can allocate an aggregate forecast to products, explore POS completion patterns and check service-level targets against optimized shifts. Run `python examples/inference_workflows.py` for the integrated synthetic example. [Product-mix and queue modeling](docs/operational-inference/01_ARCHITECTURE.md)

Open **Results & Analysis** to review a completed operational run. For a first walkthrough, start the API and React servers above, then run the following command from the repository root. Open the printed link to inspect product predictions, observed checkout bursts and optimized shifts, or preview a different service time before approving it. The example uses synthetic transactions in a new workspace.

```powershell
python examples/inference_workflows.py --api http://127.0.0.1:8000 --explorer
```

The [results explorer guide](docs/operational-inference/RESULTS_EXPLORER.md) covers navigation, the proposal workflow and integration points for the assistant interface.

### Run acceptance tests

With the virtual environment active, run the same suites as CI from the repository root.

```powershell
python -m pip install -r requirements.txt -r backend/requirements.txt pytest
python -m pytest -q
cd frontend
npm ci
npm run build
npm test
npx playwright install --only-shell chromium
npm run test:e2e
```

The synthetic Coffee Shop workbook ships in `data/sample/coffee_shop_sales.xlsx`. To regenerate its transactions, run `python src/generate_coffee_demo.py` from the repository root. The browser suite creates its own synthetic demand and starts FastAPI and Vite on loopback ports 18000 and 15173. Leave both ports available. On a fresh Linux host, use `npx playwright install --with-deps --only-shell chromium` to include the browser system libraries. Failed runs retain a screenshot and trace under `frontend/test-results/`. From `frontend`, open a trace with `npx playwright show-trace <path-to-trace.zip>`.

See the [feature tracker](docs/refactor/FEATURE_PARITY_TRACKER.md) for evidence by feature and remaining differences from Streamlit.

## At a glance

**Original application reference.** The sections from here through **Project Information** describe the earlier forecasting and workforce planning project. Current Workforce AI capabilities, validation and restrictions are documented in the handovers above.

- **Problem.** A training facility has to schedule trainers days in advance, but bookings swing through the day and from week to week.
- **Approach.** Turn booking history into half-hour demand, compare forecasting models on weeks they have not seen, convert the forecast into the staff each role needs, and let an optimizer choose the cheapest set of shifts that covers it.
- **Product.** A local Streamlit app that takes a manager from a booking export to a reviewed, downloadable staffing schedule, plus command-line tools for each step.
- **Try it.** Run the bundled Coffee Shop demo or the optional synthetic demand sample in about a minute (see [How to Reproduce](#how-to-reproduce)).

## Overview

**Better forecasts let managers staff each half-hour to match demand.**

Businesses that run on bookings face the same puzzle every day: how many staff to schedule for each part of the day. Schedule too few and customers wait or get less attention. Schedule too many and labor cost rises with nothing to show for it. Most managers answer the question from experience.

This project, built with a multi-site athletic training company, turns that judgment into a repeatable process. It forecasts how many athletes will book each 30-minute period, converts the forecast into the number of trainers needed, and searches for a schedule that covers that demand with as few paid hours as possible. Because no forecast is exact, a manager chooses how much protection to plan for and can see what each level costs.

The result is a set of staffing options that can be compared side by side, each with its expected coverage and labor cost. The model is still being validated against real staffing constraints and financial outcomes, so the figures below are illustrations of the approach, not results.

![Bar chart of trainers needed in each half-hour of one example afternoon, rising from 2 to a peak of 7 around 5 PM. A flat schedule of 5 trainers falls short in four peak periods and is over-staffed in quiet ones; a forecast-based schedule follows demand, covers every period, and uses fewer trainer-hours.](reports/figures/overview_fixed_vs_forecast.svg)

*Figure 1. Illustration of the idea: a schedule built from a forecast follows demand, while a fixed staffing level is short at the peak and idle in quiet periods. Synthetic values, not model output.*

## The Problem

**Staffing needs swing through the day and from week to week, so no fixed schedule fits.**

A training facility does not see steady demand. Bookings are light when sessions open, build through the afternoon, peak after school, and taper off in the evening, and weekends follow a shape of their own. On top of that daily pattern sits week-to-week variation: the same time slot can be busy one week and half-empty the next (Figure 2).

That combination is what makes scheduling hard. Staff are scheduled days in advance, but the demand they serve is only known on the day. Plan to the average and the facility can be short-handed in roughly half the weeks. Plan for the busiest week every time and labor cost climbs for hours nobody needed.

Getting it wrong costs money in both directions. Too few trainers means larger groups and less individual attention for members who pay for exactly that. Too many means paid hours with no sessions to fill them. For a business opening new locations, the question grows with it: how many people will each new site need as its membership builds?

This project answers that question with data rather than habit, and makes the trade-off between labor cost and coverage explicit.

![Dot plot of athletes booked at 2:00, 4:00, 5:30 and 7:30 PM across 12 example weeks, with each slot spread widely from week to week. A grey line marks each slot's average and a teal line its 90th percentile; staffing to the average falls short in about half the weeks, while staffing to the 90th percentile covers 10 of the 12 weeks at extra cost.](reports/figures/problem_week_to_week.svg)

*Figure 2. Illustration of week-to-week variation: planning to the average falls short about half the time. Synthetic values, not client data.*

## Data

**Four groups of operational records give a starting point for planning.**

In collaboration with a multi-site athletic training company, we were given access to records from its scheduling and membership system. Consistent with our non-disclosure agreement, the organization, its locations, its systems and its people are not identified, and no real data is stored in this repository.

The records fall into four groups (Figure 3), which arrive at different time scales:

- **Bookings and attendance:** which sessions were booked, attended or missed, by date and time.
- **Staffing:** when staff were clocked in, for what kind of work, and at what pay rate.
- **Memberships:** monthly membership levels by type, which drive bookings.
- **Finance:** payroll and revenue by month.

Bookings and staffing are aligned to a 30-minute planning grid, so demand, staff on shift and labor cost line up period by period. Memberships and finance stay monthly: membership levels are an input to the forecast, and payroll and revenue are used to check costs. Results are reported only in aggregate.

Preparing the data taught two lessons. In a two-week sample from one site, about a third of recorded staff time was not spent training, so counting all staff time would have overstated trainer coverage. And using the facility's actual opening hours, rather than hours inferred from booking history, explained most of the periods that had looked unstaffed.

The files in [`data/sample/`](data/README.md) are synthetic, including the Coffee Shop demonstration workbook.

![Diagram of the project's data. Bookings and attendance, and staffing with pay rates, are aligned to a 30-minute planning grid holding demand, staff on shift, and labor hours and cost. Memberships and finance are kept monthly, as a forecast input and for cost checks. Both feed forecasting, scheduling, and checking schedules against what actually happened. Real records are not stored on GitHub; a synthetic sample with the same structure is provided.](reports/figures/data_overview.svg)

*Figure 3. Bookings and staffing are aligned to 30-minute periods; memberships and finance are kept monthly. Schematic only.*

## Methodology

**Forecast demand, convert it to the staff each role needs, then optimize shifts.**

1. **Prepare.** Map a sales or booking export into 30-minute demand during opening hours, with zero-demand periods kept so "closed" and "quiet" are never confused.
2. **Forecast.** Compare five models on the same held-out weeks (rolling-origin backtests): a same-weekday-and-time median benchmark, a recency-weighted average, Holt-Winters, Poisson gradient boosting and quantile gradient boosting.
3. **Choose a protection level.** Quantile gradient boosting produces direct Typical, Cautious and Conservative demand estimates (q50, q80 and q90); other models use a residual-based adjustment so managers can decide how much risk to staff for.
4. **Staff needed.** Coverage rules turn demand into headcount per role: a fixed minimum (for example one manager), a ratio (for example one trainer per four athletes) or a threshold.
5. **Optimize.** A two-stage mixed-integer program first minimizes uncovered demand, then minimizes paid hours, within shift-length limits and paid setup and cleanup time.

![Workflow in three stages: prepare and review data, forecast and evaluate candidate models, then optimize role-level shifts and review the decision with the manager.](reports/figures/methodology_workflow.svg)

*Figure 4. The planning workflow, from reviewed data to a manager decision.*

### Tools and methods

| Stage | Method | Tools |
|---|---|---|
| Data preparation | Mapping, 30-minute bucketing, automated quality checks, run manifest | Python, pandas |
| Forecasting | Seasonal median benchmark, seasonal EWMA, Holt-Winters, Poisson and quantile gradient boosting; rolling-origin backtests scored by MAE, WAPE, pinball loss and calibration | pandas, statsmodels, scikit-learn |
| Staffing | Two-stage mixed-integer linear program | SciPy (HiGHS solver) |
| Baseline check | Recorded hours and labor cost for the same weeks and rules | pandas, openpyxl |
| App and outputs | Manager workflow and Excel schedule | Streamlit, openpyxl |

Full details: [planning methodology](docs/methodology.md), [forecasting evaluation](docs/forecasting_evaluation.md), [scheduling methodology](docs/scheduling_methodology.md) and the [data contract](docs/data_contract.md).

## Results and Recommendations

**Collective team analysis | Purdue MS BAIM**

Our focus in this project has been on turning forecasting and optimization results into staffing recommendations that managers can actually use. Predicting customer demand is valuable, but the bigger challenge is deciding how to translate those predictions into schedules that balance staffing costs, service coverage, and operational needs.

The team evaluated different staffing scenarios, including changes in demand, trainer capacity, and scheduling policies. One comparison was between cost-efficient scheduling and peak-ready scheduling. A cost-efficient approach adjusts staffing as demand increases, while a peak-ready approach brings employees in earlier so they are available before busy periods begin. Comparing these options helped us understand that the lowest-cost schedule is not necessarily the most practical choice for a business.

We also used historical demand to evaluate how different staffing recommendations would perform and where coverage could fall short. This reinforced the importance of testing a model beyond its initial optimization results.

Our recommendation is to give managers a simple way to compare these trade-offs themselves. The application should allow users to adjust assumptions, compare estimated costs and coverage, and generate schedules they can review and export.

This work connects analytical results to real operational decisions, while recognizing the assumptions and limitations behind every recommendation.

![Synthetic example of staffing cost versus demand coverage](reports/figures/synthetic_cost_coverage.svg)

*Illustrative comparison using synthetic values; not actual client results.*

## How to Reproduce

Everything below uses the synthetic files in `data/sample/`. CI uses Python 3.12.

### 1. Set up (about 2 minutes)

```bash
# From the repository root
python -m venv .venv
# Windows: .venv\Scripts\activate     macOS/Linux: source .venv/bin/activate
python -m pip install -r requirements.txt -r backend/requirements.txt
```

### 2. Run the app

```bash
streamlit run app.py
```

On **Home**, click **Run Coffee Shop demo** to use the bundled workbook, its saved export mapping and backtest settings. Then open **Staffing plan** to review and download the schedule. As an alternate smoke test, choose **Upload ready demand CSV** and switch on **Use the included synthetic sample**. The full run takes under a minute.

### 3. Or run each step from the command line

```bash
# Turn a joined booking extract into 30-minute demand (under a second)
python src/prepare_standardized_demand.py --input data/sample/session_detail_source.csv --config configs/sample_business.json --out prep_output

# Backtest all five models, pick the best by WAPE and forecast the next 7 days (about 10 seconds)
python src/forecast_candidates.py --input data/sample/synthetic_demand_16_weeks.csv --config configs/sample_business.json --out forecast_output --mode score --select-best --selection-metric wape --days 7

# Turn the forecast into role-level shifts and an Excel schedule (a few seconds)
python src/plan_staffing.py --forecast forecast_output/forecast.csv --config configs/sample_business.json --out staffing_plan_output

# Measure recorded staffing and labor cost for a two-week window (about a second)
python src/baseline_pipeline.py --data-dir data/sample --location-name "Site A" --window-start 2026-08-03 --window-end 2026-08-16
```

On the synthetic sample, the recency-weighted average (seasonal EWMA) wins with a WAPE of about 11%, against 13% for the same-weekday-and-time median benchmark, and the seven-day plan covers all forecast demand. These numbers only show the pipeline works; they say nothing about real accuracy.

Outputs are written to the folders named in each command, which Git ignores. To regenerate the sample demand or the figures:

```bash
python src/generate_synthetic_demand.py --out data/sample/synthetic_demand_16_weeks.csv
python src/make_intro_figures.py
```

### 4. Run the tests

```bash
python -m pip install pytest
python -m pytest
```

GitHub Actions runs the Python suite, React production build, JavaScript tests, Chromium suite and four sample commands on pull requests and pushes to main. The complete local commands appear under [Run acceptance tests](#run-acceptance-tests).

## Repository Structure

```
workforce-planning-analytics/
├── .github/workflows/      Automated tests on every push
├── app.py                  Streamlit app: import, configure, forecast, plan, export
├── requirements.txt        Python packages
├── configs/
│   └── sample_business.json  Opening hours, roles, coverage rules and shift limits for the sample
├── data/
│   ├── README.md           What each sample file contains
│   └── sample/             Synthetic data only (all other data is ignored by Git)
├── docs/                   Methodology, data contract, forecasting and scheduling notes
├── reports/figures/        Figures used on this page
├── src/                    Data preparation, forecasting, staffing optimizer, baseline, figures
└── tests/                  Automated tests for each module
```

## Limitations and Next Steps

- **Validation.** The models have been tested on synthetic data here and on the partner's data privately; real accuracy and cost results will be added only after approval.
- **Staffing rule.** A fixed athletes-per-trainer ratio may not match how sessions are run; some sessions need one trainer each regardless of size.
- **People.** The plan gives headcount by role, not named employees. Managers still check availability, breaks, qualifications and labor rules.
- **Cost.** Labor cost uses one hourly rate per role and leaves out taxes, benefits and overtime.
- **Next.** Employee availability as an input, scenario comparison on approved business data, and a hosted demo.

## Team

Purdue University, MS Business Analytics and Information Management, Fall 2026 industry practicum.

Nivedita Patil, Cole Bailey, Omkar Kulkarni and Aaditya Mandal contribute collectively to the project, including business framing, data preparation, forecasting, optimization, application development, validation, documentation and interpretation.

Faculty advisor: Professor Prateek Jaiswal.

We thank our industry partner for data access and the operating knowledge that shaped this work.

## Project Information

This repository is a portfolio showcase built on synthetic examples. It is separate from the application delivered to the project partner and contains none of the partner's data.

It stays private until written approval is received for public release.

## Ask the planner (chat)

The React app opens on a chat page. Managers ask questions such as "How many trainers do I need next week?", "Show me Saturday's schedule", "Where are the gaps?" or "What if bookings go up 20%?". The backend runs the forecast and shift optimizer and answers with charts, tables and an Excel download. See [docs/chat_planner.md](docs/chat_planner.md).

## Run it with one command (Windows)

Double-click **Start Planner.bat**, or run `.\start.ps1` in the project folder. The first run creates the Python environment, installs packages and builds the website (a few minutes). Later runs start in seconds. The app opens at http://localhost:8000; keep the window open while you use it.

Needs Python 3.12 or 3.13 and Node.js LTS. The built-in planner works without a model. For optional local AI, start Ollama on loopback with `OLLAMA_NO_CLOUD=1`, then select an already installed model in **Settings → Assistant model**. `.env.example` documents the server defaults. [Local models, measured requirements, and zero-cost setup](reports/edelman-research-and-impact/zero-cost-local-models.md) · [Optional Gemini Free setup](reports/edelman-research-and-impact/free-gemini.md)

For development with live reload you can still run the two-terminal setup: `python -m uvicorn backend.main:app --port 8000` and `npm.cmd run dev` in `frontend` (http://localhost:5173).
