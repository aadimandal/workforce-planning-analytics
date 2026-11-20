# Test coverage and risks

## Automated tests found

13 unittest modules cover tabular reading, demand building, canonical validation/baseline, confidence, forecast candidates, calendar behavior, coverage rules, optimizer basics, workflow, plan CLI, standardized preparation, synthetic generation, scenarios, and Coffee Shop demo configuration.

The observed test invocation (`python -m unittest discover -s tests -v`) reported passing tests through direct-quantile calibration before the 30-second command observation ended. Treat final suite completion as unverified until run in CI or with a longer allowed execution window.

## Gaps

- No tests for Streamlit widget wiring/session-state paths or workbook visual/layout details.
- No integration test for all five candidates against production-sized data.
- No explicit tests for Holt-Winters or HGB dependency-absent/error paths in the inspected suite.
- No tests for config `role_definitions` compatibility translation, saved-config migration, or legacy `baseline_pipeline.py`.
- No regression tests for time zones/DST, overnight hours, named staff, breaks, overtime, or availability because those features are absent.

## Risks

1. Local, naive timestamps can be misinterpreted by a web/API migration.
2. In-memory Streamlit state and temporary workbook paths do not map directly to multi-user/API jobs.
3. MILP runtime grows with candidate shifts; current code supplies no exposed time limit, cancellation, or queueing policy.
4. `baseline_pipeline.py` contains a separate historical-analysis implementation with hardcoded/config-driven file discovery; its ownership is unresolved.
5. Raw export mapping is intentionally simple and does not represent relational source joins.
