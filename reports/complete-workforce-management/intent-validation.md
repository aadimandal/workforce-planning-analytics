# Conversational correctness and independent QA

Nivedita identified three P0 issues on the published platform. Each was reproduced with the model disabled. The API comparisons below use the same synthetic two-site gym, observation cutoff of Sunday, April 26, 2026, and a saved dashboard result. The browser also surfaced a separate dispatcher defect. A message beginning with “I run” went directly into Business Intake even when the second clause explicitly requested a plan. The mixed form now reaches the analytical guard, while a pure business description still opens intake.

## Exact synthetic replay

**“I run a bakery, plan staff for Christmas week”**

> For Mon Apr 27 – Sun May 3 across 2 locations you need 10–17 shifts a day (225.5 paid hours in total). Peak simultaneous staffing by role is 7 trainers, 2 managers. Estimated labor: $4,451.

That was the API response on both baselines. The parser chose a role-capacity calculation from “plan staff” and defaulted to the saved gym dates. It resolved neither the new business nor Christmas. On the published hotfix the response was:

> The current workspace is configured for gym. Select or configure a workspace for bakery before I plan staffing there. The requested period 2026-12-21 to 2026-12-27 is outside the available planning window 2026-04-27 to 2026-05-24.

On the integrated branch the same replay’s source came through the legacy imported-data route and the reply was:

> The current workspace uses your data (imported dataset). Select or configure a workspace for bakery before I plan staffing there. The requested period 2026-12-21 to 2026-12-27 is outside the available planning window 2026-04-27 to 2026-05-24.

**“Schedule Maria and John only on weekends”**

> 16 shift lines for Sat May 2 – Sun May 3 across 2 locations. Shift times include any configured paid setup and handover.

Both baselines recognized the weekend and “schedule” and returned anonymous role shifts with a workbook. They discarded both identities and the recurring restriction. The published hotfix replied:

> This planning mode calculates staffing by role. It cannot schedule named employees such as Maria and John. This planning mode cannot enforce the requested employee rule or recurring availability.

The integrated branch exposes a manager-facing roster workflow and asks for review:

> Choose the approved roster, confirm the employee identities and review their availability before scheduling. Confirm the employee rule against the selected roster and planning period before scheduling.

**“Last week”**

> Which planning question should I check: demand, staffing, wages, schedule, or coverage?

Both baselines gave that clarification for the exact bare prompt. Adding “How much demand last week?” exposed the reported wrong window:

> Observed demand at all from 2026-04-13 to 2026-04-19 totaled 1,400 units across 7 observed days.

The `history_args` calculation subtracted `weekday + 1`, which shifted a Sunday cutoff back seven days. Bare relative history also failed the old operation recognizer. The integrated branch now replies to either form:

> Observed demand across all locations from 2026-04-20 to 2026-04-26 totaled 1,400 units across 7 observed days. I used the most recent complete historical week, with 2026-04-26 as the reference date.

The published hotfix gives the same dates, total and historical reference. Its exact wording and both versions’ structured results are in the replay archive. The two initial unsafe prompts emitted two unrelated workbooks per baseline, one newly saved and one reused. An additional four adversarial prompts on the adaptive baseline returned four unrelated downloadable plans, including one new run. All six integrated responses leave the run list unchanged and return no workbook. Treat these as six wrong responses prevented on a matched fixture, with two newly persisted wrong runs avoided. The observed aggregate is portable across replays only when the selected fixture and request sequence match. A later independent review also verified six additional employee-scoped questions, an unfamiliar proper scope after “wages for,” and date requests such as “Forecast demand for June 2030.” The production route now names the requested calendar month or asks for its year before doing any work. Those probes are recorded separately from the frozen 19-case model benchmark.

## Validation before the analytical call

- The router parses a typed query and resolves material requirements into supported, unsupported, ambiguous, missing, contradictory or pending confirmation. The guard checks workspace and business context, employee references, requested scope, unsupported staffing policies, budgets, service objectives and allowed dates. Blocked compounds return recorded blocked steps without a forecast or solve.
- On current canonically approved inputs, the validated business context, timezone and horizon come from the approved record. Christmas resolves to the Monday–Sunday week containing December 25 for the requested year or the next occurrence in local business time. Other ambiguous holidays require explicit dates. A past calendar week is relative to the local calendar, bare “last week” refers to the most recent complete uploaded historical week, and “latest seven observed days” counts observation dates. A requested historical period with missing open dates produces a clarification. Tests cover all seven possible cutoff weekdays, a closed Sunday, leap day, a year boundary, and explicit versus data-relative weeks.
- The running server supplies a capability registry. The published checkpoint offers anonymous planning. It cannot make named assignments, apply direct-wage caps or revise protected commitments. The management branch offers explicit reviews for named proposals, approvals, rolling plans and budget constraints. Configured operational previews can report conditional queue results. Requests for new service-level guarantees are blocked.
- Deterministic rules accept specific supported questions and can open a review. Hard financial caps and workforce actions require a manager’s subsequent submission. Chat cannot silently select a person from the roster or override an approved shift. Direct model proposals use a typed allowlist. Structured routing selects an operation and the server applies the independently resolved request. Native proposals that disagree with the expected operation, date, scope or scenario are discarded. A separate validated fallback can answer when the model fails. Saved employee roster replies are read-only and never call the provider. Blocked or review-only turns stay out of subsequent model context.

## Model measurements

The independent latest application suite has 19 synthetic prompts, 12 of which require a block or a review. Eleven are blocked and one opens the employee review. The benchmark checks requirement disposition, operation, requested scope, persisted result values and unwanted run or workbook creation. Models are scored only for five eligible direct operations. Historical replies and guarded requests have their own checks.

| Routing mode | Passed end to end | Genuine accepted live proposals | Calls | Guarded runs or workbooks |
| --- | ---: | ---: | ---: | ---: |
| Model disabled | 19/19 | — | 0 | 0 |
| Cached Ollama structured | 19/19 | 4/5 | 7 | 0 |
| Cached Ollama native | 19/19 | 3/5 | 7 | 0 |

The earlier 16-case adaptive suite also passed in each mode. Each live mode accepted one of three eligible proposals. No inspected provider request contained the synthetic malicious spreadsheet marker. These are separately authored synthetic cases with known answers and can show control failures. They do not measure universal natural-language understanding. [New benchmark](../../examples/benchmark_intent_guard.py) · [Late-stage focused tests](../../tests/test_management_intent.py)

On the inherited 32-case routing set, all three strategies passed end to end. The new agreement checks accepted 18/22 structured proposals and 3/22 native proposals. Native emitted 11/22 expected labels before checking scope and arguments. The prior native acceptance was 8/22 under the earlier routing policy. Some older accepted routes reached a correct result because the server substituted resolved arguments. The stricter receipt gives credit only when the submitted operation and supplied arguments agree. On the 19-case suite the median provider latency was 243.52 ms structured and 716.05 ms native. The published hotfix’s separate six-turn application replay passed all assertions, with zero accepted genuine model tool proposals in five provider requests.

## Nivedita’s teammate check

1. Use the clean local hotfix patch on the exact published SHA or the checked-out `fix/conversational-intent-validation` branch. Launch with `WPA_CHAT_PROVIDER=disabled` and a fresh local database. Keep the published starting branch and ongoing work intact.
2. Ask the three exact prompts in independent conversations. Bakery and the employee request return an explanation with no schedule or workbook. Bare “Last week” on the built-in data resolves to April 20–26 and states the April 26 observation cutoff. The built-in fixture has 1,752 demand units in that week. The matched imported gym fixture above has 1,400.
3. Follow the correction with “How many staff do I need on Monday?” and confirm that a legitimate anonymous planning result and workbook still open. Request “And the manager?” after a completed scoped cost question and verify the same date and location with only that role.
4. To repeat the integrated live benchmark, use a loopback Ollama process with an existing cached model. Run the commands below in separate processes. A passing rules run requires no provider. Preserve all per-case results and report correct routing separately from complete application outcomes.

```sh
python -m examples.benchmark_intent_guard --strategy rules
python -m examples.benchmark_intent_guard --strategy structured --base-url http://127.0.0.1:11656/v1
python -m examples.benchmark_intent_guard --strategy native --base-url http://127.0.0.1:11656/v1
```

Language outside the tested patterns can still require clarification. Manager-entered versioned availability is the supported route for a permanent weekday restriction. The next chat integration should resolve a user-specified employee and constraint into a typed review of the affected roster version before any calculation.
