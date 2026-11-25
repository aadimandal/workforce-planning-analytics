import json

import httpx
import pytest

from backend.chat.agent import ROUTING_PROMPT
from backend.chat.gemini import (
    DEFAULT_GEMINI_MODEL,
    GEMINI_SYNTHETIC_REQUESTS,
    GeminiProvider,
    ProviderUnavailable,
    gemini_configuration,
    gemini_from_env,
    gemini_sample_prompt,
)
from backend.chat.tools import TOOLS


def output(text, finish_reason="STOP"):
    return {"candidates": [{"finishReason": finish_reason, "content": {"parts": [{"text": text}]}}]}


def transcript(question):
    return [{"role": "user", "text": json.dumps({"current_request": question})}]


def test_gemini_configuration_has_explicit_free_tier_and_no_secret_status(monkeypatch):
    for name in ("WPA_GEMINI_ENABLED", "WPA_GEMINI_FREE_TIER_VERIFIED", "WPA_GEMINI_API_KEY", "WPA_GEMINI_MODEL"):
        monkeypatch.delenv(name, raising=False)
    assert gemini_configuration() == {"status": "disabled"}
    monkeypatch.setenv("WPA_GEMINI_API_KEY", "mock-key")
    assert gemini_from_env() is None
    monkeypatch.setenv("WPA_GEMINI_ENABLED", "1")
    assert gemini_configuration() == {"status": "unavailable", "model": DEFAULT_GEMINI_MODEL}
    assert gemini_from_env() is None
    monkeypatch.setenv("WPA_GEMINI_FREE_TIER_VERIFIED", "1")
    provider = gemini_from_env()
    assert isinstance(provider, GeminiProvider)
    assert provider.describe() == {"provider": "gemini", "model": DEFAULT_GEMINI_MODEL, "local": False}
    assert gemini_configuration() == {"status": "available", "model": DEFAULT_GEMINI_MODEL}
    monkeypatch.setenv("WPA_GEMINI_MODEL", "gemini-4-carbon")
    assert gemini_configuration() == {"status": "unavailable"}
    assert gemini_from_env() is None
    with pytest.raises(ValueError):
        GeminiProvider("mock-key", "gemini-2.5-flash")


def test_gemini_sends_only_static_sample_message_and_no_cloud_tools():
    expected = GEMINI_SYNTHETIC_REQUESTS[0]
    observed = []

    def post(url, **kwargs):
        observed.append((url, kwargs))
        return httpx.Response(200, json=output('{"operation":"demand_forecast"}'))

    raw = [{"role": "assistant", "text": "Private staff details"},
           {"role": "user", "text": json.dumps({
               "current_request": expected.upper(),
               "recent_user_requests": ["Private work schedule", "Private employee identifier"],
               "last_completed_operation": "Private metadata",
           })}]
    provider = GeminiProvider("mock-key", post=post)
    out = provider.complete("Confidential recording", raw, [{"name": "forbidden_custom_tool"}])
    assert out["tool_calls"] == [{"id": "structured_1", "name": "demand_forecast", "args": {}}]
    [(url, kwargs)] = observed
    assert url == f"https://generativelanguage.googleapis.com/v1beta/models/{DEFAULT_GEMINI_MODEL}:generateContent"
    assert kwargs["headers"] == {"x-goog-api-key": "mock-key"}
    assert kwargs["trust_env"] is kwargs["follow_redirects"] is False and kwargs["timeout"] == 15
    assert set(kwargs["json"]) == {"systemInstruction", "contents", "generationConfig"}
    assert kwargs["json"]["systemInstruction"] == {"parts": [{"text": ROUTING_PROMPT}]}
    content = kwargs["json"]["contents"]
    assert content == [{"role": "user", "parts": [{"text": json.dumps({"current_request": expected})}]}]
    generation = kwargs["json"]["generationConfig"]
    assert generation["candidateCount"] == 1 and generation["maxOutputTokens"] == 256
    assert generation["responseJsonSchema"]["properties"]["operation"]["enum"] == [
        *(tool["name"] for tool in TOOLS), "clarify",
    ]


@pytest.mark.parametrize("question", [
    "Private forecast request",
    GEMINI_SYNTHETIC_REQUESTS[0] + " Use my attached employee roster.",
    "Give me confidential payroll.",
])
def test_gemini_rejects_arbitrary_prompts_before_transport(question):
    def unexpected_post(*args, **kwargs):
        pytest.fail("Private text reached the HTTP transport")

    assert gemini_sample_prompt(question) is None
    with pytest.raises(ProviderUnavailable, match="^external_scope$"):
        GeminiProvider("mock-key", post=unexpected_post).complete("", transcript(question), TOOLS)


@pytest.mark.parametrize("status,body,code", [
    (429, {"error": {"message": "unused provider body"}}, "quota_exhausted"),
    (401, {}, "invalid_credentials"),
    (403, {}, "invalid_credentials"),
    (400, {"error": {"details": [{"reason": "API_KEY_INVALID"}]}}, "invalid_credentials"),
    (400, {"error": {"details": []}}, "provider_unavailable"),
    (302, {}, "provider_unavailable"),
    (404, {}, "provider_unavailable"),
    (503, {}, "provider_unavailable"),
    (200, output('{"operation":"expand_payroll"}'), "invalid_model_output"),
    (200, output('{"operation":"demand_forecast","location":"east"}'), "invalid_model_output"),
    (200, output('{"operation":"demand_forecast"}', "MAX_TOKENS"), "invalid_model_output"),
    (200, {"candidates": []}, "invalid_model_output"),
])
def test_gemini_private_and_retry_safe_errors(status, body, code):
    observed = []

    def post(url, **kwargs):
        observed.append(url)
        return httpx.Response(status, json=body)

    provider = GeminiProvider("mock-key", post=post)
    with pytest.raises(ProviderUnavailable) as failure:
        provider.complete("", transcript(GEMINI_SYNTHETIC_REQUESTS[0]), TOOLS)
    assert failure.value.code == str(failure.value) == code
    assert len(observed) == 1


def test_gemini_network_failure_is_sanitized():
    def post(*args, **kwargs):
        raise httpx.ConnectTimeout("Private diagnostic error")

    with pytest.raises(ProviderUnavailable, match="^provider_unavailable$"):
        GeminiProvider("mock-key", post=post).complete("", transcript(GEMINI_SYNTHETIC_REQUESTS[0]), TOOLS)


def test_gemini_clarification_creates_no_tool_call():
    def post(*args, **kwargs):
        return httpx.Response(200, json=output('{"operation":"clarify"}'))

    out = GeminiProvider("mock-key", post=post).complete("", transcript(GEMINI_SYNTHETIC_REQUESTS[0]), TOOLS)
    assert out == {"text": "", "tool_calls": [], "routing_status": "clarify"}
