# Final acceptance checklist

- [ ] All 41 IDs in the matrix have explicit evidence, entry point, test and disposition; preserve the four CLI/analyst paths.
- [ ] Canonical/raw imports, date ambiguity, mapping portability and stale candidate/config rejection pass real UI/API tests.
- [ ] Active dataset identity and stale plan status remain visible; failed replacement cannot silently use earlier data.
- [ ] All supported calendar, role, coverage, shift, confidence and analyst parameters are editable or explicitly preserved; no invented break/overtime rules.
- [ ] Current and legacy config import/edit/export/reimport preserves meaning and unknown valid fields; engine execution matches baseline.
- [ ] Forecast candidates, direct quantiles and P90, fallback confidence and calendar behavior match baseline within stated tolerance.
- [ ] FCST-03 Holt-Winters remains unchanged: weekly additive seasonality, no trend, optimized fit and seasonal-median fallback. Direct/API single-candidate and two-candidate selection parity and fallback/fit-argument tests are present; React-to-API browser parity and broader closed-day cases remain unverified.
- [ ] Coverage and two-stage shortage-then-cost optimizer preserve objective, constraints and 1e-6 linkage; test alternative optima and failures.
- [ ] Role-level schedule accurately displays date/time, requirements, capacity, shortage and cost; no named-person claims.
- [ ] Scenario selection/detail/workbook exports refer to the correct run/config/dataset; workbook semantic/formatting parity tested.
- [ ] Full Python suite, frontend type/build, component tests, API tests, parity tests and real-browser workflows actually pass and results are recorded.
- [ ] XP styling, keyboard and error states reviewed; no restricted workbook, credentials or generated artifacts committed; no push or merge without authorization.
