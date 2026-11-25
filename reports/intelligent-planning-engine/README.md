# Team publication and intelligent planning sprint

Purdue University · INFORMS Edelman competition project · Faculty advisor Professor Prateek Jaiswal

## Published checkpoint

The audited commit `3ce5d4a7fa86cbe89f054a5f3ce6571fda0ebab0` was published with an ordinary, single-branch push to the private `aadimandal/workforce-planning-analytics` repository. An authenticated GitHub metadata request confirmed the repository identity and private visibility. The branch did not exist before the push. A separate ref lookup verified the published commit and compared the protected refs before and after the push.

| GitHub ref | Before | After |
| --- | --- | --- |
| `feat/workforce-ai-platform` | Absent | `3ce5d4a7fa86cbe89f054a5f3ce6571fda0ebab0` |
| `feat/ai-chat-redesign` | `9ed90bc9747f633192ab58defa373fc7680243af` | `9ed90bc9747f633192ab58defa373fc7680243af` |
| `main` | `67c85bd05d59215d72b714a6958d33319d69ccea` | `67c85bd05d59215d72b714a6958d33319d69ccea` |

The outgoing audit used the already-published teammate commit as a conservative boundary. It inspected four commits, 48 trees and 127 unique blobs, totaling 2,545,471 uncompressed blob bytes. No credential signatures, private application-state files or confidential client material were found in that range. The only binaries were ten synthetic screenshots and the generated coffee workbook. The workbook contains one visible synthetic worksheet. The PNGs carry no text or EXIF metadata. The email-shaped matches used reserved example domains. Git attribution matched the published ancestor. Local tracking was verified against `origin/feat/workforce-ai-platform`.

The next checkpoints are on `feat/intelligent-planning-engine`, based on the published SHA. Local checkpoint `633904f` records the tested approval workflow and structured routing. A subsequent local checkpoint records the forecasting study and sprint handover. [Published branch](https://github.com/aadimandal/workforce-planning-analytics/tree/feat/workforce-ai-platform) · [Team collaboration guide](team-collaboration.md)

## Validated planning input

```mermaid
flowchart LR
    A[Original file hash and worksheet] --> R[Planning readiness]
    M[Confirmed mapping and capture windows] --> R
    C[Approved calendar, configuration and requirements] --> R
    R -->|Blockers and example intervals| U[Manager review]
    U -->|Explicit approval| I[(Immutable input and observation ledger)]
    I --> E[Forecast and role-capacity solver]
    E --> P[(Immutable planning run)]
    P --> O[Chat, Results, comparison and Excel]
```

The Data library now distinguishes dataset activation from approval of evidence for planning. The manager supplies the business timezone, demand definition, demand unit, and inclusive observation dates for each site. For an explicit interval upload, every expected open interval requires a real observation row. A row with demand zero is an explicit zero. For a raw worksheet, an exact source hash, selected sheet, and confirmed mapping revision must match the preparation. The manager explicitly attests complete event capture for the specified windows. An empty event bucket inside an attested window is recorded as a **capture-attested zero**, separate from a source row with a zero quantity.

The readiness check surfaces missing and out-of-scope intervals and examples, unsupported local clock intervals, unsupported requirements, changed source evidence, an undefined evaluation metric and insufficient forecast history. Confirmed staffing requirements recognized by business intake must match the approved basic configuration. The solver keeps its established objective of minimizing weighted shortages first and wages second. A manager can review the candidate without recording an approval. Changing evidence after review requires a fresh readiness assessment.

Approval writes a workspace-scoped version with a stable evidence fingerprint and immutable observations. The record includes dataset revision, source fingerprint and sheet, approved mapping, demand definition and units, timezone, resolution, observation windows and coverage counts, configuration and business requirement revisions, transformation and quality findings, forecast settings and horizon, staffing rules, and objective. The schema adds an SQLite table and immutable-update trigger. Existing SQLite workspaces use the additive schema on next startup.

On the basic path, a workspace enters approved-input mode on first approval. Later chat and job calculations must select its current approved version. Client-supplied configuration and forecast settings cannot override it. A source or policy change blocks calculation until the manager approves a replacement. Forecast dates must fit the approved horizon. Staffing-ratio changes require a reviewed configuration. An atomic publication check rejects obsolete input while a solve is running. Approved input identity and fingerprint appear in the planning run manifest and XLSX metadata. Scoped chat replies and protection scenarios refer back to that evidence. Earlier completed workbooks are still available using their run IDs.

The compatibility path supports existing workspaces and tests before their first approval. Operational restaurant planning retains its separate period and station contracts. The new approval contract covers a single demand measure, a shared timezone, one continuous history window per site and a common cutoff. General multi-measure source joins, per-site timezones and overnight or clock-transition scheduling require further work. [Prior basic planning methods](../workforce-ai-platform/analytics.md) · [Operational API](../../docs/backend-multi-measure/README.md)

### API and manager workflow

| Route | Contract |
| --- | --- |
| `POST /api/workspaces/{workspace}/planning-inputs/assess` | Dataset and configuration revisions, timezone, demand semantics, observation windows and optional raw source and mapping version. Returns readiness, blockers and a review fingerprint. |
| `POST /api/workspaces/{workspace}/planning-inputs` | The same inputs plus `reviewed_fingerprint`. Creates or returns the same immutable version for an exact retry. A competing or stale review must be repeated. |
| `GET /api/workspaces/{workspace}/planning-inputs/{id}` | Reads one historical approval with the workspace grant. |
| `POST /api/jobs` | In approved-input mode, submit `workspace_id` and `planning_input_id`. The server uses the approved configuration and settings. |
| `POST /api/chat` | Submit `workspace_id`, `planning_input_id`, `message` and optional compatible `run_id` or current `conversation_id`. |

1. Start the app using the [team guide](team-collaboration.md).
2. Apply the configuration and activate the uploaded dataset. For raw Excel, confirm each mapped column in the saved spreadsheet before preparing and activating it.
3. Open **Data library**, then **Review and approve an input**. Specify the timezone and what the numbers count. Enter the inclusive observation dates for each location. For a raw workbook, select its exact saved source and confirm complete event capture.
4. Choose **Check planning readiness**. Correct identified gaps or inconsistencies and review again. Approve the ready input.
5. Ask a planning question or choose **Generate plan**. **Saved plans** shows the approved version with the result. The workbook includes the same evidence reference.

## Validated examples and current scope

| Path | Current evidence |
| --- | --- |
| Synthetic North / South interval upload | The canonical path rejects an absent interval and supports approval, chat, dashboard, protected comparison and workbook reconciliation. Across sites, `1,400` units, `225.5` paid hours and `$4,451`; North alone, `588` units, `101` hours and `$2,014`. |
| Coffee workbook | Actual API replay confirms four mappings on the selected worksheet, checks the declared capture windows, approves evidence and runs the forecast and schedule. `297` units, `165` hours, `$3,354`. The XLSX forecast and role rows independently reconcile. |
| Restaurant | Existing operational workflow retains the `$255` plan at 60 seconds and the `$165` alternative at 300 seconds. Waiting time is conditional modeled mean for arrivals starting service. |
| Retail, warehouse, call center, appointments | Frozen synthetic forecast and staffing comparisons remain reproducible at the engine level. Complete conversational journeys and industry-specific service models remain unverified. |
| Local Ollama | Schema-constrained model proposals with independent authorization, deterministic fallback, and verified tool outputs. The model still depends on the server's supported vocabulary and typed scope resolution. [Live comparison](ai-evaluation.md) |
| Forecasting and uncertainty | A chronological retrospective adds automatic point-method selection and calibration comparisons, evaluates downstream wages and shortages, and retains the deployed method. [Forecast experiment](forecasting.md) |
| Hard budgets, protected shifts, named employees | Basic chat blocks unsupported constraints. Formal financial, rolling-horizon and roster specifications include independently checked examples. The specifications do not run inside the operational application. [Operations research specification](operations-research.md) |

The strict coffee replay assessed 7,560 expected intervals from 4,518 transaction rows. It identified 1,260 observed intervals and 6,300 capture-attested zeros. It recorded no missing or out-of-scope intervals. The final local replay took 0.196 seconds for assessment, 0.233 seconds for approval and 10.917 seconds for planning. These timings are illustrative and exclude browser interaction.

## Evidence and continuation

The verification package contains the publication scan, local test logs, exact benchmark data and judgments, live model traces, numerical reconciliations, an approved synthetic workbook, screenshots, and a patch for the local sprint. [Validation and limits](validation.md) · [Changed files](changed-files.txt)

The next development task is versioned sequential planning against the approved input. Define protected shift commitments and a decision-time observation cutoff, link every revision to its immutable parent, and reconcile wages on matched dates before comparing appended future periods. Use independent finite examples before exposing commitment-preserving replans in chat. The operations specification describes this gate and the simultaneous budget and service formulation that can follow.
