# Local security architecture and threat model

The evaluated release is a local Decision Studio for one trusted operating-system user and browser profile. The browser sends reviewed fields to FastAPI on loopback. The API authorizes a cookie digest against workspace grants, validates source revisions and typed requests, and writes transactional SQLite records. Forecast and solver code consume validated business data. Independent reconciliation precedes saved decisions and manager authorization. The built application is served from `frontend/dist`. Raw uploads are SQLite blobs outside that public directory.

```mermaid
flowchart LR
  U[Manager browser and untrusted file contents] --> B[Host, origin and request-size boundary]
  B --> A[Session grant and workspace authorization]
  A --> V[Typed scope and source revision review]
  V --> P[Bounded CSV or XLSX parser]
  V --> M[Forecast and mathematical optimization]
  P --> D[Private local SQLite]
  M --> R[Independent reconciliation]
  R --> C[Explicit manager approvals]
  C --> D
  D --> E[Literal-text Excel and downloadable results]
  V --> L[Optional loopback model in a separately enabled profile]
```

Employee IDs, names, eligibility, availability, wage assumptions, approved commitments and financial obligations require confidentiality and integrity. Uploads, conversation history, source definitions and computed workbooks can reveal business information. Session cookies and transfer codes grant access. Model credentials, if configured outside this release, require server-side protection. Solver time, disk space, memory and browser responsiveness are availability assets.

STRIDE is used to map spoofing, tampering, repudiation, disclosure, denial of service and privilege escalation to each boundary. A malicious external page can attempt localhost requests or DNS rebinding. An uploader can supply executable instructions, false data, pathological XML or formulas. A browser session can substitute another workspace's identifiers. A local provider can return hostile tool calls. A dependency can execute in the application's operating-system account. A manager can accidentally approve the wrong scope. Realistic mitigations differ for these actors.

| Boundary | Existing control and tested responsibility | Limits |
| --- | --- | --- |
| Browser to API | Loopback launch, allowed Host/Origin, Fetch Metadata rejection, request buffering and limits, JSON or multipart request types, cookie grant checks. React renders plain values. CSP restricts scripts, connections, framing and objects. | Native applications and processes running as the same OS user can forge browser headers. A trusted localhost application shares a sensitive host security boundary. |
| Session to workspace | Random bearer cookie, stored digest, HttpOnly, SameSite=Lax, per-workspace grants, authorized IDs and filtered SQL. Transfers expire and are single use. | This is browser possession-based local access. Shared hosting needs genuine authentication, identity lifecycle, role policy, TLS and independent review. |
| Untrusted upload to parser | CSV/XLSX allowlist, archive and XML preflight, bounded records and text, values-only spreadsheets, no extraction to a user pathname, reject before state replacement. | Business truth still requires manager validation. Parser memory and third-party library defects remain possible inside bounded inputs. |
| Chat or model to analysis | Team profile bypasses providers server-side. Typed tool arguments and approved-source scope require validation. Guided drafts retain unresolved language and separate explicit scope selection. | A coherent malicious business requirement can still be entered by the authorized manager. Optional provider classes remain source code outside the sealed team mode. |
| Analysis to approved result | Hard caps, availability and skills, commitment reconciliation, source/version guards and separate approval fingerprints. Time-limited unresolved solves cannot become proved optima. | Model validity, demand error, omitted employment provisions and use outside supported scope need operational review. |
| SQLite to export or deletion | Parameterized values, fixed internal query identifiers, transactions, FK cascades, immutable approvals/runs, file permissions and literal strings in Excel. | Filesystem encryption is supplied by the OS. Exports and backups have independent lifecycles. |

The application has no runtime shell, arbitrary SQL or general filesystem tool exposed to the assistant. Configuration files and uploaded text cannot grant those tools. There are no runtime WebSocket routes. The Vite development server's local reload socket is outside the production deployment. Browser assets and fonts are local. Loopback HTTP omits a TLS/HSTS claim. Optional connectors and research examples are outside the supported business-data workflow.

This threat model uses OWASP ASVS 5.0 and the 2025 GenAI risks to guide local tests. It covers a defined application deployment and has no certification status. [OWASP ASVS](https://asvs.owasp.org/) · [OWASP GenAI risks](https://genai.owasp.org/llm-top-10/)
