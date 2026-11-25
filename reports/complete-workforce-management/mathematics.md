# Named assignment, commitments and exact wage budgets

The named engine selects actual worker assignments from the approved role and location requirements. It reuses the established forecast-to-requirements compilation. Rates are employee-specific and scope is limited to the selected approved grid. An anonymous requirement or capacity result never supplies employee identities.

## Assignment model

For each eligible worker and candidate paid shift, the decision variable is binary. An editable candidate qualifies when its active coverage falls on contiguous open buckets for that role and location, its start and length satisfy business shift rules, its paid endpoints fit the worker's availability and individual shift length limits, and the worker meets the role's skill requirements. A paid-start clique prevents concurrent assignments, including overlap caused by paid preparation or cleanup at different locations. Touching paid endpoints are compatible. The worker's explicitly declared outside-plan minutes and minutes assigned inside the proposal share a hard weekly cap. Shifts crossing the local week boundary contribute their exact paid minutes to both weeks. An unknown carry-in is an input error. Ambiguous and skipped local clock times are excluded or rejected before assignment.

Ordinary coverage rows apply to active role, location and bucket. Fixed coverage rows can require continuous coverage over a whole window by an eligible role. Active staffing caps apply in both coverage policies. Required coverage sets all shortage variables to zero. When the manager explicitly authorizes shortages, the first solve minimizes the weighted shortage sum. The second solve minimizes paid wages at the verified first-stage optimum. Weights express operational priorities and are distinct from dollar costs. Physical uncovered worker-intervals are reported separately. The model does not use queue delays or throughput as objective coefficients.

The experimental expert API can additionally accept an explicit employee daily paid-minute cap. The caller declares the outside-plan paid minutes, including zero, for each local date touched by a candidate's paid interval. Declared daily outside minutes cannot exceed the containing weekly total. Paid minutes crossing local midnight count on both dates. The daily and weekly bounds apply simultaneously. A missing daily ledger is rejected, and newly incompatible protected paid obligations report a conflict. The manager roster import and chat do not accept this policy yet.

## Exact protected commitments

An approved assignment fixes its worker ID, location, role, original active interval, exact paid interval and original hourly rate. It enters the integer model as a fixed-one choice. Later rate changes only affect newly chosen assignments. Preparation and cleanup minima may be lowered without removing already approved paid time. Previously committed paid time that fails a newly required minimum is a conflict. Protected active intervals may cross midnight when every bucket is open in the current grid and the exact paid interval meets the current hard rules. Newly generated candidates still use the established within-operating-date active grid.

Material conflicts are returned in a typed result with the affected worker ID, role, location, and active and paid endpoints. Causes include removal from the roster, changed eligibility or required skills, insufficient availability, incompatible paid-time rules, missing open buckets, overlapping paid commitments, reduced role cap and exceeded weekly paid minutes. The solver never clears the commitment to obtain a feasible alternative. Approval identity and source run belong to the persistently reviewed artifact and its lineage. The mathematical input is the exact assignment payload from that evidence.

## Integrated hard budget

For candidate \(j\), let \(x_j\) be its binary assignment, \(r_j\) its hourly wage in integer USD cents, and \(m_j\) its paid whole minutes. For manager cap \(B\) in USD cents the row is

```text
sum(r_j × m_j × x_j) ≤ 60 × B
```

Both objective passes use this shared row across all selected roles and locations. Exact protected cost remains in the same sum. Outside-plan hours consume the worker's time limits. Their cost is outside the schedule proposal's direct-wage budget. The optimizer and reconciliation represent money in sixtieths of a cent and convert to decimal USD for presentation. A cap stays in cents and applies to the aggregate before display rounding. The paid cost of a $18.75 hourly half-hour is $9.375, which exceeds a $9.37 cap and first fits at $9.38.

The optimizer returns a cap infeasibility when the model proves it. It performs a separate uncapped wage minimization with identical hard requirements under the same solve deadline. Only a proved, reconciled optimum supplies a minimum feasible whole-cent budget, rounded up from exact units. A workforce-infeasible uncapped model has no budget recommendation. A timed-out uncapped probe leaves the minimum unknown. If committed wages alone exceed the cap, that sum independently proves a violation. Two concurrent roles at different sites required exactly 118,141 cent-minutes, equivalent to $19.6901667. The strict plan failed a $19.69 cap and fit $19.70. At $19.69 with shortages authorized, the optimum cost 58,900 cent-minutes and left one gap.

## Independent verification

The test oracle builds its own attendance choices from synthetic availability inputs. It enumerates subsets, occupies individual paid minutes for each worker and recomputes caps, weekly and daily allocation, coverage and wage sums independently. Its exact weighted objective uses rational arithmetic. The suite covers 56 fixed seeds starting at 3371, including a second family deliberately constructible before imposing the cap and 12 seeds with explicit daily limits. Each seed is evaluated under mandatory and explicitly relaxed coverage.

| Coverage policy | Comparisons | Optima agreed | Infeasible agreed |
| --- | ---: | ---: | ---: |
| Required | 56 | 9 | 47 |
| Authorized shortage | 56 | 39 | 17 |
| Total | 112 | 48 | 64 |

Fifteen cap-infeasible instances also had independently verified minima after removing the cap. The selected assignments matched one of the actual minimizing subsets and satisfied the exact locked placements. The replay's model calls took 8.6 ms median and 22.4 ms maximum on macOS arm64 with Python 3.12.14 and SciPy 1.18.1. These timings describe the small oracle cases. The targeted gate passed 187 tests, including 55 inherited named checks and the new cap, conflict, exact-boundary, invalid-input and time-limit tests. A real expert preview changed from zero paid hours under a 179-minute limit to two paid hours under a 180-minute limit, with 60 outside-plan minutes in its ledger. The prior anonymous and budget oracles are separate gates.

```sh
python -m pytest -q tests/test_integrated_named_budget.py tests/test_named_scheduling.py tests/test_named_scheduling_api.py
```

The local evidence archive contains `named-gate.log`, `independent-oracle.json` and `replay_integrated_oracle.py`. The engine is bounded to 31 calendar dates, 80 workers and 12,000 worker-shift choices. Job timeouts produce no incumbent or proof of feasibility. Rest, travel time, break scheduling, overtime premiums, preferences, fairness and a schedule-disruption objective require separately approved inputs and verified formulations. [Named solver](../../src/planning_engine/named.py) · [Independent oracle](../../tests/test_integrated_named_budget.py)
