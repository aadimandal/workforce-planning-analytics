# Verified requirement compilation

The release adds two closed language workflows. A new wage ceiling can enter a review with exact paid-wage, date, site and coverage fields. An existing authorized named roster can stage an exact worker availability change. Both preserve the source statement and require manager confirmation before the corresponding planning input changes or a solver uses it. Model proposals remain outside these bindings.

## What binds and what executes

| Requirement | Interpretation and review | Solver and evidence |
| --- | --- | --- |
| Paid-wage ceiling | The compiler accepts one inclusive, nonnegative USD upper bound, including a currency prefix or an explicit USD/US dollars suffix. It records exact decimal cents and emits the inclusive operator. Imprecise values, strict inequalities, lower bounds, foreign currency, unresolved dates or residual conditions do not stage a compiled cap. | Paid wages are bounded as exact wage cent-minutes. Approval verifies the exact cap. The resulting workbook shows observed wage cent-minutes against the bound. |
| Date and site | Approved first planning week, a weekday, an ISO date, an inclusive ISO range or an explicit English named date with year. A referenced schedule supplies its saved exact dates and site after compatibility checks. A site resolves to an approved ID. An explicit all-site choice stays distinguishable from an unstated site in the review. | The dates and site select the approved forecast grid. The service rejects changed bound fields and records the realized plan scope. |
| Coverage | Explicitly require full coverage or permit gaps. The review identifies full coverage as hard and authorizing the shortage objective as soft coverage. Unstated coverage stays for review. | The optimizer applies the coverage policy. The ledger records uncovered worker-intervals for the resulting plan. |
| Named employee availability | Add positive availability, remove a full dated day or same-day interval, or use the existing bounded weekend policy. The explicit employee ID or authorized roster name resolves to a stable worker. The interpretation records the site, exact local start, exclusive end, timezone and operation. | Opening the review leaves the approved snapshot unchanged. The immutable confirmed review records the applied snapshot. The named repair workbook includes the source, stable ID and bound fields. A separate exact release still governs a conflicting protected assignment. |

The paid-wage path matches the full statement. The local language parser separates the amount, inequality, planning window, site and coverage so additional text can trigger a useful question. An unquantified payroll ceiling asks for an exact amount and does not produce an ordinary cost result. The same-day employee absence uses the existing versioned roster, eligibility checks and daylight-saving validation. Additional availability creates eligibility to work within existing constraints. Actual selected assignments remain solver results.

The retained ledger binds effective settings from an approved planning input. A free-text command cannot change operating calendars, role coverage floors, skills, employee wages, working-time or rest limits, or commitment policies. Those still use their existing reviewed configuration and API workflows. Multiple employees, loose cross-turn requirements and unsupported service targets require separate review. When the name is ambiguous, the app displays authorized candidates. The existing manual candidate selection creates a structured review and currently does not carry the free-text excerpt into Excel.

## Checks and remaining coverage gap

The 39-test connected wage, general-chat and grounded routing gate passed before the post-scan safety checks. The adjoining 35-test compiler and named-workforce gate passed with the extra unquantified-ceiling check and an ordinary payroll control. The latter exercises a real exact-ID chat request from start to finish. The review preserved the original snapshot until approval, the solver rejected changing the protected assignment without a release, the explicitly released repair excluded the absent worker, and Excel retained the confirmed snapshot ID and original statement. Budget tests changed one confirmed cap, day, site and coverage policy at a time. The API rejected each altered bound field.

The familiar 60-case amount-variant regression remained 60/60, including 22 supported reviews and 38 safe blocks. On the previously studied 28 novel-language regression, exact determinations rose from 18/28 to 23/28. Correct reviews rose from 0/10 to 5/10. The other five valid requests still needed clarification. Neither historical regression emitted an analytical run on the chat turn. These familiar sets establish regression behavior, while the comparison team's separate held set measures generalization.

The independent discovery set identified a missing-amount hard wage ceiling that could reach ordinary payroll calculation. The frozen original outcome stays in the benchmark. The post-scan fix uses three fresh engineering phrases and the ordinary payroll control. Existing cost and feasibility evidence remains attached to the unchanged planning engines.

- [Development protocol](compiler-development.md)
- [Wage compilation and retained source](../../backend/chat/budget_formulation.py)
- [Named availability compilation](../../backend/chat/availability.py)
- [Immutable availability approval](../../backend/workforce_changes.py)
- [Workbook ledger](../../backend/workforce_export.py)
