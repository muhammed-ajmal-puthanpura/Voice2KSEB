"""Tests for the Groq provider.

Groq is exercised through a local OpenAI-compatible stub via ``httpx`` mocking,
so these run with no network and no API key.

The behaviours covered are the ones that actually bite in production:

* reasoning models must get a larger token budget, or ``content`` comes back
  empty at ``finish_reason=length``;
* ``reasoning_effort`` must only be sent to models that accept it;
* tool calls must be parsed into ``ToolCall`` objects;
* Groq's own error message must be surfaced, not a bare status code.
"""

from __future__ import annotations

import json

import httpx
import pytest

from app.core.config import settings
from app.services.llm.provider import GroqProvider, describe_llm_mode


def _completion(content: str = "OK", tool_calls=None, finish_reason: str = "stop") -> dict:
    message: dict = {"role": "assistant", "content": content}
    if tool_calls:
        message["tool_calls"] = tool_calls
    return {
        "choices": [{"index": 0, "message": message, "finish_reason": finish_reason}],
        "usage": {"total_tokens": 10},
    }


def _patch_transport(monkeypatch, handler) -> list[httpx.Request]:
    """Route GroqProvider's httpx client through ``handler``; capture requests."""
    seen: list[httpx.Request] = []

    def recording(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return handler(request)

    real_client = httpx.AsyncClient

    def factory(*args, **kwargs):
        kwargs["transport"] = httpx.MockTransport(recording)
        return real_client(*args, **kwargs)

    monkeypatch.setattr(httpx, "AsyncClient", factory)
    return seen


def _payload(request: httpx.Request) -> dict:
    return json.loads(request.content)


# ----------------------------------------------------------------- basics
def test_groq_is_a_selectable_provider():
    assert "groq" in settings.model_fields["llm_provider"].annotation.__args__
    assert GroqProvider("k", "openai/gpt-oss-120b").name == "groq"


def test_default_model_supports_tools_and_is_not_enterprise_only():
    """llama-3.3-70b is Enterprise-only on Groq; it must not be the default."""
    assert settings.groq_model == "openai/gpt-oss-120b"
    assert "llama-3.3" not in settings.groq_model


def test_endpoint_is_groq_not_openai():
    assert GroqProvider("k", "m").base_url == "https://api.groq.com/openai/v1"


def test_reasoning_effort_only_for_reasoning_models():
    assert GroqProvider("k", "openai/gpt-oss-120b")._wants_reasoning_effort()
    assert GroqProvider("k", "openai/gpt-oss-20b")._wants_reasoning_effort()
    assert not GroqProvider("k", "llama-3.3-70b-versatile")._wants_reasoning_effort()


# --------------------------------------------------------------- requests
@pytest.mark.asyncio
async def test_reasoning_model_sends_effort_and_extra_budget(monkeypatch):
    seen = _patch_transport(monkeypatch, lambda r: httpx.Response(200, json=_completion()))
    provider = GroqProvider("gsk-x", "openai/gpt-oss-120b", reasoning_effort="low")

    await provider.chat([{"role": "user", "content": "hi"}], max_tokens=300)

    body = _payload(seen[0])
    assert body["reasoning_effort"] == "low"
    # 300 requested, but reasoning models need headroom to still return text.
    assert body["max_tokens"] >= 800
    assert body["model"] == "openai/gpt-oss-120b"
    assert seen[0].headers["Authorization"] == "Bearer gsk-x"
    assert str(seen[0].url) == "https://api.groq.com/openai/v1/chat/completions"


@pytest.mark.asyncio
async def test_non_reasoning_model_omits_effort(monkeypatch):
    seen = _patch_transport(monkeypatch, lambda r: httpx.Response(200, json=_completion()))
    provider = GroqProvider("gsk-x", "llama-3.3-70b-versatile")

    await provider.chat([{"role": "user", "content": "hi"}], max_tokens=300)

    body = _payload(seen[0])
    assert "reasoning_effort" not in body
    assert body["max_tokens"] == 300, "non-reasoning models must not inflate the budget"


@pytest.mark.asyncio
async def test_tools_are_forwarded_with_tool_choice(monkeypatch):
    seen = _patch_transport(monkeypatch, lambda r: httpx.Response(200, json=_completion()))
    provider = GroqProvider("gsk-x", "openai/gpt-oss-120b")
    tools = [{"type": "function", "function": {"name": "x", "parameters": {}}}]

    await provider.chat([{"role": "user", "content": "hi"}], tools=tools)

    body = _payload(seen[0])
    assert body["tools"] == tools
    assert body["tool_choice"] == "auto"


# -------------------------------------------------------------- responses
@pytest.mark.asyncio
async def test_tool_calls_are_parsed(monkeypatch):
    tool_calls = [
        {
            "id": "call_1",
            "type": "function",
            "function": {"name": "classify_intent", "arguments": '{"intent": "power_failure"}'},
        }
    ]
    _patch_transport(
        monkeypatch,
        lambda r: httpx.Response(200, json=_completion("", tool_calls=tool_calls)),
    )
    provider = GroqProvider("gsk-x", "openai/gpt-oss-120b")

    response = await provider.chat([{"role": "user", "content": "no power"}])

    assert len(response.tool_calls) == 1
    assert response.tool_calls[0].name == "classify_intent"
    assert response.tool_calls[0].arguments == {"intent": "power_failure"}
    assert response.provider == "groq"
    assert response.is_mock is False


@pytest.mark.asyncio
async def test_empty_arguments_do_not_crash(monkeypatch):
    tool_calls = [
        {"id": "c", "type": "function", "function": {"name": "noop", "arguments": ""}}
    ]
    _patch_transport(
        monkeypatch, lambda r: httpx.Response(200, json=_completion("", tool_calls=tool_calls))
    )
    response = await GroqProvider("k", "openai/gpt-oss-120b").chat(
        [{"role": "user", "content": "x"}]
    )
    assert response.tool_calls[0].arguments == {}


# ----------------------------------------------------------------- errors
@pytest.mark.asyncio
async def test_401_surfaces_groq_message(monkeypatch):
    _patch_transport(
        monkeypatch,
        lambda r: httpx.Response(
            401, json={"error": {"message": "Invalid API Key"}}
        ),
    )
    provider = GroqProvider("gsk-bad", "openai/gpt-oss-120b")

    with pytest.raises(RuntimeError) as exc:
        await provider.chat([{"role": "user", "content": "hi"}])
    assert "401" in str(exc.value)
    assert "Invalid API Key" in str(exc.value)


@pytest.mark.asyncio
async def test_unknown_model_error_is_readable(monkeypatch):
    _patch_transport(
        monkeypatch,
        lambda r: httpx.Response(
            404, json={"error": {"message": "The model `llama-3.3-70b-versatile` does not exist"}}
        ),
    )
    with pytest.raises(RuntimeError) as exc:
        await GroqProvider("k", "llama-3.3-70b-versatile").chat(
            [{"role": "user", "content": "hi"}]
        )
    assert "does not exist" in str(exc.value)


# ----------------------------------------------------------- live/mock mode
def test_describe_llm_mode_is_live_with_groq_key(monkeypatch):
    monkeypatch.setattr(settings, "llm_provider", "groq")
    monkeypatch.setattr(settings, "groq_api_key", "gsk-real")
    assert describe_llm_mode() == "live"


def test_describe_llm_mode_is_mock_without_key(monkeypatch):
    monkeypatch.setattr(settings, "llm_provider", "groq")
    monkeypatch.setattr(settings, "groq_api_key", "")
    assert describe_llm_mode() == "mock"
