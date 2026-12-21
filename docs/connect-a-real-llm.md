# Connecting a real LLM (and making it sound human)

By default the agent runs a **deterministic keyword router** because no API key
is configured. This guide switches it to a real language model.

Two separate things have to be true for callers to hear a human-sounding agent:

1. **A real model is answering** — this page.
2. **The backend uses it for the words, not just the intent** — also this page;
   see [How the wording works](#how-the-wording-works).

---

## 1. Pick a provider

| Provider | Get a key | Best for |
|---|---|---|
| **Sarvam** (`sarvam-105b-conversations`) | <https://dashboard.sarvam.ai> | Native Malayalam; one key for STT, TTS and LLM |
| **OpenAI** | <https://platform.openai.com/api-keys> | Strongest general reasoning |
| **Groq** | <https://console.groq.com/keys> | Fastest token throughput (cheap) |
| **Gemini** | <https://aistudio.google.com/apikey> | Generous free tier |
| **Ollama / LM Studio** | local | No per-token cost, private |

> **The LLM is separate from speech.** Hearing Malayalam audio needs a *Sarvam*
> key (`SARVAM_API_KEY`). Any LLM can still *think* and write the words, but the
> voice itself comes from Sarvam. Using one Sarvam key for everything is the
> simplest setup.

---

## 2. Option A — Sarvam (one key for speech + brain)

```bash
# .env
SARVAM_API_KEY=your_sarvam_key
LLM_PROVIDER=sarvam
SARVAM_LLM_MODEL=sarvam-105b-conversations
```

Restart the backend, then confirm:

```bash
curl -s http://127.0.0.1:8000/api/v1/llm-status | python3 -m json.tool
```

```json
{
  "llm_mode": "live",
  "provider": "sarvam",
  "model": "sarvam-105b-conversations",
  "endpoint": "https://api.sarvam.ai/v1",
  "phrasing_enabled": true
}
```

`llm_mode` must read `live`. Anything else means the key did not load.

---

## 3. Option B — OpenAI

```bash
# .env
LLM_PROVIDER=openai
OPENAI_API_KEY=sk-...
OPENAI_MODEL=gpt-4o-mini
```

---

## 4. Option C — Groq (fast and cheap)

Groq has a **dedicated provider** with reasoning-model handling — use it rather
than the generic OpenAI shim. Full walkthrough: [use-groq.md](use-groq.md).

```bash
# .env
LLM_PROVIDER=groq
GROQ_API_KEY=gsk_...
GROQ_MODEL=openai/gpt-oss-120b
```

> Do **not** use `llama-3.3-70b-versatile` — it is Enterprise-only on Groq now
> and is no longer on the free tier.

---

## 5. Option D — Gemini

```bash
# .env
LLM_PROVIDER=gemini
GEMINI_API_KEY=AIza...
GEMINI_MODEL=gemini-2.0-flash
```

---

## 6. Option E — a local model (no cost, fully private)

**Ollama:**

```bash
curl -fsSL https://ollama.com/install.sh | sh
ollama pull qwen2.5:7b          # good multilingual small model
ollama serve                    # usually already running on :11434
```

```bash
# .env
LLM_PROVIDER=openai             # Ollama exposes an OpenAI-compatible API
OPENAI_BASE_URL=http://127.0.0.1:11434/v1
OPENAI_MODEL=qwen2.5:7b
OPENAI_API_KEY=not-needed
```

> Warning: a 7B model is noticeably weaker at Malayalam and at reliably calling
> tools. For production-quality Malayalam, use Sarvam or a frontier model.
> If the model is slow, keep `LLM_PHRASING_ENABLED=false` so replies stay snappy.

---

## How the wording works

A deterministic state machine decides **every fact**: the complaint reference,
the OTP, the bill amount, whether registration succeeded. The LLM is used for
two jobs, in two places:

| Job | Where | What the model may do |
|---|---|---|
| Decide the next action | `_llm_turn` | Pick a tool (`classify_intent`, `get_billing_information`, …) |
| Choose the words for a decided fact | `app/conversation/phrasing.py` | Rewrite a grounded fact bundle into one spoken turn |

### Why not just let the LLM say whatever it wants?

Because this is a utility helpline. A model allowed to free-form will eventually
say *"your complaint is registered, reference KSEB-261212-999999"* for a
complaint that was never created, or promise *"a lineman will reach you in two
hours"*. Both are worse than sounding slightly stiff.

So the phrasing layer sends the model a **closed bundle of facts** and rejects
any reply that adds a number the bundle did not contain:

```
WHAT YOU MUST SAY: Read the complaint back in plain words and ask them to confirm it.
LANGUAGE: ml
FACTS (the only values you may mention):
  - problem: വൈദ്യുതി മുടക്കം
  - place: കൊല്ലം
  - scope: നിങ്ങളുടെ വീട്ടിൽ മാത്രം
  - question: Is this correct?
```

If the model answers *"within 2 hours"*, the `2` is not in the bundle, so the
reply is **discarded** and the deterministic template is spoken instead. A call
can therefore never be lied to, and can never stall waiting for a model:
config missing, provider down, or a weird reply all fall back to the template.

### What it sounds like

Template (no key) versus live model, same facts:

```
Before  ഞാൻ ഒരു പരാതി തയ്യാറാക്കി. തരം: വൈദ്യുതി മുടക്കം. സ്ഥലം: കൊല്ലം.
        വിവരണം: കൊല്ലം, എന്റെ വീട്ടിൽ മാത്രം. അതെ, നിങ്ങളുടെ വീട്ടിൽ മാത്രം.
        ഈ വിവരങ്ങൾ ശരിയാണോ? അതെ അല്ലെങ്കിൽ അല്ല എന്ന് പറയാമോ?

After   Okay so it's a വൈദ്യുതി മുടക്കം at കൊല്ലം, നിങ്ങളുടെ വീട്ടിൽ മാത്രം.
        Is that right?

Before  ഡെമോ മോഡിലാണ് പ്രവർത്തിക്കുന്നത്. ഒടിപി കോഡ് 902667, ആവർത്തിക്കുന്നു:
        902667. ഇത് ഒരു ഡെമോ കോഡ് മാത്രമാണ്. അക്കങ്ങൾ പറയാമോ?

After   This is demo mode, so the code is 902667 — just a demo code, not a real
        SMS. Say those digits back when ready.

Before  പരാതി രജിസ്റ്റർ ചെയ്തു. റഫർ��ൻസ് നമ്പർ KSEB 261212 754139. ഇത്
        കുറിച്ചുവയ്ക്കാമോ? വേറെ എന്തെങ്കിലും സഹായം വേണോ?

After   All set — your complaint is registered. The reference is KSEB 261212
        754139. Worth noting down.
```

### Tuning the style

```bash
LLM_TEMPERATURE=0.4            # higher = more varied wording
LLM_PHRASING_ENABLED=true      # false = pure templates (fast, robotic, safest)
LLM_PHRASING_TEMPERATURE=0.45
```

The persona (warm, short sentences, one question per turn, no markdown) lives in
`backend/app/conversation/prompts.py`. Edit `PHRASING_SYSTEM_PROMPT` to change
the voice; edit `SYSTEM_PROMPT` to change how the model reasons.

---

## Verifying it is really live

```bash
# 1. which brain is answering?
curl -s localhost:8000/api/v1/llm-status | python3 -m json.tool

# 2. place a call and watch the wording change
python scripts/test_call.py --scripted
```

`llm_mode: "live"` plus natural phrasing means the real model is in the loop.

### Test the wiring without any key

A stub OpenAI-compatible server ships with the repo:

```bash
python scripts/fake_openai_server.py --port 8080
```

```bash
# .env
LLM_PROVIDER=openai
OPENAI_BASE_URL=http://127.0.0.1:8080/v1
OPENAI_MODEL=stub-natural
OPENAI_API_KEY=not-needed
```

This proves the plumbing (provider, tool parsing, phrasing) end to end. It is a
**stub, not a model** — it returns scripted sentences, so never quote its output
as evidence of model quality.

---

## Troubleshooting

| Symptom | Cause | Fix |
|---|---|---|
| `llm_mode` stays `mock` | Key not loaded | `.env` must sit next to `backend/`; restart uvicorn |
| Warning `provider selected but no API key` in logs | Key empty | Fill `OPENAI_API_KEY` / `SARVAM_API_KEY` |
| Replies are correct but stiff | Templates used | `LLM_PHRASING_ENABLED=true`, and check `llm_mode` is `live` |
| Replies are odd/invented | Model too small or temperature high | Lower `LLM_TEMPERATURE`; use a better model |
| Model ignores tools, call repeats itself | Model can't do function calling | Fixed by the deterministic router safety net; still prefer a tool-capable model |
| Malayalam appears in English sentences | Code-mixed output | Expected; set `LLM_PHRASING_ENABLED=false` for pure templates |
| Local model is very slow | Model size / CPU | Use a smaller model or `LLM_PHRASING_ENABLED=false` |
| `401` from provider | Bad key | Re-check the key and that billing is enabled |

---

## Cost and latency notes

- Every caller turn makes **one** LLM call for the decision, plus **one** more
  for phrasing when a fact has to be spoken. Budget accordingly.
- Phrasing adds roughly one round trip (~200–600 ms on hosted APIs) to the turns
  that read back a summary, an OTP, a bill or a reference. Turn it off if you
  need the absolute minimum latency.
- Measure real numbers with `GET /api/v1/dashboard/latency` rather than guessing.

---

## Honest limitations

- The phrasing layer is verified with a **stub provider**, not against Sarvam,
  OpenAI or Gemini live (no credentials in the development sandbox). The first
  real-key run is the true test.
- The grounding guard rejects *numbers* that were not supplied. It cannot detect
  a fabricated *sentence* with no digits (e.g. a vague promise). Keep
  `SYSTEM_PROMPT`'s hard rules in place and test any prompt change.
- Small local models (≤7B) are noticeably weaker in Malayalam and at tool use.
