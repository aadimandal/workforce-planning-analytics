"""An unresolved money input must not be replaced by a wage estimate."""
from fastapi.testclient import TestClient

from backend.chat.intent_validation import _has_monetary_amount
from backend.main import app
from test_adaptive_api import approved_data, checked


def test_unreviewed_monetary_constraints_never_generate_a_labor_plan():
    with TestClient(app) as client:
        workspace = checked(client.post("/api/workspaces"))["id"]
        context = {"workspace_id": workspace, "planning_input_id": approved_data(client, workspace)}
        statements = (
            "Spend exactly £615.01, including all shift starts.",
            "At North make wages 786 Canadian dollars and seasonally trim hours.",
            "When paying for Thursday, impose a ceiling of $1,241.56.",
            "Let South wages stay at 605.05 EUR unless Peyton covers.",
            "On Wednesdays we only have $845.75 to cover the payroll.",
            "Our permissible dispatch wage spend for every site is CAD 503.40.",
            "Under this rule, make wages below 1,059.50 euros.",
            "This month's labor target is ¥95,700 and I'd like to preserve our commitments.",
            "No overtime and keep the wage bill at 583.75 Australian dollars.",
        )
        for message in statements:
            result = checked(client.post("/api/chat", json={**context, "message": message}))
            assert result.get("action") is None, message
            assert result["run_id"] is None and not result["facts"], message

        checked_cap = checked(client.post("/api/chat", json={**context, "message": "The hard budget is $700.50."}))
        assert checked_cap["run_id"] is None
        assert checked_cap["action"]["budget_cents"] == 70050

        reviewed_cap = checked(client.post("/api/chat", json={**context,
                                      "message": "Payroll must never go above 920.33 USD for Friday."}))
        assert reviewed_cap["action"]["budget_cents"] == 92033 and not reviewed_cap["run_id"]

        read = checked(client.post("/api/chat", json={**context, "message": "Show wages and paid hours for Friday."}))
        assert read["run_id"] and read["facts"]


def test_pounds_need_a_monetary_context():
    assert not _has_monetary_amount("Forecast 150 pounds of handled freight.")
    assert _has_monetary_amount("Do not spend more than 150 pounds this week.")
    assert _has_monetary_amount("We only have 150 pounds sterling.")
