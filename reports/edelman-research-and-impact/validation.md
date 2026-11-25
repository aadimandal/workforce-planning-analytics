# Validation and reproducibility

The evidence was produced on November 25, 2026 using macOS 27.0.1 arm64, Python 3.12.14, Node 24.11.1 and Playwright 1.65.1 with the local Chromium headless shell. The environment used SQLite 3.53.1, FastAPI 0.165.0, SciPy 1.18.1, pandas 3.1.1, numpy 2.5.5 and openpyxl 3.1.5. A newly isolated Python environment installed from a local wheel cache and passed `pip check`. A separate npm installation used the existing lockfile and local cache. The production build and all 22 JavaScript tests passed. The local model service used the already installed Qwen2.5 1.5B and Ollama 0.40.18 via loopback with cloud access disabled.

## Engineering gates

- Core checkpoint `75c7c23` passed 810 Python tests and 25 subtests, all 21 dev Chromium workflows under the unchanged 15-second acceptance threshold, and three workflows on the built production frontend with FastAPI. The local team acceptance helper passed 37 named lifecycle, guard, approval, and recovery tests and inspected dependencies, startup, production assets, SQLite and live Ollama version.
- An independent code review then found unresolved relative dates, a scope inheritance issue for “on this schedule,” and an inherited shortage choice in the budget form. The subsequent patch attaches the exact verified schedule scope, requests an explicit date for “today” and “tomorrow,” and restores strict coverage by default on a new unqualified budget review. The new tests exercise selected and unselected sources, conflicting scope and two ambiguous dates.
- Final application checkpoint `20d7a6317abce99cd80e0a1a2d19bf492b40d0c1` passed 811 Python tests and 25 subtests, 22 JavaScript tests, the production build, 21 development Chromium workflows in 82.0 seconds and three production Chromium workflows in 6.8 seconds. The 137.74-second Python run recorded 6,790 warnings. The unchanged full coffee workflow took 35.1 seconds including setup, dashboard, follow-ups and protection comparison.
- The named solver oracle replay enumerated 120 small cases independently, yielding 58 proven optima, 62 infeasible instances and 51 exact uncapped minima. The external adaptation has separate CP-SAT and minimum-cost-flow receipts.
- Browser and application tests use synthetic inputs. The test receipt retains solver convergence/frequency and library deprecation warnings. The acceptance threshold remained fixed. Linux and Windows have instructions and owner assignments. Execution evidence is pending on both.
- The three exact independently supplied prompts are part of the browser acceptance: bakery Christmas week, named weekend-only Maria and John, and “Last week” against April observations. The application preserves the selected workspace, employee semantics and historical date boundary.

## Where to reproduce or inspect

| Receipt | Local output path below `outputs/local-evidence/edelman-research-and-impact/` |
| --- | --- |
| Environment and dependency install | `offline-install.log`, `python-environment.txt` |
| Full Python, two engineering checkpoints | `python-full.log`, `python-full.xml`, `python-final.log`, `python-final.xml` |
| Frontend build and JS | `build.log`, `javascript.log` |
| Timing, complete Chromium and built-app Chromium | `stability/` |
| Automated local acceptance on first engineering checkpoint | `acceptance-before-scope-guard.log` |
| Live guarded routing | `dialogue-manifest.json`, `dialogue-rules.json`, `dialogue-structured.json`, `dialogue-native.json`, `release-dialogue/` |
| Frozen 150 requests, guarded product and standalone model | `formulation-manifest.json`, `formulation-production.json`, `formulation-live.json` |
| Independent solver, exhaustive oracle and service results | `adaptive/` |
| External forecast and queue experiments, including pre-score failure | `external-forecast/` |
| Independent API checks | `judging/independent-targeted.log` |
| Coherent single-workspace demo and initial runner correction | `demo.json`, `demo-first-attempt.log` |
| Source inspection, assembly receipt and hashes | `source-audit.json`, `release-manifest.json`, `SHA256SUMS.txt` |

The plots and aggregate forecast data in the local evidence folder use the sources and licenses in the [external data report](external-forecast-results.md). The source archive contains tracked source and the project’s declared synthetic sample fixtures. Raw operational downloads, experiment outputs, models, databases, logs, and cached binaries are distributed separately or retained locally. The Git source freeze excludes new data and has no dependency on hosted CI or paid infrastructure. [Team acceptance instructions](acceptance-and-demo.md) · [Claims register](claims-register.md)
