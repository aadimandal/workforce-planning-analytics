"""Create or restore verified local SQLite snapshots without replacing any file."""
from argparse import ArgumentParser
from contextlib import closing
from datetime import datetime, timedelta, timezone
from hashlib import sha256
from functools import lru_cache
import json
from math import isfinite
import os
from pathlib import Path
import re
import sqlite3
import stat
from tempfile import TemporaryDirectory
from time import monotonic

from backend.audit_trail import canonical, retain_since, verify_artifact_receipts, verify_chain
from backend.verification_receipts import evidence_fingerprint, named_context, require_bound_receipt, role_context


MAX_SNAPSHOT_BYTES = 768 * 1024 * 1024
MAX_SQLITE_CELL_BYTES = 64 * 1024 * 1024
RESTORE_STAGE_SECONDS = 30
SCHEMA_MANIFEST = Path(__file__).with_name("workforce_schema_v1.json")
CORE_TABLES = {"sessions", "workspaces", "grants", "transfers", "configurations", "uploads", "datasets",
               "mapping_profiles", "workspace_items", "planning_runs", "audit_events", "audit_state", "sqlite_sequence"}
OPTIONAL_GROUPS = (
    {"approved_planning_inputs"}, {"adaptive_approvals", "adaptive_heads"},
    {"workforce_snapshots", "workforce_schedules", "workforce_approvals", "workforce_heads"},
    {"workforce_change_reviews", "workforce_change_approvals"}, {"chat_conversations", "chat_turns"},
    {"guided_decisions"}, {"intake_files", "intake_file_mappings"},
)
JSON_COLUMNS = {
    "workspaces": ("state",), "configurations": ("content",), "uploads": ("raw_frame",),
    "datasets": ("metadata", "frame"), "mapping_profiles": ("entry",), "workspace_items": ("content",),
    "planning_runs": ("manifest", "result", "selection"), "audit_events": ("details",),
    "approved_planning_inputs": ("record", "observations"), "adaptive_approvals": ("approval",),
    "workforce_snapshots": ("snapshot",), "workforce_schedules": ("body", "result", "provenance"),
    "workforce_approvals": ("approval",), "workforce_change_reviews": ("content",),
    "workforce_change_approvals": ("content",), "chat_conversations": ("context_json", "state_json"),
    "chat_turns": ("reply_json",), "guided_decisions": ("record",), "intake_file_mappings": ("body",),
}


@lru_cache(maxsize=1)
def supported_schema():
    """Load developer-owned SQL metadata without importing the authority store."""
    manifest = json.loads(SCHEMA_MANIFEST.read_text(encoding="utf-8"))
    if manifest.get("application") != "workforce-ai" or manifest.get("schema_version") != 1:
        raise ValueError("The trusted snapshot schema manifest is unavailable.")
    return {(row["type"], row["name"]): row for row in manifest["objects"]}


def configure_verification(connection, *, readonly=True, seconds=30):
    """Limit trusted SQLite queries; no uploaded SQL or extension is accepted."""
    connection.row_factory = sqlite3.Row
    connection.enable_load_extension(False)
    connection.execute("PRAGMA trusted_schema=OFF")
    connection.execute("PRAGMA foreign_keys=ON")
    if hasattr(connection, "setconfig") and hasattr(sqlite3, "SQLITE_DBCONFIG_DEFENSIVE"):
        connection.setconfig(sqlite3.SQLITE_DBCONFIG_DEFENSIVE, True)
    connection.setlimit(sqlite3.SQLITE_LIMIT_LENGTH, MAX_SQLITE_CELL_BYTES)
    connection.setlimit(sqlite3.SQLITE_LIMIT_SQL_LENGTH, 1024 * 1024)
    connection.setlimit(sqlite3.SQLITE_LIMIT_ATTACHED, 0)
    connection.setlimit(sqlite3.SQLITE_LIMIT_EXPR_DEPTH, 100)
    deadline = monotonic() + seconds
    connection.set_progress_handler(lambda: monotonic() >= deadline, 1000)
    if readonly:
        connection.execute("PRAGMA query_only=ON")
        tables = {row["tbl_name"] for row in supported_schema().values()} | {"sqlite_master", "sqlite_schema"}
        pragmas = {"user_version", "application_id", "schema_version", "page_count", "page_size", "integrity_check", "foreign_key_check",
                   "query_only", "trusted_schema"}

        def authorize(action, first, second, database, origin):
            if action in {sqlite3.SQLITE_SELECT, sqlite3.SQLITE_TRANSACTION}:
                return sqlite3.SQLITE_OK
            if action == sqlite3.SQLITE_READ and first in tables and database in {"main", None}:
                return sqlite3.SQLITE_OK
            if action == sqlite3.SQLITE_PRAGMA and first in pragmas and second is None:
                return sqlite3.SQLITE_OK
            if action == sqlite3.SQLITE_FUNCTION and second in {"count", "length"}:
                return sqlite3.SQLITE_OK
            return sqlite3.SQLITE_DENY

        connection.set_authorizer(authorize)


def validate_schema(connection):
    """Reject arbitrary schema programs before integrity or business queries."""
    if connection.execute("PRAGMA application_id").fetchone()[0] not in {0, 0x57504150}:
        raise ValueError("This snapshot has an incompatible application identifier.")
    if connection.execute("PRAGMA user_version").fetchone()[0] != 1:
        raise ValueError("This snapshot has an unsupported application schema version; no migration was attempted.")
    expected = supported_schema()
    found = {}
    for row in connection.execute("SELECT type,name,tbl_name,sql FROM sqlite_schema ORDER BY type,name"):
        key = row["type"], row["name"]
        reference = expected.get(key)
        if reference is None or row["tbl_name"] != reference["tbl_name"]:
            raise ValueError("This snapshot contains an unsupported application schema object.")
        normalize = lambda value: " ".join(value.split()) if value is not None else None
        if normalize(row["sql"]) != normalize(reference["sql"]):
            raise ValueError("This snapshot contains an incompatible application schema definition.")
        found[key] = row
    tables = {name for kind, name in found if kind == "table"}
    if CORE_TABLES - tables or any(group & tables and group - tables for group in OPTIONAL_GROUPS):
        raise ValueError("This snapshot has an incomplete supported application schema.")
    for key, reference in expected.items():
        if reference["tbl_name"] not in tables or key in found:
            continue
        # Audit triggers are installed before an application write transaction.
        # A never-written empty table may not have acquired one at startup yet.
        if key[0] == "trigger" and key[1].startswith("audit_"):
            if connection.execute(f'SELECT 1 FROM "{reference["tbl_name"]}" LIMIT 1').fetchone() is None:
                continue
        raise ValueError("This snapshot is missing a required application schema control.")
    if connection.execute("PRAGMA page_count").fetchone()[0] * connection.execute("PRAGMA page_size").fetchone()[0] > MAX_SNAPSHOT_BYTES:
        raise ValueError("Snapshot exceeds the local size limit.")
    return tables


def file_digest(path):
    digest = sha256()
    with Path(path).open("rb") as source:
        for block in iter(lambda: source.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def verify_workbook_content(content):
    """Check generated values-only artifacts without loading or evaluating cells."""
    from tabular_input import _check_archive
    from xml.parsers.expat import ExpatError
    from zipfile import BadZipFile
    if not isinstance(content, bytes) or len(content) > MAX_SQLITE_CELL_BYTES:
        raise ValueError("A saved workbook exceeds the supported artifact bound.")
    try:
        _check_archive(content)
    except (ValueError, BadZipFile, ExpatError, RuntimeError, KeyError, TypeError) as error:
        raise ValueError("A saved workbook contains invalid, active or unsupported content.") from error


def verified_json_records(connection, tables):
    """Prevent Python/SQLite disagreement on duplicate keys or nonfinite JSON."""
    def unique(pairs):
        result = {}
        for key, value in pairs:
            if key in result:
                raise ValueError("Duplicate JSON object key.")
            result[key] = value
        return result

    def nonfinite(_value):
        raise ValueError("Nonfinite JSON value.")

    def finite_float(value):
        number = float(value)
        if not isfinite(number):
            raise ValueError("Nonfinite JSON value.")
        return number

    checked = 0
    for table, columns in JSON_COLUMNS.items():
        if table not in tables:
            continue
        for column in columns:
            discriminator = {"workspace_items": "kind", "configurations": "domain"}.get(table)
            selector = f'"{column}",{discriminator}' if discriminator else f'"{column}"'
            for row in connection.execute(f'SELECT {selector} FROM "{table}"'):
                if row[0] is None and (table, column) == ("uploads", "raw_frame"):
                    continue
                if (table, column) == ("planning_runs", "selection") and row[0] == "":
                    continue  # Adaptive/operational runs have no cached basic-model selection.
                try:
                    if not isinstance(row[0], str):
                        raise ValueError("JSON text is required.")
                    value = json.loads(row[0], object_pairs_hook=unique, parse_constant=nonfinite, parse_float=finite_float)
                    requirements = table == "configurations" and row[1] == "business-intake"
                    expected = list if requirements or (table == "workspace_items" and row[1] == "rejections") else dict
                    if not isinstance(value, expected):
                        raise ValueError("An application JSON object is required.")
                    if requirements:
                        # The confirmed intake encoder persists Requirement.model_dump()
                        # records as a list; basic/operational configurations remain objects.
                        text_fields = {"field", "subject", "label", "unit", "support", "status", "source"}
                        if any(not isinstance(item, dict) or set(item) != text_fields | {"value"}
                               or any(not isinstance(item[key], str) for key in text_fields)
                               or item["status"] != "confirmed" or type(item["value"]) not in {str, int, float}
                               for item in value):
                            raise ValueError("Confirmed business requirement records are required.")
                except (ValueError, TypeError, UnicodeError, RecursionError) as error:
                    raise ValueError(f"A stored application JSON record is invalid or ambiguous in {table}.{column}.") from error
                checked += 1
    return {"json_records_checked": checked}


def verified_source_records(connection, tables):
    """Reconcile original bytes and normalized frame fingerprints independently."""
    def frame_fingerprint(value):
        if not isinstance(value, dict) or set(value) != {"columns", "rows", "datetimes"}:
            raise ValueError("A saved source frame has an unsupported schema.")
        columns, rows = value["columns"], value["rows"]
        if (not isinstance(columns, list) or not 1 <= len(columns) <= 256 or any(not isinstance(item, str) for item in columns)
                or len(set(columns)) != len(columns) or not isinstance(rows, list) or len(rows) > 100_000
                or len(rows) * len(columns) > 1_000_000 or not isinstance(value["datetimes"], list)
                or not set(value["datetimes"]) <= set(columns)):
            raise ValueError("A saved source frame exceeds its supported shape.")
        if any(not isinstance(row, list) or len(row) != len(columns) for row in rows):
            raise ValueError("A saved source frame row has an invalid shape.")
        return evidence_fingerprint([dict(zip(columns, row)) for row in rows])

    original_count = dataset_count = observation_count = 0
    for row in connection.execute("SELECT original,sha256 FROM uploads"):
        if not isinstance(row[0], bytes) or sha256(row[0]).hexdigest() != row[1]:
            raise ValueError("Uploaded source bytes disagree with their stored fingerprint.")
        original_count += 1
    if "intake_files" in tables:
        for row in connection.execute("SELECT content,fingerprint FROM intake_files"):
            if not isinstance(row[0], bytes) or sha256(row[0]).hexdigest() != row[1]:
                raise ValueError("Intake source bytes disagree with their stored fingerprint.")
            original_count += 1
    for row in connection.execute("SELECT frame,metadata FROM datasets"):
        if frame_fingerprint(json.loads(row[0])) != json.loads(row[1]).get("content_fingerprint"):
            raise ValueError("Normalized source data disagree with their stored fingerprint.")
        dataset_count += 1
    if "approved_planning_inputs" in tables:
        for row in connection.execute("SELECT observations,record FROM approved_planning_inputs"):
            if frame_fingerprint(json.loads(row[0])) != json.loads(row[1]).get("observation_fingerprint"):
                raise ValueError("Approved observations disagree with their stored fingerprint.")
            observation_count += 1
    if "workforce_snapshots" in tables:
        for row in connection.execute("SELECT id,version,snapshot FROM workforce_snapshots"):
            value = json.loads(row[2])
            content = {key: item for key, item in value.items() if key not in {"id", "version", "fingerprint", "created_at", "source"}}
            if value.get("id") != row[0] or value.get("version") != row[1] or value.get("fingerprint") != evidence_fingerprint(content):
                raise ValueError("A workforce input snapshot disagrees with its stored fingerprint.")
    return {"original_sources_checked": original_count, "normalized_datasets_checked": dataset_count,
            "approved_observations_checked": observation_count}


def read_connection(path):
    path = Path(path).absolute()
    if path.is_symlink() or not path.is_file():
        raise ValueError("Select an existing regular SQLite file.")
    if path.stat().st_size > MAX_SNAPSHOT_BYTES:
        raise ValueError("Snapshot exceeds the local size limit.")
    connection = sqlite3.connect(path.as_uri() + "?mode=ro", uri=True, timeout=15)
    try:
        configure_verification(connection)
    except BaseException:
        connection.close()
        raise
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


def verified_financial_obligations(connection, tables):
    """Reconcile durable release authority with cumulative cancellation amounts."""
    if "workforce_schedules" not in tables:
        return {"schedules": 0, "obligations": 0, "approved_releases": 0}
    schedules = {row[0]: (row[1], json.loads(row[2]), json.loads(row[3]), json.loads(row[4])) for row in
                 connection.execute("SELECT id,workspace_id,body,result,provenance FROM workforce_schedules")}
    approvals = {row[0]: json.loads(row[1]) for row in connection.execute("SELECT schedule_id,approval FROM workforce_approvals")}
    reviews = {row[0]: (row[1], row[2], json.loads(row[3])) for row in
               connection.execute("SELECT id,workspace_id,kind,content FROM workforce_change_reviews")} if "workforce_change_reviews" in tables else {}
    confirmed = {row[0]: json.loads(row[1]) for row in connection.execute("SELECT review_id,content FROM workforce_change_approvals")} if "workforce_change_approvals" in tables else {}

    def invalid():
        raise ValueError("Workforce cancellation obligations or release authority do not reconcile.")

    for identifier, event in confirmed.items():
        if identifier not in reviews:
            invalid()
        workspace, kind, review = reviews[identifier]
        basis = {key: value for key, value in review.items() if key not in {"id", "review_fingerprint", "created_at"}}
        parent = schedules.get(review.get("parent_schedule_id"))
        parent_approval = approvals.get(review.get("parent_schedule_id"))
        if (review.get("id") != identifier or review.get("review_fingerprint") != evidence_fingerprint(basis)
                or event.get("review_fingerprint") != review.get("review_fingerprint")
                or parent is None or parent[0] != workspace or parent_approval is None
                or event.get("parent_approval_id") != parent_approval.get("id")
                or review.get("parent_approval_id") != parent_approval.get("id")):
            invalid()
        if kind == "release":
            change_id = review.get("availability_change_id")
            if change_id not in reviews or change_id not in confirmed or reviews[change_id][:2] != (workspace, "availability"):
                invalid()
            change, availability_event = reviews[change_id][2], confirmed[change_id]
            if review.get("availability_id") != availability_event.get("availability_id"):
                invalid()
            protected = {row["id"]: row for row in parent_approval.get("commitments", [])}
            affected = {row["id"]: row for row in change.get("impact", {}).get("protected_commitments", [])}
            keys, cents = set(), 0
            for row in review.get("commitments", []):
                key, amount = row.get("assignment_id"), row.get("cancellation_pay_cents")
                if (key in keys or key not in affected or row.get("original") != affected[key]
                        or row.get("original") != protected.get(key) or type(amount) is not int or amount < 0):
                    invalid()
                keys.add(key)
                cents += amount
            if not keys or review.get("outstanding_wage_cent_minutes") != cents * 60:
                invalid()

    count = 0
    for identifier, (workspace, body, result, provenance) in schedules.items():
        parent = schedules.get(body.get("parent_schedule_id"))
        expected = list(parent[3].get("cancellation_obligations", [])) if parent else []
        if release_id := body.get("release_id"):
            if release_id not in confirmed or release_id not in reviews:
                invalid()
            release_workspace, kind, release = reviews[release_id]
            if (release_workspace != workspace or kind != "release"
                    or release.get("parent_schedule_id") != body.get("parent_schedule_id")
                    or release.get("availability_change_id") != body.get("availability_change_id")):
                invalid()
            expected.extend({**row, "release_id": release_id, "reason": release["reason"],
                             "release_approval_id": confirmed[release_id]["id"]} for row in release["commitments"])
        actual = provenance.get("cancellation_obligations", [])
        if actual != expected:
            invalid()
        keys, total = set(), 0
        for row in actual:
            key, amount = row.get("assignment_id"), row.get("cancellation_pay_cents")
            if key in keys or type(amount) is not int or amount < 0:
                invalid()
            keys.add(key)
            total += amount * 60
        wages = result.get("labor_cost_sixtieth_cents")
        if type(wages) is not int or wages < 0:
            invalid()
        if (result.get("outstanding_wage_cent_minutes", 0) != total
                or result.get("total_wage_cent_minutes", wages) != wages + total
                or (body.get("budget_cents") is not None and wages + total > body["budget_cents"] * 60)):
            invalid()
        if identifier in approvals and approvals[identifier].get("result_fingerprint") != evidence_fingerprint(result):
            invalid()
        count += len(actual)
    return {"schedules": len(schedules), "obligations": count,
            "approved_releases": sum(reviews[identifier][1] == "release" for identifier in confirmed)}


def verified_result_bindings(connection, tables):
    """Check versioned bindings against saved evidence without rerunning a solver."""
    runs = {row[0]: (row[1], row[2], json.loads(row[3]), json.loads(row[4])) for row in
            connection.execute("SELECT id,workspace_id,session_id,manifest,result FROM planning_runs")}
    inputs = {row[0]: (row[1], json.loads(row[2])) for row in
              connection.execute("SELECT id,workspace_id,record FROM approved_planning_inputs")} if "approved_planning_inputs" in tables else {}
    verified, legacy, declared_exploratory, unavailable = 0, 0, 0, 0

    def invalid():
        raise ValueError("A saved analytical verification binding or input reference does not reconcile.")

    # An unavailable exploratory input must never support an approved descendant.
    # Follow numerical and commitment dependencies backwards from every approval/head.
    schedules = {row[0]: json.loads(row[1]) for row in connection.execute("SELECT id,body FROM workforce_schedules")} if "workforce_schedules" in tables else {}
    pending = []
    if "adaptive_approvals" in tables:
        pending.extend(("run", row[0]) for row in connection.execute("SELECT run_id FROM adaptive_approvals"))
        for row in connection.execute("SELECT root_run_id,current_run_id FROM adaptive_heads"):
            pending.extend(("run", identifier) for identifier in row)
    if "workforce_approvals" in tables:
        pending.extend(("schedule", row[0]) for row in connection.execute("SELECT schedule_id FROM workforce_approvals"))
        for row in connection.execute("SELECT root_schedule_id,current_schedule_id FROM workforce_heads"):
            pending.extend(("schedule", identifier) for identifier in row)
    consequential, visited = set(), set()
    while pending:
        kind, identifier = pending.pop()
        if (kind, identifier) in visited:
            continue
        visited.add((kind, identifier))
        if kind == "run":
            consequential.add(identifier)
            if identifier not in runs:
                invalid()
            manifest = runs[identifier][2]
            dependencies = (manifest.get("parent_run_id"), (manifest.get("forecasting") or {}).get("reused_from_run_id"),
                            (manifest.get("adaptive") or {}).get("root_run_id"))
            pending.extend(("run", parent) for parent in dependencies if parent)
        else:
            if identifier not in schedules:
                invalid()
            body = schedules[identifier]
            pending.append(("run", body["source_run_id"]))
            pending.extend(("schedule", body[key]) for key in ("parent_schedule_id", "root_schedule_id") if body.get(key))

    source_locations = {}

    def dataset_locations(workspace, identifier):
        key = workspace, identifier
        if key not in source_locations:
            row = connection.execute("SELECT workspace_id,frame FROM datasets WHERE id=?", (identifier,)).fetchone()
            if row is None or row[0] != workspace:
                invalid()
            payload = json.loads(row[1])
            try:
                index = payload["columns"].index("location_id")
                locations = {item[index] for item in payload["rows"]}
            except (ValueError, TypeError, KeyError, IndexError):
                invalid()
            if not locations or any(not isinstance(item, str) or not item for item in locations):
                invalid()
            source_locations[key] = sorted(locations)
        return source_locations[key]

    def check_input(workspace, reference):
        if reference is None:
            return None
        found = inputs.get(reference.get("id"))
        if not found or found[0] != workspace or any(reference.get(key) != found[1].get(key) for key in
                ("id", "version", "fingerprint", "dataset_id", "dataset_revision", "configuration_version", "timezone", "demand_units")):
            invalid()
        approved = found[1]
        row = connection.execute("SELECT content FROM configurations WHERE workspace_id=? AND domain='basic' AND version=?",
                                 (workspace, approved["configuration_version"])).fetchone()
        dataset = connection.execute("SELECT workspace_id,metadata FROM datasets WHERE id=?", (approved["dataset_id"],)).fetchone()
        if (row is None or json.loads(row[0]) != approved.get("config") or dataset is None or dataset[0] != workspace
                or json.loads(dataset[1]).get("content_fingerprint") != approved.get("dataset_fingerprint")):
            invalid()
        return approved

    for identifier, (workspace, session, manifest, result) in runs.items():
        if manifest.get("id") != identifier or result.get("run_id") != identifier or result.get("run") != manifest:
            invalid()
        approved = check_input(workspace, manifest.get("planning_input"))
        receipt = manifest.get("decision_verification")
        if not isinstance(receipt, dict) or receipt.get("version") != 3:
            legacy += 1
            continue
        if manifest.get("kind") not in {"basic", "adaptive"}:
            invalid()
        parent = runs.get(manifest.get("parent_run_id")) if manifest.get("kind") == "adaptive" else None
        if manifest.get("kind") == "adaptive" and manifest.get("parent_run_id") and parent is None:
            invalid()
        if parent and parent[:2] != (workspace, session):
            invalid()
        if approved:
            locations = {row["location_id"] for row in approved["observation_windows"]}
        elif manifest.get("dataset_id") is not None:
            locations = dataset_locations(workspace, manifest["dataset_id"])
        else:
            # These old direct/session exploratory runs did not retain their input
            # domain. A scoped/closed forecast cannot reconstruct unseen locations.
            require_bound_receipt(receipt, "role_capacity", result)
            if manifest.get("kind") != "basic" or receipt.get("eligible_for_approval") is not False or identifier in consequential:
                invalid()
            if "input_locations" not in manifest:
                unavailable += 1
                continue
            locations = manifest["input_locations"]
            if (not isinstance(locations, list) or not locations or any(not isinstance(item, str) or not item for item in locations)
                    or locations != sorted(set(locations))):
                invalid()
            require_bound_receipt(receipt, "role_capacity", result, role_context(manifest, locations))
            declared_exploratory += 1
            continue
        if manifest.get("kind") == "adaptive":
            selected = (manifest.get("adaptive") or {}).get("locations", [])
            if not selected or not set(selected) <= set(locations):
                invalid()
        require_bound_receipt(receipt, "role_capacity", result, role_context(manifest, locations, parent[3] if parent else None))
        verified += 1
    if "workforce_schedules" in tables:
        snapshots = {row[0]: (row[1], row[2], json.loads(row[3])) for row in
                     connection.execute("SELECT id,workspace_id,kind,snapshot FROM workforce_snapshots")}
        for row in connection.execute("SELECT workspace_id,body,result,provenance FROM workforce_schedules"):
            workspace, body, result, provenance = row[0], json.loads(row[1]), json.loads(row[2]), json.loads(row[3])
            check_input(workspace, provenance.get("planning_input"))
            receipt = result.get("decision_verification")
            if not isinstance(receipt, dict) or receipt.get("version") != 3:
                legacy += 1
                continue
            if receipt != provenance.get("decision_verification"):
                invalid()
            source = runs.get(body["source_run_id"])
            roster, availability = snapshots[body["roster_id"]], snapshots[body["availability_id"]]
            if source is None or source[0] != workspace or roster[:2] != (workspace, "roster") or availability[:2] != (workspace, "availability"):
                invalid()
            context = named_context(body["source_run_id"], source[3], provenance["planning_input"], roster[2], availability[2],
                                    body["scope"], body["coverage_policy"], body["budget_cents"], provenance.get("retained_commitments", []),
                                    provenance.get("elapsed_commitments", []), provenance.get("cancellation_obligations", []),
                                    parent_id=body.get("parent_schedule_id"), parent_approval_id=body.get("parent_approval_id"),
                                    proposal_id=body["id"],
                                    repair_objective=body.get("repair_objective"), maximum_affected_employees=body.get("maximum_affected_employees"),
                                    minimum_retained_assignments=body.get("minimum_retained_assignments"))
            require_bound_receipt(receipt, "named_schedule", result, context)
            verified += 1
    warnings = []
    if unavailable:
        warnings.append("Historical nonconsequential exploratory results lack a retained input domain; only self/result bindings were verified.")
    if declared_exploratory:
        warnings.append("Exploratory results retain a bound input-domain declaration without an authoritative source; they remain ineligible for approval.")
    return {"version_3_bound_results_checked": verified, "legacy_unbound_results": legacy,
            "exploratory_declared_contexts_without_source": declared_exploratory,
            "historical_input_context_unavailable": unavailable, "warnings": warnings}


def verified_inventory(connection):
    tables = validate_schema(connection)
    if connection.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
        raise ValueError("SQLite integrity verification failed.")
    if connection.execute("PRAGMA foreign_key_check").fetchone() is not None:
        raise ValueError("SQLite foreign-key verification failed.")
    json_records = verified_json_records(connection, tables)
    sources = verified_source_records(connection, tables)
    audit = {**verify_chain(connection), **verify_artifact_receipts(connection)}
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
    workbooks, checked_workbooks = [], set()
    for table, identity, field in (("planning_runs", "id", "workbook"),
                                   ("workforce_schedules", "id", "workbook"),
                                   ("workforce_approvals", "schedule_id", "workbook")):
        if table in tables:
            for row in connection.execute(f'SELECT "{identity}","{field}" FROM "{table}" ORDER BY 1'):
                digest = sha256(row[1]).hexdigest()
                if digest not in checked_workbooks:
                    verify_workbook_content(row[1])
                    checked_workbooks.add(digest)
                workbooks.append({"table": table, "reference": row[0], "sha256": digest})
    return {"schema_version": connection.execute("PRAGMA user_version").fetchone()[0],
            "application_id": connection.execute("PRAGMA application_id").fetchone()[0],
            "json_records": json_records,
            "source_fingerprints": sources,
            "tables": rows, "workbooks": workbooks, "workforce_lineage": verified_workforce_lineage(connection, tables),
            "financial_obligations": verified_financial_obligations(connection, tables),
            "verification_bindings": verified_result_bindings(connection, tables),
            "audit": audit}


def copy_snapshot(source, destination, *, seconds=30):
    source, destination = Path(source).absolute(), Path(destination).absolute()
    if (source == destination or destination.exists() or destination.is_symlink()
            or any(Path(str(destination) + suffix).exists() or Path(str(destination) + suffix).is_symlink()
                   for suffix in ("-journal", "-wal", "-shm"))):
        raise ValueError("Choose a new destination. Existing files are never overwritten.")
    destination.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    descriptor = os.open(destination, os.O_CREAT | os.O_EXCL | os.O_WRONLY | getattr(os, "O_NOFOLLOW", 0), 0o600)
    os.close(descriptor)
    started = monotonic()

    def progress(status, remaining, total):
        if monotonic() - started > seconds or total * page_size > MAX_SNAPSHOT_BYTES:
            raise ValueError("Snapshot exceeded the local time or size limit.")

    try:
        with closing(read_connection(source)) as original, closing(sqlite3.connect(destination)) as output:
            original.execute("BEGIN")
            validate_schema(original)
            page_size = original.execute("PRAGMA page_size").fetchone()[0]
            original.backup(output, pages=128, progress=progress, sleep=0.02)
            output.execute("PRAGMA journal_mode=DELETE")
            configure_verification(output, seconds=seconds)
            inventory = verified_inventory(output)
        if os.name == "posix":
            destination.chmod(0o600)
        return {"snapshot": str(destination), "bytes": destination.stat().st_size,
                "sha256": file_digest(destination), "verification": inventory}
    except BaseException:
        for suffix in ("", "-journal", "-wal", "-shm"):
            Path(str(destination) + suffix).unlink(missing_ok=True)
        raise


def verify_file(path):
    path = Path(path)
    if any(Path(str(path) + suffix).exists() for suffix in ("-wal", "-shm")):
        raise ValueError("Verify an offline snapshot. Back up the running database first.")
    with closing(read_connection(path)) as connection:
        connection.execute("BEGIN")
        inventory = verified_inventory(connection)
        digest = file_digest(path)
    return {"sha256": digest, "verification": inventory}


def restore_snapshot(source, destination, *, expected_sha256):
    """Authenticate a private byte snapshot before SQLite can parse it."""
    if not isinstance(expected_sha256, str) or not re.fullmatch(r"[a-fA-F0-9]{64}", expected_sha256):
        raise ValueError("Supply the SHA-256 from a separately trusted owner backup receipt.")
    source = Path(source)
    try:
        metadata = source.lstat()
    except OSError as error:
        raise ValueError("Select an existing regular snapshot within the local size limit.") from error
    if not stat.S_ISREG(metadata.st_mode) or metadata.st_size > MAX_SNAPSHOT_BYTES:
        raise ValueError("Select an existing regular snapshot within the local size limit.")
    if any(Path(str(source) + suffix).exists() or Path(str(source) + suffix).is_symlink()
           for suffix in ("-journal", "-wal", "-shm")):
        raise ValueError("Restore an offline snapshot without SQLite sidecars.")
    expected = expected_sha256.lower()
    started = monotonic()
    with TemporaryDirectory(prefix="workforce-restore-") as temporary:
        directory = Path(temporary)
        if os.name == "posix":
            directory.chmod(0o700)
        staged = directory / "authenticated.sqlite"
        flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0)
        try:
            descriptor = os.open(source, flags)
        except OSError as error:
            raise ValueError("Select an existing regular snapshot within the local size limit.") from error
        with os.fdopen(descriptor, "rb") as original:
            opened = os.fstat(original.fileno())
            if (not stat.S_ISREG(opened.st_mode) or opened.st_size > MAX_SNAPSHOT_BYTES
                    or (opened.st_dev, opened.st_ino) != (metadata.st_dev, metadata.st_ino)):
                raise ValueError("The snapshot source changed before authentication.")
            descriptor = os.open(staged, os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_NOFOLLOW", 0), 0o600)
            digest, copied = sha256(), 0
            with os.fdopen(descriptor, "wb") as output:
                while True:
                    if monotonic() - started > RESTORE_STAGE_SECONDS:
                        raise ValueError("Snapshot authentication exceeded the local time or size limit.")
                    block = original.read(1024 * 1024)
                    if not block:
                        break
                    copied += len(block)
                    if copied > MAX_SNAPSHOT_BYTES:
                        raise ValueError("Snapshot authentication exceeded the local time or size limit.")
                    output.write(block)
                    digest.update(block)
        if monotonic() - started > RESTORE_STAGE_SECONDS:
            raise ValueError("Snapshot authentication exceeded the local time or size limit.")
        if digest.hexdigest() != expected:
            raise ValueError("The backup does not match the separately trusted owner checksum.")
        if any(Path(str(source) + suffix).exists() or Path(str(source) + suffix).is_symlink()
               for suffix in ("-journal", "-wal", "-shm")):
            raise ValueError("Restore an offline snapshot without SQLite sidecars.")
        result = copy_snapshot(staged, destination)
    return {**result, "trusted_source_sha256": expected}


def prune_audit(path, days):
    if not 1 <= days <= 3650:
        raise ValueError("Choose an audit retention from 1 to 3650 days.")
    verify_file(path)
    cutoff = (datetime.now(timezone.utc) - timedelta(days=days)).isoformat()
    with closing(sqlite3.connect(path)) as connection, connection:
        configure_verification(connection, readonly=False)
        connection.execute("BEGIN IMMEDIATE")
        validate_schema(connection)
        verify_chain(connection)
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
        if name == "restore":
            action.add_argument("--expected-sha256", required=True,
                                help="SHA-256 from an independently retained trusted owner backup receipt")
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
    elif args.command == "restore":
        result = restore_snapshot(args.source, args.destination, expected_sha256=args.expected_sha256)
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
