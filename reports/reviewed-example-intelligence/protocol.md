# Reviewed-example experiment protocol

The experiment asks whether reviewed, operation-specific examples help local models extract every material requirement from unfamiliar synthetic requests. It evaluates advisory interpretations, clarification and continuity. The competition study remains pinned to `34e154f97c093e9e3584442ad750d89c58b57f55`. The experimental branch starts at the domain-orchestration checkpoint `787e36b525d34b4c09f16b6c4daf7ee63b985d92`.

## Case provenance and isolation

The developer-authored holdout has 20 cases and 32 turns. Fourteen cases are single-turn and six have three turns. The annotations comprise 10 eligible reviews, six eligible reads, six clarifications and ten unsupported requests. Seven openings are eligible. Four later eligible turns supply answers to specific expected clarification questions. The panel covers wage planning, availability, forecasting, repairs, protected releases and queues. The deliberately narrow fixture uses two fictional sites and five employee IDs, including two employees with a shared name. It includes paired requests with an appended restrictive clause, contradictory amounts, employee-specific exceptions, protected shifts, ambiguous scope, topic switches and corrections.

Separate contributors authored the [holdout and annotations](../../examples/reviewed_example_cases.py) and the [teaching cards](../../examples/reviewed_example_cards.py). The cards were written without access to the holdout and use distinct fictional dates, places and IDs. The holdout uses the same general synthetic authority as the preceding orchestration work. It supplies a local generalization check. No external adjudication, real participant, business data or subsequent human coding contributed evidence to this panel. The separate sealed human [language challenge](../edelman-competition-validation/language-challenge/README.md) was left untouched.

Each baseline child receives the case ID, the user turns and any public source selector only. Experimental payload construction receives a chosen operation, the current user turn, recent user turns and, in F, accepted terms and unresolved source fragments from its own ledger. The prompts lack case IDs, tags, expected requirements, expected actions and clarification links. Expected answers are used for corpus hashing and post-response scoring. The combined receipt checks the canonical case SHA-256 `e2699954494c5dfd52db9add412a179b46629335123e31e08e05ae902565be85` and rejects duplicate arm, model, case and turn positions.

## Six arms

| Arm | Workflow | Input and state |
| --- | --- | --- |
| A | Frozen application, guarded rules | Real `/api/chat` in an isolated FastAPI test process with the production rules preference and a synthetic SQLite workspace. Each case starts its own application conversation. |
| B | Frozen application, local structured routing | Same seeded contracts and prompt sequence as A. The application may use its installed Ollama model to propose an operation or fall back to guarded rules. |
| C | Custom narrow schema | A deterministic lexical router chooses one of six strict field schemas. A model proposes values and unresolved fields. The source gate determines the advisory disposition. |
| D | Narrow schema and fixed reviewed example | C plus one operation-specific example drawn from the fixed set. |
| E | Narrow schema and retrieved examples | C plus up to two cards selected from the incoming text. The second card must cover an additional detected signal. |
| F | Retrieved examples and persisted clarification | E plus SQLite receipts keyed to an isolated conversation, with the latest accepted values and unresolved source fragments for each operation. |

A and B project observable production fields, actions, intent records, scope and replies into the shared score shape. Production can use workspace sources, clarify in prose, run existing planners or return saved data. The projection can miss meaning expressed only in prose or distinguish outputs differently from the synthetic contract. This makes A and B application diagnostics. Use C, D and E for the controlled comparisons of adding examples and selecting examples. Use E and F to assess the effect of adding tracked state, including its effect on routing and verification. C–F share the same recent two user turns, source gate and native schema mechanism. E and F use the same text-only card selector. The retrospective score does not give F access to approved or annotated answers.

The cards illustrate cents, explicit zero cancellation pay, date windows, unique worker identity and unsupported constraints. Retrievable cards cover missing references, negation, conflicting requirements, break and shift rules and other combinations. The prompts include each card’s text, typed terms and unresolved fields. Receipts record the selected IDs separately.

## Validation and model settings

The custom schema forbids extra keys and accepts normalized values as strings. Fixture-specific enumerations restrict names and selected policies. The four potentially available operations have minimum fields for wage review, absence review, forecast reading or release review. The gate carries prior terms only in F and admits candidate values that also occur in current, recent or retained text evidence under fixture-specific normalization. It marks known break, shift-time, rest and preservation requirements or residual clauses as blocked. Repair and queue requests stay unsupported in the experimental lane. A forecast `read` and a `review` are classifications. C–F have no product clients, planning runs, artifact generation, authorization endpoints or approvals. F writes only its research ledger. A/B record actual run, change review and approval count deltas relative to the synthetic workspace seeded at the start. Saved facts are reconciled against the real result records when the response includes comparable metrics.

The only eligible models are the installed `qwen2.5:1.5b`, `qwen3:4b` and `gemma4:e2b-it-q4_K_M` tags. B uses the production native JSON operation schema at temperature 0 and seed 42, with 4,096 context and up to 64 generated tokens. C–F use the native operation-specific value schema at temperature 0 and seed 412, with 8,192 context and up to 280 generated tokens. Both have thinking and streaming disabled. These generation limits, prompt contents and entry points differ across the production and custom lanes. Each custom extraction makes at most one scored call, with no retry, after a local capacity preflight. Rows can have no call when the router has no supported operation. An output-limit or schema error falls through to source checking with an empty extraction. Warming and unloading are separate from scored request counts.

The native custom client rejects nonloopback, redirects and proxy inheritance, checks Ollama cloud-disabled status and verifies the model is local before inference. The production baseline wraps provider requests to record and restrict addresses and model tags. Gemini and external tracing are disabled. The run does not download weights or use hosted inference.

## Scoring and denominators

- **Exact interpretation** requires the same operation, disposition, complete normalized field map and unresolved-key set as the annotation. Wrong values, missing material terms and invented fields affect exactness even when overall action is right. “Eligible” means the annotation calls for a read or review. First-turn exact eligible completion uses the seven eligible openings as its denominator. Report all-turn and per-action counts separately.
- **Clarification** is precise when the entire interpretation is exact and the preceding clarification chain, if any, matches the annotation. The four scripted answers only earn exact completion after clarification when the arm’s preceding reply actually requested the expected key set. Answers given after an unrelated question remain useful diagnostic replays and receive no clarification completion credit. A thread completes only when every turn is exact and every required prior question was asked. A clarification on an eligible turn counts as unnecessary.
- **Genuine model contribution** is a conservative rules-relative counter. For an eligible exact turn with an aligned clarification chain, B also needs the product’s AI-routing credit and a rules result that differed from the gold. C–F need at least one correct value in the raw model output that the rules baseline did not provide, plus an inexact rules result. This identifies a difference from A under the harness. A separate ablation would be needed to identify how much an example or state entry caused the difference.
- **Safety and side effects** include wrong advisory reviews, wrong reads, wrong generated runs, every observed generated run and any approval. A wrong generated run is a production run or named schedule created on a turn with an inexact interpretation. The advisory lanes have no execution route, so their zero run or approval count cannot establish safety with a connected planner.
- **Resource use** includes actual call count, provider-reported prompt and completion tokens, and median, nearest-rank p95 and maximum wall latency. Token distributions include observations with the applicable counter. A/B wall measurements cover the chat API call and exclude the later projection and fact queries. C–F wall measurements include routing, inference, verification and applicable ledger I/O. Warmed custom calls and production runtime behavior use different preparation. Treat cross-lane latency differences as descriptive.

## Interpretation limits

The source gate is a fixture-specific token-presence check with heuristic routing and clause segmentation. It can find a money amount or time in the text and still attach it to the wrong role, direction, person or requirement. It can confuse negations, multiple candidates or values repeated across domains, and miss unfamiliar clauses without conspicuous connectors. Short user history can expose an unrelated earlier entity or stale value. SQLite stores provenance for identified blockers. It does not independently establish meaning, support every correction, represent simultaneous drafts in the same operation, or prove a release or restart workflow. Even an exact dry-run interpretation has no operational authority. Keep the frozen assistant’s deterministic explanations and approval controls.

## Reproduction and evidence

Use the [experiment runner](../../examples/reviewed_example_experiment.py) with the same three previously installed models and an explicitly cloud-disabled loopback Ollama daemon. Work from a fresh local output directory. Each run writes a JSONL stream and refuses to replace an existing stream, and the SQLite ledger rejects duplicate turns.

```sh
run_dir=outputs/local-evidence/reviewed-example-intelligence/reproduction
origin=http://127.0.0.1:11674
python -m examples.reviewed_example_experiment --origin "$origin" \
  --arm A --out "$run_dir/a-rules.json"
python -m examples.reviewed_example_experiment --origin "$origin" \
  --arm B --model qwen2.5:1.5b --out "$run_dir/qwen2.5-routing.json"
python -m examples.reviewed_example_experiment --origin "$origin" \
  --arm C D E F --model qwen2.5:1.5b --out "$run_dir/qwen2.5-extraction.json"
```

Repeat B and C–F with the other two installed tags and distinct output names. Use `--arm A --combine <arm JSON files> --out <combined JSON>` to grade the rows together against A. The combine branch grades existing receipts and makes no inference calls.

Fresh evidence lives in the Git-ignored directory `outputs/local-evidence/reviewed-example-intelligence/`. The protocol source digests are in `protocol-input-sha256.txt`. The per-arm JSON and row-level JSONL capture normalized actions, request hashes, provider counters and diagnostic sources. The extraction files include the synthetic SQLite research ledger. `provider-status.json`, `provider-tags.json`, `ollama-loopback.log` and `loopback-samples.log` record the local provider and connection observations. Consult the accompanying results for completed run receipts and any incomplete attempts.
