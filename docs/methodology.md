# Planning Methodology

This document is the technical reference for the manager-facing **Methodology** page in the app. It describes the behavior currently implemented in the project.

## Purpose and scope

The workflow converts historical demand in local business time into a role-level capacity plan:

1. Standardize historical sales or booking records into equal demand buckets during operating hours.
2. Backtest several forecast candidates on the same held-out periods.
3. Select a model using the requested metric and create a future demand forecast.
4. Translate forecast demand into role requirements.
5. Optimize a set of role-level shifts for shortage and labor cost.

It is not an employee-assignment system. A manager must still check employee availability, qualifications, labor laws, breaks, and operational exceptions before publishing a roster.

## Demand preparation

All source timestamps must already be recorded in the business's local time. The app does not convert time zones. It supports either a ready demand file (`location_id`, `bucket_start`, `demand_units`) or a raw sales/booking export whose date/time, location, and demand-measure columns are mapped by the user.

Demand is aggregated into the configured bucket size during open hours. The dense open calendar intentionally includes zero-demand buckets so a forecast does not confuse "no record" with "business was closed." Configurations may store the reusable input mapping, but never an uploaded data file or its contents.

## Forecast candidates and evaluation

Each candidate is evaluated through a rolling-origin backtest: train only on the history before a holdout period, predict that unseen period, repeat for each configured fold, and score all models on identical periods. This prevents a model from being judged using future data it had already seen.

| Candidate | Plain-language description | Implemented behavior |
| --- | --- | --- |
| Seasonal median | The usual demand for this weekday and time. | Median historical demand by location, weekday, and clock time. It is the required benchmark. |
| Seasonal EWMA | The usual pattern, with more attention to recent weeks. | Exponentially weighted observations within the same recurring weekday/time slot. |
| Holt-Winters | A repeating pattern that can also account for a changing level or trend. | Weekly seasonal exponential smoothing by location and clock-time series; falls back to the benchmark for sparse series. |
| Histogram gradient boosting | Many small decision trees learn patterns a simple average may miss. | Poisson histogram-gradient-boosting with calendar and 1/7/14-day lag features. Future lags are produced recursively, never taken from the test period. |
| Quantile histogram gradient boosting | A typical forecast plus direct cautious and conservative forecasts. | Separately trained q50, q80, and q90 HGB models using the same features. Future lags use the q50 prediction, and the final quantiles are ordered before planning. |

Further reading: [exponential smoothing / Holt-Winters](https://en.wikipedia.org/wiki/Exponential_smoothing), [gradient boosting](https://en.wikipedia.org/wiki/Gradient_boosting), and [scikit-learn's HistGradientBoostingRegressor](https://scikit-learn.org/stable/modules/generated/sklearn.ensemble.HistGradientBoostingRegressor.html).

### Metrics

- **MAE** (mean absolute error) is the average absolute difference between demand and prediction in each bucket. It answers, "on average, how many demand units did we miss by?"
- **WAPE** (weighted absolute percentage error) is total absolute error divided by total observed demand. It answers, "how large was our total miss relative to the business volume?" It is usually the better default when comparing overall demand volume.

Use the manager-selected metric consistently across all candidates and folds. Keep the complete scorecard; do not select a model based on one convenient period. References: [MAE](https://en.wikipedia.org/wiki/Mean_absolute_error) and [WAPE / weighted MAPE](https://en.wikipedia.org/wiki/Mean_absolute_percentage_error).

For the quantile-HGB candidate, the scorecard also reports q50/q80/q90 **pinball loss**, **observed exceedance**, and a **calibration gap**. An 80th-percentile forecast should be exceeded by actual demand about 20% of the time; a 90th-percentile forecast about 10%. These metrics validate the risk level, while WAPE or MAE still selects the best central forecast.

### Planning confidence

The selected model first creates a central forecast. For quantile HGB, **Typical**, **Cautious**, and **Conservative** use its direct q50, q80, and q90 forecasts. Other models apply increasingly protective backtest-residual quantiles as a compatibility fallback. These are risk preferences for staffing, not guarantees of a particular service level.

The app can compare all three planning-protection levels with the same selected forecast model and operating constraints. The comparison reports total forecast demand, paid labor hours, estimated labor cost, and uncovered worker-slots. A manager selects a policy after seeing that tradeoff; the optimizer then supplies the corresponding role-level capacity plan.

## Demand-to-role requirements

The app creates a required headcount for every role, location, and demand bucket. Supported rule types are:

- **Static:** a minimum headcount while open, such as one manager.
- **Ratio:** `ceil(demand_units / units_per_worker)`, such as one trainer per four units.
- **Threshold:** a specified minimum once demand reaches a set level, such as two cashiers at 30 units.

When multiple rules apply to the same role and bucket, the highest requirement applies. Maximum headcount, eligible roles for fixed coverage, location overrides, operating hours, closures, and special hours further constrain the planning problem.

## Staffing MILP

The optimizer chooses integer counts of candidate contiguous shifts. Let:

- `x[r, s]` be the nonnegative integer number of shifts for role `r` that start at candidate start `s`;
- `q[r, t]` be required headcount for role `r` at time bucket `t`;
- `a[t, s]` be 1 when a shift started at `s` covers bucket `t`, otherwise 0; and
- `u[r, t]` be nonnegative uncovered required headcount.

The coverage constraint is:

```text
sum(s) a[t, s] * x[r, s] + u[r, t] >= q[r, t]
```

Candidate shifts must respect operating hours, allowed coverage-start increments, minimum/maximum paid shift length, role headcount caps, and any configured fixed coverage requirements.

The solution uses two stages:

1. **Solvability:** minimize weighted shortage, `sum(r,t) weight[r] * u[r,t]`.
2. **Cost:** preserve the best shortage from stage 1, then minimize `sum(r,s) paid_cost[r,s] * x[r,s]`.

`paid_cost` includes each role's hourly cost and paid pre-/post-shift time. These buffers never satisfy demand coverage; they increase paid hours and can make fewer, longer shifts more attractive when that reflects the operation. Because shift counts are integers while cost and shortage are linear, this is a mixed-integer linear program (MILP). See [integer programming](https://en.wikipedia.org/wiki/Integer_programming) for general background.

## Interpreting the result

The staffing workbook reports role-level shifts, scheduled headcount, required headcount, shortage, and forecast demand by time bucket. It should be treated as a capacity recommendation. A plan with shortage means the stated rules cannot all be met under the available shift and headcount constraints; adjust rules, hours, maximum headcount, or demand assumptions before treating it as a final schedule.
