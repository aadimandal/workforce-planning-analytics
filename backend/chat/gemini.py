"""Optional Gemini Developer API routing for approved built-in sample questions."""
from __future__ import annotations

import json
import os
from types import MappingProxyType

import httpx

from .providers import Provider, operation_proposal, operation_schema


DEFAULT_GEMINI_MODEL = "gemini-3.5-flash-lite"
GEMINI_FREE_MODELS = frozenset({DEFAULT_GEMINI_MODEL, "gemini-3.8-flash", "gemini-4-hydrogen"})
GEMINI_SYNTHETIC_REQUESTS = (
    "What demand do you expect next week?",
    "What are the predicted demand and labor cost next week?",
    "How many staff do I need next week?",
    "Show the shift schedule for next week.",
    "What will labor cost next week?",
    "Where are the staffing gaps next week?",
    "What are the busiest times next week?",
    "Compare typical and conservative staffing for next week.",
    "How reliable is the forecast?",
    "Show observed bookings from last week.",
    "What are the configured roles?",
    "Show the cheapest feasible staffing plan for next week.",
)
_SAMPLE_QUESTIONS = MappingProxyType({message.casefold(): message for message in GEMINI_SYNTHETIC_REQUESTS})


def gemini_sample_prompt(message: str) -> str | None:
    return _SAMPLE_QUESTIONS.get(message.strip().casefold()) if isinstance(message, str) else None


class ProviderUnavailable(ConnectionError):
    """A provider failure with a safe reason code for fallback and status."""

    def __init__(self, code: str):
        super().__init__(code)
        self.code = code


def gemini_configuration() -> dict:
    if os.environ.get("WPA_GEMINI_ENABLED") != "1":
        return {"status": "disabled"}
    model = os.environ.get("WPA_GEMINI_MODEL", "").strip() or DEFAULT_GEMINI_MODEL
    if model not in GEMINI_FREE_MODELS:
        return {"status": "unavailable"}
    verified = os.environ.get("WPA_GEMINI_FREE_TIER_VERIFIED") == "1"
    has_key = bool(os.environ.get("WPA_GEMINI_API_KEY", "").strip())
    return {"status": "available" if verified and has_key else "unavailable", "model": model}


def gemini_from_env() -> GeminiProvider | None:
    configuration = gemini_configuration()
    if configuration["status"] == "available":
        return GeminiProvider(os.environ["WPA_GEMINI_API_KEY"].strip(), configuration["model"])
    return None


class GeminiProvider(Provider):
    name = "gemini"
    structured_routing = True

    def __init__(self, api_key: str, model: str = DEFAULT_GEMINI_MODEL, post=httpx.post):
        if model not in GEMINI_FREE_MODELS:
            raise ValueError("Choose an allowlisted Gemini free-tier model.")
        self.api_key, self.model, self.post = api_key, model, post

    def complete(self, system, transcript, tools):
        # The router must verify sample scope and the manager's consent. This
        # transport guard ensures that even an incorrect caller can transmit
        # only one published sample question and the application routing enum.
        from .agent import ROUTING_PROMPT
        from .tools import TOOLS

        try:
            current = json.loads(transcript[-1]["text"])["current_request"]
        except (IndexError, KeyError, TypeError, ValueError):
            current = None
        prompt = gemini_sample_prompt(current)
        if prompt is None:
            raise ProviderUnavailable("external_scope")
        schema = operation_schema(TOOLS)
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{self.model}:generateContent"
        try:
            response = self.post(
                url, headers={"x-goog-api-key": self.api_key}, timeout=15,
                trust_env=False, follow_redirects=False,
                json={
                    "systemInstruction": {"parts": [{"text": ROUTING_PROMPT}]},
                    "contents": [{"role": "user", "parts": [{"text": json.dumps({"current_request": prompt})}]}],
                    "generationConfig": {
                        "temperature": 0, "seed": 42, "candidateCount": 1, "maxOutputTokens": 256,
                        "thinkingConfig": {"thinkingLevel": "LOW"},
                        "responseMimeType": "application/json", "responseJsonSchema": schema,
                    },
                },
            )
        except (httpx.HTTPError, OSError):
            raise ProviderUnavailable("provider_unavailable") from None
        if response.status_code == 429:
            raise ProviderUnavailable("quota_exhausted")
        if response.status_code in {401, 403}:
            raise ProviderUnavailable("invalid_credentials")
        if response.status_code == 400:
            # The Developer API can report API_KEY_INVALID as HTTP 400.
            try:
                details = response.json()["error"]["details"]
                if any(isinstance(item, dict) and item.get("reason") in {"API_KEY_INVALID", "API_KEY_SERVICE_BLOCKED"}
                       for item in details):
                    raise ProviderUnavailable("invalid_credentials")
            except (KeyError, TypeError, ValueError):
                pass
        if response.status_code != 200:
            raise ProviderUnavailable("provider_unavailable")

        try:
            candidates = response.json()["candidates"]
            if len(candidates) != 1 or candidates[0]["finishReason"] != "STOP":
                raise ValueError("Incomplete Gemini proposal.")
            parts = candidates[0]["content"]["parts"]
            output = "".join(part["text"] for part in parts if not part.get("thought"))
        except (AttributeError, IndexError, KeyError, TypeError, ValueError):
            raise ProviderUnavailable("invalid_model_output") from None
        proposal = operation_proposal(output, schema)
        if proposal["routing_status"] == "malformed":
            raise ProviderUnavailable("invalid_model_output")
        return proposal
