# Workforce Planning Analytics

Forecasting demand and improving staff scheduling through data analysis and optimization.

## Overview

Staff scheduling is challenging when customer demand changes throughout the day. Having too few employees can affect service, while having too many increases labor costs.

Our project explores how historical demand, forecasting, and optimization can help managers make better staffing decisions. We aim to provide practical recommendations that balance expected demand, employee coverage, and operating costs.

## The Problem

Managers often need to create schedules before knowing how busy each day will be. A useful staffing plan should account for demand patterns, operating hours, employee availability, and labor requirements.

Our goal is to make these decisions more consistent and easier to evaluate.

*Project introduction figure: to be added.*

## Data

We work with historical demand patterns and operational information to understand when staffing is needed.

This repository will contain only synthetic examples and approved, non-identifying materials. Confidential partner data will not be included.

## Methodology

Our approach follows five steps:

1. Prepare and review historical demand data.
2. Forecast demand across different days and time periods.
3. Evaluate forecasting performance against a simple baseline.
4. Use optimization to develop staffing schedules within operating constraints.
5. Compare schedule options based on coverage and estimated labor costs.

![Workforce planning analytics methodology](reports/figures/methodology_workflow.svg)

## Reference Data-Preparation Workflow

The repository now includes a vendor-neutral first step for turning a reviewed,
joined detail export into canonical 30-minute demand and operating-calendar
tables. See [the data contract](docs/data_contract.md) and [the preparation
workflow](docs/data_prep_workflow.md). The included example uses synthetic data:

```bash
python src/prepare_standardized_demand.py --input data/sample/session_detail_source.csv --config configs/sample_business.json --out prep_output
```

The initial forecasting benchmark is a same-weekday/time historical-median
baseline evaluated with rolling backtests. See the [forecasting evaluation
guide](docs/forecasting_evaluation.md).

A reproducible 16-week canonical demand example is included for forecasting
demonstrations. For example:

```bash
python src/forecast_candidates.py --input data/sample/synthetic_demand_16_weeks.csv --config configs/sample_business.json --out candidate_forecast_output
```

Forecast demand is translated into configurable role requirements before a
two-stage optimizer minimizes shortage and then labor cost. See the
[scheduling methodology](docs/scheduling_methodology.md) and the full
[planning methodology](docs/methodology.md).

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

Install the project requirements, then run the local manager-facing demo:

```bash
python -m pip install -r requirements.txt
streamlit run app.py
```

Open the local URL shown by Streamlit. On **Home**, upload a sales or booking
export, map its columns, configure operating and staffing rules, then evaluate
forecast candidates and create a staffing plan. Use the included synthetic file
for a repeatable first run:

```text
data/sample/synthetic_demand_16_weeks.csv
```

The app accepts this file through **Upload ready demand CSV**. Its forecast
results, role-level plan, and Excel schedule are generated locally and are not
committed to the repository.

## Repository Structure

- `src/` — Python code
- `notebooks/` — Analysis and experiments
- `reports/figures/` — Project visuals
- `docs/` — Additional documentation
- `data/` — Local data folder, excluded from Git

## Next Steps

The current demo connects data preparation, candidate forecast comparison, and role-level staffing optimization in one local workflow. Next priorities are real-world validation, employee-availability inputs, and scenario comparison using approved business data.

## Team

Team member contributions and responsibilities will be documented as the project develops.

## Project Information

This repository includes the local demonstration application and its reproducible synthetic examples. It is a portfolio showcase, not a production deployment for the project partner.

It will remain private until written approval is received for public release.
