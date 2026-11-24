# Local persistence and restart recovery

Workforce AI's FastAPI server stores the local planner in SQLite. Before this milestone, restarting the server discarded the workspace, session grants, uploaded data, completed runs and Excel bytes. A browser with its existing session cookie can now reopen its workspace, continue with the activated data and download the original workbook after a restart.

## Runtime and access

Start one Uvicorn worker on the loopback interface. The database defaults to `outputs/local/workforce.sqlite` under the repository. Set `WORKFORCE_AI_DB` to choose a different file before starting the server. The application creates the directory and database on first use. Pytest and the Playwright test server allocate temporary databases. Standalone Python planners still support their original in-memory workflow.

The server sets a random, HttpOnly, SameSite=Lax cookie with a 180-day lifetime. HTTPS requests also set the Secure attribute. The database retains only SHA-256 digests of cookie values and one-time transfer codes. A transfer grants a recipient access to one workspace and expires after ten minutes. Claiming it consumes it in the same transaction that grants access. A workspace ID or run URL alone cannot authorize a request. Conversations also check the session that owns their history. Transferring a workspace does not transfer another session's private conversations.

Use the same browser profile and hostname to resume work. Clearing the cookie or allowing it to expire removes that browser's access. An existing authorized browser can issue a transfer before access is lost. Local filesystem access can expose the database contents. Current operation relies on the host's OS account, file permissions and any volume encryption configured on that host. Organizational authentication, account recovery, encryption managed by the application, quotas and multi-worker job recovery remain future work.

## Stored records

| Records | Recovery behavior |
| --- | --- |
| Workspace and grants | Restores display name, active dataset, revisions, candidate generation, replacement status and authorized sessions. |
| Business configurations | Saves versioned JSON snapshots for validated basic configurations, approved operational policies and confirmed intake requirements. Concurrent edits to a basic configuration use an expected version. Dataset activation accepts an optional expected configuration version for clients that have loaded one. |
| Source uploads | Stores original bytes, filename, selected worksheet, generation and SHA-256. Raw values for mapping remain separate from the prepared analytical table. |
| Validated demand | Stores columns, complete values and explicitly typed datetime columns, plus preparation settings, source mapping where relevant, original hash, content fingerprint and preview. Historical runs remain available when the active file changes. |
| Operational analysis | Restores proposals, approvals, declared observation spans, prepared sources, selected datasets and completed preview inputs. A restored operational dataset can generate a new preview. |
| Runs and artifacts | Stores immutable manifest JSON, full results, forecast selection and original workbook bytes. The manifest contains the exact policy, data fingerprint, forecast settings, solver metadata, scope and parent when applicable. Workspace-scoped results include both basic and operational runs. A SQLite trigger rejects updates to completed runs. |
| Jobs and scenarios | Restores job status, completed results and scenario references. On server start, any queued or running job becomes interrupted with an instruction to retry. The worker cannot resume a partially completed solve. |
| Conversations and attachments | Routers store session- and workspace-scoped turns, conversation state, inspected attachment bytes and confirmed mappings in the same database. Shareable V1 mapping presets remain session-owned. A mapping actually applied to a raw dataset is captured with that dataset. |

Writes use SQLite transactions with foreign keys enabled. A group of operational scenario runs and its source preview commit together. Matching requests in one process share the in-flight basic solve. After a restart, a completed request with the same owner, inputs, scope, settings and runtime versions resolves to the saved run. A new plan's original dataset can remain in storage after a later replacement. A workspace deletion cascades to its uploaded records, prepared data, runs, generated workbooks, jobs, grants, transfers, attached files and conversations. Separate backups keep their own copies.

## Workspace API

| Method and route | Contract |
| --- | --- |
| `POST /api/workspaces` | Optional body `{"name":"Downtown"}`. Creates the workspace and session grant atomically. |
| `GET /api/workspaces` | Returns `workspaces` visible to the session. |
| `GET /api/workspaces/{id}` | Returns workspace state, `config`, `config_version` and a compact active basic `dataset` description. Operational datasets use the operational routes. |
| `PATCH /api/workspaces/{id}` | Accepts a `name` with 1–120 nonblank characters after trimming. |
| `PUT /api/workspaces/{id}/configuration` | Validates `config` and `expected_version`. A stale edit receives HTTP 409. A workspace with no saved basic configuration starts at version 0. |
| `GET /api/workspaces/{id}/runs` | Returns run IDs, kinds, scopes, dates created and parent IDs, newest first. Read the full result or exact workbook through `/api/runs/{run_id}` or its `/workbook` route. |
| `DELETE /api/workspaces/{id}` | Deletes the workspace and dependent records in one transaction. An authorized grantee has permission to delete. A successful request returns HTTP 204. |

## Backup and restore

Use SQLite's backup API for a consistent snapshot of a running database with write-ahead logging. Copying only the live `.sqlite` file can miss committed changes in its WAL. Keep the backup on an access-controlled device. The following script accepts the source database path and a new backup path as its two arguments.

```python
import os
from pathlib import Path
import sqlite3
import sys
from contextlib import closing

source, target = map(Path, sys.argv[1:3])
if not source.is_file():
    raise SystemExit("Source database does not exist.")
os.close(os.open(target, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600))
with closing(sqlite3.connect(source)) as live, closing(sqlite3.connect(target)) as backup:
    live.backup(backup)
    assert backup.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
```

Stop the server, point `WORKFORCE_AI_DB` to a private working copy of the snapshot, and restart with the same browser and hostname. The snapshot restores the grants present when it was taken. Deleting a workspace in a later database does not revoke grants inside an independently restored backup.

## Verification

Run `python -m pytest -q tests/test_local_persistence.py` with the project dependencies installed. The test launches two sequential Python interpreters against an isolated SQLite file. The first creates synthetic shop and restaurant workspaces, validates input, activates both planning models and saves workbooks. The second checks session recovery, workbook byte hashes, completed and interrupted jobs, basic request reuse, an operational forecast from restored inputs, workspace isolation, single-use handoff, concurrent revision conflicts, immutable records and cascading deletion.

On the development host, the focused API, run, period, operational inference and restart suites passed 45 tests and 8 subtests in 15.35 seconds. A separate chat-grounding, provider, standalone chat and restart run passed 40 tests in 22.91 seconds. The restart test appears in both counts.

A separate local measurement seeded the same two-workspace fixture, copied it through SQLite's backup API and ran its independent recovery assertions against the backup. The original database measured 520,192 bytes. On macOS arm64 with Python 3.12.14 and SQLite 3.53.1, each endpoint received one warmup and 30 sequential FastAPI TestClient reads.

| Read | Response bytes | Median | 95th percentile |
| --- | ---: | ---: | ---: |
| Basic workspace detail | 2,553 | 3.69 ms | 4.28 ms |
| Basic run workbook | 11,712 | 3.12 ms | 3.73 ms |
| Operational run workbook | 23,992 | 3.07 ms | 3.57 ms |

These timings cover application middleware, local database reads and response serialization for small synthetic records. They exclude HTTP network transport, forecast computation, browser rendering and concurrent client load. Disk capacity limits, power-loss recovery, hosted deployment, Windows behavior and realistic organizational load require separate verification.
