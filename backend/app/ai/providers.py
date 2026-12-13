"""Provider-independent LLM layer.

Every provider does one thing for DAFTER: turn a user's message into a JSON object that matches a schema we
give it (structured extraction). Financial numbers in that JSON are *re-validated and recomputed by code*
(app.ai.llm_extract); replies are written from templates filled with code-computed results. The model never
sees the database and never produces SQL, shell commands or API calls.

Configuration comes only from environment variables (app.core.config.Settings). With nothing configured the
registry returns no provider and the assistant runs in the labelled deterministic "rules" mode.

Implemented and covered by contract tests with a mocked HTTP transport (tests/test_ai_providers.py). They
have NOT been exercised against a live model in this environment (no Ollama install, no API keys).
"""

from __future__ import annotations

import json
import re
import time
from dataclasses import dataclass, field
from typing import Protocol

import httpx

from app.core.config import Settings, get_settings
from app.core.logging import log


class ProviderError(Exception):
    def __init__(self, code: str, message: str = "") -> None:
        super().__init__(message or code)
        self.code = code


@dataclass
class LLMResult:
    data: dict
    provider: str
    model: str
    latency_ms: int


@dataclass
class ProviderInfo:
    name: str
    model: str
    configured: bool
    cloud: bool
    detail: str = ""
    healthy: bool | None = None   # None = not checked
    extra: dict = field(default_factory=dict)


class LLMProvider(Protocol):
    name: str
    model: str
    cloud: bool

    async def complete_json(self, system: str, user: str, schema: dict, *, history: list[dict] | None = None
                            ) -> LLMResult: ...

    async def health(self) -> bool: ...


# Transport hook for tests (httpx.MockTransport). Production uses the default network transport.
_transport: httpx.AsyncBaseTransport | None = None


def set_transport(transport: httpx.AsyncBaseTransport | None) -> None:
    global _transport
    _transport = transport


def _client(timeout: float) -> httpx.AsyncClient:
    return httpx.AsyncClient(timeout=timeout, transport=_transport)


_PHONE = re.compile(r"(?<!\d)(?:\+?968[\s-]?)?[279]\d{7}(?!\d)")


def redact(text: str) -> str:
    """Remove Omani phone numbers before text leaves the machine (cloud providers only)."""
    return _PHONE.sub("[هاتف]", text)


def _parse_json(raw: str) -> dict:
    raw = (raw or "").strip()
    if raw.startswith("```"):
        raw = raw.strip("`")
        raw = raw[raw.find("{"):]
    try:
        data = json.loads(raw)
    except json.JSONDecodeError as e:
        raise ProviderError("invalid_json", "model did not return valid JSON") from e
    if not isinstance(data, dict):
        raise ProviderError("invalid_json", "model did not return a JSON object")
    return data


def _messages(system: str, user: str, history: list[dict] | None) -> list[dict]:
    msgs = [{"role": "system", "content": system}]
    for h in (history or [])[-10:]:
        if h.get("role") in ("user", "assistant") and isinstance(h.get("content"), str):
            msgs.append({"role": h["role"], "content": h["content"][:1000]})
    msgs.append({"role": "user", "content": user})
    return msgs


async def _post(url: str, *, json_body: dict, headers: dict, timeout: float, provider: str) -> dict:  # noqa: ASYNC109
    try:
        async with _client(timeout) as c:
            r = await c.post(url, json=json_body, headers=headers)
    except httpx.TimeoutException as e:
        raise ProviderError("timeout", f"{provider} timed out") from e
    except httpx.HTTPError as e:
        raise ProviderError("unreachable", f"{provider} unreachable: {type(e).__name__}") from e
    if r.status_code in (401, 403):
        raise ProviderError("auth", f"{provider} rejected the credentials")
    if r.status_code == 429:
        raise ProviderError("rate_limited", f"{provider} rate limit")
    if r.status_code >= 400:
        raise ProviderError("http_error", f"{provider} returned HTTP {r.status_code}")
    try:
        return r.json()
    except ValueError as e:
        raise ProviderError("invalid_response", f"{provider} returned non-JSON") from e


# ------------------------------------------------------------------------------------------------ Ollama
class OllamaProvider:
    name, cloud = "ollama", False

    def __init__(self, base_url: str, model: str, timeout: float) -> None:
        self.base_url, self.model, self.timeout = base_url.rstrip("/"), model, timeout

    async def complete_json(self, system: str, user: str, schema: dict, *, history: list[dict] | None = None
                            ) -> LLMResult:
        t0 = time.monotonic()
        body = {"model": self.model, "stream": False, "format": schema, "options": {"temperature": 0},
                "messages": _messages(system, user, history)}
        resp = await _post(f"{self.base_url}/api/chat", json_body=body, headers={}, timeout=self.timeout,
                           provider=self.name)
        content = (resp.get("message") or {}).get("content")
        if not isinstance(content, str):
            raise ProviderError("invalid_response", "ollama response has no message content")
        return LLMResult(_parse_json(content), self.name, self.model, int((time.monotonic() - t0) * 1000))

    async def health(self) -> bool:
        try:
            async with _client(3.0) as c:
                r = await c.get(f"{self.base_url}/api/tags")
            names = {m.get("name") for m in r.json().get("models", [])} if r.status_code == 200 else set()
            return self.model in names or f"{self.model}:latest" in names
        except (httpx.HTTPError, ValueError):
            return False


# ------------------------------------------------------------------------------------------------ OpenAI
class OpenAIProvider:
    """OpenAI Chat Completions API (also works with OpenAI-compatible servers via OPENAI_BASE_URL)."""

    name, cloud = "openai", True

    def __init__(self, api_key: str, model: str, base_url: str, timeout: float) -> None:
        self._key, self.model, self.base_url, self.timeout = api_key, model, base_url.rstrip("/"), timeout

    async def complete_json(self, system: str, user: str, schema: dict, *, history: list[dict] | None = None
                            ) -> LLMResult:
        t0 = time.monotonic()
        body = {"model": self.model, "temperature": 0,
                "response_format": {"type": "json_schema",
                                    "json_schema": {"name": "dafter_extraction", "schema": schema, "strict": False}},
                "messages": _messages(system, redact(user), [
                    {**h, "content": redact(h.get("content", ""))} for h in (history or [])])}
        resp = await _post(f"{self.base_url}/chat/completions", json_body=body, timeout=self.timeout,
                           headers={"Authorization": f"Bearer {self._key}"}, provider=self.name)
        try:
            content = resp["choices"][0]["message"]["content"]
        except (KeyError, IndexError, TypeError) as e:
            raise ProviderError("invalid_response", "openai response has no content") from e
        return LLMResult(_parse_json(content), self.name, self.model, int((time.monotonic() - t0) * 1000))

    async def health(self) -> bool:
        try:
            async with _client(5.0) as c:
                r = await c.get(f"{self.base_url}/models/{self.model}", headers={"Authorization": f"Bearer {self._key}"})
            return r.status_code == 200
        except httpx.HTTPError:
            return False


# ------------------------------------------------------------------------------------------------ Gemini
def _gemini_schema(schema: dict) -> dict:
    """JSON-schema subset -> Gemini responseSchema (OpenAPI 3 subset: no additionalProperties, nullable flag)."""
    out: dict = {}
    t = schema.get("type")
    if isinstance(t, list):
        non_null = [x for x in t if x != "null"]
        out["type"] = (non_null[0] if non_null else "string").upper()
        if "null" in t:
            out["nullable"] = True
    elif t:
        out["type"] = t.upper()
    if "enum" in schema:
        out["enum"] = [e for e in schema["enum"] if e is not None]
    if "description" in schema:
        out["description"] = schema["description"]
    if "properties" in schema:
        out["properties"] = {k: _gemini_schema(v) for k, v in schema["properties"].items()}
    if "items" in schema:
        out["items"] = _gemini_schema(schema["items"])
    if "required" in schema:
        out["required"] = schema["required"]
    return out


class GeminiProvider:
    name, cloud = "gemini", True

    def __init__(self, api_key: str, model: str, base_url: str, timeout: float) -> None:
        self._key, self.model, self.base_url, self.timeout = api_key, model, base_url.rstrip("/"), timeout

    async def complete_json(self, system: str, user: str, schema: dict, *, history: list[dict] | None = None
                            ) -> LLMResult:
        t0 = time.monotonic()
        contents = [{"role": "model" if h["role"] == "assistant" else "user", "parts": [{"text": redact(h["content"])}]}
                    for h in (history or [])[-10:] if h.get("role") in ("user", "assistant")]
        contents.append({"role": "user", "parts": [{"text": redact(user)}]})
        body = {"systemInstruction": {"parts": [{"text": system}]}, "contents": contents,
                "generationConfig": {"temperature": 0, "responseMimeType": "application/json",
                                     "responseSchema": _gemini_schema(schema)}}
        resp = await _post(f"{self.base_url}/models/{self.model}:generateContent", json_body=body,
                           headers={"x-goog-api-key": self._key}, timeout=self.timeout, provider=self.name)
        try:
            content = resp["candidates"][0]["content"]["parts"][0]["text"]
        except (KeyError, IndexError, TypeError) as e:
            raise ProviderError("invalid_response", "gemini response has no content") from e
        return LLMResult(_parse_json(content), self.name, self.model, int((time.monotonic() - t0) * 1000))

    async def health(self) -> bool:
        try:
            async with _client(5.0) as c:
                r = await c.get(f"{self.base_url}/models/{self.model}", headers={"x-goog-api-key": self._key})
            return r.status_code == 200
        except httpx.HTTPError:
            return False


# ------------------------------------------------------------------------------------------------ registry
def _build(name: str, s: Settings) -> LLMProvider | None:
    if name == "ollama" and s.ollama_base_url:
        return OllamaProvider(s.ollama_base_url, s.ollama_model, s.llm_timeout_s)
    if name == "openai" and s.openai_api_key and s.openai_api_key.get_secret_value():
        return OpenAIProvider(s.openai_api_key.get_secret_value(), s.openai_model, s.openai_base_url, s.llm_timeout_s)
    if name == "gemini" and s.gemini_api_key and s.gemini_api_key.get_secret_value():
        return GeminiProvider(s.gemini_api_key.get_secret_value(), s.gemini_model, s.gemini_base_url, s.llm_timeout_s)
    return None


def active_provider(s: Settings | None = None) -> LLMProvider | None:
    """The provider the assistant will try first, or None (= rules mode). `auto` takes the first *configured*
    provider in LLM_PROVIDER_ORDER; a failing call falls back to rules for that message (and says so)."""
    s = s or get_settings()
    if s.llm_provider == "rules":
        return None
    if s.llm_provider != "auto":
        return _build(s.llm_provider, s)
    for name in [n.strip() for n in s.llm_provider_order.split(",") if n.strip()]:
        p = _build(name, s)
        if p is not None:
            return p
    return None


def describe(s: Settings | None = None) -> list[ProviderInfo]:
    s = s or get_settings()
    out = []
    for name, model, cloud in (("ollama", s.ollama_model, False), ("gemini", s.gemini_model, True),
                               ("openai", s.openai_model, True)):
        p = _build(name, s)
        out.append(ProviderInfo(name=name, model=model, configured=p is not None, cloud=cloud,
                                detail="" if p else "not_configured"))
    return out


async def check_health(s: Settings | None = None) -> dict[str, bool]:
    s = s or get_settings()
    res = {}
    for name in ("ollama", "gemini", "openai"):
        p = _build(name, s)
        if p is not None:
            res[name] = await p.health()
            log.info("llm_health", provider=name, healthy=res[name])
    return res
