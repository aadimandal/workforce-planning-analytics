# Booking snapshots and peak-demand risk

The previous frozen reference reproduced 177/224 to 186/224 Q90 coverage. The adaptive sprint's separate synthetic experiment reproduced 298/356 to 314/356, with 19 fewer realized worker-interval shortages at $860 more modeled wages. All four severe appointment peaks in that study escaped the tested Q90 bounds. This experiment evaluates a different sample and a different source of predictive information. [Prior experiment and appointment diagnostics](../adaptive-operations-engine/forecasting.md)

## Frozen design

Four independent PCG64 seeds create appointment arrivals, reservation booking timestamps, no-shows represented by Bernoulli attendance, and unbooked walk-ins. A reservation is eligible for the forecast only if its recorded booking time is at or before 17:00 on the Sunday preceding the entire operating week. All five days of that week's forecast and staffing use the same issue time. Later reservations, attendance, latent group labels, and walk-ins are excluded from prediction. The only additional feature is the count of known bookings per target half-hour. The independent age-of-information input is essential. A workbook of completed visits cannot reconstruct this experiment's feature.

Each generator covers Monday through Friday, six half-hours per day. Advance cases use a stable reservation process with high advance visibility of private group bookings. Short-notice cases have a prespecified final-period transition to smaller advance visibility and larger probability of late-day bursts. The change is hidden from both methods. All 16 observation partitions and 16 event-ledger partitions were hashed along with the experiment's source before scoring. The score command checks the recorded hashes. No method or parameter was changed after accessing final outcomes.

| Stage | Inclusive date range, 2026 | What may learn from the outcomes |
| --- | --- | --- |
| Fit | Aug 3–Sep 27 | Weekday/half-hour medians and a single slope for the within-slot deviation in advance bookings. |
| Select | Sep 28–Oct 11 | The booking method chooses either 65% or 100% of the fitted slope by MAE. The calendar baseline has no selection parameter. |
| Calibrate | Oct 12–Nov 8 | Both methods separately calibrate Q10 and Q90 using the same empirical finite-sample residual rank rule. |
| Score | Nov 9–Dec 6 | Outcomes only score the four fixed weekly forecasts and staffing decisions. |

`Calendar` uses the historical median in each slot. `Calendar + bookings` adds the shrunk booking slope times the number of issue-time bookings above or below that slot's historical booking median, clipped at zero. The two policies receive identical operating calendar and cost assumptions. A peak is an outcome at or above the rounded-up 85th percentile of positive pre-holdout demand. Each held case contains 120 observed intervals. Scores deliberately separate mean error, peak risk, calibration, and realized staffing effects.

## Out-of-sample results

| Synthetic case, seed | MAE, both methods | WAPE, both methods | Q90 covered, both methods | Q90 peak coverage, both methods | Q90 pinball, both methods |
| --- | --- | --- | --- | --- | --- |
| Advance A, 77839 | 2.492 → 1.142 | 66.7% → 30.6% | 110 → 109 of 120 | 4 → 10 of 14 | 1.241 → 0.273 |
| Advance B, 76187 | 2.792 → 1.141 | 71.9% → 29.4% | 105 → 95 of 120 | 0 → 5 of 15 | 1.138 → 0.354 |
| Short notice A, 79619 | 3.675 → 2.980 | 85.5% → 69.3% | 101 → 92 of 120 | 3 → 0 of 20 | 1.242 → 1.829 |
| Short notice B, 70919 | 3.642 → 3.323 | 75.5% → 68.9% | 103 → 87 of 120 | 14 → 5 of 31 | 1.337 → 2.137 |

The booking forecast improved point MAE and RMSE in every case. Its upper bounds covered 383/480 intervals versus 419/480 for calendar. Its mean Q10–Q90 width fell to 2.82–3.37 from 10.32–11.58 demand units across cases. The narrower intervals ranked peaks better when group bookings remained visible, giving 15/29 covered peaks versus 4/29. In the short-notice holdout, only 4.5–4.6% of group bookings were visible at issue compared with 80.2–81.8% before the holdout. Peak coverage fell to 5/51 from 17/51 and Q90 pinball worsened in both affected cases. In advance regimes it improved at both leads, covering 5/9 Monday–Tuesday peaks and 10/20 Wednesday–Friday peaks. In short-notice regimes it lost peak coverage at both leads, falling to 2/15 and 3/36. These are designed visibility shifts and do not establish how bookings behave at real sites.

## Staffing at common weekly caps

Each forecast feeds the same anonymous optimizer for an appointment coaching role. A coach supplies five modeled attendance slots per half-hour. Modeled pay is $24 per hour with aligned contiguous shifts of one to three hours. Each site-week uses its own common cap of $360, $540, or $720. The model allows shortfall and minimizes uncovered forecast staffing before wages. Only observed holdout demand is used to score realized shortages. The experiment reconciles every paid shift from its timestamps, headcount, and wage to exact cent-minute totals. The same weekly spending limit does not guarantee identical actual spend, as the low forecast may require fewer staff.

| Scenario | Weekly cap | Calendar actual wages and shortages | Booking actual wages and shortages |
| --- | ---: | --- | --- |
| Advance, two seeds × four weeks | $360 | $2,880 and 171 gaps, 62 at peaks | $2,880 and 99 gaps, 63 at peaks |
| Advance | $540 | $4,320 and 137 gaps, 52 at peaks | $4,224 and 22 gaps, 21 at peaks |
| Advance | $720 | $5,760 and 82 gaps, 43 at peaks | $4,872 and 4 gaps, 3 at peaks |
| Short notice, two seeds × four weeks | $360 | $2,880 and 196 gaps, 116 at peaks | $2,880 and 136 gaps, 109 at peaks |
| Short notice | $540 | $4,320 and 170 gaps, 104 at peaks | $3,852 and 93 gaps, 85 at peaks |
| Short notice | $720 | $5,760 and 93 gaps, 57 at peaks | $3,852 and 93 gaps, 85 at peaks |

Under the $360 cap each method spent exactly $5,760 over the 480 intervals. Total uncovered worker-intervals fell from 367 to 235 with bookings, while peak gaps in the advance cases rose slightly at this tight cap. At the $720 cap in the short-notice cases, the booking forecast underspent and left 85 peak gaps versus 57. Total gaps tied at 93. Raising the cap from $540 to $720 did not change the booking-based plan because the forecast already fit within the smaller cap. Availability of issue-time features, forecast objectives, tied integer assignments, and the policy's calibration gap all matter to the operational score.

The production default remains unchanged. The next research step is to version booking creation, cancellation and arrival snapshots as issue-time sources and freeze a separate test of short-notice detection, later-observation rolling decisions, and a calibrated protection floor at matched wages. A booking forecast should have a reliable coverage gate by site, horizon, and peak condition before it can replace a general planner's existing default. [Synthetic benchmark code](../../examples/benchmark_booking_peaks.py)

## Reproduce

```sh
python -m examples.benchmark_booking_peaks --manifest /tmp/booking-freeze.json --freeze
python -m examples.benchmark_booking_peaks --manifest /tmp/booking-freeze.json --out /tmp/booking-peak-results
python -m pytest -q tests/test_booking_peak_benchmark.py tests/test_adaptive_forecast_benchmark.py \
  tests/test_forecast_calibration_benchmark.py tests/test_forecast_candidates.py tests/test_forecast_confidence.py
```

The held case runs took 1.07–1.15 seconds each on the local macOS arm64 Python 3.12.14 environment. The focused command passed **26** tests, including three new checks for the booking cutoff, separation from final outcomes, and an exact paid-wage cap. Evidence includes the pre-score hashes, interval results, modeled weekly wage ticks, forecast diagnostics, horizon breakdown and test receipt. [Benchmark tests](../../tests/test_booking_peak_benchmark.py)
