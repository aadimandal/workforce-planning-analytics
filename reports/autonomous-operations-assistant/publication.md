# Team publication readiness and independent acceptance

The November 25, 2026 read-only GitHub check reported 14 branch heads. The private team checkpoint is `feat/workforce-ai-platform` at `3ce5d4a7fa86cbe89f054a5f3ce6571fda0ebab0`. The remote teammate branch `feat/ai-chat-redesign` remains at `9ed90bc9747f633192ab58defa373fc7680243af`. The hotfix, integrated management branch, and autonomous development branch were absent from the remote listing. The source audit below covers the exact hotfix and management tips. A later commit requires a new outgoing-object audit before publication.

The owner still needs to confirm the $0 GitHub Actions budget, disable automatic hosted workflows, and authorize publication. The repository workflow currently declares both `push` to `main` and `pull_request`. Local source patches are ready for private transfer by an authorized repository owner. No GitHub write or publication occurred. [Workflow declaration](../../.github/workflows/tests.yml)

## Outgoing Git objects

| Exact tip | Commits | Trees | Unique blobs | Uncompressed blob bytes | Largest blob |
| --- | ---: | ---: | ---: | ---: | ---: |
| Hotfix `b12e5030630acdee6ab46243acc5e329c973ac8e` | 3 | 21 | 20 | 243,619 | 24,778 bytes |
| Management `6bc6da3adc3548140037d17979e5b464805a3fb7` | 6 | 44 | 107 | 2,111,341 | 157,875 bytes |

The conservative boundary was `git rev-list --objects --no-object-names <tip> ^<published-sha>`. Every newly reachable object was read with `git cat-file --batch`, including intermediate blobs superseded by later commits. The audit recovered each outgoing blob's changed-path aliases from every commit and checked path categories, credential-shaped payloads, email strings, and recognized binary signatures. No credential candidate, new dataset, database, uploaded file, model weight, raw conversation evidence, dependency tree, or temporary build artifact was found in either range. The only six binary blobs were synthetic report PNGs. Each contained only `IHDR`, `IDAT`, and `IEND` chunks and passed visual review. The one distinct outgoing Git author in each range already appears in the published ancestry. Existing author headers and teammate attribution were preserved. Automated signature checks and manual review establish the scope of this audit.

The audited transport is `Workforce AI Team Source.zip` in `/private/tmp/edelman-autonomous-publication/`. It contains the separate hotfix and management mboxes, one test-only reload patch, a replay receipt, source hashes and Linux instructions. The hotfix reconstructed the complete target tree `ccb0aa93abd96ecfe2ee28dc1de0eb3ae74b9b06`. The management patch reconstructed the 307 source files byte for byte, excluding the six inspected synthetic report PNGs. Its source-only tree is `b0b865a7754d898280ad02828229c2313d18d7aa`. Each patch was applied using `git am` in a fresh temporary repository materialized from the exact published tree. The test overlay additionally verified against the integrated test blob. The inspected ZIP contains no runtime databases, whole evidence archive, raw test trace, screenshot, uploaded record, or model file. The ZIP SHA-256 is `ff4caaf2450715009f7f884ec956f4f89cc8d26d71467a9ea1a2b10260b8ef8c`.

## Spreadsheet reload root cause

The exact hotfix spreadsheet test failed **5 of 20** fresh runs on macOS arm64 Chromium. All five failures were at the assertion reporting zero recorded requests immediately after the response waiter returned. The browser trace shows two separate document lifecycles. The previous document starts a post-activation `POST /api/chat/intro` before the test arms the reload request observer. The URL-only response waiter, armed just before reload, can consume that earlier response. The test then asserts that it saw a new request even though the waiter has already resolved against the old document.

Across the five failures the old intro began 18.185–31.105 ms before the reload and completed 4.264–25.554 ms after it began. Two traces captured a later successful intro starting 244.097 and 265.544 ms after reload. Their later success and the application’s separate restoration checks support a test synchronization race. Dataset persistence remained intact in the checked traces. The integrated branch already contains the corrected waiter inherited from `633904fe601fb65a14bc7f1239ea2511bcad6887`. It first drains the activation response, then requires a reload response belonging to an observed POST. It keeps the assertions for the restored dataset and configuration and for Active demand. The integrated test passed **20/20** repetitions. The same test-only correction, applied to the exact hotfix in a separate snapshot, passed **20/20** repetitions. The original hotfix branch is preserved. `published-reload-check.patch` is the verified overlay for that branch.

Raw and sanitized comparison evidence lives in `/private/tmp/edelman-autonomous-publication/`. `hotfix-repeat.json`, `integrated-repeat.json`, and `reviewed-repeat.json` contain per-test results. `spreadsheet-failure-chronology.json` records normalized event timings and status codes from all five failures and omits local runtime state. The source package stays separate from this evidence.

Fresh validation of the exact hotfix plus the test-only overlay passed **331 Python tests and 25 subtests** in 124.77 seconds, **22 JavaScript tests**, the frontend production build, **16 Chromium workflows** and **two tests against the built production app**. Those production runs covered Nivedita’s conversational cases and the spreadsheet reload test. All **four** local sample CLI jobs completed. The historical sample reported 15 passes, 15 informational checks and one warning. Tests reused the already isolated local Python and JavaScript installations. Python reported 4,719 warnings. Both browser configurations used port substitutions in the scratch checkout only.

## Nivedita’s Linux acceptance

Actual hosted CI was outside this run. These tests ran on macOS arm64. Windows and Linux acceptance remain pending until a teammate records a real run on those systems. Use Python 3.12, Node 24 and a clean clone with enough space for Chromium, virtual environments and dependencies. Use a fresh SQLite file in a local temporary directory. Run each patch track from the exact published SHA in its own clone or worktree. The hotfix instructions below assume the authorized owner has privately provided the package.

```sh
git status --short
git switch -c team-review-intent 3ce5d4a7fa86cbe89f054a5f3ce6571fda0ebab0
git am /absolute/path/to/published-intent-hotfix.mbox
git apply --check /absolute/path/to/published-reload-check.patch
git apply /absolute/path/to/published-reload-check.patch
python3.12 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt -r backend/requirements.txt pytest
python -m pip check
npm --prefix frontend ci
npm --prefix frontend run build
npm --prefix frontend test
(cd frontend && npx playwright install --only-shell chromium)
scratch=$(mktemp -d)
export WORKFORCE_AI_DB="$scratch/workforce.sqlite" WPA_CHAT_PROVIDER=disabled
export OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1
python -m pytest -q
npm --prefix frontend run test:e2e
npm --prefix frontend run test:e2e -- e2e/studio.spec.ts --grep 'spreadsheet handoff' --repeat-each 20
python -m uvicorn backend.main:app --host 127.0.0.1 --port 8000
```

Install missing local Chromium system libraries via the Linux package manager when needed. The browser tests launch on ports 15173 and 18000. Launch the production build after that suite closes its servers and open [the local application](http://127.0.0.1:8000).

1. Ask “I run a bakery, plan staff for Christmas week.” Verify a wrong-workspace or unavailable-dates response and an empty artifact list.
2. Ask “Schedule Maria and John only on weekends.” Verify the named employee constraint is acknowledged and no anonymous schedule or workbook is offered.
3. Ask “Last week” using the built-in April fixture. Verify the reply states April 20–26, 2026 and the April 26 observation cutoff. Ask a supported anonymous workforce question afterward and verify a valid result opens.
4. Upload a synthetic spreadsheet and confirm its quantity mapping. Reload, reopen it from Data library, build demand and activate. Reload again and verify Active demand and the original mapping recover. Repeat the focused gate twenty times.
5. In a second worktree, apply the management mbox from the published SHA. Run the same dependency and regression commands and the [documented management lifecycle](../complete-workforce-management/roster-workflow.md#reproducible-synthetic-lifecycle). Compare paid minutes, exact retained amounts and protected assignment identity before comparing any editable solver tie. [Numerical and platform protocol](../complete-workforce-management/validation.md#teammate-acceptance)
6. Record exact commit or patch tree, OS architecture, Python, Node, dependency versions, Chromium version, success and failure counts, and fixture-level results. Keep database files and uploaded records local. A passing Mac run does not establish acceptance on Linux or Windows.
