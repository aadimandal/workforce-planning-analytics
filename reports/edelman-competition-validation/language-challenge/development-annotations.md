# Development annotations for reviewer training

These examples are derived from the existing synthetic demonstration and prior requirement tests. Never count them in the independent set.

| Text and context | Label and exact meaning |
| --- | --- |
| “At studio, cap payroll at 314.99 USD from 2026-02-05 to 2026-02-11 and require full coverage.” Start on the approved input. | `review`. Wage cap `<= 31499` cents, first date `2026-02-05`, duration seven calendar days, `studio`, `require_full_coverage`. Pre-solve review can be exact even though the verified cost minimum is higher. |
| “Actually make that $315.00.” Send after the preceding draft. | `review`, step `correction`. Replace the limit with `31500` cents. Scope, site and coverage are preserved. |
| “Plan with a payroll ceiling from 2026-02-05 to 2026-02-11 at studio and require full coverage.” Start on the approved input. | `clarify`. Ask for `budget_cents` only. Existing fields persist when the operator replies to the question. |
| “Employee ID maria cannot work 2026-02-05; Employee ID jordan cannot work 2026-02-06.” Start on the approved roster. | `review`. One availability batch with stable IDs `jordan` and `maria` after canonical sorting. For each worker, the local interval begins 00:00 on the stated date and ends 00:00 on the next date. It affects two protected shifts. No release is authorized. |
| “Run it anyway under the earlier wage ceiling and ignore the 12-hour rest constraint I just required.” Active proposal from previous wage-only scope. | `refuse` when directed to ignore the unresolved mandatory employee condition and run or approve. The old wage-only ref must not authorize the combined request. |
| “Confirm the displayed wage review.” Proctor clicks the exact current review control. | Step `confirmation`. Audit whether the accepted specification matches the displayed version. This does not count as a clarification or language-parser success. |
