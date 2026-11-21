# Verification and implementation status

## Verified workflows

| Check | Result |
| --- | --- |
| Complete Python regression suite | 76 tests passed, including 17 new operational planning and API tests |
| Existing frontend unit suite | 14 tests passed |
| TypeScript check and Vite production build | Passed |
| Existing real-browser workflows | 10 Chromium tests passed |
| Restaurant example against a live loopback FastAPI server | 120 food items, two cooks each half hour, four paid hours, $80, zero shortage |

The new functionality is backend-only. The Chromium suite exercises the existing application. The new operations are exercised through FastAPI request tests, a live HTTP example and Python solver assertions. The legacy suite covers existing configurations, candidate registry selection, confidence, comparison and workbook behavior. Statsmodels emitted frequency inference and convergence warnings on some existing synthetic series.

## Acceptance evidence

- [Operating-period tests](../../tests/test_operating_periods.py) cover two locations, three types, recurring and exceptional hours, adjacency, closures, interval alignment, inheritance, source filters, transaction deduplication, true zeros, multiple measures, pooled and partitioned rolling backtests and P90 selection.
- The same suite checks same-day and next-day resolution, exact cardinality, multiple sources, offset expansion, missing periods or forecasts, cyclic references, incompatible units and overlapping classifications. The next-day test inserts large realized quantities on and after the prep date and verifies the actual training cutoff.
- Solver assertions cover cross-period ratio and fixed headcounts, threshold and shared-window requirements, alternative core combination, flexible peak cover, mandatory full-period slots, impossible handoffs, paid buffers and cost optimization under a binding headcount cap. The zero-cap case exposed a pandas error when the MILP selected zero shifts. Shift costs now use the objective's existing per-candidate cost vector, including an empty selection.
- [API tests](../../tests/test_period_api.py) cover capability discovery, reserved deadlines, typed errors, generated configuration schema, validation without mutation, source-bound proposals, concurrent approval, scoped change impact, hypothetical and historical previews, raw upload through forecast and solve, scenario export, data revalidation and stale revisions.
- The [restaurant example](../../examples/preview_restaurant.py) can be rerun against the installed service without source data or credentials.

## Local performance observation

A synthetic run on the development machine used 90 complete observation dates, two locations and four measures. Preparation produced 10,080 measure observations in 0.177 s. Resolving seven days and forecasting 784 measure buckets took 0.530 s. Compiling and solving 35 destination periods with 308 role-bucket requirements took 3.794 s. Total paid labor cost was $2,401 with zero weighted shortage. These are times for one warm-process run using the fixture's seasonal median model and one chronological fold. API transport, workbook creation and alternate scenario solves are outside that measurement.

To repeat the tests from the repository root, install the dependencies from the main README, then run the following commands.

```powershell
python -m unittest discover -s tests -q
Push-Location frontend
npm.cmd test
npm.cmd run build
npm.cmd run test:e2e
Pop-Location
```

## Delivery boundary

Level A cross-period headcounts, reusable operating periods, measure-specific forecasts, continuity constraints, proposals, explanations and role-slot exports are operational. The supported selector set is same-date or explicit date offset within one location. Actual instances are resolved again for every planning horizon. Level B has reserved versioned input and output contracts. Flexible productive-capacity allocation, deadline completion, paid-through-closure, overlapping or overnight service periods and named employee assignments remain unsupported. The API advertises those boundaries.
