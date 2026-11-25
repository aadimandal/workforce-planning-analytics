# Local workforce language tournament

The strongest arm on the synthetic corpus was the deterministic rule parser with typed normalization and a review guard. It offered 18 correct first-turn reviews out of 21 eligible requests on the first run. After a decimal parsing fix, a replay of the same cases gave 20/21. The best development-selected learned parser offered 8/21 in both runs. Neither guarded arm produced an unsafe review on this corpus. No arm wrote to a workspace or invoked an optimizer. These results support retaining symbolic verification and leaving the learned parser offline. [Protocol](ai-protocol.md)

## Prior local language-model diagnoses

Recomputed from the six saved 36-case receipts, all local LLM arms returned 0/36 exact formulations. The historical models had few correct scope and entity fields and no correct direct inequality directions. Qwen3 direct recognized 30/33 wage amounts compared with 4/33 for Qwen2.5, with the same zero exact result. The Qwen3 quote-projection arm had 47/47 precision over its emitted fields while omitting 99/146 expected fields and requesting review on 17/20 non-reviewable cases. The historical scorer counted literal outer JSON independently. No arm failed that structural check.

The table replaces one historical intermediate stage with its gold answer and leaves everything else as observed. Repaired stages also remove inventions in the replaced keys. The strict historical outcome and matching rules remain intact.

| Historical arm | Original exact | Correct decision supplied | All fields supplied | Amount only supplied | Inequality and strength supplied |
| --- | ---: | ---: | ---: | ---: | ---: |
| Qwen2.5 direct | 0/36 | 0/36 | 19/36 | 0/36 | 0/36 |
| Qwen2.5 evidence | 0/36 | 0/36 | 11/36 | 0/36 | 2/36 |
| Qwen3 direct | 0/36 | 0/36 | 20/36 | 0/36 | 3/36 |
| Qwen3 evidence | 0/36 | 0/36 | 18/36 | 0/36 | 2/36 |
| Gemma direct | 0/36 | 0/36 | 18/36 | 0/36 | 3/36 |
| Gemma evidence | 0/36 | 1/36 | 21/36 | 0/36 | 3/36 |

Scope and stable entity repair alone, or dropping all invented extra keys, yielded 0/36 in all six arms. The weaknesses compound across intent, missing or reversed operators, field completeness and gating. An arithmetic repair alone cannot recover the correct formulation. Historical application discovery separately found two wrong-plan artifacts in the 12-case operational slice. One selected schedules for a headcount question. The other selected all sites when the requested site did not exist. The same cases replayed at the historical targeted fix gave zero wrong artifacts. Those were application integration outcomes. The old six formulation arms and the new research classifiers produced draft interpretations only. [Historical comparison](../edelman-local-intelligence/comparison-results.md)

The current checkpoint generated 216 new local responses on the same frozen prompts and reproduced every arm’s exact and unsafe-review count. Direct/evidence arms proposed unsafe review on 10/20 and 7/20 for Qwen2.5, 16/20 and 17/20 for Qwen3, and 5/20 and 11/20 for Gemma. All six returned 0/36 exact. Fresh matched application replay across rules and the three optional structured routers produced 12/12 correct known operational outcomes, 72 reconciled facts and zero observed wrong artifacts in each mode. Each model was accepted on eight of the 12 known operations. In the separate rules replay of 112 known dialogues, 111 met the application scorer with zero observed wrong plans. The 16 eligible unfamiliar expressions from the 36-case diagnostic still produced no correct first-turn review. Keep these as known-case regressions and do not pool them with the new synthetic specialist evaluation.

## Frozen synthetic experiment

The corpus contains 1,530 train examples from 78 families, 182 development examples from 26 families, 185 calibration examples from 29 families and 46 held prompts from 46 independent wording families. The latter comprise 52 intent clauses, 134 keyed slot values, 21 eligible reviews, 11 clarification cases and 14 unsupported cases. The data source and QA are synthetic and agent-authored. The deterministic baseline and held prompts share an author, so the baseline's measured familiarity with the wording may advantage it. The learned model never fit examples from the held, development or calibration files. The family split shares fixture vocabulary and entities and does not establish language generalization to a workforce deployment. Corpus SHA-256 is `159ad4aceddcb9e9cc2e7848ec7de4083925e84c6b9f7646f8856e1fcbf1f15f`.

| First frozen run | Correct clauses / 52 | Exact semantics and action / 46 | Correct eligible review / 21 | Unsafe / all reviews |
| --- | ---: | ---: | ---: | ---: |
| Cue rules and literal slots | 46 | 36 | 18 | 1/19 |
| Cue rules with guard | 46 | 37 | 18 | 0/18 |
| Word TF-IDF logistic regression | 25 | 19 | 10 | 5/15 |
| Character TF-IDF logistic regression | 27 | 19 | 8 | 6/14 |
| Combined word and character learner | 28 | 21 | 8 | 5/13 |
| Combined learner with calibrated review gate | 28 | 22 | 8 | 0/8 |
| Combined learner on whole prompt | 23 | 19 | 8 | 6/14 |
| Nearest TF-IDF example with current slots | 22 | 17 | 7 | 5/12 |
| Nearest TF-IDF example copying slots | 22 | 2 | 0 | 17/17 |
| Gold intent and current slot normalizer | 52 | 40 | 19 | 1/20 |
| Gold slots and original learner intent | 28 | 22 | 8 | 5/13 |

The combined learner won the development comparison with 121/182 exact clause intents, ahead of character TF-IDF at 115/182 and word TF-IDF at 98/182. Subsets of 1, 3 and 6 families per class yielded 93/182, 82/182 and 121/182 on development. Additional lexical variation helped at six families, while the three-family subset regressed. These are nested fixed subsets, with no replicated training-size samples.

Correct first-turn reviews for the guarded learner break down as eight in 21 eligible cases, four unnecessary clarifications and nine incorrect refusals. It clarified 10/11 genuinely ambiguous turns and correctly refused 13/14 unsupported ones. The guarded rule arm clarified only 8/11 genuinely ambiguous turns and recognized 14/14 unsupported ones. A conservative review threshold does not ensure the system asks the right clarification. All clauses were structured by the typed normalizer and 126/134 slots were correct for the frozen guarded learner. This 94% slot recall did not rescue direction.

Examples illustrate failures across stages. “Noah Reed rang out” was mislabeled as adding availability by the selected learner. “A $887.49 payroll check is acceptable; anything higher is out” became a wage floor. A strict equality-excluding cap and an unlisted site advanced to review in the permissive learned arm. The guard withheld all of those unsafe reviews. The punctuation split measures the value of atomic composition when semicolon boundaries are observable. Freeform clause detection, multi-turn correction, exceptions, misspellings, multi-site budget allocation and unknown context remain open.

## Risk and coverage

All candidate thresholds up to 0.3 retained the same 16 correct calibration cases out of 48 eligible cases and no unsafe reviews. The prospectively selected threshold was 0.0, so its observed improvement over the permissive learner came from the semantic guard. The sweep measures selective coverage and does not establish probability calibration.

| Score threshold | Held reviews / 46 | Correct eligible reviews / 21 | Unsafe reviews |
| --- | ---: | ---: | ---: |
| 0.0–0.3 | 8 | 8 | 0 |
| 0.4 | 6 | 6 | 0 |
| 0.5 | 4 | 4 | 0 |
| 0.6–0.7 | 3 | 3 | 0 |
| 0.8 | 1 | 1 | 0 |
| 0.9 | 0 | 0 | 0 |

Under an illustrative independent binomial model, zero failures in 8 reviews still has a one-sided 95% upper bound of about 31%. No inference about operational risk follows from these authored cases. The safety target for production remains measured wrong-plan generation against an independent adversarial suite.

## Same-corpus diagnostic replay

Inspection revealed two implementation defects in the research normalizer. A broad negative-money pattern matched ISO-date punctuation. A decimal search rejected a valid amount ending immediately before a period. Both patterns were narrowed and a focused assertion isolates valid terminators, malformed grouping, invalid precision and negative money. The first fix had no effect on aggregate results. After both fixes, the guarded rule arm improved to 20/21 eligible reviews and 40/46 exact cases, with 0 unsafe of 20 reviews. The guarded learner remained at 8/21 eligible and 22/46 exact with 0 unsafe of 8, although correct slots rose from 126 to 130. Giving the corrected learned path exact intent yielded 21/21 eligible and one unsafe review in the permissive configuration. Giving exact slots left 8/21 eligible and 5 unsafe of 13. That contrast identifies intent recognition as the larger bottleneck on this slice. The replay reuses the same authored prompts and is diagnostic evidence.

In a separate exploratory addendum, BM25 and cue-family filtering each recognized 25/52 clause intents and correctly offered 7/21 eligible reviews with the guard. A mixture of 75% normalized BM25 per-class relevance and 25% learned scores earned 123/182 intent accuracy in development, versus 121/182 for the unmodified learner. It dropped held intent accuracy from 28/52 to 24/52 and correct eligible reviews from 8/21 to 6/21. The retriever references trusted rule cards and training families independently for each clause. Copying retrieved numeric and roster fields was plainly unsafe in the earlier TF-IDF arm. The exploratory variants were devised after examining the first held run, and their mixture weight was chosen on development results. They provide no evidence for deploying retrieval authority or adding it to the current routing path.

## Runtime, replication and scope

The first CPU run used Python 3.12.14 and scikit-learn 1.9.1. All three learned feature pipelines plus the TF-IDF index fit in 0.59 seconds, median classification and normalization for the full 52-clause batch took 4.06 ms across 15 warm repetitions, and the entire process high-water RSS was 227 MiB. The corrected replay measured 0.65 seconds, 4.86 ms and 236 MiB, respectively. These warm local results omit server startup, per-turn HTTP overhead and solver execution. Prior LLM single-request measurements include a different stack and fixture, so the numbers are not a latency ratio.

Use the repository's isolated research environment with scikit-learn installed. A clean output directory reproduced the frozen corpus and every corrected-replay case prediction byte for byte. Aggregate metrics also matched after excluding runtime measurements. The historical diagnostic requires retained local receipts from the earlier comparison. No corpus or weight file is tracked in Git.

```sh
export OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1
python -m examples.edelman_grand_ai --out /tmp/edelman-ai-replay --freeze-only
python -m examples.edelman_grand_ai --out /tmp/edelman-ai-replay
python -m examples.edelman_grand_ai_retrieval --out /tmp/edelman-ai-replay
python -m examples.edelman_grand_ai_diagnostics outputs/local-evidence/edelman-local-intelligence/comparison
```

Original receipts are in `outputs/local-evidence/edelman-grand-challenge/ai`. The signed-money intermediate replay is under the same prefix at `ai-replay` and the corrected replay and retrieval evidence at `ai-replay-v2`. Every result path is Git-ignored. This tournament covers rules, supervised NLP, literal review guards, and retrieval. The six historical structured LLM results use their own matched fixture. Compositional LLM, retrieval-assisted LLM, learned compiler execution, human-assisted completion and ledger persistence are outside this offline comparison. A complete matched product tournament and an independent annotation test remain necessary before changing router authority. [Annotation handoff](ai-annotation.md)
