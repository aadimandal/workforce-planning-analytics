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

*Methodology diagram: to be added.*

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

`data/sample/` holds a small synthetic dataset, generated with a fixed seed, that has the same column structure as the real exports but contains no real records. It exists so that anyone can run the pipeline end to end. The numbers it produces are meaningless by design — what it demonstrates is that the workflow runs and that the QA checks fire.

### Requirements

- Python 3.11, 3.12 or 3.13 (all three verified)
- The packages listed in `requirements.txt`

### Setup

```bash
git clone https://github.com/aadimandal/workforce-planning-analytics.git
cd workforce-planning-analytics

python3 -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate
pip install -r requirements.txt
```

### Run the synthetic example

```bash
python src/baseline_pipeline.py \
    --data-dir data/sample \
    --location-name "Site A" \
    --window-start 2026-08-03 \
    --window-end 2026-08-16
```

### Expected result

The run prints one line per QA check and ends with:

```
QA summary: {'INFO': 15, 'PASS': 15, 'WARN': 1}
```

The single `WARN` is expected on this dataset: 23% of sample shifts carry no hourly rate, so labor cost falls back to the flat rate set by `--flat-rate` (default $16/h). A run that reports a `FAIL`, or a different PASS/WARN count, means something has changed and the output should not be trusted until the difference is explained.

Outputs are written to `baseline_outputs/`, which is excluded from Git:

| File | Contents |
|---|---|
| `baseline_results_long.csv` | every metric in the shared long format |
| `baseline_workbook.xlsx` | the same results across seven sheets, plus the run manifest |
| `qa_log.csv` | each QA check with its pass / warn / fail status |
| `daily_labor.csv` | paid hours, shifts, trainers and cost per day |
| `coverage_slots.csv` | trainers present per 30-minute slot |
| `monthly_financial.csv` | trailing twelve months of revenue, payroll and ratios |
| `demand_status_daily.csv` | registrations per day by attendance status |
| `daily_paid_hours.png` | chart of paid trainer hours per day |
| `config_used.json` | run manifest: package versions, input file hashes, full config |

Two further outputs, `coverage_daily.csv` and `coverage_by_time_of_day.png`, appear only when a staffing-requirement workbook is supplied with `--requirement-workbook`. The synthetic sample does not include one, so the coverage-versus-requirement comparison is skipped in the example run above.

### Identifying a run

Every run writes `config_used.json` with the exact command, the resolved package versions, and a SHA-256 hash of each input file. Quoting that file alongside a result is enough for someone else to tell whether they are looking at the same run on the same inputs.

### Running on real data

Point `--data-dir` at a folder of exports matching the column layout documented in `data/README.md`. Real partner data is never committed to this repository; keep it in the `data/` folder, which Git ignores. Run `python src/baseline_pipeline.py --help` for the full list of flags.

## Repository Structure

- `src/` — Python code
- `notebooks/` — Analysis and experiments
- `reports/figures/` — Project visuals
- `docs/` — Additional documentation
- `data/` — Local data folder, excluded from Git

## Next Steps

**Connect the two halves of the workflow.** The baseline pipeline measures what a site actually staffed; the forecasting and optimization work produces what it should staff. These currently run as separate steps. Joining them means passing the optimizer's required-staff output into the pipeline as a requirement workbook, so that recorded coverage and modeled requirement are compared within a single run rather than reconciled by hand.

**Widen validation beyond one window.** The present baseline covers a single two-week comparison window at one location. Running it across several windows and sites would show whether the coverage gaps it reports are structural or particular to that fortnight.

**Cover the requirement-workbook path.** The synthetic sample contains no requirement workbook, so the coverage-versus-requirement comparison — a substantial part of the pipeline — is never exercised by the reproducible example. Adding a synthetic workbook would bring that path under the same check as the rest.

**Publish a reviewable interface.** The recommendation above is that managers should be able to compare staffing trade-offs themselves rather than receive a single "optimal" schedule. The intended form is a project site presenting the scenario comparison alongside the QA record behind each number. This repository remains private until written approval for public release, so the site can be prepared but not published.

**Keep the QA record attached to every result.** Each run already writes a manifest of input hashes and package versions. Carrying that through to whatever interface we publish is what lets a reader tell a reproduced number from an asserted one.

## Team

Team member contributions and responsibilities will be documented as the project develops.

## Project Information

This repository is a portfolio showcase, separate from the final application developed for the project partner.

It will remain private until written approval is received for public release.
