# Security and privacy release evidence

This local security branch starts from `e918cb2b21c7b0cccb9ec4dbb80fc8a3394311e1`. The original competition study remains bound to `34e154f97c093e9e3584442ad750d89c58b57f55`. The tested runtime uses a private local database, the model-disabled Decision Studio profile, and synthetic fixtures.

| Required deliverables | Evidence |
| --- | --- |
| Threat model, architecture, boundaries and risk priorities | [Threat model](threat-model.md) · [ASVS applicability and risk register](asvs-and-risk-register.md) |
| Credentials, dependency audit, SBOM and publication gate | [Credential and dependency assessment](credentials-and-dependencies.md) |
| Uploads, archive and XML handling, file transaction integrity, frontend and export safety | [File and export assessment](files-and-exports.md) |
| SQL, workspace access, prompt injection, no-egress tests, financial integrity and independent review | [Adversarial findings](independent-review.md) |
| Localhost, API limits, measured regressions and remaining limitations | [Release gate and remediation inventory](release.md) |
| Data inventory, privacy, retention, recovery and incident response | [Privacy and incidents](privacy-and-incidents.md) |
| Exact startup settings and supported scope | [Secure local launch](launch.md) |

The complete evidence directory is ignored `outputs/local-evidence/workforce-ai-security-and-privacy/`. It includes redacted scanner results, SBOMs, dependency advisory receipts, the generated 102-operation endpoint inventory, malicious-file baseline and remediated receipts, pytest output and browser traces from synthetic runs. External source research and public advisory queries transmit no repository or business contents. The report records unperformed tests and deployment conditions alongside the actual results.
