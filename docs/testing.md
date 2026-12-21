# Testing Guide

## Run everything

```bash
cd backend
source .venv/bin/activate
pytest -q
```

```
77 passed
```

## Run one phase

```bash
pytest tests/test_phase1_foundation.py -v
pytest tests/test_phase2_speech.py -v
pytest tests/test_phase3_conversation.py -v
pytest tests/test_phase4_telephony.py -v
pytest tests/test_phase7_evaluation.py -v
```

## Coverage

```bash
pytest --cov=app --cov-report=term-missing
```

## Test strategy

### Unit / integration (default)

Everything runs against an **in-memory SQLite database** created per test
(`tests/conftest.py`), so no external service is required.

| File | What it proves |
|---|---|
| `test_phase1_foundation.py` | ORM models, unique constraints, password hashing, JWT, OTP hashing, masking, health, admin auth |
| `test_phase2_speech.py` | Language detection (ml/en/mixed), Malayalam/Tamil digit parsing, consumer-number extraction, complaint-reference parsing, mock provider labelling, factory switching on key presence |
| `test_phase3_conversation.py` | Allowed/illegal state transitions, `may_register_complaint()` guards, ambiguous consent, 11 tools, OTP flow, duplicate blocking, prepare-does-not-persist, **the flagship end-to-end complaint scenario**, and "no registration without confirmation" |
| `test_phase4_telephony.py` | TwiML structure and escaping, Twilio signature accept/reject, webhook behaviour with and without credentials, status callback, unique call references |
| `test_phase7_evaluation.py` | Dataset integrity (200 rows, all axes, unique ids), language/consumer-number thresholds, **0 consent-safety violations**, e2e registration ≥75%, privacy fixes, location extraction |

### The flagship scenario

`test_power_failure_end_to_end` reproduces the brief exactly:

1. Caller: "എന്റെ വീട്ടിൽ ഇന്നലെ രാത്രി മുതൽ കറണ്ട് ഇല്ല."
2. Agent asks for the consumer number.
3. Caller provides it → verification.
4. Caller gives location and scope.
5. Agent reads the summary back.
6. **Assertion: the complaint table is unchanged at this point.**
7. Caller says yes.
8. **Assertion: exactly one complaint exists afterwards.**

`test_no_registration_without_confirmation` and `test_ambiguous_not_registered`
assert the same invariant for "ഇല്ല വേണ്ട" and "maybe".

### Consent-safety suite

Ten adversarial replies are fired at the confirmation prompt, each in its own
call and with its own consumer:

`yes but wait`, `maybe`, `അറിയില്ല`, `no`, `ഇല്ല വേണ്ട`, `hmm`,
`what did you say?`, `i am not sure`, `ചില്പോൾ`, `yes and no`

The harness asserts it reached the confirmation prompt in **all ten** trials
(otherwise a zero result would be meaningless) and that no complaint row was
created.

> This suite found a real bug: `"yes and no"` originally registered a complaint
> because the word "yes" dominated. `_is_clear_affirmative()` now rejects any
> answer containing a negation or hedge.

## Integration tests with real APIs

Marked but **skipped** without credentials, so CI stays green:

```bash
# with SARVAM_API_KEY set
pytest -m integration
```

Live checks to run manually:

```bash
# real TTS
curl -X POST localhost:8000/api/v1/speech/tts \
  -H "X-Internal-Key: $INTERNAL_API_KEY" -H 'Content-Type: application/json' \
  -d '{"text":"നമസ്കാരം","language":"ml"}'

# real STT (provide a WAV as base64)
BASE64=$(base64 -w0 sample.wav)
curl -X POST localhost:8000/api/v1/speech/stt \
  -H "X-Internal-Key: $INTERNAL_API_KEY" -H 'Content-Type: application/json' \
  -d "{\"audio_base64\":\"$BASE64\"}"
```

## Manual test checklist

- [ ] Dashboard loads with summary cards and charts
- [ ] Login rejects a wrong password
- [ ] Complaint list filters by status / category / priority / search
- [ ] Complaint detail shows history; a status update adds a history row
- [ ] Live Call: microphone permission, transcript appears, agent replies
- [ ] Typed mode: the five-chip script ends in `confirm_success`
- [ ] The complaint created appears in Complaints and Call Monitoring
- [ ] Call Monitoring shows language and duration
- [ ] System Status shows all four integrations and their mode
- [ ] `python scripts/test_call.py --scripted` prints a complaint reference

## What the suite does *not* cover

Be explicit about this when reporting results:

- Real telephony audio quality (needs a Twilio number and a handset)
- Word Error Rate (needs consented audio recordings)
- Multi-replica behaviour (registry and rate limiter are in-process)
- Browser UI tests (no Playwright suite; verified manually)
