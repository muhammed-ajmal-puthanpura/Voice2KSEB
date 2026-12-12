# Architecture

## 1. Design goals

1. **Never fabricate.** A complaint reference, bill amount or "success" is only
   ever stated after a backend operation actually succeeded.
2. **One conversation brain, three transports.** Phone, browser and tests share
   the same engine, so behaviour cannot drift.
3. **The LLM proposes; the backend disposes.** The model interprets language;
   the deterministic state machine decides what may happen next.
4. **Swap-friendly boundaries.** Speech, LLM and telephony are behind
   interfaces with real implementations plus clearly-labelled mocks.

## 2. Component map

```
┌───────────────────────────────────────────────────────────────────────────┐
│                              CLIENT LAYER                                │
│  Phone (Twilio PSTN)      Browser simulator        REST / tests          │
└───────────┬───────────────────────┬────────────────────────┬──────────────┘
            │ TwiML + Media Streams │ WebSocket              │ JSON
            ▼                       ▼                        ▼
┌───────────────────────────────────────────────────────────────────────────┐
│                            FASTAPI (app/)                                │
│  api/routes: telephony · conversation · speech · complaints · dashboard  │
│              consumers · auth · health                                    │
└───────────┬───────────────────────────────────────────────────────────────┘
            │
            ▼
┌───────────────────────────────────────────────────────────────────────────┐
│                    VOICE ORCHESTRATION (agents/, services/)              │
│  Pipecat pipeline: transport.input → Silero VAD → Sarvam STT             │
│                    → KSEBConversationProcessor → Sarvam TTS → output     │
└───────────┬───────────────────────────────────────────────────────────────┘
            │  phrase-level turns
            ▼
┌───────────────────────────────────────────────────────────────────────────┐
│                   CONVERSATION ENGINE (conversation/)                    │
│  ┌────────────────────────┐   ┌──────────────────────────────────────┐   │
│  │ LLM provider interface │   │ ConversationContext (per call)       │   │
│  │ sarvam|openai|gemini|  │   │ history, intent, verified, pending   │   │
│  │ mock                   │   └──────────────────────────────────────┘   │
│  └────────────────────────┘   ┌──────────────────────────────────────┐   │
│           tool calls ────────►│ StateMachine (deterministic guards)  │   │
│                               └──────────────────────────────────────┘   │
└───────────┬───────────────────────────────────────────────────────────────┘
            │ authorised tool calls only
            ▼
┌───────────────────────────────────────────────────────────────────────────┐
│                        BUSINESS TOOLS (tools/)                           │
│  verify_consumer · send_otp · verify_otp · get_consumer_details          │
│  prepare_complaint · register_complaint · check_complaint_status         │
│  get_billing_information · get_power_outage_info                         │
│  create_service_request · escalate_complaint                             │
│  Each: validate → authorise → DB txn → audit → structured ToolResult     │
└───────────┬───────────────────────────────────────────────────────────────┘
            ▼
┌───────────────────────────────────────────────────────────────────────────┐
│                     PERSISTENCE (SQLAlchemy + Alembic)                   │
│  consumers · complaints · complaint_history · call_sessions              │
│  conversation_events · otp_verifications · admin_users · audit_events    │
└───────────────────────────────────────────────────────────────────────────┘
```

## 3. One call, step by step

```
1. Twilio POSTs to /api/v1/telephony/incoming
   → X-Twilio-Signature validated
   → responds with TwiML <Connect><Stream url="wss://…/stream">

2. Twilio opens the Media Streams socket
   → "connected" then "start" (streamSid, callSid)
   → app.agents.pipeline.run_twilio_call()

3. Pipecat pipeline assembled
   transport.input → SileroVAD → SarvamSTT → conversation → SarvamTTS → output
   TwilioFrameSerializer converts μ-law ↔ PCM at 8 kHz.

4. Caller speaks
   VAD closes the segment → Saaras transcribes → TranscriptionFrame

5. KSEBConversationProcessor.process_frame()
   → engine.handle_turn(text)
       a. language detection (ml / en / mixed)
       b. deterministic steps (OTP digits, confirmation, details)
       c. otherwise LLM with tool schemas
       d. tool execution through app.tools.service
       e. state transition validated by StateMachine
   → reply pushed as TextFrame into TTS

6. Sarvam Bulbul synthesises audio → output → caller hears the reply

7. Call ends (hang-up / EndFrame)
   → engine.end_call(): duration, outcome, language, latency persisted
```

## 4. The consent guarantee (most important design decision)

The brief requires that a complaint is never registered merely because an LLM
believed the customer agreed. Three independent layers enforce this:

| Layer | Mechanism | Failure mode it prevents |
|---|---|---|
| 1. Prompt | System prompt forbids registering without a clear yes | Model drifting |
| 2. Engine | `_is_clear_affirmative()` rejects hedges, negations and contradictions | "yes and no" being read as yes |
| 3. State machine | `may_register_complaint()` requires `WAIT_FOR_CONFIRMATION` + explicit confirmation + verified consumer + prepared payload | Any code path trying to skip the workflow |
| 4. Tool | `register_complaint(explicit_confirmation=False)` returns `CONFIRMATION_REQUIRED` | Direct tool invocation without consent |

Layer 4 means even a malicious or buggy caller of the tool cannot create a
complaint. The evaluation suite asserts **0 / 10** adversarial attempts succeed.

## 5. State machine

```
INITIAL
  └─► IDENTIFY_INTENT
        ├─► COLLECT_CONSUMER_NUMBER ─► VERIFY_CONSUMER ─► COLLECT_COMPLAINT_DETAILS
        │                                                    └─► PREPARE_COMPLAINT
        │                                                          └─► WAIT_FOR_CONFIRMATION
        │                                                                └─► REGISTER_COMPLAINT
        │                                                                      └─► CONFIRM_SUCCESS
        ├─► BILLING_ENQUIRY            (read-only)
        ├─► COMPLAINT_STATUS_ENQUIRY   (read-only)
        ├─► NEW_CONNECTION_INFO        (read-only)
        ├─► EMERGENCY_INFO             (safety guidance first)
        └─► END_CALL (terminal)
```

Transitions not listed in `ALLOWED_TRANSITIONS` raise `IllegalTransitionError`.
`REGISTER_COMPLAINT` is reachable **only** from `WAIT_FOR_CONFIRMATION`.

## 6. Per-call isolation

- `SessionRegistry` creates one `ConversationEngine` per call, keyed by an
  unguessable reference (`CALL-BR-…`, `CALL-TW-…`).
- The context object is never shared. Sessions are evicted after
  `CALL_MAX_DURATION_SECONDS + 300`.
- Nothing about a caller is written to a shared/global structure.

## 7. Provider abstraction

```
           ┌─────────────────────────────┐
           │   LLMProvider (abstract)    │
           └──────┬───────────┬──────────┘
                  │           │
     SarvamLLMProvider   OpenAIProvider   GeminiProvider   MockLLMProvider
     (105B /v1)          (/chat/completions) (/generateContent)  (keyword router)

           ┌──────────────────────┐      ┌──────────────────────┐
           │ SpeechToTextProvider │      │ TextToSpeechProvider │
           └──────┬───────────────┘      └──────┬───────────────┘
        SarvamSpeechToText (Saaras v4)   SarvamTextToSpeech (Bulbul v3/v4-flash)
        MockSpeechToText                 MockTextToSpeech

           ┌────────────────────┐
           │ TelephonyProvider  │  TwilioProvider (adaptable to other providers)
           └────────────────────┘
```

Factories (`build_stt_provider`, `build_tts_provider`, `build_llm_provider`)
select the real implementation when credentials exist and the **labelled mock**
otherwise. Mocks are surfaced in `/health`, API responses, the Live Call page
and call records.

## 8. Latency instrumentation

Measured per stage, never assumed:

| Stage | Where measured |
|---|---|
| STT | around the provider call in the WebSocket loop |
| Engine | `handle_turn()` wall time |
| Tool/backend | each `_execute_tool()` call |
| TTS | around `synthesize()` |
| Total | per reply, plus `X-Process-Time-Ms` header on HTTP |

`GET /api/v1/dashboard/latency` aggregates n / p50 / p95 / max per stage from
real calls.

## 9. Security model

- Admin JWT (HS256) with expiry; password hashing via bcrypt.
- Internal tool endpoints require `X-Internal-Key`.
- Twilio webhooks validated with the official `RequestValidator`.
- Rate limiting on browser-facing endpoints (in-process token bucket).
- Structured audit trail for OTP, verification, registration and admin actions.
- Log redaction of phone/consumer numbers.
- No secrets in frontend code: the browser only calls same-origin
  `/api/backend/*`, rewritten server-side.
- SQL injection prevented by SQLAlchemy parameter binding throughout.
