# Retail fulfillment queue sensitivity

On eight held weeks of real invoice counts, one of the five modeled staffing policies reached the pooled 90%-within-ten-minutes objective at both tested nominal and slow service assumptions. It did so at a modeled wage premium of $4,660 versus minimum staffing. The service work, timings, operating hours and payroll are simulated assumptions. The retail history supplies counts of invoices in each hour, with no observations of fulfillment arrivals, waits, service times or staff. [Frozen protocol](external-queue-protocol.md), [source transforms and forecasts](external-forecast-results.md), [independent synthetic service contrast](service-frontier.md).

## Matched results

Each column reports the fraction of all simulated job arrivals starting within ten minutes. Each service-time/policy cell pools the same 4,723 observed-volume jobs across 32 sets of matched timing and duration draws for each of the eight weeks, 151,136 modeled arrivals per cell. Arrivals that did not start remain in the denominator. The ranges in parentheses are conditional 5th-to-95th percentile rates across the 32 aggregates, with observed weekly volumes fixed. They do not represent out-of-sample confidence intervals.

| Staffing policy | Eight-week modeled wages | 120-second mean service | 180-second mean service | 240-second mean service |
| --- | ---: | ---: | ---: | ---: |
| Minimum staffing | $13,440 | 97.99% (97.10–98.72%) | 83.17% (80.36–85.59%) | 54.04% (50.27–57.57%) |
| Demand-based staffing | $13,440 | 97.99% (97.10–98.72%) | 83.17% (80.36–85.59%) | 54.04% (50.27–57.57%) |
| Budget-constrained staffing | $13,440 | 97.99% (97.10–98.72%) | 83.17% (80.36–85.59%) | 54.04% (50.27–57.57%) |
| Service-target staffing | $13,560 | 98.08% (97.18–98.76%) | 84.50% (81.90–86.97%) | 56.67% (52.79–60.50%) |
| Uncertainty-aware staffing | $18,100 | 99.56% (99.28–99.75%) | 97.30% (96.52–98.21%) | 91.31% (89.86–93.11%) |

Minimum, demand and budget policies were identical in staffing. The frozen retail point forecast never justified an extra worker at the 75% occupancy threshold. Setting an extra-hours budget did not allocate workers without a forecast benefit under that allocation rule. The stationary queue formula chosen from point demand added just six worker-hours across eight weeks and fell short of the actual target in the nominal and slow simulated settings. An uncertainty-aware queue policy bought improvement but the 5th percentile of its conditional slow-rate simulations was below 90%. All three distinct cost/service points were nondominated at each assumed mean. If the actual duration is as fast as 120 seconds, the cheapest policy already meets the target in this experiment.

| Policy at nominal mean | Mean wait among starts | Median wait among starts | p95 wait among starts | Completions per open hour | Mean weekly waiting / in service at horizon end |
| --- | ---: | ---: | ---: | ---: | ---: |
| Minimum, demand or budget | 338.90 s | 80.25 s | 1,348.34 s | 7.03 | 0 / 0 |
| Service-target | 318.92 s | 67.50 s | 1,259.45 s | 7.03 | 0 / 0 |
| Uncertainty-aware | 102.37 s | 0.00 s | 397.08 s | 7.03 | 0 / 0 |

All simulated jobs completed by the end of each modeled week. The same weeks had hours with delayed work. First service starts, completion and carried work answer different operational questions, and completion by week end does not imply quick service. The upper bound imposed by opening hours alone, calculated as a supplemental diagnostic with infinite zero-delay capacity while open, was 99.81% on the same matched job times. Queueing and the staffing policies explain most modeled delay in this experiment. Actual retail workers may operate on different hours, transfer work across stations or be subject to staffing restrictions absent from the data. The experiment does not model abandonment.

## Verification and reproduction

Across 3,840 policy paths, arrival conservation reconciled arrivals to completed, waiting/paused and in-service jobs. An independent FCFS recurrence at constant one- and three-worker capacity matched first starts and completions on one matched replicate of each held week, 16 trajectory checks. One independent M/M/1 reduction checked the Erlang-C target formula. The queue runner used the existing simulator. All 15 summary rows reproduced exactly in a second invocation. The retained run took 9.37 seconds for simulation and metrics.

```sh
PYTHONPATH=src OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 \
  python -m examples.edelman_research_external_queue \
  --forecasts outputs/local-evidence/edelman-research-and-impact/external-forecast/retail-evaluation.csv \
  --out outputs/local-evidence/edelman-research-and-impact/external-forecast
```

`queue-replications.csv` preserves every matched cell, including unsuccessful outcomes. `queue-summary.json` carries full unrounded metrics, source evaluation CSV SHA-256 and queue protocol SHA-256. `queue-frontier.png` plots the distinct tested policies at each service assumption. `queue-run.log` records execution. Evidence is under `outputs/local-evidence/edelman-research-and-impact/external-forecast/`.
