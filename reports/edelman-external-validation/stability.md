# External price of workforce stability

The independent SciPy/HiGHS reconstruction reproduces the KAHO coverage result. Strict coverage is feasible in two of 18 restricted problems. The other 16 have proved positive deficits. For the full-coverage Geriatrics Absence case, a repair costing **$1,014.60 more** than stable minimum wages avoids **27 assignment edits**, with **18 affected employees** under both plans. The costs are hypothetical. Making fewer assignment edits and affecting fewer people are different outcomes. [Source and capacity reconciliation](shortfalls.md)

## What was compared

Dataset 1 contains six wards with author-defined Normal, Overload and Absence inputs. Each ward shares its published Normal sample as the reference. The scenario's published sample and a reproducible greedy replacement heuristic are comparators. The Normal sample conflicts with the authored Absence locks in all six wards. Its disruption count is zero by definition, and assignment violations make it ineligible as a repair. This study treats it as a published comparison roster because the source leaves the specific disturbed starting roster unidentified. [KU Leuven benchmark](https://gent.cs.kuleuven.be/nurserostering.html) · [Original formulation](https://patatconference.org/patat2008/proceedings/Bilgin-WA3b.pdf)

All optimization policies preserve the same eligibility, employment periods, dated coverage rules, shift definitions, physical nonoverlap, employee-day locks and fixed paid starts. The first objective is minimum total uncovered staffing units. Positive floors remain visible in the comparison. The original authors used penalized coverage alongside other soft constraints. The Workforce AI run compares an explicitly restricted version of these instances. [Prior adapter and exclusions](../edelman-evidence-first-decision-studio/external.md) · [XML transformation and capacity audit](shortfalls.md)

| Policy | Objective order after the proved coverage floor |
| --- | --- |
| Stable wage-first | Modeled wages, then assignment edits |
| Edit-first | Assignment edits, then modeled wages |
| Employee-first | Affected distinct employees, assignment edits, then modeled wages |
| Budget-constrained | Re-run both disruption policies at the stable wage floor and 2% and 5% above it |
| Same-shortage sensitivity | Under each cap, preserve every dated shift-and-skill row deficit from the stable wage-first plan and minimize edits, then wages |
| Ten-edit quote | Under the same per-row shortage profile, find the minimum wages for at least ten fewer edits, breaking wage ties with fewer edits |

Modeled pay uses source `JobTime` multiplied by hypothetical rates of USD $22.00, $24.50, $27.00, $29.50 and $32.00, repeated in sorted source employee-ID order. A flat $27 hourly re-run tests the reliance on this dispersion. These wages omit overtime premiums, differentials, cancellation pay, contractual wage credits and benefits. A physical shift's boundaries independently determine overlap. An edit means one addition or removal of a unique employee, date, shift and skill assignment. An employee is counted once if any such assignment changes. Equal aggregate shortage can move gaps between periods or skills. The fixed-deficit comparison anchors one selected stable wage-first roster and keeps every requirement row shortage equal. Surplus above a requirement may still change.

## Independent reconstruction

The new driver reuses the audited normalized candidate assignments. It independently constructs SciPy/HiGHS sparse constraints, with binary assignment variables, exact or at-most-one starts per employee-day, adjacent-day physical incompatibility inequalities, fixed employee-day domains, continuous fulfilled-coverage variables, and optional binary employee effects. The fulfilled amount is capped by each row's staffing minimum and its selected assignments. With integral assignments, maximizing this amount yields an integer shortage total. A lexicographic stage becomes an equality only after proof. Wage spend and edit ceilings are integer-valued before display rounding. The verifier separately recounts every returned roster's chosen assignments, fixed starts, skill, overlap, every coverage row, wages, additions, removals, affected employees and applicable budget. The XML audit independently reconstructs the source domain, and the prior CP-SAT driver provides an independent constraint matrix and algorithm. [HiGHS cross-check driver](../../examples/edelman_external_kaho_highs.py) · [CP-SAT driver](../../examples/edelman_studio_external_kaho.py) · [SciPy MILP and objective-bound definitions](https://docs.scipy.org/doc/scipy/reference/generated/scipy.optimize.milp.html)

All 18 coverage floors matched the archived CP-SAT values and are included in the **420 jointly proved objective stages**. HiGHS proved nine objective stages where archived CP-SAT had reached a limit. Both solvers proved every stable-wage, minimum-edit and flat wage-first sequence. With no wage cap, HiGHS proved all 18 employee-first sequences, including Emergency Overload, where archived CP-SAT reported an incumbent. Independent recounts agreed on 324 numerical fields for the published reference, scenario sample and greedy comparator. Wage-first and edit-first plans may differ on affected employee counts when the stated priority order leaves that count free.

| Sequence | Complete HiGHS proofs | Median runtime | Longest runtime |
| --- | ---: | ---: | ---: |
| Greedy replacement | Heuristic | 0.005 s | 0.041 s |
| Shortage floor | 18/18 | 0.021 s | 0.157 s |
| Stable wage-first | 18/18 | 0.069 s | 0.550 s |
| Minimum edits | 18/18 | 0.050 s | 0.375 s |
| Minimum affected employees | 18/18 | 0.076 s | 5.604 s |
| Flat wage-first | 18/18 | 0.062 s | 0.418 s |
| All budget-constrained tuples | 104/108 | 0.108 s | 9.783 s |
| Per-row shortage sensitivity, +2% cap | 17/18 | 0.086 s | 5.021 s |
| Per-row shortage sensitivity, +5% cap | 18/18 | 0.078 s | 0.541 s |
| Per-row ten-edit quote | 18/18 | 0.099 s | 1.096 s |

Timings are single local run measurements and sum the objective stages for each policy. They exclude archive download and normalization. Each optimization stage was capped at five seconds. The separate CP-SAT run used different code and machine load, so comparisons of solver speed are outside this experiment.

### Bounded stages

The four incomplete HiGHS budget stages all have a proved employee-count objective, followed by a time-limited edit objective at that exact count. The bounds below apply only to that next objective. The fixed-row sensitivity had a separate Emergency Normal edit-stage limit.

| Ward and scenario | Comparison | HiGHS edit lower bound | Checked edit incumbent | Archived CP-SAT proof |
| --- | --- | ---: | ---: | --- |
| Emergency Normal | Employee-first, +2% | 241 | 242 | Employee stage previously limited |
| Meal Preparation Normal | Employee-first, +5% | 148 | 154 | 154 edits and $58,101.10 proved |
| Meal Preparation Overload | Employee-first, +2% | 236 | 244 | 244 edits and $63,335.80 proved |
| Palliative Care Normal | Employee-first, +2% | 736 | 754 | 754 edits proved. Final wages bounded by approximately $163,206.20 to $163,235.00 |
| Emergency Normal | Fixed shortage per row, +2% | 157 | 158 | No corresponding fixed-profile claim |

## Stability findings and limits

- At +2% of each wage floor, edit-first reduced edits in **18/18** cases while preserving the same total shortage and locks. It avoided **27–414** edits, median **105**, for **$180.50–$4,627.30** more in hypothetical wages. All tuples were proved. The fixed-row sensitivity retained the same ranges and median, with 17 complete proofs at +2% and all 18 at +5%. At +2%, requiring identical shortages per row raised the minimum edit count from 136 to 142 in Emergency Overload and from 105 to 107 in Reception Overload. Emergency Normal moved from a proved 156 edits with fixed total shortage to a fixed-row bound of 157–158. These differences show that a same-total repair can hide a change in which requirement goes unmet.
- The separately priced **at-least-ten-edit** target fixed every shortage row. All **18/18** quotes were proved. **14/18** cost at most **$25**, with a **$17.25** median and an exact price range of **$8.625–$95.00**. All 14 favorable cases came from the positive-shortage cohort. Both strict full-coverage cases priced ten edits at **$95.00**. The external cases show that a low-cost stability improvement is possible under the stated assumptions. The synthetic 71/156 frequency does not establish a hospital frequency, and the strict coverage subgroup supplies no example meeting the $25 threshold. [Synthetic comparison](../edelman-evidence-first-decision-studio/stability.md)
- Within the same +2% cap and minimum aggregate shortage, **8 of 15 fully proved** employee-first tuples reduced affected employees while increasing edits versus edit-first. In the full-coverage **Geriatrics Normal** instance, the two choices cost the same **$46,517.10**. Employee-first affected **9 instead of 16** people and made **77 instead of 69** edits. Every tested cap in **Geriatrics Absence** affected the same **18** employees.
- With flat hypothetical $27 hourly wages, the stable wage-first solution changed **24–728 fewer assignments** in all 18 cases relative to the differentiated wage schedule. This sensitivity demonstrates the influence of the assumed rate structure. The scenarios share ward references, and the 18 cases are a descriptive cohort. They are insufficient for a population-level rate or actual payroll inference.
- Greedy met the restricted floor in **16/18** cases, failing by one unit each in Emergency Normal and Palliative Care Overload. The published scenario samples met the floor in **8/18**. Greedy tied the proven minimum-edit Geriatrics Absence solution at 142 edits and $54,253.90. In Meal Preparation Overload and Psychiatry Overload the feasible greedy result was cheaper than the unrestricted minimum-edit plan, which is allowed to spend additional wages to protect more exact assignments.

## Instance-level comparisons

Each policy cell gives **shortage units / hypothetical USD wages / edits / affected employees**. The first column of policy values is the author Normal reference. Its count of zero edits is anchored by definition. Every Absence entry in that column violates its scenario's locks. Greedy runtime and exact per-point runtime and status for every candidate are in the receipt. The wage-first, edit-first and employee-first columns show complete HiGHS proofs. The fixed-profile column gives avoided edits and additional wages versus wage-first. The Emergency Normal entry shows an incumbent at the fixed-profile limit.

| Ward | Scenario | Normal reference | Scenario sample | Greedy | Wage-first | Edit-first | Employee-first | Fixed-profile +2% avoided edits / extra wages |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Emergency | Normal | 39 / 82,417.62 / 0 / 0 | 39 / 82,417.62 / 0 / 0 | 8 / 88,560.32 / 91 / 15 | 7 / 83,384.65 / 390 / 26 | 7 / 88,956.00 / 38 / 14 | 7 / 89,794.75 / 42 / 6 | 232 / $1,631.88 incumbent |
| Emergency | Overload | 123 / 82,417.62 / 0 / 0 | 118 / 82,316.70 / 711 / 26 | 21 / 102,598.40 / 252 / 23 | 21 / 99,530.07 / 430 / 26 | 21 / 102,484.52 / 104 / 21 | 21 / 103,672.27 / 104 / 15 | 288 / $1,955.75 |
| Emergency | Absence | 39 / 82,417.62 / 0 / 0 | 42 / 82,292.55 / 689 / 26 | 10 / 88,971.27 / 579 / 26 | 10 / 88,038.15 / 645 / 26 | 10 / 89,034.02 / 563 / 26 | 10 / 89,034.02 / 563 / 26 | 82 / $995.88 |
| Geriatrics | Normal | 0 / 53,900.50 / 0 / 0 | 0 / 53,900.50 / 0 / 0 | 0 / 53,900.50 / 0 / 0 | 0 / 45,643.10 / 125 / 18 | 0 / 53,900.50 / 0 / 0 | 0 / 53,900.50 / 0 / 0 | 56 / $874.00 |
| Geriatrics | Overload | 32 / 53,900.50 / 0 / 0 | 9 / 56,400.90 / 180 / 18 | 8 / 57,563.70 / 31 / 8 | 8 / 54,288.10 / 97 / 18 | 8 / 58,236.30 / 24 / 8 | 8 / 58,243.90 / 26 / 4 | 54 / $1,083.00 |
| Geriatrics | Absence | 0 / 53,900.50 / 0 / 0 | 0 / 53,714.30 / 173 / 18 | 0 / 54,253.90 / 142 / 18 | 0 / 52,828.90 / 171 / 18 | 0 / 54,253.90 / 142 / 18 | 0 / 54,253.90 / 142 / 18 | 27 / $1,014.60 |
| Meal Preparation | Normal | 3 / 69,916.60 / 0 / 0 | 3 / 69,916.60 / 0 / 0 | 3 / 69,916.60 / 0 / 0 | 3 / 55,349.60 / 360 / 31 | 3 / 69,916.60 / 0 / 0 | 3 / 69,916.60 / 0 / 0 | 168 / $1,069.25 |
| Meal Preparation | Overload | 40 / 69,916.60 / 0 / 0 | 19 / 70,068.55 / 447 / 31 | 19 / 72,701.80 / 37 / 4 | 19 / 62,095.55 / 426 / 31 | 19 / 73,427.80 / 21 / 7 | 19 / 74,205.05 / 22 / 2 | 232 / $1,226.50 |
| Meal Preparation | Absence | 3 / 69,916.60 / 0 / 0 | 3 / 68,957.10 / 436 / 31 | 3 / 70,293.60 / 329 / 31 | 3 / 66,401.35 / 408 / 31 | 3 / 70,293.60 / 329 / 31 | 3 / 70,293.60 / 329 / 31 | 63 / $1,255.00 |
| Palliative Care | Normal | 15 / 239,452.05 / 0 / 0 | 15 / 239,452.05 / 0 / 0 | 12 / 240,279.50 / 9 / 4 | 12 / 160,036.50 / 934 / 24 | 12 / 240,212.05 / 3 / 2 | 12 / 240,412.05 / 3 / 1 | 338 / $3,164.75 |
| Palliative Care | Overload | 80 / 239,452.05 / 0 / 0 | 15 / 239,667.80 / 1049 / 24 | 13 / 253,232.00 / 147 / 23 | 12 / 198,709.75 / 971 / 24 | 12 / 253,379.05 / 68 / 21 | 12 / 253,579.05 / 68 / 20 | 414 / $3,953.50 |
| Palliative Care | Absence | 15 / 239,452.05 / 0 / 0 | 15 / 238,532.35 / 1002 / 24 | 15 / 238,545.75 / 943 / 24 | 15 / 233,918.45 / 996 / 24 | 15 / 238,545.75 / 939 / 24 | 15 / 238,545.75 / 939 / 24 | 57 / $4,627.30 |
| Psychiatry | Normal | 7 / 58,087.75 / 0 / 0 | 7 / 58,087.75 / 0 / 0 | 7 / 58,087.75 / 0 / 0 | 7 / 44,745.00 / 269 / 17 | 7 / 58,087.75 / 0 / 0 | 7 / 58,087.75 / 0 / 0 | 86 / $874.00 |
| Psychiatry | Overload | 58 / 58,087.75 / 0 / 0 | 7 / 71,098.95 / 406 / 18 | 7 / 66,344.20 / 69 / 7 | 7 / 57,079.80 / 290 / 17 | 7 / 66,728.95 / 51 / 7 | 7 / 66,584.55 / 56 / 3 | 124 / $1,125.75 |
| Psychiatry | Absence | 7 / 58,087.75 / 0 / 0 | 8 / 56,881.25 / 404 / 17 | 7 / 57,541.50 / 319 / 17 | 7 / 55,447.70 / 376 / 17 | 7 / 57,541.50 / 317 / 17 | 7 / 57,541.50 / 317 / 17 | 54 / $954.75 |
| Reception | Normal | 32 / 70,362.70 / 0 / 0 | 32 / 70,362.70 / 0 / 0 | 29 / 71,149.30 / 15 / 6 | 29 / 67,754.00 / 225 / 14 | 29 / 70,855.75 / 3 / 3 | 29 / 70,889.00 / 3 / 2 | 166 / $1,347.10 |
| Reception | Overload | 131 / 70,362.70 / 0 / 0 | 73 / 74,785.90 / 338 / 14 | 42 / 81,407.40 / 131 / 14 | 42 / 78,727.45 / 287 / 14 | 42 / 80,872.55 / 89 / 14 | 42 / 80,872.55 / 89 / 14 | 180 / $1,572.25 |
| Reception | Absence | 32 / 70,362.70 / 0 / 0 | 33 / 70,098.60 / 287 / 14 | 31 / 70,258.20 / 241 / 14 | 31 / 70,110.95 / 263 / 14 | 31 / 70,291.45 / 233 / 14 | 31 / 70,291.45 / 233 / 14 | 30 / $180.50 |

## Reproduce

Place the pinned public ZIP in an ignored local data directory. The runner verifies the archive SHA-256 and emits aggregates, verified metrics and bounds without republishing employees, dates or source rosters. Install the repository's research dependencies in a local environment. The recorded run used SciPy 1.18.1 and the existing `ortools==9.14.6206` dependency for the shared normalization module and comparison runner. [Pinned publisher archive](https://codeload.github.com/psmet1/nrp/zip/269a7a302b1c5f59f4938d7e2a26d1421a159a39) · [Research environment and CP-SAT runner](../edelman-evidence-first-decision-studio/external.md#reproduction)

```sh
OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 PYTHONPATH=src \
  python -m examples.edelman_external_kaho_highs \
  outputs/local-evidence/edelman-evidence-first-decision-studio/external/kaho-pinned.zip \
  outputs/local-evidence/edelman-external-validation/highs-final.json --seconds 5
```

Add `--coverage-only` for just the all-case independent capacity solve, or `--ward 'Geriatrics'` to quickly reproduce the two strictly covered examples and the overloaded one. For each returned stage the report records a checked feasible incumbent and the numeric dual bound when the solver supplies them. Time-limit outcomes can vary with local load. Bounds are objective-specific and only apply after the preceding lexicographic stages were fixed.

| Local evidence | SHA-256 |
| --- | --- |
| Pinned KAHO dataset archive | `381b721d3eeda3a282076275fcaea721c921d8a3affde627411fa45c73d1fc35` |
| Archived CP-SAT comparison | `0c614dd7821ec70f7aaf7aad9cd2a4fa023c10461de5ac2a797cdeae51e9bd95` |
| November 26, 2026 HiGHS comparison `highs-final.json` | `e746124bba4eb6ffafefc373466cd20950274f3d79c7619e7b9d21e9cd0ea827` |

All computation was local, using public archived research input and existing dependencies. Additional spend was **$0**. The results concern the restricted benchmark comparison. Actual labor or clinical effects, realized savings and a new independent hospital deployment remain unmeasured.
