# Dependency-ordered execution backlog

The table and progress notes below record the original execution plan. For the results of T01–T09 and the scope of the T10 keyboard and visual checks, use the [acceptance checklist](08_FINAL_ACCEPTANCE_CHECKLIST.md). The [feature tracker](../FEATURE_PARITY_TRACKER.md) identifies remaining differences in the manager interface.

Risk is the likelihood of changing computational behavior; tests must use synthetic fixtures and preserve `src` math.

| ID / size / risk | Files and reuse | Required behavior / dependencies | Acceptance criteria and tests |
|---|---|---|---|
| T01 M / low | `backend/main.py`, `frontend/src/main.tsx`; existing workspace revisions | Serialize candidate edits/invalidation and tag active data/jobs/config; dependency none | Concurrent replacement, stale candidate/config and in-flight job snapshot tests pass; stale result visibly labeled. |
| T02 M / low | same files; `demand_builder` and report endpoints | Finish mapping import/export and restart-safe JSON, error recovery/date preview; after T01 | Browser round trip, incompatible columns and stale profile edits tested; no transform changes. |
| T03 L / medium | `backend/main.py`, React config editor; `solver_config`, `ShiftConstraints` | Lossless current/legacy import/export, full validation, preserve unknown keys; after T01 | Current/legacy/advanced round-trip then original Python workflow yields equivalent output; invalid imports never apply. |
| T04 L / medium | React config forms; `app.py` configuration reference | Add closures, special hours, roles/rules add/remove, fixed windows, location overrides, bucket and advanced backtest controls; after T03 | Every supported setting editable with validation; unsupported break/overtime not implied; component and engine transmission tests. |
| T05 M / low | `frontend/src/main.tsx`; existing coverage/shifts results | Date/role filters, role capacity grid, shortages, cost and precise table; after T01 | Synthetic result values match engine by bucket; keyboard and component tests. |
| T06 L / low | `backend/main.py`, `workflow.write_plan_workbook`, React results | Expose individual scenario data and workbook tied to comparison job; after T05 | Three scenarios match original workflow; chosen schedule and download share ID; equivalent optimal shifts allowed. |
| T07 L / low | `tests/`, existing engine/API | Add forecast, confidence P90, coverage, two-stage MILP and workbook parity; after T03/T06 | Compare direct/API objectives, values, constraints, worksheets/styles using numerical tolerances; test solver failure. |
| T08 L / low | frontend test configuration, synthetic fixtures | Run real browser against running API/UI; after T02–T07 | First import, failed replacement, mapping/config round trips, plan, scenario and download pass; capture console/network errors. |
| T09 M / low | `docs/refactor/FEATURE_PARITY_TRACKER.md`, README/report | Record evidence per 41 IDs and final verified status; after T07/T08 | Every ID has actual test/entry point or explicit limitation; startup and restricted workbook documented. |
| T10 M / low | React/CSS, existing XP styles | UX/accessibility polish after workflows proven | Keyboard, focus, contrast and desktop/narrow screenshots reviewed; no unsupported metrics. |

No fixed duration is inferred; remaining total is XL due to full configuration, parity and real-browser verification.

## Progress checkpoint

T01 in progress: uploads now carry a source generation so a newer replacement supersedes an older raw file, and planning results expose dataset ID, revision and configuration snapshot. The React dashboard/results mark changed inputs as earlier results. `test_newer_upload_supersedes_old_raw_source` and the API job test cover these individual behaviors; eight focused API tests pass. Concurrent in-flight upload/edit races and a real-browser stale-result check remain required, so T01 is not complete. The other tasks remain open. Holt-Winters is audited as FCST-03: the existing model uses weekly additive seasonality, no trend, optimized fit and seasonal-median fallback; expose selection through the existing candidate list without changing its implementation.

Further progress: deterministic API tests now exercise a candidate invalidated during processing and an in-flight planning job while its dataset and configuration are replaced. Legacy configuration imports can be applied and role and coverage edits update the authoritative `role_definitions` while retaining unrecognized fields. Three frontend model tests cover legacy and current edits, including the engine's role-name whitespace normalization. The Python suite passed 49 tests, the frontend model tests passed three tests, and the production build passed. The legacy import/edit/export/execute workflow and stale-result presentation still require real-browser verification; complete configuration controls, round-trip parity and the remaining backlog are not yet complete.

Candidate invalidation also observes all calendar preparation settings, default location and date-order confirmation. A fourth frontend unit test checks calendar fingerprint changes; browser-level invalidation remains to be verified.

The business configuration form now exposes the planning interval, recurring closures, closed dates and date ranges, and special hours. Role renaming also updates fixed-window and location-rule references. An API integration test reimports an edited legacy configuration with a closure and special hours, executes it, and compares the plan to the direct workflow. The complete Python suite passed 50 tests, five frontend model tests passed, and the production build passed. This is partial T03/T04 progress: the browser-driven configuration round trip and remaining forms still need implementation and verification.

The form also allows roles to be added or removed and fixed coverage windows to be edited, including their eligible roles and weekdays. Deletion rejects roles still referenced by a fixed window or location rule. The API round-trip fixture includes a fixed window; 50 Python tests and six frontend model tests pass, as does the production build. Component interaction and browser-level tests are still outstanding.

Location settings now expose per-location hours, recurring closures, and coverage rules, and current-schema shared rules can be added or removed. Configuration inspection checks each location's role references and rule values, and the round-trip API fixture exercises a location override against the direct workflow. The latest complete Python run passed 50 tests, seven frontend model tests passed, and the production build passed. Browser interaction and full configuration validation remain open.

Partial imported forecast settings now inherit the original UI defaults while retaining unknown settings; absent shift values display the workflow defaults. Eight frontend model tests and the production build pass after this fix.

Mapping conflicts now offer a choice between reloading the saved profile and saving the current edits as a separate profile. The API test verifies that the latter preserves the newer original revision. The 12 API workflow tests and production build pass. A computer-use attempt to inspect the browser timed out, so the conflict UI and broader browser workflows remain unverified.

The results page now groups optimizer coverage records into a role-level schedule with location, date and role filters; each cell shows scheduled and required staff and any shortage. A frontend model test checks grouping, filters and unchanged numerical values. Nine frontend model tests and the production build pass. Browser interaction and scenario-specific views remain open.

Comparison jobs now expose individual scenario forecasts, coverage, shifts and scenario-specific workbooks. React offers a scenario selector and keeps each workbook tied to its comparison ID and label. `test_upload_plan_and_workbook` compares all three synthetic scenarios' forecasts, objectives and workbook cell values against the direct Python workflow. The full Python suite passed 50 tests, nine frontend model tests passed, and the production build passed. Scenario selection and workbook downloads remain unverified in a browser; T06 and the wider acceptance criteria remain open.
