# Known Limitations and Future Work

This document is deliberately blunt. The project brief requires that failed or
unavailable integrations are never presented as successful.

## 1. Integrations that require credentials

| Integration | Current behaviour without credentials | What it needs |
|---|---|---|
| Sarvam Saaras v4 (STT) | `MockSpeechToText` returns a **fixed scripted transcript**, flagged `(MOCK)` everywhere | `SARVAM_API_KEY` |
| Sarvam Bulbul v3 / v4-flash (TTS) | `MockTextToSpeech` returns a **short test tone**, not speech, flagged `(MOCK)` | `SARVAM_API_KEY` |
| Sarvam-105B conversations | `MockLLMProvider` performs bilingual keyword routing | `SARVAM_API_KEY` + `LLM_PROVIDER=sarvam` |
| Twilio Programmable Voice | Browser simulator only; webhook answers with a "demo line unavailable" TwiML message | Twilio SID/token/number + public HTTPS URL |

None of these mocks ever returns a fabricated *result* — a mock STT does not
invent a consumer number, and a mock TTS does not pretend to speak.

## 2. Not integrated at all (by design, pending authorisation)

| Feature | Reality | Why |
|---|---|---|
| KSEB billing system | Demo table columns only | No authorised API. The agent refuses to state an amount when `available: false`. |
| Outage feed | `get_power_outage_info` returns `available: false` | No authorised data source |
| SMS OTP gateway | `OTP_DELIVERY=sms` reports `sms-gateway-unconfigured` | No gateway account; production needs an Indian SMS provider |
| Consumer master data | 6 fictional records | Real data requires written authorisation |
| Escalation to a real crew | Writes a status + audit row | No field-force integration |

## 3. Measurements not yet taken

| Metric | Status | How to obtain it |
|---|---|---|
| Word Error Rate (Malayalam) | **Not measured** | Record consented audio; POST to `/api/v1/speech/stt`; compare with `jiwer` |
| WER (English) | **Not measured** | Same |
| WER (code-mixed) | **Not measured** | Same, labelled `mixed` |
| Real end-to-end phone latency | **Partial** | Mock mode has no real STT/TTS time; instrument with a live key |
| Background-noise robustness | **Not measured** | Needs real noisy recordings |
| Human conversation completion rate | **Not measured** | Needs consented human callers |
| Malabar dialect accuracy | **Only keyword-level** | Needs dialect speakers |

The evaluation report states this explicitly rather than inventing figures.

## 4. Functional gaps

- **No payment integration** (bill payment is out of scope; only enquiries).
- **No IVR DTMF** — consumer numbers must be spoken, not keyed.
- **No call recording or transcription storage.** This is a privacy decision,
  but it means disputes cannot be reviewed from audio.
- **No outbound calling** (e.g. proactive outage notifications).
- **No multi-language beyond Malayalam/English** despite the provider supporting
  more; the prompt and prompts module are tuned for these two.
- **Session registry is in-process.** A restart drops active calls, and the app
  cannot run more than one backend replica without moving the registry to Redis.
- **Rate limiter is in-process** for the same reason.
- **No admin user-management UI.** Admins are seeded; create more via SQL or a
  small script.
- **No automated browser tests.** Playwright could not download browsers in the
  development sandbox; the UI was verified by rendering pages and by API calls.
- **Docker images were not built or run** during development (no Docker daemon
  available). The Dockerfiles and compose file are written against documented
  images and validated structurally, but treat the first `docker compose up` as
  a real test.

## 5. Security hardening still to do

- Move the rate limiter to Redis before horizontal scaling.
- Add CSRF protection if the dashboard ever uses cookie auth (currently
  `localStorage` bearer tokens — acceptable for this demo, not ideal).
- Add per-IP and per-consumer-number limits on OTP requests (currently per
  attempt counters only).
- Rotate `SECRET_KEY` procedure is undocumented; a rotation plan is needed.
- Add structured alerting on repeated signature-validation failures.
- Penetration test the Twilio webhook and the WebSocket upgrade paths.

## 6. Compliance gaps for real deployment

A public utility deployment would additionally require:

- Written authorisation from KSEB to use its name, data and branding.
- A documented DPDP-Act-aligned consent capture and privacy notice (the agent
  currently does not play a recording/privacy announcement before speaking).
- Data-processing agreements with Sarvam and Twilio.
- Grievance-officer contact and escalation SLAs.
- Accessibility review (hearing/speech impairments).
- Language-quality sign-off by native Malayalam reviewers, including Malabar
  speakers.

## 7. Prioritised next steps

1. **Get Sarvam + Twilio credentials and run a real end-to-end call**, measuring
   real STT/TTS latency and recording a genuine WER.
2. **Replace the demo billing columns with an authorised API client**, keeping
   the `available: false` fallback.
3. **Add an SMS gateway** (e.g. an Indian provider) for `OTP_DELIVERY=sms`, then
   switch production default from `dev_console`.
4. **Move the session registry and rate limiter to Redis** to allow replicas.
5. **Add Playwright UI tests** once browser binaries are available.
6. **Add a privacy/consent announcement** at the start of every call.
7. **Build and run the Docker stack** on a machine with a Docker daemon.

## 8. Configuration the operator must review

| Setting | Default | Why review it |
|---|---|---|
| `SECRET_KEY` | dev placeholder | Must be random in production |
| `INTERNAL_API_KEY` | dev placeholder | Must be random |
| `OTP_DELIVERY` | `dev_console` | Must be `sms` in production |
| `OTP_DEBUG_LOG` | `true` | Must be `false` in production |
| `TWILIO_VALIDATE_SIGNATURE` | `true` | Never disable in production |
| `ADMIN_SEED_PASSWORD` | `admin123` | Change immediately |
| `CORS_ORIGINS` | localhost | Restrict to the real dashboard origin |
