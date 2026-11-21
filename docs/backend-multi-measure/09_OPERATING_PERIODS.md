# Operating periods, measures and forecasting

A location has a recurring weekday schedule and can have zero or several open intervals each day. A scheduled slot names exactly one reusable type. The local date, location ID and slot ID form the instance ID, for example `downtown/2026-01-16/prep`. The interval includes its start and excludes its end. Weekdays run from Monday (0) through Sunday (6). A 15-minute grid admits 11:15. A 30-minute grid rejects it. Touching periods are permitted. Overlap, overnight windows and endpoints off the grid fail validation.

A location's inclusive closure ranges remove whole dates. An entry in its date-keyed `exceptions` replaces the entire schedule for that date, including closures. An empty list closes that date. An explicit replacement can change a slot's hours, type and policy. Disabling a period type removes its instances from the calendar. IDs in a day's remaining schedule must be unique.

## Building observed demand

Upload a transaction file with the ordinary raw upload endpoint. Map its timestamp and location columns, or give a constant location. Split date and time columns are supported. Use local wall time and an explicit timestamp format for non-ISO dates. The source mapping names complete observation spans for each location. A row in a closed bucket or outside the declared spans raises an error. An empty open bucket inside a complete span has observed demand zero. An undeclared location/date contributes no observation. A closed gap has no ordinary demand bucket.

A measure defines its unit, aggregation and optional product groups. Groups match exact source values in a specified column. Inclusion groups use a union. Period exclusions and then measure exclusions remove matching records. Empty inclusion lists accept all remaining records. Different measures may draw on the same row. Use distinct measures for core workload, incremental workload and specialist duties.

| Operation | Meaning |
| --- | --- |
| `count_rows` | Number of qualifying source lines |
| `sum` | Sum of finite, nonnegative values from the named column |
| `count_distinct` | Unique nonblank values of the named ID per location and bucket |

Keep transaction IDs as text to preserve leading zeros. For each distinct-count measure, each location/date/transaction must have a single qualifying event bucket. An ambiguous ID across buckets fails preparation. Supply the transaction event timestamp when line items carry separate scan times.

## Forecast scope and risk

The default forecast scope pools a measure across applicable open period types. Location and bucket time retain their meanings in the existing models. Setting the measure's forecast partition to `period_type` explicitly separates its series. Scope, candidate parameters, evaluation horizon, minimum training history, ranking metric and confidence belong to the measure. The existing chronological backtest, candidate ranking, fitted predictions and confidence transformations are reused.

The training cutoff is midnight on the earliest relevant scheduled date, including a destination with no measured demand of its own. A prep-only request also forecasts the measures needed from its source periods. This permits tomorrow's demand to drive today's headcount. Measures from source-only periods that no selected rule uses do not require a fit. Ineligible models and insufficient observed dates are reported explicitly. Conservative uses the audited P90 behavior for each measure. Summing protected bucket values or different marginal P90 forecasts yields a staffing input with no calibrated joint quantile guarantee.
