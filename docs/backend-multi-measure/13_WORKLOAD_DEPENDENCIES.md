# Cross-period workload dependencies

A rule attached to a destination period policy selects source measure terms. A source term names its period type, measure and relationship. Match within the same location and use either `same_date` or `date_offset` (−31 through +31 calendar days). Set cardinality to `one` or explicitly aggregate `all` matches. Optional ordering compares actual boundaries and permits only sources before or after the destination. Each date uses the effective calendar after closures and exceptions. The resolver reports missing and ambiguous matches, duplicate contributions, ordering conflicts and cycles in the resolved dependency graph. There is no nearest-period fallback.

Rule dates and weekdays constrain the **destination**. The rule ID and its defining configuration scope survive into the explanation. A request can select a single destination without also scheduling the source. All required source quantities remain mandatory.

## Supported headcount transformations

For each input term, collect the measure values across all buckets of all matched source instances. Reduce that collection once using the specified `sum` or `maximum`. Maximum means the largest single source bucket. Multiply by the term coefficient. Sum the converted terms. A ratio uses ceiling of that total divided by units per worker. A threshold uses the configured headcount at or above the threshold. A fixed rule can require a constant headcount conditional on the source period and measure being available. Same-period rules instead transform the quantities in each destination bucket.

Place the resulting headcount in the whole destination interval or the specified aligned subwindow. For 120 items at 60 per cook, four half-hour prep buckets each require two cooks. The source volume stays 120. The headcount represents four paid staff-hours if those exact shifts are feasible without buffers. The trace stores one `source_workload`, the source bucket counts, sums, maxima, filters and the resulting time-indexed headcounts. The compiled coverage records expose the final combined core and variable requirements.

Mixed units require an explicitly named common workload unit and a coefficient on each term. Equal-unit terms may use a coefficient of one. A repeated measure from the same actual instance fails validation. Adding measures from overlapping classifications requires explicit confirmation via `allow_overlapping_measures` unless the include groups prove disjoint. This option represents a deliberate assertion about distinct tasks. It cannot establish statistically calibrated uncertainty for the combined quantity.

## Reserved deadline contract

Level A provides deterministic interval headcounts. Level B would allocate productive minutes across time before a deadline. Capability discovery marks work completion unsupported. Its reserved request contract describes demand conversion, eligible roles, execution periods, earliest start, deadline offsets, resource pool, productive capacity and predecessors. The reserved output distinguishes required, completed-by-deadline and unfinished minutes. Executable configurations reject these future fields.

Implementation would need task/bucket allocation variables, a capacity constraint shared by competing tasks, completion balances with deadlines, precedence constraints and a documented objective for unfinished work. An input of 120 orders × two minutes yields 240 required work minutes. V1 does not spread those minutes over a prep window or claim that a deadline was met.
