# External scheduling evidence

## Sources and scope

KU Leuven publishes KAHO personnel rostering instances for research. Data set 1 contains 18 input XML files and author-supplied sample outputs for six wards across two Belgian hospitals. Each ward has Normal, Absence and Overload inputs using the same dates within the ward. The Absence inputs apply the source's simulated disturbance to partly locked schedules. The Overload inputs change coverage requirements. The published samples serve as comparison rosters. Their filenames and distribution establish neither hospital adoption nor optimality. We accessed the files on November 25, 2026 and retained the raw inputs and aggregate run receipts in ignored local evidence. We found no separate license granting raw data redistribution in the pinned archive. [KU Leuven benchmark](https://gent.cs.kuleuven.be/nurserostering.html) · [Pinned publisher repository](https://github.com/psmet1/nrp/tree/269a7a302b1c5f59f4938d7e2a26d1421a159a39)

The original model requires a single assignment start per employee-day, physical non-overlap, required skills, employee-day locks and edits limited to defined assignments. The original weighted soft constraints include coverage, assignment to the primary skill, rest windows, assignment and absence requests, and employment-contract counters, series and successive series. Data set 2 adds experience-dependent rules. This comparison uses a **restricted adaptive KAHO data set 1 formulation**. [Bilgin et al., original model](https://doi.org/10.1007/s10479-010-0804-0) · [Author manuscript and constraint definitions](https://patatconference.org/patat2008/proceedings/Bilgin-WA3b.pdf) · [Author data-format notes](https://people.cs.kuleuven.be/~pieter.smet/nurserostering/) · [Smet et al., extended model](https://doi.org/10.1007/s10479-012-1116-3)

| Source semantics | Restricted comparison treatment | Current named production engine |
|---|---|---|
| Dates, dated sets of interchangeable shift types and skill-specific staffing | Retains the source dates, employee identity, eligible skills and dated skill/shift sets. Each published minimum is tested as a hard floor. Sets sharing the same date, skill and shift would count a worker against both rows. The archive has no such overlaps. | Named eligibility and shift coverage on a time grid. Direct ingestion of arbitrary dated interchangeable sets is outside its current coverage model. |
| Employee-day locks, preassigned special records and employment dates | Preserves locked paid shifts and off days. Keeps paid preassignments outside defined eligible coverage as fixed noncoverage shifts. When the locked shift specifies only an unknown `-1` skill, assign an eligible defined skill where available while holding the shift fixed. | Can preserve exact named worker, time and role commitments and express availability. A fixed source shift with an unresolved role needs an explicit modeling choice. |
| Overnight physical overlap, work duration and breaks | Enforces at most one paid start per employee-day and physical wall-clock overlap, including the nearest fixed boundary shifts. Uses `JobTime` for modeled paid minutes and the full start-to-end span for overlap. Zero-job-time status is excluded from the paid changes metric. | Can enforce named overlap, daily and weekly paid limits and separately reviewed minimum-rest evidence. Variable internal breaks and independent job-time credit need a richer shift representation. The named engine also caps a horizon at 31 days. |
| Preferred skill, `Norm`, `Max`, penalty weights, contracts and rest accounting | The source penalty objective, preferred skill penalties, `Norm`, `Max`, shift-specific rest penalties, nonlocked requests, holiday treatment, job-time targets and balances, historical counters, experience and horizontal constraints are outside this formulation. | The engine covers selected caps, availability and rest rules. It has no common adapter for the full benchmark. |

## Comparison design

The author-provided Normal sample for each ward is the reference for its three inputs. The scenario's own published sample is independently evaluated under the same restricted rules. It is a comparator only. Greedy holds the source locks, fills the scarcest coverage rows first using eligible reference shifts or cheaper available assignments, and then tries to retain additional reference shifts. The optimization starts from the greedy result and uses CP-SAT with a single worker and five seconds per objective stage. Each feasible output is checked by recounting roster choices, locks, overlaps, row coverage, hypothetical wages, budget, additions, removals and distinct employees outside solver objective calculations.

The primary test first proves the smallest aggregate number of uncovered staffing units across `Min` requirements. A zero proves strict feasibility. A positive lower bound proves the strict system infeasible. A separate diagnostic then fixes that minimum shortfall before comparing wages and disruption. Positive deficits remain research evidence and any real operational shortfall would require review. Equal aggregate shortfall can leave gaps in different rows and therefore measures coverage quantity alone.

Wage-first minimizes modeled wage and then the number of edits. Minimum-edit and minimum-affected plans respectively minimize `(edits, wages)` and `(affected, edits, wages)`. Budget alternatives use a hard cap at the exact wage floor, or 2% or 5% above it, and optimize each disruption target under that cap. A changed assignment is a distinct `(employee, date, shift, skill)` addition or removal, so a replacement can count twice. An affected employee is counted once. An optimum is reported for a stage only when CP-SAT proves it. A completed earlier stage remains fixed when subsequent search is limited.

Rates are hypothetical USD $22.00, $24.50, $27.00, $29.50 and $32.00 per hour, repeated in sorted source employee-ID order. A $27.00 flat-rate reoptimization tests sensitivity to removing the modeled rate dispersion. Integer costs are compared before rounding to display cents. Wage totals exclude overtime premiums, differentials, contractual wage credits, cancellation obligations and benefits. The wage parameters do not estimate actual payroll or business impact.

## Observed results

CP-SAT proved all 18 minimum-shortfall objectives. Sixteen inputs cannot meet every published `Min` under this restricted formulation. Strict full coverage was feasible for Geriatrics Normal and Geriatrics Absence. The tested floors comprised 8,198 staffing units across 6,369 coverage rows. The table gives uncovered units at the best achievable restricted coverage.

| Ward | Normal | Overload | Absence |
|---|---:|---:|---:|
| Emergency | 7 | 21 | 10 |
| Geriatrics | 0 | 8 | 0 |
| Meal Preparation | 3 | 19 | 3 |
| Palliative Care | 12 | 12 | 15 |
| Psychiatry | 7 | 7 | 7 |
| Reception | 29 | 42 | 31 |

The normal sample violates each Absence input's source locks. This is an adaptive comparison against a shared published reference for each ward. The archive does not establish that the Normal sample was the actual input roster that the benchmark authors disturbed. All 18 scenario samples satisfied the adapter's noncoverage rules and eight attained the minimum shortage. Greedy satisfied those rules in all 18 cases and attained the minimum shortage in 16. It missed the floor by one unit in each of Emergency Normal and Palliative Care Overload.

At the proved minimum aggregate shortfall, wage-first and minimum-edit sequences were fully proved in 18/18 cases. Minimum affected plus edits and wages was fully proved in 17/18. Emergency Overload returned a feasible incumbent before proving its first disruption objective. Of 108 budget alternatives, 99 were fully proved and nine had one unresolved objective stage. All 198 returned solver plans passed the standalone roster recount. The 5% cap reported a feasible reduction in edits from wage-first in all 18 cases and the complete edit and wage sequence was proved in 17. Four fully proved comparisons attained fewer affected employees at the expense of more edits when both options operated without a wage cap. These were Emergency Normal, Geriatrics Overload, Meal Preparation Overload and Psychiatry Overload. Flat hourly wages yielded a fully proved wage-first solution with fewer edits in 18/18 cases. This sensitivity is specific to the assumed wage schedule and the restricted model.

An independent SciPy/HiGHS binary formulation matched eight objective values in the two strict Geriatrics cases. It used the same parsed assignment domain and separately assembled employee-day cardinality, adjacent-day overlap, fixed shifts and zero-shortage coverage rows. It minimized wages, then minimized edits at the proved wage floor, at +2% and at +5%. The results matched the CP-SAT wage floor and all three edit counts in both cases. These checks use shared normalization, while the constraint matrices and optimization packages differ.

| Optimization or comparison | Median case or point runtime | Maximum runtime |
|---|---:|---:|
| Greedy | 0.006 s | 0.017 s |
| Coverage-floor proof | 0.064 s | 0.888 s |
| Wage-first | 0.359 s | 4.191 s |
| Minimum edits | 0.133 s | 1.988 s |
| Minimum affected | 0.174 s | 5.021 s |
| Flat wage-first | 0.206 s | 3.846 s |
| Budget-constrained result | 0.262 s | 10.452 s |

### Full-coverage example from Geriatrics Absence

This 28-day instance asks for 236 staffing units and imposes 528 employee-day locks. The reference retained full coverage by count, but 70 Normal sample assignments were disallowed under the Absence input and 31 mandatory paid shifts were absent. All five repair comparisons below satisfy the adapter's locks and cover all 236 required units. Currency and rates are hypothetical.

| Plan | Modeled wages | Additions | Removals | Total edits | Employees affected |
|---|---:|---:|---:|---:|---:|
| Published Normal reference, invalid under the disturbance | $53,900.50 | 0 | 0 | 0 | 0 |
| Published Absence sample | $53,714.30 | 86 | 87 | 173 | 18 |
| Greedy | $54,253.90 | 72 | 70 | 142 | 18 |
| Proven wage-first repair | $52,828.90 | 84 | 87 | 171 | 18 |
| Proven minimum-edit repair | $54,253.90 | 72 | 70 | 142 | 18 |
| Proven minimum-affected repair | $54,253.90 | 72 | 70 | 142 | 18 |

Relative to wage-first, the 2% cap found a $53,843.50 repair with 144 edits. The $1,014.60 increment avoided 27 edits. The 5% cap found the $54,253.90 minimum-edit plan. The additional $410.40 over the 2% result avoided two more edits. Eighteen distinct workers were affected at every cap. Workspace policy, contractual obligations and partner wage data would be required to interpret these trade-offs operationally. The outcome supports a restricted externally grounded scheduling demonstration. The original KAHO weighted objective, real payroll outcomes and clinical results remain unevaluated.

## SINTEF secondary screening

SINTEF provides a public download for the Norwegian hospital test cases and asks for research attribution. The downloaded archive contains seven readable legacy Excel workbooks, each with five sheets covering employees, shifts, manpower plans, constraints and patterns. For example, the `Constraints` sheet in the first workbook specifies exact demand, working-hour bounds, competence matching and inter-shift rest. The published files contain no corresponding approved-roster sheet or matched pre/post-disruption scenarios. A second adaptive benchmark would require a separately disclosed initial roster and a disruption protocol. The stronger Norwegian working-time and pattern semantics would also require a separate adapter. The current project completed schema screening. [SINTEF archive and data attribution](https://www.sintef.no/en/expert-list/digital/applied-mathematics/healthcareoptimization/) · [SINTEF industrial case study](https://www.sintef.no/en/publications/publication/0198cc520dd5-3065493d-57cb-40dd-9dd8-f449cebaf72b/)

Citation requested by the publisher. Stølevik, M., Nordlander, T., Riise, A. (2010). *SINTEF ICT Nurse Rostering Test Cases*. Accessed November 25, 2026. The ZIP SHA-256 is `293f477c5fc430768b53e3a4a4bae054c841a9ec574600a3566dc778d315e424`. The local schema screening used `xlrd==2.0.2` in temporary storage.

## Reproduction

Retrieve the KAHO ZIP for repository commit `269a7a302b1c5f59f4938d7e2a26d1421a159a39`. The pinned ZIP SHA-256 is `381b721d3eeda3a282076275fcaea721c921d8a3affde627411fa45c73d1fc35`. The main ZIP used in the original run has SHA-256 `19e6599b4f49e53eb7107cbc4e9fa1d41a2a791da250f7537ad9f9b3a2598554`. Both archives have byte-identical file contents after stripping the archive root. The driver verifies the archive digest. [Pinned KU Leuven ZIP](https://codeload.github.com/psmet1/nrp/zip/269a7a302b1c5f59f4938d7e2a26d1421a159a39)

From the repository root with Python and `ortools==9.14.6206` available, run the comparison driver in the existing research environment.

```sh
python -m examples.edelman_studio_external_kaho \
  outputs/local-evidence/edelman-evidence-first-decision-studio/external/kaho.zip \
  outputs/local-evidence/edelman-evidence-first-decision-studio/external/kaho-comparison.json \
  --seconds 5
```

Optional `--ward` selects one of the six source wards. The JSON contains only case-level aggregates, independent roster-check outcomes, solver statuses and objective bounds. The archive and JSON are outside Git. Runtime includes each optimization stage for the reported plan and will vary with machine load. Additional spend was $0.
