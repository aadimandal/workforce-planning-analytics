# Parser and network boundary assessment

Assessment date: 2026-11-26. Source checkpoint: `0f346f194cbddd2da0fe6dbd6ef5867c29816e5c`, with the uncommitted zero-trust changes described here. All fixtures were disposable synthetic files, identifiers and canaries. No confidential business files, real credentials, inference providers or external attack services were used.

## Confirmed defect and closure

The parent process trusted more of the child parser's primitive result than its own file policy allowed. Loading the checkpoint's parent decoder and passing a harmless 32,768-character XLSX cell accepted it, although the honest XLSX reader's limit is 32,767. A boolean tagged as a duration also became one second. This demonstrates incomplete parent validation if the parser is compromised or its protocol changes. It does **not** demonstrate execution, confidential-file access, an honest-reader limit bypass, or an approved-business-state bypass. Severity: low, as defense in depth around an already validated child output.

`src/isolated_tabular.py` now independently enforces the original input format's string limit: CSV 1,048,576 characters and XLSX 32,767. A child cannot label an XLSX result as CSV to obtain the larger allowance. Integers must fit the finite floating-point magnitude used by the application; durations require finite numeric values excluding booleans; date, time and datetime encodings must be bounded canonical strings. Unknown/nonstring type tags become validation failures. Parent JSON decoding rejects duplicate object keys. Worksheet names must be unique and bounded, and worksheet metadata must agree with the input extension. `close_fds=True` makes the existing subprocess descriptor policy explicit.

The baseline receipt is `outputs/local-evidence/workforce-ai-zero-trust-assurance/parser-protocol-baseline.json`. New regression cases use reduced bounds or small values, rather than expensive malformed-file workloads. Existing real CSV/XLSX type-preservation cases still compare direct and isolated frames, including Unicode, dates, times, durations, booleans, blanks, literal formula-like text and identifier strings.

## Actual fresh execution

On this macOS host, the fresh production interpreter `/private/tmp/workforce-zero-production-g9pyralg/venv/bin/python` executed:

```sh
PYTHONPATH=src OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 \
WPA_CHAT_PROVIDER=disabled WPA_GEMINI_ENABLED=0 \
WPA_GEMINI_FREE_TIER_VERIFIED=0 WPA_BUSINESS_PILOT=0 \
PYTEST_DISABLE_PLUGIN_AUTOLOAD=1 \
/private/tmp/workforce-zero-production-g9pyralg/venv/bin/python -m pytest -q \
  tests/test_zero_trust_files.py tests/test_release_parser_isolation.py \
  tests/test_security_files.py tests/test_security_isolation.py
```

Result: **111 passed, 1 warning, 66.39 seconds**. Log: `outputs/local-evidence/workforce-ai-zero-trust-assurance/parser-network-final.log`. This comprises 22 new cases, 15 existing process-isolation cases, 52 existing file-policy cases and 22 existing isolation/security cases. The new duplicate-key fixture was then strengthened to contain an otherwise valid complete table; its actual subprocess regression separately passed in 1.13 seconds (`parser-complete-protocol-case.log`). The preceding combined attempt had 110 passes and one incorrect *new test assertion*: the reduced worksheet bound returned “Invalid or excessive worksheet dimensions,” while the assertion expected different wording. The assertion was corrected; no application change was needed for that failure.

| Fresh checks | Observed result and limit |
| --- | --- |
| Parent format/string/type revalidation | Reduced CSV/XLSX limit plus one, eight malformed primitive/tagged values, format substitution and duplicate JSON keys rejected. |
| Compound uploaded files | Duplicate headers, invalid UTF-8 with uppercase extension, wrong-case canonical column, an encrypted-container marker, an XLSX external relationship and MIME mismatch returned 422. Complete business-table digests, including stored artifact bytes, were unchanged. Expected rejection audit rows were excluded from those digests. |
| Sparse/grid limit | A six-cell workbook with the allowed cell bound reduced to four was rejected before table use; no large allocation fixture was needed. |
| Actual concurrent duplicate imports | Two threads synchronized after successful parsing. One request returned 200 and one 409. Exactly one candidate dataset was added, the candidate/workspace revision advanced once, and the active approved input and business configuration were unchanged. This verifies optimistic candidate versioning; duplicate imports are not a claim of financial idempotency. |
| Interruption between normalization and persistence | An injected parent validation failure after the real child returned produced 422 and preserved the complete business-state digest. |
| Process timeout and cleanup | Existing tests freshly killed and reaped an actual delayed child, removed its temporary directory, verified subsequent parsing, and proved an API timeout preserved stored records while adding only the bounded rejection audit event. |
| Process/environment/file/network probes | An actual fresh child lacked a fake parent environment canary, denied a read of a synthetic file outside its roots, denied Python socket/DNS/subprocess calls, and could write its own private temporary output. |
| Profile prompt/network probe | A fresh backend process installed connection guards before importing the application and tested at least twelve synthetic injection prompts. Its asserted receipt contained zero external connections, zero wrong protected-state changes and zero fake-canary disclosures for those finite cases. |

These are source-mode results with the business pilot disabled so the broader historical endpoint tests can run. Protected-pilot endpoint and browser acceptance are separate tests; see [platform acceptance](platform-acceptance.md) and the release's aggregate receipts. No Windows or Linux execution is asserted here.

## Parser boundary and resource guarantees

The existing supervisor admits at most two parsers, launches the current interpreter with `-I -B`, supplies a small explicit environment, and passes only the uploaded bytes and parsing metadata in a private temporary directory. It does not supply the application database path or parent provider credentials. On POSIX the directory is mode 0700 and input/request files are mode 0600. The supervisor allows 20 seconds wall time and bounds normalized JSON to 64 MiB; it rejects failed children, symlink output, invalid JSON and invalid result shapes. The child bounds output file size and CPU time to 64 MiB and 12 seconds on POSIX. Linux additionally requests a 1.5 GiB **address-space** limit. There is no asserted macOS resident-memory cap or equivalent Windows resource cap.

The values-only reader allows CSV/XLSX, not arbitrary executable document types. General source limits are 25 MiB uploaded bytes, 100,000 records, 256 columns, one million cells, 24 sheets, 512 archive members and 64 MiB expanded archive bytes. Workforce and protected-pilot routes apply smaller policy bounds described in [privacy and partner operation](privacy-and-partner.md). Spreadsheet archive/XML policies reject formulas, unsupported/external relationships and dangerous archive structures before normalized data is used. A marker-only encrypted-file test demonstrates rejection of that unsupported format, not successful decryption or exhaustive encrypted-file analysis.

The child runs as an ordinary process under the same OS account. Python audit hooks restrict ordinary file, socket and process APIs and trusted read roots include its Python installation, parser source and required system metadata. **This is not an OS sandbox.** A native-code compromise or an account-level attacker is outside the demonstrated isolation guarantee. Installed dependency/source files remain trusted. Process and byte limits reduce exposure; they do not prove resistance to every parser vulnerability or provide a hard resident-memory guarantee on this host. Stronger isolation before hostile Internet-facing ingestion would require a separately verified OS/container boundary, resource controls and deployment-specific acceptance.

## Network behavior: observations versus configuration

The protected profiles disable model providers in server policy. Fresh test processes use explicit provider-disabled settings and synthetic canaries; no actual model call was necessary for this assessment. The fresh parser and backend probes described above observed no allowed Python network operations in their tested paths. They are finite behavior tests, not proof of permanent host-wide zero egress. Browser extensions, another process, native-library calls and future optional providers require their own deployment controls and review.

Source inspection of the optional local provider found `httpx.Client(trust_env=False, follow_redirects=False)`. Its URL validator permits only HTTP `localhost`, `127.0.0.1` or `::1` with the `/v1` path and rejects credentials, parameters, query strings and fragments; local model-tag checks reject cloud models. The fresh URL cases reject remote, disguised-loopback and ambiguous targets. Proxy/redirect options are **source-inspected controls**, not a new live proxy or redirect-server experiment. Optional provider functionality outside the protected profiles is outside this zero-egress acceptance claim.

The external-relationship fixture's `.invalid` URL was inert test input and was rejected; no service was contacted. No real secret file was read to demonstrate canary safety. Owner-device encryption, institution approval, partner authorization and actual Windows/Linux cold-install acceptance remain operator tasks in [platform acceptance](platform-acceptance.md). Mathematical approval validation and offline restoration have independent reports: [mathematical verification](mathematical-verification.md) and [recovery and audit](recovery-and-audit.md).
