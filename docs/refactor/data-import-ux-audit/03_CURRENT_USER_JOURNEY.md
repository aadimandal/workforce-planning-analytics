# Current React user journeys

All interaction counts are code-inferred lower bounds: actual clicks and file-dialog actions depend on browser and data. No browser inspection was performed. Source: `frontend/src/main.tsx:16-30`, `backend/main.py:74-129`.

## A. First-time manager

1. Dashboard initially says no data and offers Import data (one click). Default configuration is fetched asynchronously.
2. Choose a canonical or raw file picker and select one CSV/XLSX (at least two further interactions). No drag-and-drop handler, source identification or upload progress exists.
3. Canonical path immediately validates with current bucket size and displays first 20 records/count on success; there is no separate confirmation. On error a page-level alert appears. Dataset ID is stored in React state.
4. Raw path shows columns and first 20 raw rows. The first column is preselected as timestamp, not inferred. Select timestamp and optional separate time/location/quantity, then Build demand (at least one click, plus necessary mapping selections). Date format and day-first cannot be changed here. No location selection means hardcoded `main_location`.
5. On successful map, the first 20 aggregated records and count appear; status also records ignored invalid-row count. No explicit confirmation exists. For outside-hours issues the UI only gives a generic message; mapping remains editable but issue details are not shown.
6. Navigate to business/risk configuration and Generate plan, then click Generate plan. A dataset need only have an ID; displayed state is not a guarantee that configuration matches it.

## B. Returning manager

React state remains while navigating during the mounted session, but page refresh or server restart loses state/IDs. No React config import/export or saved mapping exists. A new raw file requires mapping again. A replacement upload does not clear a previously valid dataset or prior result on failure; after selecting a new raw file the old validated dataset remains available until a new map succeeds. This is a source-supported risk, not browser-verified.

## C. Analyst

Analyst can inspect 20 raw rows, select four columns, see 20 aggregated rows and an invalid-row count. They cannot inspect rejected records, date conversion examples, column types, source-specific status filters, out-of-hours issue rows, complete transformed data, or export standardized demand through React. For joined session detail they can use the CLI and its QA/manifest outputs.

## Recovery and visibility

Mapping can be edited and retried without another raw upload if the server still has the raw ID. Failed upload, mapping and network errors appear at page level. A successful subsequent `map()` does not explicitly clear a prior error; preview alone does not establish mapping correctness. There are no field-specific error links or explicit validation confirmation.
