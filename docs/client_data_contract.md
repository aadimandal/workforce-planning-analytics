# Prepared input contract for the completed client planner

The registration-only client workflow uses a versioned ZIP with a validated half-hour history and an approved operating calendar. This page describes the completed client workflow. Use the public demonstration's reproduction guide for its synthetic input and commands.

## Core ZIP contents

| Member | Required structure |
| --- | --- |
| `registration_manifest.json` | One JSON object with unique, version-specific keys. Declares the target and workload unit, the facility and timezone, the source and calendar versions, the historical coverage, the purpose, and the required fingerprints. |
| `registration_history.csv` | The ordered header `location_id,block_start_dt,core_registrations_load`. Every row identifies the same approved facility, one local half-hour with its ISO 8601 UTC offset, and a finite nonnegative integer workload. |
| `calendar_exceptions.csv` | The ordered header `date,closed,open,close`. Use one row per supplied local ISO date. A closure uses `true` with blank hours. An open exception uses `false` with both half-hour bounds in `HH:MM` form. |

The application selects the applicable schema by workflow and rejects mismatched or unexpected package contents. The signed shadow variant also contains `source_approval.json` and `source_approval.sig`. The internal workflow carries an attributable data-owner review in its manifest and an exact-package manager confirmation at initiation.

## Manifest fields and timestamp rules

| Field group | Keys and interpretation |
| --- | --- |
| Contract | `schema_version` selects the approved versioned workflow. `model_profile` is `registration_hgb_v1`. `target_version` is `legacy_buffered_core_registrations_v1`. `workload_unit` is `buffered_registration_count`. The supported `purpose` values are `historical_replay`, `current_shadow`, and `internal_planning`. |
| Facility | `location_id` names the selected facility within the planner. `timezone` uses its named time zone. Configured variants also use `provider_customer_id` and `provider_location_id` to match the separately approved source mapping. |
| Source and calendar | `source_system`, `source_version` and `calendar_version` identify the source definitions and calendar version. `configuration_sha256` in the configured variants binds the approved facility settings and mapping. |
| Time coverage | `coverage_start` and `coverage_end_exclusive` are local calendar dates. The exclusive end is the selected planning Monday. `source_export_cutoff` is an offset-bearing timestamp at or after the completed declared coverage and at or before validation time. |
| Integrity | `source_artifact_sha256` records the upstream artifact fingerprint. `files_sha256` maps both CSV names to their SHA-256 digests. Intake recalculates and checks the two CSV digests. The original upstream artifact is outside the core ZIP. |
| Internal confirmation | `data_owner_confirmation` records who confirmed the authoritative complete operating grid, workload semantics, and operating and commitment assumptions. The workflow checks that the recorded confirmation follows the export cutoff. |

Intake checks actual offsets against the named facility timezone, including daylight saving time. It rejects repeated wall-clock timestamps, non-half-hour stamps, incomplete elapsed intervals, and hours that cross ambiguous or nonexistent local time. Every expected open interval in the declared history must be present. Use explicit zero only when the source supports it. The history needs at least 1,000 supported half-hours. Calendar rows may describe exceptions in the history and the upcoming four-week horizon. Where a facility has a registered configuration, the supplied calendar must match the approved daily calendar.

An internal manager confirms the exact settings and validated ZIP. The app associates the confirmation with the configuration and package fingerprints and checks that it follows the settings and data-owner confirmations. The signed shadow workflow verifies a separate digitally signed source approval through a trusted key. Historical replay has its own permitted dates and evidence requirements. Intake approval, authorization to use a schedule, and authorization to publish evidence are separate decisions.

## Weekly cumulative refresh

A weekly refresh advances the planning origin by seven days and uploads the complete historical series through the last elapsed operating day, including the newly completed week. The validation checks the saved review context, unchanged prior history, new elapsed intervals and consistent facility settings. The registration model refits on the validated history.

The frozen workflow preserves the next two committed weeks of staffing and their operating intervals. It updates the later editable week and adds a new fourth week. A revision retains its parent and does not overwrite the saved prior plan. The manager can review projected shortfalls in protected intervals while the committed staffing stays fixed.

## Optional demand review CSV

Demand Review uses a separate downloadable CSV for one week of a selected saved plan. Keep `slot_start` and `expected_workload` as the first two columns. Use each template slot exactly once and preserve its timezone offset. Leave `expected_workload` blank to retain the saved forecast for that slot, or enter a whole nonnegative count to replace it for the proposal. A separately entered percentage allowance applies only to supplied replacements.

For configured facilities the downloaded template also carries `facility_id`, `parent_plan_id`, `week_start` and `parent_snapshot_sha256`. Each row must retain the template's scope. Intake can check optional schema and workload-unit fields when provided. Demand Review compares the proposed staffing impact with the saved plan. Proposals are separate and unapproved. Their entries do not feed model training.

No actual facility mapping, source identifier, fingerprint, record, confirmation, or date range is included in this publication candidate.
