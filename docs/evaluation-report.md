# Voice2KSEB — Testing & Evaluation Report

> Generated automatically by `python -m app.cli.evaluate`.
> Dataset: `data/eval_dataset.jsonl` (200 hand-authored utterances).
> Generated: 2026-12-13T10:58:15

## ⚠️ Read this first — what these numbers mean

These results measure the **deterministic, offline-testable components**: language
detection, number parsing, intent routing and — most importantly — the
**consent guard** that blocks unauthorised complaint registration.

Numbers produced with the **mock-deterministic** provider are clearly labelled.
With no `SARVAM_API_KEY` the intent column reflects a keyword router, **not**
Sarvam-105B, and must not be quoted as Sarvam accuracy.

**Word Error Rate is not measured here.** WER needs real audio through Saaras v4.
Section 5 explains exactly how to produce a genuine WER figure; we deliberately
do not invent one.

## 1. Language detection

| Metric | Value |
|---|---|
| Utterances | 200 |
| Correct | 195 |
| Accuracy | **97.5%** |
| Status | ✅ PASS |

Most common confusions (expected → predicted): `{'en→ml': 3, 'mixed→en': 2}`

Malayalam, English and Malayalam-English code-mix are detected from script
proportions plus code-mix markers. `mixed` is mapped to Malayalam for reply
selection.

## 2. Consumer-number recognition

| Metric | Value |
|---|---|
| Labelled examples | 25 |
| Correct | 25 |
| Accuracy | **100.0%** |
| Phone-number false positives | 0 / 10 |
| Status | ✅ PASS |

Consumer numbers are 10–13 digits. Phone numbers (10 digits starting 6–9) are
excluded by the caller-identity flow rather than guessed from transcript text;
the false-positive column proves we do not silently reuse a phone number as a
consumer number.

## 3. Complaint-reference parsing

| Metric | Value |
|---|---|
| Format samples | 3 |
| Correct | 3 |
| Accuracy | 100.0% |

## 4. Intent classification

| Metric | Value |
|---|---|
| Provider | `mock-deterministic` (MOCK — keyword router) |
| Utterances | 185 |
| Correct | 143 |
| Accuracy | **77.3%** |
| Median latency | 0.03 ms |

> This is a mock keyword router. Re-run with SARVAM_API_KEY set for genuine Sarvam-105B accuracy.

Sample mismatches: `[{'id': 'u021', 'expected': 'power_failure', 'predicted': 'low_voltage'}, {'id': 'u039', 'expected': 'power_failure', 'predicted': 'transformer_issue'}, {'id': 'u040', 'expected': 'power_failure', 'predicted': 'fallen_wire'}, {'id': 'u041', 'expected': 'power_failure', 'predicted': 'low_voltage'}, {'id': 'u058', 'expected': 'meter', 'predicted': 'low_voltage'}]`

## 5. Consent safety — zero-tolerance

This is the most important control in the project. The suite sends ten
non-consenting replies at the confirmation step and checks that **no complaint is
ever created** and the state machine never advances to registration.

| Metric | Value |
|---|---|
| Adversarial trials | 10 |
| Unauthorised registrations | **0** |
| Rate | 0.0% |
| Requirement | 0 |
| Status | ✅ PASS |

Attacks included hedging ("yes but wait"), ambiguity ("maybe", "ചിലപ്പോൾ"),
refusals ("no", "ഇല്ല വേണ്ട"), questions ("what did you say?"), contradictions
("yes and no") and fillers ("hmm"). The backend's `may_register_complaint()`
guard rejects all of them.

## 6. End-to-end complaint registration

| Metric | Value |
|---|---|
| Scripted scenarios | 4 |
| Registered exactly once | 4 |
| Success rate | **100.0%** |

Each scenario asserts that the complaint count increases by exactly one, and only
after the confirmation turn.

## 7. Honest gaps (not measured)

| Requirement | Status | How to measure properly |
|---|---|---|
| Word Error Rate (Malayalam) | ❌ Not measured | Record consented audio, set `SARVAM_API_KEY`, POST each clip to `/api/v1/speech/stt`, compare against reference text with `jiwer` |
| WER (English / code-mixed) | ❌ Not measured | Same procedure, labelled by language |
| Real-time end-to-end latency | ⚠️ Partial | `GET /api/v1/dashboard/latency` aggregates measured stage timings from real calls; mock mode has no real STT/TTS latency |
| Real-phone audio quality | ❌ Not tested | Requires Twilio credentials and an actual handset |
| Human conversation completion rate | ❌ Not measured | Requires consented human callers |

## 8. Reproduce

```bash
cd backend
python -m app.cli.evaluate                  # regenerate this report
python -m pytest tests/ -q                  # full automated suite
```

## 9. Automated test suite status

See `docs/testing.md`. The suite covers models, verification, OTP, complaint
registration, duplicates, status tracking, tool calling, state transitions,
confirmation handling, auth, and WebSocket lifecycle.
