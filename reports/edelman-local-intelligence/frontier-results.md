# Exact cost and schedule-disruption trade-offs

The new review compares the prior approved roster with exact alternative named schedules. The comparison finds the minimum feasible wages and the minimum number of assignment changes. It also finds the fewest changes with 2%, 5% and 10% additional wages and, if entered, the lowest wages within a chosen edit limit. A reassignment can count as one removal and one addition. Wage-only changes on the same exact assignment do not count as a reassignment.

The solver preserves exact protected shifts, full required coverage, eligibility, confirmed availability and approved working limits. Confirmed cancellation pay is included in each total. The wage-first baseline uses fewest edits as its tie-breaker to avoid inflating the measured advantage of the repair. Percentage allowances are calculated from exact baseline wages in cent-minutes, rounded down to a cent-minute and subject to the same hard comparison cap. The optimizer records proved optima, proved infeasibility and unresolved statuses separately. [Named solver](../../src/planning_engine/named.py) · [Frontier scenarios](../../src/planning_engine/frontier.py)

## Verified comparative results

An independent enumerator matched all **119** outcomes across **24** frozen synthetic instances. It found **19** feasible baselines and **five** infeasible baselines. It corroborated **110** optimal schedules and **nine** infeasible points, including **four** infeasible two-edit limits. Every returned schedule matched an enumerated optimum under the same policy with the correct exact wages, identity, edits and full coverage. The frozen protocol allowed up to two modeled days. All 24 independently generated small instances actually ran within one day. The historical 28-day case is separate. [Frozen protocol](frontier-protocol.md) · [Oracle and replay](../../examples/edelman_local_frontier.py)

| Additional wage allowance | Feasible cases with fewer edits | Median edits avoided | Median increase in paid wages |
| --- | ---: | ---: | ---: |
| 2% | 13 / 19 | 2 | $0.10 |
| 5% | 16 / 19 | 4 | $0.405 |
| 10% | 16 / 19 | 4 | $0.405 |

The per-case wages can include fractional cents because precise regular-rate work minutes are modeled before rounding to a display format. A low premium helped some small examples. Six feasible examples gained no stability at 2%, and three gained none at 10%. This corpus provides model verification and descriptive sensitivity, with no estimate of typical employer outcomes, realized payroll savings, adoption or customer service levels.

## Separate historical stress case

All outcomes below meet full required coverage, retain the same three exact protected commitments and include $8.50 confirmed cancellation pay. Two runs on the test Mac took 3.24 and 4.04 seconds. The final bounded cases took a median 63 ms.

| Scenario | Total modeled wages | Assignment edits | Fewer edits than least wages |
| --- | ---: | ---: | ---: |
| Least wages with edit tie-breaker | $2,832.04 | 330 | — |
| Fewest edits with at most 2% extra wages | $2,878.04 | 322 | 8 |
| Fewest edits with at most 5% extra wages | $2,970.04 | 306 | 24 |
| Fewest edits with at most 10% extra wages | $3,108.04 | 282 | 48 |
| Fewest edits under $4,897.84 | $4,868.92 | 2 | 328 |
| Least wages with at most two edits | $4,868.92 | 2 | 328 |

For this case, a 10% allowance bought only 48 fewer edits. The dramatic two-edit outcome still costs $2,036.88 more than the wage-first point. These are discrete tested points on one cost and disruption trade-off. Coverage is a hard modeled constraint and cannot stand in for realized wait time, abandonment or service quality. [Prior matched comparison](../edelman-research-and-impact/adaptive-scheduling.md) · [Separate service frontier research](../edelman-research-and-impact/service-frontier.md)

## Product and evidence

In the existing chat availability review, confirm the employee's change and any exact release with its stated cancellation pay. Open **Compare cost and assignment changes**, optionally enter an edit limit and select **Compare cost and edits**. A blank wage cap inherits the approved cap. An explicitly entered amount applies to this review only. The read-only endpoint derives the exact forecast, roster, coverage policy and commitments from the reviewed change and rechecks those records after the solve. It creates no proposals or release approvals. An approved schedule with authorized shortages is outside this comparison path. A shared 20-second solve deadline bounds the comparison, with model assembly potentially adding latency. Ordinary repair proposals keep their current approval flow. [Workspace API](../../backend/workforce_management.py) · [Conversation review](../../frontend/src/availability-review.tsx)

The synthetic studio integration test verified that the inherited $315 cap was below the $331.25 required cost after a confirmed release. A separately entered $331.25 comparison restored full coverage with two edits, exactly $11.25 cancellation pay and one unchanged protected assignment. The one-edit point was proved infeasible. The original workbook and current approval remained byte-for-byte unchanged. The API test verifies authorization and rejects unconfirmed changes and releases. A focused Chromium run passed the same comparison from chat and verified that it left the prior approval in place. The existing named-solver, budget and approval regression suite passed all 266 cases, and the final 33 frontier and capacity-evidence checks passed. [End-to-end API regression](../../tests/test_repair_frontier.py) · [Chromium workflow](../../frontend/e2e/autonomous.spec.ts)

Run the comparison with the same Python dependencies as the product.

```sh
python -m examples.edelman_local_frontier --out outputs/local-evidence/edelman-local-intelligence/frontier/frontier.json
python -m pytest -q tests/test_repair_frontier.py tests/test_named_schedule_repair.py tests/test_integrated_named_budget.py tests/test_workforce_changes.py
```

Raw per-case, historical and configuration receipts remain under `outputs/local-evidence/edelman-local-intelligence/frontier/`.
