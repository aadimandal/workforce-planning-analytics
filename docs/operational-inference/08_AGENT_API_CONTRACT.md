# Version 1 analytical API

Use the existing `/api/operations/v1` routes. `GET /capabilities` returns supported estimators, queue discipline, boundary policies and the configuration schema. FastAPI's `/openapi.json` describes requests, typed observations, product forecasts, scenarios, capacity hypotheses and queue metrics. The public API can be used without AI. Operations below are relative to `/api/operations/v1/workspaces/{workspace_id}`.

| Operation | Input and result |
| --- | --- |
| GET `/configuration`, GET `/periods` | Read active settings, revision, resolved period policies and defining scopes. |
| POST `/validate`, POST `/proposals` | Submit the complete candidate configuration, current revision and impact dates. Optionally bind to a raw upload and its candidate revision for column validation. |
| POST `/timing` | Supply revision, optional proposal ID, raw ID, candidate revision, timestamp/location mapping, station ID and date range. Receive recorded events, quality diagnostics, sustained intervals and competing capacity hypotheses. Set `compare_simulation` to compare a conditional simulation with the evidence and optional direct observations. |
| POST `/prepare`, POST `/activate` | Use the existing source validation and activation workflow. Preparing analytical history requires complete observation spans for each location. |
| POST `/preview` | A forecast preview uses the activated dataset, dataset revision, policy revision and requested dates. Include `compare_share_methods` for chronological comparison. Include `joint_workload_quantile` and `joint_workload_rules` for empirical workload protection. Historical or hypothetical quantities can also drive queue simulations. |
| POST `/proposals/{id}/apply` | Apply an explicitly approved candidate against its original revision. A competing approval or superseded bound source returns HTTP 409. |
| GET `/previews/{id}/workbook` | Download the immutable result snapshot. Request a fresh preview after changing assumptions. |

A manager can change a prior, product's known availability, service-time distribution, historical staffing anchor or service target in a proposal and compare the resulting preview with the active settings. Neither timing exploration nor optimization applies the proposal. Source replacement is checked before and after a long calculation. Changes to share or queue parameters reuse correctly prepared raw quantities. Changes to underlying measure definitions or observation calendars require revalidation.

Response fields separate recorded data (`observed`), derived empirical summaries (`derived_capacity`, backtest metrics), declared assumptions, product scenarios and queue estimates. Joint scenario arrays use the product order declared in the report. Each row of `units` is one entire draw. The same draw index links compatible buckets. `recommended_capacity` may be null. Always check `plan.queue_validation` for the actual shift outcome.

Domain validation returns HTTP 422 with a code and message. Examples include `mix_units`, `unknown_sku`, `mix_denominator`, `mix_filter`, `joint_scope`, `no_available_product`, `queue_limit` and `queue_timeout`. Invalid typed settings also return field-specific validation errors. [Executable requests and sample configuration](../../examples/inference_workflows.py)
