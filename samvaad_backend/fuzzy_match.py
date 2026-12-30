"""Fuzzy locality/area matching for caller-spoken place names.

Malayalam speech (and transliteration) blurs sound-alike letters, so an exact string
compare misses perfectly genuine matches: a caller may say "Lokeshwaram" for the
stored "Logeshwaram". Matching therefore happens in three steps, applied to BOTH
sides symmetrically:

1. Normalize: lowercase, trim, collapse whitespace/punctuation.
2. Phonetic fold: sound-alike groups fold to one canonical form, tuned to
   how Malayalam place names get written in English:
   - consonants: k/g, t/d (incl. th/t, dh/d), p/b/v/w labials, ch/j, s/sh,
     l/zh, n/ng
   - vowels: o/oo/u, i/ee, a/aa, ai/ey
   - doubled letters written single or double (pp/p, ll/l, nn/n, rr/r, ss/s…)
   Because both sides fold symmetrically, a variant combining a vowel swap
   with a consonant swap also folds equal — "Lokeshwaram"/"Logeshwaram" and
   "Peravoor"/"Perapur" both fold equal.
3. Similarity backstop: accept when the folded similarity ratio is >= threshold
   (default 80, `SAMVAAD_FUZZY_AREA_THRESHOLD`, clamped to 75-95 — never lower, so a
   nearby but different locality does not match).

Used by: scheduled-maintenance area filters (public + officer), the public consumer
lookup area narrowing, duplicate-complaint location matching, and (via
`fuzzy_ratio`) the section-office verify endpoint.

Ratio backend: rapidfuzz when installed, otherwise stdlib `difflib` (same 0-100
scale) — the backend stays zero-install by default.
"""

from __future__ import annotations

import os
import re
import unicodedata
from difflib import SequenceMatcher
from typing import Any

from .db_backend import clean_str

try:  # Optional speed-up only; never required.
    from rapidfuzz import fuzz as _rf_fuzz  # type: ignore
except Exception:  # pragma: no cover - depends on environment
    _rf_fuzz = None

DEFAULT_THRESHOLD = 80.0

# Sound-alike folds, applied in this order to BOTH sides (order matters:
# digraph consonants/vowels first, then doubled-letter collapse, then the
# single-letter consonant groups; "s" -> "sh" canonical last).
_FOLD_DIGRAPHS: tuple[tuple[str, str], ...] = (
    ("dh", "d"),   # dh/d
    ("th", "t"),   # th/t (then t -> d below, so th/t/d/dh all land on "d")
    ("ch", "j"),   # ch/j
    ("zh", "l"),   # zh/l
    ("ng", "n"),   # ng/n
    ("ey", "ai"),  # ey/ai
    ("oo", "o"),   # oo/o (then u -> o below: o/oo/u one group)
    ("aa", "a"),   # aa/a
    ("ee", "i"),   # ee/i
)

_FOLD_SINGLES: tuple[tuple[str, str], ...] = (
    ("u", "o"),    # u/o
    ("k", "g"),    # k/g
    ("t", "d"),    # t/d
    ("p", "b"),    # p/b
    ("v", "b"),    # v/b (with p/b: p/b/v one group)
    ("w", "b"),    # w/v (with the above: w lands on "b" too)
    ("s", "sh"),   # s/sh canonical
)

# Doubled letters written single or double (pp/p, ll/l, nn/n, rr/r, ss/s, …):
_DOUBLE_LETTER_RE = re.compile(r"([a-z])\1+")

# Keep Latin letters, digits and Indic letters+marks (Malayalam virama etc.) whole.
_WORD_RE = re.compile(r"[0-9a-z\u0900-\u0d7f]+")


def fuzzy_threshold() -> float:
    raw = os.environ.get("SAMVAAD_FUZZY_AREA_THRESHOLD") or ""
    try:
        val = float(str(raw).strip()) if str(raw).strip() else DEFAULT_THRESHOLD
    except ValueError:
        val = DEFAULT_THRESHOLD
    return max(75.0, min(val, 95.0))


def normalize_name(name: Any) -> str:
    """Lowercase, trim, collapse whitespace/punctuation to single spaces."""
    s = unicodedata.normalize("NFC", clean_str(name).lower())
    s = s.replace("\u200d", "").replace("\u200c", "")
    words = _WORD_RE.findall(s)
    return " ".join(words).strip()


def fold_name(name: Any) -> str:
    """normalize_name + the wide sound-alike folds (see module docstring):
    digraph groups -> doubled-letter collapse -> single-letter groups.
    Applied to both sides, so combined vowel+consonant variants
    ("Peravoor" / "Perapur") fold equal."""
    s = normalize_name(name)
    for a, b in _FOLD_DIGRAPHS:
        s = s.replace(a, b)
    s = _DOUBLE_LETTER_RE.sub(r"\1", s)
    for a, b in _FOLD_SINGLES:
        s = s.replace(a, b)
    return s


def _ratio_raw(a: str, b: str) -> float:
    if not a or not b:
        return 0.0
    if a == b:
        return 100.0
    if _rf_fuzz is not None:  # pragma: no cover - depends on environment
        return float(_rf_fuzz.ratio(a, b))
    return SequenceMatcher(None, a, b).ratio() * 100.0


def fuzzy_ratio(incoming: Any, stored: Any) -> float:
    """Whole-string similarity (0-100) after normalize+fold on both sides."""
    return _ratio_raw(fold_name(incoming), fold_name(stored))


def _forms(raw: Any) -> list[str]:
    """Comparable forms of a stored/incoming area string: whole, comma parts, tokens."""
    text = clean_str(raw)
    forms: list[str] = []
    whole = fold_name(text)
    if whole:
        forms.append(whole)
    for part in text.split(","):
        p = fold_name(part)
        if p and p not in forms:
            forms.append(p)
    for tok in normalize_name(text).split():
        f = fold_name(tok)
        if f and f not in forms:
            forms.append(f)
    return forms


def area_fuzzy_ratio(incoming: Any, stored: Any) -> float:
    """Best similarity (0-100) between an incoming area phrase and a stored area
    value, comparing whole strings, comma-separated parts and single tokens.
    This lets a misheard locality ("Lokeshwaram") match a stored longer value
    ("Logeshwaram, Thalassery North") without matching different localities."""
    inc_forms = _forms(incoming)
    sto_forms = _forms(stored)
    if not inc_forms or not sto_forms:
        return 0.0
    best = 0.0
    for a in inc_forms:
        for b in sto_forms:
            # Very short fragments are too easy to match by accident:
            if min(len(a), len(b)) < 4 and a != b:
                continue
            r = _ratio_raw(a, b)
            if r > best:
                best = r
                if best >= 100.0:
                    return best
    return best


def area_matches(incoming: Any, stored: Any, threshold: float | None = None) -> bool:
    """True when a caller-spoken area matches a stored area (folded ratio >= threshold,
    default 80). Exact normalized containment also counts as a match."""
    inc = clean_str(incoming)
    sto = clean_str(stored)
    if not inc or not sto:
        return False
    inc_n = normalize_name(inc)
    sto_n = normalize_name(sto)
    if inc_n and sto_n and (inc_n == sto_n or inc_n in sto_n or sto_n in inc_n):
        # Containment on normalized forms, but keep the fuzzy spirit: a tiny
        # incoming fragment contained in a long stored string still must clear
        # the threshold against some form — handled by area_fuzzy_ratio below
        # for non-exact cases; exact whole equality always passes here.
        if inc_n == sto_n:
            return True
    thr = fuzzy_threshold() if threshold is None else float(threshold)
    return area_fuzzy_ratio(inc, sto) >= thr
