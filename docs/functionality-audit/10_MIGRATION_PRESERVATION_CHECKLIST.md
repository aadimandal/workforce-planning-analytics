# Migration preservation checklist

| Feature IDs | Existing behavior | New interface / backend integration | Acceptance criterion |
|---|---|---|---|
| DATA-01..06 | Three input modes and raw mapping | Import wizard + `/demand/prepare` | Canonical rows/errors equal current fixtures |
| DATA-07 | Joined-detail prep CLI | analyst ingestion job | Same filters, dedupe, bucket expansion, outputs |
| CAL-01..03 | Hours, closures, special dates, overrides | business-settings UI + calendar service | Same future buckets for fixture configs |
| FCST-01..07 | Candidate models/backtests/model selection | `/forecasts/backtest`, `/forecasts/run` | Same folds, scores, selected model on fixtures |
| FCST-08 | direct-quantile or residual confidence | forecast settings/API metadata | Same confidence source, adjustment, prediction |
| COV-01..05 | static/ratio/threshold/fixed rules | role-rule editor + requirements service | Same role/bucket requirements |
| OPT-01..06 | two-stage role-capacity MILP | queued plan job | Same optimal shortage, costs, shifts within deterministic solver tolerance |
| CFG-01 | config import/export | versioned config API | current example configs import with no semantic loss |
| CFG-02 | `role_definitions` translation | migration adapter | legacy schema becomes equivalent roles/rules |
| OUT-01..02 | CSV/JSON/XLSX outputs | download/artifact service | filenames, columns, and anonymous role-slot meaning retained |
| UI-01..04 | manager workflows/explanations | React screens | all current actions reachable; validation errors surfaced |
| LEG-01 | separate legacy pipeline | decision record | explicitly retain, archive, or replace; do not silently drop |

Before cutover: run fixture parity for canonical demand, selected forecasts, requirements, optimizer summary, and workbook schema; test config migration; label all schedules as role-level capacity plans; and document any intentional behavior change.
