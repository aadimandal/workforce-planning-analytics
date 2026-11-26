"""Select authorized zero-cost proposal sources and keep analytical fallback local."""
from dataclasses import replace
from threading import Lock
from time import monotonic
from typing import Literal

import httpx
from pydantic import BaseModel, ConfigDict, Field, model_validator

from .agent import rules_reply, run_agent
from .gemini import ProviderUnavailable, gemini_configuration, gemini_from_env, gemini_sample_prompt
from .providers import OllamaProvider, local_model_tag


TRANSPORT_ERRORS = (httpx.HTTPError, ConnectionError, TimeoutError, OSError)
DISCOVERY_ERRORS = (*TRANSPORT_ERRORS, KeyError, TypeError, ValueError, AttributeError)
GEMINI_STATUS = {
    "quota_exhausted": "quota_exhausted",
    "invalid_credentials": "unauthorized",
    "invalid_model_output": "malformed",
    "external_scope": "ineligible",
    "provider_unavailable": "unavailable",
}


class ModelChoice(BaseModel):
    model_config = ConfigDict(extra="forbid")

    mode: Literal["rules", "ollama", "gemini"]
    model: str | None = Field(default=None, max_length=150)

    @model_validator(mode="after")
    def selected_local_model(self):
        if self.model is not None and (self.mode != "ollama" or not local_model_tag(self.model)):
            raise ValueError("Choose a local model from the installed Ollama list.")
        return self


class LocalChoice(ModelChoice):
    mode: Literal["rules", "ollama"]


class ModelPreference(ModelChoice):
    fallback: LocalChoice | None = None

    @model_validator(mode="after")
    def fallback_is_local(self):
        if self.mode != "gemini" and self.fallback is not None:
            raise ValueError("Only the Gemini option can specify a local fallback.")
        return self


class ChatModels:
    def __init__(self, default_provider, *, allow_external=True):
        self.local = default_provider if default_provider and default_provider.local else None
        self.allow_external = allow_external
        self.gemini = gemini_from_env() if allow_external else None
        self._gemini_lock = Lock()
        self._gemini_pause = (0.0, None)

    def catalog(self):
        model = self.local
        local = {"status": "disabled", "models": []}
        if model:
            local.update(status="unavailable", default_model=model.model)
            if isinstance(model, OllamaProvider):
                try:
                    local["models"] = model.catalog()
                    local["status"] = "available"
                except DISCOVERY_ERRORS:
                    pass
        return {"ollama": local, "gemini": self.gemini_status(),
                "default_mode": "ollama" if model else "rules"}

    def gemini_status(self):
        return gemini_configuration() if self.allow_external else {"status": "disabled"}

    def select_local(self, preference):
        if preference and preference.mode == "gemini":
            preference = preference.fallback
        if preference and preference.mode == "rules":
            return None, None
        if not self.local:
            return None, "disabled" if preference and preference.mode == "ollama" else None
        chosen = preference.model if preference and preference.mode == "ollama" else None
        if not isinstance(self.local, OllamaProvider):
            return self.local, None
        try:
            selected = self.local.select(chosen)
        except DISCOVERY_ERRORS:
            selected = None
        return (selected, None) if selected else (None, "unavailable")

    def intro(self, preference, public_sample):
        if preference and preference.mode == "gemini":
            if self.gemini and public_sample:
                return self.gemini, None
            selected, _ = self.select_local(preference)
            return selected, "ineligible" if not public_sample else self.gemini_status()["status"]
        return self.select_local(preference)

    def gemini_answer(self, planner, query, sample):
        if not self._gemini_lock.acquire(blocking=False):
            return None, "unavailable"
        try:
            until, previous_status = self._gemini_pause
            if monotonic() < until:
                return None, previous_status
            reply = run_agent(self.gemini, planner, [], sample, replace(query, raw=sample), validated=True)
            return (reply, None) if reply.model_routed else (None, reply.model_status or "unsupported")
        except ProviderUnavailable as error:
            status = GEMINI_STATUS.get(error.code, "unavailable")
            if status == "quota_exhausted":
                self._gemini_pause = (monotonic() + 60, status)
            if status == "unauthorized":
                self._gemini_pause = (float("inf"), status)
            return None, status
        except TRANSPORT_ERRORS:
            return None, "unavailable"
        finally:
            self._gemini_lock.release()

    def answer(self, preference, public_sample, planner, history, query, previous):
        if query.intent in {"help", "data", "download", "acknowledgment"}:
            return rules_reply(planner, query), None, None
        external_status = None
        if preference and preference.mode == "gemini":
            sample = gemini_sample_prompt(query.raw) if public_sample else None
            if not sample:
                external_status = "ineligible"
            elif not self.gemini:
                external_status = self.gemini_status()["status"]
            else:
                reply, external_status = self.gemini_answer(planner, query, sample)
                if reply:
                    return reply, self.gemini, None

        selected, local_status = self.select_local(preference)
        if selected:
            try:
                reply = run_agent(selected, planner, history, query.raw, query, previous_query=previous, validated=True)
                if reply.rejected_proposal and query.recognized and not query.problem:
                    explanation = reply.text
                    reply = rules_reply(planner, query)
                    reply.text += "\n\n" + explanation + " I used the built-in question rules for your stated scope."
                    local_status = "malformed"
                return reply, selected if reply.model_routed else None, external_status or local_status or reply.model_status
            except TRANSPORT_ERRORS:
                reply = rules_reply(planner, query)
                reply.text += "\n\nThe local AI service didn't respond. I used the built-in question rules."
                return reply, None, external_status or "unavailable"
        return rules_reply(planner, query), None, external_status or local_status
