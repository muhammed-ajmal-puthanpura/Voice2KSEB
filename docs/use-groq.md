# Using Groq as the LLM — step by step

Groq replaces the deterministic keyword router with a real language model so the
agent holds a natural conversation instead of keyword-matching.

> **Groq is the brain, not the voice.** Hearing Malayalam or English audio still
> needs a **Sarvam** key for STT and TTS (`SARVAM_API_KEY`). With only Groq the
> agent thinks with a real model but speaks in mock audio (a test tone). The
> dashboard's typed test mode is fully usable with Groq alone.

---

## ⚠️ Read this before you pick a model

Most Groq tutorials online tell you to use `llama-3.3-70b-versatile`.
**That model is Enterprise-only on Groq now** and removed from the free and
developer tiers. If you copy an old tutorial you will get a `404` / "model does
not exist" error and assume the code is broken.

Use the current free-tier production models instead:

| Model | Tool calling | Notes |
|---|---|---|
| `openai/gpt-oss-120b` | ✅ | **Default.** Best quality of the free tier. |
| `openai/gpt-oss-20b` | ✅ | Faster and cheaper; slightly weaker. |
| `llama-3.3-70b-versatile` | ✅ | ❌ Enterprise only — do not use. |

Both `gpt-oss` models are **reasoning** models: they think before answering. The
provider handles that for you (larger token budget, `reasoning_effort=low`) so
replies are not truncated and voice latency stays reasonable.

---

## Part 1 — Pull the new code

You need the commits that add the Groq provider. The code lives on the
development branch, **not** `main`.

### If you have never cloned it

```bash
git clone -b arena/075edb09-voice2kseb https://github.com/muhammed-ajmal-puthanpura/Voice2KSEB.git
cd Voice2KSEB
```

The `-b` is essential — `main` contains only a `README.md`.

### If you already have it cloned

```bash
cd Voice2KSEB

# 1. See where you are
git status
git branch --show-current

# 2. Fetch the newest commits
git fetch origin

# 3. Switch to the development branch (skip if already on it)
git checkout arena/075edb09-voice2kseb

# 4. Pull
git pull origin arena/075edb09-voice2kseb

# 5. Confirm you have the Groq work
git log --oneline -5
```

You should see `feat(groq): ...` near the top.

### If `git pull` complains about local changes

Your edits would be overwritten. Either keep them aside:

```bash
git stash
git pull origin arena/075edb09-voice2kseb
git stash pop
```

or discard them (only if you are sure):

```bash
git checkout -- .
git pull origin arena/075edb09-voice2kseb
```

### Verify the files actually arrived

```bash
ls backend/app/cli/check_llm.py          # the connection checker
grep -c groq backend/app/core/config.py  # should be > 0
```

If either fails, you are on the wrong branch — run `git branch --show-current`.

### Update dependencies

The Groq provider uses `httpx`, which is already pinned, so this is usually a
no-op — but run it anyway, because earlier commits changed `passlib`/`bcrypt`:

```bash
cd backend
source .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install -r requirements.txt
cd ..
```

If `pip install` reports `passlib` as missing, that is expected — it was removed
on purpose. The app now calls `bcrypt` directly.

---

## Part 2 — Get a Groq API key

1. Go to <https://console.groq.com/keys>
2. Sign in (Google/GitHub works).
3. Click **Create API Key**, name it `voice2kseb`, copy the value.
   It starts with `gsk_`. You cannot see it again — paste it somewhere safe.
4. The **free tier** gives 30 requests/minute, 1,000/day, 8,000 tokens/minute.
   That is enough for testing. Watch the token limit: this agent can make two
   calls per turn (decide + phrase).

---

## Part 3 — Configure `.env`

Open `.env` in the repository root (next to `backend/`, **not** inside it):

```bash
nano .env
```

Set these:

```env
# Use Groq as the language model
LLM_PROVIDER=groq
GROQ_API_KEY=gsk_your_real_key_here

# Defaults are already correct, but be explicit:
GROQ_MODEL=openai/gpt-oss-120b
GROQ_BASE_URL=https://api.groq.com/openai/v1
GROQ_REASONING_EFFORT=low
```

Leave everything else alone for now. `SARVAM_API_KEY` stays empty unless you
want real audio.

> **Why two `openai`-looking settings?** `GROQ_*` is a dedicated provider. There
> is also a generic `OPENAI_BASE_URL` for any OpenAI-compatible server. Use the
> `GROQ_*` settings for Groq — they add the reasoning-model handling.

---

## Part 4 — Verify the key works (do this before anything else)

Restart the backend, then run the checker:

```bash
cd backend
source .venv/bin/activate
python -m app.cli.check_llm
```

### What success looks like

```
Provider : groq
Mode     : live
Model    : openai/gpt-oss-120b
Endpoint : https://api.groq.com/openai/v1
Effort   : low
------------------------------------------------------------
✅ Provider is live — groq
✅ Chat completion — 312 ms
✅ Tool calling — called report_intent
✅ Natural phrasing — Okay, so it's a power failure at Kollam. Shall I go ahead?
------------------------------------------------------------
✅ All critical checks passed. The agent will use a real model.

Reminder: Groq serves the LLM only. Hearing Malayalam audio still needs SARVAM_API_KEY.
```

You can also check over HTTP:

```bash
curl -s http://127.0.0.1:8000/api/v1/llm-status | python3 -m json.tool
```

```json
{
  "llm_mode": "live",
  "provider": "groq",
  "model": "openai/gpt-oss-120b",
  "endpoint": "https://api.groq.com/openai/v1",
  "reasoning_effort": "low"
}
```

`llm_mode` **must** say `live`.

### If it fails

| What you see | Cause | Fix |
|---|---|---|
| `❌ Provider is MOCK` | Key not loaded | `.env` must sit next to `backend/`, not inside it. Restart uvicorn. |
| `❌ Chat completion — Groq 401: Invalid API Key` | Wrong/expired key | Re-create the key at console.groq.com/keys |
| `Groq 404: The model ... does not exist` | Using an enterprise-only model | Set `GROQ_MODEL=openai/gpt-oss-120b` |
| `Groq 429: rate limit` | Free tier limit hit | Wait a minute, or lower request rate |
| `Groq 400: reasoning_effort` | Old model without reasoning | Use `GROQ_MODEL=openai/gpt-oss-20b` |
| `⚠️ Model did not emit a tool call` | Weak/small model | Not fatal — the deterministic router covers it — but try `gpt-oss-120b` |
| `⚠️ Phrasing fell back to the template` | Reply rejected by the grounding guard, or phrasing disabled | Check `LLM_PHRASING_ENABLED=true` and the backend logs |

---

## Part 5 — Run a real conversation

```bash
# terminal 1
cd backend && source .venv/bin/activate
uvicorn app.main:app --reload --port 8000

# terminal 2
cd frontend && npm run dev
```

Open <http://localhost:3000>, log in `admin@kseb.local` / `admin123`, go to
**Live Call Test** → **Typed test mode** → **Start call**, then send:

| # | Send | Expect |
|---|---|---|
| 1 | `എന്റെ വീട്ടിൽ ഇന്നലെ മുതൽ കറണ്ട് ഇല്ല.` | Asks for the consumer number |
| 2 | `1140022233344` | Speaks a demo OTP |
| 3 | the 6-digit OTP | Confirms, asks for details |
| 4 | `കൊല്ലം, എന്റെ വീട്ടിൽ മാത്രം` | **Reads the complaint back in natural words** |
| 5 | `അതെ` | Registers, gives a reference |

The difference from mock mode is step 4 and 5: you get
*"Okay so it's a വൈദ്യുതി മുടക്കം at കൊല്ലം… Is that right?"* rather than a
labelled form dump.

Or skip the browser entirely:

```bash
python scripts/test_call.py --scripted
```

---

## Part 6 — Tune it

```env
LLM_TEMPERATURE=0.4          # higher = more varied wording, more risk
GROQ_REASONING_EFFORT=low    # low = fast (good for voice); medium/high = slower
LLM_PHRASING_ENABLED=true    # false = instant templates, robotic but safest
GROQ_MODEL=openai/gpt-oss-20b  # cheaper/faster if 120b is too slow
```

**Latency reality:** each turn that states a fact makes two LLM calls (decide,
then phrase). On Groq that is typically fast, but measure rather than assume:

```bash
curl -s -H "Authorization: Bearer $TOKEN" \
  localhost:8000/api/v1/dashboard/latency | python3 -m json.tool
```

If it is too slow, set `LLM_PHRASING_ENABLED=false` — the workflow stays fully
intelligent, only the wording becomes templated.

Watch your **token budget**: the free tier is 8,000 tokens/minute and this agent
sends a sizeable system prompt each turn. Heavy testing can hit that ceiling;
the error shows as `Groq 429`.

---

## What Groq does and does not do

| Works with Groq only | Still needs Sarvam |
|---|---|
| Understanding intent in Malayalam/English | Turning speech into text (STT) |
| Natural wording of replies | Speaking replies aloud (TTS) |
| Tool calling, validation, complaint flow | Real phone-call audio |
| Typed test mode end to end | Microphone mode with real accuracy |

To hear it properly:

```env
SARVAM_API_KEY=your_sarvam_key
```
Then `llm_mode` stays `groq` and `sarvam_stt` / `sarvam_tts` flip to `live` in
`/health`.

---

## Honest limitations

- The Groq provider is tested against **mocked HTTP responses and a local stub
  server**, not against Groq's live API — no key existed in the development
  environment. `python -m app.cli.check_llm` is the real test; run it first.
- Groq's free-tier limits (30 req/min, 8k tokens/min) will throttle a busy test
  session.
- `gpt-oss` models are reasoning models; they are slower per turn than a plain
  instruct model, which is why `GROQ_REASONING_EFFORT=low` is the default.
- Groq has **no Malayalam-optimised model**. It understands and replies in
  Malayalam reasonably, but a Sarvam model is likely better for pure Malayalam
  nuance. Compare both if quality matters.
- The grounding guard blocks invented **numbers** only. Prompt rules in
  `backend/app/conversation/prompts.py` still govern everything else.
