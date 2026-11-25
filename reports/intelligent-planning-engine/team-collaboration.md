# Team collaboration

[Shared checkpoint on GitHub](https://github.com/aadimandal/workforce-planning-analytics/tree/feat/workforce-ai-platform) · `3ce5d4a7fa86cbe89f054a5f3ce6571fda0ebab0`

Workforce AI is the Purdue INFORMS competition project. This checkpoint builds on Cole and Nivedita's original chat branch. The product now opens in a conversational workspace with a reviewed business configuration, spreadsheet inspection and mapping, protected numerical answers, immutable planning results, verified Excel downloads, and restart-safe workspace and chat history. The optimization fixes and independent oracle established during the analytical audit are included. The bundled examples use synthetic records. [Product handover](../workforce-ai-platform/README.md)

## Get the shared checkpoint

Sign in to GitHub with an account that already has access to the private repository.

```sh
git clone https://github.com/aadimandal/workforce-planning-analytics.git
cd workforce-planning-analytics
git fetch origin
git switch --track origin/feat/workforce-ai-platform
```

If you already have a local tracking branch, run `git fetch origin`, `git switch feat/workforce-ai-platform`, then `git pull --ff-only`. A single-branch clone can add this named branch with `git remote set-branches --add origin feat/workforce-ai-platform` before fetching. For GitHub CLI authentication, run `gh auth login -h github.com` and `gh auth setup-git`.

## Run and test locally

Use Python 3.12 and Node.js 24. The production build serves the interface and API from the same loopback address.

```sh
python3.12 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt -r backend/requirements.txt pytest
npm --prefix frontend ci
npm --prefix frontend run build
python -m uvicorn backend.main:app --host 127.0.0.1 --port 8000
```

Open [the local planner](http://127.0.0.1:8000). PowerShell users can activate with `\.venv\Scripts\Activate.ps1` and use `npm.cmd` if script execution is restricted. For live frontend development use the running API plus `npm --prefix frontend run dev -- --host 127.0.0.1 --port 5173 --strictPort`. Keep a local SQLite database at the default ignored path `outputs/local/workforce.sqlite` or set a private `WORKFORCE_AI_DB` path.

The deterministic planner runs without a model. For Ollama, install an approved local model, run Ollama on loopback, and start FastAPI with `WPA_CHAT_PROVIDER=ollama`, `WPA_CHAT_MODEL` set to your installed tag, and `WPA_CHAT_BASE_URL=http://127.0.0.1:11434/v1`. Use the built-in planner for the fastest baseline check. The 1.5B model in the original replay produced invalid or absent tool calls, so application success depended on fallback there. [Assistant evidence](../workforce-ai-platform/assistant.md)

For example, with `qwen2.5:1.5b` already installed, start `OLLAMA_HOST=127.0.0.1:11434 ollama serve` in a separate terminal. Confirm the exact model name with `ollama list`, then start a new FastAPI process.

```sh
WPA_CHAT_PROVIDER=ollama WPA_CHAT_MODEL=qwen2.5:1.5b \
WPA_CHAT_BASE_URL=http://127.0.0.1:11434/v1 \
python -m uvicorn backend.main:app --host 127.0.0.1 --port 8000
```

Try the [synthetic coffee walkthrough](../workforce-ai-platform/README.md#manager-walkthrough), or run `python examples/inference_workflows.py --api http://127.0.0.1:8000 --explorer` for the restaurant example and `python -m examples.benchmark_workforce_cases --out outputs/industry-cases` for the seeded benchmarks.

```sh
python -m pytest -q
npm --prefix frontend run build
npm --prefix frontend test
cd frontend
npx playwright install --only-shell chromium
npm run test:e2e
```

## Work through pull requests

Start from the published checkpoint and name your personal branch with a prefix the team can recognize.

```sh
git fetch origin
git switch -c your-name/short-task origin/feat/workforce-ai-platform
```

Push your personal branch when it is ready for review. Open a pull request with base `feat/workforce-ai-platform` and attach test evidence and a short description of any changed constraints or expected outputs. Agree on integration with the team before merging. Check the base again before updating a PR. Forward-only pulls and separate personal branches protect shared work. Share only approved fixtures and scrub output before attaching logs.

## Development standards

- Give API requests and results typed, versioned contracts. Keep authorization and business validation in the backend.
- Treat SQLite upgrades as additive or explicitly migrated. Test a fresh database, an existing database, and a restart. Keep session data, workspaces, uploads, credentials and generated state outside Git.
- Keep React workflows accessible by keyboard. Reflect actual execution status and preserve the distinction between preview, approval and completion.
- Keep numerical results derived from immutable, scoped planning runs. A changed assumption creates a new run with provenance. Compare equivalent periods and use the same authoritative values in the assistant, result views and workbook.
- Describe mathematical objectives, constraints, shortage units and status clearly. Add independent counterexamples or an oracle when changing the optimizer. Use chronological, leakage-safe forecast tests and keep unfavorable results.
- Include focused tests for affected boundaries and rerun inherited workflows. Keep commits scoped to a reviewable change and document how to reproduce the evidence that supports it.
