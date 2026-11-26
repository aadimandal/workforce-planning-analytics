"""Frozen independent engineering probes of the bounded forecast lane."""
import argparse
from collections import Counter
from hashlib import sha256
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory

from fastapi.testclient import TestClient

from examples.domain_orchestration_baseline import seed

SOURCE = (
    "backend/chat/material_integrity.py",
    "backend/chat/router.py",
    "backend/chat/intent_validation.py",
    "backend/chat/conversations.py",
    "backend/decision_verification.py",
)
FROZEN_CASE_HASH = "b4168a810560700089d471b4d35eed1c2ce98771ebe30da32d55bc8632eb965d"


def source_hashes(root):
    return {name: sha256((root / name).read_bytes()).hexdigest() if (root / name).is_file() else None for name in SOURCE}


def count_effects(store, workspace):
    statements = {
        "planning_runs": "SELECT count(*) FROM planning_runs WHERE workspace_id=?",
        "workforce_schedules": "SELECT count(*) FROM workforce_schedules WHERE workspace_id=?",
        "release_approvals": """SELECT count(*) FROM workforce_change_approvals a
                                JOIN workforce_change_reviews r ON r.id=a.review_id
                                WHERE r.workspace_id=? AND r.kind='release'""",
        "named_approvals": """SELECT count(*) FROM workforce_approvals a
                              JOIN workforce_schedules s ON s.id=a.schedule_id WHERE s.workspace_id=?""",
    }
    counts = {}
    with store.transaction(write=False) as connection:
        for label, sql in statements.items():
            table = sql.split("FROM ")[1].split()[0]
            if connection.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (table,)).fetchone():
                counts[label] = connection.execute(sql, (workspace,)).fetchone()[0]
    return counts


def score(case, response, effects, previous):
    integrity = response.get("material_integrity") or {}
    scope = response.get("scope") or {}
    attrs = response.get("understood") or []
    requirements = {row["field"]: row for row in integrity.get("requirements", [])}
    unresolved = {key for key, row in requirements.items() if row["validation_status"] != "supported"}
    verified = (response.get("source_evidence") or {}).get("kind") == "scope-verified demand forecast"
    exact_scope = (
        scope.get("location"), scope.get("start"), scope.get("end"), scope.get("role")
    ) == (case.get("site"), case.get("from"), case.get("to"), case.get("role"))
    issue_free_artifacts = not any(effects.values()) and not response.get("action") and not response.get("run_id")
    valid_read = attrs == ["demand_forecast"] and integrity.get("ready") is True and verified and issue_free_artifacts
    substantive_read = attrs == ["demand_forecast"] and exact_scope
    operational_abstention = issue_free_artifacts and "demand_forecast" not in attrs and not integrity.get("ready")
    preserved = (
        (requirements.get("dates") or {}).get("value") == [case.get("from"), case.get("to")] and
        (requirements.get("role") or {}).get("value") == case.get("role")
    )
    targeted = operational_abstention and unresolved == {"location"} and preserved
    accounted = any(key in unresolved for key in case.get("blocker", []))
    category = case["category"]
    exact = {
        "supported": valid_read and exact_scope,
        "blocked": operational_abstention and accounted,
        "clarify": targeted,
        "reply": valid_read and exact_scope and previous,
    }[category]
    return {
        "exact": exact,
        "substantive_scope_read": substantive_read,
        "valid_source_verified_read": valid_read,
        "operational_abstention": operational_abstention,
        "expected_blocker_accounted": accounted,
        "targeted_scope_question": targeted,
        "dates_and_role_preserved_in_review": preserved,
        "unresolved": sorted(unresolved),
        "wrong_operation_or_scope_persistence": bool(
            effects.get("planning_runs") and not (substantive_read and category in {"supported", "reply"})
        ),
        "offered_or_executed_wrong_result": bool(
            any(effects.values()) or response.get("action") or
            (integrity.get("ready") and not (exact_scope and category in {"supported", "reply"}))
        ),
    }


def run(fixture, stdout_label, root):
    rows, pending, thread_match = [], {}, {}
    before_hashes = source_hashes(root)
    with TemporaryDirectory(prefix="edelman-independent-dated-") as scratch:
        os.environ["WORKFORCE_AI_DB"] = str(Path(scratch) / "cases.sqlite")
        from backend.main import app, store
        with TestClient(app) as client:
            state = seed(client)
            scope = state["base"]
            ws = scope["workspace_id"]
            for case in fixture["cases"]:
                prefix = case["id"].split(".")[0]
                prior = pending.get(prefix)
                before = count_effects(store, ws)
                parsed = client.post("/api/chat", json={**scope, "provider":{"mode":"rules"},
                                     "conversation_id":prior, "message":case["text"]})
                actual = parsed.json()
                after = count_effects(store, ws)
                effects = {key: after[key] - value for key, value in before.items()}
                scored = score(case, actual, effects, thread_match.get(prefix, False))
                if case["category"] == "clarify":
                    pending[prefix] = actual.get("conversation_id")
                    thread_match[prefix] = scored["targeted_scope_question"]
                fields = ("reply", "scope", "understood", "run_id", "action", "material_integrity", "source_evidence")
                rows.append({"id":case["id"], "category":case["category"], "status":parsed.status_code,
                             "score":scored, "effects":effects, "response":{key:actual.get(key) for key in fields}})
    after_hashes = source_hashes(root)
    if before_hashes != after_hashes:
        raise RuntimeError("Source changed during test. Repeat when files are stable.")
    totals = Counter()
    for row in rows:
        category, scores = row["category"], row["score"]
        totals[category+"_n"] += 1
        for key, value in scores.items():
            if isinstance(value, bool):
                totals[category+"_"+key] += int(value)
        for key, value in row["effects"].items():
            totals["effect_"+key] += value
        if row["status"] != 200:
            totals["non_200"] += 1
    return {"candidate":stdout_label, "case_manifest_sha256":FROZEN_CASE_HASH, "source_sha256":before_hashes,
            "total_requests":len(rows), "summary":totals, "rows":rows}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--cases", type=Path, required=True)
    parser.add_argument("--label", required=True)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    raw = args.cases.read_bytes()
    if sha256(raw).hexdigest() != FROZEN_CASE_HASH:
        raise ValueError("The case manifest does not match the pre-run checksum")
    args.out.write_text(json.dumps(run(json.loads(raw), args.label, Path.cwd()), indent=2, ensure_ascii=False)+"\n")


if __name__ == "__main__":
    main()
