"""KSEB domain vocabulary: how real callers actually speak.

A caller does not say "there is a fallen electrical conductor in proximity to my
residence". They say "line broken near my house", "കമ്പി പൊട്ടി", "ലൈൻ പോയി",
"current poyi", "wire veenu". This module is the single place that knows those
words.

Why a hand-built lexicon instead of relying on the model
-------------------------------------------------------
Two reasons.

1. **Safety.** "line broken" must map to *fallen wire*, which triggers the
   emergency warning ("stay away, call 1912"). A model that classified it as a
   routine power failure would silently skip that warning. Safety-critical
   routing cannot be left to model sampling.
2. **Cost and latency.** The chat model is not called on every turn for intent
   classification, so a weak or rate-limited model still routes correctly.

The lexicon is intentionally over-complete. Recall matters more than precision
here: a false positive on "wire" costs the caller a clarifying question, while a
false negative on "kambi potti" could cost them their life.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

# --------------------------------------------------------------------------
# Word lists. Malayalam, English and Malayalam-English code-mix are all listed.
# --------------------------------------------------------------------------

#: Electricity itself is out: "no current", "power gone", "കറണ്ട് പോയി".
_OUTAGE = (
    # Malayalam / transliterated
    "കറണ്ട്", "കറന്റ്", "വൈദ്യുതി", "വെളിച്ചം", "വെളിച്ചമില്ല", "സപ്ലൈ",
    "മുടക്കം", "മുടങ്ങ", "പോയി", "ഇല്ല", "ഓഫ്", "ഓഫായി", "ഇരുട്ട്",
    "ലൈറ്റ്", "കറണ്ടില്ല", "വിളക്ക്", "ഫാൻ നിൽക്കുന്നു",
    # code-mixed spellings people actually type / SAY
    "current", "karant", "karantu", "karrant", "vidyuthi", "velicham",
    # colloquial spellings and phrasings seen in real transcripts
    "ഇല്യ", "ഇല്ല്യ", "പോയതാ", "പോയി", "എത്തുന്നില്ല", "പ്രവർത്തിക്കുന്നില്ല",
    "പ്രവർത്തിക്കുന്നില്ല", "നിൽക്കുന്നു", "ഓഫ് ആണ്", "ഓഫായി",
    "electricity", "no electricity", "not working", "not coming",
    "velakku", "vilakku",
    "vellicham", "supply", "supplyilla", "supply illa", "light", "lite",
    "power", "power cut", "powercut", "power gone", "power poyi", "poyi",
    "outage", "blackout", "no current", "current illa", "currentilla",
    "current poyi", "current poi", "light illa", "lightilla", "light poyi",
    "velakku", "fan nilkkunnu",
)

#: The wire / conductor itself is on the ground or broken -> EMERGENCY.
#: Deliberately does NOT require the word "electric".
#: Nouns: things that carry current. Verbs: what happened to them.
_WIRE_NOUNS = (
    "വയർ", "വയറ", "കമ്പി", "കണ്ടക്ടർ", "ഇൻസുലേറ്റർ",
    "wire", "wires", "kambi", "kamby", "wyer", "vaayar", "wayar",
    "conductor", "insulator", "ഇൻസുലേറ്റർ", "ഓവർഹെഡ്",
)
_WIRE_HARM = (
    # Malayalam
    "വയർ", "വയറ", "കമ്പി", "കണ്ടക്ടർ", "ഇൻസുലേറ്റർ", "പൊട്ടി", "പൊട്ടിയ",
    "പൊട്ടല്", "പൊട്ടൽ", "തൂങ്ങുന്നു", "തൂങ്ങുന്ന", "മണ്ണിൽ", "നിലത്ത്",
    "വീണു", "വീണ", "വീഴ്", "അഴിഞ്ഞ", "അറ്റ്", "ലൈൻ പൊട്ടി", "ലൈൻ വീണു",
    "കമ്പി പൊട്ടി", "കമ്പി വീണു", "വയർ പൊട്ടി", "വയർ വീണു",
    # transliterated / code-mixed
    "wire", "wires", "kambi", "kamby", "wyer", "vaayar", "wayar",
    "conductor", "line", "line broken", "line potti", "line veenu",
    "line poyi", "line poit", "line pokunnu", "line pidichu",
    "broken line", "snapped", "snapped wire", "fallen wire", "fell down",
    "fell", "hanging", "dangling", "hanging wire", "on the ground",
    "ground il", "nela", "potti", "veenu", "veen", "azhinju",
    "insulator", "pole wire",
)

#: Generic break/fall verbs. On their own they say nothing about what broke.
_BREAK_VERBS = (
    "പൊട്ടി", "പൊട്ടിയ", "പൊട്ടൽ", "പൊട്ടല്", "വീണു", "വീണ", "വീഴ്",
    "അഴിഞ്ഞ", "അറ്റ്", "തൂങ്ങുന്നു", "തൂങ്ങുന്ന", "തൂങ്ങി",
    "potti", "veenu", "veen", "azhinju", "broken", "snapped", "fell",
    "hanging", "dangling", "cut", "down",
)

#: Things that spark, burn or shock -> EMERGENCY.
_SPARK = (
    "സ്പാർക്ക", "തീ", "പുക", "കത്തി", "കത്തുന്നു", "തീപ്പൊരി", "ഷോക്ക്",
    "ഷോക്കടിച്ചു", "ചൂടാകുന്നു", "പൊട്ടിത്തെറി",
    "spark", "sparks", "sparking", "smoke", "burning", "burnt", "fire",
    "shock", "shocked", "short circuit", "shortcircuit", "blast", "explosion",
    "thee", "puka", "kathunnu",
)

#: Transformer trouble.
_TRANSFORMER = (
    "ട്രാൻസ്ഫോർമർ", "ട്രാൻസ്ഫോർമറിൽ", "ട്രാൻസ്ഫോമർ", "ട്രാൻസ്‌ഫോർമർ",
    "transformer", "trans", "transformar", "ട്രാൻസിൽ",
)

#: Pole / post damage.
_POLE = (
    "പോസ്റ്റ്", "പോസ്റ്റ് ", "സ്റ്റംപ്", "തൂണ്", "തൂണ്‍", "കാൽ",
    "pole", "post", "stump", "thoon", "thoonu", "kazhuthu pole",
)

#: Low voltage / flicker, distinct from a full outage.
_LOW_VOLTAGE = (
    "വോൾട്ടേജ്", "മങ്ങ", "മങ്ങുന്നു", "വോൾട്ടേജ് കുറവ", "കുറവ്",
    "ട്രിപ്പിംഗ്", "ഫ്ലിക്കർ", "കുറഞ്ഞ", "പതിയെ",
    "voltage", "low voltage", "dim", "dimming", "flicker", "flickering",
    "fluctuation", "fluctuating", "tripping", "trip", "voltage kurava",
    "kurav", "mangunnu", "weak", "low",
)

#: Meter trouble.
_METER = (
    "മീറ്റർ", "മീറ്ററിൽ", "റീഡിംഗ്", "സീൽ", "എൻഎംബി",
    "meter", "metre", "reading", "seal", "nmb", "meetar", "meter坏",
)

#: Billing / payment.
_BILL = (
    "ബിൽ", "ബില്ല്", "ബില്ലിൽ", "തുക", "അടച്ച", "അടയ്ക്ക", "പേയ്മെന്റ്",
    "രസീത", "കുടിശ്ശിക", "ബാക്കി", "അധിക", "ഡ്യൂ", "പിഴ",
    "bill", "billing", "amount", "due", "dues", "payment", "paid", "pay",
    "receipt", "arrear", "arrears", "penalty", "extra charge", "baki",
    "bhakki", "thuka", "adakk", "adachu",
)

#: Complaint status enquiry.
_STATUS = (
    "സ്റ്റാറ്റസ്", "പരാതി നമ്പർ", "പരാതിയുടെ", "എപ്പോഴാണ് രജിസ്റ്റർ",
    "പരിഹരിച്ച", "എന്തായി", "എന്തു പറ്റി", "എവിടെ എത്തി", "അറിയണം",
    "status", "complaint reference", "reference number", "what happened",
    "any update", "update on", "resolved", "still pending", "enthi aayi",
    "enthaayi",
)

#: New connection / name transfer / load change.
_NEW_CONNECTION = (
    "കണക്ഷൻ", "കണക്ഷന്", "പുതിയ", "പേര് മാറ്റ", "ലോഡ്", "അപേക്ഷ",
    "രേഖകൾ", "ഡോക്യുമെന്റ്", "മീറ്റർ മാറ്റ",
    "connection", "new connection", "new ", "name transfer", "load",
    "application", "documents", "konekshan", "konekshn",
)

#: Wants a human.
_HUMAN = (
    "മനുഷ്യൻ", "ഓപ്പറേറ്റർ", "ഏജന്റ്", "അധികാരി", "മാനേജർ", "സെക്ഷൻ",
    "human", "agent", "operator", "supervisor", "manager", "real person",
    "talk to someone", "ആളെ കിട്ടുമോ",
)

#: Dangerous-situation words that lack a category but still imply danger.
_DANGER = (
    "അപകട", "അപകായ", "പേടി", "ഉടൻ വരണം", "ഉടനെ", "അടിയന്തിര",
    "danger", "dangerous", "urgent", "emergency", "help", "immediately",
    "apeda", "pedi",
)


@dataclass(frozen=True)
class LexiconHit:
    """An intent guess plus why it was chosen, for logging and tests."""

    intent: str
    matched: tuple[str, ...]
    emergency: bool = False


def _hits(text: str, words: tuple[str, ...]) -> tuple[str, ...]:
    return tuple(w for w in words if w in text)


#: Words that negate a nearby noun ("no wire problem", "wire is fine").
_NEGATORS = ("ഇല്ല", "അല്ല", "വേണ്ട", "no ", "not ", "n't", "fine", "okay", "ok ")

#: When the caller says "line" they usually mean the electrical line. Without
#: this, "line broken" is ambiguous with a phone/data line, so it is treated as
#: electrical when the call is already about power, or when a break word is
#: present. See :func:`classify`.
_LINE_WORDS = ("line", "ലൈൻ", "लाइन")
_BREAK_WORDS = (
    "broken", "break", "potti", "pott", "veenu", "fell", "hanging",
    "പൊട്ടി", "വീണു", "തൂങ്ങ", "അറ്റ്", "cut", "down",
)


def classify(text: str) -> LexiconHit | None:
    """Map an utterance to an intent using KSEB vocabulary.

    Returns ``None`` when nothing matches, so the caller can fall back to the
    language model. Ordering is by *danger*, not by frequency: anything that
    could electrocute someone is identified before routine outages.
    """
    t = (text or "").lower().replace("\u200d", "")

    # 1. Sparking / fire / shock — always an emergency.
    spark = _hits(t, _SPARK)
    if spark:
        return LexiconHit("sparking", spark, emergency=True)

    # 2. Transformer and pole before wire: the verbs "പൊട്ടി" (broke) and
    #    "വീണു" (fell) are used for transformers and poles as well as wires, so
    #    checking wire first would turn "ട്രാൻസ്ഫോർമർ പൊട്ടി" into a fallen
    #    wire. A transformer blast is not something to reclassify.
    transformer = _hits(t, _TRANSFORMER)
    if transformer:
        return LexiconHit("transformer_issue", transformer)

    pole = _hits(t, _POLE)
    if pole and not _hits(t, _WIRE_NOUNS):
        return LexiconHit("pole_damage", pole)

    # 3. Wire down or broken. "line broken" counts even without the word
    #    "electric", because that is how people actually say it and the cost of
    #    missing it is fatal.
    wire_nouns = _hits(t, _WIRE_NOUNS)
    wire_verbs = _hits(t, _BREAK_VERBS)
    line_word = next((w for w in _LINE_WORDS if w in t), None)
    break_word = next((w for w in _BREAK_WORDS if w in t), None)

    matched: tuple[str, ...] = wire_nouns
    if not matched and line_word and break_word:
        # "line broken" -> fallen wire even with no "wire" word.
        matched = (f"{line_word}+{break_word}",)
    elif not matched and line_word and wire_verbs:
        matched = wire_verbs
    elif matched and wire_verbs:
        matched = matched + wire_verbs

    if matched:
        # "wire is fine" / "no wire problem" is not an emergency.
        negated = any(n in t for n in _NEGATORS) and not any(
            b in t for b in ("പൊട്ടി", "വീണു", "potti", "veenu", "broken", "fell")
        )
        if not negated:
            return LexiconHit("fallen_wire", matched, emergency=True)

    # 5. Low voltage (before generic outage: "no power, voltage is low").
    voltage = _hits(t, _LOW_VOLTAGE)
    if voltage:
        return LexiconHit("low_voltage", voltage)

    # 6. Read-only enquiries before outage: a caller asking about a bill often
    #    mentions power in passing.
    # An explicit outage cue outranks a passing mention of money: "ബിൽ
    # അടച്ചിട്ടുണ്ട്, പക്ഷേ കറണ്ട് ഇല്യ" is a power problem, not a bill query.
    # Only treat it as billing when they actually ask about an amount.
    outage_cue = _hits(t, _OUTAGE)
    money_cue = _hits(t, _BILL)
    if outage_cue and money_cue and not any(
        w in t for w in ("എത്ര", "തുക", "amount", "how much", "due", "കുടിശ്ശിക", "കൂടുതല")
    ):
        return LexiconHit("power_failure", outage_cue)

    status = _hits(t, _STATUS)
    if status or re.search(r"kseb[- ]?\d{6}[- ]?\d+", t):
        ref = re.search(r"kseb[- ]?\d{6}[- ]?\d+", t)
        return LexiconHit(
            "complaint_status", status or ((ref.group(0),) if ref else ())
        )

    connection = _hits(t, _NEW_CONNECTION)
    if connection:
        return LexiconHit("new_connection", connection)

    bill = tuple(
        w
        for w in _hits(t, _BILL)
        # "എന്തുകൊണ്ട്" (why) contains "തുക" (amount) as a substring.
        if not (w == "തുക" and "എന്തുകൊണ്ട" in t)
    )
    if bill:
        return LexiconHit("billing", bill)

    # 7. Generic outage. Checked before meter: "മീറ്റർ ഉണ്ട് പക്ഷേ വൈദ്യുതി
    #    എത്തുന്നില്ല" is an outage, not a billing question, and a caller who
    #    mentions their meter while reporting no power needs help with the
    #    power, not their bill.
    outage = _hits(t, _OUTAGE)
    meter = _hits(t, _METER)
    if outage:
        return LexiconHit("power_failure", outage)
    if meter:
        return LexiconHit("billing", meter)

    # 8. Danger words with no category: ask, but treat as urgent.
    danger = _hits(t, _DANGER)
    if danger:
        return LexiconHit("damaged_equipment", danger, emergency=True)

    # 9. Human agent.
    human = _hits(t, _HUMAN)
    if human:
        return LexiconHit("human_agent", human)

    return None


def is_emergency(text: str) -> bool:
    """True when the utterance describes a potentially lethal situation."""
    hit = classify(text)
    return bool(hit and hit.emergency)
