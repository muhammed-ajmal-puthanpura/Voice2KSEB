"""Tests for the natural-language phrasing layer (app/conversation/phrasing.py).

These tests use a stand-in provider that mimics a live LLM, so the phrasing
contract is verified without any API key:

* facts are rendered naturally when the model behaves,
* ungrounded numbers are rejected (the anti-hallucination guard),
* markdown / meta commentary is rejected,
* provider errors and mock providers always fall back to the template,
* the template path is byte-identical when phrasing is disabled.
"""

from __future__ import annotations

import pytest

from app.conversation.phrasing import (
    INTENT_GUIDANCE,
    PhrasingRequest,
    _is_grounded,
    _is_plausible,
    _numbers_in,
    phrase,
)
from app.services.llm.provider import LLMProvider, LLMResponse


class StubLLM(LLMProvider):
    """A live-looking provider that returns whatever it is told to."""

    name = "stub"

    def __init__(self, reply: str = "", *, raises: Exception | None = None) -> None:
        self.reply = reply
        self.raises = raises
        self.calls: list[dict] = []

    async def chat(self, messages, *, tools=None, temperature=0.3, max_tokens=400):
        self.calls.append(
            {"messages": messages, "tools": tools, "temperature": temperature}
        )
        if self.raises:
            raise self.raises
        return LLMResponse(content=self.reply, provider="stub", model="stub-1")


class MockishLLM(LLMProvider):
    """Reports itself as mock; phrasing must skip it entirely."""

    name = "mock"

    async def chat(self, messages, *, tools=None, temperature=0.3, max_tokens=400):
        raise AssertionError("phrasing must not call a mock provider")

    @property
    def is_mock(self) -> bool:
        return True


def _readback(reply: str, fallback: str = "TEMPLATE") -> PhrasingRequest:
    return PhrasingRequest(
        intent="readback",
        facts={
            "problem": "power failure",
            "place": "Kollam",
            "scope": "only your house",
            "question": "Is this correct?",
        },
        language="en",
        fallback=fallback,
    )


# --------------------------------------------------------------- basics
@pytest.mark.asyncio
async def test_live_model_wording_is_used():
    stub = StubLLM("Okay, so it's a power failure at your place in Kollam, just your house. Is that right?")
    out = await phrase(_readback(""), llm=stub)
    assert out == stub.reply
    assert out != "TEMPLATE"
    assert stub.calls, "the provider should have been called"
    assert stub.calls[0]["tools"] is None, "phrasing must not offer tools"


@pytest.mark.asyncio
async def test_mock_provider_never_called():
    req = _readback("", fallback="ഒരു ഫാൾബാക്ക്")
    out = await phrase(req, llm=MockishLLM())
    assert out == "ഒരു ഫാൾബാക്ക്"


@pytest.mark.asyncio
async def test_none_provider_returns_fallback():
    assert await phrase(_readback("", fallback="FB"), llm=None) == "FB"


# ------------------------------------------------- anti-hallucination guard
@pytest.mark.asyncio
async def test_invented_number_is_rejected():
    """A model must never slip an unsourced duration or amount past us."""
    stub = StubLLM("Power failure at Kollam, only your house. We'll fix it within 2 hours. Is that right?")
    out = await phrase(_readback(""), llm=stub)
    assert out == "TEMPLATE", "the '2 hours' promise is not grounded"
    assert "2 hours" not in out


@pytest.mark.asyncio
async def test_invented_fee_is_rejected():
    stub = StubLLM("It's a power failure at Kollam. There's a 150 rupee charge. Correct?")
    out = await phrase(_readback(""), llm=stub)
    assert out == "TEMPLATE"


@pytest.mark.asyncio
async def test_grounded_numbers_are_allowed():
    req = PhrasingRequest(
        intent="registered",
        facts={"reference": "KSEB 261212 837866", "status": "registered"},
        language="en",
        fallback="FB",
        allowed_literals=["KSEB-261212-837866"],
    )
    stub = StubLLM("Done — your reference is KSEB 261212 837866. Please note it down.")
    assert await phrase(req, llm=stub) == stub.reply


@pytest.mark.asyncio
async def test_partially_wrong_reference_is_rejected():
    """Altering a digit of a real reference must fail the guard."""
    req = PhrasingRequest(
        intent="registered",
        facts={"reference": "KSEB 261212 837866"},
        language="en",
        fallback="FB",
        allowed_literals=["KSEB-261212-837866"],
    )
    stub = StubLLM("Your reference is KSEB 261212 837867.")
    assert await phrase(req, llm=stub) == "FB"


# ---------------------------------------------------- structural rejection
@pytest.mark.asyncio
async def test_markdown_is_rejected():
    stub = StubLLM("**Power failure** at Kollam. Correct?")
    assert await phrase(_readback(""), llm=stub) == "TEMPLATE"


@pytest.mark.asyncio
async def test_meta_commentary_is_rejected():
    stub = StubLLM("Sure, here is the spoken line: power failure at Kollam.")
    assert await phrase(_readback(""), llm=stub) == "TEMPLATE"


@pytest.mark.asyncio
async def test_empty_reply_falls_back():
    assert await phrase(_readback(""), llm=StubLLM("")) == "TEMPLATE"


@pytest.mark.asyncio
async def test_overlong_reply_falls_back():
    stub = StubLLM("power failure " * 200)
    assert await phrase(_readback(""), llm=stub) == "TEMPLATE"


@pytest.mark.asyncio
async def test_trailing_colon_rejected():
    stub = StubLLM("Here is what I found:")
    assert await phrase(_readback(""), llm=stub) == "TEMPLATE"


# ------------------------------------------------------------ resilience
@pytest.mark.asyncio
async def test_provider_exception_falls_back_without_raising():
    stub = StubLLM(raises=RuntimeError("upstream 503"))
    assert await phrase(_readback(""), llm=stub) == "TEMPLATE"


@pytest.mark.asyncio
async def test_quotes_and_labels_are_stripped():
    stub = StubLLM('"Mitram: Power failure at Kollam, just your house. Is that right?"')
    out = await phrase(_readback(""), llm=stub)
    assert not out.startswith('"')
    assert not out.lower().startswith("mitram:")
    assert out.startswith("Power failure")


# ------------------------------------------------------------- unit bits
def test_numbers_in_normalises_separators():
    assert _numbers_in("KSEB 261212 837866") == {"261212", "837866"}
    assert _numbers_in("Rs 1,250 due") == {"1250"}


def test_is_grounded_rejects_any_unlisted_digit():
    """Even a lone "2" must be supplied by the backend, not the model.

    This is the hole that let "we'll fix it within 2 hours" through.
    """
    req = PhrasingRequest(intent="x", facts={}, language="en", fallback="")
    assert not _is_grounded("Please keep 2 things in mind", req)
    assert _is_grounded("Please stay away from the wire", req)


def test_is_grounded_accepts_digits_that_are_in_the_bundle():
    req = PhrasingRequest(
        intent="x", facts={"hours": 2}, language="en", fallback=""
    )
    assert _is_grounded("That is 2 hours away", req)


def test_is_plausible_rejects_blank_and_allows_normal_speech():
    assert not _is_plausible("   ")
    assert _is_plausible("ശരി, ഞാൻ നോക്കാം.")


def test_every_engine_intent_has_guidance():
    """Intents referenced by the engine must all be documented."""
    import re
    from pathlib import Path

    engine_src = Path("app/conversation/engine.py").read_text()
    # Only PhrasingRequest(intent=...) counts; tool kwargs use intent= too.
    used = set(re.findall(
        r"PhrasingRequest\(\s*\n\s*intent=\"([a-z_]+)\"", engine_src
    ))
    assert used, "expected the engine to use the phrasing layer"
    missing = used - set(INTENT_GUIDANCE)
    assert not missing, f"intents without guidance: {sorted(missing)}"
