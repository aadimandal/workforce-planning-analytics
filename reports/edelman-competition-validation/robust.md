# Tail-sensitive reserve staffing on a fresh synthetic holdout

The fresh comparison found a severe-event improvement from planning for multiple scenarios, while CVaR made little difference beyond expected-shortage planning. This preserves the earlier result that minimax did not improve the 90th percentile or maximum on its separate 144-event holdout. The two experiments use different artificial distributions. Neither establishes protection in a real business. [Previous robustness evidence](../edelman-grand-challenge/robust-results.md) · [Frozen new protocol](tail-protocol.md)

## Results under identical case caps

The new population contains 192 scored roster-events across 24 synthetic rosters. Each policy has the same decision sequence, protected early assignments, mandatory floors and $75.25–$129.50 case ceilings including cancellation pay. Actual realized wages can differ below the shared ceiling. A severe event here is at least three worker-hours of authorized unmet demand, with no demonstrated conversion to customer waiting or lost revenue.

| First-stage policy and response | Mean shortage h | p90 h | Worst-decile mean h | Max h | Severe events | No shortage | Mean wages | Late additions per event |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Routine, no repair | 1.771 | 3 | 4.45 | 5 | 68 | 48 | $43.74 | 0.000 |
| Routine, greedy repair | 0.833 | 3 | 3.50 | 5 | 20 | 109 | $67.60 | 0.938 |
| Routine, exact adaptive repair | 0.833 | 3 | 3.50 | 5 | 20 | 109 | $67.60 | 0.938 |
| Expected shortage, adaptive repair | 0.609 | 2 | 2.75 | 4 | 12 | 122 | $79.63 | 0.422 |
| Minimax shortage, adaptive repair | 0.609 | 2 | 2.75 | 4 | 12 | 122 | $79.63 | 0.422 |
| CVaR-80, no repair | 1.005 | 3 | 3.35 | 5 | 32 | 82 | $69.82 | 0.000 |
| CVaR-80, adaptive repair | 0.609 | 2 | 2.70 | 4 | 11 | 121 | $79.82 | 0.396 |

Expected-shortage planning and minimax chose the same schedule on this holdout. Relative to routine planning plus exact recourse, each helped 43 events and worsened four, with 145 ties and about $12.03 in additional paid wages per event. Greedy matched exact point repair in all 192 events. That tie limits the case for exact emergency repair on this small reserve pool. CVaR alone without adaptive repair had 32 severe outcomes versus 11 when paired with adaptive repair. Across both comparisons every method uses the same nominal wage cap, so results do not identify a same-realized-spend improvement.

Compared with expected-shortage planning, CVaR changed one early roster, improved one event and worsened one, with 190 ties. It avoided one severe event, reduced the worst-decile mean by 0.05 hours, reduced the number of full-coverage cases by one, and raised mean modeled wages by $0.20. This is insufficient evidence to add a CVaR production path. No reserve policy is wired into the competition candidate. A later test should use timestamped real availability and demand with predeclared money and service tolerances.

## Mathematical and decision-time verification

Routine, expected and minimax passed all **72** staged MILP comparisons with an exhaustive verifier. Tail ranking enumerated **968** feasible early assignments across the 24 rosters. For every candidate, explicitly sorting weighted worst outcomes matched the independent threshold-plus-excess calculation. The production named engine independently checked **768** held policy-event recourses through **264** distinct calls. There were zero failures or tied reserve-count discrepancies. Protecting early shifts at the original wage and solving only after the synthetic event realizes prevents lookahead. The shortfall repair objective permits discretionary gaps above the already-fulfilled mandatory floor; price differences are modeled paid wages including fixed obligations.

The exact held receipt repeated after removing runtime. The fixture SHA-256 is `117797698ab179bbe18486c4736ec31f5cd3c05c3c0f3b0bd65d95e5a903dc5e`. Preserve clustering by roster when interpreting event counts; there are 24 independent fixture designs, not 192 independent businesses. Both studies are bounded, one-hour synthetic experiments.

```sh
export OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1
evidence=outputs/local-evidence/edelman-competition-validation/tail
python -m examples.edelman_validation_tail --mode manifest --out "$evidence/manifest.json"
python -m examples.edelman_validation_tail --mode development --out "$evidence/development.json"
python -m examples.edelman_validation_tail --mode held --out "$evidence/held.json"
```

The local evidence directory contains the frozen protocol/source/manifest digests, all held event rows, development, and reproduction receipts. [Runner](../../examples/edelman_validation_tail.py)
