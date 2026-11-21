# Test and validation report

## Reproduction

From the repository root, with the existing Python and frontend dependencies installed, run the following checks.

```powershell
python -m unittest discover -s tests -q
python examples/inference_workflows.py
python examples/benchmark_inference.py
Push-Location frontend
npm.cmd test
npm.cmd run build
npm.cmd run test:e2e
Pop-Location
```

The full Python suite passed 91 tests, including 15 inference tests. All 14 frontend unit tests and 10 Chromium tests passed, and TypeScript and the Vite production build succeeded. The Chromium tests cover the existing application. The new features are exercised through Python, FastAPI request tests, Excel export and the integrated restaurant example. The example was also run over loopback HTTP against Uvicorn. Existing synthetic forecast tests emitted frequency-inference and convergence warnings from statsmodels.

## Statistical and integration evidence

| Check | Evidence |
| --- | --- |
| Allocation | Four estimators, explicit prior strength, chronological cutoff, comparable products, dated availability, contextual fallback and disjoint aliases. |
| Independent evaluation | Early comparison folds are excluded from calibration. Later realized sales change observed errors and empirical scenarios. Predictions at an earlier origin remain based on the earlier history. |
| Uncertainty | Each simulated SKU vector sums to its own total. A changing-mix fixture yields negatively correlated leaf outcomes and varying aggregate totals. Group intervals and protected workload use within-draw sums. |
| Source and policy | Refund exclusions, product-group totals, explicit units-per-parent conversion, scoped proposal impact, stale data rejection and preview without approval. |
| Staffing | One full-period prep slot, $255 total cost and zero weighted shortage. A binding cashier cap produces 12 uncovered bucket slots and fails the independent service check. |
| Timing | Duplicated timestamps and receipt lines, invalid timestamps, missing coverage, full-sequence predecessors, sparse-window rejection and cross-day plateau alternatives. |
| Identification | Two different simulated mechanisms produce identical completions. A dated staffing anchor changes the ranking of capacity hypotheses. |
| Queue mechanics | Deterministic batches, analytical single-server checks, parallel servers, zero-capacity censoring, paused service, adjacent-period carryover, independent closure resets, multiple service distributions and reproducible seeded sensitivity. |

For an M/M/1 queue with 30 Poisson arrivals/hour and exponential service at 60/hour, the steady-state expectations are 0.5 utilization, 0.5 customers waiting and 60 seconds' mean wait before service. The fixed-seed finite-horizon benchmark returned **0.49996 utilization, 0.50272 customers waiting and 60.62 seconds**. These comparisons test the simulator under known assumptions. They do not validate a manager's assumptions for a particular business. [MIT queueing derivation](https://ocw.mit.edu/courses/2-854-introduction-to-manufacturing-systems-fall-2016/927056a1af54772a587fd84ad4951e71_MIT2_854F16_Mm1Queue.pdf)

## Representative local runtime

One run of the benchmark processed 8,400 synthetic POS lines, 300 catalog leaves and 28 observation dates. The in-process HTTP workflow, including upload, preparation, timing, aggregate forecasting, product allocation, service simulation and optimization, took **3.591 seconds**. It returned 1,800 SKU-bucket forecasts with six distinct calibration days. Nine days of plateau analysis took **0.250 seconds** and returned 20, 40 and 60 completions/hour. The separate 20-replication queue benchmark took **0.310 seconds**. These measurements include the specified fixture and machine conditions only.

The product path shares its classified matrix and aggregate outer-fold predictions across share comparisons. Limits cover catalog size, history matrix size, draws and result volume. Queue requests bound buckets, server candidates, replications, expected and generated arrivals and per-simulation runtime. Requests exceeding a limit fail explicitly. Six calibration days in the benchmark are sufficient for an integration check and still trigger the sparse-tail warning.

[Acceptance tests](../../tests/test_operational_inference.py) · [Benchmark](../../examples/benchmark_inference.py)
