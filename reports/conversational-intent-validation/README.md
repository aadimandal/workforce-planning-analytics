# Conversational intent validation hotfix

Purdue University INFORMS Edelman competition project · Faculty advisor Professor Prateek Jaiswal

This local hotfix starts from the published Workforce AI checkpoint `3ce5d4a7fa86cbe89f054a5f3ce6571fda0ebab0`. It addresses Nivedita’s independent QA findings against that version. The replay used a synthetic gym workspace and observed data through Sunday, April 26, 2026.

## Reproduction and correction

| Exact request | Published API response or operation | Corrected behavior |
| --- | --- | --- |
| “I run a bakery, plan staff for Christmas week” | Returned the selected gym’s April 27 to May 3 role-capacity plan and workbook. It reused the existing dashboard run. | Identifies the workspace mismatch and the December 21 to 27 request outside the available forecast window. No plan or workbook is returned. |
| “Schedule Maria and John only on weekends” | Created an anonymous weekend schedule with 16 shift lines and exposed its workbook. | Identifies named employees and the recurring availability restriction as unsupported. No plan or workbook is returned. |
| “Last week” | A fresh standalone turn returned a generic planning clarification. Calling the date helper directly or saying “How much demand last week?” produced April 13 to 19. That response said “Observed demand at all.” | Resolves April 20 to 26, reports 1,400 observed units in the synthetic replay, and states the observation cutoff and historical date basis. |

The original keyword parser chose an analytical operation before checking all material requirements. It did not bind the supplied business type or employee identities to the selected planner. The date helper subtracted seven days when the last observation was on Sunday instead of accepting the just-completed week. The chart scope treated the internal value `all` like a location name. The published browser also directed any business-introduction prefix straight to setup, which could leave the planning portion of a mixed request unaddressed. A combined business introduction and planning command now reaches the same guard as a direct API request.

## Execution boundary

The guard records a disposition for business and workspace scope, dates, locations, roles, named assignments, employee rules, protected commitments, financial caps, service objectives and the operation. It runs before combined workflows, deterministic planning and provider tools. The operational preview has a fixed-scope check for unsupported changes. Both refusals and clarifications carry no analytical run, facts, chart or workbook. Valid anonymous schedules and historical queries still work without a model. Model-proposed dates, locations or assumptions cannot replace the manager's resolved scope. Built-in planning can answer a fully resolved request when a model fails to supply a valid proposal.

`GET /api/chat/intro` exposes capability metadata for this checkout. Named assignment, approval and protected named commitments are unavailable in this version. The operational preview reports configured conditional queue metrics. Arbitrary hard service thresholds, recurring individual availability and hard wage caps require capabilities beyond this published hotfix.

Four additional probes after the first hotfix implementation exposed alternate wording for recurring availability, a named holiday paired with a relative week, a different business demand source, and an unknown qualified location paired with a known one. Each returned an unrelated plan before the second checkpoint. Retesting returned no result or workbook in any of the four cases. Scope checks also cover direct wage, shift and work-hours questions about a named person or a missing location. A literal follow-up for a valid role keeps the prior metric, dates and selected location when there is a resolved previous turn. The same incomplete phrase on a fresh turn asks for clarification.

Date routing distinguishes a completed historical week, a wall-clock calendar week in the declared business timezone, the latest seven observed dates, the current historical week through the latest observation, and an explicit range. Bare “Last week” follows the latest observed date and labels that choice. `Next calendar week` uses the business calendar clock. Ordinary planning-relative periods retain their existing dataset-relative meaning and the result shows the exact dates. An explicit Christmas year takes precedence, with the next local Christmas used when there is no year. Named month requests use the full requested month and its explicit year. A month without a year asks for clarification, and named dates such as May 3 retain day-level planning. Missing observations on open dates produce a clarification. This checkpoint can establish observed dates, but it has no per-interval completeness manifest for the historic demo. It also retains a phrase-based deterministic language boundary.

## Local acceptance for Nivedita

Use Python 3.12 and Node 24 with the repository lockfile. Run the commands from this branch in an isolated checkout. The application is available on [local loopback](http://127.0.0.1:8000).

```sh
python3.12 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt -r backend/requirements.txt pytest
npm --prefix frontend ci
npm --prefix frontend run build
WPA_CHAT_PROVIDER=disabled WORKFORCE_AI_DB=/tmp/workforce-qa.sqlite python -m uvicorn backend.main:app --host 127.0.0.1 --port 8000
```

On Windows PowerShell, create the environment with `py -3.12 -m venv .venv`, use `.\.venv\Scripts\python.exe` and `npm.cmd`, and set `$env:WPA_CHAT_PROVIDER='disabled'` and `$env:WORKFORCE_AI_DB` before launching. On Linux the POSIX instructions apply, with the Chromium system libraries installed for browser automation. Windows and Linux were not available for execution in this sprint.

In the built-in synthetic workspace, submit each prompt in the table. For the first two, verify that no schedule, download or wage result appears. For “Last week,” verify the April 20 to 26 historical range and the phrase “across all locations.” Then ask “How many staff do I need next week?” to verify valid anonymous planning still works. For the complete related gate run `python -m pytest -q`, `npm --prefix frontend test` and `npm --prefix frontend run test:e2e` using a cached Chromium installation under the sprint's offline constraint. The file `tests/test_conversational_intent_validation.py` contains adversarial prompts in both built-in and mocked-provider modes, plus calendar boundaries and scope-preservation checks.

The release archive records fresh macOS arm64 Python, JavaScript, Chromium, production browser and sample CLI receipts.

The detailed handover preserves the exact API responses and local test receipts outside Git, including the original qualified historical reply and the repaired browser screenshot. The cached `qwen2.5:1.5b` Ollama model produced no accepted tool calls across five actual requests, with 762.17 ms median provider latency. The six-turn application replay passed its numerical and scope assertions. The eight guarded and deterministic historical checks reached no model. This result documents the calibration of the guard and limits of the small cached model. It does not generalize to unseen language, other models, or actual business outcomes.
