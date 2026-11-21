# Product-share forecasting

A named `policy.mixes` entry references a parent measure, SKU column, quantity column, unit, catalog and output measures. Each stable leaf has one group and a set of raw codes. A code replacement can be another alias of the same leaf. A display-name change preserves the leaf ID. Unknown qualifying codes, overlapping leaf aliases and conflicting alias classifications fail validation. Workload groups remain independently defined and may overlap under existing rule-combination policies.

For item-unit allocation, the parent sums the same quantity column in the same units. A different denominator, such as orders, requires an explicit `units_per_parent` conversion. The resulting item total is conditional on that rate. Output measures project the joint leaf vector through their existing SKU groups. The backend checks the projection against observed workload quantities. Refunds, returns and voids can be excluded by transaction-type groups on the parent and affected measures. Negative included quantities raise a validation error. The model estimates qualifying sales.

| Method | Volume used for estimating shares |
| --- | --- |
| Historical | All eligible prior observations |
| Rolling | Observations within the configured calendar-day window |
| Exponential | Prior volumes discounted by the configured half-life |
| Bayesian | Recent counts plus prior strength times the prior share vector |

Context can include location, weekday, period type, month or clock time. The estimator drops the last configured dimension until there is enough volume. Within the selected context, Bayesian estimation gives each product `(recent_count + strength × prior_share) / (recent_total + strength)`. A prior may use broader historical sales, manager weights dated by when they became known, a comparable product's sales for a new SKU, or equal mass across groups followed by equal mass within each group. The response includes the effective context, prior vector, training dates, recent counts and effective shares in stable product order.

The catalog can specify location or month eligibility, introduction and catalog-known dates, and dated availability changes with their own knowledge dates. An open-ended unavailable record represents discontinuation. A later known available record can reopen the SKU. Known stockout intervals censor the affected complete historical basket compositions before estimating shares. Future ineligible leaves receive zero allocation. Unknown availability remains a limitation. Stockout handling cannot recover lost sales or estimate substitution without additional evidence.
