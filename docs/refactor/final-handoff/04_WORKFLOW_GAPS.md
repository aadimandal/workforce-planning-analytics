# Workflow gaps

**Import:** `backend/main.py:278-417` supports canonical/raw upload, date previews, mapping, revision checks and paged rejection reports. `frontend/src/main.tsx` supports basic selection and candidate confirmation. Missing: browser-proven lifecycle, reliable current candidate when async mapping/settings change, complete file metadata, supported mapping portability after restart, and rejection details when all rows are invalid. Record numbers are parsed-record positions, not guaranteed physical lines. Out-of-hours display is limited to 100 blocks.

**Configuration:** `/api/config/inspect` validates a subset and returns source plus effective roles; React can apply current schema, blocks legacy `role_definitions` and exports client state. It cannot edit closures, fixed windows, location overrides, role/rule creation/deletion or advanced forecast settings. Lossless round-trip and original-engine execution not tested.

**Planning:** `/api/jobs` snapshots demand and Pydantic request into a single-thread worker, polls status, invokes real workflow and exposes a workbook. Frontend selects confidence/future days but cannot select candidates, folds, metric or training/horizon. API emits a generic job failure. Local server restart clears all jobs/data.

**Schedule:** results are raw shift and coverage tables (first 250 rows), forecast and scorecard; no date/role filters, clear shortage grid, paid-hour/cost breakdown, or verified schedule visualization. No named-person assignments exist.

**Scenarios:** `/api/jobs/{id}/comparison` runs all three existing protection scenarios and returns a summary. The endpoint stores scenarios but offers no scenario detail or workbook route; React only renders summary. Selection/export for an individual scenario is missing.

**Exports:** the original workbook bytes are available for a completed planning job. Specialized CLI outputs remain via `src/plan_staffing.py`; the UI has no canonical-demand download. No workbook content/style parity or real-browser download test exists. Results can remain displayed after config/data changes; dataset and current results need explicit stale marking.
