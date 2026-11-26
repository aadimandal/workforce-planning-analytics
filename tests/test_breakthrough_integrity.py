"""Acceptance cases for source-bound conversation and pre-publication checking."""

from io import BytesIO

from fastapi.testclient import TestClient
from openpyxl import load_workbook
import pytest

from backend.chat import material_integrity
from backend.main import app, store
from examples.domain_orchestration_baseline import seed
from examples.reviewed_example_baseline import _counts


@pytest.fixture(scope="module")
def studio():
    with TestClient(app) as client:
        context = seed(client)
        yield client, context


def ask(client, scope, message, conversation_id=None):
    response = client.post("/api/chat", json={**scope, "provider": {"mode": "rules"},
                                             "message": message, "conversation_id": conversation_id})
    assert response.status_code == 200, response.text
    return response.json()


def terms(row):
    return {clause["field"]: clause for clause in row["material_integrity"]["requirements"]}


def test_historical_wrong_forecast_uses_forecast_only(studio):
    client, context = studio
    scope = context["base"]
    before = _counts(store, scope["workspace_id"])
    reply = ask(client, scope, "What does demand look like for the desk role at North, from 2026-02-06 through 2026-02-08? I'd like a forecast for that window.")
    assert reply["understood"] == ["demand_forecast"]
    assert reply["scope"] == {"location": "north", "role": "desk", "start": "2026-02-06", "end": "2026-02-08", "days": 3}
    assert reply["material_integrity"]["ready"]
    assert reply["material_integrity"]["operational"]["intervals"] == 12
    assert reply["run_id"] is None and reply["download_url"] is None
    assert _counts(store, scope["workspace_id"]) == before


@pytest.mark.parametrize("message,blocker", [
    ("For South on 2026-02-05, only consider queue plans where nobody waits more than seven minutes.", "maximum_wait"),
    ("At South on 2026-02-07, could any wait exceed 450 seconds?", "maximum_wait"),
    ("I need no demand forecast at North on 2026-02-07.", "operation"),
    ("Forecast demand at North on 2026-02-07. Please circle back with the payroll estimate.", "second_operation"),
    ("Forecast demand at North on 2026-02-07 with no role trainer.", "role"),
    ("Forecast demand at North, not North, on 2026-02-07.", "location"),
    ("Forecast demand there on 2026-02-05 if every employee has a meal break.", "additional_clause"),
])
def test_blocked_requests_have_source_and_zero_effects(studio, message, blocker):
    client, context = studio
    before = _counts(store, context["base"]["workspace_id"])
    result = ask(client, context["base"], message)
    assert result["run_id"] is None and result["download_url"] is None and "action" not in result
    assert not result["material_integrity"]["ready"]
    assert terms(result)[blocker]["validation_status"] != "supported"
    low, high = terms(result)[blocker]["source_span"]
    assert message[low:high]
    assert _counts(store, context["base"]["workspace_id"]) == before


def test_clarification_topic_switch_and_single_field_correction(studio):
    client, context = studio
    scope = context["base"]
    before = _counts(store, scope["workspace_id"])
    first = ask(client, scope, "Can you forecast desk demand there for 2026-02-05?")
    assert terms(first)["location"]["validation_status"] == "missing"
    conversation = first["conversation_id"]
    settings = ask(client, scope, "Show me the configured roles.", conversation)
    assert settings["understood"] == ["planning_settings"]
    clarified = ask(client, scope, "By there I meant South.", conversation)
    corrected = ask(client, scope, "No, the forecast should be for North. Same role and day.", conversation)
    assert clarified["scope"]["location"] == "south" and corrected["scope"]["location"] == "north"
    assert terms(corrected)["role"]["source_statement"] == terms(first)["role"]["source_statement"]
    assert terms(corrected)["dates"]["value"] == ["2026-02-05", "2026-02-05"]
    assert _counts(store, scope["workspace_id"]) == before


def test_excluded_site_is_removed_and_independently_rechecked(studio):
    client, context = studio
    payload = context["base"]
    result = ask(client, payload, "Forecast demand at both sites excluding North on 2026-02-07.")
    assert result["material_integrity"]["ready"]
    assert result["scope"]["location"] == "south"
    assert terms(result)["excluded_location:north"]["negated"]


def test_incomplete_forecast_grid_is_blocked_before_any_artifact(studio, monkeypatch):
    client, context = studio
    actual = material_integrity.forecast_scope

    def missing_row(*args, **kwargs):
        metadata, frame = actual(*args, **kwargs)
        return metadata, frame.iloc[1:]

    monkeypatch.setattr(material_integrity, "forecast_scope", missing_row)
    result = ask(client, context["base"], "Forecast demand at North on 2026-02-07.")
    assert result["run_id"] is None and "material_integrity" not in result
    assert "did not reconcile" in result["reply"]


def test_partial_release_and_preservation_survive_followup_with_no_authorization(studio):
    client, context = studio
    workspace = context["base"]["workspace_id"]
    scope = {"workspace_id": workspace, "workforce_schedule_id": context["named"]}
    before = _counts(store, workspace)
    open_review = ask(client, scope, "Please set up a release review for shift-maria. Still checking what cancellation pay applies.")
    assert terms(open_review)["cancellation_pay"]["validation_status"] == "missing"
    conversation = open_review["conversation_id"]
    continued = ask(client, scope, "$19.50 applies to that shift.", conversation)
    assert terms(continued)["cancellation_pay"]["value"] == 1950
    result = ask(client, scope, "That release is still for Maria. This review also needs to guarantee that shift-jordan stays protected.", conversation)
    assert terms(result)["release_assignment"]["value"] == "shift-maria"
    assert terms(result)["cancellation_pay"]["value"] == 1950
    assert terms(result)["retained_commitment"]["value"] == "shift-jordan"
    assert not result["material_integrity"]["ready"] and "action" not in result
    assert _counts(store, workspace) == before


def test_named_artifact_contains_independent_decision_witness(studio):
    client, context = studio
    schedule = client.get(context["workforce"] + "/schedules/" + context["named"]).json()
    report = schedule["result"]["decision_verification"]
    assert report["verified_assignments"] == len(schedule["result"]["assignments"])
    assert report["labor_wage_cent_minutes"] == sum(x["labor_cost_sixtieth_cents"] for x in schedule["result"]["assignments"])
    book = load_workbook(BytesIO(client.get(schedule["schedule"]["download_url"]).content), read_only=True)
    assert dict(book["Decision verification"].values)["verified assignments"] == report["verified_assignments"]


def test_alternative_budget_scope_is_quantified_without_persistence(studio):
    client, context = studio
    before = _counts(store, context["base"]["workspace_id"])
    result = ask(client, context["base"], "For 2026-02-05, does the $100 budget mean per site or combined with full coverage?")
    proof = result["material_integrity"]
    assert not proof["ready"] and "action" not in result
    assert terms(result)["allocation"]["validation_status"] == "ambiguous"
    assert proof["operational"]["shared_wage_floor_cents"] == 17000
    assert proof["operational"]["site_wage_floor_cents"] == {"north": 8500, "south": 8500}
    assert result["run_id"] is None and _counts(store, context["base"]["workspace_id"]) == before
