# Open questions

## Business decisions

1. Should `baseline_pipeline.py` remain a supported product workflow, be archived, or be replaced? **High impact.**
2. Which forecast confidence level is the operational default, and may managers override it? **High.**
3. Are role-level capacity schedules sufficient, or is named employee/availability scheduling a future requirement? **High.**
4. Are planned hourly costs fully loaded labor costs, and what future payroll/overtime rules must be modeled? **High.**

## Technical decisions

1. What API/job/artifact persistence model will replace Streamlit session state and temporary workbook files? **High.**
2. What timezone/DST representation will the API accept and store? Current input assumes local naive time. **High.**
3. Is forecast model fitting permitted synchronously for expected data sizes, or must jobs be queued/time-limited? **Medium.**
4. What versioning/migration policy applies to saved JSON configurations? **Medium.**

## Ambiguous/untested current behavior

1. Full test-suite completion was not observed within the available command window. **Medium.**
2. Production behavior of optional Holt-Winters/HGB dependencies and large datasets has not been executed. **Medium.**
3. Workbook visual compatibility is source-supported but not visual-regression tested. **Low.**
4. UI documentation/model explanations can drift from code because they are embedded in `app.py`. **Low.**

## Potential defects to investigate, not fix during migration audit

1. The standardized preparation config requires `timezone`, but reviewed code does not localize/convert timestamps. **High.**
2. Location overrides replace only some settings; confirm intended inheritance for closures, special hours, fixed windows, and costs. **Medium.**
3. Fixed-coverage shortage is always unit-weighted rather than using a configurable priority. Confirm this is intentional. **Medium.**
