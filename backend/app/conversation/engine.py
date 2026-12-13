"""Conversation engine.

Responsibilities
----------------
* Own a per-call :class:`ConversationContext` and bind it to a ``CallSession``.
* Talk to the configured LLM provider, offering only the permitted tools.
* Execute tool calls through the guarded ``app.tools.service`` layer.
* Enforce workflow order with the deterministic state machine — the LLM can
  request a transition, but only the state machine decides what is allowed.
* Produce a short, language-matched spoken reply and per-stage latency metrics.

This engine is transport-agnostic: it is used by the browser WebSocket
simulator, the Twilio media-stream pipeline and the test suite.
"""

from __future__ import annotations

import json
import re
import time
from dataclasses import asdict
from datetime import datetime, timezone
from typing import Any

from sqlalchemy import select

from app.conversation.prompts import (
    SYSTEM_PROMPT,
    speak_number,
    CLOSING_EN,
    CLOSING_ML,
    CONFIRMATION_EN,
    CONFIRMATION_ML,
    fallback,
    greeting,
    safety_message,
)
from app.conversation.state_machine import (
    COMPLAINT_INTENTS,
    EMERGENCY_INTENTS,
    ConversationContext,
    ConversationState,
    Intent,
    IllegalTransitionError,
    StateMachine,
)
from app.core.config import settings
from app.core.logging import get_logger
from app.database import session as _db_session
from app.models import CallSession, CallStatus, ConversationEvent
from app.schemas import ToolResult
from app.services.kseb_lexicon import classify
from app.services.language import (
    detect_language,
    detect_otp_digits,
    extract_complaint_reference,
    extract_consumer_number,
    primary_language,
)
from app.conversation.phrasing import PhrasingRequest, phrase
from app.services.llm.provider import LLMProvider, build_llm_provider
from app.services.llm.mock_provider import route_intent
from app.tools import service as tools
from app.tools.schemas import TOOL_SCHEMAS

logger = get_logger(__name__)

#: Human-readable complaint categories for spoken summaries.
_CATEGORY_ML = {
    "power_failure": "വൈദ്യുതി മുടക്കം",
    "low_voltage": "വോൾട്ടേജ് കുറവ്",
    "transformer_issue": "ട്രാൻസ്ഫോർമർ തകരാർ",
    "damaged_equipment": "ഉപകരണം കേടായത്",
    "fallen_wire": "വയർ വീണത്",
    "pole_damage": "പോസ്റ്റ് കേടായത്",
    "sparking": "സ്പാർക്കിംഗ്",
    "billing": "ബിൽ പ്രശ്നം",
    "meter": "മീറ്റർ പ്രശ്നം",
    "new_connection": "പുതിയ കണക്ഷൻ",
}
_CATEGORY_EN = {
    "power_failure": "power failure",
    "low_voltage": "low voltage",
    "transformer_issue": "transformer issue",
    "damaged_equipment": "damaged equipment",
    "fallen_wire": "fallen wire",
    "pole_damage": "damaged pole",
    "sparking": "sparking",
    "billing": "billing problem",
    "meter": "meter problem",
    "new_connection": "new connection",
}


def _category_label(category: str, language: str) -> str:
    """Spoken label for a complaint category."""
    if language == "ml":
        return _CATEGORY_ML.get(category, "പരാതി")
    return _CATEGORY_EN.get(category, "complaint")


def _scope_label(multiple_households: bool, language: str) -> str:
    """Spoken description of who the outage affects."""
    if multiple_households:
        return "പല വീടുകളിലും ബാധിക്കുന്നു" if language == "ml" else "several households"
    return "നിങ്ങളുടെ വീട്ടിൽ മാത്രം" if language == "ml" else "only your house"


_MAX_TOOL_ITERATIONS = 4

_INTENT_TO_CATEGORY = {
    Intent.POWER_FAILURE: "power_failure",
    Intent.LOW_VOLTAGE: "low_voltage",
    Intent.TRANSFORMER_ISSUE: "transformer_issue",
    Intent.DAMAGED_EQUIPMENT: "damaged_equipment",
    Intent.FALLEN_WIRE: "fallen_wire",
    Intent.POLE_DAMAGE: "pole_damage",
    Intent.SPARKING: "sparking",
}

# Recognised Kerala localities. Used to pull a location out of free speech
# without relying on the LLM. Extend as needed; matching is substring-based.
KNOWN_LOCATIONS = (
    # Malayalam
    "കണ്ണൂർ", "തലശ്ശേരി", "പയ്യന്നൂർ", "തളിപ്പറമ്പ്", "കോഴിക്കോട്", "വടകര",
    "മലപ്പുറം", "തൃശ്ശൂർ", "എറണാകുളം", "കോട്ടയം", "കൊല്ലം", "തിരുവനന്തപുരം",
    "പാലക്കാട്", "പത്തനംതിട്ട", "ആലപ്പുഴ", "ഇടുക്കി", "വയനാട്", "കാസർകോട്",
    "പല്ലിക്കുന്നു", "പല്ലിക്കുന്ന്", "തലച്ചേരി", "ചിറക്കൽ", "മാഹി", "ധർമ്മടം",
    # English / transliterated
    "kannur", "thalassery", "tellicherry", "payyanur", "taliparamba", "kozhikode",
    "vadakara", "malappuram", "thrissur", "ernakulam", "kochi", "kottayam",
    "kollam", "thiruvananthapuram", "trivandrum", "palakkad", "pathanamthitta",
    "alappuzha", "idukki", "wayanad", "kasaragod", "pallikkunnu", "chirakkal",
)

# Words that indicate the caller is refusing/departing, safe to treat as "no".
_REFUSAL_PATTERNS = (
    "no", "nope", "not correct", "not right", "wrong", "don't", "do not", "cancel",
    "ഇല്ല വേണ്ട", "വേണ്ട", "വേണ്ടാ", "അല്ല", "തെറ്റാണ്", "രജിസ്റ്റർ ചെയ്യണ്ട",
    "വേண்ட", "ഇല്ല", "no thanks", "not now",
)


# Unambiguous positive answers. Anything containing a negative or a hedge is
# deliberately absent: consent must be explicit to be accepted.
_AFFIRMATIVE_EXACT = {
    "yes", "yeah", "yep", "correct", "ok", "okay", "sure", "yes please",
    "yes please go ahead", "go ahead", "that is correct", "that's correct",
    "അതെ", "ശരി", "ഉവ്വ്", "ഉവ്വ", "ശരിയാണ്", "അത് ശരിയാണ്", "ഓക്കെ",
    "അതെ ചെയ്യൂ", "അതെ രജിസ്റ്റർ ചെയ്യൂ", "ശരി ചെയ്യൂ", "അതെ ശരി",
}
_NEGATION_TOKENS = ("no", "not", "don't", "dont", "അല്ല", "ഇല്ല", "വേണ്ട", "വേണ്ടാ")
_HEDGE_TOKENS = ("but", "maybe", "wait", "however", "ചിലപ്പോൾ", "പക്ഷേ", "എന്നാൽ")


def _contains_contradiction(text: str) -> bool:
    t = " ".join(text.strip().lower().split())
    return any(tok in t.split() or tok in t for tok in _NEGATION_TOKENS)


def _is_clear_affirmative(text: str) -> bool:
    """True only for an unambiguous yes/no-scale positive.

    "yes and no", "yes but wait" and "ok maybe" are all rejected: a complaint
    must never be registered from a self-contradicting or hedged answer.
    """
    t = " ".join(text.strip().lower().strip(".!,?।").split())
    if not t:
        return False
    if t in _AFFIRMATIVE_EXACT:
        return True
    # Allow a leading affirmative followed by a benign tail ("yes, go ahead").
    if not any(t.startswith(p) for p in ("yes", "അതെ", "ശരി", "ഉവ്വ")):
        return False
    # ...but reject any contradiction or hedge anywhere in the reply.
    if any(tok in t for tok in _NEGATION_TOKENS):
        return False
    if any(tok in t for tok in _HEDGE_TOKENS):
        return False
    return True


def _is_refusal(text: str) -> bool:
    """True only when the reply unambiguously declines.

    Consent handling must be conservative in the *other* direction too: a phrase
    like "ബാക്കി ഇല്ല" ("nothing else") contains ഇല്ല but is not a refusal. We
    therefore only treat a reply as a refusal when the negative is the whole
    answer or the leading clause, and the reply is short.
    """
    t = " ".join(text.strip().lower().split())
    if not t:
        return False

    bare = {"no", "nope", "ഇല്ല", "വേണ്ട", "വേണ്ടാ", "അല്ല", "no thanks", "not now",
            "ഇല്ല വേണ്ട", "no thank you"}
    if t in bare:
        return True

    # Leading refusal, e.g. "no, that is wrong" / "ഇല്ല, രജിസ്റ്റർ ചെയ്യണ്ട".
    leading = ("no ", "nope ", "not ", "ഇല്ല ", "വേണ്ട ", "വേണ്ടാ ", "അല്ല ")
    if t.startswith(leading) and len(t) <= 40:
        return True

    # Explicit cancellation phrases anywhere in a short reply.
    cancel = ("രജിസ്റ്റർ ചെയ്യണ്ട", "cancel", "don't register", "do not register",
              "don't do it", "വേണ്ടെന്ന്", "ഒഴിവാക്ക")
    return any(p in t for p in cancel)


_MULTIPLE_HOUSEHOLD_WORDS = (
    "വീട്ടിലെല്ലാം", "എല്ലാ", "എല്ലാവർക്കും", "അയൽവക്ക", "അയൽക്കാർ", "നാട്ടിൽ",
    "തെരുവിൽ", "സ്ട്രീറ്റിൽ", "വാർഡിൽ", "whole street", "all houses", "entire",
    "street", "everyone", "neighbours", "neighbors", "colony", "compound",
    "all households", "many houses", "several houses",
)


def _extract_location(text: str) -> str | None:
    """Return a Kerala locality mentioned in ``text`` (or an explicit phrase)."""
    lowered = text.lower()
    for place in KNOWN_LOCATIONS:
        if place in lowered or place in text:
            return place
    # "at X" / "in X" / "X എന്ന സ്ഥലത്ത്"
    match = re.search(
        r"(?:എന്ന സ്ഥലത്ത്|സ്ഥലം)\s*([A-Za-z\u0D00-\u0D7F]{3,40})", text
    )
    if match:
        return match.group(1).strip()
    match = re.search(r"\b(?:at|in)\s+([A-Z][A-Za-z]{2,30}(?:\s+[A-Z][A-Za-z]{2,30})?)", text)
    if match:
        return match.group(1).strip()
    return None


class ConversationEngine:
    """One instance per call. Never share between callers."""

    def __init__(
        self,
        *,
        session_reference: str,
        caller_number: str,
        llm: LLMProvider | None = None,
        channel: str = "browser",
    ) -> None:
        self.context = ConversationContext(session_reference=session_reference, caller_number=caller_number)
        self.machine = StateMachine(self.context)
        self.llm = llm or build_llm_provider()
        self.channel = channel
        self.call_session_id: int | None = None
        # Set once the deterministic router has classified this call, so
        # the safety net runs at most once.
        self._routed = False
        self.last_tool_name: str | None = None
        self.pending: dict[str, Any] = {}
        self._latency: dict[str, list[float]] = {"stt": [], "llm": [], "backend": []}
        self._ensure_call_session()

    # ------------------------------------------------------------------
    # Session plumbing
    # ------------------------------------------------------------------
    def _ensure_call_session(self) -> None:
        with _db_session.SessionLocal() as db:
            existing = db.scalar(
                select(CallSession).where(CallSession.call_reference == self.context.session_reference)
            )
            if existing:
                self.call_session_id = existing.id
                return
            session = CallSession(
                call_reference=self.context.session_reference,
                caller_number=self.context.caller_number,
                call_status=CallStatus.IN_PROGRESS,
                channel=self.channel,
            )
            db.add(session)
            db.commit()
            self.call_session_id = session.id

    def _log_event(self, event_type: str, data: dict[str, Any] | None = None) -> None:
        """Persist a *sanitised* conversation event (no raw PHI)."""
        if self.call_session_id is None:
            return
        try:
            with _db_session.SessionLocal() as db:
                db.add(
                    ConversationEvent(
                        session_id=self.call_session_id,
                        event_type=event_type,
                        sanitized_event_data=json.dumps(data or {}, ensure_ascii=False)[:2000],
                    )
                )
                db.commit()
        except Exception:  # pragma: no cover - telemetry must never break a call
            logger.exception("Failed to log conversation event")

    def end_call(self, *, status: CallStatus = CallStatus.COMPLETED, outcome: str | None = None) -> None:
        self._log_event("call_ended", {"state": self.context.state.value, "outcome": outcome})
        if self.call_session_id is None:
            return
        with _db_session.SessionLocal() as db:
            session = db.get(CallSession, self.call_session_id)
            if session is None:
                return
            now = datetime.now(timezone.utc)
            session.call_end_time = now
            session.call_status = status
            session.outcome = outcome or self.context.state.value
            start = session.call_start_time
            if start is not None:
                if start.tzinfo is None:
                    start = start.replace(tzinfo=timezone.utc)
                session.duration_seconds = max(int((now - start).total_seconds()), 0)
            session.detected_language = self.context.language
            session.consumer_id = self.context.consumer_id
            session.latency_metrics = json.dumps({k: v[-1] if v else 0 for k, v in self._latency.items()})
            if self.machine.context.state != ConversationState.END_CALL:
                try:
                    self.machine.transition(ConversationState.END_CALL)
                except IllegalTransitionError:
                    self.context.state = ConversationState.END_CALL
            db.commit()

    # ------------------------------------------------------------------
    # Greeting
    # ------------------------------------------------------------------
    def start(self, language: str = "ml") -> str:
        self.context.language = language
        self.machine.transition(ConversationState.IDENTIFY_INTENT)
        message = greeting(language)
        self._log_event("call_started", {"channel": self.channel})
        self._log_event("agent_greeting", {"language": language})
        self.context.history.append({"role": "assistant", "content": message})
        return message

    # ------------------------------------------------------------------
    # Main turn handler
    # ------------------------------------------------------------------
    async def handle_turn(self, user_text: str) -> dict[str, Any]:
        """Process one customer utterance and return the agent's spoken reply."""
        turn_started = time.perf_counter()
        self.context.turn_count += 1
        user_text = (user_text or "").strip()

        if not user_text:
            reply = fallback(self.context.language)
            return self._reply(reply, turn_started, [])

        detected = detect_language(user_text)
        if detected in {"ml", "en", "mixed"}:
            self.context.language = primary_language(detected)

        self.context.history.append({"role": "user", "content": user_text})
        self._log_event(
            "user_utterance",
            {"chars": len(user_text), "language": self.context.language, "state": self.context.state.value},
        )

        # Deterministic handling of confirmation / correction turns comes first.
        deterministic = await self._handle_deterministic(user_text)
        if deterministic is not None:
            return deterministic

        # Otherwise ask the LLM (with tools) what to do next.
        reply, tool_trace = await self._llm_turn(user_text)
        return self._reply(reply, turn_started, tool_trace)

    # ------------------------------------------------------------------
    def _reply(self, text: str, started: float, tool_trace: list[dict]) -> dict[str, Any]:
        self.context.history.append({"role": "assistant", "content": text})
        self._log_event("agent_reply", {"chars": len(text), "state": self.context.state.value})
        state = self.context.state
        if state == ConversationState.END_CALL:
            self._log_event("call_ended", {"outcome": "normal"})
        return {
            "reply": text,
            "state": state.value,
            "language": self.context.language,
            "tool_calls": tool_trace,
            "latency_ms": {"total": round((time.perf_counter() - started) * 1000, 1)},
        }

    # ------------------------------------------------------------------
    # Deterministic workflow steps
    # ------------------------------------------------------------------
    async def _handle_deterministic(self, text: str) -> dict[str, Any] | None:
        ctx = self.context
        state = ctx.state

        if state == ConversationState.WAIT_FOR_CONFIRMATION:
            return await self._handle_confirmation(text)

        if state in {
            ConversationState.COLLECT_COMPLAINT_DETAILS,
            ConversationState.PREPARE_COMPLAINT,
        }:
            previous = (ctx.location, ctx.description, ctx.affects_multiple_households)
            await self._absorb_complaint_details(text)
            if self._details_complete():
                return await self._prepare_and_confirm()

            gained = (ctx.location, ctx.description, ctx.affects_multiple_households) != previous
            # Ask the specific thing still missing. Falling through to the model
            # here made it echo the caller's word back ("കൊല്ലം") instead of
            # continuing the interview.
            question = self._next_question()
            if gained:
                # Acknowledge what we just captured so the caller can tell we
                # were listening, then ask for the remaining piece.
                ack = "ശരി. " if ctx.language == "ml" else "Got it. "
                question = f"{ack}{question}"
            return self._reply(question, time.perf_counter(), [])

        if state == ConversationState.VERIFY_CONSUMER and not ctx.verified:
            otp = detect_otp_digits(text)
            if otp and ctx.consumer_id is not None:
                return await self._process_otp(otp)
            # The caller said something that is not an OTP (repeated the
            # consumer number, gave an address, asked a question...). Stay in
            # this state and re-prompt rather than falling through to another
            # question — repeating the consumer-number prompt here is the bug
            # that made calls loop.
            number = extract_consumer_number(text)
            if number and number == ctx.consumer_number:
                msg_ml = "ഒടിപി കോഡ് കേൾക്കുന്നില്ല. ഒടിപിയിലെ അക്കങ്ങൾ പറയാമോ?"
                msg_en = "I didn't catch the OTP. Could you say the OTP digits?"
            else:
                msg_ml = (
                    "വെരിഫിക്കേഷനായി ഒടിപി കോഡ് പറയാമോ? "
                    "അക്കങ്ങൾ കേൾക്കുന്നില്ലെങ്കിൽ 'ഒടിപി വീണ്ടും അയയ്ക്കൂ' എന്ന് പറയാം."
                )
                msg_en = (
                    "To verify you, please say the OTP code. "
                    "If you can't hear it, say 'resend OTP'."
                )
                if any(w in text.lower() for w in ("resend", "വീണ്ടും", "again", "അയയ്ക്ക")):
                    if ctx.consumer_id is not None:
                        resend = await tools.send_otp(ctx.consumer_id, call_session_id=self.call_session_id)
                        demo_otp = resend.data.get("demo_otp")
                        if demo_otp:
                            msg_ml = f"പുതിയ ഡെമോ ഒടിപി {demo_otp}. അക്കങ്ങൾ പറയാമോ?"
                            msg_en = f"A new demo OTP is {demo_otp}. Please say those digits."
            return self._reply(msg_ml if ctx.language == "ml" else msg_en, time.perf_counter(), [])

        if state == ConversationState.COLLECT_CONSUMER_NUMBER:
            number = extract_consumer_number(text) or extract_consumer_number(
                "".join(ch for ch in text if ch.isdigit())
            )
            # Allow OTP reuse when the customer simply repeats digits back for a
            # consumer-number prompt only if it looks like a full number.
            if number:
                return await self._process_consumer_number(number)
            self._remember_reply("consumer_number")
            return self._reply(
                "കൺസ്യൂമർ നമ്പർ 10 മുതൽ 13 അക്കമായി പറയാമോ? ഉദാഹരണത്തിന് 1150012345678."
                if ctx.language == "ml"
                else "Could you say the consumer number as 10 to 13 digits, for example 1150012345678?",
                time.perf_counter(),
                [],
            )

        return None

    def _remember_reply(self, key: str) -> None:
        self.context.remember(key)

    async def _process_consumer_number(self, number: str) -> dict[str, Any]:
        started = time.perf_counter()
        ctx = self.context
        ctx.consumer_number = number
        result = await tools.verify_consumer(
            number, caller_number=ctx.caller_number, session_reference=ctx.session_reference
        )
        trace = [{"tool": "verify_consumer", "success": result.success, "code": result.code}]
        if not result.success:
            if ctx.state != ConversationState.COLLECT_CONSUMER_NUMBER:
                try:
                    self.machine.transition(ConversationState.COLLECT_CONSUMER_NUMBER)
                except IllegalTransitionError:
                    pass
            msg = (
                "ആ നമ്പറിൽ അക്കൗണ്ട് കണ്ടെത്താനായില്ല. നമ്പർ ഒന്നുകൂടി പരിശോധിച്ച് പറയാമോ?"
                if result.code == "CONSUMER_NOT_FOUND"
                else "ആ അക്കൗണ്ട് സജീവമല്ല. സെക്ഷൻ ഓഫീസിൽ ബന്ധപ്പെടണം."
            ) if ctx.language == "ml" else (
                "I couldn't find an account with that number. Could you check and repeat it?"
                if result.code == "CONSUMER_NOT_FOUND"
                else "That account is not active. Please contact your section office."
            )
            return self._reply(msg, started, trace)

        ctx.consumer_id = result.data["consumer_id"]
        ctx.verified = not settings.otp_verification_active
        try:
            self.machine.transition(ConversationState.VERIFY_CONSUMER)
        except IllegalTransitionError:
            pass

        if settings.otp_verification_active:
            send = await tools.send_otp(ctx.consumer_id, call_session_id=self.call_session_id)
            ctx.otp_sent = send.success
            trace.append({"tool": "send_otp", "success": send.success, "code": send.code})
            masked = send.data.get("masked_mobile", "registered mobile")
            delivery = send.data.get("delivery")
            demo_otp = send.data.get("demo_otp")

            if demo_otp:
                # DEVELOPMENT ONLY (otp_delivery=dev_console): the code is spoken
                # back and flagged as a DEMO OTP so nobody mistakes it for a
                # real SMS-delivered code. The "demo" disclosure is a fact the
                # phrasing layer must keep, so it is spelled out in the bundle.
                template_otp = (
                    f"ഡെമോ മോഡിലാണ് പ്രവർത്തിക്കുന്നത്. ഒടിപി കോഡ് {demo_otp}, "
                    f"ആവർത്തിക്കുന്നു: {demo_otp}. ഇത് ഒരു ഡെമോ കോഡ് മാത്രമാണ്. അക്കങ്ങൾ പറയാമോ?"
                    if ctx.language == "ml"
                    else f"We're running in demo mode. The OTP code is {demo_otp}, I repeat, {demo_otp}. "
                    "This is a demo code only. Could you say those digits back?"
                )
                msg = await phrase(
                    PhrasingRequest(
                        intent="otp_sent",
                        facts={
                            "mode": "DEMO (not a real SMS)",
                            "otp_code": demo_otp,
                            "must_say_clearly": "this is a demo code, not a real SMS",
                            "ask": "say the six digits back",
                        },
                        language=ctx.language,
                        fallback=template_otp,
                        allowed_literals=[demo_otp],
                    ),
                    llm=self.llm,
                )
            elif delivery == "sms-gateway-unconfigured":
                msg = (
                    "ഒടിപി രജിസ്റ്റർ ചെയ്ത നമ്പറിലേക്ക് അയയ്ക്കാൻ ഇപ്പോൾ സംവിധാനമില്ല. "
                    "അഡ്മിനിസ്ട്രേറ്ററെ ബന്ധപ്പെടണം."
                    if ctx.language == "ml"
                    else "OTP delivery isn't configured on this line, so I can't verify you. Please contact the administrator."
                )
            else:
                msg = (
                    f"നന്ദി. രജിസ്റ്റർ ചെയ്ത മൊബൈൽ {masked} എന്ന നമ്പറിലേക്ക് ഒടിപി അയച്ചിട്ടുണ്ട്. "
                    "ആ അക്കങ്ങൾ പറയാമോ?"
                    if ctx.language == "ml"
                    else f"Thank you. I've sent an OTP to the registered mobile ending {masked}. Please read out the OTP digits."
                )
            return self._reply(msg, started, trace)

        # OTP disabled (dev/test mode): proceed straight to complaint details.
        return await self._ask_complaint_details(started, trace)

    async def _process_otp(self, otp: str) -> dict[str, Any]:
        """Deterministically verify an OTP digits utterance."""
        started = time.perf_counter()
        ctx = self.context
        if ctx.consumer_id is None:
            return self._reply(fallback(ctx.language), started, [])
        result = await tools.verify_otp(ctx.consumer_id, otp)
        trace = [{"tool": "verify_otp", "success": result.success, "code": result.code}]
        if not result.success:
            mapping = {
                "OTP_INCORRECT": (
                    "ഒടിപി ശരിയല്ല. വീണ്ടും പറയാമോ?",
                    "That OTP was not correct. Please try again.",
                ),
                "OTP_EXPIRED": (
                    "ഒടിപി കാലഹരണപ്പെട്ടു. പുതിയ ഒടിപി അയയ്ക്കണോ? അതെ എന്ന് പറയാമോ?",
                    "The OTP expired. Shall I send a new one? Please say yes.",
                ),
                "OTP_LOCKED": (
                    "കൂടുതൽ തവണ ശ്രമിച്ചു. പുതിയ ഒടിപി അയയ്ക്കണോ?",
                    "Too many attempts. Shall I send a new OTP?",
                ),
                "OTP_NOT_FOUND": (
                    "ഒടിപി കണ്ടെത്താനായില്ല. പുതിയ ഒടിപി അയയ്ക്കാം.",
                    "I couldn't find a pending OTP. Let me send a new one.",
                ),
            }
            ml_msg, en_msg = mapping.get(
                result.code, (fallback("ml"), fallback("en"))
            )
            return self._reply(ml_msg if ctx.language == "ml" else en_msg, started, trace)

        ctx.otp_verified = True
        ctx.verified = True
        try:
            self.machine.transition(ConversationState.COLLECT_COMPLAINT_DETAILS)
        except IllegalTransitionError:
            pass
        self._log_event("consumer_verified", {"method": "otp"})
        if self._details_complete():
            prepared = await self._prepare_and_confirm()
            return prepared
        question = self._next_question()
        msg = f"ഒടിപി ശരിയാണ്. {question}" if ctx.language == "ml" else f"Verified. {question}"
        return self._reply(msg, started, trace)

    async def _ask_complaint_details(self, started: float, trace: list[dict]) -> dict[str, Any]:
        ctx = self.context
        try:
            self.machine.transition(ConversationState.COLLECT_COMPLAINT_DETAILS)
        except IllegalTransitionError:
            pass
        if self._details_complete():
            return await self._prepare_and_confirm()
        question = self._next_question()
        return self._reply(question, started, trace)

    def _next_question(self) -> str:
        ctx = self.context
        ml = ctx.language == "ml"
        if not ctx.description:
            if ctx.intent in EMERGENCY_INTENTS:
                prefix = safety_message(ctx.language) + " "
                return prefix + (
                    "എന്താണ് കൃത്യമായി കണ്ടത്, എവിടെയാണ് എന്ന് പറയാമോ?"
                    if ml
                    else "What exactly did you see, and where?"
                )
            if ctx.intent == Intent.LOW_VOLTAGE:
                return (
                    "വോൾട്ടേജ് കുറവ് എപ്പോൾ മുതലാണ്? ലൈറ്റ് മങ്ങുന്നത് കാണുന്നുണ്ടോ?"
                    if ml
                    else "Since when is the voltage low? Are the lights dimming?"
                )
            if ml:
                return "എന്താണ് പ്രശ്നം എന്ന് ഒന്നുകൂടി പറയാമോ?"
            return "Could you tell me a little more about the problem?"
        if not ctx.location:
            return (
                "ഏത് സ്ഥലത്താണ് പ്രശ്നം? വീട്ടുപേരും സ്ഥലവും പറയാമോ?"
                if ml
                else "Which place is affected? Please tell me your house name and locality."
            )
        if ctx.affects_multiple_households is None:
            if ml:
                return (
                    "ഈ പ്രശ്നം നിങ്ങളുടെ വീട്ടിൽ മാത്രമാണോ, "
                    "അതോ അടുത്തുള്ള വീടുകളിലും ഉണ്ടോ?"
                )
            return "Is this affecting only your house, or nearby houses too?"
        # Everything required is present; do not invent another question.
        return (
            "കൂടുതൽ വിവരങ്ങൾ പറയാമോ?"
            if ml
            else "Could you share any more details?"
        )

    async def _absorb_complaint_details(self, text: str) -> None:
        """Extract location / scope / duration fields from free speech."""
        ctx = self.context
        lowered = text.lower()
        # Multiple-household detection (only when not already answered).
        if ctx.affects_multiple_households is None:
            if any(w in lowered for w in _MULTIPLE_HOUSEHOLD_WORDS):
                ctx.affects_multiple_households = True
            elif any(
                w in lowered
                for w in (
                    "ഒരു വീട്", "only my", "only our", "എന്റെ വീട്ടിൽ മാത്രം",
                    "എന്റെ വീട്ടിൽ മാത്രമാണ്", "just my house", "single house",
                )
            ):
                ctx.affects_multiple_households = False
        # Location extraction: match a known Kerala locality, else fall back to
        # an explicit "at/in <place>" phrase. Never leave this to the LLM alone,
        # because an empty location blocks the confirmation step forever.
        if not ctx.location:
            ctx.location = _extract_location(text)
        if not ctx.description:
            ctx.description = text.strip()
        elif len(text.strip()) > len((ctx.description or "")) and any(
            kw in lowered for kw in ("വീട്", "house", "street", "റോഡ്", "road", "ward")
        ):
            ctx.description = f"{ctx.description} {text.strip()}"

    async def _prepare_and_confirm(self) -> dict[str, Any]:
        started = time.perf_counter()
        ctx = self.context
        category = _INTENT_TO_CATEGORY.get(ctx.intent or Intent.UNKNOWN, "other")
        location = ctx.location or ctx.description or "Not specified"

        result = await tools.prepare_complaint(
            consumer_id=ctx.consumer_id or 0,
            category=category,
            description=ctx.description or "",
            location=location,
            affects_multiple_households=bool(ctx.affects_multiple_households),
        )
        trace = [{"tool": "prepare_complaint", "success": result.success, "code": result.code}]
        if not result.success:
            return self._reply(
                "വിവരങ്ങൾ പൂർത്തിയായില്ല. ഒന്നുകൂടി പറയാമോ?"
                if ctx.language == "ml"
                else "I'm missing some details. Could you repeat them?",
                started,
                trace,
            )

        summary = result.data["summary"]
        ctx.pending_complaint = summary
        ctx.prepared_summary = self._summary_text(summary)
        try:
            self.machine.transition(ConversationState.PREPARE_COMPLAINT)
            self.machine.transition(ConversationState.WAIT_FOR_CONFIRMATION)
        except IllegalTransitionError:
            pass
        self._log_event("complaint_prepared", {"category": summary.get("category")})

        # Deterministic template (always correct), optionally re-worded by the
        # live model. Every fact below comes from the tool result.
        template = (
            f"{ctx.prepared_summary} {CONFIRMATION_ML}"
            if ctx.language == "ml"
            else f"{ctx.prepared_summary} {CONFIRMATION_EN}"
        )
        confirm = await phrase(
            PhrasingRequest(
                intent="readback",
                facts={
                    "problem": _category_label(
                        summary.get("category", "other"), ctx.language
                    ),
                    "place": summary.get("location") or "",
                    "details": summary.get("description") or "",
                    "scope": _scope_label(
                        bool(summary.get("affects_multiple_households")), ctx.language
                    ),
                    "question": "Is this correct?",
                },
                language=ctx.language,
                fallback=template,
                allowed_literals=[ctx.prepared_summary],
            ),
            llm=self.llm,
        )
        return self._reply(confirm, started, trace)

    def _summary_text(self, summary: dict[str, Any]) -> str:
        """Deterministic readback script used as the phrasing fallback."""
        ml = self.context.language == "ml"
        cat = summary.get("category", "other")
        scope = _scope_label(bool(summary.get("affects_multiple_households")), 
                             "ml" if ml else "en")
        if ml:
            return (
                f"ഞാൻ ഒരു പരാതി തയ്യാറാക്കി. തരം: {_category_label(cat, 'ml')}. "
                f"സ്ഥലം: {summary.get('location')}. വിവരണം: {summary.get('description')}. {scope}."
            )
        return (
            f"I've prepared a complaint. Category: {_category_label(cat, 'en')}. "
            f"Location: {summary.get('location')}. Details: {summary.get('description')}. "
            f"affecting {scope}."
        )

    async def _handle_confirmation(self, text: str) -> dict[str, Any]:
        started = time.perf_counter()
        ctx = self.context
        lowered = text.lower().strip()

        # Corrections come first: customer restates details instead of yes/no.
        if any(w in lowered for w in ("change", "മാറ്റ", "correction", "തിരുത്ത", "wrong")):
            try:
                self.machine.transition(ConversationState.COLLECT_COMPLAINT_DETAILS)
            except IllegalTransitionError:
                pass
            ctx.pending_complaint = None
            return self._reply(
                "ശരി, എന്താണ് മാറ്റേണ്ടത്? വീണ്ടും പറയാമോ?"
                if ctx.language == "ml"
                else "Okay, what should I change? Please tell me again.",
                started, [],
            )

        affirmative = _is_clear_affirmative(lowered)
        negative = _is_refusal(lowered)

        if negative or (not affirmative and _contains_contradiction(lowered)):
            self.machine.record_confirmation(False, text)
            return self._reply(
                "ശരി, പരാതി രജിസ്റ്റർ ചെയ്തിട്ടില്ല. എന്താണ് മാറ്റേണ്ടത് എന്ന് പറയാമോ?"
                if ctx.language == "ml"
                else "Okay, the complaint has not been registered. What would you like to change?",
                started, [],
            )

        self.machine.record_confirmation(affirmative, text)
        if not self.machine.may_register_complaint():
            return self._reply(
                "ഒന്നുകൂടി കൃത്യമാക്കാം — പരാതി രജിസ്റ്റർ ചെയ്യണോ? അതെ അല്ലെങ്കിൽ അല്ല എന്ന് പറയാമോ?"
                if ctx.language == "ml"
                else "Just to be sure — shall I register the complaint? Please say yes or no.",
                started, [],
            )

        # Transition into registration and perform the write.
        try:
            self.machine.transition(ConversationState.REGISTER_COMPLAINT)
        except IllegalTransitionError:
            return self._reply(fallback(ctx.language), started, [])

        summary = ctx.pending_complaint or {}
        result = await tools.register_complaint(
            consumer_id=ctx.consumer_id or 0,
            category=summary.get("category", "other"),
            description=summary.get("description", ""),
            location=summary.get("location", ""),
            affects_multiple_households=bool(summary.get("affects_multiple_households")),
            session_reference=ctx.session_reference,
            explicit_confirmation=True,
        )
        trace = [{"tool": "register_complaint", "success": result.success, "code": result.code}]
        if not result.success:
            try:
                self.machine.transition(ConversationState.WAIT_FOR_CONFIRMATION)
            except IllegalTransitionError:
                pass
            if result.code == "DUPLICATE_COMPLAINT":
                existing_ref = result.data.get("existing_reference")
                if ctx.language == "ml":
                    template_dup = "ഇതേ പരാതി ഇതിനകം തുറന്നിരിക്കുന്നു"
                    if existing_ref:
                        template_dup += f", റഫറൻസ് {existing_ref}"
                    template_dup += ". വീണ്ടും രജിസ്റ്റർ ചെയ്യേണ്ടതില്ല."
                else:
                    template_dup = "A similar complaint is already open"
                    if existing_ref:
                        template_dup += f" with reference {existing_ref}"
                    template_dup += ", so no new complaint was created."
                ref_spoken_dup = speak_number(existing_ref) if existing_ref else ""
                msg = await phrase(
                    PhrasingRequest(
                        intent="duplicate",
                        facts={
                            "situation": "same complaint already open",
                            "existing_reference": ref_spoken_dup,
                            "new_complaint_created": "no",
                            "next_step": "no need to register again",
                        },
                        language=ctx.language,
                        fallback=template_dup,
                        tone="reassuring, not bureaucratic",
                        allowed_literals=[ref_spoken_dup, existing_ref or ""],
                    ),
                    llm=self.llm,
                )
            else:
                msg = (
                    "ക്ഷമിക്കണം, പരാതി രജിസ്റ്റർ ചെയ്യാൻ കഴിഞ്ഞില്ല. വീണ്ടും ശ്രമിക്കാമോ?"
                    if ctx.language == "ml"
                    else "Sorry, I couldn't register the complaint. Shall we try again?"
                )
            return self._reply(msg, started, trace)

        ctx.complaint_reference = result.data["complaint_reference"]
        try:
            self.machine.transition(ConversationState.CONFIRM_SUCCESS)
        except IllegalTransitionError:
            pass
        self._log_event("complaint_registered", {"category": summary.get("category")})
        ref_spoken = speak_number(ctx.complaint_reference)
        template = (
            f"പരാതി രജിസ്റ്റർ ചെയ്തു. റഫറൻസ് നമ്പർ {ref_spoken}. ഇത് കുറിച്ചുവയ്ക്കാമോ? "
            "വേറെ എന്തെങ്കിലും സഹായം വേണോ?"
            if ctx.language == "ml"
            else f"Your complaint is registered. The reference number is {ref_spoken}. Please note it down. Anything else I can help with?"
        )
        msg = await phrase(
            PhrasingRequest(
                intent="registered",
                facts={
                    "reference": ref_spoken,
                    "status": "registered",
                    "next_step": "the section office will look into it",
                },
                language=ctx.language,
                fallback=template,
                allowed_literals=[ref_spoken, ctx.complaint_reference or ""],
            ),
            llm=self.llm,
        )
        return self._reply(msg, started, trace)

    def _details_complete(self) -> bool:
        """All mandatory fields collected before a summary may be prepared."""
        ctx = self.context
        return (
            bool(ctx.description)
            and bool(ctx.location or ctx.description)
            and ctx.affects_multiple_households is not None
        )

    # ------------------------------------------------------------------
    # LLM turn with tool execution
    # ------------------------------------------------------------------
    def _context_brief(self) -> str:
        """The model's memory of this call.

        Without this the model only saw a state name and a verified flag, so it
        had no idea which facts it had already collected and would happily ask
        the same question twice. Everything here is stated as "already known"
        or "still needed", which is what stops the repetition.
        """
        ctx = self.context
        known: list[str] = []
        if ctx.consumer_number:
            known.append(f"consumer number {ctx.consumer_number}")
        if ctx.verified:
            known.append("consumer is OTP-verified")
        if ctx.intent:
            known.append(f"reported problem type: {ctx.intent.value}")
        if ctx.description:
            known.append(f'their description: "{ctx.description}"')
        if ctx.location:
            known.append(f"location: {ctx.location}")
        if ctx.affects_multiple_households is not None:
            known.append(
                "affects several households"
                if ctx.affects_multiple_households
                else "affects only their own house"
            )
        for key, value in ctx.facts.items():
            known.append(f"{key.replace('_', ' ')}: {value}")
        if ctx.complaint_reference:
            known.append(f"complaint registered as {ctx.complaint_reference}")

        still_needed: list[str] = []
        if ctx.state in {
            ConversationState.COLLECT_CONSUMER_NUMBER,
            ConversationState.VERIFY_CONSUMER,
        } and not ctx.verified:
            still_needed.append("consumer number / OTP")
        if ctx.state in {
            ConversationState.COLLECT_COMPLAINT_DETAILS,
            ConversationState.PREPARE_COMPLAINT,
        }:
            if not ctx.description:
                still_needed.append("what the problem is")
            if not (ctx.location or ctx.description):
                still_needed.append("where it is")
            if ctx.affects_multiple_households is None:
                still_needed.append("whether neighbours are affected too")

        lines = [
            "CALL CONTEXT — this is your memory of the conversation so far.",
            f"Workflow state: {ctx.state.value}",
            f"Detected language: {ctx.language}",
            f"Turn number: {ctx.turn_count}",
            "",
            "ALREADY KNOWN (never ask for these again):",
        ]
        lines.extend(f"  - {item}" for item in known) if known else lines.append(
            "  - (nothing yet)"
        )
        lines.append("")
        if still_needed:
            lines.append("STILL NEEDED before you can move on:")
            lines.extend(f"  - {item}" for item in still_needed)
        else:
            lines.append("STILL NEEDED: nothing — do not ask a new question.")
        lines.extend(
            [
                "",
                "RULES FOR THIS TURN",
                "- If the customer already answered something, acknowledge it instead",
                "  of asking again. Repeating a question they answered is a failure.",
                "- Ask at most ONE question, and only about something in STILL NEEDED.",
                "- If the customer volunteers several details at once, accept them all.",
                "- Never call register_complaint; the backend handles confirmation.",
            ]
        )
        return "\n".join(lines)

    def _history_for_prompt(self) -> list[dict[str, Any]]:
        """Recent turns, trimmed so one long turn cannot evict the context brief.

        History is clipped by characters rather than messages, and only the
        last few turns are kept: enough to follow the thread, small enough to
        stay cheap and fast on a free-tier token budget.
        """
        ctx = self.context
        trimmed: list[dict[str, Any]] = []
        budget = 3000
        for message in reversed(ctx.history[-12:]):
            content = str(message.get("content") or "")
            if len(content) > budget:
                content = content[:budget]
            budget -= len(content)
            trimmed.append({"role": message["role"], "content": content})
            if budget <= 0:
                break
        return list(reversed(trimmed))

    async def _llm_turn(self, user_text: str) -> tuple[str, list[dict[str, Any]]]:
        ctx = self.context
        trace: list[dict[str, Any]] = []

        messages: list[dict[str, Any]] = [
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "system", "content": self._context_brief()},
        ]
        messages.extend(self._history_for_prompt())

        for _ in range(_MAX_TOOL_ITERATIONS):
            started = time.perf_counter()
            try:
                response = await self.llm.chat(messages, tools=TOOL_SCHEMAS, max_tokens=300)
            except Exception:
                logger.exception("LLM call failed")
                return fallback(ctx.language), trace
            self._latency["llm"].append((time.perf_counter() - started) * 1000)

            if not response.tool_calls:
                # A live model sometimes answers in prose and forgets to call
                # classify_intent, which would leave the call stuck in the
                # initial state forever. Fall back to deterministic routing so
                # the workflow always advances, then keep the model's words.
                if (
                    not self._routed
                    and ctx.state in {
                        ConversationState.INITIAL,
                        ConversationState.IDENTIFY_INTENT,
                    }
                ):
                    fallback_intent = route_intent(user_text)
                    self._routed = True
                    if fallback_intent:
                        result, spoken = await self._execute_tool(
                            "classify_intent", {"intent": fallback_intent}, user_text
                        )
                        trace.append(
                            {
                                "tool": "classify_intent",
                                "success": result.success,
                                "code": result.code,
                                "source": "deterministic-fallback",
                            }
                        )
                        if spoken:
                            return self._postprocess(spoken), trace
                if response.content:
                    return self._postprocess(response.content), trace
                # No content & no tools: fall back to deterministic next question.
                if ctx.state == ConversationState.IDENTIFY_INTENT:
                    return self._ask_for_intent()
                return fallback(ctx.language), trace

            # Execute tool calls in order.
            for call in response.tool_calls:
                self.last_tool_name = call.name
                result, spoken = await self._execute_tool(call.name, call.arguments, user_text)
                trace.append(
                    {"tool": call.name, "success": result.success, "code": result.code}
                )
                messages.append(
                    {
                        "role": "assistant",
                        "content": "",
                        "tool_calls": [
                            {
                                "id": f"call_{len(trace)}",
                                "type": "function",
                                "function": {"name": call.name, "arguments": json.dumps(call.arguments)},
                            }
                        ],
                    }
                )
                messages.append(
                    {
                        "role": "tool",
                        "tool_call_id": f"call_{len(trace)}",
                        "content": json.dumps({"success": result.success, "data": result.data, "message": result.message}),
                    }
                )
                if spoken is not None:
                    return self._postprocess(spoken), trace

        return fallback(ctx.language), trace

    def _ask_for_intent(self) -> tuple[str, list[dict[str, Any]]]:
        ctx = self.context
        ctx.state = ConversationState.IDENTIFY_INTENT
        return (
            (
                "ഞാൻ സഹായിക്കാം. വൈദ്യുതി മുടക്കം, വോൾട്ടേജ് പ്രശ്നം, ബിൽ, "
                "അല്ലെങ്കിൽ പരാതിയുടെ സ്റ്റാറ്റസ് — ഏതാണ് വേണ്ടത്?"
                if ctx.language == "ml"
                else "I can help. Is this about a power failure, low voltage, your bill, or a complaint status?"
            ),
            [],
        )

    async def _execute_tool(
        self, name: str, args: dict[str, Any], user_text: str
    ) -> tuple[ToolResult, str | None]:
        """Run a tool and return (result, spoken_override_or_None)."""
        ctx = self.context
        started = time.perf_counter()
        try:
            if name == "classify_intent":
                result, spoken = await self._tool_classify_intent(args, user_text)
            elif name == "verify_consumer":
                number = args.get("consumer_number") or extract_consumer_number(user_text)
                if not number:
                    return ToolResult.fail("MISSING_CONSUMER_NUMBER", "No consumer number provided."), None
                return_result = await self._process_consumer_number(str(number))
                return ToolResult.ok(), return_result["reply"]
            elif name == "send_otp":
                if ctx.consumer_id is None:
                    result, spoken = ToolResult.fail("NOT_FOUND", "Verify consumer first."), None
                else:
                    result = await tools.send_otp(ctx.consumer_id, call_session_id=self.call_session_id)
                    spoken = None
            elif name == "verify_otp":
                otp = args.get("otp") or detect_otp_digits(user_text)
                if ctx.consumer_id is None:
                    result = ToolResult.fail("NOT_FOUND", "Verify consumer first.")
                    spoken = None
                elif not otp:
                    result = ToolResult.fail("INVALID_OTP_FORMAT", "No OTP digits found.")
                    spoken = None
                else:
                    result = await tools.verify_otp(ctx.consumer_id, str(otp))
                    if result.success:
                        ctx.otp_verified = True
                        ctx.verified = True
                        try:
                            self.machine.transition(ConversationState.COLLECT_COMPLAINT_DETAILS)
                        except IllegalTransitionError:
                            pass
                        # If the caller already told us everything up front, go
                        # straight to the readback instead of interrogating them.
                        if self._details_complete():
                            spoken = (await self._prepare_and_confirm())["reply"]
                            return result, spoken
                        question = self._next_question()
                        spoken = f"ഒടിപി ശരിയാണ്. {question}" if ctx.language == "ml" else f"OTP verified. {question}"
                    else:
                        spoken = (
                            "ഒടിപി ശരിയല്ല. വീണ്ടും പറയാമോ?"
                            if ctx.language == "ml"
                            else "That OTP was not correct. Please try again."
                        )
            elif name == "prepare_complaint":
                if ctx.consumer_id is None:
                    result, spoken = ToolResult.fail("NOT_VERIFIED", "Verify consumer first."), None
                else:
                    await self._absorb_complaint_details(user_text)
                    result, spoken = ToolResult.ok(), (await self._prepare_and_confirm())["reply"]
            elif name == "register_complaint":
                # The LLM may NOT register directly — confirmation is enforced.
                result = ToolResult.fail(
                    "CONFIRMATION_REQUIRED",
                    "Registration is controlled by the backend confirmation flow.",
                )
                spoken = None
            elif name == "check_complaint_status":
                reference = args.get("complaint_reference") or extract_complaint_reference(user_text)
                if not reference:
                    result = ToolResult.fail("INVALID_REFERENCE", "No complaint reference found.")
                    spoken = None
                else:
                    result = await tools.check_complaint_status(reference)
                    spoken = await self._phrase_status(result)
            elif name == "get_billing_information":
                number = args.get("consumer_number") or ctx.consumer_number
                result = await tools.get_billing_information(str(number), verified=ctx.verified)
                spoken = await self._phrase_billing(result)
            elif name == "get_power_outage_info":
                result = await tools.get_power_outage_info(
                    location=args.get("location") or ctx.location or "unknown"
                )
                spoken = (
                    "ഈ സ്ഥലത്തെ മുടക്കത്തെക്കുറിച്ച് അധികാരപ്പെട്ട വിവരങ്ങൾ ഇപ്പോൾ ലഭ്യമല്ല. "
                    "പരാതി രജിസ്റ്റർ ചെയ്യാം."
                    if ctx.language == "ml"
                    else "I don't have an authorised outage feed for that area right now. I can register a complaint instead."
                )
            elif name == "create_service_request":
                if ctx.consumer_id is None:
                    result = ToolResult.fail("NOT_VERIFIED", "Verify consumer first.")
                else:
                    result = await tools.create_service_request(
                        consumer_id=ctx.consumer_id,
                        request_type=args.get("request_type", "new_connection"),
                        description=args.get("description", user_text),
                        explicit_confirmation=True,
                    )
                spoken = None
            elif name == "escalate_complaint":
                reference = args.get("complaint_reference") or extract_complaint_reference(user_text)
                if not reference:
                    result = ToolResult.fail("INVALID_REFERENCE", "No reference provided.")
                else:
                    result = await tools.escalate_complaint(reference, reason=args.get("reason", ""))
                spoken = None
            else:
                result, spoken = ToolResult.fail("UNKNOWN_TOOL", f"Unknown tool {name}."), None
        except Exception:
            logger.exception("Tool execution failed tool=%s", name)
            result = ToolResult.fail("TOOL_ERROR", "The operation could not be completed.")
            spoken = None
        finally:
            self._latency["backend"].append((time.perf_counter() - started) * 1000)
        return result, spoken

    async def _tool_classify_intent(
        self, args: dict[str, Any], user_text: str
    ) -> tuple[ToolResult, str | None]:
        ctx = self.context
        raw = (args.get("intent") or "unknown").lower()
        try:
            intent = Intent(raw)
        except ValueError:
            intent = Intent.UNKNOWN

        # SAFETY OVERRIDE. If the caller described a live wire, sparking or
        # damaged equipment, the emergency warning must be spoken even when the
        # model classified the turn as something routine. This is checked
        # against the deterministic lexicon, never the model's own judgement,
        # because skipping this warning can be fatal.
        lex = classify(user_text)
        if lex and lex.emergency and intent not in EMERGENCY_INTENTS:
            logger.warning(
                "safety override: model said %s but lexicon detected %s (%s)",
                intent.value,
                lex.intent,
                ",".join(lex.matched[:3]),
            )
            intent = Intent(lex.intent)

        ctx.intent = intent
        if args.get("location") and not ctx.location:
            ctx.location = args["location"]

        if intent in EMERGENCY_INTENTS:
            ctx.description = ctx.description or user_text
            try:
                self.machine.transition(ConversationState.EMERGENCY_INFO)
            except IllegalTransitionError:
                pass
            # Register the dangerous-condition complaint after collecting the
            # consumer number, but always give safety guidance first.
            safety = safety_message(ctx.language)
            question = (
                "സുരക്ഷയ്ക്കായി ഞാൻ ഒരു പരാതി രജിസ്റ്റർ ചെയ്യാം. നിങ്ങളുടെ കൺസ്യൂമർ നമ്പർ പറയാമോ?"
                if ctx.language == "ml"
                else "I can log a complaint for safety. Could you give your consumer number?"
            )
            try:
                self.machine.transition(ConversationState.COLLECT_CONSUMER_NUMBER)
            except IllegalTransitionError:
                pass
            return ToolResult.ok(intent=intent.value), f"{safety} {question}"

        if intent == Intent.BILLING:
            try:
                self.machine.transition(ConversationState.BILLING_ENQUIRY)
                self.machine.transition(ConversationState.COLLECT_CONSUMER_NUMBER)
            except IllegalTransitionError:
                pass
            question = (
                "ബിൽ വിവരങ്ങൾക്ക് കൺസ്യൂമർ നമ്പർ പറയാമോ?"
                if ctx.language == "ml"
                else "For your bill details, could you tell me your consumer number?"
            )
            return ToolResult.ok(intent=intent.value), question

        if intent == Intent.COMPLAINT_STATUS:
            try:
                self.machine.transition(ConversationState.COMPLAINT_STATUS_ENQUIRY)
            except IllegalTransitionError:
                pass
            question = (
                "പരാതിയുടെ റഫറൻസ് നമ്പർ പറയാമോ? ഉദാഹരണത്തിന് KSEB 260101 000001."
                if ctx.language == "ml"
                else "Please tell me the complaint reference, for example KSEB 260101 000001."
            )
            return ToolResult.ok(intent=intent.value), question

        if intent == Intent.NEW_CONNECTION:
            try:
                self.machine.transition(ConversationState.NEW_CONNECTION_INFO)
            except IllegalTransitionError:
                pass
            info = (
                "പുതിയ കണക്ഷന് അപേക്ഷ, വിലാസം, ഐഡി പ്രൂഫ്, സ്ഥലത്തിന്റെ രേഖ എന്നിവ ആവശ്യമാണ്. "
                "കൃത്യമായ ഫീസും സമയപരിധിയും ഔദ്യോഗിക വെബ്സൈറ്റിൽ പരിശോധിക്കണം. "
                "സെക്ഷൻ ഓഫീസിൽ അപേക്ഷ സമർപ്പിക്കാം."
                if ctx.language == "ml"
                else "For a new connection you need an application, address proof, ID proof and site documents. "
                "Please check the official website for exact fees and timelines, and submit at your section office."
            )
            return ToolResult.ok(intent=intent.value), info

        if intent in COMPLAINT_INTENTS:
            # The caller often states problem, place and scope in one breath
            # ("no power since last night, I'm in Thalassery, just my house").
            # Capture those now, otherwise we ask for them again later and the
            # caller hears the same question twice.
            await self._absorb_complaint_details(user_text)
            try:
                self.machine.transition(ConversationState.COLLECT_CONSUMER_NUMBER)
            except IllegalTransitionError:
                pass
            question = (
                "ശരി, ഞാൻ സഹായിക്കാം. വെരിഫിക്കേഷനായി കൺസ്യൂമർ നമ്പർ പറയാമോ?"
                if ctx.language == "ml"
                else "Okay, I can help with that. Could you give me your consumer number for verification?"
            )
            return ToolResult.ok(intent=intent.value), question

        return ToolResult.ok(intent="unknown"), None

    # ------------------------------------------------------------------
    def _spoken_status(self, result: ToolResult) -> str:
        ctx = self.context
        ml = ctx.language == "ml"
        if not result.success:
            return (
                "ആ റഫറൻസിൽ പരാതി കണ്ടെത്താനായില്ല. നമ്പർ ഒന്നുകൂടി പറയാമോ?"
                if ml
                else "I couldn't find a complaint with that reference. Could you repeat it?"
            )
        data = result.data
        status_ml = {
            "new": "പുതിയത്", "acknowledged": "സ്വീകരിച്ചു", "assigned": "അസൈൻ ചെയ്തു",
            "in_progress": "പ്രവർത്തനത്തിലാണ്", "resolved": "പരിഹരിച്ചു",
            "closed": "അടച്ചു", "escalated": "ഉന്നത ഓഫീസിലേക്ക് അയച്ചു", "cancelled": "റദ്ദാക്കി",
        }
        if ml:
            text = f"പരാതി {data.get('complaint_reference')} ഇപ്പോൾ {status_ml.get(data.get('status'), data.get('status'))} എന്ന നിലയിലാണ്."
            if data.get("resolution_remarks"):
                text += f" പരിഹാര കുറിപ്പ്: {data['resolution_remarks']}"
            return text
        text = f"Complaint {data.get('complaint_reference')} is currently {data.get('status')}."
        if data.get("resolution_remarks"):
            text += f" Remarks: {data['resolution_remarks']}"
        return text

    async def _phrase_status(self, result: ToolResult) -> str:
        """Natural wording for a status lookup, grounded in the tool result."""
        template = self._spoken_status(result)
        if not result.success:
            return template
        data = result.data or {}
        return await phrase(
            PhrasingRequest(
                intent="status",
                facts={
                    "reference": data.get("complaint_reference", ""),
                    "status": data.get("status", ""),
                    "category": data.get("complaint_category", ""),
                    "registered_on": (data.get("created_at") or "")[:10],
                    "last_update": data.get("resolution_remarks") or "",
                },
                language=self.context.language,
                fallback=template,
                allowed_literals=[template],
            ),
            llm=self.llm,
        )

    async def _phrase_billing(self, result: ToolResult) -> str:
        """Natural wording for a bill enquiry, grounded in the tool result.

        The demo-data disclosure is carried as a fact so the model must keep it.
        """
        template = self._spoken_billing(result)
        if not result.success or not result.data.get("available"):
            return template
        data = result.data
        return await phrase(
            PhrasingRequest(
                intent="billing",
                facts={
                    "amount_rupees": data.get("bill_amount"),
                    "payment_status": data.get("payment_status"),
                    "due_date": (data.get("due_date") or "")[:10],
                    "must_say_clearly": "this is demo data, not the official KSEB billing system",
                },
                language=self.context.language,
                fallback=template,
                allowed_literals=[template],
            ),
            llm=self.llm,
        )

    def _spoken_billing(self, result: ToolResult) -> str:
        ctx = self.context
        ml = ctx.language == "ml"
        if not result.success:
            if result.code == "NOT_VERIFIED":
                return (
                    "ബിൽ വിവരങ്ങൾ നൽകാൻ ആദ്യം വെരിഫിക്കേഷൻ ആവശ്യമാണ്. കൺസ്യൂമർ നമ്പർ പറയാമോ?"
                    if ml
                    else "I need to verify you first before sharing bill details. Could you give your consumer number?"
                )
            return (
                "ബിൽ വിവരങ്ങൾ ഇപ്പോൾ ലഭ്യമല്ല."
                if ml
                else "Bill details are not available right now."
            )
        if not result.data.get("available"):
            return (
                "ഈ ഡെമോയിൽ ബിൽ വിവരങ്ങൾ ലഭ്യമല്ല. ഔദ്യോഗിക ബിൽ സിസ്റ്റം ഇനിയും ബന്ധിപ്പിച്ചിട്ടില്ല."
                if ml
                else "Bill data is not available in this demo. The official billing system is not connected yet."
            )
        amount = result.data.get("bill_amount")
        status = result.data.get("payment_status")
        due = (result.data.get("due_date") or "")[:10]
        if ml:
            return (
                f"ഡെമോ വിവരങ്ങൾ അനുസരിച്ച് അവസാന ബിൽ തുക {amount} രൂപയാണ്, "
                f"പേയ്മെന്റ് നില {status}, അടയ്ക്കേണ്ട തീയതി {due}. ഇത് ഡെമോ ഡാറ്റ മാത്രമാണ്."
            )
        return (
            f"According to the demo data, the last bill is {amount} rupees, "
            f"payment status {status}, due on {due}. This is demo data only."
        )

    # ------------------------------------------------------------------
    def _postprocess(self, text: str) -> str:
        """Strip markdown and enforce a phone-appropriate length."""
        text = re.sub(r"[*_#`>]", "", text).strip()
        text = re.sub(r"\s+", " ", text)
        if len(text) > 400:
            text = text[:400].rsplit(" ", 1)[0] + "."
        return text

    def snapshot(self) -> dict[str, Any]:
        ctx = self.context
        return {
            "session_reference": ctx.session_reference,
            "state": ctx.state.value,
            "intent": ctx.intent.value if ctx.intent else None,
            "language": ctx.language,
            "verified": ctx.verified,
            "consumer_number_masked": (
                "*" * max(len(ctx.consumer_number) - 4, 0) + ctx.consumer_number[-4:]
                if ctx.consumer_number
                else None
            ),
            "complaint_reference": ctx.complaint_reference,
            "turns": ctx.turn_count,
            "llm_mode": "mock" if self.llm.is_mock else "live",
        }
