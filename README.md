# Voice2KSEB — AI-Powered Bilingual KSEB Customer-Service Voice Agent

A production-oriented, modular voice agent that handles KSEB electricity
customer-service calls in **Malayalam, English and Malayalam-English code-mixed
speech** over ordinary telephone calls, with a Next.js administration console.

> **Demo project.** Not affiliated with, endorsed by, or connected to KSEB. All
> consumer records are fictional. No real consumer data is used. Every mock
> integration is explicitly labelled as such — see [Honest status](#honest-status).

> **Just want to run it?** [docs/run-on-ubuntu.md](docs/run-on-ubuntu.md) (Ubuntu/Linux) or [docs/run-on-your-machine.md](docs/run-on-your-machine.md) (Windows/macOS).
>
> **Ubuntu 22.04 note:** your system Python is 3.10, which is too old. See step 1 of the Ubuntu guide before running `pip install`.
> **Note:** the code lives on branch `arena/075edb09-voice2kseb`; `main` currently holds only a README. Clone with `git clone -b arena/075edb09-voice2kseb <url>`.

---

## Table of contents

1. [What works today](#what-works-today)
2. [Architecture](#architecture)
3. [Quick start (5 minutes, no API keys)](#quick-start)
4. [Enabling real Sarvam speech](#enabling-real-sarvam-speech)
5. [Enabling real phone calls (Twilio)](#enabling-real-phone-calls-twilio)
6. [Docker deployment](#docker-deployment)
7. [Project layout](#project-layout)
8. [Testing](#testing)
9. [Honest status](#honest-status)
10. [Documentation index](#documentation-index)

---

## What works today

| Capability | Status |
|---|---|
| Deterministic conversation state machine with consent guard | ✅ Working |
| Complaint registration (power failure, transformer, wire, sparking, pole, low voltage) | ✅ Working |
| OTP consumer verification (dev console + production SMS modes) | ✅ Working |
| Complaint status tracking, billing enquiry, new-connection info | ✅ Working |
| Admin dashboard: charts, complaint management, history, filters | ✅ Working |
| Live call simulator in the browser (mic → STT → agent → TTS) | ✅ Working |
| Twilio Media Streams + Pipecat pipeline | ✅ Implemented (needs Twilio + Sarvam keys) |
| Sarvam Saaras v4 STT / Bulbul v3 TTS / Sarvam-105B LLM | ✅ Implemented (needs `SARVAM_API_KEY`) |
| Pluggable LLM (Sarvam / **Groq** / OpenAI / Gemini / Ollama) | ✅ Working — [docs/use-groq.md](docs/use-groq.md) |
| Colloquial / slang understanding ("line broken", "current poyi") | ✅ Working — [docs/understanding-slang.md](docs/understanding-slang.md) |
| 200-utterance evaluation suite + report | ✅ Working |
| 77 automated tests | ✅ Passing |

## Architecture

```
CUSTOMER PHONE CALL
        │
        ▼
   Twilio Programmable Voice ──► /api/v1/telephony/incoming (TwiML, signature-validated)
        │
        ▼  Media Streams (8 kHz μ-law, bidirectional WebSocket)
   FastAPI + Pipecat pipeline
        │
        ├─► Silero VAD + audio buffering
        ├─► Sarvam Saaras v4  (STT, auto language detect)
        ├─► Conversation engine  ──► deterministic state machine (consent guard)
        │        │
        │        ├─► Sarvam-105B conversations (tool calling)
        │        └─► KSEB business tools ──► PostgreSQL
        ├─► Sarvam Bulbul v3  (TTS)
        ▼
CUSTOMER HEARS SPOKEN RESPONSE
```

The **same conversation engine** serves three transports, so the workflow,
consent guard and audit trail are identical everywhere:

1. the Twilio phone pipeline (Pipecat),
2. the browser live-call simulator (WebSocket),
3. the REST/text API used by tests.

## Quick start

**Prerequisites:** Python **3.11 or newer** (hard requirement — `pipecat-ai` declares `Requires-Python >=3.11` and `onnxruntime>=1.24.3` has no 3.10 wheels, so Ubuntu 22.04 users need the deadsnakes PPA) and Node **20+**.

> On Ubuntu? Use [docs/run-on-ubuntu.md](docs/run-on-ubuntu.md) instead — it covers the PPA, NodeSource, and which `apt` packages you do *not* need.

### 1. Clone and configure

```bash
git clone https://github.com/muhammed-ajmal-puthanpura/Voice2KSEB.git
cd Voice2KSEB
cp .env.example .env        # defaults work with no keys
```

### 2. Backend

```bash
cd backend
python3 -m venv .venv          # Ubuntu 22.04: use python3.11 -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate
pip install -r requirements.txt

python -m app.cli.seed --reset     # create tables + fictional demo data
uvicorn app.main:app --reload --port 8000
```

Backend is now at <http://127.0.0.1:8000> · API docs at <http://127.0.0.1:8000/docs>

### 3. Frontend (second terminal)

```bash
cd frontend
npm install
npm run dev
```

Dashboard: <http://localhost:3000> · login `admin@kseb.local` / `admin123`

### 4. Try a full conversation from the terminal

```bash
# third terminal, repo root
.venv/bin/python scripts/test_call.py --scripted   # or without --scripted to chat
```

Or use the dashboard's **Live Call Test** page: it streams real microphone audio
to the agent and plays replies back.

## Enabling real Sarvam speech

Without a key the agent runs in **mock mode**: STT returns a scripted
transcript and TTS returns a short test tone (never fake speech). To enable the
real bilingual pipeline:

1. Get an API key from <https://dashboard.sarvam.ai>.
2. Set it in `.env`:
   ```env
   SARVAM_API_KEY=sk_your_real_key
   SARVAM_STT_MODEL=saaras:v4
   SARVAM_TTS_MODEL=bulbul:v3          # or bulbul:v4-flash for lower latency
   ```
3. Restart the backend. `GET /health` now reports `"sarvam_stt": "live"`.

Verify without placing a call:

```bash
curl -X POST http://127.0.0.1:8000/api/v1/speech/tts \
  -H 'X-Internal-Key: local-dev-internal-key' \
  -H 'Content-Type: application/json' \
  -d '{"text":"നമസ്കാരം, കെ.എസ്.ഇ.ബി","language":"ml"}'
```

## Enabling real phone calls (Twilio)

1. Create a Twilio account and buy an Indian-capable number.
2. Expose your local backend over HTTPS, e.g. `ngrok http 8000`.
3. In `.env`:
   ```env
   TWILIO_ACCOUNT_SID=ACxxxxxxxx
   TWILIO_AUTH_TOKEN=xxxxxxxx
   TWILIO_PHONE_NUMBER=+91xxxxxxxxxx
   PUBLIC_BASE_URL=https://your-ngrok-domain.ngrok-free.app
   TWILIO_VALIDATE_SIGNATURE=true
   ```
4. In the Twilio console set the number's **Voice webhook** to:
   `https://your-domain/api/v1/telephony/incoming` (HTTP POST)
5. Call the number. Twilio streams audio to `/api/v1/telephony/stream`, where
   the Pipecat pipeline runs.

> Twilio does not provide Indian local numbers to all accounts; check
> availability for your account/region.

## Docker deployment

```bash
cp .env.example .env          # set SECRET_KEY, POSTGRES_PASSWORD, API keys
cd infrastructure
docker compose up --build
```

| Service | URL |
|---|---|
| Dashboard | <http://localhost:8080> |
| API docs | <http://localhost:8080/docs> |
| Health | <http://localhost:8080/health> |

See [docs/deployment.md](docs/deployment.md) for HTTPS, backups, monitoring and
rollback.

## Project layout

```
Voice2KSEB/
├── backend/
│   ├── app/
│   │   ├── api/routes/       health, auth, consumers, complaints, calls, dashboard,
│   │   │                     conversation, speech
│   │   ├── agents/           Pipecat Twilio pipeline
│   │   ├── conversation/     state machine, engine, prompts, session registry
│   │   ├── services/         speech (Sarvam + mock), llm (Sarvam/OpenAI/Gemini/mock),
│   │   │                     telephony (Twilio), latency
│   │   ├── tools/            business tools + JSON schemas
│   │   ├── models/           SQLAlchemy models
│   │   ├── schemas/          Pydantic schemas
│   │   ├── database/         session, base, seed
│   │   ├── core/             config, security, logging, audit
│   │   └── cli/              seed, evaluate
│   ├── migrations/           Alembic
│   └── tests/                77 tests
├── frontend/                 Next.js 15 admin console
├── infrastructure/           docker-compose + nginx
├── data/eval_dataset.jsonl   200-utterance evaluation set
├── scripts/                  build_eval_dataset.py, test_call.py
├── docs/                     architecture, api, schema, deployment, testing,
│                             evaluation-report, known-limitations, run-guide
└── .env.example
```

## Testing

```bash
cd backend
source .venv/bin/activate
pytest -q                      # 77 tests
python -m app.cli.evaluate     # regenerate docs/evaluation-report.md
```

Current results (see [docs/evaluation-report.md](docs/evaluation-report.md)):

| Metric | Result |
|---|---|
| Language detection accuracy | 97.5% |
| Consumer-number recognition | 100% (0 phone-number false positives) |
| Complaint-reference parsing | 100% |
| Intent classification (mock router) | 70.5% |
| **Unauthorised complaint registrations** | **0 / 10** |
| End-to-end registration success | 100% |
| Word Error Rate | ⛔ not measured — needs real audio |

## Honest status

This project follows a strict "no fabricated success" rule.

| Area | Reality |
|---|---|
| Sarvam STT/TTS/LLM | Real SDK/HTTP integration. Runs in **labelled mock mode** without `SARVAM_API_KEY`. |
| Twilio telephony | Real webhook + Media Streams implementation with signature validation. **Untested against a live Twilio account** (no credentials available during development). |
| Billing data | **Demo dataset only.** No KSEB billing-system integration exists. The agent never invents bill amounts. |
| Outage data | No authorised outage feed. `get_power_outage_info` honestly returns `available: false`. |
| OTP delivery | `dev_console` mode speaks a **DEMO** code. Production `sms` mode needs an SMS gateway, which is not included. |
| Word Error Rate | Not measured. Requires consented recordings through Saaras v4. |
| Human call testing | Not performed. Automated scenario tests only. |

See [docs/known-limitations.md](docs/known-limitations.md) for the full list and
how to close each gap.

## Documentation index

| Document | Contents |
|---|---|
| [docs/run-on-your-machine.md](docs/run-on-your-machine.md) | **Start here — exact Windows/macOS/Linux steps to run it locally** |
| [docs/run-guide.md](docs/run-guide.md) | Full local run guide + git pull/branch instructions |
| [docs/use-groq.md](docs/use-groq.md) | **Use Groq as the LLM — pull + setup, step by step** |
| [docs/understanding-slang.md](docs/understanding-slang.md) | How the agent understands slang, and whether you need a bigger model |
| [docs/connect-a-real-llm.md](docs/connect-a-real-llm.md) | Connect any real LLM and make it sound human |
| [docs/architecture.md](docs/architecture.md) | Components, data flow, design decisions, diagrams |
| [docs/api-documentation.md](docs/api-documentation.md) | Every endpoint with examples |
| [docs/database-schema.md](docs/database-schema.md) | Tables, relationships, indexes, retention |
| [docs/deployment.md](docs/deployment.md) | Docker, HTTPS, backups, rollback, monitoring |
| [docs/testing.md](docs/testing.md) | Test strategy and how to run each suite |
| [docs/evaluation-report.md](docs/evaluation-report.md) | Generated evaluation results |
| [docs/known-limitations.md](docs/known-limitations.md) | Known gaps and future work |

## Safety and privacy design

- A complaint is registered **only** after an explicit, unambiguous "yes" from
  the caller. `"yes and no"`, `"maybe"` and `"ചിലപ്പോൾ"` are all rejected.
- Consumer data is not revealed before verification.
- Phone numbers are never reused as consumer numbers.
- OTPs are stored as PBKDF2 hashes, never plaintext.
- Call transcripts are **not** persisted — only sanitised events and metadata.
- All security-relevant actions are written to an append-only audit trail.
- Twilio webhooks are signature-validated.

## Licence

MIT for the code in this repository. "KSEB" is referenced only as the subject of
a demonstration and implies no affiliation.
