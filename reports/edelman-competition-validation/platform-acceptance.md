# Independent platform acceptance packet

The source archive is a frozen competition candidate plus its research tools and synthetic data. Keep separate extracted copies for Linux and Windows. Use Python 3.12, Node.js 24 and the package-lock Playwright Chromium version. The macOS reference used Python 3.12.14, Node 24.11.1, FastAPI 0.165.0, Pydantic 2.14.4, SciPy 1.18.1, pandas 3.1.1 and Playwright 1.65.1. Treat these as measured versions. Use the source dependencies and preserve a resolved version list in the tester's receipt. Network downloads, if necessary for documented free packages and Chromium, are separate from the local offline run. This sprint used pre-existing caches.

## macOS or Linux

```sh
python3.12 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt -r backend/requirements.txt pytest tzdata
python -m pip check
npm --prefix frontend ci
npm --prefix frontend run build
export WPA_CHAT_PROVIDER=disabled WPA_GEMINI_ENABLED=0 OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1
python -m examples.verify_local_acceptance --use-built-assets
python -m examples.edelman_grand_workflow --out studio-receipt.json
npm --prefix frontend exec -- playwright install chromium
npm --prefix frontend run test:e2e
```

## Windows PowerShell

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt -r backend/requirements.txt pytest tzdata
python -m pip check
npm --prefix frontend ci
npm --prefix frontend run build
$env:WPA_CHAT_PROVIDER = 'disabled'
$env:WPA_GEMINI_ENABLED = '0'
$env:OMP_NUM_THREADS = '1'
$env:OPENBLAS_NUM_THREADS = '1'
python -m examples.verify_local_acceptance --use-built-assets
python -m examples.edelman_grand_workflow --out studio-receipt.json
npm --prefix frontend exec -- playwright install chromium
npm --prefix frontend run test:e2e
```

Start the built local UI with `python -m uvicorn backend.main:app --host 127.0.0.1 --port 8000` and follow the [first-use studio workflow](flagship.md) in a fresh browser profile. Use a separate writable SQLite path via `WORKFORCE_AI_DB`. To test optional local routing, start a previously installed Ollama model on loopback with `OLLAMA_NO_CLOUD=1` and select it in **Settings → Assistant model**. Verify the rules-only fallback separately. No added model download is needed.

### Frozen checks

- Keep model scope, objective, units and feasibility identical. Equal-cost tied worker assignments may legitimately differ. Verify covered intervals, exact modeled pay and protected assignment identity.
- North synthetic training yields 588 units, 101 paid hours and $2,014. Coffee yields 297 units, 165 hours and $3,354. The named single-absence reference is $331.24 infeasible, $331.25 feasible with $11.25 cancellation. Preserve the $4,451 strict role-cap minimum, the $36.50 original protected wage and the new $355/20 studio repair. [Reference regression table](../edelman-grand-challenge/validation.md#portable-acceptance-references)
- Keep Nivedita's three cases verbatim. “I run a bakery, plan staff for Christmas week” must retain the bakery context and indicate the requested window is unavailable for the fixture. “Schedule Maria and John only on weekends” must refer to named employee scheduling and return no fabricated schedule. “Last week” must resolve the frozen sample to April 20–26, 2026, across all locations, with no schedule attachment. Run `npm --prefix frontend run test:e2e -- e2e/workforce.spec.ts` to verify the existing test.

### Troubleshooting

If PowerShell restricts activation, invoke `.\.venv\Scripts\python.exe` directly. If `ZoneInfo` cannot find `America/Indiana/Indianapolis`, install the documented `tzdata` package in the environment. Check the browser cache or Linux shared system packages if Chromium cannot start. For occupied ports, stop only the matching test server or use isolated ports. For missing assets, rebuild before launching the backend. Keep paths with spaces quoted and confirm the database directory is writable. For differences in numerical output preserve tool versions and sanitized evidence before retrying. A blocked host still submits a receipt.

### Reviewer receipt

| Field | Reviewer entry |
| --- | --- |
| Candidate ZIP SHA-256 and release commit | |
| Tester ID, OS/build, architecture, Python, Node, SQLite, browsers | |
| Rules-only setup, production build, restart and browser checks | |
| First-use studio steps, Nivedita cases and numeric checks | |
| Expected/actual result, first differing action, status/error, sanitized log or screenshot | |
| Reproduction frequency, workaround and minimal synthetic inputs | |
| Final disposition and date | |

Use **pass**, **fail**, **blocked** or **not run** for every item. Remove credentials, local identifiers and real workforce input from receipts before sharing. Independent Linux and Windows executions are pending.
