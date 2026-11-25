# Budget-constrained adaptive scheduling and independent verification

## Historical scale result and new cap sensitivity

The published synthetic 60-employee, three-site, 28-day scenario reproduced exactly. The policies had the same dates, employees, roles, active periods, unavailable assignment, protected commitments and $4,897.84 ceiling. Three protected shifts remained exact. All 168 one-hour shifts remained filled. In both cases $8.50 of confirmed cancellation pay counted against the ceiling. Wage-first spent $2,832.04 and changed 330 assignments, retaining three. Minimum disruption spent $4,868.92 and changed two assignments, retaining 167. The $2,036.88 premium bought 328 fewer edits on this particular fixture. Wage-first and retention-oriented objectives use identical matching keys and count each removal and addition separately.

The same minimum-disruption engine now gives the following cost and stability points.

| Hard cap | Minimum-disruption solve | Verified total modeled pay | Exact edits | Uncovered worker intervals |
| --- | --- | ---: | ---: | ---: |
| $2,832.03 | Infeasible | — | — | — |
| $2,832.04 | Optimal | $2,832.04 | 330 | 0 |
| $3,000.00 | Optimal | $2,993.04 | 302 | 0 |
| $3,500.00 | Optimal | $3,495.13 | 216 | 0 |
| $4,000.00 | Optimal | $3,987.33 | 136 | 0 |
| $4,500.00 | Optimal | $4,495.63 | 58 | 0 |
| $4,897.84 | Optimal | $4,868.92 | 2 | 0 |

One cent below the threshold, the solver proved the minimum required budget was $2,832.04. Keeping a schedule close to the approved plan may cost substantial wages. The original published fixture deliberately favored more expensive workers. Its 330-to-two contrast is a mechanism demonstration. [Prior fixture and paired replay](../../examples/benchmark_named_repair.py) · [Cap protocol](repair-cap-frontier-protocol.md) · [Cap replay](../../examples/edelman_research_cap_frontier.py)

## Independent exhaustive oracle

The existing independent enumeration replay verified 120 small cases using named candidate eligibility and exact paid minutes calculated separately from the model. It obtained 58 optimal cases, 62 infeasible cases, and 51 proved uncapped minima. This includes 96 ordinary repair or wage-first cases and 24 expanded rest-evidence cases. None of these is a business payroll audit. [Exhaustive oracle source](../../tests/test_named_schedule_repair.py)

## New frozen comparison of 110 disruption scenarios

The complete design covers ten generated prior-workforce variants and 11 disruptions each. The variants span eight to 60 workers, one to three sites, seven to 28 days, one or two daily time periods, and a mix of mandatory and explicitly relaxable coverage. Staff availability, overlapping paid intervals, daily and weekly work limits, protected assignments and the hard wage budget remain binding in every policy. Separate logic verified every returned schedule without the product's candidate builder. [Frozen design and acceptance criteria](adaptive-protocol.md) · [Reproducible comparison](../../examples/edelman_research_adaptive.py)

| Policy | Feasible, independently checked | Fully covered | Proven infeasible | Unverified optimum or heuristic failure | Median wall time |
| --- | ---: | ---: | ---: | ---: | ---: |
| Workforce AI wage-first | 93 / 110 | 87 | 17 | 0 | 67.6 ms |
| Workforce AI minimum disruption | 93 / 110 | 87 | 17 | 0 | 83.0 ms |
| Retention-first greedy | 81 / 110 | 61 | — | 29 heuristic failures | 1.2 ms |
| Independent CP-SAT wage-first | 93 / 110 | 86 | 17 | 13 proof limits | 146.6 ms |
| Independent CP-SAT minimum disruption | 93 / 110 | 86 | 17 | 2 proof limits | 44.3 ms |

Feasible counts for CP-SAT include independently validated incumbents from runs without optimality proof. Direct objective or infeasibility agreement held in all 97 wage-first cases and all 108 disruption cases where both formulations proved a conclusion. The outstanding 13 and two exact cross-checks were unresolved at the prescribed 12-second solver limit. The product proved all cases, including when it returned a more complete feasible schedule than a CP-SAT incumbent. The timing column measures the paths actually exercised on one Mac and includes method-specific preparation inside the timed call.

The two product objectives had identical shortages on every one of the 93 paired schedules. Minimum disruption reduced exact additions and removals in all 93. The paired median was 130 fewer edits, with a descriptive interquartile range of 52 to 276 fewer. Its median absolute edit count was two versus 136 for wage-first. The paired median cost increase was $232.28, with a descriptive interquartile range of $99.31 to $535.85. The wage premium ranged from $2.77 to $1,135.93 and was positive in all 93. Each comparison shares the same case-specific hard cap.

Of the 55 mandatory-coverage cases, the exact policies solved 43 and proved 12 infeasible. Of the 55 cases authorizing shortages, they solved 50 with 44 full-coverage schedules. The five remaining cases in the authorized-shortage arm involved a protected employee becoming unavailable and could not be corrected under the unchanged locks. The output preserved these contradictions. Across the two arms, the wage and repair solutions each had eight total authorized uncovered worker-hours in the 93 solved cases.

Greedy is a serious baseline for straightforward repair. It returned verified schedules in 81 cases. In 67 of those, its coverage and edit count tied minimum disruption. In the remaining 14, greedy made fewer edits but left more uncovered worker-hours. Minimum disruption recovered up to 49 additional worker-hours in a single matched case. Minimum disruption produced valid schedules for 12 of the 29 cases where greedy failed. The other 17 were proven infeasible. This shows where optimization helped over this particular heuristic and where a cheap replacement workflow sufficed.

## Interpretation and red-team review

- The 110 shocks reuse ten base configurations. The paired distribution characterizes this test corpus. It does not establish an improvement rate across real businesses.
- Wage-first can choose any one of several equally cheap schedules. This comparison scores its actual output. It supplies no estimate of a business that already prioritizes the stability of wage-optimal schedules. Add wage-first with a disruption tie-breaker as a separately frozen comparator before broad claims.
- The candidate grid uses short fixed shifts, simplified roles and no overtime, variable breaks, travel or calibrated future demand. Shortage is counted in clearly authorized scenarios and never interpreted as service performance. The absolute edit and wage differences are sensitive to how the synthetic prior plans were constructed.
- The Hamming-distance objective can accept more edits than greedy because it prioritizes coverage first. Real preference and cost weights for undesirable disruption have yet to be measured.
- Robust rescheduling still needs defensible uncertainty inputs. These stress scenarios do not estimate shock probabilities or show a benefit from an untested reserve policy.

Receipts are under `outputs/local-evidence/edelman-research-and-impact/adaptive/` in `repair-scale-replay.json`, `cap-frontier.json`, `exhaustive-oracle-replay.json`, `adaptive-cases.jsonl`, `adaptive-summary.json` and the frozen protocol hashes. Reproduce the official app and exhaustive oracle paths using the existing environment. Install the independent comparator in an isolated benchmark environment. It is optional for normal application startup.

```sh
python -m pip install 'ortools==9.14.6206'
python -m examples.benchmark_named_repair --out /tmp/repair-scale-replay.json
python -m examples.edelman_research_cap_frontier --out /tmp/cap-frontier.json
python -m pytest -q tests/test_named_schedule_repair.py
OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 python -m examples.edelman_research_adaptive --out /tmp/edelman-adaptive
```
