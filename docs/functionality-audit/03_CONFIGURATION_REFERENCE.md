# Configuration reference

| Key | Type / default | Validity and effect | Source / UI |
|---|---|---|---|
| `bucket_minutes` | integer; examples 30 | UI restricts 15/30/60; core accepts positive divisor of 60 | `app.py`, `forecast_baseline.py` |
| `timezone` | string; required by standardized-prep config | Metadata/contract only in reviewed prep code; timestamps remain local naive values | `prepare_standardized_demand.py` |
| `operating_hours` | map weekday -> `HH:MM-HH:MM` | required; defines demand-covering calendar | `planning_calendar.py`, UI editor |
| `closed_weekdays` | list[int]; `[]` | recurring closures | `planning_calendar.py` |
| `closed_dates` | list[date]; `[]` | one-day closures | `planning_calendar.py` |
| `closed_date_ranges` | list `{start,end}`; `[]` | inclusive closure ranges | `planning_calendar.py` |
| `special_operating_hours` | map date -> window; `{}` | takes precedence over closure checks | `planning_calendar.py` |
| `location_overrides` | map location -> partial config | replaces shared hours/rules where supplied | `planning_calendar.py`, `coverage_rules.py` |
| `roles` | list | `role_id`, nonnegative `hourly_cost`, optional nonnegative `maximum_headcount` | `coverage_rules.load_role_config` |
| `coverage_rules` | list | each must reference role; type `static`, `ratio`, or `threshold` | `coverage_rules.compile_requirements` |
| `minimum_headcount` | integer | static count or threshold count; nonnegative | coverage rules/fixed windows |
| `demand_units_per_worker` | number | required and >0 for ratio rule | coverage rules |
| `threshold` | number | nonnegative for threshold rule | coverage rules |
| `fixed_coverage_windows` | list | `name,start,end,minimum_headcount,eligible_roles`, optional weekdays | `compile_fixed_coverage` |
| `shift_constraints.minimum_hours` | float; 2 in engine | shortest paid shift inclusive of buffers | `workflow.make_plan` |
| `shift_constraints.maximum_hours` | float; 8 in engine | longest paid shift inclusive of buffers | `workflow.make_plan` |
| `shift_constraints.start_increment_minutes` | int; bucket size | permitted coverage-start spacing | `candidate_shifts` |
| `shift_constraints.pre_shift_buffer_minutes` | int; 0 engine/default UI 15 | paid time before coverage | optimizer/UI |
| `shift_constraints.post_shift_buffer_minutes` | int; 0 engine/default UI 15 | paid time after coverage | optimizer/UI |
| `input_mapping` | object | raw source column mapping / parsing and demand measure | `app.py`, `demand_builder.py` |
| `data_source` | object | UI demo marker; removed for uploaded data | `app.py` |
| `backtest_settings.metric` | `mae` or `wape`; UI default WAPE | candidate selection measure | `app.py` |
| `backtest_settings.folds` | int; UI default 2 | rolling test folds | `app.py` |
| `backtest_settings.training_days` | int; UI default 112 | minimum historic days | `app.py` |
| `backtest_settings.evaluation_horizon_days` | int; UI default 7 | test horizon | `app.py` |
| `backtest_settings.forecast_days` | int; UI default 7 | future calendar days | `app.py` |
| `backtest_settings.confidence_label` | Typical | Typical/P50, Cautious/P80, Conservative/P90 | `forecast_confidence.py` |
| `backtest_settings.models` | list; all candidates | approved candidate subset | `forecast_candidates.py` |
| `source_columns` | map | standardized-prep required source mapping | `prepare_standardized_demand.py` |
| `include_attendance_statuses` | list | standardized-prep inclusion filter | `prepare_standardized_demand.py` |
| `exclude_event_types` | list | standardized-prep exclusion filter | `prepare_standardized_demand.py` |

Compatibility: `role_definitions` is accepted by `solver_config` but removed when the UI writes current configuration. Future APIs should accept a versioned request schema rather than silently guessing either format.
