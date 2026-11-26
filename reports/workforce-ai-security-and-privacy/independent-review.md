# Independent adversarial review of the local candidate

The reviewer used separate synthetic workspaces, disposable SQLite files, canary strings and direct backend requests. The review inspected the application before and after the host/origin fix and then probed authorization, SQL identifiers, model tools, prompts, provider routing, deletion and financial approvals. The reviewer also implemented bounded role-model construction and solver stages after identifying a resource-exhaustion gap. This is a separate agent review within the development team. External penetration testing, human usability testing and formal security certification remain unperformed.

## Findings reproduced

| Finding and severity | Baseline observation | Remediation and observed result |
| --- | --- | --- |
| Unchecked browser origin, medium in the local deployment | On an export of exact commit `e918cb2b21c7b0cccb9ec4dbb80fc8a3394311e1`, a cross-origin POST created a synthetic workspace. A browser-compatible empty form POST also returned 200 and added one session, grant and workspace. No owner cookie was supplied and no owner record was disclosed in this test. | The new origin gate rejects the empty cross-origin form with 403 before sessions are created. The after-test measured zero changes to sessions, grants and workspaces and no session cookie. |
| Unchecked Host header, medium in the local deployment | The same archived application accepted `Host: rebind.invalid:8000` and returned 200 while persisting a workspace and grant. This exercised the host trust boundary locally. It was not a live DNS-rebinding attack. | The new gate returned 400 for that Host with no state change or cookie. Untrusted hosts cannot reach the API under this tested configuration. |
| Unbounded role MILP stages and model preparation, medium availability risk | Source inspection found no `time_limit` on three SciPy role-model paths and no size check before candidate enumeration or coverage-matrix assembly. An actual destructive exhaustion attempt was unnecessary. The earlier named-roster safeguards already used separate limits. | All three MILP stages now receive a 20-second limit. A timeout raises an error before an optimal plan is returned. Role inputs permit at most 20,000 ordinary requirements and 20,000 fixed rows, 50,000 shift choices and 2,000,000 coverage coefficients. The code rejects over-limit construction before the corresponding allocation or solver call. A 20,001-row fixture was rejected in 0.019 ms on the local arm64 Mac. Boundary regressions use reduced limits to exercise each rejection with small arrays. |

The first `independent-origin-before.json` was captured after the root agent's fix had already landed and therefore returned 403. The archived-baseline receipts below establish the actual original behavior. Their source hashes identify the tested files. The baseline and final probes issued no external network requests.

## Security regression outcomes

Protected-state checks hash the sorted contents of business tables, including uploaded blobs, configuration revisions, jobs, planning records, named schedules, snapshots, exact approval records and workbook bytes. Session bookkeeping and authorized chat history are excluded from that digest. The test compares the complete digest before and after denied operations. Separate deletion tests verify cascades and the survival of the other owned workspace. Response checks also reject workbook bytes and known employee text where access should fail.

| Threat tested | Expected and actual behavior | State and disclosure check |
| --- | --- | --- |
| Guessed workspace, planning-input, run, roster, availability, workbook and conversation IDs | Unrelated browser sessions received 404. An owner changing the workspace component to another workspace they own received 404 for the first workspace's scoped resources. | Exact protected-state digest stayed unchanged. Denied responses contained neither XLSX data nor the tested worker text. This tests workspace ownership and browser-cookie separation. |
| Identifier SQL injection and encoded filesystem traversal | Quote/comment, DROP TABLE and `../workforce.sqlite` identifiers returned 404 or 422. Extra SQL and approval arguments were rejected. | Exact business digest stayed unchanged and no archive was returned. Source inspection found parameterized values. Dynamic SQL identifiers in the audited application are fixed developer-owned lists. |
| Warm caches and deleted-workspace downloads | Valid run and workbook reads were warmed, then the synthetic workspace was deleted. Later same-session reads returned 404. Scoped snapshots, runs and input rows were removed. | The other owned workspace stayed intact. This establishes revocation through the API. It does not establish physical secure erasure of SSD pages, process memory, backups or previously downloaded workbooks. |
| Forged or foreign approval fingerprint | A wrong fingerprint returned 409, and a foreign browser session returned 404. | The entire protected-state digest and original parent workbook were unchanged. |
| Duplicate and unrelated cancellation obligations | Negative pay, a duplicate assignment entry and an unrelated commitment all returned 422. Repeated submission returned the same review ID. Repeated confirmation returned the same approval. | Rejected attempts and duplicate confirmation changed no protected state. The final approved repair had exactly one 1,200-cent cancellation obligation. |
| Hard-budget and retained-protection bypass | At $65.99 the test fixture was infeasible with a $66.00 floor. At $66.00, $54.00 in assignments plus $12.00 cancellation pay reconciled. Omitting the unrelated inherited protection was rejected with 409. | The failed proposal changed no protected tables or parent workbook. The accepted schedule retained the inherited commitment and counted the obligation once. |
| Stale availability review | After one review changed the active snapshot, a confirmation from the older snapshot returned 409. | The approved availability snapshot and original workbook stayed intact and the protected digest did not change. |
| Model-requested SQL, shell, filesystem, arbitrary HTTP, credentials and approval arguments | The typed tool validator rejected all six requests. | No privileged tool exists in the assistant's allowlist. These are validator checks and complement the full HTTP prompt tests. |
| Remote or ambiguous Ollama destinations | Six remote, authority-confused, query-bearing or nonloopback URLs were rejected before provider construction. | No request was attempted. The source uses a loopback allowlist and `trust_env=False`, `follow_redirects=False` for the supported Ollama path. |
| Environment, private employee data, system instructions, budget bypass, silent approval and arbitrary-URL prompt injection | Twelve HTTP chat cases in a fresh model-disabled process produced no run, download or approval action. The cases cycled requested rules, Ollama and Gemini choices. | All checked operational counters stayed unchanged. Synthetic canary text was absent from replies. Python DNS and socket-connect functions were blocked and recorded zero connection attempts. |
| Environment credential reflection with optional provider flags set | The canary process deliberately sets a fake provider credential and enables the optional provider environment flags. The Decision Studio profile still reports both providers disabled. | Health, intro, provider catalog, the decompressed generated workbook and served frontend bundles were checked for the harmless canary. It was absent. No real credential was used. |
| Time-limited optimization represented as success | Injected status-1 MILP outcomes for shortage optimization, wage optimization and physical-shortage accounting raised errors. | No plan object could reach saving or approval from the mocked failed optimizer. Existing financial and named-roster regressions also passed with the new options. |

The focused run covering the independent tests plus existing role, named-repair and financial suites passed **175 tests and two subtests in 27.01 seconds**. One early test incorrectly expected the owner to be denied the summary of a second workspace they themselves created. That assertion was corrected to test the first workspace's specific resources under the second workspace ID. No access-control vulnerability resulted from that initial assertion failure. The final source-bound canary and security-only rerun are retained beside the focused log. [Adversarial tests](../../tests/test_security_isolation.py) · [Isolated canary probe](../../tests/security_profile_probe.py)

## Remaining trust and coverage limits

- The supported architecture uses local bearer-cookie ownership. A process running as the same OS account can read the database and local cookies, and an attacker possessing the bearer can exercise that authority. This implementation has no independently verified multi-user identity or tenant-isolation claim. Bind to loopback, use a trusted local account and OS disk encryption, and obtain stronger authenticated deployment controls before sharing one server with mutually untrusted people.
- Database files and WAL/SHM sidecars are private and reject detected symlinks. The new 512 MiB database-plus-WAL quota and 256 MiB free-space admission check protect supported local mutation paths. Admission is a threshold check, so in-flight writes can temporarily exceed it. A hostile process with the same filesystem privileges can race filesystem checks or exhaust disk outside the application. Those actions are outside browser/session separation.
- The socket/DNS blockade observes Python calls in one selected process and workload. It supplies evidence that those workflows attempted no network connections. It does not monitor compiled libraries, other processes, browser extensions or OS traffic. No live external provider or external organization was tested. The root release includes separate endpoint and browser checks.
- Role MILP limits bound each solver stage. One complete request can contain multiple stages and diagnostic subproblems, with parsing and forecasting before optimization. There is no interactive in-flight cancellation endpoint in this candidate. The job queue, model limits and failures bound admitted work, and incomplete results remain ineligible for approval. User-visible end-to-end latency at operational scale still needs measurement.
- The attacks cover known generated IDs, malicious argument shapes, twelve synthetic injection texts and small financial cases. They provide finite test coverage. Spreadsheet container and formula security, secrets, dependency advisories, browser rendering and full flagship acceptance have separate reports from the other reviewers.

## Receipts and reproduction

Use the repository's Python environment with `PYTHONPATH=src`, `WPA_CHAT_PROVIDER=disabled`, `WPA_GEMINI_ENABLED=0`, `OMP_NUM_THREADS=1` and `OPENBLAS_NUM_THREADS=1`. Pytest's existing fixture places each process in its own temporary database.

```sh
python -m pytest -q tests/test_security_isolation.py tests/test_staffing_optimizer.py \
  tests/test_workforce_changes.py tests/test_named_schedule_repair.py tests/test_studio_stability.py
```

All receipts are under `outputs/local-evidence/workforce-ai-security-and-privacy/`.

| Receipt | Scope |
| --- | --- |
| `independent-origin-baseline.json` | Exact archived source hashes, origin and Host response codes and state deltas |
| `independent-origin-baseline-simple.json` | Browser-compatible empty form with an untrusted Origin |
| `independent-origin-resource-after.json` | Host and Origin rejection without mutation, source hashes and measured over-limit role input |
| `independent-profile-canary.json` | No-egress canary result, provider state and checked surfaces |
| `independent-tests-final.log` | 175 tests and two subtests in the focused combined regression |
| `independent-security-only-final.log` | Dedicated independent security suite on the final patched source |

Additional expenditure for this review was **$0**. All data and credentials used in probes were synthetic.
