# Business setup and spreadsheet intake

## Manager workflow

Start a business setup conversation and describe one fact or policy per sentence. For example, “I run three coffee shops. We have managers, baristas and cashiers. I want to reduce labor costs but keep customer waiting times below five minutes.” The proposal contains seven entries covering the business type, location count, three roles, cost objective and wait objective. Its two follow-up questions ask for wages and the wait metric and observations. The proposal supplies no wage or service rate.

Review the displayed value, unit and planning support before confirming. “Actually, managers earn $25” proposes 25 USD per paid hour. The dollar-wage grammar uses this unit even when the user omits “per hour”, so confirm the pay period during review. A new statement replaces the same field and subject in the next confirmed revision. “Set the minimum of baristas to three” proposes a soft coverage target of three people per open interval. “Maximum shift length is eight hours” applies to one paid anonymous role shift. An eight-hour limit without a time basis for an individual employee prompts a question about shift, day or week.

Attach a UTF-8 CSV or values-only XLSX. Select a worksheet, inspect the column checks and review the source preview. A suggested mapping depends on a unique recognized header. “Quantity is the number of products sold” explicitly identifies that source column as the demand measure. **Prepare demand data** opens the ordinary raw importer using the retained original and selected worksheet. Review event time, location, demand definition and any date ambiguity. **Build demand** forms the candidate. **Use this dataset** activates it. A profile, a confirmed column mapping and an active dataset are separate records.

## Business schema and calculation boundary

Each proposed or confirmed entry includes `field`, `subject`, `label`, `value`, `unit`, `support`, `status` and the original source clause. A blank subject identifies a business-wide requirement. Role, location and weekday subjects identify scoped entries. Opening windows, timezone names, pay units and numerical ranges are validated before confirmation. Conflicting values in a turn, a minimum exceeding a recorded maximum, negative rates and ambiguous language block the whole proposal. Confirmation checks the base revision inside a SQLite write transaction. Repeating the same confirmation is safe. Stale proposals return HTTP 409.

| Example input | Units or meaning | Planning path |
| --- | --- | --- |
| Managers earn $25 per hour | USD per paid worker-hour | Wage on an existing matching role |
| Set the maximum of cashiers to four | Concurrent workers in the role per interval | Hard role cap |
| Set the minimum of baristas to three | Workers per open interval | Static coverage with the optimizer's existing shortage semantics |
| One barista per 12 orders per interval | Demand units per worker per current planning interval | Ratio coverage. Confirm that this demand unit matches the source |
| We open weekdays from 07:30 to 18:00 | Local wall time, Monday through Friday | Recurring basic calendar. Review site overrides and closures separately |
| Paid preparation before each shift takes 15 minutes | Paid minutes per shift | Global pre-shift buffer. The corresponding cleanup expression sets the post-shift buffer |
| Plan for one week | Seven calendar days | Forecast horizon |
| Each barista serves 20 customers per hour | Customers per worker-hour | Service evidence, requiring operational calibration |
| Only the downtown store opens on Sundays | Location calendar exception | Retained as context pending exact site calendars and hours |
| Keep customer waiting times below five minutes | Proposed threshold with unspecified wait metric | Requires arrival and service observations, a statistic and an operational queue model |
| Weekly labor budget is $2000 | USD per week | Review against the estimated wage total |

The planning-config preview takes an existing, valid planning configuration and returns a second validated configuration plus an account of each applied or excluded requirement. Site-specific rules, legacy role definitions and missing or ambiguous role matches can require manual edits. Saving the candidate goes through the normal configuration-revision endpoint. The confirmation of business facts alone leaves the planner on its previously reviewed inputs. Skills, named availability, mandatory rest and breaks are captured as employee-policy notes. The basic solver operates on anonymous role shifts. Intake accepts a bounded English grammar. Complex conditional rules, arbitrary industry vocabulary and general free-form policy extraction require further work.

## File contract and provenance

The shared reader bounds each source at 25 MiB. The HTTP upload boundary also caps multipart overhead at an additional 64 KiB, including chunked transfers. The table limit is 100,000 records, 256 columns and one million cells including the header. A CSV field can contain up to 1,048,576 characters, allowing long notes while bounding individual record values. Blank lines in a CSV are skipped. An empty field remains missing and literal `NA` remains a string. Records with different widths, duplicate/blank headers, unsupported controls and invalid encoding fail validation. XLSX imports cap the archive at 512 entries and 64 MiB expanded, with up to 24 worksheets and one million rectangular cells across them. Archive and XML preflight checks actual cell coordinates, XML declarations and depth, traversal components, encryption, external relationships, formulas and embedded files. A workbook containing a formula even on another worksheet requires a values-only copy. Excel output code writes imported labels and headers as literal text cells.

The attachment record retains its original bytes, original filename and SHA-256. Profile calculations record row count, repeated records after the first occurrence, per-column blanks, numeric zeros, negatives, nonnumeric values and conditional outlier counts. The outlier count uses observations beyond 1.5 interquartile ranges when at least eight finite numeric observations exist. ISO date bounds cover parseable values. Naive timestamps retain local wall time. A mixture of naive and offset-aware timestamps prompts clarification. Five preview records show at most 160 characters per field. Header heuristics and email-shaped values hide likely sensitive values in this preview. A user with workspace access can view the original and the raw import preview. The masking heuristic cannot certify anonymization.

Each confirmed mapping is keyed by file, sheet and revision. The prepared basic dataset retains the actual mapping, source hash, worksheet and normalized demand fingerprint. The basic raw importer counts event records or sums quantity and fills open buckets within a site's observed date span. This requires complete capture across that period. The separate operating-period workflow supports explicitly declared observations. An upload cannot establish capture completeness, employee eligibility, service rates or consistent business units by itself. Multiple attachments are independently inspectable. Joins, active-content workbooks, automatic unit conversion, customer entity resolution and proof of operational outcomes remain outside this intake implementation.

## Local API

All paths below are relative to `/api/workspaces/{workspace_id}` and require that workspace's browser session grant.

| Operation | Contract |
| --- | --- |
| `GET /business` | Current revision, confirmed requirements and next questions |
| `POST /business/proposals` | `message` returns a proposal ID, base revision, typed changes, blocking issues, summary and questions |
| `POST /business/proposals/{id}/confirm` | Confirms the stored proposal against its base revision |
| `POST /business/planning-config` | `revision` and `config` return a validated candidate, `applied` and `excluded`. Preview only |
| `POST /files` | Multipart `file`, optional `sheet` query. Returns a stored attachment ID and profile |
| `GET /files` | Lists the workspace's saved attachment IDs, names and hashes |
| `GET /files/{id}` | Reprofiles the original, optionally for a named `sheet`. Includes mapping revision and confirmed columns |
| `GET /files/{id}/original` | Returns the original bytes as a download |
| `POST /files/{id}/mapping` | `message`, optional `sheet` and expected `revision`. Confirms one explicit event time, time of day, location or quantity mapping |

## Synthetic measurements

On macOS arm64 and Python 3.12.14, three sequential in-process profiles of a 50,000-row, three-column synthetic CSV took 200.8, 140.9 and 157.9 ms. The 1,304,573-byte source used the header `timestamp,store_id,Quantity` and generated the following row for each integer `i` from 0 through 49,999, appending a newline after every row.

```python
f'2026-01-{1+i%28:02}T09:00:00,{i%5:03},{i%11}'
```

The tracked 4,518-row synthetic coffee workbook measured 85,821 bytes. Three profiles took 203.6, 201.6 and 202.6 ms. One thousand calls to the in-process proposal parser using the full coffee-shop sentence above took 0.046 seconds in total. The measurements exclude HTTP upload, SQLite writes, UI rendering, model calls and concurrency. They establish timings on these two local data shapes only.

## Regression receipt

The focused command below passed 63 tests and eight subtests in 28.52 seconds on the development host. It includes the original V1 API, coffee, planning-run, operating-period and historical workbook paths. The new suites exercise explicit confirmation, concurrent and stale writes, unsupported and contradictory requirements, source semantics, worksheet isolation, multipart limits, cross-workspace access, literal Excel cells and a nondefault worksheet carried through confirmed mappings into an activated demand dataset. The run reported 935 dependency, date-accessor and model-fit warnings.

```sh
python -m pytest -q tests/test_business_intake.py tests/test_dataset_profile.py \
  tests/test_tabular_input.py tests/test_coffee_demo_config.py tests/test_api_workflow.py \
  tests/test_planning_runs.py tests/test_period_api.py tests/test_historical_baseline_cli.py
```
