# Prioritized UX implementation plan

Recommendations are proposals; none changes the current algorithms by itself. Complexity is relative and requires design/engineering validation.

| ID / priority | Problem and proposed change | Frontend / API work; reuse; complexity and risk | Acceptance criterion |
|---|---|---|---|
| R01 / P0 | UX01/07: identify active file and invalidate stale dataset/results when source or relevant config changes | Frontend state + API dataset provenance/revalidation; existing validation reused; medium, low computation risk if calculations unchanged | Replacement or changed calendar cannot silently run an old dataset; user sees exact active source and can rebuild. |
| R02 / P0 | UX02: ambiguous date handling and parsed examples | API expose `detect_datetime_format`/`parse_datetime`; frontend confirmation; medium, preserve selected format semantics | Ambiguous sample requires explicit order; preview matches actual mapping parser. |
| R03 / P1 | UX03/04: show validation issues and dropped-row summary | Frontend renders existing issues/count; API add total and row-level diagnostics only where feasible; medium, no change to aggregation | Users can inspect issue examples and count, and cannot miss excluded rows. |
| R04 / P1 | UX05/08: explain demand measurement and input types | Frontend copy/examples; existing builder unchanged; small, no engine risk | User can distinguish event counts from concurrent session occupancy. |
| R05 / P1 | UX06: mapping reuse and restart visibility | Frontend JSON import/export based on existing mapping keys; optional API validation; medium, low risk | Repeat upload restores mapping, shows mismatches and allows correction without silently applying a different field. |
| R06 / P2 | UX09: canonical export and summary | API download existing DataFrame, frontend review; medium, low risk | Downloaded CSV matches validated dataset used for plan. |
| R07 / P2 | UX10/12/13: field-level warnings, focus, reset stale messages | Frontend, optional API structured errors; small, no computational change | Keyboard user can locate/fix errors and sees a clear success state. |
| R08 / P3 | Joined-detail import access | Thin API adapter to `prepare_standardized_demand.prepare` with safe temporary files; larger, preserve its separate filtering/interval semantics | Synthetic CLI fixture produces identical outputs via both entry points. |

Quick wins: R04, R07 and rendering existing issue rows from R03. Medium: R01, R02, R05, R06. Larger: row-level diagnostics and R08. Evaluate privacy, session lifetime, limits and accessibility before deployment; the current API is an in-memory local prototype.
