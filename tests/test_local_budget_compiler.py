"""Development grammar and permit-only review for the expanded wage-cap compiler."""
from datetime import date
from io import BytesIO

from fastapi.testclient import TestClient
from openpyxl import load_workbook

from backend.main import app
from test_adaptive_api import approved_data, checked, result


def say(client, context, text):
    reply = checked(client.post("/api/chat", json={**context, "message": text, "provider": {"mode": "rules"}}))
    assert not reply["run_id"] and not reply["facts"]
    return reply


def test_review_retains_wage_scope_and_no_generic_plan():
    with TestClient(app) as client:
        workspace = checked(client.post("/api/workspaces"))["id"]
        context = {"workspace_id": workspace, "planning_input_id": approved_data(client, workspace)}
        examples = (
            ("Please limit direct labor costs to USD 725.14.", {"budget_cents": 72514}),
            ("For Friday at North, the maximum payroll is 950 US dollars.",
             {"budget_cents": 95000, "location": "north", "start_date": "2026-03-13", "horizon_days": 1}),
            ("Our total direct wages must not exceed $1,075.25 on 2026-03-12.",
             {"budget_cents": 107525, "start_date": "2026-03-12", "horizon_days": 1}),
            ("Keep the paid wage bill at or below 900 USD across all sites and cover every required shift.",
             {"budget_cents": 90000, "location": None, "coverage_policy": "require_full_coverage"}),
            ("Spend no more than $635 on payroll across both sites and permit coverage gaps.",
             {"budget_cents": 63500, "location": None, "coverage_policy": "allow_shortages"}),
            ("The wage cap in North is $840.50 from 2026-03-10 to 2026-03-12.",
             {"budget_cents": 84050, "location": "north", "start_date": "2026-03-10", "horizon_days": 3}),
        )
        for text, fields in examples:
            action = say(client, context, text)["action"]
            trace = action["formulation"]
            assert action["mode"] == "budget" and trace["source"]["statement"] == text
            assert {row["field"]: row["value"] for row in trace["requirements"]} == fields, text
            assert all(row["source_text"] in text for row in trace["requirements"])
            assert trace["requirements"][0]["operator"] == "<="
        denied = (
            "Do not spend less than $900.",
            "Keep wages under $900.",
            "Payroll should be at most USD 900.",
            "Cap wages at 3,000 Canadian dollars.",
            "Limit direct wages to $750 except if Natalie works.",
            "Cap wages at $800 at North for Tuesday and Thursday.",
            "Strictly cap payroll at $450 and cover every required shift or allow shortages.",
            "Limit wages to $500.000.",
            "Limit direct wages to -USD 500.",
            "Cap payroll at $600 for March 32, 2026.",
            "Cap payroll at $1,000,000,000.01.",
            "At North, cap wages in South at USD 350.",
            "Cap wages at $500 for March 20, 2026.",
        )
        for text in denied:
            assert not (say(client, context, text).get("action") or {}).get("formulation"), text

        unapproved = checked(client.post("/api/workspaces"))["id"]
        no_input = say(client, {"workspace_id": unapproved}, "Please limit direct labor costs to USD 725.14.")
        assert not no_input.get("action")


def test_confirmed_review_pins_exact_bound_and_exports_ledger():
    with TestClient(app) as client:
        workspace = checked(client.post("/api/workspaces"))["id"]
        input_id = approved_data(client, workspace)
        context = {"workspace_id": workspace, "planning_input_id": input_id}
        text = "At North for Friday, cap payroll at 700 USD and allow coverage gaps."
        action = say(client, context, text)["action"]
        endpoint = f"/api/workspaces/{workspace}/adaptive/proposals"
        request = {key: action[key] for key in
                   ("location", "budget_cents", "start_date", "horizon_days", "coverage_policy", "formulation_ref")}
        request["planning_input_id"] = input_id
        assert client.post(endpoint, json={**request, "budget_cents": 69999}).status_code == 422
        assert client.post(endpoint, json={**request, "location": "south"}).status_code == 422
        assert client.post(endpoint, json={**request, "start_date": date(2026, 3, 12).isoformat()}).status_code == 422
        assert client.post(endpoint, json={**request, "coverage_policy": "require_full_coverage"}).status_code == 422
        record = result(client, client.post(endpoint, json=request))
        trace = record["run"]["formulation"]
        rows = {row["field"]: row for row in trace["requirements"]}
        assert trace["source"]["statement"] == text
        assert rows["budget_cents"]["confirmation"] == "confirmed"
        assert rows["budget_cents"]["result"]["actual_wage_cent_minutes"] <= 70000 * 60
        assert rows["location"]["result"]["locations"] == ["north"]
        assert rows["coverage_policy"]["classification"] == "soft"
        workbook = load_workbook(BytesIO(client.get(record["download_url"]).content), read_only=True)
        try:
            exported = list(workbook["Requirement trace"].values)
            read = [dict(zip(exported[0], row)) for row in exported[1:]]
            assert any(row["operator"] == "<=" and row["source_text"] == "700 USD" for row in read)
        finally:
            workbook.close()


def test_unquantified_ceiling_requests_end_before_ordinary_payroll():
    with TestClient(app) as client:
        workspace = checked(client.post("/api/workspaces"))["id"]
        context = {"workspace_id": workspace, "planning_input_id": approved_data(client, workspace)}
        for text in (
            "Plan with a payroll ceiling for Friday.",
            "Cap our wages when you plan Friday.",
            "Payroll must never exceed the cap.",
        ):
            reply = say(client, context, text)
            assert not reply.get("action")
            assert "wage cap" in reply["reply"] or "wage budget" in reply["reply"]
        control = checked(client.post("/api/chat", json={**context, "message": "Show payroll for Friday."}))
        assert control["run_id"] and control["facts"]
