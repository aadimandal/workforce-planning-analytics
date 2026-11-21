# Period configuration API

Create a workspace with `POST /api/workspaces`. Operational routes use the prefix `/api/operations/v1`. Discover supported operations and configuration JSON Schema at `GET /capabilities` under that prefix. OpenAPI describes request and response types at the server root. The following routes are relative to `/api/operations/v1/workspaces/{workspace_id}`.

| Method and path | Purpose |
| --- | --- |
| GET `/configuration` | Read the current configuration and policy revision. New workspaces start at revision zero. |
| POST `/validate` | Submit a complete candidate configuration, base revision and inclusive start/end dates. Receive semantic validation, effective changes, scope, warnings and resolved source links. No proposal is stored. |
| POST `/proposals` | Perform the same assessment and store the candidate under a proposal ID. |
| GET `/periods` | Resolve effective periods, dependency matches and available measures for dates and revision. Accepts an optional proposal ID. |
| POST `/preview` | Solve the whole range or specified destination IDs. Supply a proposal ID to preview an unapproved change. |
| POST `/proposals/{id}/apply` | Apply a stored proposal using its base revision and explicit `approved: true`. |
| POST `/prepare` | Prepare a workspace-owned raw upload under the approved classification rules. Returns a candidate and an observed-demand preview. |
| POST `/activate` | Explicitly activate that candidate and obtain its dataset revision. |
| GET `/previews/{id}/workbook` | Download a snapshot. The optional `scenario` selects a previously solved continuity comparison. |

An agent should read the configuration, edit the smallest applicable scope, validate, propose, inspect the resolved links and preview, present the changed fields and consequences, then apply after manager approval. Two concurrent approvals against the same revision produce one success and one HTTP 409. Reload the current document, reapply the intended edits and request approval of the new proposal. Full-document proposals support creating, disabling, duplicating and editing types, rules, schedules, product classifications and exceptions.

## Preview inputs and safeguards

- `hypothetical` takes explicit period/measure/timestamp/value records. Every required bucket must be present, including explicit zeros.
- `historical` reads the confirmed prepared observations.
- `forecast` runs model selection and confidence calibration using observed history before the planning cutoff. An optional `forecast_through` sets a hard latest source date. Otherwise the calendar expands for each required source offset.
- `compare` names one destination instance and role. The response includes three fully solved policies, paid hours, slot quantities, shortage and cost. `workbook_measure` selects the forecast series shown in the weekly grid. Without it, the scalar forecast field is blank. Detail sheets retain the individual measures, role shifts, continuity and rule explanations.
- Historical and forecast requests require the active dataset ID and its current dataset revision. The separate policy revision guards configuration changes. Preparing a candidate requires the raw upload's current candidate revision. Source replacement blocks planning until explicit activation.
- The preview stores a downloadable result snapshot. It does not apply a configuration or activate a dataset. Saving snapshots and proposals uses the existing process lifetime. Exported JSON can initialize another workspace through the proposal workflow.

## Error handling

Structural errors return HTTP 422 with field paths and typed errors. An unsupported selector includes `unsupported_selector`. Domain validation returns HTTP 422 with `detail.code`, a manager-readable message and contextual identifiers when available.

| Examples | Recovery |
| --- | --- |
| `bucket_alignment`, `period_overlap`, `outside_period` | Correct the local boundaries or planning interval. |
| `unknown_role`, `unknown_group`, `unknown_column`, `unknown_measure` | Review stable keys, source headers and enabled measures. |
| `missing_destination`, `missing_source`, `ambiguous_source`, `temporal_order`, `dependency_cycle` | Inspect the schedule, exceptions, offset, cardinality and ordering. |
| `duplicate_source`, `incompatible_units`, `overlapping_measures` | Correct the measure definitions, binding or conversion. |
| `ambiguous_transaction_bucket`, `unobserved_date`, `closed_bucket` | Review timestamps, business hours and completeness declarations. |
| `missing_forecast`, `forecast_horizon`, `insufficient_history` | Supply complete bucket values, extend the forecast horizon or review the available observed dates. |
| HTTP 409 | Refresh the policy or dataset revision, prepare data again if its classification changed, and review the replacement. |

Dry-run impact is date bounded. The planner validates actual source and destination relationships again for every requested planning horizon.

To check measure and product fields against a specific upload during validation, include its `raw_id` and `candidate_revision` in the proposal. Approval of a source-bound proposal also checks that the upload and mapping revision are still current.
