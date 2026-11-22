# Capability exposure gaps

| Capability | Backend / existing support | React exposure | UX quality / opportunity |
|---|---|---|---|
| CSV/XLSX and first sheet | `read_uploaded_table`; both API endpoints | Two file pickers | Partial: no sheet/encoding choice; document first-sheet behavior. |
| Format detection and slash-date ambiguity | `detect_datetime_format` in `demand_builder`; legacy `app.py:510-519` | Not exposed by API or React | Reuse detection and show parsed examples with explicit ambiguity choice. |
| Date formats/day-first | `MappingRequest` and builder | Not exposed | Add advanced controls; avoid changing defaults silently. |
| Default location | MappingRequest accepts value | Hardcoded `main_location` | Allow a business label where data lacks location. |
| Out-of-hours details | mapping response contains first 100 issue rows | Generic message only | Display returned details and total/truncation; link to hours. |
| Invalid-row count | mapping response | Status line after success | Make warning persistent and distinguish from validated complete data. |
| Saved mapping | legacy Streamlit JSON configuration | Not implemented | Reuse same mapping keys in export/import; API persistence is optional. |
| Joined-detail interval preparation | existing CLI `prepare_standardized_demand.prepare` | Not connected | Explain distinct path; optional future wrapper around existing CLI logic. |
| Canonical demand CSV | `app.py:549` legacy UI / `prepare` CLI outputs | No download route | Add download of exact server-held canonical dataset. |
| Raw and canonical preview | API first 20 rows | Generic grid | Add row counts, transformation explanation and preview limitations. |
| Config/role validation | optimizer's `coverage_rules` | Later planning errors only | Validate configuration separately; avoid mislabeling role errors as file errors. |

No automatic alias matching, multi-file join, outlier detection, or schema inference is implemented in the reviewed React/API path. Do not represent them as hidden capabilities.
