# Reservation survival and remaining demand

The previous frozen benchmark reproduced the 480-interval result. At a common $360 weekly cap, both policies spent $5,760. Booking snapshots reduced realized uncovered worker-intervals from 367 to 235. Short-notice peak forecast coverage fell from 17/51 to 5/51. Those outcomes motivated this experiment and were excluded from its held evidence. [Prior booking study](../complete-workforce-management/forecasting.md)

## Frozen synthetic design

Six new PCG64 seeds produce weekday visits, advance and late reservations, cancellation events, no-shows, and walk-ins. Two held regimes stay stable, two shift toward late reservations and afternoon groups, and two add unexpected cancellations after issue time. The first decision for every operating week is the preceding Sunday at 17:00. The booking feed includes only reservations created before that instant and still active then. Later cancellation, attendance, later reservations, group labels and walk-ins are outcome data. Appointment arrival streams and booking record timestamps are separately hashed in each partition. The scoring command verifies the frozen source and inputs, including the reused schedule benchmark source.

| Partition | Synthetic dates in 2027 | Role |
| --- | --- | --- |
| Fit | Jan 11–Mar 7 | Calendar medians, attendance survival and remaining arrival rates |
| Select | Mar 8–Mar 21 | Pick shrinkage among three values and the additive multiplier among two values |
| Calibrate | Mar 22–Apr 18 | Estimate residual bounds and low-visibility protection |
| Holdout | Apr 19–May 16 | Score 120 unique intervals for each site, 720 total |

The calendar control uses weekday/slot medians of total completed demand. The additive control adds a fitted, shrunk deviation of active known bookings from the historical median. The decomposition adds two disjoint estimates. Expected known arrivals equal issue-time active reservations times the historically observed survival rate for the lead group. Expected remaining arrivals come from nobody already counted in that snapshot. A fitted rate estimates later reservations that will attend plus walk-ins. A selected shrinkage parameter pools sparse calendar slots toward a common slot estimate. The held sample's expected-known and expected-remaining values use the frozen parameters.

Each forecast receives independently fitted Q10/Q90 residual adjustments. The prespecified protected-remainder policy shares the decomposition's point prediction. When current known reservations are at or below their historical slot median, an alternative upper safeguard adds the calibration period's 95th empirical positive-tail residual for the remaining component at the same lead group. It takes the larger bound. The upper safeguard is an operating policy, with empirical coverage checked separately. It does not estimate the number of people arriving from future reservation records, and it cannot infer a sudden regime change absent a predictive signal.

Each forecast feeds the same anonymous optimizer over each site-week and a coach capacity of five visits per half-hour. Assigned intervals have one-to-three-hour shifts paid at $24/hour. The shared modeled caps are $360, $540, and $720 per site-week. The actual amount spent is verified independently from the shift timestamps and headcount. The realized shortages use held outcomes only. Peaks meet or exceed the site’s prior positive-demand 85th percentile. The report counts overall and peak forecast hits, aggregate and peak missed worker-intervals, maximum shortage, errors, interval width, and Q90 pinball loss.

## Held results

All four methods spent exactly $8,640 across 24 site-weeks at the $360 weekly cap. This is a matched-spend comparison. The original calendar control covers more upper-tail points and has a wider average interval. Both booking-informed estimates improve average point accuracy and staffing at this cap, while the tail reserve reduces their operational benefit.

| Policy | MAE | Q90 pinball | Mean interval width | Upper bound hits | Short-notice peak hits | All gaps at $8,640 | Peak gaps at $8,640 | Worst interval gap |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Calendar | 3.311 | 1.088 | 11.925 | 651/720 | 32/70 | 566 | 267 | 5 |
| Additive bookings | 2.380 | 1.034 | 3.992 | 607/720 | 0/70 | 385 | 257 | 5 |
| Known plus remaining | 2.263 | 0.980 | 4.272 | 616/720 | 0/70 | 410 | 261 | 4 |
| Protected remainder | 2.263 | 0.963 | 4.808 | 623/720 | 0/70 | 464 | 277 | 4 |

In late-booking cases, the share of completed demand visible as active bookings at the decision fell from 61–62% before evaluation to 23–25%. Their remaining arrivals in peak intervals grew from 3.5–3.9 people to approximately 12. Training-period estimates continued to expect much smaller remaining attendance. The low-visibility reserve improved the late-regime upper hit count from 168/240 to 169/240 and still missed all 70 peaks. At the tight matched cap, late-regime peak staffing gaps were 145 for calendar, 152 for both ordinary booking methods and 159 with the reserve. Better point accuracy and a more conservative forecast upper bound can lead to worse staffing where a tight cap forces the optimizer to distribute effort.

In the cancellation regime, observed survival of known reservations fell from 86–87% to 58–60%. The booked and decomposed upper projections covered 20/20 held peaks there. A high coverage count can accompany a forecast that staffs for cancellations it could not predict. At the larger $720 late-regime ceiling, the protected policy spent $5,568 and left 85 peak gaps, compared with $5,232 and 94 gaps for the basic decomposition and $5,760 and 88 gaps for calendar. That comparison has unequal actual spend. Across all six sites, the reserve also incurred slightly more gaps and more spend than decomposition at this ceiling.

The production default stays unchanged. The results support preserving as-of reservation and cancellation evidence, testing later issue times and adding a prospective shift-detection baseline before introducing booking-derived staffing protections. Reproduce the comparison with authorized operational histories only after confirming coverage definitions and retaining predecision snapshots.

## Reproduce

```sh
python -m examples.benchmark_reservation_remainder --manifest /tmp/remainder-freeze.json --freeze
python -m examples.benchmark_reservation_remainder --manifest /tmp/remainder-freeze.json --out /tmp/remainder-results
python -m pytest -q tests/test_reservation_remainder_benchmark.py tests/test_booking_peak_benchmark.py tests/test_adaptive_forecast_benchmark.py tests/test_forecast_calibration_benchmark.py tests/test_forecast_candidates.py tests/test_forecast_confidence.py
```

The focused gate passed 29 tests, including independent cancellation accounting, held-input hashing, and a proof that replacing held outcomes cannot affect predictions. The case run took 46.66 seconds wall time on macOS arm64 with Python 3.12.14, NumPy 2.5.5 and pandas 3.1.1. [Forecast runner](../../examples/benchmark_reservation_remainder.py) · [Research tests](../../tests/test_reservation_remainder_benchmark.py)
