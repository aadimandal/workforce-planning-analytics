# Development progress and release checks

## Checkpoints

| Checkpoint | Starting point | Validated change | Known boundaries |
| --- | --- | --- | --- |
| `975130c` · Local persistence, intake and planning | V1 had authoritative runs and provider grounding in one process. Workspace inputs, jobs, chats and workbooks were lost on server restart. | SQLite workspace and run records, durable analytical conversations, scoped retries, typed compound workflow, structured business revisions, safe worksheet intake and four generated industry benchmarks | Single local worker, interrupted jobs require retry, bounded intake grammar, activation requires a manager step. [Persistence](persistence.md) · [Intake](intake.md) |
| `471a6ad` · Conversational product | The V1 assistant and analytical views had separate entry points and the original navigation. | Responsive assistant-first workspace, updates to configuration and attachment review, reusable planning artifacts and expanded browser coverage | The selected workspace is committed after it loads. Reloading mid-switch can reopen the previous active workspace. Upload and setup cards can be reopened through their durable business/file records. [Screenshots](screenshots.md) · [Assistant](assistant.md) |
| Production recovery and evidence | The combined coffee walkthrough restored the correct approved settings after restart, but the assistant briefly attempted to load the active dataset before those settings were available. | The composer now waits for saved settings before a planning request. Chromium checks the restored request carries both the data and configuration. The full walkthrough checks agreement and workbook recovery against the running production build. | The final checkpoint records handover and evidence. General workflow and operational boundaries remain scoped as described below. |

The branch is local. The source baseline and the teammate branch remain available independently. The exact final tree is recorded in [the changed-file inventory](changed-files.txt).

## Verification on the product branch

Execution host was macOS 27.0.1 arm64 on 24 November 2026. Python 3.12.14 was installed into a fresh virtual environment with both declared requirements files and pytest. `pip check` found no unsatisfied installed requirements. The frontend used Node 24.11.1 and a locked `npm ci` installation in a clean temporary directory. Python requirements are version ranges. The evidence package includes the exact installed versions.

| Gate | Product branch result |
| --- | --- |
| Python regression and integration | 248 tests and 25 subtests passed, with 4,649 dependency/model warnings, in 67.81 s. Includes file rejection, workbook safety, scoped scenarios, durability, authorization, retry and concurrency. |
| Independent mathematical and analytical review | 139 focused tests and two subtests passed in 22.14 s, overlapping the full run. All 48 independent enumeration cases and explicit counterexamples passed. Independent Excel checks reproduced schedule costs and demand totals. [Analytical results](analytics.md) |
| TypeScript and Vite production build | Passed with bundled assets. |
| JavaScript unit tests | 22 passed. |
| Chromium | All 15 workflows passed in 83.93 s. This includes the 12 V1 workflows and three additions for workspace recovery, spreadsheet activation and confirmation of a business revision. |
| Four CI sample commands | Input preparation, forecast selection, role-based plan and historical report all completed locally. The sample CLI selected seasonal EWMA for 224 future intervals and emitted an optimal role-capacity plan. Historical sample checks reported 15 INFO, 15 PASS and one warning. |
| Live Ollama | Six application checks passed, five real model requests. The 1.5B model contributed zero accepted tool proposals on this fixture. [Provider results](assistant.md) |
| Production browser smoke | Actual desktop/mobile/tablet screenshots, keyboard drawer control, compound workflow, linked plan, authorized Excel, workbook profiling and business review. The browser reported zero uncaught page errors in this replay. [UI evidence](screenshots.md) |
| Coffee manager journey | One production-browser journey confirms the business record and config, maps and activates the actual synthetic workbook, executes plan and North follow-up, compares three protections and retrieves byte-identical workbook output after a FastAPI process restart. |

Initial browser testing caught a long-note CSV compatibility regression and a changed two-tab assumption in the portable-mapping test. The reader now preserves the legacy 420,000-character note under an explicit per-field limit. The browser test verifies the stale-candidate rejection when a second tab replaces the shared workspace source and confirms portable mapping recovery on a fresh upload.

Local Python emitted pandas accessor deprecations, a Starlette test-client deprecation and convergence or frequency warnings for some candidate forecasts. The selected forecast, verified run artifacts and small-case optimizer regressions reconciled. Hosted CI, Windows launch scripts and independent-device installation were outside the execution environment.

## Performance measurements

| Measurement | Scope | Observed |
| --- | --- | ---: |
| Spreadsheet profile | 50,000 synthetic CSV rows, three repeats | 157.9 ms median |
| Spreadsheet profile | 4,518-row coffee XLSX, three repeats | 202.6 ms median |
| Persisted workspace detail | 30 warm TestClient reads | 3.69 ms median, 4.28 ms p95 |
| Persisted basic workbook | 30 warm TestClient reads, 11,712 bytes each | 3.12 ms median, 3.73 ms p95 |
| Persisted operational workbook | 30 warm TestClient reads, 23,992 bytes each | 3.07 ms median, 3.57 ms p95 |
| Four programmatic industry cases | Per case, same site, 336 training and 56 holdout intervals, forecast and four planning solves | 0.45–0.53 s |
| Live 1.5B model replay | Six local API responses, including one screened before a model call | 0.867 s median. 4.525 s cold first turn. |

The in-process file and SQLite readings exclude network, UI and traffic concurrency. The holdout benchmark results are synthetic. Realistic multi-location stress, failure under disk pressure, concurrent queue simulation and sizing for hosted use require independent capacity testing. [Intake measurements](intake.md) · [Storage measurements](persistence.md) · [Benchmark method](benchmarks.md)

## Security and privacy

- The two local workspaces share a durable service while enforcing browser grants on dataset, conversation, run and workbook routes. Synthetic tests reject cross-workspace reads, wrong-revision requests, second-use handoffs and invalid archive paths. The persistence review recovered byte-identical workbooks through an independent process and a SQLite backup.
- Upload validation bounds received data, parsed dimensions and XLSX expansion. Values-only input avoids executing formulas, and untrusted exported text is written as literal Excel cells. Profile redaction hides likely sensitive fields in the preview. Users with a workspace grant can access originals and the raw-import preview.
- Spreadsheet cell text is treated as data. The optional provider sees bounded dialogue, scope and tool contracts. For uploaded planning datasets external model access requires server opt-in. The sample-chat route can transmit manually typed text to a configured online provider. The local tests exercised stub provider behavior, injected instructions and malformed inputs. [Assistant model boundary](assistant.md)
- Session cookies are HttpOnly and expire after 180 days. Local file permissions, browser profiles and host access govern confidentiality. Workspace deletion removes stored inputs, runs, attachments and conversations through SQLite. Independent backups retain their own records. Authenticated, role-based hosted access, tenant-managed encryption and recovery, quotas and comprehensive retention require separate implementation and verification. [Storage and recovery](persistence.md)

## Completion boundary

The product is runnable for local synthetic demonstration. Evidence spans the local user journey, separately checked process restart, independently reconciled forecasts/schedules and six synthetic business cases. General workflows for named employees, universal hard budgets and service guarantees, rolling replans, enterprise-scale performance and actual business savings remain outside the demonstrated scope.

Continue with the approved-source and observation-window contract described in the [product handover](README.md). Test a confirmed file and configuration through one typed workflow, preserve each operation's input/output provenance, and require explicit blocked status for missing calendar coverage or unsupported operational requirements.
