# Why the 16 KAHO coverage shortfalls occurred

The published employee-day locks explain all **233** uncovered staffing units across the **16** restricted instances that could not reach full coverage. A separate daily maximum matching produced an exact lower bound equal to the prior CP-SAT optimum in **all 18** cases. Geriatrics Normal and Absence are fully covered. Across the 16 shortfalls, 176 units follow from individual coverage rows with too few eligible staff. A further 57 follow from the same eligible employees being counted against competing rows on one day. These are capacities under the **restricted hard-`Min` formulation**. The KAHO authors treat coverage as a weighted soft constraint in their original benchmark. [Publisher's dataset descriptions](https://gent.cs.kuleuven.be/nurserostering.html) · [Original authors' constraint definitions, sections 2.3 and 2.4](https://patatconference.org/patat2008/proceedings/Bilgin-WA3b.pdf)

## Audit of the source and the adapter

| Component | Reconciliation |
| --- | --- |
| Demand and dates | Read all 6,369 dated requirements from the pinned data set 1 archive with exactly 8,198 units at the published `Min`. Each requirement uses the published skill and complete set of interchangeable shifts. No `(day, skill, shift)` is shared between requirement rows, so a worker can fill at most one of the units per day. Checked the inclusive date window, opening weekday, 19,874 shift/lock/coverage `DayIndex` values and 888 employment date indices. |
| Staff and qualifications | Imported each published employee ID, listed primary or secondary skills and employment windows. Checked every covered assignment against its dated skill and shift. No assignment choice uses an undeclared skill or falls outside employment. The staffing pool with one shift per worker per day meets every capacity bound before applying locks. |
| Availability and commitments | Each lock preserves the source shift on that employee-day, or keeps the day off when no paid shift is supplied. A locked `SkillTypeID = -1` supplies no role. For this adaptation the fixed shift counts against coverage only when the employee qualifies for a defined role for that shift and day. Mining the raw files yielded either one compatible role or none for every such locked paid shift. The shifts with no role still use up that employee-day. The audit preserves the publication's locks and each immutable preassignment. In the 18 files every mandatory paid in-horizon assignment was already on a published locked day. |
| Shift and overlap | Parsed minute-aligned civil start and end, extended overnight shifts to the following day and kept source `JobTime` as a separate paid-minute value. The model preserves adjacent boundary assignments and rejects physical overlap on its civil wall-clock convention. It does not price break premiums or model an offset transition. The boundary filter removes 28 assignment options and changes no minimum shortage. The daily capacity certificates also precede all inter-day overlap constraints. |
| Attributes outside the restricted formulation | `Norm`, `Max`, row weights, primary-skill preference, work/rest penalties, partial-break flexibility, job-time agreements and holiday credits, absence/assignment requests, contract counters, series and succession are outside this objective. There are 495 raw `Max = -1` rows and one `Norm` different from `Min`. The hard coverage experiment uses `Min` alone. Data set 2's experience rules are outside the comparison. |
| Baselines | The separately provided Normal output is the common comparator for its ward. The published scenario sample is compared on its own. Both sets of paid source rows and their in-horizon filtering matched the original driver. Each Normal sample needs changes to meet the corresponding Absence input's locks. Its release provenance as the original roster before the disturbance is unverified. |
| Translation | An independent raw-XML parse used a separate implementation and produced exactly the existing adapter's 62,650 candidate choices, dated requirement-to-worker neighborhoods, historical boundary rows, frozen paired employee-day keys and normalized paid reference assignments. |

There are two source-format irregularities. Of the 18 original XML files, 13 validate as published against the authors' downloadable XSD. The three Emergency files and Psychiatry Normal place `ConstraintSets` after `Employees` and `Weights`. Psychiatry Absence also places `Schedule` after the definitions. Reordering only those elements on copies made all five schema-valid; the production driver and independent audit both read the original byte-identical files by element names. Psychiatry Absence contains one exact duplicate employee-day lock; set membership makes it idempotent. No audited shortfall changed when checking those formats. [Official schema link](https://people.cs.kuleuven.be/~pieter.smet/nurserostering/) · [Pinned source archive](https://codeload.github.com/psmet1/nrp/zip/269a7a302b1c5f59f4938d7e2a26d1421a159a39)

## Exact lower bounds and case-level root causes

Each demand unit is a node connected to the distinct people who can cover its exact day, skill and compatible shift set. Each person is available to at most one demand unit per day. For each day, a matching is built by augmenting paths. Alternating reachability from the unmatched units yields a certificate with a set of demand units and a smaller set of eligible employees. Their difference equals that day's deficiency. The matching enforces within-day limits and omits inter-day choices, which makes the sum of daily deficiencies a lower bound for any complete restricted roster. The observed CP-SAT rosters attain every lower bound. A fresh SciPy/HiGHS model of complete rosters independently reaches the same 18 floors. [Independent comparator](stability.md)

Diagnostic capacity graphs progressively introduce headcount, listed qualifications, employment dates, published locks, immutable preassignments and fixed boundary shifts. There is no shortage before introducing locks even after restricting to declared qualifications and employment. The locks introduce every unit of the deficit. The immutable preassignment pass and boundary restrictions add zero. The pre-lock graph is solely a causal capacity check. The comparison rosters keep all locks and hard staffing targets. Individual row deficiencies plus the extra shared-staff deficiencies equal the exact bound. They are diagnostics of the same shortage and do not identify a single optimum list of rows to leave short.

| Ward and scenario | Horizon, employees, shifts | Locked off / paid | Min demand / optimal covered | Row deficit + shared pool | Largest deficient day and cut |
| --- | --- | ---: | ---: | ---: | --- |
| Emergency Normal | Dec 3–30, 2007 · 27 · 27 | 123 / 0 | 430 / 423 | 1 + 6 | Dec 25, 14 units share 11 eligible employees. |
| Emergency Overload | Same | 123 / 0 | 514 / 493 | 1 + 20 | Dec 25, 17 units share the same 11 employees. Source raises 84 minima under unchanged locks. |
| Emergency Absence | Same | 292 / 313 | 430 / 420 | 10 + 0 | Dec 25, four skill `178` shift rows have no eligible employee after the locks. |
| Geriatrics Normal | Feb 25–Mar 23, 2008 · 21 · 9 | 235 / 76 | 236 / 236 | 0 + 0 | Complete verified roster. |
| Geriatrics Overload | Same | 235 / 76 | 284 / 276 | 8 + 0 | Mar 1 illustrates the bound, four required skill `187` positions on shift `566` have three eligible employees. Eight individual dated rows contribute one unit each. |
| Geriatrics Absence | Same | 308 / 220 | 236 / 236 | 0 + 0 | Complete verified roster despite 217 added locks. |
| Meal Preparation Normal | Feb 1–29, 2008 · 32 · 9 | 213 / 88 | 352 / 349 | 3 + 0 | Feb 2, source shift `565` calls for five skill `181` staff and has four. |
| Meal Preparation Overload | Same | 213 / 88 | 410 / 391 | 19 + 0 | Feb 2, two skill `181` shifts together need 12 staff and can use nine, with each row already short individually. |
| Meal Preparation Absence | Same | 443 / 334 | 352 / 349 | 3 + 0 | The same 3-unit floor persists. Feb 2 retains the five-versus-four limit on skill `181` for shift `565`. |
| Psychiatry Normal | Dec 1–31, 2007 · 19 · 14 | 64 / 0 | 248 / 241 | 7 + 0 | Dec 7, skill `175` shift `494` needs one employee and has zero. Seven individual days have a one-unit shortage. |
| Psychiatry Overload | Same | 64 / 0 | 307 / 300 | 7 + 0 | Dec 7 retains the same zero-option row. Added demand elsewhere does not raise the floor. |
| Psychiatry Absence | Same | 259 / 212 | 248 / 241 | 7 + 0 | Dec 7 retains the same zero-option row. The 7-unit floor persists under the changed source locks. |
| Reception Normal | Apr 14–May 25, 2008 · 19 · 19 | 148 / 207 | 432 / 403 | 18 + 11 | May 12, nine rows call for 13 staff and can use only one employee. |
| Reception Overload | Same | 148 / 207 | 531 / 489 | 24 + 18 | May 12, the corresponding nine rows require 16 staff and still share one employee. |
| Reception Absence | Same | 337 / 387 | 432 / 401 | 31 + 0 | May 12, 13 requested units share one employee. The same day's shortages are already proved by separate rows after the new locks. |
| Palliative Care Normal | Dec 31, 2007–Mar 30, 2008 · 27 · 23 | 462 / 0 | 857 / 845 | 11 + 1 | Jan 1, four demand units and two qualified employees in the deficient subset. One row has no eligible worker and three skill `369` rows compete for two people. |
| Palliative Care Overload | Same | 462 / 0 | 1042 / 1030 | 11 + 1 | Jan 1 has the same four-versus-two cut. Higher demand on other rows leaves the exact floor unchanged. |
| Palliative Care Absence | Same | 1260 / 1049 | 857 / 842 | 15 + 0 | Jan 1, skill `370` shift `447` and skill `369` shift `817` have zero candidates. Fourteen dates have a deficiency. |

The raw receipt includes all **124 deficient day-cases**, each source row number, skill, full shift set, employee availability count and local capacity. The Absence minimum rows match Normal exactly in all six wards. The Overload minimum rows increase in all six wards, while Normal and Overload have the same locks in each ward. Source request lists do change in some pairs, including Meal Preparation and Psychiatry, and those soft differences remain outside this restricted comparison. The normalized comparison retains identical cases and source locks regardless of policy. None of these findings establishes original-objective standings, hospital adoption or achievable coverage after real operational intervention.

## Reproduce

Use the exact pinned archive, local `xmllint` and the result file from the original CP-SAT runner. Save the public XSD beside the receipt. The audit checks its SHA-256 before validation. The archive stays in ignored local storage. The old comparison ran with the same source file contents and its saved optimum provides the upper-bound witness. [Original comparison and archive digests](../edelman-evidence-first-decision-studio/external.md#reproduction)

```sh
python -m examples.edelman_kaho_capacity_audit \
  outputs/local-evidence/edelman-evidence-first-decision-studio/external/kaho-pinned.zip \
  outputs/local-evidence/edelman-evidence-first-decision-studio/external/kaho-comparison.json \
  outputs/local-evidence/edelman-external-validation/kaho-capacity-audit.json \
  --schema outputs/local-evidence/edelman-external-validation/kaho-data1.xsd
```

The final `kaho-capacity-audit.json` has SHA-256 `eda1f8eaa15f7506cbcea0baeb06e2aab03a35ecb0b2dbd4bdb523517864f474`. The separate public schema has SHA-256 `e7279d9fb2d20efad3a92047f4a736eda3b4d333a98ec9bdd36768f7479c0bca`. [Public data set 1 XSD](https://people.cs.kuleuven.be/~pieter.smet/nurserostering/files/dataset1/XMLModel.xsd)
