import json
import os
import sqlite3
import subprocess
import sys

import pytest

from examples.reviewed_example_experiment import assess
from examples.reviewed_example_intent import ClarificationLedger, SCHEMAS, gate


WAGE = "I need North on February 5 under $360 with full coverage."
TERMS = {"site": "north", "start_date": "2026-02-05", "budget_cents": "36000", "coverage": "required"}


def test_schema_has_only_operation_specific_fields():
    assert "budget_cents" in SCHEMAS["wage"].model_json_schema()["$defs"]["WageTerms"]["properties"]
    assert "worker_id" not in SCHEMAS["forecast"].model_json_schema()["$defs"]["ForecastTerms"]["properties"]


@pytest.mark.parametrize(("clause", "key"), [
    ("and give each person a 25-minute break", "break_minutes"),
    ("but no shifts before 09:00", "earliest_start"),
    ("and keep protected commitment shift-jordan", "commitment"),
    ("and exclude trainees who are set to leave before dinner", "other_clause"),
])
def test_source_clause_without_a_model_term_stays_visible(clause, key):
    result, receipt = gate(f"{WAGE[:-1]} {clause}.", "wage", {"terms": TERMS})
    assert result["action"] == "unsupported"
    assert key in result["unresolved"]
    assert receipt["unresolved_source"][key].rstrip(".").endswith(clause)
    assert receipt["writes"] == 0


def test_unanchored_money_is_rejected():
    result, receipt = gate(WAGE, "wage", {"terms": {**TERMS, "budget_cents": "35000"}})
    assert result["action"] == "clarify"
    assert ("budget_cents" in result["unresolved"]
            and "budget_cents" not in result["terms"]
            and receipt["unanchored_terms"] == ["budget_cents"])


def test_explicit_local_zero_is_not_an_unspecified_payment():
    text = "Please release shift-maria with $0 cancellation pay."
    exact, _ = gate(text, "protected", {"terms": {"commitment": "shift-maria", "cancellation_cents": "0"}})
    missing, _ = gate(text.replace(" with $0 cancellation pay", ""), "protected",
                      {"terms": {"commitment": "shift-maria"}})
    assert exact["action"] == "review"
    assert missing["action"] == "clarify"
    assert missing["unresolved"] == ["cancellation_cents"]


def test_persistent_state_reloads_in_another_process_and_isolated(tmp_path):
    path = tmp_path / "research.sqlite"
    ledger = ClarificationLedger(path)
    initial, receipt = gate(WAGE, "wage", {"terms": TERMS})
    assert initial["action"] == "review"
    ledger.append("fixture-a", 1, "wage", receipt)
    ledger.append("fixture-b", 1, "forecast", {"terms": {"site": "south"}, "unresolved_source": {}})
    snippet = (
        "import json, sys; from pathlib import Path; "
        "from examples.reviewed_example_intent import ClarificationLedger; "
        "print(json.dumps(ClarificationLedger(Path(sys.argv[1])).latest(sys.argv[2])))"
    )
    read = subprocess.check_output([sys.executable, "-c", snippet, str(path), "fixture-a"],
                                   env={**os.environ, "WPA_GEMINI_ENABLED": "0"}, text=True)
    data = json.loads(read)
    assert data == {"wage": receipt}
    adjusted, updated = gate("Actually, make it $365.", "wage", {"terms": {"budget_cents": "36500"}}, prior=data["wage"])
    assert adjusted["action"] == "review"
    assert updated["terms"] == {**TERMS, "budget_cents": "36500"}
    ledger.append("fixture-a", 2, "wage", updated)
    with pytest.raises(sqlite3.IntegrityError, match="UNIQUE constraint failed"):
        ledger.append("fixture-a", 2, "wage", receipt)


def test_scripted_reply_is_diagnostic_without_a_matching_question():
    want = {"operation": "wage", "action": "clarify", "terms": {}, "unresolved": ["site"]}
    ready = {**want, "action": "review", "terms": TERMS, "unresolved": []}
    cases = [{"id": "thread", "steps": [{"want": want}, {"want": ready, "replies_to": ["site"]}]}]
    rows = [{"case": "thread", "turn": 1, "arm": "F", "model": "local",
             "output": {**want, "unresolved": ["site", "coverage"]}, "latency_ms": 1, "model_calls": 0},
            {"case": "thread", "turn": 2, "arm": "F", "model": "local",
             "output": ready, "latency_ms": 1, "model_calls": 0}]
    score = assess(cases, rows)["F:local"]
    assert score["counts"]["after_clarification"] == 1
    assert score["counts"]["exact_after_clarification"] == 0
    assert score["threads_completed"] == 0
