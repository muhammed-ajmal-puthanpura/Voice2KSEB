"""Real-time Pipecat voice pipeline for telephone calls.

Architecture (verified against Pipecat 1.18):

    transport.input()  → STT (Sarvam Saaras v4) → KSEBConversationProcessor
        → TTS (Sarvam Bulbul v3) → transport.output()

The ``KSEBConversationProcessor`` is the bridge between Pipecat and our
deterministic :class:`ConversationEngine`. It receives a final
``TranscriptionFrame``, runs one engine turn (which may call business tools),
then pushes the agent's reply into the TTS stage as a ``TextFrame``.

This keeps the workflow state machine, confirmation guard and audit trail
identical to the browser simulator and the test suite — one code path, three
transports.
"""

from __future__ import annotations

from typing import Any

from pipecat.audio.vad.silero import SileroVADAnalyzer
from pipecat.frames.frames import (
    EndFrame,
    Frame,
    LLMFullResponseEndFrame,
    LLMFullResponseStartFrame,
    TextFrame,
    TranscriptionFrame,
)
from pipecat.pipeline.pipeline import Pipeline
from pipecat.pipeline.runner import PipelineRunner
from pipecat.pipeline.task import PipelineParams, PipelineTask
from pipecat.processors.aggregators.llm_context import LLMContext
from pipecat.processors.aggregators.llm_response_universal import LLMContextAggregatorPair
from pipecat.processors.frame_processor import FrameDirection, FrameProcessor
from pipecat.serializers.twilio import TwilioFrameSerializer
from pipecat.services.sarvam.stt import SarvamSTTService
from pipecat.services.sarvam.tts import SarvamTTSService
from pipecat.transports.websocket.fastapi import (
    FastAPIWebsocketParams,
    FastAPIWebsocketTransport,
)

from app.conversation.engine import ConversationEngine
from app.core.config import settings
from app.core.logging import get_logger

logger = get_logger(__name__)


class KSEBConversationProcessor(FrameProcessor):
    """Bridges final transcripts to the deterministic conversation engine."""

    def __init__(self, engine: ConversationEngine, **kwargs: Any) -> None:
        super().__init__(**kwargs)
        self.engine = engine

    async def process_frame(self, frame: Frame, direction: FrameDirection) -> None:
        await super().process_frame(frame, direction)

        if isinstance(frame, TranscriptionFrame):
            text = (frame.text or "").strip()
            if not text:
                return
            logger.debug("Caller said: %s", text)
            try:
                result = await self.engine.handle_turn(text)
            except Exception:
                logger.exception("Conversation engine failed")
                await self.push_frame(
                    TextFrame("ക്ഷമിക്കണം, ഒരു പ്രശ്നം ഉണ്ടായി. വീണ്ടും പറയാമോ?"),
                    FrameDirection.DOWNSTREAM,
                )
                return

            await self.push_frame(LLMFullResponseStartFrame(), FrameDirection.DOWNSTREAM)
            await self.push_frame(TextFrame(result["reply"]), FrameDirection.DOWNSTREAM)
            await self.push_frame(LLMFullResponseEndFrame(), FrameDirection.DOWNSTREAM)

            if result["state"] == "end_call":
                await self.push_frame(EndFrame(), FrameDirection.DOWNSTREAM)
            return

        # Everything else passes through untouched.
        await self.push_frame(frame, direction)


async def run_twilio_call(
    *,
    websocket,
    stream_sid: str,
    call_sid: str,
    caller_number: str,
    call_reference: str,
) -> None:
    """Run one Twilio media-stream call through the Pipecat pipeline."""
    engine = ConversationEngine(
        session_reference=call_reference,
        caller_number=caller_number,
        channel="twilio",
    )
    engine.start(language="ml")

    serializer = TwilioFrameSerializer(
        stream_sid=stream_sid,
        call_sid=call_sid,
        account_sid=settings.twilio_account_sid or None,
        auth_token=settings.twilio_auth_token or None,
        params=TwilioFrameSerializer.InputParams(auto_hang_up=True),
    )

    transport = FastAPIWebsocketTransport(
        websocket=websocket,
        params=FastAPIWebsocketParams(
            audio_in_enabled=True,
            audio_out_enabled=True,
            vad_analyzer=SileroVADAnalyzer(),
            serializer=serializer,
            # Twilio Media Streams carry 8 kHz audio.
            audio_in_sample_rate=8000,
            audio_out_sample_rate=8000,
        ),
    )

    stt = SarvamSTTService(
        api_key=settings.sarvam_api_key,
        model=settings.sarvam_stt_model,
    )
    tts = SarvamTTSService(
        api_key=settings.sarvam_api_key,
        model=settings.sarvam_tts_model,
        voice_id=settings.sarvam_tts_speaker_ml,
        sample_rate=8000,
    )

    # A minimal LLM context is required by the universal aggregators; the real
    # conversational reasoning lives in KSEBConversationProcessor.
    context = LLMContext()
    aggregators = LLMContextAggregatorPair(context)

    conversation = KSEBConversationProcessor(engine)

    pipeline = Pipeline(
        [
            transport.input(),
            stt,
            conversation,
            tts,
            transport.output(),
        ]
    )

    task = PipelineTask(
        pipeline,
        params=PipelineParams(
            audio_in_sample_rate=8000,
            audio_out_sample_rate=8000,
            enable_metrics=True,
            enable_usage_metrics=True,
        ),
    )

    # Speak the greeting as soon as the transport is ready.
    @transport.event_handler("on_client_connected")
    async def _on_connected(transport, client):  # noqa: ANN001
        greeting = engine.context.history[-1]["content"] if engine.context.history else ""
        if greeting:
            await task.queue_frames(
                [
                    LLMFullResponseStartFrame(),
                    TextFrame(greeting),
                    LLMFullResponseEndFrame(),
                ]
            )

    @transport.event_handler("on_client_disconnected")
    async def _on_disconnected(transport, client):  # noqa: ANN001
        engine.end_call(outcome="caller_hung_up")
        await task.cancel()

    runner = PipelineRunner(handle_sigint=False)
    try:
        await runner.run(task)
    finally:
        engine.end_call(outcome="pipeline_finished")
        logger.info("Twilio call %s finished", call_reference)
        # `aggregators` intentionally unused beyond instantiation; kept for
        # parity if an LLM-based aggregator is added later.
        del aggregators
