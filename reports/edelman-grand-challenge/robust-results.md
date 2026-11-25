# Reserve staffing, uncertainty and early-information value

Across 144 synthetic held shocks, worst-case planning reduced average discretionary staffing shortfall from 0.806 to 0.708 worker-hours at the same allowed wage caps. Mean paid wages increased $5.42 per event. The average of the worst 15 outcomes improved from 2.533 to 2.400 worker-hours. Every live recourse policy still reached a three-hour shortfall, and their 90th-percentile shortfall was two hours. These are separate decisions about coverage, wage spending and late additions. [Frozen protocol](robust-protocol.md), [runner](../../examples/edelman_grand_robust.py).

| Policy | Mean shortage h | p90 h | Worst-decile mean h | Maximum h | Full coverage | Mean paid wages | Mean late additions |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Static point schedule | 1.354 | 3 | 3.000 | 3 | 35/144 | $49.66 | 0.000 |
| Greedy point repair | 0.806 | 2 | 2.533 | 3 | 69/144 | $64.05 | 0.549 |
| Exact point repair | 0.806 | 2 | 2.533 | 3 | 69/144 | $64.05 | 0.549 |
| Probability-weighted shortage | 0.722 | 2 | 2.400 | 3 | 73/144 | $68.90 | 0.583 |
| Worst-case shortage | 0.708 | 2 | 2.400 | 3 | 74/144 | $69.47 | 0.569 |
| Early noisy signal | 0.688 | 2 | 2.400 | 3 | 76/144 | $69.50 | 0.486 |
| Hypothetical perfect information | 0.597 | 2 | 2.400 | 3 | 86/144 | $63.99 | 0.090 |

Every plan held mandatory coverage, eligibility, one concurrent assignment per worker, approved assignments and fixed cancellation pay. Case caps ranged from $49.30 to $139.35 and were identical across policies within a case. Three eligible solutions spent their cap exactly. Unit assignment prices meant a cap could prevent the next assignment even when some dollars remained. The study reports paid wages including obligations and a common cap, with no enforced equality in realized wages. Eight rosters each had cancellation obligations of $0, $3.50 and $8.75.

Greedy and exact point replay tied on every event. That result limits the case for exact repair on small single-hour reserve pools. Worst-case planning beat exact point replay on 20 outcomes, lost on six and tied on 118. Against the probability-weighted policy, worst-case planning improved only two cases. The two policies approved different schedules on one of 24 rosters. The finite planning prior and designs therefore supplied little evidence that the robust formulation is worth extra complexity here. Eighty held events had a demand-and-availability pattern absent from their corresponding prior. The worst-case objective protects the modeled scenario set, and its realized three-hour maximum persisted under this generator.

## Conditional value of information

| Information before approval | Nominal expected shortage h | Nominal expected wages | Nominal expected late additions |
| --- | ---: | ---: | ---: |
| Common prior, no hint | 0.4250 | $67.78 | 0.554 |
| Noisy early direction hint | 0.3883 | $68.70 | 0.464 |
| Perfect demand and reserve presence | 0.3313 | $61.64 | 0.096 |

Under the assumed six-state prior, the exact expected value of the modeled hint is 0.0367 shortage worker-hours per case with an additional $0.91 in paid wages. The perfect-information shortage bound is 0.09375 hours below the no-hint policy. These are conditional labor outcomes with separate units. A dollar valuation would need the manager’s measured value for avoiding shortfall and the acquisition cost of the signal. Fourteen of 24 rosters had different first decisions across hint outcomes. On held cases, the hint improved nine outcomes and worsened four versus the no-hint stochastic policy. Managers considering earlier absence or booking signals should measure whether those signals arrive before commitment, move the selected plan, justify their administrative cost and remain reliable across sites.

## Model and verification

For every early worker `i` and eligible cell `c`, binary `x[i,c]` selects the approved assignment. Binary `y[s,j,c]` allocates an available reserve worker `j` after outcome `s`, with an integer discretionary gap `g[s,c]`. One vector `x` is shared across modeled outcomes, which enforces nonanticipativity. First-stage coverage meets every mandatory floor. Each scenario enforces `sum(x[:,c]) + sum(y[s,:,c]) + g[s,c] >= demand[s,c]`, one concurrent assignment per worker, and `early wages + scenario reserve wages + confirmed cancellation <= hard cap`. Minimax uses a variable bounding total gap in every modeled scenario. Objectives are fixed in sequence to their proved integer values. The noisy-hint decision has its own shared first vector for each possible hint, using the stipulated joint distribution. The hypothetical perfect case sees actual demand and available reserve staff before approval.

The fixture generator, protocol and manifest were hashed before first held scoring. The development replay initially expected exact wages at the top level of the named solver receipt. The adapter was corrected to read the always-present budget receipt, and the development run passed before freeze. The held run lasted 7.84 seconds with Python 3.12.14 and SciPy 1.18.1 on this arm64 Mac. For all 408 staged-model solves, enumeration verified the selected early assignment and independently evaluated its implied lexicographic value. The results also cover 720 production policy-event comparisons through 311 distinct named solver calls, with zero discrepancies in shortages, cents, protected assignment identities or reserve-count ties. A second invocation reproduced the full held receipt aside from elapsed time. The manifest SHA-256 is `5524b0d730d3262145dae719adc229a3847de46d7e3f5810850c6254f379dd0b`.

This is a one-hour reserve-pool experiment on six scored draws per synthetic roster. The 24 rosters are the comparison clusters. Late additions are the disruption measure here because approved assignments cannot change. Reserve premiums apply only to hours worked and the model has no standby retainer. The experiment supplies no observed absence probabilities, notification effectiveness, business service or wage outcomes. A manager-facing prototype should compare simple, expected and worst-case options on a later multi-hour shadow dataset with actual timestamped decisions and report when extra cost purchases no substantial tail protection.

The previous external forecasting study found weaker peak capture despite better aggregate accuracy in both public demand histories. The retail queue study separately varied assumed service duration and found that a staffing rule’s value depended strongly on that assumption. A next service-linked experiment needs timestamped advance signals and observed queue arrivals, service starts and durations. Coverage shortfall here cannot establish wait times or completion rates. [External forecasting](../edelman-research-and-impact/external-forecast-results.md), [retail queue sensitivity](../edelman-research-and-impact/external-queue-results.md).

```sh
export OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1
python -m examples.edelman_grand_robust --mode manifest --out outputs/local-evidence/edelman-grand-challenge/robust/manifest.json
shasum -a 256 -c outputs/local-evidence/edelman-grand-challenge/robust/freeze.sha256
python -m examples.edelman_grand_robust --mode development --out outputs/local-evidence/edelman-grand-challenge/robust/development.json
python -m examples.edelman_grand_robust --mode held --out outputs/local-evidence/edelman-grand-challenge/robust/held.json
```

The local evidence directory `outputs/local-evidence/edelman-grand-challenge/robust/` holds the freeze digests, generated manifest and unrounded row-level results.
