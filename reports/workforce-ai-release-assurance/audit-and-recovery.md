# Local audit, deletion and verified recovery

The candidate records minimized local event receipts for committed business changes, exports and selected security outcomes. The backup utility uses SQLite’s online backup API and restores only into a new file. Eleven focused audit/recovery tests passed in 5.28 seconds on the local arm64 Mac. The tests used fictional workers, temporary databases and a new interpreter for the restored application. [Audit implementation](../../backend/audit_trail.py) · [Backup utility](../../examples/workforce_backup.py) · [Tests](../../tests/test_release_audit_backup.py)

## What the audit records

| Operation | Recorded information |
| --- | --- |
| Workspace creation and deletion | Timestamp, category and opaque workspace reference. Deletion preserves a minimal tombstone. |
| Business configuration, input approval and imports | Opaque input/upload reference, applicable configuration revision and original-file byte count. No filename, file content or column values. |
| Planning runs and named proposals | Run/schedule reference, source revision where available, reviewed budget cents and result/workbook SHA-256 receipts. |
| Roster and workforce change approvals | Exact opaque schedule/review reference, source run and artifact receipts. Commitments and cancellation approval use a release reference and total cancellation cents. No employee names, absence reasons or complete assignments. |
| Budget corrections | Guided review reference and previous/new integer-cent cap. Original conversation wording is excluded. |
| Job lifecycle | Queued, cancellation requested, cancellation confirmed, completed, failed and timed-out categories. The current application job record remains the authoritative status. |
| Successful exports | Authorized resource, workspace and source run where identifiable, HTTP outcome and timestamp. The event is recorded before the export response begins. |
| Security rejection | Outcome category, status and sanitized opaque references. Request bodies, messages, headers, origin URLs and credentials are excluded. |

The actor scope is `local_bearer_session` only when the application established that local session. The retained actor reference is the server’s token digest, which cannot be used directly as the browser’s bearer secret. Background and startup operations use `local_process`. No record identifies a natural person or establishes individual accountability. Optional provider credentials are absent from the audit payload.

Fixed, developer-owned SQLite triggers record consequential inserts and changes in the same transaction as the business operation. A rollback removes its audit additions as well. Duplicate review or confirmation requests that return an existing record create no duplicate business event. Table and JSON-path registries are fixed application code, and no user input becomes a SQL identifier. Read/export and rejection events use the HTTP boundary around the local security guard. The database is the only persistence location for these records.

Each receipt contains a SHA-256 digest of its predecessor and canonical minimized fields. Verification checks that chain and compares retained analytical receipts against the current saved result and workbook bytes. This detects the tested partial changes and accidental corruption. A privileged local actor who can rewrite the database and all receipts can also recompute hashes. There is no independent external trust anchor, signature service or claim of protection against that actor.

## Bounded logging and retention

The first implementation review identified an introduced availability risk. Logging every rejected hostile browser request could fill the database through a path that had already been rejected by the normal storage guard. Security outcome records are now limited to 60 per process per minute. Rejections continue to fail safely after that limit, and skipped outcomes are not individually durable. Consequential event logging has a retained limit of 100,000 events and fails the corresponding business transaction when full. The operator must perform retention maintenance before continuing. Tests lowered these limits and verified both bounded rejection writes and full rollback of a consequential change.

Workspace deletion removes uploads, normalized data, conversations, runs, snapshots, rosters, approvals and workbook records through the application’s cascades. Its historical audit receipts retain opaque references and limited financial metadata until audit retention is applied. The later record does not provide an endpoint to recover a deleted employee record or workbook. An authorized old backup still contains its original state, so restoring one can intentionally restore previously deleted records. Backup retention and partner deletion instructions must account for that possibility.

Audit retention defaults to a documented 30-day maintenance target and is configurable from 1 to 3,650 days. It is an explicit local operator action, with the application stopped and a verified backup available. Pruning removes only the contiguous older event prefix and retains its ending hash as a local continuity marker. It stops at the first current receipt, even if a later timestamp appears older after a backwards wall-clock jump. The regression preserves the intervening newer receipt and validates the retained chain. That marker has the same privileged-rewrite limitation as the original chain.

```sh
PYTHONPATH=src python -m examples.workforce_backup prune-audit \
  outputs/security-review/workforce.sqlite --days 30
```

Uploaded originals remain SQLite blobs. Normalized and chat records persist until workspace or conversation deletion. In-memory readers and caches are process-local and still require current authorization before an endpoint can return deleted objects. Restart clears process memory. Workbook downloads, exported study records, temporary test traces, backup copies and OS snapshots need separate retention controls. SQLite `secure_delete` and file permissions do not establish physical erasure of SSD pages, backups or snapshots. Device encryption and an appropriate private OS account remain requirements for partner data.

## Backup and restoration procedure

Create a private local backup location. Keep it on an encrypted device or encrypted volume authorized by the partner. On POSIX, a new destination directory uses 0700 and new database/receipt files use 0600. Windows ACL inheritance and encryption behavior require a genuine Windows acceptance run. The application implements no custom encryption and does not copy backups to a cloud service.

```sh
PYTHONPATH=src python -m examples.workforce_backup backup \
  outputs/security-review/workforce.sqlite \
  outputs/private-backups/workforce-2026-11-26.sqlite \
  --receipt outputs/private-backups/workforce-2026-11-26.receipt.json

PYTHONPATH=src python -m examples.workforce_backup verify \
  outputs/private-backups/workforce-2026-11-26.sqlite

PYTHONPATH=src python -m examples.workforce_backup restore \
  outputs/private-backups/workforce-2026-11-26.sqlite \
  outputs/recovery-review/workforce-restored.sqlite \
  --receipt outputs/recovery-review/workforce-restored.receipt.json
```

Every output database and optional receipt must be absent. Existing files and the source are never overwritten. Source input must be a regular file. A consistent snapshot can be taken from the active local database using SQLite’s backup API. Each copy has a 30-second and 768 MiB limit. The resulting offline database must pass SQLite integrity checking, foreign-key checking, audit-chain checking and retained analytical artifact receipt checks. Workforce lineage checks separately reconcile JSON references for the source run, workspace, roster and availability snapshots, approved parent, root, parent approval and current approved head. They reject cycles and links into a different workspace. Its inventory records table row counts and hashes, plus opaque workbook references and hashes. These receipts contain no full business records and still deserve private handling.

`verify` expects an offline snapshot and rejects a file with active SQLite sidecars. All inventory and chain reads occur inside one read transaction. Stop the application before retention maintenance or switching `WORKFORCE_AI_DB` to the new restored path. Opening a new restored database is a separate recovery review. Keep the original incident evidence intact, reconcile the approved state and exact workbook, then let the manager decide operational use. Browser-session recovery still needs the existing authorized cookie or another explicitly authorized local access procedure. This utility creates no new human account or remote access.

## Actual recovery and failure checks

The financial fixture starts from an approved roster, confirms one absence, authorizes exactly $12.00 cancellation pay and approves a $66.00 repair. The run contains $54.00 of assignment wages and an unrelated protected commitment. The audit linked configuration, import, source run, approvals, release and total cancellation pay. A guided cap correction was logged with its configuration revision while its private wording remained absent from the receipts.

The test backed up the live synthetic database, verified the copy, restored to another new path and compared every table inventory, lineage count and workbook digest. A new interpreter reopened the approved repaired schedule using the authorized synthetic browser session. Its $66.00 total and exact approved workbook SHA-256 matched. The source database was preserved. A non-application input failed verification and its newly created destination was removed. An existing restore destination was refused. A deliberately altered workbook in a separate corrupted copy failed its retained audit receipt check. A separately corrupted approved-head root passed SQLite’s ordinary foreign-key rules and failed the independent lineage check.

Additional tests exercised a transaction interrupted before commit, 16 concurrent event commits, a modified audit field, retention of only an old prefix, six hostile Origin requests under a two-event test cap, an exhausted audit store and cancellation restart recovery. A prior `cancel_requested` job became `cancelled` on restart. A prior running job became `failed`, while previously approved records remained intact.

The final focused receipt is `outputs/local-evidence/workforce-ai-release-assurance/audit-backup-final-source.log`. An earlier combined run had 96 passing tests and one failed fresh-process canary while cancellation changes were in progress. Its sanitized receipt is `audit-security-combined.log`. The failure was diagnosed in a credential-free subprocess as import-time restart recovery interrupting an active job when a spawned numerical worker re-imported the application. Final suite results are reported separately by the release assessment. The probe harness now forwards only required path/temporary-directory settings and explicit synthetic configuration, and suppresses child output in failure assertions to prevent inherited desktop credentials appearing in future tracebacks. This is development-team engineering evidence. Independent OS testing, external security review, physical deletion verification and real partner recovery practices remain pending. Additional expenditure was **$0**.
