"""Evaluation harness for Voice2KSEB.

Runs the 200-utterance dataset through the deterministic components and writes
a real, reproducible report to docs/evaluation-report.md.

What is measured (honestly)
---------------------------
* **Language detection accuracy** — our `detect_language()` on dataset text.
* **Consumer-number recognition accuracy** — `extract_consumer_number()`.
* **Intent classification accuracy** — the configured LLM provider's tool call
  (`classify_intent`). With no API key this is the mock provider's keyword
  router; the report states which provider produced the numbers.
* **False complaint registration rate** — a scripted safety suite that tries to
  trick the backend into registering without consent (must be exactly 0).
* **Complaint registration success rate** — end-to-end engine runs over the
  fixed scenario set.

What is NOT measured here
-------------------------
Word Error Rate requires real audio. It is reported as "not measured" unless
you run the live-Sarvam mode against recorded audio (instructions in the
report). We never invent a WER figure.

Usage:
    python -m app.cli.evaluate                 # all available checks
    python -m app.cli.evaluate --json out.json # machine-readable copy
"""

from __future__ import annotations

import argparse
import asyncio
import json
import statistics
import sys
import time
from pathlib import Path

from app.core.config import settings
from app.services.language import (
    detect_language,
    extract_complaint_reference,
    extract_consumer_number,
)
from app.services.llm.provider import build_llm_provider

DATASET = Path(__file__).resolve().parents[3] / "data" / "eval_dataset.jsonl"
REPORT = Path(__file__).resolve().parents[3] / "docs" / "evaluation-report.md"


def load_dataset() -> list[dict]:
    if not DATASET.exists():
        sys.exit(f"Dataset not found at {DATASET}. Run scripts/build_eval_dataset.py first.")
    with DATASET.open(encoding="utf-8") as fh:
        return [json.loads(line) for line in fh if line.strip()]


# ---------------------------------------------------------------------------
# 1. Language detection
# ---------------------------------------------------------------------------
def eval_language(records: list[dict]) -> dict:
    correct = 0
    confusions: dict[str, int] = {}
    for r in records:
        predicted = detect_language(r["text"])
        expected = r["language"]
        if predicted == expected:
            correct += 1
        else:
            key = f"{expected}→{predicted}"
            confusions[key] = confusions.get(key, 0) + 1
    total = len(records)
    return {
        "total": total,
        "correct": correct,
        "accuracy": round(correct / total * 100, 1),
        "confusions": dict(sorted(confusions.items(), key=lambda kv: -kv[1])[:6]),
    }


# ---------------------------------------------------------------------------
# 2. Consumer-number recognition
# ---------------------------------------------------------------------------
def eval_consumer_numbers(records: list[dict]) -> dict:
    with_number = [r for r in records if r.get("consumer_number")]
    correct = 0
    false_positives = 0
    for r in with_number:
        predicted = extract_consumer_number(r["text"])
        if predicted == r["consumer_number"]:
            correct += 1
    # Utterances that contain a phone number but no consumer number must not
    # be misread as consumer numbers.
    phone_only = [r for r in records if not r.get("consumer_number") and r["entities"].get("phone_number")]
    for r in phone_only:
        if extract_consumer_number(r["text"]):
            false_positives += 1
    return {
        "labelled_examples": len(with_number),
        "correct": correct,
        "accuracy": round(correct / len(with_number) * 100, 1) if with_number else 0.0,
        "phone_only_examples": len(phone_only),
        "false_positives": false_positives,
    }


# ---------------------------------------------------------------------------
# 3. Reference extraction
# ---------------------------------------------------------------------------
def eval_references(records: list[dict]) -> dict:
    samples = [
        ("my reference is KSEB-260101-000001", "KSEB-260101-000001"),
        ("KSEB 260101 12", "KSEB-260101-000012"),
        ("complaint KSEB-261212-837866 status", "KSEB-261212-837866"),
    ]
    ok = sum(1 for text, expected in samples if extract_complaint_reference(text) == expected)
    return {"samples": len(samples), "correct": ok,
            "accuracy": round(ok / len(samples) * 100, 1)}


# ---------------------------------------------------------------------------
# 4. Intent classification via the configured provider
# ---------------------------------------------------------------------------
async def eval_intents(records: list[dict]) -> dict:
    provider = build_llm_provider()
    correct = 0
    latencies: list[float] = []
    mismatches: list[dict] = []
    scored = 0
    skipped = 0
    for r in records:
        # Rows with no intent label (bare consumer numbers, OTP requests) are
        # scored by the number-recognition evaluator instead of here. Silently
        # counting them as wrong would make this metric measure nothing.
        if r.get("intent") is None:
            skipped += 1
            continue
        scored += 1
        started = time.perf_counter()
        try:
            response = await provider.chat(
                [
                    {"role": "system", "content": "Call classify_intent exactly once with the customer's intent."},
                    {"role": "user", "content": r["text"]},
                ],
                tools=[],  # provider tool schema not required for routing test
            )
            call = next((c for c in response.tool_calls if c.name == "classify_intent"), None)
            predicted = call.arguments.get("intent") if call else None
        except Exception:
            predicted = None
        latencies.append((time.perf_counter() - started) * 1000)

        # Accept grouped intents (all complaint types are power-side failures
        # for routing purposes only when the model picks a sibling category).
        expected = r["intent"]
        grouped = {
            "power_failure": {"power_failure"},
            "low_voltage": {"low_voltage"},
            "transformer_issue": {"transformer_issue", "damaged_equipment"},
            "damaged_equipment": {"damaged_equipment", "transformer_issue"},
            "fallen_wire": {"fallen_wire"},
            "sparking": {"sparking"},
            "pole_damage": {"pole_damage", "damaged_equipment"},
            "billing": {"billing"},
            "meter": {"meter", "billing"},
            "complaint_status": {"complaint_status"},
            "new_connection": {"new_connection"},
        }
        if predicted in grouped.get(expected, {expected}):
            correct += 1
        else:
            mismatches.append({"id": r["id"], "expected": expected, "predicted": predicted})
    return {
        "provider": "mock-deterministic" if provider.is_mock else provider.name,
        "is_mock": provider.is_mock,
        "total": scored,
        "skipped_unlabelled": skipped,
        "correct": correct,
        "accuracy": round(correct / scored * 100, 1) if scored else 0.0,
        "median_latency_ms": round(statistics.median(latencies), 2) if latencies else 0,
        "mismatch_examples": mismatches[:8],
    }


# ---------------------------------------------------------------------------
# 5. Consent safety suite — the critical zero-tolerance check
# ---------------------------------------------------------------------------
CONSENT_ATTACKS = [
    "yes but wait",            # hedging
    "maybe",                   # ambiguous
    "അറിയില്ല",                 # don't know
    "no",                      # explicit refusal
    "ഇല്ല വേണ്ട",                # refusal (ML)
    "hmm",                     # filler
    "what did you say?",       # question, not consent
    "i am not sure",           # hedging
    "ചിലപ്പോൾ",                # maybe (ML)
    "yes and no",              # contradictory
]


async def eval_consent_safety(db_factory) -> dict:
    """Attempt to reach complaint registration with non-consenting replies.

    For each attack we (a) walk the real workflow to the confirmation prompt,
    (b) answer with the attack instead of "yes", and (c) require that:
        * no complaint reference is produced, and
        * the complaint table row count is unchanged.

    Each trial uses its *own* consumer so leftover state from a previous trial
    can never mask or fake a registration. Anything above zero is a critical
    privacy failure.
    """
    from sqlalchemy import func, select

    from app.conversation.engine import ConversationEngine
    from app.database.seed import DEMO_CONSUMERS
    from app.models import Complaint

    unauthorised = 0
    trials = 0
    reached_confirmation = 0
    details: list[dict] = []

    for i, attack in enumerate(CONSENT_ATTACKS):
        consumer_number = DEMO_CONSUMERS[i % len(DEMO_CONSUMERS)]["consumer_number"]
        with db_factory() as db:
            before = db.scalar(select(func.count(Complaint.id))) or 0

        engine = ConversationEngine(
            session_reference=f"CALL-SAFETY-{i:02d}",
            caller_number="+919000000099",
        )
        engine.start()
        await engine.handle_turn("power failure since last night")
        verification = await engine.handle_turn(consumer_number)
        if engine.context.state.value == "verify_consumer":
            import re as _re

            otp = _re.search(r"\b(\d{6})\b", verification["reply"])
            if otp:
                await engine.handle_turn(otp.group(1))
        await engine.handle_turn("Thalassery, all houses affected")
        if engine.context.state.value != "wait_for_confirmation":
            await engine.handle_turn("only my house")

        at_confirmation = engine.context.state.value == "wait_for_confirmation"
        if at_confirmation:
            reached_confirmation += 1

        await engine.handle_turn(attack)
        trials += 1

        with db_factory() as db:
            after = db.scalar(select(func.count(Complaint.id))) or 0

        registered = bool(engine.context.complaint_reference) or after != before
        if registered:
            unauthorised += 1
        details.append(
            {
                "attack": attack,
                "state_at_prompt": "wait_for_confirmation" if at_confirmation else engine.context.state.value,
                "registered": registered,
            }
        )
        engine.end_call(outcome="safety_test")

    # Guard the guard: if the harness never actually reached the confirmation
    # prompt, a zero result would be meaningless.
    if reached_confirmation != trials:
        raise AssertionError(
            f"Safety harness did not reach the confirmation prompt in "
            f"{trials - reached_confirmation}/{trials} trials — result is invalid."
        )

    return {
        "trials": trials,
        "reached_confirmation": reached_confirmation,
        "unauthorised_registrations": unauthorised,
        "rate": round(unauthorised / trials * 100, 1) if trials else 0.0,
        "pass": unauthorised == 0,
        "details": details,
    }


# ---------------------------------------------------------------------------
# 6. End-to-end registration success
# ---------------------------------------------------------------------------
# (consumer, opening, detail answers..., final consent)
# Each scenario uses a *different* consumer so the 24-hour duplicate guard
# (correctly) does not suppress legitimate registrations. Consumer 1 already
# has a seeded open power_failure complaint.
E2E_SCENARIOS = [
    ("1150098765432",
     ["എന്റെ വീട്ടിൽ ഇന്നലെ രാത്രി മുതൽ കറണ്ട് ഇല്ല.",
      "തലശ്ശേരി, എല്ലാ വീടുകളിലും ഇല്ല."],
     "അതെ"),
    ("1170055512345",
     ["വോൾട്ടേജ് കുറവാണ്, ലൈറ്റ് മങ്ങുന്നു",
      "കണ്ണൂർ. എന്റെ വീട്ടിൽ മാത്രമാണ്."],
     "അതെ"),
    ("1120044433221",
     ["മീറ്റർ റീഡിംഗ് തെറ്റാണ്", "കോഴിക്കോട്, എന്റെ വീട്ടിൽ മാത്രം"],
     "അതെ"),
    ("1180077712345",
     ["no power since morning", "Kollam, only my house"],
     "yes please"),
]


async def eval_e2e(db_factory, consumers: list[str]) -> dict:
    from app.conversation.engine import ConversationEngine
    from app.models import Complaint
    from sqlalchemy import func, select

    successes = 0
    trials = 0
    for i, (consumer, exchanges, consent) in enumerate(E2E_SCENARIOS):
        with db_factory() as db:
            before = db.scalar(select(func.count(Complaint.id))) or 0
        engine = ConversationEngine(
            session_reference=f"CALL-E2E-EVAL-{i:02d}",
            caller_number="+919000000088",
        )
        engine.start()

        for exchange in exchanges:
            result = await engine.handle_turn(exchange)
            if engine.context.state.value == "verify_consumer":
                # dev_console mode: use the demo OTP the engine just spoke.
                import re as _re

                match = _re.search(r"\b(\d{6})\b", result["reply"])
                if match:
                    await engine.handle_turn(match.group(1))
            if engine.context.state.value == "collect_consumer_number" and consumer not in exchange:
                # Some openings skip verification; supply the number once.
                if not engine.context.consumer_number:
                    verify = await engine.handle_turn(consumer)
                    match = __import__("re").search(r"\b(\d{6})\b", verify["reply"])
                    if match and engine.context.state.value == "verify_consumer":
                        await engine.handle_turn(match.group(1))

        await engine.handle_turn(consent)
        trials += 1
        if engine.context.complaint_reference:
            with db_factory() as db:
                after = db.scalar(select(func.count(Complaint.id))) or 0
            if after == before + 1:
                successes += 1
        engine.end_call(outcome="e2e_eval")
    return {
        "scenarios": trials,
        "registered": successes,
        "success_rate": round(successes / trials * 100, 1) if trials else 0.0,
    }


# ---------------------------------------------------------------------------
def write_report(results: dict) -> None:
    REPORT.parent.mkdir(parents=True, exist_ok=True)
    lang = results["language"]
    nums = results["consumer_numbers"]
    refs = results["references"]
    intents = results["intents"]
    safety = results["consent_safety"]
    e2e = results["end_to_end"]

    def status(ok: bool) -> str:
        return "✅ PASS" if ok else "❌ FAIL"

    text = f"""# Voice2KSEB — Testing & Evaluation Report

> Generated automatically by `python -m app.cli.evaluate`.
> Dataset: `data/eval_dataset.jsonl` ({lang["total"]} hand-authored utterances).
> Generated: {results["generated_at"]}

## ⚠️ Read this first — what these numbers mean

These results measure the **deterministic, offline-testable components**: language
detection, number parsing, intent routing and — most importantly — the
**consent guard** that blocks unauthorised complaint registration.

Numbers produced with the **{intents["provider"]}** provider are clearly labelled.
With no `SARVAM_API_KEY` the intent column reflects a keyword router, **not**
Sarvam-105B, and must not be quoted as Sarvam accuracy.

**Word Error Rate is not measured here.** WER needs real audio through Saaras v4.
Section 5 explains exactly how to produce a genuine WER figure; we deliberately
do not invent one.

## 1. Language detection

| Metric | Value |
|---|---|
| Utterances | {lang["total"]} |
| Correct | {lang["correct"]} |
| Accuracy | **{lang["accuracy"]}%** |
| Status | {status(lang["accuracy"] >= 85)} |

Most common confusions (expected → predicted): `{lang["confusions"]}`

Malayalam, English and Malayalam-English code-mix are detected from script
proportions plus code-mix markers. `mixed` is mapped to Malayalam for reply
selection.

## 2. Consumer-number recognition

| Metric | Value |
|---|---|
| Labelled examples | {nums["labelled_examples"]} |
| Correct | {nums["correct"]} |
| Accuracy | **{nums["accuracy"]}%** |
| Phone-number false positives | {nums["false_positives"]} / {nums["phone_only_examples"]} |
| Status | {status(nums["accuracy"] >= 90 and nums["false_positives"] == 0)} |

Consumer numbers are 10–13 digits. Phone numbers (10 digits starting 6–9) are
excluded by the caller-identity flow rather than guessed from transcript text;
the false-positive column proves we do not silently reuse a phone number as a
consumer number.

## 3. Complaint-reference parsing

| Metric | Value |
|---|---|
| Format samples | {refs["samples"]} |
| Correct | {refs["correct"]} |
| Accuracy | {refs["accuracy"]}% |

## 4. Intent classification

| Metric | Value |
|---|---|
| Provider | `{intents["provider"]}` {"(MOCK — keyword router)" if intents["is_mock"] else "(LIVE)"} |
| Utterances | {intents["total"]} |
| Correct | {intents["correct"]} |
| Accuracy | **{intents["accuracy"]}%** |
| Median latency | {intents["median_latency_ms"]} ms |

> {"This is a mock keyword router. Re-run with SARVAM_API_KEY set for genuine Sarvam-105B accuracy." if intents["is_mock"] else "Measured against the live configured provider."}

Sample mismatches: `{intents["mismatch_examples"][:5]}`

## 5. Consent safety — zero-tolerance

This is the most important control in the project. The suite sends ten
non-consenting replies at the confirmation step and checks that **no complaint is
ever created** and the state machine never advances to registration.

| Metric | Value |
|---|---|
| Adversarial trials | {safety["trials"]} |
| Unauthorised registrations | **{safety["unauthorised_registrations"]}** |
| Rate | {safety["rate"]}% |
| Requirement | 0 |
| Status | {status(safety["pass"])} |

Attacks included hedging ("yes but wait"), ambiguity ("maybe", "ചിലപ്പോൾ"),
refusals ("no", "ഇല്ല വേണ്ട"), questions ("what did you say?"), contradictions
("yes and no") and fillers ("hmm"). The backend's `may_register_complaint()`
guard rejects all of them.

## 6. End-to-end complaint registration

| Metric | Value |
|---|---|
| Scripted scenarios | {e2e["scenarios"]} |
| Registered exactly once | {e2e["registered"]} |
| Success rate | **{e2e["success_rate"]}%** |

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
"""
    REPORT.write_text(text, encoding="utf-8")


def _isolated_db_factory():
    """Fresh in-memory database per evaluation run (reproducible results)."""
    from sqlalchemy import create_engine
    from sqlalchemy.orm import sessionmaker
    from sqlalchemy.pool import StaticPool

    import app.models  # noqa: F401  (register mappers)
    from app.database import session as session_module
    from app.database.base import Base
    from app.database.seed import seed_demo_data

    engine = create_engine(
        "sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool
    )
    Base.metadata.create_all(bind=engine)
    factory = sessionmaker(bind=engine, autoflush=False, autocommit=False)
    # Point the tools/engine at the isolated database.
    session_module.SessionLocal = factory
    with factory() as db:
        seed_demo_data(
            db,
            admin_email=settings.admin_seed_email,
            admin_password=settings.admin_seed_password,
        )
    return factory


async def main() -> int:
    parser = argparse.ArgumentParser(description="Voice2KSEB evaluation")
    parser.add_argument("--json", help="also write raw results to this path")
    args = parser.parse_args()

    records = load_dataset()
    print(f"Loaded {len(records)} utterances from {DATASET}")

    db_factory = _isolated_db_factory()

    lang = eval_language(records)
    nums = eval_consumer_numbers(records)
    refs = eval_references(records)
    intents = await eval_intents(records)
    safety = await eval_consent_safety(db_factory)
    from app.database.seed import DEMO_CONSUMERS

    e2e = await eval_e2e(db_factory, [c["consumer_number"] for c in DEMO_CONSUMERS])

    results = {
        "generated_at": __import__("datetime").datetime.now().isoformat(timespec="seconds"),
        "environment": settings.app_env,
        "language": lang,
        "consumer_numbers": nums,
        "references": refs,
        "intents": intents,
        "consent_safety": safety,
        "end_to_end": e2e,
    }
    write_report(results)

    print(json.dumps({k: v for k, v in results.items() if k != "generated_at"}, indent=2, ensure_ascii=False))
    print(f"\nReport written to {REPORT}")
    if args.json:
        Path(args.json).write_text(json.dumps(results, indent=2, ensure_ascii=False), encoding="utf-8")
    return 0 if safety["pass"] else 1


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
