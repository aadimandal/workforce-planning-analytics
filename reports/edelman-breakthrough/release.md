# Local source handoff and validation

Use the separately versioned product checkpoint **4ddb56bc4328b5027f97f20f738b071b2100d31c** and the complete Breakthrough source archive for engineering review. The published competition candidate remains **34e154f97c093e9e3584442ad750d89c58b57f55**. All frozen study and protocol checks are anchored to that published commit. Apply the source fingerprint from that commit whenever the frozen comparative study runs.

## Running the local package

Use Python 3.12, Node.js 24 and the locked npm dependencies. From a new checkout or extraction, use an isolated environment and a private writable SQLite path.

```sh
python3.12 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt -r backend/requirements.txt pytest tzdata
npm --prefix frontend ci
npm --prefix frontend run build
mkdir -p outputs/local
export WORKFORCE_AI_DB="$PWD/outputs/local/review.sqlite"
export WPA_CHAT_PROVIDER=disabled WPA_GEMINI_ENABLED=0 WPA_GEMINI_FREE_TIER_VERIFIED=0
python -m uvicorn backend.main:app --host 127.0.0.1 --port 8000
```

On PowerShell use `py -3.12 -m venv .venv` and `.\.venv\Scripts\Activate.ps1`, or invoke `.\.venv\Scripts\python.exe` directly. Use `npm.cmd` where PowerShell blocks scripts. Set environment variables with `$env:NAME = "value"` and use a local absolute path for the database. These are supplied instructions. Independent Windows and Linux runs are pending.

Open the app at [loopback port 8000](http://127.0.0.1:8000). Generate the demonstration inputs from fictional data in a second terminal with the same environment.

```sh
python -m examples.edelman_grand_workflow --fixtures --out outputs/local/demo
python -m examples.edelman_grand_workflow --out outputs/local/flagship-receipt.json
python -m examples.verify_local_acceptance --use-built-assets
python -m pytest -q
npm --prefix frontend test
npm --prefix frontend exec -- playwright install --only-shell chromium
npm --prefix frontend run test:e2e
```

The rules-only mode covers the bounded verified forecast and structured optimization. For optional already-installed models, run Ollama locally with `OLLAMA_NO_CLOUD=1`, a loopback `OLLAMA_HOST`, and select an installed model under **Settings → Assistant model**. Keep Gemini disabled. Follow the [prior local-model instructions](../edelman-local-intelligence/local-models.md) when onboarding a separate machine. Clear test ports 15173 and 18000, verify the browser lockfile version, and install operating-system Playwright dependencies where needed. If a test fails, report the exact commit, OS, Python/Node/Chromium versions, first failing action, synthetic reproducer, expected/actual values, and whether it repeats. Keep private workspaces, logs and workbooks out of shared issue attachments.

## Blank-workspace flagship

Follow the [actual browser walkthrough](../edelman-competition-validation/flagship.md). The engineering run used the product paths from workspace creation to file import, approved demand, a wage review, infeasibility, roster approval, two absences, exact release with cancellation pay, cost and edit comparison, final repair approval and Excel export. The role-level full-coverage floor is $315.00. The named original is $320.00. The repaired full-coverage floor is $355.00 including $20.00 cancellation pay. At $354.99 the exact repair cannot meet all requirements. The feasible repair makes four assignment additions/removals and carries the third protected commitment forward. The new cockpit shows remaining cap, affected-employee count, wage difference, protections and independently verified results. Wage and roster workbooks include verification receipts.

Run the independent forecast clarification browser case separately before the main walkthrough. It opens from a blank conversation, retains the date and role while asking for site, and shows the verified requirements with no schedule attachment. The script uses real API behavior. The study and the demo use synthetic inputs.

## Regression and reproducibility receipts

All generated receipts belong under `outputs/local-evidence/edelman-breakthrough/`. The source package contains tracked source only.

| Check | Fresh receipt |
| --- | --- |
| Application and experimental Python suite | `full-python-checkpoint.log`. Separate first full run in `full-python.log` |
| Offline JavaScript install, 22 Node tests, built frontend | `npm-offline.log`, `javascript.log`, `build-checkpoint.log` |
| Development Chromium 34 flows and built-app Chromium 12 flows | `dev-browser.log`, `built-browser.log` |
| Built production restart and restored workbook | `restart-checkpoint.log` |
| Frozen study, 12 method-by-variant-by-family cells | `frozen-study-matrix.json` and `frozen-study-matrix.log` with replay file |
| Original artifact failures and current five-arm comparison | `reproduced-original-32.json`, `dialogue-comparison-checkpoint.json` |
| Separate independent forecast challenge and previous product comparator | `independent-dated-checkpoint.json`, `independent-dated-prior.json`, and frozen `independent-dated-cases.sha256` |
| Adversarial production and corrupt solver rows | `independent-adversarial-final.json`, `external/verifier-adversarial-final.json`, `external/legacy-route-challenge-recheck.json` |
| Flagship numeric receipt, 119 frontier points, roster scale | `flagship.json`, `frontier-regression.json`, `scale.json` |
| Adaptive repair, robust/VOI and exact independent proofs | `operations/` and its protocol checksums |
| External mathematics, forecasts, service and sources | `external/`, [methodology](external.md) |
| Local inference | `gemma-status.json`, `gemma-local-tcp.log`, and native receipts in `dialogue-c.json` |

The flagship numerical receipt matches the frozen JSON byte for byte. The prior 80-worker production cap remains enforced in both parser and typed inputs. The fresh scale replay proved optimal on its specific 240-worker research fixture. A 320-worker full run exceeded the candidate limit. Its independently bounded neighborhood reduced the model to 1,060 candidates and matched its 16-edit lower bound, $3,652.26 exact wages and zero shortage in about 170 ms. It used 216 independently justified locks and about 163 MB peak process memory. This is one bounded research scenario. The application does not grant general 320-worker support. See [historical scale protocol](../edelman-competition-validation/scalability.md).

The source handoff is an engineering package. The separate independent wording and clarification thresholds failed. Broader absence, finance and cross-domain language, operating layouts, real-business impact, external user comprehension and current-cycle eligibility remain acceptance work. Use the frozen competition checkpoint for independent testing and do not replace its study without a separately reviewed protocol.
