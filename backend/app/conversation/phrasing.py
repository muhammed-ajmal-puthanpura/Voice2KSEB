"""Ground-fact phrasing: turn a fact bundle into one natural spoken turn.

Why this exists
---------------
A deterministic state machine decides *what* has to be said (read back the
summary, confirm an OTP, give a reference). A raw f-string says it robotically:

    "ഞാൻ ഒരു പരാതി തയ്യാറാക്കി. തരം: വൈദ്യുതി മുടക്കം. സ്ഥലം: കൊല്ലം.
     വിവരണം: ... അതെ, പല വീടുകളിലും ബാധിക്കുന്നു. ഈ വിവരങ്ങൾ ശരിയാണോ?"

That reads like a form dump. The LLM, on the other hand, cannot be trusted to
*decide* those facts without risking invented references and amounts.

So we split the two jobs:

* **The backend decides every fact.** Values come from tool results only.
* **The LLM only chooses the words.** It receives a ``PhrasingRequest``
  containing the facts plus the intent, and must render one spoken turn.

Safety properties
-----------------
1. **Grounded.** The bundle is the only permitted fact source. A rendered line
   that introduces a new number not present in the facts is rejected.
2. **Never blocks.** Any error, timeout, empty reply, mock provider or
   implausible output falls back to the deterministic template, so a live call
   can never stall waiting for a model.
3. **Additive.** With ``LLM_PHRASING_ENABLED=false`` the templates are used and
   behaviour is byte-identical to before.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any

from app.conversation.prompts import PHRASING_SYSTEM_PROMPT
from app.core.config import settings
from app.core.logging import get_logger

logger = get_logger(__name__)

#: No digit is allowed unless it came from the fact bundle. A seemingly
#: innocent "2" is exactly how "we'll fix it within 2 hours" would slip past
#: grounding, so there is deliberately no small-number whitelist. Callers that
#: need a spoken number must put it in ``facts`` or ``allowed_literals``.
_ALLOWED_LONE_NUMBERS: set[str] = set()

#: Anything longer than this is not a phone utterance.
_MAX_SPOKEN_CHARS = 420

_NUMERIC_TOKEN = re.compile(r"\d[\d,.\-]*")

#: Phrases that mean the model started narrating instead of speaking.
_META_MARKERS = (
    "as an ai",
    "i am an ai",
    "language model",
    "system prompt",
    "the bundle",
    "fact bundle",
    "here is the",
    "here's the",
    "sure, here",
    "output:",
)


@dataclass
class PhrasingRequest:
    """Everything the model may say, and the shape it should say it in.

    ``intent`` tells the model what kind of turn this is (see ``INTENTS``).
    ``facts`` is the closed world of values it may mention.
    ``language`` is ``ml``, ``en`` or ``mixed``.
    ``fallback`` is the deterministic template used if phrasing fails or is
    disabled — it is always correct by construction, just less natural.
    """

    intent: str
    facts: dict[str, Any]
    language: str
    fallback: str
    #: Optional steer, e.g. "sound a little apologetic, the OTP expired".
    tone: str = ""
    #: Extra permitted non-numeric literals the model may echo.
    allowed_literals: list[str] = field(default_factory=list)


#: Intent catalogue. Kept explicit so prompts stay consistent and testable.
INTENT_GUIDANCE: dict[str, str] = {
    "ask_consumer_number": (
        "Ask for the 10-13 digit consumer number. If they may not have it handy, "
        "mention it is printed on the bill."
    ),
    "otp_sent": (
        "Tell them an OTP has been sent and ask them to say the six digits. "
        "If a demo code is present, say clearly that it is a demo code."
    ),
    "otp_verified": "Confirm the OTP was correct, then ask what the problem is.",
    "otp_failed": "Say the OTP was not right and ask them to say it again, calmly.",
    "otp_expired": "Say the OTP has expired and that a fresh one can be sent.",
    "otp_locked": (
        "Say there have been too many wrong attempts, so a new code is needed."
    ),
    "ask_details": (
        "Ask what the problem is and where it is. Ask for both in one natural turn."
    ),
    "need_location": "Ask specifically for the place or area name.",
    "need_scope": (
        "Ask whether the problem affects only their house or the whole area."
    ),
    "readback": (
        "Read the complaint back in plain words and ask them to confirm it. "
        "Cover the problem, the place and the scope."
    ),
    "registered": (
        "Confirm the complaint is registered, read the reference slowly, and ask "
        "if they want to note it down. Do not promise a repair time."
    ),
    "duplicate": (
        "Explain that a complaint for the same issue is already open and give the "
        "existing reference. Do not claim a new one was created."
    ),
    "register_failed": "Apologise briefly and offer to try again. Do not claim success.",
    "billing": (
        "Report the bill facts exactly. Never estimate a missing amount."
    ),
    "billing_unavailable": (
        "Say you cannot check the bill from this line right now, and offer to "
        "register a complaint instead."
    ),
    "status": "Report the complaint status facts exactly.",
    "status_not_found": "Say no complaint was found for that reference.",
    "outage_unavailable": (
        "Say you cannot see live outage information from this line, then offer to "
        "register a power-failure complaint."
    ),
    "new_connection": (
        "Share only the listed steps. Do not invent a fee or a timeline."
    ),
    "safety": (
        "Tell them urgently but calmly to stay away from the wire, keep others "
        "away, and call the KSEB emergency number."
    ),
    "not_verified": "Say verification is needed before account details are shared.",
    "clarify": "Ask them to repeat or clarify, warmly and briefly.",
    "closing": "Close the call politely. Thank them for calling.",
}


def _numbers_in(text: str) -> set[str]:
    """Digits appearing in ``text``, normalised (commas and spaces removed)."""
    found: set[str] = set()
    for token in _NUMERIC_TOKEN.findall(text):
        cleaned = token.replace(",", "").replace(" ", "").strip(".-")
        if cleaned:
            found.add(cleaned)
    return found


def _facts_number_pool(facts: dict[str, Any]) -> set[str]:
    """Every numeric string legitimately present in the fact bundle."""
    pool: set[str] = set()
    for value in facts.values():
        if isinstance(value, (int, float)) and not isinstance(value, bool):
            pool.add(str(value))
        elif isinstance(value, str):
            pool.update(_numbers_in(value))
        elif isinstance(value, (list, tuple)):
            for item in value:
                if isinstance(item, str):
                    pool.update(_numbers_in(item))
                elif isinstance(item, (int, float)) and not isinstance(item, bool):
                    pool.add(str(item))
    return pool


def _is_grounded(text: str, request: PhrasingRequest) -> bool:
    """Reject output that introduces a number the bundle never provided.

    This is the guard against a model inventing "within 2 hours" or a
    fabricated reference. Words are free; digits must be earned.
    """
    allowed = _facts_number_pool(request.facts)
    for value in request.allowed_literals:
        allowed.update(_numbers_in(value))
    allowed |= _ALLOWED_LONE_NUMBERS
    for number in _numbers_in(text):
        if number not in allowed:
            logger.warning(
                "phrasing: rejected ungrounded number %r in intent %s",
                number,
                request.intent,
            )
            return False
    return True


def _is_plausible(text: str) -> bool:
    """Structural sanity checks that do not depend on content."""
    stripped = text.strip()
    if not stripped or len(stripped) < 2:
        return False
    if len(stripped) > _MAX_SPOKEN_CHARS:
        return False
    # Drop one surrounding quote pair first, otherwise a quoted "**bold**"
    # would hide its markdown from the check below.
    if len(stripped) > 1 and stripped[0] == stripped[-1] and stripped[0] in "\"'“”":
        stripped = stripped[1:-1].strip()
    lowered = stripped.lower()
    if any(marker in lowered for marker in _META_MARKERS):
        return False
    # Markdown / formatting that must never reach a TTS engine.
    if any(token in stripped for token in ("**", "```", "##", "- [", "•")):
        return False
    # Trailing colon or an unterminated list usually means the model wanted to
    # emit more text than it did.
    if stripped.endswith(":"):
        return False
    return True


def _clean(text: str) -> str:
    """Strip wrappers a model likes to add even when told not to."""
    text = text.strip()
    # Drop a surrounding pair of quotes.
    if len(text) > 1 and text[0] == text[-1] and text[0] in "\"'“”":
        text = text[1:-1].strip()
    # Drop a leading speaker label like "Mitram:" or "Agent:".
    text = re.sub(r"^(mitram|agent|assistant|kseb)\s*:\s*", "", text, flags=re.I)
    text = re.sub(r"[*_#`]+", "", text)
    text = re.sub(r"\s+", " ", text)
    return text.strip()


def _render_bundle(request: PhrasingRequest) -> str:
    """Human-readable fact list handed to the model as the closed world."""
    lines = [f"WHAT YOU MUST SAY: {INTENT_GUIDANCE.get(request.intent, 'Say the facts.')}"]
    lines.append(f"LANGUAGE: {request.language}")
    if request.tone:
        lines.append(f"TONE: {request.tone}")
    lines.append("FACTS (the only values you may mention):")
    if not request.facts:
        lines.append("  (none)")
    for key, value in request.facts.items():
        if value is None or value == "":
            continue
        lines.append(f"  - {key}: {value}")
    return "\n".join(lines)


async def phrase(
    request: PhrasingRequest,
    *,
    llm: Any,
    temperature: float = 0.45,
) -> str:
    """Render ``request`` naturally, or return its template fallback.

    Guaranteed not to raise and not to return an empty string.
    """
    if not settings.llm_phrasing_enabled or llm is None or getattr(llm, "is_mock", True):
        return request.fallback

    messages = [
        {"role": "system", "content": PHRASING_SYSTEM_PROMPT},
        {"role": "user", "content": _render_bundle(request)},
    ]
    try:
        response = await llm.chat(
            messages,
            tools=None,
            temperature=temperature,
            max_tokens=180,
        )
    except Exception:
        logger.warning(
            "phrasing: provider failed for intent %s; using template",
            request.intent,
            exc_info=True,
        )
        return request.fallback

    raw = response.content or ""
    # Validate the raw text first: _clean() strips markdown, which would
    # destroy the evidence that the model ignored the "no formatting" rule.
    if not _is_plausible(raw):
        logger.info(
            "phrasing: implausible output for intent %s; using template",
            request.intent,
        )
        return request.fallback
    if not _is_grounded(raw, request):
        return request.fallback

    text = _clean(raw)
    # Cleaning can still shorten or mangle a line; re-check before speaking.
    if not _is_plausible(text) or not _is_grounded(text, request):
        return request.fallback
    return text
