# Period types and inheritance

A period type has a stable dictionary key, manager-facing name, description, enabled flag and policy. A location schedules a type by key. Display names can change without changing relationships. Duplicating a type means adding its definition under a new key, updating its name and proposing that configuration. This produces an independently editable type. Referencing the original key from several slots reuses the same type.

## Effective settings

The resolver applies these layers in order.

1. Business defaults.
2. Period-type policy.
3. The location's override for that type.
4. Policy on the scheduled slot, including a date-specific replacement slot.

For `roles`, `rules` and `fixed_windows`, dictionary entries replace entire records by stable key. A rule or fixed-window value of `null` removes an inherited entry. A replacement role policy carries its own core and continuity settings. Shift settings override individual named fields. Measure and product-exclusion lists replace the previous list, including an explicit empty list. Omitted fields inherit. The effective response contains resolved values and the last defining scope for each overridden entry.

A transaction can be excluded from a measure, excluded from all measures in one type, or included in a different measure used for incremental coverage or a dedicated role. Full-period core slots describe continuity. To exclude an item from demand-driven core coverage while retaining its peak or specialist workload, reference different filtered measures in those rules.

## Impact and reuse

Proposal responses compare effective instances over the specified impact horizon. The diff includes changes outside that horizon in the submitted configuration. The impact lists include locations, dates, applicable roles and measures for changed instances. Dependencies carry relevant source classification and forecast settings into the destination comparison. A cook policy change at one site leaves a different site's service-period configurations intact.

Prepared data can be reused across cost, coverage and continuity changes. The history fingerprint covers observed period boundaries, measure definitions, referenced product classifications and enabled measures for each declared location/date. A change to historical classification or boundaries requires fresh preparation and activation. Preview calculations are snapshots. Re-running a pooled forecast can propagate changed training observations beyond the periods whose local configuration changed. The impact report describes configuration differences and resolved links within the requested dates.
