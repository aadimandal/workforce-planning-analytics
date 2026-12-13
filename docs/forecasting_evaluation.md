# Demand forecasting and evaluation

The completed research workflow forecasts booking workload for each open half-hour across a four-week planning horizon. The target is a buffered count of eligible registration records at overlapping times. Attendance, unique participants and realized service revenue require separate evidence. The repository demonstration can be reproduced locally with synthetic data. Historical inputs, dates and exact facility results are held for authorized review.

## Forecast method

The forecasting component uses scikit-learn's `HistGradientBoostingRegressor` with quantile loss. It fits separate estimators for the median, Q80, Q90 and Q95. The frozen settings use a learning rate of 0.05, at most 250 boosting iterations, at most 15 leaf nodes, at least 30 observations per leaf, L2 regularization of 1.0 and random seed 42. Each upper prediction is floored at zero and the three upper values are sorted within each interval to enforce their ordering. The nonnegative median is reported separately.

For an observed workload `y`, an estimate `f` and a quantile `q`, pinball loss is

```text
If y ≥ f, loss = q × (y − f)
If y < f, loss = (1 − q) × (f − y)
```

Higher quantiles penalize estimates below the observed workload more heavily. The median estimates typical demand. Lean Q80, Balanced Q90 and Safety-first Q95 provide successively higher intended demand protection. Under good calibration their nominal exceedance rates are 20%, 10% and 5%, respectively.

### Feature inventory

The frozen registration-only estimator uses the following 14 predictors. Calendar terms are known at the planning origin. Prior workload features use the history for a recurring slot, which is the combination of local weekday and half-hour.

| Feature | Meaning and calculation | Information cutoff and limitation |
| --- | --- | --- |
| `weekday_num` | Local weekday index from 0 to 6. | Future schedule is known at origin. A weekday label cannot distinguish special events. |
| `slot_index` | Local clock position, hour × 2 plus minute ÷ 30, from 0 to 47. | Future operating grid is known at origin. An open slot is assumed according to its configured calendar. |
| `weekday_sin` | Sine of 2π × weekday index ÷ 7. | Known at origin. A smooth cycle approximates recurring patterns. |
| `weekday_cos` | Cosine of 2π × weekday index ÷ 7. | Known at origin. Complements the weekday sine. |
| `slot_sin` | Sine of 2π × slot index ÷ 48. | Known at origin. Describes recurring clock patterns. |
| `slot_cos` | Cosine of 2π × slot index ÷ 48. | Known at origin. Complements the clock sine. |
| `month_sin` | Sine of 2π × calendar month ÷ 12. | Known at origin. A month cycle offers coarse seasonal information. |
| `month_cos` | Cosine of 2π × calendar month ÷ 12. | Known at origin. Complements the month sine. |
| `trend_days` | Whole elapsed days from the first fitted timestamp. | Uses the first training timestamp and the applicable slot timestamp. A trend term can extrapolate poorly after a structural change. |
| `is_weekend` | Indicator for Saturday or Sunday. | Known at origin. Weekend or holiday exceptions belong on the operating calendar. |
| `slot_mean_prior` | Expanding mean for earlier observations at the same slot. | Each training row excludes the current observation. Averages can respond slowly to change. |
| `slot_mean_4_prior` | Mean of the four latest earlier same-slot observations, with at least two available. | Uses observations before the training row or planning origin. These are observation counts, so gaps can extend the elapsed period. |
| `slot_mean_8_prior` | Mean of the eight latest earlier same-slot observations, with at least three available. | Same cutoff and gap caveat. Longer histories can smooth recent changes. |
| `slot_std_8_prior` | Sample standard deviation of the eight latest earlier same-slot observations, with at least three available. | Same cutoff and gap caveat. Small samples produce uncertain estimates of variation. |

Historical workload summaries shift one observed row within each recurring slot when forming training data. At issuance the model computes the same-slot summaries from available pre-origin history and applies them throughout the future horizon. Calendar exceptions determine which intervals are planned. The model forecasts each interval without updating from its later outcome. A subsequent weekly revision uses newly completed input history.

## Historical evaluation

At each historical origin the research team used eligible observations before the origin, forecast the following four weeks, generated shifts and scored the plan against later recorded workload in the same window. Multiple nonoverlapping windows formed the final retrospective comparison. Their pooled results describe evaluation weeks. Training histories varied by origin in both span and supported observations.

Workload scoring requires evidence that an outcome is supported. Capacity-feasible staffing coverage additionally requires that the observed-workload trainer count fit under the configured site cap. The shortage-hours measure can include supported intervals above the cap, with the structural component identified. Costs use the full modeled plan at the common wage basis even where an outcome cannot be scored.

The retrospective reconstruction used later archived extracts, and historical outcomes had been examined during project development. Authentic decision-time snapshots and untouched prospective evidence remain unverified.

| Measure | Definition |
| --- | --- |
| Forecast coverage | Share of supported intervals with recorded workload at or below the estimate. Equality counts as covered. |
| Forecast exceedance | Share of supported intervals with recorded workload strictly above the estimate. |
| Quantile loss | Mean pinball loss among supported intervals for the stated quantile. It measures the magnitude and direction of errors. |
| Staffing coverage | Share of supported, capacity-feasible intervals in which scheduled trainers meet or exceed the recorded-workload requirement. |
| Uncovered trainer-hours | Half an hour times the summed positive shortfall of scheduled trainers below observed-workload need. Total shortage can include above-capacity need. |
| Excess active trainer-hours | Half an hour times the summed positive gap between scheduled active trainers and observed-workload need. |
| Paid trainer-hours | Modeled active work plus qualifying preparation, cleanup and paid gaps after worker assignment. |
| Estimated wages | Modeled paid trainer-hours times the assumed wage basis. |

## Why the forecast was retained

The final matched research experiment compared the frozen registration-only HGB, direct quantile trees and regularized count regression. The challengers used earlier chronological folds for supported tuning, then refit on full eligible pre-origin inputs. Evaluation used common dates, outcome support, staffing rules and expense assumptions. The direct model fits quantiles explicitly. The count model uses a regularized log-link Poisson model, with a negative-binomial dispersion alternative subject to prespecified tests.

Both challengers covered more recorded demand, widened the forecast band and raised estimated wages. The direct trees' improvement in overall quantile loss fell below the advancement threshold and was weaker on high-load intervals. The count model improved empirical coverage while worsening overall quantile loss. The promotion rules also required shortage improvements, per-origin wage control, adverse-period protection and acceptable calibration and width. Neither challenger met all criteria. The frozen model was retained for supervised evaluation. Earlier membership-based experiments serve as separate research history.

## Calibration and next test

Observed demand exceeded each planning quantile more often than its nominal rate. Whole-trainer rounding and feasible shifts can provide enough active capacity in some intervals where workload exceeded the forecast. Measure both forecast quality and staffing performance instead of using coverage to proxy for both.

A future test should use certified chronological issue snapshots. Estimate any residual adjustment on earlier forecast errors, freeze the adjustment and score it on later periods. Check nominal exceedance, pinball loss, closing and peak shortages, indexed labor expense and staffing commitments. Compare against the frozen reference with predefined thresholds before any promotion.

See [Staffing results](results.md) and [Design decisions](design_decisions.md).
