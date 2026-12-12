# Voice2KSEB — Step-by-step Run Guide

This guide takes you from **zero to a working live voice agent** on your own
machine, and shows how to pull the phased commits as they land.

Everything here runs **without any API keys** (mock mode) so you can verify the
whole system immediately. Sections 6–8 switch on real Sarvam speech and real
phone calls.

---

## 0. Prerequisites

| Requirement | Version | Check |
|---|---|---|
| Python | 3.11 or newer | `python3 --version` |
| Node.js | 20+ (22 ideal) | `node --version` |
| npm | 10+ | `npm --version` |
| git | any recent | `git --version` |

Optional (only for the Docker route): **Docker Desktop** / Docker Engine with
Compose v2.

---

## 1. Get the code

### If you already cloned the repo

The work is on branch `arena/075edb09-voice2kseb`. Pull the latest commits:

```bash
cd Voice2KSEB

# See which branch you're on and whether there are new commits
git status
git fetch origin

# Switch to the development branch (first time only)
git checkout arena/075edb09-voice2kseb

# Pull the newest commits
git pull origin arena/075edb09-voice2kseb

# Confirm you have every phase
git log --oneline -10
```

You should see commits in this order (newest first):

```
phase-8: Docker, nginx, documentation, run guide
phase-7: evaluation suite + 200-utterance dataset
phase-6: Next.js admin dashboard
phase-4/5: Twilio telephony + Pipecat pipeline
phase-3: conversation engine + business tools
phase-2: Sarvam speech pipeline
phase-1: project foundation
```

> **Prefer `main`?** Once the phases are merged, `git checkout main && git pull`
> gives you the same code. If `main` is behind, open a pull request from the
> development branch (see section 9).

### If you have not cloned yet

```bash
git clone https://github.com/muhammed-ajmal-puthanpura/Voice2KSEB.git
cd Voice2KSEB
git checkout arena/075edb09-voice2kseb
```

### Getting just the newest changes later

```bash
git fetch origin
git pull --rebase origin arena/075edb09-voice2kseb
```

If `git pull` complains about local changes, either commit them
(`git stash` → `git pull` → `git stash pop`) or reset to the remote version:

```bash
git stash            # keep your work aside
git pull origin arena/075edb09-voice2kseb
git stash pop        # re-apply your work
```

---

## 2. Configure environment

From the repository root:

```bash
cp .env.example .env
```

The defaults are safe and work with **no keys**:

- SQLite database (zero setup)
- Sarvam in **MOCK** mode
- Twilio **MOCK** (use the browser simulator instead)
- `OTP_DELIVERY=dev_console` — the demo OTP is spoken back, clearly labelled

Open `.env` and at minimum change these two lines for any non-local use:

```env
SECRET_KEY=some-long-random-string-at-least-32-chars
INTERNAL_API_KEY=another-random-string
```

---

## 3. Run the backend

```bash
cd backend
python3 -m venv .venv
source .venv/bin/activate            # Windows: .venv\Scripts\activate
pip install --upgrade pip
pip install -r requirements.txt
```

Create the database and demo data (fictional consumers + admin user):

```bash
python -m app.cli.seed --reset
```

You should see:

```
Seed complete: {'consumers': 6, 'admins': 1, 'complaints': 1}
Demo admin login:
  email:    admin@kseb.local
  password: admin123
Demo consumer numbers: 1150012345678, 1150098765432, ...
```

Start the API:

```bash
uvicorn app.main:app --reload --port 8000
```

Verify in another terminal:

```bash
curl http://127.0.0.1:8000/health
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

Interactive API docs: <http://127.0.0.1:8000/docs>

---

## 4. Run the dashboard

In a **new terminal**:

```bash
cd Voice2KSEB/frontend
npm install
npm run dev
```

Open <http://localhost:3000> and sign in with:

```
admin@kseb.local / admin123
```

You should land on the overview with summary cards and charts.

> **Port already in use?** Next.js picks 3001 automatically and prints it. The
> backend's `CORS_ORIGINS` already allows 3000; add 3001 if you hit CORS errors.

---

## 5. Run your first real conversation

You now have three ways to talk to the agent.

### Option A — Dashboard live call (recommended)

1. Click **Live Call Test** in the sidebar.
2. Click **Start call**. Allow microphone access when the browser asks.
3. Hold **Hold to speak**, say something, then click **Stop & send**.
4. Watch the transcript appear and hear the agent reply.

In mock mode you will also see an amber notice: STT is scripted and TTS returns
a test tone, so use **Option B** for a full dialogue.

### Option B — Typed test mode (fastest, works in mock mode)

On the same **Live Call Test** page, use the right-hand **Typed test mode**
panel. Click the quick-script chips in order:

| # | Chip | What happens |
|---|---|---|
| 1 | *Power failure (ML)* | Agent asks for your consumer number |
| 2 | *Consumer number* | Agent sends a DEMO OTP and speaks it |
| 3 | (type the OTP shown) | Agent asks for problem details |
| 4 | *Location + scope* | Agent reads back a complaint summary |
| 5 | *Confirm* | Agent registers and gives a reference |

The demo OTP appears both in the chat and in the backend console — it is
explicitly labelled a demo code, never a real SMS.

### Option C — Terminal simulator

From the **repository root** (using the same venv):

```bash
source .venv/bin/activate
cd /path/to/Voice2KSEB
python scripts/test_call.py --scripted
```

Or interactive:

```bash
python scripts/test_call.py
```

Expected output:

```
☎  Call reference: CALL-BR-1A2B3C4D5E6F
🤖 Agent: നമസ്കാരം, കെ.എസ്.ഇ.ബി കസ്റ്റമർ കെയറിലേക്ക് സ്വാഗതം...

👤 You: എന്റെ വീട്ടിൽ ഇന്നലെ രാത്രി മുതൽ കറണ്ട് ഇല്ല.
🤖 Agent [collect_consumer_number]: ശരി, ഞാൻ സഹായിക്കാം...
...
🤖 Agent [confirm_success]: പരാതി രജിസ്റ്റർ ചെയ്തു. റഫറൻസ് നമ്പർ KSEB 261212 837866...
```

The generated `.wav` files are saved to `audio_out/` (git-ignored).

### Verify it end-to-end

1. Dashboard → **Complaints**: your new complaint is listed.
2. Open it → **History** shows the registration event.
3. Dashboard → **Call Monitoring**: the call appears with duration and language.

---

## 6. Switch on real Sarvam speech

1. Create an API key at <https://dashboard.sarvam.ai>.
2. Edit `.env`:

   ```env
   SARVAM_API_KEY=your_real_key_here
   SARVAM_STT_MODEL=saaras:v4
   SARVAM_TTS_MODEL=bulbul:v3
   SARVAM_TTS_SPEAKER_ML=manisha
   SARVAM_TTS_SPEAKER_EN=manisha
   ```

   For lower latency, try `SARVAM_TTS_MODEL=bulbul:v4-flash`.

3. Restart the backend (`Ctrl+C`, then `uvicorn app.main:app --reload --port 8000`).
4. Check:

   ```bash
   curl http://127.0.0.1:8000/health
   ```

   `sarvam_stt` and `sarvam_tts` must now say `"live"`.

5. Test speech without a call:

   ```bash
   curl -X POST http://127.0.0.1:8000/api/v1/speech/tts \
     -H "X-Internal-Key: local-dev-internal-key" \
     -H "Content-Type: application/json" \
     -d '{"text":"നമസ്കാരം, നിങ്ങളുടെ കറണ്ട് ബിൽ റെഡിയാണ്.","language":"ml"}' \
     | python3 -c "import sys,json,base64; open('test_tts.wav','wb').write(base64.b64decode(json.load(sys.stdin)['audio_base64']))"
   ```

   Play `test_tts.wav`. It should be real Malayalam speech.

6. Redo Option A or C — you will now hear genuine Malayalam and English, and
   your spoken words will be transcribed by Saaras v4.

> **Code-mixed speech:** Saaras is called with `language_code="unknown"` so it
> detects Malayalam/English mixing automatically.

---

## 7. Switch on real phone calls (Twilio)

1. Create a Twilio account, verify your number, and buy a voice-capable number.
2. Expose your local backend over HTTPS:

   ```bash
   ngrok http 8000
   ```

   Copy the `https://xxxx.ngrok-free.app` URL.

3. Edit `.env`:

   ```env
   TWILIO_ACCOUNT_SID=ACxxxxxxxxxxxxxxxx
   TWILIO_AUTH_TOKEN=your_auth_token
   TWILIO_PHONE_NUMBER=+91xxxxxxxxxx
   PUBLIC_BASE_URL=https://xxxx.ngrok-free.app
   TWILIO_VALIDATE_SIGNATURE=true
   ```

4. Restart the backend.
5. In the Twilio Console → Phone Numbers → your number → **Voice Configuration**:

   - **A call comes in:** Webhook
   - **URL:** `https://xxxx.ngrok-free.app/api/v1/telephony/incoming`
   - **HTTP method:** POST

6. Dial your Twilio number from your phone and talk.

> Twilio must be able to reach your machine. Keep `ngrok` running for the whole
> call. Every webhook is signature-validated, so a wrong `TWILIO_AUTH_TOKEN` will
> produce a `403` and a `Reject` TwiML response.

---

## 8. Docker route (full stack, one command)

```bash
cp .env.example .env       # set SECRET_KEY / POSTGRES_PASSWORD / keys
cd infrastructure
docker compose up --build
```

| Service | URL |
|---|---|
| Dashboard | <http://localhost:8080> |
| API docs | <http://localhost:8080/docs> |
| Health | <http://localhost:8080/health> |

PostgreSQL runs in a container with a persistent volume; migrations and demo
seeding run automatically on start.

Stop: `docker compose down` · wipe data: `docker compose down -v`

---

## 9. Working with git (pull / push / PR)

```bash
# See what changed
git status
git diff

# Pull newest work
git fetch origin && git pull --rebase origin arena/075edb09-voice2kseb

# Push your own changes (same branch only)
git add -A
git commit -m "describe your change"
git push origin arena/075edb09-voice2kseb

# Open a pull request into main (if the CLI is installed)
gh pr create --base main --head arena/075edb09-voice2kseb \
  --title "Voice2KSEB phases 1-8" --fill
```

**Useful recovery commands**

| Situation | Command |
|---|---|
| You edited files and pull fails | `git stash && git pull --rebase && git stash pop` |
| You want to discard local edits | `git checkout -- .` |
| Verify which commit you're on | `git log -1 --oneline` |
| See all phase commits | `git log --oneline --all -20` |

---

## 10. Run the tests and evaluation

```bash
cd backend
source .venv/bin/activate
pytest -q                         # 77 tests
python -m app.cli.evaluate        # writes docs/evaluation-report.md
```

Expected tail:

```
77 passed
```

and evaluation:

```
language        : 97.5 %
consumer numbers: 100.0 % | phone false pos: 0
references      : 100.0 %
intent          : 70.5 % ( mock-deterministic )
consent safety  : 0 violations / 10 trials | pass: True
e2e registration: 100.0 %
```

---

## 11. Troubleshooting

| Symptom | Cause | Fix |
|---|---|---|
| `ModuleNotFoundError: No module named 'app'` | Running from the wrong folder | `cd backend` before `uvicorn`/`pytest` |
| `sqlite3.OperationalError: no such table` | Database not initialised | `python -m app.cli.seed --reset` |
| Dashboard shows "Could not load data" | Backend not running | Start uvicorn on port 8000 |
| Login fails | Seed data missing | `python -m app.cli.seed --reset` |
| Live call says "Live connection failed" | Backend down, or WS blocked | Check backend terminal; avoid proxies that block WebSockets |
| Mic button does nothing | Browser permission denied | Allow microphone for `localhost` in browser settings |
| CORS error in console | Frontend on an unexpected port | Add it to `CORS_ORIGINS` in `.env` |
| `SARVAM_API_KEY` set but still "mock" | `.env` not at repo root, or not restarted | `.env` lives next to `backend/`; restart uvicorn |
| Twilio webhook returns 403 | Signature mismatch | Check `TWILIO_AUTH_TOKEN` and that `PUBLIC_BASE_URL` exactly matches the ngrok URL |
| `disk I/O error` (SQLite) | Deleted the DB file while the server held it | Stop the server, delete `voice2kseb.db*`, re-seed |

Logs are structured JSON in production and human-readable in development.
Phone and consumer numbers are automatically redacted.

---

## 12. What to look at next

- [architecture.md](architecture.md) — how the pieces fit together
- [api-documentation.md](api-documentation.md) — every endpoint with examples
- [database-schema.md](database-schema.md) — tables and relationships
- [known-limitations.md](known-limitations.md) — what is **not** done yet
- [evaluation-report.md](evaluation-report.md) — measured results
