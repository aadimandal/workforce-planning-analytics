# Protected rolling optimization

The role-capacity rolling engine revises a frozen forecast on whole local operating dates. It keeps each approved shift's active and paid bounds, role, site, headcount, booked rate and cost. It solves the editable dates against updated demand. The revised run can report shortages on a protected date, including shortages caused by newly raised fixed coverage floors.

## Formulation and scope

For every editable candidate shift \(j\), \(x_j\) is an integer worker count. The unchanged protected rows contribute \(\bar x_j\). For a role/site/bucket \((r,l,t)\), let \(a_{rltj}\) indicate that the shift covers the active interval. The resulting available capacity is

\[
y_{rlt} = \sum_{j \in P} a_{rltj}\bar x_j + \sum_{j \in E} a_{rltj}x_j .
\]

The sets \(P\) and \(E\) are separated by the shift's active operating date. Paid preparation and cleanup may cross midnight. Both paid endpoints and the entire booked charge belong to the shift's operating date. Fixed shared-window floors count only shifts that cover the full interval in an eligible role. Physical worker-interval shortages reconcile shared floors and ordinary requirements through the existing shortage ledger.

The solve respects the existing per-role upper bounds. Calendar or shift-rule changes that invalidate a protected date block the proposal. The engine identifies the affected location or role. Full-coverage mode requires that all ordinary and fixed floors hold, including floors on protected dates. An incompatible protected floor returns the independently recomputed worker-interval gap and an infeasible status. Explicit soft coverage authorizes reporting protected and editable shortages while preserving the existing shifts.

For the editable horizon, the base MILP minimizes authorized weighted shortages and then minimizes modeled wages among the shortage optima. A hard budget also includes the exact paid wage already booked on the protected dates. A manager may select **prefer existing**. The previous editable pattern is reused only when it is feasible and achieves the same shortage objective and exact wage total as the proven optimum. This comparison is a tie check across two schedules. General minimum disruption across all optimal schedules requires another optimization stage.

The supported bounds are a reviewed calendar, one to 366 forecast dates, a contiguous protection prefix inside the parent horizon and the same location scope, role catalog, bucket width, and USD wage accounting. The comparison assigns full shift wages to matching operating dates, locations and roles. It counts demand and coverage differences on the common location and time buckets. Calendar-only buckets, appended wages, out-of-scope later dates and elapsed dates are reported separately. The original and immediate-parent comparisons can be independently opened from their saved runs. This solver schedules anonymous capacity. Sub-day locks, named availability, overtime, active overnight operation and automatic review execution require separate support.

## Independently checkable cases

The focused rolling math suite passed **16 tests** in **1.45 seconds** on the local Mac Python environment. In the two-location example, North and South each started with one worker on each of two one-hour days. The updated forecast requires two extra North workers on the first day, one extra on the second day, and four workers across both sites on a newly appended day. At $10 per worker-hour the plan retains the two protected shifts and reports four protected worker-interval shortages. Matched modeled wages increase from $40 to $50. Appended wages are $40, for $90 in total and nine paid worker-hours. The original shifts and forecasts are unchanged.

Other tests independently verify:

- A fully locked midnight opening keeps both paid buffers and the original $20 wage after the configured editable rate rises.
- A rise in a fixed coverage floor and ordinary demand on the same protected buckets creates two ordinary and two fixed shortage counts with only two physical missing worker-intervals.
- Editable closure, reduced availability caps, missing forecast buckets, protected calendar changes, and conflicting paid-width edits produce the scoped reconciliation or blocker.
- Consecutive revisions report distinct date intersections with the immediate parent and the original plan.
- A previous editable pattern with a zero-weight gap cannot bypass full coverage at the same wage.
- A booked half-hour at $19.25/hour costs exactly $9.625. A $9.62 cap is infeasible. A $9.63 cap is feasible with explicitly authorized shortages in the editable period. The strict infeasibility case also verifies a $20 minimum covering both a protected and an editable date.

## Matched static and rolling stress tests

Six illustrative industry cases compare a static policy that keeps the initial forecast schedule with a protected rolling policy using a later demand signal. Both are scored by the same realized half-hours, ratios, wage rates and caps. All cases have two open 30-minute intervals per day and one role. The evaluator recomputes active coverage from shift endpoints and wages from paid seconds. With one allowable one-hour shift shape per site and date, it also checks the exact expected headcounts and costs independently of the MILP. Observed results are separately authored synthetic demand sequences. These are scenario tests of decisions under updated information.

| Case | Matched days | Protected days | Static wages / shortage | Rolling wages / shortage | Appended wages |
| --- | ---: | ---: | ---: | ---: | ---: |
| Coffee shop | 3 | 1 | $76 / 6 | $95 / 4 | $19 |
| Restaurant | 3 | 1 | $132 / 0 | $88 / 4 | $0 |
| Retail | 3 | 1 | $57 / 0 | $95 / 0 | $0 |
| Warehouse | 28 | 7 | $1,344 / 14 | $1,512 / 0 | $144 |
| Call center | 4 | 2 | $161 / 4 | $207 / 0 | $0 |
| Appointment-based | 3 | 0 | $196 / 0 | $168 / 0 | $0 |

Shortages in the table are realized worker-intervals. The retail revision spends $38 more for the same realized coverage after an upward demand update proves unnecessary. The downward restaurant revision cuts the matched modeled wage bill by $44 while creating four shortages. The warehouse example eliminates 14 shortages at $168 more in matched wages. These results demonstrate different trade-offs, including a dominated cost outcome. They describe the stated anonymous roles and do not estimate queues, order backlog, individual availability, actual payroll or business savings.

The initial solves took 0.016 to 0.055 seconds, and rolling solves plus reconciliation took 0.047 to 0.117 seconds on the Mac with a single numerical worker. Timing excludes model inference, API jobs, SQLite and workbook writes. Longer or denser cases need measurement.

## Reproduce

From the repository root with the local requirements installed:

~~~sh
python -m pytest -q tests/test_rolling_math.py
python -m examples.benchmark_rolling_revisions --out /tmp/rolling-revisions.json
~~~

[Rolling engine](../../src/planning_engine/rolling.py) · [Focused mathematical tests](../../tests/test_rolling_math.py) · [Six synthetic cases](../../examples/benchmark_rolling_revisions.py)
