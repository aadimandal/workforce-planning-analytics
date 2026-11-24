# Optimization evidence

The baseline was `9ed90bc9747f633192ab58defa373fc7680243af`. The cases below use generated data. The solver and physical shortage calculation are specified in [the scheduling methodology](../../docs/scheduling_methodology.md).

| Synthetic case | Audited behavior | Reproduced V1 behavior |
| --- | --- | --- |
| Senior at $30/h and Associate at $10/h, two hourly fixed floors accepting either, ordinary zero rule only for Senior | Two Senior hours cost $60. Adding a dummy Associate rule reduced cost to $20. | The compiler makes both roles available without a dummy rule. Two Associate hours cost $20, with full coverage. |
| Same fixed windows, all eligible roles capped at zero | Weighted shortage was 2, while the scenario reported 0 uncovered worker-slots. | Ordinary shortage is 0, fixed shortage is 2 and physical shortage is 2. The selected plan costs $0. |
| Two hourly needs [1, 3] with bucket caps [1, 3] | A role-wide minimum cap yielded staffing [1, 1]. | Per-bucket hard caps allow [1, 3]. |
| Two ordinary floors with shortage weights of 0.0000005 | The cost solve spent the tolerance on two shortages while reporting zero weighted shortage. | Scaling the objective to integer units and fixing its first-stage optimum maintains full coverage. The selected shifts cost $20. |
| Window entirely between bucket starts | The basic compiler omitted the floor. | The basic workflow and CLI reject windows whose endpoints do not align with the planning grid. |
| Zero arrivals and no initial queue | Zero servers met the target. The default candidate list started at one and imposed a station floor of one. | Zero is a default candidate. An explicit positive-only list retains its declared minimum. |
| Shift starts active coverage at midnight with a paid preparation buffer on the previous day | The Streamlit grid omitted the shift from its operating date. | The grid shows the worker only during active coverage. A simultaneous fixed-only gap appears in the physical shortage column. |

In the original audit's fixed-shortage probe only Senior was capped. After restoring Associate eligibility, that specific input has full coverage at $20. The second row above caps Associate as well to preserve a genuine fixed-only shortage and exercise the accounting defect independently. The basic workflow previously discarded the solver's fixed rows, and the scenario summary read only ordinary shortages.

## Restaurant API and workbook

The seeded restaurant transaction and queue fixture yielded these results through the operational API.

| Run | Paid worker-hours | Active worker-hours | Direct wages | Weighted shortage | Physical worker-slots missing | Modeled mean wait among starts | Modeled target |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | --- |
| Base | 15.5 | 15.5 | $255 | 0 | 0 | 60 seconds | Met |
| Checkout capped at one | 9.5 | 9.5 | $165 | 12 | 12 | 300 seconds | Failed |

The API regression independently sums paid and active time from the exported shift endpoints, multiplies paid hours by headcount and the configured wage, and checks the run ID and conditional wait cell for each workbook. The queue estimates depend on the declared arrivals, service process, staffing and simulation assumptions.

## Reproduce

```bash
python -m pytest -q tests/test_optimizer_oracle.py tests/test_optimizer_trust.py
python -m pytest -q tests/test_operational_inference.py -k allocation_to_both_roles
```

The oracle uses seeds 0 through 47, a compile-through wage case, a two-location case and a named-worker boundary example. Every anonymized shift solution was feasible within its input grid and caps and attained the enumerated minimum pair of weighted shortage and wage cost. Unmet floor counts, physical worker-slots, active time, paid time and wages reconciled with the selected workers. The named-worker example quantifies the limitation of aggregate role availability when two people are available in disjoint half-hours.

The combined optimizer, Streamlit, operating-period and operational API regression run passed 113 tests and two subtests. The [before-fix assertions](evidence/optimizer-before.txt) and [combined run output](evidence/optimizer-after.txt) preserve the verification evidence.
