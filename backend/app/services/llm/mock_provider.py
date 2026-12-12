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

# Bilingual keyword sets. Malayalam terms are matched as substrings of the
# unicode text; English terms are matched lowercased. This is a *mock* router
# used only when no LLM key is configured — it is not a language model.
_POWER = (
    "കറണ്ട്", "വൈദ്യുതി", "വെളിച്ച", "സപ്ലൈ", "മുടക്ക", "ലൈൻ", "ഒട്ടും", "ഇല്യ",
    "power", "current", "supply", "outage", "electric", "no current", "went off",
    "dark", "മുടങ്ങ",
)
_LOW_VOLTAGE = (
    "വോൾട്ടേജ്", "മങ്ങ", "വോൾട്ടേജ് കുറവ", "voltage", "dim", "flicker", "fluctuation",
    "low voltage", "മങ്ങുന്നു", "ട്രിപ്പിംഗ്",
)
_TRANSFORMER = (
    "ട്രാൻസ്ഫോർമർ", "transformer", "ട്രാൻസ്ഫോർമറിൽ",
)
_WIRE = (
    "വയർ", "വയറ", "കണ്ടക്ടർ", "ഇൻസുലേറ്റർ", "wire", "conductor", "fallen", "പൊട്ടി",
    "തൂങ്ങുന്നു", "മണ്ണിൽ",
)
_POLE = ("പോസ്റ്റ", "pole", "സ്റ്റംപ്")
_SPARK = ("സ്പാർക്ക", "spark", "തീ", "പുക", "കത്തി", "fire", "burning")
_METER = ("മീറ്റർ", "meter", "റീഡിംഗ്", "reading", "എൻഎംബി", "seal", "സീൽ")
_BILL = (
    "ബിൽ", "bill", "പേയ്മെന്റ", "payment", "അടച്ച", "due", "തുക", "amount",
    "രസീത", "paid", "₹",
)
_STATUS = (
    "സ്റ്റാറ്റസ്", "status", "പരാതി നമ്പർ", "complaint reference", "kseb-",
    "പരിഹരിച്ച", "എപ്പോഴാണ് രജിസ്റ്റർ", "പരാതിയുടെ",
)
_NEW_CONNECTION = (
    "കണക്ഷൻ", "connection", "പുതിയ", "new connection", "രേഖകൾ", "documents",
    "പേര് മാറ്റ", "load", "അപേക്ഷ",
)
_SAFETY = ("അപകട", "dangerous", "ഷോക്ക്", "shock", "ഉടൻ വരണം", "urgent", "പേടി")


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

        def has(words: tuple[str, ...]) -> bool:
            return any(w in lowered for w in words)

        tool_call: ToolCall | None = None

        # Precedence matters: specific/safety intents before generic power.
        if has(_STATUS):
            ref = re.search(r"kseb[- ]?\d{6}[- ]?\d+", lowered)
            if ref:
                tool_call = ToolCall(
                    name="check_complaint_status",
                    arguments={"complaint_reference": ref.group(0).replace(" ", "-").upper()},
                )
            else:
                tool_call = ToolCall(name="classify_intent", arguments={"intent": "complaint_status"})
        elif has(_NEW_CONNECTION):
            tool_call = ToolCall(name="classify_intent", arguments={"intent": "new_connection"})
        elif has(_BILL):
            tool_call = ToolCall(name="classify_intent", arguments={"intent": "billing"})
        elif has(_METER):
            # There is no separate "meter" tool intent; meter complaints are a
            # billing-side category, so route them through low_voltage-style
            # complaint handling that collects details and registers.
            tool_call = ToolCall(name="classify_intent", arguments={"intent": "billing"})
        elif has(_SPARK):
            tool_call = ToolCall(name="classify_intent", arguments={"intent": "sparking"})
        elif has(_TRANSFORMER):
            tool_call = ToolCall(name="classify_intent", arguments={"intent": "transformer_issue"})
        elif has(_WIRE):
            tool_call = ToolCall(name="classify_intent", arguments={"intent": "fallen_wire"})
        elif has(_POLE):
            tool_call = ToolCall(name="classify_intent", arguments={"intent": "pole_damage"})
        elif has(_LOW_VOLTAGE):
            tool_call = ToolCall(name="classify_intent", arguments={"intent": "low_voltage"})
        elif has(_POWER) or has(_SAFETY):
            tool_call = ToolCall(name="classify_intent", arguments={"intent": "power_failure"})

        content = "" if tool_call else user_text
        return LLMResponse(
            content=content,
            tool_calls=[tool_call] if tool_call else [],
            provider=self.name,
            model="mock-deterministic-v1",
            is_mock=True,
        )
