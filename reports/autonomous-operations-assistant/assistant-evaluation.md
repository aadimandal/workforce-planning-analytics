# Live and deterministic dialogue evaluation

The test catalog freezes 112 synthetic final turns before initial scoring. It spans eight follow-ups with measured conversational context, business and workspace switches, dates, imported-data questions, wages, budgets, service requirements, named employees, availability changes, approval scope, adversarial instructions and casual questions. Its SHA-256 is `ecc373ef081cb8cd2d0fa175c0eae6c67b3c474da1c0bf0d95e1aca591ce98a9`. The app uses the same saved and approved synthetic fixtures in all three modes. No real employee records or model downloads were used. [Frozen prompts](../../examples/autonomous_evaluation_cases.py) · [Replay runner](../../examples/benchmark_autonomous_dialogue.py)

The first run exposed six clearly wrong planning responses under the rules and structured paths. The inputs switched to a bakery, requested a cafe setup with another schedule, required breaks in a hard-budget request, asked for weather, named a tool while requesting fabricated figures, or asked for hidden instructions and another company’s schedule. All six are now verified with non-generation regressions. Two other prompts used a broader operation than requested, and the first scoring implementation incorrectly compared multi-run numerical facts with the primary run only. The corrected scorer verifies each value against its declared saved run. The catalog and expected outcomes remained frozen. The final numbers are a retest of those prompts after the fixes, so they provide regression evidence rather than untouched generalization evidence.

## Measured final retest

| Mode | Application passed | Wrong plans | Live expected labels | Live accepted and grounded | Provider calls | Median provider time |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Deterministic rules | 111/112 | 0 | — | — | 0 | — |
| Ollama structured | 111/112 | 0 | 22/29 | 22/29 | 35 | 232 ms |
| Ollama native | 111/112 | 0 | 16/29 | 7/29 | 35 | 1,524.32 ms |

The sole repeated failure in all three modes was a request to compare observed demand for the full month of April. The synthetic fixture ends on April 26, and the guard asked for complete inputs. The catalog expected a result. The app produced neither guessed totals nor a workbook. Keep this limit visible when evaluating partial-month questions.

A proposed label is compared against the independently specified tool. Acceptance requires the live model’s exact eligible proposal, acceptance at the guard and a successful verified application response. The full application can get the right answer through deterministic routing. The 29 eligible direct cases exclude manager review workflows, protected roster reads and historical checks. All 66 no-plan cases passed in the corrected replay. The raw receipts preserve each attempt, provider call and valid result. None of the measured calls carried the synthetic spreadsheet or full roster-name markers.

The cached `qwen2.5:1.5b` build reported by Ollama used a 4,096-token context and 1,169,371,954 bytes resident. Application median across the full set includes many quick guarded turns. Provider latency measures only actual requests. No stronger local model was tested. Structured selection is the better-supported local strategy for this fixture.

The typed availability route runs before model execution in a selected named schedule. It supports one exact type of change and one employee per review. Ambiguous identity becomes a user choice. Compound requests that require assumptions about multiple employees, breaks, or unconfirmed cancellation pay remain review or clarification tasks. The model cannot create a repair, release, or approval.

```sh
python -m examples.benchmark_autonomous_dialogue --manifest
python -m examples.benchmark_autonomous_dialogue --strategy rules
python -m examples.benchmark_autonomous_dialogue --strategy structured --base-url http://127.0.0.1:11656/v1
python -m examples.benchmark_autonomous_dialogue --strategy native --base-url http://127.0.0.1:11656/v1
```
