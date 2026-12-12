"""LLM provider abstraction.

The conversation engine depends only on :class:`LLMProvider`, so Sarvam,
OpenAI, Gemini or a deterministic mock can be swapped via configuration.

* **Real providers** call the vendor SDKs (Sarvam through its OpenAI-compatible
  endpoint, OpenAI through ``openai``, Gemini through its REST API).
* **MockLLMProvider** is a deterministic, rule-free dialogue stand-in used when
  no API key is configured. It is explicitly labelled ``mock`` everywhere and
  is never presented to the user as a real model.
"""

from __future__ import annotations

import json
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any

import httpx

from app.core.config import settings
from app.core.logging import get_logger

logger = get_logger(__name__)


@dataclass
class ToolCall:
    name: str
    arguments: dict[str, Any]


@dataclass
class LLMResponse:
    content: str
    tool_calls: list[ToolCall] = field(default_factory=list)
    provider: str = "unknown"
    model: str = ""
    latency_ms: float = 0.0
    is_mock: bool = False


class LLMProvider(ABC):
    """Minimal chat-completion interface with optional function calling."""

    name: str = "base"

    @abstractmethod
    async def chat(
        self,
        messages: list[dict[str, Any]],
        *,
        tools: list[dict[str, Any]] | None = None,
        temperature: float = 0.3,
        max_tokens: int = 400,
    ) -> LLMResponse:
        """Return the assistant message plus any tool calls it requested."""

    @property
    def is_mock(self) -> bool:
        return False


class SarvamLLMProvider(LLMProvider):
    """Sarvam-105B-conversations via the OpenAI-compatible ``/v1`` endpoint."""

    name = "sarvam"
    base_url = "https://api.sarvam.ai/v1"

    def __init__(self, api_key: str, model: str) -> None:
        self.api_key = api_key
        self.model = model

    async def chat(
        self,
        messages: list[dict[str, Any]],
        *,
        tools: list[dict[str, Any]] | None = None,
        temperature: float = 0.3,
        max_tokens: int = 400,
    ) -> LLMResponse:
        import time

        payload: dict[str, Any] = {
            "model": self.model,
            "messages": messages,
            "temperature": temperature,
            "max_tokens": max_tokens,
        }
        if tools:
            payload["tools"] = tools
            payload["tool_choice"] = "auto"

        started = time.perf_counter()
        async with httpx.AsyncClient(timeout=30.0) as client:
            resp = await client.post(
                f"{self.base_url}/chat/completions",
                headers={
                    "Authorization": f"Bearer {self.api_key}",
                    "api-subscription-key": self.api_key,
                    "Content-Type": "application/json",
                },
                json=payload,
            )
            resp.raise_for_status()
            body = resp.json()
        latency = (time.perf_counter() - started) * 1000

        choice = body["choices"][0]["message"]
        calls = [
            ToolCall(
                name=tc["function"]["name"],
                arguments=json.loads(tc["function"].get("arguments") or "{}"),
            )
            for tc in (choice.get("tool_calls") or [])
        ]
        return LLMResponse(
            content=choice.get("content") or "",
            tool_calls=calls,
            provider=self.name,
            model=self.model,
            latency_ms=latency,
        )


class OpenAIProvider(LLMProvider):
    """OpenAI chat-completions client.

    Also serves any OpenAI-compatible gateway (Groq, Together, OpenRouter,
    vLLM, Ollama, LM Studio) via ``OPENAI_BASE_URL``. Local servers usually
    ignore the key, so an empty key is allowed when a custom base URL is set.
    """

    name = "openai"
    base_url = "https://api.openai.com/v1"

    def __init__(self, api_key: str, model: str, base_url: str = "") -> None:
        self.api_key = api_key
        self.model = model
        if base_url:
            self.base_url = base_url.rstrip("/")

    async def chat(
        self,
        messages: list[dict[str, Any]],
        *,
        tools: list[dict[str, Any]] | None = None,
        temperature: float = 0.3,
        max_tokens: int = 400,
    ) -> LLMResponse:
        import time

        payload: dict[str, Any] = {
            "model": self.model,
            "messages": messages,
            "temperature": temperature,
            "max_tokens": max_tokens,
        }
        if tools:
            payload["tools"] = tools
        started = time.perf_counter()
        async with httpx.AsyncClient(timeout=30.0) as client:
            headers = {"Content-Type": "application/json"}
            if self.api_key:
                headers["Authorization"] = f"Bearer {self.api_key}"
            resp = await client.post(
                f"{self.base_url}/chat/completions",
                headers=headers,
                json=payload,
            )
            resp.raise_for_status()
            body = resp.json()
        latency = (time.perf_counter() - started) * 1000
        choice = body["choices"][0]["message"]
        calls = [
            ToolCall(
                name=tc["function"]["name"],
                arguments=json.loads(tc["function"].get("arguments") or "{}"),
            )
            for tc in (choice.get("tool_calls") or [])
        ]
        return LLMResponse(
            content=choice.get("content") or "",
            tool_calls=calls,
            provider=self.name,
            model=self.model,
            latency_ms=latency,
        )


class GeminiProvider(LLMProvider):
    """Gemini through the public generative-language REST API."""

    name = "gemini"
    base_url = "https://generativelanguage.googleapis.com/v1beta"

    def __init__(self, api_key: str, model: str) -> None:
        self.api_key = api_key
        self.model = model

    async def chat(
        self,
        messages: list[dict[str, Any]],
        *,
        tools: list[dict[str, Any]] | None = None,
        temperature: float = 0.3,
        max_tokens: int = 400,
    ) -> LLMResponse:
        import time

        system_parts = [m["content"] for m in messages if m["role"] == "system"]
        contents = [
            {
                "role": "model" if m["role"] == "assistant" else "user",
                "parts": [{"text": m["content"]}],
            }
            for m in messages
            if m["role"] in {"user", "assistant"}
        ]
        payload: dict[str, Any] = {
            "contents": contents,
            "generationConfig": {"temperature": temperature, "maxOutputTokens": max_tokens},
        }
        if system_parts:
            payload["systemInstruction"] = {"parts": [{"text": "\n".join(system_parts)}]}
        if tools:
            payload["tools"] = [{"functionDeclarations": tools}]

        started = time.perf_counter()
        async with httpx.AsyncClient(timeout=30.0) as client:
            resp = await client.post(
                f"{self.base_url}/models/{self.model}:generateContent",
                params={"key": self.api_key},
                json=payload,
            )
            resp.raise_for_status()
            body = resp.json()
        latency = (time.perf_counter() - started) * 1000

        candidate = (body.get("candidates") or [{}])[0]
        parts = candidate.get("content", {}).get("parts", [])
        text = "".join(p.get("text", "") for p in parts if "text" in p)
        calls = [
            ToolCall(
                name=p["functionCall"]["name"],
                arguments=p["functionCall"].get("args", {}),
            )
            for p in parts
            if "functionCall" in p
        ]
        return LLMResponse(
            content=text,
            tool_calls=calls,
            provider=self.name,
            model=self.model,
            latency_ms=latency,
        )


def build_llm_provider() -> LLMProvider:
    """Return the configured provider, falling back to mock when unconfigured."""
    provider = settings.llm_provider
    if provider == "sarvam" and settings.sarvam_configured:
        return SarvamLLMProvider(settings.sarvam_api_key, settings.sarvam_llm_model)
    if provider == "openai" and (settings.openai_api_key or settings.openai_base_url):
        return OpenAIProvider(
            settings.openai_api_key,
            settings.openai_model,
            base_url=settings.openai_base_url,
        )
    if provider == "gemini" and settings.gemini_api_key:
        return GeminiProvider(settings.gemini_api_key, settings.gemini_model)
    if provider != "mock":
        logger.warning(
            "LLM provider '%s' selected but no API key configured; using MOCK provider.",
            provider,
        )
    from app.services.llm.mock_provider import MockLLMProvider

    return MockLLMProvider()


def describe_llm_mode() -> str:
    provider = settings.llm_provider
    configured = (
        (provider == "sarvam" and settings.sarvam_configured)
        or (
            provider == "openai"
            and bool(settings.openai_api_key or settings.openai_base_url)
        )
        or (provider == "gemini" and bool(settings.gemini_api_key))
    )
    return "live" if configured else "mock"
