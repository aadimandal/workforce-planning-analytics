# Queue and service comparison

The existing finite-horizon shared queue can quantify a cost–service trade-off when demand, arrivals, service times, and staffing are held on the same basis. This benchmark exercises four actual restaurant previews and five hypothetical coffee-service alternatives. It leaves the production queue and optimization logic unchanged. All inputs are synthetic. [Benchmark runner](../../examples/benchmark_queue_service.py) · [Existing event simulator](../../src/planning_engine/service_queue.py)

## Restaurant checkout with real operational previews

Each alternative uses the same seeded 28-day restaurant fixture, approved period rules, forecast, joint preparation workload, and paid wage rates. The six half-hour checkout buckets have forecast order counts `[6, 0, 0, 0, 0, 0]`. The simulator starts those six customers together at opening, applies a constant 120-second service time, and stops at closing. It uses three replicated runs. The service criterion permits zero customers above a 120-second wait. The rule-based operational workflow retains a three-cashier planning floor across the period, so lower role caps have ordinary staffing shortages even after everyone in that opening batch completes service. The benchmark checks active capacity, paid endpoints, wages, arrival conservation, and an independent FCFS batch formula for mean wait. [Operational workflow source](../../examples/inference_workflows.py)

| Cashier cap and actual checkout coverage | Paid worker-hours | All scoped wages | Weighted staffing shortage | Completed / arriving | Waiting / in service at close | Mean wait among starts | Wait exceedance upper bound | Simulated target |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | --- |
| 0 | 6.5 | $120 | 18 | 0 / 6 | 6 / 0 | — | 100% | Fails |
| 1 | 9.5 | $165 | 12 | 6 / 6 | 0 / 0 | 300 s | 66.7% | Fails |
| 2 | 12.5 | $210 | 6 | 6 / 6 | 0 / 0 | 120 s | 33.3% | Fails |
| 3 | 15.5 | $255 | 0 | 6 / 6 | 0 / 0 | 60 s | 0% | Meets |

The established $165 and $255 receipts reproduced. Adding the second cashier reduces mean wait by 180 seconds for $45, and adding the third buys a further 60-second reduction for $45. The two-cashier plan’s 120-second conditional mean does not satisfy the zero-exceedance criterion. Everyone completes service in the one-, two- and three-cashier runs, averaging two completions per hour over the three-hour period. The zero-cashier scenario still incurs the model’s preparation and packing wages. The four actual previews took 1.13–1.89 seconds each including API setup, synthetic import, forecast, optimization and queue checks.

## Coffee counter with explicit service hypotheses

The bundled coffee fixture supplies the role rates and paid buffers. It does not contain measured arrivals or service times, so this experiment uses a separate four-hour hypothetical rush. It fixes one shift lead paid $22/h and lets 0–4 baristas at $18/h serve a shared FCFS queue. Each worker covers the complete four hours with 15 minutes of paid preparation and 15 minutes of paid cleanup. The shift lead’s time is included in wages and provides no simulated service capacity. The eight expected arrival volumes are `[14, 24, 31, 28, 35, 22, 20, 38]`. The existing simulator uses Poisson arrivals, constant 120-second service per customer, seed 755, and 24 replications. Its stated criterion is at most 10% exceedance of a 240-second wait. The same random-number seed and input volumes yield identical sampled arrivals at every staffing level.

| Baristas | Paid worker-hours | Modeled wages | Mean completed | Mean waiting / in service at close | Mean uncompleted at close | Mean wait among starts | Wait exceedance upper bound | Simulated target |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | --- |
| 0 | 4.5 | $99 | 0.00 | 216.29 / 0.00 | 216.29 | — | 100% | Fails |
| 1 | 9.0 | $180 | 115.83 | 99.46 / 1.00 | 100.46 | 2,752.23 s | 93.95% | Fails |
| 2 | 13.5 | $261 | 203.00 | 11.29 / 2.00 | 13.29 | 365.87 s | 52.15% | Fails |
| 3 | 18.0 | $342 | 212.38 | 1.46 / 2.46 | 3.92 | 31.57 s | 1.68% | Meets |
| 4 | 22.5 | $423 | 213.75 | 0.29 / 2.25 | 2.54 | 7.03 s | 0.13% | Meets |

The 24 replications averaged 216.29 arrivals. Three baristas complete 53.09 customers per modeled service hour and are the lowest-wage tested alternative to meet the stated waiting criterion. Raising the modeled wage total from $342 to $423 adds 1.38 mean completions and reduces the modeled backlog. Both alternatives still have customers in the system at close. A manager who needs an empty system at closing must add that separate requirement and investigate a closing policy. Mean uncompleted includes waiting, paused, and in-service work. The simulator reports zero `abandoned` structurally and has no patience process, so these outcomes cannot estimate actual abandonment or lost sales.

## Comparison and scale

The runner marks nondominated alternatives on modeled wages, upper-bound wait exceedance and mean uncompleted at close. Every row remains efficient on this finite grid because a lower-wage row gives up at least one modeled service metric. Conditional wait is reported separately. A policy with only a small fraction of service starts could otherwise look artificially favorable. For both business cases, the metric check reconciles arrivals to completed, waiting or paused, and in-service customers. The upper-bound wait measure includes every unstarted arrival as a possible exceedance. The restaurant arithmetic checks the constant-service FCFS batch independently of the event simulator. These calculations rank already evaluated alternatives. They do not establish a mathematically enforced queue service constraint or a waiting-time guarantee.

With the three-barista array and the same 24 replications, extending the matched demand pattern from **8 to 80 half-hour buckets** raised sampled events from **5,191 to 50,692** and median queue runtime from **0.127 to 0.767 seconds** over three repeats. An independent invocation reproduced every analytical field. The elapsed-time medians in that invocation were 0.090 and 1.729 seconds. The longer case is a continuous synthetic event-processing benchmark. It does not represent a feasible 40-hour shift or measure multi-location optimization, database load, or production-scale behavior.

Preparation and restaurant checkout remain separate operational stages. There is no simulated customer routing across stations or abandonment in these examples. Quantifying multi-stage bottlenecks needs explicit tested routing, service and outage assumptions. A useful next experiment compares candidate schedules on independent arrival realizations and optimistic versus conservative close rules. Production defaults remain unchanged.

## Reproduce locally

```sh
python -m examples.benchmark_queue_service --out /tmp/workforce-queue-service.json
python -m pytest -q tests/test_operational_inference.py tests/test_coffee_demo_config.py
```

The runner creates its own temporary database and disables AI providers. The two existing suites passed **17 tests** with 161 warnings. Local evidence is `/private/tmp/edelman-autonomous-publication/queue-service.json`, `queue-service-repeat.json`, `queue-service-reconciliation.json`, `queue-service.log` and `queue-regression.log`. Runtime measurements use local macOS arm64 with Python 3.12.14. No hosted services or external data were used.
