"""LLM-first Malayalam issue classification (Sarvam `sarvam-105b-conversations`).

Why this module exists: pure keyword matching fails on natural spoken Malayalam
("വീട്ടിലെ ഫേസ് ഒന്ന് പോയി", "പോൾ ഒത്തിരി ചായ്ന്നു കിടക്കുന്നു", "വീട് വാങ്ങിയിട്ട് പേര് മാറ്റാനാണ്").
In Live Sarvam mode (`SARVAM_API_KEY` configured, `ai.mode == "sarvam"`), this module sends
the caller's Malayalam / Manglish utterance to Sarvam's conversational LLM (`LLM_MODEL` =
`sarvam-105b-conversations`, which has reasoning OFF by default per SDK docs) with a compact
catalogue of the exact 19 Master Mapping categories and all 90 sub rows (87 named + 3 placeholders).

Non-negotiable boundaries:
- LLM ONLY labels (category_id, subcategory_id) from backend Master Mapping IDs. It NEVER decides
  workflow transitions, verification, ticket creation, or fees.
- Hard deterministic emergency checks (electrocution / injury / trapped / active shock) run in Python
  BEFORE the LLM and can never be downgraded by it.
- After LLM picks an ID, Python binds through `_bind_category_and_sub` -> `_advance_from_category_sub`
  which enforces Group A consumer verification, Group B location-only public reports, `DOCUMENT_GUIDANCE`
  (never creates tickets), cat 10 `HUMAN_ESCALATION`, and cat 11 hazard risk confirmation.
- In Mock mode (`SARVAM_API_KEY` missing) LLM is NEVER called — UNLESS the operator explicitly
  enables the local Ollama LLM (`KSEB_LOCAL_LLM=1`, e.g. `ollama pull qwen3:4b` on this PC), in which
  case the local open-weight model classifies offline and `classifier_provider` says
  `ollama:<model>` honestly. Sarvam remains PRIMARY whenever a key is configured; Ollama is then
  only a fallback if the Sarvam call fails. Otherwise deterministic offline rules run.
"""

from __future__ import annotations

import os
import re
from typing import Any

from .config import LLM_MODEL

# Short, spoken-Malayalam meanings for the 3 placeholder subs so the LLM sees plain meaning
# instead of the raw string "(no sub-category on WSS)" (which we never show callers).
PLACEHOLDER_MEANING: dict[int, str] = {
    10: "അത്യന്താര്യ വൈദ്യുതി അപകടം (ഷോക്ക് / പരിക്ക് / തീ — ഔദ്യോഗിക ഫോമിൽ പ്രത്യേക ഉപവിഭാഗം ഇല്ല)",
    11: "പൊതുസ്ഥലത്തെ വൈദ്യുതി അപകട സാധ്യത / ഹസാർഡ് — പരിക്കില്ലാത്തത്",
    15: "ഉപഭോക്തൃ വിവരങ്ങളിലെ (പേര് / വിലാസം / മൊബൈൽ നമ്പർ) തിരുത്തൽ",
}

# Curated Malayalam meanings for Master Mapping subs whose DB `name_ml` is English ALL-CAPS.
# Uses voice_persona.GUIDANCE_TOPIC_ML at runtime for guidance subs + explicit clarifications here.
SUB_CLARIFICATION_ML: dict[str, str] = {
    "EXCESS BILL": "ബിൽ തുക അത്യാവശ്യം കൂടുതൽ / അമിതമായി വന്നു (കൂടുതൽ രൂപ ചോദിക്കുന്നത്)",
    "DELAY IN METER READING": "ഈ മാസം മീറ്റർ റീഡർ വന്ന് റീഡിങ്ങ് എടുത്തില്ല / വൈകുന്നു (മീറ്റർ റീഡിംഗ് ടൈമിലല്ല)",
    "DOORLOCK BILL ISSUES": "വീട് പൂട്ടിയതിനാൽ ('ഡോർലോക്ക്') റീഡർ ഉൾക്കാട്ടാനായില്ലെന്ന് പറഞ്ഞ് വരുന്ന പ്രശ്നം",
    "BILL DATE /METER READING DATE ISSUE": "ബില്ലിലെ തീയതിയും മീറ്റർ റീഡിങ്ങ് തീയതിയും തെറ്റ് / ഒത്തുപോകുന്നില്ല",
    "SECURITY DEPOSIT REFUND": "ജാമ്യം / സെക്യൂരിറ്റി ഡിപ്പോസിറ്റ് തുക തിരികെ ലഭിക്കാനുള്ള കാര്യം",
    "ACD ISSUES": "എ സി ഡി (Additional Consumption Deposit — അധിക ഉപഭോഗ ഡിപ്പോസിറ്റ്) സംബന്ധിച്ച പ്രശ്നം",
    "SOLAR BILLING ISSUE": "സോളാർ കണക്ഷന്റെ ബിൽ / ബില്ലിംഗിൽ ഉണ്ടായ പ്രശ്നം",
    "INSPECTION/INTERIM BILL ISSUES": "പരിശോധന ബിൽ അല്ലെങ്കിൽ ഇടക്കാല (interim) ബിൽ ക്രമമല്ലാത്തതിനെക്കുറിച്ചുള്ള പരാതി",
    "OWNERSHIP CHANGE": "കണക്ഷന്റെ ഉടമസ്ഥ പേര് മറ്റൊരാളുടെ പേരാക്കി മാറ്റാൻ (മാറ്റുന്നതിന്) അപേക്ഷിക്കുക",
    "CONNECTED LOAD CHANGE": "കണക്ഷന്റെ കിലോവാട്ട് (ലോഡ്) കൂട്ടാൻ അല്ലെങ്കിൽ കുറയ്ക്കാൻ അപേക്ഷിക്കുക",
    "TARIFF CHANGE": "ടാരിഫ് വിഭാഗം മാറ്റാൻ (ഉദാ: residential-ൽ നിന്ന് commercial-ലേക്കോ അല്ലെങ്കിൽ തിരിച്ചോ) അപേക്ഷിക്കുക",
    "PHASE CONVERSION": "സിംഗിൾ ഫേസ് കണക്ഷനെ ത്രീ ഫേസ് (മൂന്ന് ഫേസ്) ആക്കി മാറ്റാൻ അപേക്ഷിക്കുക",
    "METER SHIFTING": "മീറ്റർ സ്ഥലം മാറ്റാൻ (മറ്റൊരു മതിലിലേക്കോ സ്ഥലത്തേക്കോ) അപേക്ഷിക്കുക",
    "S/W REALIGNMENT/LT POLE SHIFTING": "സർവീസ് വയറിന്റെ വിന്യാസം മാറ്റാൻ അല്ലെങ്കിൽ എൽ റ്റി പോൾ മാറ്റാൻ അപേക്ഷിക്കുക",
    "LT POLE/LINE SHIFTING - NON CONSUMER": "ഉപഭോക്താവല്ലാത്ത (പൊതുസ്ഥലത്തെ) എൽ റ്റി പോൾ / ലൈൻ മാറ്റാൻ അപേക്ഷിക്കുക",
    "HT POLE SHIFTING - CONSUMER": "ഉപഭോക്തൃ കണക്ഷനുമായി ബന്ധപ്പെട്ട ഹൈ ടെൻഷൻ (HT) പോൾ മാറ്റാൻ അപേക്ഷിക്കുക",
    "HT POLE SHIFTING - NON CONSUMER": "ഉപഭോക്താവല്ലാത്ത സ്ഥലത്തെ HT (ഹൈ ടെൻഷൻ) പോൾ സ്ഥലം മാറ്റാൻ അപേക്ഷിക്കുക",
    "REQUEST RECONNECTION": "നിർത്തിവച്ച കണക്ഷൻ വീണ്ടും സ്ഫുരിത / ചെയ്യാൻ അഭ്യർത്ഥിക്കാൻ അപേക്ഷിക്കുക".replace("സ്ഫുരിത / ചെയ്യാൻ", "പ്രവർത്തിപ്പിക്കാൻ"),
    "TEMPORARY DISCONNECTION": "കണക്ഷൻ താൽക്കാലികമായി നിർത്തിവെക്കാൻ അപേക്ഷിക്കുക",
    "TEMPORARY EXTENSION": "താൽക്കാലിക കണക്ഷന്റെ കാലാവധി നീട്ടാൻ അപേക്ഷിക്കുക",
    "INTERIM BILL": "ഇടക്കാല ബിൽ (interim bill) നൽകാൻ അപേക്ഷിക്കുക",
    "DISMANTLING": "കണക്ഷൻ പൂർണ്ണമായി ഊരി ഡിസ്മാന്റ്‌ലിംഗ് ചെയ്യാൻ അപേക്ഷിക്കുക",
    "NEW CONNECTION": "ആദ്യമായി പുതിയ വൈദ്യുതി കണക്ഷൻ ലഭിക്കാൻ അപേക്ഷിക്കുക (പുതിയ വീട് / ഇൻസ്റ്റാൾ ചെയ്യാൻ)",
    "DELAY IN ISSUING FEASIBILITY": "സോളാറിന് അപേക്ഷിച്ച ഫീസിബിലിറ്റി അനുമതി നൽകാൻ വൈകുന്നു",
    "DELAY IN EFFECTING NET METER": "സോളാറിനായി അപേക്ഷിച്ച നെറ്റ് മീറ്റർ സ്ഥാപിക്കാൻ വൈകുന്നു",
    "REGISTRATION FEE REFUND": "സോളാർ രജിസ്ട്രേഷൻ ഫീസ് തിരികെ നൽകാൻ വൈകുന്നു / കിട്ടുന്നില്ല",
    "INCENTIVE NOT RECEIVED": "സോളാർ സബ്സിഡി / പ്രോത്സാഹനധനം (incentive) ഇതുവരെ ലഭിച്ചില്ല",
    "DELAY IN NEW CONNECTION": "മുൻപേ അപേക്ഷിച്ച പുതിയ കണക്ഷൻ ഇതുവരെ നൽകാതെ വൈകുന്നതിൽ പരാതി (cat 17 grievance)",
    "DELAY IN REQUEST FOR RECONNECTION": "മുൻപ് അപേക്ഷിച്ച reconnection വൈകുന്നതിൽ പരാതി",
    "DELAY IN REQUEST FOR DISCONNECTION": "മുൻപ് അപേക്ഷിച്ച disconnection നടക്കാൻ വൈകുന്നതിൽ പരാതി",
    "DELAY IN REQUEST FOR DISMANTLING": "മുൻപ് അപേക്ഷിച്ച dismantling വൈകുന്നതിൽ പരാതി",
    "DELAY IN METER SHIFTING": "മുൻപ് അപേക്ഷിച്ച മീറ്റർ മാറ്റൽ വൈകുന്നതിൽ പരാതി",
    "DELAY IN POWER FEASIBILITY": "മുൻപ് അപേക്ഷിച്ച പവർ ഫീസിബിലിറ്റി റിപ്പോർട്ട് വൈകുന്നതിൽ പരാതി",
    "DELAY IN TARIFF CHANGE": "മുൻപ് അപേക്ഷിച്ച ടാരിഫ് മാറ്റൽ വൈകുന്നതിൽ പരാതി",
    "DELAY IN OWNERSHIP CHANGE": "മുൻപ് അപേക്ഷിച്ച പേര് മാറ്റൽ (ownership change) വൈകുന്നതിൽ പരാതി",
    "DELAY IN CONNECTED LOAD CHANGE": "മുൻപ് അപേക്ഷിച്ച ലോഡ് മാറ്റൽ വൈകുന്നതിൽ പരാതി",
    "DELAY IN PHASE CHANGE": "മുൻപ് അപേക്ഷിച്ച ഫേസ് മാറ്റൽ വൈകുന്നതിൽ പരാതി",
    "DELAY IN POLE SHIFTING": "മുൻപ് അപേക്ഷിച്ച പോൾ മാറ്റൽ വൈകുന്നതിൽ പരാതി",
    "DELAY IN TEMPORARY EXTENSION": "മുൻപ് അപേക്ഷിച്ച താൽക്കാലിക കാലാവധി നീട്ടൽ വൈകുന്നതിൽ പരാതി",
    "REQUESTED FOR PHYSICAL DOCUMENTS": "മുൻപ് കൊടുത്ത രേഖകൾ തിരികെ തരാൻ അഭ്യർത്ഥിക്കുന്നു / തിരികെ ലഭിക്കാത്തത്",
    "THEFT FROM LINE": "ഓവർഹെഡ് ലൈനിൽ നിന്ന് നേരിട്ട് ഹുക്ക് പിടിച്ച് വൈദ്യുതി മോഷിക്കുന്ന സംശയം",
    "THEFT FROM METER": "മീറ്ററിൽ കടപുറത്ത് / തെമ്മാടി ക്രമീകരണം ചെയ്ത് മോഷണം ചെയ്യുന്ന സംശയം".replace("കടപുറത്ത് / ", "ചക്രം /"),
    "TARIFF MISUSE": "ടാരിഫ് വിഭാഗം തെറ്റായി ഉപയോഗിക്കുന്നു (ഉദാ: വീടിന്റെ ടാരിഫിൽ കട നടത്തുന്നു)",
    "UNAUTHORISED CONNECTED LOAD": "അനുമതിയില്ലാതെ അധിക വാട്ട് / ലോഡ് കണക്ഷൻ ചേർത്തിരിക്കുന്നു",
    "MISCONDUCT - AE AND BELOW": "അസിസ്റ്റന്റ് എഞ്ചിനിയർ (AE) അല്ലെങ്കിൽ അതിന് താഴെയുള്ള ജീവനക്കാരുടെ കുമ്മിള് / മോശം പെരുമാറ്റം / പണം ആവശ്യപ്പെടൽ",
    "MISCONDUCT - AEE AND ABOVE": "അസിസ്റ്റന്റ് എക്സിക്യൂട്ടീവ് എഞ്ചിനിയർ (AEE) അല്ലെങ്കിൽ അതിനു മുകളിലുള്ള ഉദ്യോഗസ്ഥരുടെ കുമ്മിള് / മോശം പെരുമാറ്റം",
    "STREET LIGHT NOT WORKING": "പൊതു റോഡിലെ തെരുവ് വിളക്ക് കത്തുന്നില്ല / കേടായി",
    "STREET LIGHT LOOSE CONTACT /FLICKERING": "തെരുവ് വിളക്ക് ഫ്ലിക്കർ ചെയ്യുന്നു / കത്തി ആവുന്നത് (ലൂസ് കോൺടാക്റ്റ്)",
    "STREET LIGHT NOT SWITCHED OFF": "പകൽ സമയത്തും തെരുവ് വിളക്ക് ഓഫാക്കാതെ കത്തിക്കൊണ്ടിരിക്കുന്നു",
    "STREET LIGHT POSITION CHANGE": "തെരുവ് വിളക്ക് കത്തുന്നില്ല എന്നല്ല — വിളക്കിന്റെ സ്ഥാനം മറ്റൊടത്തേക്ക് മാറ്റാനുള്ള അഭ്യർത്ഥന (ഗൈഡൻസ്)",
    "LINE DRAWN WITHOUT PRIOR CONSENT": "നമ്മുടെ അനുമതിയില്ലാതെ / സമ്മതം ചോദിക്കാതെ ഞങ്ങളുടെ സ്ഥലത്തിലൂടെ പോയി ലൈൻ വലിച്ചിട്ടു (ഗൈഡൻസ്)",
    "POLE ERECTED WITHOUT PRIOR CONSENT": "നമ്മുടെ അനുമതിയില്ലാതെ ഞങ്ങളുടെ സ്ഥലത്ത് പോൾ നാട്ടിയിട്ടുണ്ട് (ഗൈഡൻസ്)",
    "S/W DRAWN WITHOUT PRIOR CONSENT": "നമ്മുടെ അനുമതിയില്ലാതെ സർവീസ് വയർ വലിച്ചിട്ടിട്ടുണ്ട് (ഗൈഡൻസ്)",
}


def llm_classification_enabled(ai: Any) -> bool:
    """True when an LLM classifier may run: Live Sarvam mode (PRIMARY), or the
    opt-in local Ollama LLM (`KSEB_LOCAL_LLM=1`) when Sarvam is not configured.
    Always False when LLM classification is disabled via KSEB_LLM_CLASSIFY=0."""
    if ai is None:
        return False
    if os.environ.get("KSEB_LLM_CLASSIFY", "1") == "0":
        return False
    if getattr(ai, "mode", "mock") == "sarvam":
        return True
    local_fn = getattr(ai, "local_llm_enabled", None)
    try:
        return bool(local_fn()) if callable(local_fn) else False
    except Exception:
        return False


def _sub_ml_label(sub: dict, cat_ml: str, ordinal: int) -> str:
    en = str(sub.get("display_name_en") or sub.get("name_en") or "").strip()
    if sub.get("is_placeholder"):
        return PLACEHOLDER_MEANING.get(int(ordinal), "ഔദ്യോഗിക ഉപവിഭാഗം ഇല്ല")
    nml = str(sub.get("name_ml") or "").strip()
    if nml and any("\u0d00" <= ch <= "\u0d7f" for ch in nml):
        # Clean messy transliterations in parens for short speech-oriented label:
        clean = re.sub(r"\s*\([^)]*\)", "", nml).strip(" ,-")
        return clean if len(clean) >= 3 else nml
    if en in SUB_CLARIFICATION_ML:
        return SUB_CLARIFICATION_ML[en].split(" (")[0]
    from .voice_persona import guidance_topic_ml
    return guidance_topic_ml(en, cat_ml, ordinal)


def build_catalogue_text(tax: dict[str, Any], conn: Any) -> str:
    """Build compact, semantically rich catalogue of all 19 categories and 90 sub rows."""
    lines: list[str] = []
    cat_hint = {
        1: "വീട്/ഉപഭോക്തൃ കണക്ഷനിലെ കറന്റില്ലായ്മ (പൂർണ്ണമായി പോയി, ഒരു ഫേസ് മാത്രം പോയി, രണ്ട് ഫേസ് പോയി) — പൊതു തെരുവിലെ വയറല്ല, നിങ്ങളുടെ സ്വന്തം കണക്ഷനിലെ പ്രശ്നം.",
        2: "പൊതുസ്ഥലത്തെ ലൈൻ അപകടം (വയർ താഴേക്ക് തൂങ്ങുക, മരം വയറിൽ വീഴുക, ലൈനിൽ സ്പാർക്ക്, വയർ പൊട്ടിവീഴാൻ സാധ്യത, മരച്ചില്ലി വയറിൽ തൊടുക) — പുറത്ത് റോഡിലോ പൊതു പോളിലോ. ഒഴിവ്: സമ്മതമില്ലാതെ ലൈൻ വലിച്ചിട്ട് എന്നത് ഈ വിഭാഗത്തിലെ പ്രത്യേക guidance ഉപവിഭാഗമാണ്.",
        3: "പൊതുസ്ഥലത്തെ പോൾ അപകടം (പോൾ ഒടിയുക, ചായുക, പോളിൽ സ്പാർക്ക്, പോൾ കൊളുത്തുക/ഇരുമ്പ് ടൂത്ത്, പോളിലെ ഫ്യൂസ് കാരിയർ ഇല്ലാത്തത്). പക്ഷേ 'സമ്മതമില്ലാതെ പോൾ നടുവാൻ അപേക്ഷ' ഉപവിഭാഗം guidance.",
        4: "ട്രാൻസ്ഫോർമറിൽ ഉണ്ടാകുന്ന അപകടം — പുക വരുക / തീ കത്തുക, ടെർമിനലിൽ സ്പാർക്ക്, ഫ്യൂസ് യൂണിറ്റ് തുറക്കുക, ട്രാൻസ്ഫോർമർ ഓയിൽ ചോരുക, ട്രാൻസ്ഫോർമർ യാർഡിൽ ഫെൻസിങ് ഇല്ലാത്തത്, മരക്കൊമ്പ് ട്രാൻസ്ഫോർമറിൽ തൊടുക.",
        5: "പോളിൽ നിന്നും മീറ്ററിലേക്ക് വീടിന്റെ മുന്നിലേക്ക് വരുന്ന സ്വന്തം സർവീസ് വയർ സംബന്ധിയായ ഉപഭോക്തൃ പരാതി (സർവീസ് വയർ ഒടിയുക / ഇളിഞ്ഞു നിൽക്കുക / താഴേക്ക് തൂങ്ങുക / ഗയ് വയർ കേടാകുക) — ഉപഭോക്തൃ പരിശോധന ഉണ്ട്.",
        6: "വീട്ടിലോ കണക്ഷനിലോ വോൾട്ടേജ് കുറവ് (ലൈറ്റ് മങ്ങുക / ഫാൻ വേഗം കുറയുക), വോൾട്ടേജ് കൂടുതൽ (ഉപകരണങ്ങൾ കത്തിപ്പോകാൻ സാധ്യത), അല്ലെങ്കിൽ വോൾട്ടേജ് നിലക്കാതെ കുറയുകയും കൂടുകയും ചെയ്യുക.",
        7: "വീടിൽ വീണ്ടും വീണ്ടും കറന്റ് പോകുക (പതിവായി പവർ കടക്കുക / frequent power cut) അല്ലെങ്കിൽ പതിവായി വോൾട്ടേജ് കുറയുക — ഒറ്റത്തവണ പൂർണ്ണമായി പോകുന്നത് cat 1-ൽ പോകും.",
        8: "വീട്ടിലെ മീറ്ററുമായി ബന്ധപ്പെട്ട ഫിസിക്കൽ കേട് — മീറ്റർ കത്തിപ്പോയി (ബർന്ന്), മീറ്റർ ടെർമിനൽ ഇളിഞ്ഞ്, മീറ്റർ കേടായി / തെറ്റായി പ്രവർത്തിക്കുന്നു, മീറ്റർ ഡിസ്പ്ലേ കേടായി / കാണുന്നില്ല, മീറ്റർ കൂടുതൽ റീഡിങ്ങ് കാണിക്കുന്നു (over reading — മീറ്റർ കൂടുതൽ കാണിക്കുന്നത്. ബിൽ അമിതം വന്നത് cat 12 EXCESS BILL ആണ്!).",
        9: "പൊതു റോഡിലെ തെരുവ് വിളക്ക് പ്രശ്നം — കത്തുന്നില്ല, മിന്നിമിന്നുങ്ങുന്നു/ഫ്ലിക്കറുപ്, പകലും കത്തിക്കൊണ്ടിരിക്കുന്നു. ഒഴിവ്: 'തെരുവ് വിളക്കിന്റെ സ്ഥാനം മാറ്റണം' എന്നത് അപേക്ഷയാണ് (guidance ഉപവിഭാഗം) — പൊതു റിപ്പോർട്ട് അല്ല!",
        10: "അത്യന്താര്യ ജീവനാപത്ത്! ഇവിടെ ഷോക്ക് അടിച്ചു ഒരാൾ വീണുകിടക്കുന്നത്, ആരെങ്കിലും വയറിൽ അകപ്പെട്ടുപോയത്, അത്യന്താര്യ വൈദ്യുതി അപകടം നടന്ന് ഉടൻ രക്ഷാ പ്രവർത്തനം വേണ്ടത് — ഉടൻ HUMAN_ESCALATION, ഒരിക്കലും പരാതി ടിക്കറ്റല്ല!",
        11: "സുരക്ഷാ അപകട സാധ്യത / ഹസാർഡ് (ഉദാ: റോഡിലേക്ക് താഴ്ന്നോ കിടക്കുന്നോ ഇരിക്കുന്ന വയർ, പാടുപോയ കവാടം, അപകട സാധ്യതയുള്ള ഇത് പരിക്കൊന്നും ആരും സംഭവിച്ചിട്ടില്ലെന്ന് പറയുമ്പോൾ). പരിക്കോ ഷോക്കോ ആരെങ്കിലും പറ്റിയിട്ടുണ്ടെങ്കിൽ ഈ വിഭാഗം അല്ല — cat 10 അടിയന്തരം!",
        12: "ബില്ലിങ്ങ് (BILLING RELATED) സംബന്ധിയായ സംശയം / പ്രശ്നം — എല്ലാം അപേക്ഷ / ഗൈഡൻസ് മാത്രം, പരാതി ടിക്കറ്റല്ല.",
        13: "വീട്ടിലെത്തിക്കുന്ന സർവീസുകൾ (SERVICE AT DOORSTEPS — SADS) — ഉപഭോക്താവ് ഒരു സർവീസ് അപേക്ഷിക്കാൻ (പുതിയ സേവനം / മാറ്റം നടത്താൻ) വിളിക്കുന്നത്. ഇതൊരു പരാതി ടിക്കറ്റല്ല — രേഖകൾ, ഫീസ്, നടപടി എന്ന ഗൈഡൻസ് മാത്രം!",
        14: "പുതിയ വൈദ്യുതി കണക്ഷന് അപേക്ഷിക്കാൻ (NEW CONNECTION) — വീട് പണിഞ്ഞ് ആദ്യമായി കറന്റ് കണക്ഷൻ എടുക്കാൻ പോകുന്നത്. (അപേക്ഷ കഴിഞ്ഞിട്ടും കിട്ടാത്തത് പരാതി ചെയ്യണമെങ്കിൽ അത് cat 17 DELAY IN NEW CONNECTION ആണ്!).",
        15: "ഉപഭോക്തൃ രേഖയിലെ പേര്, വിലാസം അല്ലെങ്കിൽ മൊബൈൽ നമ്പർ തിരുത്തൽ (DATA CORRECTION — അനുമതി കൈയെഴുത്ത്/വിലാസം/മൊബൈൽ തിരുത്താൻ). ഉടമസ്ഥ പേര് മറ്റൊരാളിലേക്ക് മാറ്റാനാണെങ്കിൽ അത് OWNERSHIP CHANGE (cat 13) ആണ്!",
        16: "സോളാർ (സൂര്യോർജ്ജം) സംബന്ധിയായ അപേക്ഷകളിലെ വിലക്കർക്ക് — ഫീസിബിലിറ്റി അനുമതി വൈകിയത്, നെറ്റ് മീറ്റർ സ്ഥാപിക്കാൻ വൈകിയത്, രജിസ്ട്രേഷൻ ഫീസ് റീഫണ്ട്, സബ്സിഡി (incentive) കിട്ടാത്തത്. എല്ലാം ഗൈഡൻസ് മാത്രം.",
        17: "നടപ്പിലുള്ള / മുൻപ് സമർപ്പിച്ച സർവീസ് അപേക്ഷകൾ വൈകിയതിനോ നൽകിയ യഥാർത്ഥ രേഖകൾ തിരികെ കിട്ടാത്തതിനോ പരാതി (GRIEVANCE ON SERVICE REQUEST) — cat 13-ൽ ഉപഭോക്താവ് പുതിയായി അപേക്ഷിക്കുമ്പോൾ അതല്ല, ഇവിടെ മുൻപ് അപേക്ഷ കഴിഞ്ഞിട്ട് കിട്ടാത്തത് ആണ് പ്രശ്നം! എല്ലാം ഗൈഡൻസ് മാത്രം.",
        18: "വൈദ്യുതി മോഷണം, മീറ്റർ കമ്പിളി/മാറ്റം, അനുമതിയില്ലാത്ത ടാരിഫ് ഉപയോഗം എന്നിവ റിപ്പോർട്ട് ചെയ്യാൻ — നിങ്ങളുടെ കണക്ഷനിലുള്ള ഫോൾട്ടല്ല! ഗൈഡൻസ് മാത്രം.",
        19: "കെ എസ് ഇ ബി ജീവനക്കാരുടെ കുമ്മിള് / മോശം പെരുമാറ്റം / തെറ്റായ സമീപനം പരാതിപ്പെടാൻ — ജീവനക്കാരന്റെ പോസ്റ്റ് (AE and below അല്ലെങ്കിൽ AEE and above) അനുസരിച്ചാണ് 2 ഉപവിഭാഗങ്ങൾ. ഗൈഡൻസ് മാത്രം.",
    }

    for cat in tax["categories"]:
        cid = int(cat["id"])
        ordn = int(cat["ordinal"])
        nature = str(cat.get("nature") or "")
        needs = str(cat.get("customer_needs") or "")
        lines.append(f"CAT category_id={cid} official_ordinal={ordn} name={cat['name']} ({cat['display_name_ml']})")
        lines.append(f"   meaning: {cat_hint.get(ordn, '')} | mapping_nature={nature} | caller_need={needs}")
        for s in tax["subs_by_cat"].get(cid, []):
            sid = int(s["id"])
            en = str(s.get("display_name_en") or s.get("name_en"))
            ml = _sub_ml_label(s, cat.get("display_name_ml", ""), ordn)
            extra = ""
            if en in SUB_CLARIFICATION_ML and ml != SUB_CLARIFICATION_ML[en]:
                extra = f" — {SUB_CLARIFICATION_ML[en]}"
            lines.append(f"   SUB subcategory_id={sid} | {en} | Malayalam: {ml}{extra}")
    return "\n".join(lines)


def classify_by_llm(conn: Any, tax: dict[str, Any], ai: Any, text: str, *, context_hint: str = "") -> dict[str, Any] | None:
    """Run LLM classification against full Master Mapping taxonomy.

    Returns one of:
      {"outcome": "matched", "category": cat_dict, "subcategory": sub_dict_or_None, "provider": str, "confidence": float}
      {"outcome": "unclear"}  # LLM successfully ran and said text is not a clear electricity issue yet
      None                    # LLM unavailable / failed / hallucinated IDs -> caller may fall back to keyword rules
    """
    if not llm_classification_enabled(ai):
        return None
    text_clean = (text or "").strip()
    if not text_clean:
        return None

    catalogue = build_catalogue_text(tax, conn)
    allowed_cids = [int(c["id"]) for c in tax["categories"]]
    allowed_sids = [int(s["id"]) for s in tax["subs"]]

    pick = ai.llm_classify_issue(
        text_clean,
        catalogue_text=catalogue,
        allowed_category_ids=allowed_cids,
        allowed_subcategory_ids=allowed_sids,
        context_hint=context_hint,
    )
    if pick is None:
        # Exception/timeout/invalid JSON -> signal fallback (None), engine records honest reason
        return None

    cid = pick.get("category_id")
    sid = pick.get("subcategory_id")
    provider_label = str(pick.get("provider") or LLM_MODEL)

    # If LLM marked immediate danger & electricity emergency -> bind category 10 (workflow turns it into HUMAN_ESCALATION)
    if pick.get("is_immediate_emergency"):
        cat10 = tax["cats_by_ordinal"][10]
        sub10 = next(s for s in tax["subs_by_cat"][cat10["id"]] if s["is_placeholder"])
        return {
            "outcome": "matched", "category": dict(cat10), "subcategory": dict(sub10),
            "provider": provider_label, "confidence": float(pick.get("confidence") or 0.95),
        }

    if cid is None:
        return {"outcome": "unclear", "provider": provider_label}

    cat = tax["cats_by_id"].get(int(cid))
    if cat is None:
        return None

    # Resolve sub ONLY from Master Mapping DB rows; NEVER cross-bind a sub from another category.
    sub_db = None
    if sid is not None:
        row = next((s for s in tax["subs_by_cat"].get(int(cat["id"]), []) if int(s["id"]) == int(sid)), None)
        if row is not None:
            sub_db = dict(row)

    # Placeholder-only categories (10, 11, 15) have 1 placeholder sub each — bind directly like classify():
    subs_all = [dict(s) for s in tax["subs_by_cat"].get(int(cat["id"]), [])]
    placeholders = [s for s in subs_all if s.get("is_placeholder")]
    if placeholders and sub_db is None:
        sub_db = placeholders[0]
    # Single non-placeholder sub (cat 14 NEW CONNECTION) — safe to resolve directly:
    non_ph = [s for s in subs_all if not s.get("is_placeholder")]
    if sub_db is None and len(non_ph) == 1:
        sub_db = non_ph[0]

    # Extra safety: even if LLM returns cat 11 category with an imaginary sub, above fallback binds cat 11 placeholder,
    # and _advance_from_category_sub will still enforce hazard_risk_check (FOLLOW_UP) unless risk cleared.
    return {
        "outcome": "matched",
        "category": dict(cat),
        "subcategory": sub_db,
        "provider": provider_label,
        "confidence": float(pick.get("confidence") or 0.8),
    }
