"""Deterministic conversation state machine.

The LLM may *interpret* language, but the backend owns the workflow. Only
transitions listed in :data:`ALLOWED_TRANSITIONS` are accepted, and the
``REGISTER_COMPLAINT`` state is reachable only from ``WAIT_FOR_CONFIRMATION``
after an explicit customer ``yes``. This is what prevents an LLM hallucination
from ever creating a complaint.

States
------
INITIAL → IDENTIFY_INTENT → COLLECT_CONSUMER_NUMBER → VERIFY_CONSUMER →
COLLECT_COMPLAINT_DETAILS → PREPARE_COMPLAINT → WAIT_FOR_CONFIRMATION →
REGISTER_COMPLAINT → CONFIRM_SUCCESS → END_CALL
"""

from __future__ import annotations

import enum
from dataclasses import dataclass, field


class ConversationState(str, enum.Enum):
    INITIAL = "initial"
    IDENTIFY_INTENT = "identify_intent"
    COLLECT_CONSUMER_NUMBER = "collect_consumer_number"
    VERIFY_CONSUMER = "verify_consumer"
    COLLECT_COMPLAINT_DETAILS = "collect_complaint_details"
    PREPARE_COMPLAINT = "prepare_complaint"
    WAIT_FOR_CONFIRMATION = "wait_for_confirmation"
    REGISTER_COMPLAINT = "register_complaint"
    CONFIRM_SUCCESS = "confirm_success"
    END_CALL = "end_call"

    # Read-only enquiry flows (never write to the database)
    BILLING_ENQUIRY = "billing_enquiry"
    COMPLAINT_STATUS_ENQUIRY = "complaint_status_enquiry"
    NEW_CONNECTION_INFO = "new_connection_info"
    EMERGENCY_INFO = "emergency_info"


class Intent(str, enum.Enum):
    POWER_FAILURE = "power_failure"
    LOW_VOLTAGE = "low_voltage"
    TRANSFORMER_ISSUE = "transformer_issue"
    DAMAGED_EQUIPMENT = "damaged_equipment"
    FALLEN_WIRE = "fallen_wire"
    POLE_DAMAGE = "pole_damage"
    SPARKING = "sparking"
    BILLING = "billing"
    COMPLAINT_STATUS = "complaint_status"
    NEW_CONNECTION = "new_connection"
    HUMAN_AGENT = "human_agent"
    UNKNOWN = "unknown"


COMPLAINT_INTENTS = {
    Intent.POWER_FAILURE,
    Intent.LOW_VOLTAGE,
    Intent.TRANSFORMER_ISSUE,
    Intent.DAMAGED_EQUIPMENT,
    Intent.FALLEN_WIRE,
    Intent.POLE_DAMAGE,
    Intent.SPARKING,
}

# Potentially dangerous situations that must get immediate safety guidance
# and must never have step-by-step electrical handling instructions.
EMERGENCY_INTENTS = {Intent.FALLEN_WIRE, Intent.SPARKING, Intent.DAMAGED_EQUIPMENT}


ALLOWED_TRANSITIONS: dict[ConversationState, set[ConversationState]] = {
    ConversationState.INITIAL: {
        ConversationState.IDENTIFY_INTENT,
        ConversationState.END_CALL,
    },
    ConversationState.IDENTIFY_INTENT: {
        ConversationState.COLLECT_CONSUMER_NUMBER,
        ConversationState.BILLING_ENQUIRY,
        ConversationState.COMPLAINT_STATUS_ENQUIRY,
        ConversationState.NEW_CONNECTION_INFO,
        ConversationState.EMERGENCY_INFO,
        ConversationState.END_CALL,
    },
    ConversationState.COLLECT_CONSUMER_NUMBER: {
        ConversationState.VERIFY_CONSUMER,
        ConversationState.COLLECT_CONSUMER_NUMBER,  # retry after bad format
        ConversationState.IDENTIFY_INTENT,            # customer changes topic
        ConversationState.END_CALL,
    },
    ConversationState.VERIFY_CONSUMER: {
        ConversationState.COLLECT_COMPLAINT_DETAILS,
        ConversationState.COLLECT_CONSUMER_NUMBER,   # verification failed → retry
        ConversationState.END_CALL,
    },
    ConversationState.COLLECT_COMPLAINT_DETAILS: {
        ConversationState.PREPARE_COMPLAINT,
        ConversationState.COLLECT_COMPLAINT_DETAILS,
        ConversationState.END_CALL,
    },
    ConversationState.PREPARE_COMPLAINT: {
        ConversationState.WAIT_FOR_CONFIRMATION,
        ConversationState.COLLECT_COMPLAINT_DETAILS,  # details incomplete
        ConversationState.END_CALL,
    },
    ConversationState.WAIT_FOR_CONFIRMATION: {
        ConversationState.REGISTER_COMPLAINT,   # ONLY on explicit yes
        ConversationState.COLLECT_COMPLAINT_DETAILS,  # customer corrects details
        ConversationState.END_CALL,
    },
    ConversationState.REGISTER_COMPLAINT: {
        ConversationState.CONFIRM_SUCCESS,
        ConversationState.WAIT_FOR_CONFIRMATION,  # registration failed
        ConversationState.END_CALL,
    },
    ConversationState.CONFIRM_SUCCESS: {
        ConversationState.IDENTIFY_INTENT,
        ConversationState.END_CALL,
    },
    ConversationState.BILLING_ENQUIRY: {
        ConversationState.COLLECT_CONSUMER_NUMBER,
        ConversationState.IDENTIFY_INTENT,
        ConversationState.END_CALL,
    },
    ConversationState.COMPLAINT_STATUS_ENQUIRY: {
        ConversationState.COLLECT_CONSUMER_NUMBER,
        ConversationState.IDENTIFY_INTENT,
        ConversationState.END_CALL,
    },
    ConversationState.NEW_CONNECTION_INFO: {ConversationState.IDENTIFY_INTENT, ConversationState.END_CALL},
    ConversationState.EMERGENCY_INFO: {ConversationState.IDENTIFY_INTENT, ConversationState.END_CALL},
    ConversationState.END_CALL: set(),
}

# States from which a hard-stop (END_CALL) is always permitted.
_TERMINAL_OK = {ConversationState.END_CALL}


class IllegalTransitionError(RuntimeError):
    """Raised when code attempts a forbidden state transition."""


@dataclass
class Confirmation:
    """An explicit yes/no answer captured from the customer."""

    given: bool
    utterance: str
    explicit: bool = True


@dataclass
class ConversationContext:
    """All per-call state. One instance per call — never shared across callers."""

    session_reference: str
    caller_number: str
    state: ConversationState = ConversationState.INITIAL
    intent: Intent | None = None
    language: str = "ml"
    consumer_number: str | None = None
    consumer_id: int | None = None
    verified: bool = False
    otp_sent: bool = False
    otp_verified: bool = False
    location: str | None = None
    description: str | None = None
    duration_of_issue: str | None = None
    affects_multiple_households: bool | None = None
    prepared_summary: str | None = None
    pending_complaint: dict | None = None
    complaint_reference: str | None = None
    confirmation: Confirmation | None = None
    asked_questions: set[str] = field(default_factory=set)
    #: Facts the customer or a tool has already established, keyed by a short
    #: name (``complaint_status``, ``bill_amount``...). Persisted into the
    #: context so later turns — and the LLM — never re-ask for them.
    facts: dict[str, str] = field(default_factory=dict)
    turn_count: int = 0
    history: list[dict[str, str]] = field(default_factory=list)
    registration_attempts: int = 0

    def remember(self, key: str) -> bool:
        """Record that a question was asked; returns True if it's a repeat."""
        if key in self.asked_questions:
            return True
        self.asked_questions.add(key)
        return False


class StateMachine:
    """Validates and applies transitions for a :class:`ConversationContext`."""

    def __init__(self, context: ConversationContext) -> None:
        self.context = context

    def can_transition(self, target: ConversationState) -> bool:
        if target == self.context.state and target not in _TERMINAL_OK:
            return True  # self-loops allowed for retries
        return target in ALLOWED_TRANSITIONS.get(self.context.state, set())

    def transition(self, target: ConversationState) -> ConversationState:
        if not self.can_transition(target):
            raise IllegalTransitionError(
                f"Illegal transition {self.context.state.value} → {target.value}"
            )
        self.context.state = target
        return target

    # ----------------------------------------------------------- guards
    def may_register_complaint(self) -> bool:
        """The single source of truth for complaint-registration permission."""
        ctx = self.context
        return (
            ctx.state == ConversationState.WAIT_FOR_CONFIRMATION
            and ctx.confirmation is not None
            and ctx.confirmation.given
            and ctx.confirmation.explicit
            and ctx.verified
            and ctx.consumer_id is not None
            and ctx.pending_complaint is not None
        )

    def record_confirmation(self, given: bool, utterance: str) -> Confirmation:
        # Suspiciously ambiguous utterances are never treated as consent.
        ambiguous = _is_ambiguous(utterance)
        self.context.confirmation = Confirmation(
            given=given and not ambiguous,
            utterance=utterance,
            explicit=not ambiguous,
        )
        return self.context.confirmation


_AFFIRMATIVES = {
    "yes", "yeah", "yep", "correct", "ok", "okay", "sure", "confirm",
    "അതെ", "ശരി", "ഉവ്വ്", "ഉവ്വ", "ശരിയാണ്", "അത് ശരിയാണ്", "ഓക്കെ", "അങ്ങനെ",
}
_AMBIGUOUS = {"maybe", "ചിലപ്പോൾ", "എന്തോ", "dont know", "അറിയില്ല", "hmm", "ഉം"}


def _is_ambiguous(utterance: str) -> bool:
    text = utterance.strip().lower()
    if not text:
        return True
    if text in _AMBIGUOUS:
        return True
    has_affirmative = any(word in text for word in _AFFIRMATIVES)
    has_negative = any(
        word in text for word in ("no", "not", "don't", "ഇല്ല", "വേണ്ട", "अल्ल")
    )
    # "yes but ..." / "yes and no" must not count as consent.
    if has_negative and not text.startswith(("yes", "അതെ", "ശരി", "ഉവ്വ")):
        return True
    return not has_affirmative
