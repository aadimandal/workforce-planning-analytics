"""Check that guided continuation retains source-bound fields across chat turns."""

from fastapi.testclient import TestClient

from backend.main import app, store
from examples.benchmark_adaptive_dialogue import checked
from examples.domain_orchestration_baseline import seed
from examples.reviewed_example_baseline import _counts


def test_guided_handoff_preserves_confirmed_forecast_fields_and_requires_scope_review():
    with TestClient(app) as client:
        context = seed(client)["base"]
        workspace = context["workspace_id"]
        initial_counts = _counts(store, workspace)
        request = {**context, "provider": {"mode": "rules"}}
        original = "Please forecast demand there on 2026-02-10 for role trainer."
        clarification = "The site I mean is South."
        initial = checked(client.post("/api/chat", json={**request, "message": original}))
        continued = checked(client.post("/api/chat", json={
            **request, "conversation_id": initial["conversation_id"], "message": clarification,
        }))
        path = f"/api/workspaces/{workspace}/guided-decisions"
        assert client.post(path, json=initial["guided_start"]).status_code == 409
        reference = continued["guided_start"]
        forged = {**reference["conversation_ref"], "review_id": "0" * 32}
        assert client.post(path, json={**reference, "conversation_ref": forged}).status_code == 404
        draft = checked(client.post(path, json={**reference, "statement": "Forecast north in July."}))
        expected = {"start_date": "2026-02-10", "end_date": "2026-02-10", "location": "south", "role": "trainer"}
        assert draft["fields"] == expected
        assert draft["pending"] == ["original_statement"]
        assert draft["statement"] == clarification
        assert draft["evidence"]["role"]["source_statement"] == original
        assert draft["evidence"]["location"]["source_statement"] == clarification
        resource = f"{path}/{draft['id']}"
        assert client.post(resource + "/review", json={"revision": draft["revision"]}).status_code == 422
        separate = checked(client.patch(resource, json={
            "revision": draft["revision"], "changes": {}, "separate_scope": True,
        }))
        accepted = checked(client.post(resource + "/review", json={"revision": separate["revision"]}))
        spec = accepted["handoff"]["specification"]
        assert {field: spec["canonical"][field] for field in expected} == expected
        assert spec["scope_selected_separately"]
        assert _counts(store, workspace) == initial_counts


def test_dated_prediction_and_estimate_cannot_fall_through_to_staffing_solve():
    with TestClient(app) as client:
        context = seed(client)["base"]
        workspace = context["workspace_id"]
        initial_counts = _counts(store, workspace)
        request = {**context, "provider": {"mode": "rules"}}
        for message, site, day in (
            ("Does the predicted demand on 2026-02-07 for the desk role at South look quiet or busy?",
             "south", "2026-02-07"),
            ("Could I get a forward estimate of booking demand North will see on 2026-02-12 for the desk role?",
             "north", "2026-02-12"),
            ("Give me a look ahead at North's booking volume on 2026-02-09 for the desk role.",
             "north", "2026-02-09"),
        ):
            response = checked(client.post("/api/chat", json={**request, "message": message}))
            assert response.get("run_id") is None and response.get("action") is None
            assert response["material_integrity"]["operation"] == "demand_forecast"
            draft = checked(client.post(f"/api/workspaces/{workspace}/guided-decisions",
                                        json=response["guided_start"]))
            assert draft["fields"] == {
                "start_date": day, "end_date": day, "location": site, "role": "desk",
            }
        assert _counts(store, workspace) == initial_counts
