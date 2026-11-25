# What does a more stable roster cost?

The least-wage policy already chooses the fewest edits among schedules with the same minimum staffing shortfall and pay. At exactly its wage, no evaluated case had room to remove more edits. If the baseline solver breaks equal-cost ties arbitrarily, there is free stability to recover. The exact tie-break removed edits on **34/74** independently proved wage-matched cases, with a maximum of 38. This distinguishes better tie-breaking from buying stability at a higher wage.

## Deciding under a hard cap

The following options compare the same modeled coverage and include confirmed cancellation obligations. An exact assignment edit is an addition or removal of a worker/site/role/time tuple. Replacing a worker can count as two edits.

| Option | Same-coverage pairs | Median fewer edits | Median extra wages | Mean fewer edits | Mean extra wages | Middle 50% of extra wages |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Greedy retention, when its coverage matched | 71 | 50 | $117.59 | 54.93 | $134.95 | $47.42–$234.51 |
| Edit-first at minimum wage | 91 | 0 | $0.00 | 0 | $0.00 | $0.00–$0.00 |
| Edit-first with up to 2% more wages | 91 | 14 | $11.20 | 16.11 | $12.42 | $5.47–$17.56 |
| Edit-first with up to 5% more wages | 91 | 22 | $29.06 | 26.07 | $31.20 | $12.49–$44.87 |
| Edit-first with up to 10% more wages | 91 | 32 | $46.10 | 36.64 | $59.35 | $23.24–$89.17 |
| Edit-first under the full authorized cap | 91 | 38 | $78.57 | 50.11 | $115.86 | $36.55–$202.95 |

Greedy returned 83 valid schedules across 108 cases and failed on 25. Twelve valid greedy schedules covered less than the exact floor-level policy, and the table holds those out of the wage comparison. Exact wage and disruption policies solved 91, including 88 with full coverage, and proved 17 infeasible. The independent wage checks include 74 objective matches, 17 infeasibility matches and 17 unresolved cases. Independent disruption checks include 90 objective matches, 17 infeasibility matches and one unresolved case. The unresolved checks receive no independent proof credit.

With a 2% allowance, 87/91 schedules avoided some edits, four tied at the wage-floor result, and 56/91 saved at least ten edits for at most $25. The full-cap option spent as much as $327.48 extra. The 10th–90th percentile under the full cap was $12.91–$265.19 and 10–112 fewer edits. A whole-roster bootstrap gives descriptive 95% percentile intervals of roughly 9–22 fewer edits and $5.76–$17.29 more for the 2% policy’s medians. The observations cluster within 12 fictional rosters and these intervals describe variability in this fixture design.

The median 2%-allowance improvement was eight edits for $5.17 on 45 viable cases from rosters of eight to 16, 14 for $17.08 on 22 from rosters of 17 to 24, and 30 for $25.04 on 24 from rosters of 25 to 34. Roles, sites, cap slack and horizons change across those strata, so this is a descriptive pattern. All 12 explicitly incompatible protected-shift cases stayed infeasible. The aggregate result is more sensitive to the roster than to the difference among the tested feasible shock labels. The CSV keeps every subgroup in full.

## Price a concrete target

On the 43 feasible strict-coverage cases, this sprint solved the cheapest same-coverage plan at three explicit edit targets. The original wage floor, hard cap, eligibility, commitments and cancellation pay were held fixed. Targets above the original edit count are listed separately.

| Manager request | Priced / applicable | Target infeasible | Above original edit count | Median extra wage on priced cases | Range |
| --- | ---: | ---: | ---: | ---: | ---: |
| Avoid at least 5 edits | 42/43 | 1 | 0 | $2.98 | $0.66–$12.53 |
| Avoid at least 10 edits | 36/40 | 4 | 3 | $5.38 | $1.94–$12.12 |
| Avoid at least 20 edits | 30/33 | 3 | 10 | $19.61 | $8.08–$30.36 |

A manager can first check the least-wage result, then ask how much it costs to preserve a concrete number of assignments under the same coverage. Keep the original cap in the review. If a target is impossible, show that outcome and offer an explicitly different target. Dollars and edits remain separate, without an assumed monetary value for stability. These are model-dependent synthetic comparisons.

[Analysis protocol](stability-protocol.md) · [Reproduction code](../../examples/edelman_validation_stability.py) · [Frozen source study](../edelman-grand-challenge/disruption-results.md)

Use the previously frozen held receipt and the existing isolated offline SciPy and OR-Tools environment. The output directory contains a summary with full quantiles, subgroup details and a row for each case and each policy under `stability/paired.csv`.

```sh
python -m examples.edelman_validation_stability \
  --receipt outputs/local-evidence/edelman-grand-challenge/disruption/held.json \
  --out outputs/local-evidence/edelman-competition-validation/stability
```
