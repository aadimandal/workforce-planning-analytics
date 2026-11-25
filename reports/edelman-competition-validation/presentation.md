# Competition presentation

## Judge-facing summary

Scheduling around a real payroll ceiling is difficult when the number, coverage requirement or protected shifts change after a plan is agreed. Workforce AI lets a manager review those requirements, test them against the same optimizer available in structured entry, and decide what to authorize. The research question is whether that workflow improves independently measured decision quality and effort.

The fictional studio demonstration finds a $315 full-coverage minimum, then reconciles a $355 named repair with two separately authorized cancellations and an unchanged third commitment. The controlled study harness is meant to test human value. The evidence today establishes software behavior and conditional synthetic trade-offs.

## 30-second pitch

A studio manager tells us what they can spend and which sessions must be covered. We show their dates, location and hard rules before calculating. When payroll falls short, the manager sees the minimum needed. When two instructors call out, the tool explains which commitments must be released, which stays protected, and how cancellation pay affects the repair. The studio is fictional. We are preparing a controlled study to see whether managers reach valid decisions faster with conversation than with the same planner's structured controls.

## Three-minute demonstration

| Time | Narrative | Demonstration and evidence |
| --- | --- | --- |
| 0:00–0:50 | Understand | Start from the studio's imported bookings. Enter the dated cap and show the exact fields in review. Show that the structured control offers the same site and policy. |
| 0:50–1:25 | Decide | At $314.99 the full-coverage job is infeasible. Correct to $315.00. Show that both structured and conversational pathways produce the same roster requirement artifact. |
| 1:25–2:25 | Adapt | Show the approved named roster and the two-absence review. Confirm the two release amounts separately. Compare repairs at the cap, then show the $355 workbook and unchanged Feb 7 commitment. |
| 2:25–3:00 | Evidence and limits | Describe the 108-shock cost–edit comparison and the price distribution. State whose time and payroll were actually observed, which is nobody's yet. Introduce the blinded same-optimizer study. |

If a local run fails, open the verified stored workbook and say that it is a recorded result. Use the [first-use instructions](flagship.md) to rehearse. A missing service guarantee, payroll data or user result stays visibly separate from the demo.

## Technical defense and poster

Start with the decision rather than the feature list. Spend three minutes on typed source spans, active review pins and the structured control. Spend four on shortage-first and lexicographic wage/edit objectives, modeled cent-minutes, locked assignment pay and the independent objective checks. Spend three on the 108 multiday and fresh 192 reserve events, matched nominal caps and policy-dependent realized wages. End with two minutes on the protocol and evidence needed before business claims. Use the [architecture diagram](capabilities.md) and [stability decision artifact](cost-disruption.md).

Suggested poster layers are an **Understand → Decide → Adapt** diagram, a full first-use example with the $314.99/$315 boundary and two releases, and a concise evidence panel. For the evidence panel use the exact comparator and synthetic denominator on every chart. For the stability chart show median points with distributions, full coverage held fixed and cap clipped at the case budget. For the reserve result show severe event counts beside average wages. Below the results, put the human study and pilot milestones with their present status.

## Difficult questions

| Question | Evidence-based answer |
| --- | --- |
| Why use rules with an AI product? | The prior frozen, agent-authored benchmark favored guarded rules over the learned specialist. Optional local tool suggestions make sense when the operation and facts can be independently verified. The sealed manager-authored challenge remains pending. |
| Are wages saved in the flagship? | The amounts are modeled constraints and paid obligations, not observed savings. The named totals rise when the two commitments are released and replacements cost more. |
| Does stability come free? | The no-extra-wage opportunity was choosing the best equal-wage schedule. That tie-break helped on 34 of 74 independently wage-matched cases. Beyond the tie-break, 56 of 91 matched-coverage cases avoided at least ten edits for at most $25 under the 2% allowance. |
| Does robust planning protect against the worst days? | On the fresh synthetic holdout, the expected-shortage-plus-repair policy reduced p90 from three to two hours at $12.03 higher mean spend. CVaR improved one severe event beyond it without improving p90 or the maximum. The earlier synthetic study did not improve p90 or maximum. Both use assumptions about arrivals and reserve staff. |
| Is competitiveness with existing vendors established? | Public vendor descriptions include automated and adaptive scheduling. The specific research test compares requirement traceability and valid decisions against our own manual interface so we can isolate the entry method. |
| Can it serve a 320-person business? | Product accepts 80 named employees. A separate research-only neighborhood matched an exact optimum on one structured 320-worker fixture. The unrestricted full case hit the candidate guard. |
| Can somebody else reproduce it? | The source and known numerical invariants are frozen. We have macOS engineering results. We still need independently reported Linux and Windows receipts and manager outcomes. |

## Blank independent reviewer form

Share only after the team confirms the appropriate review and consent route. Ask an external nontechnical listener to state in their own words which decision was being made, why the cheaper plan failed, what required separate authorization, and which numbers came from a fictional fixture. Ask them to name one unclear term, one missing business result and one section they would cut. On a five-point scale record problem clarity, evidence credibility, financial clarity, and ability to explain the takeaway to someone else. Use a reviewer code and actual date. Keep scores blank until reviews occur.
