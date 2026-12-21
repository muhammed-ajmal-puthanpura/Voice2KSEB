"""Lookup & formatting of verified official procedure references (Malayalam).

Guarantees:
- Only fees stored with fee_is_verified=1 are stated as fees; otherwise explicitly say
  exact charge must be confirmed with concerned KSEB office.
- Processing periods stated ONLY where processing_time_verified=1, otherwise say must
  confirm with KSEB office (user constraint: never invent processing periods).
- Always include source_url and last_verified_date in structured response/UI card.
- Always remind caller this prototype never submits an official application/complaint on KSEB portals.
"""

from __future__ import annotations

import json
import sqlite3
from typing import Any

FEE_UNVERIFIED_TEXT = "ഈ സേവനത്തിന്റെ കൃത്യ ഫീസ്/ചെലവ് ഔദ്യോഗിക പേജിൽ നിന്ന് ഞങ്ങൾ ഇവിടെ ഉറപ്പാക്കിയിട്ടില്ല — ബന്ധപ്പെട്ട KSEB സെക്ഷൻ ഓഫീസിൽ നിന്നോ ഔദ്യോഗിക ചാനലുകളിൽ നിന്നോ കൃത്യം ഉറപ്പാക്കേണ്ടത് അത്യാവശ്യമാണ്."
TIME_UNVERIFIED_TEXT = "കൃത്യ പ്രോസസ്സിങ്ങ് സമയം ഔദ്യോഗിക സെക്ഷൻ ഓഫീസിൽ നിന്ന് ഉറപ്പാക്കുക."

HONESTY_FOOTER_ML = (
    "ഓർക്കുക: ഇത് KSEB-ന്റെ ഔദ്യോഗിക സിസ്റ്റത്തിൽ നൽകുന്ന അപേക്ഷ അല്ലെങ്കിൽ പരാതി അല്ല. "
    "ഞങ്ങൾ ഇവിടെ ഗൈഡൻസ് കൊടുക്കുകയും നമ്മുടെ ഡെമോ ഡാറ്റാബേസിൽ ആവശ്യമെങ്കിൽ ഒരു ഗൈഡൻസ് കുറിപ്പ് മാത്രം സേവ് ചെയ്യുകയും ചെയ്യും."
)

CONSENT_POSITION_NOTE_ML = (
    "Master Mapping-ൽ ഈ ഉപവിഭാഗം ('സമ്മതം കൂടാതെ / അനുമതി കൂടാതെ' അല്ലെങ്കിൽ 'സ്ഥാനം മാറ്റല്' ബന്ധപ്പെട്ട പ്രത്യേക പ്രശ്നങ്ങൾ) "
    "നേരിട്ട് പരാതി ടിക്കറ്റ് ആയി രജിസ്റ്റർ ചെയ്യുന്ന Group A അല്ലെങ്കിൽ Group B-യിൽ ഉൾപ്പെടുത്തിയിട്ടില്ല — "
    "'Out of scope (inform & redirect)' ഗൈഡൻസ് വിഭാഗത്തിലാണ്. അതിനാൽ ഇവിടെ പരാതി ടിക്കറ്റ് റജിസ്റ്റർ ചെയ്യുന്നതു പകരം, "
    "സെക്ഷൻ ഓഫീസുമായി ബന്ധപ്പെട്ട് ഔദ്യോഗികമായി നടപടി എടുക്കാനുള്ള വഴി കാണിക്കുകയാണ്."
)

GENERAL_GUIDANCE_NOTE_ML = (
    "ഈ വിഭാഗം Master Mapping-ൽ നേരിട്ട് പരാതി ടിക്കറ്റ് രജിസ്റ്റർ ചെയ്യുന്ന Group A/B ക്ക് പുറത്തുള്ള "
    "ഗൈഡൻസ്-റീഡയറക്ട് വിഭാഗത്തിലാണ്. അതിനാൽ ഇവിടെ പരാതി ടിക്കറ്റ് റജിസ്റ്റർ ചെയ്യാതെ, ഔദ്യോഗിക ഫോം, ആവശ്യമായ രേഖകൾ, "
    "ഫീസ് വിവരം, ഔദ്യോഗിക ചാനലുകൾ എന്നിവയെക്കുറിച്ചുള്ള മാർഗനിർദ്ദേശം നൽകുകയാണ്."
)
def _to_int_or_none(v: Any) -> int | None:
    if v is None or v == "":
        return None
    return int(v)


def get_procedure_ref(conn: sqlite3.Connection, category_id: int, subcategory_id: int | None = None) -> dict | None:
    row = None
    if subcategory_id is not None:
        row = conn.execute(
            "SELECT * FROM official_procedure_references WHERE category_id=? AND subcategory_id=? LIMIT 1",
            (category_id, subcategory_id),
        ).fetchone()
    if row is None:
        row = conn.execute(
            "SELECT * FROM official_procedure_references WHERE category_id=? AND subcategory_id IS NULL ORDER BY id LIMIT 1",
            (category_id,),
        ).fetchone()
    if row is None:
        row = conn.execute(
            "SELECT * FROM official_procedure_references WHERE category_id=? ORDER BY id LIMIT 1",
            (category_id,),
        ).fetchone()
    if row is None:
        return None
    return decode_ref(dict(row))


def decode_ref(row: dict) -> dict:
    d = dict(row)
    d["documents"] = json.loads(d.get("documents_json") or "[]")
    d["steps"] = json.loads(d.get("steps_json") or "[]")
    return d


def build_guidance_bundle(conn: sqlite3.Connection, category: dict, subcategory: dict | None, context: dict | None = None) -> dict[str, Any]:
    context = context or {}
    cat_id = int(category["id"])
    sub_id = int(subcategory["id"]) if subcategory else None
    sub_clean = (subcategory["display_name_en"] if subcategory else "")
    sub_tier = (subcategory["tier"] if subcategory else "")

    ref = get_procedure_ref(conn, cat_id, sub_id)

    # Special handling for the 4 consent / position-change subcategories which have NO
    # dedicated subcategory_id procedure row (they are excluded from Group A/B in Excel).
    # Without this, get_procedure_ref falls back to a category channel row (subcategory_id IS NULL),
    # which talks about general fault reporting & consumer numbers.
    is_cp_topic = (
        sub_clean in (
            "LINE DRAWN WITHOUT PRIOR CONSENT",
            "POLE ERECTED WITHOUT PRIOR CONSENT",
            "S/W DRAWN WITHOUT PRIOR CONSENT",
            "STREET LIGHT POSITION CHANGE",
        )
    )
    if is_cp_topic:
        topic_overrides = {
            "LINE DRAWN WITHOUT PRIOR CONSENT": {
                "service_name_ml": "സമ്മതം കൂടാതെ വലിച്ച വൈദ്യുതി ലൈൻ (Prior Consent ഇല്ലാത്ത ലൈൻ)",
                "title_ml": "സമ്മതം കൂടാതെ വലിച്ച വൈദ്യുതി ലൈനെക്കുറിച്ചുള്ള വിവരം",
                "subject_ml": "അനുമതിയോ സമ്മതമോ ഇല്ലാതെ സ്ഥലത്തിലൂടെ അല്ലെങ്കിൽ സ്വത്തിലൂടെ വൈദ്യുതി ലൈൻ വലിച്ചിട്ടുണ്ട് എന്ന പ്രശ്നം",
                "help_ml": "സ്ഥലം പരിശോധിച്ച് എന്താണ് നടന്നത് എന്ന് കൃത്യമായി അറിയേണ്ടതിനാൽ, ഇത്തരം സംശയങ്ങൾ തൽസ്ഥലം പരിശോധന ആവശ്യമുള്ളവയാണ്.",
            },
            "POLE ERECTED WITHOUT PRIOR CONSENT": {
                "service_name_ml": "സമ്മതം കൂടാതെ നടപ്പുചെയ്ത പോൾ (Prior Consent ഇല്ലാത്ത പോൾ)",
                "title_ml": "സമ്മതം കൂടാതെ നടപ്പുചെയ്ത പോളിനെക്കുറിച്ചുള്ള വിവരം",
                "subject_ml": "സ്ഥലക്കാരുടെ അനുമതി കൂടാതെ സ്വത്ത്/ഒതുക്കം സ്ഥലത്ത് പോൾ നടപ്പുചെയ്തു എന്ന അഭിഭാഷ്യം",
                "help_ml": "പോളിന്റെ സ്ഥാനം, പരിസരത്തിന്റെ സ്ഥിതി എന്നിവ കാണാനും അധികാരികൾ പരിശോധിക്കാനും സ്ഥല നിരീക്ഷണം വേണ്ടതിനാൽ, നേരിട്ട് സെക്ഷൻ ഓഫീസിൽ ബന്ധപ്പെടേണ്ട വിഷയമാണ്.",
            },
            "S/W DRAWN WITHOUT PRIOR CONSENT": {
                "service_name_ml": "സമ്മതം കൂടാതെ വലിച്ച സർവീസ് വയർ (Service Wire Prior Consent ഇല്ലാതെ)",
                "title_ml": "സമ്മതം കൂടാതെ സർവീസ് വയർ വലിച്ചതിനെക്കുറിച്ചുള്ള വിവരം",
                "subject_ml": "അനുമതി കൂടാതെ വീട്ടിലേക്കോ കെട്ടിടത്തിലേക്കോ സർവീസ് വയർ വലിച്ചു എന്ന അഭിഭാഷ്യം",
                "help_ml": "സർവീസ് വയറിന്റെ സുരക്ഷിതത്വവും ഉടമസ്ഥാവകാശ സംബന്ധിയായ സംശയവും ബന്ധപ്പെട്ട സെക്ഷൻ ഓഫീസ് പരിശോധിക്കേണ്ട വിഷയം ആയതിനാൽ, ഡെമോ പരാതിയല്ല, ഓഫീസ് പരിശോധനയാണ് ആവശ്യം.",
            },
            "STREET LIGHT POSITION CHANGE": {
                "service_name_ml": "തെരുവ് വിളക്കിന്റെ സ്ഥാനം മാറ്റൽ (Street Light Position Change)",
                "title_ml": "തെരുവ് വിളക്കിന്റെ സ്ഥാനം മാറ്റുന്നത് സംബന്ധിച്ച വിവരം",
                "subject_ml": "നിലവിലുള്ള തെരുവ് വിളക്കിന്റെ സ്ഥാനം മാറ്റണം എന്ന അഭ്യർത്ഥന/ആവശ്യം",
                "help_ml": "തെരുവ് വിളക്കിന്റെ ക്രമീകരണവും സ്ഥാനം മാറ്റുന്നതും സെക്ഷൻ ഓഫീസിന്റെ പദ്ധതി പരിശോധനയ്‌ക്ക് വിധേയമാണ്.",
            },
        }
        spec = topic_overrides[sub_clean]
        ref = dict(ref or {})
        ref["service_name"] = sub_clean
        ref["service_name_ml"] = spec["title_ml"]
        ref["description_ml"] = (
            f"ഔദ്യോഗിക KSEB WSS ഫോമിൽ ഈ ഉപവിഭാഗത്തിന്റെ പേര് '{sub_clean}' എന്നാണ്. "
            + spec["subject_ml"] + "."
        )
        ref["eligibility_text"] = (
            "ഈ പ്രശ്നം ഒരു സ്ഥലത്തിന്റെ / സ്വത്തിന്റെ സംവിധാനവുമായി ബന്ധപ്പെട്ടത് ആയതിനാൽ, "
            "ആവശ്യമായ അർഹതയും ഔദ്യോഗിക ഫോം നിർദ്ദേശങ്ങളും ബന്ധപ്പെട്ട KSEB സെക്ഷൻ ഓഫീസിൽ നിന്ന് നേരിട്ട് ഉറപ്പാക്കേണ്ടതാണ്."
        )
        ref["application_requirements_text"] = (
            spec["help_ml"]
            + " ഈ ഗൈഡൻസ് വാങ്ങാൻ കൺസ്യൂമർ നമ്പർ പറയേണ്ടി വരില്ല; നമ്മുടെ ഡെമോ പ്ലാറ്റ്ഫോം ഇതിന് ടിക്കറ്റ് ഉണ്ടാക്കുന്നില്ല."
        )
        ref["documents"] = []
        ref["steps"] = [
            spec["subject_ml"] + " സംബന്ധിച്ച വിവരങ്ങൾ (സ്ഥാനത്തിന്റെ പേര്, ഏതു തരം പ്രശ്നമാണെന്ന്, ഏത് തീയതിയിലാണ് ശ്രദ്ധയിൽപ്പെട്ടത് എന്നിവ) പാകപ്പെടുത്തുക.",
            "ഔദ്യോഗിക KSEB ചാനലുകളിലൂടെയോ ഓഫീസിലോ ബന്ധപ്പെടുക: കേരളത്തിനുള്ളിൽ 1912 (മലയാളത്തിന് റെക്കോർഡ് സന്ദേശത്തിന് ശേഷം 19 ഡയൽ ചെയ്യുക), അല്ലെങ്കിൽ IVR/WhatsApp 9496001912.",
            "അന്ധസ്ഥ (Concerned) KSEB സെക്ഷൻ ഓഫീസിൽ നേരിട്ട് എഴുതിത്തയ്യാറാക്കിയ അഭ്യർത്ഥനയും സ്ഥല വിവരങ്ങളും നൽകി, അവർ നിർദ്ദേശിക്കുന്ന ഔദ്യോഗിക ഫോം/നടപടി പിന്തുടരുക.",
        ]
        ref["office_contact_info"] = "Concerned KSEB Section Office | KSEB 1912 (Malayalam: press 19) | 9496001912 (IVR & WhatsApp)"

    if ref is None:
        ref = {
            "service_name": category["name"],
            "service_name_ml": category["display_name_ml"],
            "description_ml": category.get("customer_needs") or "",
            "eligibility_text": "",
            "application_requirements_text": category.get("documents_text") or "",
            "documents": [],
            "online_available": 1,
            "portal_url": "https://wss.kseb.in/",
            "office_contact_info": "1912 (Kerala toll-free) / 0471-2555544 / 9496001912 (IVR & WhatsApp) / Concerned KSEB Section Office",
            "steps": [],
            "fee_text": "",
            "fee_is_verified": 0,
            "processing_time_text": "",
            "processing_time_verified": 0,
            "source_url": "https://wss.kseb.in/selfservices/showAnonymousComplaint.do",
            "source_label": "KSEB WSS",
            "last_verified_date": "2026-09-22",
            "verify_notes": "",
        }

    # Docs override from workflow rule doc_guidance_json when subcategory-specific (e.g. METER consent notes)
    docs = ref["documents"] or []

    # Fee: ONLY verified values, else honest unverified statement
    if ref.get("fee_is_verified") and ref.get("fee_text"):
        fee_spoken_ml = "ഔദ്യോഗിക വെബ്സൈറ്റിൽ ലിസ്റ്റ് ചെയ്തിരിക്കുന്ന ഫീസ് വിശദാംശങ്ങൾ സ്ക്രീനിൽ കാണാം: " + _ml_fee_speak(ref["fee_text"])
        fee_is_verified = True
        fee_text_ui = ref["fee_text"]
    else:
        fee_spoken_ml = FEE_UNVERIFIED_TEXT
        fee_text_ui = FEE_UNVERIFIED_TEXT
        fee_is_verified = False

    # Processing time: ONLY verified
    if ref.get("processing_time_verified") and ref.get("processing_time_text"):
        proc_time_ml = "ഔദ്യോഗിക വെബ്സൈറ്റിൽ പറയുന്ന സമയപരിധി കാണാം സ്ക്രീനിൽ — " + ref["processing_time_text"]
        proc_time_ui = ref["processing_time_text"]
        proc_ver = True
    else:
        proc_time_ml = TIME_UNVERIFIED_TEXT
        proc_time_ui = TIME_UNVERIFIED_TEXT
        proc_ver = False

    # Summary spoken response (kept concise for voice, structured details on screen)
    desc_ml = ref["description_ml"] or (category.get("customer_needs") or "")
    steps = ref["steps"] or []

    # Build step-by-step short spoken summary (first 2 crisp steps + official channel info; full list in UI)
    short_steps_ml = " ".join(steps[:2]) if steps else ""

    consumer_note = ""
    if subcategory and subcategory["consumer_number_required"]:
        consumer_note = "ഔദ്യോഗിക പട്ടിക അനുസരിച്ച് ഈ ഉപവിഭാഗത്തിന് കൺസ്യൂമർ നമ്പർ നിർബന്ധമാണ് (yes)."
    elif subcategory and not subcategory["consumer_number_required"] and sub_clean:
        consumer_note = "ഔദ്യോഗിക പട്ടിക അനുസരിച്ച് ഈ ഉപവിഭാഗത്തിന് കൺസ്യൂമർ നമ്പർ നിർബന്ധമല്ല (no)."

    docs_intro = ""
    if docs:
        doc_count = len(docs)
        first_doc_name = docs[0].get("name_ml") or docs[0].get("name")
        docs_intro = f"മുഖ്യമായ രേഖ: {first_doc_name}" + (f" എന്നിവയുൾപ്പെടെ മറ്റ് രേഖകൾ ആവശ്യം വരാം (മൊത്തം {doc_count} വിഭാഗങ്ങൾ). വിശദവിവരങ്ങൾ സ്ക്രീനിൽ വായിക്കാം." if doc_count > 1 else " — വിശദവിവരങ്ങൾ സ്ക്രീനിൽ വായിക്കാം.")
    else:
        docs_intro = ref.get("application_requirements_text") or "പ്രത്യേക രേഖകളൊന്നും വൻ അളവിൽ ആവശ്യമില്ലാത്തതാണ് — എന്നാൽ ആവശ്യമുള്ള അപേക്ഷാ നമ്പറുകൾ സൂക്ഷിക്കുക."

    # Build spoken reply — clear, friendly Malayalam, avoids reading URLs verbatim (links shown on screen)
    spoken_parts = []
    if sub_tier.startswith("Out of scope"):
        is_cp = ("CONSENT" in sub_clean) or ("POSITION CHANGE" in sub_clean)
        spoken_parts.append(CONSENT_POSITION_NOTE_ML if is_cp else GENERAL_GUIDANCE_NOTE_ML)
    spoken_parts.append(f"താങ്കൾ ചോദിച്ചത് {ref['service_name_ml']} സംബന്ധിച്ചതാണ്. {desc_ml}")
    if consumer_note and ("കൺസ്യൂമർ നമ്പർ" not in desc_ml and "Consumer No" not in desc_ml):
        spoken_parts.append(consumer_note)
    spoken_parts.append(docs_intro)
    spoken_parts.append(fee_spoken_ml)
    if category["handler_type"] == "service_application" or category["group_code"] == "E":
        spoken_parts.append("സാധാരണയായി ഇത് അപേക്ഷ അല്ലെങ്കിൽ ഔദ്യോഗിക അപേക്ഷ നൽകിയതിനുശേഷമുള്ള പരാതി ആയതിനാൽ, KSEB ന്റെ ഔദ്യോഗിക വെബ് സെൽഫ് സർവീസ് പോർട്ടൽ അല്ലെങ്കിൽ അന്ധസ്ഥ സെക്ഷൻ ഓഫീസിൽ തന്നെ ഔദ്യോഗികമായി സമർപ്പിക്കേണ്ടതാണ്.")
    spoken_parts.append(
        "KSEB-ന്റെ ഔദ്യോഗിക ചാനൽ ആയി 1912 (കേരളത്തിനുള്ളിൽ ടോൾ ഫ്രീ — റെക്കോർഡ് ചെയ്ത സന്ദേശത്തിന് ശേഷം 19 ഡയൽ ചെയ്താൽ ജീവനക്കാരനുമായി സംസാരിക്കാം), "
        "9496001912 (IVR അല്ലെങ്കിൽ വാട്ട്സാപ്പ്) അല്ലെങ്കിൽ അന്ധസ്ഥ സെക്ഷൻ ഓഫീസ് ഉപയോഗിക്കാം. വെബ് പോർട്ടലിന്റെ ലിങ്ക് സ്ക്രീനിൽ ഉണ്ട്."
    )
    spoken_parts.append(HONESTY_FOOTER_ML)
    spoken_parts.append("താങ്കളുടെ വിവരങ്ങൾ നമ്മുടെ ഗൈഡൻസ് റെക്കോർഡ് ആയി സേവ് ചെയ്യട്ടെ? അതെങ്കിൽ 'ശരി' എന്ന് പറയുക.")

    spoken_full = " ".join(p for p in spoken_parts if p).strip()
    while "  " in spoken_full:
        spoken_full = spoken_full.replace("  ", " ")

    # Full procedure summary Malayalam text stored in guidance_records
    proc_summary_ml = "\n".join(
        [
            desc_ml,
            f"അർഹത: {ref.get('eligibility_text') or '—'}",
            f"ആവശ്യകതകൾ: {ref.get('application_requirements_text') or '—'}",
            f"സ്റ്റെപ്പുകൾ: {' '.join(f'({i+1}) {s}' for i, s in enumerate(steps))}" if steps else "സെക്ഷൻ ഓഫീസ്/WSS-ൽ ഫോം നൽകുക.",
            f"ഫീസ്: {fee_text_ui}",
            f"പ്രോസസ്സിങ്ങ് സമയം: {proc_time_ui}",
            HONESTY_FOOTER_ML,
        ]
    )

    # For privacy/guidance accuracy, never say official application was submitted
    official_channel_summary = (
        f"{ref.get('office_contact_info', '')} | Portal: {ref.get('portal_url') or 'https://wss.kseb.in/'} | Source: {ref.get('source_url', '')} (last verified: {ref.get('last_verified_date', '')})"
    )

    return {
        "subcategory_official_name": sub_clean if (subcategory and not subcategory["is_placeholder"]) else "",
        "consumer_number_required_on_official_form": bool(subcategory["consumer_number_required"]) if subcategory else False,
        "service_name": ref["service_name"],
        "service_name_ml": ref["service_name_ml"],
        "description_ml": desc_ml,
        "eligibility_text": ref.get("eligibility_text", ""),
        "requirements_text": ref.get("application_requirements_text", ""),
        "consumer_number_rule_note_ml": consumer_note,
        "documents": docs,
        "online_available": ref.get("online_available"),
        "portal_url": ref.get("portal_url") or "https://wss.kseb.in/",
        "office_contact_info": ref.get("office_contact_info", ""),
        "steps": steps,
        "fee_text": fee_text_ui,
        "fee_is_verified": fee_is_verified,
        "processing_time_text": proc_time_ui,
        "processing_time_verified": proc_ver,
        "source_url": ref["source_url"],
        "source_label": ref.get("source_label", ""),
        "last_verified_date": ref["last_verified_date"],
        "verify_notes": ref.get("verify_notes", ""),
        "spoken_reply_ml": spoken_full[:2600],
        "procedure_summary_ml": proc_summary_ml,
        "official_channel_summary": official_channel_summary,
        "honesty_footer_ml": HONESTY_FOOTER_ML,
        "is_out_of_scope_subcat": sub_tier.startswith("Out of scope"),
        "ui_note_ml": (CONSENT_POSITION_NOTE_ML if (("CONSENT" in sub_clean) or ("POSITION CHANGE" in sub_clean)) else GENERAL_GUIDANCE_NOTE_ML) if sub_tier.startswith("Out of scope") else "",
    }


def _ml_fee_speak(fee_text: str) -> str:
    """Replace long URLs inside fee text with a Malayalam reference phrase so TTS doesn't spell URLs."""
    import re
    cleaned = re.sub(r"https?://\S+", "ഔദ്യോഗിക കെ എസ് ഇ ബി വെബ്സൈറ്റ്", fee_text)
    cleaned = cleaned.replace("Rs ", "രൂപ ").replace("Rs.", "രൂപ")
    return cleaned
