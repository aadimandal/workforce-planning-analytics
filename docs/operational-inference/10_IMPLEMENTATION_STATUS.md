# Implementation status and boundaries

| Capability | Delivered scope |
| --- | --- |
| Hierarchy | One aggregate measure, disjoint product groups and SKU leaves with aliases. Explicit units-per-parent conversion is supported. |
| Share estimation | Historical, rolling, exponential and Bayesian approaches. Configured priors, comparable products, availability knowledge dates and contextual fallback. |
| Evaluation | Chronological out-of-sample aggregate and share predictions, prequential interval checks, paired residual scenarios, group and SKU metrics. |
| Operational use | Product-filtered workload quantities, optional joint workload quantiles, cross-period rules, anonymous staffing and workbook exports. |
| Timing evidence | Single completion timestamps, transaction deduplication, basket and type context, gap summaries, sustained fixed-window rates and cross-day plateau alternatives. |
| Queue assumptions | Configurable arrivals, service distributions, staffing anchors, shared FCFS parallel servers, bounded seeded sensitivity analysis and finite closing behavior. |
| Service-aware staffing | Candidate capacity floor, existing two-stage optimization and separate check of the actual scheduled capacity. |
| Agent integration | Versioned structured FastAPI requests, capability and schema discovery, dry runs, explicit approval and stale revision rejection. |

Results depend on the declared completeness of historical exports and on stable transaction semantics. Backtests assume that recorded transactions were available when their business date closed. Known future stock or catalog changes should carry the actual knowledge dates. Revision-vintage transaction ledgers, explicit promotion forecasts, causal lost-sales correction, automatic share-parameter tuning and calibrated long-range dependence are outside this implementation.

The queue model does not identify latent historical queues, allocate named employees, fit a patience distribution, simulate separate checkout lines, carry customers through overnight closures or optimize server staffing directly in the MILP. Carryover is limited to adjacent selected periods with matching settings. Busy intervals are throughput evidence. A fit to completion statistics cannot validate latent waiting times without independent observations.

Both features are optional and backend-only. Existing configurations can omit them. The service uses the existing single-process in-memory workspace and preview lifecycle. Persist configuration JSON and download needed workbooks before restarting. Benchmarks describe a local synthetic workload. [Verification](09_TEST_AND_VALIDATION_REPORT.md)
