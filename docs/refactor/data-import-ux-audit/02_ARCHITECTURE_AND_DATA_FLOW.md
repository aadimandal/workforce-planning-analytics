# Architecture and data flow

```mermaid
flowchart TD
 A[React file picker] --> B{User chooses path}
 B -->|canonical| C[POST /api/datasets]
 C --> D[read_uploaded_table]
 D --> E[validate_demand]
 B -->|raw| F[POST /api/raw-datasets]
 F --> G[read_uploaded_table dtype=str]
 G --> H[in-memory raw_datasets + preview]
 H --> I[React manual mapping]
 I --> J[POST /api/datasets/map]
 J --> K[build_demand + planning_calendar]
 K -->|outside hours| L[issue rows, no dataset id]
 K -->|usable| E
 E --> M[in-memory datasets ID + preview]
 M --> N[POST /api/jobs]
 N --> O[run_planning_workflow]
```

`frontend/src/main.tsx` `upload`, `map`, `run` own presentation and state. `backend/main.py` reads at most 25 MiB plus one byte, parses in memory, stores DataFrames in global dictionaries under UUIDs and returns previews; no uploaded filename is used as a file path. `POST /api/datasets` takes multipart `file` and query `bucket_minutes`; response has `id`, `rows`, `locations`, `preview`. `POST /api/raw-datasets` returns `id`, `columns`, `rows`, `preview`. `POST /api/datasets/map` accepts `MappingRequest` with raw ID, config, timestamp and optional mapping/format parameters; success returns canonical dataset ID; outside-hours response has null ID, issues and invalid count. Missing raw IDs return 404, selected mapping/parse errors generally 422.

`src/tabular_input.py` delegates to pandas; `demand_builder.build_demand` aggregates and uses `planning_calendar` to generate open buckets; `forecast_baseline.validate_demand` enforces canonical schema. Forecasting consumes `location_id`, `bucket_start`, `demand_units` via `planning_engine.workflow.run_planning_workflow`.

Separately `python src/prepare_standardized_demand.py --input ... --config ... --out ...` processes already joined session detail; it is not connected to these endpoints. Legacy Streamlit (`app.py`) has a separate UI mapping path using the same builder and its own date-format detection and preview. The two upload endpoints repeat file-type, size and parse handling; actual demand transformation is shared. No API endpoint currently exposes detection, standardized-detail preparation, mapping persistence, or canonical CSV download.

Data and jobs are process-local; process restart clears IDs. Upload parser calls execute in async endpoints without explicit thread offload, so large parse operations may impede responsiveness. No retention limit/authentication/ownership isolation is implemented: treat the API as local-only pending further work.
