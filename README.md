# Voice2KSEB — Malayalam Voice Complaint Intake & Verification

A full voice-based complaint **classification, validation and caller-confirmation system** for Kerala electricity consumers — built for **Malayalam**, **Manglish** (Malayalam spoken/typed in Latin script) and **English**, including code-mixed speech.

> **What “zero error” means here — honestly:**
> No microphone, speech recognizer or language model can truthfully guarantee **0% raw mistakes** in every accent, noise level or household.
> What Voice2KSEB *enforces* (in the UI **and** in server code) is **zero unverified / unconfirmed filings** in its register:
> 1. **Safety first** — fallen wires, sparks, smoke/fire, electric shock or collapsing poles override everything into `safety` (`EMG-00`, priority **P1**), show 8-metre safety distance guidance and KSEB emergency **9496010101** (and **112** for life-threatening danger).
> 2. **Never guess ambiguous speech** — phrases like *“meter problem or bill problem? not sure”* open a Malayalam/English choice question and **block confirmation** until the caller chooses. Re-sending the model's top suggestion from an API client is **rejected with HTTP 422** unless an explicit caller category choice flag accompanies it.
> 3. **Never mangle consumer numbers** — KSEB consumer numbers are **13 digits**. A 14-digit (or otherwise wrong-length) spoken number is **never silently truncated**; 10-digit numbers starting with 6–9 are treated as mobile numbers. English (`double five`), Malayalam script (`ഒരു/രണ്ട്`, digits `൧൨`) and Manglish (`onnu`, `randu`) spoken digits are decoded. Consumer ID is `required` before `verified_intake` for `meter`, `billing`, `reconnection` and `solar`.
> 4. **Location & contact checks** — district or landmark required where KSEB dispatch needs it (`requiresLocation`, not required for `billing` or emergency `safety`). Phone numbers, if supplied, must be 10 digits starting with 6–9.
> 5. **Read-back & explicit caller confirmation** — the app reads a bilingual summary aloud (device speech synthesis) and requires the caller to tap **Confirm** or say **“ശരി” / “Yes”**. Saying *a correction* (“no, meter issue”) changes the record instead of submitting it. Without `confirmation: { acknowledgedSummary: true, method: 'tap'|'voice' }` the server throws **422 `CONFIRMATION_REQUIRED`**.
> 6. **Tamper-evident audit trail** — SQLite records and every confirmation, edit, status change and operator reclassification are **SHA-256 hash-chained** (`/api/ledger/verify` recomputes every hash). Operator reclassification **requires a written reason** (`422 RECLASSIFY_REASON_REQUIRED` otherwise). Possible **6-hour duplicates** are flagged (`409 DUPLICATE_CANDIDATE`) and never silently saved twice.

Automated tests (`npm test`) run **66 fresh holdout phrases** never seen in training across Malayalam, Manglish and English, plus adversarial negation, digit-count, safety override, ambiguity-guard, confirmation-guard, duplicate and hash-chain tamper tests. **All pass.** That is a **curated benchmark**, **not** a claim that real-world speech recognition never mishears — which is precisely why caller confirmation is mandatory.

---

## Quick start

Requirements: **Node.js 22.5+** (`node:sqlite` built-in; tested on Node 22.22).

```bash
npm install

# Development (Express API + Vite middleware together on one port)
npm run dev
# -> http://0.0.0.0:5173 (pass -- --port 3000 to change port, or set PORT=3000)

# Automated tests (holdout classifier suite + store integrity rules)
npm test

# Production build & run
npm run build
npm start
# -> serves ./dist on http://0.0.0.0:3000 (or PORT)
```

The app runs **fully without external API keys or internet access**:
- Fonts (`Plus Jakarta Sans`, `Noto Sans Malayalam`, `JetBrains Mono`) and icons (`lucide-react`) are bundled locally — no CDN requests.
- Classification runs 100% locally on the server (`server/classifier.mjs`).
- Official KSEB links (`wa.me`, `wss.kseb.in`, `kseb.in`) open only when the user clicks them.

### Environment variables

| Variable | Default | Purpose |
|---|---|---|
| `PORT` | `5173` (`--dev`) / `3000` (prod) | Port Express listens on (`0.0.0.0`) |
| `V2K_DB_PATH` | `data/voice2kseb.db` | SQLite database file path (`:memory:` supported for tests) |
| `OPENAI_API_KEY` | *(unset)* | Optional: enables `POST /api/transcribe` (OpenAI Whisper) for uploaded/recorded audio clips |

---

## How voice works (and what is simulated vs. real)

Voice2KSEB never fakes a transcription or pretends a demo recording came from a live caller.

| Input method | What actually happens |
|---|---|
| **Live mic (Chrome / Edge recommended)** | Uses the browser's **Web Speech API** (`SpeechRecognition` / `webkitSpeechRecognition`) with `ml-IN` (Malayalam) or Latin-script mode for Manglish. Words appear live and auto-classify on pause/stop or continuously as edited. **Simultaneously**, real microphone audio is captured via `MediaRecorder` and stored in **IndexedDB** on the user's device so it can be replayed with the complaint later (with caller awareness). |
| **Browser without Web Speech API, or speech-service network error** | Honestly switches to **record + type** mode: records the real voice clip into IndexedDB, tells the user clearly, and lets them replay/type the transcript (or click “Try sample”). Never invents words. |
| **Sample voice notes (6 cards, labelled `SIMULATED DEMO`)** | Plays the sample sentence aloud using the browser's built-in **text-to-speech** (`speechSynthesis`) while streaming its known transcript into the box, then calls the **exact same `/api/classify` endpoint and verification flow** as a live caller. Useful for a deterministic demo when a mic isn't available. |
| **Audio file upload / recorded clip transcription** | Clip is stored locally in IndexedDB for replay. If `OPENAI_API_KEY` is configured on the server, the clip can be sent to OpenAI Whisper (`/api/transcribe`) to produce a transcript that still goes through review & confirmation. Without a key, `/api/transcribe` honestly returns **503 `CLOUD_ASR_NOT_CONFIGURED`** — it never fabricates text. |

`OPENAI_API_KEY` usage note: keys are read only from the server environment. Never commit `.env`.

---

## The 10 KSEB-aligned categories

All codes and consumer-ID rules live in `server/taxonomy.mjs` and `src` metadata served by `/api/meta`.

| ID | Code | Category | Default priority | Consumer ID rule (`consumerIdPolicy`) | District/landmark required? | Indicative KSERC SoP benchmark* |
|---|---|---|---|---|---|---|
| `outage` | `SUP-01` | Power cut / electricity not there (പ്രദേശത്തെ current ഇല്ല) | P2 | `helpful` | Yes | Fuse-off 4h urban / 6h rural / 8h difficult; overhead line fault 6h / 8h / 12h |
| `safety` | `EMG-00` | Electrical hazard / fire / shock / fallen live wire (അപകടം) | **P1** | `optional` | No | Immediate emergency intervention — call **9496010101** / **112** |
| `voltage` | `SUP-02` | Low voltage, high voltage, fluctuation (വോൾട്ടേജ് കുറവ്) | P2 | `helpful` | Yes | 7 days (where no network expansion required) |
| `transformer` | `TRF-01` | Transformer humming, oil leak, overheating, tripping — *without active fire* | P2 | `helpful` | Yes | 18h urban / 24h rural / 36h difficult (distribution transformer failure) |
| `streetlight` | `STL-01` | Street light off / burning in daytime (വീധി വിളക്ക്) | P3 | `optional` | Yes | Municipal / LSG maintenance schedule *(routing check shown — see note)* |
| `meter` | `MET-01` | Physical meter defect: blank display, burnt, fast/slow, faulty (മീറ്റർ കേട്) | P2 | **`required`** for `verified_intake` | Yes | 5 working days (inspection & rectification of meter defects) |
| `billing` | `BIL-01` | Excess/disputed bill, wrong bill, bill not received, payment not updated with supply ON | P3 | **`required`** for `verified_intake` | **No** | 3 working days (revised bill in bill disputes) |
| `reconnection` | `REC-01` | Paid bill / cleared arrears but disconnected; bill adachittum current illa | P2 | **`required`** for `verified_intake` | Yes | 24 hours after arrears clearance |
| `connection` | `NEW-01` | New service connection, load change, tariff change, name transfer, meter shifting, temporary connection | P3 | `service` | Yes | 7 days normal area (reported 3 days metro) / up to 30 days difficult areas |
| `solar` | `SOL-01` | Rooftop solar / net-meter export or credit not reflecting | P3 | **`required`** for `verified_intake` | Yes | Net-metering / connection service schedule |

\* **Important disclaimers on SLAs:**
- SLAs shown in the UI are **indicative reference benchmarks** reported under **KSERC Standards of Performance (SoP)** — not real-time guarantees or official KSEB promises. Always confirm prevailing limits on KSEB **1912** or official notifications.
- **Street-light routing nuance:** maintenance of street lights can belong to the local municipality/corporation (Local Self-Government) or KSEB's street-light wing depending on local agreement. Voice2KSEB classifies `streetlight` accurately and surfaces a **Local Self-Government routing-check advisory** before official handoff.
- **Routing distinctions built into the classifier:**
  - Active fire / sparks / smoke / fallen live wire / shock → `safety` (overrides transformer/billing/outage context; negations like *“no fire / തീ ഇല്ല”* are respected).
  - Transformer oil leak / hum / overheating **without active fire** → `transformer`.
  - Bill paid / arrears cleared + disconnected → `reconnection`, **not** `billing`.
  - *“കറന്റ് ബിൽ / current bill”* → **bill** (`billing` when disputed, not `outage`).
  - *“net meter / സോളാർ export”* → `solar`, not a broken `meter`.
  - Unsure between meter defect vs bill amount → **ambiguity question**, never a guess.

---

## Official KSEB channels (free) & the handoff model

Voice2KSEB is an **independent intake & verification companion — not an official KSEB server**.
KSEB's Web Self Service (`wss.kseb.in`) requires login/OTP and CAPTCHA, and KSEB does not publish an open complaint-filing API for third-party apps. This project **never attempts CAPTCHA bypass or automated posting to KSEB**.

Instead, after confirmation, Voice2KSEB produces a clean verified record and offers **one-tap guided handoff** to official KSEB channels:

- **Call toll-free inside Kerala:** **`1912`** (24×7) — per KSEB's Customer Care overview, press **9** to speak with a Customer Relation Assistant (CRA).
- **Call from outside Kerala:** **`0471-2555544`**.
- **Cloud Telephony / WhatsApp / IVR:** **`9496001912`** (international/WhatsApp link format `919496001912` → `https://wa.me/919496001912`). Launched with Airtel (implemented May 2023), it handles IVR complaints/service info and the WhatsApp chatbot.
- **Official SMS for No Power Supply only:** send **`NP <13-digit consumer number>`** to **`9496001912`** (e.g., `NP 1234567890123`). Voice2KSEB **only generates `officialSms`** when `categoryId === 'outage'` and a valid 13-digit consumer number exists — never for billing, streetlights, or meter defects.
- **Web Self Service (WSS):** `https://wss.kseb.in/` — caller logs in, fills the official form using the copy-packet summary, solves CAPTCHA and submits directly with KSEB.
- **Know Your Section / Electrical Section office lookup:** `https://kseb.in/contact` (exact Electrical Section name is linked officially rather than guessed from district alone).
- **KSEB electrical emergency (fallen wires, electrical accidents):** **`9496010101`**; **life-threatening emergency / fire / injury:** **`112`**.
- **Other published contact:** `ccc@kseb.in`.
- **Grievance escalation path (indicative):** Electrical Section office / **1912** → KSEB internal grievance / IGRC / CGRF (Consumer Grievance Redressal Forum) → **Kerala Electricity Ombudsman** (`https://keralaeo.org`). Confirm current procedure via official KSEB or KSERC notices.

### Tracking status vs. official KSEB complaint number
Each intake carries two distinct identifiers:
- **`intakeId`** (`VK-2026-XXXXXX`) — **local Voice2KSEB ledger reference only**, never presented as a KSEB number.
- **`officialRef`** — the **official complaint number supplied by KSEB** (SMS / IVRS / portal) that the caller or operator enters after lodging via an official channel.

Internal statuses track local workflow honestly:
- `verified_intake` — confirmed by caller and ready to forward to KSEB (still needs 13-digit ID if `consumerIdPolicy === 'required'`).
- `id_pending` — saved but missing complete consumer ID for ID-required categories.
- `filed_external` — marked as lodged on KSEB (server requires an `officialChannel` — WhatsApp/SMS/1912/WSS — or an `officialRef` before allowing this status).
- `in_progress` — follow-up ongoing.
- `resolved` — closed in this local register.

### Sources consulted
- KSEB official website & customer care pages: `https://www.kseb.in/`, `https://kseb.in/contact`, Customer Care overview (updated Apr 2024) documenting 1912 / 0471-2555544, Cloud Telephony & WhatsApp `9496001912`, and the `NP <13-digit>` SMS service.
- KSEB Web Self Service: `https://wss.kseb.in/` (13-digit consumer number, CAPTCHA/login, official safety/OTP notices).
- KSERC Standards of Performance norms (reported norm figures used only as *indicative* reference benchmarks; labelled with `*` throughout).

---

## Scam-safety guidance (shown in-app too)

Power-disconnection scam messages are common in Kerala. The app displays official verification guidance:
- Official KSEB SMS sender IDs end in **`KSEBIT`** (e.g., `VM-KSEBIT`, `VK-KSEBIT`).
- Official KSEB automated “Voice Blast” pre-disconnection alerts originate from **`8048214203`**.
- **Never** share OTPs, **never** allow unknown callers to take over your screen (screen-sharing apps), and **never** pay disconnection bills through personal UPI numbers or unknown links. Verify bills only via `wss.kseb.in`, WhatsApp `9496001912`, or `1912`.

---

## Architecture

```
┌────────────────────────────────────────────────────────────────────────┐
│ Browser (React 18 + TypeScript + Vite)                                  │
│  src/components/VoiceDesk.tsx   ─ Voice studio, live captions, samples │
│  src/components/IntakeReviewCard ─ Category + entities + ambiguity UI  │
│                                   + 5 gate indicators + read-back TTS  │
│  src/components/ReceiptView.tsx ─ Post-save local ref + official handoff│
│  src/components/ControlRoom.tsx ─ KPIs, filters, table, SLA bars, ledger│
│  src/components/RecordDrawer.tsx─ Detail, audit timeline, reclass w/reason│
│  lib/speech.ts                  ─ Web Speech, TTS, MediaRecorder, IndexedDB│
└───────────────┬────────────────────────────────────────────────────────┘
                │ fetch /api/* (same origin; relative URLs only)
┌───────────────▼────────────────────────────────────────────────────────┐
│ Server (Node 22 + Express 4) — server/index.mjs                        │
│  POST /api/classify         hybrid rules + TF-IDF classifier, entities │
│  POST /api/digits           spoken digit decoding                      │
│  POST /api/transcribe       optional OpenAI Whisper (needs OPENAI_API_KEY)│
│  GET  /api/meta             categories, districts, official channels  │
│  GET  /api/stats            aggregates, live vs sample split           │
│  GET  /api/complaints       filterable list (category/status/district/…│
│  GET  /api/complaints/:id   full record + ordered ledger events        │
│  POST /api/complaints       enforces confirmation, 13-digit ID,        │
│                             ambiguity resolution, 6h duplicate guard   │
│  PATCH /api/complaints/:id  status, consumerNumber, officialRef,       │
│                             reclassify (mandatory reason >= 3 chars)    │
│  GET  /api/export.csv       CSV export of filtered records             │
│  GET  /api/ledger/verify    recompute SHA-256 chain across all events  │
│  POST /api/demo/reset       transactional wipe & reseed of samples     │
│                                                                        │
│  server/classifier.mjs      Weighted context rules + safety lock +     │
│                             negation handling + entity & digit extractor│
│                             + 10-category Malayalam/Manglish/English   │
│                             TF-IDF n-gram + centroid classifier        │
│                             (server/training-data.mjs)                 │
│  server/store.mjs           node:sqlite (WAL), 29-col records,         │
│                             hash-chained ledger_events, 22 clearly     │
│                             labelled sample seeds (source='sample')    │
└────────────────────────────────────────────────────────────────────────┘
```

All source data is local. Intakes created in the UI are tagged **`source: 'live'`**, while pre-seeded demonstration rows are tagged **`source: 'sample'`** and badged `SAMPLE` everywhere in the Control Room and CSV export so demo numbers can never be mistaken for real caller volume. The demo dataset can be reset cleanly from the Control Room (`Reset demo dataset` button with confirmation) or `POST /api/demo/reset`.

### Directory layout

```
server/
  index.mjs            Express HTTP server + Vite middleware (--dev) or dist/ (prod)
  taxonomy.mjs         10 categories, SLAs, 14 districts, official KSEB channel constants
  classifier.mjs       Hybrid Malayalam/Manglish/English classifier & entity/digit parser
  training-data.mjs    Training phrases per category (separate from test holdout)
  store.mjs            IntakeStore (node:sqlite + SHA-256 hash chain + seeds)
src/
  App.tsx, main.tsx, styles.css, types.ts, i18n.ts
  lib/api.ts, lib/speech.ts
  data/samples.ts      6 labelled demo clips + initial preview transcript
  components/          Header, VoiceDesk, IntakeReviewCard, ReceiptView, ControlRoom,
                       RecordDrawer, Modals, CategoryIcon, Waveform
tests/
  classifier.test.mjs  Holdout (66 phrases), safety, negation, digits, ambiguity tests
  store.test.mjs       Confirmation/ID guards, ambiguity echo guard, audit hash, reset tests
```

## Scripts reference

```bash
npm run dev      # node server/index.mjs --dev  (Express API + HMR Vite middleware on 0.0.0.0)
npm test         # node --test tests/*.test.mjs
npm run build    # tsc --noEmit && vite build -> ./dist
npm start        # node server/index.mjs       (serves built ./dist on 0.0.0.0:3000 by default)
```

## Known limitations (by design, stated openly)

- Browser live speech-to-text (`webkitSpeechRecognition`) relies on browser support and network speech services in Chromium browsers; in restricted browsers or sandboxed preview iframes mic permissions or speech services may be blocked — the app detects this and clearly offers record-and-type or the simulated demo pipeline.
- Real-world recognition quality for heavily accented Manglish varies; the read-back and edit box exist to catch mishearings before an intake is logged.
- Samples speak using whatever voices your OS/browser provides via `speechSynthesis` — voice availability depends on the device.
