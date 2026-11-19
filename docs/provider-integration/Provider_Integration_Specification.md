# Sogility provider integration specification

## Requested deliverable

Supply sogility_operating_history.csv (a synthetic example is in `samples/sogility_operating_history.csv`): one stable location and completed 30-minute operating interval per row, including explicitly measured zero loads. Upload directly in Setup & Run; internal preparation removes the need for a second upload. Select the matching facility/timezone, enter an optional forward active-member assumption, confirm settings, generate a draft and export integer headcount. Existing prepared files remain supported.

The primary key is (location_id, block_start_dt). This is a file contract, not an implemented Omnify API. A real provider-export acceptance test remains pending. Synthetic examples demonstrate validation only and are not real business results.

## Exact mandatory columns

| Field | Type |
| --- | --- |
| location_id | string |
| block_start_dt | RFC3339 timestamp with local offset |
| core_registrations_load | int32 >=0 |
| active_members | int32 >=0 or blank in incomplete month |
| membership_change_1m | finite decimal fractional growth or justified warmup/zero-denominator blank |
| membership_change_3m | finite decimal fractional growth or justified warmup/zero-denominator blank |
| membership_change_6m | finite decimal fractional growth or justified warmup/zero-denominator blank |
| location_timezone | IANA string |
| export_cutoff | RFC3339 instant |
| coverage_start | ISO local date |
| coverage_end_exclusive | ISO local date |
| schema_version | sogility.operating-history/1.0 |
| load_definition | legacy_buffered_core_registrations_v1 |

All fields are required as columns. Metadata is constant per file. Counts must be nonnegative integers; a missing operating row is not zero. Numeric blanks are allowed only for justified membership warmup, zero-denominator changes, or incomplete current-month membership state. The last completed membership month must have complete model features. Optional dataset_kind is historical_actual or synthetic; synthetic inputs require demonstration mode.

Optional historical_calendar_json is one constant JSON object mapping past local dates to {"closed":true} or {"open":"14:00","close":"18:00"}. It must cover only declared historical dates. Use approved historical calendar evidence to represent changed hours and closures; do not infer these from absent records. It does not override future planning hours or commitments. Without it, the confirmed reference hours and closed-date settings define the historical grid.

## Critical target compatibility

Compatibility target: count Registration ID rows per session, restrict session duration to <=60 min, extend session 15 min before/after, sum concurrent registration counts on 15 min subslots, take maximum within each 30 min block. The legacy source does not use Session Athlete Count or globally distinct athletes. This is a provisional buffered registration workload proxy, not verified membership-trainer duties.

Legacy target counts registration rows without an authoritative cancellation-status exclusion; attendance labels Booked/Checked In/No Show do not reconstruct cancellation vintages. Preserve this target for parity. A new approved trainer-led/athlete/cancellation definition needs backfill, a new target namespace and separate model validation; never mix it silently with v1.

The legacy <=60-minute classification does not prove membership-trainer service identity and can include other short services. Do not reinterpret private, camps or self-guided sessions as membership training without an approved service crosswalk. Provider group bookings must first establish registration-to-athlete quantity parity; a party booking, a session Athlete Count and a legacy registration row are not interchangeable. Return a documented mapping and reconciliation sample if these semantics cannot be reproduced. A new trainer-led target must use a new definition and a separately reviewed training baseline. Do not label it legacy_buffered_core_registrations_v1.

The historical target already includes session coverage buffers. The optimizer separately prices preparation/cleanup per paid work block. Those are different modeling layers; management should review their business interpretation before treating the target as live unbuffered athlete demand. No engine or source history was silently redefined in this sprint.

## Membership feature calculations

Use the authoritative facility-month active subscription/count definition agreed with Sogility. The existing prepared series is an aggregate active-member proxy; family accounts, subscriptions and athletes must not be collapsed by an arbitrary client identifier.

For offset n in 1,3,6: change_n[m] = active_members[m] / active_members[m-n] - 1. Exact calendar offsets are required. For example 300/250-1=0.20, not 20 and not 50. A zero denominator makes the change undefined; leave blank. No forward filling across absent months. The application validates all comparable offsets present in the file. Warmup months require the provider's six-month-earlier source counts; no missing historical counts are fabricated.

State fields repeat consistently within the month they describe. They are not pre-lagged. The forecasting engine applies the previous completed month and freezes the latest known completed state at the planning origin, even across a future month boundary. Incomplete current-month state must be blank. The manual current count changes only a labeled forward sensitivity, never historical snapshots or completed-month changes. See the worked synthetic monthly calculations.

Historical known-at timestamps are not established by a monthly date alone. The mandatory aggregate table assumes each completed snapshot was available before its following modeled month. Supply archived snapshot known-at/vintage evidence to validate that assumption; provider acceptance must not backdate late-known facts. Booking status events in the optional package retain effective_at and recorded_at so final states are not mistaken for prior knowledge.

## Time, calendar and completeness

Use IANA location_timezone and RFC3339 local timestamps with actual DST offsets. Offsets must agree with the IANA zone. Naive times, duplicate local intervals, and ambiguous DST slots are rejected. The legacy engine models local naive times; facilities open in repeated/missing DST hours require a reviewed calendar/adapter before approval. Export_cutoff is one extraction instant; no completed target interval may end after it or in the future. Coverage bounds are local dates, start inclusive and end exclusive. Supply the full approved open grid for those completed days, including explicit zeros and approved holidays. Calendar exceptions must be supplied to management; missing rows cannot be inferred as closures.

At least 1,000 operating observations and complete latest membership features are needed; request 18–24 months of bookings plus six months of prior membership snapshots. Export cumulatively each week before replanning and after data-owner corrections. Preserve two committed weeks. Historical corrections require a new reviewed baseline; they cannot mutate an existing revision chain. No prior schedule is overwritten.

New knowledge-scope audits protect all prior observed loads and previously known completed-month membership facts. They allow a just-completed month to acquire its actual snapshot without misclassifying this as a correction. Existing legacy full-prefix audits remain strict and may require separate verified monthly updates or a reviewed new baseline when they cannot authenticate a month-end transition.

## Migration continuity and acceptance

Preserve Upper Hand history rather than beginning training at Omnify cutover. Maintain stable facility and entity crosswalks: location, paying account, subscription, episode and athlete keys have different meanings. Reconcile overlap windows by source event key, status and quantities. Never sum the same migrated record from two systems. Keep effective and recorded times, source-system keys and corrections at the data-owner boundary; do not send personal names/contact details in aggregate staffing files.

Acceptance checklist: exact columns/version/target definition; approved service and group-count mapping; timezone/DST agreement; complete open grid; zero-versus-missing distinction; unique keys; membership fraction reconciliation and warmup; full history/freshness; source cutoff; correction policy; migrated overlap reconciliation; known-at evidence; all six alternatives; two consecutive revisions; committed headcount protection; Excel reconciliation; manager sign-off. A real-export sample is still required.

## Optional commercial package

An optional ZIP may contain manifest.json, operating_history.csv and the separate tables in optional_tables_schema.json. Keep subscription episodes, status events, bookings, attendance, credits, access requests, payments and paid shifts separate. Staffing-only files continue to work. Optional table omissions disable only affected analytics. Unsupported statuses, duplicates, foreign-key or facility mismatches quarantine the affected optional table. Unsafe paths/containers are rejected. Predictive churn remains disabled until eligible populations, genuine outcomes, right-censoring and chronological evaluation are validated.

Payroll may require an HR/accounting source outside Omnify. Provide effective-dated trainer duty attribution before comparing actual trainer labor or claiming savings. Contribution margin and intervention effects require separate authoritative evidence.
