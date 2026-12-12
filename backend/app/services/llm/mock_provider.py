"""Deterministic mock LLM.

Used ONLY when no LLM API key is configured. It drives the scripted demo flow
and is labelled ``mock`` in API responses and the dashboard, so it can never be
mistaken for a real model. It performs simple intent/keyword matching and emits
tool calls matching the real tool schemas.
"""

from __future__ import annotations

import re
from typing import Any

from app.services.llm.provider import LLMProvider, LLMResponse, ToolCall

_OUTAGE_WORDS = ("കറണ്ട്", "power", "current", "outage", "വെളിച്ചം", "supply")
_LOW_VOLTAGE_WORDS = ("voltage", "വോൾട്ടേജ്", "താഴെ", "dim", "മങ്ങ", "കുറവ")
_TRANSFORMER_WORDS = ("transformer", "ട്രാൻസ്ഫോർമർ", "wire", "വയർ", "pole", "പോസ്റ്റ്", "spark")
_BILL_WORDS = ("bill", "ബിൽ", "payment", "പേയ്മെന്റ്", "due", "തുക", "amount")
_STATUS_WORDS = ("complaint", "status", "പരാതി", "സ്റ്റാറ്റസ്", "reference")
_NEW_CONNECTION_WORDS = ("connection", "കണക്ഷൻ", "new", "പുതിയ")


class MockLLMProvider(LLMProvider):
    name = "mock"

    @property
    def is_mock(self) -> bool:
        return True

    async def chat(
        self,
        messages: list[dict[str, Any]],
        *,
        tools: list[dict[str, Any]] | None = None,
        temperature: float = 0.3,
        max_tokens: int = 400,
    ) -> LLMResponse:
        user_text = ""
        for msg in reversed(messages):
            if msg["role"] == "user":
                user_text = msg["content"] or ""
                break
        lowered = user_text.lower()

        tool_call: ToolCall | None = None
        if any(w in lowered for w in _STATUS_WORDS):
            ref = re.search(r"kseb[- ]?\d{6}[- ]?\d+", lowered)
            if ref:
                tool_call = ToolCall(
                    name="check_complaint_status",
                    arguments={"complaint_reference": ref.group(0).replace(" ", "-").upper()},
                )
        elif any(w in lowered for w in _BILL_WORDS):
            numbers = re.findall(r"\b\d{10,13}\b", lowered)
            if numbers:
                tool_call = ToolCall(
                    name="get_billing_information",
                    arguments={"consumer_number": numbers[0]},
                )
        elif any(w in lowered for w in _TRANSFORMER_WORDS):
            numbers = re.findall(r"\b\d{10,13}\b", lowered)
            tool_call = ToolCall(
                name="get_power_outage_info",
                arguments={"location": user_text[:120], "consumer_number": numbers[0] if numbers else ""},
            )
        elif any(w in lowered for w in _LOW_VOLTAGE_WORDS):
            tool_call = ToolCall(name="classify_intent", arguments={"intent": "low_voltage"})
        elif any(w in lowered for w in _OUTAGE_WORDS):
            numbers = re.findall(r"\b\d{10,13}\b", lowered)
            tool_call = ToolCall(
                name="classify_intent",
                arguments={"intent": "power_failure", **({"location": user_text[:80]} if numbers else {})},
            )
        elif any(w in lowered for w in _NEW_CONNECTION_WORDS):
            tool_call = ToolCall(name="classify_intent", arguments={"intent": "new_connection"})

        content = "" if tool_call else user_text
        return LLMResponse(
            content=content,
            tool_calls=[tool_call] if tool_call else [],
            provider=self.name,
            model="mock-deterministic-v1",
            is_mock=True,
        )
