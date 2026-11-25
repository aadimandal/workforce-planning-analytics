# Availability reviews, commitment release and schedule repair

The manager workflow changes one identified employee’s availability in one reviewed period. It distinguishes proposed input changes, an approved availability version, permission to release an exact protected assignment and approval of the revised schedule. The original approved schedule, wage, paid-time ledger and workbook remain immutable.

## Availability review

Every change attaches to an accessible, current approved named schedule and the current compatible roster and availability versions. The warehouse, restaurant and any other workspace maintain separate identity and evidence even when employee names match. A manager can provide the stable worker ID, an exact display name, or a unique first name. Duplicate matches are returned for explicit selection. An unknown employee, location outside the reviewed scope, unreviewed snapshot or stale parent blocks the request.

| Supported change | Effect |
| --- | --- |
| Unavailable | Remove the exact local interval from existing windows for the selected employee and location scope. Unrelated windows and approved absences stay in the snapshot. |
| Available | Add the exact local interval at one eligible location. Merge adjacent or overlapping compatible same-location windows. Overlapping another location or an approved absence blocks the change. |
| Weekends only | Remove Monday through Friday availability inside the reviewed date range. The surrounding snapshot and all other employees remain unchanged. |

Intervals use half-open local business times. A whole date begins at local midnight and ends at the following midnight. The API validates the roster’s IANA timezone and bounds the interval to reviewed planning and availability dates. Ambiguous daylight-saving endpoints are blocked. Added windows are split at the transition by the manager. A change across a limited location scope requires an explicit site when the employee is eligible elsewhere.

The preview shows effective availability before and after, affected assignments, exact protected commitments, the assignment wage exposed to review and the parent wage cap and coverage policy. Coverage impact removes affected assignments from the saved schedule and calculates additional role and fixed-window shortages. This gives a scenario without replacement labor and makes overlapping coverage measures visible separately. Replacement feasibility and total repair wages remain open until a confirmed solve.

Confirming the exact displayed digest creates a new availability version with a reference to the review and approval event. It does not generate a new schedule. The write transaction rechecks the parent head, source planning input, roster and prior snapshot. Repeated confirmation returns the same approval. Competing proposals against the same snapshot can produce at most one new active version.

## Commitment release and repair

The release review selects exact IDs from the unelapsed protected assignments affected by the approved change. Each row carries the original employee, site, role, active and paid interval, approved wage, approval identity, commitment version and required confirmed cancellation pay in whole cents. The reason and timestamp are persisted. The manager explicitly supplies zero when there is no cancellation payment. A missing amount cannot reach the solver.

Authorizing the reviewed release permits a repair calculation against the exact original forecast. A second approval of the proposed named schedule applies it and records its revision identity. Until that schedule approval, the parent retains its original head and protected ledger. Parallel repairs can be compared before approval, and only the first accepted successor advances the head. Other pending release authorizations bound to the old head become stale. All remaining unelapsed commitments preserve their original shift and pay.

Every applicable declared cancellation amount is added to the hard wage cap in integer cent-minutes. It contributes no scheduled worker-hours or coverage. Scheduled wages and total modeled wage cost are reported separately. Positive cancellation obligations carry into same-period descendants, and changing their date bounds requires separate payroll-period accounting. The system does not assume a cancellation waives wage liability or infer an applicable employment rule.

The repair reuses the existing named optimizer. It evaluates two choices under the same coverage policy, remaining locks, cancellation ledger and wage cap. Minimum disruption first minimizes authorized shortage, then the symmetric difference in exact physical assignment keys, and finally wages. Lowest cost first minimizes authorized shortage and then wages. Mandatory staffing and all hard employee limits remain constraints in both. The reporting distinguishes removals, additions, preserved assignments, affected employees, and wage change relative to the parent. Existing protected assignments must stay exact. Other prior assignments are preferences for the repair objective. [Independent mathematical verification](repair-mathematics.md)

The workbook adds a **Repair summary** and a **Released commitments** sheet when applicable. Its overview shows scheduled wages, declared cancellation pay and combined modeled cost. The original two-hour example preserves precise wages and formula-shaped labels as literal text. Source identifiers and version fingerprints are separated into **Technical evidence**. Approval workbooks are versioned separately from proposal workbooks.

## API sequence

Use `/api/workspaces/{workspace}/workforce` as the base, with the ordinary workspace session. The review routes use strict typed JSON. The server loads all analytical evidence from the authorized workspace and stores no authentication cookie in the analytical records.

1. `POST /availability-changes` with `parent_schedule_id`, exactly one of `worker_id` or `employee_name`, `operation`, local `start`, local `end`, and optional `location_id`.
2. `GET /availability-changes/{id}` to recover the immutable review. It includes the applied release or the sole eligible review when one can be resumed. Multiple equally eligible release reviews remain unselected in `release_choices`. `POST /availability-changes/{id}/approval` with `reviewed_fingerprint` creates the active availability snapshot. Use `approval.availability_id` in repair requests.
3. For an affected commitment, `POST /commitment-releases` with `availability_change_id`, `reason` and `assignments`, each containing `assignment_id` and `cancellation_pay_cents`. `POST /commitment-releases/{id}/approval` with the reviewed digest to authorize the exact release.
4. `POST /schedules` with the normal source, roster, availability, parent, wage-cap and coverage fields plus `availability_change_id`, `repair_objective` and, when necessary, `release_id`. Review the persisted proposed result or the explicit infeasibility status.
5. `POST /schedules/{id}/approval` with `protected_assignment_ids` including all unaffected inherited commitments. `GET /commitment-releases/{id}` then reports `applied` and the new schedule and approval IDs. Recover the workbook through the usual named schedule download.

## Test case and operating limits

The focused API fixture starts with one protected two-hour assignment at $18.25/hr and an unrelated protected two-hour assignment at $27/hr. Reviewing and confirming the first employee’s absence creates a new snapshot while the saved schedule and workbook remain unchanged. Without release authority, the updated roster solve remains infeasible because the old commitment conflicts with availability. An approved release preserves $12 of declared cancellation pay. The smallest resulting budget is $66 including the unrelated $54 shift, and $65.99 fails. The workbook reconciles $66, the unaffected release is rejected, and exactly one of two competing repair approvals applies. Recovery after a fresh interpreter reopens the same approval, release and workbook. [Focused service tests](../../tests/test_workforce_changes.py)

The latest focused run passed 10 tests, including six lifecycle tests and four existing workforce checks. A same-machine standalone replay took 6.37 ms for the availability preview, 4.45 ms for availability approval, 4.41 ms for release preview, 4.02 ms for release authorization, 87.01 ms for repair generation and 45.16 ms for repair approval. These are single small-fixture API measurements. The approved workbook was rendered with LibreOffice and visually reviewed on the overview, protected assignment, revision summary, repair summary, released commitment, assumptions and technical evidence. Microsoft Excel was outside this verification.

This slice handles one bounded availability change at a time and permits one approved release review tied to that change. Elections that release unrelated commitments, arbitrary scope changes within an emergency repair, payroll worked-time rules for cancellation, and batch simultaneous approvals are outside the supported path. Days outside the selected forecast, new input versions, and a changed scope require separate review. Permanent indefinite patterns can be imported as reviewed bounded snapshots. The general waiting-time optimizer, labor-law compliance and payroll execution remain separate work.
