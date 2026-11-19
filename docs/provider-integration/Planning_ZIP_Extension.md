# V20 single-upload planning ZIP extension

The V20 manager adapter in `app/v20_planning.py` accepts one standardized CSV or one ZIP. The validated provider contract and commercial package reader are unchanged. This note documents the additional planning files recognized by the V20 adapter only; it does not approve new demand semantics or certify a live provider export.

## Base contract stays unchanged

A ZIP must contain these flat root members:

```text
manifest.json
operating_history.csv
```

The manifest uses `schema_version: "sogility.commercial-package/1.0"`, the selected facility's `location_id` and exact IANA `timezone`, `export_cutoff`, and `dataset_kind` consistent with its operating-history table. The existing reader validates the manifest and export metadata. The operating-history table retains these **13 required fields**, in their existing semantics:

```text
location_id,block_start_dt,core_registrations_load,active_members,membership_change_1m,membership_change_3m,membership_change_6m,location_timezone,export_cutoff,coverage_start,coverage_end_exclusive,schema_version,load_definition
```

Its `schema_version` remains `sogility.operating-history/1.0`; `load_definition` remains `legacy_buffered_core_registrations_v1`. Existing optional `dataset_kind` and `historical_calendar_json` columns remain as previously supported. No changed attendance target, session-buffer interpretation, cancellation definition or provider API is introduced. Other sites require a facility-identified provider CSV; V20 does not relabel an unscoped legacy Westfield table into another facility.

Previously approved optional analytical logical tables remain subject to `commercial_package.py` and `membership_intelligence.ADDITIONAL_TABLES`. Invalid optional analytical tables generate an explicit disabled-table warning and do not disable otherwise valid staffing. That existing isolation rule is distinct from planning adjuncts below.

## Optional V20 planning adjuncts

All three are optional root members of the **same** ZIP. Omit a table when it is unnecessary; do not upload raw database extracts or personal/contact information. Unknown filenames, directories and duplicate filenames are rejected.

| Exact filename | Required columns | Behavior |
| --- | --- | --- |
| `monthly_membership.csv` | `month,active_members` | Replaces specified completed-month aggregate counts in the in-memory working history and recalculates exact calendar growth before the original reader validates again. Source files are not overwritten. |
| `trainer_availability.csv` | `trainer_id,available_start_dt,available_end_dt` | Validates through the existing availability reader and is passed to the existing new-plan pipeline. Internal identifiers are supporting roster evidence; the client deliverable remains interval headcount. |
| `calendar_exceptions.csv` | `date,closed,open,close` | Uses existing exception parsing for full-day closures or different half-hour opening/closing times. Commitment/calendar compatibility is still enforced on updates. |

`monthly_membership.csv` may additionally contain only `membership_change_1m`, `membership_change_3m` and `membership_change_6m`. Other columns are rejected. There must be one valid row per calendar month, with finite nonnegative whole-number counts. Use `YYYY-MM-01` month labels. A supplied month must already exist in the operating history and be completed before both the local export month and planning-origin month. Current/incomplete-month counts cannot become historical actuals. Supplied growth values, if present, must equal `current_count / exact_prior_calendar_month_count - 1`; undefined growth must remain blank. The adapter recomputes available one-, three- and six-month relationships, including affected later months, and then runs the original provider validation. An initially invalid base export cannot be repaired by hiding missing required values in the adjunct.

Example of a **synthetic** completed-month table for a November practice origin, assuming October is already represented in the base history:

```csv
month,active_members
2026-10-01,321
```

A current manually entered membership count is a separate, explicitly selected forward planning assumption. It does not replace historical months or manufacture historical known-at evidence.

Availability must contain nonempty trainer identifiers, valid start/end datetimes and strictly positive windows. Supply the same facility-local datetime convention expected by the existing engine; this adjunct adds no independent timezone conversion or local-policy approval. It is validated and routed for **new plans**. **Committed anonymous headcount revisions reject a supplied availability table.** Remove this adjunct for such an update or ask support for a separately reviewed availability baseline. V20 does not silently discard the constraints or replace the native sequential engine.

Calendar rows use local dates, one per date. `closed` accepts `true`, `false`, `1`, `0` or blank. For a closure, use `true` and leave hours blank; otherwise supply `open` and `close` as `HH:MM`, aligned to `:00` or `:30`, from `00:00` through `24:00`, with close after open. Use calendar dates and consistent half-hour values, not timestamps. For example:

```csv
date,closed,open,close
2026-12-25,true,,
2026-12-26,false,10:00,14:00
```

Historical calendar completeness is still governed by the base export and its approved historical calendar metadata. A future exception does not justify absent historical observations. Existing duration/operating-grid checks apply. In-app update exceptions are merged over same-date ZIP exceptions; protected dates cannot be changed without the existing compatibility rejection/review process.

## Validation, limits and compatibility

The adapter strips these three recognized adjuncts, validates the remaining core with the unchanged commercial-package reader, validates/merges the planning adjuncts, and routes the result to the existing pipeline. Invalid planning adjuncts fail the request with an actionable error because they affect staffing assumptions. They are not downgraded to ignored analytics warnings. A valid base-only CSV/ZIP remains accepted; private optional research outputs are not required.

ZIP limits are 40,000,000 compressed bytes, 80,000,000 total uncompressed bytes and 40,000,000 bytes per member. Root filenames must be unique and flat. Encrypted or symbolic-link members are rejected. The established core reader also restricts approved names and limits the manifest to 20,000 bytes. Operating-history rows must match the selected facility, metadata, complete operating grid and original membership/demand semantics.

**Older readers do not understand the three new adjunct names.** The manifest version was not changed and the older strict core reader intentionally rejects unknown members. For an older V14–V19 application, send the unchanged base-only package, or a separately prepared original contract CSV. Only send an extended ZIP to the V20 manager adapter. Do not relax older readers, add columns to their 13-field schema or silently fall back after a validation error.

Saved results record the effective membership basis/count/month, source context and loaded capabilities; the original upload remains unchanged. Original schedules and independently saved proposed revisions remain separate. A successful parse is not manager approval, provider semantic acceptance or historical model validation for a new location.

Focused coverage is in `tests/test_v20_backend.py` (base CSV/ZIP parity, adjunct routing, growth recomputation, incomplete-month rejection, bad calendar, unknown file and optional analytics isolation). Native sequential protections remain covered separately. `End_To_End_Validation.json` describes synthetic real-engine workflow checks; this document does not claim a live provider package or every optional combination was accepted in a browser.
