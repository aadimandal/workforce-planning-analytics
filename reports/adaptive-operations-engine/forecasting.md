# Forecasting research

The previous benchmark reproduced **177/224** intervals covered by the reference Q90 forecast and **186/224** after pooled residual calibration and point-model selection. Modeled wages were **$11,504.00** and **$11,764.50**, with seven and one uncovered worker-intervals respectively. The $260.50 wage difference and every published case-level result reproduced. [Previous benchmark design](../intelligent-planning-engine/forecasting.md) · [Frozen retrospective replay](../../examples/benchmark_forecast_calibration.py)

A separate predeclared synthetic experiment covered 356 intervals across four locations. The median reference covered **298/356**, selected pooled **312/356**, and selected horizon-specific **314/356**. The horizon-specific policy modeled $860 more in wages than the reference and reduced observed shortages from 40 to 21 worker-intervals. Warehouses with a changed intraday pattern remained difficult. The deployed forecasting policy stays on its existing settings. [Independent experimental runner](../../examples/benchmark_adaptive_forecast.py)

## Independent synthetic design

These three new regimes use distinct NumPy PCG64 seeds. The generator, calendar, models, chronology and SHA-256 hashes of all 12 observation partitions were recorded before final scores. Closed slots are outside the calendars. Every open interval has an observed synthetic outcome, including real zero arrivals in the intermittent case.

| Case | Scoped observations | Synthetic mechanism | Seed |
| --- | --- | --- | ---: |
| Rising retail | One store, six half-hours per day, Mon–Sat | Poisson transaction counts with midday and Saturday effects and a gradual increase of 0.12 expected units per day | 48107 |
| Shifting warehouse | East and West, eight half-hours per day, every day | Poisson order lines. Demand moves toward later hours from day 56, more strongly at East. East receives an additional late-slot jump starting at the final origin. | 51929 |
| Intermittent appointments | One clinic, six half-hours per day, Mon–Fri | Explicit Bernoulli attendance bursts with intraday probabilities, Poisson burst size and a larger Friday burst | 62309 |

| Partition | Inclusive dates in 2026 | Forecast use |
| --- | --- | --- |
| Initial training | April 6–May 17 | First fitting history |
| Model selection | May 18–June 14 | Two disjoint 14-day expanding-origin folds. Lowest mean absolute error selects the point method. |
| Calibration | June 15–July 26 | Three disjoint 14-day expanding-origin residual folds after the point-method selection. |
| Final holdout | July 27–August 9 | One 14-day forecast and staffing decision per policy. Final outcomes enter the scoring step only. |

The experiment evaluates seasonal median, seasonal EWMA with alpha 0.55, and an L2-regularized Poisson model with known calendar features. The Poisson model uses site, site-specific weekday and clock categories, and elapsed weeks, with fixed regularization parameter 0.05. It therefore can represent gradual growth and count demand with a modest number of parameters. The selection data preferred Poisson in retail and warehouse and seasonal median for intermittent appointments. Generation conditions such as the final East warehouse jump are unavailable to the models.

Median reference fits the point median and interpolates Q10 and Q90 residual adjustments on the calibration folds, matching the reference policy structure. Selected pooled uses finite-sample ordered residual ranks on the selected point model. Selected by horizon estimates those same ranks separately for days 1–7 and days 8–14. The resulting intervals are clipped at zero. Lower rank uses floor((n+1) × 0.10), upper rank uses ceiling((n+1) × 0.90), with one-based order statistics. This is an empirical calibration comparison under observed dependence and shift.

The common staffing solver converts Q90 forecasts into role-level capacity using a fixed lead, constrained shifts and case-specific units per worker. The experiment verifies matching calendars and expected lead coverage, calculates realized unmet worker-intervals from the holdout, and independently recomputes wages and paid hours from each selected shift's start, end, headcount and configured hourly rate. The appointment peak rule uses the 75th percentile of positive pre-holdout demand, so its many zero intervals cannot satisfy the definition of a peak.

## Holdout results

| Case and policy | Point MAE | RMSE | WAPE | Q90 covered | Q90 pinball | Mean Q10–Q90 width | Covered peaks | Modeled wages | Uncovered worker-intervals |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Retail · median | 8.278 | 9.543 | 32.69% | 56/72 | 1.024 | 12.25 | 38/54 | $4,848 | 9 |
| Retail · selected pooled | 4.478 | 5.454 | 17.69% | 66/72 | 0.853 | 12.84 | 48/54 | $5,255 | 0 |
| Retail · selected by horizon | 4.478 | 5.454 | 17.69% | 66/72 | 0.879 | 13.19 | 48/54 | $5,266 | 1 |
| Warehouse · median | 9.835 | 13.298 | 31.76% | 189/224 | 2.817 | 26.45 | 47/82 | $16,428 | 26 |
| Warehouse · selected pooled | 9.151 | 11.628 | 29.55% | 193/224 | 2.386 | 25.66 | 51/82 | $16,961 | 14 |
| Warehouse · selected by horizon | 9.151 | 11.628 | 29.55% | 193/224 | 2.380 | 26.05 | 51/82 | $16,870 | 15 |
| Appointment · median | 1.150 | 2.223 | 100.00% | 53/60 | 0.450 | 3.00 | 0/4 | $1,728 | 5 |
| Appointment · selected pooled | 1.150 | 2.223 | 100.00% | 53/60 | 0.450 | 3.00 | 0/4 | $1,728 | 5 |
| Appointment · selected by horizon | 1.150 | 2.223 | 100.00% | 55/60 | 0.450 | 3.53 | 0/4 | $1,728 | 5 |

The first- and second-week Q90 coverages by case show inconsistent horizon effects.

| Case | Median reference | Selected pooled | Selected by horizon |
| --- | ---: | ---: | ---: |
| Retail | 77.8%, 77.8% | 83.3%, 100.0% | 83.3%, 100.0% |
| Warehouse | 86.6%, 82.1% | 85.7%, 86.6% | 85.7%, 86.6% |
| Appointment | 90.0%, 86.7% | 90.0%, 86.7% | 96.7%, 86.7% |

The warehouse's overall coverage hides a geographic weakness. The selected pooled policy covered 81/112 East intervals and 112/112 West intervals. All 14 of its uncovered worker-intervals were at East, where the generator's final disruption occurred. Horizon-specific calibration left 15 shortages there. The retail horizon-specific policy is dominated by pooled on these wages and staffing shortages. At the appointment site the final outcomes were 70% zero. The selected model generated zero median forecasts, and Q90 missed every meaningful peak. Better aggregate coverage came with the same wage and staffing shortage totals. The evidence supports inspecting calibration by location, peak condition and horizon before changing the production forecast.

The local fit, prediction and three solves took 0.81 seconds for retail, 2.41 seconds for warehouse and 0.48 seconds for appointments. These are synthetic scoped comparisons with a single demand measure per site and fixed wage assumptions. Measured follow-up should cover multiple unseen seeds per regime, an additional site-level calibration challenger and a separately specified intermittent model. Score both forecast risks and matched staffing costs before promoting any challenger.

## Reproduce locally

```sh
python -m examples.benchmark_forecast_calibration --out outputs/forecast-reference
python -m examples.benchmark_adaptive_forecast --fingerprints
python -m examples.benchmark_adaptive_forecast --out outputs/adaptive-forecast
python -m pytest -q tests/test_adaptive_forecast_benchmark.py \
  tests/test_forecast_calibration_benchmark.py tests/test_forecast_candidates.py tests/test_forecast_confidence.py
```

The fresh focused command passed 23 tests, including five new tests for hashes, chronology and fit or staffing isolation. The evidence archive includes the previous replay, fresh holdout details, frozen input and source fingerprints recorded before scoring, and the local numerical-library versions. [Benchmark tests](../../tests/test_adaptive_forecast_benchmark.py)
