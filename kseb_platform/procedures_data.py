"""Verified Official Procedure Knowledge Base data (Malayalam explanations).

Strict honesty rules:
- Fees stated ONLY where read from official KSEB / WSS pages or official Schedule of
  Miscellaneous Charges PDF (and source_url + last_verified_date are recorded).
- Facts from the user's Master Mapping workbook are attributed to the WSS complaint
  form source URL (retrieved 22-Sep-2026 per Master Mapping README).
- Items on Sheet 6 ("Verify with KSEB") such as meter-testing fee, service-wire charges,
  streetlight KSEB vs Panchayat responsibility are explicitly marked as needing
  confirmation with the KSEB section office — never stated as fact.
"""

from __future__ import annotations

from typing import Any
from .config import MAPPING_SOURCE_DATE, VERIFIED_DATE_TODAY

WSS_FORM = "https://wss.kseb.in/selfservices/showAnonymousComplaint.do"
WSS_HOME = "https://wss.kseb.in/"
WSS_NC = "https://wss.kseb.in/selfservices/ncsLogin.do"
WSS_OC = "https://wss.kseb.in/selfservices/ownershipChange"
WSS_LOAD = "https://wss.kseb.in/selfservices/otherServices"
WSS_TARIFF = "https://wss.kseb.in/selfservices/otherServices?csId=9"
WSS_METER_SHIFT = "https://wss.kseb.in/selfservices/otherServices?csId=14"
WSS_MOBILE = "https://wss.kseb.in/selfservices/registermobile"
WSS_FORMS = "https://wss.kseb.in/selfservices/ncForms"
WSS_MISC_PDF = "https://wss.kseb.in/selfservices/resources/forms/misc_charges.pdf"
WSS_SADS = "https://wss.kseb.in/selfservices/showAnonymousComplaint.do?intialType=8289fe61-b633-43d3-8e0b-135248b45627"
KSEB_MILESTONES = "https://kseb.in/milestones"
KSEB_24X7 = "https://kseb.in/index.php?Itemid=650&id=57&lang=en&option=com_content&view=article"
EKIRAN_SOLAR = "https://ekiran.kseb.in/"
TODAY = VERIFIED_DATE_TODAY
MAP_DATE = MAPPING_SOURCE_DATE

ID_DOCS_EN = "Electoral ID card / Passport / Driving Licence / Ration Card / Government photo ID card / PAN Card / Aadhaar Card / Photo Identity Certificate from Panchayat or Municipality or Municipal Corporation"
ID_DOC_ITEM = {
    "name": ID_DOCS_EN,
    "name_ml": "ഐഡന്റിറ്റി പ്രൂഫ് — വോട്ടർ ഐഡി, പാസ്പോർട്ട്, ഡ്രൈവിംഗ് ലൈസൻസ്, റേഷൻ കാർഡ്, സർക്കാർ ഫോട്ടോ ഐഡി, പാൻ കാർഡ്, ആധാർ, അല്ലെങ്കിൽ പഞ്ചായത്ത്/മുനിസിപ്പാലിറ്റിയുടെ ഫോട്ടോ ഐഡന്റിറ്റി സർട്ടിഫിക്കറ്റ് (ഇവയിൽ ഏതെങ്കിലും ഒന്ന്)",
    "purpose_ml": "അപേക്ഷകന്റെ തിരിച്ചറിയൽ ഉറപ്പാക്കാൻ.",
    "why_ml": "കെ എസ് ഇ ബി ആധികാരിക പട്ടികയിലുള്ള ഔദ്യോഗിക ഐഡന്റിറ്റി പ്രൂഫാണ് ഇത്.",
    "how_ml": "കൈവശം ഉള്ള ഏതെങ്കിലും ഒന്നിന്റെ മൂല്യനിർണ്ണയം ചെയ്യാവുന്ന പകർപ്പ് സജ്ജമാക്കുക.",
    "where_ml": "ഔദ്യോഗിക WSS പോർട്ടൽ അല്ലെങ്കിൽ അന്ധസ്ഥ സെക്ഷൻ ഓഫീസിൽ.",
}

OWNER_PROOF_ITEM = {
    "name": "Ownership / Occupancy Proof (list per official WSS page)",
    "name_ml": "വാട്ടോ മറ്റു സ്വത്തവകാശം അല്ലെങ്കിൽ അധികാരം തെളിയിക്കുന്ന രേഖ — നഗരസഭ/മുനിസിപ്പാലിറ്റി/പഞ്ചായത്തിന്റെ ഓണർഷിപ്പ് സർട്ടിഫിക്കറ്റ്, വരുമാന വകുപ്പിന്റെ പൊസ്ഷൻ സർട്ടിഫിക്കറ്റ്, അംഗീകൃത ടൈറ്റിൽ ഡീഡ് പകർപ്പ്, കഴിഞ്ഞ ഒരു വർഷത്തിനുള്ളിൽ നൽകിയ ഭൂവിളവ കൈക്കൂലി (ലാൻഡ് ടാക്സ് രസീത്), അല്ലെങ്കിൽ ഓക്കുപൻസി സർട്ടിഫിക്കറ്റ്",
    "purpose_ml": "സ്ഥലത്തിന്റെയും കെട്ടിടത്തിന്റെയും സ്വത്തവകാശം അല്ലെങ്കിൽ വസനം തെളിയിക്കാൻ.",
    "why_ml": "ബന്ധപ്പെട്ട സ്ഥലത്ത് കണക്ഷൻ അനുവദിക്കാനോ പേരുമാറ്റാനോ അർഹത ഉണ്ടെന്ന് ഉറപ്പാക്കാൻ.",
    "how_ml": "ബന്ധപ്പെട്ട പഞ്ചായത്ത്/മുനിസിപ്പാലിറ്റി/വരുമാന വകുപ്പ് ഓഫീസിൽ നിന്നോ രജിസ്ട്രേഷൻ രേഖകളിൽ നിന്നോ ലഭിക്കും.",
    "where_ml": "ഔദ്യോഗിക WSS പോർട്ടൽ അല്ലെങ്കിൽ അന്ധസ്ഥ സെക്ഷൻ ഓഫീസ്.",
}

GENERAL_STEPS_ML = [
    "കൺസ്യൂമർ വെബ് സെൽഫ് സർവീസ് (WSS) പോർട്ടൽ അല്ലെങ്കിൽ ബന്ധപ്പെട്ട കെ എസ് ഇ ബി സെക്ഷൻ ഓഫീസ് എന്നിവയിലൂടെ മാത്രമേ ഔദ്യോഗിക അപേക്ഷ സമർപ്പിക്കൂ.",
    "സംബന്ധിച്ച ഉപവിഭാഗത്തിനുള്ള ഔദ്യോഗിക അപേക്ഷാഫോം പൂരിപ്പിക്കുകയും ആവശ്യമായ രേഖകൾ അപ്‌ലോഡ് ചെയ്യുക അല്ലെങ്കിൽ ഓഫീസിൽ നൽകുകയും ചെയ്യുക.",
    "സെക്ഷൻ ഓഫീസിലെ ജീവനക്കാർ അപേക്ഷയും രേഖകളും പരിശോധിച്ച് ആവശ്യമെങ്കിൽ സൈറ്റ് ഇൻസ്പെക്ഷൻ നടത്തും.",
    "സെർക്കാർ ഓഫീസിൽ നിന്ന് ലഭിക്കുന്ന ഡിമാന്റ് നോട്ട് (Estimate/Demand Note) കൂടിയാൽ ഔദ്യോഗിക ചാനലിലൂടെ തുക അടയ്ക്കുക.",
    "ഓഫീസിൽ അപേക്ഷ സ്വീകരിച്ചുകഴിഞ്ഞാൽ ലഭിക്കുന്ന ഔദ്യോഗിക അപേക്ഷ റഫറൻസ്/റസീക്ക് സൂക്ഷിക്കുക.",
]


def _new_conn_docs():
    return [
        ID_DOC_ITEM,
        OWNER_PROOF_ITEM,
        {
            "name": "No Objection Certificate (NOC) from owner (for tenants/occupiers)",
            "name_ml": "നോ ഒബ്ജക്ഷൻ സർട്ടിഫിക്കറ്റ് (NOC) — വീടോ സ്ഥലമോ വാടകയ്ക്ക് എടുത്തിട്ടുണ്ടെങ്കിൽ ഉടമസ്ഥന്റെ അനുമതി രേഖ",
            "purpose_ml": "സ്ഥലത്തിന്റെ ഉടമസ്ഥന്റെ സമ്മതം ഉറപ്പാക്കാൻ.",
            "why_ml": "ഉടമസ്ഥൻ അല്ലാത്ത ആളാണ് അപേക്ഷകൻ എന്ന സ്ഥിതിയിൽ ഔദ്യോഗിക പേജിൽ ഇത് ആവശ്യമായി പറയുന്നു.",
            "how_ml": "സ്ഥലത്തിന്റെ ഉടമസ്ഥന്റെ ഒപ്പുമായി ലഘുലേഖ അല്ലെങ്കിൽ സ്റ്റാമ്പ് പേപ്പറിൽ ഒരുക്കാം.",
            "where_ml": "അപേക്ഷയുടെ ഭാഗമായി സെക്ഷൻ ഓഫീസ്/WSS-ൽ സമർപ്പിക്കുക.",
        },
    ]


OWNER_DOCS = [
    ID_DOC_ITEM,
    {
        "name": "Ownership certificate of building / Land possession certificate / Attested title deed / Land tax receipt (within 1 year) / Occupancy certificate / Valid lease agreement with lessor ownership proof",
        "name_ml": "സ്വത്തവകാശ രേഖ അല്ലെങ്കിൽ വാടകപ്പറ്റമായി ഇട്ടിട്ടുണ്ടെങ്കിൽ വാലിഡ് വാടക റെക്കോർഡും ഉടമയുടെ സ്വത്തവകാശ രേഖയും, അല്ലെങ്കിൽ മരണം മൂലമുള്ള മാറ്റമായെങ്കിൽ വസീയത്ത് / സെക്സഷൻ സർട്ടിഫിക്കറ്റ് / ലീഗൽ ഹെയർഷിപ് സർട്ടിഫിക്കറ്റ് മുതലായവ",
        "purpose_ml": "പുതിയ ഉടമസ്ഥൻ/ഉപയോഗിച്ച് കൊണ്ടിരിക്കുന്നയാളുടെ അവകാശം തെളിയിക്കാൻ.",
        "why_ml": "ഔദ്യോഗിക Ownership Change പേജിൽ ആവശ്യപ്പെടുന്ന രേഖകളാണ് ഇത്.",
        "how_ml": "പഞ്ചായത്ത്/മുനിസിപ്പാലിറ്റി, റവന്യൂ ഓഫീസ്, കോടതി/ലീഗൽ ഹെയർ ഡോക്യുമെന്റ്സ് എന്നിവിടങ്ങളിൽ നിന്ന് ലഭിക്കും.",
        "where_ml": "WSS Ownership Change പേജ് അല്ലെങ്കിൽ സെക്ഷൻ ഓഫീസ്.",
    },
]


LOAD_CHANGE_DOCS = [
    ID_DOC_ITEM,
    {
        "name": "Work completion certificate and Test report from licensed electric contractor",
        "name_ml": "ലൈസൻസ് ഉള്ള ഇലക്ട്രിക്കൽ കോൺട്രാക്ടറുടെ വർക്ക് കംപ്ലീഷൻ സർട്ടിഫിക്കറ്റും ടെസ്റ്റ് റിപ്പോർട്ടും",
        "purpose_ml": "പുതിയ ലോഡിന് വീട്ടിലെ വയറിങ്ങ് സുരക്ഷിതമാണെന്ന് ഉറപ്പാക്കാൻ.",
        "why_ml": "WSS Load Change പേജിൽ അവശ്യപ്പെടുന്ന ഔദ്യോഗിക രേഖയാണ് ഇത്.",
        "how_ml": "ലൈസൻസുള്ള ഇലക്ട്രിക്കൽ കോൺട്രാക്ടറെ അഭ്യർത്ഥിച്ച് പരിശോധനക്ക് ശേഷം ഒരുക്കാൻ പറയുക.",
        "where_ml": "അപേക്ഷയോടൊപ്പം സെക്ഷൻ ഓഫീസിൽ അല്ലെങ്കിൽ WSS-ൽ സമർപ്പിക്കുക.",
    },
    {
        "name": "Sketch showing the load (and load schedule)",
        "name_ml": "ലോഡിന്റെ സ്കെച്ച് (വീട്ടിലെ ലോഡ് വിതരണ ചിത്രം)",
        "purpose_ml": "എങ്ങനെയാണ് ലോഡ് വ്യവസ്ഥ ചെയ്തിരിക്കുന്നത് എന്ന് അറിയാൻ.",
        "why_ml": "WSS Load Change പേജിൽ ഔദ്യോഗികമായി പട്ടികപ്പെടുത്തിയിട്ടുണ്ട്.",
        "how_ml": "കോൺട്രാക്ടർ/ടെക്നീഷ്യൻ സഹായത്തോടെ ലോഡ് സ്ഥലങ്ങളുടെ ലളിതമായ നക്ഷത്ര/ചിത്രം ഒരുക്കുക.",
        "where_ml": "WSS Load Change അല്ലെങ്കിൽ സെക്ഷൻ ഓഫീസ്.",
    },
]

TARIFF_DOCS = [
    ID_DOC_ITEM,
    {
        "name": "Tariff-specific supporting documents (e.g., owner NOC for rented LT IA residential premises; Tourism Dept approval for Home Stay; Society/Trust certificates for LT VI B/D; Agriculture Dept certificate/undertaking for LT V A; Punja/Kole special officer authorisation & pumping NOC for LT V B)",
        "name_ml": "തിരഞ്ഞെടുക്കുന്ന ടാരിഫ് വകുപ്പിന് അനുസരിച്ചുള്ള പ്രൂഫ് — ഉദാഹരണത്തിന് വാടക വീടായെങ്കിൽ ഉടമയുടെ NOC, ഹോംസ്റ്റേ ആയെങ്കിൽ ടൂറിസം വകുപ്പിന്റെ അനുമതി, കൃഷി ആവശ്യത്തിനുള്ളതാണെങ്കിൽ കൃഷി വകുപ്പിന്റെ സർട്ടിഫിക്കറ്റ് അല്ലെങ്കിൽ ഉണ്ടാക്കൽ",
        "purpose_ml": "വൈദ്യുതി ഉപയോഗരീതി ഏത് ടാരിഫ് വിഭാഗത്തിൽ പെടുന്നു എന്ന് തെളിയിക്കാൻ.",
        "why_ml": "കൃത്യം ഏതെങ്കിലും പ്രൂഫാണ് ആവശ്യമെന്നത് കേസ് ടു കേസ് (LT I, LT IA, LT V A/V B, LT VI B/D മുതലായവ) അനുസരിച്ച് വ്യത്യാസപ്പെടുന്നു.",
        "how_ml": "ബന്ധപ്പെട്ട വകുപ്പ്/ഉടമസ്ഥൻ/പഞ്ചായത്ത് എന്നിവിടങ്ങളിൽ നിന്ന് ലഭ്യമാക്കുക.",
        "where_ml": "WSS Tariff Change പേജ് (csId=9) അല്ലെങ്കിൽ അന്ധസ്ഥ സെക്ഷൻ ഓഫീസ്.",
    },
]

METER_SHIFT_DOCS = [
    ID_DOC_ITEM,
    {
        "name": "Test cum Completion certificate issued by a licensed contractor",
        "name_ml": "ലൈസൻസ് ഉള്ള കോൺട്രാക്ടറുടെ ടെസ്റ്റ്-കം-കംപ്ലീഷൻ സർട്ടിഫിക്കറ്റ്",
        "purpose_ml": "മീറ്റർ മാറ്റുന്ന പുതിയ സ്ഥലത്തെ ഇൻസ്റ്റലേഷൻ സുരക്ഷിതമാണെന്ന് ഉറപ്പാക്കാൻ.",
        "why_ml": "WSS Meter Shifting പേജിൽ അനിവാര്യമായി ചോദിക്കുന്നു.",
        "how_ml": "ലൈസൻസ് ഉള്ള ഇലക്ട്രിക്കൽ കോൺട്രാക്ടർ ഫോം പൂരിപ്പിച്ച് ഒപ്പിട്ട് നൽകും.",
        "where_ml": "WSS Meter Shifting (csId=14) അല്ലെങ്കിൽ സെക്ഷൻ ഓഫീസ്.",
    },
    {
        "name": "Sketch showing the present and proposed location",
        "name_ml": "മീറ്ററിന്റെ ഇപ്പോഴുള്ള സ്ഥലവും മാറ്റേണ്ട സ്ഥലവും കാണിക്കുന്ന സ്കെച്ച്",
        "purpose_ml": "പഴയതും പുതിയതുമായ സ്ഥലങ്ങൾ തിരിച്ചറിയാൻ.",
        "why_ml": "ഔദ്യോഗിക Meter Shifting പേജിലെ രേഖാ ആവശ്യമാണ്.",
        "how_ml": "രണ്ട് സ്ഥലവും കാണിക്കുന്ന ലളിതമായ ഡയഗ്രാം ഒരുക്കുക.",
        "where_ml": "WSS Meter Shifting (csId=14) അല്ലെങ്കിൽ സെക്ഷൻ ഓഫീസ്.",
    },
]

DOC_CONFIRM_NOTE = "ചില അവസരങ്ങളിൽ ഓഫീസ് ഇൻസ്പെക്ഷൻ സമയത്ത് യഥാർത്ഥ രേഖകളും കൂടി പരിശോധിച്ചേക്കാം; കൃത്യം ഏത് രേഖ ഉണ്ട് എന്ന് ബന്ധപ്പെട്ട സെക്ഷൻ ഓഫീസിൽ നിന്ന് ഉറപ്പാക്കുക."


PROCEDURE_OVERRIDES: dict[int, dict[str, Any]] = {
    13: {  # SERVICE AT DOORSTEPS
        "docs": [],
        "subcat_docs": {
            "OWNERSHIP CHANGE": OWNER_DOCS,
            "CONNECTED LOAD CHANGE": LOAD_CHANGE_DOCS,
            "TARIFF CHANGE": TARIFF_DOCS,
            "METER SHIFTING": METER_SHIFT_DOCS,
            "PHASE CONVERSION": [
                {
                    "name": "Common form for Phase Conversion / Meter Shifting / Tariff Change (as listed on WSS Forms page)",
                    "name_ml": "ഫേസ് കൺവേർഷനുള്ള ഔദ്യോഗിക അപേക്ഷാഫോം (WSS ഫോംസിൽ Phase Conversion, Meter Shifting, Tariff Change എന്നിവയ്ക്ക് ഒരേ കോമൺ ഫോം ചേർത്തിട്ടുണ്ട്)",
                    "purpose_ml": "സിംഗിൾ ഫേസ് മുതൽ ത്രീ ഫേസ് അല്ലെങ്കിൽ തിരിച്ച് പോളിറ്റിക്കൽ മാറ്റത്തിനുള്ള ഔദ്യോഗിക അപേക്ഷ രൂപം.",
                    "why_ml": "ഔദ്യോഗിക WSS 'Forms & Other Information' പേജിൽ ഈ കോമൺ ഫോം ലിസ്റ്റ് ചെയ്തിട്ടുണ്ട്.",
                    "how_ml": "WSS ഫോംസിൽ നിന്നോ സെക്ഷൻ ഓഫീസിൽ നിന്നോ ഫോം ലഭ്യമാക്കുക; ടെസ്റ്റ് റിപ്പോർട്ട്/കോൺട്രാക്ടർ സർട്ടിഫിക്കറ്റ് ആവശ്യമാണോ എന്ന് ഓഫീസിൽ ഉറപ്പാക്കുക.",
                    "where_ml": "സെക്ഷൻ ഓഫീസ് അല്ലെങ്കിൽ WSS (ലോഗിൻ ആവശ്യമുള്ളതായേക്കാം).",
                    "source_url": WSS_FORMS,
                }
            ],
        },
    },
    14: {
        "docs": _new_conn_docs(),
    },
    15: {
        "docs": [
            ID_DOC_ITEM,
            {
                "name": "Proof of correct data (per Master Mapping: 'proof of correct data; identity')",
                "name_ml": "തിരുത്തേണ്ട പേര് അല്ലെങ്കിൽ വിലാസത്തിന്റെ തെളിവ് (ഉദാഹരണത്തിന് ഫസ്റ്റ് ടാക്സ് രസീത്, ആധാർ/വോട്ടർ ഐഡി, പഞ്ചായത്ത് സർട്ടിഫിക്കറ്റ് മുതലായവ — ഏത് തിരുത്തലാണെന്നതിന് അനുസരിച്ച് ഓഫീസ് നിർദേശിക്കും)",
                "purpose_ml": "KSEB റെക്കോർഡിൽ ഉണ്ടായിരിക്കേണ്ട ശരിയായ വിവരത്തിന്റെ തെളിവ്.",
                "why_ml": "Master Mapping-ൽ DATA CORRECTION-ന് 'proof of correct data; identity' എന്ന് ഔദ്യോഗിക തിരിച്ചറിയൽ ആവശ്യമായി കാണിക്കുന്നതിനാലാണ്.",
                "how_ml": "തിരുത്തേണ്ട വിവരത്തിന്റെ ആധികാരിക കോപ്പി ഒരുക്കുക.",
                "where_ml": "അന്ധസ്ഥ സെക്ഷൻ ഓഫീസ് അല്ലെങ്കിൽ WSS ഫോം.",
            },
        ]
    },
    16: {
        "docs": [
            {
                "name": "Solar application reference & relevant payment receipts (per Master Mapping)",
                "name_ml": "സോളാർ അപേക്ഷാ റഫറൻസ് നമ്പർ, അപേക്ഷയ്‌ക്ക് നൽകിയ റസീക്കുകൾ (റീഫണ്ട്/രജിസ്ട്രേഷൻ ഫീസ് റീഫണ്ട് വേണമെങ്കിൽ പേയ്മെന്റ് സാക്ഷ്യങ്ങൾ)",
                "purpose_ml": "നിലവിലുള്ള സോളാർ അപേക്ഷ ഏത് നമ്പറിലാണ് ഉള്ളത് എന്ന് കണ്ടെത്താൻ.",
                "why_ml": "Master Mapping-ൽ Solar Related പരാതികൾക്ക് Application reference, receipts മുതലായവ ആവശ്യമായി പറയുന്നു.",
                "how_ml": "സോളാർ അപേക്ഷ നൽകുമ്പോൾ ലഭിച്ച അപേക്ഷാഫോം അല്ലെങ്കിൽ ഔദ്യോഗിക വെബ്സൈറ്റിലെ അപേക്ഷാചരിത്രം പരിശോധിക്കുക.",
                "where_ml": "സെക്ഷൻ/ഡിവിഷൻ ഓഫീസ് അല്ലെങ്കിൽ WSS ഫോം.",
            },
            {
                "name": "Bank account details (only where refund is involved, per Master Mapping)",
                "name_ml": "റീഫണ്ട് വേണ്ടുന്ന പക്ഷം ബാങ്ക് അക്കൗണ്ട് വിവരങ്ങൾ (റീഫണ്ട്/ബാങ്ക് ട്രാൻസ്ഫർ ആവശ്യമുള്ളപ്പോൾ മാത്രം)",
                "purpose_ml": "ഔദ്യോഗിക റീഫണ്ട് പ്രക്രിയയ്ക്കായി അക്കൗണ്ട് വിവരങ്ങൾ ഉപയോഗിക്കാൻ.",
                "why_ml": "Master Mapping-ൽ റീഫണ്ട്/മുയീൻ ആവശ്യങ്ങൾക്ക് bank details എന്ന് സൂചിപ്പിച്ചിട്ടുണ്ട്.",
                "how_ml": "നിങ്ങളുടെ സ്വന്തം അക്കൗണ്ടിന്റെ പാസ്ബുക്ക് കോപ്പ് അല്ലെങ്കിൽ കാൻസൽഡ് ചെക്ക് (യഥാർത്ഥ ബാങ്ക് വിവരം മാത്രം, ഓട്ടിപി ഒരിക്കലും പങ്കിടരുത്).",
                "where_ml": "ബന്ധപ്പെട്ട സെക്ഷൻ അല്ലെങ്കിൽ ഡിവിഷൻ ഓഫീസ്.",
            },
        ]
    },
}


def build_procedure_references(conn) -> list[dict]:
    """Construct KB entries for all 19 categories and all guidance subtypes."""
    cats = {r["ordinal"]: dict(r) for r in conn.execute("SELECT * FROM complaint_categories").fetchall()}
    subs_by_cat: dict[int, list[dict]] = {}
    for r in conn.execute("SELECT * FROM complaint_subcategories ORDER BY ordinal").fetchall():
        subs_by_cat.setdefault(r["category_id"], []).append(dict(r))
    subs_by_name = {(r["name_en"], r["category_id"]): r for items in subs_by_cat.values() for r in items}

    def sid(cat_ord: int, sub_clean: str) -> int | None:
        cid = cats[cat_ord]["id"]
        for it in subs_by_cat.get(cid, []):
            if it["display_name_en"] == sub_clean:
                return it["id"]
        return None

    refs: list[dict] = []

    def add(
        key: str,
        cat_ord: int,
        sub_cat_id: int | None,
        service_name: str,
        service_name_ml: str,
        desc_ml: str,
        eligibility: str,
        req_text: str,
        docs: list[dict],
        online: int | None,
        portal: str,
        office_info: str,
        steps: list[str],
        fee_text: str = "",
        fee_is_verified: int = 0,
        processing_time_text: str = "",
        processing_time_verified: int = 0,
        source_url: str = WSS_FORM,
        source_label: str = "KSEB Web Self Service (wss.kseb.in) & Master Mapping",
        verified_date: str = TODAY,
        verify_notes: str = "",
    ) -> None:
        refs.append({
            "category_id": cats[cat_ord]["id"],
            "subcategory_id": sub_cat_id,
            "service_key": key,
            "service_name": service_name,
            "service_name_ml": service_name_ml,
            "description_ml": desc_ml,
            "eligibility_text": eligibility,
            "application_requirements_text": req_text,
            "documents": docs,
            "online_available": online,
            "portal_url": portal,
            "office_contact_info": office_info,
            "steps": steps,
            "fee_text": fee_text,
            "fee_is_verified": fee_is_verified,
            "processing_time_text": processing_time_text,
            "processing_time_verified": processing_time_verified,
            "source_url": source_url,
            "source_label": source_label,
            "last_verified_date": verified_date,
            "verify_notes": verify_notes,
        })

    human_channels_ml = (
        "നിങ്ങളുടെ പ്രശ്നം ഔദ്യോഗികമായി പരാതിയായി രജിസ്റ്റർ ചെയ്യാൻ KSEB ന്റെ ഔദ്യോഗിക ചാനലുകൾ ലഭ്യമാണ്: "
        "കേരളത്തിനുള്ളിൽ ടോൾ ഫ്രീ 1912 (റെക്കോർഡ് ചെയ്ത സന്ദേശം കേട്ടശേഷം 19 ഡയൽ ചെയ്താൽ കസ്റ്റമർ കെയർ റിപ്രസന്റേറ്റീവുമായി സംസാരിക്കാം), "
        "സംസ്ഥാനത്തിന് പുറത്തുനിന്ന് 0471-2555544, 9496001912 (IVR ഓട്ടോമാറ്റിക് രജിസ്ട്രേഷൻ / വാട്ട്സാപ്പ്), "
        "അല്ലെങ്കിൽ KSEB ന്റെ ഔദ്യോഗിക Web Self Service പോർട്ടൽ wss.kseb.in അല്ലെങ്കിൽ നിങ്ങളുടെ സെക്ഷൻ ഓഫീസ്."
    )

    # Categories 1..9: group A/B official KSEB channels & local prototype procedure
    for cat_ord in range(1, 10):
        cat = cats[cat_ord]
        note_extra = ""
        if cat_ord == 9:
            note_extra = (
                "സത്യം പറയാം: തെരുവ് വിളക്കുകളുടെ അറ്റകുറ്റപ്പണി ഏത് സ്ഥലത്ത് ആണ് KSEB ന്റെയും എവിടെയാണ് ഗ്രാമപഞ്ചായത്ത് അല്ലെങ്കിൽ മുനിസിപ്പാലിറ്റിയുടെയും "
                "ബാധ്യത എന്നത് പ്രദേശത്തിന് അനുസരിച്ച് വ്യത്യാസപ്പെട്ടേക്കാം — ഇത് KSEB സെക്ഷൻ ഓഫീസിലോ പഞ്ചായത്തിലോ നിന്ന് ഉറപ്പാക്കണം (Master Mapping VERIFY ആയിട്ടുള്ള ഐറ്റം)."
            )
        elif cat_ord == 5:
            note_extra = "സർവീസ് വയർ മാറിസ്ഥാപിക്കുമ്പോൾ നിരക്ക് ഈടാക്കുന്നുണ്ടോ എന്നത് Master Mapping-ൽ VERIFY എന്ന് രേഖപ്പെടുത്തിയിട്ടുള്ളത് കൊണ്ട് ഔദ്യോഗിക സെക്ഷൻ ഓഫീസിൽ നിന്ന് ഉറപ്പാക്കണം."
        elif cat_ord == 8:
            note_extra = "മീറ്റർ പരിശോധനയ്ക്ക് (Over Reading / Faulty Meter) പരിശോധന ഫീസ് ആവശ്യമാണോ എന്ന് Master Mapping-ൽ VERIFY ആയിട്ടാണ് കാണുന്നത് — ബന്ധപ്പെട്ട സെക്ഷൻ ഓഫീസിൽ ഉറപ്പാക്കുക."
        add(
            f"official_fault_channel_cat_{cat_ord}",
            cat_ord, None,
            f"Official KSEB reporting channels for {cat['name']}",
            cat["display_name_ml"] + " — ഔദ്യോഗിക റിപ്പോർട്ടിങ്ങ് വഴികൾ",
            f"നമ്മുടെ Voice2KSEB സിസ്റ്റത്തിലുള്ള രജിസ്ട്രേഷൻ പ്രവർത്തനം തനിച്ച് ടെസ്റ്റുചെയ്യാനുള്ളതാണ്. കെ എസ് ഇ ബി ന്റെ യഥാർത്ഥ ഔദ്യോഗിക സിസ്റ്റത്തിൽ പരാതി രജിസ്റ്റർ ആകാന് " + human_channels_ml,
            "Consumer-number based വോൾട്ടേജ്, ഇൻററപ്ഷൻ, മീറ്റർ, നോ-പവർ റിപ്പോർട്ടുകൾക്ക് 13 അക്ക കൺസ്യൂമർ നമ്പർ പ്രധാന തിരിച്ചറിയൽ മാർഗ്ഗമാണ്.",
            "ബിൽ അല്ലെങ്കിൽ കഴിഞ്ഞ നമ്പർ കാണുന്ന രേഖയിലൂടെ 13 അക്ക കൺസ്യൂമർ നമ്പർ പരിശോധിച്ച് പറയുക.",
            [],
            1,
            WSS_FORM,
            "KSEB Customer Care 1912 (Kerala) / 0471-2555544 / 9496001912 (IVR & WhatsApp); Electrical safety emergency 9496010101",
            [step for step in [
                "ബന്ധപ്പെട്ട ഔദ്യോഗിക ചാനൽ തിരഞ്ഞെടുക്കുക (1912 / 9496001912 / wss.kseb.in അല്ലെങ്കിൽ സെക്ഷൻ ഓഫീസ്).",
                "13 അക്ക കൺസ്യൂമർ നമ്പർ (യഥാർത്ഥ ഫോം-നിയമം ആവശ്യപ്പെടുന്നിടത്ത്) പരിശോധിച്ച് പറയുക.",
                "പ്രശ്നത്തിന്റെ ഉത്തരവാദിത്തവും ഉടമസ്ഥന്റെ ഉപയോഗം സുരക്ഷിതമാക്കുന്ന നിർദ്ദേശങ്ങളും മാനിച്ച് പോരുക.",
            ]] + [note_extra] if note_extra else [],
            fee_text="കൃത്യ ഫീസ്/ചാർജ് ഈ കണ്ടെത്തൽ പോർട്ടലിൽ ഉറപ്പാക്കാൻ സാധിക്കാത്തതിനാൽ ബന്ധപ്പെട്ട സെക്ഷൻ ഓഫീസിൽ നിന്ന് ഉറപ്പാക്കുക.",
            fee_is_verified=0,
            source_url=KSEB_24X7 if cat_ord == 1 else WSS_FORM,
            source_label="KSEB 24x7 Customer Care page / Master Mapping Sheet 5 (KSEB channels)",
            verified_date=TODAY if cat_ord == 1 else MAP_DATE,
            verify_notes="SoP time limits have two versions online per Master Mapping Sheet 6 — current area-wise SoP must be confirmed with section office.",
        )

    # 10 & 11: Emergency KB
    for cat_ord in (10, 11):
        add(
            f"emergency_procedure_cat_{cat_ord}",
            cat_ord, None,
            "Electrical Accident / Emergency and Hazard Escalation",
            "വൈദ്യുതി അപകടം അല്ലെങ്കിൽ ജീവന് അപകടമുണ്ടാകുന്ന സ്ഥിതി — ഔദ്യോഗിക അടിയന്തിര നമ്പറുകൾ",
            "വൈദ്യുതി ഘട്ടം, തീ, പോൾ/വയർ പിഴിഞ്ഞു താഴേക്ക് വീഴുക, വയറിൽ മനുഷ്യൻ അല്ലെങ്കിൽ വാഹനം പെടുന്നത് പോലെയുള്ള സാഹചര്യങ്ങൾ ഇല്ലാതാക്കാൻ യാന്ത്രികമായ ഓട്ടോമാറ്റിക് പരിശോധനകളിൽ കാത്തിരിക്കേണ്ട. സുരക്ഷാ നിർദ്ദേശങ്ങൾ കൂടാതെ തന്നെ ഔദ്യോഗിക അടിയന്തര ലൈൻ 9496010101-ലേക്കും അഗ്നിശമന/അടിയന്തര സഹായത്തിന് 112-ലേക്കും അതിർപ്പിടിപ്പിക്കുക.",
            "ജീവൻ അപകടമുണ്ടാകാനിടയുള്ള ഏത് വ്യക്തിയും വിളിക്കാം — കൺസ്യൂമർ നമ്പർ അല്ലെങ്കിൽ അക്കൗണ്ട് വെരിഫിക്കേഷൻ ആവശ്യമില്ല.",
            "പ്രാദേശികവത്കരിച്ച ലൊക്കേഷൻ, കോൾബാക്ക് നമ്പർ (സാധാരണമായി മാത്രം, അത് സുരക്ഷിതമാണെങ്കിൽ).",
            [],
            0,
            WSS_FORM,
            "Electrical Emergency Line: 9496010101; Fire & Rescue / Emergency: 112; KSEB Helpline: 1912",
            [
                "മരിച്ചിരിക്കുന്ന വയർ അല്ലെങ്കിൽ അപകടത്തിൽ പെട്ട ആളെ തൊടരുത്; മരം/വടികൂടോപ്പീസ് പോലെയുള്ള തൂവൽ അല്ലെങ്കിൽ തൊട്ടിനീക്കാൻ ശ്രമിക്കരുത്.",
                "ഒടിവീണിരിക്കുന്ന വയറിൽ നിന്ന് കുറഞ്ഞത് 8 മീറ്റർ (26 അടി) അല്ലെങ്കിൽ അതിലധികം അകലെ നിൽക്കുക; മറ്റുള്ളവരേയും അകറ്റുക.",
                "സ്വന്തം മെയിൻ സ്വിച്ച് മാറ്റുന്നത് പരിക്കേൽക്കാത്ത സുരക്ഷിതമായ അകലിൽ നിന്നാണെങ്കിൽ മാത്രം ചെയ്യുക.",
                "ഉടൻ 9496010101 (KSEB വൈദ്യുതി അപകട സഹായ നമ്പർ) അല്ലെങ്കിൽ 112 വിളിക്കുക.",
            ],
            fee_text="",
            fee_is_verified=0,
            source_url=KSEB_24X7,
            source_label="KSEB 24x7 Customer Care page (emergency number 9496010101) & Master Mapping Sheet 5",
            verified_date=MAP_DATE,
        )

    # 12: Billing Related — 8 subcategories (Inform & redirect / no ticket)
    billing_sub_info = {
        "EXCESS BILL": (
            "ബിൽ അനാവശ്യമായി കൂടി വന്നപ്പോഴാണ് ഈ ഓപ്ഷൻ. ഔദ്യോഗിക ഫോം-നിയമം അനുസരിച്ച് കൺസ്യൂമർ നമ്പർ ഈ പരാതിയിൽ ആവശ്യമാണ്.",
            "ബിൽ ചാരം, കഴിഞ്ഞ മാസം/ഈ മാസം യൂണിറ്റ് ഉപഭോഗ വ്യത്യാസം, മീറ്റർ റീഡിങ്ങ് തീയതി എന്നിവ പരിശോധിക്കാം. കൃത്യം എന്തുകൊണ്ട് അധികം വന്നു എന്നത് KSEB ബില്ലിങ്ങ് റെക്കോർഡിൽ നിന്നേ അറിയാനാകൂ.",
            ["ബിൽ മാസം (കാര്യം വ്യക്തമാക്കാൻ ഉപകാരപ്പെടും, ബില്ലിന്റെ കോപ്പ് ഉണ്ടായാൽ ഫോം/ബില്ലിൽ നോക്കി കൺസ്യൂമർ നമ്പർ റിപ്പോർട്ട് ചെയ്യുക)"],
        ),
        "DELAY IN METER READING": (
            "നിശ്ചിത തീയതിയിൽ മീറ്റർ റീഡർ വന്നില്ല അല്ലെങ്കിൽ മീറ്റർ റീഡിങ്ങ് നടന്നില്ലെങ്കിൽ. കൺസ്യൂമർ നമ്പർ ഔദ്യോഗിക ഫോം-നിയമം അനുസരിച്ച് ആവശ്യമാണ്.",
            "നീണ്ട സമയമായി റീഡിങ്ങ് നടക്കാത്തത് ബിൽ കൂടി വരാനും ഇടയാക്കും. കൃത്യം അവസാന റീഡിങ്ങ് ദിവസം നമുക്ക് KSEB റെക്കോർഡിൽ നിന്ന് അറിയാൻ കഴിയില്ല.",
            ["അവസാനമായി റീഡിങ്ങ് നടന്ന മാസം അല്ലെങ്കിൽ ഏകദേശ തീയതി"],
        ),
        "DOORLOCK BILL ISSUES": (
            "വീടിന്റെ വാതിൽ അടഞ്ഞുപൂട്ടിയതിനാൽ മീറ്റർ റീഡിങ്ങ് ലഭിക്കാതെ എസ്റ്റിമേറ്റഡ്/ഡോർലോക്ക് ബിൽ വരുന്നത് സംബന്ധിച്ച പ്രശ്നം. ഫോം-നിയമം അനുസരിച്ച് കൺസ്യൂമർ നമ്പർ ആവശ്യമാണ്.",
            "വീട് പൂട്ടിയിരിക്കുന്നത് സെഷനൽ റീഡർക്ക് അറിയിക്കാൻ ഫോം-നിയമം അനുസരിച്ചുള്ള ഔദ്യോഗിക പരാതി വഴിയാണ്.",
            ["കൺസ്യൂമർ നമ്പർ, ബിൽ/റീഡിങ്ങ് മാസം"],
        ),
        "BILL DATE /METER READING DATE ISSUE": (
            "ബിൽ തീയതി അല്ലെങ്കിൽ മീറ്റർ റീഡിങ്ങ് തീയതിയുമായി ബന്ധപ്പെട്ട പ്രശ്നങ്ങൾ. ഫോം-നിയമം അനുസരിച്ച് കൺസ്യൂമർ നമ്പർ ആവശ്യമാണ്.",
            "മീറ്റർ റീഡിങ്ങ് ഏത് തീയതിയിലാണ് നടന്നത് എന്നത് ബില്ലിലെ റീഡിങ്ങ് തീയതിയിലൂടെ നോക്കാം.",
            ["ബിൽ/റീഡിങ്ങ് തീയതി (വ്യക്തമായത് ഫോം-നിയമത്തിലല്ല, അറിയുക എളുപ്പമാക്കാനുള്ളത് മാത്രം)"],
        ),
        "SECURITY DEPOSIT REFUND": (
            "സെക്യൂരിറ്റി ഡിപ്പോസിറ്റ് തിരികെ ലഭിക്കാത്തത് / തിരികെ അഭ്യർത്ഥിക്കുന്നത് സംബന്ധിച്ച പ്രശ്നം. ഫോം-നിയമം അനുസരിച്ച് കൺസ്യൂമർ നമ്പർ ആവശ്യമാണ്.",
            "റീഫണ്ട് ആവശ്യപ്പെടുമ്പോൾ യഥാർത്ഥ ഡിപ്പോസിറ്റ് തുകയും അടച്ചതിന്റെ റസീക്കും ബാങ്ക് അക്കൗണ്ട് വിവരങ്ങളും ഓഫീസിൽ ആവശ്യമായി വരാം.",
            ["ഡിപ്പോസിറ്റ് തുക നൽകിയതിന്റെ റസീക്ക്/പേയ്മെന്റ് സാക്ഷ്യം, ബാങ്ക് അക്കൗണ്ട് വിവരങ്ങൾ (Master Mapping: 'refunds and ACD need receipts/bank details')"],
        ),
        "ACD ISSUES": (
            "Additional Cash Deposit (ACD) സംബന്ധിച്ച തർക്കം/പരാതി. ഫോം-നിയമം അനുസരിച്ച് കൺസ്യൂമർ നമ്പർ ആവശ്യമാണ്.",
            "അക്കൗണ്ടുമായി ബന്ധപ്പെട്ട അധിക കാശ് ഡിപ്പോസിറ്റ് ആയതിനാൽ റസീക്കുകളും അക്കൗണ്ട് രേഖകളും വേണ്ടിവരും.",
            ["ACD അടച്ചതിന്റെ റസീക്ക്, ബാങ്ക്/അക്കൗണ്ട് സംബന്ധിയായ രേഖകൾ (Master Mapping അനുസരിച്ച്)"],
        ),
        "SOLAR BILLING ISSUE": (
            "സോളാർ നെറ്റ്-മീറ്ററിങ്ങ് ബില്ലിങ്ങ് പ്രശ്നങ്ങൾ. ഫോം-നിയമം അനുസരിച്ച് കൺസ്യൂമർ നമ്പർ ആവശ്യമാണ്.",
            "നെറ്റ് മീറ്റർ റീഡിങ്ങ്/സോളാർ ക്രെഡിറ്റ് യൂണിറ്റുകൾക്ക് അക്കൗണ്ട് ഡാറ്റ ആവശ്യമുള്ളതിനാൽ ഓട്ടോമാറ്റിക് സിസ്റ്റത്തിലൂടെ തീർപ്പാക്കാൻ സാധിക്കില്ല.",
            ["സോളാർ ബിൽ അല്ലെങ്കിൽ നെറ്റ് മീറ്റർ കണക്ഷന്റെ അക്കൗണ്ട് വിവരങ്ങൾ"],
        ),
        "INSPECTION/INTERIM BILL ISSUES": (
            "ഇൻസ്പെക്ഷൻ ബിൽ അല്ലെങ്കിൽ ഇന്ററിം ബിൽ സംബന്ധിയായ ഔദ്യോഗിക ആംശബിൽ തർക്കം. ഫോം-നിയമം അനുസരിച്ച് കൺസ്യൂമർ നമ്പർ ആവശ്യമാണ്.",
            "ഔദ്യോഗിക അസസ്മെന്റ് ബില്ലുകളായതിനാൽ നിയമപരമായ അപ്പീൽ/പരാതി ചാനലുകൾ ഓഫീസിൽ അല്ലെങ്കിൽ ഔദ്യോഗിക ഫോമിൽ അറിയാം.",
            ["ഇൻസ്പെക്ഷൻ/ഇന്ററിം ബില്ലിന്റെ കോപ്പ് (കൈവശമുള്ള കേസ്) — കൃത്യം ഏത് രേഖ ഉണ്ട് എന്നത് ഓഫീസിൽ ഉറപ്പാക്കുക"],
        ),
    }
    for sub_clean, (desc, why_no_reg, extra_docs) in billing_sub_info.items():
        is_refund_like = sub_clean in ("SECURITY DEPOSIT REFUND", "ACD ISSUES")
        docs = []
        for ed in extra_docs:
            docs.append({
                "name": ed,
                "name_ml": ed,
                "purpose_ml": "ഔദ്യോഗിക പരാതിയിലോ സമർപ്പണത്തിലോ പ്രസ്താവിക്കുന്ന സംശയത്തിന്റെ സാക്ഷ്യം ഹാജരാക്കാൻ.",
                "why_ml": desc,
                "how_ml": "ഔദ്യോഗിക നൽകിയ രസീക്ക് അല്ലെങ്കിൽ പേയ്മെന്റ് സന്ദർഭം അടങ്ങിയ രേഖ ഏത്താൻ പിടിക്കുക.",
                "where_ml": "സെക്ഷൻ ഓഫീസ് അല്ലെങ്കിൽ WSS പരാതി ഫോം.",
            })
        add(
            f"billing_sub_{sub_clean[:24].replace(' ', '_').replace('/', '_')}",
            12, sid(12, sub_clean),
            sub_clean,
            "ബില്ലിങ്ങ് സഹായം: " + sub_clean,
            desc + " " + why_no_reg,
            "ഫോം-നിയമം (Master Mapping Sheet 2): കൺസ്യൂമർ നമ്പർ ആവശ്യമാണ് (yes). നമ്മുടെ ഡെമോ പ്ലാറ്റ്ഫോം ബില്ലിങ്ങ് പരാതിക്ക് സ്വയം പരാതി ടിക്കറ്റ് തുടങ്ങുന്നില്ല.",
            "ഇത് 'Inform and guide' വിഭാഗമാണ്. നിങ്ങളുടെ യഥാർത്ഥ പ്രശ്നത്തിന് പരിഹാരം ഉണ്ടാകാൻ ഔദ്യോഗിക KSEB ചാനലുകളിലൂടെ തന്നെ പരാതി നൽകേണ്ടതാണ്.",
            docs,
            1,
            WSS_FORM,
            "KSEB Customer Care 1912 (press 19 after recorded message to talk to CRA) / 9496001912 (IVR & WhatsApp for bill info) / Section Office",
            [
                "ബില്ലിന്റെ ഡീറ്റെയിൽസ് അറിയാൻ 9496001912 (IVR അല്ലെങ്കിൽ WhatsApp) അല്ലെങ്കിൽ wss.kseb.in ഉപയോഗിക്കുക.",
                "ബില്ലിങ്ങ് പരാതി ഔദ്യോഗികമായി റിപ്പോർട്ട് ചെയ്യാൻ WSS പരാതി ഫോമിൽ BILLING RELATED എന്ന കാറ്റഗറിയിൽ താങ്കളുടെ കൃത്യ ഉപവിഭാഗം തിരഞ്ഞെടുക്കുക, അല്ലെങ്കിൽ 1912-ൽ റെക്കോർഡ് സന്ദേശത്തിന് ശേഷം 19 ഡയൽ ചെയ്ത് റിപ്രസന്റേറ്റീവിനോട് പറയുക, അല്ലെങ്കിൽ അന്ധസ്ഥ സെക്ഷൻ ഓഫീസിൽ നേരിൽ പരാതി നൽകുക.",
                "റീഫണ്ട്/ACD പോലെയുള്ള കാര്യങ്ങളാണ് എന്നാൽ കൈവശമുള്ള റസീക്കുകളും ബാങ്ക് രേഖകളും കൊണ്ടുപോയി ഔദ്യോഗികമായി പരിശോധിപ്പിക്കുക.",
            ],
            fee_text="ബിൽ തിരുത്തൽ/റീഫണ്ട് എന്നിവയ്ക്ക് പ്രത്യേക തുക ഈടാക്കുന്നതിനെക്കുറിച്ച് ഈ ഓട്ടോമാറ്റിക് സഹായം ഉറപ്പുനൽകുന്നില്ല; ഓഫീസിൽ ഉറപ്പാക്കുക.",
            fee_is_verified=0,
            source_url=WSS_FORM,
            source_label=f"Master Mapping Sheet 1 & 2 (official WSS form rules retrieved {MAP_DATE}) & Sheet 5 KSEB channels",
            verified_date=MAP_DATE,
            verify_notes="Master Mapping Sheet 6 item 12 lists voice registration of simple billing complaints as an open question to verify with KSEB; hence guidance only in this prototype.",
        )

    # 13: Service At Doorsteps (14 subcats — per-subcategory verified docs & fees)
    # Use two service_keys per subcat only when they need distinct procedure docs/fees; otherwise map group keys cleanly.
    # Prompt section 12 says: link to service category/subcategory and store verified facts. Let's create entries for key distinct verified subcats,
    # plus generic SADS overview entry linked to category for the remaining subcats with specific docs where verified.
    # Better: create 14 separate entries? Prompt says store by service name, category or subcategory link. Distinct entries for subcats with unique procedures = cleanest & lookup by (cat_id, sub_id) works 1:1!
    sad_cat_fee_link_note = f"ചാർജ്/ഡിപ്പോസിറ്റ്/എസ്റ്റിമേറ്റ് പ്രകാരം അല്ലെങ്കിൽ Schedule of Miscellaneous Charges പ്രകാരം മാറും; യഥാർത്ഥ തുക ഓഫീസിൽ ഉറപ്പാക്കുക ({WSS_MISC_PDF})."
    sad_sub_cfg: dict[str, dict[str, Any]] = {
        "OWNERSHIP CHANGE": {
            "desc": "വീടിന്റെ ഉടമസ്ഥൻ മാറുകയോ ഓകപ്പൻസി മാറുകയോ ചെയ്യുമ്പോൾ കണക്ഷന്റെ പേരും മാറ്റാൻ ചെയ്യുന്ന ഔദ്യോഗിക സേവനം.",
            "req": "അപേക്ഷകൻ നിയമപരമായ ഉടമസ്ഥൻ/വാടകക്കാരൻ/ഉപയോഗിക്കുന്നയാൾ ആയിരിക്കണം; ആ കണക്ഷന്റെ എല്ലാ ഔദ്യോഗിക ബാക്കിയും തീർക്കണം; മുമ്പത്തെ ഉടമയുടെ സെക്യൂരിറ്റി ഡിപ്പോസിറ്റ് കൂടി മാറ്റണമെങ്കിൽ അയാളുടെ NOC വേണം.",
            "online": 1,
            "portal": WSS_OC,
            "steps": [
                "wss.kseb.in-ൽ അക്കൗണ്ട് രജിസ്റ്റർ ചെയ്ത് ലോഗിൻ ചെയ്യുക അല്ലെങ്കിൽ ബന്ധപ്പെട്ട സെക്ഷൻ ഓഫീസ് സന്ദർശിക്കുക.",
                "Ownership Change അപേക്ഷ പ്രദർശിപ്പിച്ചിട്ടുള്ള ഓപ്ഷനുകളിൽ (പുതിയ ഉടമസ്ഥൻ/വാടകക്കാരൻ അല്ലെങ്കിൽ യജമാന്തരം മരണം മൂലം Legal Heir) വേണ്ടത് തിരഞ്ഞെടുക്കുക.",
                "ആവശ്യപ്പെട്ട രേഖകളെല്ലാം അപ്‌ലോഡ് ചെയ്യുക/ഓഫീസിൽ ഹാജരാക്കുക.",
                "ആവശ്യമായ അപേക്ഷാ ഫീസ്, പ്രോസസ്സിങ്ങ് ഫീസ്, ഇൻസ്പെക്ഷൻ ഫീസ് എന്നിവ ഔദ്യോഗികമായി അടയ്ക്കുക.",
                "ഡോർസ്റ്റെപ് സഹായം വേണമെങ്കിൽ ഔദ്യോഗിക 1912 അല്ലെങ്കിൽ 9496001912 ലൂടെയോ Service @ Doorstep ഓപ്ഷൻ വഴിയോ തുടങ്ങാം.",
            ],
            "fee_text": "Official WSS Ownership Change page: Single Phase — Application Fee Rs 10, Processing Fee Rs 100, Inspection Fee Rs 25. Three Phase — Application Fee Rs 10, Processing Fee Rs 100, Inspection Fee Rs 50.",
            "fee_verified": 1,
            "ptime": "Official WSS Ownership Change page states name change effected within 15 days from receipt of application with all documents and fees (reflected in bill within max two billing cycles).",
            "ptime_ver": 1,
            "src": WSS_OC,
        },
        "CONNECTED LOAD CHANGE": {
            "desc": "വീട്ടിലോ പ്രതിഷ്ഠാപനത്തിലോ ഖണ്ഡിക്കുന്ന കണക്ടഡ് ലോഡ് കൂട്ടാനോ കുറയ്ക്കാനോ ചെയ്യുന്ന സേവനം.",
            "req": "അപേക്ഷകൻ നിയമപരമായ ഉടമസ്ഥൻ/വാടകക്കാരൻ/ഉപയോഗിക്കുന്നയാൾ ആയിരിക്കണം. ലോഡ് കൂട്ടുന്ന അപേക്ഷകൾക്ക് കുടിശ്ശിക ഉണ്ടായിരിക്കരുത്. ലോഡ് കുറയ്ക്കുന്നതിന് LT-യിൽ ആദ്യ ഊർജ്ജവൽക്കരണം കഴിഞ്ഞ് 6 മാസത്തിന് ശേഷം മാത്രം (അതും 6 മാസത്തിലൊരിക്കൽ), HT/EHT-യിൽ 1 വർഷത്തിന് ശേഷം മാത്രം.",
            "online": 1,
            "portal": WSS_LOAD,
            "steps": [
                "ഡോർസ്റ്റെപ് സേവനം ആയി വേണമെങ്കിൽ 1912 അല്ലെങ്കിൽ 9496001912 വിളിച്ചോ Service @ Doorstep-ൽ രജിസ്റ്റർ ചെയ്തോ സേവനം തുടങ്ങുക; അല്ലെങ്കിൽ wss.kseb.in Consumer Services-ൽ Load Change തിരഞ്ഞെടുക്കുക.",
                "പണിയുന്നവരുടെ ഔദ്യോഗിക സംബന്ധവും ലൈസൻസ് ഉള്ള കോൺട്രാക്ടറുടെ കംപ്ലീഷൻ സർട്ടിഫിക്കറ്റും ലോഡ് സ്കെച്ചും തയ്യാറാക്കുക.",
                "അപേക്ഷ സെക്ഷൻ ഓഫീസ് സ്വീകരിച്ച് പരിശോധനയും സൈറ്റ് ഇൻസ്പെക്ഷനും നടത്തും.",
                "ആവശ്യമെങ്കിൽ ഇൻസ്പെക്ഷൻ റിപ്പോർട്ട് അനുസരിച്ച് ഡിമാന്റ് നോട്ട് (ചെലവിന്റെ തുക) ലഭിക്കും — അത് ഔദ്യോഗികമായി അടയ്ക്കുക.",
                "പ്രത്യേക അധിക ചാർജുകളോ ഡിപോസിറ്റോ ഉണ്ടോ എന്നത് ഡിമാന്റ് നോട്ടിൽ കാണും; ഓഫീസിൽ ഉറപ്പാക്കുക.",
            ],
            "fee_text": "Official WSS Load Change page: Single Phase — Application Fee Rs 25, Inspection Fee Rs 25. Three Phase — Application Fee Rs 25, Inspection Fee Rs 50. Additional security deposit/line alteration costs only if applicable (after demand note).",
            "fee_verified": 1,
            "src": WSS_LOAD,
        },
        "TARIFF CHANGE": {
            "desc": "വൈദ്യുതി ഉപയോഗം ഏത് ഉദ്ദേശ്യത്തിനാണോ അത് അനുസരിച്ച് ടാരിഫ് (ബിൽ വകുപ്പ്) മാറ്റുന്ന സേവനം.",
            "req": "അപേക്ഷകൻ നിയമപരമായ ഉടമസ്ഥൻ/വാടകക്കാരൻ/ഉപയോഗിക്കുന്നയാൾ ആയിരിക്കണം.",
            "online": 1,
            "portal": WSS_TARIFF,
            "steps": [
                "WSS-ൽ Consumer Services -> Tariff Change തിരഞ്ഞെടുക്കുക അല്ലെങ്കിൽ അന്ധസ്ഥ സെക്ഷൻ ഓഫീസിൽ നൽകുക.",
                "വേണ്ട ടാരിഫ് വിഭാഗം (LT IA Domestic, LT V A/V B Agriculture, LT VI B/D Non-commercial, etc.) തിരഞ്ഞെടുക്കുക.",
                "ആ ടാരിഫ് വിഭാഗത്തിന് അനുസരിച്ച് മേൽപ്പറഞ്ഞ പ്രൂഫുകൾ ഹാജരാക്കുക (ഉദാഹരണത്തിന് ഹോംസ്റ്റേ ആയെങ്കിൽ ടൂറിസം വകുപ്പിന്റെ അനുമതി).",
                "വേണ്ട ഫീസ് അടച്ച് അപേക്ഷ ഓഫീസ് സ്വീകരിക്കുക.",
            ],
            "fee_text": "Official WSS Tariff Change page (csId=9): Single Phase — Application Fee Rs 10, Inspection Fee Rs 25. Three Phase — Application Fee Rs 10, Inspection Fee Rs 50.",
            "fee_verified": 1,
            "src": WSS_TARIFF,
        },
        "METER SHIFTING": {
            "desc": "ഉപഭോക്താവിന്റെ വീടിനുള്ളിലോ പ്രതിഷ്ഠാപനത്തിനുള്ളിലോ മീറ്ററിന്റെ സ്ഥലം മാറ്റുന്ന സേവനം.",
            "req": "പുതിയ സ്ഥലത്ത് മീറ്റർ ബോർഡ് ഉചിതമായ ഭൂമി കൂറി (proper earthing) സ്ഥാപിച്ചു കഴിഞ്ഞിരിക്കണം എന്നത് ഔദ്യോഗിക വെബ്‌സൈറ്റിൽ ആവശ്യപ്പെടുന്ന മുൻകർത്തവ്യമാണ്. അപേക്ഷകൻ ഉടമസ്ഥൻ/വാടകക്കാരൻ/ഉപയോഗിക്കുന്നയാൾ ആയിരിക്കണം.",
            "online": 1,
            "portal": WSS_METER_SHIFT,
            "steps": [
                "മീറ്റർ മാറേണ്ട പുതിയ സ്ഥലത്ത് proper earthing ഉള്ള മീറ്റർ ബോർഡ് ലൈസൻസുള്ള കോൺട്രാക്ടറുടെ സഹായത്തോടെ സജ്ജമാക്കുക.",
                "WSS Meter Shifting (csId=14) അല്ലെങ്കിൽ സെക്ഷൻ ഓഫീസിൽ നിന്ന് അപേക്ഷ സമർപ്പിക്കുക.",
                "ആവശ്യമായ രേഖകൾ (ID പ്രൂഫ്, കോൺട്രാക്ടറുടെ Test cum Completion Certificate, പഴയത്-പുതിയത് ലൊക്കേഷൻ സ്കെച്ച്) നൽകുക.",
                "ഔദ്യോഗിക ഫീസ്/ലേബർ ചാർജ് ഔദ്യോഗിക ചാനലിലൂടെ അടയ്ക്കുക.",
            ],
            "fee_text": "Official WSS Meter Shifting page (csId=14): Single Phase — Application Fee Rs 10, Inspection Fee Rs 25, Labour Charge Rs 909. Three Phase — Application Fee Rs 10, Inspection Fee Rs 50, Labour Charge Rs 1,195; CT meter (LT): Rs 1,792.",
            "fee_verified": 1,
            "src": WSS_METER_SHIFT,
        },
    }
    # Fill other 10 SADS subcategories with official forms / misc_charges / SADS portal info, fee only where verified
    for sub_name in [
        "PHASE CONVERSION", "S/W REALIGNMENT/LT POLE SHIFTING", "LT POLE/LINE SHIFTING - NON CONSUMER",
        "HT POLE SHIFTING - CONSUMER", "HT POLE SHIFTING - NON CONSUMER",
        "REQUEST RECONNECTION", "TEMPORARY DISCONNECTION", "TEMPORARY EXTENSION", "INTERIM BILL", "DISMANTLING",
    ]:
        sad_sub_cfg[sub_name] = {}

    # Custom specific entries for realignment/LT line shifting fee backed by misc_charges.pdf
    realign_fee = "Schedule of Miscellaneous Charges (official WSS PDF): Application fee for realignment of lines, shifting of posts/lines for individual benefit — LT lines Rs 100 (processing fee Rs 200 per work for LT); HT lines Rs 500 (processing fee Rs 500 per work). Additional work/estimate costs may apply — confirm with section office."

    for sub_clean in [
        "OWNERSHIP CHANGE", "CONNECTED LOAD CHANGE", "TARIFF CHANGE", "PHASE CONVERSION",
        "METER SHIFTING", "S/W REALIGNMENT/LT POLE SHIFTING", "LT POLE/LINE SHIFTING - NON CONSUMER",
        "HT POLE SHIFTING - CONSUMER", "HT POLE SHIFTING - NON CONSUMER",
        "REQUEST RECONNECTION", "TEMPORARY DISCONNECTION", "TEMPORARY EXTENSION", "INTERIM BILL", "DISMANTLING",
    ]:
        cfg_s = sad_sub_cfg.get(sub_clean) or {}
        c_req = "no" if "NON CONSUMER" in sub_clean else "yes"  # matches Sheet 2 (verified in seed too)
        sub_row = next(it for it in subs_by_cat[cats[13]["id"]] if it["display_name_en"] == sub_clean)
        c_req_exact = "yes" if sub_row["consumer_number_required"] else "no"
        docs = PROCEDURE_OVERRIDES[13]["subcat_docs"].get(sub_clean) if PROCEDURE_OVERRIDES[13].get("subcat_docs") else None
        docs = docs or [
            {
                "name": "Prescribed service request application form from WSS Forms page or section office",
                "name_ml": "ഈ സേവനത്തിനുള്ള ഔദ്യോഗിക അപേക്ഷാഫോം (WSS-ൽ ഡൗൺലോഡ് ചെയ്യാവുന്ന ഫോം ഫോംസിൽ കിട്ടുന്നു, അല്ലെങ്കിൽ സെക്ഷൻ ഓഫീസിൽ നിന്ന് ലഭിക്കും)",
                "purpose_ml": "കൃത്യം ഏത് സേവനം ആവശ്യമാണെന്ന് എഴുതി അപേക്ഷിക്കാൻ.",
                "why_ml": f"Master Mapping-ൽ ഈ ഉപവിഭാഗത്തിന് 'application' ആവശ്യമായി കാണുന്നത് കൂടാതെ, ഫീസ്/ചെലവിന്റെ ചെറിയ വിവരങ്ങൾ സേവനത്തിന് അനുസരിച്ച് വ്യത്യാസപ്പെടുന്നു.",
                "how_ml": "WSS-ന്റെ 'Forms & Other Information' പേജിൽ നിന്നോ സെക്ഷൻ ഓഫീസിൽ നിന്നോ ഫോം എടുക്കുക.",
                "where_ml": "സെക്ഷൻ ഓഫീസ് അല്ലെങ്കിൽ ഔദ്യോഗിക WSS പോർട്ടൽ.",
                "source_url": WSS_FORMS,
            }
        ]
        if "shift" in sub_clean.lower() or "realignment" in sub_clean.lower() or sub_clean == "PHASE CONVERSION":
            # Add ID doc for context where consumer-linked (keep honesty)
            if c_req_exact == "yes":
                docs = [ID_DOC_ITEM] + docs
        is_realign = sub_clean == "S/W REALIGNMENT/LT POLE SHIFTING"
        fee_txt = cfg_s.get("fee_text", "")
        fee_ver = cfg_s.get("fee_verified", 0)
        src = cfg_s.get("src", WSS_SADS if not cfg_s.get("src") else cfg_s["src"])
        if is_realign:
            fee_txt = realign_fee
            fee_ver = 1
            src = WSS_MISC_PDF
        if not fee_txt:
            fee_txt = "ഈ പ്രത്യേക ഉപവിഭാഗത്തിന്റെ കൃത്യ ഫീസ്/എസ്റ്റിമേറ്റ് തുക ഔദ്യോഗിക കണ്ടെത്തലിൽ ഉറപ്പാക്കിയിട്ടില്ല; അതിനാൽ പറയുന്നില്ല — ബന്ധപ്പെട്ട സെക്ഷൻ ഓഫീസിൽ ഉറപ്പാക്കുക."
        steps_ml = list(cfg_s.get("steps") or [
            "ഡോർസ്റ്റെപ് സഹായം ആയി വേണമെങ്കിൽ 1912 (Kerala toll-free) അല്ലെങ്കിൽ 9496001912 (IVR/WhatsApp) വിളിക്കുക; അല്ലെങ്കിൽ ഔദ്യോഗിക wss.kseb.in പോർട്ടൽ ഉപയോഗിക്കുക അല്ലെങ്കിൽ സെക്ഷൻ ഓഫീസിൽ നേരിൽ പോയി അപേക്ഷ നൽകുക.",
            f"കൺസ്യൂമർ നമ്പർ ആവശ്യമാണോ എന്ന് ഔദ്യോഗിക പട്ടിക പറയുന്നത്: {c_req_exact} (യഥാർത്ഥ WSS ഫോം നിയമം).",
            "സേവനത്തിന് ആവശ്യമായ രേഖകൾ ഒരുക്കുക; ആവശ്യമെങ്കിൽ ഇൻസ്പെക്ഷൻ നടത്തി ഡിമാന്റ് നോട്ട്/എസ്റ്റിമേറ്റ് പുറത്തിറക്കും.",
            "ഓഫീസിൽ അപേക്ഷ സമർപ്പിച്ചതിനുശേഷം ലഭിക്കുന്ന ഔദ്യോഗിക അപേക്ഷ റഫറൻസ് നമ്പർ സൂക്ഷിക്കുക.",
            "ഇതൊക്കെയുമാണ് ഔദ്യോഗിക പ്രക്രിയ — ഞങ്ങളുടെ പ്ലാറ്റ്ഫോമിൽ അപേക്ഷയില്ലായ്മയുടെ ഒരു ഗൈഡൻസ് കുറിപ്പു മാത്രമേ സേവ് ചെയ്യുകയുള്ളൂ.",
        ])
        add(
            f"sads_sub_{sub_clean[:30].replace(' ', '_').replace('/', '_')}",
            13, sub_row["id"],
            f"Service At Doorsteps - {sub_clean}",
            sub_clean + " (വീട്ടിലെത്തുന്ന സർവീസ് / അപേക്ഷ)",
            (cfg_s.get("desc") or f"SERVICE AT DOORSTEPS കീഴിലുള്ള ഔദ്യോഗിക സേവനം: {sub_clean}. ഇത് ഒരു അപേക്ഷ/സൈറ്റ് പ്രവർത്തനം അല്ലെങ്കിൽ അക്കൗണ്ട് മാറ്റം ആയതിനാൽ ഔദ്യോഗിക രജിസ്ട്രേഷനും പ്രോസസ്സിങ്ങും KSEB-ന്റെ ചാനലുകളിലൂടെയേ സംഭവിക്കൂ."),
            f"അപേക്ഷ അർഹത സേവനത്തിന് അനുസരിച്ച് ആയിരിക്കും. ഔദ്യോഗിക WSS ഫോം-നിയമം അനുസരിച്ച് ഈ ഉപവിഭാഗത്തിന് കൺസ്യൂമർ നമ്പർ ആവശ്യമാണോ എന്ന നിയമം: {c_req_exact}.",
            cfg_s.get("req") or "ഔദ്യോഗിക ഔദ്യോഗിക ഫോം പൂരിപ്പിക്കുകയും (ആവശ്യപ്പെട്ട ഫീസ്/ഡിപ്പോസിറ്റ്/എസ്റ്റിമേറ്റ് ഔദ്യോഗികമായി അടയ്ക്കുകയും) ചെയ്യേണ്ടതാണ്. നിങ്ങളുടെ യഥാർത്ഥ അപേക്ഷ വിവരങ്ങൾക്ക് അപേക്ഷ റഫറൻസ് നമ്പർ വേണ്ടിവരും.",
            docs,
            1,
            cfg_s.get("portal") or WSS_SADS,
            "KSEB Service @ Doorstep / Customer Care: 1912 (toll-free within Kerala) / 9496001912 (IVR & WhatsApp) / Concerned Electrical Section Office (Assistant Engineer)",
            steps_ml,
            fee_text=fee_txt,
            fee_is_verified=fee_ver,
            source_url=src,
            source_label="KSEB WSS Consumer Services official pages & Master Mapping Sheet 2" if fee_ver else "WSS Forms / Master Mapping",
            verified_date=TODAY if fee_ver else MAP_DATE,
            verify_notes=sad_cat_fee_link_note if not fee_ver else "",
        )

    # 14: New Connection At Doorsteps / New Connection
    add(
        "new_connection_procedure",
        14, sid(14, "NEW CONNECTION"),
        "New Connection (Domestic / Low Tension service connection)",
        "പുതിയ വൈദ്യുതി കണക്ഷന് (New Connection) അപേക്ഷിക്കുന്ന പ്രക്രിയ",
        "പുതിയ കണക്ഷന്റെ ഉദ്യോഗത്തിനായി ഔദ്യോഗികമായി WSS പോർട്ടൽ ഉപയോഗിച്ചോ അന്ധസ്ഥ സെക്ഷൻ ഓഫീസിൽ അപേക്ഷാഫോം പൂരിപ്പിച്ചോ അപേക്ഷിക്കാം. ന്യൂ കണക്ഷൻ ആറ്റ് ഡോർസ്റ്റെപ്സ് സഹായം വേണമെങ്കിൽ ഔദ്യോഗിക Customer Care (1912 / 9496001912) അല്ലെങ്കിൽ സെക്ഷൻ ഓഫീസിൽ വിളിച്ചോ പോയോ സഹായം തേടാം.",
        "കണക്ഷൻ ലഭിക്കുന്ന സ്ഥലത്തിന്റെ ഉടമസ്ഥൻ/വാടകക്കാരൻ/ഉപയോഗിക്കുന്നയാൾ ആയിരിക്കണം (അല്ലെങ്കിൽ അവരുടെ NOC). ഔദ്യോഗിക പേജിൽ ലിസ്റ്റ് ചെയ്തിരിക്കുന്ന വിവിധ ഐഡന്റിറ്റി പ്രൂഫുകളിലും സ്വത്തവകാശ/വസനത്തിന്റെ പ്രൂഫുകളിലും ഒന്ന് ഉണ്ടായിരിക്കണം.",
        "ഫോം-നിയമം അനുസരിച്ച് പുതിയ കണക്ഷന് ആർക്കും കൺസ്യൂമർ നമ്പർ ആവശ്യമില്ല (no) — കാരണം അതിനകം കണക്ഷൻ ഉണ്ടാകില്ല!",
        _new_conn_docs(),
        1,
        WSS_NC,
        "Apply online on wss.kseb.in ('New Connection - Low Tension') OR in the prescribed Service Connection Application Form with the Assistant Engineer of the concerned Electrical Section. Service @ Doorstep support via 1912 / 9496001912.",
        [
            "WSS പോർട്ടൽ (wss.kseb.in/selfservices/ncsLogin.do) ഉപയോഗിച്ചോ നേരിട്ട് സെക്ഷൻ ഓഫീസിലോ അപേക്ഷ സമർപ്പിക്കുക.",
            "ഐഡന്റിറ്റി പ്രൂഫും സ്വത്തവകാശ/വസനത്തിന്റെ പ്രൂഫും (വാടകക്കാരൻ ആയെങ്കിൽ ഉടമയുടെ NOC കൂടെ) അപ്‌ലോഡ്/ഹാജരാക്കുക.",
            "ഔദ്യോഗിക വെബ്സൈറ്റിൽ ഉൾലേഖപ്പെടുത്തിയിരിക്കുന്ന അപേക്ഷാ ഫീസ് ഔദ്യോഗിക ചാനലിലൂടെ അടയ്ക്കുക.",
            "ഔദ്യോഗിക പേജിൽ പറയുന്ന അകല-വ്യവസ്ഥകൾ (കണക്ഷൻ സ്ഥലം നിലവിലെ വിതരണ ലൈനിൽ നിന്ന് 200 മീറ്ററിനുള്ളിലും 35 മീറ്റർ കേബിൾ അനുമതിയുമായും ഉള്ള മേഖല, അതിൽ കൂടുതലായാൽ ഇൻസ്പെക്ഷൻ ശേഷം എസ്റ്റിമേറ്റ് പ്രകാരം) മൂലം കണക്ഷൻ ചെലവ് വ്യത്യാസപ്പെടാം — യഥാർത്ഥ ചെലവ് ഓഫീസ് പുറത്തിറക്കുന്ന ഔദ്യോഗിക എസ്റ്റിമേറ്റിൽ മാത്രം ആശ്രയിക്കൂ.",
            "കണക്ഷൻ നൽകുന്ന ഘട്ടത്തിന്റെ പ്രാഥമികതയായ വയറിങ്ങ് സുരക്ഷയ്ക്കായി ലൈസൻസ് ഉള്ള കോൺട്രാക്ടറുടെ ടെസ്റ്റ് കം കംപ്ലീഷൻ സർട്ടിഫിക്കറ്റ് ആവശ്യമാണ് — അത് മുൻകൂട്ടി തയ്യാറാക്കാൻ ഓഫീസിൽ ചോദിക്കുക.",
            "ഓൺലൈൻ അപേക്ഷയാണ് നൽകിയതെങ്കിൽ അപേക്ഷയുടെ ഒപ്പിട്ട പ്രിന്റ് ഔട്ടും യഥാർത്ഥ രേഖകളും പരിശോധനയ്ക്കോ സാക്ഷ്യപ്പെടുത്തലിനോ ഹാജരാക്കേണ്ടി വരും.",
        ],
        fee_text="Verified official WSS New Connection page (ncsLogin.do): Online LT application fee is Rs 50/- (per official page text 'Online LT application fee Rs 50'). Other charges (security deposit, service-connection/per-kVA estimate charges based on KSERC approved rates and distance/connected load) are NOT a single fixed number — confirm with section office / official estimate.",
        fee_is_verified=1,
        source_url=WSS_NC,
        source_label="Official KSEB WSS — Steps for getting a New Service Connection (ncsLogin.do)",
        verified_date=TODAY,
        verify_notes="Connection cost depends on connected load, tariff category and distance from existing distribution main; check official estimate only.",
    )

    # 15: DATA CORRECTION
    dc_sub = subs_by_cat[cats[15]["id"]][0]
    add(
        "data_correction_procedure",
        15, dc_sub["id"],
        "DATA CORRECTION - Name / Address / Mobile number records guidance",
        "KSEB റെക്കോർഡിലെ പേര് അല്ലെങ്കിൽ വിലാസം അല്ലെങ്കിൽ മൊബൈൽ നമ്പർ തിരുത്തുന്നതിനുള്ള മാർഗ്ഗനിർദ്ദേശം",
        "യഥാർത്ഥ KSEB അക്കൗണ്ടിലെ പേര് അല്ലെങ്കിൽ വിലാസം മാറ്റുന്നത് അക്കൗണ്ട് ഡാറ്റയിലെ മാറ്റമാണ്. ഫോം-നിയമം അനുസരിച്ച് ഈ WSS വിഭാഗത്തിൽ പ്രത്യേക ഉപവിഭാഗം (sub-category) ഇല്ല ('(no sub-category on WSS)') എന്നാണ് Master Mapping-ൽ ഉള്ളത്.",
        "ഫോം-നിയമം (Master Mapping Sheet 2): കൺസ്യൂമർ നമ്പർ ഈ വിഭാഗത്തിന് നിർബന്ധമായിട്ടില്ല (no) എന്ന് അടയാളപ്പെടുത്തിയിട്ടുണ്ടെങ്കിലും, തിരുത്തേണ്ട അക്കൗണ്ട് ഏതെന്ന് അറിയാൻ ഓഫീസിൽ കൺസ്യൂമർ നമ്പർ നൽകണമെന്ന് വരും.",
        "സരിയായ വിവരത്തിന്റെ തെളിവും (proof of correct data) അപേക്ഷകന്റെ ഐഡന്റിറ്റി പ്രൂഫും ആവശ്യമാണ് (Master Mapping Sheet 1: 'Yes - proof of correct data; identity').",
        PROCEDURE_OVERRIDES[15]["docs"],
        1,
        WSS_FORM,
        "Concerned KSEB Section Office (for name/address changes) / WSS form; for mobile number registration WSS has official 'Register Mobile Number' page (Consumer No + Bill No).",
        [
            "പേര്/വിലാസം തിരുത്തുക എന്നത് യഥാർത്ഥ KSEB റെക്കോർഡിലെ മാറ്റമാണ് — നമ്മുടെ ഡെമോ പ്ലാറ്റ്ഫോമിൽ അത് ചെയ്യാൻ സാധിക്കില്ല, ഗൈഡൻസ് കുറിപ്പ് മാത്രം കൊടുക്കും.",
            "പേര് അല്ലെങ്കിൽ വിലാസം തിരുത്താൻ ബന്ധപ്പെട്ട സെക്ഷൻ ഓഫീസിൽ തിരുത്തേണ്ട സാക്ഷ്യരേഖകളും ഐഡി പ്രൂഫും കൊണ്ടുപോയി അപേക്ഷിക്കുക; അല്ലെങ്കിൽ ഔദ്യോഗിക WSS ഫോമിൽ 'DATA CORRECTION' തിരഞ്ഞെടുക്കുക.",
            "മൊബൈൽ നമ്പർ രജിസ്റ്റർ ചെയ്യാൻ ഉദ്യോഗിച്ചോ: ഔദ്യോഗിക WSS പേജ് 'Register Mobile Number' ഉണ്ട് — അവിടെ Consumer No, Bill No (ബില്ലിൽ ഉള്ളത്) എന്നിവയും കാപ്‌ച്ചയും കൊടുത്ത് പോരും.",
            "നേരത്തേ മറ്റൊരു നമ്പർ റജിസ്റ്റർ ചെയ്തിരിക്കുകയാണെങ്കിൽ അത് മാറ്റുന്നത് ഔദ്യോഗികമായി ഓഫീസിൽ ഐഡന്റിറ്റി പ്രൂഫ് സഹിതം റിപ്പോർട്ട് ചെയ്യുക എന്നത് സുരക്ഷിതമാണ്.",
        ],
        fee_text="ടാക്സ് അല്ലെങ്കിൽ പ്രത്യേക ഫീസ് ഉണ്ടോ എന്നത് ഈ കണ്ടെത്തൽ പോർട്ടലിൽ ഉറപ്പാക്കിയിട്ടില്ല — ഓഫീസിൽ ചോദിക്കുക.",
        fee_is_verified=0,
        source_url=WSS_MOBILE,
        source_label="Official WSS Register Mobile Number page & Master Mapping (DATA CORRECTION requirements)",
        verified_date=TODAY,
        verify_notes="Exact document type for a specific name/address spelling correction must be confirmed with the concerned section office.",
    )

    # 16: SOLAR RELATED (4 subcats)
    solar_descs = {
        "DELAY IN ISSUING FEASIBILITY": "സോളാർ അപേക്ഷയ്ക്ക് ഫീസിബിലിറ്റി അനുമതി (Feasibility approval) ലഭിക്കാതെ താമസം നീളുന്നത്.",
        "DELAY IN EFFECTING NET METER": "സോളാർ കണക്ഷൻ അനുമതിക്ക് ശേഷം Net Meter സ്ഥാപിക്കാൻ/പ്രവർത്തനത്തിനായി സജ്ജീകരിക്കാൻ താമസം നീളുന്നത്.",
        "REGISTRATION FEE REFUND": "സോളാർ രജിസ്ട്രേഷൻ ഫീസ് തിരികെ ലഭിക്കാത്തത് (Registration fee refund) സംബന്ധിച്ച സംശയം.",
        "INCENTIVE NOT RECEIVED": "സോളാർ സബ്സിഡി/ഇൻസെന്റീവ് ലഭിക്കാത്തത് സംബന്ധിച്ച സംശയം.",
    }
    for sub_clean, dml in solar_descs.items():
        is_refund = sub_clean in ("REGISTRATION FEE REFUND", "INCENTIVE NOT RECEIVED")
        docs = PROCEDURE_OVERRIDES[16]["docs"] if is_refund else PROCEDURE_OVERRIDES[16]["docs"][:1]
        add(
            f"solar_sub_{sub_clean[:28].replace(' ', '_')}",
            16, sid(16, sub_clean),
            sub_clean,
            dml,
            f"{dml} ഔദ്യോഗിക പരാതിയായി ഇത് WSS-ൽ 'SOLAR RELATED' കീഴിലുള്ള 4 ഔദ്യോഗിക ഉപവിഭാഗങ്ങളിലൊന്നാണ്. ഫോം-നിയമം അനുസരിച്ച് കൺസ്യൂമർ നമ്പർ ആവശ്യമാണ് (yes).",
            "യഥാർത്ഥ സോളാർ അപേക്ഷ നൽകിയ ഉപഭോക്താവോ അവരുടെ പ്രതിനിധിയോ ആണ് പരാതി നൽകേണ്ടത്.",
            "സോളാർ അപേക്ഷയുടെ റഫറൻസ് നമ്പർ കയ്യിലുണ്ടായാൽ പരാതിയിൽ ഉൾപ്പെടുത്തുക." + (" റീഫണ്ട്/ഇൻസെന്റീവ് വേണമെങ്കിൽ റസീക്കുകളും ബാങ്ക് അക്കൗണ്ട് വിവരങ്ങളും ഔദ്യോഗിക സ്ഥലത്ത് നൽകേണ്ടി വരാം." if is_refund else ""),
            docs,
            1,
            EKIRAN_SOLAR,
            "KSEB official Rooftop Solar portal (https://ekiran.kseb.in/), WSS Complaint/Grievance form ('SOLAR RELATED'), concerned Section Office (and for formal escalation Division Office per Master Mapping), or 1912",
            [
                "സോളാർ അപേക്ഷാചരിത്രം അല്ലെങ്കിൽ ഫീസിബിലിറ്റി സ്റ്റാറ്റസ് പരിശോധിക്കാൻ കെ എസ് ഇ ബി ന്റെ ഔദ്യോഗിക Rooftop Solar പോർട്ടൽ (ekiran.kseb.in) അല്ലെങ്കിൽ WSS പരിശോധിക്കുക.",
                "പുരോഗതി കുറഞ്ഞത് / താമസം സംബന്ധിച്ച പരാതി ഔദ്യോഗികമായി റിപ്പോർട്ട് ചെയ്യാൻ WSS പരാതി ഫോമിൽ (wss.kseb.in/selfservices/showAnonymousComplaint.do) 'SOLAR RELATED' എന്ന് തിരഞ്ഞെടുക്കുക — അവിടെ നിങ്ങളുടെ കൃത്യ ഉപവിഭാഗം തിരഞ്ഞെടുക്കാം.",
                "ആവശ്യമെങ്കിൽ ബന്ധപ്പെട്ട സെക്ഷൻ ഓഫീസിൽ പരിശോധന നടത്തുക; സംശയം അവിടെ പരിഹരിക്കപ്പെടാതിരിക്കുകയാണെങ്കിൽ ഡിവിഷൻ ഓഫീസുമായി ബന്ധപ്പെടാനുള്ള പ്രോസസ്സ് ഓഫീസിൽ ചോദിക്കുക (Master Mapping: Section/division office).",
                "നിങ്ങൾക്ക് ഉണ്ടായിട്ടുള്ള അപേക്ഷാ റഫറൻസും റസീക്കുമായിരിക്കും ഔദ്യോഗിക റിപ്പോർട്ടിങ്ങിൽ പ്രധാന തിരിച്ചറിയൽ ഉപാധി.",
            ],
            fee_text="കൃത്യം എത്ര സബ്സിഡി അല്ലെങ്കിൽ റീഫണ്ട് ലഭിക്കുമെന്ന് അല്ലെങ്കിൽ അതിനുള്ള ഫീസ് എത്രയെന്ന് ഈ ഗൈഡന്സ് പറയുന്നില്ല — ഔദ്യോഗിക പോർട്ടൽ/സെക്ഷൻ ഓഫീസിൽ ഉറപ്പാക്കുക.",
            fee_is_verified=0,
            source_url=WSS_FORM,
            source_label=f"Official WSS complaint form & Master Mapping (retrieved {MAP_DATE}); official Rooftop Solar portal ekiran.kseb.in",
            verified_date=MAP_DATE,
            verify_notes="Timelines for solar feasibility/net-meter/incentive processing are not stated here because current official SoP values must be verified with KSEB.",
        )

    # 17: GRIEVANCE ON SERVICE REQUEST (14 subcats — consumer_number_required from subcat!)
    for sub_row in subs_by_cat[cats[17]["id"]]:
        sub_clean = sub_row["display_name_en"]
        c_req_txt = "ആവശ്യമാണ് (yes)" if sub_row["consumer_number_required"] else "ആവശ്യമില്ല (no)"
        add(
            f"griev_sub_{sub_row['ordinal']}",
            17, sub_row["id"],
            sub_clean,
            sub_clean,
            f"ഇത് ഔദ്യോഗികമായ ഒരു സേവന അപേക്ഷ നൽകിയശേഷം അതിൽ വൈകുന്നതിനെക്കുറിച്ചുള്ള പരാതി വിഭാഗമാണ്: {sub_clean}. ഫോം-നിയമം അനുസരിച്ച് ഈ ഉപവിഭാഗത്തിന് കൺസ്യൂമർ നമ്പർ {c_req_txt}.",
            "നിലവിൽ പുതിയ അപേക്ഷ നൽകേണ്ട സേവനം ഇല്ല — നേരത്തേ നൽകിയിട്ടുള്ള പോർട്ടൽ/സെക്ഷൻ ഓഫീസ് അപേക്ഷയുടെ സ്റ്റാറ്റസോ അതിലെ വൈകല്യമോ ആണ് ചർച്ച ചെയ്യുന്നത്.",
            "Master Mapping അനുസരിച്ച് പ്രത്യേക രേഖകളൊന്നും ആവശ്യമില്ല; എന്നാൽ നിലവിലുള്ള അപേക്ഷയുടെ റഫറൻസ് നമ്പർ (pending application / registration reference) ആവശ്യമാണ് (Sheet 1: 'No documents, but needs the pending application/registration reference')." if sub_clean != "REQUESTED FOR PHYSICAL DOCUMENTS" else "ഈ ഉപവിഭാഗത്തിൽ ഫോം-നിയമം കൺസ്യൂമർ നമ്പർ ആവശ്യമായി പറയുന്നു; ഔദ്യോഗിക അപേക്ഷാ റഫറൻസ് നമ്പർ ആവശ്യമായി വരും. ആവശ്യപ്പെട്ട ഫിസിക്കൽ ഡോക്യുമെന്റുകളും സാക്ഷ്യപ്പെടുത്തലുമായി ബന്ധപ്പെട്ട വിശദാംശം ഓഫീസിൽ ഉറപ്പാക്കുക.",
            [
                {
                    "name": "Pending application reference number (no extra physical document mandated by Master Mapping for delay complaints)",
                    "name_ml": "നിലവിലുള്ള അപേക്ഷയുടെ റഫറൻസ് / അപേക്ഷ നമ്പർ (റസീക്കിൽ അല്ലെങ്കിൽ WSS അപേക്ഷാ ചരിത്രത്തിലുണ്ടാവും) — അധിക രേഖകളില്ല",
                    "purpose_ml": "ഏത് അപേക്ഷയിലാണ് വൈകുന്നത് എന്ന് KSEB സെക്ഷൻ ജീവനക്കാർ കണ്ടെത്താൻ.",
                    "why_ml": "Master Mapping Sheet 1-ൽ 'needs the pending application/registration reference' എന്ന് പ്രത്യേകം പറയുന്നു.",
                    "how_ml": "അപേക്ഷ സമർപ്പിക്കുമ്പോൾ ലഭിച്ച ഔദ്യോഗിക അപേക്ഷാസംഖ്യ പരിശോധിക്കുക.",
                    "where_ml": "WSS Grievance/Complaint ഫോം അല്ലെങ്കിൽ സെക്ഷൻ ഓഫീസ്.",
                }
            ] if sub_clean != "REQUESTED FOR PHYSICAL DOCUMENTS" else [],
            1,
            WSS_FORM,
            "WSS grievance/complaint form (select GRIEVANCE ON SERVICE REQUEST) / KSEB Section Office / Customer Care 1912 or 9496001912",
            [
                "കഴിഞ്ഞു നൽകിയ അപേക്ഷയുടെ ഔദ്യോഗിക റഫറൻസ് നമ്പർ കണ്ടുപിടിക്കുക.",
                "WSS ഫോമിൽ 'GRIEVANCE ON SERVICE REQUEST' എന്ന കാറ്റഗറി തിരഞ്ഞെടുത്ത് നിങ്ങളുടെ കൃത്യ ഉപവിഭാഗം തിരഞ്ഞെടുക്കുക അല്ലെങ്കിൽ സെക്ഷൻ ഓഫീസിൽ പരാതി റിപ്പോർട്ട് ചെയ്യുക.",
                "ഔദ്യോഗിക ഫോം കൺസ്യൂമർ നമ്പർ ആവശ്യപ്പെടുന്ന അവസ്ഥയിൽ ഫോം-നിയമം അനുസരിച്ച് 13 അക്ക കൺസ്യൂമർ നമ്പർ കൊടുക്കുക.",
                "നമ്മുടെ പ്ലാറ്റ്ഫോമിൽ ഇതിനെ കുറിച്ച് ഒരു ഗൈഡൻസ് കുറിപ്പ് കാണിക്കാം — പക്ഷേ KSEB ന്റെ അപേക്ഷയുടെ സ്റ്റാറ്റസ് അല്ലെങ്കിൽ യഥാർത്ഥ പരാതി ലോഗിൽ നമുക്ക് കോണക്റ്റ് ചെയ്യാനാവില്ല.",
            ],
            fee_text="ഈ പരാതി രജിസ്ട്രേഷനുമായി ബന്ധപ്പെട്ട ഫീസ് സംബന്ധിച്ച ഔദ്യോഗിക വിവരം ഉറപ്പാക്കിയിട്ടില്ല — ഓഫീസിൽ ഉറപ്പാക്കുക.",
            fee_is_verified=0,
            source_url=WSS_FORM,
            source_label=f"Master Mapping Sheet 1 & 2 (official WSS form rules, retrieved {MAP_DATE})",
            verified_date=MAP_DATE,
        )

    # 18: THEFT RELATED (4 subcats, consumer_number_required = no)
    theft_descs = {
        "THEFT FROM LINE": "മെയിൻ ലൈനിൽ നിന്ന് അനധികൃതമായി വയർ കമ്പി വലിക്കുക അല്ലെങ്കിൽ നേരിട്ട് ലൈനിൽ നിന്ന് വൈദ്യുതി എടുക്കുന്നത് സംബന്ധിച്ച സംശയം.",
        "THEFT FROM METER": "മീറ്ററിന്റെ പ്രവർത്തനം അല്ലെങ്കിൽ മീറ്ററിന്റെ സീൽ കേടാക്കിയോ അല്ലെങ്കിൽ മീറ്ററിനു മുൻപിൽ നിന്നോ അനധികൃതമായി കറന്റ് എടുക്കുന്നത് സംബന്ധിച്ച സംശയം.",
        "TARIFF MISUSE": "ലഭിച്ച ടാരിഫ് കാറ്റഗറിക്ക് അനുസരിച്ച് അല്ലാതെ മറ്റൊരു ഉദ്ദേശത്തിനായി വൈദ്യുതി ഉപയോഗിക്കുന്നത് (ടാരിഫ് ഉപയോഗ വ്യത്യാസം) സംബന്ധിച്ച റിപ്പോർട്ട്.",
        "UNAUTHORISED CONNECTED LOAD": "സാങ്കേതിക അനുമതിയോടെ ഔദ്യോഗികമായി ലോഡ് പറഞ്ഞു നൽകാതെ കൂടുതൽ ലോഡ് കണക്ട് ചെയ്തു വൈദ്യുതി ഉപയോഗിക്കുന്നത് സംബന്ധിച്ച സംശയം.",
    }
    for sub_clean, dml in theft_descs.items():
        add(
            f"theft_sub_{sub_clean[:24].replace(' ', '_')}",
            18, sid(18, sub_clean),
            sub_clean,
            dml.split("സംബന്ധിച്ച")[0],
            f"{dml} ഇത് KSEB ന്റെ ഔദ്യോഗിക WSS പരാതി ഫോമിലെ 'THEFT RELATED' ഉപവിഭാഗമാണ്. ഫോം-നിയമം അനുസരിച്ച് ഈ ഉപവിഭാഗത്തിന് കൺസ്യൂമർ നമ്പർ ആവശ്യമില്ല (no).",
            "യുക്തമായ സംശയമുള്ള എവരും റിപ്പോർട്ട് ചെയ്യാം — പക്ഷേ ഈ റിപ്പോർട്ട് കൊണ്ട് ആരെങ്കിലും മോഷണം ചെയ്തു എന്ന് ഞങ്ങൾ സ്ഥിരീകരിക്കുന്നില്ല. പരിശോധനയും സാക്ഷ്യം കണ്ടെത്തലും KSEB ന്റെ അധികാരപ്പെട്ട വിജിലൻസ് / Anti Power Theft Squad (APTS) ഉദ്യോഗസ്ഥർ മാത്രമേ നടത്തേണ്ടത്.",
            "കുറ്റാരോപണം നൽകാനോ കുറ്റാരോപണം ചെയ്യാനോ ഈ സഹായം നിർബന്ധിക്കുന്നില്ല. വ്യക്തമുള്ള സ്ഥലവും സംശയിക്കുന്ന രീതിയും മാത്രം എഴുതുക; ആരുടെയെങ്കിലും വ്യക്തിപരമായ പ്രശ്നമുണ്ടെങ്കിൽ ഔദ്യോഗികമായി റിപ്പോർട്ട് ചെയ്യുക.",
            [
                {
                    "name": "Specific location and factual observation of suspected irregularity (evidence is gathered by official KSEB investigation)",
                    "name_ml": "കൃത്യമായ സ്ഥലം/വിലാസം, ഏത് തരത്തിലുള്ള അനിയമനം/സംശയമാണെന്നത് എഴുതുന്നതിന് — തെളിവുകൾ കണ്ടെത്തുന്നത് ഔദ്യോഗിക ഓഫീസിലുള്ള പരിശോധനയാണ്",
                    "purpose_ml": "കൃത്യമല്ലാത്തതാണ് പ്രശ്നം — കൃത്യവും എഴുതിപ്പറയാവുന്നതുമായ സ്ഥലവിവരം കൊടുക്കാനുള്ള സഹായം.",
                    "why_ml": "Master Mapping Sheet 1-ൽ 'evidence-based investigation; sensitive' എന്ന് പറയുന്നു. ഓട്ടോമാറ്റിക് സഹായം തെളിവുകൾ ഉണ്ടാക്കുന്നില്ല.",
                    "how_ml": "സ്വയം അപകടകരമായ ലൈനിനോട് ചേർന്ന് ചെന്ന് ഫോട്ടോ എടുക്കാൻ നിൽക്കരുത്. അവസരം അധികാരപ്പെട്ട ഉദ്യോഗസ്ഥർക്ക് കൊടുക്കുക.",
                    "where_ml": "WSS Anonymous Complaint form ('THEFT RELATED') അല്ലെങ്കിൽ KSEB Vigilance / APTS / 1912.",
                }
            ],
            1,
            WSS_FORM,
            "Official WSS Anonymous Complaint form (select THEFT RELATED) — no consumer number required; KSEB Vigilance Wing / Anti Power Theft Squad (APTS); Customer Care 1912",
            [
                "സുരക്ഷ ഉറപ്പാക്കുക: ലൈനോ മീറ്ററോ മറ്റ് വൈദ്യുതി ഉപകരണങ്ങളോ അപകടകരമായി തൊടുകയോ അവയ്ക്ക് അടുത്തേക്ക് പോകുകയോ ചെയ്യരുത്.",
                "ഔദ്യോഗികമായി റിപ്പോർട്ട് ചെയ്യാൻ: KSEB ന്റെ Web Self Service (wss.kseb.in) പോർട്ടലിലെ Complaint ഫോം തുറക്കുക — അത് ഔദ്യോഗിക Anonymous Complaint ഫോമാണ്.",
                "ആ ഫോമിൽ Complaint Type ആയി 'THEFT RELATED' എന്നതും താങ്കളുടെ വിഷയത്തിന് അനുയോജ്യമായ ഉപവിഭാഗം (THEFT FROM LINE / THEFT FROM METER / TARIFF MISUSE / UNAUTHORISED CONNECTED LOAD) ആയും തിരഞ്ഞെടുക്കുക.",
                "സ്ഥലം കൃത്യമായി എഴുതുക (ഫോം ആവശ്യപ്പെട്ട പോസ്റ്റ്/ലാന്ഡ്മാർക്ക്/ഏരിയ ഡീറ്റെയിൽസ് കൊടുക്കുക); കൺസ്യൂമർ നമ്പർ നിർബന്ധമല്ല.",
                "ബന്ധപ്പെട്ട ഔദ്യോഗിക റിപ്പോർട്ട് റഫറൻസ് ലഭിച്ചാൽ സൂക്ഷിക്കുക. മോഷണം അല്ലെങ്കിൽ കുറ്റം ആയിട്ടുള്ള തീരുമാനം വാങ്ങുന്നത് അധികാരപ്പെട്ട വിജിലൻസ്/APTS പരിശോധനയ്ക്കുശേഷം മാത്രമാണ് — ഞങ്ങൾ ആരെയും മോഷ്ടാക്കാരനാക്കി പ്രഖ്യാപിക്കുന്നില്ല.",
            ],
            fee_text="പരാതി ഫോമിൽ അപേക്ഷ സമർപ്പിക്കാൻ ഫീസ് ഉണ്ടോ എന്നത് ഔദ്യോഗിക ഫോം പേജിൽ ഉറപ്പാക്കുക — ഞങ്ങൾ ഇത് ഫീസ് ഈടാക്കുന്നില്ല.",
            fee_is_verified=0,
            source_url=WSS_FORM,
            source_label=f"Official WSS Anonymous Complaint form & Master Mapping Sheet 2 (retrieved {MAP_DATE}); KSEB Vigilance / APTS",
            verified_date=MAP_DATE,
            verify_notes="Never state that an automated tool can register a confirmed enforcement case; official investigation only.",
        )

    # 19: MISCONDUCT BY EMPLOYEES (2 subcats, consumer_number_required = no)
    for sub_clean in ("MISCONDUCT - AE AND BELOW", "MISCONDUCT - AEE AND ABOVE"):
        level_ml = (
            "Assistant Engineer (എ എ ഇ) പദവിയിലുള്ളതോ അതിലും താഴെയുള്ളതോ ആയ കെ എസ് ഇ ബി ജീവനക്കാരെ ആണ് പരാതിയിലൂടെ ഈ ഉപവിഭാഗത്തിൽ ഉൾപ്പെടുത്തേണ്ടത്."
            if "BELOW" in sub_clean
            else "Assistant Executive Engineer (എ എ എ ഇ / എ എസ് എസ് ടി എൻഇ) പദവിയോ അതിലും ഉയർന്ന പദവിയോ ഉള്ള ഉദ്യോഗസ്ഥരെ ആണ് ഈ ഉപവിഭാഗത്തിൽ റിപ്പോർട്ട് ചെയ്യേണ്ടത്."
        )
        add(
            f"misconduct_sub_{'ae' if 'BELOW' in sub_clean else 'aee'}",
            19, sid(19, sub_clean),
            sub_clean,
            sub_clean + (" — സെക്ഷൻ ഓഫീസ് തലത്തിലുള്ള ജീവനക്കാരെ സംബന്ധിച്ചത്" if "BELOW" in sub_clean else " — ഉദ്യോഗസ്ഥർ പദവിയിലുള്ളവരെ സംബന്ധിച്ചത്"),
            f"{level_ml} ഇത് HR/ആചാര സംബന്ധിയായ പരാതി ആണ്. ഫോം-നിയമം അനുസരിച്ച് ഈ ഉപവിഭാഗത്തിന് കൺസ്യൂമർ നമ്പർ ആവശ്യമില്ല (no) — പക്ഷേ എഴുതപ്പെട്ടതും കൃത്യമായി തിരിച്ചറിയാവുന്നതുമായ പരാതി ഔദ്യോഗികമായിടത്ത് തന്നെ അഭ്യർത്ഥിക്കപ്പെടുന്നു.",
            "യഥാർത്ഥ സംഭവം എഴുതാൻ കഴിയുന്ന, തങ്ങളുടെ കുറ്റം/സംഭവിച്ചത് പ്രഖ്യാപിക്കാൻ തയ്യാറുള്ള ആളുകളിൽ നിന്നുള്ള പരാതികൾ ഔദ്യോഗികമായി കൂടുതൽ അപ്രീഷേറ്റ് ചെയ്യപ്പെടുന്നു.",
            "Master Mapping Sheet 1 പ്രകാരം 'Written/attributable complaint expected' — അതായത് സംഭവം എവിടെ, എപ്പോൾ, എന്തുപറ്റി എന്ന് വ്യക്തമായി എഴുതി നൽകേണ്ടതുണ്ട്.",
            [
                {
                    "name": "Written/attributable factual complaint details (what happened, when, where, employee's name/designation if known)",
                    "name_ml": "സംഭവിച്ചത് കൃത്യമായി എഴുതുന്ന പരാതി കുറിപ്പ് — സംഭവത്തിന്റെ തീയതി/സമയം, സ്ഥലം/ഓഫീസ്, എന്താണ് സംഭവിച്ചത്, അഭിഭാഷകരുടെ അല്ലെങ്കിൽ ജീവനക്കാരന്റെ പേര് അല്ലെങ്കിൽ ജോലിസ്ഥലം (അറിയാമെങ്കിൽ), താങ്കളുടെ യഥാർത്ഥ ബന്ധപ്പെടാവുന്ന വിലാസം",
                    "purpose_ml": "പരിശോധനാ അധികാരികൾക്ക് സത്യാവസ്ഥ അന്വേഷിക്കാൻ കൃത്യമായ കേസ് തയ്യാറാക്കാൻ.",
                    "why_ml": "Master Mapping Sheet 1-ൽ 'Written/attributable complaint expected' എന്ന് ഔദ്യോഗികമായി കാണിക്കുന്നതു കൊണ്ട്.",
                    "how_ml": "വെറും അന്ധ ആരോപണം മാത്രം എഴുതാതെ, സംഭവിച്ചത് താങ്കളുടെ അറിവിൽ എന്താണോ അത് മാത്രം ഉപരീക്ഷകൾ ഇല്ലാതെ എഴുതുക.",
                    "where_ml": "WSS ഔദ്യോഗിക ഫോമിൽ 'MISCONDUCT BY EMPLOYEES' അല്ലെങ്കിൽ ഹയർ ഓഫീസ് / Vigilance Wing.",
                }
            ],
            1,
            WSS_FORM,
            "WSS official form (select MISCONDUCT BY EMPLOYEES -> appropriate subcategory based on employee rank) OR concerned higher KSEB office (e.g., Division Office) / Vigilance Wing",
            [
                "ആദ്യം പരാതി ഏത് ജോലിക്കാരന്റെ പദവിക്ക് അനുയോജ്യമാണോ അത് തിരഞ്ഞെടുക്കുക: AE പദവിയിലോ അതിൽ താഴെയോ ആണെങ്കിൽ 'MISCONDUCT - AE AND BELOW'; AEE പദവിയിലോ അതിലും കൂടുതലോ ആണെങ്കിൽ 'MISCONDUCT - AEE AND ABOVE'.",
                "സംഭവത്തിന്റെ തീയതി, സ്ഥലം, കൃത്യം എന്താണ് നടന്നത് എന്നത് വ്യക്തമായി ഒരു കുറിപ്പായി തയ്യാറാക്കുക.",
                "ഔദ്യോഗിക WSS പരാതി ഫോമിൽ 'MISCONDUCT BY EMPLOYEES' തിരഞ്ഞെടുത്തോ അല്ലെങ്കിൽ ഉന്നത KSEB ഓഫീസിൽ (ഡിവിഷൻ ഓഫീസ് മുതലായവ) എഴുതി നൽകുക. ഔദ്യോഗിക പരാതി റഫറൻസ് സൂക്ഷിക്കുക.",
                "കൃത്യമായ സാക്ഷ്യങ്ങളോ ഉണ്ടെങ്കിൽ ഔദ്യോഗിക പരിശോധനക്ക് ഉപയോഗിക്കാനായി അവ സൂക്ഷിച്ച് ഓഫീസിൽ ചോദിച്ച് നൽകുക.",
                "ആരെയും കുറ്റക്കാരനായി പ്രഖ്യാപിക്കുന്നില്ല, അന്വേഷണം നടന്നു എന്നോ അല്ലെങ്കിൽ ശിക്ഷ ഏറ്റിട്ടുണ്ടെന്നോ ഞങ്ങൾ പറയുന്നില്ല — ഔദ്യോഗിക തീരുമാനം KSEB ന്റെ അധികാരപ്പെട്ട അന്വേഷണ ഘട്ടത്തിലെങ്കിൽ മാത്രം വരും.",
            ],
            fee_text="",
            fee_is_verified=0,
            source_url=WSS_FORM,
            source_label=f"Official WSS Anonymous Complaint form & Master Mapping Sheet 1, 2 (retrieved {MAP_DATE})",
            verified_date=MAP_DATE,
            verify_notes="Never promise disciplinary action or invent investigation outcomes.",
        )

    return refs
