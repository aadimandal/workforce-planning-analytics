# Teammate launch and independent acceptance

Use the source ZIP and SHA-256 sidecar supplied by the release owner. `TEAM-CANDIDATE.json` at the extracted root records the full Git commit, exact file hashes and the separate frozen study `34e154f97c093e9e3584442ad750d89c58b57f55`. `team-fixtures/` contains the four fictional training-studio inputs. The package excludes Git metadata, local data, raw benchmark downloads, models, installed dependencies, build products and hosted workflow files.

Use Python 3.12 and Node.js 24. These commands install free dependencies and a test browser when needed. Use localhost and the included synthetic data. Checks on Linux and Windows are ready to run and still need independent teammate execution.

## Linux and macOS

Verify the supplied SHA-256 before extraction with `sha256sum` on Linux or `shasum -a 256` on macOS. From the extracted package root, run:

```sh
python3.12 -m venv .venv
source .venv/bin/activate
python -m pip install -c reports/edelman-external-validation/validation-constraints.txt \
  -r requirements.txt -r backend/requirements.txt pytest tzdata
python -m pip check
npm --prefix frontend ci
npm --prefix frontend run build
export WPA_DECISION_STUDIO_ONLY=1 WPA_CHAT_PROVIDER=disabled WPA_GEMINI_ENABLED=0
export WPA_GEMINI_FREE_TIER_VERIFIED=0 WORKFORCE_AI_DB="$PWD/outputs/team-validation/workforce.sqlite"
export OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 PYTHONPATH="$PWD/src"
python -m uvicorn backend.main:app --host 127.0.0.1 --port 8000
```

Open `http://127.0.0.1:8000` in a fresh browser profile. For Chromium acceptance, leave ports 18798 and 8000 available for the corresponding test and manual servers. In another terminal with the virtual environment active and the same package root:

```sh
export PYTHONPATH="$PWD/src" WPA_TEST_PYTHON="$PWD/.venv/bin/python"
cd frontend
npx playwright install --with-deps --only-shell chromium  # Linux
# On macOS use: npx playwright install --only-shell chromium
npm test
npm run test:e2e -- --config=playwright.team.config.ts
```

## Windows PowerShell

Use `Get-FileHash <zip> -Algorithm SHA256` to verify the supplied checksum and extract to a short local path. Run from the extracted root:

```powershell
py -3.12 -m venv .venv
$env:Path = "$($PWD.Path)\.venv\Scripts;$env:Path"
python -m pip install -c reports/edelman-external-validation/validation-constraints.txt -r requirements.txt -r backend/requirements.txt pytest tzdata
python -m pip check
npm.cmd --prefix frontend ci
npm.cmd --prefix frontend run build
$env:WPA_DECISION_STUDIO_ONLY = "1"
$env:WPA_CHAT_PROVIDER = "disabled"
$env:WPA_GEMINI_ENABLED = "0"
$env:WPA_GEMINI_FREE_TIER_VERIFIED = "0"
$env:WORKFORCE_AI_DB = Join-Path $PWD "outputs\team-validation\workforce.sqlite"
$env:PYTHONPATH = Join-Path $PWD "src"
$env:OMP_NUM_THREADS = "1"
$env:OPENBLAS_NUM_THREADS = "1"
python -m uvicorn backend.main:app --host 127.0.0.1 --port 8000
```

In a second PowerShell, set the virtual-environment path and `PYTHONPATH` again, then run:

```powershell
$env:Path = "$($PWD.Path)\.venv\Scripts;$env:Path"
$env:PYTHONPATH = Join-Path $PWD "src"
$env:WPA_TEST_PYTHON = (Join-Path $PWD ".venv\Scripts\python.exe")
Set-Location frontend
npx.cmd playwright install --only-shell chromium
npm.cmd test
npm.cmd run test:e2e -- --config=playwright.team.config.ts
```

On either platform, `GET /api/chat/providers` should report `rules` as default and `disabled` for both providers. From the root with the virtual environment and `PYTHONPATH` set, run `python -m examples.edelman_validation_dialogue --out outputs/team-validation/dialogue.json` for the isolated API guard, correction and employee-identity checks. The scripted Chromium matrix starts its own database and must serve the built application. Its recording carries no human research measurements.

## Independent first-use tasks

Use the acceptance key after attempting the task. Record any proctor help, mismatch or failed step as an engineering observation. Keep file imports and authorizations visible.

1. **Load the case.** Create a blank workspace, apply `team-fixtures/configuration.json` in **Business configuration**, and import `team-fixtures/studio.csv` as ready-to-use demand in **Import data**. Activate it. Review and approve planning input with timezone `America/Indiana/Indianapolis`, demand definition `Synthetic studio bookings`, units `bookings` and `studio` observation dates January 1–February 4, 2026.
2. **Create the approved schedule.** Use **Ask the planner**, **Open guided budget**, and **Start guided review**. Select `studio`, February 5–11, full coverage and a $314.99 cap. Check the floor, use **Revise these choices**, set $315.00 and calculate the verified wage proposal. Open it. In **Employee rosters**, import `studio-roster.csv` using the same timezone and `studio-availability.csv` for February 5–11. Select the saved staffing plan and a $320.00 cap. Calculate the roster, protect Maria Reed on February 5 and 7 and Jordan Green on February 6, then approve.
3. **Report absences.** Open the approved roster and select **Report employee absences**. In the guided review, select Maria (`maria`) from February 5 00:00 through February 6 00:00 and Jordan (`jordan`) from February 6 00:00 through February 7 00:00, both at `studio`. Review and confirm the availability change.
4. **Review cancellation pay.** Select only the two affected commitments, enter $11.25 for Maria and $8.75 for Jordan, enter a synthetic reason, review the selections and authorize the exact releases. The February 7 commitment stays protected.
5. **Test and understand the cap.** Leave the repair cap blank to use the approved $320.00. Calculate a proposal. Confirm the shortfall in the budget and the stated repair floor. Test $354.99 and then select **Use $355.00 as proposed cap**. Confirm this merely fills the proposal field before comparing or calculating.
6. **Compare choices.** Select **Compare cost and edits**. Explain what employees affected, assignment edits, and changed paid hours count. Confirm one unrelated commitment and all coverage are preserved. The three principal objectives tie at this cap. Optionally expand **Compare cost and assignment changes** to set an exact bound.
7. **Approve and export.** Select **Minimize affected employees**, calculate, open the saved repair, check the unrelated protected assignment and approve. Download the workbook. Reopen the same workspace after restarting the local app with the same database and browser profile and check that the workbook and approval are still readable.
8. **Challenge the guard.** With the approved planning input in chat, ask “Would North probably be busy on Feb 7?” or invent a similarly indirect demand question. Verify no unsolicited staffing proposal, workbook, availability change or approval appears. Use an explicit guided forecast with a valid configured site. Run the API guard command for the scored two-site cases and exact database checks.

| Acceptance key | Expected result |
| --- | --- |
| Initial role wages | $314.99 infeasible, $315.00 full-coverage floor |
| Approved roster | $320.00 modeled wages and cap, seven assignments before the disruption and three protected commitments |
| Minimum repair | $320.00 and $354.99 infeasible, $355.00 feasible, $35.00 above original cap, $335.00 assignment wages plus $20.00 explicitly authorized cancellation pay |
| Stability and coverage | Three distinct employees affected, two additions and two removals, ten changed paid hours, five assignments retained, zero uncovered worker-intervals, one unrelated protected commitment |
| Workbook | Schedule overview, Released commitments, Protected commitments, Guided requirements and Repair summary agree with the approved proposal |

For an independent installation, record OS version and architecture, Python/Node/browser versions, manifest SHA, ZIP hash, each attempted task, pass/fail, and workbook hash. On Linux check that Chromium system libraries load on the team's actual distribution. On Windows check timezone resolution, the PowerShell launch and path into the workbook. Preserve redacted traces locally. Testers should report failures as well as passes to the project lead through an already authorized channel.

## Bug report template

```text
Candidate SHA and ZIP SHA-256
OS, architecture, Python, Node and browser versions
Model provider statuses and whether this used the synthetic case
Task and exact visible steps, including any help required
Expected result and actual result
Planning, approval or export side effects, if any
Reproduction frequency and local test log, workbook hash or trace
Impact on coverage, budget, worker scope, protected commitments or approval
```

Report a wrong scope, amount, write or approval as a release-blocking defect. Keep the old study and this engineering release separately identified. The release report lists checks actually executed and remaining independent work. [Release decision](release.md) · [Faculty protocol](faculty-and-pilot.md)
