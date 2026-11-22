# UX issues, prioritized

Severity describes potential impact, not observed user-study results. All UI behavior is source-inferred; usability effects are hypotheses pending user testing.

| ID | Severity / users | Evidence and current behavior | Friction / proposed improvement |
|---|---|---|---|
| UX01 | Critical / all | `main.tsx:19-20,27-28`: replacement raw upload or failed replacement leaves previous `dataset` and result intact | User may plan with old data believing a new file is active. Clearly invalidate/label old data and require confirmation of the active dataset. |
| UX02 | High / all | `main.tsx:28`, `demand_builder.py:20-39`: first column chosen as timestamp; detection/ambiguity controls not exposed; mapping defaults to mixed month-first | Incorrect dates may parse successfully. Surface detection, ambiguous-date confirmation and converted examples. |
| UX03 | High / all | `main.tsx:20`: outside-hours issues are reduced to generic alert, despite API returning issue rows | User cannot identify what to correct; show affected times, locations, counts and recovery link. |
| UX04 | High / all | `main.tsx:20,28`: invalid raw rows removed by `build_demand`; only aggregate status, no source-row diagnostics | Data may be omitted without enough evidence to judge impact. Show persistent warning/count and rejected-row reasons where available. |
| UX05 | High / manager | raw builder counts timestamped rows or sums quantity; no session interval expansion or booking-status filter (`demand_builder.py:50`) | Raw appointments can be interpreted as arrival counts rather than concurrent load. Explain exact measure and guide session-detail users to supported CLI. |
| UX06 | High / all | `main.tsx:17-20`, `backend/main.py:29-31`: state and dataset IDs are volatile | Repeat imports require remapping, restart loses data; make this visible and enable safe config/mapping reuse. |
| UX07 | High / all | mapping built under current calendar; `start_job` accepts same dataset ID with later config, no revalidation (`backend/main.py:147`) | Changing hours/bucket settings after preparation can leave inconsistent data. Show provenance and require revalidation/rebuild. |
| UX08 | Medium / first-time | labels mirror internal names; no clear path-specific schema and definition of demand (`main.tsx:28`) | Technical choices create cognitive load; use examples and contextual help. |
| UX09 | Medium / analyst | first 20 rows only; no transformed full download or QA report in React | Hard to audit interpretation; add concise summaries and download of reviewed canonical data via API. |
| UX10 | Medium / all | mapping selectors accept the same column; backend has no distinctness checks | Accidental mappings can look plausible; warn for suspicious combinations without changing computation. |
| UX11 | Medium / all | no upload/parse progress or disabled upload state (`main.tsx:19`) | Large work appears stalled; show busy state and recovery. |
| UX12 | Medium / accessibility | page-level `role=alert`, labels wrap controls, keyboard native controls; no field-level association (`main.tsx:26-28`) | Hard to locate offending field; use linked descriptions and focus management. Accessibility requires actual testing. |
| UX13 | Medium / all | `map()` does not clear a previous error on success | A stale warning can coexist with valid data; reset message on new action and show success. |
| UX14 | Low / all | raw preview `Grid` generic table; XP-inspired styling in `style.css` | Visual consistency exists, but long wide tables and technical labels may be difficult to scan; use a compact import review panel. |
