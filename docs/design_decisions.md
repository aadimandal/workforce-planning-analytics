# Design decisions

The register distinguishes verified implementation choices from the interpretation of their trade-offs. Each choice refers to the completed research workflow unless labeled as part of the synthetic repository demonstration.

| Context | Alternatives considered | Retained approach and evidence | Trade-offs and limits |
| --- | --- | --- | --- |
| Workload timing | Session-level counts or longer staffing blocks. | Half-hour operating intervals align the buffered booking target with headcount scheduling. | Aggregation keeps the shifts manageable. Staffing variability within a half-hour remains an approximation. |
| Planning horizon | Short operational forecasts or longer financial outlooks. | A four-week plan gives managers a near-term scheduling view and a later planning view. Workload evidence and coverage can vary by forecast week. | Longer periods add uncertainty. The rolling plan allows updated booking evidence for editable weeks. |
| Forecast inputs | Earlier membership-enabled models and registration-only inputs. | The frozen model uses registration workload and calendar features. This removes the requirement to obtain complete and compatible membership metrics at each facility and origin. | Membership may explain some demand variation. A valid, stable feed and a matched evaluation would be needed before adding it. |
| Forecast target | A point estimate or demand thresholds. | Separate conditional quantile forecasts support multiple demand-protection levels and reveal different cost–coverage choices. | Historical exceedance was higher than intended. Recalibration requires later chronological testing. |
| Staffing choices | A single recommended schedule or an explicit set of trade-offs. | The workflow uses three forecast-protection levels and two shift policies. Matched testing supports manager comparison of coverage, paid time and timing. | Manager preferences and actual service quality can change the preferred option. |
| Shift construction | Rule-only hand scheduling or a mixed-integer optimization. | Candidate selection enforces coverage, concurrent capacity and contiguous-duration limits. A later worker assignment determines modeled paid hours. | The shift objective is a proxy. Final wages include downstream work-block rules. |
| Employee assignment | Assign named staff directly or model anonymous shifts. | The planner produces anonymous requirements and shifts for managers to assign. The historical evidence cannot establish actual availability, credentials or duty commitments. | A manager still checks employee coverage, qualifications and schedule feasibility. |
| Weekly revision | Rebuild all weeks or preserve staffing commitments. | The retained workflow refreshes workload after a new week and preserves committed near-term staffing on its reference policy. Archived revisions keep a reviewable lineage. | Newly forecast shortages may appear inside locked weeks and require a separate management decision. |
| Learning-based policy | Q-learning or fixed-rule and sequential optimization baselines. | The V12 experiment found no clear gain over the available rule comparisons at matched budget or coverage. The completed workflow retained deterministic forecasting and sequential shift optimization. | A later adaptive study would need more editable decisions and later evaluation periods. |
| Manager interface | Direct scripts or an operating workflow around validation and review. | The manager interface organizes data validation, forecast options, schedule review and exports. It leaves decisions about the live roster with the operating team. | Use in practice depends on input completeness, understandable exceptions and local ownership. |
| Operating model | A hosted backend or a locally run planner. | The packaged planner computes locally, handles approved inputs and exports through its local workflow. | Local setup and access controls remain important. Deployment and data administration are separate from this repository demonstration. |
| Public reproduction | Reuse partner booking histories or demonstrate with synthetic fixtures. | This repository uses synthetic data for reproducible public-facing examples and documents the research method separately. | Synthetic output tests the documented workflow. Historical research metrics require authorization and their original protected evidence. |

## Research-only reinforcement learning

The separate V12 experiment used tabular Q-learning to choose among four weekly headcount profiles: forecast floor, a peak-period buffer, an all-day buffer or preservation of prior headcount. Capacity-relative state bins use the mean and maximum forecast-based trainer requirements, the share of intervals reaching capacity and a prior staffing summary. The feasibility layer projects any action into valid shifts using the mixed-integer scheduler. Realized workload enters the training reward.

For a scored week, `K` is concurrent trainer capacity multiplied by the number of half-hour intervals and by half an hour. `P` is paid trainer-hours, `U` is uncovered trainer-hours, `E` is excess active trainer-hours and `V` is the sum of absolute changes in scheduled headcount on half-hours shared with the prior plan. The recorded normalized reward is

```text
reward = −(P / K + λ × U / K + 0.1 × E / K + 0.05 × V / (2 × K))
```

The factor of two in the last denominator converts the change measured in half-hour headcounts to the same time basis. The shortage weights of 1, 4 and 12 are dimensionless preferences. Agents trained for 100 episodes per seed and shortage weight, using seeds 7, 42 and 99. The experiment separated training origins chronologically from later evaluation and included static optimization, sequential optimization and fixed-action comparisons. Matched-budget comparisons seek lower shortage with no greater modeled expense. Matched-coverage comparisons seek lower modeled expense with no greater shortage. In some comparisons with sequential optimization, lower shortages came with higher modeled expense. The stronger archived experiment found no strict improvement against the fixed-rule comparison envelope at matched budget or matched coverage. In the scored design only one week could be changed and any action the agent selected could also be generated by a fixed rule.

Weekly production revisions recalculate forecasts and solve a scheduling problem with protected commitments. Reinforcement learning was retained as a negative research result and remains outside that workflow.

See [Demand forecasting and evaluation](forecasting_evaluation.md) and [Strategic analysis](strategic_analysis.md).
