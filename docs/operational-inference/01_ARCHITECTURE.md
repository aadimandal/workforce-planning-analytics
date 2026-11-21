# Product allocation and service-station planning

A lunch forecast can drive two different staffing decisions. The mix of food items determines prep workload before lunch. The number and timing of customers determine how many cashiers might meet a waiting-time target during lunch. Both feed the existing role-level planner.

| Stage | Input | Output |
| --- | --- | --- |
| Prepare | Workspace-owned transactions, declared observation dates, operating calendar | Existing measured bucket quantities |
| Forecast | Aggregate measure and existing forecast settings | Selected registry forecast, point prediction and protected planning quantity |
| Allocate | Parent forecast, catalog, filtered history and known availability | Coherent product vectors, operational measures, empirical scenarios |
| Examine timing | Completion sequence and station definition | Completion gaps, sustained throughput intervals and conditional capacity hypotheses |
| Simulate | Assumed arrivals, service distribution and candidate server counts | Customer waits, queue occupancy and a service-level staffing floor |
| Plan | Workload rules, staffing floors and shift constraints | Minimum-shortage, minimum-cost anonymous role shifts |
| Check | Actual scheduled coverage and the same simulated demand assumptions | Post-solve service-target result |

The configuration stores both features under an operating policy. They inherit through business, period type, location/type and dated slot overrides. An entry with the same ID replaces the entire inherited record. A null entry removes it. A dated preview resolves the same calendar, cross-period references and exceptions used by ordinary planning. The existing workspace revision, raw upload, candidate preparation, activation and proposal approval rules apply.

The executable example exercises the public API in process, from a synthetic POS upload through the final staffing check. Run `python examples/inference_workflows.py` from the repository root. [Example](../../examples/inference_workflows.py) · [API contract](08_AGENT_API_CONTRACT.md)

Use `--api http://127.0.0.1:8000` to run the same example against an existing local server.

## Reading guide

- [Share models and availability](02_PRODUCT_SHARE_FORECASTING.md) and [calibration and reconciliation](03_PRODUCT_BACKTEST_AND_UNCERTAINTY.md)
- [Completion timing](04_TRANSACTION_TIMING.md), [capacity hypotheses](05_CAPACITY_PLATEAU_DISCOVERY.md) and [queue simulation](06_QUEUE_MODELING.md)
- [Staffing integration](07_STAFFING_INTEGRATION.md), [verification](09_TEST_AND_VALIDATION_REPORT.md) and [implementation boundaries](10_IMPLEMENTATION_STATUS.md)
