# Autonomous operations assistant

Purdue University · INFORMS Edelman competition project · Faculty advisor Professor Prateek Jaiswal

The assistant can now turn a bounded employee availability request into a review inside an approved roster conversation. A confirmed change versions the employee’s availability. A separate release records the assignments a manager chooses and confirms each cancellation payment. The optimizer then proposes a repair under a hard wage budget. The earlier schedule remains approved until a replacement passes its own approval.

The local development branch `feat/autonomous-operations-assistant` descends from `6bc6da3adc3548140037d17979e5b464805a3fb7`. Read-only GitHub inspection found 14 remote heads. The published team branch remains at `3ce5d4a7fa86cbe89f054a5f3ce6571fda0ebab0`. The exact local hotfix remains at `b12e5030630acdee6ab46243acc5e329c973ac8e`. Source-only patches and private local test receipts are separate. No release was published. [Team readiness audit and Nivedita’s Linux protocol](publication.md) · [Workforce management checkpoint](../complete-workforce-management/README.md) · [Adaptive planning](../adaptive-operations-engine/README.md) · [Intelligent planning](../intelligent-planning-engine/README.md) · [Workforce AI platform](../workforce-ai-platform/README.md) · [Analytical trust foundation](../analytical-trust-foundation/README.md)

## Architecture and workflow

```mermaid
flowchart LR
    U[Manager request] --> C[Resolve operation, employee and scope]
    C --> V[Availability impact review]
    A[Approved roster and availability] --> V
    V -->|Confirm availability| N[New availability snapshot]
    V -->|Select exact assignments and enter pay| E[Release review and authorization]
    N --> M[Named MILP repair]
    E --> M
    A --> M
    M --> P[Immutable proposal and workbook]
    P -->|Approve replacement| H[Advance active schedule and record releases]
```

1. Approve operational demand in **Data library**, calculate an anonymous plan, and import the employee roster and availability in **Employee rosters**. Save and approve a named schedule.
2. Open **Ask about this roster** and request a change such as “Maria cannot work 2026-02-05.” A first name must be unique and a relative weekday must occur once in the selected scope. A duplicate name opens a choice of exact employees. The form shows both availability versions, affected assignments, protected paid time, coverage checks at risk, and the existing budget.
3. Confirm the availability change. If protected assignments conflict, select the affected commitments for release, give a reason, and enter a confirmed cancellation amount per assignment. Zero requires an explicit entry. Review and authorize that choice separately.
4. Calculate a minimum-disruption or lowest-wage proposal under the same coverage policy and selected cap. The solver counts paid wage obligations even when the employee will work zero minutes on the canceled shift. Open the saved repair, compare with the parent, download the workbook, and approve the replacement when ready.

Approved source IDs, availability and roster versions, lineage, operating period, and liability records are checked on the server. Revisiting the conversation reloads the review and shows any existing release alternatives. A recorded release takes effect only when the exact repair is approved, and competing approvals cannot both change the head. Imported workforce records and availability edits stay out of the language model. [Change and release lifecycle](workforce-change-lifecycle.md) · [Mathematics and independent enumeration](repair-mathematics.md)

## Launch locally

Use Python 3.12 and Node.js 24. The team run uses the React production build served by FastAPI. The environment starts in deterministic mode.

**macOS and Linux**

```sh
python3.12 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt -r backend/requirements.txt pytest
npm --prefix frontend ci
npm --prefix frontend run build
WPA_CHAT_PROVIDER=disabled python -m uvicorn backend.main:app --host 127.0.0.1 --port 8000
```

**Windows PowerShell**

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt -r backend/requirements.txt pytest
npm.cmd --prefix frontend ci
npm.cmd --prefix frontend run build
$env:WPA_CHAT_PROVIDER = 'disabled'
python -m uvicorn backend.main:app --host 127.0.0.1 --port 8000
```

Open [the local app](http://127.0.0.1:8000). On Windows, if shell policy prevents activation, call `.\.venv\Scripts\python.exe` directly and put its directory on the process `PATH` before running Playwright. Linux Chromium needs the platform browser libraries. Keep the same browser profile and hostname while checking recovery. Set `WORKFORCE_AI_DB` to a private path for a fresh workspace.

After installing, run `python -m examples.verify_local_acceptance`. This command builds the app, starts two independent loopback server processes, checks the exact historical fallback and recovered workbook, and runs the core analytical and approval acceptance tests against an isolated database. Use `--use-built-assets` when a build already exists. `--ollama http://127.0.0.1:11434` optionally checks a cached local Ollama server. [Portable acceptance and actual platform coverage](validation.md)

## Evidence and continuation

- The 112-request dialogue replay separates live accepted tool proposals from deterministic outcomes. Its initial run exposed six ways to request the wrong operation or scope. The corrected replay retains a remaining conservative rejection for an incomplete month. [Conversational benchmark](assistant-evaluation.md)
- The repair benchmark compares preservation and cost under the same cap at up to 60 workers across three locations. The experiments also isolate queue service criteria and booking uncertainty from real outcomes. [Operational value protocol](competition.md) · [Queue experiments](queue-service.md) · [Booking research](reservation-forecasting.md)
- Manager reviews support one employee change and one selected release per repair, on a fixed source, scope and dates. Daily limits and minimum elapsed rest are verified expert-API options. Overtime, break placement, travel, fairness and arbitrary future-date repairs remain outside the manager workflow. First clear the coffee latency gate by reusing approved forecasts for scope-only follow-ups when equivalence is proved. The next workforce feature is one atomic multi-employee availability review with explicit release selection, liability reconciliation, and independent cases where a second change makes the first repair stale.

[Desktop availability review](screenshots/availability-desktop.png) · [Mobile repair](screenshots/repair-mobile.png) · [Changed-file inventory](changed-files.txt)
