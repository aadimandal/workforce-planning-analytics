# Workforce management and conversational intent validation

Purdue University · INFORMS Edelman competition project · Faculty advisor Professor Prateek Jaiswal

The supported manager workflow saves versioned rosters and availability, assigns actual workers to staffing requirements from an approved input, and records reviewed approvals. A revision preserves each selected assignment’s employee, role, location, active interval, paid obligation and original wage. Nivedita’s independent QA prompted a separate hotfix at the published checkpoint and a shared intent validation layer in this release. Both tracks were developed and verified locally using synthetic data and cached dependencies.

The development branch `feat/complete-workforce-management` starts at `bd74b6c93e88d75e692cea15a47d9fb404dee443`. The local teammate hotfix `fix/conversational-intent-validation` at `b12e5030630acdee6ab46243acc5e329c973ac8e` starts at the published checkpoint `3ce5d4a7fa86cbe89f054a5f3ce6571fda0ebab0`. The published and adaptive histories remain available. [Adaptive handover](../adaptive-operations-engine/README.md) · [Intelligent planning](../intelligent-planning-engine/README.md) · [Published platform](../workforce-ai-platform/README.md) · [Analytical foundation](../analytical-trust-foundation/README.md)

## Architecture and workflow

```mermaid
flowchart LR
    D[Reviewed demand and business rules] --> A[Approved planning input]
    A --> F[Saved forecast and role requirements]
    R[Immutable roster and availability versions] --> M[Named assignment optimizer]
    F --> M
    L[Prior reviewed assignment commitments] --> M
    M --> P[Immutable named proposal]
    P --> V[Manager review and selected commitments]
    V --> L
    P --> W[Exact workbook and grounded roster chat]
    Q[Conversation] --> I[Material requirements and capability check]
    I --> V
    I --> F
    I --> W
```

1. Use **Data library** to activate demand, review the calendar and business rules, and approve the planning input. Run the ordinary plan. The saved staffing requirements remain the source of coverage for employee assignment.
2. In **Employee rosters**, download the two templates and import the roster and availability. Supply a local IANA timezone and the start of the payroll week. For XLSX with several tabs, select the exact sheet. Availability covers the complete forecast period, with explicit paid time outside the plan for affected weeks.
3. Pick a current staffing plan and select the coverage policy. An optional hard cap applies to exact modeled direct wages, including prep and cleanup. Strict infeasibility displays a minimum only when the optimizer proves it. The review also shows comparable saved budget alternatives.
4. Review the proposed assignments, select the precise shifts to protect, and approve. The workbook and saved chat use the authoritative result. Use **Ask about this roster** to read the selected artifact’s wages, hours, coverage or commitments through deterministic tools.
5. To revise, import refreshed evidence, select the current approved parent, and calculate. Paid commitments retain exact amounts and times. An absence or other hard conflict stops the revision. The comparison reports matching dates and appended dates separately.

The persistence API exposes `proposed`, `approved` and `superseded`. Approvals pin the exact roster, availability, configuration and result. Approval inside this app records a decision about the artifact. Anonymous role planning remains usable independently. Named imports accept explicit qualifications and availability, paid shift limits, a weekly cap, approved absences and existing paid-hour obligations. A daily cap is available only in the experimental API. Additional rest, overtime, break and travel rules have no controls in the supported manager workflow. [Roster and lifecycle specification](roster-workflow.md) · [Mathematics and independent oracle](mathematics.md)

## Launch locally

Use Python 3.12, Node 24 and the repository lockfile. The commands use checked-in dependencies and bind the production build to loopback. Apply the optional [macOS arm64 reference constraints](../adaptive-operations-engine/python-macos-arm64.txt) to reproduce the sprint’s Python package set with `pip install -c`.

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
.\.venv\Scripts\python.exe -m pip install -r requirements.txt -r backend/requirements.txt pytest
npm.cmd --prefix frontend ci
npm.cmd --prefix frontend run build
$env:WPA_CHAT_PROVIDER = 'disabled'
.\.venv\Scripts\python.exe -m uvicorn backend.main:app --host 127.0.0.1 --port 8000
```

Open [the local app](http://127.0.0.1:8000). Set `WORKFORCE_AI_DB` to a fresh, private path when replaying synthetic cases. Retain the same browser profile and hostname when checking recovery. Local Ollama is optional and the deterministic workflow works with it disabled. A teammate with an existing compatible cached local model can use the commands in the intent report. [Intent validation and exact repro](intent-validation.md) · [Local validation and teammate acceptance](validation.md)

## Competition evidence and scope

- Three independent application replays completed the named lifecycle for a coffee shop, a restaurant counter and retail. The restaurant example uses a role-level counter workload. The separate restaurant station model retains its conditional queue results. [Industry workbooks and measurements](roster-workflow.md)
- The new experiment compared calendar and booking-snapshot policies on 480 unseen synthetic intervals at identical modeled wages. Booking snapshots reduced the aggregate service gap at the selected cap while increasing missed peaks in the late-arrival regime. Production forecasting keeps its prior default. [Forecasting experiment](forecasting.md)
- The sprint’s qualification applies to the tested Mac. Teammates can use the reproducibility protocol to accept Linux and Windows independently. [Validation protocol](validation.md)

[Desktop roster](screenshots/approved-roster-desktop.png) · [Mobile roster](screenshots/approved-roster-mobile.png) · [Exact changed-file inventory](changed-files.txt)

## Next development task

Add a typed conversational review for one named-constraint change at a time. Resolve a supplied person against the current workspace’s stable roster IDs without sending employee records to the model. Carry the proposed date and availability change into an explicit snapshot preview, compare its conflicts with protected assignments, and require approval before recalculation. Evaluate with a held suite of similar names, multiple locations, stale inputs and late absence notices. After that contract is established, extend the named solver with one verified rest policy and prepare booking-aware studies on authorized observations.
