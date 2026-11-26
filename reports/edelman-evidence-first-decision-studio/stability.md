# Trade-offs between modeled wages and schedule stability

The frozen synthetic cohort reproduces all five prior results. A fresh production replay of the same 180 cases also found **71 of 156** matched-coverage repairs that avoided at least ten assignment edits for at most $25. The production solver proved **155 of 156** worker-first comparisons within its two-second per-point budget. In **96 of those 155**, it affected fewer employees while making more assignment edits than the edit-first policy under the identical modeled wage cap. This is evidence that picking the disruption measure changes the recommended repair. Pay and absences were synthetic. [Previous operations results](../edelman-breakthrough/operations.md#fresh-180-shock-repair-comparison)

## Reproduction and independent evidence

The script recomputed all entries below from the raw case records. It checked the archive, protocol, and regenerated fixture digests before solving. The prior benchmark used ten shocks on each of 18 seeded rosters of 8–24 employees. The fresh replay retained each case's commitments, eligibility, wage rates, working-time limits, cancellation pay and coverage authority. The 2% comparison cap is the smaller of the approved case cap and 102% of the stable minimum wage, rounded down to whole cents on this one-hour fixture. A comparison had to attain the same uncovered worker-hours to enter the paired statistics. [Frozen protocol](../edelman-breakthrough/operations-protocol.md) · [Replay runner](../../examples/edelman_studio_stability.py)

| Measure | Archived result, recomputed | Fresh production replay |
| --- | ---: | ---: |
| Synthetic disruptions | 180 | 180 |
| Stable minimum wage and 2% edit-first at equal coverage | 156 | 156 |
| At least 10 edits avoided for at most $25 within those pairs | 71/156 | 71/156 |
| Median reduction and extra modeled wages within those pairs | 12 edits, $11.90 | 12 edits, $11.90 |
| Exact price quotes for at least 10 fewer edits, at the same coverage | 143/149 applicable | 145/149 applicable |
| Median modeled cost of those quotes | $9.02 | $9.02 |
| Worker-first and edit-first both optimal with equal coverage at the same 2% cap | 81/156 | 155/156 |
| Fewer affected employees and more assignment edits in those worker-first comparisons | 40/81 | 96/155 |

The fresh replay agreed with previously archived production solves on 156 stable-wage optima, 24 stable-wage infeasibilities and 156 edit-allowance optima. There were independent archived CP-SAT proofs for 114 stable-wage optima, 24 stable-wage infeasibilities, 81 worker-first objective tuples and 143 ten-edit quotes. The completed proofs agreed. The replay reproduced every one of the 40 historically cross-checked comparisons with fewer people affected and more edits, and all four ten-edit infeasibilities. The archived independent solver left 75 worker cases and two applicable ten-edit quotes unresolved. New production optima in that group were independently recounted from the chosen assignment rows. Those additional optima have only the production solver's optimality proof. The fresh run took 46.6 seconds on the local arm64 Mac. Median times on proved cases were 38 ms for stable wages, 41 ms for allowance edit-first, 88 ms for allowance worker-first and 42 ms for the edit quote. The one fresh timeout was worker-first in `208-increase` after its two-second deadline. Live product comparisons use a shared 20-second deadline and may return unresolved points. [Replay runner](../../examples/edelman_studio_stability.py)

Case `213-absence` fully covered demand under both choices. Edit-first made 76 edits affecting 21 employees at $1,380.07. Worker-first made 80 edits affecting 17 employees at $1,379.38. Both solutions minimize their specified disruption measure within the same 2% cap and protect the same commitments. Reaching fewer people can concentrate changes among those whose schedules do change.

The smaller case `197-absence` illustrates a marginal price a manager can interpret. Minimum wages were $370.21 with 24 edits affecting nine employees. At the 2% cap, edit-first cost $375.19 with 18 edits affecting nine employees, and worker-first cost $376.50 with the same 18 edits affecting seven employees. The exact ten-edit quote under the full approved cap cost $382.46 with 14 edits affecting seven employees. All four covered demand in full. The same-cap worker-first choice spent $1.31 more to reach two fewer people in this fixture.

## Model and product acceptance

Let R be the exact assignments in the approved parent and P the new candidate assignments. A candidate includes worker, site, role, active coverage interval and paid interval. Each xₛ ∈ {0, 1} indicates a selected candidate. An unchanged assignment matches those seven identity fields. An approved protected assignment also requires the approved wage rate. A rate-only change leaves assignment identity unchanged.

- Reconciled wages W equal the sum of paid minutes × hourly wage in cents for selected assignments, plus approved outstanding cancellation pay C. A cent-minute is one sixtieth of a cent. All comparisons use integer cent-minutes.
- Additions equal the count of selected assignments in P outside R. Removals equal the count of prior assignments in R less the selected assignments in R. Edit count E is the sum of additions and removals. A replacement can create two edits. Retention T counts the intersection of selected assignments and R.
- For each worker i, yᵢ equals 1 if any addition or removal affects them. The model constrains yᵢ above every addition xₛ and possible removal (1 − xₛ) for that worker, and below their sum. A prior assignment absent from P fixes yᵢ = 1. The sum A = ∑ᵢ yᵢ counts unique affected employees.
- Changed shift time is the total time in the symmetric difference of each individual's old and new paid-time interval unions. Swapping roles with identical paid hours affects an employee and creates edits, with zero changed paid minutes. Paid minutes, edits and affected employees each answer a separate operational question.
- The product comparison holds required coverage, protected commitments, availability, eligibility, nonoverlap, rest and applicable paid-time ledgers fixed. Cancellation obligations continue to count under any alternative. The named solver supports explicit authorized shortages through a weighted-shortage first objective. The guided comparison is restricted to required coverage. For the archived authorized-shortage research cases, a ten-edit quote requiring worse coverage was recorded as infeasible at the reference coverage.

| Alternative | Exact method, in objective order | Authorization |
| --- | --- | --- |
| Minimum wages with a stability tie-break | Minimize (W, E) lexicographically | Retains the approved cap. If the cap is infeasible, the read-only workflow can show the floor and indicate whether an exact hypothetical assignment witness was independently checked. |
| Minimum edits | Minimize (E, W) lexicographically | Uses the entire approved cap. The additional 2%, 5% and 10% edit-first comparison points never exceed that cap. |
| Minimum affected employees | Minimize (A, E, W) lexicographically | Uses the approved cap, unless the caller asks for an explicitly stricter bound. |
| Lowest wages at a maximum number of affected employees | Add A ≤ a, minimize (W, E) | Uses the requested integer employee limit and approved cap. |
| Lowest additional wages to keep a selected number of assignments | Add T ≥ t, minimize (W, E), subtract stable minimum wages | Uses the requested integer retention threshold and approved cap. |

A point with optimal solver status establishes the ordered objective for its stated constraints. Worker-first is nondominated in wages, edits and affected employees within its stated feasible set. Wage and edit anchors have a two-dimensional lexicographic guarantee. The comparison reports whether any returned point dominates another in the displayed dimensions. A percentage-cap sweep samples the feasible trade-off. It cannot certify a complete frontier or establish nondominance on retention or changed shift minutes. Cross-validation of the enumerated fixture and another solver is identified separately from the production feasibility receipt. A solver limit is displayed as unresolved. [Named solver](../../src/planning_engine/named.py) · [Comparison implementation](../../src/planning_engine/frontier.py)

The production receipt rebuilds coverage, wages, eligibility, paid-time limits and commitment counts from the approved input and emitted assignments. It checks the target and the exact additional-wage ceiling, and recounts retained assignments, moves, affected employees and changed minutes. An over-cap witness, when verified, is read-only and uses the exact quoted floor. Switching the budget and publishing remain distinct confirmations. Named repairs from the guided workflow also verify the trace fingerprint and exact employee, location and interval fields against the confirmed availability change. The saved provenance and approved workbook carry that trace. [Independent verifier](../../backend/decision_verification.py) · [Workbook export](../../backend/workforce_export.py)

The targeted regression run passed **181 tests**. Eight new small instances exhaustively enumerate physical assignments and compare **88** solver outcomes under worker-first, employee caps, retention requirements and combined targets. They exercise strict and explicitly authorized soft coverage, concurrent eligibility, paid wages and cancellations. A separate test checks overlapping paid intervals and role-only changes. The API test starts from an approved schedule, confirms a guided absence and releases just the affected commitment. At a $315.00 cap, the $331.25 minimum is infeasible under the approved cap and has an independently reconciled hypothetical witness. At $331.25 with $11.25 in cancellation pay, the three added alternatives attain mandatory coverage with two edits and two affected employees. A limit of one affected employee is infeasible. Comparison leaves the original workbook intact. The accepted worker-first repair keeps the unrelated commitment and records the stable counts and guided requirements in the downloadable workbook. [Independent and API tests](../../tests/test_studio_stability.py)

The synthetic cohort establishes modeled wages, coverage and disruption under its stated policies. Independent optimality comparisons cover only the completed cross-checks. Employee well-being, fairness, effects on payroll or service, and interactive solve times at real operating scale remain unmeasured.

## Reproduce the replay

Use the repository research environment with the SciPy/HiGHS, pandas and prior OR-Tools dependencies available. The replay itself compares production with the archived CP-SAT receipts and does not launch a new CP-SAT solve.

```sh
PYTHONPATH=.:src OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 \
  python -m examples.edelman_studio_stability \
  --archive outputs/local-evidence/edelman-breakthrough/operations/repair-held.json \
  --out outputs/local-evidence/edelman-evidence-first-decision-studio/stability-replay.json
```

| Receipt | SHA-256 |
| --- | --- |
| Raw archived comparison | `29410c7e81017ca6db884544c508bb0c44edfeeeade2359a293469333399c1ec` |
| Frozen development and held fixture manifest | `66c4dfaf749b0404f837195a0bcefec9d04c972cfd3085cd132c346e9851c69f` |
| Frozen protocol | `3ded2fba67d92239933584c0146039ab5bd635b1e161205f9fe056064de518b2` |
| Fresh local replay including measured runtimes | `96e5bc2dfa88126a10c4b53e2582fecdf9d06a18fbe49313315f70ba05f1c633` |
