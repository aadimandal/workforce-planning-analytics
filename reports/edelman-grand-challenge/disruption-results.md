# Wages, schedule changes and coverage on 108 multiday shocks

Under the same per-case hard caps, optimizing for stability after coverage bought a median 38 fewer assignment edits for $78.57 in added modeled wages. A 2% wage allowance bought 14 fewer edits for $11.20, and a 10% allowance bought 32 fewer for $46.10. The 91 paired schedules in each comparison had identical shortages. The median quantities summarize separate paired distributions across the synthetic cases. They should not be divided to infer a universal price per edit. [Frozen protocol](disruption-protocol.md) · [Runner](../../examples/edelman_grand_robust_disruption.py).

## Coverage and feasibility

Twelve distinct synthetic rosters cover 8–34 workers, one to three sites, two roles, and three to seven days. The nine shocks per roster include single and same-day multiple absences, higher demand, a closure, tighter budget, changed role eligibility, a contradictory protected shift, and joint events. Cases preserve original eligibility keys, mandatory coverage unless separately authorized to fall short, unchanged protected assignments, paid-hours limits and fixed confirmed cancellation pay. The hard cap is common across methods within a case.

| Policy | Valid schedules | Full coverage | Proven infeasible | Invalid unchanged plan or heuristic failure |
| --- | ---: | ---: | ---: | ---: |
| Unchanged schedule | 9 | 3 | — | 99 |
| Greedy retention and replacement | 83 | 71 | — | 25 |
| Exact minimum wages, edits breaking wage ties | 91 | 88 | 17 | 0 |
| Exact minimum edits at common cap | 91 | 88 | 17 | 0 |
| Exact minimum edits at each extra-wage cap | 91 | 88 | — | 0 |

The exact wage and disruption policies met full coverage in all 43 viable mandatory-coverage cases. They solved 48 of the 54 cases with authorized gaps, of which three had gaps totaling five worker-hours. The 17 infeasible cases include 12 explicit protected-shift contradictions. Four other cases involved a combined demand increase, absences and cap reduction, and one came from the cap-only scenario family. The original plan remains unchanged by the study, and the explicitly incompatible commitments stay in the test inputs.

Greedy is a useful baseline. Minimum disruption matched its wages and edits on the 71 paired outcomes with equal coverage. On 12 other paired cases, exact minimum disruption filled more coverage, with up to ten worker-hours recovered in one case. Exact planning also returned eight valid schedules where greedy failed. Valid static schedules had zero edits by definition. Only three reached the coverage level achieved by repair. These results distinguish the optional loss of coverage in a usable schedule from a solver conclusion that the constraints are infeasible.

## Wage–edit frontier at minimum shortage

Each wage allowance is calculated from the least paid wage at the original case cap, then clipped to that cap. Confirmed cancellation pay is included when determining both the wage floor and the permitted allowance. The model first minimizes shortage, then solves the requested wage and edit objectives in lexicographic order. The wage comparator already applies the exact edit tie-break, so any additional edit savings are beyond the best stability available at its price.

| Objective on the same 91 cases | Median fewer edits | Median additional pay | Cases with fewer edits | Largest additional pay |
| --- | ---: | ---: | ---: | ---: |
| Minimize edits at exact wage floor | 0 | $0.00 | 0 | $0.00 |
| Up to 2% extra wages | 14 | $11.20 | 87 | $30.06 |
| Up to 5% extra wages | 22 | $29.06 | 90 | $71.51 |
| Up to 10% extra wages | 32 | $46.10 | 91 | $145.79 |
| Minimize edits under original cap | 38 | $78.57 | 91 | $327.48 |

All of these optima are nondominated under their fixed service level and model, although some points coincide and the chosen cap levels cover only part of the exact frontier. The largest observed premium was an increase from $1,369.92 to $1,697.40 for a change from 131 edits to one. Separate independent CP-SAT minimum-wage schedules expose the value of the wage-optimal edit tie-break. On 34 of 74 exact wage-matched cases its alternative had more edits at equal wages and shortage, with a maximum of 38 avoidable edits. This comparison uses the independent solver’s chosen wage-optimal incumbent, whose ties have no disruption objective.

An at-most-five-edits policy was feasible in 30 of 43 eligible strict-coverage cases under their unchanged budget. In those 30, the paired additional wage median was $53.02, with a range of $7.41–$320.92. An at-least-ten-fewer-edits policy was feasible in 36 of the 40 eligible strict-coverage cases. Median extra wages were $5.38 and the observed range was $1.94–$12.12. The corresponding 13 and four infeasible edit-limit cases remain in the receipts. The reported premium applies only where the requested edit limit is achievable. Assignment edit uses exact worker, site, role and time, so a replacement can give both a removal and an addition.

## Independent checks and execution

An independently coded CP-SAT model used the same fixture data and case budgets. It matched 74 optimal wage-and-shortage solutions and all 17 infeasible conclusions, with 17 further wage checks stopping at feasible incumbents without a proof. Its separate edit-first model matched 90 optimal objective vectors and all 17 infeasible conclusions. One edit-first check exceeded its proof limit without an incumbent. No proved conclusions disagreed. The wage comparison verifies shortage and exact modeled pay. The production edit tie-break is checked through the wage-floor replay and schedule reconciliation. The wage-allowance and edit-limit points rely on production optimality proofs and direct checks of returned schedules. Independent schedule verification covers exact wages, eligibility, locks, availability and edit counts. The receipts contain returned assignments and phase statuses. Numeric bounds on the unresolved CP-SAT objectives are unavailable from this harness.

The three development rosters produced 27 checks per primary policy, with 21 matched optima and six matched infeasibility conclusions. The 108 held cases took 274.61 seconds on this arm64 Mac with Python 3.12.14, SciPy 1.18.1 and OR-Tools 9.14.6206. The longest production wage and disruption calls were 135 and 170 milliseconds, respectively, with up to 812 candidates. Median production wage and disruption times were 37.8 and 42.3 milliseconds. CP-SAT’s existing 12-second case limit governed the unresolved cases and most total runtime. These timings describe this host and these models. The optional system timing wrapper could report elapsed and CPU time but was denied its system diagnostic, so peak memory is unverified. The Python results file contains all 108 complete receipts. Its manifest SHA-256 is `fd14071ef16e12b5fa8f09d58166ca5daa2722030dc2058b9555fe2ffbe2b0bc`.

Each roster contributes nine correlated shocks. These are distinct synthetic inputs from the historical 110-case run, built from its fixture family, with shorter horizons than its largest cases. The tests hold shift lengths to one hour and assume the scenario is known at repair. They exclude actual employee preferences, multi-hour shift structures, empirical probabilities, realized wage savings and real service consequences. The [reserve staffing evidence](robust-results.md) separately enforces the information timing for uncertain commitments and late recourse. The [historical 60-worker case](../edelman-research-and-impact/adaptive-scheduling.md) separately shows a much larger stability premium.

```sh
python -m pip install 'ortools==9.14.6206'
export OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1
python -m examples.edelman_grand_robust_disruption --mode manifest --out outputs/local-evidence/edelman-grand-challenge/disruption/manifest.json
shasum -a 256 -c outputs/local-evidence/edelman-grand-challenge/disruption/freeze.sha256
python -m examples.edelman_grand_robust_disruption --mode development --out outputs/local-evidence/edelman-grand-challenge/disruption/development.json
python -m examples.edelman_grand_robust_disruption --mode held --out outputs/local-evidence/edelman-grand-challenge/disruption/held.json
```

The local evidence directory `outputs/local-evidence/edelman-grand-challenge/disruption/` contains both receipt sets, all fixture inputs, the freeze digests and the timing log.
