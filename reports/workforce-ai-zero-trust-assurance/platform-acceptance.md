# Independent Windows and Linux acceptance packet

Prepared for Nivedita and the other human teammates. **Independent Windows and Linux acceptance is pending.** These are executable instructions and expected outcomes, not a report of tests run on those platforms. Use only fictional fixtures and disposable databases. Do not point the application or recovery commands at the owner's ordinary database, change OS security settings or supply partner records during this exercise.

Record the received ZIP SHA-256 against the owner's separately trusted checksum and the full commit in `TEAM-CANDIDATE.json`. Extract into a new private directory. A matching checksum establishes correspondence to that reference, not the software's trustworthiness by itself. All commands below start from the extracted package root unless stated otherwise.

## Cold toolchain and application installation

Use Python 3.12, the official **Node 24.22.3** distribution for the actual OS/architecture, **pip 26.3** and the separately verified **npm 12.2.3**. Do not use an old CP-SAT `PYTHONPATH` or an unrelated global environment. The production constraints pin 65 packages. Optional research/framework constraints are a different environment and are not needed for protected-pilot acceptance.

Download Node from [the exact official release directory](https://nodejs.org/dist/v24.22.3/), verify the selected archive against that release's `SHASUMS256.txt`, and unpack it into a new private tool directory. Select `linux-x64`/`win-x64` only on x64 machines; use the separately verified matching archive on another architecture. The published macOS arm64 hash does not verify a Windows or Linux archive. Record whether detached-signature verification was actually performed. The prior engineering run did not perform Node GPG signature verification.

Node's bundled npm is **not** the supported installer for this packet. Obtain `https://registry.npmjs.org/npm/-/npm-12.2.3.tgz` and require SHA-256:

```text
fa0711dd513fa1386bbad3962a292cb813461cb57dedf07d6eb7efe76dffe897
```

Unpack that verified archive into a private `npm12` directory and use its `package/bin/npm-cli.js` explicitly below. This avoids silently invoking the vulnerable bundled installer. The current npm still has two documented moderate vendor advisories. Limit its use to this fixed, audited checkout's lockfile/build/test commands, before private data is present. No arbitrary patterns, `npm exec`, additional packages, publishing or user uploads belong in that installer flow. The built application runs through Python/FastAPI and does not need a Node server. [Dependency findings and six inventories](dependencies.md)

The verified pip wheel is [pip 26.3](https://files.pythonhosted.org/packages/07/25/ee8c38ae72d66b844ce8eb9711ba905dba21ca1a8a0c960057c41cd23337/pip-26.3-py3-none-any.whl), SHA-256:

```text
f3b60b20ffaadd4415ed7957212a38ac63fa4c5fa375bd0f4a797777940fad13
```

Verify that wheel before allowing the old bootstrap installer to install it offline. Do not use an unchecked wheel, bypass TLS validation or disable agent/OS security restrictions. An unavailable installer or platform wheel is an installation failure to record, not a passed gate.

### Linux x64 example

With Python 3.12, `curl`, `tar` and the checksum utility available on the authorized test device, run this Bash sequence:

```sh
set -euo pipefail
python3.12 -m venv .venv
source .venv/bin/activate
pilot_tools="$(mktemp -d)"
curl --fail --location --proto '=https' https://nodejs.org/dist/v24.22.3/SHASUMS256.txt -o "$pilot_tools/SHASUMS256.txt"
curl --fail --location --proto '=https' https://nodejs.org/dist/v24.22.3/node-v24.22.3-linux-x64.tar.xz -o "$pilot_tools/node-v24.22.3-linux-x64.tar.xz"
(cd "$pilot_tools" && sha256sum --check --ignore-missing SHASUMS256.txt)
tar -xJf "$pilot_tools/node-v24.22.3-linux-x64.tar.xz" -C "$pilot_tools"
export PATH="$pilot_tools/node-v24.22.3-linux-x64/bin:$PATH"
curl --fail --location --proto '=https' https://registry.npmjs.org/npm/-/npm-12.2.3.tgz -o "$pilot_tools/npm.tgz"
printf '%s  %s\n' fa0711dd513fa1386bbad3962a292cb813461cb57dedf07d6eb7efe76dffe897 "$pilot_tools/npm.tgz" | sha256sum --check
mkdir "$pilot_tools/npm12"
tar -xzf "$pilot_tools/npm.tgz" -C "$pilot_tools/npm12"
export WORKFORCE_NPM_CLI="$pilot_tools/npm12/package/bin/npm-cli.js"
curl --fail --location --proto '=https' https://files.pythonhosted.org/packages/07/25/ee8c38ae72d66b844ce8eb9711ba905dba21ca1a8a0c960057c41cd23337/pip-26.3-py3-none-any.whl -o "$pilot_tools/pip-26.3-py3-none-any.whl"
printf '%s  %s\n' f3b60b20ffaadd4415ed7957212a38ac63fa4c5fa375bd0f4a797777940fad13 "$pilot_tools/pip-26.3-py3-none-any.whl" | sha256sum --check
python -m pip install --no-index --no-deps --no-cache-dir --upgrade "$pilot_tools/pip-26.3-py3-none-any.whl"
python -m pip install --only-binary=:all: -r reports/workforce-ai-zero-trust-assurance/production-constraints.txt
python -m pip check
test "$(node --version)" = "v24.22.3"
test "$(node "$WORKFORCE_NPM_CLI" --version)" = "12.2.3"
python -m pip --version
node "$WORKFORCE_NPM_CLI" --prefix frontend ci --ignore-scripts
node "$WORKFORCE_NPM_CLI" --prefix frontend run build
```

Stop on any failed checksum or command. These example lines target Linux x64, not every Linux architecture. They change only the process PATH and new test directories. Record the actual downloaded Node hash, architecture, interpreter path and installed distributions. No model download or paid service is needed.

### Windows x64 PowerShell example

Create a new environment and prepend its interpreter directory for this process. This avoids changing PowerShell's execution policy just to activate a script. Install the independently checksum-verified Node 24.22.3 `win-x64` ZIP in a new private tool folder and prepend that extracted directory to this process PATH. Record the archive's actual matching official checksum; do not use the macOS hash.

```powershell
$ErrorActionPreference = "Stop"
py -3.12 -m venv .venv
if ($LASTEXITCODE -ne 0) { throw "Virtual environment creation failed" }
$env:PATH = (Join-Path $PWD ".venv\Scripts") + ";" + $env:PATH
$pilotTools = Join-Path $env:TEMP ("workforce-platform-" + [Guid]::NewGuid().ToString("N"))
New-Item -ItemType Directory -Path $pilotTools | Out-Null
Invoke-WebRequest https://nodejs.org/dist/v24.22.3/SHASUMS256.txt -OutFile (Join-Path $pilotTools "SHASUMS256.txt")
Invoke-WebRequest https://nodejs.org/dist/v24.22.3/node-v24.22.3-win-x64.zip -OutFile (Join-Path $pilotTools "node-v24.22.3-win-x64.zip")
$nodeLine = (Select-String -Path (Join-Path $pilotTools "SHASUMS256.txt") -Pattern "^[a-f0-9]{64}\s+node-v24\.22\.3-win-x64\.zip$").Line
if (-not $nodeLine) { throw "Expected official Node checksum was not found" }
$nodeExpected = ($nodeLine -split "\s+")[0]
if ((Get-FileHash (Join-Path $pilotTools "node-v24.22.3-win-x64.zip") -Algorithm SHA256).Hash.ToLowerInvariant() -ne $nodeExpected) { throw "Node checksum mismatch" }
Expand-Archive (Join-Path $pilotTools "node-v24.22.3-win-x64.zip") -DestinationPath $pilotTools
$env:PATH = (Join-Path $pilotTools "node-v24.22.3-win-x64") + ";" + $env:PATH
Invoke-WebRequest https://registry.npmjs.org/npm/-/npm-12.2.3.tgz -OutFile (Join-Path $pilotTools "npm.tgz")
if ((Get-FileHash (Join-Path $pilotTools "npm.tgz") -Algorithm SHA256).Hash.ToLowerInvariant() -ne "fa0711dd513fa1386bbad3962a292cb813461cb57dedf07d6eb7efe76dffe897") { throw "npm checksum mismatch" }
$npmDirectory = Join-Path $pilotTools "npm12"
New-Item -ItemType Directory -Path $npmDirectory | Out-Null
python -c 'import sys,tarfile; archive=tarfile.open(sys.argv[1]); archive.extractall(sys.argv[2],filter="data"); archive.close()' (Join-Path $pilotTools "npm.tgz") $npmDirectory
if ($LASTEXITCODE -ne 0) { throw "Verified npm archive extraction failed" }
$env:WORKFORCE_NPM_CLI = Join-Path $npmDirectory "package\bin\npm-cli.js"
Invoke-WebRequest https://files.pythonhosted.org/packages/07/25/ee8c38ae72d66b844ce8eb9711ba905dba21ca1a8a0c960057c41cd23337/pip-26.3-py3-none-any.whl -OutFile (Join-Path $pilotTools "pip-26.3-py3-none-any.whl")
if ((Get-FileHash (Join-Path $pilotTools "pip-26.3-py3-none-any.whl") -Algorithm SHA256).Hash.ToLowerInvariant() -ne "f3b60b20ffaadd4415ed7957212a38ac63fa4c5fa375bd0f4a797777940fad13") { throw "pip checksum mismatch" }
python -m pip install --no-index --no-deps --no-cache-dir --upgrade (Join-Path $pilotTools "pip-26.3-py3-none-any.whl")
if ($LASTEXITCODE -ne 0) { throw "Verified pip bootstrap failed" }
python -m pip install --only-binary=:all: -r reports/workforce-ai-zero-trust-assurance/production-constraints.txt
if ($LASTEXITCODE -ne 0) { throw "Pinned dependency installation failed" }
python -m pip check
if ($LASTEXITCODE -ne 0) { throw "Dependency consistency failed" }
if ((node --version) -ne "v24.22.3") { throw "Unexpected active Node runtime" }
if ((node $env:WORKFORCE_NPM_CLI --version) -ne "12.2.3") { throw "Unexpected active npm installer" }
python -m pip --version
node $env:WORKFORCE_NPM_CLI --prefix frontend ci --ignore-scripts
if ($LASTEXITCODE -ne 0) { throw "Locked frontend installation failed" }
node $env:WORKFORCE_NPM_CLI --prefix frontend run build
if ($LASTEXITCODE -ne 0) { throw "Production frontend build failed" }
```

Do not continue after a failed command. Verify effective ACLs on the private tool, database, temporary and backup directories. POSIX-style mode values do not establish Windows access control. Keep public installer caches separate from any later private records.

## Fresh source and protected-browser checks

Run source regressions with both protected deployment switches **off**, because those suites deliberately exercise legacy/synthetic application paths. Providers remain disabled. `test_zero_trust_pilot.py` launches its own explicitly restricted disposable profile and checks refusal/no-write behavior.

Linux:

```sh
export PYTHONPATH="$PWD/src" PYTEST_DISABLE_PLUGIN_AUTOLOAD=1
export WPA_BUSINESS_PILOT=0 WPA_DECISION_STUDIO_ONLY=0
export WPA_CHAT_PROVIDER=disabled WPA_GEMINI_ENABLED=0 WPA_GEMINI_FREE_TIER_VERIFIED=0
export OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1
python -m pytest -q tests/test_security_*.py tests/test_release_*.py tests/test_zero_trust_*.py
node "$WORKFORCE_NPM_CLI" --prefix frontend test
node frontend/node_modules/@playwright/test/cli.js install chromium
node "$WORKFORCE_NPM_CLI" --prefix frontend run test:e2e -- --config=playwright.pilot.config.ts --output=../outputs/platform-review/pilot-browser-artifacts
```

PowerShell:

```powershell
$env:PYTHONPATH = Join-Path $PWD "src"
$env:PYTEST_DISABLE_PLUGIN_AUTOLOAD = "1"
$env:WPA_BUSINESS_PILOT = "0"
$env:WPA_DECISION_STUDIO_ONLY = "0"
$env:WPA_CHAT_PROVIDER = "disabled"
$env:WPA_GEMINI_ENABLED = "0"
$env:WPA_GEMINI_FREE_TIER_VERIFIED = "0"
$env:OMP_NUM_THREADS = "1"
$env:OPENBLAS_NUM_THREADS = "1"
$pilotTestFiles = Get-ChildItem tests -File | Where-Object { $_.Name -match '^test_(security|release|zero_trust)_.*\.py$' } | ForEach-Object { $_.FullName }
python -m pytest -q @pilotTestFiles
if ($LASTEXITCODE -ne 0) { throw "Source assurance failed" }
node $env:WORKFORCE_NPM_CLI --prefix frontend test
if ($LASTEXITCODE -ne 0) { throw "Frontend unit checks failed" }
node frontend/node_modules/@playwright/test/cli.js install chromium
if ($LASTEXITCODE -ne 0) { throw "Local test browser installation failed" }
node $env:WORKFORCE_NPM_CLI --prefix frontend run test:e2e -- --config=playwright.pilot.config.ts --output=../outputs/platform-review/pilot-browser-artifacts
if ($LASTEXITCODE -ne 0) { throw "Protected browser acceptance failed" }
```

The dedicated pilot browser configuration must be present in the delivered package and starts its own marked disposable database. If it is absent, record a release-package failure rather than substituting an ordinary application configuration. On Linux, Chromium may need distribution libraries. Provision them only on the authorized test environment using the maintained Playwright instructions; record an unavailable library as an installation failure. Do not silently change the owner's OS settings. Browser installation is separate from application runtime and downloads no AI model. A full source `pytest -q` additionally uses the optional framework environment when those tests are enabled; record skipped optional tests and the actual environment instead of copying historical pass counts.

## Manual local pilot drill

Choose a fresh absolute path outside the ordinary default database. Linux shell:

```sh
export WPA_BUSINESS_PILOT=1 WPA_DECISION_STUDIO_ONLY=1
export WPA_CHAT_PROVIDER=disabled WPA_GEMINI_ENABLED=0 WPA_GEMINI_FREE_TIER_VERIFIED=0
export WORKFORCE_AI_DB="$PWD/outputs/platform-review/pilot.sqlite"
python -m uvicorn backend.main:app --host 127.0.0.1 --port 8000 --no-proxy-headers
```

PowerShell in the configured environment:

```powershell
$env:WPA_BUSINESS_PILOT = "1"
$env:WPA_DECISION_STUDIO_ONLY = "1"
$env:WORKFORCE_AI_DB = Join-Path $PWD "outputs\platform-review\pilot.sqlite"
python -m uvicorn backend.main:app --host 127.0.0.1 --port 8000 --no-proxy-headers
```

Open `http://127.0.0.1:8000` in a private browser profile. Inspect the listener using `ss -ltnp` on Linux or `Get-NetTCPConnection -LocalPort 8000 -State Listen` on Windows. It must be loopback only, with no wildcard or LAN listener. `/api/security/profile` must report the business pilot, local single-user scope and disabled providers. `/api/chat/providers` must show rules with both generative providers disabled. A second attempted startup on an ordinary unmarked synthetic database must refuse it without changing its file hash.

Both protected launch profiles check the active protobuf runtime before persistence imports and refuse an affected or unverifiable version/module location. Use the pinned production interpreter; do not bypass this refusal with an old research path. After creating a marked synthetic pilot database, an attempted restart with `WPA_BUSINESS_PILOT=0` must refuse an unprotected downgrade without changing its hash, even if the competition-only switch is on. The pilot marker is not permission to open that database through a weaker profile. These startup tests belong on disposable copies only.

For API requests that supply `Origin`, the pilot accepts only the exact current scheme and Host. A foreign origin, including a Vite development origin, must be refused. A missing Origin remains allowed for local CLI clients; workspace/session checks still apply and this does not establish human identity. Inspect the response's CSP: its network directive is `connect-src 'self'`, with no development WebSocket exception. The policy also permits inline styles and `data:`/`blob:` images; it is not an all-resources-self-only policy or a host-wide zero-egress guarantee.

Create only a synthetic workspace. The operator-confirmation form should block scoped business operations until all fourteen test conditions and three opaque synthetic reference codes are supplied. Its expiry is a review gate, not automatic deletion. Synthetic automated attestations are test inputs, not evidence of actual partner consent or device encryption. Record real-device security checks separately and never declare them passed merely because the form accepted a checkbox.

Use `team-fixtures/configuration.json`, `studio.csv` and the paired **`studio-pilot-roster.csv` / `studio-pilot-availability.csv`**. The pair uses deterministic `worker-01`/`worker-02`/`worker-03` aliases, with each display name equal to its ID. Do not mix the pilot roster with the original availability file. The original four fictional competition files remain for the ordinary competition profile.

Reproduce the complete reviewed sequence: approve canonical input, establish the $315 initial role floor, approve the named parent under $320, confirm the two affected absences, authorize exact $11.25 and $8.75 releases, reject insufficient repair budgets, then calculate and approve the $355 named repair. Independently read the downloaded workbook and require $20 cancellation pay, zero uncovered intervals, three affected employees, four assignment edits and the unrelated protected shift retained. Check the version 3 source/result binding and explicit verification outcome. Do not accept an incumbent or displayed “success” as a proof of optimality. [Mathematical verification](mathematical-verification.md)

Supported asynchronous jobs expose real cancellation. Require cancellation requested followed by confirmed cancellation and unchanged prior approved artifacts; if publication completed first, the result must remain completed. Synchronous pilot numerical work has a 60-second supervised deadline and pre-commit checks, rather than an interactive cancellation handle. Parent model construction, serialization and OS I/O are not universally preemptible. Record limitations instead of inventing a full-request wall-time guarantee.

After creating the synthetic approved case, stop the manual server. Back up to a new path and keep its receipt in the test owner's trusted custody:

```sh
python -m examples.workforce_backup backup outputs/platform-review/pilot.sqlite outputs/platform-review/backup.sqlite --receipt outputs/platform-review/backup.receipt.json
python -m examples.workforce_backup verify outputs/platform-review/backup.sqlite
python -m examples.workforce_backup restore outputs/platform-review/backup.sqlite outputs/platform-review/restored.sqlite --expected-sha256 OWNER_RECEIPT_SHA256 --receipt outputs/platform-review/restored.receipt.json
```

These commands also work as single PowerShell lines. Replace `OWNER_RECEIPT_SHA256` with `sha256` from the separately retained owner receipt, never solely from the suspicious file or its sender. Reusing a destination or omitting the trusted digest must fail. Keep the original unchanged. Restart the restored copy with its own absolute `WORKFORCE_AI_DB`, existing authorized synthetic browser authority and the pilot switches still on. Reconcile configuration versions, approved head, releases, obligations, verification bindings, artifact inventories and workbook. A restore can intentionally recover data deleted after that backup. [Full recovery and audit procedure](recovery-and-audit.md)

Delete the synthetic workspace and confirm old job, roster, conversation and download links fail while an unrelated workspace remains available. Check the documented retained audit/session metadata, then retire only this disposable database, exports, backups and browser profile when authorized. Logical deletion is not physical erasure. [Privacy inventory and operator duties](privacy-and-partner.md)

## Teammate result template

Fill actual behavior and evidence after execution. Return pass, fail or unverified for each item. A missing control, unavailable OS primitive, skipped test or installation error remains visible.

| Check | Expected behavior | Actual result | Evidence / issue reference |
| --- | --- | --- | --- |
| Candidate identity | Full Git SHA and owner-trusted archive digest match | Pending | |
| Cold tools/dependencies | Python 3.12, pip 26.3, Node 24.22.3, verified npm 12.2.3; pinned production environment; `pip check` passes | Pending | |
| OS and filesystem | OS/version, architecture, filesystem, Python/SQLite/browser versions and effective permissions recorded | Pending | |
| Host/origin and network | Loopback bind; foreign Host/Origin refused; present Origin must exactly match; absent Origin CLI still needs authority; CSP network connections limited to self; finite network observations retained | Pending | |
| Protected startup/database | Safe active protobuf checked before persistence; existing unmarked DB refused read-only; new marked pilot DB works; marked DB refuses unprotected downgrade without mutation | Pending | |
| Scope/attestations | Default-deny APIs, incomplete/expired attestations and wrong workspace references rejected without protected writes | Pending | |
| Data minimization | Extra demand fields, oversized scope and non-pseudonymous roster names refused | Pending | |
| File/parser controls | Unsupported and malformed files rejected; previous valid state retained; child timeout/cleanup observed | Pending | |
| Platform resource controls | Actual Linux CPU/file/address-space behavior or Windows limitations/ACLs recorded | Pending | |
| Mathematical mutations | Invalid wages, coverage, identities, dates, commitments, pay and stale bindings refused | Pending | |
| Cancellation/faults | Supported worker stops or completed-first outcome; no partial approval, duplicate obligation or altered prior workbook | Pending | |
| Audit and recovery | Failed audit rolls back; corrupted/unknown backup rejected; trusted-digest restore into new path reconciles | Pending | |
| Flagship/export | $315 / $320 / $355 / $20, zero shortages, three affected employees, four edits, protected assignment and safe workbook verified | Pending | |
| Deletion/copies | Ordinary stale links denied; independent export/backup/session/audit treatment documented | Pending | |
| Human release conditions | Written authorization, institutional requirements, device encryption, custodian and incident contacts actually assessed | Pending | |

Add tester name or agreed internal code outside public artifacts, execution date, command and exit status, warnings/skips, local log location, reproduction conditions and any unchanged-state digest. Keep logs synthetic and redact bearer tokens. An automated agent review is not an independent professional penetration test. A platform is not accepted until the human team returns its actual evidence and the release owner resolves or excludes failures. Confidential ingestion, shared multi-user and public deployment remain unapproved by this packet.
