"""Language detection and normalisation helpers.

The STT provider reports a language code, but phone audio often yields
``unknown`` or a code-mixed utterance. These helpers provide a deterministic
Malayalam/English decision so the agent can respond in the customer's
language, and normalise consumer numbers spoken as words/digits.
"""

from __future__ import annotations

import re
import unicodedata

MALAYALAM_RE = re.compile(r"[\u0D00-\u0D7F]")
LATIN_RE = re.compile(r"[A-Za-z]")

# Common Malayalam-English code-mixing markers that are written in Latin script
# but are overwhelmingly used by Malayalam speakers on the phone.
# NOTE: English loanwords that are also standard Malayalam (power, current,
# bill, meter, connection…) are intentionally EXCLUDED here: they appear in
# plain Malayalam sentences too and would cause false code-mix detection.
CODE_MIX_MARKERS = {
    "karanju", "karantu", "illa", "ottilla", "undo", "aayirunnu", "cheyyam",
    "parayam", "onnum", "venda", "mathi", "sheri", "alle", "aano", "enth",
    "evide", "nalla", "entha", "ippol", "potte", "tharaamo", "parayu",
    "venam", "ariyilla", "manassilayi",
}

ML_DIGITS = {
    "പൂജ്യം": "0", "ഒന്ന്": "1", "രണ്ട്": "2", "മൂന്ന്": "3", "നാല്": "4",
    "അഞ്ച്": "5", "ആറ്": "6", "ഏഴ്": "7", "എട്ട്": "8", "ഒമ്പത്": "9",
    "zero": "0", "one": "1", "two": "2", "three": "3", "four": "4",
    "five": "5", "six": "6", "seven": "7", "eight": "8", "nine": "9",
}


def detect_language(text: str, hint: str | None = None) -> str:
    """Return ``ml``, ``en`` or ``mixed`` for a transcript.

    ``hint`` (an STT language code such as ``ml-IN``) is used only as a
    tiebreaker when the text itself carries no strong signal.
    """
    if not text or not text.strip():
        return _normalise_hint(hint)

    mal_chars = len(MALAYALAM_RE.findall(text))
    latin_chars = len(LATIN_RE.findall(text))
    words = re.findall(r"[A-Za-z]+", text.lower())
    code_mix_hits = sum(1 for w in words if w in CODE_MIX_MARKERS)

    if mal_chars and latin_chars:
        # Substantial script mixing = code-mixed speech.
        ratio = mal_chars / (mal_chars + latin_chars)
        return "mixed" if 0.15 < ratio < 0.85 else ("ml" if ratio >= 0.85 else "en")
    if mal_chars:
        return "ml"
    if latin_chars:
        if code_mix_hits >= 1 and len(words) <= 12:
            return "mixed"
        return "en"
    return _normalise_hint(hint)


def _normalise_hint(hint: str | None) -> str:
    if not hint:
        return "ml"
    hint = hint.lower()
    if hint.startswith("ml"):
        return "ml"
    if hint.startswith("en"):
        return "en"
    return "ml"


def primary_language(detected: str) -> str:
    """Map ``mixed`` to the language the agent should reply in."""
    return "ml" if detected == "ml" else "en" if detected == "en" else "ml"


def normalise_digits(text: str) -> str:
    """Strip whitespace/hyphens from a digit string (no word transliteration)."""
    return re.sub(r"[\s\-_.]", "", unicodedata.normalize("NFC", text.strip()))


def spoken_digit_string(text: str) -> str | None:
    """Transliterate an *all-numeric* utterance into digits.

    Only applies when the utterance is essentially a spoken number
    ("one one five zero zero one…", "ഒന്ന് ഒന്ന് അഞ്ച്…"). Mixed sentences such
    as "my consumer number is one one five…" are handled by the LLM/confirmation
    flow instead of guessing here.
    """
    tokens = re.findall(r"[A-Za-z\u0D00-\u0D7F]+", text.lower())
    if len(tokens) < 10:
        return None
    digits: list[str] = []
    for token in tokens:
        if token in ML_DIGITS:
            digits.append(ML_DIGITS[token])
        elif token.isdigit():
            digits.extend(token)
        else:
            return None  # non-numeric word present → not a spoken number
    candidate = "".join(digits)
    return candidate if 10 <= len(candidate) <= 13 else None


PHONE_CONTEXT_WORDS = (
    "phone", "mobile", "ഫോൺ", "മൊബൈൽ", "വിളിക്ക", "call me", "callback",
    "whatsapp", "contact number",
)


def extract_consumer_number(text: str) -> str | None:
    """Find a 10–13 digit consumer number in free speech.

    Handles digits ("1150012345678"), spaced digit groups
    ("1150 0123 4567 8") and pure spoken digit sequences. Returns ``None``
    when no plausible number exists rather than guessing.

    A number the caller explicitly presents as a *phone* number is never
    returned: reusing a phone number as a consumer number would let a caller
    read another account's data, so we refuse rather than guess.
    """
    lowered = text.lower()
    if any(w in lowered for w in PHONE_CONTEXT_WORDS):
        return None

    compact = normalise_digits(text)
    candidates = re.findall(r"\d{10,13}", compact)
    if candidates:
        return candidates[0]
    groups = re.findall(r"(?:\d[\s\-]*){10,13}", text)
    for group in groups:
        digits = re.sub(r"\D", "", group)
        if 10 <= len(digits) <= 13:
            return digits
    return spoken_digit_string(text)


def extract_complaint_reference(text: str) -> str | None:
    """Find a complaint reference such as ``KSEB-260101-000001``."""
    pattern = re.compile(r"KSEB[-\s]?(\d{6})[-\s]?(\d{1,6})", re.IGNORECASE)
    match = pattern.search(normalise_digits(text).upper())
    if not match:
        # Tolerate spoken forms: "KSEB two six zero one zero one double zero..."
        spoken = re.search(r"KSEB\D{0,4}(\d{6})\D{0,4}(\d{1,6})", text.upper())
        if not spoken:
            return None
        return f"KSEB-{spoken.group(1)}-{int(spoken.group(2)):06d}"
    return f"KSEB-{match.group(1)}-{int(match.group(2)):06d}"


def detect_otp_digits(text: str) -> str | None:
    """Extract a 4–8 digit OTP spoken by the customer."""
    compact = normalise_digits(text)
    m = re.search(r"(?<!\d)(\d{4,8})(?!\d)", compact)
    return m.group(1) if m else None
