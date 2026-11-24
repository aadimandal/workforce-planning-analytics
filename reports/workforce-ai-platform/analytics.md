# Analytical verification

On 24 November 2026, an independent local review reran the forecasting, staffing, scope and service checks against the product branch using the clean Python environment. All six numerical gates in the mandate reproduced. The inputs are synthetic. Staffing figures refer to anonymous role capacity, and monetary figures refer to modeled direct wages in USD.

## Results at the requested scopes

| Fixture and decision | Demand units | Paid worker-hours | Estimated direct wages | Physical shortage, worker-intervals |
| --- | ---: | ---: | ---: | ---: |
| Two-site audit, 9–15 March 2026 | 1,400 | 225.5 | $4,451 | 0 |
| Same week, North only | 588 | 101 | $2,014 | 0 |
| Two coffee shops, 11–13 May 2026 | 297 | 165 | $3,354 | 0 |
| Fixed minimum of one eligible worker in each of two hourly buckets, both roles available | 0 | 2 | $20 | 0 |
| Same fixed minimum with both roles capped at zero | 0 | 0 | $0 | 2 |

The review uploaded the two-site audit CSV, activated it and ran the basic job API. A subsequent chat turn restricted the plan to North. The run ID changed and all three requested facts matched the new run's Excel export. The review independently summed the workbook's forecast rows, calculated paid durations from the shift endpoints, multiplied each shift by its headcount and valued those hours at the configured role rates. For North, 28 manager-hours at $25 and 73 trainer-hours at $18 produce $2,014. For both sites, 56 manager-hours at $25 and 169.5 trainer-hours at $18 produce $4,451. This reconciliation used the local rules path with the model provider disabled. The separate grounding regression presented incorrect dollar amounts from a scripted provider and checked that computed results prevailed. [Audit input generator](../../examples/replay_grounded_chat.py) · [Grounding tests](../../tests/test_chat_grounding.py)

The coffee run uploaded the bundled XLSX through the raw-file API, applied the saved date, time, location and quantity mapping, and activated the prepared demand. Its 4,518 source records produced 7,560 half-hour site buckets. Excel returned 69 barista-hours at $18 and 96 shift-lead hours at $22. The resulting 165 paid worker-hours cost $3,354. This fixture includes 15 minutes of paid preparation and 15 minutes of paid cleanup per shift. [Coffee configuration](../../configs/coffee_shop_demo.json) · [Workbook generator](../../src/generate_coffee_demo.py) · [Coffee browser assertions](../../frontend/e2e/coffee.spec.ts)

## Forecast comparison

The basic planner evaluates each eligible candidate on the same chronological holdout dates. Each fold trains on observations strictly earlier than its first test date. It aggregates mean absolute error (MAE) and weighted absolute percentage error (WAPE) across held-out rows. WAPE is the sum of absolute errors divided by the sum of actual volume and is undefined when that denominator is zero. The lowest usable value of the configured metric wins. The model name resolves exact ties. The selected candidate then refits using all available history and predicts the configured future open buckets. The seasonal median uses the site's weekday and time-of-day history, with fallback for sparse groups. [Forecast selection and backtesting](../../src/forecast_candidates.py) · [Seasonal baseline](../../src/forecast_baseline.py)

The coffee configuration specified one seven-day holdout, a minimum of 112 observed training dates, and five candidates. Each candidate scored the same 420 half-hour site observations. Independently observed results follow.

| Coffee candidate | MAE, demand units per site-bucket | WAPE |
| --- | ---: | ---: |
| Seasonal median | 0.2024 | 11.27% |
| Damped Holt–Winters | 0.2129 | 11.86% |
| Holt–Winters | 0.2129 | 11.86% |
| Seasonal exponentially weighted moving average | 0.2435 | 13.56% |
| Quantile histogram gradient boosting | 1.7952 | 100.00% |

Seasonal median won this holdout. Statsmodels emitted frequency-inference, convergence and logarithm warnings while fitting the synthetic Holt–Winters series. The two-site audit used only seasonal median and achieved MAE zero over 224 held-out site-buckets from its exactly repeating pattern. These small constructed examples establish reproducibility. Temporal generalization to a new business or a demand shock still requires evaluation on separate observed periods.

The three planning-protection choices request the 50th, 80th and 90th percentiles. Where a candidate supplies the required direct quantiles, the planner uses them. Otherwise it adds the corresponding empirical held-out residual quantile to the point prediction and clips demand at zero. Quantile labels express the modeled demand adjustment. Measuring realized service levels requires independent observations. The basic raw preparation also fills open buckets inside a site's observed date span under a complete-capture assumption. The operational path requires explicit complete observation spans for zero filling. [Protection calculation](../../src/forecast_confidence.py) · [Operational data preparation](../../src/planning_engine/period_demand.py)

## Optimization and shortage accounting

For each admissible shift $j$, the integer decision $x_j$ counts workers of one role at one site. A shift contributes to every bucket between its active-coverage endpoints. Start increments, the continuous operating grid, paid shift-length bounds and role availability limit the candidate set and schedule. Preparation and cleanup can increase paid duration without adding active coverage. Employees remain interchangeable within each modeled role.

For each ordinary role minimum, fixed-window minimum or full-shift continuity rule $i$, the model imposes

$$
\sum_j a_{ij}x_j + s_i \ge r_i, \qquad x_j,s_i\in\mathbb Z_{\ge0}.
$$

Here $r_i$ is the required worker count, $a_{ij}$ is the contribution of one worker on shift $j$, and $s_i$ is the unmet requirement. Separate hard constraints limit active workers per role and bucket. Ordinary rules can transform volume through a ceiling ratio, constant floor or threshold. A fixed window counts all active workers eligible under its role list. Continuity can require one worker's shift to span an entire period.

The SciPy/HiGHS MILP first minimizes the weighted sum of shortfalls. It then fixes that optimum and minimizes $\sum_j x_j h_j w_j$, where $h_j$ is paid worker-hours per shift and $w_j$ is the applicable hourly wage. Proportional integer objective coefficients preserve the priority of even small decimal shortage weights. The engine recomputes the realized shortages and checks hard caps from the selected integer headcounts. A proven optimal result can contain shortages when hard availability restricts coverage. [Production optimizer](../../src/staffing_optimizer.py) · [Detailed formulation](../../docs/scheduling_methodology.md)

The independent oracle enumerates small multisets of workers' contiguous attendance patterns and computes exact rational objective pairs. On this run, all 48 seeded comparisons agreed with the solver, including wage, unmet-coverage and physical-shortage accounting. Additional cases exercise role eligibility, site-specific caps and wages, and the boundary between aggregate capacity and real employee availability. In the fixed-window case, two one-hour Associate shifts cost $20 and meet both floors. The historical Senior-only plan cost $60. Replaying the same inputs with both roles capped at zero gave two fixed and two physical missing worker-intervals, zero ordinary shortages, and a weighted penalty of two. The independent oracle covers small enumerated instances. The result also depends on the specified finite candidate set and the stated objectives. [Exact oracle](../../tests/test_optimizer_oracle.py) · [Counterexample tests](../../tests/test_optimizer_trust.py) · [V1 audit record](../analytical-trust-foundation/optimization.md)

The physical shortage ledger first credits missing role-specific workers toward every fixed window for which each is eligible. For remaining overlapping windows it finds the minimum additional role mix needed per bucket. Summing deficits over overlapping policy rows can count the same missing worker several times. Continuity deficits use their own unit of missing full-period workers.

## Restaurant service and finance

The operational fixture declares 28 complete observation days at the downtown restaurant. A lunch demand forecast drives item allocation, preparation workload and checkout demand. The product-mix regression reconciles synthetic point quantities of 40 chicken items, 40 turkey items and 40 salads, and checks that each sampled allocation sums to its parent total. The operational planner computes a station staffing floor from conditional queue simulations and checks the actual selected schedule against that service model. [Synthetic restaurant generator and policies](../../examples/inference_workflows.py) · [Operational chain](../../src/planning_engine/operational_inference.py)

| Checkout alternative | Servers required by simulation | Servers scheduled at checkout in the peak | Paid worker-hours | Direct wages | Physical shortage, worker-intervals | Conditional mean wait among service starts | Modeled service target |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | --- |
| Service-protected plan | 3 | 3 | 15.5 | $255 | 0 | 60 s | Met |
| Checkout cap of one | 3 | 1 | 9.5 | $165 | 12 | 300 s | Failed |

The simulation assumes a shared first-come, first-served queue, a scheduled batch of six arrivals, 120 seconds of constant service per customer and candidate capacities of one, two or three. The wait target is 120 seconds with zero permitted exceedance. Three servers yield first-service waits of 0, 0, 0, 120, 120 and 120 seconds. One server yields 0, 120, 240, 360, 480 and 600 seconds. The means independently reproduce the API's 60 and 300 seconds. The estimator reports the mean among service starts and records customers still waiting at the boundary. Its service check uses the upper bound on wait exceedance to account for unstarted customers. In the rerun, the original and the alternative retained separate workbooks, and the workbook regression reconciled shift endpoints, headcounts, wages and the conditional wait cell. [Queue model](../../src/planning_engine/service_queue.py) · [Operational and workbook regressions](../../tests/test_operational_inference.py)

A separate queue check used a Poisson arrival rate of 30 customers per hour, exponential service averaging 60 seconds, one server, 120 half-hour buckets and 20 seeded replications. The stationary M/M/1 benchmark gives utilization 0.5, mean time waiting 60 seconds and mean queue length 0.5. The finite simulation returned **0.49996 utilization, 60.62 seconds mean wait among starts and 0.50272 people in queue on average**. Eight unstarted customers were censored across all replication ends. The finite-run agreement verifies this particular queue parameterization. Historical arrivals, service durations and observed waits remain necessary to validate a real site.

The two restaurant alternatives differ by $90 in modeled direct wages and six paid worker-hours. The cheaper alternative also misses the configured service target and leaves 12 worker-intervals uncovered. These modeled costs cover the configured hourly rates multiplied by paid worker-hours. An overtime policy, employment taxes, benefits, actual payroll ledger, incremental sales and contribution margin would require additional data and modeling. The only financial evidence here is the modeled wage calculation.

## Reproduce the review

The fresh focused run passed **139 tests and 2 subtests in 22.14 seconds**, with 1,667 dependency and fitting warnings. The environment used Python 3.12, SciPy 1.18.1, NumPy 2.5.5, pandas 3.1.1, scikit-learn 1.9.1 and statsmodels 0.15.0. The command below runs the exact selection.

```sh
python -m pytest -q --disable-warnings \
  tests/test_optimizer_oracle.py tests/test_optimizer_trust.py \
  tests/test_forecast_baseline.py tests/test_forecast_candidates.py \
  tests/test_forecast_registry.py tests/test_forecast_confidence.py \
  tests/test_operational_inference.py tests/test_planning_runs.py \
  tests/test_chat_grounding.py tests/test_coffee_demo_config.py
```

The browser coffee workflow uses the saved coffee settings and asserts the three-day totals. The synthetic audit and restaurant sources are deterministic and linked above. The numerical receipts in this report also came from a separate execution of the API mapping, activation, job, follow-up, operational preview and export paths with a temporary SQLite database. For each basic case the review reopened the Excel workbook by run ID. The forecast and shift sheets supplied its independent totals.
