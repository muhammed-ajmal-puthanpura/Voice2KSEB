# Voice-to-KSEB — Malayalam Voice & Text Complaint / Guidance Platform (Standalone Prototype)

> **വ്യക്തമാക്കിയിട്ടുള്ള അഭിപ്രായ പ്രസ്താവന / Standalone Prototype Notice**
> ഈ സംവിധാനം ഒരു **സ്വതന്ത്ര ഡെമോ പ്രോട്ടോടൈപ്പാണ്** — ഇത് KSEB-ന്റെ ഔദ്യോഗിക വെബ്സൈറ്റോ പോർട്ടലോ അല്ല.
> - നമ്മുടെ പരാതി റഫറൻസുകൾ (`VK-...`) നമ്മുടെ ഡെമോ ഡാറ്റാബേസിലെ പേരാണ് — ഔദ്യോഗിക KSEB WSS ടിക്കറ്റ് അല്ല (`is_official_kseb_ticket = 0`).
> - ഉപഭോക്താക്കൾ **SYNTHETIC**, ഓഫീസുകൾ **FICTIONAL**, കൺസ്യൂമർ പരിശോധന **SIMULATED** ആണ്.
> - ഗൈഡൻസ് കുറിപ്പുകൾ (`GD-...`) ഗൈഡൻസിനുള്ള കുറിപ്പ് മാത്രം — ഔദ്യോഗിക അപേക്ഷ അല്ല, പരാതി ടിക്കറ്റും അല്ല (`official_application_submitted = 0`).
> - അടിയന്തര സംഭവങ്ങൾ (`ESC-...`) ഔദ്യോഗിക പരാതി ടിക്കറ്റ് അല്ല — ഉടൻ ഔദ്യോഗിക നമ്പറുകളിലേക്ക് ഫോൺ ചെയ്യുക.
> - **ഈ പ്രോട്ടോടൈപ്പ് ഫോൺ കോൾ ചെയ്യുകയോ കോൾ മറ്റൊരാളിലേക്ക് സ്വയം ട്രാൻസ്ഫർ ചെയ്യുകയോ ചെയ്യില്ല.** യഥാർത്ഥ ഫോൺ കോൾ നിങ്ങളുടെ ഫോണിൽ തന്നെ `tel:` ലിങ്കുകൾ ഉപയോഗിച്ച് ചെയ്യണം.

---

## 1. One-Command Start (Windows / macOS / Linux)

Mock mode requires **Python 3.10+ standard library ONLY** — zero `pip install` needed! (Built and verified with Python 3.11 stdlib.)

```bash
python run_platform.py
```

Open **http://localhost:8765** in your browser (Chrome, Edge, or Firefox).

Optional command-line flags:

```bash
python run_platform.py --port 8080 --host 0.0.0.0 --mock
python run_platform.py --db data/my_demo.sqlite3
python run_platform.py --force-reseed   # Re-seed Master Mapping rows on startup (default preserves saved KB/rule edits!)
```

| Flag | Meaning |
|---|---|
| `--host` | Bind address (default `0.0.0.0`, works on LAN and Arena live-preview proxy). |
| `--port` | Port (default `8765`, or `PORT` environment variable). |
| `--db` | Platform SQLite path (default `data/kseb_platform.sqlite3`). **Refuses** legacy `data/voice2kseb.db`. |
| `--mock` | Force Mock AI mode even if `SARVAM_API_KEY` is set in environment. |
| `--force-reseed` | Re-insert Master Mapping rule rows on startup (default startup preserves KB / Rule setting edits). |

### Complete Isolation from the Legacy App
This project is built **entirely inside new folders/files** and **never modifies or touches** the legacy app:
- Legacy app (`main.py`, `sarvam_voice_chat.py`, root `README.md`, `data/voice2kseb.db`, `data/voice2kseb.db-wal`, `data/voice2kseb.db-shm`) is untouched.
- New platform code lives in `kseb_platform/`, UI in `kseb_platform/web/index.html`, tests in `tests_platform/`, launcher in `run_platform.py`, docs in `PLATFORM_README.md`.
- Default database: **`data/kseb_platform.sqlite3`** (git-ignored via `.gitignore`).

---

## 2. Live Sarvam AI Mode vs Mock Mode (Honest Fallback)

Voice pipeline uses **Sarvam AI** models when an API key is present and valid:
- **STT:** `saaras:v4` (`language_code="ml-IN"`, `mode="codemix"` — understands Malayalam + Manglish/English code-mixing!)
- **TTS:** `bulbul:v3` (Malayalam voice `shubh`, `ml-IN`)
- **LLM helper:** `sarvam-105b-conversations` — **used ONLY** to disambiguate among backend-supplied candidate category/subcategory IDs when text is ambiguous. The LLM **never** decides state transitions, verification, or complaint creation.

### Enabling Live Sarvam Mode on Windows

1. Install the official Sarvam Python SDK (verified offline against `sarvamai==0.1.52` signatures and real `sarvamai` transport calls mocked at `httpx` level):
   ```bat
   pip install -r requirements-sarvam.txt
   ```
   (Or `pip install sarvamai>=0.1.52`.)

2. Provide your API key in **one** of two ways:
   - **PowerShell (session):**
     ```powershell
     $env:SARVAM_API_KEY="sk-your-real-key-here"
     python run_platform.py
     ```
   - **CMD (session):**
     ```bat
     set SARVAM_API_KEY=sk-your-real-key-here
     python run_platform.py
     ```
   - **`.env` file in the project root** (`/home/user/Voice2KSEB/.env` or your checkout root — `.gitignore` already ignores `.env`, so it will **never** be committed):
     ```env
     SARVAM_API_KEY=sk-your-real-key-here
     ```
   - Environment variable `KSEB_FORCE_MOCK_AI=1` forces Mock mode even if a key is set.

3. Verify mode via `GET /api/ai/status` or top bar pill (`Sarvam Live Mode` vs `Mock AI Mode`). **The API key is never sent to the browser or returned in any API response.**

### What Mock Mode Does (And Never Does)

| Feature | Live Sarvam Mode | Mock Mode (no `SARVAM_API_KEY`) |
|---|---|---|
| Microphone via browser `SpeechRecognition` (`ml-IN`) | Supported as optional browser dictation into input box (labelled `browser_stt` — you review & press Send) | Supported as optional browser dictation — **never auto-sends** without your review |
| MediaRecorder → `POST /api/voice/stt` (Sarvam `saaras:v4`) | Real audio transcription via Sarvam API | Returns `transcript: ""`, `simulated: true`, `provider: "mock"`, Malayalam `error_ml`. **Never fabricates words from mic or file audio!** |
| Text chat (`/api/session/message`) | Full Malayalam + Manglish deterministic flow | Full Malayalam + Manglish deterministic flow works **100% offline** |
| Explicit demo simulation (`POST /api/voice/turn` with `simulate: true, mock_transcript: "..."` or "Simulated STT" button) | Works as labelled test harness | Returns that exact user-chosen phrase labelled `provider: "simulated_stt_test_harness"`, `simulated: true` — clearly marked as simulated, never passed off as real recognition |
| TTS (`POST /api/voice/tts`) | Real MP3/WAV `audio_b64` from Bulbul v3 | Returns `audio_b64: ""`, `provider: "mock"`, `simulated: true` (no fake audio bytes!). Optional **clearly labelled** browser `speechSynthesis` (`ml-IN`) fallback plays only when the user opts in / clicks read-aloud or enables "ശബ്ദം: ഓൺ" |

Because `index.html` contains **all CSS and JavaScript inline** (no external fonts, CDNs, images, or scripts — the only external `href`s are user-clicked `https://wss.kseb.in/` links and `tel:` links), it works inside sandboxed preview iframes where external network/CDNs are blocked. The browser JS uses **relative URLs** (`/api/...`), never hardcoded `localhost`, so it works both locally and through Arena's HTTPS live-preview proxy.

---

## 3. Demo Login Accounts (3 Roles — Server-Enforced RBAC)

Go to **🏢 ഓഫീസ് ഡാഷ്ബോർഡ് (3 Roles)** tab and click a role card's demo-login button, or enter credentials manually.
Passwords and roles are **prototype demo credentials ONLY** — not official KSEB credentials.

| Role | Username(s) | Password | `section_office_id` Scope & Permissions |
|---|---|---|---|
| **Super Admin** | `super_admin` | `KSEB@Admin123` | `NULL` — all 6 FICTIONAL offices. Views summary across offices, complaints, guidance records, escalation records, synthetic consumers; moves statuses forward with remarks; edits **Knowledge Base (58 procedure refs)** and allowed **Workflow Rule presentation settings**; views **Users & Audit log**. **Cannot** change Excel-fixed routing flags (`direct_registration_allowed`, `allow_public_report`, `handler_type`, `consumer_number_required`) — returns `403` even for Super Admin. |
| **Section Office Admin** | `sec1_admin`, `sec2_admin`, `sec3_admin`, `sec4_admin`, `sec5_admin`, `sec6_admin` | `KSEB@Office123` | `section_office_id` = `1`…`6` matching `sec{i}_admin` — **ONLY their own FICTIONAL office's** tickets, guidance, escalations, and consumers. Summary shows only own-office counts. Can update complaint status **forward-only** with remarks & full history. Any cross-office read/status update returns **`403`**. Cannot edit KB or Rules (`403`). |
| **Section Office Staff** | `sec1_staff`, `sec2_staff`, `sec3_staff`, `sec4_staff`, `sec5_staff`, `sec6_staff` | `KSEB@Staff123` | `section_office_id` = `1`…`6` — **ONLY their own FICTIONAL office's** tickets, guidance, escalations, and consumers. Can view tickets and move status **forward-only** with remarks/history. Cannot edit KB or Rules (`403`). |

Auth details:
- Passwords hashed with PBKDF2 (`hashlib.pbkdf2_hmac`) — plaintext passwords are never stored in DB.
- Login sets an **`HttpOnly`, `SameSite=Lax`** session cookie (`vkseb_session`) **and** returns a bearer `token` (UI sends `Authorization: Bearer ...` too, so sessions also work inside sandboxed preview iframes that block third-party cookies!).
- Forward-only complaint statuses: `Registered → Under Review → In Progress → Resolved → Closed`. Going backwards returns `409`. **Tickets never auto-resolve on creation** — every ticket starts in `Registered` and is only updated manually by office/admin users (`complaint_status_history` stores `old_status`, `new_status`, `changed_by`, `remarks`, `changed_at`).

---

## 4. Synthetic Demo Data (Not Real People or Offices)

### 6 FICTIONAL Offices (`section_offices`, `is_fictional = 1`)

All are fictional demo offices for simulation only — NOT real KSEB section offices:

| ID | Code | Official Display Name (FICTIONAL) | Example locality keywords that map here |
|---|---|---|---|
| 1 | `FIC-01` | Fictional Thalassery North Demo Section (Simulated Demo Office) | Thalassery North, Logeshwaram, Neerkunnam, Circus Maidan, കുത്തിച്ചിരാങ്കൽ... |
| 2 | `FIC-02` | Fictional Thalassery South Demo Section (Simulated Demo Office) | **Dharmadam / ധർമ്മാടം**, Chokli Road, Pokkunnu |
| 3 | `FIC-03` | Fictional Tellicherry Seaport Demo Section (Simulated Demo Office) | Tellicherry Port, കടപ്പുറം, Beach Road, Fort Road, കോട്ട |
| 4 | `FIC-04` | Fictional Anjarakandy Demo Section (Simulated Demo Office) | Anjarakandy / അഞ്ചരക്കണ്ടി, Kannavam, Mambalam |
| 5 | `FIC-05` | Fictional Pinarayi Demo Section (Simulated Demo Office) | Pinarayi / പിന്നറായി, Keezhallur, Kadirur |
| 6 | `FIC-06` | Fictional Peravoor Demo Section (Simulated Demo Office) | Peravoor / പേരാവൂർ, Koottupuzha, Kanichar, Padavil |

### 24 SYNTHETIC Consumers (`consumers`, `is_synthetic = 1`)

- 13-digit numbers follow `6699{i:02d}{j*137:07d}` for office `i` (`1..6`) and `j` (`1..4`).
- Examples (also shown in sidebar cards with one-click **"നമ്പർ അയക്കൂ"** and **"പേര് അയക്കൂ"** buttons!):

| Consumer Number | `name` | `name_ml` (exact Malayalam name to type during verification) | Home Office (`section_office_id`) |
|---|---|---|---|
| `6699010000137` | Sajeevan K. | `സജീവൻ കെ.` | 1 (FIC-01) |
| `6699010000274` | Rashida Beevi M. | `റഷീദ ബീവി എം.` | 1 (FIC-01) |
| `6699010000411` | Pradeepan V. | `പ്രദീപൻ വി.` | 1 (FIC-01) |
| `6699010000548` | Meena Kumari P. | `മീന കുമാരി പി.` | 1 (FIC-01) |

> Registered addresses are clearly marked `സിന്തറ്റിക് ഡെമോ വിലാസം`. Verification is labelled **SIMULATED VERIFICATION**.

---

## 5. Master Mapping Compliance (Excel is Law)

Source: **`Voice2KSEB_Complaint_Mapping.xlsx`** (retrieved from WSS mapping sheet on `2026-09-22`; fee portal verification date tracked per record, platform verification reference date `2026-12-21`).

Official category `name` strings are stored and displayed **verbatim** from Excel — including the official typo **`FREQUENT INTERRRUPTION`** (3 R's!).

### Exact 19 Official Categories and Routing Breakdown

| # | Verbatim Official Category `name` | Group A Direct Rules | Group B Public Rules | Guidance Rows (`DOCUMENT_GUIDANCE`) | Total Sub Rows |
|---:|---|---:|---:|---:|---:|
| 1 | `NO POWER RELATED` | 3 | 0 | 0 | 3 |
| 2 | `LINE RELATED` | 0 | 6 | 1 (`LINE DRAWN WITHOUT PRIOR CONSENT`) | 7 |
| 3 | `POLE RELATED` | 0 | 5 | 1 (`POLE ERECTED WITHOUT PRIOR CONSENT`) | 6 |
| 4 | `TRANSFORMER RELATED` | 0 | 6 | 0 | 6 |
| 5 | `SERVICE WIRE RELATED` | 4 | 0 | 1 (`S/W DRAWN WITHOUT PRIOR CONSENT`) | 5 |
| 6 | `VOLTAGE RELATED` | 3 | 0 | 0 | 3 |
| 7 | `FREQUENT INTERRRUPTION` | 2 | 0 | 0 | 2 |
| 8 | `METER RELATED` | 5 | 0 | 0 | 5 |
| 9 | `STREETLIGHT RELATED` | 0 | 3 | 1 (`STREET LIGHT POSITION CHANGE`) | 4 |
| 10 | `ACCIDENT/EMERGENCY RELATED` | — (1 WSS placeholder → **emergency escalation only**) | — | — | 1 |
| 11 | `HAZARD/ACCIDENT RELATED` | — (1 WSS placeholder → **hazard flow** below) | — | — | 1 |
| 12 | `BILLING RELATED` | 0 | 0 | 8 | 8 |
| 13 | `SERVICE AT DOORSTEPS` | 0 | 0 | 14 | 14 |
| 14 | `NEW CONNECTION AT DOORSTEPS` | 0 | 0 | 1 (`NEW CONNECTION`) | 1 |
| 15 | `DATA CORRECTION` | — (1 WSS placeholder → **guidance** only) | — | (that 1 placeholder is counted in guidance 51) | 1 |
| 16 | `SOLAR RELATED` | 0 | 0 | 4 | 4 |
| 17 | `GRIEVANCE ON SERVICE REQUEST` | 0 | 0 | 13 | 13 |
| 18 | `THEFT RELATED` | 0 | 0 | 4 | 4 |
| 19 | `MISCONDUCT BY EMPLOYEES` | 0 | 0 | 2 | 2 |
| **Total** | **19 categories** | **17** | **20** | **51** (50 named + cat 15 placeholder) | **90 rows** |

Arithmetic check:
- `87` named WSS subcategories = `17` Group A + `20` Group B + `50` named guidance subs.
- `90` database subcategory rows = `87` named + `3` WSS placeholders (`#10`, `#11`, `#15`).
- `51` guidance-only rows = `50` named guidance subs + `cat 15 DATA CORRECTION` placeholder row (`#10` and `#11` placeholders do **not** go to guidance despite a shared DB flag bit — engine checks category ordinal & real handler rules, never raw `guidance_only` flag alone!).

### Four Flow Rules Enforced in Backend

1. **Group A — 17 Direct Rules (categories 1, 5, 6, 7, 8):**
   - Consumer number (**13 digits**) mandatory → goes through `CONSUMER_ID_COLLECTION` → `CONSUMER_VERIFICATION` (SIMULATED: type consumer number → match registered Malayalam/English name + locality or phone detail → consumer explicitly confirms connection `"അതെ ശരിയാണ്"`).
   - **Privacy invariant:** The consumer record (name, address, phone) is **never** included in `build_result` and never rendered until `identity_matched` or `is_verified` is true! Entering the 13-digit number alone never reveals name or address. Wrong names never unlock verification.
   - Fills required rule slots → `FINAL_CONFIRMATION` → creates `consumer_complaint` (`kind = consumer_complaint`) linked to consumer's `section_office_id`.
2. **Group B — 20 Public Report Rules (categories 2, 3, 4, 9 — excluding the 4 consent/position guidance subs):**
   - **NO consumer number asked or required!** Goes to `location` collection → office determined by matching location keywords (`section_offices` keywords in `seed.FICTIONAL_OFFICES`), or if keywords don't match an explicit FICTIONAL office picker is shown — **never random office assignment!**
   - Creates `public_infrastructure_report` (`kind = public_infrastructure_report`), `consumer_id = NULL`, `consumer_number = ''` (`is_official_kseb_ticket = 0`).
   - Group B flow still reminds safety (`≥8 m` away, don't touch wires/lines) and asks about injury if hazard phrasing is present.
3. **51 Guidance-Only Rows (`DOCUMENT_GUIDANCE` → `GD-...`):**
   - Never asks for consumer number to show guidance, never creates a row in `complaints`.
   - Saving guidance (optional, user clicks **"ഗൈഡൻസ് കുറിപ്പ് സേവ് ചെയ്യുക"**) inserts into `guidance_records` with a `GD-...` reference and **`official_application_submitted = 0`**.
   - Billing (8), SADS (14), New Connection at Doorsteps (1 `NEW CONNECTION`), Data Correction (cat 15 placeholder, 1), Solar (4), Grievance on Service Request (13), Theft (4), Misconduct (2), plus the **4 consent/position subs** in cats 2, 3, 5, 9 (`LINE DRAWN WITHOUT PRIOR CONSENT`, `POLE ERECTED WITHOUT PRIOR CONSENT`, `S/W DRAWN WITHOUT PRIOR CONSENT`, `STREET LIGHT POSITION CHANGE`) — these 4 display **consent (`സമ്മതം`) notes** (`CONSENT_POSITION_NOTE_ML`) and **unverified fee text** (`fee_is_verified = 0`), never generic consumer-number fault text!
   - **Exact subtype selection:** Generic text or category chip clicks on Billing, SADS, New Connection, Solar, Grievance on SR, Theft, or Misconduct **always ask the user to pick the exact subtype** (`choose_subcategory` list with official subcategory names & Malayalam labels). It **never guesses** which of the 8 Billing or 14 SADS subtypes the user means! (Specific explicit text like `"ownership change cheyyanam application docs"` or `"EXCESS BILL"` may match that specific subcategory.)
4. **#10 & #11 Special Categories:**
   - **`#10 ACCIDENT/EMERGENCY RELATED`** (and shock/trapped/injury phrasing at **any** of the 13 states — emergency override): goes straight to `HUMAN_ESCALATION` (via category chip, typed phrase, or red SOS button) → writes an `escalation_records` row (`severity='Emergency'`, `ESC-...` ref) and **0 `complaints` rows**. Tells caller immediately about ≥8 m safety, don't touch, call **`9496010101`** (KSEB electrical emergency), **`112`** (Fire/Rescue/Emergency), **`1912`** (KSEB customer care — Malayalam CRA press **`19`**). Never delays emergency for verification. `classify`'s `emergency` flag is true only for #10 / real emergency keywords, not cat 11 by default.
   - **`#11 HAZARD/ACCIDENT RELATED`** (even though DB `handler_type` string label in categories table is `'emergency'` and `guidance_only=1` bit exists on its rule — the engine NEVER branches on those alone):
     1. Enters `FOLLOW_UP` with `pending_question = hazard_risk_check` asking about injury/active immediate danger + giving safety advice (stay ≥8 m away, don't touch).
     2. If injury / shock / trapped / active danger mentioned → **immediate `HUMAN_ESCALATION`** (Emergency `escalation_records`, 0 complaints).
     3. If caller confirms nobody is injured / not at immediate risk (e.g., `"ആരും പരിക്കില്ല"`) → collects **`location`** → routes via keyword match to office OR asks caller to explicitly choose among the 6 FICTIONAL offices (never random) → `FINAL_CONFIRMATION` → registers a **P1 `hazard_report`** (`kind = hazard_report`) in `complaints` with `priority_label` marked `PROPOSED` (`priority_is_proposed = 1`).
5. **Human Support (ജീവനക്കാരിയുമായുള്ള സഹായം / Call centre help):**
   - Available any time (`human_support` action): shows official KSEB helplines — **`1912`** (inside Kerala, press **`19`** for Malayalam CRA after recorded message), **`0471-2555544`** (outside Kerala / Landline helpline reference), **`9496001912`** (IVR / WhatsApp channel), official portal **`https://wss.kseb.in/`** — with explicit honest note that **this prototype does not place or warm-transfer phone calls**.

---

## 6. Fees, SLAs, Priorities, Duplicate Prevention — Honesty Rules

- **Fees:** Out of **58** procedure reference records (`official_procedure_references`), **exactly 6** doorsteps services have `fee_is_verified = 1` (OWNERSHIP CHANGE `Rs 10` reference, CONNECTED LOAD CHANGE, TARIFF CHANGE, METER SHIFTING, S/W REALIGNMENT/LT POLE SHIFTING, New Connection Domestic/LT — sourced from official `https://wss.kseb.in/...` URLs recorded with verification date). The other **52** (and all billing/grievance/consent guidance bundles) use `fee_is_verified = 0` and the unverified fee text telling the user to verify fees at the official KSEB Section Office or `wss.kseb.in`.
- **Processing time / SLA:** **All 58** records have `processing_time_verified = 0`. The UI explicitly states `processing_time_verified = 0` and never guarantees a timeline.
- **Priorities:** Priorities from the mapping sheet are shown as **proposed prototype labels** (`priority_is_proposed = 1`, badges `PROPOSED`). Note: #11 `hazard_report` uses `priority_label` from rule (`P1` prototype label, marked `PROPOSED` / `priority_is_proposed=1`).
- **Duplicate prevention (24h window):**
  - `consumer_complaint`: same `consumer_id` + same `category_id` with an open status (`Registered`, `Under Review`, `In Progress`) within 24 hours → blocked with `duplicate_prevented` card pointing to existing `VK-` ref and its current status (`complaints` idempotency also supported via `idempotency_key`).
  - `public_infrastructure_report` / `hazard_report`: same `category_id` + `subcategory_id` + matching normalized `location_text` with open status in last 24h → duplicate prevented (`0` extra tickets created).
  - Server-side `UNIQUE` idempotency key protects retries too.
- **KB Rule Edit Restrictions:** Even Super Admin can only edit allowed fields on rules (`priority_label`, `priority_rank`, `required_slots` (subset of the 9 standard slots), `optional_slots`, `doc_guidance`). Attempts to mutate `direct_registration_allowed` / `allow_public_report` / `handler_type` / `consumer_number_required` return `403` — so Group A (17), Group B (20), Guidance (51) scope rules stay locked to Excel!

---

## 7. 13-State Backend Machine & 9 Standard Slots

All state transitions happen **only on the backend** (`kseb_platform/workflow.py` + `engine.py`). Client buttons only send action requests (`choose_category`, `choose_subcategory`, `confirm_final`, `select_office`, `save_guidance`, `edit_slot`, etc.); UI cannot force `is_verified`, skip consent, or jump into `REGISTRATION_SUCCESS`.

The **13 states**:
1. `GREETING` (സ്വാഗതം)
2. `ISSUE_IDENTIFICATION` (പ്രശ്നം തിരിച്ചറിയൽ)
3. `CLASSIFICATION` (വിഭാഗ വർഗ്ഗീകരണം — 19 official categories + exact subcategory selection)
4. `FOLLOW_UP` (അധിക വിവരങ്ങൾ / hazard_risk_check)
5. `CONSUMER_ID_COLLECTION` (ഉപഭോക്തൃ നമ്പർ ശേഖരണം — 13 digits, Group A only)
6. `CONSUMER_VERIFICATION` (SIMULATED പരിശോധന — name/locality match + connection confirmation)
7. `INFORMATION_COLLECTION` (വിവരങ്ങൾ ശേഖരിക്കുന്നു — required slots)
8. `DOCUMENT_GUIDANCE` (രേഖ / നടപടിക്രമ ഗൈഡൻസ് — 51 guidance rows)
9. `FINAL_CONFIRMATION` (അന്തിമ സ്ഥിരീകരണം — `final_confirmation` card with summary items + edit buttons)
10. `COMPLAINT_REGISTRATION` (പരാതി രജിസ്ട്രേഷൻ പ്രക്രിയ — guarded by `confirmed_final=1` + `rule_allows_registration`)
11. `REGISTRATION_SUCCESS` (പരാതി രജിസ്റ്റർ ചെയ്തു — requires `result_ref` that exists in `complaints` OR `guidance_records`)
12. `HUMAN_ESCALATION` (ഹ്യൂമൻ സഹായം / ഔദ്യോഗിക അടിയന്തര നമ്പറുകൾ)
13. `CONVERSATION_COMPLETED` (സംഭാഷണം പൂർത്തിയായി)

The **9 workflow slots** (`workflow_slots.SLOT_LABELS_ML`):
`outage_scope`, `wire_condition`, `since_when`, `neighbours_affected`, `frequency_pattern`, `symptom_details`, `location`, `landmark`, `callback_number`.

---

## 8. Database Schema (Separate SQLite Database — `data/kseb_platform.sqlite3`)

Default database file is **`data/kseb_platform.sqlite3`** (git-ignored). Never touches legacy `data/voice2kseb.db`.

### The 15 Master Mapping Requirement Tables (`schema.py` `REQUIRED_TABLES`)
All **15 required domain tables** are created by `init_db()` and verified by `seed.verify_15_tables()` (`REQUIRED_TABLES`):

1. `section_offices` (6 FICTIONAL offices, `is_fictional = 1`)
2. `consumers` (24 SYNTHETIC consumers, `is_synthetic = 1`, `consumer_number`, `name`, `name_ml`, `registered_address`, `section_office_id`)
3. `complaint_categories` (19 rows, verbatim `name`, `display_name_ml`, `ordinal`, `group_code`)
4. `complaint_subcategories` (90 rows = 87 named + 3 `is_placeholder = 1`)
5. `complaint_workflow_rules` (90 active rules — 17 direct, 20 public, plus guidance/other handling flags)
6. `complaints` (`kind` in `consumer_complaint`, `public_infrastructure_report`, `hazard_report`; `is_official_kseb_ticket` CHECK `0`; `priority_is_proposed = 1`; `status` in 5 statuses)
7. `complaint_documents` (documents metadata linked to complaint records)
8. `conversation_sessions` (backend session state, `session_key`, `state`, `pending_question`, `slots_json`, `is_verified`, `caller_confirmed_connection`, `result_ref`)
9. `conversation_messages` (chat message history per conversation session)
10. `complaint_status_history` (`complaint_id`, `old_status`, `new_status`, `changed_by`, `remarks`, `changed_at`)
11. `office_users` (12 office accounts — 6 `Section Office Admin` (`sec{i}_admin`) and 6 `Section Office Staff` (`sec{i}_staff`), each with `section_office_id` 1–6)
12. `admin_users` (Super Admin accounts — `super_admin` with `role = 'Super Admin'`, `section_office_id = NULL`)
13. `guidance_records` (`reference_number` `GD-...`, `official_application_submitted` always `0`)
14. `escalation_records` (`ESC-...`, `severity` `'Emergency'` for emergencies, reason, safety notes — never a complaint ticket)
15. `official_procedure_references` (58 procedure KB rows, `service_key`, `documents_json`, `steps_json`, `application_requirements_text`, `fee_is_verified`, `processing_time_verified`, `source_url`, `last_verified_date`)

### Supporting Auth / Audit / Migration Tables (3 extra tables, 18 user tables in total)
Also present in the SQLite file and verified in tests:
16. `auth_sessions` (hashed session tokens `token_hash`, `user_kind`, `user_id`, `role`, `section_office_id`, `expires_at_epoch` — raw tokens never stored)
17. `audit_logs` (`actor_username`, `actor_role`, `action`, `details_json`, `created_at`)
18. `schema_migrations` (migration bookkeeping)

---

## 9. REST API Overview

All API routes live on the **same Python stdlib HTTP server** (`ThreadingHTTPServer`, `protocol_version = "HTTP/1.1"` with safe per-request body draining on keep-alive sockets). JSON UTF-8 responses.

### Public / Session APIs (no login needed)
| Method | Path | Purpose |
|---|---|---|
| `GET` | `/` (and any non-file SPA route like `/track`) | Serves single-file inline UI `kseb_platform/web/index.html` |
| `GET` | `/api/health` | Mode (`mock`/`sarvam`), counts, 13 states, statuses, roles, demo credentials, official channels |
| `GET` | `/api/ai/status` | AI gateway status (same as `/api/health` `ai` block, never returns key) |
| `GET` | `/api/taxonomy` | 19 categories with nested `subcategories` (`routing_mode` = `group_a`/`public_report`/`guidance`/`emergency`/`hazard_report`, `badge_ml`, `display_label_ml`), `subcategory_counts` (17, 20, 51, 90) |
| `GET` | `/api/demo/fixtures` | SYNTHETIC consumers & FICTIONAL offices fixtures (`is_official_kseb_data: false`) |
| `GET` | `/api/procedures` | 58 procedure records decoded (`documents` list, `steps` list, `requirements_text` from `application_requirements_text`, fee flags, `source_url`) |
| `POST` | `/api/session/start` | Creates backend `conversation_sessions` session (`session_key`, `state="GREETING"`) |
| `POST` | `/api/session/message` | `{session_key, text, input_mode?, wantAudio?}` — Malayalam text turn through engine |
| `POST` | `/api/session/action` | `{session_key, action, value?, ...}` — chip/card action (`choose_category`, `choose_subcategory`, `confirm_final`, `save_guidance`, `select_office`, `edit_slot`, `new_topic`, `emergency`, `human_support`, `classify_category_by_ordinal`, ...) |
| `GET` | `/api/complaints/track?ref=VK-...` | Public tracking → `{ok, result: {...status, history, is_official_kseb_ticket: false, standalone_notice_ml...}}` |
| `GET` | `/api/guidance/track?ref=GD-...` | Public guidance tracking → `{ok, result: {..., official_application_submitted: 0}}` |
| `POST` | `/api/voice/stt` | `{audio_b64, filename?, mimeType?}` → Sarvam `saaras:v4` in live mode; in Mock mode returns honest empty `transcript` + `error_ml` |
| `POST` | `/api/voice/tts` | `{text, voice?}` → Sarvam `bulbul:v3` `audio_b64` in live mode; in Mock mode `audio_b64: ""`, `simulated: true` |
| `POST` | `/api/voice/turn` | `{session_key?, audio_b64?, simulate?, mock_transcript?, wantAudio?}` — if `simulate` is true, uses explicit `mock_transcript` labelled simulated; otherwise transcribes via STT then runs text turn |

### Auth & Dashboard / Admin APIs
| Method | Path | Required Role | Notes |
|---|---|---|---|
| `POST` | `/api/auth/login` | Public | `{username, password}` → `{token, user:{role, section_office_id,...}}` + HttpOnly cookie |
| `POST` | `/api/auth/logout` | Logged-in (or safe no-op) | Destroys token session |
| `GET` | `/api/auth/me` | Logged-in | Returns current user |
| `GET` | `/api/dashboard/summary` | All 3 roles | Scoped automatically (`scoped_office_id` null for Super Admin else own office; `per_office` for Super Admin) |
| `GET` | `/api/dashboard/complaints` | All 3 roles | Filtered to caller's `section_office_id` unless Super Admin; optional `?status=` / `?office_id=` (server still enforces scope) |
| `GET` | `/api/dashboard/complaints/{id}` | All 3 roles | Own office only for Office Admin/Staff (`403` otherwise); includes `consumer` (already verified complaint record), `slots`, `history`, `documents`, `standalone_notice_ml` |
| `POST` | `/api/dashboard/complaints/{id}/status` | All 3 roles | `{status, remarks}` — forward-only, own office only, writes `complaint_status_history` & audit log |
| `GET` | `/api/dashboard/guidance` | All 3 roles | Scoped guidance records |
| `GET` | `/api/dashboard/escalations` | All 3 roles | Scoped escalation records + note (`note_ml`) |
| `GET` | `/api/dashboard/consumers` | All 3 roles | Scoped SYNTHETIC consumers (`synthetic_notice`) |
| `GET` | `/api/admin/rules` | Super Admin | All 90 workflow rules (`required_slots`, `optional_slots`, `doc_guidance` lists, priority labels/ranks) |
| `PUT` (and `POST`) | `/api/admin/rules/{id}` | Super Admin | Edit allowed fields only (`priority_label`, `priority_rank`, `required_slots`, `optional_slots`, `doc_guidance`); `403` on scope flags |
| `POST` | `/api/admin/procedures/{id}` | Super Admin | Edit KB fields (`description_ml`, `documents_json` or list, `steps_json` or list, `fee_text`, `fee_is_verified`, `source_url` etc.); verifies https URL when marking fee verified; stamps `last_verified_date` |
| `GET` | `/api/admin/users` | Super Admin | Lists users (no password hashes exposed) |
| `GET` | `/api/admin/audit` | Super Admin | Audit log entries (`action`, `actor_username`, `actor_role`, `details_json`, `created_at`) |
| `GET` | `/api/admin/sessions` | Super Admin | Recent conversation sessions |

---

## 10. Running the Tests

Tests live in `tests_platform/` and use **temporary SQLite files** (`tempfile.TemporaryDirectory`) — they never touch `data/voice2kseb.db` or your dev database.

Run all tests with Python's built-in `unittest` (no pytest needed):

```bash
python -m unittest discover -s tests_platform -v
```

What is covered (41 tests, including the 112-case benchmark):
- **Classifier benchmark (`test_classifier_bench.py`):** 112 Malayalam + Manglish cases covering all 19 official categories, subtype-vs-generic distinctions (Billing/SADS/Solar/Grievance/Theft/Misconduct generic text → asks exact subtype `sub=None`), consents, emergency phrasing, and #11 non-immediate hazard NOT flagged as immediate `emergency=True`.
- **Engine flows (`test_engine_flows.py`):** Group A full flow + 5-digit wrong number rejection + 13-digit privacy (name not leaked) + wrong-name rejection + SIMULATED match + connection confirm + slots + final confirm + office from consumer + duplicate prevention (0 extra rows); Group B public street light no-CN keyword office routing (Dharmadam → office 2); #11 non-immediate hazard `hazard_report` vs injury escalation (`0` complaint for injury); emergency override from **all 13 states** with `is_verified=0` bypass proof + Category 10 chip click; human support channels & no-call-transfer honesty; all 51 guidance subs → `save_guidance` → `official_application_submitted=0` and 0 complaints; 4 consent subs `CONSENT_POSITION_NOTE_ML` & unverified fee; exact 90-sub routing matrix `{group_a: 17, group_b: 20, guidance: 51, cat10: 1, cat11: 1}`.
- **Mapping & seed (`test_mapping_and_seed.py`):** exact 19 verbatim names (`FREQUENT INTERRRUPTION` spelling), 90 sub rows (87 named + 3 placeholders at #10/#11/#15), 17/20/51 distribution, consent rules, 6 fictional offices, 24 synthetic consumers, 58 procs (6 verified fees with `wss.kseb.in` URLs, 0 verified processing times), 15 tables & `PRAGMA integrity_check`/`foreign_key_check`, idempotent double-bootstrap, 13 users / 3 roles auth, launcher refuses legacy DB.
- **AI honesty (`test_ai_honesty.py`):** Mock STT from audio returns `""` never fabricated words, explicit mock labelled simulated, Mock TTS `audio_b64 == ""`, `clean_for_speech` rules, LLM helper never calls Sarvam client in mock mode, launcher preserves custom rule edits unless `--force-reseed` is passed.
- **HTTP, RBAC & UI (`test_http_rbac_ui.py`):** static UI offline-safety & inline JS `node --check` (when Node is installed), public endpoints & taxonomies, Group B & #11 & guidance & emergency via real HTTP calls + Track endpoints, Mock STT/TTS honesty over HTTP, 3-role office-isolation (`403` cross-office reads and updates for `sec1_admin` & `sec1_staff`, `sec2_admin` cannot read office 3, `section_office_id` checked on all lists & summary), forward-only status updates (`200` forward, `409` backward, `400` invalid label, history recorded), KB/rules Super Admin restrictions (`403` on routing flags even for Super Admin, `403` for Office Admin), non-https source rejected when marking fee verified, keep-alive persistent-socket body-drain regression test.

An additional end-to-end **jsdom browser DOM click-through** (clicks real DOM buttons & cards across Group A, Group B, Catalog, Track, guidance, #11 hazard, SOS, 3 dashboards & all tabs/modals with `jsdom` + live Python HTTP server) was also run during development with zero JS runtime errors.

---

## 11. Exact 15 Required Table Names (`REQUIRED_TABLES` in `schema.py`)

`section_offices`, `consumers`, `complaint_categories`, `complaint_subcategories`, `complaint_workflow_rules`, `complaints`, `complaint_documents`, `conversation_sessions`, `conversation_messages`, `complaint_status_history`, `office_users`, `admin_users`, `guidance_records`, `escalation_records`, `official_procedure_references`.

(Supporting tables `auth_sessions`, `audit_logs`, and `schema_migrations` are also created for secure sessions, audit logging, and migration tracking — 18 non-internal SQLite tables in total; all 15 `REQUIRED_TABLES` are verified on bootstrap.)

---

## 12. Project Layout

```
Voice2KSEB/                        (branch arena/53c0e485-voice2kseb)
├── Voice2KSEB_Complaint_Mapping.xlsx   # Authoritative Excel Master Mapping (untracked originally, committed here)
├── run_platform.py                    # One-command Windows-friendly launcher (stdlib-only in Mock mode)
├── requirements-sarvam.txt            # Optional sarvamai SDK for live voice (Mock mode needs nothing)
├── PLATFORM_README.md                 # This documentation (legacy README.md is NOT modified)
├── .gitignore                         # Updated to ignore data/*.sqlite3*, __pycache__, .env
├── tests_platform/                    # unittest test suite (temp DBs only)
└── kseb_platform/                     # Standalone platform package
    ├── config.py                      # Paths, model names (saaras:v4, bulbul:v3, sarvam-105b-conversations), constants
    ├── xlsx_reader.py                 # Pure-Python xlsx reader (stdlib zipfile+xml — openpyxl not needed!)
    ├── schema.py                      # 15-table SQLite DDL, indexes, connect(), init_db()
    ├── seed.py                        # Seed from Excel mapping + 6 fictional offices + 24 synthetic consumers
    ├── auth.py                        # PBKDF2 passwords, token sessions, RBAC decorators/helpers, demo users
    ├── classifier.py                  # Malayalam + Manglish deterministic classifier & keyword matcher
    ├── workflow.py                    # 13-state machine transitions + invariants (rule_allows_registration)
    ├── workflow_slots.py              # 9 slots labels, slot extraction/prompting helpers
    ├── procedures.py                  # Guidance bundles (docs, steps, fees, honesty footer, consent overrides)
    ├── complaints.py                  # Ticket creation, guidance records, escalations, status transitions
    ├── verification.py                # 13-digit extraction, validation, SIMULATED demo-DB name/locality match
    ├── procedures_data.py             # Curated Malayalam procedure KB data & verified-fee source references
    ├── ai.py                          # SarvamGateway (STT/TTS/LLM helper + clean honest mock)
    ├── engine.py                      # Orchestrates conversation turns & button actions -> build_result
    ├── server.py                      # HTTP server on stdlib (ThreadingHTTPServer), JSON API & static UI
    └── web/
        └── index.html                 # Entire UI (HTML + CSS + JS inline, Malayalam-first)
```
