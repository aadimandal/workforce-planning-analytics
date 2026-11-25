# External demand forecasting results

The frozen weekly production model selector's raw point forecasts lowered aggregate error versus seasonal naive on both observed histories. The preselected alternative did worse than naive in retail, and raw production point forecasts covered fewer severe hours in both histories. These opposing results support evaluating missed peaks alongside aggregate error. The study supplies observed demand estimates and modeled staffing effects, with no observations of payroll or staffing. The application defaults are unchanged. [Frozen protocol](external-forecast-protocol.md), [raw-input amendment](external-forecast-amendment.md).

## Dataset inventory

| Source and status | Observation grain and actual coverage | Cleaning and limitations |
| --- | --- | --- |
| Seoul Bike Sharing Demand, downloaded and used | 8,760 citywide hourly counts of observed rental transactions, December 1, 2017 to November 30, 2018. Hour, date, weather, holidays and functioning flags are supplied. | No missing fields among the four used columns or missing cohort hours. 295 source hours were flagged nonfunctioning. The protocol retains recorded zero hours and withholds future functioning, weather and holiday labels from all policies. Rentals do not reveal attempted demand during shortages. No staffing roster, wage, booking history or service durations. |
| Online Retail, downloaded and used | 541,909 item lines from a UK-based non-store retailer, December 1, 2010 to December 9, 2011. Invoice, timestamp, quantity and sales fields are provided. | No missing fields in the three used columns. Removed canceled or nonpositive lines by the frozen rules. 531,285 lines qualify across 20,728 distinct invoices. 42 qualifying invoices have timestamp disagreements, only one across hourly boundaries. Retain earliest qualifying timestamp. 5,917 of 8,736 cohort hours have no qualifying recorded invoice and count as zero logged invoices. This does not establish hours of actual operation. No warehouse work duration, employee eligibility, availability, wages or actual staffing. |
| Technion SEE AnonymousBank, catalog researched | Historical 1999 customer-call transactions. SEE describes the call center as about 15 agents. Potential arrival and queue-service benchmark. | The source permits free academic use, asks notification on use and requires acknowledgment. No raw file was downloaded, modeled or redistributed. Ask the team to arrange source notification and check redistribution/data boundaries first. Wages and scheduling availability were unverified. |
| Technion SEE USBank, catalog researched | SEE describes a large U.S. bank call center of about 1,000 agents with granular operational histories. Prior authors describe four sites, March 2001 to October 2003. | Potential matched service and scale use after source notification and checking the current files and terms. Raw access, missingness, wages, availability and validation were unverified. |

Sathishkumar Veerappampalayam Easwaramoorthy (2020), *Seoul Bike Sharing Demand*, UCI Machine Learning Repository, DOI 10.24432/C5F62R. Daqing Chen (2015), *Online Retail*, UCI Machine Learning Repository, DOI 10.24432/C5BW33. Both archives are CC BY 4.0. This work aggregates their observed records and applies the stated transforms. [Seoul source and license](https://archive.ics.uci.edu/dataset/560/seoul+bike+sharing+demand), [retail source and license](https://archive.ics.uci.edu/dataset/352/online+retail), [Technion SEE source terms](https://seelab.net.technion.ac.il/data/), [AnonymousBank historical archive documentation](https://www.math-stat.unibe.ch/studium/skripten_und_lehrmaterial/datensaetze_imsv/callcenter/index_ger.html), [USBank study data description](https://arxiv.org/abs/2311.18128).

## Held outcomes

Seoul's final October 5 through November 29, 2018 data contains 1,041,835 rentals over 1,344 hours, 121 hours at or above the positive-training 90th percentile of 1,616.2 rentals. Retail's final October 6 through November 30, 2011 data contains 4,723 qualifying invoices over 1,344 hours, 179 at or above the positive-training 90th percentile of 11.5 invoices. The forecast for each seven-day week uses history through the prior week. The production selector column below is the raw point result of choosing the production-default candidate with the lowest prior-week MAE. The production web app may additionally apply its Typical residual adjustment for non-quantile models. The q80/q90 rows separately reproduce production confidence logic.

| Model or policy | Seoul WAPE | Seoul peak hours covered | Retail WAPE | Retail peak hours covered |
| --- | ---: | ---: | ---: | ---: |
| Seasonal naive | 46.59% | 53/121 | 37.96% | 60/179 |
| Seasonal median | 40.78% | 5/121 | 47.17% | 0/179 |
| Seasonal EWMA | 37.54% | 25/121 | 32.76% | 25/179 |
| Holt–Winters | 36.14% | 10/121 | 36.41% | 25/179 |
| Damped Holt–Winters | 36.42% | 11/121 | 36.34% | 21/179 |
| Gradient boosting | 49.69% | 10/121 | 31.54% | 31/179 |
| Quantile gradient boosting q50 | 43.18% | 12/121 | 97.64% | 0/179 |
| Weekly production-selected raw point | 36.34% | 17/121 | 32.21% | 32/179 |
| Frozen validation-selected raw point | 37.54% | 25/121 | 47.17% | 0/179 |

The frozen model selector chose EWMA in Seoul and weekday/hour median in retail. The retail selection lost to the naive baseline by 9.21 percentage points WAPE. The production selector improved WAPE on both histories but scored below weekly naive on exact peak coverage. Its mean missed peak volume was 502.35 versus 508.26 rentals per Seoul peak and 3.88 versus 3.77 invoices per retail peak. The peak-frequency disadvantage is stronger than the mean-peak-volume differences in this specific comparison. EWMA also beat naive WAPE on both histories as a prespecified candidate. Using held scores to pick EWMA for future deployment would require a new validation set.

| Confidence policy | Seoul empirical q80 / q90 | Retail empirical q80 / q90 | Seoul peak q80 / q90 | Retail peak q80 / q90 |
| --- | ---: | ---: | ---: | ---: |
| Weekly production selector | 85.49% / 93.30% | 82.14% / 90.03% | 56/121 / 76/121 | 41/179 / 84/179 |
| Frozen validation residual adjustment | 88.84% / 93.90% | 74.18% / 84.52% | 66/121 / 82/121 | 0/179 / 18/179 |
| Raw quantile gradient boosting | 68.97% / 80.43% | 82.66% / 90.10% | 39/121 / 67/121 | 36/179 / 79/179 |

The frozen residual calibration missed the five-percentage-point condition at q80 on both histories and q90 in retail. Weekly production confidence satisfied the condition at q90, while Seoul q80 missed by 0.49 percentage points. Direct quantile boosting was close to target on retail and substantially too low on Seoul. Coverage is pooled over all 1,344 hours, including zero demand. Peak capture stayed below 50% for every retail q90 alternative. Low q50 error, marginal quantile calibration and peak protection are distinct properties. Venue capacity and the absence of advance bookings, nominal schedules or weather forecasts prevent identifying which severe peaks were predictable in advance.

| Modeled snapshot | Seoul wages / shortage worker-hours | Retail wages / shortage worker-hours |
| --- | ---: | ---: |
| Weekly naive | $217,640 / 2,571 | $33,760 / 336 |
| Weekly production-selected raw point | $228,060 / 1,734 | $47,940 / 266 |
| Production q90 | $342,360 / 262 | $66,180 / 126 |
| Frozen counterpart q90 | $380,120 / 245 | $67,720 / 302 |

Modeled wage and shortages use independently rounded hourly planned and realized demand units, the frozen capacity ratios and $20 per hypothetical worker-hour. The selected raw method buys 837 fewer Seoul shortage worker-hours for an additional modeled $10,420 relative to naive. The 70 fewer retail shortage worker-hours cost an additional modeled $14,180. These are mixed cost-service trade-offs, with no claim of savings or implementation. The q90 calculations use more staffing by construction. The separately frozen retail queue experiment uses different, explicit 08:00–20:00 service and service-time assumptions. [Retail queue experiment](external-queue-results.md).

## Reproduction and receipts

Download the following public archives locally and use the repository Python dependencies. The script verifies both checksums. Source files remain outside Git and the source-only team distribution. The first run exposed the retail timestamp disagreement before any retail forecasts were made. The original run log and the full rerun remain local.

```sh
curl -fL 'https://archive.ics.uci.edu/static/public/560/seoul%2Bbike%2Bsharing%2Bdemand.zip' -o /tmp/seoul.zip
curl -fL 'https://archive.ics.uci.edu/static/public/352/online%2Bretail.zip' -o /tmp/retail.zip
PYTHONPATH=src OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 \
  python -m examples.edelman_research_external_forecast \
  --seoul /tmp/seoul.zip --retail /tmp/retail.zip --out outputs/local-evidence/edelman-research-and-impact/external-forecast
```

`summary.json`, `seoul-summary.json` and `retail-summary.json` record source hashes, selection/calibration metadata, full scores, per-model timings and runtime versions. The two evaluation CSVs contain aggregate demand and per-origin forecasts. No source row-level identifiers are written. The end-to-end rerun took 237.27 seconds on macOS arm64, Python 3.12.14 and one OpenMP and BLAS thread. Logs retain statsmodels convergence/frequency warnings and pandas deprecation warnings. Shifts in software or hardware may change durations. Evidence is under `outputs/local-evidence/edelman-research-and-impact/external-forecast/`.
