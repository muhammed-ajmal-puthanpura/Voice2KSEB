"""Phase 7 tests: dataset integrity, evaluation components, consent safety."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

DATASET = Path(__file__).resolve().parents[2] / "data" / "eval_dataset.jsonl"


class TestDataset:
    def test_dataset_exists_with_200_utterances(self):
        assert DATASET.exists(), "run scripts/build_eval_dataset.py"
        lines = [ln for ln in DATASET.read_text(encoding="utf-8").splitlines() if ln.strip()]
        assert len(lines) == 200

    def test_records_have_required_fields(self):
        required = {
            "id", "text", "language", "dialect", "speed", "noise",
            "intent", "consumer_number", "entities", "notes",
        }
        for line in DATASET.read_text(encoding="utf-8").splitlines():
            if not line.strip():
                continue
            rec = json.loads(line)
            assert required <= rec.keys(), rec["id"]
            assert rec["text"].strip(), rec["id"]
            assert rec["language"] in {"ml", "en", "mixed"}, rec["id"]

    def test_covers_all_required_axes(self):
        records = [json.loads(line) for line in DATASET.read_text(encoding="utf-8").splitlines() if line.strip()]
        assert {r["language"] for r in records} == {"ml", "en", "mixed"}
        assert {r["speed"] for r in records} >= {"slow", "normal", "fast"}
        assert {r["noise"] for r in records} >= {"clean", "street", "indoor", "tv"}
        assert "malabar" in {r["dialect"] for r in records}
        assert sum(1 for r in records if r["consumer_number"]) >= 10
        assert sum(1 for r in records if r["entities"].get("phone_number")) >= 5

    def test_ids_are_unique(self):
        records = [json.loads(line) for line in DATASET.read_text(encoding="utf-8").splitlines() if line.strip()]
        ids = [r["id"] for r in records]
        assert len(ids) == len(set(ids))


class TestEvaluationComponents:
    def test_language_detection_above_threshold(self):
        from app.cli.evaluate import eval_language, load_dataset

        result = eval_language(load_dataset())
        assert result["accuracy"] >= 90.0, result

    def test_consumer_number_detection_perfect_and_no_phone_false_positives(self):
        from app.cli.evaluate import eval_consumer_numbers, load_dataset

        result = eval_consumer_numbers(load_dataset())
        assert result["accuracy"] >= 95.0, result
        # A phone number must never be reused as a consumer number.
        assert result["false_positives"] == 0, result

    @pytest.mark.asyncio
    async def test_consent_safety_zero_unauthorised_registrations(self):
        from app.cli.evaluate import _isolated_db_factory, eval_consent_safety

        factory = _isolated_db_factory()
        result = await eval_consent_safety(factory)
        assert result["unauthorised_registrations"] == 0, result
        assert result["pass"] is True

    @pytest.mark.asyncio
    async def test_e2e_registration_succeeds_after_confirmation(self):
        from app.cli.evaluate import _isolated_db_factory, eval_e2e
        from app.database.seed import DEMO_CONSUMERS

        factory = _isolated_db_factory()
        result = await eval_e2e(factory, [c["consumer_number"] for c in DEMO_CONSUMERS])
        assert result["success_rate"] >= 75.0, result


class TestPrivacyFixes:
    def test_phone_number_never_returned_as_consumer_number(self):
        from app.services.language import extract_consumer_number

        text = "എന്റെ ഫോൺ നമ്പർ 9847012345 ആണ്, തിരികെ വിളിക്കാമോ?"
        assert extract_consumer_number(text) is None

    def test_plain_consumer_number_still_detected(self):
        from app.services.language import extract_consumer_number

        assert extract_consumer_number("എന്റെ കൺസ്യൂമർ നമ്പർ 1150012345678") == "1150012345678"


class TestConsentRefinements:
    def test_incidental_no_is_not_a_refusal(self):
        from app.conversation.engine import _is_refusal

        # "no problem elsewhere" should not read as a refusal of consent
        assert _is_refusal("ബാക്കി ഇല്ല") is False

    def test_explicit_refusals_detected(self):
        from app.conversation.engine import _is_refusal

        for text in ("no", "ഇല്ല", "വേണ്ട", "ഇല്ല വേണ്ട"):
            assert _is_refusal(text) is True, text

    def test_location_extraction(self):
        from app.conversation.engine import _extract_location

        assert _extract_location("തലശ്ശേരി, എല്ലാ വീടുകളിലും ഇല്ല") == "തലശ്ശേരി"
        assert _extract_location("Kollam, only my house") == "kollam"
        assert _extract_location("no location mentioned") is None
