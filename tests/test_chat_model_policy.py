"""Zero-cost provider wiring, scope boundaries and verified deterministic fallback."""
import json

from fastapi import FastAPI
from fastapi.testclient import TestClient
import httpx
import pandas as pd
import pytest

from backend.chat.gemini import GEMINI_SYNTHETIC_REQUESTS, GeminiProvider
from backend.chat.providers import OllamaProvider, Provider, provider_from_env
from backend.chat.router import DEMO_CONFIG, SAMPLE, build_router

PROMPT = GEMINI_SYNTHETIC_REQUESTS[0]


def client_for(factory=provider_from_env, dataset_lookup=lambda identifier: None):
    app = FastAPI()
    app.include_router(build_router(dataset_lookup, provider_factory=factory))
    return TestClient(app)


class Local(Provider):
    name, model, local, structured_routing = "ollama", "installed-test", True, True

    def __init__(self):
        self.calls = []

    def complete(self, system, transcript, tools):
        self.calls.append(transcript)
        return {"tool_calls": [{"id": "1", "name": "demand_forecast", "args": {}}]}


def fake_gemini(monkeypatch, status=200, operation="demand_forecast"):
    sent = []

    def transport(url, **options):
        sent.append(options["json"])
        payload = {"candidates": [{"finishReason": "STOP", "content": {
            "parts": [{"text": json.dumps({"operation": operation})}]
        }}]}
        return httpx.Response(status, json=payload, request=httpx.Request("POST", url))

    provider = GeminiProvider("test-only", post=transport)
    monkeypatch.setattr("backend.chat.model_policy.gemini_from_env", lambda: provider)
    monkeypatch.setattr("backend.chat.model_policy.gemini_configuration",
                        lambda: {"status": "available", "model": provider.model})
    return sent


@pytest.mark.parametrize(("kind", "url", "model"), [
    ("anthropic", "http://127.0.0.1:11434/v1", "anything"),
    ("openai", "http://127.0.0.1:11434/v1", "anything"),
    ("ollama", "https://example.org/v1", "anything"),
    ("ollama", "http://127.0.0.1:11434@external.test/v1", "anything"),
    ("ollama", "http://127.0.0.1:11434/v1?model_name=other", "anything"),
    ("ollama", "http://127.0.0.1:11434/v1", "qwen3:4b-cloud"),
])
def test_runtime_never_selects_a_paid_or_cloud_model(monkeypatch, kind, url, model):
    monkeypatch.setattr("backend.chat.providers.load_env_file", lambda: None)
    monkeypatch.setenv("ANTHROPIC_API_KEY", "unit-test-only")
    monkeypatch.setenv("WPA_CHAT_PROVIDER", kind)
    monkeypatch.setenv("WPA_CHAT_BASE_URL", url)
    monkeypatch.setenv("WPA_CHAT_MODEL", model)
    assert provider_from_env() is None


def test_catalog_selects_only_verified_local_model(monkeypatch):
    sent = []

    def local(method, url, **options):
        sent.append((method, url, options.get("json")))
        if url.endswith("/api/status"):
            body = {"cloud": {"disabled": True}}
        elif url.endswith("/api/tags"):
            body = {"models": [{"name": "qwen-local:1b", "size": 100},
                               {"name": "m:4b-cloud", "size": 100},
                               {"name": "quiet-alias", "size": 100, "remote_host": "nonlocal.test"},
                               {"name": "empty:1b", "size": 0}]}
        elif url.endswith("/api/show"):
            body = {"capabilities": ["completion"]}
        else:
            body = {"message": {"content": '{"operation":"demand_forecast"}'}}
        return httpx.Response(200, json=body, request=httpx.Request(method, url))

    monkeypatch.setattr("backend.chat.providers.loopback_request", local)
    provider = OllamaProvider("http://127.0.0.1:11434/v1", "default:1b")
    with client_for(lambda: provider) as client:
        catalog = client.get("/api/chat/providers").json()
        assert catalog["ollama"] == {"status": "available", "models": ["qwen-local:1b"], "default_model": "default:1b"}
        result = client.post("/api/chat", json={"message": PROMPT,
                             "provider": {"mode": "ollama", "model": "qwen-local:1b"}}).json()
        assert result["ai"] == {"provider": "ollama", "local": True, "model": "qwen-local:1b"}
        assert result["understood"] == ["demand_forecast"] and result["facts"]
        assert sent[-1][2]["model"] == "qwen-local:1b"
        assert sent[-1][2]["think"] is False
        denied = client.post("/api/chat", json={"message": PROMPT,
                             "provider": {"mode": "ollama", "model": "quiet-alias"}}).json()
        assert denied["model_status"] == "unavailable" and denied["engine"] == "rules"
        assert sum(url.endswith("/api/chat") for _, url, _ in sent) == 1


@pytest.mark.parametrize("cloud", [{"disabled": False}, {}, {"disabled": "true"}])
def test_cloud_off_requires_an_explicit_daemon_report(monkeypatch, cloud):
    calls = []

    def local(method, url, **_):
        calls.append(url)
        return httpx.Response(200, json={"cloud": cloud}, request=httpx.Request(method, url))

    monkeypatch.setattr("backend.chat.providers.loopback_request", local)
    with client_for(lambda: OllamaProvider("http://127.0.0.1:11434/v1", "installed:1b")) as client:
        raw = client.post("/api/chat", json={"message": PROMPT}).json()
        assert raw["engine"] == "rules" and raw["model_status"] == "unavailable"
        assert all(url.endswith("/api/status") for url in calls)


def test_external_opt_in_only_sends_fixed_sample_question_and_never_history(monkeypatch):
    posts = fake_gemini(monkeypatch)
    local = Local()
    with client_for(lambda: local) as client:
        private_marker = "PRIVATE_ROSTER_MARKER"
        first = client.post("/api/chat", json={"message": private_marker, "provider": {"mode": "rules"}}).json()
        intro = client.post("/api/chat/intro", json={"provider": {"mode": "gemini"}}).json()
        assert intro["ai"]["provider"] == "gemini" and posts == []
        opted_in = client.post("/api/chat", json={
            "message": PROMPT.upper(), "conversation_id": first["conversation_id"], "provider": {"mode": "gemini"}
        }).json()
        assert opted_in["engine"] == "ai" and opted_in["ai"]["provider"] == "gemini"
        assert opted_in["understood"] == ["demand_forecast"] and opted_in["facts"]
        assert len(posts) == 1 and private_marker not in str(posts)
        assert posts[0]["contents"][0]["parts"][0]["text"] == json.dumps({"current_request": PROMPT})
        client.post("/api/chat", json={"message": PROMPT})
        assert len(posts) == 1


def test_private_sources_never_call_gemini_even_with_legacy_external_override(monkeypatch):
    posts = fake_gemini(monkeypatch)
    monkeypatch.setenv("WPA_CHAT_EXTERNAL_REAL_DATA", "1")
    frame = pd.read_csv(SAMPLE, parse_dates=["bucket_start"])
    with client_for(Local, dataset_lookup=lambda identifier: frame) as client:
        reply = client.post("/api/chat", json={"message": PROMPT, "dataset_id": "test-demand",
                            "config": DEMO_CONFIG, "provider": {"mode": "gemini", "fallback": {"mode": "rules"}}}).json()
        assert reply["engine"] == "rules" and reply["model_status"] == "ineligible" and reply["facts"]
        unsupported = client.post("/api/chat", json={"message": PROMPT + " For an unreviewed employee.",
                                  "provider": {"mode": "gemini", "fallback": {"mode": "rules"}}}).json()
        assert unsupported["engine"] == "rules"
        assert posts == []


@pytest.mark.parametrize(("status", "warning", "attempts"), [
    (429, "quota_exhausted", 1), (403, "unauthorized", 1), (503, "unavailable", 2),
])
def test_gemini_failure_honors_local_preference(monkeypatch, status, warning, attempts):
    posts = fake_gemini(monkeypatch, status)
    local = Local()
    with client_for(lambda: local) as client:
        disabled = client.post("/api/chat", json={"message": PROMPT,
                              "provider": {"mode": "gemini", "fallback": {"mode": "rules"}}}).json()
        assert disabled["model_status"] == warning and disabled["engine"] == "rules"
        assert not local.calls
        local_reply = client.post("/api/chat", json={"message": PROMPT,
                                 "provider": {"mode": "gemini", "fallback": {"mode": "ollama"}}}).json()
        assert local_reply["model_status"] == warning and local_reply["ai"]["local"]
        assert local_reply["facts"]
        assert len(posts) == attempts


def test_valid_gemini_label_for_wrong_operation_cannot_create_wrong_plan(monkeypatch):
    posts = fake_gemini(monkeypatch, operation="labor_cost")
    with client_for(lambda: None) as client:
        reply = client.post("/api/chat", json={"message": PROMPT, "provider": {"mode": "gemini"}}).json()
        assert len(posts) == 1
        assert reply["engine"] == "rules" and reply["model_status"] == "unsupported"
        assert reply["understood"] == ["demand_forecast"] and reply["facts"]
