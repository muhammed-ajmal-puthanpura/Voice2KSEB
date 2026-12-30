# Voice2KSEB — Standalone Backend & DB for Samvaad Voice Agent

You already built the voice agent on **Samvaad** (Sarvam). It speaks like a human and handles the conversation.
This folder is **only the backend + database** it talks to. It has **nothing to do with `kseb_platform/`** and **never touches `data/voice2kseb.db`**.

- **Language/stack:** Python 3.10+ backend (`http.server`).
  - **SQLite mode (default)** uses Python's built-in `sqlite3` — **zero `pip install` needed**.
  - **MySQL 8 mode** (`--mysql` or `SAMVAAD_DB_BACKEND=mysql`) uses **`mysql-connector-python`** (one `pip install`) and connects to your local database **`kseb_samvaad`** (port `3306`, `utf8mb4` / `utf8mb4_unicode_ci`).
- **DB file (SQLite default, auto-created):** `samvaad_backend/data/samvaad_backend.sqlite3`
- **Runs as a demo backend:** the `KSEB-10xxx` reference IDs come from this backend's own database (`is_official_kseb_ticket = 0` is stored on every row). They are project reference numbers, **not official KSEB WSS ticket numbers** (official complaints must still go through `wss.kseb.in` / KSEB's official channels).

---

## 1. Run it (zero installs)

### In PowerShell on Windows (note `.\` paths for PowerShell!)
From this repo folder:

```powershell
python run_samvaad_backend.py --port 8090
```
Or if Python is only in `.venv`:
```powershell
& ".\.venv\Scripts\python.exe" ".\run_samvaad_backend.py" --port 8090
```

Options:
- `--port 8090` (default `8090`, or `PORT` env var — so Render/Railway also work out of the box).
- `--db path\to\mydb.sqlite3` (default `samvaad_backend/data/samvaad_backend.sqlite3`).
- `--verbose` (also prints full incoming JSON bodies to your console — backend already saves every body in SQLite!).
- `--api-token MySecret123` (optional auth for `/complaints` — default is **none**).

### Open the live dashboard
Open `http://localhost:8090/` in your browser (or the **Live Preview** URL on port 8090 in Arena).
- Shows complaints arriving during calls and call logs arriving after calls, auto-refreshing every 4 seconds.
- Has two buttons: **🧪 Send Test Complaint** and **🧪 Send Test Call Log** so you can test storage before making a real Samvaad call.

---

## 2. HTTPS requirement (Samvaad will reject `http://` and `localhost`)

Samvaad's cloud servers must be able to reach your URL from the internet.

### Option A — Public HTTPS URL in Arena right now (no tunnel needed!)
This backend is started on port `8090` in Arena. Its public **HTTPS** address is:
```
https://8090-<sandboxId>.e2b.app
```
(The exact `https://…e2b.app` URL is shown in your Arena Live Preview bar — copy that host.)

### Option B — On your Windows PC (use a free HTTPS tunnel)
Keep `python run_samvaad_backend.py --port 8090` running in one PowerShell window. Open a **second** PowerShell window and run one of:

```powershell
# Option 1: ngrok (free account -> https://ngrok.com/download)
ngrok http 8090
```
or
```powershell
# Option 2: Cloudflare Tunnel (no account needed for quick tunnels — https://developers.cloudflare.com/cloudflare-one/connections/connect-networks/downloads/)
cloudflared tunnel --url http://localhost:8090
```
Either prints a public HTTPS URL like `https://abcd-123.ngrok-free.app` or `https://random-words.trycloudflare.com`.
Use **that HTTPS domain** (not `http://localhost:8090`) in Samvaad.

*(Note on `webhook.site`: Samvaad's suggestion to use webhook.site works for pure logging demos, but webhook.site URLs are public pages — avoid sending consumer numbers or real personal details to a public webhook.site bin. Your own backend + DB above keeps data in your SQLite file.)*

---

## 3. Exact settings to enter in Samvaad

Replace `https://YOUR-PUBLIC-HOST` below with your public HTTPS host (no trailing slash).

### 3.1 Call-log webhook (delivered after every call)
Samvaad asks: *"An HTTPS URL... That is it."*

| Setting | Value |
|---|---|
| **Webhook URL** | `https://YOUR-PUBLIC-HOST/webhook/call-logs` |
| **Auth** | None needed — just the URL! |

What our backend does:
- Accepts any JSON body Samvaad POSTs, saves the **complete raw JSON verbatim** in `call_logs.raw_json` plus extracted columns (`phone_number`, `duration_seconds`, `call_status`, `summary`, formatted `transcript_text`, `recording_url`, `external_call_id`).
- Logs receipt in console and on the live dashboard (`/`).
- Safely **deduplicates retried webhooks** with the same `interaction_id`/`call_id` (Samvaad retries failed webhooks — so retry storms never create duplicate rows).
- Returns instantly:
```json
{"ok": true, "received": true, "saved": true, "duplicate": false, "log_id": 1}
```

### 3.2 API tool (agent calls your backend during the call to register a complaint)

| Setting | Value |
|---|---|
| **URL** | `https://YOUR-PUBLIC-HOST/complaints` |
| **Method** | `POST` |
| **Auth** | **None** (by default!) — or `Bearer Token` if you ran with `--api-token <token>` and put that token in Samvaad |

#### What fields to send (tool parameters)
Add these parameter names in Samvaad's API tool parameters panel. **Keep `consumer_number` and `contact_number` type = `string`** (so 13-digit numbers and phone numbers are never mangled).

| Field name in Samvaad | Type | Required in Samvaad? | Example value | Notes |
|---|---|---|---|---|
| `complaint_category` | string | No (either this OR `description` is needed) | `"NO POWER RELATED"` or `"STREETLIGHT RELATED"` | One of the 19 final standard categories below (sent as-is by the agent) |
| `description` | string | No (either this OR `complaint_category` is needed) | `"വീട്ടിൽ മൂന്ന് മണിക്കൂറായി കറന്റ് ഇല്ല"` or `"No electricity at home since morning"` | Caller's problem in short natural words |
| `consumer_number` | string | **No — leave not required!** | `"6000100001"` (demo) or caller's number | Routed to its Section Office via `consumers` table if found; omit for street lights, poles, public lines or when caller doesn't have it |
| `contact_number` | string | No (recommended) | `"9876543210"` | Caller's callback phone number |
| `caller_name` | string | No | `"Muhammed Ajmal"` | Caller's name if they said it |
| `location` | string | No (very useful) | `"Dharmadam, near Govt School"` | Area/landmark so technicians know where |
| `call_id` | string | No | `"{{call_id}}"` or Samvaad's call id variable | Links the complaint to its post-call log! |
| `section_office` | string | No | `"Pinarayi"` (the `section_office_short_name` returned by `/sections/verify`) | **Verified section office from the call** — stored on the complaint and routed to that section first; leave empty when the caller did not know it (routing then works exactly as before) |

Backend also accepts aliases (`category`, `consumerNumber`, `phoneNumber`, `callerName`, `subcategory`, etc.) and stores any extra keys in `extra_json` (plus full raw request in `raw_json`), so nothing Samvaad sends is lost.

**Stored description:** the saved `description` keeps the caller's own words first, followed by a `Received details: …` line with the other details received (category, location, landmark sent separately, caller name, phone, consumer number, and any extra fields like urgency) — so an officer reading only the description in the dashboard/API/MySQL gets the full picture. Details already mentioned in the caller's words are not repeated. Complaints registered before this enrichment get the same treatment automatically once on the next backend startup. The agent's `complaint_details` field is accepted as the description text (alongside `description`/`details`), and `locality`/`phone_number` map to location/contact as usual. **One category only:** the agent sends exactly one of the 19 final categories — registered on the call (tickets): `NO POWER RELATED`, `LINE RELATED`, `POLE RELATED`, `TRANSFORMER RELATED`, `SERVICE WIRE RELATED`, `VOLTAGE RELATED`, `FREQUENT INTERRUPTION`, `METER RELATED`, `STREETLIGHT RELATED`, `BILLING RELATED`; registered as a report (no WSS ticket number): `THEFT RELATED`; emergency hand-off (safety first, then a complaint): `ACCIDENT/EMERGENCY RELATED`, `HAZARD/ACCIDENT RELATED`; guidance only (procedure, documents, where to apply): `NEW CONNECTION AT DOORSTEPS`, `SERVICE AT DOORSTEPS` and its service-request types; inform and redirect, no ticket (the agent never registers these): `DATA CORRECTION`, `SOLAR RELATED`, `GRIEVANCE ON SERVICE REQUEST`, `MISCONDUCT BY EMPLOYEES` — and the backend stores the name as-is. If an older/free-form name ever arrives (`Meter Complaint`, `NO POWER`, …), it is mapped to the one matching standard category at registration using the category/subcategory/details received, with the original wording kept as the complaint's `subcategory`; complaints already stored under free-form names are mapped the same way automatically once on the next backend startup. **Theft reports:** connection theft sends the verified `consumer_number` (routes by consumer master / agent section); line/post theft sends location only — a `THEFT RELATED` report without a consumer number still registers (see §4.5), with a console WARNING and a `theft_without_consumer_number` flag in `extra_json`.

**Response example to paste into Samvaad's tool response/return example box:**
```json
{"complaint_id": "KSEB-10001", "status": "registered"}
```
Success always returns HTTP `200` with **exactly** `{"complaint_id": "...", "status": "registered"}`.

**Instruction line to paste into Samvaad agent's prompt / tool description (English):**
> After calling the `/complaints` tool and receiving `"status": "registered"`, read the `complaint_id` value to the caller clearly and naturally as their reference number (for example, "KSEB-10 001"). Do not invent or change the reference number; use only what the tool returned.

**Malayalam version for the agent prompt:**
> കോമ്പ്ലെയിന്റ് ടൂൾ വിളിച്ച ശേഷം ലഭിക്കുന്ന `complaint_id` മൂല്യം കോളറുടെ റഫറൻസ് നമ്പറായി വ്യക്തമായി വായിച്ച് പറഞ്ഞുകൊടുക്കൂ. സ്വന്തമായി റഫറൻസ് നമ്പർ ഉണ്ടാക്കരുത് — ടൂൾ തന്ന മൂല്യം മാത്രം പറയുക.

---

## 4. Follow-up status tool (repeat callers) & bonus endpoints

### 4.1 Follow-up Status Tool — `GET` or `POST /complaints/status` (Auth: None)
Callers who already complained and call back asking *"എന്റെ പരാതിയുടെ സ്ഥിതി എന്താണ്?"* use this tool.

| Setting in Samvaad | Value |
|---|---|
| **Tool URL** | `https://YOUR-PUBLIC-HOST/complaints/status` (use `http://` only for local tests — Samvaad cloud requires HTTPS) |
| **Method** | `POST` (recommended — `GET` works too!) |
| **Auth** | **None** |
| **Content-Type** | `application/json` (if POST) |

**Body parameters (send whichever the caller gave — never both required):**
- `ref_number` (string) — the complaint reference (`"KSEB-10001"`). `complaint_id` is also accepted as an alias.
- `consumer_number` (string) — caller's consumer number; returns the **most recent complaint** for that consumer.

**Response — `found = true` example (always HTTP `200`):**
```json
{
  "ok": true,
  "found": true,
  "complaint_id": "KSEB-10001",
  "ref_number": "KSEB-10001",
  "status": "in_progress",
  "status_label": "In Progress",
  "consumer_number": "6000100001",
  "complaint_category": "NO POWER RELATED",
  "location": "Thalassery North",
  "section_office_id": 1,
  "section_office_code": "SEC-01",
  "section_office_name": "Thalassery North Section",
  "matched_by": "ref_number",
  "message_for_caller": "Your complaint KSEB-10001 for NO POWER — Work on it is currently in progress. It is handled by Thalassery North section office."
}
```
- `status` values come straight from the DB, reflecting any manual update made by Section Officers: `registered`, `assigned`, `in_progress`, `resolved`, `closed` (with human-readable `status_label`).
- **Not-found is also HTTP `200`** with `"found": false` and a polite `message_for_caller` — so Samvaad speaks a graceful line instead of failing the tool call.

**Prompt instruction to give Samvaad's agent for follow-up calls (English):**
> When a caller asks about the status of an earlier complaint, ask for their reference number (`KSEB-...`) or consumer number and call the status tool (`/complaints/status`) with `ref_number` or `consumer_number`. Speak the `message_for_caller` field naturally in Malayalam. If `found` is `false`, tell the caller politely that no complaint was found for that number and ask them to check it once more.

**Malayalam version:**
> മുൻപ് പരാതി നൽകിയവർ പരാതിയുടെ സ്ഥിതി ചോദിച്ചാൽ, റഫറൻസ് നമ്പർ (`KSEB-...`) അല്ലെങ്കിൽ കൺസ്യൂമർ നമ്പർ ചോദിച്ച് `message_for_caller` എന്ന വില മലയാളത്തിൽ സ്വാഭാവികമായി വായിച്ച് പറയുക. റഫറൻസ് നമ്പർ ഉണ്ടെങ്കിൽ `ref_number` ആയിട്ടും കൺസ്യൂമർ നമ്പർ ഉണ്ടെങ്കിൽ `consumer_number` ആയിട്ടും ടൂളിലേക്ക് അയക്കുക.

### 4.2 Consumer Master Validation Lookup — `GET` or `POST /consumers/lookup` (Auth: None)
For the voice agent to **look in the DB and validate `consumer_name` and `phone`** before registering a complaint. Works on your live database (`consumers` table in MySQL or SQLite):
- URL: `https://YOUR-PUBLIC-HOST/consumers/lookup` (use your public Cloudflare tunnel `https://<...>.trycloudflare.com` host, never `localhost`).
- Method: `GET` with query parameter(s), or `POST` with JSON body. `Content-Type: application/json` for POST body.
- Auth: **`None`** — no token, key or login required.

**Ways to pass the caller's detail (all values type `string`):**
| What the caller gives | How to send it (examples) | What it matches in `consumers` |
|---|---|---|
| **Full consumer number** | `?consumer_number=6000500003` or `{"consumer_number":"6000500003"}` | Exact `consumer_number` |
| **Last 5 digits of consumer number** | `?last5=00003` (or `last_five`) — OR just pass a short 4–6 digit value in `consumer_number` (`{"consumer_number":"67890"}`) | `consumer_number` ending with those digits |
| **Phone number** | `?phone=9440050003` or `{"phone":"9440050003"}` (also accepts `phone_number` / `contact_number`; handles `+91`, spaces, hyphens and Malayalam numerals) | `consumers.phone` |
| **Extra area filter (optional)** | Add `&area=Pinarayi` or `"area": "Pinarayi"` | Narrows multiple last-5 matches down to 1 consumer in that section/office area |

**Returned fields:**
- Every match includes **`consumer_name`**, **`phone`** (also duplicated as **`phone_number`** for convenience), `consumer_number`, `last5`, `area`, `section_office_id`, `section_office_code`, `section_office_name`, and `section_office_short_name` (clean office name without the trailing `Section`, best for speaking to callers).
- **Exactly 1 match (`match_count = 1`):** `found: true`, `verified: true`, `multiple_matches: false` and the fields directly at the top level of the response.
  Example (`GET /consumers/lookup?phone=9440050003`):
  ```json
  {
    "ok": true, "found": true, "verified": true, "multiple_matches": false, "match_count": 1, "matched_by": "phone",
    "consumer_number": "6000500003", "last5": "00003", "consumer_name": "Suresh Kumar A.",
    "phone": "9440050003", "phone_number": "9440050003", "area": "Kadirur",
    "section_office_id": 5, "section_office_code": "SEC-05",
    "section_office_name": "Pinarayi Section", "section_office_short_name": "Pinarayi",
    "created_at": "2026-12-22T10:25:09Z",
    "message_for_caller": "Consumer confirmed: consumer name is Suresh Kumar A., area Kadirur, under Pinarayi section office (consumer number 6000500003)."
  }
  ```
- **More than 1 match** (common for last 5 digits like `00003`, because multiple people can share last-5 digits): `found: true`, `verified: false`, `multiple_matches: true`, `match_count` (e.g. `6`), and a `matches` list (each with its own `consumer_name`, `phone`, `area`, `consumer_number`). Top-level `consumer_name`/`phone` are omitted so the agent does **not** accidentally confirm one wrong person — `message_for_caller` politely asks the caller for their full consumer number, area, or phone number.
- **No match:** Always **HTTP 200 OK** (never 404!) with `found: false`, `verified: false` and a polite `message_for_caller`.
- **Agent rule:** Confirm details only when `found == true` **and** `verified == true`. Once validated (even via `last5` or `phone`), pass the returned full **`consumer_number`** into `POST /complaints` (along with the verified `section_office` from `/sections/verify` when known) — the backend routes the complaint to that section, falling back to the consumer's `section_office_id`.
- Seeded rows note: all 60 seeded consumers (real names, e.g. `Suresh Kumar A.` for `6000500003`) already have phone numbers (`SEC-01` `9440010001`…`9440010010`, `SEC-02` `9440020001`…, up to `SEC-06` `9440060010`), visible in the **Consumers & Mapping → Consumer Master Records** table (**Phone** column). You can also try it live in that tab's **Agent DB Validation Lookup** tester card.

### 4.3 Duplicate Complaint Check — `GET` or `POST /complaints/duplicate-check` (Auth: None)

**Call this BEFORE `POST /complaints`** whenever a caller reports an outage or public issue **without a consumer number**. It searches existing complaints by location + category, then compares the registration time (configurable window, default **6 hours**; set `SAMVAAD_DUPLICATE_WINDOW_HOURS=7` on the server for 6–7h as deployed) and the **latest status read fresh from the database**:

| Decision | Condition | Agent action |
|---|---|---|
| **A** `duplicate_active_within_window` | Match within window, status Pending/Assigned/In Progress | Do **not** register. Tell the caller it is already reported and being attended to; give `existing_complaint_id`. |
| **B** `previous_resolved_recent_confirm_new` | Match within window, status Resolved/Closed | Ask: *"A previous complaint was marked resolved. Are you reporting that supply has been interrupted again?"* If yes, register with `"confirm_new_issue": true`. The resolved complaint is never modified. |
| **C** `duplicate_active_older_flagged` | Older than window, still active | Do not register another complaint. Tell the caller it is still being attended to (give the ref); the existing complaint is automatically **flagged for follow-up** (counter + history remark). |
| **D** `previous_resolved_older_new_issue_ok` | Older than window, Resolved/Closed | Proceed with normal registration as a new complaint. |
| `possible_duplicate_uncertain_location` | Only a weak/generic place overlap | Ask for the exact place + nearby landmark, then call again. Never suppresses registration by itself. |
| `no_duplicate_new_issue_ok` | No match (or only Cancelled matches) | Proceed with normal registration. |

- URL: `https://YOUR-PUBLIC-HOST/complaints/duplicate-check` (Auth: **None**). Params: `location` (+ optional `landmark` — street-light checks match the **exact** location/landmark, so different street lights in one locality are never merged), `complaint_category`, `description`, optional `consumer_number`, `confirm_new_issue`.
- Response highlights: `is_duplicate`, `register_new_complaint`, `confirm_with_caller`, `scenario` (`A`/`B`/`C`/`D`), `existing_complaint_id`, `existing_status`/`existing_status_label` (Pending = registered, Assigned, In Progress, Resolved, Closed, Cancelled), `age_hours`, `window_hours`, `matches[]`, and speakable `message_for_caller` + `message_for_caller_ml` (Malayalam) — speak the Malayalam one naturally.
- Location matching is fuzzy in the same way as the maintenance area filter: both sides are normalized and phonetically folded (wide Malayalam-English sound-alike set: k/g, t/d incl. th/t & dh/d, p/b/v/w, ch/j, s/sh, l/zh, n/ng; vowels o/oo/u, i/ee, a/aa, ai/ey; doubled letters single-or-double — so combined variants like "Peravoor"→"Perapur" fold equal), locality tokens differing only slightly are paired greedily at at least 80% similarity (`SAMVAAD_FUZZY_AREA_THRESHOLD`, default 80) — so a caller saying "Pinnarayi" matches a stored "Pinarayi temple road" and "Lokeshwaram" matches "Logeshwaram" — with whole-string/area similarity backstops (at least 85%, at least 90% for street lights) for merged spellings. A different nearby locality stays below threshold, and vague generic overlaps (e.g. just "Thalassery") stay "uncertain" so the agent asks for an exact landmark instead of suppressing. The same fuzzy matching also protects `POST /complaints` registration (Scenarios A/C) inside its transaction.
- Safety net: `POST /complaints` itself also runs this check (same transaction/lock) for no-consumer-number outage/street-light reports — Scenarios A/C return the existing reference instead of creating a row, so simultaneous duplicate calls collapse to one complaint. Reports **with** a consumer number are never suppressed at registration.

### 4.4 Scheduled Maintenance Lookup — `GET` or `POST /maintenance/lookup` (Auth: None)

Section Officers plan maintenance/shutdowns from the dashboard's **Scheduled Maintenance** screen; records are stored in the `scheduled_maintenance` table (UUID `id`, `section_id` → `section_offices`, `created_by` → `officer_users`, title/description/affected area, start/end, status `scheduled|ongoing|completed|cancelled`). The table is auto-created on startup on existing databases — nothing to migrate by hand.

- URL: `https://YOUR-PUBLIC-HOST/maintenance/lookup` (same public HTTPS host as the tools above; Auth: **None**).
- Params (query or JSON body): `area` (or `affected_area`/`location`), `section_id`/`section_office_id` (1–6 or `SEC-02`), `date` (`YYYY-MM-DD`, matches maintenance overlapping that day), `status`, `q`, `limit`.
- Response: HTTP 200 always — `found`, `maintenance` (next/current record or `null`), `maintenances` list, and a speakable `message_for_caller` (e.g. *"Scheduled maintenance: Feeder shutdown in Logeshwaram (Thalassery North), from 05 Jan 2027, 10:00 AM to 05 Jan 2027, 12:30 PM. Status: Scheduled."*). Cancelled records are hidden unless `status=cancelled` is asked for; by default only not-yet-ended `scheduled`/`ongoing` records are returned. **Area matching is fuzzy**: names are normalized (lowercase/trim/collapse spaces) and sound-alike letters folded (wide Malayalam-English sound-alike set: k/g, t/d incl. th/t & dh/d, p/b/v/w, ch/j, s/sh, l/zh, n/ng; vowels o/oo/u, i/ee, a/aa, ai/ey; doubled letters single-or-double — so combined variants like "Peravoor"→"Perapur" fold equal), then accepted at at least 80% similarity — so a caller saying "Lokeshwaram" matches stored "Logeshwaram", while a different nearby locality does not (threshold clamped 75–95 via `SAMVAAD_FUZZY_AREA_THRESHOLD`, default 80). The same fuzzy matching is used in `/consumers/lookup` area narrowing and `/complaints/duplicate-check` location matching.
- `GET /maintenance` returns the same filtered list without the single-record `maintenance` field.
- Agent rule: when a caller asks "when is the current off / is there maintenance in my area?", call this tool with the caller's area (or validated consumer's section office) and speak `message_for_caller`.

### 4.5 Section Office Verify — `POST /sections/verify` (Auth: None)
Before registering, the agent asks the caller for their section office (in English letters) and verifies it here. The spoken name is fuzzy-matched against the `section_offices` table (codes `SEC-01`…`SEC-06`, full/short names, `area_text` and keywords): case/spaces/punctuation are normalized and sound-alike letters folded (wide Malayalam-English sound-alike set: k/g, t/d incl. th/t & dh/d, p/b/v/w, ch/j, s/sh, l/zh, n/ng; vowels o/oo/u, i/ee, a/aa, ai/ey; doubled letters single-or-double — so combined variants like "Peravoor"→"Perapur" fold equal), so *"thalassery norht"* verifies to Thalassery North while an unrelated town does not match.

- URL: `https://YOUR-PUBLIC-HOST/sections/verify` (same public HTTPS host as the tools above; Auth: **None**; `/api/sections/verify` also works).
- Request body: `{"section_name": "spoken section name", "area": "locality (optional)"}` — **when `area` is reported it must fall under the verified section**: the area is resolved against the same table (exact area/keyword, area phrase containing a covered locality, then fuzzy — so *"Lokeshwaram"* counts under Thalassery North). If the area is under a different section (or under none), the result is `found: false`, `match_type: "none"`, empty short name, with a `message_for_caller` like *"Section office not confirmed: Thalassery North does not cover Dharmadam."* — e.g. `{"section_name": "Thalassery North", "area": "Dharmadam"}` is **not** verified, while the same area with `"Thalassery South"` verifies exactly. With no `area`, the section name alone decides.
- Response (HTTP 200 always; keys exactly these): `found` (bool), `section_office_short_name` (canonical short name to send back as `section_office` on `POST /complaints`, empty when not found), `match_type` (`"exact"` clean match | `"fuzzy"` close match | `"none"` nothing close), `message_for_caller` (speakable confirmation).

```json
{"found": true, "section_office_short_name": "Pinarayi", "match_type": "exact", "message_for_caller": "Section office confirmed: Pinarayi section."}
```

```json
{"found": false, "section_office_short_name": "", "match_type": "none", "message_for_caller": "Section office not confirmed. Please tell me your section office name once more."}
```

- Sections in the table right now (short name ↔ code): **Thalassery North** (SEC-01), **Thalassery South** (SEC-02), **Tellicherry Seaport** (SEC-03), **Anjarakandy** (SEC-04), **Pinarayi** (SEC-05), **Peravoor** (SEC-06) — each also matches its areas (e.g. Dharmadam → Thalassery South, Beach Road → Tellicherry Seaport).
- Agent rule: when `found` is true, send `section_office_short_name` as `section_office` on every `POST /complaints`; the backend stores it on the complaint and routes it to that section first. When `found` is false (including the area-not-covered case), register without `section_office` and let the backend route as before — never block the call on this question.

### 4.6 Other endpoints
| Method & path | Purpose | Auth |
|---|---|---|
| `GET /complaints/KSEB-10001` or `GET /complaints/lookup?complaint_id=KSEB-10001` | Raw complaint JSON | None |
| `GET /complaints` | List recent complaints (`?limit=50`) | None |
| `GET /call-logs` | List recent call logs with raw JSON | None |
| `GET|POST /complaints/duplicate-check` | Smart duplicate check before registering no-consumer-number complaints (time + latest-status decisions A–D) | None |
| `GET|POST /maintenance/lookup` | Public upcoming scheduled-maintenance lookup for the voice agent (`message_for_caller`) | None |
| `POST /sections/verify` | Fuzzy-verify a caller-spoken section office name (`found`, `section_office_short_name`, `match_type`, `message_for_caller`) | None |
| `GET /health` | Health + counts (`db_backend`: `"sqlite"` or `"mysql"`, `consumers_count`, `scheduled_maintenance_count`) | None |
| `GET /` or `/officer` | Section Officer Dashboard (incl. **Consumers & Mapping** tab) | Login in UI |
| `GET /tester` | Raw API & webhook tester page | None |

---

## 5. Put this backend on its OWN branch on your GitHub (from your PC)

Inside Arena, this session must stay on `arena/53c0e485-voice2kseb`. Everything for this standalone backend is in just **two paths**: `samvaad_backend/` and `run_samvaad_backend.py` (plus `tests_platform/test_samvaad_backend.py` for its tests).

To create a clean new branch on your own PC that contains **only this standalone backend** (branched straight off `main`):

```powershell
git fetch origin
git checkout -b samvaad-backend-only origin/main
git checkout origin/arena/53c0e485-voice2kseb -- samvaad_backend run_samvaad_backend.py tests_platform/test_samvaad_backend.py
git commit -m "Add standalone backend and SQLite DB for Samvaad voice agent"
git push -u origin samvaad-backend-only
```

Your branch name is your choice (`samvaad-backend-only`, `voice-agent-backend`, etc.) because those commands run in your own terminal on your PC.

Run the backend tests with plain stdlib:
```powershell
python -m unittest discover -s tests_platform -p "test_samvaad_backend.py" -v
```


---

## 👷 Section Officer Dashboard (`/` or `/officer`)

A real login-protected desk for Section Officers to **find** complaints coming from your Samvaad voice agent, see caller details + linked call transcripts, and update status / staff / section office.

**Included UI features (offline-ready — no CDNs/fonts required):**
- Modern dark sidebar navigation with section office shortcuts and live queue counters (`badges` in `/api/officer/dashboard`), plus clean one-click demo login cards.
- Clickable summary KPI cards (Total / Registered / Assigned / In Progress / Resolved / Closed) that filter the table, instant debounced search (press `/` to focus the search box, `Esc` to close the drawer), status & category filters with removable filter chips, and an **Export CSV** button (UTF-8 BOM so Malayalam opens cleanly in Excel).
- Slide-over detail drawer with queue **Prev / Next** navigation (`3/16` counter), quick one-click status buttons, staff assignment & remarks form, **Call Transcript** tab showing Malayalam conversation bubbles (Samvaad Voice Agent vs Caller) + AI call summary + recording link (when present), and **Raw Data** tab with one-click copy.
- Auto-refreshes silently every 15 seconds (pauses while the detail drawer is open so editing is never interrupted), loading skeletons, and responsive layout for laptops (1366px), desktops and mobile phones.

### Demo logins (passwords hashed in DB; change before any real use)

| Username | Password | Role & Section Office | What they see |
|---|---|---|---|
| `admin` | `admin123` | **Supervising Officer** (All offices) | All 6 section offices + Unassigned pool, office filter dropdown, can assign/reassign any complaint to any section office |
| `sec1` | `kseb123` | Section Officer — **SEC-01 Thalassery North** (Thalassery North, Logeshwaram, Neerkunnam) | Only own section office + Unassigned pool (to claim) |
| `sec2` | `kseb123` | Section Officer — **SEC-02 Thalassery South** (Thalassery South, Dharmadam, Chokli Road, Pokkunnu) | Only own section office + Unassigned pool |
| `sec3` | `kseb123` | Section Officer — **SEC-03 Tellicherry Seaport** (Tellicherry, Beach Road, Fort Road, Seaport) | Only own section office + Unassigned pool |
| `sec4` | `kseb123` | Section Officer — **SEC-04 Anjarakandy** (Anjarakandy, Kannavam, Mambalam) | Only own section office + Unassigned pool |
| `sec5` | `kseb123` | Section Officer — **SEC-05 Pinarayi** (Pinarayi, Keezhallur, Kadirur) | Only own section office + Unassigned pool |
| `sec6` | `kseb123` | Section Officer — **SEC-06 Peravoor** (Peravoor, Kanichar Road, Koottupuzha Road) | Only own section office + Unassigned pool |

### How office assignment works for Samvaad complaints (agent-verified section first!)
1. Samvaad calls `POST /complaints` with `Auth: None` and gets back **only** `{"complaint_id": "KSEB-...", "status": "registered"}` — exact response unchanged! (`is_official_kseb_ticket` stays `0` in the DB.)
2. **Step 0 — Agent-verified section:** if `section_office` is passed and resolves (exact/fuzzy, same matching as `/sections/verify` — short name, full name, or code like `SEC-03`), the complaint is routed to **that section office** and the sent text is stored on the complaint (`section_office` column + `Section Office:` in the stored description). Unrecognised text is kept but routing falls through to the steps below — never rejected. Empty/absent `section_office` = routing exactly as before.
3. **Step A — Consumer Number lookup:** if `consumer_number` is passed and exists in the `consumers` master table, the complaint is routed to **that consumer's `section_office_id`** (this wins even if `location` text mentions another town). Malayalam numerals (`൬൦൦...`) and spaces/hyphens are normalized automatically.
3. **Step A2 — Caller phone lookup:** if `consumer_number` was missing or not in `consumers`, it checks whether `contact_number` matches a phone number in the `consumers` master table, and routes to that consumer's office.
4. **Step B — Area / locality keywords (English + Malayalam):** checks `location` (also accepts `address`, `area`, `place`, `locality`, `landmark`, `ward`, `panchayat`, `village`, `town`) and then `description`:
   - **Specific locality wins first** (`officer_db.SPECIFIC_AREA_KEYWORDS` + `area_text` towns in `section_offices`):
     - `SEC-01` Thalassery North: `Thalassery North`, `Logeshwaram`, `Neerkunnam`, `Palayam`, `തലശ്ശേരി വടക്ക്`, `ലോഗേശ്വരം`, `നീർക്കുന്നം`, `പാളയം`
     - `SEC-02` Thalassery South: `Thalassery South`, `Dharmadam`, `Chokli`, `Pokkunnu`, `ധർമ്മാടം`, `ചോക്ലി`, `പൊക്കുന്ന്` (so `"Dharmadam, Thalassery"` correctly goes to **SEC-02**, not SEC-03!)
     - `SEC-03` Tellicherry Seaport: `Tellicherry/Thalassery Seaport`, `Port Road`, `Beach Road`, `Fort Road`, `Tellicherry Town`, `Thalassery Town` (`തലശ്ശേരി നഗരം`)
     - `SEC-04` Anjarakandy: `Anjarakandy`, `Kannavam`, `Mambalam` (`അഞ്ചരക്കണ്ടി`, `കണ്ണവം`, `മാമ്പലം`)
     - `SEC-05` Pinarayi: `Pinarayi`, `Keezhallur`, `Kadirur` (`പിന്നറായി`, `കീഴല്ലൂർ`, `കാദിരൂർ`)
     - `SEC-06` Peravoor: `Peravoor`, `Kanichar`, `Koottupuzha` (`പേരാവൂർ`, `കാനിച്ചാർ`, `കൂട്ടുപുഴ`)
   - **Generic town names last:** plain `"Thalassery"` / `"Tellicherry"` / `"തലശ്ശേരി"` / `"തലശേരി"` go to `SEC-03` (its `area_text` includes Thalassery/Tellicherry Town).
5. **Step C — Unassigned Pool:** only if none of the above match (e.g., a location outside these 6 demo areas and an unmapped consumer number), `section_office_id` is saved as `NULL` (**Unassigned Pool**) — a complaint is **never rejected** because a consumer number is missing or unknown. `admin` (`super_admin`) also has an **"Auto-route Unassigned"** button on the Unassigned Pool filter bar (`POST /api/officer/route-unassigned`) that re-checks all currently unassigned complaints against the current `consumers` master table, phone numbers, and updated area keywords — useful after adding real consumers via CSV!
5. Section officers **only** see/update complaints in their own section office (`section_office_id = their office`, plus viewing/claiming from the Unassigned pool) — enforced in SQL and API, not just hidden in HTML. Only `admin` (`super_admin`) can reassign a complaint to any other section office.

### Consumers & Mapping tab (in `/officer` dashboard)
Click **Consumers & Mapping** in the left sidebar (or the pill above the queue):
- **Consumer Cheat-Sheet** — 60 consumers with real names are pre-seeded automatically (`is_demo=1` internal flag, realistic Kerala names, 10 per section office; e.g. `6000500003` = Suresh Kumar A., Pinarayi). On an existing database created with the old `Demo Consumer X-YY` / `X Demo Section` labels, startup automatically renames those seeded rows to the real names (names you edited manually are kept):
  - `SEC-01` (Thalassery North): `6000100001` … `6000100010`
  - `SEC-02` (Thalassery South): `6000200001` … `6000200010`
  - `SEC-03` (Tellicherry Seaport): `6000300001` … `6000300010`
  - `SEC-04` (Anjarakandy): `6000400001` … `6000400010`
  - `SEC-05` (Pinarayi): `6000500001` … `6000500010`
  - `SEC-06` (Peravoor): `6000600001` … `6000600010`
  Click any blue number to run a follow-up lookup for it, or click **Test log** to send a test `POST /complaints` with that consumer and see which office receives it.
- **Follow-up Status Checker** — right on the dashboard, try `/complaints/status` by ref number or consumer number (calls the same Auth-None endpoint Samvaad will call, so you see the exact JSON Samvaad gets after officer updates!).
- **Add/Edit & CSV Upload permissions:**
  - **`admin` (Supervising Officer)** can add/edit/delete consumers using the form or CSV upload/paste, and download the CSV template.
  - **Section officers (`sec1`..`sec6`)** get a **read-only view of their own office's consumers only** (server-enforced — `?office_id=` cannot override it) and can view their own cheat-sheet. Server returns HTTP `403` for any consumer write attempt from section officers.
  - **CSV format** (first row must be the header; extra/optional columns are ignored safely — **no lineman/WhatsApp/rewards fields anywhere**):
    ```csv
    consumer_number,consumer_name,section_office_id,area,phone
    6111000001,Anu Prakash,1,Logeshwaram,9847000001
    ```
    - Required columns: `consumer_number` (digits/letters, spaces & hyphens ignored) and **office** via any of these column names:
      - `section_office_id` = `1` to `6`, **OR**
      - `section_office` / `office` = `SEC-01`..`SEC-06` **or** office name like `Pinarayi` / `Thalassery North` (`Thalassery North Section` also works).
    - Optional columns: `consumer_name` (or `consumerName`/`name`), `area` (`location`), `phone` (`contact_number`).
    - Re-uploading an existing `consumer_number` **updates** its name/office/area instead of duplicating. Import report shows `created`, `updated`, `skipped` and friendly `errors` for bad rows (good rows still import!).
    - Deleting a consumer from the master list never deletes complaints already logged for that consumer.

### Officer API endpoints for consumers (require Bearer token)
- `GET /api/officer/consumers?office_id=&q=` — scoped consumer list + `demo_consumer_sheet` (admin sees all/filter by office; section officers only their own office).
- `POST /api/officer/consumers` (`super_admin` only) — `{consumer_number, consumer_name, section_office_id (or section_office/office), area?, phone?}` (creates or updates).
- `POST /api/officer/consumers/import` (`super_admin` only) — `{csv: "<csv text>"}` or `{rows: [...]}`.
- `POST /api/officer/consumers/delete` (`super_admin` only) — `{consumer_number}`.

---

## 🗄️ MySQL 8 Setup, Self-Test & One-Time Migration (for your Windows PC)

SQLite stays the default everywhere (and in Arena/tests). To run the **same backend and dashboard on your MySQL database `kseb_samvaad`**:

### Parameters used
| Parameter | Value |
|---|---|
| MySQL version | **MySQL 8.x** (port **`3306`**, default user `root`) |
| Database name | **`kseb_samvaad`** (created automatically if missing, with `CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci`) |
| Python driver | **`mysql-connector-python`** (supports MySQL 8's `caching_sha2_password` auth) |
| Password | Read ONLY from PowerShell environment variable `SAMVAAD_MYSQL_PASSWORD` — **never hardcoded in code or DB file** |

### Step 1 — Install the MySQL driver (once, inside your `.venv` or system Python)
```powershell
python -m pip install mysql-connector-python
```
*(If you use `.venv`, run `.\.venv\Scripts\python.exe -m pip install mysql-connector-python`.)*

### Step 2 — Set connection settings in PowerShell (only for that PowerShell window)
```powershell
$env:SAMVAAD_MYSQL_PASSWORD = "YourMySQLRootPassword"   # <- your own root password; never paste it to anyone
$env:SAMVAAD_MYSQL_HOST = "127.0.0.1"                     # default 127.0.0.1
$env:SAMVAAD_MYSQL_PORT = "3306"                          # default 3306
$env:SAMVAAD_MYSQL_USER = "root"                          # default root
$env:SAMVAAD_MYSQL_DATABASE = "kseb_samvaad"              # default kseb_samvaad
```
*(Tip: `services.msc` should show **MySQL80** / **MySQL84** service running. `$env:...` variables last only for that PowerShell window — reopen them whenever you open a fresh window.)*

**Don't want to retype `$env:...` in every new PowerShell window? Use `.env` once instead:**
Create a file named `.env` in the project folder (already in `.gitignore`, so Git will never upload it) with one line:
```
SAMVAAD_MYSQL_PASSWORD=YourMySQLRootPassword
```
Open it easily with Notepad: `notepad .env` -> type `SAMVAAD_MYSQL_PASSWORD=` followed by your real password -> press `Ctrl+S` -> close Notepad. Now `--check-mysql`, `migrate_to_mysql.py` and `python run_samvaad_backend.py --mysql` all pick it up automatically from any PowerShell window inside `Voice2KSEB`. *(If you still get `using password: NO`, it means this window had no password set — running `notepad .env` fixes it permanently.)*

### Step 3 — One-command check & auto-create `kseb_samvaad` tables
```powershell
python run_samvaad_backend.py --check-mysql
```
This connects to MySQL, creates the database `kseb_samvaad` (`utf8mb4` / `utf8mb4_unicode_ci`) if it doesn't exist, creates all tables (`complaints`, `call_logs`, `consumers`, `section_offices`, `officer_users`, `officer_sessions`, `complaint_status_history`), seeds demo offices/users/consumers, verifies a Malayalam insert/rollback round-trip, and exits with a clear message. Your password is never printed.

### Step 4 — One-time copy of existing SQLite data into MySQL
If you already logged complaints or webhook call logs in `samvaad_backend/data/samvaad_backend.sqlite3`, copy them once so nothing is lost:
```powershell
# Uses default samvaad_backend/data/samvaad_backend.sqlite3:
python migrate_to_mysql.py
# Or give a specific SQLite file path:
python migrate_to_mysql.py samvaad_backend\data\samvaad_backend.sqlite3
# (Equivalent to: python run_samvaad_backend.py --migrate-from-sqlite)
```
What it copies (idempotent — safe to run again, never deletes or edits your `.sqlite3` file!):
- All `complaints` rows with their **exact `complaint_id` (`KSEB-xxxxx`), `status`, `section_office_id`**, Malayalam text and timestamps — and advances MySQL's `AUTO_INCREMENT` so new complaints get new non-clashing IDs!
- All `call_logs` rows (preserving webhook deduplication IDs), `consumers` rows from SQLite, status history, and any officer users that don't exist in MySQL yet.

### Step 5 — Run the backend on MySQL
```powershell
python run_samvaad_backend.py --mysql
```
(or `$env:SAMVAAD_DB_BACKEND = "mysql"` followed by `python run_samvaad_backend.py`).

Open `http://localhost:8090/`:
- Login `admin` / `admin123` -> dashboard sidebar bottom-left shows **Connected to MySQL (kseb_samvaad)**.
- The **Consumers & Mapping** tab shows the 60 seeded consumers (real names) stored inside MySQL `consumers` — add your own or upload CSV, and Samvaad calls to `POST /complaints` with those `consumer_number`s go straight into MySQL routed to the right Section Office!

To go back to SQLite any time, simply run `python run_samvaad_backend.py` (without `--mysql` and with `SAMVAAD_DB_BACKEND` unset) — your SQLite file is untouched.

### How to link Samvaad call transcripts to complaints in the dashboard
Pass Samvaad's call identifier in your tool request as `call_id` (or `callId`). When the post-call webhook arrives later at `POST /webhook/call-logs` with the same `call_id` / `interaction_id` (`attempt_id`), the complaint detail modal automatically shows the call summary and full transcript!

### Officer API endpoints (require `Authorization: Bearer <session_token>` from login)
- `POST /api/officer/login` `{ "username": "sec2", "password": "kseb123" }` → `{ "ok": true, "token": "...", "user": {...} }` (sessions last 12 hours, stored hashed in DB)
- `POST /api/officer/logout` — invalidates current session token
- `GET /api/officer/me` — current user + list of 6 section offices
- `GET /api/officer/dashboard?scope=office&q=...&status=...&category=...&office_id=...` — list + filter + counts (office scoping always enforced for section officers)
- The dashboard `categories` list always contains exactly the 19 final categories, grouped in the filter dropdown by disposition — Registered on the call (tickets): the 10 ticket categories incl. `BILLING RELATED`; Registered as a report (no WSS ticket number): `THEFT RELATED`; Emergency hand-off (safety first, then a complaint): `ACCIDENT/EMERGENCY RELATED`, `HAZARD/ACCIDENT RELATED`; Guidance only (procedure, documents, where to apply): `NEW CONNECTION AT DOORSTEPS`, `SERVICE AT DOORSTEPS`; Inform and redirect, no ticket (the agent never registers these): `DATA CORRECTION`, `SOLAR RELATED`, `GRIEVANCE ON SERVICE REQUEST`, `MISCONDUCT BY EMPLOYEES` — merged with any truly unrecognised category already stored on a complaint (shown under "Other categories in complaints"), so nothing is hidden. Every complaint is stored under one of these categories (name used as-is; any older/free-form wording is preserved as `subcategory`), and selecting a category also matches its stored subcategory-style values (e.g. `METER RELATED` matches subcategory `Meter Complaint` / `METER BURNT`).
- `GET /api/officer/complaints/{complaint_id}` — detail, linked call transcript, related complaints from same consumer/phone, status history
- `POST /api/officer/complaints/{complaint_id}/update` — body keys: `status` (`registered`/`assigned`/`in_progress`/`resolved`/`closed`), `assigned_to_name`, `remark`, `section_office_id` (1..6; `0` unassign allowed for `admin` only)
- `GET /api/officer/maintenance?section_id=&status=&q=&area=&date=&limit=` — list maintenance (officers: own section only; `admin`: all sections, filterable)
- `POST /api/officer/maintenance` — create `{maintenance_title, description, affected_area, start_time, end_time, status?, section_id?}` (officers are forced to their own section; `end_time` must be later than `start_time`)
- `GET /api/officer/maintenance/{id}` — one record (403 for another section's record)
- `POST /api/officer/maintenance/{id}/update` (or `PUT .../{id}`) — partial edit incl. `status` (`scheduled`/`ongoing`/`completed`/`cancelled`); moving sections is `admin`-only
- `POST /api/officer/maintenance/{id}/cancel` (or `DELETE .../{id}`) — marks the record `cancelled` (kept for audit, hidden from public upcoming lookups)
- `POST /api/officer/demo-sample` — creates one realistic sample complaint (+ call transcript log) to test dashboard features without calling Sarvam

### Updating an existing local SQLite DB
Nothing to delete! On startup `init_db()` runs additive migrations (`ALTER TABLE ADD COLUMN` only for missing columns, `CREATE TABLE IF NOT EXISTS` for `section_offices`, `officer_users`, `officer_sessions`, `complaint_status_history`, `scheduled_maintenance` with FKs to `section_offices`/`officer_users` and indexes on section+start, status+start, affected area), and seeds the 6 demo offices & demo users with `INSERT OR IGNORE` (so passwords you change in DB are kept on restart). All existing `KSEB-…` complaints and `call_logs` rows stay intact.
