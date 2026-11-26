# Auditable local distribution

The release is a source-only ZIP produced by `examples/edelman_team_package.py` from a clean committed Git tree. `TEAM-CANDIDATE.json` records the exact 40-character candidate commit, branch, frozen study commit and SHA-256 of every included file. The adjacent `.sha256` file records the complete ZIP digest. A checksum establishes correspondence to a separately trusted checksum. It does not establish the software's trustworthiness or authenticate a publisher on its own.

The package includes application, worker and test source, synthetic samples, four generated fictional studio fixtures, requirements, the Node lockfile, security constraints, both dependency inventories and this dossier. The source gate rejects unexpected archive paths, symlinks, private credential patterns, unreadable nested archives and scan-limit failures. It excludes `.git`, hosted workflows, `.env`, local databases and sidecars, installed dependencies, build products, model weights, diagnostic traces and `outputs/`. Old backups, research exports and private application state are outside its inputs. A private repository does not make an arbitrary export safe, so the gate runs again on extraction.

## Installation and dependency evidence

Use the [secure local installation procedure](../workforce-ai-security-and-privacy/launch.md) with Python 3.12 and Node.js 24. Upgrade pip to at least 26.2 before installing with `reports/workforce-ai-security-and-privacy/validation-constraints.txt`. Use `npm ci` with the supplied lockfile, then `npm run build` inside `frontend`. The dependencies require no paid inference or hosted service. Installation from public registries can require internet access. The release application runs locally with models disabled and requires no external API credential.

No application dependency was added or upgraded in this sprint. The actual isolated Python environment contains the same **65 exact package versions** as the included [Python CycloneDX inventory](../workforce-ai-security-and-privacy/python-sbom.cdx.json). `pip check` found no broken requirement. The Node lockfile is unchanged and its [JavaScript inventory](../workforce-ai-security-and-privacy/npm-sbom.cdx.json) contains 123 components. A fresh public OSV query found zero advisory matches in the 65 Python packages. A fresh npm audit reported zero vulnerabilities across 123 dependency entries. `dependency-reconciliation.json`, `pip-audit.json` and `npm-audit.json` retain those actual receipts in the ignored local evidence directory. Only public dependency names and versions were submitted for advisory matching.

The Python direct constraints and inventories describe the tested environment. They are not a complete hash-locked transitive wheel supply chain. New platforms must install and test their own supported wheels and system browser libraries. Known-advisory matching cannot prove an absence of malicious dependencies, unknown defects or future advisories. The existing [credential and dependency assessment](../workforce-ai-security-and-privacy/credentials-and-dependencies.md) records installer remediation and the reviewed static findings.

The broad source regression also uses cached optional research libraries for the LangGraph/PydanticAI tests. Its actual 98-package resolution is separately inventoried in [research test environment](research-test-environment.json). It is distinct from the 65-package release runtime. Extending advisory matching to that whole historical test environment found two feed records for **one high-severity advisory**, CVE-2026-0994, in protobuf 6.31.1 from the optional CP-SAT cache. The advisory concerns recursive `Any` handling in `json_format.ParseDict`; patched versions include 6.33.5. The release environment uses protobuf 7.36.2, received zero matches, and neither packages nor launches the old cache. No application endpoint accepts protobuf uploads or calls that parser on uploaded business data. This reachability assessment is source-based. [Reviewed advisory and upstream references](https://github.com/advisories/GHSA-7gcm-g887-7qv7)

The old OR-Tools 9.14 cache constrains protobuf below 6.32, so blindly replacing its protobuf would violate its declared dependencies. That separate research environment needs a compatible OR-Tools/protobuf upgrade and revalidation before future reuse with untrusted inputs. It remains outside the delivered runtime and frozen research records were not overwritten. Do not add historical temporary dependency directories to the release `PYTHONPATH`. The default installation and launch above intentionally use only the current virtual environment and `src`. The optional framework tests can be skipped by pytest when their libraries are absent; the full-regression count records the environment in which they actually ran.

## Launch and scope

Select a fresh private `WORKFORCE_AI_DB` for acceptance. Use a private OS account and browser profile. The required profile is:

```sh
export WPA_DECISION_STUDIO_ONLY=1 WPA_CHAT_PROVIDER=disabled
export WPA_GEMINI_ENABLED=0 WPA_GEMINI_FREE_TIER_VERIFIED=0
export OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 PYTHONPATH="$PWD/src"
export WORKFORCE_AI_DB="$PWD/outputs/release-review/workforce.sqlite"
python -m uvicorn backend.main:app --host 127.0.0.1 --port 8000 --no-proxy-headers
```

Use `http://127.0.0.1:8000`. Keep the server to one process. Windows operators use the corresponding `$env:NAME` assignments and the PowerShell launch instructions. No LAN bind, shared deployment or provider activation is authorized by this release. [Platform checks](partner-and-platform.md) · [Trust and device requirements](trust-and-encryption.md)

## Recreate and verify

From a clean committed checkout:

```sh
python -m examples.edelman_team_package --output-dir outputs/local-evidence/workforce-ai-release-assurance/distribution
python -m examples.edelman_team_package --verify PATH_TO_THE_GENERATED_ZIP
```

Record the resulting commit, ZIP path, whole-file digest and per-file verification count outside the ZIP. Extract to a new directory. Run the included source scanner locally, install the frontend using a clean `npm ci`, build it and run the production browser security configuration against its own disposable database. Run the original security suite and all `tests/test_release_*.py` files from that extracted source. The final local delivery receipt records the observed extraction results and exact artifact identity. This separate receipt avoids a self-referential ZIP checksum.

For the source-wide regression, keep both providers disabled and set `WPA_DECISION_STUDIO_ONLY=0`. That suite deliberately includes legacy application modes. Its broad behavior is distinct from the mandatory model-disabled Decision Studio deployment profile. The dedicated security browser configuration enforces `WPA_DECISION_STUDIO_ONLY=1` on its own disposable server. Disable unrelated pytest plugin autoload during local validation to avoid introducing ambient tooling into the test process.

Independent Windows/Linux installation and external release acceptance remain pending. The frozen study archive stays at `34e154f97c093e9e3584442ad750d89c58b57f55`. Nothing in this sprint pushes a branch, starts hosted Actions, downloads a model or uploads business data. Additional expenditure is $0.
