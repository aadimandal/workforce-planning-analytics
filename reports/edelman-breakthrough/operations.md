# Budget-constrained adaptive operations

The fresh synthetic studies test which repair decisions preserve service and employee commitments under a hard payroll ceiling. They separate the price of a more stable roster from the effects of spending more to reduce risk. Neither experiment estimates realized payroll savings or employee welfare. [Frozen protocol](operations-protocol.md)

## Formulation and independent verification

A binary decision selects each feasible worker, site, role and paid interval. The coverage count and authorized shortage equal demand in every service cell. If coverage is mandatory, shortage is fixed at zero. Candidate selection honors exact qualification and availability, an employee's overlapping assignments and paid-hour limits. Each protected assignment fixes its original decision to one. The paid-time ledger multiplies minutes by the applicable integer hourly cents, then adds outstanding cancellation compensation. It constrains total modeled pay to the existing cap.

For a prior roster `P` and a new roster `X`, exact assignment edits equal the cardinality of their symmetric difference `|P △ X|`. Its linear form starts at `|P|`, adds one for each selected assignment absent from `P`, and subtracts one for each retained assignment. An affected employee is a separate indicator that activates when any of that employee's exact assignments changes. This can prefer concentrating repairs among fewer employees, even when the assignment count changes more. The research comparison records both effects and uses no assumed dollar value for either. Additions, removals, same-cell replacements, same-start role and site changes, and absolute changes to assigned worker-day hours are reported separately. Those categories overlap.

The production named MILP provides stable minimum wages and minimum edits. Each objective first attains the best feasible coverage. Stable minimum wages then minimize total paid cents and minimize edits among tied wage optima. Minimum edits reverses the last two stages. A CP-SAT model implemented against the same physical case enumerates independent assignment choices and verifies both objective triples. A second formulation minimizes affected employees before edits and wages within the same 2% ceiling. The 95% retention quote constrains actual retained assignments, which differs from limiting the symmetric difference. Whenever the solver proves an optimum, an independent assignment verifier checks qualifications, dates, commitments, exact pay, hours and full or permitted coverage from the returned schedule.

Severe sampling and information are separate from the multi-day shock analysis. In the staged model, the advance assignment vector is shared across every prior scenario consistent with the same available information. Late recourse observes the attendance and demand that actually occur. It can add eligible reserves while preserving every committed advance assignment. Minimax and CVaR optimize the prior modeled loss before the decision time. The portfolio of information-conditioned decisions uses a finite Pareto recursion over weighted pay and deficit to allocate a fixed common prior wage allowance across observation strata.

## Fresh 180-shock repair comparison

The comparison includes ten disruptions for each of 18 synthetic rosters with 8–24 workers. Retaining the original roster without repairs was feasible on 18 of 180 events and fully covered six. Greedy replacement returned 136 verified feasible choices and failed on 44. Of the 136, 25 covered less than the stable least-wage schedule. Both production exact policies solved 156 cases, covered 154 in full, and proved 24 infeasible. Under the same original case restrictions, the typical production solve elapsed 36 ms for stable wages, 34 ms for minimum edits, and 41 ms for the 2% edit-first policy. These timings describe the tested local environment.

| Option | Same-coverage pairs with stable least wages | Median fewer edits | Median fewer affected workers | Median extra wages |
| --- | ---: | ---: | ---: | ---: |
| Unchanged, when legal and coverage matched | 6 | 26 | 12.5 | $77.76 |
| Greedy, when legal and coverage matched | 111 | 50 | 12 | $193.81 |
| Edit-first under the entire authorized cap | 156 | 44 | 10 | $151.97 |
| Edit-first with up to 2% more wages | 156 | 12 | 1 | $11.90 |
| Worker-first with up to 2% more wages | 81 | 6 | 2 | $6.06 |
| Least wages at ten fewer edits | 143 | 10 | 1 | $9.02 |
| Least wages retaining at least 95% of approved assignments | 51 | 56 | 13 | $213.00 |

The 2% edit-first allowance reduced edits in 148/156 and tied in eight. **71/156** avoided at least ten edits for at most $25. The paired whole-roster 95% descriptive intervals for the medians were 8–20 fewer edits and $5.57–$18.48 extra modeled wages. Relative extra pay was a median 1.71%. Among cases with fewer edits, the median of the individual extra-cost-to-edits-avoided ratios was $0.91. The option saved a median six edits for $5.28 in rosters of 8–14, 12 for $11.83 in rosters of 15–19, and 22 for $21.13 in rosters of 20–24. These strata also differ in cap, time horizon and sites.

The explicit ten-edit request was applicable in 149 of the 156 solvable cases. It priced 143 exact alternatives, proved four targets infeasible, and left two unresolved. **132/143** exact target quotes cost at most $25 more. The feasible price range was $1.43–$54.60. The explicit 95% retention target proved infeasible in 105/156 cases even though a plan of equal coverage was feasible. Preserve the original authorization and show the quoted price, the infeasible target, or the unresolved solve status.

Under the same 2% cap and equal coverage, the worker and edit objectives were both exact in 81 cases. Worker-first affected fewer people in 63. In 40, it did so while making more assignment edits. Median extra pay relative to edit-first was $0.32 and the median number of affected employees fell by one. In case `213-absence`, edit-first changed 76 assignments affecting 21 workers for $1,380.07. Worker-first changed 80 assignments affecting 17 workers for $1,379.38, with full coverage in both. Choosing fewer affected people can shift disruption onto a smaller group. The 75 unverified worker-first calls include 34 feasible incumbents and 41 runs without an incumbent under the four-second independent limit. The policy remains research-only.

Independent CP-SAT checking agreed with production stable wages on 114 optima and 24 infeasible cases, with 42 unresolved. It agreed with minimum edits on 145 optima and 22 infeasible cases, with 13 unresolved. There were zero disagreements among completed proofs. The workload includes 18 protected-unavailable infeasibilities and three exact cap-increase witnesses requiring $4.35–$9.48. The other three infeasible cases lacked a single verified diagnostic under the prescribed screen. Managers can choose stable least wages as a coverage and spend anchor. A quantified edit or retention target gives a concrete offer. Greedy is a fast initial option when both legality and service are independently verified. The harder worker-level objective requires proof before relying on its optimality.

## Complete small-instance frontier and conflict certificates

On **18 small fixtures**, independent enumeration checked all **6,240** candidate assignment subsets against the raw constraints. It found 204 feasible schedules, and verified **54** least-wage, least-edits and least-affected-employee objectives against CP-SAT. It also checked **246** bounded optimizer calls spanning every integer shortage and edit bound for these fixtures and recovered all **41** nondominated shortage–wage–edit points. This is an exhaustive statement about these finite fixtures. A single edit-allowance sweep during development was insufficient because cheap, higher-shortage points were excluded by lexicographic shortage minimization. The held protocol uses both epsilon bounds. [Repair runner](../../examples/edelman_breakthrough_repair.py)

A separate six-case exhaustive proof establishes inclusion-minimal constraint groups by finding a feasible witness for each group dropped from an otherwise infeasible core. It also checks a single-group hypothetical against every other original constraint. The groups include protected assignment versus actual absence, required coverage versus qualification or availability, simultaneous coverage with only one eligible employee, paid-hour limits and cancellation-inclusive wages. The wage example proves exactly $31.00 is required when a $23.00 assignment and an $8.00 cancellation obligation share a $30.99 cap. Allowing one simultaneous conflict is only a diagnostic witness. The protocol never proposes authorizing an impossible assignment. The finite checks establish inclusion-minimality for these witness cores. They do not establish minimum cardinality or complete diagnosis for larger cases. [Conflict runner](../../examples/edelman_breakthrough_repair_conflicts.py)

## Uncertainty and comparison at realized spend

All 192 events across 24 new fictional rosters were scored. A severe event has at least three uncovered worker-hours above the mandatory planning floor. Each policy sees the same prior information unless an early signal is explicitly being evaluated. All options obey the same case wage caps. Realized modeled wages remain separate from those caps.

| Advance planning and response | Severe events / 192 | Mean shortage h | p90 h | Worst-decile mean h | Maximum h | Mean modeled wages | Full coverage |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Seasonal, without repair | 63 | 1.979 | 4 | 4.55 | 5 | $42.79 | 15 |
| Seasonal, greedy replacement | 18 | .875 | 2 | 3.30 | 5 | $66.50 | 98 |
| Seasonal, exact repair | 18 | .875 | 2 | 3.30 | 5 | $66.44 | 98 |
| Most-likely forecast, exact repair | 14 | .854 | 2 | 3.00 | 4 | $68.94 | 101 |
| Marginal Q80 staffing, exact repair | 18 | .818 | 2 | 3.15 | 4 | $76.72 | 102 |
| Expected, minimax or CVaR80, exact repair | 11 | .703 | 2 | 2.75 | 4 | $75.27 | 110 |
| Expected or severe-first, prior spending matched | 15 | .828 | 2 | 3.05 | 4 | $68.62 | 101 |
| Earlier demand mode, prior spending matched | 15 | .698 | 2 | 3.00 | 4 | $67.07 | 118 |
| Earlier absence mode, prior spending matched | 16 | .823 | 2 | 3.10 | 4 | $68.25 | 102 |
| Earlier demand and absence modes, prior spending matched | 14 | .672 | 2 | 2.90 | 4 | $67.52 | 120 |
| Perfect hindsight under the common cap | 11 | .578 | 2 | 2.75 | 4 | $68.81 | 132 |

The unrestricted expected plan and both robust objectives selected identical decisions. Relative to forecast and exact repair, shortage decreased in 36 events and increased in eight, with 148 ties. The plan cost $6.33 more on average. A paired whole-roster bootstrap interval for added modeled wage is $3.20–$9.62. With actual spending within $2 in 88 paired events, the two methods each had seven severe outcomes.

The spending-matched expected and severe-first methods selected identical decisions. Their prior mean wages were $64.79, against $65.78 for forecast plus repair and a permitted prior ceiling of $66.78. Mean holdout wages were $68.62 for the matched policy and $68.94 for forecast. The mean shortage improvement was .026 worker-hours, with a paired descriptive 95% interval from −.078 to +.021 hours for candidate minus forecast. There was one more severe event. Across the 140 cases with actual absolute wage differences within $2, both methods had 12 severe events. The extra comparison is conditioned on realized wages from both policies. These results reject severe-tail superiority at comparable modeled expenditure in this design. Neither expanding the risk objective beyond expected shortages nor using marginal quantile staffing reduced the tail.

The 11 severe events under expected, minimax and CVaR planning are the same 11 events that even perfect hindsight cannot avoid at the existing case caps. A separate exact enumeration lifted one constraint at a time for these events. Increasing only the cap made fewer than three uncovered hours feasible in all 11. The exact extra modeled ceiling needed under hindsight ranged from $4.25 to $38.75, with a median of $16.75. The remaining severe events are therefore a spending boundary in this fixture. The hindsight threshold prices a candidate staffing policy if the entire event is known before commitments.

Under the shared prior wage constraint, anticipated loss declines from .443 worker-hours without early information to .323 with the demand mode, .394 with attendance mode, and .305 with both. On the holdout, earlier demand helped 24 events and hurt three compared with the no-information method. The paired mean shortage interval was −.221 to −.052 hours, and the modeled payroll interval was −$3.04 to −$0.02. Severe count stayed at 15. Revealing both improved 29 events and worsened two, and lowered the severe count by one. The demand mode is separately generated information available before commitment. It does not include later exceptional demand or absence shocks. Hindsight sees all of them and is a cap-constrained mathematical bound rather than an attainable or spending-matched policy. The manager-facing implication is to test timely booking updates before paying for another risk objective or treating earlier absence alerts as equally valuable.

The staged experiment matched **48** independent advance MILP checks and **192** production recourse audits, including exact paid wages, justified shortages and retained advance assignments. No reserve-count tie differences were seen. The recorded robustness receipts repeated byte-for-byte after excluding timings. [Staged research runner](../../examples/edelman_breakthrough_repair_robust.py)

## Reproduce with the local numerical runtime

The evidence directory is `outputs/local-evidence/edelman-breakthrough/operations/`. It contains the frozen protocol and source hashes, complete synthetic manifests, all paired outcomes and assignment receipts, proof status and bounds, the conflict witnesses, the hindsight cap diagnostic, and repeated robustness and exhaustive receipts. A separate check reconciled the hard caps, cancellation amounts, coverage policy and edit counts in 933 experimental schedule receipts, including feasible incumbents. The code uses local Python, SciPy and the existing optional OR-Tools installation only.

```sh
export OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1
dir=outputs/local-evidence/edelman-breakthrough/operations
python -m examples.edelman_breakthrough_repair --mode manifest --out "$dir/repair-manifest.json"
python -m examples.edelman_breakthrough_repair --mode exhaustive --out "$dir/repair-exhaustive.json"
python -m examples.edelman_breakthrough_repair --mode held --out "$dir/repair-held.json"
python -m examples.edelman_breakthrough_repair_robust --mode held --out "$dir/robust-held.json"
python -m examples.edelman_breakthrough_repair_conflicts --out "$dir/conflict-witnesses.json"
python -m examples.edelman_breakthrough_repair_tail_diagnostics \
  --receipt "$dir/robust-held.json" --out "$dir/robust-tail-diagnostics.json"
```

The held cohort digest is `66c4dfaf749b0404f837195a0bcefec9d04c972cfd3085cd132c346e9851c69f` for the repair manifest and `63050c1783992c25bd7cc4e9346beea66cb87af93e314cba4378bcdef0411f6e` for the staged manifest. The common protocol SHA-256 is `3ded2fba67d92239933584c0146039ab5bd635b1e161205f9fe056064de518b2`.
