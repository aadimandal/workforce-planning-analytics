# Workforce Planning Analytics

**Forecasting demand and scheduling staff, one half-hour at a time.**

## Try the React and FastAPI planner locally

From the repository root, install the Python dependencies and start the API.

```powershell
python -m pip install -r requirements.txt -r backend/requirements.txt
python -m uvicorn backend.main:app --host 127.0.0.1 --port 8000
```

In a second PowerShell window at the repository root, start the interface.

```powershell
cd frontend
npm.cmd ci
npm.cmd run dev -- --host 127.0.0.1 --port 5173 --strictPort
```

Open [the local planner](http://127.0.0.1:5173). The Planning guide walks through importing demand, configuring roles, generating a plan, and comparing scenario workbooks. The API holds uploads, jobs, and mapping profiles in memory. Download configuration and mapping JSON to reuse them after a restart.

See the [forecast candidate guide](docs/forecast-candidates.md) for model configuration, eligibility, and instructions for adding a forecasting method.

The [operational planning API](docs/backend-multi-measure/README.md) supports split schedules, multiple demand measures and staffing driven by another period. Try the [synthetic restaurant preview](docs/backend-multi-measure/WORKED_EXAMPLE.md) against the same FastAPI server.

The backend can allocate an aggregate forecast to products, explore POS completion patterns and check service-level targets against optimized shifts. Run `python examples/inference_workflows.py` for the integrated synthetic example. [Product-mix and queue modeling](docs/operational-inference/01_ARCHITECTURE.md)

Open **Results & Analysis** to review a completed operational run. For a first walkthrough, start the API and React servers above, then run the following command from the repository root. Open the printed link to inspect product predictions, observed checkout bursts and optimized shifts, or preview a different service time before approving it. The example uses synthetic transactions in a new workspace.

```powershell
python examples/inference_workflows.py --api http://127.0.0.1:8000 --explorer
```

The [results explorer guide](docs/operational-inference/RESULTS_EXPLORER.md) covers navigation, the proposal workflow and integration points for the assistant interface.

### Run acceptance tests

Use a Python environment with the dependencies above, writable temporary storage, and a Node version with native TypeScript support (Node 24 works). From the repository root run the following commands.

```powershell
python -m pip install httpx
python -m unittest discover -s tests -q
cd frontend
npm.cmd ci
npx.cmd playwright install chromium
npm.cmd test
npm.cmd run build
npm.cmd run test:e2e
```

The original demo-config test requires the restricted Coffee Shop workbook at `data/sample/coffee_shop_sales.xlsx`. A fresh checkout without that file will fail that one fixture check. The browser suite creates its own synthetic demand and uses an isolated FastAPI process on port 18000 and a Vite server on port 15173. Leave both ports available. Playwright waits for API health, the UI, and completed planning results. Failed runs retain a screenshot and trace under `frontend/test-results/`. From `frontend`, open a trace with `npx.cmd playwright show-trace <path-to-trace.zip>`.

See the [feature tracker](docs/refactor/FEATURE_PARITY_TRACKER.md) for evidence by feature and remaining differences from Streamlit.

## At a glance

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

So that anyone can run the code, [`data/sample/`](data/README.md) holds synthetic examples and a de-identified Coffee Shop demonstration workbook; neither contains real partner records.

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

**Contributor: Aaditya Mandal | Purdue MS BAIM**

My focus in this project has been on turning our forecasting and optimization results into staffing recommendations that managers can actually use. Predicting customer demand is valuable, but the bigger challenge is deciding how to translate those predictions into schedules that balance staffing costs, service coverage, and operational needs.

I worked on evaluating different staffing scenarios, including changes in demand, trainer capacity, and scheduling policies. One comparison I found particularly useful was between cost-efficient scheduling and peak-ready scheduling. A cost-efficient approach adjusts staffing as demand increases, while a peak-ready approach brings employees in earlier so they are available before busy periods begin. Comparing these options helped us understand that the lowest-cost schedule is not necessarily the most practical choice for a business.

We also used historical demand to evaluate how different staffing recommendations would perform and where coverage could fall short. This reinforced the importance of testing a model beyond its initial optimization results.

My recommendation is to give managers a simple way to compare these trade-offs themselves. Rather than presenting one supposedly optimal schedule, our final application should allow users to adjust assumptions, compare estimated costs and coverage, and generate schedules they can review and export.

For me, the most valuable part of this work has been connecting analytical results to real operational decisions, while recognizing the assumptions and limitations behind every recommendation.

![Synthetic example of staffing cost versus demand coverage](reports/figures/synthetic_cost_coverage.svg)

*Illustrative comparison using synthetic values; not actual client results.*

## How to Reproduce

Everything below uses the synthetic files in `data/sample/`. No real data is needed or included. Python 3.11 or 3.12 is recommended.

### 1. Set up (about 2 minutes)

```bash
git clone <repository-url>
cd workforce-planning-analytics
python -m venv .venv
# Windows: .venv\Scripts\activate     macOS/Linux: source .venv/bin/activate
python -m pip install -r requirements.txt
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

GitHub Actions runs the same tests, plus the four sample commands above, on every push and pull request (`.github/workflows/tests.yml`).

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

| Member | Focus |
|---|---|
| Nivedita Patil | Business problem, data overview, operational and financial baseline |
| Cole Bailey | Forecasting methods and model evaluation |
| Omkar Kulkarni | Code organization, setup and reproducibility |
| Aaditya Mandal | Results, recommendations and business interpretation |

We thank our industry partner for data access and the operating knowledge that shaped this work.

## Project Information

This repository is a portfolio showcase built on synthetic examples. It is separate from the application delivered to the project partner and contains none of the partner's data.

It stays private until written approval is received for public release.

## Ask the planner (chat)

The React app opens on a chat page. Managers ask questions such as "How many trainers do I need next week?", "Show me Saturday's schedule", "Where are the gaps?" or "What if bookings go up 20%?". The backend runs the forecast and shift optimizer and answers with charts, tables and an Excel download. See [docs/chat_planner.md](docs/chat_planner.md).

## Run it with one command (Windows)

Double-click **Start Planner.bat**, or run `.\start.ps1` in the project folder. The first run creates the Python environment, installs packages and builds the website (a few minutes). Later runs start in seconds. The app opens at http://localhost:8000; keep the window open while you use it.

Needs Python 3.12 or 3.13 and Node.js LTS. For the AI chat, install Ollama, run `ollama pull qwen2.5:7b` and copy `.env.example` to `.env`.

For development with live reload you can still run the two-terminal setup: `python -m uvicorn backend.main:app --port 8000` and `npm.cmd run dev` in `frontend` (http://localhost:5173).
