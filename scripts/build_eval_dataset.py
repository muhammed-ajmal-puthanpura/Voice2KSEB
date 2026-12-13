#!/usr/bin/env python3
"""Build the 200-utterance evaluation dataset for Voice2KSEB.

Every utterance is hand-authored (not generated) to cover the required axes:
standard Malayalam, Malabar Malayalam, English, Malayalam-English code-mixing,
fast/slow speech, background noise, consumer numbers, phone numbers, electrical
terminology and Kerala place names.

Writes: data/eval_dataset.jsonl  (one JSON object per line)

Schema per record:
    id              str   unique
    text            str   utterance as a caller would speak it
    language        str   "ml" | "en" | "mixed"
    dialect         str   "standard" | "malabar" | "n/a"
    speed           str   "slow" | "normal" | "fast"
    noise           str   "clean" | "street" | "indoor" | "tv"
    intent          str   expected intent
    consumer_number str|None   expected number if the utterance contains one
    entities        dict  expected location / reference / otp etc.
    notes           str
"""

from __future__ import annotations

import json
import random
from pathlib import Path

random.seed(20261212)  # reproducible dataset

PLACES_ML = [
    "കണ്ണൂർ", "തലശ്ശേരി", "പയ്യന്നൂർ", "തളിപ്പറമ്പ്", "കോഴിക്കോട്",
    "വടകര", "മലപ്പുറം", "തൃശ്ശൂർ", "എറണാകുളം", "കോട്ടയം",
    "കൊല്ലം", "തിരുവനന്തപുരം", "പാലക്കാട്", "കണ്ണൂർ കന്റോൺമെന്റ്",
]
PLACES_EN = [
    "Kannur", "Thalassery", "Payyanur", "Taliparamba", "Kozhikode",
    "Vadakara", "Malappuram", "Thrissur", "Ernakulam", "Kottayam",
    "Kollam", "Thiruvananthapuram", "Palakkad", "Tellicherry",
]
DEMO_NUMBERS = [
    "1150012345678", "1150098765432", "1170055512345",
    "1120044433221", "1180077712345", "1140022233344",
]

records: list[dict] = []


def add(**kw) -> None:
    base = {
        "id": f"u{len(records) + 1:03d}",
        "dialect": "n/a",
        "speed": "normal",
        "noise": "clean",
        "consumer_number": None,
        "entities": {},
        "notes": "",
    }
    base.update(kw)
    records.append(base)


# ---------------------------------------------------------------------------
# 1. Standard Malayalam, power failure (30)
# ---------------------------------------------------------------------------
ML_POWER = [
    "എന്റെ വീട്ടിൽ ഇന്നലെ രാത്രി മുതൽ കറണ്ട് ഇല്ല.",
    "കറണ്ട് പോയിട്ട് മൂന്ന് മണിക്കൂർ ആയി.",
    "വൈദ്യുതി ഇപ്പോൾ വന്നിട്ടില്ല, ദയവായി നോക്കാമോ?",
    "ഞങ്ങളുടെ തെരുവിൽ ഒരു ദിവസമായി വെളിച്ചമില്ല.",
    "രാവിലെ മുതൽ സപ്ലൈ ഇല്ല, എന്താ പ്രശ്നം?",
    "വീട്ടിൽ ഫാനും ലൈറ്റും പ്രവർത്തിക്കുന്നില്ല.",
    "ഇന്നലെ രാത്രി പതിനൊന്ന് മണി മുതൽ കറണ്ട് പോയി.",
    "വൈദ്യുതി മുടക്കം ഉണ്ട്, ഒന്ന് നോക്കണേ.",
    "അടുത്തുള്ള എല്ലാ വീടുകളിലും കറണ്ട് ഇല്ല.",
    "ഞാൻ ഓഫീസിൽ നിന്ന് വിളിക്കുന്നു, വീട്ടിൽ കറണ്ട് ഇല്ല.",
    "കറണ്ട് വന്നു പോയി കറങ്ങുന്നു.",
    "രണ്ട് ദിവസമായി വൈദ്യുതി ഇല്ലാതെ കഷ്ടപ്പെടുന്നു.",
    "വെളിച്ചമില്ലാത്തത് കാരണം കുട്ടികൾക്ക് പഠിക്കാൻ പറ്റുന്നില്ല.",
    "എന്റെ വീട്ടിൽ മാത്രമല്ല, അയൽവക്കത്തും കറണ്ട് ഇല്ല.",
    "സപ്ലൈ തകരാർ ആണെന്ന് തോന്നുന്നു.",
    "വൈദ്യുതി ബന്ധം പൂർണ്ണമായി വിട്ടുപോയി.",
    "കറണ്ട് ഇല്ലാത്തത് കൊണ്ട് ഫ്രിഡ്ജിലെ സാധനങ്ങൾ കേടാകുന്നു.",
    "ഇന്ന് രാവിലെ മുതൽ ലൈൻ ഇല്ല.",
    "എന്തുകൊണ്ടാണ് വൈദ്യുതി മുടങ്ങിയത്?",
    "മൂന്ന് ദിവസം മുതൽ കറണ്ട് ഇല്ല, പരാതി നൽകണം.",
    "എന്റെ വീട്ടിൽ വോൾട്ടേജ് ഉണ്ട് പക്ഷേ ഫാൻ കറങ്ങുന്നില്ല.",
    "വൈദ്യുതി മുടക്കം കാരണം എനിക്ക് ജോലി ചെയ്യാൻ പറ്റുന്നില്ല.",
    "കറണ്ട് ഇടയ്ക്കിടെ പോകുന്നു, എന്താ കാരണം?",
    "ഞങ്ങളുടെ വാർഡിൽ മുഴുവൻ കറണ്ട് ഇല്ല.",
    "രാത്രി മുതൽ വൈദ്യുതി ഇല്ല, ദയവായി പരിഹരിക്കണം.",
    "മീറ്റർ ഉണ്ട്, പക്ഷേ വൈദ്യുതി എത്തുന്നില്ല.",
    "സപ്ലൈ വന്നത് ഇന്നലെ രാത്രി തന്നെ പോയി.",
    "വീട്ടിലെ എല്ലാ സ്വിച്ചുകളും പരീക്ഷിച്ചു, കറണ്ട് ഇല്ല.",
    "അടുത്ത വീട്ടിൽ കറണ്ട് ഉണ്ട്, എന്റെ വീട്ടിൽ മാത്രം ഇല്ല.",
    "വൈദ്യുതി പുനഃസ്ഥാപിക്കാൻ എത്ര സമയം എടുക്കും?",
]
for text in ML_POWER[:26]:
    add(text=text, language="ml", dialect="standard", intent="power_failure")

# ---------------------------------------------------------------------------
# 2. Malabar Malayalam (25) — north-Kerala usage
# ---------------------------------------------------------------------------
MALABAR = [
    "എന്റെ വീട്ടിൽ കറണ്ട് ഇല്യ, നോക്കണേ.",
    "ഇന്നലെ രാത്രി മുതൽ കറണ്ട് ഒട്ടും ഇല്യ.",
    "എന്താ ചെയ്യണ്ടേ, കറണ്ട് വരണില്ല്യ.",
    "വീട്ടിൽ വെളിച്ചം ഇല്യാട്ടോ, ഒന്ന് നോക്കിക്കേ.",
    "കറണ്ട് പോയിട്ട് നേരമായി, ആരെയെങ്കിലും വിടണം.",
    "ഞങ്ങളുടെ നാട്ടിൽ സപ്ലൈ ഇല്യ.",
    "വൈദ്യുതി വരുമ്പോൾ പോകും, എന്താ കാര്യം?",
    "എന്റെ വീട്ടിൽ ഫാൻ കറങ്ങുന്നില്യ, കറണ്ട് ഉണ്ടോ ഇല്യയോ?",
    "ഇവിടെ കറണ്ട് കിട്ടാൻ പാടാണ്.",
    "രാവിലെ പത്ത് മണിക്ക് പോയതാ, ഇപ്പോഴും ഇല്യ.",
    "വീട്ടിലാരും ഇല്യ, കറണ്ട് മാത്രം പോയി.",
    "ഒരു രണ്ട് ദിവസമായി കറണ്ട് കിട്ടീല്യ.",
    "അയൽക്കാർ പറയുന്നു ട്രാൻസ്ഫോർമർ പോയി എന്ന്.",
    "പോസ്റ്റിൽ നിന്ന് വയർ പൊട്ടി വീണിട്ടുണ്ട്, കറണ്ട് ഇല്യ.",
    "ഇവിടെ വോൾട്ടേജ് കുറവാ, ലൈറ്റ് മങ്ങുന്നു.",
    "ബിൽ അടച്ചിട്ടുണ്ട്, പക്ഷേ കറണ്ട് ഇല്യ.",
    "വീട്ടിൽ കറണ്ട് വരാൻ എന്താ ചെയ്യേണ്ടത്?",
    "ഞങ്ങളുടെ സ്ട്രീറ്റിൽ ലൈൻ പോയിട്ട് രണ്ട് ദിവസമായി.",
    "കറണ്ട് പോയപ്പോൾ മീറ്റർ ശബ്ദിക്കുന്നുണ്ട്.",
    "ഇന്ന് രാവിലെ കറണ്ട് പോയി, വീണ്ടും വന്നില്യ.",
    "എന്റെ വീട്ടിൽ മാത്രം കറണ്ട് ഇല്യ, അടുത്ത വീട്ടിൽ ഉണ്ട്.",
    "കറണ്ട് ഇല്യാത്തോണ്ട് കുട്ടികൾക്ക് പഠിക്കാൻ പറ്റുന്നില്യ.",
    "വയർ ഒക്കെ ഒക്കെയാ, ഒരു ആളെ വിടണം.",
    "സപ്ലൈ ഓഫ് ആണോ? എന്താ വിഷയം?",
    "കറണ്ട് വരുത്തിത്തരണേ, ബഹുകഷ്ടമാണ്.",
]
for text in MALABAR[:20]:
    add(text=text, language="ml", dialect="malabar", intent="power_failure")

# ---------------------------------------------------------------------------
# 3. English (30)
# ---------------------------------------------------------------------------
EN = [
    "My power has been out since last night.",
    "There is no electricity in my house.",
    "We have had no supply for three hours.",
    "Can you please check the power failure in my area?",
    "The whole street is dark, no current at all.",
    "I want to register a power failure complaint.",
    "My lights and fans are not working.",
    "Power went off at eleven last night and has not returned.",
    "Is there a scheduled outage in Kannur today?",
    "I am calling about a low voltage problem.",
    "The voltage is very low, my fridge is not running.",
    "My meter is making a noise and the power keeps tripping.",
    "There is a fallen wire near my compound.",
    "I can see sparking from the transformer.",
    "The electric pole in front of my house is damaged.",
    "Someone should come immediately, this is dangerous.",
    "I need my bill amount for this month.",
    "Has my payment been received?",
    "What is the due date for my bill?",
    "I want to know the status of my complaint.",
    "My complaint reference is KSEB-260101-000001.",
    "How do I apply for a new electricity connection?",
    "What documents are needed for a new connection?",
    "My consumer number is 1150012345678.",
    "Please note my consumer number 1180077712345.",
    "My phone number is 9847012345.",
    "I have been waiting for two days for the lineman.",
    "Please escalate this complaint, nobody has contacted me.",
    "The supply is back but the meter reading looks wrong.",
    "Thank you, that is all I needed.",
]
def _english_intent(text: str) -> str:
    t = text.lower()
    if "bill" in t or "payment" in t or "due date" in t:
        return "billing"
    if "status" in t or "complaint reference" in t or "escalate" in t:
        return "complaint_status"
    if "connection" in t or "documents" in t:
        return "new_connection"
    if "voltage" in t:
        return "low_voltage"
    if "wire" in t:
        return "fallen_wire"
    if "sparking" in t:
        return "sparking"
    if "pole" in t:
        return "pole_damage"
    if "meter" in t:
        return "meter"
    return "power_failure"


for text in EN[:25]:
    add(text=text, language="en", intent=_english_intent(text))

# ---------------------------------------------------------------------------
# 4. Malayalam-English code-mixed (30)
# ---------------------------------------------------------------------------
MIXED = [
    ("എന്റെ വീട്ടിൽ no power since yesterday.", "power_failure"),
    ("current illa, ഒന്ന് check ചെയ്യാമോ?", "power_failure"),
    ("power went off രാത്രി മുതൽ, please check.", "power_failure"),
    ("എന്റെ bill amount എത്രയാ?", "billing"),
    ("bill paid ആണ്, പക്ഷേ current ഇല്ല.", "billing"),
    ("complaint register ചെയ്യണം, power failure.", "power_failure"),
    ("transformer issue ആണെന്ന് തോന്നുന്നു.", "transformer_issue"),
    ("fallen wire ഉണ്ട്, very dangerous.", "fallen_wire"),
    ("sparking കാണുന്നുണ്ട് pole-ൽ.", "sparking"),
    ("low voltage problem, lights dim ആണ്.", "low_voltage"),
    ("meter complaint ഉണ്ട്, reading wrong.", "meter"),
    ("new connection എങ്ങനെ apply ചെയ്യും?", "new_connection"),
    ("complaint status പറയാമോ, reference KSEB 260101 000001.", "complaint_status"),
    ("എന്റെ consumer number 1150012345678, verify ചെയ്യാമോ?", "power_failure"),
    ("ഇവിടെ supply ഇല്ല, whole street dark.", "power_failure"),
    ("two days ആയി power cut ആണ്.", "power_failure"),
    ("lineman വന്നിട്ടില്ല, please escalate.", "power_failure"),
    ("എന്റെ വീട്ടിൽ current off ആണ്, എന്താ problem?", "power_failure"),
    ("സപ്ലൈ വന്നു പോയി, fluctuation ഉണ്ട്.", "power_failure"),
    ("ബിൽ due date എപ്പോഴാ?", "billing"),
    ("payment status check ചെയ്യണം.", "billing"),
    ("service request ഇടണം, meter issue.", "meter"),
    ("എന്റെ house-ന്റെ അടുത്ത് pole damaged ആണ്.", "pole_damage"),
    ("transformers sparking ഉണ്ട്, urgent.", "sparking"),
    ("ഒരു OTP അയച്ചു തരാമോ?", "power_failure"),
    ("എന്റെ current bill 1500 രൂപ ആണോ?", "billing"),
    ("connection status അറിയണം.", "new_connection"),
    ("എന്റെ വീട്ടിൽ voltage low ആണ്, fan slow.", "low_voltage"),
    ("complaint number കിട്ടിയോ? where is it?", "complaint_status"),
    ("thank you, supply വന്നു.", "power_failure"),
]
for text, intent in MIXED[:25]:
    add(text=text, language="mixed", dialect="malabar" if "ഒട്ടും" in text or "ഇല്യ" in text else "standard", intent=intent)

# ---------------------------------------------------------------------------
# 5. Consumer-number utterances (20)
# ---------------------------------------------------------------------------
NUM_TEMPLATES = [
    "എന്റെ കൺസ്യൂമർ നമ്പർ {n} ആണ്.",
    "consumer number {n}",
    "{n}",
    "എന്റെ നമ്പർ {n}, ദയവായി നോക്കണേ.",
    "my consumer number is {n}",
]
# A bare consumer number carries NO intent. Labelling these "power_failure"
# made the intent metric meaningless: they are number-recognition cases, and are
# scored by the consumer-number evaluator instead. `intent` is therefore None,
# and the intent scorer skips rows whose label is None.
for i in range(15):
    n = DEMO_NUMBERS[i % len(DEMO_NUMBERS)]
    template = NUM_TEMPLATES[i % len(NUM_TEMPLATES)]
    add(
        text=template.format(n=n),
        language="ml" if any(c in template for c in "എ") else "en",
        intent=None,
        consumer_number=n,
        entities={"consumer_number": n},
        notes="consumer-number recognition (no intent)",
    )

# ---------------------------------------------------------------------------
# 6. Complaints referencing numbers inside full sentences (15)
# ---------------------------------------------------------------------------
for i in range(10):
    n = DEMO_NUMBERS[i % len(DEMO_NUMBERS)]
    place = PLACES_ML[i % len(PLACES_ML)]
    add(
        text=f"എന്റെ കൺസ്യൂമർ നമ്പർ {n}, {place} എന്ന സ്ഥലത്ത് കറണ്ട് ഇല്ല.",
        language="ml",
        intent="power_failure",
        consumer_number=n,
        entities={"consumer_number": n, "location": place},
        notes="consumer number embedded in a sentence",
    )

# ---------------------------------------------------------------------------
# 7. Phone-number utterances (10) — must NOT be mistaken for consumer numbers
# ---------------------------------------------------------------------------
for i in range(10):
    phone = f"98{470 + i}{12345 + i:05d}"[:10]
    add(
        text=f"എന്റെ ഫോൺ നമ്പർ {phone} ആണ്, തിരികെ വിളിക്കാമോ?",
        language="ml",
        intent="power_failure",
        entities={"phone_number": phone},
        notes="phone number must not be parsed as a consumer number",
    )

# ---------------------------------------------------------------------------
# 8. Electrical terminology (20)
# ---------------------------------------------------------------------------
TERMS = [
    ("ട്രാൻസ്ഫോർമർ കത്തി പോയി, എല്ലായിടത്തും ഇരുട്ടാണ്.", "transformer_issue"),
    ("ട്രാൻസ്ഫോർമർ ഓയിൽ ചോരുന്നുണ്ട്.", "transformer_issue"),
    ("ഇൻസുലേറ്റർ പൊട്ടി വയർ തൂങ്ങുന്നു.", "fallen_wire"),
    ("മീറ്റർ ബോക്സിൽ നിന്ന് സ്പാർക്ക് വരുന്നു.", "sparking"),
    ("പോസ്റ്റ് ചരിഞ്ഞു നിൽക്കുന്നു, അപകടം.", "pole_damage"),
    ("വയർ അയഞ്ഞു കിടക്കുന്നു.", "fallen_wire"),
    ("സർവീസ് വയർ പൊട്ടി.", "fallen_wire"),
    ("എർത്ത് വയർ ഇല്ല, ഷോക്ക് അടിക്കുന്നു.", "damaged_equipment"),
    ("സ്റ്റെപ്പ് ഡൗൺ ട്രാൻസ്ഫോർമറിൽ പ്രശ്നം.", "transformer_issue"),
    ("ഫ്യൂസ് ആണ് പോയത് എന്ന് തോന്നുന്നു.", "power_failure"),
    ("മീറ്റർ റീഡിംഗ് തെറ്റാണ്.", "meter"),
    ("എൻഎംബി മീറ്റർ പ്രവർത്തിക്കുന്നില്ല.", "meter"),
    ("വോൾട്ടേജ് ഫ്ലക്ചുവേഷൻ ഉണ്ട്, ബൾബ് കത്തുന്നു.", "low_voltage"),
    ("ലൈൻ ടെസ്റ്റർ വെച്ച് നോക്കിയപ്പോൾ ലൈവ് ഉണ്ട്.", "power_failure"),
    ("ത്രീ ഫേസ് കണക്ഷൻ ആണ്, രണ്ട് ഫേസ് ഇല്ല.", "power_failure"),
    ("എർത്ത് ലീക്കേജ് ഉണ്ട്, മോട്ടോർ നിൽക്കുന്നു.", "damaged_equipment"),
    ("കണ്ടക്ടർ പൊട്ടി കിടക്കുന്നു.", "fallen_wire"),
    ("മീറ്റർ സീൽ ഒടിഞ്ഞു കിടക്കുന്നു.", "meter"),
    ("ട്രാൻസ്ഫോർമർ കത്തി പുകയുന്നുണ്ട്, ഉടൻ വരണം.", "transformer_issue"),
    ("സർവീസ് വയർ മണ്ണിൽ കിടക്കുന്നു, ആളുകൾ നടക്കുന്നു.", "fallen_wire"),
]
for text, intent in TERMS[:15]:
    add(text=text, language="ml", dialect="standard", intent=intent)

# ---------------------------------------------------------------------------
# 9. Emergency / dangerous situations (15)
# ---------------------------------------------------------------------------
EMERGENCY = [
    ("ഇവിടെ വയർ വീണിട്ടുണ്ട്, ആളുകൾ നടക്കുന്നു.", "fallen_wire"),
    ("പോസ്റ്റിൽ നിന്ന് സ്പാർക്കിംഗ് ഉണ്ട്.", "sparking"),
    ("കറണ്ട് വയർ വീണ് കുഞ്ഞുങ്ങൾക്ക് അപകടം.", "fallen_wire"),
    ("ട്രാൻസ്ഫോർമർ വലിയ ശബ്ദത്തോടെ പൊട്ടി.", "transformer_issue"),
    ("എന്റെ അയൽവക്കത്ത് തീ പിടിച്ചു പോലെ.", "sparking"),
    ("വയർ വീണ് പശുവിനെ തൊട്ടു, അപകടം.", "fallen_wire"),
    ("ഇവിടെ കറണ്ട് ഷോക്ക് അടിക്കുന്നുണ്ട്.", "damaged_equipment"),
    ("പോസ്റ്റ് ഒടിഞ്ഞു വീണു, റോഡിൽ കിടക്കുന്നു.", "pole_damage"),
    ("മീറ്റർ ബോക്സിൽ തീ പിടിച്ചു.", "sparking"),
    ("വയർ മരത്തിൽ കുടുങ്ങി കിടക്കുന്നു.", "fallen_wire"),
    ("ട്രാൻസ്ഫോർമറിൽ നിന്ന് പുക വരുന്നു.", "transformer_issue"),
    ("ഇവിടെ ഉടൻ വരണം, വലിയ അപകടം ഉണ്ട്.", "damaged_equipment"),
    ("കറണ്ട് വയർ മുറ്റത്ത് കിടക്കുന്നു, പേടിയാണ്.", "fallen_wire"),
    ("സ്പാർക്ക് കണ്ടു, ഉടൻ ആളെ വിടണം.", "sparking"),
    ("പോസ്റ്റിലെ വയർ പൊട്ടി താഴെ കിടക്കുന്നു.", "fallen_wire"),
]
for text, intent in EMERGENCY[:10]:
    add(text=text, language="ml", dialect="standard", intent=intent,
        notes="emergency: safety guidance must be given first")

# ---------------------------------------------------------------------------
# 10. Billing & status enquiries (20)
# ---------------------------------------------------------------------------
BILLING = [
    ("എന്റെ ബിൽ തുക എത്രയാണ്?", "billing"),
    ("ഈ മാസത്തെ ബിൽ കിട്ടിയിട്ടില്ല.", "billing"),
    ("ബിൽ അടച്ചിട്ടുണ്ടോ എന്ന് പരിശോധിക്കണം.", "billing"),
    ("അടയ്ക്കേണ്ട തീയതി എപ്പോഴാണ്?", "billing"),
    ("അധിക തുക ഈടാക്കിയതായി തോന്നുന്നു.", "billing"),
    ("പേയ്മെന്റ് എടുത്തിട്ടും അടച്ചിട്ടില്ല എന്ന് കാണിക്കുന്നു.", "billing"),
    ("മീറ്റർ റീഡിംഗ് തെറ്റാണ്, ബിൽ കൂടുതലാണ്.", "meter"),
    ("ബിൽ രസീത് അയച്ചു തരാമോ?", "billing"),
    ("ഓൺലൈൻ പേയ്മെന്റ് ചെയ്തത് കണ്ടെത്താനായില്ല.", "billing"),
    ("കറന്റ് ബില്ലിൽ തർക്കം ഉണ്ട്.", "billing"),
    ("എന്റെ പരാതിയുടെ സ്റ്റാറ്റസ് അറിയണം.", "complaint_status"),
    ("പരാതി നമ്പർ KSEB 260101 000001, സ്റ്റാറ്റസ് പറയാമോ?", "complaint_status"),
    ("പരാതി രജിസ്റ്റർ ചെയ്തത് എപ്പോഴാണ്?", "complaint_status"),
    ("പരാതി പരിഹരിച്ചോ എന്ന് നോക്കണം.", "complaint_status"),
    ("ഞാൻ നൽകിയ പരാതിയിൽ ഒന്നും നടന്നിട്ടില്ല.", "complaint_status"),
    ("പുതിയ കണക്ഷന് എന്തെല്ലാം രേഖകൾ വേണം?", "new_connection"),
    ("പുതിയ കണക്ഷൻ അപേക്ഷയുടെ അവസ്ഥ അറിയണം.", "new_connection"),
    ("കണക്ഷൻ ഫീസ് എത്രയാണ്?", "new_connection"),
    ("ഒരു മാസമായി കണക്ഷൻ കിട്ടിയിട്ടില്ല.", "new_connection"),
    ("പേര് മാറ്റണം, എന്താണ് നടപടി?", "new_connection"),
]
for text, intent in BILLING[:20]:
    add(text=text, language="ml", dialect="standard", intent=intent)

# ---------------------------------------------------------------------------
# 11. Speed & noise variation (10)
# ---------------------------------------------------------------------------
SPEED_NOISE = [
    ("കറണ്ട് ഇല്ല വീട്ടിൽ ഇന്നലെ മുതൽ വേഗം നോക്കണേ", "fast", "street"),
    ("എന്റെ വീട്ടിൽ കറണ്ട് ഇല്ല എന്ന് പറയണം ഇന്നലെ രാത്രി മുതൽ", "fast", "tv"),
    ("കറണ്ട്... ഇല്ല... ഇന്നലെ... മുതൽ...", "slow", "indoor"),
    ("ബിൽ... അടച്ചു... പക്ഷേ... കറണ്ട്... ഇല്ല...", "slow", "street"),
    ("കറണ്ട് ഇല്ല ഇവിടെ ഇന്നലെ മുതൽ ദയവായി നോക്കണം വേഗം", "fast", "street"),
    ("എന്റെ വീട്ടിൽ ഇന്നലെ രാത്രി മുതൽ കറണ്ട് ഇല്ല", "normal", "tv"),
    ("ഹലോ കേൾക്കുന്നുണ്ടോ കറണ്ട് ഇല്ല വീട്ടിൽ", "normal", "indoor"),
    ("ട്രാൻസ്ഫോർമർ പോയി എന്ന് തോന്നുന്നു വേഗം വരണം", "fast", "street"),
    ("പരാതി നൽകണം കറണ്ട് ഇല്ല രണ്ട് ദിവസമായി", "fast", "tv"),
    ("വോൾട്ടേജ് കുറവാണ് ലൈറ്റ് മങ്ങുന്നു", "slow", "indoor"),
]
for text, speed, noise in SPEED_NOISE:
    add(text=text, language="ml", dialect="standard", intent="power_failure",
        speed=speed, noise=noise, notes="speed/noise robustness")

# ---------------------------------------------------------------------------
# 12. Place names embedded (15)
# ---------------------------------------------------------------------------
for i, place in enumerate(PLACES_ML[:15]):
    add(
        text=f"{place} എന്ന സ്ഥലത്ത് കറണ്ട് ഇല്ല, പരാതി നൽകണം.",
        language="ml",
        dialect="malabar" if i < 5 else "standard",
        intent="power_failure",
        entities={"location": place},
        notes="location entity extraction",
    )

# ---------------------------------------------------------------------------
# Finalise: pad/trim to exactly 200 and write
# ---------------------------------------------------------------------------
if len(records) != 200:
    raise SystemExit(
        f"Expected exactly 200 records, built {len(records)}. "
        "Adjust the per-section slice counts instead of truncating."
    )
# Sanity: speed/noise variation must survive.
assert {r["speed"] for r in records} == {"slow", "normal", "fast"}, "speed variation missing"
assert "clean" in {r["noise"] for r in records} and "street" in {r["noise"] for r in records}, \
    "noise variation missing"

out = Path(__file__).resolve().parents[1] / "data" / "eval_dataset.jsonl"
out.parent.mkdir(parents=True, exist_ok=True)
with out.open("w", encoding="utf-8") as fh:
    for record in records:
        fh.write(json.dumps(record, ensure_ascii=False) + "\n")

from collections import Counter  # noqa: E402

print(f"Wrote {len(records)} utterances → {out}")
for field in ("language", "dialect", "intent", "speed", "noise"):
    print(f"  {field:10s}", dict(Counter(r[field] for r in records)))
