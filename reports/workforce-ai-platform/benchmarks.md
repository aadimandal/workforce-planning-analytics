# Synthetic industry demonstrations

| Industry | Source, scenario and intended use | Current analytical limit |
| --- | --- | --- |
| Coffee shop | The synthetic sales workbook and coffee configuration map explicit quantity by store and half-hour. The three-day plan and protection scenarios reconcile in the browser, assistant, API and Excel. | Revenue, wait and hiring effects need separately supported models. |
| Restaurant | The operational fixture prepares transactions, estimates product mix and station workload, and compares paths with different staffing caps and service outcomes. | Synthetic station assumptions. Conditional mean wait covers customers starting service in the modeled interval. |
| Retail | Checkout transaction volume and a fixed duty lead, with anonymous associates and a half-hour throughput assumption. | Completed transactions omit suppressed or missed sales. Stock replenishment requires a separate workload measure. |
| Warehouse | Released order lines, a fixed lead and a picking throughput assumption. | No deadline-aware backlog, equipment sequencing or overnight shifts in this fixture. |
| Call center | Attempted incoming contacts and a rate-based staffing rule. | No agent skills, routing, abandonment or independently calibrated service-level target in this fixture. |
| Sports / appointments | Concurrent attendance and a coaching ratio, with a mandatory lead. | No roster availability, coaching skill, room scheduling or session transition rules in this fixture. |

The coffee workflow uses the tracked [source workbook](../../data/sample/coffee_shop_sales.xlsx) and [configuration](../../configs/coffee_shop_demo.json). The restaurant workflow uses the [synthetic inference fixtures](../../examples/inference_workflows.py) and [policy comparison replay](../../examples/preview_restaurant.py). Four additional fixture records and configuration pairs are generated reproducibly with:

```sh
python -m examples.benchmark_workforce_cases --out outputs/industry-cases
```

Each generated fixture includes a description, units, role and lead wages, operating hours and shift lengths, training and holdout samples, and its modeling limitations. In a separate production-browser coffee journey, a manager confirmed a wage and planning configuration, inspected 4,518 rows, confirmed the quantity column, explicitly activated mapped demand, ran the three-day plan, asked a North-only follow-up and reviewed the protection comparison. A new FastAPI process served the same 38,376-byte workbook and retained North when the manager asked about Tuesday. The staged browser suite also covers the advanced restaurant explorer. The four generated cases use the canonical planning engine and independent scoring script. Complete browser journeys across six industries remain unverified. [Fixture generator](../../examples/benchmark_workforce_cases.py) · [Exact independently reproduced coffee and restaurant results](analytics.md)

## Forecast and protection performance

Each case contains 42 historical days with eight open half-hour buckets per day and a separate seven-day holdout of 56 intervals. The forecast uses a seasonal median selected for this controlled comparison and two chronological backtest folds for residual calibration. The comparison uses the previous week's matching forecast slots and the same holdout. Peak periods are observed intervals whose demand reaches the training-set 75th percentile. Bias is forecast minus realized demand. Coverage is the observed proportion of demand at or below that plan's forecast.

| Case | MAE · seasonal median / prior week | RMSE | WAPE | Bias | Peak MAE | Coverage · Typical / Cautious / Conservative |
| --- | ---: | ---: | ---: | ---: | ---: | --- |
| Retail | 1.750 / 2.554 | 2.299 | 10.32% | −0.821 | 2.289 | 46.4% / 78.6% / 82.1% |
| Warehouse | 2.161 / 2.554 | 2.651 | 5.81% | −1.054 | 2.417 | 37.5% / 66.1% / 82.1% |
| Call center | 2.000 / 2.625 | 2.413 | 9.61% | −0.339 | 1.969 | 51.8% / 80.4% / 80.4% |
| Appointments | 2.259 / 2.839 | 2.843 | 12.31% | −1.616 | 2.440 | 33.9% / 64.3% / 71.4% |

All four Conservative estimates fell below 90% observed coverage. Synthetic upward trend and a short realized sample make calibration uncertain. The generated JSON carries each quantile's pinball loss, interval counts and measured execution time. The forecasting and four planning solves per case took roughly 0.45–0.53 seconds on the local host. This run uses a single site per case, no compare-across-location holdout, and no modeled team roster. It cannot establish typical runtime or forecast quality for larger organizations.

## Fixed staffing versus optimized policies

The fixed plan schedules a rounded-up staffing level from the historical mean plus one required lead throughout the same 28 weekly open hours. All policies share the realized seven-day holdout, the lead requirement, the same wage rates and demand-to-role conversion. The scorer recomputes modeled wages from selected anonymous shift headcount, paid hours and rate, and counts uncovered half-hour worker-intervals against realized demand. Each entry below is modeled wage cost / missing worker-intervals.

| Case | Fixed historical mean | Typical | Cautious | Conservative |
| --- | ---: | ---: | ---: | ---: |
| Retail | $1,904 / 31 | $2,170 / 6 | $2,284 / 3 | $2,360 / 0 |
| Warehouse | $2,856 / 2 | $2,580 / 5 | $2,676 / 2 | $2,688 / 2 |
| Call center | $2,128 / 39 | $2,519 / 5 | $2,634 / 3 | $2,634 / 3 |
| Appointments | $3,192 / 39 | $3,388 / 14 | $3,682 / 6 | $3,822 / 2 |

Warehouse Typical wages were lower and shortage increased. Warehouse Cautious covered the same observed demand as Conservative with $12 lower modeled wages. The call-center Cautious and Conservative plans tie on both metrics. The other cases trade wages for fewer observed shortages. These are modeled policy comparisons using invented operations, with no claim about actual payroll, wait, sales or staffing compliance.

## Protocol for independent evaluation

Use a preregistered time split and data dictionary. With consenting managers, assign equivalent tasks with anonymized or controlled data. Counterbalance the assistant and manual configuration order. Time each participant to a valid configuration, and check unsupported policy handling, mapping errors, coverage, task completion and export recovery. Use the same wage/service definitions and time windows across matched-cost and matched-shortage policy comparisons. Record failed and abandoned attempts and use unseen cases for final measurements. Fixed four-week/rolling plans, decision-time booking snapshots, forecasts from external organizations and observed commercial impact require new evidence.
