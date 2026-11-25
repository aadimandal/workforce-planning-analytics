# Named roster infeasibility evidence

The existing solver first distinguishes proven infeasibility, budget infeasibility, protected-commitment conflicts, assignment-edit infeasibility, and time limits. The new evidence path runs on proven strict-coverage workforce infeasibility. It does not change the mathematical problem.

## What the evidence proves

| Check | Necessary bound | What a manager can review |
| --- | --- | --- |
| Role or fixed coverage exceeds capacity | The number of distinct employees with an individually viable candidate is an upper bound. The applicable role cap or sum of eligible role caps can tighten it. | Verify the approved role or fixed floor and whether sufficient eligible employees are available for the paid interval. A shortfall is a lower bound on the extra usable staffing required. |
| Skill and eligibility shortage | Count only the stable worker IDs with the site-role eligibility and all role skills enforced in the solver. | Check the qualification record or supply additional approved workers. A missing qualification cannot be substituted by a model. |
| Availability, shift or rest shortage | Candidate enumeration requires a paid window that respects availability, active operating scope, shift limits and reviewed outside-plan rest. | Review the paid buffers, availability and approved rest evidence. Opening a review leaves the solver inputs unchanged. |
| Paid-time or protected capacity | A candidate is removed from the diagnostic upper bound whenever it alone conflicts with a confirmed paid interval, remaining weekly or daily hours or protected rest. | Inspect the exact paid limits and preserved commitments. Protected changes retain the release and cancellation-pay path. |
| Simultaneous roles or sites | Maximum bipartite matching supplies a bound for the interval. Each worker has at most one slot. The shortcut applies when the number of workers already bounds the requirement. | A cross-location shortage can exist even if the company-wide worker count looks sufficient. Review where an additional eligible worker could cover the shortfall. |

Working-time declarations that already exceed a hard limit report exact minutes, worker ID and workweek or day. A proven minimum-wage shortfall remains a separate amount. The app never adds staff, changes availability, releases a commitment, raises a cap or authorizes uncovered service automatically.

A passing local bound does not prove the joint schedule feasible. A solver-proved conflict may still require diagnosis across multiple intervals, working weeks or exact positions. The UI explicitly shows when local bounds could not isolate the conflict. The interval shortfalls are not additive. The result neither identifies an IIS nor proves the existence, price or minimality of a complete capacity repair.

## Verified examples

Eight tests cover a skill shortage, a paid availability window, weekly and daily time limits, an already-exceeded ledger, a role cap under fixed coverage, cross-location matching including a conflicting subset, and a proven joint infeasibility without a local witness. One example needs three simultaneous role slots. Three workers are present but two can only work the same site. The maximum matching proves at most two assignments. In the separate two-site case, adding the missing approved worker restores full coverage. In the separate weekly test, each interval has a viable shift on its own, while the combined hours exceed the ledger.

Existing protected-commitment and exact-pay tests cover authorization and locked wage reconciliation. The comparison API provides the supported minimum-wage and edit-limit alternatives under fixed required coverage and exact commitments. [Cost and disruption results](frontier-results.md) · [Capacity proof implementation](../../src/planning_engine/feasibility.py) · [Independent examples](../../tests/test_named_capacity_evidence.py)
