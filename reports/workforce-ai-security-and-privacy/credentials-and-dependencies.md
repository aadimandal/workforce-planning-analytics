# Credential exposure and software supply-chain audit

November 26, 2026. All private source and evidence inspection ran locally. Gitleaks and the supplemental credential checker report only credential category and location. Reports contain no matched value or source excerpt. Public advisory queries sent package identifiers and versions to OSV and the npm registry. Additional expenditure was $0.

## Credential findings

No external provider key, GitHub access token, cloud credential, database password URI or private key was confirmed in the audited local history, source or release artifacts. Credential format matching cannot determine whether an unknown value is a valid credential. No external credential was used to probe an account or service.

| Surface | Actual inspection and outcome |
| --- | --- |
| Reachable Git branches and history | After read-only retrieval of all remote branch heads, Gitleaks 8.30.1 used `git --log-opts=--all`, full redaction, and default rules with inline allow comments ignored. It scanned 107 commits and reported 11 generic candidates, all reviewed as Streamlit widget identifiers. The supplemental checker traversed all 45 available refs and inspected 1,113 distinct blobs, totaling 25,386,989 bytes, with zero credential-format findings and no skipped blobs. The earlier 86-commit, 22-ref local snapshot also had zero candidates. Unreachable objects and history removed before this repository snapshot were outside the audit. |
| Working source, configuration, bundles and evidence | Gitleaks directory scanning inspected approximately 230.92 MB, including nested archives, and reported 17 generic candidates. Sixteen were SHA-256 checksums or a Git commit ID. The remaining item was the ephemeral Vite development WebSocket token described below. The supplemental scan inspected text, binary SQLite bytes, XLSX members and source/evidence ZIP members locally, with zero external credential-format findings. |
| Environment and browser storage | The repository had `.env.example` and no local `.env` file during the inventory. Optional provider credentials are read in server Python and omitted from provider status responses by code design. Frontend storage keeps UI preferences, model selection and workspace/mapping identifiers. Source review found no browser API-key storage. Response and network canary checks belong to the independent runtime security suite. |
| SQLite and generated financial artifacts | Five local SQLite files, raw file content and generated workbook containers were scanned in place for the defined credential formats. Database rows were not copied into the report. Pattern checks do not prove absence of arbitrary short passwords, deleted data or unrelated business content. |
| Large files | Five pre-existing local model-weight blobs above 64 MiB were skipped. Their manifest/configuration files were scanned. Both tools recorded the skipped paths. Tensor files are excluded from the source package. Vendor dependencies are outside the supplemental source walk and are covered by dependency inventories and Gitleaks' directory scan. |

The ephemeral token occurred in ignored `frontend/test-results/study-mode-structured-revi-b36b4--real-planner-and-cleans-up/trace.zip`, member `1-trace.network`, line 56. The recorded request was a loopback development WebSocket upgrade, with a token query parameter. It belongs to a historical disposable browser run and its stopped development server. The trace remains local as investigation evidence and is excluded from all source packages. This is a **low-severity development evidence exposure**. A trace from a real business session can include live bearer cookies or business records and needs the same restricted handling as the original session. The finding does not identify an active provider or repository credential.

The 16 generic false positives were individually reviewed by field context without printing their values. Package manifest fields matched the recorded SHA-256 hashes, provenance fields held SHA-256 fingerprints, and a publication receipt held a Git commit ID. No blanket ignore rule was introduced.

The expanded all-remote history scan added 11 generic candidates from commit `edaf0a2670fc36f70db6970a5a1d3417e020de19`. Eight app hits are static Streamlit `key=` widget identifiers in `product_design_v201.py`, `v14_commercial_panels.py`, `sequential_replanning_v101.py`, `visual_design_v202.py` and `setup_run_component.py`. Three hits in `test_v201_product.py` and `test_v20_workspace.py` select those widgets by their identifiers. Separate AST inspection confirmed the containing UI call, keyword and identifier-shaped literal for every candidate. Their redacted category, file, commit, line and disposition are recorded in `gitleaks-all-remote-triage.json`. None is a credential or an authorization secret.

## Publication control implemented

`examples/security_secret_scan.py` scans recognized provider tokens, private-key markers, database-password URLs and hardcoded credential assignments, then recursively inspects ZIP/XLSX members. It emits only category, line and location. Archive depth, expanded-size and per-file limits produce explicit scan-limit records. The checker does not follow symlinks or execute file content. Its two regression tests verify nested workbook detection, complete redaction and rejection of a marked test credential. Plain employee names remain literal input.

The audited source packager calls the same checker before writing or verifying every file. Credential candidates, unreadable archives and scan limits stop packaging for review. All trace ZIPs, databases, `.env`, installed packages and local output directories are excluded from package inputs. The package contains this security dossier and the scanner. The scanner is a local release check and sends no network requests. A scan remains necessary on the final committed package and production bundle after any changes. [Scanner](../../examples/security_secret_scan.py) · [Regression tests](../../tests/test_security_secret_scan.py) · [Source packager](../../examples/edelman_team_package.py)

```sh
python -m examples.security_secret_scan --history --path . \
  --out outputs/local-evidence/workforce-ai-security-and-privacy/credential-pattern-audit.json
```

The standalone command reports candidates for manual review. Packaging fails on every candidate, including a synthetic test key, and on incomplete archive inspection. It does not validate external keys, identify every secret format or replace an independent review of what an export contains. The small ephemeral Vite token is outside the supplemental checker’s provider-format patterns. Its containing trace is excluded from release packages.

## Free tools and advisory traffic

| Tool | Version and license | Use and traffic |
| --- | --- | --- |
| Gitleaks | 8.30.1, MIT | Local history/directory and archive scan. No credential verification or remote scan service. Downloaded the public arm64 binary and checked its published SHA-256, `b40ab0ae55c505963e365f271a8d3846efbc170aa17f2607f13df610a9aeb6a5`. Logs used `--redact=100`. A custom report template emits only locations, rule names and commit/line metadata. |
| Bandit | 1.9.4, Apache-2.0 | Local Python AST analysis of `backend` and `src`. No source upload. Installed in a temporary scanner virtual environment. |
| pip-audit | 2.10.1, Apache-2.0 | Queried OSV with exact package names and versions, using `--disable-pip --no-deps` and a generated installed-package list. No private requirements resolver or business records were submitted. |
| npm | 11.6.2, Artistic-2.0 | Queried the configured public registry using the existing package lock with `--ignore-scripts`. Generated a local CycloneDX SBOM. No `npm audit fix` ran. |

The primary project documentation describes Gitleaks' local scanners, Bandit's AST checks and npm's advisory payload. pip-audit documents that advisory matching is distinct from malicious-package analysis. [Gitleaks](https://github.com/gitleaks/gitleaks) · [Bandit](https://bandit.readthedocs.io/en/latest/) · [pip-audit](https://github.com/pypa/pip-audit) · [npm audit data flow](https://docs.npmjs.com/cli/v11/commands/npm-audit/)

## Dependency finding and remediation

The initial installed Python inventory had 65 packages. The advisory feed returned 12 records for the **pip 25.0.1 installer**, representing six unique advisories. No other installed Python package received an advisory match. The pip findings concern installation and archive/index/path processing. The supported web application has no package installation endpoint. Exploiting an installation issue requires a vulnerable installation workflow and malicious package/index input. We classified the installer finding as **medium in this local development/release environment**, and corrected it before creating a new release package.

| Advisory | Reported patch level | Reachability and action |
| --- | --- | --- |
| CVE-2025-8869 / GHSA-4xh5-x5gv-qwph | 25.3 | Tar extraction symlink handling. The installed Python 3.12 tarfile protections affect applicability, and pip was upgraded. |
| CVE-2026-1703 / GHSA-6vgw-5pg2-w6jp | 26.0 | Installer path traversal. Replaced vulnerable installer. |
| CVE-2026-3219 / GHSA-58qw-9mgm-455v | 26.1 | Ambiguous concatenated archive handling. Replaced vulnerable installer. |
| CVE-2026-6357 / GHSA-jp4c-xjxw-mgf9 | 26.1 | Installer handling of untrusted functionality. Replaced vulnerable installer. |
| CVE-2026-8643 / GHSA-wf93-45jw-7689 | 26.1.2 | Unsafe console/gui script entry-point paths. Replaced vulnerable installer. |
| CVE-2026-13346 / GHSA-qwm4-qh6w-59xr | 26.2 | Doubly encoded index URL paths. Replaced vulnerable installer. |

Only pip was upgraded, to 26.2, in the validation virtual environment. Analytical, API and mathematical library versions remained unchanged. `pip check` passed. The final OSV query covered the same 65 package names and found zero advisory matches. New installation instructions should upgrade the virtual environment's pip to at least 26.2 before installing application dependencies. The new security constraints pin the exact direct versions used here, including pip. [Official extraction advisory](https://github.com/advisories/GHSA-4xh5-x5gv-qwph) · [Official entry-point advisory](https://github.com/advisories/GHSA-wf93-45jw-7689) · [Official index URL advisory](https://github.com/advisories/GHSA-qwm4-qh6w-59xr) · [Validation constraints](validation-constraints.txt)

The existing JavaScript lockfile contained 123 dependency entries in npm's audit summary, with zero advisory matches. The local Python and JavaScript SBOMs contain 65 and 123 components respectively. The JSON inventories record exact versions and dependency edges. [Python CycloneDX SBOM](python-sbom.cdx.json) · [JavaScript CycloneDX SBOM](npm-sbom.cdx.json)

Known-advisory matching does not inspect every package's code, prove provenance or rule out a compromised registry or malicious dependency. The Python application requirements still use supported version ranges and do not fully hash every transitive wheel. The security constraints and SBOM identify the tested environment, while new platforms must resolve and test their own wheels. The existing Node lockfile supplies version and integrity bindings. A full independent supply-chain code review, signed provenance verification and validation of every native binary were outside this audit.

## Static SQL findings

Bandit scanned 17,179 source lines and initially raised three medium-severity B608 candidates. In `backend/workforce_changes.py`, `related_releases` joins a fixed `matches` SQL fragment with constant query strings and binds the workspace and review identifiers. In `backend/workforce_management.py`, `budget_alternatives` constructs JSON paths from a fixed six-element source tuple, while all data values use SQLite placeholders. None of the three paths admits user-controlled SQL identifiers or fragments. These are reviewed static-analysis false positives. The runtime injection and authorization probes are documented in the independent API assessment. The Bandit receipt retains all three warnings; no suppression hides them.

## Exact local evidence

All raw receipts are in ignored `outputs/local-evidence/workforce-ai-security-and-privacy/`. Relevant files are `credential-pattern-audit.json`, `credential-all-remote-history.json`, `gitleaks-history.json`, `gitleaks-all-remote-history.json`, `gitleaks-all-remote-triage.json`, `gitleaks-working.json`, `gitleaks-trace-review.json`, `credential-scanner-tests.log`, `bandit.json`, `pip-audit.json`, `pip-audit-final.json`, `pip-remediation.log`, `pip-check-final.log`, `python-packages-final.txt`, and `npm-audit.json`. The SBOM originals are `python-sbom-final.cdx.json` and `npm-sbom.cdx.json`. Report and local receipts preserve the failed initial tool invocations separately from the completed scans. Credentials discovered later must pause affected publication, be reported by category and location only, and be revoked or rotated by the owner after containment. History rewriting requires separate authorization.
