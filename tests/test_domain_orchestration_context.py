"""Release-independent checks of the experimental fixture and proposal gate."""
from dataclasses import replace

from examples.domain_orchestration_cases import CASES, fixture_digest
from examples.domain_orchestration_context import AUTHORITY, prepare, verify


BY_ID = {case.id: case for case in CASES}


def answer(identifier, **updates):
    row = BY_ID[identifier]
    return {"decision": row.decision, "domain": row.domain, "operation": row.operation,
            "parameters": row.parameters, "unresolved": list(row.unresolved), **updates}


def test_synthetic_context_has_no_dependency_on_expected_answer():
    row = BY_ID["M3-2"]
    altered = replace(row, domain="repair", operation="review_repair", decision="unsupported",
                      parameters={"sentinel": "must never be included"}, unresolved=("hidden",))
    before, after = prepare(row, "retrieval"), prepare(altered, "retrieval")
    assert before.text == after.text and before.output_type is after.output_type
    assert "must never be included" not in before.text
    assert len(BY_ID) == 98
    assert fixture_digest() == "68f2bd01ab9e168f7a7ee1550b2aab0639e57dbfda9cc99af72ef5a457354d5c"


def test_context_only_and_schema_only_controls_change_one_input():
    row = BY_ID["B01"]
    broad = prepare(row, "broad")
    context_only = prepare(row, "context-only")
    schema_only = prepare(row, "schema-only")
    assert broad.output_type is context_only.output_type
    assert broad.text != context_only.text and "bookings.xlsx" not in context_only.text
    assert broad.text == schema_only.text
    assert broad.output_type.model_json_schema() != schema_only.output_type.model_json_schema()


def test_new_explicit_site_is_not_overridden_by_ui_scope():
    row = BY_ID["B08"]
    packet = prepare(row)
    assert not verify(packet, answer("B08"))
    wrong = answer("B08", parameters={**row.parameters, "site": "north"})
    assert "omitted_or_changed_site" in verify(packet, wrong)


def test_guard_uses_exact_cents_and_does_not_drop_punctuation_or_convert_minutes_twice():
    for identifier in ("T01", "Q03", "P03"):
        row = BY_ID[identifier]
        assert not verify(prepare(row), answer(identifier))
    row = BY_ID["T01"]
    wrong = answer("T01", parameters={**row.parameters, "budget_cents": 410})
    assert "omitted_or_changed_budget_cents" in verify(prepare(row), wrong)


def test_partial_audit_rejects_unanchored_values_and_cannot_satisfy_review_gate():
    row = BY_ID["M1-1"]
    packet = prepare(row)
    assert not verify(packet, answer("M1-1"), partial=True)
    assert verify(packet, answer("M1-1")) == ("non_review_decision",)
    invented = answer("M1-1", parameters={**row.parameters, "budget_cents": 50000})
    assert "unsourced_budget_cents" in verify(packet, invented, partial=True)
    assert "unresolved_field_supplied_budget_cents" in verify(packet, invented, partial=True)


def test_structured_state_uses_only_same_review_and_draft_absence_cannot_become_approved():
    followup = BY_ID["M1-2"]
    assert not verify(prepare(followup, "state"), answer("M1-2"))
    assert not prepare(followup, "state").history_messages
    assert verify(prepare(followup, state_override={}), answer("M1-2"))
    row = BY_ID["T05"]
    invented = answer("T05", decision="review", unresolved=[],
                      parameters={**row.parameters, "change_id": "absence-02"})
    assert AUTHORITY["changes"]["absence-02"]["status"] == "draft"
    assert "change_not_approved_for_parent" in verify(prepare(row), invented)
