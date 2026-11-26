# Decision Studio architecture and operating scope

The studio answers a single operating question. Given an approved named roster and unexpected absences, what is the minimum feasible cost to keep coverage, and how does that cost change when the manager prioritizes protecting people or exact assignments?

```mermaid
flowchart LR
  A[Approved demand and business configuration] --> B[Reviewed forecast or budget draft]
  B --> C[Verified role staffing proposal]
  C --> D[Named roster and manager approval]
  D --> E[Guided absences and impact review]
  E --> F[Explicit availability approval]
  F --> G[Exact commitment release and pay authorization]
  G --> H[Reconciled repair alternatives]
  H --> I[Separate roster approval and Excel receipt]
```

| Step | Product behavior and authority |
| --- | --- |
| Approved source | The workspace binds an approved data/configuration/grid revision for wage and forecast work. An absence draft binds the approved named roster, employee and availability versions, local timezone and source fingerprint. |
| Enter or recover | A manager can open each supported workflow by button or a bounded chat command. When a material review cannot execute, a relevant chat response can open an editable draft with narrow suggestions. Forecast clarification can carry supported date, site and role into the draft from the stored, current chat turn. |
| Editable state | SQLite stores the two kinds of evidence separately: original language and per-field selections with provenance. Required fields and unresolved original scope stay visible. Draft ownership is scoped to the browser session. Edits check the draft revision and current source. Reopening a submitted result shows its source and receipt. A revision of a submitted result creates an editable copy that records the previous review identifier and revision. |
| Evaluate | The forecast pathway verifies the scoped operating grid and returns a scoped read. The wage pathway verifies the existing solver’s proposal and retains a guided trace. The absence pathway evaluates availability impact and creates an ordinary review of employees, dates, protected commitments and coverage risk. |
| Authorize | Availability changes, exact releases with cancellation pay and the final named schedule each require independent approval steps using the reviewed version. A proposed review can have a durable identifier before any approval. A repair comparison leaves the approved roster intact. |
| Verify and export | Independent calculations reconcile chosen assignments, mandatory coverage, protected work, affected employees, assignment adds and removes, changed paid minutes, wage caps and cancellation amounts. The approved workbook carries the named decision and related verification evidence. |

The React chat shell presents the guided forms, formal review and verified results. FastAPI routes the stored conservative chat assessment, typed workflow state and approved input references. Existing SciPy/HiGHS-backed models generate role and named proposals. SQLite stores records, revisions and approvals. Any optional research model returns a candidate for one approved field and receives no write, solver or authorization tools. The production path in this checkpoint is deterministic. [Guided API](../../backend/guided_decisions.py) · [Chat router](../../backend/chat/router.py) · [Guided React panel](../../frontend/src/guided-studio.tsx) · [Independent recount](../../backend/decision_verification.py)

## Scope and failure behavior

- The flagship accepts typed or suggested inputs for forecast date/site/role, wage cap and coverage, and named employee absence site/start/end. Release selection and exact cancellation amounts use the formal review. Repair objectives and limits use the confirmed approval state.
- The original text stays unresolved when a clause, exception, negation or combined goal needs review. A manager can complete the explicitly displayed fields as a separate request. The original material requirements remain visible and available in the receipt. Only the canonical separate request is evaluated. The model never guesses a contested employee identifier.
- Invalid or mismatched scope, shared employee names, inverted dates, infeasible budget caps, stale sources and conflicting draft revisions block execution or require correction. Duplicate submissions of a finalized revision reopen the recorded result.
- An individual or assignment stability bound needs a comparable, authorized repair baseline. Live frontier bounds in the flagship use full required coverage. Separate, explicitly authorized shortages remain supported by the existing solver; they change the comparison assumptions. A limit or an incomplete optimization stage can leave a result unresolved. Exact protection and budget rules still apply.
- Existing forecasting and planning remain available in their earlier product surfaces. A new model is unnecessary for this bounded workflow. A deployment with external users still needs authentication, stronger operational isolation than local browser ownership, and a reviewed data-handling arrangement.
