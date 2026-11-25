"""Language-model providers with tool calling.

Configure with environment variables (or a `.env` file in the project root):

  Claude (Anthropic API)                 Local model with Ollama (nothing leaves the computer)
  WPA_CHAT_PROVIDER=anthropic            WPA_CHAT_PROVIDER=ollama
  ANTHROPIC_API_KEY=sk-ant-...           WPA_CHAT_MODEL=qwen2.5:7b        (default)
  WPA_CHAT_MODEL=claude-sonnet-5-5       WPA_CHAT_BASE_URL=http://localhost:11434/v1  (default)

  Any OpenAI-compatible server: WPA_CHAT_PROVIDER=openai, WPA_CHAT_BASE_URL, OPENAI_API_KEY, WPA_CHAT_MODEL.
  Set WPA_CHAT_OLLAMA_ROUTING=native to use compatibility-mode tool calls on loopback Ollama.

Transcripts use one neutral format:
  {"role": "user", "text": ...}
  {"role": "assistant", "text": ..., "tool_calls": [{"id", "name", "args"}]}
  {"role": "tool", "id": ..., "name": ..., "content": "<json text>"}
"""
from __future__ import annotations

import json
import os
from pathlib import Path
from urllib.parse import urlparse

import httpx

ROOT = Path(__file__).resolve().parents[2]


def load_env_file(path: Path = ROOT / ".env") -> None:
    """Read KEY=VALUE lines from .env without overriding real environment variables."""
    if not path.is_file():
        return
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            key, value = line.split("=", 1)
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
                 *, structured_routing: bool = False):
        self.base_url, self.model, self.api_key, self.post = base_url.rstrip("/"), model, api_key, post
        self.name = name or self.name
        self.local = urlparse(self.base_url).hostname in ("localhost", "127.0.0.1", "::1", "host.docker.internal")
        self.structured_routing = structured_routing and self.local and self.base_url.endswith("/v1")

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
        response = self.post(f"{self.base_url}/chat/completions", headers=headers, timeout=180, json={
            "model": self.model, "messages": self.to_messages(system, transcript), "temperature": 0.2,
            "tools": [{"type": "function", "function": {"name": t["name"], "description": t["description"], "parameters": t["input_schema"]}} for t in tools]})
        response.raise_for_status()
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

    def propose_operation(self, system, transcript, tools):
        """Request a single constrained label from the native loopback Ollama API."""
        operations = [tool["name"] for tool in tools]
        schema = {"type": "object", "properties": {"operation": {"type": "string", "enum": [*operations, "clarify"]}},
                  "required": ["operation"], "additionalProperties": False}
        response = self.post(f"{self.base_url.removesuffix('/v1')}/api/chat",
                             headers={"content-type": "application/json"}, timeout=180, json={
                                 "model": self.model, "messages": self.to_messages(system, transcript),
                                 "stream": False, "format": schema,
                                 "options": {"temperature": 0, "seed": 42, "num_ctx": 4096, "num_predict": 64},
                             })
        response.raise_for_status()
        try:
            proposal = json.loads(response.json()["message"]["content"])
            if type(proposal) is not dict or set(proposal) != {"operation"}:
                raise ValueError("Expected an operation-only object.")
            operation = proposal["operation"]
            if operation not in (*operations, "clarify"):
                raise ValueError("Unknown operation.")
        except (ValueError, TypeError, KeyError):
            return {"text": "", "tool_calls": [], "routing_status": "malformed"}
        calls = [] if operation == "clarify" else [{"id": "structured_1", "name": operation, "args": {}}]
        return {"text": "", "tool_calls": calls, "routing_status": "clarify" if not calls else "proposed"}


def provider_from_env() -> Provider | None:
    load_env_file()
    kind = os.environ.get("WPA_CHAT_PROVIDER", "").strip().lower()
    model = os.environ.get("WPA_CHAT_MODEL", "").strip()
    if not kind and os.environ.get("ANTHROPIC_API_KEY"):
        kind = "anthropic"
    if kind == "anthropic" and os.environ.get("ANTHROPIC_API_KEY"):
        return AnthropicProvider(os.environ["ANTHROPIC_API_KEY"], model or "claude-sonnet-5-5")
    if kind == "ollama":
        structured = os.environ.get("WPA_CHAT_OLLAMA_ROUTING", "structured").strip().lower() != "native"
        return OpenAICompatibleProvider(os.environ.get("WPA_CHAT_BASE_URL", "http://localhost:11434/v1"),
                                        model or "qwen2.5:7b", name="ollama", structured_routing=structured)
    if kind == "openai" and os.environ.get("WPA_CHAT_BASE_URL", "https://api.openai.com/v1"):
        return OpenAICompatibleProvider(os.environ.get("WPA_CHAT_BASE_URL", "https://api.openai.com/v1"), model or "gpt-4o-mini",
                                        os.environ.get("OPENAI_API_KEY", ""))
    return None
