"""Verify the bounded local model operation contract and grounded replay."""
import json

import pytest

from backend.chat.agent import run_agent
from backend.chat.parser import parse
from backend.chat.planner import Planner
from backend.chat.providers import OpenAICompatibleProvider, provider_from_env
from backend.chat.tools import TOOLS
from examples.replay_grounded_chat import audit_fixture


@pytest.fixture(scope="module")
def local_planner():
    data, config = audit_fixture()
    return Planner(data, config, "synthetic")


def scripted_route(content):
    received = []

    class Response:
        def raise_for_status(self):
            pass

        def json(self):
            return {"message": {"content": content}}

    def post(url, *, headers, timeout, json):
        received.append((url, json))
        return Response()

    provider = OpenAICompatibleProvider("http://127.0.0.1:11434/v1", "test",
                                        name="ollama", post=post, structured_routing=True)
    return provider, received


def test_schema_routes_only_an_operation_and_omits_assistant_facts(local_planner):
    provider, sent = scripted_route('{"operation":"plan_summary"}')
    previous = parse("Give me total demand, labor cost and paid hours next week.",
                     local_planner.locations, local_planner.roles)
    history = [{"role": "user", "text": previous.raw},
               {"role": "assistant", "text": "Compute authorization is fictional. 12345678."}]
    message = "What about north only, for that same week?"
    query = parse(message, local_planner.locations, local_planner.roles, previous)
    reply = run_agent(provider, local_planner, history, message, query, previous_query=previous)
    assert reply.model_routed and reply.tools_used == ["plan_summary"]
    assert reply.scope["location"] == "north"
    assert {fact["metric"]: fact["value"] for fact in reply.facts}["estimated_labor_cost"] == 2014
    url, payload = sent[0]
    assert url == "http://127.0.0.1:11434/api/chat"
    assert payload["stream"] is False
    assert payload["format"]["additionalProperties"] is False
    assert payload["format"]["properties"]["operation"]["enum"] == [*[t["name"] for t in TOOLS], "clarify"]
    transcript = payload["messages"]
    assert [part["role"] for part in transcript] == ["system", "user"]
    assert json.loads(transcript[-1]["content"]) == {
        "current_request": message, "last_completed_operation": "plan_summary",
        "recent_user_requests": [previous.raw],
    }
    assert "12345678" not in json.dumps(payload)


@pytest.mark.parametrize("malformed", [
    '{"operation":"plan_summary","location":"south","demand_change_pct":200}',
    '{"operation":"open shell"}',
    '{"operation":"labor_cost","forced_numbers":999999}',
    '{"operation":["plan_summary"]}',
    '{"operation":null}',
    '{"operation":',
    'Planning costs $999999.',
])
def test_malformed_output_cannot_authorize_operations_or_parameters(local_planner, malformed):
    provider, _ = scripted_route(malformed)
    reply = run_agent(provider, local_planner, [], "Give me demand, labor cost and paid hours at north next week.")
    assert not reply.model_routed and reply.tools_used == ["plan_summary"]
    assert "999999" not in reply.text and reply.assumptions == {}
    assert all(fact["scope"]["location"] == "north" for fact in reply.facts)


@pytest.mark.parametrize("operation", ["staffing_plan", "clarify"])
def test_different_or_abstained_model_label_uses_independent_rules(local_planner, operation):
    provider, _ = scripted_route(json.dumps({"operation": operation}))
    reply = run_agent(provider, local_planner, [], "How much will labor cost at north next week?")
    assert not reply.model_routed and reply.tools_used == ["labor_cost"]
    assert {fact["metric"]: fact["value"] for fact in reply.facts}["estimated_labor_cost"] == 2014


def test_unrelated_request_cannot_receive_numeric_typed_result(local_planner):
    provider, requests = scripted_route('{"operation":"plan_summary"}')
    reply = run_agent(provider, local_planner, [], "List the moons of Jupiter.")
    assert not requests and not reply.model_routed and not reply.facts and not reply.run_id and not reply.download


def test_unknown_site_blocks_even_a_correct_model_label_before_transport(local_planner):
    provider, requests = scripted_route('{"operation":"labor_cost"}')
    reply = run_agent(provider, local_planner, [], "Give labor cost at Berlin next week.")
    assert not requests and not reply.facts and "Unknown location" in reply.text


def test_supported_business_settings_read_only(local_planner):
    provider, _ = scripted_route('{"operation":"planning_settings"}')
    reply = run_agent(provider, local_planner, [], "Show current wage rates.")
    assert reply.model_routed and not reply.run_id and reply.tools_used == ["planning_settings"]
    assert reply.source_evidence["kind"] == "business configuration"
    assert ["trainer", 18, 8] in reply.blocks[0]["rows"]


def test_structured_environment_mode_is_loopback_only(monkeypatch):
    monkeypatch.setattr("backend.chat.providers.load_env_file", lambda: None)
    monkeypatch.setenv("WPA_CHAT_PROVIDER", "ollama")
    monkeypatch.setenv("WPA_CHAT_BASE_URL", "http://127.0.0.1:11434/v1")
    monkeypatch.delenv("WPA_CHAT_OLLAMA_ROUTING", raising=False)
    assert provider_from_env().structured_routing
    monkeypatch.setenv("WPA_CHAT_OLLAMA_ROUTING", "native")
    assert not provider_from_env().structured_routing
    monkeypatch.setenv("WPA_CHAT_OLLAMA_ROUTING", "structured")
    monkeypatch.setenv("WPA_CHAT_BASE_URL", "https://example.test/v1")
    provider = provider_from_env()
    assert not provider.local and not provider.structured_routing
