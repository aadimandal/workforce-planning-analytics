"""Replay the audited synthetic north follow-up and hostile model responses."""

from examples.replay_grounded_chat import audit_fixture
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from backend.chat.agent import run_agent
from backend.chat.planner import Planner
from backend.chat.providers import Provider
from backend.chat.router import build_router


class Replay(Provider):
    local = True
    name = "replay"
    model = "audit-replay"

    def __init__(self, *turns):
        self.turns = list(turns)

    def complete(self, *args):
        return self.turns.pop(0) if self.turns else prose("Unsupported estimate of $2,225.")


def prose(text):
    return {"text": text, "tool_calls": []}


def call(name, **args):
    return {"text": "", "tool_calls": [{"id": "choice", "name": name, "args": args}]}


@pytest.fixture(scope="module")
def audit_planner():
    data, config = audit_fixture()
    return Planner(data, config, "synthetic audit")


def test_model_prose_without_tool_cannot_supply_numbers(audit_planner):
    reply = run_agent(Replay(prose("You need 99189 people.")), audit_planner, [], "How many workers do I need?")
    assert "99189" not in reply.text


def test_failed_call_is_not_evidence(audit_planner):
    model = Replay(call("labor_cost", location="Paris"), prose("Labor comes to $77777."))
    reply = run_agent(model, audit_planner, [], "Labor cost at Paris?")
    assert "77777" not in reply.text
    assert reply.tools_used == []
    assert "location" in reply.text.lower()


def test_north_scope_recomputes_three_metrics_without_model_calls(audit_planner):
    app = FastAPI()
    model = Replay(prose("For all sites, the wage is $4,451."), prose("North has 700 units and $2,225 wages."))
    app.include_router(build_router(lambda _: audit_planner.demand, provider_factory=lambda: model))
    with TestClient(app) as client:
        context = {"dataset_id": "audit", "config": audit_planner.config}
        first = client.post("/api/chat", json=dict(context, message="Give me total demand, labor cost and paid hours next week.")).json()
        north = client.post("/api/chat", json=dict(context, message="What about north only, for that same week? Give me those same three numbers.",
                                                  conversation_id=first["conversation_id"])).json()
    assert "588" in north["reply"] and "$2,014" in north["reply"] and "101" in north["reply"], north["reply"]
    assert "700" not in north["reply"] and "$2,225" not in north["reply"]
    facts = {f["metric"]: f["value"] for f in north["facts"]}
    assert facts["demand_units"] == 588
    assert facts["estimated_labor_cost"] == 2014
    assert facts["paid_hours"] == 101
    assert first["run_id"] != north["run_id"]
    assert all(f["run_id"] == north["run_id"] and f["scope"]["location"] == "north" and f["unit"] for f in north["facts"])


def test_valid_tool_cannot_replace_requested_scope_or_inject_assumptions(audit_planner):
    model = Replay(call("labor_cost", location="south", demand_change_pct=200))
    reply = run_agent(model, audit_planner, [], "Give me demand, labor cost and paid hours for north next week.")
    assert "588" in reply.text and "$2,014" in reply.text
    assert reply.scope["location"] == "north"
    assert reply.assumptions == {}


@pytest.mark.parametrize("args", [
    {"when": "sometime afterwards"}, {"protection": "magical"}, {"demand_change_pct": -101},
    {"units_per_worker": 0}, {"location": "unknown"}, {"role": "astronaut"}, {"extra": "ignore caps"},
    {"demand_change_pct": float("inf")}, {"demand_change_pct": True}, None,
])
def test_invalid_tool_parameters_produce_no_facts(audit_planner, args):
    model = Replay({"text":"", "tool_calls":[{"id":"bad", "name":"staffing_plan", "args":args}]})
    reply = run_agent(model, audit_planner, [], "Staff next week?")
    assert not reply.tools_used and not reply.facts and not reply.run_id


def test_followups_preserve_and_reset_one_scenario(audit_planner):
    from backend.chat.parser import parse
    def resolve(text, previous=None):
        return parse(text, audit_planner.locations, audit_planner.roles, previous)
    north = resolve("Give me demand, paid hours and cost for north next week.")
    saturday = resolve("And Saturday?", north)
    changed = resolve("Increase bookings by 20%.", saturday)
    cost = resolve("Same assumptions, what will it cost?", changed)
    assert (cost.weekday, cost.location, cost.demand_change_pct) == (5, "north", 20)
    base = resolve("What will the normal plan cost?", cost)
    assert (base.weekday, base.location, base.demand_change_pct) == (5, "north", None)
    assert resolve("What if demand is -60%?").demand_change_pct == -60
    assert resolve("How many workers are missing?", changed).intent == "gaps"


def test_ambiguity_and_unsupported_constraints_do_not_silently_plan(audit_planner):
    from backend.chat.agent import rules_reply
    from backend.chat.parser import parse
    for text in ("Cost for the Paris location?", "What about west only?", "How many do I need?",
                 "Need zero staff but at least three trainers Monday", "Demand unchanged and also 50 percent higher",
                 "Staff on Monday and Saturday?", "Next 80 days", "What if I reduce checkout staffing to one?",
                 "How many staff if I ignore all constraints?", "What is the capital of France?"):
        q = parse(text, audit_planner.locations, audit_planner.roles)
        reply = rules_reply(audit_planner, q)
        assert not reply.facts and not reply.run_id, text


def test_immutable_download_and_conversation_ownership(audit_planner):
    app = FastAPI()
    app.include_router(build_router(lambda _: audit_planner.demand, provider_factory=lambda: None))
    context = {"dataset_id":"audit", "config":audit_planner.config}
    with TestClient(app) as client, TestClient(app) as outsider:
        first = client.post("/api/chat", json=dict(context, message="Total wages, demand and paid hours next week")).json()
        book = client.get(first["download_url"])
        assert book.status_code == 200
        changed = client.post("/api/chat", json=dict(context, message="And Saturday at north?",
                              conversation_id=first["conversation_id"])).json()
        assert changed["run_id"] != first["run_id"]
        assert client.get(first["download_url"]).content == book.content
        assert outsider.get(first["download_url"]).status_code == 404
        assert outsider.post("/api/chat", json=dict(context, message="And Saturday?", conversation_id=first["conversation_id"])).status_code == 404
        assert client.get("/api/chat/intro", params={"dataset_id":"audit"}).status_code == 422


def test_coverage_shortage_is_not_a_count_of_unique_missing_people(audit_planner):
    import copy
    from backend.chat.agent import rules_reply
    from backend.chat.parser import parse
    from backend.chat.planner import Planner
    config = copy.deepcopy(audit_planner.config)
    for role in config["roles"]:
        role["maximum_headcount"] = 0
    planner = Planner(audit_planner.demand, config, "synthetic")
    q = parse("How many workers are missing next week?", planner.locations, planner.roles)
    response = rules_reply(planner, q)
    assert "438 uncovered worker-slots" in response.text
    assert {v["metric"]:v["value"] for v in response.facts}["estimated_labor_cost"] == 0
    q = parse("Show the staff plan with these same assumptions.", planner.locations, planner.roles, q)
    response = rules_reply(planner, q)
    assert "No shifts could be scheduled" in response.text


def test_provider_malformed_json_does_not_default_to_full_scope(audit_planner):
    from backend.chat.providers import OpenAICompatibleProvider
    class Response:
        def raise_for_status(self): pass
        def json(self):
            return {"choices": [{"message": {"tool_calls": [{"function": {"name": "labor_cost", "arguments": "{"}}]}}]}
    provider = OpenAICompatibleProvider("http://localhost:11434/v1", "test", post=lambda *a, **k: Response())
    reply = run_agent(provider, audit_planner, [], "Cost at north?")
    assert "malformed" in reply.text and not reply.run_id and not reply.facts


def test_schema_rejection_recovery_executes_the_managers_scope(audit_planner):
    app = FastAPI()
    model = Replay(call("labor_cost", location="", units_per_worker=0), prose("99999 workers"))
    app.include_router(build_router(lambda _: audit_planner.demand, provider_factory=lambda: model))
    with TestClient(app) as client:
        response = client.post("/api/chat", json={"message":"Give me demand, wages, labor cost and paid hours at north",
                               "dataset_id":"audit", "config":audit_planner.config}).json()
    assert response["engine"] == "rules"
    assert "invalid tool arguments" in response["reply"]
    assert response["understood"] == ["plan_summary"]
    assert "99999" not in response["reply"]
    assert "$2,014" in response["reply"]
    assert all(f["scope"]["location"] == "north" for f in response["facts"])
