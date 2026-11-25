# Zero-cost multi-model intelligence

The production recommendation is the verified compiler and local structured routing with Qwen2.5 1.5B where installed. The model proposes an operation. The validated request supplies scope, approved requirements and authorization. The current forecasting, optimization and financial engines compute every reported numerical result. The built-in planner remains available without any model.

## Application behavior

| Path | Policy and result |
| --- | --- |
| Existing approved results, direct review, acknowledgments and workbook retrieval | Use server evidence and deterministic workflows. |
| Ollama | Require loopback HTTP, a daemon reporting cloud disabled, an installed nonremote model with completion capability, and verified operation proposals. Users can select a local model in Settings. |
| Gemini Free sample | Require server enablement, operator attestation of an unbilled Free project, an allowlisted key/model configuration, explicit per-request selection, the built-in synthetic source and an exact eligible sample question. Send one static sample question, the common system routing prompt and operation schema. |
| Model failures | Map quota, authentication, transport, malformed output and unsupported proposals to status. Quota responses pause external attempts for 60 seconds. An invalid credential pauses them until restart. Concurrent external attempts use the local fallback. |
| Ambiguous monetary or multi-location requests | Require an exact, confirmed cap before solving. Validate native comparison metric and site coverage. Ask for clarification where the supported path cannot represent the request. |

The monetary discovery set exposed 11 incorrect ordinary cost plans for requests that intended a cap. After the guard change those requests produced no ordinary cost plans. The ten positive new phrasings still need clarification. An offline trace reproduced the inherited native path that accepted a different metric in a site comparison. Native comparisons now require the requested operation and validated location coverage. The settings interface defaults to local processing. [Guard and benchmark results](zero-cost-formulation-results.md) · [Native validation](../../backend/chat/agent.py)

The provider catalog is a metadata lookup. Local choices persist on the browser. Gemini selection resets on reload or workspace switch and preserves the chosen local fallback. External processing receives neither business data nor saved history. The browser sends preferences and status. Credentials remain server-side and provider error bodies stay out of chat and logs. Adding or disabling a provider preserves the conversation source. Explicit model preferences are part of turn idempotency, so changing the external choice creates a new retry identifier. Both structured adapters use the common operation schema. The experimental broader formulation schema remains outside the live planning path. [Model policy](../../backend/chat/model_policy.py) · [Settings UI](../../frontend/src/assistant-model-settings.tsx)

## Setup and operating boundary

Start the already installed Ollama daemon on loopback with cloud access disabled.

```sh
OLLAMA_NO_CLOUD=1 OLLAMA_HOST=127.0.0.1:11434 ollama serve
```

On Windows set the equivalent environment variables before starting Ollama. Restart an existing daemon after changing configuration. The backend requires `GET /api/status` to affirm `cloud.disabled: true`. A server without the endpoint uses the built-in planner. The application trusts its local daemon to report state, verifies the selected manifest and does not pull weights. `WPA_CHAT_PROVIDER=disabled` keeps the built-in planner. Former paid provider modes are unavailable through application configuration. [Ollama local-only instructions](https://docs.ollama.com/faq#how-do-i-disable-ollamas-cloud-features) · [Ollama SDK status call](https://github.com/ollama/ollama/blob/main/api/client.go#L2094)

Gemini passed mocked configuration and transport tests and remains disabled by default. A verified, unbilled developer project and explicit authorization are required for any live test. The verification flag records the operator’s check. The application cannot infer billing tier or current project quota from an API key. [Free model eligibility, limits, terms and setup](free-gemini.md)

## Experimental decision

The host has one eligible installed model. The controlled response-format comparison found that a typed review card recovered more fields but proposed review on every unsupported prompt. Neither raw format became a production authority. First test the exact Qwen3 4B download if approved. A separate-family Gemma 4 E2B or smaller Granite 4 3B comparator can follow using the same held cases, guards and resources. Repeat memory measurements with a live browser and a concurrent planner workload before recommending a bigger production default. [Model inventory and exact resources](zero-cost-local-models.md) · [Frozen protocol](zero-cost-formulation-protocol.md) · [Raw model and guarded results](zero-cost-formulation-results.md)

The optimization, adaptive repair, external validation, comparative usability and pilot protocols remain part of the competition work. The new results strengthen the language safety gate. Verified improvements in broad formulation accuracy, manager effort and business outcomes remain open. [Competition research dossier](README.md)

## Verification

On macOS 27.0.1 arm64, the engineering checkpoint `aba302343a8b61e8373afd8390aa78f1870bf43b` passed 849 Python tests and 25 subtests, 22 JavaScript tests, 23 development Chromium workflows and five workflows against the production build. The two assistant settings workflows ran in both browser modes with mocked provider catalogs and responses. The 19 Gemini transport tests used mocked HTTP. The earlier studio demo produced exactly the same result receipt on the earlier and current commits. The browser snapshot matched all 21 changed engineering files. Linux and Windows execution remain pending.

The raw protocol, live generations, hardware and model receipts, comparative routing snapshots, build logs, JUnit and browser JSON, and unchanged studio demo are in the local Git-ignored directory `outputs/local-evidence/edelman-research-and-impact/zero-cost/`. The local Ollama daemon stopped after the live replays. No external inference, model download, payment configuration, hosted workflow or remote write was performed.
