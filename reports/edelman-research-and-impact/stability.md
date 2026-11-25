# Scoped planning stability

The previous checkpoint recorded two development Chromium timeouts on the North coffee follow-up under the existing 15-second response limit. The saved all-location forecast and the requested North calculation use the same history, forecasting candidates, dates and protection level. The prior implementation ran the global candidate backtest again, scored the global calendar again, and only then selected North. A role staffing cap triggered the same repeated forecast work. [Previous validation](../autonomous-operations-assistant/validation.md)

The revised basic planning path can use compatible immutable forecast rows and model scorecards from its parent run. It checks the workspace owner, dataset identity and content, revision, approved planning input, original configuration, application and forecast runtime versions, forecast settings, dates, protection level, and location scope. It recalculates when those inputs differ or the parent's demand was already scaled. Empirical residual protection uses the global backtest distribution. The direct-quantile candidates must supply finite, ordered quantiles for every requested interval. Both conditions make location-only selection equivalent for a compatible forecast. The child still compiles its staffing requirements and independently invokes the solver. Its API manifest and workbook identify the reused forecast run. [Planning implementation](../../backend/planning_runs.py)

## Before and after on local macOS

One matched synthetic-coffee replay per implementation through the ASGI API, with SQLite in a new temporary directory, Ollama disabled, and one BLAS/OpenMP thread. Each row reports end-to-end request time in seconds. The cold North request uses a new workspace without a compatible parent. The warm North calculation is a new scoped solve from a completed all-location run. The saved repeat retrieves a completed identical calculation. These samples are diagnostic timings from one machine. They do not establish latency percentiles.

| Operation | Previous checkpoint | Scoped reuse |
|---|---:|---:|
| Dashboard plan, including candidate evaluation | 11.153 | 10.907 |
| Saved all-location summary | 0.484 | 0.526 |
| First North request without a parent | 8.853 | 8.886 |
| New North plan from saved dashboard result | 8.650 | 0.768 |
| Repeat of saved North result without dashboard parent | 0.240 | 0.345 |
| New North plan with the shift-lead cap set to zero | 8.908 | 0.997 |
| Saved plan's gaps follow-up | 0.458 | 0.477 |

Candidate backtesting accounted for 7.880 seconds of the old North request. The revised request made zero backtest and forecast-scoring calls and spent 0.411 seconds in the MILP. North retained 126 demand units, 78 paid hours, $1,596 modeled wages and zero uncovered worker-intervals. A new solve with the shift-lead cap set to zero returned 90 uncovered worker-intervals. Both replay versions reconciled the dashboard summary and workbook with chat. The Holt-Winters candidates emitted convergence and fit-statistic warnings on these data. These remain visible in the runtime logs.

Run the same profiling exercise from the repository root:

```bash
OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 python -m examples.benchmark_forecast_scope --output outputs/scope-profile.json
```

For the prior source, run the identical script with that clean checkout on `PYTHONPATH`. A valid run checks scopes, forecast totals, worked wages, uncovered intervals, run identities and workbook byte reconciliation for the unchanged dashboard run. Separate tests reopen SQLite, compare the scope and cap to fresh MILPs under empirical and direct-quantile protection, reconcile the forecast sheet and totals, and exercise source invalidation. The source-only release is local macOS evidence. Linux and Windows require independent execution. [ASGI replay](../../examples/benchmark_forecast_scope.py) [Focused tests](../../tests/test_forecast_scope_reuse.py)

## Browser acceptance

Final development Chromium passed 21 of 21 workflows on macOS in 82.0 seconds, with zero skipped, flaky or unexpected results. The unchanged coffee workflow passed in 35.1 seconds end to end, including its dashboard solve, protection comparison, scoped chat follow-ups and workbook checks. The Vite production build passed. Three additional workflows passed in 6.8 seconds with the real production API serving that build. They exercised availability and exact paid releases, the named roster and workbook lifecycle, and Nivedita’s scope counterexamples. These browser runs used the deterministic fallback and synthetic fixtures. [Coffee workflow](../../frontend/e2e/coffee.spec.ts) [Named workflow](../../frontend/e2e/workforce.spec.ts) [Availability workflow](../../frontend/e2e/autonomous.spec.ts)

Raw JSON and logs are copied to the Git-ignored `outputs/local-evidence/edelman-research-and-impact/stability/` directory.
