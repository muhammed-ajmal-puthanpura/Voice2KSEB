# Voice2KSEB — Standalone Backend & DB for Samvaad Voice Agent

You already built the voice agent on **Samvaad** (Sarvam). It speaks like a human and handles the conversation.
This folder is **only the backend + database** it talks to. It has **nothing to do with `kseb_platform/`** and **never touches `data/voice2kseb.db`**.

- **Language/stack:** Python 3.10+ **standard library only** (`http.server` + `sqlite3`) — **zero `pip install` needed**.
- **DB file (created automatically on first run):** `samvaad_backend/data/samvaad_backend.sqlite3`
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
| `complaint_category` | string | No (either this OR `description` is needed) | `"NO POWER"` or `"Street light not working"` | Any clear category name the caller mentions |
| `description` | string | No (either this OR `complaint_category` is needed) | `"വീട്ടിൽ മൂന്ന് മണിക്കൂറായി കറന്റ് ഇല്ല"` or `"No electricity at home since morning"` | Caller's problem in short natural words |
| `consumer_number` | string | **No — leave not required!** | `"6699010000137"` | 13-digit number **if caller gave it**; omit for street lights, poles, public lines or when caller doesn't have it |
| `contact_number` | string | No (recommended) | `"9876543210"` | Caller's callback phone number |
| `caller_name` | string | No | `"Muhammed Ajmal"` | Caller's name if they said it |
| `location` | string | No (very useful) | `"Dharmadam, near Govt School"` | Area/landmark so technicians know where |
| `call_id` | string | No | `"{{call_id}}"` or Samvaad's call id variable | Links the complaint to its post-call log! |

Backend also accepts aliases (`category`, `consumerNumber`, `phoneNumber`, `callerName`, `subcategory`, etc.) and stores any extra keys in `extra_json` (plus full raw request in `raw_json`), so nothing Samvaad sends is lost.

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

## 4. Bonus endpoints (lookup, status check tool later, health)

| Method & path | Purpose | Sample response |
|---|---|---|
| `GET /complaints/KSEB-10001` | Look up one complaint (agent tool "check complaint status" later if you want) | `{"complaint_id": "KSEB-10001", "status": "registered", "complaint_category": "NO POWER", ...}` |
| `GET /complaints/lookup?complaint_id=KSEB-10001` | Same lookup via query param | same |
| `GET /complaints` | List recent complaints (`?limit=50`) | `{"ok": true, "count": ..., "complaints": [...]}` |
| `GET /call-logs` | List recent call logs with raw JSON | `{"ok": true, "count": ..., "call_logs": [...]}` |
| `GET /health` | Health + counts | `{"ok": true, "status": "ok", ...}` |
| `GET /` | Live browser dashboard | HTML page |

Optional extra API-tool you can add later in Samvaad for callers asking *"എന്റെ പരാതിയുടെ സ്ഥിതി എന്താണ്?"*:
- URL: `https://YOUR-PUBLIC-HOST/complaints/lookup`
- Method: `GET`
- Query param: `complaint_id` (string)
- Returns `{"complaint_id": "KSEB-10001", "status": "registered", ...}` (currently every stored complaint has `status` = `"registered"`).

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
| `admin` | `admin123` | **Supervising Officer** (All offices) | All 6 demo section offices + Unassigned pool, office filter dropdown, can assign/reassign any complaint to any section office |
| `sec1` | `kseb123` | Section Officer — **SEC-01 Thalassery North** (Thalassery North, Logeshwaram, Neerkunnam) | Only own section office + Unassigned pool (to claim) |
| `sec2` | `kseb123` | Section Officer — **SEC-02 Thalassery South** (Thalassery South, Dharmadam, Chokli Road, Pokkunnu) | Only own section office + Unassigned pool |
| `sec3` | `kseb123` | Section Officer — **SEC-03 Tellicherry Seaport** (Tellicherry, Beach Road, Fort Road, Seaport) | Only own section office + Unassigned pool |
| `sec4` | `kseb123` | Section Officer — **SEC-04 Anjarakandy** (Anjarakandy, Kannavam, Mambalam) | Only own section office + Unassigned pool |
| `sec5` | `kseb123` | Section Officer — **SEC-05 Pinarayi** (Pinarayi, Keezhallur, Kadirur) | Only own section office + Unassigned pool |
| `sec6` | `kseb123` | Section Officer — **SEC-06 Peravoor** (Peravoor, Kanichar Road, Koottupuzha Road) | Only own section office + Unassigned pool |

### How office assignment works for Samvaad complaints
1. Samvaad still calls `POST /complaints` with `Auth: None` and gets back **only** `{"complaint_id": "KSEB-10001", "status": "registered"}` — unchanged!
2. If the tool also passes `location` (it also checks `description` as fallback), `samvaad_backend` auto-suggests one of the 6 demo section offices by Malayalam/English area keywords (`officer_db.suggest_office_for_location`).
3. If location does not match a known demo area, the complaint lands in the **Unassigned Pool** (`section_office_id = NULL`) where officers can claim it to their office, or `admin` can assign it.
4. Section officers **only** see/update complaints in their own section office (`section_office_id = their office`) — enforced in SQL and API, not just hidden in HTML. Only `admin` (supervising officer) can move a complaint to another section office.

### How to link Samvaad call transcripts to complaints in the dashboard
Pass Samvaad's call identifier in your tool request as `call_id` (or `callId`). When the post-call webhook arrives later at `POST /webhook/call-logs` with the same `call_id` / `interaction_id` (`attempt_id`), the complaint detail modal automatically shows the call summary and full transcript!

### Officer API endpoints (require `Authorization: Bearer <session_token>` from login)
- `POST /api/officer/login` `{ "username": "sec2", "password": "kseb123" }` → `{ "ok": true, "token": "...", "user": {...} }` (sessions last 12 hours, stored hashed in DB)
- `POST /api/officer/logout` — invalidates current session token
- `GET /api/officer/me` — current user + list of 6 demo section offices
- `GET /api/officer/dashboard?scope=office&q=...&status=...&category=...&office_id=...` — list + filter + counts (office scoping always enforced for section officers)
- `GET /api/officer/complaints/{complaint_id}` — detail, linked call transcript, related complaints from same consumer/phone, status history
- `POST /api/officer/complaints/{complaint_id}/update` — body keys: `status` (`registered`/`assigned`/`in_progress`/`resolved`/`closed`), `assigned_to_name`, `remark`, `section_office_id` (1..6; `0` unassign allowed for `admin` only)
- `POST /api/officer/demo-sample` — creates one realistic sample complaint (+ call transcript log) to test dashboard features without calling Sarvam

### Updating an existing local SQLite DB
Nothing to delete! On startup `init_db()` runs additive migrations (`ALTER TABLE ADD COLUMN` only for missing columns, `CREATE TABLE IF NOT EXISTS` for `section_offices`, `officer_users`, `officer_sessions`, `complaint_status_history`), and seeds the 6 demo offices & demo users with `INSERT OR IGNORE` (so passwords you change in DB are kept on restart). All existing `KSEB-…` complaints and `call_logs` rows stay intact.
