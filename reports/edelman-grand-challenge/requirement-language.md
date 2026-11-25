# Typed wage-review requirements

The application can bind an inclusive direct-wage ceiling, a planning start and duration, a configured location or all approved locations, and one coverage policy in a single chat turn. The deterministic compiler resolves each scope clause against the approved planning input, converts USD to integer cents, and requires the user to review the resolved form before forecasting and optimization.

On a conversation linked to approved synthetic demand, enter “Plan with a payroll ceiling for Friday at North and require full coverage.” The assistant asks for the cap and retains the date, site and policy. Answer “$700.50” to open a review. A later “Actually make that $650.25” creates a new review with only the wage ceiling changed. The form also retains any date, site or policy selected in a previously successful review. Relative dates resolve from the approved planning origin and the review displays the resulting dates.

## Trace and enforcement

Each typed chat requirement records its source turn and character span, stable entity identifier, normalized operator and value, units, applicable scope, hard or soft classification, confirmation and implementation reference. The mathematical fingerprint uses typed values and scope so different phrasing can yield the same specification. The typed wage limit is inclusive. Full coverage is binding. Explicit permission for shortages enables the existing shortage objective. The underlying solver, financial units and forecast are the same as in the ordinary adaptive planning endpoint.

The workspace-scoped conversation ledger persists in SQLite and records missing or blocked requirements alongside the last understood evidence. Multiple dollar amounts, conflicting coverage policies and detected unsupported clauses yield a clarification without starting a job. A full restatement resolves a blocked review. The service checks the active formulation when a proposal begins, again inside the transaction that publishes a completed run, and before approving previously calculated commitments. A successful publication records confirmation and links the ledger to the immutable result. The downloadable Excel workbook includes the source evidence and solver-result checks.

## Validation

The focused test command covers the new requirement language, existing wage grammar and adaptive planning API.

```sh
WPA_CHAT_PROVIDER=disabled WPA_GEMINI_ENABLED=0 OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 \
  python -m pytest -q tests/test_requirement_language.py tests/test_local_budget_compiler.py tests/test_adaptive_api.py
```

The focused command passed 17 tests. The follow-up run across autonomous chat, management intent, the requirement language and the local budget compiler passed 132 tests. The new tests independently assert source spans, normalized dates, site IDs and cap arithmetic. They sum realized shift wages, compare the total with the optimizer’s wage-cent-minutes, and check strict coverage and site scope. They also exercise conflicting and unsupported turns, correction of a confirmed form, replay, separate-application-process restart, and a real solve whose old result is held until a newer chat correction has been recorded.

## Scope limits

This is a production increment for anonymous staffing capacity. Corrections apply to the wage ceiling. Named availability, protected assignments, individual wages, rest, cancellation pay and schedule disruption require dedicated workforce workflows. The composer identifies common named follow-ups as out of scope for the wage review. Arbitrary multi-turn formulation, general-purpose requirement extraction and joint named optimization through this ledger remain open. This evidence verifies the accepted requirement types used by this lane and contributes to Gate 3.

The canonical fingerprint describes staged typed semantics. The published manifest separately records confirmed form values and confirmed scope. A budget-only utterance can share a staged fingerprint across different valid form selections. The run and artifact identifiers, approved source, and confirmed fields identify the executed plan.
