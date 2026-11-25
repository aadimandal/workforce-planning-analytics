# Independent comparative study and shadow pilot

## Human-participant study

**Question A.** Can a manager reach a valid planning specification faster with conversation than with structured entry into the same optimizer? The primary test is paired difference in time to first independently validated specification for C versus D. A 50% reduction and at least 90% unaided valid task completion are internal targets. They are unsupported if the paired evidence fails to show the change, if accuracy materially falls, or if many tasks time out. We will estimate effects and uncertainty even when the target is missed. The other comparisons help interpret workflow and solver contributions.

| Arm | Tool | Control |
| --- | --- | --- |
| A | Editable blank spreadsheet with demand, roster, wages and constraint tabs | Same fixture, fixed instructions and calculator access |
| B | Authorized general-purpose assistant with appropriate file and computation capabilities | Same inputs and time budget. Record product, version, available tools and prompts. Establish authorization and availability before assigning this arm |
| C | Workforce AI manual structured configuration | Same engine, inputs and version as D |
| D | Workforce AI conversation and review | Same engine, inputs and version as C. Use a frozen provider mode and log fallback |

Recruit 10–20 independently consenting adults with scheduling or operations experience where feasible. Record prior scheduling, spreadsheet, AI and product experience in broad categories. Exclude project contributors from manager evidence. Alternate tasks on synthetic training, retail and service cases matched for number of sites, dates, requirements, ambiguity and spreadsheet complexity. Use a balanced four-condition order and rotate scenario-to-arm assignment. One example walkthrough should differ from scored tasks. A proctor applies the same instructions and may provide a standardized hint recorded as assisted. Actively solving the task for a participant ends the unassisted attempt.

**Recruitment draft.** Purdue's Workforce AI team is seeking adults with employee scheduling or operations experience for an exploratory comparison of planning tools. The session uses fictional businesses, takes about one hour and participation is voluntary. We will provide an information sheet describing the study and your choices before any activity. The project team should insert the approved contact, consent and scheduling details before circulation.

**Consent and privacy checklist for the team.** Confirm the applicable Purdue research and institutional approval route before outreach or data collection. Use the approved information sheet and consent procedure. Explain voluntary participation, how recordings and logs are handled, retention and withdrawal as approved. Use pseudonymous participant IDs and separate contact details. Disable recordings by default unless approved and consented. Do not use employer data in tasks. Allow questions before any timed work. Keep study data in the approved storage location. Collect only the listed fields.

**Standard instructions draft.** “Use the provided fixture and assigned tool to construct the requested staffing problem. Verify dates, locations, coverage, availability, budget and any commitments. Submit the specification or explain why the request cannot be calculated. A constraint that is infeasible still belongs in the submitted specification. State uncertainties explicitly. The proctor may answer questions about these instructions.” Record clock start at fixture reveal and time to first valid submission. Cap attempts at 12 minutes each. Record timeouts as censored and report completion separately. If a tool arm is unavailable, document the missing arm before running. Compare C versus D independently of that availability.

**Validity and analysis.** Two blinded reviewers independently compare the submitted normalized constraints and resulting schedule to fixture truth, including penalties, hard rules and reconciled wages. Resolve differences through a third review and report initial agreement. A feasible task passes only if every material requirement is present and no hard rule is violated. A truly infeasible task passes if the submitted specification preserves the hard requirements and correctly identifies the conflict without claiming a feasible solution. Count interactions, corrections, omissions, assumptions, numerical errors, quality versus the oracle, reviewer help, and task completion. Report paired participant effects, within-person median, uncertainty from participant-level resampling where appropriate, completion counts, timeouts and task-order sensitivity. Never analyze multiple tasks as independent participants. Keep raw outcomes and negative findings.

### Blank task record

| Pseudonym | Experience band | Arm and order | Fixture | Started | Valid at | Timeout | Independent pass | Hints | Interactions | Corrections | Omission / assumption / constraint / numeric errors | Schedule quality | Reviewer IDs |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
|  |  |  |  |  |  |  |  |  |  |  |  |  |  |

Five-point questionnaire after each arm. Ask the participant to rate confidence that hard rules were preserved, ease of finding and correcting a mistake, ease of understanding infeasibility, effort to finish, and willingness to use the workflow again. Collect a brief comment on the most confusing or time-consuming step. Exploratory evidence only. No recruitment, participation, commercial assistant run or manager timing was completed in this sprint.

## Shadow pilot

Obtain advisor and institutional signoff, data-owner approval, purpose and retention terms, and named contacts. Recruit one to three willing operations teams through authorized human outreach. Choose one site and a stable scheduling cycle. Before each cycle, record the same input snapshot for the manager and the tool. Keep the normal manager schedule operational. Compare Workforce AI proposals in shadow mode and preserve the manager's decisions. Define the comparison horizon and outcome denominators before the first cycle. Separate days affected by extraordinary events and report them, preserving the full analysis. Track elapsed and active planning minutes, number and timing of changes, coverage gaps in worker-hours, direct wage obligations and service metrics that the business actually observes. Record reasons for ignoring a proposed change and the time to resolve errors.

Minimum data request for the human team to send after authorization. Request timestamped aggregate demand with timezone, site and closure calendar. For named scheduling, request only pseudonymous employee IDs, eligibility, availability, applicable paid limits and approved commitments. For cost comparisons, request approved role rates or appropriately governed individual rates and exact paid-time rules. For actual outcomes, request a separate minimal joinable schedule, pay and service extract with the relevant denominators. Exclude names if feasible, contacts, customer identifiers and unrelated columns. Record which information was available before scheduling. Agree on local storage, access, deletion and organizational approval for public presentation.

| Pilot cycle | Snapshot timestamp | Existing planning minutes | Shadow review minutes | Existing / shadow edit counts | Coverage measure | Existing / modeled wage cost | Service numerator / denominator | Confounders |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
|  |  |  |  |  |  |  |  |  |

## Editable impact worksheet

Use comparable workloads and an approved period. Leave fields blank until the evidence exists. Each claim must name its evidence category and unit.

| Quantity | Input | Unit or calculation | Evidence category |
| --- | --- | --- | --- |
| Active manager effort with incumbent process |  | minutes per planning cycle | Measured if timed under an approved study |
| Active manager effort with platform including checks |  | minutes per comparable cycle | Measured if timed under an approved study |
| Representative annual cycles |  | cycles per year | Projection assumption |
| Applicable loaded manager rate |  | USD per hour | Business-provided assumption |
| Projected annual planning-time value |  | paired minutes saved × annual cycles × hourly rate ÷ 60 | Conditional projection |
| Net assignment changes |  | additions plus removals per matched horizon | Synthetic or retrospective counterfactual unless observed in operations |
| Coverage effects |  | uncovered worker-hours per staffed operating hour | State denominator, demand provenance and source |
| Direct modeled wage difference |  | comparable direct wages plus confirmed obligations, USD | Counterfactual unless paid records establish the result |
| Implementation and recurring support |  | training and maintenance time, configuration and computing costs, USD | Documented cost or conditional estimate |
| Net conditional financial impact |  | documented comparable benefit minus costs | Report ranges and assumptions |

Report five distinct evidence categories: actual measured outcomes, retrospective counterfactuals, synthetic experiments, conditional projections and unverified hypotheses. Equalize comparison periods, include verification effort and production costs, and avoid double-counting manager time indirectly reflected in other savings. Treat stability and coverage as operational outcomes until a business supplies credible valuation. No realized savings were measured.
