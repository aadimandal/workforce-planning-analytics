# Release validation

The application checkpoint is `f31a9d971ed0401c9b65de0161f69179f240aef0` on `feat/edelman-local-intelligence`. The base `5c0281bd74c68e474c299698075c291c3b60f324` and previous branches are preserved. Research helpers and this dossier are committed separately. Tests use macOS 27.0.1 arm64, Python 3.12.14, Node 24.11.1, Playwright 1.65.1 and local Chromium. Python reused an isolated offline-installed virtual environment and the browser snapshot installed matching npm packages from a local cache. No hosted workflow was invoked.

## Analytical and product checks

- The full Python regression passed **892 tests and 25 subtests** in 143.62 seconds. The run recorded 7,506 warnings, including existing time-series convergence and dependency deprecations. The production frontend build passed and all **22 JavaScript tests** passed.
- Development Chromium passed **23/23** workflows in 82.07 seconds and the built app passed **5/5** production workflows in 8.17 seconds, with no skipped, unexpected or flaky outcomes. Acceptance thresholds are unchanged. The cycles include the original bakery, named weekend and historical-window counterexamples, North forecast reuse, and the new read-only repair comparison.
- The 134-case safety gate passes the new location and headcount boundaries, direct staffing-capacity cases and the established intent restrictions. Existing exact pay and protected assignment tests remain part of the complete Python suite.
- The historical 112-request rules replay passed 111 with zero wrong plans observed. Full April remained withheld because observations ended April 26. The synthetic studio demo returned a byte-identical result receipt to the previous competition checkpoint.
- The frozen 24-instance frontier matched 119 independent enumerated results. The separate 30-case restricted external INRC-II replay matched current product MILP and exact network flow on the original source bytes.
- The focused Chromium frontier workflow compared wages and edits from the actual chat review and verified that no candidate unapproved schedule was created. An explicit $331.25 comparison preserved the required coverage and other protected assignment. The one-edit limit was infeasible.
- The three model tags passed the same 12 operational cases after the targeted safety repairs. The frozen pre-fix evidence remains in the comparison folder. The audited co-load test used the preserved baseline application, whose local model transport is unchanged, and tested all three installed tags while the real React and FastAPI application handled the coffee workload.
- The source cache exclusion is covered by Git's existing outputs rule. No model layers, model downloads, SQLite workspaces, experimental customer histories or credentials are tracked. The loopback socket audit covers the test app workload specifically. It is independent of cloud-off attestation from the local inference daemon.
- Linux, Windows, a live Gemini Free project, consented study participation and business shadow operation remain pending.

## Reproducing the test environment

Use the [existing independently runnable setup](../edelman-research-and-impact/acceptance-and-demo.md), then choose the correct local cache and cloud-off runtime only for model tests. Start every acceptance pass with one new SQLite file. The browser acceptance uses its original timeout configuration. The code package can execute with the model provider disabled and with no model weights.

## Evidence inventory

Raw evidence is kept out of Git under `outputs/local-evidence/edelman-local-intelligence/`.

| Directory or receipt | Contents |
| --- | --- |
| `model-installation.json`, `*-registry-manifest.json`, `coload*.json` and `coload-network.jsonl` | Exact source and installed bytes, loaded model, context, pressure, timing, runner RSS and socket classes. |
| `comparison/` | Separate frozen development and held artifacts, 216 uncached local generations, frozen app replay and release checkpoint diagnostic replays, summary and source hash. |
| `compiler-historical-after.json`, `compiler-*.log`, `safety-final.log` | Wage and availability trace, familiar regressions, exact source binding and separate scope safety probes. |
| `frontier/` and `inrc2-current.json` | Independent exhaustive calculations and costs, 60-worker stress case, revised browser workflow and exact external parity. |
| `python-full.*`, `javascript.log`, `build.log` and `browser-*` | Fresh test receipts from the engineering checkpoint. |
| `historical-dialogue-rules.json`, `studio-demo.json` | Previous workload and demonstration checks. |

Additional evaluation scope and evidence links are organized in the [dossier](README.md).
