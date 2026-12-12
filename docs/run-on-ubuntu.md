# Run Voice2KSEB on Ubuntu — exact steps

Verified against the actual dependency wheels. Takes about 10 minutes. No API
keys needed.

> **Repository:** https://github.com/muhammed-ajmal-puthanpura/Voice2KSEB
> **Branch with the code:** `arena/075edb09-voice2kseb`
>
> ⚠️ `main` currently holds only a `README.md`. You **must** use the `-b` flag
> in step 2. (PR #1 is open to merge everything into `main`.)

---

## Step 0 — Check your Ubuntu version first

```bash
lsb_release -a
```

This decides your Python install path:

| Ubuntu | Ships Python | Action |
|---|---|---|
| **24.04 LTS** (noble) | 3.12 | ✅ Nothing extra — 3.12 works |
| **24.10 / 25.04** | 3.12 / 3.13 | ✅ Works |
| **22.04 LTS** (jammy) | 3.10 | ⚠️ **Too old — see step 1** |
| 20.04 LTS | 3.8 | ⚠️ Too old — see step 1 |

### Why 3.10 fails (measured, not guessed)

`pipecat-ai 1.18.0` declares `Requires-Python: >=3.11`, and it depends on
`onnxruntime>=1.24.3`, which publishes **no Python 3.10 wheels** (the newest
`onnxruntime` with `cp310` wheels is 1.23.2). So on Ubuntu 22.04 the pinned
`requirements.txt` **cannot install**. This is not a typo you can work around —
you need Python 3.11+.

---

## Step 1 — Install system prerequisites

```bash
sudo apt update
sudo apt install -y python3 python3-venv python3-pip git curl
```

Confirm the version:

```bash
python3 --version        # must be 3.11 or newer
```

### Only if `python3` is 3.10 or older (Ubuntu 22.04 / 20.04)

Add the deadsnakes PPA to get Python 3.11:

```bash
sudo apt install -y software-properties-common
sudo add-apt-repository -y ppa:deadsnakes/ppa
sudo apt update
sudo apt install -y python3.11 python3.11-venv
python3.11 --version
```

Then in the commands below, **replace `python3` with `python3.11`** whenever you
create the virtualenv.

### Node.js — must be 20 or newer

Check what you have:

```bash
node --version
```

Ubuntu's own `nodejs` package is often too old (18.x on 22.04). Install Node 22
from NodeSource:

```bash
curl -fsSL https://deb.nodesource.com/setup_22.x | sudo -E bash -
sudo apt install -y nodejs
node --version     # should print v22.x
npm --version
```

> Next.js 15.5.9 requires Node `^18.18 || ^19.8 || >=20`. Anything below 20 is
> unsupported.

### You do NOT need any of these

Save yourself the trouble — none of the following is required:

- ❌ `ffmpeg` — the Silero VAD model ships **inside** the `pipecat-ai` wheel
  (`pipecat/audio/vad/data/silero_vad.onnx`) and is loaded via `onnxruntime`,
  which bundles its own `libonnxruntime.so`.
- ❌ `libpq-dev` / `pg_config` — `psycopg[binary]` ships precompiled binaries.
- ❌ `portaudio19-dev` / `pyaudio` — audio arrives over HTTP/WebSocket, not from
  a local sound device.
- ❌ `build-essential` — every dependency has a manylinux wheel.
- ❌ PostgreSQL — local dev uses SQLite automatically.

---

## Step 2 — Get the code

```bash
git clone -b arena/075edb09-voice2kseb https://github.com/muhammed-ajmal-puthanpura/Voice2KSEB.git
cd Voice2KSEB
```

The `-b` flag matters. Without it you get `main`, which has almost nothing.

Confirm:

```bash
git log --oneline -3
ls
```

You should see folders `backend`, `frontend`, `docs`, `infrastructure`,
`scripts`, `data`.

Already cloned it earlier?

```bash
cd Voice2KSEB
git fetch origin
git checkout arena/075edb09-voice2kseb
git pull origin arena/075edb09-voice2kseb
```

---

## Step 3 — Create your settings file

```bash
cp .env.example .env
```

The defaults work as-is: SQLite database, mock speech, dev OTP, no keys needed.

---

## Step 4 — Start the backend (Terminal 1)

```bash
cd backend
python3 -m venv .venv
source .venv/bin/activate
pip install --upgrade pip
pip install -r requirements.txt
```

With Python 3.10 the install fails here with
`Could not find a version that satisfies the requirement pipecat-ai==1.18.0`
— that means step 1's PPA step was missed.

Now create the database and demo data:

```bash
python -m app.cli.seed --reset
```

Expected:

```
Seed complete: {'consumers': 6, 'admins': 1, 'complaints': 1}
Demo admin login:
  email: admin@kseb.local
  password: admin123
Demo consumer numbers: 1150012345678, 1150098765432, ...
```

Start the API:

```bash
uvicorn app.main:app --reload --port 8000
```

Expected:

```
INFO:     Uvicorn running on http://127.0.0.1:8000 (Press CTRL+C to quit)
```

Check it from a **new** terminal:

```bash
curl -s http://127.0.0.1:8000/health | python3 -m json.tool
```

```json
{
  "status": "ok",
  "database": "ok",
  "integrations": {
    "sarvam_stt": "mock",
    "sarvam_tts": "mock",
    "llm": "mock",
    "telephony": "mock"
  }
}
```

API docs: <http://127.0.0.1:8000/docs> — leave Terminal 1 running.

---

## Step 5 — Start the dashboard (Terminal 2)

```bash
cd Voice2KSEB/frontend
npm install
npm run dev
```

Wait for `Ready in ...`, then open <http://localhost:3000> and sign in:

```
Email:    admin@kseb.local
Password: admin123
```

You should land on an overview page with summary cards and charts.

> Keep both terminals open. Closing either stops the system.

---

## Step 6 — Talk to the agent (the real test)

### Typed conversation (fastest and most complete)

1. Sidebar → **Live Call Test**
2. Use the **Typed test mode** panel on the right → **Start call**
3. Send these in order:

| # | Send this | Expected agent behaviour |
|---|---|---|
| 1 | `എന്റെ വീട്ടിൽ ഇന്നലെ രാത്രി മുതൽ കറണ്ട് ഇല്ല` | Asks for your consumer number |
| 2 | `1140022233344` | Speaks a **DEMO** OTP (also printed in Terminal 1) |
| 3 | the 6-digit OTP | Confirms, asks what the problem is |
| 4 | `കൊല്ലം, എന്റെ വീട്ടിൽ മാത്രം` | Reads back a complaint summary |
| 5 | `അതെ` | Registers it, returns e.g. `KSEB-261212-758317` |

**The safety behaviour to watch:** no complaint exists until after step 5.
Answer `maybe`, `no` or `ഇല്ല` and it asks again, creating nothing.

### Terminal alternative (Terminal 3)

From the repository root:

```bash
.venv/bin/python scripts/test_call.py --scripted
```

`backend/.venv/bin/python` if you are not in the root.
(Interactive mode: drop `--scripted`.)

### Confirm it persisted

1. Dashboard → **Complaints** → your reference listed as `new`
2. Open it → **History** shows the registration event
3. Dashboard → **Call Monitoring** → call with language `ml`

---

## Step 7 — Run the tests

```bash
cd backend
source .venv/bin/activate
pytest -q
```

Expected: `82 passed`

---

## Step 8 — What "mock mode" means

With no API key everything runs in **labelled mock mode**:

| Component | Mock behaviour |
|---|---|
| STT (Saaras v4) | Returns a fixed scripted transcript, not your voice |
| TTS (Bulbul v3) | Returns a short test tone, not speech |
| LLM | Bilingual keyword router, not Sarvam-105B |
| Telephony | Browser simulator, not a phone line |

So the **typed** conversation in step 6 is the honest end-to-end test — all the
business logic (verification, OTP, consent, registration, database) is genuinely
exercised. The microphone path cannot demonstrate real recognition without a key.

---

## Step 8b — Use a real LLM instead of the mock router (optional)

To make the agent *think* with a real model (natural wording, real intent
understanding), add a Groq key. Full guide: [use-groq.md](use-groq.md).

```bash
# .env
LLM_PROVIDER=groq
GROQ_API_KEY=gsk_your_key
GROQ_MODEL=openai/gpt-oss-120b
```

Verify it took effect:

```bash
cd backend && source .venv/bin/activate
python -m app.cli.check_llm
```

> Do **not** use `llama-3.3-70b-versatile` — it is Enterprise-only on Groq now.
> Groq is the brain only; audio still needs a Sarvam key (step 9).

## Step 9 — Real Malayalam/English speech (optional)

1. Get a key from <https://dashboard.sarvam.ai>
2. Edit `.env`:

   ```bash
   nano .env
   # set:
   SARVAM_API_KEY=your_real_key_here
   ```

3. Restart Terminal 1 (`Ctrl+C`, then `uvicorn app.main:app --reload --port 8000`)
4. Check <http://127.0.0.1:8000/health> — `sarvam_stt` and `sarvam_tts` must now
   read `"live"`
5. Test speech directly:

   ```bash
   curl -s -X POST http://127.0.0.1:8000/api/v1/speech/tts \
     -H "X-Internal-Key: local-dev-internal-key" \
     -H "Content-Type: application/json" \
     -d '{"text":"നമസ്കാരം, കെ.എസ്.ഇ.ബി","language":"ml"}' \
     | python3 -c "import sys,json,base64;open('t.wav','wb').write(base64.b64decode(json.load(sys.stdin)['audio_base64']))"
   ```

   Then play it: `aplay t.wav` or `mpv t.wav` or `ffplay t.wav`.
   A file with real speech = working.

6. Now use the **microphone** on Live Call Test — Malayalam and English will be
   transcribed genuinely.

> `SARVAM_TTS_SPEAKER_ML` defaults to `neha`, a valid Bulbul v3 voice. Only
> these work with `bulbul:v3`: neha, ishita, priya, kavya, ritu, pooja, shreya,
> simran, shruti, suhani, roopa, kavitha, tanya, and others. A wrong name now
> fails immediately with a clear message instead of crashing mid-call.
>
> **Browser mic on Linux:** if the mic does nothing, the Live Call page must be
> served over `http://localhost:3000` (not `127.0.0.1` in some browsers) and you
> must grant microphone permission. Chrome/Chromium and Firefox both work.

---

## Step 10 — Real phone calls (optional, Twilio)

1. Create a Twilio account, buy a voice-capable number.
2. Expose your backend:

   ```bash
   # install once
   sudo snap install ngrok
   ngrok http 8000
   ```

3. In `.env` set `TWILIO_ACCOUNT_SID`, `TWILIO_AUTH_TOKEN`,
   `TWILIO_PHONE_NUMBER`, and `PUBLIC_BASE_URL=https://your-ngrok-url`
4. Restart the backend.
5. Twilio Console → your number → **Voice Configuration**:
   - A call comes in → **Webhook**
   - URL → `https://your-ngrok-url/api/v1/telephony/incoming`
   - Method → **POST**
6. Dial the number from your phone.

Detail: `docs/run-guide.md` section 7.

---

## Troubleshooting (Ubuntu-specific)

| Problem | Cause | Fix |
|---|---|---|
| `Could not find a version that satisfies pipecat-ai==1.18.0` | Python 3.10 | Install 3.11 via deadsnakes (step 1), recreate the venv |
| `error: externally-managed-environment` | pip blocked by PEP 668 | You skipped the venv — activate `.venv` first, never `sudo pip` |
| `python3 -m venv .venv` fails, mentions `ensurepip` | venv module missing | `sudo apt install python3-venv` (or `python3.11-venv`) |
| `activate: No such file or directory` | You are not in `backend/` | `cd backend` then `source .venv/bin/activate` |
| `uvicorn: command not found` | venv not active | `source .venv/bin/activate` |
| `ModuleNotFoundError: app` | Ran uvicorn from the wrong directory | `cd backend` first |
| `sqlite3.OperationalError: no such table` | DB not initialised | `python -m app.cli.seed --reset` |
| `Address already in use` (8000) | A previous uvicorn still holds the port | `ss -ltnp \| grep ':8000'`, then `kill <parent-pid>` or `pkill -f "uvicorn app.main:app"` — see the dedicated section below |
| `EACCES` from `npm install -g` | Global npm perms | Don't use `-g`; a local `npm install` needs no sudo |
| `node: command not found` after NodeSource | Shell cache | `hash -r`, reopen the terminal |
| Dashboard "Could not load data" | Backend not running | Start Terminal 1 |
| Login fails | No seed data | `python -m app.cli.seed --reset` |
| Mic blocked | Insecure origin | Use `http://localhost:3000` and allow the permission |
| `disk I/O error` (SQLite) | DB deleted while open | Stop the backend, `rm -f backend/voice2kseb.db*`, re-seed |
| Silero VAD warnings | Harmless on CPU | Ignore; VAD runs on `CPUExecutionProvider` |

---

## Every-day startup (after the first time)

**Terminal 1**
```bash
cd Voice2KSEB/backend
source .venv/bin/activate
uvicorn app.main:app --reload --port 8000
```

**Terminal 2**
```bash
cd Voice2KSEB/frontend
npm run dev
```

No re-seeding or re-installing needed unless a commit changes dependencies.

---

## Getting future updates

```bash
cd Voice2KSEB
git pull origin arena/075edb09-voice2kseb
pip install -r backend/requirements.txt   # with the venv active
```

Once PR #1 is merged, the plain flow works:

```bash
git checkout main && git pull origin main
```

---

## Optional — Docker instead

Works on Ubuntu if you have Docker Engine + Compose v2:

```bash
sudo apt install -y docker.io docker-compose-v2
sudo usermod -aG docker $USER      # then log out and back in
cd Voice2KSEB/infrastructure
docker compose up --build
```

Dashboard at <http://localhost:8080>. **Honest caveat:** the images were never
built during development (no Docker daemon available), so treat your first run
as the real test and report any failure.

---

## `ERROR: [Errno 98] Address already in use`

You are starting uvicorn while another copy still holds port 8000. Almost always
this is a **previous uvicorn you did not stop** (or one orphaned by a crashed
terminal), not a problem with the code.

### Why `Ctrl+C` sometimes is not enough

`uvicorn --reload` runs **two** processes: a reloader parent and a worker child.
The child is the one actually listening. If the child dies unexpectedly, or you
closed the terminal window instead of pressing `Ctrl+C`, the parent can keep the
port. Killing only the child leaves the port held.

You can see both:

```bash
ss -ltnp | grep ':8000'
```

```
LISTEN 0 2048 0.0.0.0:8000 0.0.0.0:* users:(("python3",pid=5471,fd=3),("uvicorn",pid=4866,fd=3))
```

Two PIDs means parent (4866) + child (5471).

### Fix 1 — find and stop it (recommended)

```bash
# show what owns the port
ss -ltnp | grep ':8000'
```

Then kill the PID listed. **Kill the low-numbered one first** — that is the
reloader parent, and stopping it takes the child with it:

```bash
kill 4866
```

Verify it is gone:

```bash
ss -ltnp | grep ':8000'     # should print nothing
```

If it refuses to die:

```bash
kill -9 4866
```

### Fix 2 — one-liner (kills every uvicorn on 8000)

```bash
pkill -f "uvicorn app.main:app"
```

Then confirm:

```bash
ss -ltnp | grep ':8000' || echo "port free"
```

### Fix 3 — just use a different port

No need to kill anything:

```bash
uvicorn app.main:app --reload --port 8001
```

Then tell the frontend, because it defaults to 8000. Create or edit
`frontend/.env.local`:

```env
BACKEND_INTERNAL_URL=http://127.0.0.1:8001
```

and restart `npm run dev`.

### If nothing owns the port but you still get the error

The socket is in `TIME_WAIT` from a recent shutdown. Wait ~30 seconds, or use
Fix 3. You can confirm nobody owns it:

```bash
ss -ltnp | grep ':8000'     # empty output = nothing listening
```

### Port 3000 says the same thing

Next.js usually notices and moves to 3001 by itself — use the URL it prints. To
force it:

```bash
npm run dev -- -p 3001
```

If you change the port, add the new origin to `CORS_ORIGINS` in `.env`:

```env
CORS_ORIGINS=http://localhost:3000,http://127.0.0.1:3000,http://localhost:3001
```

### Avoid it next time

- Stop the server with **`Ctrl+C` in the same terminal**, not by closing the
  window.
- Use one terminal per service and keep them separate from your test terminals.
- Before starting, check: `ss -ltnp | grep ':8000'`
