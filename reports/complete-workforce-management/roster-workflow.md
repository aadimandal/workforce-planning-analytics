# Versioned workforce management

Use the Workforce panel after reviewing demand and saving a role-capacity forecast. The panel imports workforce inputs separately from sales or bookings. A named schedule can be calculated from the current approved basic or adaptive forecast across all applicable roles. An anonymous plan still recommends how many people a role needs and is independently available. A named schedule assigns actual stable employee IDs and may have uncovered requirements even when the role-capacity recommendation reaches full coverage.

## Inputs and templates

Download the example roster and availability templates in Workforce. Each accepts UTF-8 CSV or a values-only XLSX worksheet with the same headers. Select a sheet explicitly for a workbook with several sheets. A workforce file may contain up to 2 MB. The roster limit is 80 workers. The availability limit is 10,000 rows and an inclusive span of 66 dates, including any buffer dates. The underlying named solve uses an active grid of at most 31 calendar dates and applies its own grid, candidate and solver-time limits.

| Roster field | Meaning |
| --- | --- |
| `worker_id` | Stable, explicit employee key of up to 64 letters, digits, dots, underscores or hyphens, starting with a letter or numeral. Reuse an ID only for the same employee within a workspace. |
| `display_name` | Manager-facing text. Duplicate names are permitted. The workbook adds the ID where needed to disambiguate. |
| `eligibility` | One or more exact `location:role` pairs separated by `\|`. The current approved input validates location and role IDs before use. |
| `skills` | Optional workforce qualifications as explicit labels separated by `\|`. Worker skills remain part of the roster version. Role-specific required skills are available in the expert API. |
| `hourly_wage_usd` | Explicit regular USD rate with at most two decimal places. The optimizer uses integer cents per hour. |
| `minimum_paid_shift_minutes`, `maximum_paid_shift_minutes` | Hard lower and upper paid shift durations. The approved business shift rules also apply. |
| `maximum_weekly_paid_minutes` | Hard maximum across this schedule and declared paid time outside it. |
| `contracted_weekly_paid_minutes` | Optional reviewed record up to the weekly maximum. A contract minimum is outside the current objective. |

An import also supplies an IANA timezone and a workweek start weekday numbered `0` for Monday through `6` for Sunday. The timezone must match the approved forecast. Missing worker references, incoherent shift limits, subcent wage rates, duplicate identifiers and out-of-scope eligibility are rejected.

| Availability `kind` | Required fields and treatment |
| --- | --- |
| `availability` | `worker_id`, eligible `location_id`, local ISO `start` and `end` on whole minutes. Every paid minute of a proposed shift must be within a declared window after absences are removed. |
| `absence` | `worker_id`, local ISO `start` and `end`, and optional `location_id`. A blank location means an approved absence at every site. Approved absences subtract capacity before assignment. |
| `outside_plan` | `worker_id`, `week_start`, and integer `outside_plan_paid_minutes`. Include explicit zeroes for every worker and each workweek touched by paid time, including preparation or cleanup. |

Each row leaves the fields for other row kinds blank. Provide a snapshot date range covering the chosen forecast dates and any paid buffer windows. At each location the solver can schedule only a worker whose declared eligibility and availability cover the shift. Overlapping availability windows for one worker, including at different locations, require review before import. Overlapping absences for that worker also require review. Ambiguous or skipped daylight-saving periods are rejected, and a window that changes UTC offset needs separate valid local windows.

## Persistence and manager review

A changed normalized import creates an immutable roster or availability version. An identical current import returns the current version. Availability belongs to one workspace, one roster version, and one date span. Raw upload bytes and original filenames are excluded from the workforce tables. Source file hashes, worksheet names and reviewed normalized fields remain traceable. A new roster makes existing availability inactive until the manager imports a compatible snapshot. Historical records can still be reopened by ID, including employees later removed from the active roster.

A successful solve creates an immutable proposal with its own workbook. The proposal records current approved input/configuration, source forecast/run, roster, availability, policy, optional budget and solver runtime fingerprint. Saving or exporting the proposal leaves it proposed. Approval accepts exact assignment IDs and writes a separate event and workbook. It rechecks current input, roster, availability and parent head under a write transaction. Competing sibling approvals allow one winner. Approved parents with a newer approved child are displayed as superseded. Historical proposal and approval workbook bytes remain available independently. The approval represents a local planning decision. There is no external publication, employee notification or payroll write.

Commitment IDs bind worker, role, site, active start and end, paid start and end, and effective wage. Each approved commitment includes its source forecast and schedule, original event, and commitment version. A revision carries the same record for every unelapsed commitment. Updated wages apply to newly selected assignments. A conflicting absence, removal, incompatible role, operating calendar or required policy blocks the revision through typed capability or solver errors. A revised period cannot omit an unelapsed commitment. If an elapsed commitment still shares a workweek with the next schedule's paid intervals, declared outside-plan time must include it, even when the prior week is touched only by paid preparation. The revision carries these provable past commitments while they overlap the relevant workweeks. There is no release or override workflow yet.

The workbook includes an overview, named assignments, daily and weekly paid staffing, ordinary and fixed coverage, shortages, protected commitments, assumptions and separately labeled technical provenance. A revision adds matching-period and appended cost/shortage rows. Cell-safe writing preserves imported text literally. Named identifiers are absent from ordinary manager-facing rows when names already distinguish employees. Each export is bound to the requested local workspace. [Workbook builder](../../backend/workforce_export.py) · [API and storage](../../backend/workforce_management.py) · [Import validation](../../backend/workforce_inputs.py)

## Reproducible synthetic lifecycle

Run `python -m examples.replay_workforce_management --out outputs/workforce-replay` with the local environment. The script uses a temporary SQLite database and disabled model provider. For each case it creates a workspace, uploads observations, confirms structured rules and canonical inputs, forecasts, saves named proposals, evaluates two exact budgets, approves a selection, refreshes observations and wages, revises protected work and verifies both workbooks from their paid endpoints and rates.

| Capacity demonstration | One-worker static wages and shortage | Anonymous optimized wages | First fully covered named wages | Named budget trade-off | Matched prior → revised wages | Appended wages |
| --- | --- | ---: | ---: | --- | --- | ---: |
| Coffee | $255.50 and 14 worker-intervals | $511 | $546 | $146 and 26 uncovered → $546 and zero | $390 → $430 | $176 |
| Restaurant counter | $311.50 and 14 worker-intervals | $623 | $658 | $178 and 26 uncovered → $658 and zero | $470 → $510 | $208 |
| Retail | $266 and 14 worker-intervals | $532 | $567 | $152 and 26 uncovered → $567 and zero | $405 → $445 | $182 |

All three original and revised named full-coverage schedules contain 28 paid hours. Anonymous wages use the role rate and named wages apply the actual synthetic employee rates. The one-worker schedule is an illustrative static policy scored at the same forecast requirements. In each matched named period one selected commitment retained its old rate despite a $5/h wage increase and four editable assignments used the new rate. The solver proved each original full-coverage budget minimum by returning infeasible at one cent less. Lower-budget proposals were explicitly shortage-authorized. The named API calls completed in 0.0487–0.0803 seconds in this local replay, including result and workbook persistence. No commercial outcomes or user-interaction timing were measured. The restaurant example is role-capacity only. Queue waiting, barista throughput learning and retail service conversion are outside these demonstrations.

Five fresh focused API tests passed in 7.77 seconds, including the inherited experimental preview. They covered invalid inputs, cross-workspace denial, stale approvals, paid obligations, concurrent sibling approval, protected wage caps, original workbook immutability, formula safety and reopening an approved roster from a separate process. Local LibreOffice rendered all ten sheets of the coffee revision workbook. The resulting pages were visually checked, including the overview, assignment dates, preserved wage, matched comparison and empty shortage table. Native Microsoft Excel behavior was outside this verification. [Automated API tests](../../tests/test_workforce_management.py) · [Industry replay](../../examples/replay_workforce_management.py)
