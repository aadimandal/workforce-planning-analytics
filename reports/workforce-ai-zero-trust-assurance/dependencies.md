# Dependency remediation and supply-chain evidence

This review separates the protected Python application, optional research environments, frontend packages and installation/build tools. Public advisory requests sent package names and versions only. No private source, employee records or business exports were uploaded. All installations used new private temporary directories. Existing environments, frozen evidence, credentials and operating-system settings were preserved. Additional expenditure was $0.

## Confirmed findings and remediation

| Component | Actual finding | Remediation and current disposition |
| --- | --- | --- |
| Historical CP-SAT cache | OR-Tools 9.14.6206 activated protobuf 6.31.1, which is in the affected range of high-severity CVE-2026-0994. Its OR-Tools metadata requires protobuf below 6.32, so replacing only protobuf with 6.33.5 would violate that dependency bound. | A separate environment now uses OR-Tools 9.15.6755 and protobuf 6.33.6. The declared bound is `>=6.33.1,<6.34`, and `pip check` passes. The old cache is preserved and refused by the current guarded research entry points. |
| Cached Node build runtime | The earlier validation used Node 24.11.1. Current Node 24.22.3 is an official security release addressing reported high-severity HTTP/2 and TLS defects. No exploit against this application's build server was demonstrated. | Downloaded Node 24.22.3 into a new temporary tool directory and matched its official archive SHA-256. The application deployment serves built assets through FastAPI and requires no Node server. |
| npm bundled with Node | Node's npm 11.19.1 contained six dependency packages with 19 unique OSV advisory IDs, including high-severity undici and brace-expansion findings. A normal frontend `npm audit` did not disclose those installer-internal packages. | A separately retrieved npm 12.2.3 archive matched registry SHA-512 integrity and both supplied registry signatures. Its Node engine range accepts Node 24.22.3. The patched installer removes the high-severity matched components; two moderate build-tool findings remain, described below. |
| pip installer internals | The older pip 26.2 vendor inventory produced 16 feed records across certifi, msgpack, setuptools and urllib3. This was missed by matching only the top-level pip package. Some records concern absent code or native code not shipped in the vendored subset. | Installed verified pip 26.3 offline from its known wheel, then used it to create a new production environment. Actual vendored certifi, msgpack and urllib3 versions are updated. The remaining setuptools metadata matches are non-applicable to pip's shipped `pkg_resources` subset, with source evidence retained. |

The protobuf advisory concerns missing depth accounting when Python's JSON conversion handles nested `Any` messages. The installed affected version and active module location were observed. The application has no protobuf-upload or uploaded-data `ParseDict` endpoint; that reachability assessment is source-based. The separate historical research environment could nevertheless become active through `PYTHONPATH`, so it is now explicitly quarantined. [Reviewed protobuf advisory](https://github.com/advisories/GHSA-7gcm-g887-7qv7) · [OR-Tools distribution](https://pypi.org/project/ortools/9.15.6755/) · [Node security release](https://nodejs.org/en/blog/release/v24.22.3)

## Enforced research quarantine

`examples/research_runtime_security.py` checks both installed distribution metadata and the actual imported protobuf module's version/path. It rejects the advisory's affected range and unknown prerelease/development/local versions. A module already imported from a different directory cannot pass merely because another metadata record appears first on the path.

The research guard additionally requires the exact pair validated here and independently checks OR-Tools' declared protobuf constraint. Five direct OR-Tools entry points call it before importing solver APIs: the adaptive experiment, INRC-II flow check, external INRC check, external CP-SAT improvement check and KAHO comparison. Other research drivers importing the guarded adaptive module inherit that refusal. An upgraded future pair requires a deliberate policy and validation update.

A bounded real-cache check activated the historical protobuf 6.31.1 / OR-Tools 9.14.6206 path with bytecode writes disabled. The guard refused it before any uploaded data was parsed or solver constructed. Three representative historical package/metadata files retained identical hashes. The cache was not renamed, patched or deleted. Five portable subprocess tests reproduce the same accidental-shadow condition using harmless version-only package stubs.

Both protected application profiles call `require_safe_protobuf_runtime()` before persistence imports as part of their central startup policy. That helper does not require OR-Tools in the application environment. These checks establish an installation/version boundary. They do not defend against an administrator rewriting package metadata and code together, and do not prove that a package with no advisory match is trustworthy.

## Supported environments and fresh advisory observations

| Profile | Actual inventory | Fresh advisory result |
| --- | --- | --- |
| Patched production/local test environment | 65 Python distributions, protobuf 7.36.2, pip 26.3. All other 64 versions match the earlier production environment. | 0 matches in the final OSV query. |
| Patched standalone research environment | 68 Python distributions, OR-Tools 9.15.6755, protobuf 6.33.6, pip 26.3. NumPy 2.5.5, pandas 3.1.1 and SciPy 1.18.1 retain the analytical versions. | 0 matches in the final OSV query; declared requirements consistent. |
| Combined optional research/framework regression profile | 98 distributions using the new patched research interpreter plus the existing optional LangGraph/PydanticAI libraries. The old CP-SAT path is absent. | 0 matches in the final OSV query. |
| Frontend production/development dependency lock | 123 dependency entries, including applicable build/test and platform-optional packages. | `npm audit` reported 0 vulnerabilities using npm 12.2.3. |
| Current npm installer internals | 133 bundled public npm packages, plus Node in the separate build-tool inventory. | 2 moderate matches remain. This is not reported as zero installer vulnerabilities. |
| pip 26.3 vendored inventory | 18 metadata entries/subsets. | 5 feed records representing 3 setuptools advisories remain as reviewed non-applicable subset matches. |

The raw advisory responses are retained without suppressing records. Advisory matching is finite and depends on the source database, package identity and stated ranges. It does not inspect every package for malicious behavior, guarantee absence of vulnerabilities or establish permanent safety.

### Remaining moderate npm findings

The latest inspected npm 12.2.3 still bundles glob 13.0.6 and minimatch 10.2.5. OSV identifies an AbortSignal traversal/cancellation issue in glob, patched in 14.0.2, and glob-pattern amplification in minimatch, patched in 11.0.1. Those fixes cross the declared npm dependency major versions. No unsupported modification of npm's internals was made. [glob advisory](https://osv.dev/vulnerability/GHSA-3g3m-2fjr-6pw4) · [minimatch advisory](https://osv.dev/vulnerability/GHSA-g3hv-75wg-m249)

The supported use is the fixed, audited source checkout's dependency installation, build and test commands. Uploaded business records and user-provided patterns must never be sent to npm, glob or an installation command. Build before receiving partner data, use `npm ci --ignore-scripts` for installation and retain the dependency lock. Avoid arbitrary `npm exec`, package installation, publishing or workspace patterns in the protected operating procedure. The completed build's FastAPI runtime contains no npm/Node execution endpoint. These are residual moderate build-tool risks and scoped operational restrictions, not patched versions or a universal denial-of-service guarantee.

### pip subset applicability

The pip vendor list retains `setuptools==70.3.0`, but the installed distribution is only `pip._vendor.pkg_resources`. Full setuptools is not installed. The affected `setuptools/package_index.py`, `setuptools/command/egg_info.py` and `setuptools/wheel.py` files are absent. The reviewed advisories require PackageIndex downloading, source-distribution FileList processing or legacy Wheel.install_as_egg respectively. None is the implementation shipped in that subset. The inventory and raw matches remain visible. [PackageIndex advisory](https://github.com/advisories/GHSA-5rjg-fvgr-3xxf) · [FileList advisory](https://github.com/advisories/GHSA-h35f-9h28-mq5c) · [legacy wheel advisory](https://github.com/advisories/GHSA-xmj3-9gf7-h52w)

## Integrity, manifests and installation

The [production constraints](production-constraints.txt) pin all 65 observed packages. The [research constraints](research-constraints.txt) describe a separate environment and must not be overlaid with the old cache. These are complete version pins for the observed profiles. They are not universal cross-platform wheel hashes.

Six CycloneDX inventories are supplied:

- [Production Python, 65 components](production-python-sbom.cdx.json).
- [Patched research Python, 68 components](research-python-sbom.cdx.json).
- [Combined optional regression profile, 98 components](research-framework-sbom.cdx.json).
- [Frontend dependency lock, 123 components](javascript-sbom.cdx.json).
- [Node/npm build toolchain, 134 components](build-installer-sbom.cdx.json).
- [pip vendor subsets, 18 components](pip-installer-sbom.cdx.json).

The 65 production and 68 research wheel archive SHA-256 values and distribution URLs are recorded from the actual installs. The research installer upgrade uses the separately verified pip wheel hash. Installed-file checks read wheel `RECORD` hashes without executing file content. The initial patched research check verified 13,112 hashed files with no mismatch; the final production check is recorded in `production-final-integrity.json`. Unhashed `RECORD` entries and generated bytecode are counted separately. Files resolving outside the intended virtual environment fail the check.

Node's verified macOS arm64 archive hash is `1d64136c8a43d648d1b3bad10797a4c995b1ca032d2bde8799de43b37f058fe5`. This value is platform-specific. Its official checksum was retrieved over HTTPS and matched the downloaded bytes. No GPG verifier was available, so detached Node release-signature verification was not performed. npm's SHA-512 integrity and registry ECDSA signatures were verified using the public registry keys. These establish correspondence to those trusted metadata channels, not independent publisher identity or a code audit.

For a cold installation, use Python 3.12 and a new private virtual environment. Bootstrap pip 26.3 from its verified wheel offline before allowing the installer to retrieve other dependencies. The inspected [official pip wheel](https://files.pythonhosted.org/packages/07/25/ee8c38ae72d66b844ce8eb9711ba905dba21ca1a8a0c960057c41cd23337/pip-26.3-py3-none-any.whl) has SHA-256 `f3b60b20ffaadd4415ed7957212a38ac63fa4c5fa375bd0f4a797777940fad13`. After verifying the file, use:

```sh
python -m pip install --no-index --no-deps --no-cache-dir --upgrade PATH_TO_VERIFIED_PIP_26_3_WHEEL
python -m pip install --only-binary=:all: -r reports/workforce-ai-zero-trust-assurance/production-constraints.txt
python -m pip check
```

Use the Node 24.22.3 security release and verified npm 12.2.3 in a private tool directory. Verify the corresponding platform-specific Node checksum and npm registry integrity; do not overwrite another installed toolchain. Confirm `node --version`, `npm --version`, interpreter path and `pip --version` before acceptance. No model or API credential is needed. Windows/Linux cold installation and package permissions require actual teammate execution; macOS receipts do not establish their behavior.

## Actual verification and limitations

Twenty-eight dependency-policy tests passed in the clean production interpreter and patched research interpreter. They cover affected/unknown versions, active module/metadata disagreement, incompatible declared bounds, missing validation and all five guarded entry points. A two-message `Any` case verifies a deliberately small recursion limit is enforced and a larger safe limit accepts the same tiny input. No recursion-stack exhaustion or destructive load experiment was attempted.

The patched research environment passed 116 dependency and independent optimizer-oracle checks in 4.19 seconds. A separate bounded adaptive/CP-SAT rerun covered 22 synthetic cases and 44 policy comparisons. There were 43 proven agreements, zero proven disagreements and one unverified comparison at the original 12-second proof limit. In that case the wage incumbent matched $458.02, but CP-SAT's second proof phase returned FEASIBLE, so the strict all-comparisons-proven gate **did not pass**. The initial overly strict assertion failure and its diagnostic receipt are preserved. This is not a reproduction of the complete historical research study or a claim that an incumbent is an optimum.

Local receipts under `outputs/local-evidence/workforce-ai-zero-trust-assurance/` include the before/after inventories, actual install reports, wheel/registry integrity, unmodified advisory responses, subset triage, legacy quarantine, dependency tests and bounded research outcomes. The source-only package includes the manifests and instructions, not installed environments, package caches, model weights or partner records. A new advisory, changed dependency set or different platform requires renewed assessment.
