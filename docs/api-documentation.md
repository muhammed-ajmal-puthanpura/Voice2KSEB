# API Documentation

Base URL (local): `http://127.0.0.1:8000`
Interactive docs: `/docs` (Swagger) · `/redoc`

All versioned endpoints live under `/api/v1`.

## Authentication

| Endpoint type | Header |
|---|---|
| Admin (dashboard) | `Authorization: Bearer <JWT>` |
| Internal tools | `X-Internal-Key: <INTERNAL_API_KEY>` |
| Twilio webhooks | `X-Twilio-Signature` (validated automatically) |
| Conversation / speech | none (call reference acts as the capability token) |

---

## Health

### `GET /health`
No auth. Reports database and integration modes.

```json
{
  "status": "ok",
  "app": "Voice2KSEB",
  "version": "8.0.0",
  "environment": "development",
  "database": "ok",
  "integrations": {
    "sarvam_stt": "mock",
    "sarvam_tts": "mock",
    "llm": "mock",
    "telephony": "mock"
  }
}
```

`live` means real credentials are configured; `mock` is always explicit.

### `GET /api/v1/integration-status`
Same information in a flat shape for the dashboard status page.

---

## Authentication (admin)

### `POST /api/v1/auth/login`

```json
{ "email": "admin@kseb.local", "password": "admin123" }
```

```json
{
  "access_token": "eyJhbGciOi…",
  "token_type": "bearer",
  "expires_in": 28800,
  "admin": { "id": 1, "email": "admin@kseb.local", "full_name": "KSEB Demo Administrator", "role": "admin" }
}
```

| Status | Meaning |
|---|---|
| 200 | Success |
| 401 | Invalid credentials (audited) |

### `GET /api/v1/auth/me`
Returns the current admin. Requires `Authorization`.

---

## Consumers

All require `X-Internal-Key`.

### `GET /api/v1/consumers/{consumer_number}/verify`

```json
{
  "success": true,
  "code": "OK",
  "message": "",
  "data": {
    "consumer_id": 5,
    "consumer_number_masked": "*********2345",
    "section_office": "Thalassery",
    "subdivision": "Tellicherry",
    "requires_otp": true
  }
}
```

Never returns name, address or billing data before verification.

### `GET /api/v1/consumers/public/{consumer_number}`
Masked view (`consumer_number_masked`, `name_masked`, office, type, status).

---

## Conversations

### `POST /api/v1/conversation/calls`
Creates an isolated call session and returns the greeting.

```json
{ "caller_number": "+919876543210", "channel": "browser" }
```

```json
{
  "call_reference": "CALL-BR-3CAF85C13ED7",
  "greeting": "നമസ്കാരം, കെ.എസ്.ഇ.ബി കസ്റ്റമർ കെയറിലേക്ക് സ്വാഗതം…",
  "language": "ml",
  "websocket_url": "/api/v1/conversation/ws/CALL-BR-3CAF85C13ED7"
}
```

### `POST /api/v1/conversation/chat`
One text turn. Used by tests and the typed simulator.

```json
{ "message": "എന്റെ വീട്ടിൽ കറണ്ട് ഇല്ല", "session_reference": "CALL-BR-…" }
```

```json
{
  "reply": "ശരി, ഞാൻ സഹായിക്കാം. വെരിഫിക്കേഷനായി കൺസ്യൂമർ നമ്പർ പറയാമോ?",
  "state": "collect_consumer_number",
  "language": "ml",
  "session_reference": "CALL-BR-…",
  "tool_calls": [{ "tool": "classify_intent", "success": true, "code": "OK" }],
  "latency_ms": { "total": 4.6, "round_trip": 4.8 }
}
```

| Status | Meaning |
|---|---|
| 404 | Session expired — start a new call |

### `GET /api/v1/conversation/calls/{reference}`
Engine snapshot: state, intent, language, verification flag, masked consumer
number, complaint reference, turn count, LLM mode.

### `POST /api/v1/conversation/calls/{reference}/end`
Finalises the call (duration, outcome) and removes the session.

### `GET /api/v1/conversation/calls/{reference}/transcript?include_text=false`
In-memory transcript. Text is redacted by default.

### `WS /api/v1/conversation/ws/{reference}`
Bidirectional voice loop.

**Client → server**

```json
{ "type": "audio", "audio_base64": "…", "mime": "audio/webm" }
{ "type": "text",  "text": "എന്റെ വീട്ടിൽ കറണ്ട് ഇല്ല" }
{ "type": "end" }
```

**Server → client**

```json
{ "type": "ready", "call_reference": "CALL-BR-…", "state": "identify_intent",
  "providers": { "stt": "sarvam-saaras-v4", "tts": "sarvam-bulbul", "llm": "live" } }

{ "type": "transcript", "text": "…", "language": "ml", "provider": "sarvam-saaras-v4", "latency_ms": 412.3 }

{ "type": "reply", "text": "…", "state": "collect_consumer_number",
  "audio_base64": "UklGR…", "mime": "audio/wav", "provider": "sarvam-bulbul",
  "latency_ms": { "stt": 412.3, "engine": 88.1, "tts": 240.7 } }

{ "type": "error", "detail": "No speech recognised" }
{ "type": "ended", "state": "end_call" }
```

Close code `4004` means the call reference is unknown or expired.

---

## Speech diagnostics

Require `X-Internal-Key`.

### `POST /api/v1/speech/tts`

```json
{ "text": "നമസ്കാരം", "language": "ml" }
```

```json
{ "audio_base64": "UklGR…", "mime_type": "audio/wav", "provider": "sarvam-bulbul", "language": "ml" }
```

`provider` includes `(MOCK)` when running without a Sarvam key.

### `POST /api/v1/speech/stt`

```json
{ "audio_base64": "…", "language_hint": "ml-IN" }
```

```json
{ "transcript": "എന്റെ വീട്ടിൽ കറണ്ട് ഇല്ല", "language": "ml", "provider": "sarvam-saaras-v4" }
```

---

## Telephony (Twilio)

### `GET|POST /api/v1/telephony/incoming`
Twilio voice webhook. Validates `X-Twilio-Signature` when Twilio is configured.

| Condition | Response |
|---|---|
| Valid (Sarvam configured) | `200` TwiML `<Connect><Stream …>` |
| Invalid signature | `403` TwiML `<Reject/>` |
| Twilio unconfigured | `200` TwiML staying the demo line is unavailable |

Example TwiML:

```xml
<?xml version="1.0" encoding="UTF-8"?>
<Response><Connect>
  <Stream url="wss://example.com/api/v1/telephony/stream">
    <Parameter name="call_reference" value="CALL-TW-ABC123"/>
  </Stream>
</Connect></Response>
```

### `WS /api/v1/telephony/stream`
Twilio Media Streams socket (8 kHz μ-law). Handled by the Pipecat pipeline.

### `POST /api/v1/telephony/status`
Status callback; logs `CallSid`, `CallStatus`, `CallDuration`.

---

## Complaints (admin)

### `GET /api/v1/complaints`
Query parameters: `page`, `page_size` (≤100), `status`, `category`, `priority`,
`search`, `date_from`, `date_to`.

```json
{
  "items": [{
    "id": 12,
    "complaint_reference": "KSEB-261212-837866",
    "complaint_category": "power_failure",
    "complaint_description": "Thalassery, all houses affected.",
    "location": "തലശ്ശേരി",
    "affects_multiple_households": true,
    "priority": "high",
    "status": "new",
    "section_office": "Thalassery",
    "created_at": "2026-12-12T13:11:40Z",
    "consumer_number": "1180077712345",
    "consumer_name": "Muhammed Ashraf"
  }],
  "total": 1, "page": 1, "page_size": 20
}
```

### `GET /api/v1/complaints/{reference}`
Single complaint, including consumer details.

### `GET /api/v1/complaints/{reference}/history`
Ordered status transitions with remarks and timestamps.

### `PATCH /api/v1/complaints/{reference}/status`

```json
{ "status": "resolved", "remarks": "Lineman restored supply at 14:20." }
```

Writes a `complaint_history` row, sets `resolved_at` when resolving, and records
an audit event. Returns the updated complaint.

| Status | Meaning |
|---|---|
| 404 | Unknown reference |

---

## Dashboard

### `GET /api/v1/dashboard/stats?days=14`

```json
{
  "total_complaints": 12,
  "pending_complaints": 8,
  "resolved_complaints": 4,
  "active_calls": 1,
  "avg_call_duration_seconds": 96.4,
  "complaints_by_category": { "power_failure": 7, "meter": 2, "low_voltage": 3 },
  "daily_trend": [{ "date": "2026-12-12", "count": 5 }],
  "resolution_trend": [{ "date": "2026-12-12", "count": 2 }],
  "calls_last_7_days": 23,
  "complaint_success_rate": 82.6
}
```

Sessions without an end event older than 15 minutes are marked `abandoned`
before the metrics are computed, so "active calls" stays accurate.

### `GET /api/v1/dashboard/calls?limit=50`
Recent call sessions: reference, caller, channel, language, duration, status,
outcome, timestamps.

### `GET /api/v1/dashboard/latency`
Measured stage latency:

```json
{
  "samples": 41,
  "stages": {
    "stt":     { "n": 20, "p50_ms": 402.1, "p95_ms": 811.3, "max_ms": 1203.0 },
    "engine":  { "n": 20, "p50_ms": 88.0,  "p95_ms": 310.2, "max_ms": 402.8 },
    "tts":     { "n": 20, "p50_ms": 241.0, "p95_ms": 500.7, "max_ms": 610.2 }
  }
}
```

---

## Error format

```json
{ "detail": "Human-readable message" }
```

Internal exception text is never returned. Status codes used: `400`, `401`,
`403`, `404`, `422`, `429` (rate limit), `500`, `502` (provider failure).

---

## Tool result envelope

Every backend tool returns the same shape:

```json
{
  "success": true,
  "code": "OK",
  "message": "",
  "data": { }
}
```

Failure codes include `INVALID_CONSUMER_NUMBER`, `CONSUMER_NOT_FOUND`,
`ACCOUNT_INACTIVE`, `NOT_VERIFIED`, `CONFIRMATION_REQUIRED`,
`DUPLICATE_COMPLAINT`, `REFERENCE_NOT_FOUND`, `IDENTITY_MISMATCH`,
`OTP_INCORRECT`, `OTP_EXPIRED`, `OTP_LOCKED`, `INVALID_CATEGORY`,
`MISSING_LOCATION`, `MISSING_DESCRIPTION`, `TOOL_ERROR`.
