# Continuity and core staffing

Each applicable role has a core minimum. The compiler computes a requirement for every destination bucket. With a core of one and a ratio of one worker per four participants, eight participants require two workers under `max_with_core` or three under `core_plus_variable`.

| Policy | Solver treatment |
| --- | --- |
| `flexible` | Core and variable coverage may be supplied by different shifts during the period. |
| `core_full_period` | A separate fixed coverage row accepts only shifts spanning the entire period. Extra shifts may cover peaks. |
| `everyone_full_period` | Every candidate for the role must span the entire period. The configured continuous core minimum also applies. |

For each bucket, take the greatest of the core and applicable `max_with_core` headcounts, then add each incremental requirement. A dedicated rule adds demand to its specialist role. Validation rejects mixing dedicated and ordinary workload rules on the same role. Shared fixed windows name eligible roles explicitly. These are overlapping presence minima and may use staff already covering their own role. They do not model separate productive tasks.

The original optimizer enumerates legal coverage starts and lengths. It adds the pre- and post-shift buffers to paid time before checking length bounds. Each operating period is solved separately. Shifts cannot bridge periods, even adjacent periods. Buffers remain paid time and create no further coverage. V1 has no paid-through-gap policy or named-worker continuity.

## Objective and results

Stage one minimizes the sum of role-bucket shortages times role weights, one unit per missing fixed-window slot per applicable bucket, and one unit per missing continuous core slot **once per period**. A missing core slot and an uncovered bucket are distinct shortfalls. Stage two minimizes paid labor cost subject to the stage-one optimum. Headcount caps remain hard constraints. Full-period candidate restrictions are hard. A missing continuous core minimum is a reported soft shortage.

A handoff might cover every bucket and still leave one continuous slot missing. The result then has status `shortage`, the affected continuity record and a `full_period_shortfall` warning. A zero role cap can legitimately yield an empty shift list, positive shortage and zero cost. Comparing continuity policies reuses the same forecast quantities and shift constraints and runs the optimizer for each alternative.
