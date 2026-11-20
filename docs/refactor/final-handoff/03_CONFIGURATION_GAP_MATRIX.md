# Configuration gaps

Source of defaults: `app.py:31-43,206-370`, `src/planning_engine/workflow.py:21-82`, and `src/staffing_optimizer.py:23-44`; examples in `configs/coffee_shop_demo.json`. React: `frontend/src/main.tsx:5-50`. Values inherited from loaded configuration remain in spread objects, but preservation through actual UI round trips is not tested.

| Key / supported values and default | Current React / gap | Validation or dependency |
|---|---|---|
| `bucket_minutes`: 15/30/60 in UI; demo 30 | Missing control | Must align shifts and loaded demand; changing it requires revalidation |
| `operating_hours`: weekday `HH:MM-HH:MM`; demo 06:00–21:00 | Text fields present | Validate ranges and bucket alignment; raw dataset fingerprint depends on hours |
| `closed_weekdays`, `closed_dates`, `closed_date_ranges`, `special_operating_hours`: empty demo | No editor | Validate dates/ranges; special hours take precedence; invalidate prepared raw data |
| `location_overrides`: object; empty demo | No editor | Overrides replace shared rules/hours; preserve unedited keys |
| `roles`: name, hourly cost, maximum headcount | Existing entries editable; no add/remove | Validate uniqueness/nonnegative cost/cap; synchronize rules and windows on rename |
| `coverage_rules`: static, ratio, threshold | Existing entries editable; no add/remove | Static/threshold nonnegative; ratio positive; role must exist; retain multiple rules |
| `fixed_coverage_windows`: name/start/end/minimum/eligible roles/optional weekdays | No editor | Validate role references, times, and weekday scope |
| `shift_constraints`: minimum 2h, maximum 8h, start increment bucket, buffers 0 at engine; demo 4/8/30/15/15 | Fields present | `ShiftConstraints.validate` requires length alignment and valid buffer/increment |
| `backtest_settings`: metric MAE/WAPE, folds, minimum training days, evaluation horizon, forecast days, models; app defaults WAPE/2/112/7/7/all | Only future days | Add advanced controls; use existing defaults and selected models, validate observed dates |
| `confidence_label`: Typical P50, Cautious P80, Conservative P90 | Selector present | Preserve direct quantile vs residual fallback; no arbitrary quantile editor |
| `role_definitions`: legacy map; engine takes precedence over `roles` and `coverage_rules` | API inspection identifies; React blocks application | Implement lossless editing or explicit tested migration; preserve unknown entries |
| `source_columns`, attendance/type filters, `timezone` | CLI joined-detail configuration; no React controls | Preserve on import/export; CLI workflow may remain analyst-only |
| `input_mapping` and `data_source` | Partial mapping UI; no full configuration editor | Preserve mappings/unknown keys and validate against new source |

There are no supported break, overtime, consecutive-day, named-worker or configurable solver time-limit controls in the audited optimizer. `shortage_weight` is set to 1 by `compile_requirements`; do not add a setting implying otherwise. Current `/api/config/inspect` checks only a subset and React normalizes some absent fields on import. It must not be treated as full schema validation or a proven lossless round trip.
