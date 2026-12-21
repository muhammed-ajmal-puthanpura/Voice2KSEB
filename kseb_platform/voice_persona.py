"""Spoken Malayalam 'phone-agent' persona for the call-based Voice2KSEB prototype.

Why this module exists:
- The real product is a CALL-based voice bot (a caller phones a voice agent and TALKS on the phone).
  The website is ONLY a test bench to simulate that phone call.
- A human phone agent does NOT read out "Group A ഉപഭോക്തൃ പരാതി വിഭാഗത്തിലാണ്...", English subcategory codes
  ("EXCESS BILL", "S/W REALIGNMENT/LT POLE SHIFTING"), long URLs, 10 document sentences, or tell a
  phone caller to "ടൈപ്പ് ചെയ്യൂ" / press buttons "സ്ക്രീനിൽ".
- Every function here produces SHORT, warm, natural Malayalam turns (one thought, at most one question)
  while `engine.py` + `workflow.py` keep full deterministic authority over all 13 states & rules.

Hard guarantees honoured in every spoken string:
- Privacy: never speaks registered name/address from consumer number alone (`consumer_info` is only passed
  once identity is matched/confirmed in `build_result` — this module NEVER queries consumers table itself!).
- Emergency: always states safety distance (8 മീറ്റർ) and official numbers 9496010101 / 112 / 1912.
- Registration honesty: registered `VK-` references are spoken clearly and labelled our TEST/demo ticket,
  never an official KSEB ticket.
- Guidance honesty: never claims an application was submitted or invents an unverified fee as verified.
"""

from __future__ import annotations

import re
from typing import Any

CALL_WELCOME_ML = (
    "നമസ്കാരം! ഇത് മലയാളത്തിൽ സംസാരിക്കുന്ന ഒരു ടെസ്റ്റ് വോയ്സ് സഹായകമാണ് — ഔദ്യോഗിക കെ എസ് ഇ ബി കോൾ സെന്റർ അല്ല. "
    "നിങ്ങളുടെ പ്രശ്നം സാധാരണ ഫോണിൽ പറയുന്നത് പോലെ പറയൂ."
)

VOICE_SLOT_Q: dict[str, str] = {
    "outage_scope": "വീട്ടിൽ മുഴുവനും കറന്റില്ലാത്തതാണോ, അതോ അയൽവാസികൾക്കും കറന്റില്ലേ?",
    "wire_condition": "സർവീസ് വയറിന്റെ അവസ്ഥ എങ്ങനെയാണ്? ഒടിഞ്ഞതോ തൂങ്ങിക്കിടക്കുന്നതോ നിലത്ത് കിടക്കുന്നതോ ആയ വയറുണ്ടോ?",
    "since_when": "എപ്പോൾ മുതലാണ് ഈ പ്രശ്നം തുടങ്ങിയത്?",
    "neighbours_affected": "അയൽവാസികൾക്കും ഈ പ്രശ്നം ഉണ്ടോ, അതോ നിങ്ങളുടെ വീട്ടിൽ മാത്രമാണോ?",
    "frequency_pattern": "കറന്റ് പോകുന്നത് എത്ര തവണയാണ് — ദിവസവും ഉണ്ടാകുന്നുണ്ടോ?",
    "symptom_details": "മീറ്ററിൽ എന്താണ് നോട്ടീസ് ചെയ്തത്? കത്തിപ്പോയതോ ഡിസ്പ്ലേ പോയതോ വേറെ എന്തെങ്കിലുമോ?",
    "location": "പ്രശ്നം ഉള്ളത് ഏത് സ്ഥലത്താണ്? പ്രദേശത്തിന്റെയോ റോഡിന്റെയോ പേര് പറയൂ.",
    "landmark": "അടുത്തുള്ള അറിയപ്പെടുന്ന ഏതെങ്കിലും സ്ഥലം പറയാമോ?",
    "callback_number": "തിരികെ വിളിക്കാൻ ഒരു ഫോൺ നമ്പർ പറയാമോ?",
}

VOICE_SLOT_Q_ALT: dict[str, str] = {
    "outage_scope": "ഇത് നിങ്ങളുടെ വീട്ടിൽ മാത്രമുള്ള കാര്യമാണോ, അതോ അയൽവാസികൾക്കുമുണ്ടോ?",
    "wire_condition": "വയർ പൊട്ടിയോ നിലത്ത് വീണോ തൂങ്ങിക്കിടക്കുന്നോ — ഏത് അവസ്ഥയാണ് അവിടെ?",
    "since_when": "കഴിഞ്ഞ ദിവസം മുതലാണോ, അതോ ഇന്ന് മുതലാണോ പ്രശ്നം?",
    "neighbours_affected": "ഇവിടുത്തെ മറ്റുള്ളവരുടെ വീടുകളിലും കറന്റില്ലാത്ത പ്രശ്നം ഉണ്ടോ?",
    "frequency_pattern": "ദിവസവും പല തവണ പോകുന്നുണ്ടോ, അതോ ഇടക്കിടക്ക് മാത്രമാണോ?",
    "symptom_details": "മീറ്റർ കത്തിയതാണോ പ്രശ്നം, അതോ മീറ്ററിന്റെ ഡിസ്പ്ലേ ഓഫ് ആയതാണോ?",
    "location": "സ്ഥലത്തിന്റെ പേര് ഒന്ന് പറയൂ — റോഡിന്റെ പേരോ പഞ്ചായത്തിന്റെ പ്രദേശത്തിന്റെ പേരോ മതി.",
    "landmark": "പക്കത്തുള്ള സ്കൂളോ പള്ളിയോ ചന്തയോ പോലെയുള്ള ഒരു റഫറൻസ് സ്ഥലം പറയൂ.",
    "callback_number": "വിളിക്കാനുള്ള മൊബൈൽ നമ്പർ ഒന്ന് പറയൂ.",
}

VOICE_SLOT_EXAMPLES: dict[str, str] = {
    "outage_scope": "നിങ്ങളുടെ വീട്ടിൽ മാത്രമാണോ അതോ അയൽവാസികൾക്കുമാണോ ഉണ്ടായത് എന്ന് പറഞ്ഞാൽ മതി",
    "wire_condition": "വയർ താഴെ തൂങ്ങിക്കിടക്കുന്നു എന്നോ വയർ ഒടിഞ്ഞു എന്നോ പറയാം",
    "since_when": "ഇന്നലെ മുതൽ, അല്ലെങ്കിൽ മൂന്ന് ദിവസമായി എന്ന് പറയാം",
    "neighbours_affected": "ഇല്ല എന്നോ ഉണ്ട് എന്നോ പറഞ്ഞാൽ മതി",
    "frequency_pattern": "ദിവസവും പല തവണ, അല്ലെങ്കിൽ ഒരാഴ്ചയിൽ രണ്ട് തവണ എന്ന് പറയാം",
    "symptom_details": "മീറ്ററിൽ ഡിസ്പ്ലേ ഇല്ല എന്നോ മീറ്റർ കത്തിപോയി എന്നോ പറയാം",
    "location": "ധർമ്മാടം റോഡിൽ അല്ലെങ്കിൽ അഞ്ചരക്കണ്ടി ചന്ത പോലെ ഏതെങ്കിലും സ്ഥലം പറയൂ",
    "landmark": "അടുത്തുള്ള സ്കൂളിന്റെയോ ചന്തയുടെയോ പേര് മതി",
    "callback_number": "നിങ്ങളുടെ പത്ത് അക്ക മൊബൈൽ നമ്പർ",
}

OFFICE_AREA_SPOKEN = (
    "തലശ്ശേരി വടക്ക്, ധർമ്മാടം അല്ലെങ്കിൽ തലശ്ശേരി തെക്ക്, തലശ്ശേരി ബീച്ച് റോഡ്, "
    "അഞ്ചരക്കണ്ടി, പിന്നറായി, അല്ലെങ്കിൽ പേരാവൂർ"
)

GUIDANCE_TOPIC_ML: dict[str, str] = {
    "EXCESS BILL": "ബിൽ അമിതമായി കൂടി വന്നത്",
    "DELAY IN METER READING": "മീറ്റർ റീഡിംഗ് വൈകുന്നത്",
    "DOORLOCK BILL ISSUES": "ഡോർലോക്ക് ബിൽ പ്രശ്നം",
    "BILL DATE /METER READING DATE ISSUE": "ബിൽ തീയതി അല്ലെങ്കിൽ മീറ്റർ റീഡിംഗ് തീയതിയിലെ പ്രശ്നം",
    "SECURITY DEPOSIT REFUND": "സെക്യൂരിറ്റി ഡിപ്പോസിറ്റ് തിരികെ ലഭിക്കാനുള്ള വിഷയം",
    "ACD ISSUES": "ഉപഭോക്തൃ ഡിപ്പോസിറ്റിന്റെ കാര്യങ്ങൾ",
    "SOLAR BILLING ISSUE": "സോളാർ ബിൽ പ്രശ്നം",
    "INSPECTION/INTERIM BILL ISSUES": "പരിശോധന ബിലോ ഇടക്കാല ബിലോ ഉണ്ടായ പ്രശ്നം",
    "OWNERSHIP CHANGE": "കണക്ഷന്റെ ഉടമസ്ഥ പേര് മാറ്റുന്നത്",
    "CONNECTED LOAD CHANGE": "കണക്ഷന്റെ ലോഡ് മാറ്റുന്നത്",
    "TARIFF CHANGE": "ടാരിഫ് കാറ്റഗറി മാറ്റുന്നത്",
    "PHASE CONVERSION": "കണക്ഷന്റെ ഫേസ് മാറ്റുന്നത്",
    "METER SHIFTING": "മീറ്റർ സ്ഥലം മാറ്റുന്നത്",
    "S/W REALIGNMENT/LT POLE SHIFTING": "സർവീസ് വയറിന്റെ വിന്യാസം മാറ്റുന്നതോ പോൾ സ്ഥലം മാറ്റുന്നതോ",
    "LT POLE/LINE SHIFTING - NON CONSUMER": "പൊതു ലൈൻ അല്ലെങ്കിൽ പോൾ സ്ഥലം മാറ്റുന്നത്",
    "HT POLE SHIFTING - CONSUMER": "ഉപഭോക്താക്കളുടെ പ്രദേശത്ത് ഹൈ ടെൻഷൻ പോൾ സ്ഥലം മാറ്റുന്നത്",
    "HT POLE SHIFTING - NON CONSUMER": "ഉപഭോക്താവല്ലാത്ത സ്ഥലത്ത് ഹൈ ടെൻഷൻ പോൾ സ്ഥലം മാറ്റുന്നത്",
    "REQUEST RECONNECTION": "മീണ്ടും വൈദ്യുതി കണക്ഷൻ നൽകാൻ അഭ്യർത്ഥിക്കുന്നത്",
    "TEMPORARY DISCONNECTION": "താൽക്കാലികമായി കണക്ഷൻ നിർത്തിവെക്കുന്നത്",
    "TEMPORARY EXTENSION": "താൽക്കാലിക കണക്ഷന് കാലാവധി നീട്ടുന്നത്",
    "INTERIM BILL": "ഇടക്കാല ബിൽ സംബന്ധിച്ചത്",
    "DISMANTLING": "ഡിസ്മാന്റ്‌ലിങ് അതായത് കണക്ഷനും ഉപകരണങ്ങളും നീക്കം ചെയ്യുന്നത്",
    "NEW CONNECTION": "പുതിയ വൈദ്യുതി കണക്ഷന് അപേക്ഷിക്കുന്നത്",
    "DELAY IN ISSUING FEASIBILITY": "സോളാറിനുള്ള ഫീസിബിലിറ്റി അനുമതി വൈകുന്നത്",
    "DELAY IN EFFECTING NET METER": "സോളാർ നെറ്റ് മീറ്റർ സ്ഥാപിക്കുന്നത് വൈകുന്നത്",
    "REGISTRATION FEE REFUND": "സോളാർ രജിസ്ട്രേഷൻ ഫീസ് തിരികെ കിട്ടാത്തത്",
    "INCENTIVE NOT RECEIVED": "സോളാർ പ്രോത്സാഹനധനം ലഭിക്കാത്തത്",
    "DELAY IN NEW CONNECTION": "പുതിയ കണക്ഷൻ ലഭിക്കാൻ വൈകുന്നതിൽ പരാതി",
    "DELAY IN REQUEST FOR RECONNECTION": "മീണ്ടും കണക്ഷൻ ലഭിക്കാൻ വൈകുന്നതിൽ പരാതി",
    "DELAY IN REQUEST FOR DISCONNECTION": "കണക്ഷൻ നിർത്തുന്നതിൽ വൈകുന്നതിൽ പരാതി",
    "DELAY IN REQUEST FOR DISMANTLING": "ഡിസ്മാന്റ്‌ലിങ് നടക്കാൻ വൈകുന്നതിൽ പരാതി",
    "DELAY IN METER SHIFTING": "മീറ്റർ സ്ഥലം മാറ്റാൻ വൈകുന്നതിൽ പരാതി",
    "DELAY IN POWER FEASIBILITY": "പവർ ഫീസിബിലിറ്റി റിപ്പോർട്ട് വൈകുന്നതിൽ പരാതി",
    "DELAY IN TARIFF CHANGE": "ടാരിഫ് മാറ്റാൻ വൈകുന്നതിൽ പരാതി",
    "DELAY IN OWNERSHIP CHANGE": "ഉടമസ്ഥ പേര് മാറ്റാൻ വൈകുന്നതിൽ പരാതി",
    "DELAY IN CONNECTED LOAD CHANGE": "കണക്ഷൻ ലോഡ് മാറ്റാൻ വൈകുന്നതിൽ പരാതി",
    "DELAY IN PHASE CHANGE": "ഫേസ് മാറ്റാൻ വൈകുന്നതിൽ പരാതി",
    "DELAY IN POLE SHIFTING": "പോൾ സ്ഥലം മാറ്റാൻ വൈകുന്നതിൽ പരാതി",
    "DELAY IN TEMPORARY EXTENSION": "താൽക്കാലിക കാലാവധി നീട്ടാൻ വൈകുന്നതിൽ പരാതി",
    "REQUESTED FOR PHYSICAL DOCUMENTS": "യഥാർത്ഥ രേഖകൾ തിരികെ ലഭിക്കാനുള്ള അഭ്യർത്ഥന",
    "THEFT FROM LINE": "ലൈനിൽ നിന്ന് നേരിട്ട് വൈദ്യുതി മോഷിക്കുന്നത് സംബന്ധിച്ച സംശയം",
    "THEFT FROM METER": "മീറ്ററുമായി ബന്ധപ്പെട്ട മോഷണ സംശയം",
    "TARIFF MISUSE": "വൈദ്യുതി ടാരിഫ് തെറ്റായി ഉപയോഗിക്കുന്നത് സംബന്ധിച്ചത്",
    "UNAUTHORISED CONNECTED LOAD": "അനുമതിയില്ലാത്ത അധിക ലോഡ് കണക്ഷൻ ചെയ്തിരിക്കുന്നത് സംബന്ധിച്ചത്",
    "MISCONDUCT - AE AND BELOW": "അസിസ്റ്റന്റ് എഞ്ചിനിയർ അല്ലെങ്കിൽ അതിന് താഴെയുള്ള ജീവനക്കാരുടെ പെരുമാറ്റം സംബന്ധിച്ച പരാതി",
    "MISCONDUCT - AEE AND ABOVE": "അസിസ്റ്റന്റ് എക്സിക്യൂട്ടീവ് എഞ്ചിനിയർ അല്ലെങ്കിൽ അതിന് മേലെയുള്ള ഉദ്യോഗസ്ഥന്റെ പെരുമാറ്റം സംബന്ധിച്ച പരാതി",
    "LINE DRAWN WITHOUT PRIOR CONSENT": "നിങ്ങളുടെ സമ്മതം ഇല്ലാതെ മുമ്പ് വലിച്ചിട്ട വൈദ്യുതി ലൈൻ",
    "POLE ERECTED WITHOUT PRIOR CONSENT": "നിങ്ങളുടെ സമ്മതം ഇല്ലാതെ നടപ്പുചെയ്ത പോൾ",
    "S/W DRAWN WITHOUT PRIOR CONSENT": "നിങ്ങളുടെ സമ്മതം ഇല്ലാതെ സ്ഥലത്തിലൂടെ വലിച്ചിട്ട സർവീസ് വയർ",
    "STREET LIGHT POSITION CHANGE": "തെരുവ് വിളക്കിന്റെ സ്ഥാനം മാറ്റാനുള്ള അഭ്യർത്ഥന",
}

_DIGIT_ML = ["പൂജ്യം", "ഒന്ന്", "രണ്ട്", "മൂന്ന്", "നാല്", "അഞ്ച്", "ആറ്", "ഏഴ്", "എട്ട്", "ഒൻപത്"]


def speak_digits_ml(digits: str) -> str:
    return " ".join(_DIGIT_ML[int(ch)] for ch in str(digits or "") if ch.isdigit())


_NUM_UNITS = ["", "ഒന്ന്", "രണ്ട്", "മൂന്ന്", "നാല്", "അഞ്ച്", "ആറ്", "ഏഴ്", "എട്ട്", "ഒൻപത്"]
# Malayalam 10..19 (18 = പത്തൊൻപത് is 19 -> spelled പതിനെട്ട് in Malayalam!):
_NUM_TEEN_EXACT = {10: "പത്ത്", 11: "പതിനൊന്ന്", 12: "പന്ത്രണ്ട്", 13: "പതിമൂന്ന്", 14: "പതിന്നാല്", 15: "പതിനഞ്ച്", 16: "പതിനാറ്", 17: "പതിനേഴ്", 18: "\u0d2a\u0d24\u0d3f\u0d28\u0d46\u0d1f\u0d4d\u0d1f\u0d4d", 19: "പത്തൊൻപത്"}
_NUM_TENS_ONLY = {2: "ഇരുപത്", 3: "മുപ്പത്", 4: "നാല്പത്", 5: "അമ്പത്", 6: "അറുപത്", 7: "എഴുപത്", 8: "എൺപത്", 9: "തൊണ്ണൂറ്"}
_NUM_TENS_PRE = {2: "ഇരുപത്തി", 3: "മുപ്പത്തി", 4: "നാല്പത്തി", 5: "അമ്പത്തി", 6: "അറുപത്തി", 7: "എഴുപത്തി", 8: "എൺപത്തി", 9: "തൊണ്ണൂറ്റി"}
_NUM_HUND_ONLY = {1: "നൂറ്", 2: "ഇരുന്നൂറ്", 3: "മുന്നൂറ്", 4: "നാനൂറ്", 5: "അഞ്ഞൂറ്", 6: "ആറൂറ്", 7: "ഏഴൂറ്", 8: "എട്ടൂറ്", 9: "തൊള്ളായിരം"}
_NUM_HUND_PRE = {1: "നൂറ്റി", 2: "ഇരുന്നൂറ്റി", 3: "മുന്നൂറ്റി", 4: "നാനൂറ്റി", 5: "അഞ്ഞൂറ്റി", 6: "ആറൂറ്റി", 7: "ഏഴൂറ്റി", 8: "എട്ടൂറ്റി", 9: "തൊള്ളായിരത്തി"}


def speak_small_num_ml(n: int) -> str:
    """Natural spoken Malayalam for integers 0..99999 (used for reference numbers)."""
    n = int(n)
    if n == 0:
        return "പൂജ്യം"
    if n > 99999:
        return speak_digits_ml(str(n))
    if n >= 1000:
        th, rem = divmod(n, 1000)
        head = "ആയിരം" if th == 1 else f"{speak_small_num_ml(th)} ആയിരം"
        return head + (" " + speak_small_num_ml(rem) if rem else "")
    if n >= 100:
        h, rem = divmod(n, 100)
        if rem == 0:
            return _NUM_HUND_ONLY[h]
        return _NUM_HUND_PRE[h] + " " + speak_small_num_ml(rem)
    if n == 10:
        return "പത്ത്"
    if 11 <= n <= 19:
        return _NUM_TEEN_EXACT[n]
    if n < 10:
        return _NUM_UNITS[n]
    t, u = divmod(n, 10)
    return _NUM_TENS_ONLY[t] if u == 0 else (_NUM_TENS_PRE[t] + " " + _NUM_UNITS[u])


def speak_ref_ml(ref: str) -> str:
    """Speak reference codes like VK-01-XXXXXX as natural Malayalam instead of letter-dashes."""
    r = (ref or "").strip()
    if not r:
        return ""
    letters_ml = {"V": "വി", "K": "കെ", "G": "ജി", "D": "ഡി"}
    m = re.match(r"^([A-Za-z]+)-(\d+)(?:-(.+))?$", r)
    if m:
        head = " ".join(letters_ml.get(ch, ch) for ch in m.group(1)[:2])
        mid = speak_small_num_ml(int(m.group(2)))
        tail = m.group(3) or ""
        parts = [head + (" " + mid if mid else "")]
        if tail:
            if tail.isdigit():
                parts.append(speak_small_num_ml(int(tail)))
            else:
                parts.append("കോഡ് " + tail.replace("-", " "))
        return ", ".join(parts)
    return r


def _strip_english_parens(s: str) -> str:
    t = re.sub(r"\([^()]*[A-Za-z][^()]*\)", " ", s or "")
    return re.sub(r"\s{2,}", " ", t).strip(" ,-/:")


def guidance_topic_ml(sub_en: str | None, cat_ml: str | None = None, ordinal: int | None = None) -> str:
    en = (sub_en or "").strip().upper()
    if en == "LINE DRAWN WITHOUT PRIOR CONSENT":
        return "നിങ്ങളുടെ അനുമതിയില്ലാതെ മുമ്പ് വലിച്ചിട്ട വൈദ്യുതി ലൈൻ"
    if en == "POLE ERECTED WITHOUT PRIOR CONSENT":
        return "നിങ്ങളുടെ അനുമതിയില്ലാതെ മുമ്പ് നടപ്പുചെയ്ത പോൾ"
    if en == "S/W DRAWN WITHOUT PRIOR CONSENT":
        return "നിങ്ങളുടെ അനുമതിയില്ലാതെ സ്ഥലത്തിലൂടെ വലിച്ചിട്ട സർവീസ് വയർ"
    if en in GUIDANCE_TOPIC_ML:
        return GUIDANCE_TOPIC_ML[en]
    cm = (cat_ml or "").split("(")[0].strip()
    if ordinal == 15:
        return "കണക്ഷൻ വിവരങ്ങളിലെ റെക്കോർഡ് തിരുത്തൽ"
    return cm or "വൈദ്യുതി സഹായം"


def _short_doc_label(doc: Any) -> str:
    raw = doc.get("name_ml") or doc.get("name") or "" if isinstance(doc, dict) else str(doc or "")
    raw = str(raw or "").strip()
    if not raw:
        return ""
    if "ഐഡന്റിറ്റി" in raw and "പ്രൂഫ്" in raw:
        return "ആധാർ പോലെയുള്ള ഒരു ഫോട്ടോ ഐഡന്റിറ്റി പ്രൂഫ്"
    if "സ്വത്തവകാശം" in raw or ("അധികാരം തെളിയിക്കുന്ന" in raw and "സ്ഥല" not in raw[:20]):
        return "സ്ഥലത്തിന്റെ ഉടമസ്ഥാവകാശമോ അധികാരമോ തെളിയിക്കുന്ന രേഖ"
    if "നോ ഒബ്ജക്ഷൻ" in raw or raw.startswith("നോ ") and "സർട്ടിഫിക്കറ്റ്" in raw[:40]:
        return "ഉടമസ്ഥന്റെ അനുമതി രേഖ"
    if ("റഫറൻസ്" in raw or "അപേക്ഷാ" in raw or "അപേക്ഷയുടെ" in raw) and "നമ്പർ" in raw[:65]:
        return "മുൻപ് നൽകിയ അപേക്ഷയുടെ റഫറൻസ് നമ്പർ അല്ലെങ്കിൽ റസീത്"
    if ("റസീത്" in raw or "രസീ" in raw or "പേയ്മെന്റ്" in raw) and len(raw) > 45:
        return "നൽകിയ ഫീസിന്റെ റസീത് അല്ലെങ്കിൽ പേയ്മെന്റ് തെളിവ്"
    if "സംഭവിച്ചത് കൃത്യമായി" in raw or "പരാതി കുറിപ്പ്" in raw[:30]:
        return "സംഭവത്തിന്റെ തീയതി, സ്ഥലം, നടന്ന കാര്യം എഴുതിയ കുറിപ്പ്"
    # Generic: strip parentheses & take the noun phrase before first dash or comma if very long:
    t = re.sub(r"\([^)]*\)", " ", raw)
    t = t.split(" — ")[0].split(" – ")[0]
    if len(t) > 52:
        cut = t.find(",")
        t = t[:cut] if 5 < cut < 52 else t[:52]
    t = re.sub(r"\s{2,}", " ", t).strip(" ,-/:")
    # Avoid too much English inside a short phrase for Malayalam voice:
    return t


def simplify_docs_ml(docs: list | None, limit: int = 3) -> list[str]:
    out: list[str] = []
    for d in docs or []:
        lbl = _short_doc_label(d)
        if lbl and lbl not in out:
            out.append(lbl)
        if len(out) >= limit:
            break
    return out


def spoken_fee_ml(bundle: dict) -> str:
    if bundle.get("fee_is_verified"):
        raw = str(bundle.get("fee_text") or "")
        m = re.search(r"(?:₹|Rs\.?\s*)(\d+(?:\.\d+)?)", raw, re.I)
        if m:
            val = float(m.group(1))
            fee_words = speak_small_num_ml(int(val))
            return f"ഫീസ് വിവരത്തിൽ {fee_words} രൂപയാണ് കാണുന്നത് — പുതിയ മാറ്റമുണ്ടോ എന്ന് ഔദ്യോഗിക ഓഫീസിൽ ഒന്ന് സ്ഥിരീകരിക്കൂ."
        clean = re.sub(r"https?://\S+", "", raw)
        clean = _strip_english_parens(clean)
        return "ഫീസ്: " + clean_for_spoken_line(clean, 95)
    return "ഈ വിഷയത്തിന്റെ കൃത്യ ഫീസ് ഞാൻ ഇവിടെ ഉറപ്പാക്കിയിട്ടില്ല — അത് ഔദ്യോഗിക ഓഫീസിൽ അല്ലെങ്കിൽ ഔദ്യോഗിക പോർട്ടലിൽ തന്നെ പരിശോധിക്കേണ്ടതാണ്."


def spoken_channel_ml(bundle: dict, ordinal: int | None = None, *, is_consent: bool = False) -> str:
    if is_consent:
        return "ഇത് അപേക്ഷ നൽകേണ്ട സേവനമല്ല, വിവരം അറിയിക്കാനുള്ള കാര്യം — സ്ഥലത്തിന്റെയും ലൈനിന്റെയോ പോളിന്റെയോ പേര് കൊണ്ട് അടുത്ത സെക്ഷൻ ഓഫീസിൽ പറഞ്ഞോ, 1912 വിളിച്ചോ അറിയിക്കാം."
    if ordinal == 19:
        return "ഔദ്യോഗികമായി കെ എസ് ഇ ബിയുടെ ഔദ്യോഗിക വെബ്സൈറ്റിലെ പരാതി ഫോമിലോ അല്ലെങ്കിൽ അടുത്ത ഓഫീസിലൂടെയോ പരാതി അറിയിക്കാം — വിശദവിവരത്തിന് 1912 ഹെൽപ്പ്‌ലൈൻ വിളിക്കൂ. ഞാൻ ഇവിടെ ഔദ്യോഗിക അപേക്ഷ നൽകുന്നില്ല."
    if ordinal == 18:
        return "ഔദ്യോഗികമായി അറിയിക്കാൻ ഔദ്യോഗിക ഓൺലൈൻ പോർട്ടലോ അടുത്ത സെക്ഷൻ ഓഫീസോ ഉപയോഗിക്കൂ — അടിയന്തര അറിയിപ്പിന് 1912 വിളിക്കാം."
    return "ഔദ്യോഗികമായി അപേക്ഷിക്കാൻ ഔദ്യോഗിക ഓൺലൈൻ പോർട്ടലോ അടുത്ത സെക്ഷൻ ഓഫീസോ ഉപയോഗിക്കാം — സഹായത്തിന് 1912 ഹെൽപ്പ്‌ലൈൻ വിളിക്കൂ."


def spoken_guidance_ml(
    bundle: dict,
    *,
    sub_en: str = "",
    cat_ml: str = "",
    ordinal: int | None = None,
    answer_kind: str = "overview",
    recent: list[str] | None = None,
) -> str:
    recent = recent or []
    sub_ml = guidance_topic_ml(sub_en, cat_ml, ordinal)
    is_consent = (sub_en or "").upper() in (
        "LINE DRAWN WITHOUT PRIOR CONSENT",
        "POLE ERECTED WITHOUT PRIOR CONSENT",
        "S/W DRAWN WITHOUT PRIOR CONSENT",
        "STREET LIGHT POSITION CHANGE",
    )
    docs = simplify_docs_ml(bundle.get("documents") or [], limit=3)
    fee_line = spoken_fee_ml(bundle)
    channel_line = spoken_channel_ml(bundle, ordinal, is_consent=is_consent)

    if answer_kind == "documents":
        cn_note = " കൂടാതെ ഔദ്യോഗിക ഫോമിൽ കൺസ്യൂമർ നമ്പർ ചോദിക്കും." if ((bundle.get("consumer_number_required_on_official_form")) and not is_consent) else ""
        if docs:
            t1 = f"{sub_ml} — പ്രധാനമായി കൊണ്ടുപോകാൻ നല്ലത് {', '.join(docs)}." + cn_note
            t2 = f"വേണ്ടത് " + ", ".join(docs) + " — ഇവ കൃത്യമായി കൊണ്ടുപോയാൽ സഹായകരമായിക്കൊള്ളും." + cn_note
        else:
            t1 = f"{sub_ml} — ഈ വിഷയത്തിന് പ്രത്യേക രേഖ പട്ടിക ഇവിടെ ഉറപ്പാക്കിയിട്ടില്ല; ബന്ധപ്പെട്ട ഓഫീസിൽ ഒരു തവണ ചോദിച്ചു പോകൂ."
            t2 = t1
        return pick_fresh([t1, t2], recent)

    if answer_kind == "fee":
        return pick_fresh([
            f"{sub_ml} — ഫീസ് ചോദിച്ചതിന്: {fee_line}",
            f"{fee_line} ചെലവിന്റെ കാര്യത്തിൽ ഔദ്യോഗിക കണക്കാണ് പ്രസക്തം.",
        ], recent)

    if answer_kind == "time":
        return (
            f"{sub_ml} — എത്ര ദിവസത്തിനുള്ളിൽ തീരുമെന്ന സമയം ഞാൻ ഇവിടെ ഉറപ്പിച്ചു പറയുന്നില്ല, ഔദ്യോഗിക ഓഫീസിൽ ഉറപ്പാക്കണം. "
            + channel_line
        )

    if answer_kind == "channel":
        return pick_fresh([
            channel_line,
            f"{channel_line} 1912 വിളിച്ച് മലയാളത്തിൽ സംസാരിക്കണമെങ്കിൽ സന്ദേശം കഴിഞ്ഞ് പത്തൊൻപത് അതായത് 19 അമർത്തൂ.",
        ], recent)

    # Overview: warm, short, human phone explanation (~3 sentences + one small question):
    overview_opts = []
    s1 = f"{sub_ml} സംബന്ധിച്ച കാര്യം പറയാം." if is_consent else f"{sub_ml} കാര്യത്തിൽ എങ്ങനെ മുന്നോട്ട് പോകാം എന്ന് പറയാം — ഞാൻ ഇവിടെ ഔദ്യോഗിക പരാതി ഉണ്ടാക്കുന്നില്ല."
    s_docs = ("രേഖകൾക്കായി " + ", ".join(docs[:2]) + " തുടങ്ങിയ കാര്യങ്ങൾ ഉപയോഗിക്കും.") if docs else ""
    s_fee = "ഫീസ് കൃത്യം ഔദ്യോഗിക ഓഫീസിൽ പരിശോധിക്കണം." if not bundle.get("fee_is_verified") else fee_line
    app_ref_bit = " മുൻപ് അപേക്ഷ നൽകിയ റസീറ്റിലെ അപേക്ഷ നമ്പർ കൈയ്യിൽ സൂക്ഷിക്കൂ." if ordinal == 17 else ""
    o1 = " ".join(x for x in (s1, s_docs, s_fee, app_ref_bit.strip() and app_ref_bit.lstrip()) if x) + " രേഖകൾ അല്ലെങ്കിൽ ഫീസ് കൂടി അറിയണോ?"
    o2 = (f"{sub_ml} കാര്യത്തിൽ — " + (f"പ്രധാന രേഖകൾ {', '.join(docs[:2])}. " if docs else "") + ("കൃത്യ ഫീസ് ഔദ്യോഗിക ഓഫീസിൽ ഉറപ്പാക്കണം. " if not bundle.get("fee_is_verified") else "") + "എന്തെങ്കിലും അറിയേണ്ടതുണ്ടോ, അതോ ഇത് സേവ് ചെയ്യണോ?")
    overview_opts.extend([o1, o2])
    return pick_fresh(overview_opts, recent)


def _recent_bot_texts(conn, session_id: int, limit: int = 6) -> list[str]:
    try:
        rows = conn.execute(
            "SELECT content FROM conversation_messages WHERE session_id=? AND role='assistant' ORDER BY id DESC LIMIT ?",
            (session_id, limit),
        ).fetchall()
        return [(r[0] or "").strip() for r in rows]
    except Exception:
        return []


def pick_fresh(options: list[str], recent: list[str], seed_extra: int = 0) -> str:
    """Pick a phrasing that was NOT just spoken by the bot (breaks robotic loops deterministically)."""
    options = [o for o in options if o and o.strip()]
    if not options:
        return ""
    recent_norm = [_norm(r) for r in recent[:4]]
    base_idx = (len(recent) + seed_extra) % len(options)
    for step in range(len(options)):
        cand = options[(base_idx + step) % len(options)]
        if _norm(cand) not in recent_norm:
            return cand
    return options[0]


def _norm(s: str) -> str:
    return re.sub(r"\s+", " ", (s or "").strip().lower()).strip(".?! ")


def clean_for_spoken_line(text: str, max_chars: int = 400) -> str:
    t = (text or "").strip()
    if not t:
        return ""
    # Speak ref codes naturally instead of reading 'VK zero one dash':
    def _ref_repl(m):
        return " " + speak_ref_ml(m.group(0)) + " "
    t = re.sub(r"\b(?:VK|GD)-\d{1,4}-[A-Za-z0-9\-]+\b", _ref_repl, t)
    t = re.sub(r"\bFIC-\s*\d+\b", " ഡെമോ ഓഫീസ് ", t)
    # URLs / domains:
    t = re.sub(r"https?://[^\s\)\,]+", " ഔദ്യോഗിക വെബ്സൈറ്റ് ", t)
    t = re.sub(r"(?:www\.)?(?:wss\.)?kseb\.in\S*", " ഔദ്യോഗിക വെബ്സൈറ്റ് ", t)
    # Screen / form / rule jargon that makes a phone bot sound like a web form:
    for bad, good in (
        ("Group A", "ഈ"), ("Group B", "പൊതു"), ("Group-C", ""), ("Group C", ""),
        ("സ്ക്രീനിൽ ബട്ടൺ അമർത്തൂ", "പറയൂ"), ("സ്ക്രീനിൽ", "കാർഡിൽ"), ("സ്ക്രീൻ", "കാർഡ്"),
        ("ബട്ടൺ അമർത്തൂ", "പറയൂ"), ("ബട്ടണ്", "കാർഡിൽ"), ("ബട്ടൺ", "കാർഡ്"),
        ("ടൈപ്പ് ചെയ്യുക അല്ലെങ്കിൽ", ""), ("ടൈപ്പ് ചെയ്യൂ അല്ലെങ്കിൽ", ""),
        ("ടൈപ്പ് ചെയ്യുക", "പറയുക"), ("ടൈപ്പ് ചെയ്യൂ", "പറയൂ"), ("ടൈപ്പ് ചെയ്ത്", "പറഞ്ഞ്"),
        ("ടൈപ്പ് ചെയ്യാൻ അറിയില്ല", "നമ്പർ പറയാൻ ബുദ്ധിമുട്ടാണ്"),
        ("ഡെമോ ഡാറ്റാബേസിൽ", "നമ്മുടെ ടെസ്റ്റ് റെക്കോർഡുകളിൽ"), ("ഡെമോ ഡാറ്റാബേസ്", "ടെസ്റ്റ് റെക്കോർഡ്"),
        ("SIMULATED", "ടെസ്റ്റ്"), ("SYNTHETIC", "ഡെമോ"), ("FICTIONAL", "ഡെമോ"),
        ("official_application_submitted", "ഔദ്യോഗിക അപേക്ഷ"), ("handler_type", ""),
        ("താങ്കളുടെ", "നിങ്ങളുടെ"),
    ):
        t = t.replace(bad, good)
    t = t.replace("Voice-to-KSEB", "നമ്മുടെ ടെസ്റ്റ് പ്രോഗ്രാം").replace("Voice2KSEB", "നമ്മുടെ ടെസ്റ്റ് പ്രോഗ്രാം")
    t = t.replace("*", "").replace("`", "").replace("✓", "").replace("•", ", ")
    t = _strip_english_parens(t)
    t = re.sub(r"\(\s*(?:yes|no|true|false)\s*\)", "", t, flags=re.I)
    t = re.sub(r"\s{2,}", " ", t).strip()
    t = t.replace(" ..", ".").replace(" ,", ",").replace(". .", ".")
    if len(t) > max_chars:
        cut = t[:max_chars]
        dot = max(cut.rfind(". "), cut.rfind("? "), cut.rfind("—"))
        if dot > 90:
            t = cut[: dot + 1].strip()
        else:
            t = cut.rstrip(" ,;:") + "."
    return t


def short_prompt_for_pending(session: dict, consumer_info: dict | None = None, recent: list[str] | None = None) -> str:
    """What to say when a caller says 'കേട്ടില്ല' / 'മീണ്ടും പറയൂ' — just repeat the CURRENT short question."""
    recent = recent or []
    st = session.get("state") or ""
    pq = session.get("pending_question") or ""
    if st == "CONSUMER_ID_COLLECTION" or pq == "consumer_number":
        opts = [
            "മീണ്ടും പറയാം — ഈ പരാതിക്ക് ബില്ലിലുള്ള പതിനമ്പത്തിമൂന്ന് അക്ക കൺസ്യൂമർ നമ്പർ വേണ്ടതാണ്.",
            "കൺസ്യൂമർ നമ്പർ അതായത് പതിനമ്പത്തിമൂന്ന് അക്കത്തിന്റെ ആ നമ്പറാണ് ഞാൻ ആവശ്യപ്പെടുന്നത് — ഒന്നുകൂടി പറയൂ.",
            "ചുരുക്കത്തിൽ പറഞ്ഞാൽ: കൺസ്യൂമർ നമ്പർ വേണ്ടതുണ്ട്, പതിനമ്പത്തിമൂന്ന് അക്കത്തിന്റെത്.",
        ]
        return pick_fresh(opts, recent)
    if st == "CONSUMER_VERIFICATION":
        if pq == "confirm_connection" and consumer_info:
            nm = consumer_info.get("name_ml") or consumer_info.get("name") or ""
            opts = [
                f"ഈ കണക്ഷന്റെ പേര് {nm} എന്നാണ് കാണുന്നത് — ഈ കണക്ഷന്റെ കാര്യമാണോ പറയുന്നത്? അതെങ്കിൽ 'അതെ' എന്നു പറയൂ.",
                f"നിങ്ങൾ പറഞ്ഞ പേര് {nm} ആണല്ലോ — ഈ കണക്ഷനുമായി അത് കൃത്യമാണോ എന്ന് പറയൂ.",
            ]
            return pick_fresh(opts, recent)
        opts = [
            "പേര് പറയണം — കണക്ഷന്റെ ഉടമയുടെ പേര് അല്ലെങ്കിൽ അടുത്ത പ്രദേശത്തിന്റെ പേര്.",
            "കൺസ്യൂമർ നമ്പർ കിട്ടി, ഇപ്പോൾ പേരിന്റെ പരിശോധന മാത്രം — ഉടമയുടെ പേര് ഒന്ന് പറയൂ.",
        ]
        return pick_fresh(opts, recent)
    if pq.startswith("slot:"):
        sk = pq[5:]
        return pick_fresh([VOICE_SLOT_Q.get(sk, "ആ വിവരം പറയൂ?"), VOICE_SLOT_Q_ALT.get(sk, VOICE_SLOT_Q.get(sk, ""))], recent)
    if pq == "confirm_public_office":
        return f"വീണ്ടും പറയാം — ഡെമോ ഓഫീസുകളിൽ ഏത് പ്രദേശത്താണ്? {OFFICE_AREA_SPOKEN}."
    if st == "FINAL_CONFIRMATION" or pq == "confirm_final":
        opts = [
            "കൊച്ചു ചോദ്യം മാത്രം: ഈ വിവരങ്ങൾ ശരിയാണോ? ടെസ്റ്റ് ടിക്കറ്റായി രജിസ്റ്റർ ചെയ്യാൻ അതെ എന്നു പറയൂ.",
            "രജിസ്റ്റർ ചെയ്യണോ? ഔദ്യോഗിക ടിക്കറ്റല്ല, ടെസ്റ്റ് ടിക്കറ്റ് മാത്രം — അതെങ്കിൽ അതെ പറയൂ.",
            "നമ്മുടെ ടെസ്റ്റ് രേഖയിൽ പരാതി ഉണ്ടാക്കട്ടെ എന്നാണ് ചോദിക്കുന്നത് — ശരിയാണെങ്കിൽ ശരി എന്ന് പറയൂ.",
        ]
        return pick_fresh(opts, recent)
    if st == "DOCUMENT_GUIDANCE" or pq == "guidance_after":
        opts = [
            "ഈ സേവനത്തിന്റെ വിവരം ഞാൻ പറഞ്ഞു — രേഖകളോ ഫീസോ കൂടി അറിയണോ?",
            "രേഖകൾ വേണോ, ഫീസ് എത്രയാണ്, ഓൺലൈനായി അപേക്ഷിക്കാമോ — ഇതിൽ ഏതാ ചോദിക്കാനുള്ളത്?",
            "കുറിപ്പ് വേണമെങ്കിൽ ഗൈഡൻസ് കുറിപ്പ് സേവ് ചെയ്യൂ എന്ന് പറയൂ, അല്ലെങ്കിൽ എന്തേലും ചോദ്യം ചോദിക്കൂ.",
        ]
        return pick_fresh(opts, recent)
    if pq == "hazard_risk_check":
        opts = [
            "സുരക്ഷാ ചോദ്യം മാത്രം — ആരെങ്കിലും പരിക്കേറ്റിട്ടുണ്ടോ, അതോ വയർ അകലെയല്ലേ? പരിക്കില്ലെങ്കിൽ 'ആരും പരിക്കില്ല' എന്നു പറയൂ.",
            "അവിടെ ഏതെങ്കിലും പരിക്കുണ്ടോ? പരിക്കില്ലെങ്കിൽ പറയൂ.",
        ]
        return pick_fresh(opts, recent)
    opts = [
        "നിങ്ങളുടെ പ്രശ്നം എന്താണെന്ന് വീണ്ടും ഒന്നു പറയൂ — കറന്റില്ലാത്തതാണോ, മീറ്റർ പ്രശ്നമാണോ, ഫീസ് അല്ലെങ്കിൽ പോൾ പ്രശ്നമാണോ?",
        "ശരി, മീണ്ടും പറയാം — ഫോൺ ചെയ്യുന്നത് ഏത് പ്രശ്നത്തിനാണ്?",
    ]
    return pick_fresh(opts, recent)


def short_explanation_for_pending(session: dict, recent: list[str] | None = None) -> str:
    """What to say when caller says 'മനസ്സിലായില്ല' / 'എന്താ പറയുന്നേ' — explain simply + example."""
    recent = recent or []
    st = session.get("state") or ""
    pq = session.get("pending_question") or ""
    if st == "CONSUMER_ID_COLLECTION" or pq == "consumer_number":
        opts = [
            "നമുക്ക് അടുക്കള ഫോൺ പോലെ സംസാരിക്കാം — ഞാൻ ചോദിക്കുന്നത് ബില്ലിന്റെ മുകളിലെ പതിനമ്പത്തിമൂന്ന് അക്ക കൺസ്യൂമർ നമ്പറാണ്.",
            "ബിൽ ഉണ്ടെങ്കിൽ അതിന്റെ മുകളിൽ ഉള്ള പതിനമ്പത്തിമൂന്ന് അക്കത്തിന്റെ നമ്പർ പറയൂ — ഞാൻ ഓരോ അക്കവും വിലക്കിയടുക്കും.",
            "കണക്ഷന്റെ ബില്ലിൽ രേഖപ്പെടുത്തിയ പതിനമ്പത്തിമൂന്ന് അക്കത്തിന്റെ കൺസ്യൂമർ നമ്പർ മാത്രം വേണം. ടെസ്റ്റിനായി ടെസ്റ്റ് ബെഞ്ചിൽ നൽകിയിരിക്കുന്ന നമ്പറും ഉപയോഗിക്കാം.",
        ]
        return pick_fresh(opts, recent)
    if st == "CONSUMER_VERIFICATION":
        if pq == "confirm_connection":
            opts = [
                "ഞാൻ ഒരു പേര് പറഞ്ഞു — അത് നിങ്ങളുടെ കണക്ഷന്റെ പേരാണോ എന്നാണ് ചോദിച്ചത്. അതെങ്കിൽ 'അതെ' എന്നു പറയൂ.",
                "പറഞ്ഞ പേര് നിങ്ങൾ പറഞ്ഞ കണക്ഷന്റേതാണോ എന്ന് മാത്രം സ്ഥിരീകരിക്കൂ. ശരിയാണെങ്കിൽ അതെ എന്ന് പറയൂ.",
                "കണക്ഷൻ ഓണർ താങ്കളാണോ എന്ന് അറിയണം — ആ പേര് ശരിയാണെങ്കിൽ 'അതെ' എന്ന് പറയൂ.",
            ]
            return pick_fresh(opts, recent)
        opts = [
            "സുരക്ഷയ്ക്കായി പേര് കൂടി വേണം — കൺസ്യൂമർ നമ്പർ മാത്രം മതിയാകില്ല. ഉടമയുടെ പേര് അല്ലെങ്കിൽ പ്രദേശത്തിന്റെ പേര് പറഞ്ഞാൽ മതി.",
            "ബിൽ നമ്പർ കിട്ടി. അടുത്തത് ബില്ലിലെ പേരോ അടുത്ത പ്രദേശത്തിന്റെ പേരോ മാത്രം പറയൂ — നമ്പർ മാത്രം മതിയാകില്ലെന്നതാണ് സുരക്ഷാ നിയമം.",
            "ആ നമ്പർ ആരുടേതാണെന്ന് ഞാൻ നേരത്തെ പറയില്ല; താങ്കൾ അറിയുന്ന ഉടമയുടെ പേര് അല്ലെങ്കിൽ അടുത്ത സ്ഥലത്തിന്റെ പേര് ആദ്യം പറയൂ.",
        ]
        return pick_fresh(opts, recent)
    if pq == "guidance_after" or st == "DOCUMENT_GUIDANCE":
        opts = [
            "ഇത് ഔദ്യോഗിക പരാതി ടിക്കറ്റല്ല — എവിടെ പോകണം, എന്തൊക്കെ കൊണ്ടുപോകണം എന്ന് പറഞ്ഞു തരുന്ന ഘട്ടമാണ്. രേഖകൾ അല്ലെങ്കിൽ ഫീസ് ചോദിക്കൂ.",
            "സേവനം എങ്ങനെ ലഭിക്കും എന്ന് പറയാനുള്ള ഘട്ടമാണിത് — ഫീസ് എത്ര, ഏത് രേഖ വേണം, എവിടെ പോകണം എന്നതിൽ ഏതെങ്കിലും ചോദിക്കൂ.",
            "നിങ്ങൾ അധികൃതരോട് ചോദിക്കുന്നത് പോലെ ചോദിക്കൂ — ഉദാഹരണത്തിന് 'ഫീസ് എത്ര' അല്ലെങ്കിൽ 'രേഖകൾ ഏതൊക്കെ'.",
        ]
        return pick_fresh(opts, recent)
    if pq == "confirm_public_office":
        opts = [
            f"ഞാൻ ചോദിക്കുന്നത് അടുത്ത ഓഫീസ് പ്രദേശം ആണ് — {OFFICE_AREA_SPOKEN}. ഇവയിൽ ഏതെങ്കിലും പേര് പറയൂ.",
            "സ്ഥലം ഏത് ഓഫീസിലേക്കാണ് വരുന്നതെന്ന് ഞാൻ തിരിച്ചറിഞ്ഞില്ല. ധർമ്മാടം, അഞ്ചരക്കണ്ടി, ക്ലിപ്രൊംപാഡം അല്ലെങ്കിൽ പേരാവൂർ — ഏതെങ്കിലും പേര് പറയൂ.",
            "ടെസ്റ്റ് റെക്കോർഡിൽ ഓഫീസ് ചേർക്കാനാണ് ഞാൻ ചോദിക്കുന്നത് — അഞ്ചരക്കണ്ടി അല്ലെങ്കിൽ ധർമ്മാടം എന്ന് പറഞ്ഞാൽ മതി.",
            "പ്രശ്നം ഉള്ള ഇടത്തിന്റെ പേര് ഒന്ന് പറയൂ, ഉദാഹരണത്തിന് പിന്നറായി അല്ലെങ്കിൽ തലശ്ശേരി വടക്ക്.",
        ]
        opts = [o.replace("ക്ലിപ്രൊംപാഡം", "തലശ്ശേരി തെക്ക്") for o in opts]
        return pick_fresh(opts, recent)
    if st == "FINAL_CONFIRMATION":
        opts = [
            "രജിസ്റ്റർ ചെയ്യട്ടെ എന്നാണ് ഞാൻ ചോദിക്കുന്നത് — നമ്മുടെ ടെസ്റ്റ് ഡെമോയിലാണ് രജിസ്റ്റർ ചെയ്യുക, ഔദ്യോഗിക ടിക്കറ്റല്ല.",
            "പറഞ്ഞ വിവരങ്ങൾ ശരിയാണോ എന്നാണ് ഞാൻ അറിയാൻ ആഗ്രഹിക്കുന്നത്. സേവേണ്ടെങ്കിൽ ടെസ്റ്റ് രജിസ്റ്റർ ചെയ്യാം — 'അതെ' എന്ന് പറയൂ.",
            "ഈ പരാതി ടെസ്റ്റ് ഡാറ്റാബേസിൽ ഉണ്ടാക്കട്ടെ എന്നാണ് ചോദിച്ചത്. ശരിയാണെങ്കിൽ ശരി അല്ലെങ്കിൽ അതെ എന്ന് പറയൂ.",
        ]
        return pick_fresh(opts, recent)
    if pq.startswith("slot:"):
        sk = pq[5:]
        q = VOICE_SLOT_Q.get(sk, "വിവരം പറയൂ.")
        ex = VOICE_SLOT_EXAMPLES.get(sk, "")
        o1 = f"ചെറുതാക്കി പറയാം — {q} {('ഉദാഹരണത്തിന്, ' + ex + '.') if ex else ''}"
        o2 = f"ഉദാഹരണത്തിന് '{ex}' എന്ന് പറയാം. ഞാൻ ചോദിക്കുന്നത് — {q}" if ex else f"നിങ്ങളുടെ അനുഭവം പറയൂ. {q}"
        o3 = f"ഞാൻ ഫോൺ ചെയ്ത കാര്യത്തിന്റെ ഒരു വിവരം മാത്രം ചോദിക്കുകയാണ് — {q}"
        return pick_fresh([o1, o2, o3], recent)
    opts = [
        "നിങ്ങൾ വിളിച്ചത് എന്തെന്ന പ്രശ്നത്തിനാണ് എന്ന് ഒന്ന് പറയൂ — ഉദാഹരണത്തിന് 'വീട്ടിൽ കറന്റില്ല' അല്ലെങ്കിൽ 'ബിൽ കൂടി വന്നു'.",
        "ഞാൻ കേൾക്കാൻ റെഡിയാണ് — നിങ്ങൾക്ക് കറന്റ് പ്രശ്നമാണോ, ബിൽ പ്രശ്നമാണോ, വേറെ എന്താണോ?",
        "കുറച്ച് വ്യക്തമായി പറയൂ — എന്താ പ്രശ്നം? ഉദാഹരണത്തിന് മീറ്റർ കേടായി അല്ലെങ്കിൽ തെരുവ് വിളക്ക് കത്തുന്നില്ല.",
    ]
    return pick_fresh(opts, recent)


_CONFUSED_STEMS = (
    "മനസ്സിലായില്ല", "മനസിലായില്ല", "മനസ്സിലാകുന്നില്ല", "മനസിലാകുന്നില്ല",
    "എന്താ പറയുന്ന", "എന്താണ് പറയുന്ന", "എന്തൊക്കെ പറയുന്ന",
    "എന്ത് പറയണ", "എന്ത് ചെയ്യണ", "നിങ്ങൾ എന്ത് പറഞ്ഞു",
    "എന്തായാലും പറയൂ", "എന്തായാലും പറ",
)

_CONFUSED_EXACT = (
    "മനസ്സിലായില്ല", "മനസിലായില്ല", "പിടിക്കുന്നില്ല", "പിടിയില്ല", "ധൈര്യമില്ല",
    "എന്ത് പറഞ്ഞു", "എന്തു പറഞ്ഞു", "എന്തേ", "എന്തെങ്കിലും", "തെളിയിക്കൂ",
)

_REPEAT_PHRASES = (
    "വീണ്ടും പറയൂ", "മീണ്ടും പറയൂ", "തിരികെ പറയൂ", "പിന്നെയൊക്കെ പറയൂ",
    "വീണ്ടും പറയുമോ", "മീണ്ടും പറയുമോ", "വീണ്ടും പറയാൻ കഴിയുമോ",
)

_GREETINGS_EXACT = (
    "നമസ്കാരം", "ഹലോ", "ഹേലോ", "ഹായ്", "ഹായ് മാഷേ", "ഹലോ കേൾക്കുന്നുണ്ടോ",
    "ഹലോ ആർക്കാണ്", "നമസ്കാരം കേൾക്കുന്നുണ്ടോ", "ഹേയ്", "ഹെയ്", "ഹാ ലോ",
    "ഹല്ലോ", "കേൾക്കുന്നുണ്ടോ", "ഹലോ കേൾക്കാറുണ്ടോ", "ഹലോ കേൾക്കുന്നുണ്ടോ",
    "നമസ്കാരം സാറേ", "നമസ്കാരം ഫോണിലാണോ", "ഹലോ", "ഹലോ!", "ഹലോ,",
)

_NO_BILL_NUMBER_PATTERNS = (
    "നമ്പർ ഇല്ല", "നമ്പർ അറിയില്ല", "നമ്പർ കിട്ടില്ല", "നമ്പർ മനസ്സിലില്ല",
    "നമ്പർ കൈയ്യിലില്ല", "നമ്പർ കയ്യിലില്ല", "നമ്പർ ഓർക്കുന്നില്ല", "ഓർമയിലില്ല",
    "ബിൽ കൈയ്യിലില്ല", "ബിൽ കയ്യിലില്ല", "ബില്ലില്ല", "ബിൽ ഹാത്തിൽ ഇല്ല",
    "ബിൽ വീട്ടിൽ", "ബിൽ കാണുന്നില്ല", "ബിൽ മറന്നു", "ബില്ലില്ല",
    "നമ്പർ മറന്നു", "കൺസ്യൂമർ നമ്പർ അറിയില്ല", "കൺസ്യൂമർ നമ്പർ ഇല്ല",
    "consumer number ഇല്ല", "don't know the number", "no bill", "bill is not here",
)


def is_repeat_request(text: str) -> bool:
    t = (text or "").strip().lower().strip("?!. ")
    if not t or len(t) > 60:
        return False
    if any(p in t for p in _REPEAT_PHRASES):
        return True
    if t in ("കേട്ടില്ല", "കേട്ടില്ലല്ലോ", "ശബ്ദം കേട്ടില്ല", "ശബ്ദം വന്നില്ല", "ഒന്നും കേട്ടില്ല", "ശബ്ദം കുറവാണ്"):
        return True
    return False


def is_confused_request(text: str) -> bool:
    t = (text or "").strip().lower().strip("?!. ")
    if not t or len(t) > 56:
        return False
    if t in {x.strip("?!. ") for x in _CONFUSED_EXACT}:
        return True
    return any(stem in t for stem in _CONFUSED_STEMS)


def is_no_consumer_number_available(text: str) -> bool:
    t = (text or "").strip().lower()
    return any(p in t for p in _NO_BILL_NUMBER_PATTERNS) and not re.search(r"\d{10,}", t)


def is_pure_greeting(text: str) -> bool:
    t = (text or "").strip().lower().strip("!?. ")
    return t in {x.strip("!?. ") for x in _GREETINGS_EXACT}


def no_cn_available_reply(recent: list[str]) -> str:
    opts = [
        "ബിൽ ഇപ്പോൾ കയ്യിലില്ലെങ്കിൽ കാര്യമില്ല — ഔദ്യോഗികമായി സഹായം വേണമെങ്കിൽ താങ്കൾക്ക് താങ്കൾ നേരിട്ട് 1912 അല്ലെങ്കിൽ 9496010101 എന്ന നമ്പറിൽ ഫോൺ ചെയ്യാം. ഈ ടെസ്റ്റ് ഡെമോയിൽ കൺസ്യൂമർ പരാതി ഉണ്ടാക്കാൻ പതിനമ്പത്തിമൂന്ന് അക്ക കൺസ്യൂമർ നമ്പർ നിർബന്ധമാണ്.",
        "പതിനമ്പത്തിമൂന്ന് അക്ക കൺസ്യൂമർ നമ്പർ ഇല്ലാതെ ഈ ടെസ്റ്റ് ഡെമോയിൽ ഉപഭോക്തൃ പരാതി ടിക്കറ്റ് ഉണ്ടാക്കാൻ കഴിയില്ല. ഔദ്യോഗികമായി അറിയാൻ 1912 ഹെൽപ്പ്‌ലൈനോ 9496010101 അല്ലെങ്കിൽ കെ എസ് ഇ ബി ഓഫീസോ ഉപയോഗിക്കൂ. അല്ലെങ്കിൽ മറ്റൊരു പ്രശ്നം പറയാമോ?",
        "ആ നമ്പർ ഇപ്പോൾ അറിയില്ലെങ്കിൽ പിന്നീട് ബിൽ കണ്ട് പറയാം. ഔദ്യോഗിക സഹായത്തിന് 1912 അല്ലെങ്കിൽ 9496010101 നമ്പറിൽ താങ്കൾക്ക് താങ്കൾ വിളിക്കാം — ഞാൻ ഫോൺ ട്രാൻസ്ഫർ ചെയ്യുന്നില്ല. ഇപ്പോൾ മറ്റെന്തെങ്കിലും സഹായം വേണോ?",
    ]
    return pick_fresh(opts, recent)


def build_spoken_reply_ml(
    conn,
    session: dict,
    reply_ml: str,
    *,
    guidance: dict | None = None,
    consumer_info: dict | None = None,
    complaint: dict | None = None,
    guidance_record: dict | None = None,
    escalation: dict | None = None,
    ui_card: dict | None = None,
    cat: dict | None = None,
    sub: dict | None = None,
) -> str:
    """Produce the short, natural Malayalam line a phone agent would actually SAY aloud."""
    st = session.get("state") or ""
    pq = session.get("pending_question") or ""
    card_type = (ui_card or {}).get("type") or ""
    recent = _recent_bot_texts(conn, session.get("id") or 0)
    sub_en = (sub or {}).get("display_name_en") or ""
    cat_ml = (cat or {}).get("display_name_ml") or ""
    cat_ord = int(cat["ordinal"]) if (cat and cat.get("ordinal")) else None
    slots = session.get("slots") or {}

    # 1. Emergency — always crisp safety + official numbers:
    if card_type == "emergency" or (st == "HUMAN_ESCALATION" and (session.get("emergency_flag") or (escalation and not (ui_card or {}).get("numbers")))):
        opts = [
            "ഉടൻ സുരക്ഷയ്ക്കായി അകലം പാലിക്കൂ! വയറിലോ പോളിലോ കൈ വെക്കരുത് — കുറഞ്ഞത് 8 മീറ്റർ അകലെ നിൽക്കൂ. "
            "അപകടത്തിന് 9496010101 അല്ലെങ്കിൽ 112 എന്ന നമ്പറിൽ ഉടൻ വിളിക്കൂ. വൈദ്യുതി ഹെൽപ്പ്‌ലൈൻ 1912 എടുത്താലും സഹായം ലഭിക്കും. ഈ ടെസ്റ്റ് പ്രോഗ്രാം താനായി കോൾ ചെയ്യുന്നില്ല.",
            "അപകടത്തിൽ ഒരാൾക്കോ ഘടനയ്ക്കോ പരിക്ക് ഉണ്ടാകാൻ സാധ്യത — അകലെ നിൽക്കൂ, കുറഞ്ഞത് 8 മീറ്റർ അകലെ! കൈ വെക്കരുത്. "
            "ഉടൻ 9496010101 അല്ലെങ്കിൽ ഫയർ റെസ്ക്യൂക്കായി 112 വിളിക്കൂ, വൈദ്യുതി ഹെൽപ്പ്‌ലൈൻ 1912 കൂടിയുണ്ട്.",
        ]
        # Emergency guidance should be stable & clear, never too varied — keep one crisp version for safety clarity:
        return opts[0]

    # Human-support helplines card:
    if st == "HUMAN_ESCALATION" and card_type == "human_support":
        return (
            "ജീവനക്കാരുമായി മലയാളത്തിൽ സംസാരിക്കാൻ കേരളത്തിനുള്ളിൽ 1912 വിളിക്കൂ — സന്ദേശം കഴിഞ്ഞ് പത്തൊൻപത് അതായത് 19 ഡയൽ ചെയ്യൂ. "
            "കേരളത്തിന് പുറത്തുനിന്നാണെങ്കിൽ 0471 2555544 എന്ന നമ്പർ പരിശോധിക്കാം, ഐ വി ആർയ്ക്കും വാട്ട്‌സാപ്പിനും 9496001912 എന്ന നമ്പർ ഉണ്ട്. "
            "ഞാൻ ഫോൺ കോൾ ട്രാൻസ്ഫർ ചെയ്യുന്നില്ല, ഔദ്യോഗിക നമ്പറിലേക്ക് താങ്കൾ നേരിട്ട് വിളിക്കണം."
        )

    # Guidance record saved:
    if guidance_record or card_type == "guidance_saved":
        ref = (guidance_record or ui_card or {}).get("reference_number", "")
        ref_spoken = speak_ref_ml(ref) if ref else ""
        opts = [
            f"ഗൈഡൻസ് കുറിപ്പ് നമ്മുടെ ടെസ്റ്റ് രേഖയിൽ സേവ് ചെയ്തു. കുറിപ്പിന്റെ റഫറൻസ് നമ്പർ {ref_spoken}. "
            "ഇത് ഔദ്യോഗിക പരാതിയോ സമർപ്പിച്ച അപേക്ഷയോ അല്ല — ഗൈഡൻസ് കുറിപ്പ് മാത്രമാണ്. മറ്റെന്തെങ്കിലും സഹായം വേണമോ?",
            f"ശരി, ഗൈഡൻസ് കുറിപ്പ് സേവ് ചെയ്തിട്ടുണ്ട് — നമ്പർ {ref_spoken}. ഇത് ടെസ്റ്റ് റഫറൻസ് മാത്രമാണ്, ഔദ്യോഗിക ഫോം സമർപ്പിച്ചിട്ടില്ല.",
        ]
        return pick_fresh(opts, recent)

    # Guidance finished without saving:
    if card_type == "conversation_completed_guidance":
        return (
            "ശരി, കുറിപ്പ് സേവ് ചെയ്തിട്ടില്ല, പരാതിയും ഉണ്ടാക്കിയിട്ടില്ല. ഔദ്യോഗികമായി സമർപ്പിക്കാൻ ഔദ്യോഗിക KSEB വെബ്സൈറ്റ് അല്ലെങ്കിൽ സെക്ഷൻ ഓഫീസ് ഉപയോഗിക്കൂ — 1912 ലേക്കും വിളിക്കാം. "
            "മറ്റെന്തെങ്കിലും പ്രശ്നം ഉണ്ടെങ്കിൽ പറയൂ."
        )

    # Complaint registered:
    if complaint or card_type == "complaint_success":
        ref = (complaint or ui_card or {}).get("reference_number", "")
        ref_spoken = speak_ref_ml(ref) if ref else ""
        opts = [
            f"നമ്മുടെ ടെസ്റ്റ് ഡെമോയിൽ പരാതി രജിസ്റ്റർ ചെയ്തിട്ടുണ്ട്. റഫറൻസ് നമ്പർ {ref_spoken}. "
            "ഇത് ഔദ്യോഗിക KSEB ടിക്കറ്റല്ല, ഈ ടെസ്റ്റ് പ്രോഗ്രാമിന്റെ റെക്കോർഡ് മാത്രമാണ്. മറ്റെന്തെങ്കിലും പ്രശ്നം പറയാമോ?",
            f"ശരി, ടെസ്റ്റ് ടിക്കറ്റ് റെഡിയായി! നമ്പർ {ref_spoken} — ഔദ്യോഗിക KSEB ടിക്കറ്റല്ല, ഇത് നമ്മുടെ ഡെമോ സംവിധാനത്തിലേതാണ്.",
        ]
        return pick_fresh(opts, recent)

    # Duplicate prevented:
    if card_type == "duplicate_prevented" or (complaint is None and "ഇതിനകം" in reply_ml and "ടിക്കറ്റ്" in reply_ml and st == "REGISTRATION_SUCCESS"):
        return (
            "ഈ പ്രശ്നത്തിനു ഈ അടുത്തായി പരാതി ടിക്കറ്റ് ഇതിനകം ഉണ്ട്, അതിനാൽ ഡ്യൂപ്ലിക്കേറ്റായി വീണ്ടും ടിക്കറ്റ് ഉണ്ടാക്കിയില്ല. "
            "നിലവിലുള്ള ടിക്കറ്റിന്റെ സ്ഥിതി ട്രാക്ക് ചെയ്ത് കാണാം. മറ്റെന്തെങ്കിലും സഹായം വേണമോ?"
        )

    # Guidance (DOCUMENT_GUIDANCE or guidance_answer_kind card):
    if (st == "DOCUMENT_GUIDANCE" and guidance is not None) or ((ui_card or {}).get("guidance_answer_kind")):
        b = guidance or ((ui_card or {}).get("bundle")) or {}
        kind = (ui_card or {}).get("guidance_answer_kind") or ("overview" if card_type == "guidance" else "")
        if not kind:
            return clean_for_spoken_line(reply_ml, 360)
        return spoken_guidance_ml(
            b, sub_en=sub_en or (b.get("subcategory_official_name") or ""),
            cat_ml=cat_ml, ordinal=cat_ord, answer_kind=kind, recent=recent,
        )

    # Consumer number collection:
    if st == "CONSUMER_ID_COLLECTION" or (pq == "consumer_number" and st != "GREETING"):
        opts = [
            "ഈ പരാതി രജിസ്റ്റർ ചെയ്യാൻ ബില്ലിലുള്ള പതിനമ്പത്തിമൂന്ന് അക്ക കൺസ്യൂമർ നമ്പർ വേണ്ടതാണ്. പറയാമോ?",
            "ബില്ലിന്റെ മുകളിലുള്ള പതിനമ്പത്തിമൂന്ന് അക്ക കൺസ്യൂമർ നമ്പർ ഒന്ന് പറയൂ — ഓരോ അക്കമായി പതിയെ പറഞ്ഞാലും മതി.",
            "ശരി, ഉപഭോക്തൃ പരിശോധനയ്ക്കായി പതിനമ്പത്തിമൂന്ന് അക്ക കൺസ്യൂമർ നമ്പർ ഒന്നു പറയൂ.",
        ]
        if reply_ml and "13" in reply_ml and ("തെറ്റ്" in reply_ml or "അക്ക" in reply_ml and "വേണ്ട" in reply_ml or "ലഭ്യമല്ല" in reply_ml):
            # Keep validation feedback without robotic words:
            if "ലഭ്യമല്ല" in reply_ml or "ഇല്ലാത്ത" in reply_ml:
                return pick_fresh([
                    "ആ കൺസ്യൂമർ നമ്പർ ഞങ്ങൾക്ക് ഈ ടെസ്റ്റ് റെക്കോർഡുകളിൽ കണ്ടില്ല. മറ്റൊരു നമ്പർ പറയൂ, അല്ലെങ്കിൽ ഡെമോ ഫിക്സ്ചറുകളിലെ നമ്പറുകളെക്കുറിച്ച് ചോദിക്കൂ.",
                    "നമ്പർ പതിനമ്പത്തിമൂന്ന് അക്കത്തിന്റെയായിരുന്നാലും ഞങ്ങളുടെ ടെസ്റ്റ് കൺസ്യൂമർ പട്ടികയിൽ ഇല്ല. മറ്റൊന്ന് പറയാമോ?",
                ], recent)
            return pick_fresh([
                "ആ നമ്പർ പതിനമ്പത്തിമൂന്ന് അക്കത്തിന്റെ നമ്പറായി വ്യക്തമാക്കാൻ കഴിയുന്നില്ല — ഓരോ അക്കമായി പതിയെ ഒന്നുകൂടി പറയൂ.",
                "തെറ്റിപ്പോയതുപോലെ — പതിനമ്പത്തിമൂന്ന് അക്കമുള്ള കൺസ്യൂമർ നമ്പർ വീണ്ടും ഒന്നു പറയൂ.",
            ], recent)
        return pick_fresh(opts, recent)

    # Consumer verification — PRIVACY LOCK: use consumer_info ONLY (which build_result only sets after identity match):
    if st == "CONSUMER_VERIFICATION":
        if pq == "identity_match" and not consumer_info:
            opts = [
                "ആ പേര് ഈ കൺസ്യൂമർ നമ്പറിന്റെ ടെസ്റ്റ് റെക്കോർഡുമായി ചേരുന്നില്ല. കണക്ഷൻ എടുത്തിരിക്കുന്ന ഉടമയുടെ ശരിയായ പേര് ഒന്നുകൂടി പറയൂ.",
                "പേരിൽ ഒരു പൊരുത്തമില്ലാതെ പോയി — ഈ കണക്ഷനെടുത്ത ആളുടെ പൂർണ്ണ പേരോ പ്രദേശത്തിന്റെ പേരോ പറയൂ.",
            ]
            return pick_fresh(opts, recent)
        if pq == "confirm_connection" and consumer_info:
            nm = consumer_info.get("name_ml") or consumer_info.get("name") or ""
            opts = [
                f"കണക്ഷനുമായി ബന്ധപ്പെട്ട പേര് {nm} എന്നാണ് കാണുന്നത്. ഈ കണക്ഷന്റെ കാര്യമാണ് താങ്കൾ പറയുന്നത്? അതെങ്കിൽ അതെ എന്നു പറയൂ.",
                f"{nm} എന്ന കണക്ഷൻ ഉടമയുടെ പേരാണ് റെക്കോർഡിൽ ഉള്ളത്. ഈ കണക്ഷനിലാണ് പ്രശ്നമെന്ന് ഉറപ്പാണോ?",
            ]
            return pick_fresh(opts, recent)
        if reply_ml and ("മാച്ച് ആയില്ല" in reply_ml or "പൊരുത്തപ്പെടുന്നില്ല" in reply_ml or "ശരിയല്ല" in reply_ml):
            opts = [
                "ഞാൻ അറിയാത്ത പേരോ വിവരമോ ആയി പോയതുപോലെ — ഉടമയുടെ പൂർണ്ണ പേര് പറയൂ, അല്ലെങ്കിൽ പ്രദേശത്തിന്റെ പേര് പറയൂ.",
                "ആ വിവരം റെക്കോർഡുമായി ചേരുന്നില്ല. ഉടമയുടെ പേര് ശരിക്കും പറഞ്ഞാൽ ഞാൻ പരിശോധിക്കാം.",
            ]
            return pick_fresh(opts, recent)
        opts = [
            "നമ്പർ ഞാൻ എടുത്തിട്ടുണ്ട്. ഇപ്പോൾ സുരക്ഷയ്ക്കായി ഒരു പരിശോധന — ഈ കണക്ഷന്റെ ഉടമയുടെ പേര് പറയൂ.",
            "നമ്പർ കിട്ടി. പേര് കൂടി പറയണം — കണക്ഷൻ എടുത്തിരിക്കുന്ന ഉടമയുടെ പേരോ അല്ലെങ്കിൽ ആ പ്രദേശത്തിന്റെ പേരോ പറയൂ.",
        ]
        return pick_fresh(opts, recent)

    # Hazard non-immediate safety check:
    if pq == "hazard_risk_check":
        opts = [
            "ആദ്യം സുരക്ഷയാണ് — അവിടെ ആരെങ്കിലും പരിക്കേറ്റിട്ടുണ്ടോ, അതോ ആളൊരു അകപ്പെട്ടിട്ടുണ്ടോ? പരിക്കൊന്നുമില്ലെങ്കിൽ 'ആരും പരിക്കില്ല' എന്ന് പറയൂ.",
            "സുരക്ഷയ്ക്കായി ഒരു ചോദ്യം — അവിടെ പരിക്കോ അപകടമോ ഉണ്ടോ? യാതൊരു പരിക്കുമില്ലെങ്കിൽ പറയൂ.",
        ]
        return pick_fresh(opts, recent)

    # Final confirmation:
    if st == "FINAL_CONFIRMATION" or pq == "confirm_final":
        loc = re.sub(r"\([^)]*\)", "", str(slots.get("location") or "")).strip(" .,:")
        loc_bit = f" സ്ഥലം നിങ്ങൾ പറഞ്ഞത് {loc[:50]} എന്നാണ്." if loc and len(loc) < 55 else ""
        opts = [
            f"ഒരിക്കൽ കൂടി പറയാം.{loc_bit} ഞാൻ ഇത് നമ്മുടെ ടെസ്റ്റ് ഡെമോ റെക്കോർഡിൽ രജിസ്റ്റർ ചെയ്യും — ഔദ്യോഗിക KSEB ടിക്കറ്റല്ല. ഈ വിവരങ്ങളിൽ രജിസ്റ്റർ ചെയ്യണോ?",
            f"നിങ്ങൾ പറഞ്ഞ കാര്യം ഞാൻ റെഡി ചെയ്തിട്ടുണ്ട്.{loc_bit} ടെസ്റ്റ് ടിക്കറ്റായി ഉണ്ടാക്കട്ടേ? ഔദ്യോഗിക ടിക്കറ്റല്ല — ശരിയാണെങ്കിൽ 'അതെ' എന്നു പറയൂ.",
        ]
        return pick_fresh(opts, recent)

    if pq == "edit_info":
        opts = [
            "ശരി, ഞാൻ ഇതുവരെ രജിസ്റ്റർ ചെയ്തിട്ടില്ല. ഏത് വിവരം മാറ്റണം — സ്ഥലം അല്ലെങ്കിൽ പ്രശ്നത്തിന്റെ വിശദാംശം പറയൂ.",
            "മാറ്റണം എന്നത് വരും — നിങ്ങൾ ഏത് വിവരമാണ് മാറ്റേണ്ടത് എന്ന് പറയൂ, ഞാൻ അത് മാറ്റിയിട്ട് വീണ്ടും റെഡി ചെയ്യാം.",
        ]
        return pick_fresh(opts, recent)

    # Category & subtype prompts spoken for a phone call (never read 19 items!):
    if card_type in ("choose_category", "category_browser") or pq == "choose_category":
        opts = [
            "പ്രശ്നം ഏത് തരത്തേതാണ്? കറന്റില്ലാത്ത പ്രശ്നമോ, മീറ്റർ പ്രശ്നമോ, ബിൽ കാര്യമോ, അതോ പോൾ തെരുവ് വിളക്ക് പോലെയുള്ള പൊതു പ്രശ്നമോ — സ്വന്തം വാക്കുകളിൽ പറയൂ.",
            "നിങ്ങളുടെ പ്രശ്നം സ്വാഭാവികമായി പറയൂ — ഉദാഹരണത്തിന് 'വീട്ടിൽ കറന്റില്ല', 'മീറ്റർ കത്തിപ്പോയി', അല്ലെങ്കിൽ 'തെരുവ് വിളക്ക് കത്തുന്നില്ല' എന്ന് പറഞ്ഞാൽ മതി.",
        ]
        return pick_fresh(opts, recent)

    if card_type == "choose_subcategory" or pq == "choose_subcategory":
        subs = (ui_card or {}).get("subcategories") or []
        if not subs and session.get("category_id"):
            try:
                subs = [
                    dict(r) for r in conn.execute(
                        "SELECT display_name_en, name_ml, is_placeholder FROM complaint_subcategories WHERE category_id=? ORDER BY id LIMIT 10",
                        (int(session["category_id"]),),
                    ).fetchall()
                ]
            except Exception:
                subs = []
        ex_list: list[str] = []
        for s in subs:
            if s.get("is_placeholder"):
                continue
            nml = str(s.get("name_ml") or "")
            has_ml = bool(re.search(r"[\u0D00-\u0D7F]", nml))
            if has_ml:
                clean_ml = re.sub(r"\([^)]*\)", "", nml).split("/")[0].split(" /")[0].strip(" ,-/")
                if len(clean_ml) > 42:
                    clean_ml = clean_ml[:42].rsplit(" ", 1)[0]
                label = clean_ml
            else:
                label = guidance_topic_ml(str(s.get("display_name_en") or ""), cat_ml, cat_ord)
            if label and label not in ex_list:
                ex_list.append(label)
            if len(ex_list) >= 3:
                break
        ex_txt = ", അല്ലെങ്കിൽ ".join(ex_list) if ex_list else (cat_ml.split("(")[0].strip() if cat_ml else "പ്രശ്നത്തിന്റെ പ്രധാന സവിശേഷത")
        opts = [
            f"പ്രശ്നം എങ്ങനെയാണ്? ഉദാഹരണത്തിന് {ex_txt} — ഇതിൽ ഏതോ ആയിട്ടോ നിങ്ങൾ പറയുന്നത് ആയിട്ടോ പറയൂ.",
            f"കൂടുതൽ കൃത്യമായി പറയൂ — ഇത് {ex_txt} എന്നതിൽ ഏതോ പോലെയാണോ?",
            f"{ex_txt} — നിങ്ങളുടെ അടുത്തായി ഉള്ളത് ഏത് പോലെയാണ് പ്രശ്നം?",
        ]
        return pick_fresh(opts, recent)

    # Slot questions — vary naturally and acknowledge connection-verified bridge without long tags:
    if pq.startswith("slot:"):
        sk = pq[5:]
        base = VOICE_SLOT_Q.get(sk, "ആ വിവരം പറയൂ?")
        alt = VOICE_SLOT_Q_ALT.get(sk, base)
        chosen = pick_fresh([base, alt], recent)
        if "കണക്ഷൻ വിവരം സ്ഥിരീകരിച്ചു" in (reply_ml or "") or "കണക്ഷൻ പരിശോധന തീരെന്തി" in (reply_ml or ""):
            return "ശരി, കണക്ഷൻ പരിശോധന തീരെന്തി! " + chosen
        return chosen

    # Office choice (public Group B when demo keywords didn't uniquely match an office):
    if pq == "confirm_public_office" or card_type == "office_choice":
        opts = [
            f"സ്ഥലത്തിന്റെ പേര് ഞാൻ കൃത്യമായി മാച്ച് ചെയ്യാൻ പറ്റിയില്ല. ഇവിടെ ടെസ്റ്റ് ചെയ്യാൻ ഉള്ള ഡെമോ ഓഫീസുകളാണ് — {OFFICE_AREA_SPOKEN}. ഇവയിൽ ഏതോ പ്രദേശത്തിന്റെ പേര് പറയൂ.",
            f"ഡെമോ ഓഫീസ് തിരഞ്ഞെടുക്കാം — {OFFICE_AREA_SPOKEN}, ഇതിൽ ഏതാണ് അവിടേക്ക് ഏറ്റവും അടുത്ത പ്രദേശം?",
        ]
        return pick_fresh(opts, recent)

    # Plain conversational message that is already short and clean -> keep it cleaned:
    if reply_ml and len(reply_ml) <= 360:
        return clean_for_spoken_line(reply_ml, 360)

    # Long fallback -> speak just the core sentences cleanly (never a 2-minute monologue):
    clean = clean_for_spoken_line(reply_ml, 300)
    return clean or "നിങ്ങളുടെ പ്രശ്നം ഒന്ന് പറയൂ, ഞാൻ കേൾക്കാൻ തയ്യാറാണ്."


def general_loop_breaker(session: dict, prev_bot: list[str]) -> str:
    """Last-resort fresh line when a state handler would otherwise emit an identical repeat."""
    st = session.get("state") or ""
    pq = session.get("pending_question") or ""
    prompt = short_prompt_for_pending(session, None, prev_bot)
    openers = [
        "ക്ഷമിക്കണം, മനസ്സിലാക്കാൻ ബുദ്ധിമുട്ടുണ്ടായതുപോലെ. ",
        "ശരി, വേറെ രീതിയിൽ ചോദിക്കാം. ",
        "ഒന്ന് മിണ്ടിയാൽ കേൾക്കാം — ",
        "വ്യക്തമാക്കാം, ഞാൻ ചുരുക്കി പറയാം. ",
    ]
    opener = openers[len(prev_bot) % len(openers)]
    cand = (opener + prompt).strip()
    if _norm(cand) not in {_norm(x) for x in prev_bot[:2]}:
        return cand
    if st == "DOCUMENT_GUIDANCE":
        return "ഈ സേവനത്തിന് ഔദ്യോഗികമായി ഫീസ് അല്ലെങ്കിൽ റഫറൻസുകൾ വേണം എന്നാൽ ഔദ്യോഗിക ഓഫീസിൽ ചോദിക്കൂ — അല്ലെങ്കിൽ ഞാൻ രേഖകൾ വീണ്ടും പറയട്ടേ?"
    if st in ("GREETING", "ISSUE_IDENTIFICATION") or pq == "choose_category":
        opts = [
            "നിങ്ങളുടെ പ്രശ്നത്തിന്റെ പേര് ഞാൻ വ്യക്തമായി കണ്ടില്ല. ഒന്ന് ചുരുക്കി പറയൂ — കറന്റില്ലാത്ത പ്രശ്നമോ, മീറ്റർ കേടോ, പോൾ അല്ലെങ്കിൽ തെരുവ് വിളക്ക് പ്രശ്നമോ, ഫീസ് ബിൽ പ്രശ്നമോ?",
            "ഫോൺ ചെയ്യുന്ന കാര്യം സാധാരണ പറയൂ — ഉദാഹരണത്തിന് 'കറന്റില്ല', 'തെരുവ് വിളക്ക് കത്തുന്നില്ല', അല്ലെങ്കിൽ 'ബിൽ കൂടി വന്നു' എന്നു പറഞ്ഞാൽ മതി.",
        ]
        return pick_fresh(opts, prev_bot)
    return prompt
