"""Slot-specific Malayalam understanding and follow-up questions.

Used by the backend workflow state machine so:
- We never ask a question whose answer is already in what the caller already said.
- Questions are short, polite (താങ്കൾ register), natural spoken Malayalam.
- Mandatory slots come from Excel-driven workflow rules in DB.
"""

from __future__ import annotations

import re


def _tokens_ml(text: str) -> list[str]:
    return re.findall(r"[\u0d00-\u0d7f]+", text or "")


def is_no(text: str) -> bool:
    t = (text or "").strip().lower()
    if not t:
        return False
    if any(w in t for w in ("no ", "no,", "nope", "not correct", "wrong")) and not t.startswith("non "):
        # avoid matching 'not' in 'notification' by token check
        pass
    words = re.findall(r"[a-z]+", t)
    if any(w in ("no", "nope", "wrong") for w in words):
        return True
    ml = _tokens_ml(t)
    for w in ml:
        if w in ("അല്ല", "അല്ലല്ല", "നോ", "വേണ്ട", "വേണ്ടല്ല", "തെറ്റ്"):
            return True
    # Exact short strings like "ഇല്ല", "നമുക്ക് മാത്രം അല്ല" etc.
    if t.strip() in ("ഇല്ല", "ഇല്ല ക്ക", "no", "nope", "അല്ല", "അല്ല്"):
        return True
    if any(p in t for p in ("എല്ലാവർക്കും ഇല്ല", "മറ്റൊരു കണക്ഷനാണ്", "പുതിയ നമ്പർ")):
        return True
    return False


def is_yes(text: str) -> bool:
    t = (text or "").strip().lower()
    if not t or is_no(text):
        return False
    words = re.findall(r"[a-z]+", t)
    if any(w in ("yes", "yeah", "yep", "confirm", "confirmed", "ok", "okay", "correct") for w in words):
        return True
    ml = _tokens_ml(t)
    yes_words = {
        "അതെ", "ശരി", "ശരിയാണ്", "ശരിയാണെന്ന്", "യെസ്", "ഹാ", "കേക്ക", "കേട്ടോ",
        "സ്ഥിരീകരിക്കുന്നു", "ഉറപ്പാണ്", "കേട്ടോൾ", "ശരിയേ",
    }
    if any(w in yes_words for w in ml):
        return True
    # Confirm phrase like "രജിസ്റ്റർ ചെയ്യുക" only when short or starts with confirm — keep simple
    if t.strip() in ("ശരി", "സെരി", "sari", "athe", "ha", "haan", "ഉണ്ട്", "ഉണ്ടു", "വേണം", "സേവ് ചെയ്യുക", "രജിസ്റ്റർ ചെയ്യുക"):
        return True
    return False


SLOT_QUESTIONS_ML: dict[str, str] = {
    "outage_scope": "ഈ പ്രശ്നം നിങ്ങളുടെ വീട്ടിൽ മാത്രം ആണോ ഉള്ളത്, അല്ലെങ്കിൽ അയൽവാസികൾക്കും പരിസരത്തും കറന്റ് ഇല്ലാത്തതാണോ?",
    "wire_condition": "സർവീസ് വയർ എന്ത് അവസ്ഥയിലാണ് — ഒടിഞ്ഞ് പോയിട്ടുണ്ടോ, ഇളിഞ്ഞിരിക്കുന്നതാണോ, അല്ലെങ്കിൽ നിലത്തു കിടക്കുന്നതാണോ?",
    "since_when": "ഈ പ്രശ്നം എപ്പോൾ മുതലാണ് — ഇന്നുതന്നെയാണോ, അല്ലെങ്കിൽ മുഖ്യമായി കഴിഞ്ഞ മാസം മുതലോ ദിവസം മുതലോ?",
    "neighbours_affected": "അയൽവാസികൾക്കും പരിസരത്ത് മറ്റുള്ളവർക്കും ഈ പ്രശ്നം അനുഭവപ്പെടുന്നുണ്ടോ?",
    "frequency_pattern": "പവർ കടക്കുന്നത് എത്ര തവണയാണ് — ദിവസം പല തവണയോ, അല്ലെങ്കിൽ പ്രത്യേകം സമയത്ത് മാത്രമോ?",
    "symptom_details": "മീറ്ററിൽ കൃത്യം എന്താണ് കാണുന്നത് — കത്തിപ്പോയിയോ, ഡിസ്പ്ലേ വരുന്നില്ലാത്തിട്ടുണ്ടോ, അല്ലെങ്കിൽ വേറെ എന്തെങ്കിലും അഭnormalമായ വസ്തു കാണുന്നുണ്ടോ?",
    "location": "ഏത് സ്ഥലത്താണ് ഈ പ്രശ്നം — സ്ഥലത്തിന്റെ പേര് അല്ലെങ്കിൽ റോഡിന്റെ പേര് ദയവായി പറയാമോ?",
}

# Fix Malayalam typo in symptom_details cleanly
SLOT_QUESTIONS_ML["symptom_details"] = (
    "മീറ്ററിൽ കൃത്യം എന്താണ് കാണുന്നത് — കത്തിപ്പോയിയോ, ഡിസ്പ്ലേ വരുന്നില്ലാത്തിട്ടുണ്ടോ, അല്ലെങ്കിൽ വേറെ എന്തെങ്കിലും പ്രശ്നം ഉണ്ടോ?"
)

SLOT_LABELS_ML: dict[str, str] = {
    "outage_scope": "പവർ പ്രശ്നം ഉള്ള പ്രദേശം",
    "wire_condition": "സർവീസ് വയറിന്റെ അവസ്ഥ",
    "since_when": "എപ്പോൾ മുതലാണ്",
    "neighbours_affected": "അയൽവാസികൾക്കും പ്രശ്നമുണ്ടോ",
    "frequency_pattern": "പവർ കടക്കുന്ന ആവൃത്തി",
    "symptom_details": "മീറ്ററിലെ ലക്ഷണം",
    "location": "സ്ഥലം / വിലാസം",
    "landmark": "അടുത്തുള്ള ലാൻഡ്മാർക്ക്",
    "callback_number": "ബന്ധപ്പെടാവുന്ന മൊബൈൽ നമ്പർ",
}


def _mentions_yes_local(text: str) -> bool:
    t = (text or "").lower()
    patterns = [
        "അതെ", "അവർക്കും", "അയൽവാസികൾക്കും കറന്റ് പോയി", "അയൽവാസികൾക്കും ഇല്ല",
        "അയൽവാസികൾക്കും ഉണ്ട്", "നാട്ടുകാർക്കും", "എല്ലാവരും", "എല്ലാവർക്കും", "പരിസരത്തും", "ഞങ്ങളുടെ വീട്ടിൽ മാത്രമല്ല",
        "എല്ലാവരുടെയും", "വീട്ടിൽ മാത്രമല്ല", "റോഡിലിരിക്കുന്ന മറ്റു", "മറ്റുള്ളവർക്കും ഉണ്ട്", "മറ്റുള്ളവരും",
        "area wide", "whole area", "neighbours also", "neighbors also", "yes neighbours", "neighbours too",
        "neighbours affected", "yes",
    ]
    return any(p in t for p in patterns)


def _mentions_no_local(text: str) -> bool:
    t = (text or "").lower()
    patterns = [
        "നമുക്ക് മാത്രം", "വീട്ടിൽ മാത്രം", "ഞങ്ങളുടെ വീട്ടിൽ മാത്രം", "ഞങ്ങളുടെ വീട് മാത്രം",
        "ഇവിടെ മാത്രം", "ഒരു വീട്ടിൽ മാത്രം", "വീട്ടിൽ മാത്രമാണ്", "വീട്ടിൽ മാത്രമാ", "നമുക്ക് മാത്രമാണ്", "നമുക്ക് മാത്രമാ",
        "ഞങ്ങളുടെ വീട്ടിൽ മാത്രമാ", "ഇവിടെ മാത്രമാ", "ഒരു വീട്ടിൽ മാത്രമാ", "only my house", "only our house", "only my", "single house",
        "single premises", "just our house", "only house", "neighbours are fine", "neighbours have power",
        "അയൽവാസികൾക്ക് കറന്റ് ഉണ്ട്", "അയൽവാസികൾക്ക് പവർ ഉണ്ട്",
    ]
    return any(p in t for p in patterns)


def extract_slot_answer(slot_key: str, message: str) -> str:
    """Return a value for slot_key ONLY if message contains a credible answer, else ''."""
    m = (message or "").strip()
    ml = m.lower()
    if not m:
        return ""

    if slot_key == "outage_scope":
        # Priority to specific phrases
        if any(k in ml for k in ("രണ്ട് ഫേസ്", "two phase", "രണ്ട് ഫേസ് പോയി")):
            return "രണ്ട് ഫേസ് മാത്രം പോയി (Two Phase)"
        if any(k in ml for k in ("ഒരു ഫേസ്", "single phase", "1 ഫേസ്")):
            return "ഒരു ഫേസ് മാത്രം പോയി (Single Phase)"
        if _mentions_no_local(m) or ("മാത്രം" in ml and ("പവർ" in ml or "കറന്റ്" in ml)):
            return "വീട്ടിൽ മാത്രം (Single premises)"
        if _mentions_yes_local(m) or any(k in ml for k in ("റോഡ് മുഴുവൻ", "പരിസരം മുഴുവൻ", "നാട് മുഴുവൻ", "സെക്ഷൻ മുഴുവൻ", "ലോക്കാലിറ്റി")):
            return "പരിസരം അല്ലെങ്കിൽ അയൽവാസികൾക്കും ഉണ്ട് (Area/Street)"
        if ml.strip() in ("സിംഗിൾ", "വീട്ടിൽ മാത്രം", "എരിയ", "പരിസരം", "മുഴുവൻ"):
            return m
        return ""

    if slot_key == "wire_condition":
        if any(k in ml for k in ("നിലത്ത്", "നിലത്തു", "കിടക്കുന്നു", "നിലത്തു കിടക്കുന്നത്", "ground", "നിലത്ത് വീണു")):
            return "വയർ നിലത്തു കിടക്കുന്നു (on the ground — safety risk)"
        if any(k in ml for k in ("ഒടിഞ്ഞ്", "ഒടിഞ്ഞു", "ഒടിഞ്ഞിട്ടുണ്ട്", "പൊട്ടി", "ടൂട്ടി", "broken")):
            return "സർവീസ് വയർ ഒടിഞ്ഞത് (broken/damaged)"
        if any(k in ml for k in ("തൂങ്ങി", "താഴെ", "താഴേക്ക്", "low")):
            return "സർവീസ് വയർ താഴേക്ക് തൂങ്ങി നിൽക്കുന്നു (low lying)"
        if any(k in ml for k in ("ഇളിഞ്ഞു", "ഇളക്തം", "loose", "ഇളക്കം")):
            return "സർവീസ് വയർ ഇളിഞ്ഞുനിൽക്കുന്നു (loose)"
        # If in direct question answer short phrase — accepted in engine when pending_question == this slot
        return ""

    if slot_key == "since_when":
        time_markers = [
            "ദിവസം", "ദിവസമായി", "മാസം", "മാസമായി", "മണിക്കൂർ", "മണിക്കൂറായി", "വര്ഷം", "വർഷം",
            "ഇന്നലെ", "ഇന്ന് രാവിലെ", "രാവിലെ", "രാത്രി", "പുലര്‍ച്ചെ", "പുലർച്ചെ", "കഴിഞ്ഞ", "തുടങ്ങി",
            "ഒരു മാസം", "നാല് ദിവസം", "രണ്ട് ദിവസം", "മൂന്ന് ദിവസം", "ഒരു ആഴ്ച", "ആഴ്ച", "days", "day",
            "week", "yesterday", "since", "hour", "hours", "minutes", "today", "morning", "last ",
        ]
        if any(k in ml for k in time_markers) or re.search(r"\d+\s*(?:ദിവസ|മാസ|മണിക്കൂർ|days|hours)", ml):
            # Make sure it's not just 'one day' generic nonsense — len >= 4
            if len(m) >= 3:
                return m[:160]
        return ""

    if slot_key == "neighbours_affected":
        if _mentions_no_local(m) or (is_no(m) and len(m) < 40):
            if any(k in ml for k in ("മാത്രം", "neighbours", "അയൽവാസി", "അല്ല", "no")):
                return "വീട്ടിൽ മാത്രം / അയൽവാസികൾക്ക് പ്രശ്നമില്ല"
            return ""
        if _mentions_yes_local(m) or is_yes(m):
            return "അയൽവാസികൾക്കും പരിസരത്തും പ്രശ്നമുണ്ട് (Yes)"
        return ""

    if slot_key == "frequency_pattern":
        freq_markers = [
            "തവണ", "വീണ്ടും", "പല തവണ", "പതിവായി", "അടിക്കടി", "ഓരോ", "ഒരുവട്ടം", "രണ്ട് തവണ",
            "മൂന്ന് തവണ", "നാല് തവണ", "അഞ്ച് തവണ", "ദിവസവും", "ദിവസം", "രാത്രിയും", "രാത്രി",
            "frequent", "times", "daily", "every", "കുറഞ്ഞത്",
        ]
        if any(k in ml for k in freq_markers):
            return m[:160]
        return ""

    if slot_key == "symptom_details":
        # Subcategory already gives the symptom name — accept descriptive answer
        indicators = [
            "കത്തി", "കത്തിപ്പോയി", "പുക", "ഡിസ്പ്ലേ", "സ്ക്രീൻ", "വരുന്നില്ല", "കാണുന്നില്ല",
            "ഇളിഞ്ഞു", "ബ്ലാങ്ക്", "blank", "പ്രവർത്തിക്കുന്നില്ല", "കണക്കു", "റീഡിങ്ങ്", "തെറ്റി",
            "യൂണിറ്റ്", "മണം", "കയ്യില്", "സ്പാർക്ക്", "ഫ്യൂസ്", "faulty", "burnt",
        ]
        if any(k in ml for k in indicators):
            return m[:200]
        return ""

    if slot_key == "location":
        loc_markers = [
            "തെരുവ്", "റോഡ്", "റോഡിൽ", "പാളം", "പാലം", "ജംക്ഷൻ", "പഞ്ചായത്ത്", "മുനിസിപ്പാലിറ്റി", "വാർഡ്",
            "പോസ്റ്റ്", "സ്കൂൾ", "സ്കൂളിന്", "ചന്ത", "ബസ്സ്റ്റോപ്പ്", "പള്ളി", "മോസ്ക്", "ദേവാലയം",
            "ഓഫീസിന്", "മടിക്ക" , "thalassery", "tellicherry", "dharmadam", "anjarakandy", "pinarayi",
            "peravoor", "chokli", "keezhallur", "kadirur", "logeshwaram", "neerkunnam", "palayam",
            "kannavam", "mambalam", "ചാന്ദം", "തള്ളം", "ഫോർട്ട്", "കടപ്പുറം", "ബീച്ച്", "വീടിന്റെ",
            "തെരുവിന്", "റോഡിൽ", "റോഡരികിൽ", "ചന്തയ്ക്ക്", "തൊടൗകൽ", "കൊല്ലം", "കോഴിക്കോട്", "എറണാകുളം",
            "തലശ്ശേരി", "തലശേരി", "ധർമ്മാടം", "ചോക്ലി", "പിന്നറായി", "അഞ്ചരക്കണ്ടി", "പേരാവൂർ", "കീഴല്ലൂർ", "കാദിരൂർ",
        ]
        if any(k in ml for k in loc_markers):
            # Exclude consumer-id only messages
            return m[:200]
        # If short place-name answer (1-4 words, no question mark, >=3 chars)
        words = m.split()
        if 1 <= len(words) <= 4 and len(m) >= 3 and "?" not in m and not m.isdigit():
            # reject pure greetings/yes/no
            if not is_yes(m) and not is_no(m) and ml.strip() not in ("hello", "hai", "ഹായ്", "നമസ്കാരം"):
                return m[:120]
        return ""

    return ""


def human_slot_summary(slot_key: str, value: str) -> str:
    label = SLOT_LABELS_ML.get(slot_key, slot_key)
    return f"{label}: {value}"
