# Secure local launch and review boundary

Use Python 3.12, Node.js 24 and a private operating-system account. Start from the audited source ZIP, verify its SHA-256 and read `TEAM-CANDIDATE.json` for the full commit and file checksums. The package contains synthetic inputs in `team-fixtures/`, source and acceptance instructions. Install dependencies from trusted sources on the operator's authorized network. This activity is distinct from application runtime traffic.

```sh
python3.12 -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade 'pip>=26.2'
python -m pip install -c reports/workforce-ai-security-and-privacy/validation-constraints.txt \
  -r requirements.txt -r backend/requirements.txt pytest tzdata
python -m pip check
npm --prefix frontend ci
npm --prefix frontend run build
export WPA_DECISION_STUDIO_ONLY=1 WPA_CHAT_PROVIDER=disabled WPA_GEMINI_ENABLED=0
export WPA_GEMINI_FREE_TIER_VERIFIED=0 OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1
export WORKFORCE_AI_DB="$PWD/outputs/security-review/workforce.sqlite" PYTHONPATH="$PWD/src"
python -m uvicorn backend.main:app --host 127.0.0.1 --port 8000 --no-proxy-headers
```

Open `http://127.0.0.1:8000`. On Windows PowerShell, create the environment with `py -3.12 -m venv .venv`, prepend `.venv\Scripts` to PATH, use `npm.cmd`, and assign the same settings through `$env:NAME = "value"`. Use the complete [Windows and Linux acceptance instructions](../edelman-external-validation/teammate-acceptance.md) with this release's security constraints and installer prerequisite. OS and browser checks on this machine do not establish an independent Windows or Linux result.

The providers endpoint reports both providers disabled and `rules` as default. The browser is the application interface. A local cookie grants access to workspaces, so use a private browser profile. Sharing a server between users requires genuine identity and authorization design, TLS, account revocation and a new security assessment. Binding to a LAN interface is outside the assessed profile. The UI's model choices cannot override the team mode enforced by the server.

For the source-only test suite set `PYTHONPATH=src`, keep providers disabled, and run `python -m pytest -q`. For the built browser checks use `npm --prefix frontend run test:e2e -- --config=playwright.security.config.ts` after installing the local Chromium test browser. The security browser configuration starts a disposable database. The original [eight-step synthetic acceptance](../edelman-external-validation/teammate-acceptance.md#independent-first-use-tasks) still checks the $315 floor, $320 approved roster, $355 repair and exact cancellation pay. Real staffing decisions require explicit manager review and the partner's existing authorization process.

The server rejects foreign browser origins, unapproved Host names, unsupported request types and over-limit bodies. Requests without a browser Origin remain available to local scripts and direct API clients, which must hold workspace access. This is appropriate for an owner-operated local tool. Malware, a privileged browser extension or another process running as the same OS account can circumvent browser boundaries and read local files. Protect the account, device, exports and backups accordingly.
