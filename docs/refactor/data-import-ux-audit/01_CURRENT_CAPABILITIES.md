# Current import capabilities

Scope: branch `feat/react-fastapi-xp-refactor`, commit `3ce9413`, working tree inspected. Source is authoritative. React observations are code-inferred, not browser-verified. Existing report `docs/refactor/IMPLEMENTATION_REPORT.md` contains an outdated sentence saying raw mapping is outstanding; the routes and UI below now exist.

## Capability inventory (20)

| ID | Capability and behavior | Evidence / verification |
|---|---|---|
| I01 | Canonical CSV and XLSX upload; first worksheet only | `backend/main.py:115`, `src/tabular_input.py:10`; CSV API path tested, XLSX parser tested by `test_tabular_input.py` |
| I02 | Raw CSV and XLSX upload as strings | `backend/main.py:74`; CSV tested, XLSX raw route untested |
| I03 | 25 MiB per-upload limit; filename extension check | `backend/main.py:76-80,117-121`; unsupported extension tested, limit untested |
| I04 | Pandas CSV/default encoding and Excel reader; no user encoding or sheet choice | `src/tabular_input.py:10`; encoding edge cases untested |
| I05 | Raw preview first 20 rows and column list | `backend/main.py:90`, `frontend/src/main.tsx:28`; source-supported |
| I06 | Manually map timestamp, optional time/location/quantity | `MappingRequest`, `build_demand`; API mapping tested |
| I07 | Count rows or sum a selected numeric quantity | `src/demand_builder.py:50`; `test_counts_rows_and_fills_open_zero_buckets`, `test_sums_selected_quantity` |
| I08 | Default location if no location column | `MappingRequest.default_location`, `build_demand`; React hardcodes `main_location` |
| I09 | Selectable date formats and day-first option in backend | `src/demand_builder.py:8-39`, `backend/main.py:56-57`; React exposes neither |
| I10 | Date-format detection and ambiguous slash-date signal | `detect_datetime_format`; tested directly; not called by API or React |
| I11 | Combine separate date/time, removing Excel midnight suffix | `combine_date_and_time`; tested directly |
| I12 | Parse timestamps; floor to 15/30/60-minute buckets; sum by location/time | `build_demand`; tested |
| I13 | Filter invalid timestamp, blank location, negative/non-numeric quantity rows; report count | `build_demand`; aggregate count returned; no row-level report |
| I14 | Generate dense operating calendar and fill missing open buckets with zero | `build_demand`, `planning_calendar`; tested |
| I15 | Block raw mapping on observed buckets outside configured operating calendar | `build_demand`; API returns up to 100 issue rows; React hides rows |
| I16 | Validate canonical required columns, non-null values, nonnegative demand, unique location/time and bucket alignment | `forecast_baseline.validate_demand`; duplicate test; API upload test |
| I17 | Preview canonical demand first 20 rows and report row count/locations | `backend/main.py:111-112,129`; React displays preview and count |
| I18 | Joined-detail CSV CLI: map configured fields, filter statuses/types, deduplicate registrations, expand overlapping session intervals, create demand/calendar/QA/manifest | `prepare_standardized_demand.prepare`; `test_prepare_standardized_demand.py`; not exposed through React/API |
| I19 | Save mapping/configuration in legacy Streamlit JSON workflow | `app.py:499-569`; unavailable in React/API |
| I20 | Retain datasets in in-process dictionaries keyed by generated ID | `backend/main.py:29-31,87-90,108-110,126-128`; lost on server restart; no deletion endpoint |

## Schemas and limits

Canonical demand requires `location_id`, `bucket_start`, `demand_units`. Timestamps are parsed by pandas; inputs are expected to be local business time, with no conversion. There is no explicit nonempty location-string check or finite-value check in `validate_demand`; inspect separately before asserting stronger validation. Buckets are checked by minute modulo bucket size and seconds; additional edge cases such as subsecond timestamps are untested.

The raw mapper accepts generic timestamped rows, not a relational join of sessions, registrations, attendance and membership. One row can represent a transaction or booking, or a quantity can be summed. It does not use session duration, filter statuses, deduplicate source rows, remove outliers or perform source-specific joins. Counting each row counts duplicates. Quantity input must be nonnegative numeric. Mapping options need not be unique; no explicit duplicate-mapping check exists.

The CLI joined-detail path is distinct: it requires configured location/session/start/end/registration/status/type fields and emits `demand.csv`, `operating_calendar.csv`, `data_quality_report.csv`, `run_manifest.json`. It requires already joined records and CSV input; it is not an Upper Hand multi-table importer.

Role validation is planning configuration validation in `coverage_rules.load_role_config`, not import validation. No multiple-file join, alias matching, automatic schema classification, persisted React mapping, import deletion, or outlier analysis was found.
