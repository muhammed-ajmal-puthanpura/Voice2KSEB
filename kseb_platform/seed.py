"""Seed data loader: offices, consumers, taxonomy, workflow rules, procedure KB, demo users.

Idempotent. Reads Voice2KSEB_Complaint_Mapping.xlsx directly (stdlib xlsx_reader)
and preserves exact WSS strings from the workbook.
"""

from __future__ import annotations

import json
from pathlib import Path
import re
import sqlite3
from typing import Any

from .config import MAPPING_SNAPSHOT_PATH, MAPPING_XLSX_PATH, MAPPING_SOURCE_DATE, VERIFIED_DATE_TODAY
from .procedures_data import build_procedure_references, PROCEDURE_OVERRIDES
from .schema import REQUIRED_TABLES, connect, init_db, transaction
from .xlsx_reader import read_mapping_tables

# 6 clearly labelled fictional section offices (none represent a real official office record)
FICTIONAL_OFFICES: list[dict[str, Any]] = [
    {
        "code": "FIC-01",
        "name": "FICTIONAL - Thalassery North Demo Section",
        "official_display_name": "Fictional Thalassery North Demo Section (Simulated Demo Office)",
        "district": "Kannur (Simulated)",
        "panchayat_or_area": "Thalassery North Demo Area, Logeshwaram, Neerkunnam, Palayam Demo, Circus Maidan Demo",
        "address_ml": "നമ്പർ 1 കൃത്രിമ പ്രദർശന സെക്ഷൻ, തലശ്ശേരി വടക്ക് പ്രദേശം (പരീക്ഷണത്തിനുള്ളത് മാത്രം)",
        "phone": "0490-0000001 (DEMO)",
        "area_keywords": ["thalassery north", "logeshwaram", "neerkunnam", "palayam", "circus maidan", "തലശ്ശേരി വടക്ക്", "ലോഗേശ്വരം", "നീർക്കുന്നം", "പാളയം"],
    },
    {
        "code": "FIC-02",
        "name": "FICTIONAL - Thalassery South Demo Section",
        "official_display_name": "Fictional Thalassery South Demo Section (Simulated Demo Office)",
        "district": "Kannur (Simulated)",
        "panchayat_or_area": "Thalassery South Demo Area, Dharmadam Demo, Chokli Road Demo, Pokkunnu Demo",
        "address_ml": "നമ്പർ 2 കൃത്രിമ പ്രദർശന സെക്ഷൻ, തലശ്ശേരി തെക്ക് പ്രദേശം (പരീക്ഷണത്തിനുള്ളത് മാത്രം)",
        "phone": "0490-0000002 (DEMO)",
        "area_keywords": ["thalassery south", "dharmadam", "chokli", "chokli road", "pokkunnu", "തലശ്ശേരി തെക്ക്", "ധർമ്മാടം", "ചോക്ലി", "പൊക്കുന്ന്"],
    },
    {
        "code": "FIC-03",
        "name": "FICTIONAL - Tellicherry Seaport Demo Section",
        "official_display_name": "Fictional Tellicherry Seaport Demo Section (Simulated Demo Office)",
        "district": "Kannur (Simulated)",
        "panchayat_or_area": "Tellicherry Port Demo Area, Beach Road Demo, Fort Road Demo, overbridge demo",
        "address_ml": "നമ്പർ 3 കൃത്രിമ പ്രദർശന സെക്ഷൻ, കടപ്പുറം-കോട്ട പ്രദേശം (പരീക്ഷണത്തിനുള്ളത് മാത്രം)",
        "phone": "0490-0000003 (DEMO)",
        "area_keywords": ["seaport", "port road", "beach road", "fort road", "tellicherry", "തലശ്ശേരി", "തലശേരി", "തിരിച്ചറിയൽ", "ഫോർട്ട് റോഡ്", "ബീച്ച് റോഡ്"],
    },
    {
        "code": "FIC-04",
        "name": "FICTIONAL - Anjarakandy Demo Section",
        "official_display_name": "Fictional Anjarakandy Demo Section (Simulated Demo Office)",
        "district": "Kannur (Simulated)",
        "panchayat_or_area": "Anjarakandy Demo Area, Kannavam Demo, Mambalam Demo, Kannur Road Demo",
        "address_ml": "നമ്പർ 4 കൃത്രിമ പ്രദർശന സെക്ഷൻ, അഞ്ചരക്കണ്ടി പ്രദേശം (പരീക്ഷണത്തിനുള്ളത് മാത്രം)",
        "phone": "0490-0000004 (DEMO)",
        "area_keywords": ["anjarakandy", "kannavam", "mambalam", "anjara", "അഞ്ചരക്കണ്ടി", "കണ്ണവം", "മാമ്പ്ലാട്", "മാമ്പളം"],
    },
    {
        "code": "FIC-05",
        "name": "FICTIONAL - Pinarayi Demo Section",
        "official_display_name": "Fictional Pinarayi Demo Section (Simulated Demo Office)",
        "district": "Kannur (Simulated)",
        "panchayat_or_area": "Pinarayi Demo Area, Keezhallur Demo, Kadirur Demo, Adavathur Demo",
        "address_ml": "നമ്പർ 5 കൃത്രിമ പ്രദർശന സെക്ഷൻ, പിന്നറായി പ്രദേശം (പരീക്ഷണത്തിനുള്ളത് മാത്രം)",
        "phone": "0490-0000005 (DEMO)",
        "area_keywords": ["pinarayi", "keezhallur", "kadirur", "adavathur", "പിന്നറായി", "കീഴല്ലൂർ", "കാദിരൂർ"],
    },
    {
        "code": "FIC-06",
        "name": "FICTIONAL - Peravoor Demo Section",
        "official_display_name": "Fictional Peravoor Demo Section (Simulated Demo Office)",
        "district": "Kannur (Simulated)",
        "panchayat_or_area": "Peravoor Demo Area, Koottupuzha Demo Road, Kanichar Road Demo, Padavil Demo",
        "address_ml": "നമ്പർ 6 കൃത്രിമ പ്രദർശന സെക്ഷൻ, പേരാവൂർ പ്രദേശം (പരീക്ഷണത്തിനുള്ളത് മാത്രം)",
        "phone": "0490-0000006 (DEMO)",
        "area_keywords": ["peravoor", "koottupuzha", "kanichar", "padavil", "പേരാവൂർ", "കൂട്ടുപുഴ", "കാനിച്ചാർ", "പടവിൽ"],
    },
]

# 4 synthetic consumers per office = 24 synthetic consumers.
# Names are Malayalam-transliterated common names; phone numbers use obviously fictional 9000000xxx range.
SYNTHETIC_CONSUMER_TEMPLATES = [
    ("Sajeevan K.", "സജീവൻ കെ.", "Domestic LT (1-Phase)"),
    ("Rashida Beevi M.", "റഷീദ ബീവി എം.", "Domestic LT (1-Phase)"),
    ("Pradeepan V.", "പ്രദീപൻ വി.", "Domestic LT (3-Phase)"),
    ("Meena Kumari P.", "മീന കുമാരി പി.", "Commercial LT (1-Phase)"),
]

GROUP_META = {
    1:  ("A", "Group A - Direct fault registration (consumer)", "direct", "consumer_office", 0, 0),
    2:  ("B", "Group B - Public infrastructure hazard (location-based)", "public_report", "location_office", 0, 1),
    3:  ("B", "Group B - Public infrastructure hazard (location-based)", "public_report", "location_office", 0, 1),
    4:  ("B", "Group B - Public infrastructure hazard (location-based)", "public_report", "location_office", 0, 1),
    5:  ("A", "Group A - Direct fault registration (consumer)", "direct", "consumer_office", 0, 0),
    6:  ("A", "Group A - Direct fault registration (consumer)", "direct", "consumer_office", 0, 0),
    7:  ("A", "Group A - Direct fault registration (consumer)", "direct", "consumer_office", 0, 0),
    8:  ("A", "Group A - Direct fault registration (consumer)", "direct", "consumer_office", 0, 0),
    9:  ("B", "Group B - Public infrastructure report (location-based)", "public_report", "location_office", 0, 1),
    10: ("C", "Group C - Life-safety emergency (immediate human help)", "emergency", "immediate_human", 0, 0),
    11: ("C", "Group C - Emergency / hazard escalation", "emergency", "immediate_human", 0, 0),
    12: ("D", "Group D - Billing guidance (inform & guide; no auto-ticket)", "billing", "none", 0, 0),
    13: ("E", "Group E - Service at doorsteps application guidance", "service_application", "none", 0, 0),
    14: ("E", "Group E - New connection application guidance", "service_application", "none", 0, 0),
    15: ("E", "Group E - Account data correction guidance", "service_application", "none", 0, 0),
    16: ("E", "Group E - Solar procedure & grievance guidance", "service_application", "none", 0, 0),
    17: ("E", "Group E - Pending service-request grievance guidance", "service_application", "none", 0, 0),
    18: ("F", "Group F - Power theft / tariff misuse reporting guidance", "vigilance", "none", 0, 0),
    19: ("F", "Group F - Employee misconduct reporting guidance", "vigilance", "none", 0, 0),
}

CATEGORY_NAMES_ML = {
    1: "വിദ്യുത് ഇല്ല (പവർ ഇല്ലാത്തത്)",
    2: "ലൈൻ അപകടം / തൂങ്ങിയിരിക്കുന്ന വയർ",
    3: "പോൾ അപകടം / ചരിഞ്ഞ പോൾ",
    4: "ട്രാൻസ്ഫോർമർ അപകടം",
    5: "സർവീസ് വയർ (വീട്ടിലെത്തുന്ന കമ്പി)",
    6: "വോൾട്ടേജ് കുറവോ കൂടുതലോ",
    7: "പതിവായി പവർ കടക്കുക / കറന്റ് നിലക്കുന്നത്",
    8: "മീറ്റർ അപകടം",
    9: "തെരുവ് വിളക്ക് പ്രശ്നം",
    10: "വൈദ്യുതി അപകടം / അതീവ അടിയന്തിര സഹായം",
    11: "സുരക്ഷാ അപകട സാധ്യത / ഹസാർഡ്",
    12: "ബിൽ / ബില്ലിങ്ങ് സംബന്ധിയായ സംശയങ്ങൾ",
    13: "വീട്ടിലെത്തുന്ന സർവീസുകൾ (സർവീസ് അറ്റ് ഡോർസ്റ്റെപ്സ്)",
    14: "പുതിയ വൈദ്യുതി കണക്ഷൻ അപേക്ഷ",
    15: "പേര് / വിലാസം / മൊബൈൽ നമ്പർ തിരുത്തൽ",
    16: "സോളാർ (സൂര്യോർജ്ജം) സംബന്ധിയായ സേവനങ്ങൾ",
    17: "നടപ്പിലുള്ള അപേക്ഷയിലെ വിലക്കർക്ക് പരാതി",
    18: "വൈദ്യുതി മോഷണം / ടാരിഫ് ഉപയോഗ റിപ്പോർട്ട്",
    19: "ജീവനക്കാരുടെ കുമ്മിള് / മിസ്കണ്ടക്ട് പരാതി",
}

SUBCAT_NAMES_ML: dict[str, str] = {
    "NO POWER": "വീട്ടിൽ പൂർണ്ണമായും പവർ ഇല്ല",
    "NO POWER SINGLE PHASE": "ഒരു ഫേസ് മാത്രം പോയി (സിംഗിൾ ഫേസ്)",
    "NO POWER TWO PHASE": "രണ്ട് ഫേസ് പോയി (ടു ഫേസ്)",
    "LINE LOW LYING": "വൈദ്യുതി വയർ താഴേക്ക് തൂങ്ങി നിൽക്കുന്നു",
    "SPARK ON LINE": "ലൈനിൽ സ്പാർക്ക് ഉണ്ടാകുന്നു",
    "TREE FELL ON LINE": "മരം ലൈനിൽ വീണിട്ടുണ്ട്",
    "LINE BUNCHED/SHORT CIRCUITED": "വയറുകൾ കൂട്ടിക്കൊണ്ടോ ചോർച്ചോ ഉണ്ട്",
    "SINGLE STRANDED CONDUCTOR/LINE ABOUT TO SNAP/BREAK": "വയർ അറ്റക്ക് നിന്ന് തടിയാനായി / ടൂട്ടാനായിട്ടുണ്ട്",
    "TREE BRANCHES TOUCHING /CREEPERS LINE": "മരത്തിന്റെ കൊമ്പുകൾ അല്ലെങ്കിൽ കമ്പള്ളികൾ ലൈനിൽ തൊടുന്നു",
    "LINE DRAWN WITHOUT PRIOR CONSENT": "സമ്മതം കൂടാതെ ഇട്ട വൈദ്യുതി ലൈൻ (യുക്തി തർക്കം)",
    "POLE BROKEN": "പോൾ ഒടിഞ്ഞിട്ടുണ്ട്",
    "POLE LEANING /SLANTED": "പോൾ ചരിഞ്ഞുകിടക്കുന്നു",
    "SPARK ON POLE": "പോളിൽ സ്പാർക്ക് ഉണ്ടാകുന്നു",
    "POLE RUSTED": "പോൾ ഇരുമ്പിൽ കേടായി / ദുർബലമായി",
    "SECTION FUSE CARRIER MISSING": "പോളിലെ ഫ്യൂസ് കാരിയർ അഭാവം",
    "POLE ERECTED WITHOUT PRIOR CONSENT": "സമ്മതം കൂടാതെ നടപ്പുചെയ്ത പോൾ",
    "SMOKE/FLAME FROM TRANSFORMER": "ട്രാൻസ്ഫോർമറിൽ പുക അല്ലെങ്കിൽ തീ",
    "SPARKING AT TERMINALS/FUSE": "ട്രാൻസ്ഫോർമറിന്റെ ടെർമിനൽ / ഫ്യൂസിൽ സ്പാർക്ക്",
    "NO FUSE CARRIER/OPEN FUSE UNIT": "ട്രാൻസ്ഫോർമറിലെ ഫ്യൂസ് യൂണിറ്റ് തുറന്നു കിടക്കുന്നു",
    "TRANSFORMER OIL LEAKAGE": "ട്രാൻസ്ഫോർമർ ഓയിൽ ചോരുന്നു",
    "NO FENCING/SAFETY ISSUES": "ട്രാൻസ്ഫോർമർ യാർഡിൽ ഫെൻസിങ്ങ് ഇല്ല / സുരക്ഷാ പ്രശ്നം",
    "TOUCHING/CREEPERS AT TRANSFORMER YARD": "ട്രാൻസ്ഫോർമർ യാർഡിൽ മരം / കമ്പള്ളികൾ തൊടുന്നു",
    "SERVICE WIRE DAMAGED/BROKEN": "വീട്ടിലെത്തുന്ന സർവീസ് വയർ ഒടിഞ്ഞിട്ടുണ്ട്",
    "SERVICE WIRE LOOSE": "സർവീസ് വയർ ഇളിഞ്ഞുനിൽക്കുന്നു",
    "SERVICE WIRE LOW LYING": "സർവീസ് വയർ താഴേക്ക് തൂങ്ങി നിൽക്കുന്നു",
    "GUY WIRE DAMAGED": "ഗയ് വയർ (താങ്ങ് കമ്പി) തേൽക്കുന്നത്",
    "S/W DRAWN  WITHOUT PRIOR CONSENT": "സമ്മതം കൂടാതെ വലിച്ച സർവീസ് വയർ",
    "LOW VOLTAGE": "വോൾട്ടേജ് കുറവ് (ലാമ്പുകൾ മങ്ങുന്നത്)",
    "HIGH VOLTAGE": "വോൾട്ടേജ് കൂടുതൽ",
    "VOLTAGE FLUCTUATION": "വോൾട്ടേജ് പലപ്പോഴായി കുറയുകയും കൂടുകയും ചെയ്യുന്നു",
    "FREQUENT SUPPLY INTERRUPTION": "പതിവായി കറന്റ് പോകുക",
    "FREQUENT LOW VOLTAGE": "പതിവായി വോൾട്ടേജ് കുറയുക",
    "METER BURNT": "മീറ്റർ കത്തിപ്പോയി / ബർന്ന് ആയി",
    "METER TERMINAL LOOSE": "മീറ്ററിന്റെ ടെർമിനൽ ഇളിഞ്ഞുനിൽക്കുന്നു",
    "FAULTY METER": "മീറ്റർ കേടായി / തെറ്റായി പ്രവർത്തിക്കുന്നു",
    "METER DISPLAY DAMAGED": "മീറ്റർ ഡിസ്പ്ലേ കേടായി / കാണുന്നില്ല",
    "OVER READING": "മീറ്റർ കൂടുതൽ റീഡിങ്ങ് കാണിക്കുന്നു (ওভർ റീഡിങ്ങ്)",
    "STREET LIGHT NOT WORKING": "തെരുവ് വിളക്ക് പ്രവർത്തിക്കുന്നില്ല",
    "STREET LIGHT LOOSE CONTACT /FLICKERING": "തെരുവ് വിളക്ക് മിന്നിമിന്നുങ്ങുന്നു (ലൂസ് കോൺടാക്റ്റ്)",
    "STREET LIGHT NOT SWITCHED OFF": "പകൽ സമയത്തും തെരുവ് വിളക്ക് കത്തിക്കൊണ്ടിരിക്കുന്നു",
    "STREET LIGHT POSITION CHANGE": "തെരുവ് വിളക്കിന്റെ സ്ഥാനം മാറ്റാൻ അഭ്യർത്ഥന",
    "(no sub-category on WSS)": "(ഔദ്യോഗിക വെബ്സൈറ്റിൽ പ്രത്യേക ഉപവിഭാഗം ഇല്ല)",
}

EXCLUDED_TIER_PREFIX = "Out of scope"
IN_SCOPE_TIERS = {"Tier 1 - Core in scope", "Tier 2 - Optional in scope"}

PRIORITY_CODE_MAP = {
    "P1": (1, "P1 - High priority safety/safety-risk flag (prototype label, not official SLA)"),
    "P2": (2, "P2 - Priority supply/service fault (prototype label)"),
    "P3": (3, "P3 - Standard fault/voltage/service priority (prototype label)"),
    "P4": (4, "P4 - Low priority maintenance (prototype label)"),
}


def priority_from_text(priority_text: str, sub_name: str = "") -> tuple[int, str]:
    s = f"{priority_text} {sub_name}".upper()
    # Highest matching severity (P1 first)
    for code in ("P1", "P2", "P3", "P4"):
        rank, label = PRIORITY_CODE_MAP[code]
        if f"{code} " in s or f"{code}\n" in s or s.startswith(code):
            # Special nuance: if subcategory is clearly a P1 hazard (spark, smoke/flame, broken, burnt, snapped), prefer P1
            return rank, label
    if any(k in s for k in ("SPARK", "SMOKE", "FLAME", "BROKEN", "BURNT", "SNAP")):
        return 1, PRIORITY_CODE_MAP["P1"][1]
    return 3, PRIORITY_CODE_MAP["P3"][1]


# Subcategory-specific priority overrides anchored to PROPOSED priority column meaning
SUB_PRIORITY_P1 = {
    "SPARK ON LINE", "TREE FELL ON LINE", "LINE BUNCHED/SHORT CIRCUITED",
    "SINGLE STRANDED CONDUCTOR/LINE ABOUT TO SNAP/BREAK",
    "POLE BROKEN", "SPARK ON POLE",
    "SMOKE/FLAME FROM TRANSFORMER", "SPARKING AT TERMINALS/FUSE",
    "SERVICE WIRE DAMAGED/BROKEN", "METER BURNT",
}


def sub_priority(sub_name_clean: str, sub_tier: str, parent_tier: str, proposed: str, rule_note: str) -> tuple[int, str]:
    if sub_name_clean in SUB_PRIORITY_P1:
        return 1, PRIORITY_CODE_MAP["P1"][1]
    if sub_tier.startswith("Emergency") or "accident" in rule_note.lower():
        return 1, PRIORITY_CODE_MAP["P1"][1]
    if "P2 High" in proposed and sub_tier.startswith("Tier 1"):
        if any(w in sub_name_clean for w in ("DAMAGED", "LOOSE", "BROKEN", "SPARK", "OPEN FUSE", "OIL LEAKAGE", "FUSE CARRIER MISSING")):
            return 2, PRIORITY_CODE_MAP["P2"][1]
        if sub_name_clean.startswith("NO POWER"):
            return 2, PRIORITY_CODE_MAP["P2"][1]
        if sub_name_clean.startswith("SERVICE WIRE"):
            return 2, PRIORITY_CODE_MAP["P2"][1]
        return 2, PRIORITY_CODE_MAP["P2"][1]
    if sub_tier.startswith("Tier 2"):
        return (3 if "OVER READING" in sub_name_clean else 4, PRIORITY_CODE_MAP["P3" if "OVER READING" in sub_name_clean else "P4"][1])
    if sub_name_clean.startswith("LINE LOW LYING"):
        return 2, PRIORITY_CODE_MAP["P2"][1]
    if sub_name_clean.startswith("POLE LEANING"):
        return 2, PRIORITY_CODE_MAP["P2"][1]
    return 3, PRIORITY_CODE_MAP["P3"][1]


def required_slots_for(handler_type: str, cat_ord: int, sub_clean: str) -> list[str]:
    """Slots required by backend before FINAL_CONFIRMATION (excluding consumer_number which is its own slot)."""
    if handler_type == "direct":
        if cat_ord == 1:  # NO POWER
            return ["outage_scope"]  # single house / neighbours too (scope check in Excel workflow)
        if cat_ord == 5:  # SERVICE WIRE
            return ["wire_condition"]  # condition / on ground?
        if cat_ord == 6:  # VOLTAGE
            return ["since_when", "neighbours_affected"]
        if cat_ord == 7:  # FREQUENT INTERRUPTION
            return ["frequency_pattern", "neighbours_affected"]
        if cat_ord == 8:  # METER
            return ["symptom_details"]  # confirmed symptom observation (already partly in subcat) -> ask follow-up
    if handler_type == "public_report":
        return ["location"]  # location is mandatory for location routing; landmark asked as follow-up
    return []


def optional_slots_for(handler_type: str, cat_ord: int) -> list[str]:
    if handler_type == "direct":
        base = ["callback_number"]
        if cat_ord == 1:
            base += ["main_switch_checked", "visible_cause"]
        elif cat_ord == 5:
            base += ["supply_status", "location"]
        elif cat_ord == 6:
            base += ["appliance_damage"]
        elif cat_ord == 7:
            base += ["time_of_day"]
        elif cat_ord == 8:
            base += ["supply_status", "smell_or_smoke"]
        return base
    if handler_type == "public_report":
        return ["landmark", "anyone_injured", "on_road_or_near_building", "callback_number"]
    if handler_type == "emergency":
        return ["location", "callback_number", "anyone_injured", "description"]
    return ["callback_number", "application_reference", "bill_month"]


def doc_guidance_for(handler_type: str, cat_ord: int, sub_clean: str, doc_raw: str) -> list[dict]:
    """Document guidance items (ONLY items backed by Excel and/or verified official URLs)."""
    proc = PROCEDURE_OVERRIDES.get(cat_ord, {})
    docs = proc.get("subcat_docs", {}).get(sub_clean)
    if docs is None:
        docs = proc.get("docs", [])
    if handler_type == "direct" and cat_ord == 8 and not docs:
        return [{
            "name": "Later meter replacement/testing note (Meter testing fee & replacement charges to verify with KSEB)",
            "name_ml": "മീറ്റർ മാറ്റിസ്ഥാപിക്കുന്നതുമായി ബന്ധപ്പെട്ട ചാർജുകൾ പിന്നീട് ഓഫീസ് അറിയിക്കും — പരിശോധനാ ഫീസ് ഉണ്ടോ എന്ന് ഉറപ്പാക്കാൻ (Master Mapping VERIFY ഐറ്റം)",
            "why_ml": "Master Mapping അനുസരിച്ച് രജിസ്ട്രേഷൻ സമയത്ത് രേഖകൾ ആവശ്യമില്ല (No at registration); എന്നാൽ മാറ്റിസ്ഥാപിക്കുമ്പോൾ ചാർജ് കാര്യം ഓഫീസിൽ ഉറപ്പാക്കണം.",
            "how_ml": "ഈ പരാതിയുടെ കാര്യത്തിൽ സെക്ഷൻ ജീവനക്കാർ പറഞ്ഞ തുകയുടെ ഔദ്യോഗിക അറിയിപ്പ് (demand note / ചെക്ക്ലിസ്റ്റ്) മാത്രം ആശ്രയിക്കുക.",
            "where_ml": "ബന്ധപ്പെട്ട സെക്ഷൻ ഓഫീസ്.",
        }]
    return list(docs or [])


def build_config_from_mapping(xlsx_path: str | Path = MAPPING_XLSX_PATH) -> dict:
    raw = read_mapping_tables(xlsx_path)
    cats_in = raw["categories"]
    subs_in = raw["subcategories"]
    # Cross-check count matches 19 and names are unique
    assert len(cats_in) == 19, f"Expected 19 categories in Master Mapping, got {len(cats_in)}"
    names = [c["official_name"] for c in cats_in]
    assert len(set(names)) == 19, "Duplicate category name in Master Mapping"

    categories_out = []
    for c in cats_in:
        ordinal = c["ordinal"]
        group_code, group_label, handler_type, routing_mode, supports_direct, supports_public = GROUP_META[ordinal]
        if ordinal == 11:
            # HAZARD/ACCIDENT supports emergency escalation + non-immediate P1 hazard report
            supports_public = 0
        cats_out_item = {
            "ordinal": ordinal,
            "code": f"CAT-{ordinal:02d}",
            "name": c["official_name"],  # exact verbatim official string from Excel
            "display_name": c["official_name"].title().replace("Interrruption", "Interruption"),
            "display_name_ml": CATEGORY_NAMES_ML[ordinal],
            "group_code": group_code,
            "group_label": group_label,
            "tier": c["tier"],
            "consumer_number_required": 1 if c["consumer_rule_raw"].lower() == "yes" else 0,
            "routing_mode": routing_mode,
            "supports_direct_registration": 1 if handler_type == "direct" else 0,
            "supports_public_report": 1 if handler_type == "public_report" else 0,
            "supports_guidance": 1,
            "handler_type": handler_type,
            "nature": c["nature"],
            "customer_needs": c["customer_needs"],
            "documents_text": c["documents_raw"],
            "proposed_workflow": c["proposed_workflow"],
            "proposed_slots_raw": c["proposed_slots_raw"],
            "proposed_priority": c["proposed_priority"],
            "backend_requirement": c["backend_requirement"],
            "verify_note": c["verify_note"],
        }
        categories_out.append(cats_out_item)

    subcats_out = []
    for s in subs_in:
        cat = next(c for c in categories_out if c["name"] == s["category_official_name"])
        sub_clean = s["display_name_en"]
        sub_tier = s["tier"]
        in_scope_tier = sub_tier in IN_SCOPE_TIERS
        handler = cat["handler_type"]
        if not in_scope_tier:
            # EXCLUDED subcategories per Sheet 2 (Out of scope inform & redirect):
            # handled ONLY via guidance — never direct fault tickets, never auto public reports.
            sub_handler = "guidance_only"
            reg_flag = 0
        elif handler == "direct":
            sub_handler = "direct"
            reg_flag = 1
        elif handler == "public_report":
            sub_handler = "public_report"
            reg_flag = 1
        elif handler == "emergency":
            sub_handler = "emergency"
            reg_flag = 1 if cat["ordinal"] == 11 else 0  # #11 logs P1 hazard report in non-immediate case too
        else:
            sub_handler = handler  # billing, service_application, vigilance
            reg_flag = 0

        prank, plabel = sub_priority(sub_clean, sub_tier, cat["tier"], s["priority_proposed"], s["note"])
        # Pick workflow rule key
        if sub_handler == "guidance_only":
            rule_key = "excluded_consent_or_position_redirect"
        elif handler == "direct":
            rule_key = "group_a_direct_registration"
        elif handler == "public_report":
            rule_key = "group_b_public_infrastructure_report"
        elif handler == "emergency":
            rule_key = "group_c_emergency_escalation"
        elif handler == "billing":
            rule_key = "group_d_billing_guidance"
        elif handler == "service_application":
            rule_key = "group_e_guided_application_or_grievance"
        else:
            rule_key = "group_f_vigilance_or_misconduct_guidance"

        # Verification requirement: Excel requires consumer number + DB verification for consumer premises fault complaints.
        verification_required = 1 if sub_handler == "direct" else 0

        subcats_out.append({
            "ordinal": s["ordinal"],
            "category_ordinal": cat["ordinal"],
            "category_name": cat["name"],
            "name_en": s["name_en"],
            "display_name_en": sub_clean,
            "name_ml": SUBCAT_NAMES_ML.get(s["name_en"], SUBCAT_NAMES_ML.get(sub_clean, sub_clean)),
            "is_placeholder": 0 if s["has_wss_subcategory"] else 1,
            "tier": sub_tier,
            "sub_handler": sub_handler,
            "in_scope_registration": reg_flag,
            "consumer_number_required": s["consumer_number_required"],
            "rule_note": s["note"],
            "routing_key": s["routing_key"],
            "priority_label": plabel,
            "priority_rank": prank,
            "priority_is_proposed": 1,
            "rule_key": rule_key,
            "verification_required": verification_required,
            "required_slots": required_slots_for("direct" if sub_handler == "direct" else sub_handler, cat["ordinal"], sub_clean) if sub_handler in ("direct", "public_report") else [],
            "optional_slots": optional_slots_for("emergency" if sub_handler == "emergency" else ("direct" if sub_handler == "direct" else sub_handler), cat["ordinal"]),
            "documents_note": cat["documents_text"],
            "doc_guidance": doc_guidance_for(sub_handler, cat["ordinal"], sub_clean, cat["documents_text"]),
            "proposed_priority": s["priority_proposed"],
        })

    return {
        "categories": categories_out,
        "subcategories": subcats_out,
        "sources": raw["sources"],
        "mapping_source_date": MAPPING_SOURCE_DATE,
    }


def save_mapping_snapshot(mapping_cfg: dict) -> None:
    MAPPING_SNAPSHOT_PATH.parent.mkdir(parents=True, exist_ok=True)
    MAPPING_SNAPSHOT_PATH.write_text(
        json.dumps(mapping_cfg, ensure_ascii=False, indent=2), encoding="utf-8"
    )


def load_mapping_cfg(xlsx_path: str | Path | None = None) -> dict:
    """Load mapping config: prefer live Excel if present, else bundled snapshot."""
    p = Path(xlsx_path) if xlsx_path else MAPPING_XLSX_PATH
    if p.is_file():
        return build_config_from_mapping(p)
    if MAPPING_SNAPSHOT_PATH.is_file():
        return json.loads(MAPPING_SNAPSHOT_PATH.read_text(encoding="utf-8"))
    raise FileNotFoundError(
        f"Neither {MAPPING_XLSX_PATH} nor {MAPPING_SNAPSHOT_PATH} found. "
        "Place Voice2KSEB_Complaint_Mapping.xlsx in project root."
    )


def seed_offices_and_consumers(conn: sqlite3.Connection) -> dict:
    with transaction(conn) as c:
        for off in FICTIONAL_OFFICES:
            c.execute(
                """
                INSERT INTO section_offices
                (code, name, official_display_name, is_fictional, district, panchayat_or_area,
                 address_ml, phone, office_hours, is_active)
                VALUES (?, ?, ?, 1, ?, ?, ?, ?, 'Fictional demo office — hours not representative of KSEB', 1)
                ON CONFLICT(code) DO UPDATE SET
                    name=excluded.name,
                    official_display_name=excluded.official_display_name,
                    district=excluded.district,
                    panchayat_or_area=excluded.panchayat_or_area,
                    address_ml=excluded.address_ml,
                    phone=excluded.phone,
                    is_fictional=1
                """,
                (
                    off["code"], off["name"], off["official_display_name"], off["district"],
                    off["panchayat_or_area"], off["address_ml"], off["phone"],
                ),
            )

        office_rows = {r["code"]: dict(r) for r in c.execute("SELECT * FROM section_offices WHERE code LIKE 'FIC-%'").fetchall()}

        # Create 4 synthetic consumers per office = 24 total, deterministic 13-digit numbers starting with 6699
        for idx, off in enumerate(FICTIONAL_OFFICES, start=1):
            off_row = office_rows[off["code"]]
            area_sample = off["panchayat_or_area"].split(",")[0]
            for j, (name, name_ml, conn_type) in enumerate(SYNTHETIC_CONSUMER_TEMPLATES, start=1):
                # 6699 (4) + office_idx (2) + seq (7) = 13 digits
                cnum = f"6699{idx:02d}{(j * 137):07d}"
                assert len(cnum) == 13 and cnum.isdigit()
                address_ml = f"വീട് നം {idx}{j} (സിന്തറ്റിക് ഡെമോ വിലാസം), {area_sample}, കണ്ണൂർ സിമുലേറ്റഡ് പ്രദേശം"
                phone = f"900000{idx:02d}{j:02d}"  # 10 digits? let's compute below explicitly 10 digits
                phone = f"900000{idx}{j:03d}"[:10]
                phone = f"{9000000000 + idx*1000 + j:010d}"
                c.execute(
                    """
                    INSERT INTO consumers
                    (consumer_number, name, name_ml, registered_address, district, phone_number,
                     connection_type, section_office_id, is_synthetic, is_active)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, 1, 1)
                    ON CONFLICT(consumer_number) DO UPDATE SET
                        name=excluded.name,
                        name_ml=excluded.name_ml,
                        registered_address=excluded.registered_address,
                        district=excluded.district,
                        phone_number=excluded.phone_number,
                        connection_type=excluded.connection_type,
                        section_office_id=excluded.section_office_id,
                        is_synthetic=1
                    """,
                    (
                        cnum, name, name_ml, address_ml, off["district"], phone,
                        conn_type, off_row["id"],
                    ),
                )

    return {
        "offices": conn.execute("SELECT COUNT(*) FROM section_offices WHERE is_fictional=1").fetchone()[0],
        "consumers": conn.execute("SELECT COUNT(*) FROM consumers WHERE is_synthetic=1").fetchone()[0],
    }


def seed_taxonomy_and_rules(conn: sqlite3.Connection, mapping_cfg: dict | None = None) -> dict:
    cfg = mapping_cfg or load_mapping_cfg()
    with transaction(conn) as c:
        for cat in cfg["categories"]:
            mapping_raw = {k: cat[k] for k in ("proposed_workflow", "proposed_slots_raw", "proposed_priority", "backend_requirement", "verify_note")}
            c.execute(
                """
                INSERT INTO complaint_categories
                (ordinal, code, name, display_name, display_name_ml, group_code, group_label, tier,
                 consumer_number_required, routing_mode, supports_direct_registration, supports_public_report,
                 supports_guidance, handler_type, nature, customer_needs, documents_text, mapping_raw_json, is_active)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 1, ?, ?, ?, ?, ?, 1)
                ON CONFLICT(name) DO UPDATE SET
                    ordinal=excluded.ordinal,
                    code=excluded.code,
                    display_name=excluded.display_name,
                    display_name_ml=excluded.display_name_ml,
                    group_code=excluded.group_code,
                    group_label=excluded.group_label,
                    tier=excluded.tier,
                    consumer_number_required=excluded.consumer_number_required,
                    routing_mode=excluded.routing_mode,
                    supports_direct_registration=excluded.supports_direct_registration,
                    supports_public_report=excluded.supports_public_report,
                    handler_type=excluded.handler_type,
                    nature=excluded.nature,
                    customer_needs=excluded.customer_needs,
                    documents_text=excluded.documents_text,
                    mapping_raw_json=excluded.mapping_raw_json,
                    is_active=1
                """,
                (
                    cat["ordinal"], cat["code"], cat["name"], cat["display_name"], cat["display_name_ml"],
                    cat["group_code"], cat["group_label"], cat["tier"], cat["consumer_number_required"],
                    cat["routing_mode"], cat["supports_direct_registration"], cat["supports_public_report"],
                    cat["handler_type"], cat["nature"], cat["customer_needs"], cat["documents_text"],
                    json.dumps(mapping_raw, ensure_ascii=False),
                ),
            )

        cat_ids = {r["name"]: r["id"] for r in c.execute("SELECT id, name FROM complaint_categories").fetchall()}
        cat_meta = {c["name"]: c for c in cfg["categories"]}

        for sub in cfg["subcategories"]:
            cid = cat_ids[sub["category_name"]]
            cat = cat_meta[sub["category_name"]]
            cat_consumer_req = 1 if sub["consumer_number_required"] else 0
            c.execute(
                """
                INSERT INTO complaint_subcategories
                (ordinal, category_id, name_en, display_name_en, name_ml, is_placeholder, tier,
                 in_scope_registration, consumer_number_required, rule_note, routing_key,
                 priority_rank, priority_label, priority_is_proposed, documents_note)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 1, ?)
                ON CONFLICT(category_id, name_en) DO UPDATE SET
                    ordinal=excluded.ordinal,
                    display_name_en=excluded.display_name_en,
                    name_ml=excluded.name_ml,
                    is_placeholder=excluded.is_placeholder,
                    tier=excluded.tier,
                    in_scope_registration=excluded.in_scope_registration,
                    consumer_number_required=excluded.consumer_number_required,
                    rule_note=excluded.rule_note,
                    routing_key=excluded.routing_key,
                    priority_rank=excluded.priority_rank,
                    priority_label=excluded.priority_label,
                    documents_note=excluded.documents_note
                """,
                (
                    sub["ordinal"], cid, sub["name_en"], sub["display_name_en"], sub["name_ml"],
                    sub["is_placeholder"], sub["tier"], sub["in_scope_registration"], cat_consumer_req,
                    sub["rule_note"], sub["routing_key"], sub["priority_rank"], sub["priority_label"],
                    sub["documents_note"],
                ),
            )
            sid = c.execute(
                "SELECT id FROM complaint_subcategories WHERE category_id=? AND name_en=?",
                (cid, sub["name_en"]),
            ).fetchone()["id"]

            sub_handler = sub["sub_handler"]
            direct_ok = 1 if sub_handler == "direct" else 0
            public_ok = 1 if sub_handler == "public_report" else 0
            guidance_only = 1 if sub_handler not in ("direct", "public_report", "emergency") else 0

            # Guidance-only placeholder categories (Data Correction, Accident/Emergency etc.) still get clear handling rules.
            source_ref = f"Voice2KSEB_Complaint_Mapping.xlsx Sheet 1 & 2 (WSS form rules retrieved {MAPPING_SOURCE_DATE})"

            # Remove any previous rules for this category/sub so reseeding stays clean & deterministic
            c.execute(
                "DELETE FROM complaint_workflow_rules WHERE category_id=? AND (subcategory_id=? OR subcategory_id IS NULL)",
                (cid, sid),
            )
            c.execute(
                """
                INSERT INTO complaint_workflow_rules
                (category_id, subcategory_id, rule_key, handler_type, consumer_number_required,
                 verification_required, confirmation_required, direct_registration_allowed, allow_public_report,
                 guidance_only, priority_rank, priority_label, required_slots_json, optional_slots_json,
                 doc_guidance_json, source_reference, is_active)
                VALUES (?, ?, ?, ?, ?, ?, 1, ?, ?, ?, ?, ?, ?, ?, ?, ?, 1)
                """,
                (
                    cid, sid, sub["rule_key"], sub_handler, sub["consumer_number_required"],
                    sub["verification_required"], direct_ok, public_ok, guidance_only,
                    sub["priority_rank"], sub["priority_label"],
                    json.dumps(sub["required_slots"], ensure_ascii=False),
                    json.dumps(sub["optional_slots"], ensure_ascii=False),
                    json.dumps(sub["doc_guidance"], ensure_ascii=False),
                    source_ref,
                ),
            )

    return {
        "categories": conn.execute("SELECT COUNT(*) FROM complaint_categories WHERE is_active=1").fetchone()[0],
        "subcategories": conn.execute("SELECT COUNT(*) FROM complaint_subcategories").fetchone()[0],
        "rules": conn.execute("SELECT COUNT(*) FROM complaint_workflow_rules WHERE is_active=1").fetchone()[0],
    }


def seed_procedures(conn: sqlite3.Connection) -> int:
    with transaction(conn) as c:
        refs = build_procedure_references(conn)
        for r in refs:
            c.execute(
                """
                INSERT INTO official_procedure_references
                (category_id, subcategory_id, service_key, service_name, service_name_ml, description_ml,
                 eligibility_text, application_requirements_text, documents_json, online_available,
                 portal_url, office_contact_info, steps_json, fee_text, fee_is_verified,
                 processing_time_text, processing_time_verified, source_url, source_label,
                 last_verified_date, verify_notes)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(service_key) DO UPDATE SET
                    category_id=excluded.category_id,
                    subcategory_id=excluded.subcategory_id,
                    service_name=excluded.service_name,
                    service_name_ml=excluded.service_name_ml,
                    description_ml=excluded.description_ml,
                    eligibility_text=excluded.eligibility_text,
                    application_requirements_text=excluded.application_requirements_text,
                    documents_json=excluded.documents_json,
                    online_available=excluded.online_available,
                    portal_url=excluded.portal_url,
                    office_contact_info=excluded.office_contact_info,
                    steps_json=excluded.steps_json,
                    fee_text=excluded.fee_text,
                    fee_is_verified=excluded.fee_is_verified,
                    processing_time_text=excluded.processing_time_text,
                    processing_time_verified=excluded.processing_time_verified,
                    source_url=excluded.source_url,
                    source_label=excluded.source_label,
                    last_verified_date=excluded.last_verified_date,
                    verify_notes=excluded.verify_notes,
                    updated_at=strftime('%Y-%m-%dT%H:%M:%fZ', 'now')
                """,
                (
                    r.get("category_id"), r.get("subcategory_id"), r["service_key"], r["service_name"],
                    r["service_name_ml"], r["description_ml"], r["eligibility_text"],
                    r["application_requirements_text"], json.dumps(r["documents"], ensure_ascii=False),
                    r.get("online_available"), r["portal_url"], r["office_contact_info"],
                    json.dumps(r["steps"], ensure_ascii=False), r.get("fee_text", ""),
                    r.get("fee_is_verified", 0), r.get("processing_time_text", ""),
                    r.get("processing_time_verified", 0), r["source_url"], r.get("source_label", ""),
                    r["last_verified_date"], r.get("verify_notes", ""),
                ),
            )
    return conn.execute("SELECT COUNT(*) FROM official_procedure_references").fetchone()[0]


def verify_15_tables(conn: sqlite3.Connection) -> list[str]:
    existing = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()}
    return [t for t in REQUIRED_TABLES if t not in existing]


def bootstrap_database(db_path: str | Path, *, with_auth: bool = True) -> dict:
    init_db(db_path)
    conn = connect(db_path)
    try:
        counts = seed_offices_and_consumers(conn)
        counts.update(seed_taxonomy_and_rules(conn))
        counts["procedures"] = seed_procedures(conn)
        if with_auth:
            from .auth import ensure_demo_users
            counts["users"] = ensure_demo_users(conn)
        counts["missing_required_tables"] = verify_15_tables(conn)
        return counts
    finally:
        conn.close()
