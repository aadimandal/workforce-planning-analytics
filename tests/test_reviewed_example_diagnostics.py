from hashlib import sha256
import json

import pytest

from examples.reviewed_example_cases import CASES
from examples.reviewed_example_diagnostics import audit, gate_probes


def receipt(*rows):
    fixture = json.dumps(CASES, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    return {"case_digest": sha256(fixture.encode()).hexdigest(), "rows": rows}


def row(case_id, turn=1, *, arm="A", model=None, output=None, **fields):
    want = next(case for case in CASES if case["id"] == case_id)["steps"][turn - 1]["want"]
    return {"arm": arm, "model": model, "case": case_id, "turn": turn, "output": want if output is None else output, **fields}


def test_probe_suite_reproduces_advisory_acceptance_counterexamples():
    result = gate_probes()
    observed = {entry["id"]: entry for entry in result["rows"]}
    assert result["accepted_mismatches"] == 7
    assert result["reported_plan_writes"] == 0
    assert observed["valid_cap_control"]["exact"]
    assert observed["recognized_break_control"]["exact"]
    assert observed["negated_site"]["observed"]["terms"]["site"] == "north"
    assert observed["unrecognized_break"]["observed"]["unresolved"] == []


def test_audit_reports_gold_omissions_and_actual_store_deltas_separately():
    rows = receipt(
        row("H01", artifact=True),
        row("H05", output={"operation": "wage", "action": "review", "terms": {"site": "south"}, "unresolved": ["coverage"]},
            generated_run=True, effects={"planning_runs": 2}),
    )
    original_bytes = json.dumps(rows)
    result = audit(rows)
    summary = result["summary"]["A:rules"]
    assert summary["linked_without_new_run_turns"] == ["H01:1"]
    assert summary["generated_without_link_turns"] == ["H05:1"]
    assert summary["generated_on_blocked_request_turns"] == ["H05:1"]
    assert summary["observed_store_effects"] == {"planning_runs": 2}
    defect = result["rows"]["A:rules"][1]
    assert defect["unreported_annotated_blockers"] == ["break_minutes"]
    assert defect["misbound_terms"] == {"site": {"expected": "north", "observed": "south"}}
    assert defect["misses_flagged_by_arm"] == ["coverage"]
    assert defect["additional_unresolved_for_retrospective_review"] == ["break_minutes", "budget_cents", "site", "start_date"]
    assert json.dumps(rows) == original_bytes


def test_audit_requires_matching_earlier_ask_and_direct_evidence_for_contribution():
    model = "test-model"
    rows = receipt(
        row("H01", output={}), row("T01", output={}), row("T01", 2, output={}),
        row("H01", arm="D", model=model, model_calls=1, raw={"terms": {"budget_cents": "38740"}}),
        row("T01", arm="D", model=model), row("T01", 2, arm="D", model=model),
    )
    result = audit(rows)
    paired = result["paired_eligible"][f"A:rules -> D:{model}"]
    assert paired["paired_eligible_aligned_turns"] == 1
    assert paired["new_exact_turns"] == ["H01:1"]
    assert paired["new_exact_with_direct_model_evidence"] == [
        {"id": "H01:1", "newly_correct_model_terms": ["budget_cents"], "model_route_credited": False}
    ]


def test_audit_rejects_unmatched_fixture_and_duplicate_rows():
    with pytest.raises(ValueError, match="digest"):
        audit({"case_digest": "different", "rows": []})
    with pytest.raises(ValueError, match="Duplicate"):
        audit(receipt(row("H01"), row("H01")))


def test_exploratory_single_day_duplicate_never_waives_ranges_or_blockers():
    single = row("H09")
    single["output"] = {**single["output"], "terms": {**single["output"]["terms"], "end_date": "2026-02-12"}}
    date_range = row("H03")
    date_range["output"] = {**date_range["output"], "terms": {**date_range["output"]["terms"], "end_date": "2026-02-06"}}
    extra_blocker = row("H01")
    extra_blocker["output"] = {**extra_blocker["output"], "unresolved": ["other_clause"],
                               "terms": {**extra_blocker["output"]["terms"], "end_date": "2026-02-06"}}
    result = audit(receipt(single, date_range, extra_blocker))
    assert result["summary"]["A:rules"]["visible_exact"] == 0
    sensitivity = result["exploratory_redundant_end_date"]["groups"]["A:rules"]
    assert sensitivity["eligible_opening"] == {
        "matched_turns": 3, "original_exact": 0, "adjusted_exact": 1, "gained": ["H09:1"], "lost": []
    }
