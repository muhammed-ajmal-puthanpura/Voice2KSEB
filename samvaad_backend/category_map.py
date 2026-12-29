"""Single canonical complaint-category taxonomy for the Samvaad backend.

Every complaint is stored under exactly ONE category from STANDARD_CATEGORIES:
the final 19 category types in CATEGORY_GROUPS — registered on the call
(tickets), registered as a report with no WSS ticket number (THEFT RELATED),
emergency hand-off (safety first, then a complaint), guidance only (procedure,
documents, where to apply), and inform-&-redirect (no ticket; the agent never
registers these). Category names are used as-is when the agent sends one of
them. The voice
agent sends free-form category names ("Meter Complaint", "NO POWER",
"Street light not working", ...), which previously created near-duplicate
categories in the database and cluttered the dashboard filter. Instead,
map_complaint_category() translates the received category/subcategory (and,
when those are unrecognised, the complaint details text) to the one correct
standard category; the agent's original wording is preserved separately as
the complaint's subcategory.

Used by:
- db.insert_complaint (canonical category stored at registration)
- db.canonicalize_existing_complaint_categories (one-time startup migration)
- duplicate_db.category_group (canonical + legacy variants group together)
- officer_db dashboard category filter list + LIKE patterns
"""

from __future__ import annotations

import re
from typing import Any

from .db_backend import clean_str

# The one standard category list (mapping workbook order; the workbook spelling
# "FREQUENT INTERRRUPTION" is corrected here, both spellings map to it).
CATEGORY_GROUPS: list[tuple[str, list[str]]] = [
    (
        "Registered on the call (tickets)",
        [
            "NO POWER RELATED",
            "LINE RELATED",
            "POLE RELATED",
            "TRANSFORMER RELATED",
            "SERVICE WIRE RELATED",
            "VOLTAGE RELATED",
            "FREQUENT INTERRUPTION",
            "METER RELATED",
            "STREETLIGHT RELATED",
            "BILLING RELATED",
        ],
    ),
    (
        "Registered as a report (no WSS ticket number)",
        ["THEFT RELATED"],
    ),
    (
        "Emergency hand-off (safety first, then a complaint)",
        [
            "ACCIDENT/EMERGENCY RELATED",
            "HAZARD/ACCIDENT RELATED",
        ],
    ),
    (
        "Guidance only (procedure, documents, where to apply)",
        [
            "NEW CONNECTION AT DOORSTEPS",
            "SERVICE AT DOORSTEPS",
        ],
    ),
    (
        "Inform and redirect, no ticket (the agent never registers these)",
        [
            "DATA CORRECTION",
            "SOLAR RELATED",
            "GRIEVANCE ON SERVICE REQUEST",
            "MISCONDUCT BY EMPLOYEES",
        ],
    ),
]

STANDARD_CATEGORIES: list[str] = [c for _label, cats in CATEGORY_GROUPS for c in cats]

# Disposition views over the same groups:
REGISTERED_ON_CALL_CATEGORIES: list[str] = list(CATEGORY_GROUPS[0][1])
REPORT_CATEGORIES: list[str] = list(CATEGORY_GROUPS[1][1])
EMERGENCY_CATEGORIES: list[str] = list(CATEGORY_GROUPS[2][1])
GUIDANCE_CATEGORIES: list[str] = list(CATEGORY_GROUPS[3][1])
INFORM_REDIRECT_CATEGORIES: list[str] = list(CATEGORY_GROUPS[4][1])

# Workbook subcategory (name_en) -> its official parent category.
SUBCATEGORY_TO_CATEGORY: dict[str, str] = {
    "NO POWER": "NO POWER RELATED",
    "NO POWER SINGLE PHASE": "NO POWER RELATED",
    "NO POWER TWO PHASE": "NO POWER RELATED",
    "LINE LOW LYING": "LINE RELATED",
    "SPARK ON LINE": "LINE RELATED",
    "TREE FELL ON LINE": "LINE RELATED",
    "LINE BUNCHED/SHORT CIRCUITED": "LINE RELATED",
    "SINGLE STRANDED CONDUCTOR/LINE ABOUT TO SNAP/BREAK": "LINE RELATED",
    "TREE BRANCHES TOUCHING /CREEPERS LINE": "LINE RELATED",
    "LINE DRAWN WITHOUT PRIOR CONSENT": "LINE RELATED",
    "POLE BROKEN": "POLE RELATED",
    "POLE LEANING /SLANTED": "POLE RELATED",
    "SPARK ON POLE": "POLE RELATED",
    "POLE RUSTED": "POLE RELATED",
    "SECTION FUSE CARRIER MISSING": "POLE RELATED",
    "POLE ERECTED WITHOUT PRIOR CONSENT": "POLE RELATED",
    "SMOKE/FLAME FROM TRANSFORMER": "TRANSFORMER RELATED",
    "SPARKING AT TERMINALS/FUSE": "TRANSFORMER RELATED",
    "NO FUSE CARRIER/OPEN FUSE UNIT": "TRANSFORMER RELATED",
    "TRANSFORMER OIL LEAKAGE": "TRANSFORMER RELATED",
    "NO FENCING/SAFETY ISSUES": "TRANSFORMER RELATED",
    "TOUCHING/CREEPERS AT TRANSFORMER YARD": "TRANSFORMER RELATED",
    "SERVICE WIRE DAMAGED/BROKEN": "SERVICE WIRE RELATED",
    "SERVICE WIRE LOOSE": "SERVICE WIRE RELATED",
    "SERVICE WIRE LOW LYING": "SERVICE WIRE RELATED",
    "GUY WIRE DAMAGED": "SERVICE WIRE RELATED",
    "S/W DRAWN  WITHOUT PRIOR CONSENT": "SERVICE WIRE RELATED",
    "LOW VOLTAGE": "VOLTAGE RELATED",
    "HIGH VOLTAGE": "VOLTAGE RELATED",
    "VOLTAGE FLUCTUATION": "VOLTAGE RELATED",
    "FREQUENT SUPPLY INTERRUPTION": "FREQUENT INTERRUPTION",
    "FREQUENT LOW VOLTAGE": "FREQUENT INTERRUPTION",
    "METER BURNT": "METER RELATED",
    "METER TERMINAL LOOSE": "METER RELATED",
    "FAULTY METER": "METER RELATED",
    "METER DISPLAY DAMAGED": "METER RELATED",
    "OVER READING": "METER RELATED",
    "STREET LIGHT NOT WORKING": "STREETLIGHT RELATED",
    "STREET LIGHT LOOSE CONTACT /FLICKERING": "STREETLIGHT RELATED",
    "STREET LIGHT NOT SWITCHED OFF": "STREETLIGHT RELATED",
    "STREET LIGHT POSITION CHANGE": "STREETLIGHT RELATED",
    "EXCESS BILL": "BILLING RELATED",
    "DELAY IN METER READING": "BILLING RELATED",
    "DOORLOCK BILL ISSUES": "BILLING RELATED",
    "BILL DATE /METER READING DATE ISSUE": "BILLING RELATED",
    "SECURITY DEPOSIT REFUND": "BILLING RELATED",
    "ACD ISSUES": "BILLING RELATED",
    "SOLAR BILLING ISSUE": "BILLING RELATED",
    "INSPECTION/INTERIM BILL ISSUES": "BILLING RELATED",
    "OWNERSHIP CHANGE": "SERVICE AT DOORSTEPS",
    "CONNECTED LOAD CHANGE": "SERVICE AT DOORSTEPS",
    "TARIFF CHANGE": "SERVICE AT DOORSTEPS",
    "PHASE CONVERSION": "SERVICE AT DOORSTEPS",
    "METER SHIFTING": "SERVICE AT DOORSTEPS",
    "S/W REALIGNMENT/LT POLE SHIFTING": "SERVICE AT DOORSTEPS",
    "LT POLE/LINE SHIFTING - NON CONSUMER": "SERVICE AT DOORSTEPS",
    "HT POLE SHIFTING - CONSUMER": "SERVICE AT DOORSTEPS",
    "HT POLE SHIFTING - NON CONSUMER": "SERVICE AT DOORSTEPS",
    "REQUEST RECONNECTION": "SERVICE AT DOORSTEPS",
    "TEMPORARY DISCONNECTION": "SERVICE AT DOORSTEPS",
    "TEMPORARY EXTENSION": "SERVICE AT DOORSTEPS",
    "INTERIM BILL": "SERVICE AT DOORSTEPS",
    "DISMANTLING": "SERVICE AT DOORSTEPS",
    "NEW CONNECTION": "NEW CONNECTION AT DOORSTEPS",
    "DELAY IN ISSUING FEASIBILITY": "SOLAR RELATED",
    "DELAY IN EFFECTING NET METER": "SOLAR RELATED",
    "REGISTRATION FEE REFUND": "SOLAR RELATED",
    "INCENTIVE NOT RECEIVED": "SOLAR RELATED",
    "DELAY IN NEW CONNECTION": "GRIEVANCE ON SERVICE REQUEST",
    "DELAY IN REQUEST FOR RECONNECTION": "GRIEVANCE ON SERVICE REQUEST",
    "DELAY IN REQUEST FOR DISCONNECTION": "GRIEVANCE ON SERVICE REQUEST",
    "DELAY IN REQUEST FOR DISMANTLING": "GRIEVANCE ON SERVICE REQUEST",
    "DELAY IN METER SHIFTING": "GRIEVANCE ON SERVICE REQUEST",
    "DELAY IN POWER FEASIBILITY": "GRIEVANCE ON SERVICE REQUEST",
    "DELAY IN TARIFF CHANGE": "GRIEVANCE ON SERVICE REQUEST",
    "DELAY IN OWNERSHIP CHANGE": "GRIEVANCE ON SERVICE REQUEST",
    "DELAY IN CONNECTED LOAD CHANGE": "GRIEVANCE ON SERVICE REQUEST",
    "DELAY IN PHASE CHANGE": "GRIEVANCE ON SERVICE REQUEST",
    "DELAY IN POLE SHIFTING": "GRIEVANCE ON SERVICE REQUEST",
    "DELAY IN TEMPORARY EXTENSION": "GRIEVANCE ON SERVICE REQUEST",
    "REQUESTED FOR PHYSICAL DOCUMENTS": "GRIEVANCE ON SERVICE REQUEST",
    "THEFT FROM LINE": "THEFT RELATED",
    "THEFT FROM METER": "THEFT RELATED",
    "TARIFF MISUSE": "THEFT RELATED",
    "UNAUTHORISED CONNECTED LOAD": "THEFT RELATED",
    "MISCONDUCT - AE AND BELOW": "MISCONDUCT BY EMPLOYEES",
    "MISCONDUCT - AEE AND ABOVE": "MISCONDUCT BY EMPLOYEES",
}

_STANDARD_UPPER: dict[str, str] = {c.upper(): c for c in STANDARD_CATEGORIES}
_STANDARD_UPPER["FREQUENT INTERRRUPTION"] = "FREQUENT INTERRUPTION"

# Keyword rules (checked in order) for free-form agent wording that is not an
# exact standard/subcategory name. Order matters: specific infrastructure
# (street light, meter, transformer, pole...) wins over generic supply words.
_KEYWORD_RULES: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("STREETLIGHT RELATED", ("streetlight", "street light", "street lamp", "തെരുവ് വിളക്ക്", "തെരുവുവിളക്ക്")),
    ("ACCIDENT/EMERGENCY RELATED", ("accident", "emergency", "electrocut", "electric shock", "shock after touching", "someone injured", "person injured", "died", "death")),
    ("HAZARD/ACCIDENT RELATED", ("hazard", "അപകട സാധ്യത")),
    ("THEFT RELATED", ("theft", "stolen", "stealing", "illegal tapping", "tariff misuse", "unauthorised load", "unauthorized load", "മോഷണം")),
    ("MISCONDUCT BY EMPLOYEES", ("misconduct", "misbehaviour", "misbehavior")),
    ("SOLAR RELATED", ("solar",)),
    ("NEW CONNECTION AT DOORSTEPS", ("new connection", "new service connection")),
    ("SERVICE AT DOORSTEPS", ("doorstep", "ownership change", "load change", "tariff change", "phase conversion", "reconnection request", "meter shifting", "pole shifting", "temporary disconnection", "temporary extension", "dismantling")),
    ("DATA CORRECTION", ("data correction", "name correction", "address correction", "mobile correction", "number correction", "correction in name", "correction in address")),
    ("GRIEVANCE ON SERVICE REQUEST", ("grievance", "service request", "pending request")),
    ("METER RELATED", ("meter", "മീറ്റർ", "മീട്ടർ")),
    ("TRANSFORMER RELATED", ("transformer", "ട്രാൻസ്ഫോമർ", "ട്രാന്സ്ഫോമർ")),
    ("SERVICE WIRE RELATED", ("service wire", "service cable", "guy wire", "s/w", "സർവീസ് വയർ")),
    ("POLE RELATED", ("pole", "fuse carrier missing", "section fuse", "പോൾ")),
    ("TRANSFORMER RELATED", ("fuse unit", "open fuse", "oil leakage")),
    ("BILLING RELATED", ("billing", "bill", "tariff", "ബിൽ", "ബില്ല്")),
    ("FREQUENT INTERRUPTION", ("frequent", "repeated power cut", "power tripping", "പതിവായി കറന്റ്")),
    ("VOLTAGE RELATED", ("voltage", "fluctuation", "വോൾട്ടേജ്", "വോൾട്ടേജ് കുറവ്")),
    ("LINE RELATED", ("line", "conductor", "hanging wire", "wire hanging", "low lying", "ലൈൻ", "വയർ")),
    ("NO POWER RELATED", ("no power", "power off", "power cut", "outage", "no current", "no supply", "supply off", "blackout", "കറന്റ് ഇല്ല", "കറന്റില്ല", "വൈദ്യുതി ഇല്ല", "പവർ ഇല്ല", "വൈദ്യുതി തടസ്സം")),
)


def _norm_key(text: Any) -> str:
    return re.sub(r"\s+", " ", clean_str(text).upper()).strip()


def _keyword_match(text: Any) -> str:
    """Canonical category matched by keyword rules on text ('' when none)."""
    t = clean_str(text).lower()
    if not t:
        return ""
    for canonical, keywords in _KEYWORD_RULES:
        if any(k in t for k in keywords):
            return canonical
    return ""


def map_complaint_category(category: Any = "", subcategory: Any = "", description: Any = "") -> str:
    """Map received category/subcategory/details to exactly ONE standard category.

    Priority: exact standard name -> exact workbook subcategory -> keyword
    match on category+subcategory -> keyword match on the details text.
    When nothing is recognised, the cleaned original category is returned
    unchanged (never force a wrong category); '' when nothing was received.
    """
    cat_clean = clean_str(category)
    # 1) Exact standard / workbook subcategory names (category first, then subcategory):
    for value in (category, subcategory):
        key = _norm_key(value)
        if key in _STANDARD_UPPER:
            return _STANDARD_UPPER[key]
        if key in SUBCATEGORY_TO_CATEGORY:
            return SUBCATEGORY_TO_CATEGORY[key]
    # 2) Keyword rules on the received category wording:
    matched = _keyword_match(f"{clean_str(category)} {clean_str(subcategory)}")
    if matched:
        return matched
    # 3) Fall back to the complaint details text:
    matched = _keyword_match(description)
    if matched:
        return matched
    return cat_clean


# Official category -> keywords matching the subcategory-style values stored
# under it (used by the dashboard category filter's LIKE patterns).
_OFFICIAL_CATEGORY_KEYWORDS: dict[str, tuple[str, ...]] = {
    "NO POWER RELATED": ("NO POWER",),
    "LINE RELATED": ("LINE",),
    "POLE RELATED": ("POLE",),
    "TRANSFORMER RELATED": ("TRANSFORMER",),
    "SERVICE WIRE RELATED": ("SERVICE WIRE",),
    "VOLTAGE RELATED": ("VOLTAGE",),
    "FREQUENT INTERRUPTION": ("FREQUENT",),
    "FREQUENT INTERRRUPTION": ("FREQUENT",),
    "METER RELATED": ("METER",),
    "STREETLIGHT RELATED": ("STREET%LIGHT",),
    "BILLING RELATED": ("BILL",),
    "THEFT RELATED": ("THEFT",),
    "ACCIDENT/EMERGENCY RELATED": ("ACCIDENT", "EMERGENCY"),
    "HAZARD/ACCIDENT RELATED": ("HAZARD", "ACCIDENT"),
    "NEW CONNECTION AT DOORSTEPS": ("NEW CONNECTION",),
    "SERVICE AT DOORSTEPS": ("DOORSTEP",),
    "DATA CORRECTION": ("DATA CORRECTION",),
    "SOLAR RELATED": ("SOLAR",),
    "GRIEVANCE ON SERVICE REQUEST": ("GRIEVANCE",),
    "MISCONDUCT BY EMPLOYEES": ("MISCONDUCT",),
}


def category_like_patterns(category: Any) -> list[str]:
    """LIKE patterns for a category filter value: the value itself (matches
    stored category/subcategory names) plus, for official categories, the
    keywords of the subcategory-style values stored under them."""
    cat = clean_str(category)
    patterns = [f"%{cat}%"]
    for kw in _OFFICIAL_CATEGORY_KEYWORDS.get(cat.upper(), ()):
        pat = f"%{kw}%"
        if pat not in patterns:
            patterns.append(pat)
    return patterns
