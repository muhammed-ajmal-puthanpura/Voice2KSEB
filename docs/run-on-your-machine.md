# Run Voice2KSEB on your computer — exact steps

Written for **Windows 10/11**, with notes for macOS/Linux.
Every command is copy-pasteable. Takes about 10 minutes, no API keys needed.

> **Repository:** https://github.com/muhammed-ajmal-puthanpura/Voice2KSEB
> **Branch that contains the code:** `arena/075edb09-voice2kseb`
>
> ⚠️ **Important:** the `main` branch currently holds only a `README.md`.
> The application lives on the branch above. Follow step 2 exactly, or clone
> with `-b` as shown. (PR #1 is open to move everything onto `main`.)

---

## Step 1 — Install the two prerequisites

### Python 3.11 or newer

Check first:

```powershell
python --version
```

If it is below 3.11 or missing, install from <https://www.python.org/downloads/>
and tick **"Add python.exe to PATH"** on the first installer screen.

### Node.js 20 or newer (22 recommended)

```powershell
node --version
npm --version
```

If missing, install the LTS build from <https://nodejs.org/>.

> **macOS:** `brew install python@3.11 node`
> **Ubuntu/Debian:** `sudo apt install python3.11 python3.11-venv nodejs npm`

---

## Step 2 — Get the code

### Option A — git clone the correct branch (recommended)

```powershell
git clone -b arena/075edb09-voice2kseb https://github.com/muhammed-ajmal-puthanpura/Voice2KSEB.git
cd Voice2KSEB
```

The `-b` flag matters. Without it you get `main`, which has almost nothing.

Verify you have the right thing:

```powershell
git log --oneline -3
dir
```

You should see commits like `fdf59b9 fix(speech): ... phase-8 ...` and folders
`backend`, `frontend`, `docs`, `infrastructure`, `scripts`, `data`.

### Option B — you already cloned it

```powershell
cd Voice2KSEB
git fetch origin
git checkout arena/075edb09-voice2kseb
git pull origin arena/075edb09-voice2kseb
```

### Option C — no git installed

Download the ZIP:
<https://github.com/muhammed-ajmal-puthanpura/Voice2KSEB/archive/refs/heads/arena/075edb09-voice2kseb.zip>

Extract it, then open a terminal **inside** the extracted folder.

---

## Step 3 — Create your settings file

In the repository folder:

```powershell
copy .env.example .env
```

macOS/Linux: `cp .env.example .env`

The defaults already work with **no API keys**. You do not need to edit
anything to see the system running. (Later, for real speech, you only add a
Sarvam key — see step 9.)

---

## Step 4 — Start the backend (Terminal 1)

Open a terminal in the repository folder and run:

```powershell
cd backend
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
python -m app.cli.seed --reset
uvicorn app.main:app --reload --port 8000
```

macOS/Linux uses `source .venv/bin/activate` instead of `.venv\Scripts\activate`.

**Expected output from the seed step:**

```
Seed complete: {'consumers': 6, 'admins': 1, 'complaints': 1}
Demo admin login:
  email: admin@kseb.local
  password: admin123
```

**Expected output from uvicorn:**

```
INFO:     Uvicorn running on http://127.0.0.1:8000 (Press CTRL+C to quit)
```

Open <http://127.0.0.1:8000/docs> in your browser — you should see the API docs.
Leave this terminal running.

> If PowerShell blocks the activate script, run once:
> `Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass`

---

## Step 5 — Start the dashboard (Terminal 2)

Open a **second** terminal in the same repository folder:

```powershell
cd frontend
npm install
npm run dev
```

Wait for `Ready in ...`, then open <http://localhost:3000> and sign in:

```
Email:    admin@kseb.local
Password: admin123
```

You should land on an overview page with summary cards and charts.

> **Do not close either terminal.** Closing them stops the system.

---

## Step 6 — Talk to the agent (the actual test)

### Easiest: typed conversation

1. In the dashboard sidebar click **Live Call Test**.
2. Use the **Typed test mode** panel on the right.
3. Click **Start call**.
4. Send these in order, using the quick chips or by typing:

| Step | What to send | What the agent should do |
|---|---|---|
| 1 | `എന്റെ വീട്ടിൽ ഇന്നലെ രാത്രി മുതൽ കറണ്ട് ഇല്ല` | Asks for your consumer number |
| 2 | `1140022233344` | Speaks a **DEMO** OTP (also printed in Terminal 1) |
| 3 | the 6-digit OTP | Says the OTP is correct, asks about the problem |
| 4 | `കൊല്ലം, എന്റെ വീട്ടിൽ മാത്രം` | Reads back a complaint summary |
| 5 | `അതെ` | Registers it and gives a reference like `KSEB-261212-758317` |

**The key safety behaviour to watch:** the complaint is **not** created until
after step 5. If you reply `maybe` or `ഇല്ല` instead, it asks again and creates
nothing.

### Also try (fastest, no browser)

Terminal 3, from the repository folder:

```powershell
.venv\Scripts\python scripts\test_call.py --scripted
```

macOS/Linux: `backend/.venv/bin/python scripts/test_call.py --scripted`

### Verify it really saved

1. Dashboard → **Complaints** → your new reference is listed as `new`.
2. Open it → **History** shows the registration event.
3. Dashboard → **Call Monitoring** → the call appears with language `ml`.

---

## Step 7 — Confirm the tests pass on your machine

Terminal 3, from the repository folder:

```powershell
cd backend
.venv\Scripts\activate
pytest -q
```

Expected:

```
82 passed
```

---

## Step 8 — What "mock mode" means (read this)

Right now, with no API key, the system runs in **mock mode**. This is
deliberate and always labelled:

- **STT** returns a fixed scripted transcript, not your actual voice.
- **TTS** returns a short test tone, not speech.
- **LLM** is a bilingual keyword router, not Sarvam-105B.
- **Telephony** is the browser simulator, not a real phone line.

So in mock mode the **typed** conversation in step 6 is the true end-to-end
test — the whole business logic (verification, OTP, consent, registration,
database) is genuinely exercised. The microphone path cannot demonstrate real
speech recognition without a key.

Check the current mode any time: <http://127.0.0.1:8000/health>

```json
{ "integrations": { "sarvam_stt": "mock", "sarvam_tts": "mock",
                    "llm": "mock", "telephony": "mock" } }
```

---

## Step 9 — Switch on real Malayalam/English speech (optional)

1. Get a key from <https://dashboard.sarvam.ai>.
2. Open `.env` in Notepad and set:

   ```env
   SARVAM_API_KEY=your_real_key_here
   ```

3. Stop Terminal 1 (`Ctrl+C`) and start the backend again:

   ```powershell
   uvicorn app.main:app --reload --port 8000
   ```

4. Check <http://127.0.0.1:8000/health> — `sarvam_stt` and `sarvam_tts` must now
   say `"live"`.
5. Test speech directly:

   ```powershell
   curl -X POST http://127.0.0.1:8000/api/v1/speech/tts ^
     -H "X-Internal-Key: local-dev-internal-key" ^
     -H "Content-Type: application/json" ^
     -d "{\"text\":\"നമസ്കാരം, കെ.എസ്.ഇ.ബി\",\"language\":\"ml\"}"
   ```

   A JSON response containing a long `audio_base64` string means real speech
   was generated.

6. Now use the **microphone** on the Live Call Test page — speak Malayalam or
   English and it will be transcribed for real.

> `SARVAM_TTS_SPEAKER_ML` defaults to `neha`, which is a valid Bulbul v3 voice.
> If you change it, only these work for `bulbul:v3`: neha, ishita, priya, kavya,
> ritu, pooja, shreya, simran, shruti, suhani, roopa, kavitha, tanya, and a few
> more. A wrong name now fails immediately with a clear error instead of a
> confusing crash mid-call.

---

## Step 10 — Real phone calls (optional, requires Twilio)

1. Create a Twilio account and buy a voice number.
2. Expose your backend publicly:

   ```powershell
   ngrok http 8000
   ```

3. In `.env` set `TWILIO_ACCOUNT_SID`, `TWILIO_AUTH_TOKEN`,
   `TWILIO_PHONE_NUMBER` and `PUBLIC_BASE_URL=https://your-ngrok-url`.
4. Restart the backend.
5. In the Twilio console → your number → **Voice Configuration**:
   - A call comes in → **Webhook**
   - URL → `https://your-ngrok-url/api/v1/telephony/incoming`
   - Method → **POST**
6. Dial the number from your phone.

Full detail: `docs/run-guide.md` section 7.

---

## Troubleshooting

| Problem | Fix |
|---|---|
| `python` opens the Microsoft Store | Install Python from python.org and reopen the terminal |
| `activate` is not recognised | You are not inside `backend`. Run `cd backend` first |
| `uvicorn: command not found` | The venv is not activated — activate it, then retry |
| `ModuleNotFoundError: No module named 'app'` | You must run `uvicorn` from inside `backend` |
| `sqlite3.OperationalError: no such table` | Run `python -m app.cli.seed --reset` |
| Dashboard shows "Could not load data" | Terminal 1 (backend) is not running |
| Login fails | Seed data missing → `python -m app.cli.seed --reset` |
| `npm install` is slow or fails | Check the network/proxy; try `npm install --no-audit` |
| Port 8000 already in use | `uvicorn app.main:app --port 8001`, and set that in the frontend `.env.local` |
| Port 3000 in use | Next.js picks 3001 automatically — use the URL it prints |
| Mic button does nothing | Allow microphone permission for localhost in the browser |
| CORS error in browser console | Frontend is on an unexpected port — add it to `CORS_ORIGINS` in `.env` |
| `disk I/O error` (SQLite) | Stop the backend, delete `backend/voice2kseb.db*`, re-seed |

---

## Every-day startup (after the first time)

You only need two commands, one per terminal:

**Terminal 1**
```powershell
cd backend
.venv\Scripts\activate
uvicorn app.main:app --reload --port 8000
```

**Terminal 2**
```powershell
cd frontend
npm run dev
```

You do **not** need to re-run `seed` or `pip install` unless a commit changes
dependencies.

---

## Getting future updates

```powershell
cd Voice2KSEB
git pull origin arena/075edb09-voice2kseb
```

If `pip install -r backend/requirements.txt` or `npm install` output changed in
the update, re-run those too.

Once PR #1 is merged into `main`, you can switch to the normal flow:

```powershell
git checkout main
git pull origin main
```
