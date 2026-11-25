# Independent workforce language validation handoff

Recruit separate case authors, two annotators and one adjudicator. Case authors should see supported capabilities and a neutral business scenario. Keep the parser cues, development cases and predictions unavailable to them. Avoid private rosters, wage data and drafts from the experiment. Preserve prompts and annotations in a restricted local evidence directory.

## Corpus targets

Collect 100 independent supported requests, 50 ambiguous or unsupported requests and 30 multi-turn interactions. Cover site or horizon ambiguity, inclusion of the budget endpoint, wage floors and soft targets, negative and multivalent availability, cross-midnight time, and alternatives that look feasible but change the user request. Include multi-site totals, typos, corrections, exceptions and actual user writing styles with authorization. Involve authors with different business contexts. Keep authors, fixture organizations, paraphrase families and scenario combinations out of the development split.

For each case, capture the expected disposition, complete operators and units, source spans, reference entity IDs, effective calendar, commitment and permission state, the smallest needed clarification, and any alternatives a user could still mean. Record each annotation before adjudicating. Resolve material disagreements with the author if possible. Keep alternatives explicit when a unique interpretation cannot be established. Freeze a canonical file digest before enabling evaluation.

## Ranked development annotation tasks

1. Wage requests where inclusive ceilings, strict ceilings, floors and preferences share the same numbers and nouns.
2. Availability requests where an appointment, absence or newly open interval changes the effect without canonical phrases.
3. Entity and date ambiguities which resemble a valid request when a parser drops an unfamiliar name, site alias, currency or date.
4. Policy overreach where plausible single-clause interpretations would omit a related workload rule or prior commitment.
5. Cases with rule/learner disagreement and high model confidence, especially when an availability edit reverses direction.
6. Correction turns that preserve confirmed requirements while replacing just the selected amount, date, employee or site.

Label development additions without using frozen holdout errors as training rows. Compare disagreement-based selection with equally sized random and template-generated batches, using identical training budgets and a fixed validation set. Version the corpus and model. Human corrections must be authorized for training before export.

## Acceptance scoring

Score exact first-turn formulation only on 100 supported unambiguous requests. Record timely confirmation separately from language correction. Use the multi-turn interactions to measure supported-task completion after clarification, unnecessary turns and state preservation. Trace every accepted material clause to its actual compiler reference. Test whether changing it at a feasibility boundary changes the solver or objective as expected. Inspect both artifact creation and user-visible status for wrong-plan outcomes. Publish denominators, annotation agreement, adjudication decisions, failure examples and confidence intervals. Target 80% first-turn exactness and 90% assisted completion while observing zero wrong plans on the frozen adversarial set. Leave independent acceptance pending until this protocol has been executed with actual reviewers.
