# Local release acceptance and competition demonstration

## Installation

Use the accompanying source-only ZIP or an authorized local clone. The source bundle contains the application and synthetic fixtures. It excludes local SQLite files, raw evidence and downloaded external data. Use Python 3.12 and Node 24 to match the verified macOS environment. Install the dependencies in a local environment with the regular package indexes or an approved wheel cache. Run application, development server and browser tools on localhost. The analyst need not install Ollama for the guarded no-model workflow. Use a previously installed model or consult the owner before downloading weights.

### macOS and Linux

```bash
python3.12 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt -r backend/requirements.txt pytest
python -m pip check
npm --prefix frontend ci
npm --prefix frontend run build
npm --prefix frontend test
(cd frontend && npx playwright install --only-shell chromium)
scratch=$(mktemp -d)
export WORKFORCE_AI_DB="$scratch/workforce.sqlite" WPA_CHAT_PROVIDER=disabled
export OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1
python -m examples.verify_local_acceptance --use-built-assets
python -m pytest -q
npm --prefix frontend run test:e2e
python -m uvicorn backend.main:app --host 127.0.0.1 --port 8000
```

Install Chromium system libraries through the applicable Linux package manager when needed. The browser suite uses ports 15173 and 18000. Open [Workforce AI on localhost](http://127.0.0.1:8000) after starting the production app.

### Windows PowerShell

```powershell
py -3.12 -m venv .venv
$env:PATH = "$PWD\.venv\Scripts;$env:PATH"
python -m pip install -r requirements.txt -r backend/requirements.txt pytest
python -m pip check
npm.cmd --prefix frontend ci
npm.cmd --prefix frontend run build
npm.cmd --prefix frontend test
Push-Location frontend
npx.cmd playwright install --only-shell chromium
Pop-Location
$scratch = Join-Path ([System.IO.Path]::GetTempPath()) ([guid]::NewGuid().ToString())
New-Item -ItemType Directory -Path $scratch
$env:WORKFORCE_AI_DB = Join-Path $scratch workforce.sqlite
$env:WPA_CHAT_PROVIDER = 'disabled'
$env:OMP_NUM_THREADS = '1'
$env:OPENBLAS_NUM_THREADS = '1'
python -m examples.verify_local_acceptance --use-built-assets
python -m pytest -q
npm.cmd --prefix frontend run test:e2e
python -m uvicorn backend.main:app --host 127.0.0.1 --port 8000
```

For an already installed local Ollama model, start Ollama on loopback with cloud access disabled, choose the locally installed tag, and set `WPA_CHAT_PROVIDER=ollama`, `WPA_CHAT_BASE_URL=http://127.0.0.1:11434/v1`, `WPA_CHAT_MODEL=qwen2.5:1.5b` and `WPA_CHAT_OLLAMA_ROUTING=structured` before starting the application. The model proposes routing. The server checks actions and computes figures. Set the provider to `disabled` for reproducible no-model acceptance. [Provider configuration](../../backend/chat/providers.py) · [Prior team acceptance](../autonomous-operations-assistant/publication.md)

## Team acceptance assignments

- Nivedita runs the exact bakery Christmas, Maria and John weekend, and April “Last week” prompts on a clean Linux clone. The first two may request clarification or approved scope and provide no run. The last refers to April 20–26 with an April 26 cutoff. Reopen the upload and approved input after restart. Retain the independent run counts and OS fingerprint.
- Cole runs clean Windows installation, named roster, workbook and restart. Verify exact protected assignment identity, coverage, paid minutes and wage cents before comparing schedules that may tie. Test incomplete spreadsheet mapping and an approved input change. Record install errors and command output.
- A second team member runs the budget trace and repair demo on a fresh macOS copy and signs off on user-visible clarity. Verify the minimum budget, no artifact on failure, workbook summary, and that released and retained shifts reconcile. A manual browser walkthrough and the automated logs are distinct evidence.
- Every tester records archive digest or audited commit, OS and architecture, Python, Node, Playwright/Chromium versions, failures, recoveries and reruns. Keep uploaded data and access tokens local. This sprint produced macOS acceptance only.

## One continuous synthetic studio demonstration

Use the repository's synthetic one-site gym training fixture supplied by the adaptive and autonomous browser tests. The [verified replay](../../examples/edelman_research_demo.py) runs the numbered core flow in one workspace, using the funded anonymous plan as the source of the named schedule. Configure known opening periods and role coverage. Capture the ready approved planning input and explain that last observed demand, active role minimums and exact paid minutes drive the plan.

1. In chat, state “The hard budget is $314.99 and require full coverage.” Open the review and show the user statement, exact cents and full-coverage requirement. Calculate the infeasible proposal. The same browser fixture establishes a $315.00 minimum. The focused integration regression uses a distinct seven-day, two-site fixture with $4,000 and $4,451. Never mix the fixtures or their measurements.
2. Review a feasible $315.00 wage cap and calculate. Open the resulting workbook and point to wages, interval coverage and source evidence. Re-enter a traceable statement if the demonstration needs the revised amount in the chat-linked trace.
3. Save a named schedule from the selected approved source, protect exact assignments and show the plan's status. Review an availability absence against that named schedule. Request an exact protected shift release only where needed and review its declared cancellation-pay obligation.
4. Switch between minimum disruption and lowest wage. The same workspace rejects $331.24 and returns $331.25 with full coverage for both objectives, including $11.25 cancellation pay. Both proposals preserve six of seven assignments and retain the unrelated protected assignment. The original remains approved during comparison.
5. Close with the separate 60-employee stress case showing the price of stability. Both plans had full coverage under the same cap and the 330-to-two edit improvement carried higher modeled wages. Keep time-savings and adoption off the results slide until measured.

The validated browser workflow changes one person's availability. Use the recorded independently constructed multi-absence experiments to discuss larger shocks. A single natural-language command applying multiple employee changes atomically remains an open workflow. The demo should use a clean synthetic workspace and live app screens. [Browser fixture](../../frontend/e2e/adaptive-fixture.ts) · [Protected repair workflow](../../frontend/e2e/autonomous.spec.ts)

```sh
python -m examples.edelman_research_demo --out outputs/studio-demo.json
```
