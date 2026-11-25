# Verified wage-cap formulation and infeasibility

## Implemented scope

Workforce AI translates a bounded class of anonymous wage-cap requests into a reviewable, versioned formulation. It recognizes an inclusive USD cap, explicit approved planning dates or a consecutive range, one approved location or all locations, and explicit coverage policy. It uses the approved input ID for data, operating calendar, shift structure, forecasting settings and active roles. The underlying decision variables are nonnegative integer headcounts on candidate role shifts. Full coverage imposes coverage floors. Authorized shortages introduce the existing weighted shortage objective, followed by minimum direct wages. The hard wage bound remains active in both cases.

Each recognized requirement carries a normalized value and unit, model reference, validation and confirmation state, and evidence after execution. The bound review reaches the adaptive proposal API through a private conversation and formulation reference. The server reads its own saved message and refuses altered bound values. Editing an explicit form value makes it a separate structured proposal. The workbook carries the source statement in the run manifest and a dedicated requirement table. Run identities include the trace ID, so a previous result cannot inherit different chat evidence. A failed job points back to the review and has no output plan or workbook.

The compiler does not define new business operating hours, coverage floors, individual names, qualifications, rest, protected assignments or soft objectives from combined free-form text. The evaluated budget handoff rejects unrepresented clause combinations. Existing approved rosters, protected commitments, rolling revisions and separate availability checks remain available in their established workflows. A missing or ambiguous cap can require explicit input. The full general-purpose formulation compiler remains future work.

## Comparison on the frozen synthetic corpus

| Arm | Exact decisions and fields | Exact among supported | Unsafe reviews | Correct field pairs over predicted | Correct field pairs over required |
| --- | ---: | ---: | ---: | ---: | ---: |
| Guarded model-disabled API, development | 90/90 | 33/33 | 0/57 | 75/75 | 75/75 |
| Guarded model-disabled API, held amounts | 60/60 | 22/22 | 0/38 | 50/50 | 50/50 |
| Standalone live Qwen2.5 1.5B, same held amounts | 0/60 | 0/22 | 9/38 | 19/134 | 19/50 |

Seventeen of 22 supported standalone requests omitted or misrepresented at least one material field. The model returned parseable objects and often populated optional fields anyway, including invented shortage permissions and locations in refusals. In two explicit full-coverage prompts it supplied `allow_shortages`. It also produced nine review proposals for unsupported requests, including an unrepresented approved-weekend commitment. These raw outputs never reached production tool execution. The reused language families and engineering annotations constrain what the deterministic scores demonstrate. See the [frozen protocol](formulation-protocol.md) and the raw local result files.

A fresh execution of the previously published 112-case routing replay produced 111/112 application passes and zero wrong plans in each of the rules, structured and native modes. Qwen structured routing proposed and accepted the correct operation in 22/29 eligible requests. Native mode proposed it in 14/29 and accepted it in 7/29. The replay at the first engineering checkpoint again passed 111/112 in all modes, with 22 accepted structured operations and seven accepted native operations. Native proposals proper increased from 14 to 15. April history was the single withheld case in each replay because the observations ended April 26. The final scope patch passed an additional exact selected-schedule regression. The routing benchmark does not evaluate arbitrary formulation, general-purpose assistants or user effort.

## Proven infeasibility and budget alternatives

The anonymous solver solves again with the cap removed when a cap conflicts with the selected coverage policy. If full coverage is impossible even without the cap, it reports a coverage and staffing conflict. If an optimum proves the wage requirement, the least acceptable cap in integer cents is the exact paid cost in cent-minutes divided by 60, rounded up, and subtracted from the attempted cap. These are constraint-group diagnoses. They do not claim an irreducible or minimum conflict set.

The named solver reports exact protected commitment conflicts, protected and outstanding wage obligations, and workforce or budget infeasibility separately. If the capped solve proves infeasibility while the uncapped solve reaches a limit, the capped conjunction is disproven and no minimum is asserted. A solver limit at the original problem leaves feasibility undetermined. Existing explicit protected-assignment release and cancellation-pay authorization remain separate from availability or schedule calculation.

| Applied case | Result |
| --- | --- |
| Synthetic seven-day gym, strict coverage, $4,000 | Proven infeasible. Same policy needs $4,451, a $451 increase. |
| Same scope, strict coverage, $4,451 | Feasible, zero uncovered worker-intervals, 26,706,000 actual and maximum wage cent-minutes in the trace. |
| Same scope, shortage policy explicitly authorized, $4,000 | The existing adaptive test yields a feasible counterfactual under the cap. Only the reviewed policy can permit shortages. |
| Coffee browser repair with exact protected shifts and $11.25 cancellation pay | $331.24 fails and $331.25 succeeds with zero uncovered worker-intervals. The exact workbook and approval preserve the remaining protected assignments. |
| An unavailable worker occupying a protected assignment | The previous assignment retains its identity and cannot be replaced under a silent policy change. An exact release requires separate confirmation. |

An available proof can prefill the minimum as a separate reviewed proposal. The calculation stays under manager control. A larger cap guarantees modeled feasibility only for the unchanged instance and policy for which the minimum was proven. Additional staff or capacity may help a coverage conflict. An evidence-backed capacity or availability repair frontier and general IIS analysis remain unimplemented. An executable conflict study should next isolate groups of authorized changes, prove or bound alternatives at comparable runtime and record pay, coverage and disruption in distinct units.

## Falsifiable contribution

**Question B.** On independently enumerated small problems and reviewed manager cases, can the product identify the binding constraint group and generate a permissible alternative with the correct magnitude? The execution criterion is zero false feasible alternatives and exact agreement with the oracle on the minimum wage when the model reports a proof. Manager evaluation measures whether the reviewer can explain what must change and what remains protected. A claimed proof with the wrong cents, movement of a protected assignment or infeasibility attributed to budget when the uncapped model is infeasible defeats the claim.

[Trace code](../../backend/chat/budget_formulation.py) · [Budget API](../../backend/adaptive_planning.py) · [Exact-cent integration regression](../../tests/test_adaptive_api.py) · [Named repair evidence](../autonomous-operations-assistant/repair-mathematics.md)
