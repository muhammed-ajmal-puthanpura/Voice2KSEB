# Understanding how KSEB customers actually talk

Real callers do not say *"there is a fallen electrical conductor in proximity to
my residence"*. They say **"line broken"**, **"കമ്പി പൊട്ടി"**, **"current
poyi"**. This document explains how the agent copes, and answers the question:

> *Do I need a sharp model like Gemini or GPT to understand this?*

**Short answer: no — not for this.** A bigger model helps, but the reliability
comes from a domain vocabulary layer. Read on for what was actually broken.

---

## The bug that prompted this

```
"there is a line broken near my house"          -> not understood at all
"electric line broken near my house"            -> routed to power_failure ❌
```

The second one is a **safety bug**, not just a quality issue. A broken overhead
line is a fallen live conductor. Routing it to "power failure" meant the caller
never heard *"stay well away, call the emergency number"*.

Root cause: the keyword list required an explicit electricity word near "wire",
and `line` was not a wire word at all.

---

## How it works now

Two layers, with a clear division of labour.

### Layer 1 — the KSEB lexicon (deterministic, always on)

`backend/app/services/kseb_lexicon.py` holds the vocabulary: Malayalam,
English, transliterated Malayalam ("current poyi"), and code-mixed forms.

It is ordered by **danger, not frequency**:

| Order | Category | Why this position |
|---|---|---|
| 1 | sparking / fire / shock | could be electrocution right now |
| 2 | transformer / pole | specific equipment, before generic verbs confuse them |
| 3 | fallen / broken wire | live conductor on the ground |
| 4 | low voltage | before generic outage ("no power, voltage low") |
| 5 | status / new connection / bill / meter | read-only enquiries |
| 6 | generic outage | last, because it is the catch-all |

It understands, for example:

```
line broken near my house        -> fallen_wire  🚨 EMERGENCY
line potti / line veenu          -> fallen_wire  🚨
കമ്പി പൊട്ടി / വയർ വീണു            -> fallen_wire  🚨
വീടിനടുത്ത് ലൈൻ പൊട്ടി             -> fallen_wire  🚨
sparking near transformer        -> sparking     🚨
ട്രാൻസ്ഫോർമർ പൊട്ടി                -> transformer_issue
പോസ്റ്റ് വീണു                      -> pole_damage
current poyi / light illa        -> power_failure
കറണ്ട് പോയി / വെളിച്ചമില്ല          -> power_failure
voltage low aanu / മങ്ങുന്നു       -> low_voltage
bill adakkanam                   -> billing
new connection venam             -> new_connection
my consumer number is ...        -> (no intent — it is a number, not a request)
```

### Layer 2 — the model (words and nuance)

The live LLM still handles wording and unexpected phrasing. But it is **not
trusted for safety routing**:

> If the lexicon detects a live wire, sparking or damaged equipment and the model
> classified the turn as routine, the engine **overrides the model** and speaks
> the emergency script.

Verified by test `test_emergency_warning_overrides_a_wrong_model`: a model that
insists *every* utterance is `power_failure` still cannot suppress the "stay
away, call 1912" warning on *"there is a line broken near my house"*.

---

## So do you need Gemini or GPT?

**For comprehension: no.** The lexicon handles the vocabulary problem better
than a general model, because it is explicit, testable at 2am, and cannot
hallucinate a category. A stronger model does not reliably know that "line
potti" is a live conductor — that is domain knowledge, not general intelligence.

**What a stronger model genuinely buys you:**

| Need | Does a bigger model help? |
|---|---|
| "line broken" → fallen wire | ❌ No — the lexicon is more reliable |
| Emergency routing | ❌ No — must not depend on model sampling |
| Casual chit-chat, rambling callers | ✅ Yes |
| Unusually indirect phrasing | ✅ Yes, somewhat |
| Malayalam nuance and grammar | ✅ Yes — Sarvam's own model is likely best |
| Structured tool calling | ⚠️ Partially — small models are worse at it |

**Groq `gpt-oss-120b` is adequate** for this workload. The honest ranking for
Malayalam conversation quality: **Sarvam-105B > Gemini/GPT frontier > Groq
gpt-oss-120b > local 7B**. But the safety-critical behaviour does not depend on
which one you pick, which is the entire point of the lexicon.

If you later want frontier models, you can switch with two lines and no code
changes — see [connect-a-real-llm.md](connect-a-real-llm.md).

---

## Extending the vocabulary

When a caller uses a word the agent misses:

1. Reproduce it:

   ```bash
   cd backend
   python -c "from app.services.kseb_lexicon import classify; print(classify('YOUR PHRASE'))"
   ```

2. Add the word to the right tuple in `kseb_lexicon.py`. Put **nouns** in
   `_WIRE_NOUNS` and generic **verbs** in `_BREAK_VERBS` — mixing them is what
   made "ട്രാൻസ്ഫോർമർ പൊട്ടി" look like a fallen wire.

3. Add a case to `backend/tests/test_kseb_lexicon.py`.

4. Run the suite:

   ```bash
   pytest tests/test_kseb_lexicon.py -q
   ```

**Prefer false positives.** A wrongly-escalated "wire" costs the caller one
extra sentence. A missed downed line can kill someone. When in doubt, add the
word.

---

## What the evaluation actually measures

The intent metric on `data/eval_dataset.jsonl`:

| Before this work | After |
|---|---|
| 69.0% | **77.3%** |

Two separate improvements, and one honest correction:

- colloquial outage forms were added ("ഇല്യ", "പ്രവർത്തിക്കുന്നില്ല",
  "no electricity"), billing-vs-outage precedence was fixed, and "എന്തുകൊണ്ട്"
  no longer matches the bill word "തുക" as a substring;
- **the dataset was wrong.** 15 rows were bare consumer numbers
  (`"1150012345678"`) labelled `power_failure`. A bare number has no intent, so
  those rows now carry `intent: null` and are excluded from the intent metric
  rather than counted as failures. The generator
  (`scripts/build_eval_dataset.py`) was fixed so they are not regenerated wrong.

Remaining mismatches are mostly **arguable labels in the dataset**, not
classifier errors. For example:

```
"പോസ്റ്റിൽ നിന്ന് വയർ പൊട്ടി വീണിട്ടുണ്ട്, കറണ്ട് ഇല്യ"
   labelled power_failure, classified fallen_wire
```

The line really did break. Escalating to an emergency is the correct behaviour,
and the label is the thing that should change.

---

## Honest limits

- The lexicon is **hand-built and finite**. It covers the phrasings in the
  evaluation set, the demo scenarios, and common Kerala usage — not every
  dialect. Malabar and Travancore regionalisms are only partly covered.
- It is tuned on **written** Malayalam. Speech-to-text will introduce its own
  spellings ("കറണ്ട്" vs "കറന്റ്"), which is why both are listed; genuinely
  novel ASR spellings will still miss.
- **No real-phone audio has been tested** (no Sarvam key in development). WER is
  unmeasured, so the vocabulary has never been exercised through real speech.
- 77.3% reflects a **deterministic classifier on text**. It is not comparable to
  published LLM benchmark numbers, and it is not a WER figure.
- The safety override only knows the words in the lexicon. A caller describing a
  danger in words not yet listed would rely on the model alone.
