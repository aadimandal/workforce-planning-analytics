"""Neutral tool proposals and the default, loopback-only Ollama adapter.

Transcripts use one neutral format:
  {"role": "user", "text": ...}
  {"role": "assistant", "text": ..., "tool_calls": [{"id", "name", "args"}]}
  {"role": "tool", "id": ..., "name": ..., "content": "<json text>"}
"""
from __future__ import annotations

import json
import os
from pathlib import Path
import re
from urllib.parse import urlparse

import httpx

ROOT = Path(__file__).resolve().parents[2]
DEFAULT_MODEL = "qwen2.5:1.5b"
MODEL_TAG = re.compile(r"[a-zA-Z0-9][a-zA-Z0-9._/-]{0,120}(?::[a-zA-Z0-9][a-zA-Z0-9._-]{0,60})?")


def load_env_file(path: Path = ROOT / ".env") -> None:
    """Read provider settings without overriding process or startup-profile policy."""
    if not path.is_file():
        return
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            key, value = line.split("=", 1)
            if key.strip() in {"WPA_CHAT_PROVIDER", "WPA_CHAT_MODEL", "WPA_CHAT_BASE_URL", "WPA_CHAT_OLLAMA_ROUTING",
                               "WPA_GEMINI_ENABLED", "WPA_GEMINI_FREE_TIER_VERIFIED", "WPA_GEMINI_MODEL", "WPA_GEMINI_API_KEY"}:
                os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))


class Provider:
    name = "none"
    model = ""
    local = False
    structured_routing = False

    def complete(self, system: str, transcript: list[dict], tools: list[dict]) -> dict:
        """Return {"text": str, "tool_calls": [{"id", "name", "args"}]}."""
        raise NotImplementedError

    def describe(self) -> dict:
        return {"provider": self.name, "model": self.model, "local": self.local}


def operation_schema(tools):
    operations = [tool["name"] for tool in tools]
    return {"type": "object", "properties": {"operation": {"type": "string", "enum": [*operations, "clarify"]}},
            "required": ["operation"], "additionalProperties": False}


def operation_proposal(content, schema):
    try:
        value = json.loads(content)
        if type(value) is not dict or set(value) != {"operation"}:
            raise ValueError("Expected an operation-only object.")
        operation = value["operation"]
        if operation not in schema["properties"]["operation"]["enum"]:
            raise ValueError("Unknown operation.")
    except (ValueError, TypeError, KeyError):
        return {"text": "", "tool_calls": [], "routing_status": "malformed"}
    calls = [] if operation == "clarify" else [{"id": "structured_1", "name": operation, "args": {}}]
    return {"text": "", "tool_calls": calls, "routing_status": "clarify" if not calls else "proposed"}


class AnthropicProvider(Provider):
    name = "anthropic"

    def __init__(self, api_key: str, model: str, post=httpx.post):
        self.api_key, self.model, self.post = api_key, model, post

    @staticmethod
    def to_messages(transcript):
        messages = []
        for turn in transcript:
            if turn["role"] == "user":
                if messages and messages[-1]["role"] == "user" and isinstance(messages[-1]["content"], list):
                    messages[-1]["content"].append({"type": "text", "text": turn["text"]})
                else:
                    messages.append({"role": "user", "content": turn["text"]})
            elif turn["role"] == "assistant":
                content = [{"type": "text", "text": turn["text"]}] if turn.get("text") else []
                content += [{"type": "tool_use", "id": c["id"], "name": c["name"], "input": c["args"]} for c in turn.get("tool_calls", [])]
                messages.append({"role": "assistant", "content": content})
            else:
                result = {"type": "tool_result", "tool_use_id": turn["id"], "content": turn["content"]}
                if messages and messages[-1]["role"] == "user" and isinstance(messages[-1]["content"], list):
                    messages[-1]["content"].append(result)   # several tool results go back in one user turn
                else:
                    messages.append({"role": "user", "content": [result]})
        return messages

    def complete(self, system, transcript, tools):
        response = self.post("https://api.anthropic.com/v1/messages",
                             headers={"x-api-key": self.api_key, "anthropic-version": "2023-06-01", "content-type": "application/json"},
                             json={"model": self.model, "max_tokens": 1500, "system": system, "tools": tools,
                                   "messages": self.to_messages(transcript)}, timeout=90)
        response.raise_for_status()
        body = response.json()
        text = "".join(b.get("text", "") for b in body["content"] if b.get("type") == "text")
        calls = [{"id": b["id"], "name": b["name"], "args": b.get("input") or {}} for b in body["content"] if b.get("type") == "tool_use"]
        return {"text": text, "tool_calls": calls}


class OpenAICompatibleProvider(Provider):
    """OpenAI chat-completions format: Ollama, LM Studio, vLLM, OpenAI and others."""
    name = "openai-compatible"

    def __init__(self, base_url: str, model: str, api_key: str = "", post=httpx.post, name: str | None = None,
                 *, structured_routing: bool = False, timeout: float = 180):
        self.base_url, self.model, self.api_key, self.post = base_url.rstrip("/"), model, api_key, post
        self.name = name or self.name
        self.local = urlparse(self.base_url).hostname in ("localhost", "127.0.0.1", "::1", "host.docker.internal")
        self.structured_routing = structured_routing and self.local and self.base_url.endswith("/v1")
        self.timeout = timeout

    @staticmethod
    def to_messages(system, transcript):
        messages = [{"role": "system", "content": system}]
        for turn in transcript:
            if turn["role"] == "user":
                messages.append({"role": "user", "content": turn["text"]})
            elif turn["role"] == "assistant":
                message = {"role": "assistant", "content": turn.get("text") or ""}
                if turn.get("tool_calls"):
                    message["tool_calls"] = [{"id": c["id"], "type": "function",
                                              "function": {"name": c["name"], "arguments": json.dumps(c["args"])}} for c in turn["tool_calls"]]
                messages.append(message)
            else:
                messages.append({"role": "tool", "tool_call_id": turn["id"], "name": turn["name"], "content": turn["content"]})
        return messages

    def complete(self, system, transcript, tools):
        if self.structured_routing:
            return self.propose_operation(system, transcript, tools)
        headers = {"content-type": "application/json"}
        if self.api_key:
            headers["authorization"] = f"Bearer {self.api_key}"
        response = self.post(f"{self.base_url}/chat/completions", headers=headers, timeout=self.timeout, json={
            "model": self.model, "messages": self.to_messages(system, transcript), "temperature": 0.2,
            "tools": [{"type": "function", "function": {"name": t["name"], "description": t["description"], "parameters": t["input_schema"]}} for t in tools]})
        response.raise_for_status()
        try:
            message = response.json()["choices"][0]["message"]
            calls = []
            for i, call in enumerate(message.get("tool_calls") or []):
                raw = call["function"].get("arguments") or "{}"
                try:
                    args = json.loads(raw) if isinstance(raw, str) else raw
                except json.JSONDecodeError:
                    args = None  # Fail validation; malformed JSON cannot mean all sites.
                calls.append({"id": call.get("id") or f"call_{i}", "name": call["function"]["name"], "args": args})
            return {"text": message.get("content") or "", "tool_calls": calls}
        except (ValueError, IndexError, KeyError, TypeError, AttributeError):
            return {"text": "", "tool_calls": [], "routing_status": "malformed"}

    def propose_operation(self, system, transcript, tools):
        """Request a single constrained label from the native loopback Ollama API."""
        schema = operation_schema(tools)
        response = self.post(f"{self.base_url.removesuffix('/v1')}/api/chat",
                             headers={"content-type": "application/json"}, timeout=self.timeout, json={
                                 "model": self.model, "messages": self.to_messages(system, transcript),
                                 "stream": False, "format": schema,
                                 "think": False,
                                 "options": {"temperature": 0, "seed": 42, "num_ctx": 4096, "num_predict": 64},
                             })
        response.raise_for_status()
        try:
            content = response.json()["message"]["content"]
        except (ValueError, TypeError, KeyError):
            content = ""
        return operation_proposal(content, schema)


def loopback_v1(url):
    try:
        parsed = urlparse(url)
        port = parsed.port
        return (parsed.scheme == "http" and parsed.hostname in {"localhost", "127.0.0.1", "::1"}
                and (port is None or port > 0) and parsed.path.rstrip("/") == "/v1"
                and parsed.username is None and parsed.password is None
                and not (parsed.params or "?" in url or "#" in url))
    except ValueError:
        return False


def loopback_request(method, url, **options):
    with httpx.Client(trust_env=False, follow_redirects=False) as client:
        return client.request(method, url, **options)


def local_model_tag(model):
    return (isinstance(model, str) and MODEL_TAG.fullmatch(model)
            and not re.search(r"[-:]cloud(?:$|[-./:])", model, re.I))


class OllamaProvider(OpenAICompatibleProvider):
    """Use only installed, non-remote models from a trusted local Ollama daemon."""

    def __init__(self, url, model, *, structured_routing=True):
        if not loopback_v1(url) or not local_model_tag(model):
            raise ValueError("Use an installed local Ollama model and a loopback /v1 address.")
        super().__init__(url, model, name="ollama", structured_routing=structured_routing, timeout=12,
                         post=lambda address, **kwargs: loopback_request("POST", address, **kwargs))

    def catalog(self):
        status = loopback_request("GET", self.base_url.removesuffix("/v1") + "/api/status", timeout=1)
        status.raise_for_status()
        if status.json()["cloud"]["disabled"] is not True:
            raise ValueError("Disable Ollama cloud features before using local inference.")
        response = loopback_request("GET", self.base_url.removesuffix("/v1") + "/api/tags", timeout=1)
        response.raise_for_status()
        models = response.json()["models"]
        if not isinstance(models, list):
            raise ValueError("Invalid local model listing.")
        return sorted({row["name"] for row in models if isinstance(row, dict)
                       and local_model_tag(row.get("name")) and not row.get("remote_host") and not row.get("remote_model")
                       and type(row.get("size")) is int and row["size"] > 0})

    def select(self, model):
        installed = self.catalog()
        model = model or self.model
        if model not in installed and ":" not in model:
            model += ":latest"
        if model not in installed:
            return None
        response = loopback_request("POST", self.base_url.removesuffix("/v1") + "/api/show",
                                    json={"model": model}, timeout=2)
        response.raise_for_status()
        details = response.json()
        if (details.get("remote_host") or details.get("remote_model")
                or "completion" not in details.get("capabilities", ())):
            return None
        return self if model == self.model else OllamaProvider(self.base_url, model, structured_routing=self.structured_routing)


def provider_from_env() -> Provider | None:
    load_env_file()
    kind = os.environ.get("WPA_CHAT_PROVIDER", "disabled").strip().lower()
    if kind not in {"", "ollama"}:
        return None
    model = os.environ.get("WPA_CHAT_MODEL", "").strip() or DEFAULT_MODEL
    url = os.environ.get("WPA_CHAT_BASE_URL", "http://127.0.0.1:11434/v1")
    structured = os.environ.get("WPA_CHAT_OLLAMA_ROUTING", "structured").strip().lower() != "native"
    try:
        return OllamaProvider(url, model, structured_routing=structured)
    except ValueError:
        return None
