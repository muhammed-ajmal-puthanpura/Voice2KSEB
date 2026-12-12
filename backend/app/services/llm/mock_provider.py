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


def route_intent(user_text: str) -> str | None:
    """Return a complaint/billing intent for ``user_text``, or ``None``.

    Deterministic bilingual keyword routing, shared by the mock provider and by
    the engine's "never get stuck" safety net. It is *not* a language model.
    Precedence matters: specific and safety intents are checked before the
    generic power-failure words, otherwise Malayalam power vocabulary would
    swallow every other category.
    """
    lowered = (user_text or "").lower()

    def has(words: tuple[str, ...]) -> bool:
        return any(w in lowered for w in words)

    if has(_STATUS):
        return "complaint_status"
    if has(_NEW_CONNECTION):
        return "new_connection"
    if has(_BILL):
        return "billing"
    if has(_METER):
        # No dedicated meter intent; meter problems are handled as complaints.
        return "billing"
    if has(_SPARK):
        return "sparking"
    if has(_TRANSFORMER):
        return "transformer_issue"
    if has(_WIRE):
        return "fallen_wire"
    if has(_POLE):
        return "pole_damage"
    if has(_LOW_VOLTAGE):
        return "low_voltage"
    if has(_POWER) or has(_SAFETY):
        return "power_failure"
    return None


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

        intent = route_intent(user_text)
        if intent == "complaint_status":
            ref = re.search(r"kseb[- ]?\d{6}[- ]?\d+", lowered)
            if ref:
                tool_call = ToolCall(
                    name="check_complaint_status",
                    arguments={"complaint_reference": ref.group(0).replace(" ", "-").upper()},
                )
            else:
                tool_call = ToolCall(
                    name="classify_intent", arguments={"intent": "complaint_status"}
                )
        elif intent:
            tool_call = ToolCall(name="classify_intent", arguments={"intent": intent})

        content = "" if tool_call else user_text
        return LLMResponse(
            content=content,
            tool_calls=[tool_call] if tool_call else [],
            provider=self.name,
            model="mock-deterministic-v1",
            is_mock=True,
        )
