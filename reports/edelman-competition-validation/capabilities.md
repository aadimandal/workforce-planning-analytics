# Release architecture and supported requests

The release keeps guarded rules, typed review and deterministic solver execution. Optional installed Ollama models may suggest a structured operation for a supported analytical question. The server checks the operation and grounds numbers in the planner's result. A model never sets a paid-wage cap, releases a commitment or approves a named assignment. The evaluation baseline and the study mode use rules.

| User intent | Supported entry path | Scope and authority |
| --- | --- | --- |
| Forecast or explain a saved run | Chat and structured forecast controls | Supported forecast, staffing, settings and historical questions over the selected dataset or saved run. Numeric answers reference backend evidence. Unknown scopes and incompatible requests can be blocked. |
| Set a direct paid-wage ceiling | Structured form or verified chat review | One inclusive USD ceiling, approved location scope, start and bounded horizon, strict coverage or explicitly allowed shortages. A supported chat follow-up can supply or correct the ceiling while preserving other confirmed fields. |
| Resolve an impossible cap | Proposal review | Shows a verified minimum and additional amount when strict coverage is feasible without that cap. A protected-shift, capacity or resource-limit finding can prevent a valid monetary minimum. |
| Build a named plan | Employee rosters | Approved demand plan, imported eligibility and availability, paid-hours constraints and an optional wage cap. Product accepts at most 80 named employees per roster. Named schedule approval and protected shifts require explicit selection. |
| Change one person's time | Chat-opened or typed structured review | Identified worker and unambiguous date/interval or supported weekend pattern. Adds or removes availability against exact approved inputs. |
| Change two or more employees | Separate structured typed endpoint or chat shorthand | Two to 20 changes with distinct employee IDs. Chat uses one exact ID and ISO-date absence clause per employee, separated by semicolons. All succeed in one availability version or none apply. |
| Release protected shifts and repair | Explicit management forms | Each affected assignment ID and its cancellation amount require separate review. Existing approval stays effective until the revised roster is independently approved. Coverage, gap, wage and edit counts stay visible. |
| Compare methods | Review and study harness | Same approved input and canonical planner. Compare wage and assignment changes without selecting an unauthorized budget or dropping a protected shift. Durable Excel exports reconcile inputs, paid obligations and results. |
| Generalize to broader workforce rules | Structured policy-specific controls where verified | The anonymous chat ledger cannot express arbitrary labor-law, break, wage-floor, individual worker or cross-location policies. Recognition of an unsupported requirement does not make it executable. |
| Plan for uncertain reserves at scale | Offline research runners | Scenario, CVaR and above-80 experiments are research methods. Product exposes the validated roster limit and does not take reserve-planning actions. |

The earlier synthetic benchmark preferred guarded rules over the selected learner (37/46 versus 22/46 exact, 18/21 versus 8/21 supported reviews). The semantic guard prevented five unsafe proposals in the learned arm. The selected threshold added no improvement. TF-IDF neighbor field-copy proposed 17 unsafe reviews in 17 proposals, and the development-selected BM25 mixture regressed to 6/21. Three installed LLMs scored 0/36 on the known raw and constrained formulation prompts. The smaller optional structured router serves supported tool selection only. These prior experiments used agent-authored synthetic cases. The independent human-authored language challenge remains sealed and uncollected. [Prior tournament](../edelman-grand-challenge/ai-results.md) · [Prior formulation comparison](../edelman-local-intelligence/comparison-results.md) · [Independent challenge handoff](language-challenge/README.md)

```mermaid
flowchart LR
  A["Approved input versions"] --> B["Same contracted planning fields"]
  M["Structured form"] --> B
  C["Chat and typed requirement review"] --> B
  B --> D["Forecast, coverage and integer optimization"]
  D --> E["Verified proposal or scoped infeasibility"]
  E --> F["Named assignment and explicit manager approval"]
  F --> G["Absence review, protected releases and repair"]
  G --> H["Reconciled Excel workbook"]
```
