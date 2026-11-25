# Exact-pay schedule repair

## Optimization contract

The named solver takes the current canonical requirements, roster and availability, remaining protected assignments, an optional exact wage cap, and confirmed outstanding wages. A repair additionally supplies the unelapsed prior assignments within the reviewed scope. The active approval and release ledger determine which shifts are fixed before the solver runs. The mathematical layer cannot release a shift. A prior assignment may remain in the repair reference even if it became unavailable. It contributes a removal when omitted and cannot suppress a hard availability restriction.

An assignment’s repair identity is its stable employee ID, location, role, active start and end, and paid start and end. The original wage is binding on retained commitments. A revised wage alone does not constitute a schedule edit. Shifting an exact assignment to a different worker, location, role, paid interval, or active interval counts as one removal plus one addition. Coverage policy, exact paid-time limits, role caps and protected shifts are hard constraints in every pass. A repair can reassign an editable shift when necessary to restore coverage or respect the cap.

Let `A` be the exact assignment identities in the parent, `x[j]` the binary selection of candidate `j`, and `F` confirmed outstanding wage obligations in cent-minutes. A rate `r[j]` in cents per paid hour multiplied by paid minutes `m[j]` is an exact cent-minute amount. With a budget `B` in cents, every pass enforces

```text
F + sum(r[j] * m[j] * x[j]) <= 60 * B
```

Outstanding cancellation wages are recorded separately. They do not imply active coverage or work done. The worksheet and result distinguish scheduled paid wages, outstanding wages and combined budget consumption. An uncapped minimum is computed with the same hard workforce and coverage policy, independent of the disruption objective, and must be proved before it is reported. The manager sees a higher minimum when outstanding confirmed wages use capacity under the cap.

The minimum-disruption solve uses this strict priority order.

1. Meet all hard constraints. When shortages are explicitly authorized, minimize their declared weighted sum and fix that optimum. Required coverage has zero allowed shortages.
2. Minimize the cardinality of the exact symmetric difference with the reference. Its linear objective uses `-1` on prior matches and `+1` on new choices. Adding the constant `|A|` yields the number of removed plus added assignments. Fix the verified integer optimum.
3. Minimize scheduled paid wages at the same shortage and disruption optima. Confirmed outstanding wages are constant within the comparison.

The wage-first alternative uses only steps 1 and 3. For both alternatives, final assignments are checked against the exact monetary cap, staffing bounds, paid-time bounds and any retained commitments. Results reflect proved optima. A timeout in any stage produces no schedule or minimum claim for that stage. The solver's time limit is 12 seconds across passes, with separate bounds for roster size, candidate count and matrix entries. [Named solver](../../src/planning_engine/named.py) · [Independent test oracle](../../tests/test_named_schedule_repair.py)

## Expert-only minimum rest

The existing experimental named preview accepts `minimum_rest_by_worker`, keyed by stable employee ID. An entry supplies `minimum_minutes`, local `start` and `end` for the reviewed evidence window, and exact `outside_plan_paid_intervals`. The evidence window covers prospective paid work plus the requested rest before and after it. Any provided outside intervals are reconciled against reviewed outside-plan weekly paid minutes. They are bounded to 24 hours, nonoverlapping, and use an unambiguous stable UTC offset within each interval. A worker with declared prior hours needs matching outside intervals. Their amount alone gives no basis for claiming rest compliance.

Rest uses actual elapsed time between one paid end and the next paid start across every location. Each modeled paid interval is expressed in UTC. Extending its right endpoint by the individual minimum rest reduces conflicts to shared capacity-one overlap cliques for that employee. Equality at the right boundary is allowed. Candidate assignments that conflict with approved outside intervals are excluded. Protected conflicts report the exact affected commitments and block the proposal. No times or costs are rewritten. Already occurred outside pairs are not reoptimized. This formulation does not model travel time, overtime, breaks, or employment-law compliance. The manager roster template and chat do not expose the experimental rest input.

A synthetic cross-site pair fit at 30 minutes and failed at 31. An actual API preview changed from a two-paid-hour shift to zero paid hours when the required gap increased from 15 to 16 minutes after declared outside work. Across Indiana's spring clock transition, the model accepted a pair separated by exactly 510 elapsed minutes and rejected it at 511, despite a longer difference on the local clock.

## Independent evidence and performance

The seeded oracle constructs assignments independently from the MILP and its candidate builder. It enumerates possible choices per site and 30-minute cell, rejects worker-minute overlaps, independently totals weekly paid minutes and compares shortage, symmetric difference and integer wages. Its rest checks use consecutive occupied assignments and external intervals directly. Fixed seeds compare feasible employee identities against a set of equivalent optima. Separate targeted cases verify the exact budget boundary, preservation, soft coverage ordering and timeout behavior.

| New comparisons | Cases | Optimal | Infeasible | Uncapped minima proved |
| --- | ---: | ---: | ---: | ---: |
| Repair and wage-first with both coverage policies | 96 | 46 | 50 | 46 |
| Repair with minimum rest and both coverage policies | 24 | 12 | 12 | 5 |

The targeted suite passed 315 tests including inherited checks, 120 new exhaustive comparisons and eight additional contract and boundary tests. Model calls in the separate replay were 13.35 ms median for repair and lowest-wage cases and 16.80 ms median for rest cases. These figures apply to the small synthetic oracle, not business-scale qualification.

The larger comparison starts from a fixed final roster with one newly unavailable assignment. Leaving it untreated would expose four uncovered worker-intervals. Both recomputed alternatives used the same wage cap, 15-minute coverage grid, mandatory coverage, remaining exact commitments and an $8.50 ongoing obligation. Each attained zero shortage. The illustrative baseline deliberately assigned more expensive eligible workers, enabling a clear stability-versus-pay test.

| Workers / sites / operating days | Candidate shifts | Hard cap | Lowest-wage changes and total | Minimum-disruption changes and total | Solver-path elapsed, wage / repair |
| --- | ---: | ---: | --- | --- | ---: |
| 8 / 1 / 7 | 55 | $270.07 | 26 and $235.63 | 2 and $252.19 | 19 / 18 ms |
| 24 / 2 / 14 | 405 | $1,198.48 | 108 and $933.58 | 2 and $1,177.38 | 38 / 71 ms |
| 60 / 3 / 28 | 2,015 | $4,897.84 | 330 and $2,832.04 | 2 and $4,868.92 | 162 / 193 ms |

The largest example retains 167 of 168 exact assignments with repair, versus three with the wage-first alternative. Its trade-off adds $2,036.88 in modeled wages to avoid 328 assignment additions or removals under the same mandatory service coverage. The timing includes candidate generation and output reconciliation, with fixture construction measured separately. These local tests ran with Python 3.12.14 and SciPy 1.18.1 on macOS arm64. Whole-process peak RSS was 166,952,960 bytes for the benchmark. This is a small, deliberately regular study without a manager time study, measured service-time improvement or production-scale claim. [Matched-budget benchmark](../../examples/benchmark_named_repair.py)

```sh
python -m pytest -q tests/test_named_schedule_repair.py tests/test_integrated_named_budget.py tests/test_named_scheduling.py tests/test_named_scheduling_api.py
python -m examples.benchmark_named_repair --out /tmp/repair-scaling.json
```

The local evidence pack contains the separate seeded replay, a complete receipt, the focused test log and the scaling results. Future work should establish jurisdiction-neutral overtime, breaks and travel rules with their own validated payroll and coverage evidence before introducing them to the manager workflow.
