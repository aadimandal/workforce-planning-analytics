# Forecast calibration and staffing benchmark

On the four frozen synthetic cases, a point model selected from earlier weeks and calibrated with pooled rolling-origin errors increased final-week Q90 coverage from 177 of 224 intervals to 186 of 224. Applied to the same staffing model, it reduced held-out shortages from seven to one worker-interval at an additional $260.50 in modeled wages across the four synthetic sites. Each site still fell below 90% observed quantile coverage. The experiment leaves the production forecast default in place.

## Frozen design

The four cases retain the original generator and seven-day holdout. The script checks the SHA-256 of each generated history and holdout before comparing predictions. Original aggregate holdout results were published before this sprint. These are frozen retrospective comparisons on known test cases. The new model selection and calibration code receives no final-week demand observations. [Original fixture and comparison](../workforce-ai-platform/benchmarks.md) · [Reproducible experiment](../../examples/benchmark_forecast_calibration.py)

All cases have eight open half-hour intervals per day, 336 history intervals and 56 final-week intervals. There is one site and one aggregate demand measure in each case. The roles, wages, fixed lead requirement, shift limits and recorded timestamps match the original fixtures.

| Case | Demand measure | Staffing measure |
| --- | --- | --- |
| Retail | Completed transactions per half hour | Scheduled associates versus required checkout capacity |
| Warehouse | Released order lines per half hour | Scheduled pickers versus required picking capacity |
| Call center | Attempted inbound calls per half hour | Scheduled agents versus required intake capacity |
| Appointments | Concurrent attendees per half hour | Scheduled coaches versus required group capacity |

The generator adds one demand unit every 14 days, plus weekday/clock structure, a weekend shift and seeded integer variation. Initial training, tuning and calibration therefore contain trend offsets of 0, 1 and 2, respectively. The final week has offset 3. The result mildly stresses a model that discounts recent changes. Finite observations and this designed distribution shift both limit what the final coverage can establish. The reference point forecast understated mean final-week demand in all four cases.

| Stage | Dates in 2026 | Calculation |
| --- | --- | --- |
| Initial training | Jan 5–18 | 112 intervals, two examples per weekly time slot |
| Selection | Jan 19–Feb 1 | Two nonoverlapping seven-day scoring ranges. Each fit uses 14 or 21 preceding days, respectively. |
| Calibration | Feb 2–15 | Two nonoverlapping seven-day residual ranges. Each fit uses 28 or 35 preceding days, respectively. |
| Final score | Feb 16–22 | 56 intervals per site. Fit the selected point model on all 42 preceding days, then apply its earlier calibration corrections. |

The four point candidates are the production seasonal median, the preceding week's value in the same time slot, and the production seasonal EWMA at fixed recent-observation weights of 0.35 and 0.60. This shortlist fits the short, strongly patterned series. Aggregate selection MAE across the two earlier folds selects the point model. Model name breaks an exact tie for reproducibility. Candidate eligibility and policy choice for richer real datasets require further testing.

The published reference uses the production median and the interpolated 90th percentile of residuals from its two expanding-origin validation weeks. For a direct calibration comparison, the first candidate keeps that median and uses the ordered residuals at ranks `floor((n+1)×0.10)` and `ceil((n+1)×0.90)`, with one-based ranks and 112 residuals. The next uses the same pooled ranks with the selected point model. The last uses the selected point model and an empirical weighted residual quantile, giving the recent calibration week twice the weight of the preceding week. Negative forecasts are clipped to zero. The Q10–Q90 band is a diagnostic nominal 80% central interval. Matching this band and matching the one-sided Q90 are separate outcomes.

Candidates use the calendar known from configuration to generate forecast times. The experiment requires a one-to-one match to the evaluation interval keys and rejects missing or duplicated keys. For the published reference, the original backtest uses the validation rows' timestamps. On these complete regular fixtures, those timestamps match the calendar available earlier. Tests modify calibration targets and final outcomes to verify which observations can influence model selection, predictions and staffing decisions at each origin.

## Reference and pooled selection

Q90 coverage counts intervals whose realized demand is at or below the upper forecast. Peak intervals have realized demand at or above the training history's 75th percentile. Pinball loss considers the magnitude and direction of forecast error. Point MAE below scores the raw model prediction. The original benchmark's Typical forecast uses an additional median-residual adjustment, so that previously reported MAE has a different definition.

| Case | Selected point model | Point MAE ref. → selected | WAPE ref. → selected | Q90 covered ref. → pooled | Peak Q90 covered ref. → pooled | Q90 pinball ref. → pooled |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| Retail | EWMA 0.60 | 2.125 → 2.202 | 12.53% → 12.98% | 46/56 → 48/56 | 13/19 → 15/19 | 0.486 → 0.487 |
| Warehouse | EWMA 0.35 | 2.607 → 2.231 | 7.01% → 6.00% | 46/56 → 47/56 | 14/18 → 14/18 | 0.489 → 0.387 |
| Call center | EWMA 0.60 | 2.411 → 2.251 | 11.59% → 10.82% | 45/56 → 47/56 | 12/16 → 14/16 | 0.493 → 0.455 |
| Appointments | Seasonal median | 2.830 → 2.830 | 15.42% → 15.42% | 40/56 → 44/56 | 16/25 → 19/25 | 0.510 → 0.417 |

The fitted EWMA worsened retail MAE on the final week, even though the earlier folds picked it by a small margin. The recent-weighted policy tied the selected pooled policy on interval coverage and staffing at three sites. For appointments it reverted to 40/56 covered intervals and two shortages. Its pinball loss was higher than selected pooled in every case. The pooled rank correction with the median alone changed Q90 outcomes for call center and appointments, leaving the other two Q90 forecasts unchanged. In the call-center case, this policy reached the same 47/56 upper-quantile coverage as selected pooled and a lower pinball loss of 0.445, with one staffing shortage.

Mean Q10–Q90 width increased from 6.00 to 6.96 units for retail, 5.45 to 5.69 for warehouse, 5.93 to 6.39 for call center and 6.50 to 7.00 for appointments. The call-center central-band coverage still declined from 73.2% to 69.6%, even as its Q90 improved. Its upper-quantile coverage was 18/24 in days 1–3 and 29/32 in days 4–7 under selected pooled. The JSON preserves all 16 policy comparisons, early and late horizon diagnostics, RMSE, bias, central width and coverage, and peak scores.

## Staffing impact

Each scenario solves the same production role-capacity optimization using the corresponding Q90 forecast. The scorer independently multiplies selected shift headcounts, paid hours and rates for wages, verifies the lead is present in each interval, and scores actual demand using the configured units per role. Staffing coverage counts intervals with zero realized role shortages. An uncovered worker-interval counts how many workers are missing across the half hours, so it can exceed the number of short intervals.

| Case | Reference wages | Selected pooled wages | Reference paid hours → pooled | Staffed intervals ref. → pooled | Missing worker-intervals ref. → pooled |
| --- | ---: | ---: | ---: | ---: | ---: |
| Retail | $2,360.00 | $2,417.00 | 108 → 111 | 56/56 → 56/56 | 0 → 0 |
| Warehouse | $2,688.00 | $2,736.00 | 105 → 107 | 54/56 → 56/56 | 2 → 0 |
| Call center | $2,634.00 | $2,691.50 | 106 → 108.5 | 53/56 → 56/56 | 3 → 0 |
| Appointments | $3,822.00 | $3,920.00 | 134.5 → 138 | 54/56 → 55/56 | 2 → 1 |

Retail demonstrates the cost distinction directly. Its Q90 coverage improved by two intervals and wages increased by $57 while planned staffing already covered the realized demand in every interval. Integer capacity, rounded staffing ratios and feasible shifts explain why observed demand-quantile attainment and staffing coverage have different values. These are modeled wages and staffing shortages on synthetic roles. Queueing, sales effects, payroll outcomes and product-level or within-business location performance are outside this comparison.

The pooled variants are candidates for a later, larger evaluation across unaffected seasonal periods, locations and products. A candidate needs adequate out-of-sample evidence on coverage, sharpness, peak reliability, and comparable staffing cost and shortage before replacing a default.

## Reproduce

```sh
python -m examples.benchmark_forecast_calibration --out outputs/forecast-calibration
python -m pytest -q tests/test_forecast_calibration_benchmark.py \
  tests/test_forecast_candidates.py tests/test_forecast_confidence.py
```

The output contains `forecast-calibration.json` and an interval-level CSV for each case. The experiment reproduced every published Q90, labor and shortage receipt. On macOS arm64 with Python 3.12.14, each case took 0.57–0.63 seconds for the forecasts and four local optimizer solves. The focused command ran 18 passing tests, including six new case and leakage checks. [Regression checks](../../tests/test_forecast_calibration_benchmark.py)
