# Judge demonstration and independent presentation review

**Question.** How much does it cost to protect employees’ schedules when unexpected staffing disruptions occur?

**Setting.** In this fictional training facility, two coaches become unavailable after roster approval. The manager must cover every class, keep existing commitments where possible and stay within an approved wage cap. Show the workspace decision, the exact costs and what changes on the schedule before introducing the analysis.

## Three-minute presentation

| Time | Display and plain-language explanation |
| --- | --- |
| 0:00–0:25 | Open the approved named roster and highlight its protected commitments and $320 starting modeled wages. “Two coaches cannot work. Which promises actually need to change, and what will it cost to keep the classes staffed?” |
| 0:25–0:55 | Show both dated absences and their exact scope. Review the two commitments that now conflict. The manager authorizes $11.25 and $8.75 cancellation pay with an explicit release review. Show the unrelated commitment, which stays protected. |
| 0:55–1:30 | At $354.99, show the verified budget conflict with coverage unchanged. Separately authorize $355.00. “For these rules and this fictional roster, that's the lowest feasible total. It includes $335.00 in staffed work and $20.00 in cancellation pay.” If time permits, show the separate earlier anonymous $314.99 → $315.00 test and label it an initial role-level plan. |
| 1:30–1:55 | Compare verified alternatives. At $355, the employee-first repair leaves zero uncovered worker-intervals, affects three employees and records four additions/removals and ten changed paid hours. It retains the unrelated protected commitment. The boundary case gives equal cost and edit counts for the two displayed policies. Approve the current decision and open the workbook receipt. |
| 1:55–2:35 | Show a paired result across 180 synthetic disruptions with 156 comparable stable-wage plans. Compare the same service and protections. In 71 of those 156, a policy allowing up to 2% more wages avoided at least 10 assignment edits for $25 or less. Among 143 exact quotes for 10 fewer edits, the median additional modeled cost was $9.02. Show the failures and the reason comparisons exclude 24 cases. |
| 2:35–3:00 | Close with the managerial choice. Minimizing affected employees sometimes meant more individual assignment edits, so the manager chooses what stability means under the same service rules. The mathematical engine checks the result. The same decision is usable with model assistance disabled. Synthetic figures describe this case and these comparisons. Authorized operational impact remains to be measured. |

Show the approved scope and proof status next to the figures. If a selected point or budget floor is unresolved or only feasible, read that status aloud and share the receipt. Keep ordinary confirmation and authorization visible. The original anonymous floor precedes the named $320 roster and the $355 repair floor. Distinguish the two absences, changed assignment additions/removals and independently calculated affected employees. Never infer the latter from the count of absent employees. At the verified named floor, `$355.00 − $20.00 = $335.00`, and `$355.00 − $320.00 = $35.00` is the difference from the original modeled roster, including cancellation pay. [Synthetic replay and workbook fields](../edelman-competition-validation/flagship.md)

## Rehearsal from a blank workspace

1. Start the local application with external inference and Gemini disabled. Generate the four fictional inputs and an API receipt from the integration runner below. Record the exact source and browser versions and use a disposable local database.
2. Import the fictional business configuration and demand, approve the input, run the $314.99/$315.00 checks, import the workforce and availability, and approve the $320 roster with its three required protected assignments. The [step-by-step fixture walkthrough](../edelman-competition-validation/flagship.md) identifies all fields and source files.
3. Open the saved roster, select **Ask about this roster**, then use **Open disruption studio**. Set the two missing-person dates, verify each affected assignment, authorize only the two releases, and retain the third. Record the normalized scope, reviewed revision and release amounts.
4. Compare the $354.99 and $355.00 decisions and review the verified alternatives offered by the candidate. Record separate budget, weekly and assignment obligations, including cancellation pay where the export exposes it. Approve the selected current plan and verify the downloaded workbook against the saved verified plan. Check that later edits require a fresh review.
5. Mark an engineering replay as passed only after every live step and its receipt agree. If the candidate cannot support the live run end to end, the verified frozen walkthrough is a labelled demonstration fallback. Archive the failed step, actual state and app revision. Use the candidate’s own regression and release report for its current execution status.

```sh
python -m examples.edelman_grand_workflow --fixtures --out outputs/local-evidence/edelman-evidence-first-decision-studio/presentation-fixtures
python -m examples.edelman_grand_workflow --out outputs/local-evidence/edelman-evidence-first-decision-studio/presentation-model-free-api-replay.json
```

The existing entry-point replay uses no local model, starts from a temporary database, tests the original structured/rules pathways, and checks the approved workbook. The November 25 final replay matched the earlier receipt byte for byte. It verified the $315 floor, the $355 full-coverage floor for both repair objectives, four edits and the preserved unrelated commitment. Its SHA-256 is `340991c7dc309286c1d9f6c73b60e9cbe89e66388a6fdb57994cff16b95aa76a`. The final guided Chromium flagship also passed in both the development and built applications. These engineering runs establish the walkthrough and its arithmetic. [Regression receipts](claims-and-release.md#fresh-regression-receipts)

## Evidence to show when asked

| Finding | What earns credit and where it stops |
| --- | --- |
| 180 synthetic events, 156 same-coverage comparisons | Both exact production policies returned solutions in 156 events, with full coverage in 154 and 24 proved infeasible. The stable least-wage comparator broke wage ties with lower disruption. Keep those 24 visible in the denominator story. |
| 71/156 favorable cost/edit outcomes | The policy with up to 2% more modeled wages avoided a median 12 edits for a median $11.90 more, with at least 10 edits avoided for at most $25 in 71 cases. Use the actual paired counts. |
| 143 exact ten-edit quotes at median $9.02 | The target applied in 149 of the 156 cases. Four were proved infeasible and two remained unresolved. The feasible price range was $1.43–$54.60 and 132/143 quotes cost at most $25. |
| 40 worker-versus-edit disagreements | Both alternatives were independently proved in 81 cases. In 40, prioritizing fewer affected employees reduced the people affected while increasing assignment edits. An expensive or infeasible 95% assignment retention goal is also informative: that target was infeasible in 105/156 cases. |
| A result where planning ahead did not win | In a separate synthetic spend-matched test, expected/severe-first planning had 15 severe events versus 14 for forecast-plus-repair, with nearly equal mean modeled wages. The 11-event broader-spend policy also cost $6.33 more on average. This is a reason to keep real cost and coverage visible and to avoid claims of uniform dominance. |

Use those as synthetic results of the documented comparisons. For any new or external result, show its compatible constraints, comparator, denominators, verified objective and whether wage assumptions are hypothetical. Applied shadow evidence requires an authorized partner, and actual savings require realized measures. [Breakthrough operational results](../edelman-breakthrough/operations.md) · [Shadow pilot and adoption requirements](study-and-pilot.md#partner-packet-for-a-single-site-training-facility)

## Nontechnical review

Ask a reviewer outside development and operations research who has not seen the walkthrough to watch once, with no prebrief and no inline corrections. Provide the 3-minute delivery and one takeaway slide or its equivalent visible view. The reviewer records initial written answers before discussion. Use team rehearsal and release notes for product defects, and obtain faculty guidance before treating any reviewer material as research or reporting human data externally.

| Prompt for the reviewer | A response the presenter needs to make possible |
| --- | --- |
| Why is the manager using this? | Two people cannot work after approval. The manager needs a compliant repair with covered classes, protected promises and a stated budget. |
| What does $355 mean and why did the lower cap fail? | It is the minimum feasible total for this scenario, including $20 of cancellation obligations, while covering all required classes. The lower cap was short under the same protected rules. |
| What changed for employees and what stayed in place? | Two absences trigger two reviewed releases. The unaffected commitment survives. Four edits count two additions and two removals, affecting three employees in total. |
| Can the least-wage and least-disruption plans be the same? | Yes, they tie at this cap in this example. Other modeled cases show additional spend or distinct impacts on workers. |
| What was actually measured? | Product behavior and matched synthetic schedules. Real planning speed, attendance, payroll changes and business outcomes are still pending. |
| What is the manager’s choice? | Which verified repair or bound to approve under the same coverage and protections. Optional model help has no authorization power. |

The presentation owner records date, reviewer’s independence, release and slide/view identifier, exact runtime, any number or concept misunderstood, correction made and replay disposition. Target correct understanding of the business problem, budget/cancellation, remaining protection and the limits of impact evidence. Record any wrong inference about real savings or required AI use as a blocking communication defect until clarified and retested. No independent reviewer completed this check in this preparation.
