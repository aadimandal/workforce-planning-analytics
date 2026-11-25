# Installation, validation and local release

## Reproducible local setup

The app requires Python 3.12 and Node.js 24 for the pinned acceptance path. Use a fresh extraction and virtual environment. The React frontend is built to `frontend/dist` and served by FastAPI. The built-in planner has no model dependency. The exact local test commands also run without a provider. For teammates using PowerShell, use `.\.venv\Scripts\Activate.ps1` and set environment variables with `$env:NAME = 'value'`. On macOS or Linux, activate with `source .venv/bin/activate` and use `export`. Use an isolated SQLite path under a temporary directory.

```sh
python -m venv .venv
python -m pip install -r requirements.txt -r backend/requirements.txt pytest httpx
npm --prefix frontend ci
npm --prefix frontend run build
python -m pip check
export WPA_CHAT_PROVIDER=disabled WPA_GEMINI_ENABLED=0
python -m examples.verify_local_acceptance --use-built-assets
python -m examples.edelman_grand_workflow --out /tmp/edelman-flagship.json
python -m pytest -q
npm --prefix frontend test
npm --prefix frontend exec -- playwright install chromium
npm --prefix frontend run test:e2e
```

The acceptance script starts a built application and checks recovery after restarting it. On Windows, pass the workflow output path as an absolute path in the user's temp directory. For Linux, Chromium may require managed OS libraries. A paid or hosted runner is unnecessary. Use existing local dependency caches where available. For the two-stage and restricted solver experiments, use the optional isolated OR-Tools environment as specified by their protocols. The source archive omits Python wheels, Node packages, browsers and models.

## Research reproduction

| Evidence | Local command from the repository root |
| --- | --- |
| Same-optimizer and flagship | `python -m examples.edelman_grand_workflow --out /tmp/edelman-flagship.json` |
| Exact cost–disruption frontier | `python -m examples.edelman_local_frontier --out /tmp/edelman-oracle` |
| One-role scale replay | `python -m examples.edelman_grand_scale --out /tmp/edelman-scale.json` |
| Queue replay | `python -m examples.benchmark_queue_service --out /tmp/edelman-queue.json` |
| Historical local models | Use a local Ollama instance, cloud disabled, and the model's existing tag with `python -m examples.edelman_local_benchmark --mode held --url http://127.0.0.1:11672 --model qwen2.5:1.5b --output /tmp/edelman-local.json`. Repeat with `--mode application` for real route verification. |
| Learned language, BM25 and oracle interventions | [Protocol commands](ai-protocol.md) |
| Robust and multiday disruption | [Two-stage replay](robust-protocol.md) and [disruption protocol](disruption-protocol.md) |
| External data and forecasting | [Chronological source and software instructions](../edelman-research-and-impact/external-forecast-protocol.md) |
| Exact INRC-II flow | [Restricted source and replay](../edelman-research-and-impact/inrc2-flow-followup-protocol.md) |

The comparison host was a local macOS arm64 developer machine with cached Python 3.12, Node 24, Chromium and the three Ollama weights. The built-product browser run came from an isolated archive extraction and clean offline npm installation. Model tests used loopback and the Ollama daemon explicitly reported cloud disabled. Gemini was disabled. Browser tests mocking the external model settings used synthetic response handlers. Linux and Windows have reproduction instructions. A person on each platform still needs to run the acceptance steps and record system versions, elapsed time, first failure and a sanitized log. This turn used no GitHub-hosted execution and incurred $0 in additional service, infrastructure and model charges.

## Security, privacy and acceptance limits

The local app stores digests of bearer-cookie session tokens and applies workspace access checks. Request and approval fingerprints bind proposals to the same owner, exact current source or availability, and immutable approvals. The combined review test exercises an unrelated session, duplicate identity, wrong version and retry. Exporting reviewed data may contain roster details; share only sanitized artifacts. Tests use fictional employees and historical public demand. The chat result displays server-generated facts and worksheet numbers.

A local SQLite file, exported workbooks and operational chat are sensitive if actual business data are loaded. Disk encryption, replication, protected backups, formally managed authentication, role-based separation, auditing and access revocation require a deployment decision. The local checks do not constitute a penetration test, encryption audit, compliance claim or authorization to expose the service. No private company records were accessed for this checkpoint.

One compatibility issue appeared in the first full pass: unsupported typed wage clauses lost the standard non-ready intent diagnostic. The guard remained active. A focused regression restored the diagnostic. A separate source review found that a recognized additive rest requirement could leave its prior wage-only review active. The revised code invalidates that review and preserves a review when the user asks an independent question about the same policy. Workbook trace columns retained their legacy leading field and value while adding typed provenance. Full software receipts are stored locally beneath `outputs/local-evidence/edelman-grand-challenge/logs/`.

## Portable acceptance references

| Frozen check | Expected invariant |
| --- | --- |
| North training fixture | 588 demand units, 101 paid hours and $2,014 modeled wages |
| Coffee all sites | 297 demand units, 165 paid hours and $3,354 modeled wages |
| Restaurant queue replay | $165 and $255 wage alternatives, with 300 and 60 seconds conditional on service start |
| Existing hard wage floor | $4,451 exact full-coverage minimum |
| Original protected wage | $36.50 remains payable after the configuration changes the worker's rate |
| Existing single-absence repair | $331.24 infeasible, $331.25 feasible, including $11.25 cancellation pay |
| New two-absence scenario | One new availability version, $354.99 infeasible, $355.00 feasible, $20.00 cancellation pay and one unaffected protected assignment |

On alternate operating systems, compare scope, coverage, payments and status before comparing the literal assignments. Independent exact objectives can tie with different feasible schedules. If the frontend assets are missing, build before restarting FastAPI. If Playwright cannot find Chromium, verify browser installation and the configured cache. If a TCP port is already occupied, stop only the user's own old test server or choose an isolated port. Keep the SQLite path writable and use IANA timezone data. If the local model is absent, use built-in rules and run the same numerical checks. Model installation remains optional and would need separate authorization before any additional large download.

## Fresh validation receipts

The validation target was product commit `40fb3e2` on `feat/edelman-grand-challenge`. The report and research runners were added in the handoff commit. Its base was local checkpoint `73d7248`; the two named later language branches were absent in the inspected local and origin refs. No teammate branch was changed.

| Gate | Observed result | Receipt under `outputs/local-evidence/edelman-grand-challenge/` |
| --- | --- | --- |
| Final Python suite | 901 passed and 25 subtests passed in 138.21 seconds | `logs/python-release.log`, `logs/python-release.xml` |
| Node unit suite | 22 passed | `logs/javascript.log` |
| Development Chromium | 25 passed, zero unexpected/flaky/skipped | `logs/browser-release-dev.json` |
| Built-app Chromium | 9 passed, zero unexpected/flaky/skipped | `logs/browser-release-built.json` |
| Clean npm installation and Vite production build | 73 packages installed from cache, TypeScript and Vite completed | `logs/npm-release.log`, `logs/build-release.log` |
| Independent browser-source extraction and real restart | Built site, SQLite creation, historical fallback and byte-identical recovered workbook, plus 44 focused tests passed | `logs/clean-restart-acceptance.log` |
| Synthetic same-optimizer and two-absence repair | Repeated end-to-end with byte-identical numerical JSON before and after the final safety fix | `flagship-release.json` |
| Math and research | 119 frontier points, 30 external restricted matched optima, 144 staged and 108 multiday synthetic shocks | `mathematical-oracles/`, `inrc2-current.json`, `robust/`, `disruption/` |

Python emitted existing Pandas and Starlette deprecations, and the chronological forecast and browser checks logged Holt–Winters warnings. These were retained. The tests did not weaken reference thresholds or replace a solver result with a fixed response.

The local release artifact is `workforce-ai-edelman-grand-challenge-source.zip`. The package manifest verifies member paths, ZIP checksums and byte identity with the final Git commit. Known source-only regex candidates in an inherited fixture concern an invalid local test URL and a synthetic import sentinel. The audit records marker paths and categories. Source-package digests and the separate evidence archive are in the ignored evidence directory.
