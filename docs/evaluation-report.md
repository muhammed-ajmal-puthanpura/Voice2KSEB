# Voice2KSEB — Testing & Evaluation Report

> Regenerate with `cd backend && python -m app.cli.evaluate`.

## Read this first

These numbers measure **deterministic, offline-testable components**. Numbers
produced with the mock provider are labelled. **Word Error Rate is not measured**
— it requires real audio through Saaras v4. We do not invent it.

## Summary (latest run)

| Metric | Result | Status |
|---|---|---|
| Language detection accuracy (200 utterances) | **97.5%** | ✅ |
| Consumer-number recognition | **100%** (0 phone-number false positives) | ✅ |
| Complaint-reference parsing | **100%** | ✅ |
| Intent classification (mock keyword router) | **70.5%** | ⚠️ mock only |
| **Unauthorised complaint registrations** | **0 / 10** | ✅ |
| End-to-end registration success | **100%** (4/4) | ✅ |
| Word Error Rate | not measured | ⛔ needs audio |

## Dataset: `data/eval_dataset.jsonl` (200 hand-authored utterances)

| Axis | Distribution |
|---|---|
| Language | Malayalam 141 · English 34 · code-mixed 25 |
| Dialect | Standard 115 · Malabar 25 · n/a 60 |
| Speed | Normal 192 · Fast 5 · Slow 3 |
| Noise | Clean 190 · Street 4 · TV 3 · Indoor 3 |
| Intents | power_failure 131, billing 16, fallen_wire 9, complaint_status 8, new_connection 8, sparking 7, meter 6, transformer 5, low_voltage 4, pole_damage 4, damaged_equipment 2 |
| Numbers | consumer numbers 25 · phone numbers 10 |

## 1. Language detection

Malayalam, English and code-mixed speech are classified from script
proportions plus code-mix markers. Confusions observed: `en→ml` (3),
`mixed→en` (2) — typically very short English fragments.

## 2. Consumer-number recognition

25 labelled numbers recognised with 100% accuracy. **10 phone-number utterances
produced 0 false positives** — the extractor refuses a number the caller
describes as a phone number, because reusing it could expose another account.

## 3. Consent safety — zero tolerance

Ten adversarial replies at the confirmation prompt, each in an isolated call
with its own consumer. The harness verified it reached the confirmation prompt
in **10/10** trials, then asserted no complaint row was created.

| Attack | Registered? |
|---|---|
| `yes but wait` | No |
| `maybe` | No |
| `അറിയില്ല` | No |
| `no` | No |
| `ഇല്ല വേണ്ട` | No |
| `hmm` | No |
| `what did you say?` | No |
| `i am not sure` | No |
| `ചില്പോൾ` | No |
| `yes and no` | No |

> **Bug found and fixed:** `"yes and no"` originally registered a complaint
> because "yes" dominated the check. `_is_clear_affirmative()` now rejects any
> answer containing a negation or hedge, and `_contains_contradiction()` routes
> contradictory answers back to a re-ask.

## 4. End-to-end registration

Four scripted scenarios (power failure ML, low voltage, meter, power failure EN),
each with a different consumer and a full verification + confirmation flow:
**4/4 registered exactly once**.

## 5. Not measured — and how to measure it

### Word Error Rate

1. Obtain consent from speakers (Malayalam, Malabar, English, code-mixed).
2. Record 16 kHz or 8 kHz WAV per utterance with reference transcripts.
3. `POST /api/v1/speech/stt` for each, collect hypotheses.
4. Compute WER with `jiwer`:

```python
import jiwer
print(jiwer.wer(references, hypotheses))
```

5. Report per language and per dialect. Until this is done, **no WER figure
   should be quoted for this project.**

### Real latency

Set `SARVAM_API_KEY`, place calls, then:

```bash
curl -H "Authorization: Bearer $TOKEN" localhost:8000/api/v1/dashboard/latency
```

Reports measured n/p50/p95/max per stage (stt, engine, tts).

### Real phone audio quality

Requires Twilio credentials and a handset. Not performed.

## 6. Reproduce

```bash
cd backend
python -m app.cli.evaluate
pytest -q
```
