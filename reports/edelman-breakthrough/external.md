# External mathematical benchmarks, staffing and service

Three findings qualify the competition story. The extended nurse-roster test showed why verifying an optimum against the actual rules matters. At exactly equal modeled spending, uncertainty-informed allocation reduced total shortages on two public demand histories, while peak frequency and service results were mixed. None of these experiments observes savings, payroll changes or customer waiting time.

## External nurse-roster verification

INRC-II uses organizer test weeks with published staffing minima and skills. The earlier adapted objective uses fictional wage rates and one-hour shift surrogates. This sprint re-ran the named product MILP and integral flow and reconciled both against saved product objectives for **30/30** weeks. The integral flow corroborated the paid costs of 21 historically time-limited CP-SAT incumbents. [Organizer data](https://mobiz.vives.be/inrc2/?page_id=20) · [Historical comparison](../edelman-research-and-impact/external-optimizer.md)

The extension added each original H3 shift-type successor rule between dates inside the week. Both a separately formulated HiGHS MILP and CP-SAT proved identical optima on **30/30** instances. Each incumbent passed coverage, eligibility, nonoverlap, H3 and exact cost checks. All 30 original restricted flow rosters violated an H3 transition. Seven weeks could meet H3 at the old minimum wage with different assignments. The other 23 required a positive modeled premium. The premium across all 30 ranged from $0 to $2.75 with a $0.50 median.

| Scope | Checked instances | Exact objective agreement | Median observed method time |
| --- | ---: | ---: | --- |
| H1/H2/H4 recheck | 30 | 30 | Product 35.98 ms, flow 0.72 ms |
| H1/H2/H3/H4 within week | 30 | 30 | CP-SAT 56.26 ms, HiGHS 13.00 ms |

CP-SAT received independently computed daily relaxation bounds and a flow assignment hint. The hint cannot establish feasible H3 transitions or proof. The HiGHS model used separate pairwise incompatibility rows and no such bounds or hints. The H3 check excludes prior-week transitions, sequential decision history and contract soft penalties. These are restricted wage objectives, with no official competition score or generalized solver speed comparison. [Organizer rules](https://mobiz.vives.be/inrc2/wp-content/uploads/2014/10/INRC2.pdf) · [Protocol](external-protocol.md)

## Historical synthetic repair objective follow-up

The original 108-case study had 18 CP-SAT nonproofs. Seventeen occurred in the wage phase after coverage was proven, while one stopped in the disruption phase. The follow-up validated the original product rosters and queried whether a strictly better integer assignment existed at each conditional objective tier.

CP-SAT independently established **18/18 original compared objective sets**. It proved **15/18** for the stronger full lexicographic contract including assignment stability at tied minimum wages. Stability ties remained unproved in wage-first cases 51-absence, 51-multiple_absence and 51-cap. Of 54 improving-region checks, 51 were proved infeasible and three returned unknown under the six-second phase limit. No feasible counterexample was found. This is retrospective certification on the original fixtures. [Protocol](external-cpsat-protocol.md)

## Equal-spend forecast-to-capacity decisions

A new retrospective test used 24 rolling weeks per dataset from February through August 2018 for Seoul and 2011 for retail. The calendar blocks precede the prior eight-week test. Each policy saw the same 12 completed weeks at each origin. The capacity decision uses fixed four-hour anonymous blocks, an hourly pay assumption of $20, nominal throughput of 100 rentals or three invoices per worker-hour, and an open-hours floor. Wages match exactly week by week across policies. At the prespecified 115% budget, the equal-cost exposure is $638,800 over 24 Seoul weeks and $70,720 over 24 retail weeks.

| Dataset and policy | Total shortage worker-hours | Hours short at least two workers | Hourly p90 shortage | Worst hourly shortage |
| --- | ---: | ---: | ---: | ---: |
| Seoul, weekly seasonal lag | 11,086 | 1,653 | 9 | 30 |
| Seoul, four-week mean | 10,479 | 1,718 | 8 | 24 |
| Seoul, empirical q80 | 10,500 | 1,775 | 8 | 20 |
| Seoul, scenario mean loss | 10,561 | 1,777 | 8 | 20 |
| Retail, weekly seasonal lag | 867 | 219 | 2 | 8 |
| Retail, four-week mean | 822 | 205 | 2 | 8 |
| Retail, empirical q80 | 825 | 200 | 1 | 8 |
| Retail, scenario mean loss | 811 | 206 | 2 | 8 |

Scenario mean loss reduced summed shortages by 4.7% in Seoul and 6.5% in retail relative to weekly seasonal lag at identical paid hours. The paired weekly differences were −21.88 worker-hours in Seoul (95% moving-block interval −58.38 to −4.96) and −2.33 in retail (−3.83 to −1.38). Seoul's four-week mean had the lowest total shortage of the four policies at the primary budget. The scenario objective reduced the worst Seoul shortage by ten workers while increasing severe hours by 124. Retail's worst shortage stayed at eight.

At the 100%, 115%, and 130% tiers, scenario mean loss versus lag yielded Seoul shortages of 13,035 / 13,295, 10,561 / 11,086 and 8,439 / 9,207. The retail comparisons were 1,090 / 1,122, 811 / 867 and 619 / 695. Exact separable exchange certificates passed on all **576** policy-week-budget allocations, and **10** separate small integer DP checks matched the allocator. The certificates cover the stated objective. Demand and staffing assumptions remain uncertain. [Protocol](external-protocol.md) · [Seoul source, CC BY 4.0](https://archive.ics.uci.edu/dataset/560/seoul+bike+sharing+demand) · [Retail source, CC BY 4.0](https://archive.ics.uci.edu/dataset/352/online+retail)

## Retail modeled service at the same spend

The follow-up simulated **4,608** trajectories at the $70,720 modeled 24-week spend with identical paid hours and paired random draws. It conserved volume on every path and matched independent constant-capacity FCFS on **48** reference trajectories. Actual arrival times within hours and work durations are unobserved. The simulation treats each qualifying invoice as a job, uses the same 08:00–20:00 service calendar and assumes means of 15, 20 or 25 minutes with lognormal variation. The 20-minute nominal corresponds to three invoices per worker-hour. The weekly queue carries backlog through closed hours and includes jobs that never start in the denominator.

| Mean duration | Lag starts within ten minutes | Scenario starts within ten minutes | Lag p95 wait, min | Scenario p95 wait, min |
| --- | ---: | ---: | ---: | ---: |
| 15 minutes | 48.16% | 50.77% | 244 | 180 |
| 20 minutes | 23.71% | 22.58% | 1,249 | 1,152 |
| 25 minutes | 10.13% | 9.09% | 1,742 | 1,690 |

At the nominal mean, scenario allocation reduced ending unfinished jobs from 18.6 to 12.8 per week, while the paired first-start change was −1.32 percentage points (95% moving-block interval −3.89 to +0.43). Under the slow assumption every alternative started fewer jobs within ten minutes than the weekly lag. Lower shortages can coexist with a lower chance of meeting a deadline once work carries over. [Service protocol](external-service-protocol.md)

## Public benchmarks available for a stronger follow-up

| Source | Observed or original data | Decision evidence still missing |
| --- | --- | --- |
| Danish nurse rostering, 12 real instances across two wards | Ward-specific needs and real horizon-to-horizon changes such as nurse requests. Authors report use of their own method in two wards. Archive v6 is CC BY 4.0 per Zenodo and DataCite metadata. | Availability semantics, revisions, chosen rosters, disruptions and payroll need an applicability audit. No raw records fetched. [Dataset](https://zenodo.org/records/4004800) · [Authors’ method](https://orbit.dtu.dk/en/publications/a-flexible-mixed-integer-programming-based-system-for-real-world-/) · [Rights](https://api.datacite.org/dois/10.5281/zenodo.4004800) |
| CMS Payroll-Based Journal employee-detail public-use file | Daily payroll-backed hours by facility, system employee code, job and employment type. Daily census is available separately. CMS terms permit general reuse of U.S. government works subject to any dataset-specific terms. | Hours worked provide no advance availability, exact assigned shift times, wages, cancellations, manager time or outcomes. An absent code on a day cannot establish a disruption. No raw records fetched. [Dictionary](https://data.cms.gov/resources/payroll-based-journal-employee-detail-nursing-home-staffing-data-dictionary) · [Methodology](https://data.cms.gov/resources/payroll-based-journal-methodology) · [CMS terms](https://data.cms.gov/about) |
| Swiss MatchRN, 26-hospital study | Self-reported shift sequences and last-shift staffing, workload and patient context. CC BY 4.0 per Zenodo and DataCite. | One week of self-reported shifts per responder and one workload response. No prospective roster, changes, wages, availability or complete time series. No raw records fetched. [Dataset](https://zenodo.org/records/15248072) · [Study](https://pmc.ncbi.nlm.nih.gov/articles/PMC12538485/) · [Rights](https://api.datacite.org/dois/10.5281/zenodo.15248072) |

The Denmark archive is the strongest identified candidate for actual scheduling inputs. Verify the authors’ constraint formats and identify unsupported requirements before modeling. CMS hours and census can challenge payroll assumptions. Swiss workload data can challenge measurement choices. Measuring reactions to actual disruptions, payroll and service requires an authorized shadow partner with original-versus-repair records.

## Independent implementation challenge

The first sprint verifier accepted a paid role shift at an unrelated site and date, a missing coverage grid, a scheduled-count contradiction, negative claimed commitments, and a false named weekly-paid ledger. The final verifier passed both valid control decisions and rejected all ten intentionally inconsistent cases. The final probes include a changed named committed-wage field and three controls that were already rejected in the initial audit. Dedicated tests also verify that two short shifts cannot substitute for one uninterrupted coverage requirement, geometry rather than wage repricing determines an assignment edit, outside-plan evidence is not itself rescheduled, and minimum rest is measured in elapsed time across daylight saving. The gate verifies feasibility and accounting for the supplied specification. Optimality remains a separate proof. [Probe program](../../examples/edelman_breakthrough_external_verification.py) · [Targeted tests](../../tests/test_breakthrough_independent_verification.py)

On a separate set of ten phrases, four initially returned a wrong planning artifact, including two cached artifacts. A missing-date forecast also persisted two runs. The updated router returned no artifact, action, new run or approval on those ten phrases and three further budget-scope checks. The positive budget control compared shared and per-site full-coverage floors without selecting either scope. Negated and freeform alternatives stayed unresolved. A forecast prefaced by “I do not need a staffing plan” still receives a conservative second-operation block. The unsupported queue extractor also records an inclusive comparison for some strict wording. These are bounded checks and do not establish a general conversational safety rate.

An offline scoring sensitivity restored the explicitly requested site and date in the annotation of eight blocked queue cases. No request, response or original score was overwritten. Exact turns change from 128 to 136 in B, 118 to 126 in D and 182 to 190 in E on the same 190 turns. This removes a projector-versus-gold mismatch, without scoring stricter mathematical comparators, measuring new executions or adding independent human evidence.

## Reproduction

Use Python 3.12 and the optional existing OR-Tools 9.14.6206 cache for math rechecks. Use fresh output paths and read the original public archives from their source links. The loader checks archive hashes. Local outputs are under the project evidence directory for this sprint, in the external subdirectory.

```sh
export OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1
export PYTHONPATH=src
python -m examples.edelman_breakthrough_external_inrc --archive /tmp/inrc2.zip \
  --history outputs/local-evidence/edelman-research-and-impact/adaptive/inrc2-cases.jsonl --out /tmp/inrc.json
python -m examples.edelman_breakthrough_external_cpsat \
  --held outputs/local-evidence/edelman-grand-challenge/disruption/held.json --out /tmp/cpsat.json
python -m examples.edelman_breakthrough_external_forecast --seoul /tmp/seoul.zip \
  --retail /tmp/retail.zip --out /tmp/forecast.json
python -m examples.edelman_breakthrough_external_service --retail /tmp/retail.zip \
  --forecast /tmp/forecast.json --out /tmp/service.json
```

The four result files preserve every comparator result and applicable pre-run SHA-256. There were no new dependency or model downloads, external inference or service charges.
