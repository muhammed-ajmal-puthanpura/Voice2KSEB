"""Tests for the KSEB vocabulary layer.

The motivating bug: "there is a line broken near my house" was not understood at
all, and "electric line broken near my house" was misrouted to a routine power
failure — skipping the emergency warning. Real callers do not say "electrical
conductor"; they say "line broken", "കമ്പി പൊട്ടി", "current poyi".

Recall is weighted above precision throughout: a false positive costs a
clarifying question, a false negative on a downed line can kill someone.
"""

from __future__ import annotations

import pytest

from app.services.kseb_lexicon import classify, is_emergency


# ------------------------------------------------------- the reported bug
@pytest.mark.parametrize(
    "utterance",
    [
        "there is a line broken near my house",
        "line broken near my house",
        "a line is hanging outside",
        "line potti",
        "line veenu",
        "the line fell down",
        "electric line broken near my house",
        "വീടിനടുത്ത് ലൈൻ പൊട്ടി",
        "ലൈൻ വീണു",
    ],
)
def test_colloquial_broken_line_is_a_fallen_wire_emergency(utterance):
    """The exact phrasing from the bug report, plus natural variants."""
    hit = classify(utterance)
    assert hit is not None, f"not understood at all: {utterance!r}"
    assert hit.intent == "fallen_wire"
    assert hit.emergency is True, "a downed line must trigger safety guidance"


@pytest.mark.parametrize(
    "utterance",
    ["കമ്പി പൊട്ടി", "വയർ വീണു", "kambi potti", "wire veenu", "വയർ തൂങ്ങുന്നു"],
)
def test_malayalam_and_transliterated_wire_failure(utterance):
    assert classify(utterance).intent == "fallen_wire"


# ------------------------------------------------------------ emergencies
@pytest.mark.parametrize(
    "utterance",
    [
        "sparking near the transformer",
        "സ്പാർക്കിംഗ് ഉണ്ട്",
        "there is smoke from the meter",
        "ഷോക്ക് അടിച്ചു",
        "short circuit",
    ],
)
def test_sparking_and_shock_are_emergencies(utterance):
    hit = classify(utterance)
    assert hit.intent == "sparking"
    assert hit.emergency is True


@pytest.mark.parametrize(
    "utterance", ["ട്രാൻസ്ഫോർമർ പൊട്ടി", "transformer blast", "ട്രാൻസ്ഫോർമർ കത്തുന്നു"]
)
def test_transformer_failures_are_not_misread_as_wire(utterance):
    """'പൊട്ടി' (broke) is used for transformers too, not only wires."""
    assert classify(utterance).intent in {"transformer_issue", "sparking"}


def test_pole_failure_is_not_misread_as_wire():
    hit = classify("പോസ്റ്റ് വീണു")
    assert hit.intent == "pole_damage"
    assert hit.emergency is False


def test_pole_with_wire_down_is_still_an_emergency():
    hit = classify("പോസ്റ്റ് വീണു കമ്പി പൊട്ടി")
    assert hit.intent == "fallen_wire"
    assert hit.emergency is True


# ------------------------------------------------------- routine outages
@pytest.mark.parametrize(
    "utterance",
    [
        "current poyi",
        "light illa",
        "power cut aanu",
        "കറണ്ട് പോയി",
        "വെളിച്ചമില്ല",
        "no power since morning",
        "there is no current",
    ],
)
def test_plain_outage_is_power_failure_not_an_emergency(utterance):
    hit = classify(utterance)
    assert hit.intent == "power_failure"
    assert hit.emergency is False


def test_low_voltage_is_not_confused_with_outage():
    for utterance in ("വോൾട്ടേജ് കുറവ്", "voltage low aanu", "lights are dimming"):
        assert classify(utterance).intent == "low_voltage"


# --------------------------------------------- negation and false alarms
@pytest.mark.parametrize(
    "utterance",
    ["wire is fine, but no current", "no wire problem, just no power"],
)
def test_negated_wire_is_not_an_emergency(utterance):
    """'the wire is fine' must not send the caller to the emergency script."""
    hit = classify(utterance)
    assert hit.intent != "fallen_wire"


def test_unrelated_small_talk_returns_none():
    assert classify("what is this") is None
    assert classify("") is None
    assert classify("hello") is None


# ------------------------------------------------------- other categories
@pytest.mark.parametrize(
    "utterance,expected",
    [
        ("bill adakkanam", "billing"),
        ("my bill is too high", "billing"),
        ("ബിൽ അധികമാണ്", "billing"),
        ("new connection venam", "new_connection"),
        ("പേര് മാറ്റണം", "new_connection"),
        ("status of KSEB-261212-837866", "complaint_status"),
        ("എന്റെ പരാതിയുടെ സ്റ്റാറ്റസ്", "complaint_status"),
        ("talk to a human", "human_agent"),
        ("meter reading is wrong", "billing"),
    ],
)
def test_other_categories(utterance, expected):
    assert classify(utterance).intent == expected


def test_status_reference_is_captured():
    hit = classify("what about KSEB-261212-837866")
    assert hit.intent == "complaint_status"
    assert any("kseb" in m.lower() for m in hit.matched)


# -------------------------------------------------------------- helpers
def test_is_emergency_helper():
    assert is_emergency("line broken near my house") is True
    assert is_emergency("current poyi") is False
    assert is_emergency("hello there") is False


def test_matches_are_reported_for_debugging():
    """The matched words are logged, so they must actually be populated."""
    hit = classify("there is a line broken near my house")
    assert hit.matched
    assert any("line" in m for m in hit.matched)
