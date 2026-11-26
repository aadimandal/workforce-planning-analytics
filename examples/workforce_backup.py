"""Create or restore verified local SQLite snapshots without replacing any file."""
from argparse import ArgumentParser
from datetime import datetime, timedelta, timezone
from hashlib import sha256
import json
import os
from pathlib import Path
import sqlite3
from time import monotonic

from backend.audit_trail import canonical, retain_since, verify_artifact_receipts, verify_chain


MAX_SNAPSHOT_BYTES = 768 * 1024 * 1024


def read_connection(path):
    path = Path(path).absolute()
    if path.is_symlink() or not path.is_file():
        raise ValueError("Select an existing regular SQLite file.")
    connection = sqlite3.connect(path.as_uri() + "?mode=ro", uri=True, timeout=15)
    connection.row_factory = sqlite3.Row
    return connection


def verified_workforce_lineage(connection, tables):
    """Check JSON references that SQLite foreign keys cannot establish."""
    required = {"workforce_schedules", "workforce_snapshots", "workforce_approvals", "workforce_heads"}
    if not (tables & required):
        return {"schedules": 0, "approvals": 0, "heads": 0}
    if required - tables:
        raise ValueError("Workforce lineage tables are incomplete.")
    schedules = {row[0]: (row[1], json.loads(row[2])) for row in
                 connection.execute("SELECT id,workspace_id,body FROM workforce_schedules")}
    approvals = {row[0]: json.loads(row[1]) for row in connection.execute("SELECT schedule_id,approval FROM workforce_approvals")}
    heads = dict(connection.execute("SELECT root_schedule_id,current_schedule_id FROM workforce_heads"))

    def invalid():
        raise ValueError("Approved workforce lineage does not reconcile.")

    for identifier, (workspace, body) in schedules.items():
        if body.get("id") != identifier:
            invalid()
        source = connection.execute("SELECT workspace_id FROM planning_runs WHERE id=?", (body.get("source_run_id"),)).fetchone()
        if source is None or source[0] != workspace:
            invalid()
        for field, kind in (("roster_id", "roster"), ("availability_id", "availability")):
            snapshot = connection.execute("SELECT workspace_id,kind FROM workforce_snapshots WHERE id=?", (body.get(field),)).fetchone()
            if snapshot is None or tuple(snapshot) != (workspace, kind):
                invalid()
        root = body.get("root_schedule_id")
        if root not in schedules or schedules[root][0] != workspace or schedules[root][1].get("parent_schedule_id"):
            invalid()
        seen, current = set(), identifier
        while current != root:
            if current in seen or current not in schedules:
                invalid()
            seen.add(current)
            parent = schedules[current][1].get("parent_schedule_id")
            if parent not in schedules or parent not in approvals or schedules[parent][0] != workspace:
                invalid()
            if (schedules[parent][1].get("root_schedule_id") != root or
                    schedules[current][1].get("parent_approval_id") != approvals[parent].get("id")):
                invalid()
            current = parent
        if identifier in approvals:
            approved = approvals[identifier]
            if (approved.get("schedule_id") != identifier or root not in heads or
                    any(approved.get(field) != body.get(field) for field in ("roster_id", "availability_id"))):
                invalid()
    if approvals.keys() - schedules.keys():
        invalid()
    for root, current in heads.items():
        if current not in approvals or current not in schedules or schedules[current][1].get("root_schedule_id") != root:
            invalid()
    return {"schedules": len(schedules), "approvals": len(approvals), "heads": len(heads)}


def verified_inventory(connection):
    if connection.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
        raise ValueError("SQLite integrity verification failed.")
    if connection.execute("PRAGMA foreign_key_check").fetchone() is not None:
        raise ValueError("SQLite foreign-key verification failed.")
    tables = {row[0] for row in connection.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    required = {"workspaces", "configurations", "planning_runs", "audit_events", "audit_state"}
    if required - tables:
        raise ValueError("This snapshot does not have the supported application schema.")
    rows = {}
    for table in sorted(tables - {"sqlite_sequence"}):
        if not table.replace("_", "").isalnum():
            raise ValueError("Unexpected database schema identifier.")
        digest = sha256()
        count = 0
        for row in connection.execute(f'SELECT * FROM "{table}" ORDER BY rowid'):
            for cell in row:
                data = cell if isinstance(cell, bytes) else canonical(cell).encode()
                digest.update(len(data).to_bytes(8, "big"))
                digest.update(data)
            count += 1
        rows[table] = {"rows": count, "sha256": digest.hexdigest()}
    workbooks = []
    for table, identity, field in (("planning_runs", "id", "workbook"),
                                   ("workforce_schedules", "id", "workbook"),
                                   ("workforce_approvals", "schedule_id", "workbook")):
        if table in tables:
            workbooks.extend({"table": table, "reference": row[0], "sha256": sha256(row[1]).hexdigest()}
                             for row in connection.execute(f'SELECT "{identity}","{field}" FROM "{table}" ORDER BY 1'))
    return {"schema_version": connection.execute("PRAGMA user_version").fetchone()[0],
            "tables": rows, "workbooks": workbooks, "workforce_lineage": verified_workforce_lineage(connection, tables),
            "audit": {**verify_chain(connection), **verify_artifact_receipts(connection)}}


def copy_snapshot(source, destination, *, seconds=30):
    source, destination = Path(source).absolute(), Path(destination).absolute()
    if source == destination or destination.exists() or destination.is_symlink():
        raise ValueError("Choose a new destination. Existing files are never overwritten.")
    destination.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    descriptor = os.open(destination, os.O_CREAT | os.O_EXCL | os.O_WRONLY | getattr(os, "O_NOFOLLOW", 0), 0o600)
    os.close(descriptor)
    started = monotonic()

    def progress(status, remaining, total):
        if monotonic() - started > seconds or total * page_size > MAX_SNAPSHOT_BYTES:
            raise ValueError("Snapshot exceeded the local time or size limit.")

    try:
        with read_connection(source) as original, sqlite3.connect(destination) as output:
            page_size = original.execute("PRAGMA page_size").fetchone()[0]
            original.backup(output, pages=128, progress=progress, sleep=0.02)
            output.execute("PRAGMA journal_mode=DELETE")
            output.execute("PRAGMA foreign_keys=ON")
            output.row_factory = sqlite3.Row
            inventory = verified_inventory(output)
        if os.name == "posix":
            destination.chmod(0o600)
        return {"snapshot": str(destination), "bytes": destination.stat().st_size,
                "sha256": sha256(destination.read_bytes()).hexdigest(), "verification": inventory}
    except BaseException:
        destination.unlink(missing_ok=True)
        raise


def verify_file(path):
    path = Path(path)
    if any(Path(str(path) + suffix).exists() for suffix in ("-wal", "-shm")):
        raise ValueError("Verify an offline snapshot. Back up the running database first.")
    with read_connection(path) as connection:
        connection.execute("BEGIN")
        inventory = verified_inventory(connection)
        digest = sha256(path.read_bytes()).hexdigest()
    return {"sha256": digest, "verification": inventory}


def prune_audit(path, days):
    if not 1 <= days <= 3650:
        raise ValueError("Choose an audit retention from 1 to 3650 days.")
    verify_file(path)
    cutoff = (datetime.now(timezone.utc) - timedelta(days=days)).isoformat()
    with sqlite3.connect(path) as connection:
        connection.execute("BEGIN IMMEDIATE")
        removed = retain_since(connection, cutoff)
        receipt = verify_chain(connection)
    return {"removed_events": removed, "retained_days": days, "audit": receipt}


def main():
    parser = ArgumentParser(description=__doc__)
    command = parser.add_subparsers(dest="command", required=True)
    for name in ("backup", "restore"):
        action = command.add_parser(name)
        action.add_argument("source", type=Path)
        action.add_argument("destination", type=Path)
        action.add_argument("--receipt", type=Path)
    action = command.add_parser("verify")
    action.add_argument("source", type=Path)
    action = command.add_parser("prune-audit")
    action.add_argument("source", type=Path)
    action.add_argument("--days", type=int, default=30)
    args = parser.parse_args()
    if getattr(args, "receipt", None) and (args.receipt.exists() or args.receipt.is_symlink()):
        raise ValueError("Choose a new receipt file. Existing files are never overwritten.")
    if args.command == "verify":
        result = verify_file(args.source)
    elif args.command == "prune-audit":
        result = prune_audit(args.source, args.days)
    else:
        result = copy_snapshot(args.source, args.destination)
    result["operation"] = args.command
    if getattr(args, "receipt", None):
        args.receipt.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        descriptor = os.open(args.receipt, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(descriptor, "w", encoding="utf-8") as file:
            file.write(json.dumps(result, indent=2, sort_keys=True) + "\n")
    print(json.dumps(result, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
