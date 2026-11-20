# Integration risks

| Risk | Evidence | Required protection |
|---|---|---|
| Stale displayed results | React `setCfg`/dataset changes do not uniformly clear or label `result` in `main.tsx` | Snapshot IDs/config hashes and visibly mark stale; job exports must stay associated with their run |
| Dataset candidate races | React invalidation is initiated in `useEffect`; server revision is checked in `backend/main.py` | Test rapid changes/in-flight requests and prevent activation while invalidation is pending |
| Config meaning loss | `solver_config` makes `role_definitions` authoritative; React import synthesizes arrays and blocks legacy apply | Preserve original keys and precedence; do not edit ineffective role arrays |
| Incomplete config validation | `inspect_config` validates sample forecast/partial fields, not all override/backtest combinations | Validate each supported nested value through shared engine helpers before apply |
| Mapping persistence/concurrency | global `mapping_profiles` memory; localStorage holds an ID; version-checked PUT | Explain restart loss; portable JSON, conflict recovery, cross-tab tests |
| Process-local data and jobs | module-level dictionaries and `ThreadPoolExecutor(max_workers=1)` | IDs vanish on restart; no multi-worker coherence, retention limits, authentication or durable storage; document local-only assumptions |
| Wrong job type output | job result/workbook endpoints check `status` but comparison jobs have different structure | Enforce job kinds and associate scenario-specific workbook/results before exposing |
| Long operations and memory | file parsing in async upload, unbounded in-memory state and worker queue | Bound usage, offload parsing, avoid fabricated progress; add job limits/cancellation only after design |
| Date and row provenance | `detect_datetime_format` samples 100 rows; UI confirmation depends on response; reports use parsed positions | Verify date preview equals preparation, guard async races, explain row numbering and counts |
| Workbook/licensing | workbook generated from engine temp file; Coffee Shop workbook is ignored | Test semantics and correct run; never commit restricted workbook without rights |
| UI and API settings diverge | UI loads demo backtest defaults (112-day training + 7-day fold); 16-week sample has only 112 days | Expose valid forecast controls and actionable errors; do not silently change model settings |
