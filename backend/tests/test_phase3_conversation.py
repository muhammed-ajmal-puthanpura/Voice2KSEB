"""Phase 3 + 5 tests: state machine, tools, guarded complaint registration."""

from __future__ import annotations

import pytest
from sqlalchemy import create_engine, select, func
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.conversation.state_machine import (
    ALLOWED_TRANSITIONS,
    ConversationContext,
    ConversationState,
    IllegalTransitionError,
    StateMachine,
)
from app.models import Complaint, ComplaintCategory, ComplaintStatus
from app.services.llm.mock_provider import MockLLMProvider


# ---------------------------------------------------------------------------
# A fresh in-memory DB shared by the tools under test.
# ---------------------------------------------------------------------------
@pytest.fixture()
def tool_db(monkeypatch):
    from app.database import session as session_module

    engine = create_engine(
        "sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool
    )
    from app.database.base import Base

    Base.metadata.create_all(bind=engine)
    TestingSession = sessionmaker(bind=engine, autoflush=False, autocommit=False)
    monkeypatch.setattr(session_module, "SessionLocal", TestingSession)

    from app.core.config import settings
    from app.database.seed import seed_demo_data

    with TestingSession() as db:
        seed_demo_data(db, admin_email=settings.admin_seed_email, admin_password=settings.admin_seed_password)
    yield TestingSession


class TestStateMachine:
    def _machine(self) -> StateMachine:
        ctx = ConversationContext(session_reference="CALL-TEST", caller_number="+919000000000")
        return StateMachine(ctx)

    def test_initial_flow(self):
        m = self._machine()
        m.transition(ConversationState.IDENTIFY_INTENT)
        m.transition(ConversationState.COLLECT_CONSUMER_NUMBER)
        m.transition(ConversationState.VERIFY_CONSUMER)
        m.transition(ConversationState.COLLECT_COMPLAINT_DETAILS)
        m.transition(ConversationState.PREPARE_COMPLAINT)
        m.transition(ConversationState.WAIT_FOR_CONFIRMATION)
        assert m.context.state == ConversationState.WAIT_FOR_CONFIRMATION

    def test_cannot_skip_to_registration(self):
        m = self._machine()
        m.transition(ConversationState.IDENTIFY_INTENT)
        with pytest.raises(IllegalTransitionError):
            m.transition(ConversationState.REGISTER_COMPLAINT)

    def test_cannot_register_without_confirmation(self):
        m = self._machine()
        for s in (
            ConversationState.IDENTIFY_INTENT,
            ConversationState.COLLECT_CONSUMER_NUMBER,
            ConversationState.VERIFY_CONSUMER,
            ConversationState.COLLECT_COMPLAINT_DETAILS,
            ConversationState.PREPARE_COMPLAINT,
            ConversationState.WAIT_FOR_CONFIRMATION,
        ):
            m.transition(s)
        m.context.verified = True
        m.context.consumer_id = 1
        m.context.pending_complaint = {"category": "power_failure"}
        # no confirmation recorded yet
        assert m.may_register_complaint() is False

    def test_ambiguous_utterance_is_not_consent(self):
        m = self._machine()
        for s in (
            ConversationState.IDENTIFY_INTENT,
            ConversationState.COLLECT_CONSUMER_NUMBER,
            ConversationState.VERIFY_CONSUMER,
            ConversationState.COLLECT_COMPLAINT_DETAILS,
            ConversationState.PREPARE_COMPLAINT,
            ConversationState.WAIT_FOR_CONFIRMATION,
        ):
            m.transition(s)
        m.context.verified = True
        m.context.consumer_id = 1
        m.context.pending_complaint = {"category": "power_failure"}
        conf = m.record_confirmation(True, "maybe")
        assert conf.given is False
        assert m.may_register_complaint() is False

    def test_explicit_yes_permits_registration(self):
        m = self._machine()
        for s in (
            ConversationState.IDENTIFY_INTENT,
            ConversationState.COLLECT_CONSUMER_NUMBER,
            ConversationState.VERIFY_CONSUMER,
            ConversationState.COLLECT_COMPLAINT_DETAILS,
            ConversationState.PREPARE_COMPLAINT,
            ConversationState.WAIT_FOR_CONFIRMATION,
        ):
            m.transition(s)
        m.context.verified = True
        m.context.consumer_id = 1
        m.context.pending_complaint = {"category": "power_failure"}
        m.record_confirmation(True, "അതെ")
        assert m.may_register_complaint() is True

    def test_terminal_state_is_terminal(self):
        m = self._machine()
        m.transition(ConversationState.END_CALL)
        with pytest.raises(IllegalTransitionError):
            m.transition(ConversationState.IDENTIFY_INTENT)


class TestTools:
    async def test_verify_consumer_found(self, tool_db):
        from app.tools import service as tools

        result = await tools.verify_consumer("1150012345678")
        assert result.success
        assert result.data["consumer_number_masked"].endswith("5678")
        assert "name" not in result.data  # never leak PII pre-verification

    async def test_verify_consumer_invalid_format(self, tool_db):
        from app.tools import service as tools

        result = await tools.verify_consumer("123")
        assert result.success is False
        assert result.code == "INVALID_CONSUMER_NUMBER"

    async def test_verify_consumer_not_found(self, tool_db):
        from app.tools import service as tools

        result = await tools.verify_consumer("1999999999999")
        assert result.success is False
        assert result.code == "CONSUMER_NOT_FOUND"

    async def test_consumer_details_require_verification(self, tool_db):
        from app.tools import service as tools

        result = await tools.get_consumer_details(1, verified=False)
        assert result.success is False
        assert result.code == "NOT_VERIFIED"

    async def test_otp_flow(self, tool_db, monkeypatch):
        from app.core.config import settings
        from app.tools import service as tools

        monkeypatch.setattr(settings, "otp_debug_log", False)
        send = await tools.send_otp(1)
        assert send.success

        # Wrong OTP fails
        bad = await tools.verify_otp(1, "000000")
        assert bad.success is False
        assert bad.code == "OTP_INCORRECT"

    async def test_register_requires_confirmation_flag(self, tool_db):
        from app.tools import service as tools

        result = await tools.register_complaint(
            consumer_id=1,
            category="power_failure",
            description="No power",
            location="Kannur",
            explicit_confirmation=False,
        )
        assert result.success is False
        assert result.code == "CONFIRMATION_REQUIRED"

    async def test_register_creates_exactly_one(self, tool_db):
        from app.tools import service as tools

        result = await tools.register_complaint(
            consumer_id=2,
            category="low_voltage",
            description="Lights are dim",
            location="Thalassery",
            explicit_confirmation=True,
        )
        assert result.success
        reference = result.data["complaint_reference"]
        assert reference.startswith("KSEB-")

        with tool_db() as db:
            count = db.scalar(
                select(func.count(Complaint.id)).where(
                    Complaint.complaint_reference == reference
                )
            )
            assert count == 1

    async def test_duplicate_complaint_blocked(self, tool_db):
        from app.tools import service as tools

        first = await tools.register_complaint(
            consumer_id=3,
            category="power_failure",
            description="No power",
            location="Kozhikode",
            explicit_confirmation=True,
        )
        assert first.success
        second = await tools.register_complaint(
            consumer_id=3,
            category="power_failure",
            description="Still no power",
            location="Kozhikode",
            explicit_confirmation=True,
        )
        assert second.success is False
        assert second.code == "DUPLICATE_COMPLAINT"

    async def test_prepare_complaint_does_not_persist(self, tool_db):
        from app.tools import service as tools

        with tool_db() as db:
            before = db.scalar(select(func.count(Complaint.id)))
        result = await tools.prepare_complaint(
            consumer_id=1, category="meter", description="Meter faulty", location="Kannur"
        )
        assert result.success
        with tool_db() as db:
            after = db.scalar(select(func.count(Complaint.id)))
        assert before == after

    async def test_complaint_status(self, tool_db):
        from app.tools import service as tools

        created = await tools.register_complaint(
            consumer_id=4,
            category="meter",
            description="Meter not working",
            location="Kochi",
            explicit_confirmation=True,
        )
        ref = created.data["complaint_reference"]
        status = await tools.check_complaint_status(ref)
        assert status.success
        assert status.data["status"] == "new"

    async def test_billing_requires_verification(self, tool_db):
        from app.tools import service as tools

        result = await tools.get_billing_information("1150012345678", verified=False)
        assert result.success is False
        assert result.code == "NOT_VERIFIED"

    async def test_billing_returns_demo_when_verified(self, tool_db):
        from app.tools import service as tools

        result = await tools.get_billing_information("1150012345678", verified=True)
        assert result.success
        assert result.data["available"] is True
        assert result.data["source"] == "demo_dataset"


class TestEndToEndConversation:
    """The flagship scenario from the brief, driven through the real engine."""

    @pytest.fixture()
    def engine(self, tool_db, monkeypatch):
        from app.core.config import settings
        from app.conversation.engine import ConversationEngine
        from app.services.llm.mock_provider import MockLLMProvider

        monkeypatch.setattr(settings, "otp_delivery", "disabled")  # keep the flow linear
        eng = ConversationEngine(
            session_reference="CALL-E2E-001",
            caller_number="+919876543210",
            llm=MockLLMProvider(),
        )
        eng.start(language="ml")
        return eng

    async def test_power_failure_end_to_end(self, engine, tool_db):
        from sqlalchemy import select as s

        from app.models import Complaint

        with tool_db() as db:
            baseline = db.scalar(s(func.count(Complaint.id)))

        # 1. Customer describes the outage in Malayalam.
        r1 = await engine.handle_turn("എന്റെ വീട്ടിൽ ഇന്നലെ രാത്രി മുതൽ കറണ്ട് ഇല്ല.")
        assert "കൺസ്യൂമർ" in r1["reply"] or "consumer" in r1["reply"].lower()
        assert engine.context.state.value == "collect_consumer_number"

        # 2. Customer gives the consumer number.
        r2 = await engine.handle_turn("എന്റെ നമ്പർ 1180077712345 ആണ്")
        assert engine.context.verified is True
        assert engine.context.consumer_id is not None

        # 3. Customer describes location + scope.
        r3 = await engine.handle_turn(
            "പല്ലിക്കുന്ന്, കണ്ണൂർ. അടുത്തുള്ള എല്ലാ വീടുകളിലും കറണ്ട് ഇല്ല."
        )
        # 4. Summary should now be read back for confirmation.
        if engine.context.state.value != "wait_for_confirmation":
            r3 = await engine.handle_turn("അതെ പല വീടുകളിലും ഇല്ല")
        assert engine.context.state.value == "wait_for_confirmation"
        assert engine.context.pending_complaint is not None

        with tool_db() as db:
            mid = db.scalar(s(func.count(Complaint.id)))
        assert mid == baseline, "complaint must NOT be created before confirmation"

        # 5. Customer confirms.
        r5 = await engine.handle_turn("അതെ")
        assert engine.context.state.value == "confirm_success"
        ref = engine.context.complaint_reference
        assert ref and ref.startswith("KSEB-")
        assert ref in r5["reply"].replace(" ", "") or ref.replace("-", " ") in r5["reply"] or "KSEB" in r5["reply"]

        with tool_db() as db:
            final = db.scalar(s(func.count(Complaint.id)).where(Complaint.complaint_reference == ref))
        assert final == 1, "exactly one complaint must be created after confirmation"

    async def test_no_registration_without_confirmation(self, engine, tool_db, monkeypatch):
        from sqlalchemy import select as s

        from app.models import Complaint

        with tool_db() as db:
            baseline = db.scalar(s(func.count(Complaint.id)))

        await engine.handle_turn("power failure since last night")
        await engine.handle_turn("1150012345678")
        await engine.handle_turn("Pallikkunnu, Kannur")
        if engine.context.state.value != "wait_for_confirmation":
            await engine.handle_turn("only my house")
        assert engine.context.state.value == "wait_for_confirmation"

        # Customer changes their mind.
        r = await engine.handle_turn("ഇല്ല വേണ്ട")
        assert engine.context.complaint_reference is None
        with tool_db() as db:
            after = db.scalar(s(func.count(Complaint.id)))
        assert after == baseline
        assert engine.context.state.value == "wait_for_confirmation"

    async def test_ambiguous_not_registered(self, engine, tool_db):
        from sqlalchemy import select as s

        from app.models import Complaint

        await engine.handle_turn("power failure")
        await engine.handle_turn("1150012345678")
        await engine.handle_turn("Kannur")
        if engine.context.state.value != "wait_for_confirmation":
            await engine.handle_turn("only my house")

        with tool_db() as db:
            baseline = db.scalar(s(func.count(Complaint.id)))
        r = await engine.handle_turn("maybe")
        assert engine.context.complaint_reference is None
        with tool_db() as db:
            assert db.scalar(s(func.count(Complaint.id))) == baseline
        assert "yes or no" in r["reply"].lower() or "അതെ അല്ലെങ്കിൽ അല്ല" in r["reply"]


# ---------------------------------------------------------------------------
# Regression: a live model that answers in prose must not freeze the workflow.
# Before the deterministic safety net, a real LLM that answered without calling
# classify_intent left the call stuck in `initial` forever, so a perfectly good
# LLM looked broken. These use `tool_db`, which patches the session factory.
# ---------------------------------------------------------------------------


class _ProseOnlyLLM:
    """Live-style provider that chats but never emits a tool call."""

    name = "prose"
    is_mock = False

    def __init__(self) -> None:
        self.turns = 0

    async def chat(self, messages, *, tools=None, temperature=0.3, max_tokens=400):
        from app.services.llm.provider import LLMResponse

        self.turns += 1
        return LLMResponse(
            content="Sure, I can help with that.", provider="prose", model="prose-1"
        )


@pytest.mark.asyncio
async def test_prose_only_model_still_advances_the_workflow(tool_db):
    """The call must move forward even if the model never calls a tool."""
    from app.conversation.engine import ConversationEngine
    from app.conversation.state_machine import ConversationState

    engine = ConversationEngine(
        session_reference="TEST-PROSE-1",
        caller_number="+919000000123",
        llm=_ProseOnlyLLM(),
    )
    engine.start()
    await engine.handle_turn("എന്റെ വീട്ടിൽ കറണ്ട് ഇല്ല")

    assert engine.context.state != ConversationState.INITIAL, (
        "a prose-only model left the call stuck in the initial state"
    )


@pytest.mark.asyncio
async def test_safety_net_routes_only_once(tool_db):
    """The deterministic router must not fight the model on every turn."""
    from app.conversation.engine import ConversationEngine

    engine = ConversationEngine(
        session_reference="TEST-PROSE-2",
        caller_number="+919000000124",
        llm=_ProseOnlyLLM(),
    )
    engine.start()
    await engine.handle_turn("എന്റെ വീട്ടിൽ കറണ്ട് ഇല്ല")
    assert engine._routed is True
    before = engine.context.state
    await engine.handle_turn("something else entirely")
    assert engine.context.state == before, (
        "the fallback router should only run once per call"
    )


def test_route_intent_covers_bilingual_input():
    """The shared router must handle Malayalam and English, mock or live."""
    from app.services.llm.mock_provider import route_intent

    assert route_intent("എന്റെ വീട്ടിൽ കറണ്ട് ഇല്ല") == "power_failure"
    assert route_intent("there is no power since morning") == "power_failure"
    assert route_intent("ട്രാൻസ്ഫോർമർ പൊട്ടി") == "transformer_issue"
    assert route_intent("വയർ വീണു") == "fallen_wire"
    assert route_intent("my bill is wrong") == "billing"
    assert route_intent("what is the status of my complaint") == "complaint_status"
    assert route_intent("I want a new connection") == "new_connection"


# ---------------------------------------------------------------------------
# Regression: the agent must never re-ask something the caller already said.
# The original failure was a thin system message (4 fields) plus discarding
# details volunteered before the complaint stage, so callers heard the same
# question twice — like an agent with no memory.
# ---------------------------------------------------------------------------


def test_context_brief_states_what_is_known_and_what_is_needed(tool_db):
    from app.conversation.engine import ConversationEngine
    from app.conversation.state_machine import ConversationState

    engine = ConversationEngine(session_reference="BRIEF-1", caller_number="+91")
    engine.start()
    engine.context.state = ConversationState.COLLECT_COMPLAINT_DETAILS
    engine.context.verified = True
    engine.context.location = "കൊല്ലം"
    engine.context.description = "no power since last night"
    engine.context.affects_multiple_households = False

    brief = engine._context_brief()

    assert "ALREADY KNOWN" in brief
    assert "കൊല്ലം" in brief, "the location must be shown to the model"
    assert "affects only their own house" in brief
    assert "do not ask a new question" in brief.lower()


def test_context_brief_lists_missing_fields_only(tool_db):
    from app.conversation.engine import ConversationEngine
    from app.conversation.state_machine import ConversationState

    engine = ConversationEngine(session_reference="BRIEF-2", caller_number="+91")
    engine.start()
    engine.context.state = ConversationState.COLLECT_COMPLAINT_DETAILS
    engine.context.verified = True
    engine.context.description = "power is out"

    brief = engine._context_brief()
    assert "whether neighbours are affected" in brief
    assert "what the problem is" not in brief, "description is already known"
    # A description can serve as the location ("house near the temple"), so
    # only the missing scope is outstanding here.
    assert "where it is" not in brief


def test_context_brief_asks_for_place_when_nothing_is_known(tool_db):
    from app.conversation.engine import ConversationEngine
    from app.conversation.state_machine import ConversationState

    engine = ConversationEngine(session_reference="BRIEF-3", caller_number="+91")
    engine.start()
    engine.context.state = ConversationState.COLLECT_COMPLAINT_DETAILS

    brief = engine._context_brief()
    assert "what the problem is" in brief
    assert "where it is" in brief
    assert "whether neighbours are affected" in brief


@pytest.mark.asyncio
async def test_details_volunteered_up_front_are_not_asked_again(tool_db):
    """Problem + place + scope in one breath must all be captured."""
    from app.conversation.engine import ConversationEngine

    engine = ConversationEngine(
        session_reference="UPFRONT-1",
        caller_number="+919000000999",
        llm=MockLLMProvider(),
    )
    engine.start()
    await engine.handle_turn(
        "എന്റെ വീട്ടിൽ ഇന്നലെ രാത്രി മുതൽ കറണ്ട് ഇല്ല, "
        "ഞാൻ തലശ്ശേരിയിൽ ആണ്, എന്റെ വീട്ടിൽ മാത്രം"
    )

    assert engine.context.location == "തലശ്ശേരി"
    assert engine.context.affects_multiple_households is False
    assert engine.context.description


@pytest.mark.asyncio
async def test_complete_details_skip_straight_to_confirmation(tool_db, monkeypatch):
    """When nothing is missing, verifying must not trigger more questions.

    ``tool_db`` leaves ``otp_delivery`` disabled, so a valid consumer verifies
    without an OTP round trip. The point of the test is that the very next turn
    is the readback rather than "what is the problem?" all over again.
    """
    from app.conversation.engine import ConversationEngine
    from app.conversation.state_machine import ConversationState
    from app.core.config import settings

    monkeypatch.setattr(settings, "otp_delivery", "disabled")
    engine = ConversationEngine(
        session_reference="SKIP-1",
        caller_number="+919000000321",
        llm=MockLLMProvider(),
    )
    engine.start()
    await engine.handle_turn("കറണ്ട് ഇല്ല, ഞാൻ കൊല്ലത്ത്, എന്റെ വീട്ടിൽ മാത്രം")
    assert engine._details_complete(), "details should be complete already"

    result = await engine.handle_turn("1150012345678")

    assert result["state"] == ConversationState.WAIT_FOR_CONFIRMATION.value, (
        "should go to the readback, not ask for details again"
    )
    # The readback must not contain a fresh "tell me the problem" request.
    assert "എന്താണ് പ്രശ്നം" not in result["reply"]


def test_history_trimmed_by_characters_not_just_count(tool_db):
    """One very long turn must not evict the context brief."""
    from app.conversation.engine import ConversationEngine

    engine = ConversationEngine(session_reference="TRIM-1", caller_number="+91")
    engine.start()
    engine.context.history.append({"role": "user", "content": "x" * 10_000})
    engine.context.history.append({"role": "user", "content": "short"})

    trimmed = engine._history_for_prompt()
    total = sum(len(m["content"]) for m in trimmed)
    assert total <= 3200, f"history was not trimmed: {total} chars"
    assert any("short" in m["content"] for m in trimmed)


@pytest.mark.asyncio
async def test_dribbled_details_advance_without_echoing(tool_db, monkeypatch):
    """A one-word answer must move the interview on, not be echoed back.

    Previously the details branch returned None and fell through to the model,
    which repeated the caller's word ("കൊല്ലം") instead of asking the next
    question.
    """
    from app.conversation.engine import ConversationEngine
    from app.conversation.state_machine import ConversationState
    from app.core.config import settings

    monkeypatch.setattr(settings, "otp_delivery", "disabled")
    engine = ConversationEngine(
        session_reference="DRIBBLE-1",
        caller_number="+919000000333",
        llm=MockLLMProvider(),
    )
    engine.start()
    await engine.handle_turn("കറണ്ട് ഇല്ല")
    await engine.handle_turn("1140022233344")   # verifies without OTP here
    reply = await engine.handle_turn("കൊല്ലം")

    assert engine.context.location == "കൊല്ലം"
    # Must not be a bare echo of the input.
    assert reply["reply"].strip() != "കൊല്ലം"
    assert "?" in reply["reply"] or "എന്ന്" in reply["reply"] or "അല്ലേ" in reply["reply"], (
        "the agent should ask the next question"
    )


@pytest.mark.asyncio
async def test_all_details_at_once_reaches_readback_in_one_turn(tool_db, monkeypatch):
    """Volunteering everything must not be punished with extra questions."""
    from app.conversation.engine import ConversationEngine
    from app.conversation.state_machine import ConversationState
    from app.core.config import settings

    monkeypatch.setattr(settings, "otp_delivery", "disabled")
    engine = ConversationEngine(
        session_reference="ATONCE-1",
        caller_number="+919000000444",
        llm=MockLLMProvider(),
    )
    engine.start()
    await engine.handle_turn(
        "ഇന്നലെ രാത്രി മുതൽ കറണ്ട് ഇല്ല, ഞാൻ തലശ്ശേരിയിൽ, എന്റെ വീട്ടിൽ മാത്രം"
    )
    result = await engine.handle_turn("1150012345678")

    assert result["state"] == ConversationState.WAIT_FOR_CONFIRMATION.value
    assert engine.context.location == "തലശ്ശേരി"
    assert engine.context.affects_multiple_households is False


# ---------------------------------------------------------------------------
# Safety override: a model that misclassifies a live wire must not be able to
# skip the emergency warning. Routing safety is enforced by the lexicon.
# ---------------------------------------------------------------------------


class _MislabellingLLM:
    """Says every utterance is a routine power failure."""

    name = "mislabelling"
    is_mock = False

    async def chat(self, messages, *, tools=None, temperature=0.3, max_tokens=400):
        from app.services.llm.provider import LLMResponse, ToolCall

        return LLMResponse(
            content="",
            provider="mislabelling",
            model="m",
            tool_calls=[ToolCall("classify_intent", {"intent": "power_failure"})],
        )


@pytest.mark.asyncio
async def test_emergency_warning_overrides_a_wrong_model(tool_db):
    """The safety script must be spoken even when the model gets it wrong."""
    from app.conversation.engine import ConversationEngine
    from app.conversation.state_machine import ConversationState

    engine = ConversationEngine(
        session_reference="SAFETY-1",
        caller_number="+919000000555",
        llm=_MislabellingLLM(),
    )
    engine.start()
    result = await engine.handle_turn("there is a line broken near my house")

    assert engine.context.intent.value == "fallen_wire", (
        "the lexicon must override the model for a downed line"
    )
    assert result["state"] == ConversationState.EMERGENCY_INFO.value
    lowered = result["reply"].lower()
    assert "away" in lowered or "അകറ്റി" in result["reply"], (
        "the caller must be told to stay away"
    )
    assert "1912" in result["reply"] or "emergency" in lowered


@pytest.mark.asyncio
async def test_safety_override_does_not_fire_on_routine_outage(tool_db):
    """A plain outage must not be escalated into the emergency script."""
    from app.conversation.engine import ConversationEngine

    engine = ConversationEngine(
        session_reference="SAFETY-2",
        caller_number="+919000000556",
        llm=_MislabellingLLM(),
    )
    engine.start()
    result = await engine.handle_turn("current poyi, light illa")

    assert engine.context.intent.value == "power_failure"
    assert "stay well away" not in result["reply"].lower()
