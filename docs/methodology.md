# Registration-only demand forecasting

The completed client model forecasts the peak buffered registration workload for each open half-hour over the next four weeks. The forecast uses the [prepared workload](data_preparation.md), recurring booking patterns, and calendar information available at the forecast origin.

## Conditional quantiles

The planner fits four separate scikit-learn `HistGradientBoostingRegressor` estimators with quantile loss. Q50 is the point estimate. The three upper quantiles are the demand settings used for staffing.

| Setting | Conditional quantile | Intended exceedances per 100 comparable intervals |
| --- | ---: | ---: |
| Lean | Q80 | 20 |
| Balanced | Q90 | 10 |
| Safety-first | Q95 | 5 |

If a conditional quantile is calibrated, the corresponding share of comparable outcomes lies at or below the forecast, with ties counted as covered. Discrete workload can produce ties at a forecast threshold. These settings express intended demand protection. Forecast errors and staffing shortfalls have separate definitions.

For observation `y`, estimated conditional quantile `qτ(x)`, and signed residual `u = y − qτ(x)`, the training loss is the pinball loss.

```text
ρτ(u) = u × (τ − 1{u < 0})
      = τ(y − qτ)         if y ≥ qτ
      = (1 − τ)(qτ − y)   if y < qτ
```

For fixed predictors, the population optimum satisfies `F(qτ⁻ | x) ≤ τ ≤ F(qτ | x)`. The estimator uses boosted histogram-based regression trees to estimate that relationship across predictor values.

| Explicit estimator parameter | Value |
| --- | --- |
| `loss` | `quantile` |
| `quantile` | `0.50`, `0.80`, `0.90`, or `0.95` in separate fits |
| `learning_rate` | `0.05` |
| `max_iter` | `250` |
| `max_leaf_nodes` | `15` |
| `min_samples_leaf` | `30` |
| `l2_regularization` | `1.0` |
| `random_state` | `42` |

The estimator supplies defaults for other arguments. The forecast clips each estimate at zero, then sorts the three upper estimates within each interval so that Q80 ≤ Q90 ≤ Q95. Q50 stays separate. This rules out upper-quantile crossings in the issued forecast. Calibration still depends on later outcomes.

## Exact predictor inventory

Let `d` be the local weekday index with Monday equal to zero, `s` the half-hour index from local midnight, and `m` the calendar month number from one through twelve. A **recurring slot** is the same weekday and local half-hour across successive observed weeks.

| Predictor | Business meaning | Calculation | Information cutoff | Limitation |
| --- | --- | --- | --- | --- |
| `weekday_num` | Day-of-week pattern | `d`, 0–6 | Calendar known at issue | Shares weekday information with the cyclic encodings. |
| `slot_index` | Position on the daily clock | `2 × hour + minute / 30`, 0–47 | Calendar known at issue | Local clock time is distinct from time since opening. |
| `weekday_sin` | Cyclic weekday pattern | `sin(2πd/7)` | Calendar known at issue | Interpreted jointly with weekday cosine. |
| `weekday_cos` | Cyclic weekday pattern | `cos(2πd/7)` | Calendar known at issue | Interpreted jointly with weekday sine. |
| `slot_sin` | Cyclic time-of-day pattern | `sin(2πs/48)` | Calendar known at issue | Interpreted jointly with slot cosine. |
| `slot_cos` | Cyclic time-of-day pattern | `cos(2πs/48)` | Calendar known at issue | Interpreted jointly with slot sine. |
| `month_sin` | Annual seasonality | `sin(2πm/12)` | Calendar known at issue | Represents month-level patterns. |
| `month_cos` | Annual seasonality | `cos(2πm/12)` | Calendar known at issue | Interpreted jointly with month sine. |
| `trend_days` | Elapsed time across the training and forecast series | Whole elapsed days since the earliest training timestamp | Fixed pre-origin anchor and known future timestamps | A tree trend is not a linear extrapolation. |
| `is_weekend` | Weekday versus weekend | `1` when `d ≥ 5`, otherwise `0` | Calendar known at issue | Closures and altered hours are handled by the grid. |
| `slot_mean_prior` | Typical comparable-slot workload over history | Expanding mean of prior observations for that recurring slot, at least one | Before the row in training, before the forecast origin at issue | Sensitive to changes in long-run level. |
| `slot_mean_4_prior` | Short-run comparable-slot workload | Mean of up to four prior recurring-slot observations, at least two | Before the row in training, before the forecast origin at issue | Counts observed slots. Gaps can lengthen the calendar span. |
| `slot_mean_8_prior` | Medium-run comparable-slot workload | Mean of up to eight prior recurring-slot observations, at least three | Before the row in training, before the forecast origin at issue | Counts observed slots. Gaps can lengthen the calendar span. |
| `slot_std_8_prior` | Recent recurring-slot variability | Sample standard deviation of up to eight prior recurring-slot observations, at least three | Before the row in training, before the forecast origin at issue | Describes earlier variability, without giving a forecast confidence interval. |

For fitting, the four workload summaries shift one observation within each recurring slot before aggregation. For prediction, the latest eligible history for each recurring slot determines its summary for the entire 28-day horizon. Actual observations within that horizon cannot feed its predictors. The forecast requires at least 1,000 unique preceding local observations with nonnegative workload. The last observed day can be at most 14 calendar days before the planning origin. The four week operating grid applies known calendar rules and exceptions. Membership, payment, attendance, and employee data are outside the fitted design.

## Model selection

The registration-only research compared the fixed histogram gradient boosting reference with two challengers. The direct tree challenger used shallower gradient-boosted trees with separate quantile-loss fits. The count challenger fitted log-link Poisson regression with L2 regularization, with a gated negative-binomial dispersion variant, and derived quantiles from the resulting distribution.

Both challengers selected settings using an earlier 28-day inner fold when there was enough pre-origin support. They refit on all eligible pre-origin rows before issuing each four-week evaluation forecast. The outer comparison held the workload definition, operating grid, outcome support, staffing conversion, Cost-efficient shift policy, and wage assumptions constant.

The advancement criteria evaluated proper quantile loss, coverage and interval width alongside shortage hours, cost limits, and downside by period and at closing. Higher empirical coverage could require higher staffing expense. Neither challenger met the combined advancement criteria, so the frozen registration-only model remained the reference. A legacy model with membership features served as a separate reference for a historical wage ceiling. That wage comparator was distinct from the three registration-only forecasting arms. Historical values and comparison dates are withheld pending disclosure approval.

## Chronological validation and metrics

Each nonoverlapping evaluation window was scored from a four-week forecast issued using only admissible earlier observations. The lengths of the actual fit histories varied by origin. Several fits used supported earlier rows from gappy reconstructions. The evaluation weeks describe when predictions were scored and give no fixed training duration.

The outcomes came from a reconstructed archive. The same support mask was applied across forecast options. Unknown outcomes were excluded from demand scoring. Supported observations whose uncapped observed trainer requirement exceeded the modeled capacity were excluded from within-capacity staffing coverage and accounted for separately in shortfall reporting. The project previously examined these retrospective periods. Contemporaneous snapshots and untouched prospective test performance remain unverified. Historical dates, counts, and results are withheld pending disclosure approval.

Let `S` be supported outcome half-hours and `F` the subset with an uncapped observed trainer requirement at or below capacity. Let `nₜ` be scheduled active trainers and `rₜ(obs)` be the uncapped need from the recorded workload using the [staffing conversion](scheduling_methodology.md).

| Metric | Definition |
| --- | --- |
| Forecast coverage | Number of intervals in `S` with `yₜ ≤ qτ,ₜ`, divided by the number in `S`. |
| Forecast exceedance | Number in `S` with `yₜ > qτ,ₜ`, divided by the number in `S`. |
| Mean quantile loss | Average pinball loss across `S` for the forecast quantile under review. |
| Staffing coverage | Number in `F` with `nₜ ≥ rₜ(obs)`, divided by the number in `F`. |
| Uncovered trainer-hours | Sum of `0.5 × max(rₜ(obs) − nₜ, 0)` over `S`, including the contribution from above-capacity need. |
| Excess active trainer-hours | Sum of `0.5 × max(nₜ − rₜ(obs), 0)` over `S`. Avoidable labor requires a feasible comparison under the same constraints and paid-time rules. |
| Paid trainer-hours | Sum of active shift durations, paid preparation and cleanup, and eligible gap time across modeled workers. |
| Estimated wages | Assigned paid trainer-hours multiplied by the modeled hourly wage. |

## Calibration follow-up

Compare each observed exceedance rate with its nominal `1 − τ` and examine high-load and closing intervals separately. Frequent exceedance can raise shortage risk, while rounding and shift coverage can absorb some forecast misses. A follow-up could estimate a correction using earlier forecast errors, test it on a later chronological period, and score coverage, pinball loss, paid time, and staffing shortages under the same rules. This is a proposed evaluation. The completed model uses the fitted quantiles and upper-quantile sorting described above.
