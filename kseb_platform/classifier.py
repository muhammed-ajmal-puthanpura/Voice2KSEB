"""Malayalam / English / Manglish classifier for the 19 official WSS categories.

Rules:
- Uses ONLY the 19 official categories and their official subcategories loaded from DB
  (which come verbatim from Voice2KSEB_Complaint_Mapping.xlsx).
- Never invents category names or renames 'FREQUENT INTERRRUPTION' in official_name.
- Handles official subcategory strings directly (e.g., LINE DRAWN WITHOUT PRIOR CONSENT
  goes to the excluded subcategory, NOT to SPARK ON LINE or direct complaint registration).
- Emergency intent can be detected at ANY point in the conversation (function detect_emergency).
"""

from __future__ import annotations

import re
import sqlite3
from typing import Any

from .workflow_slots import extract_slot_answer

# Category-level signal phrases (substring match in lowercase text, weight).
# Mix of Malayalam script, colloquial Malayalam, Manglish romanisation and English.
CATEGORY_SIGNALS: dict[int, list[tuple[str, int]]] = {
    1: [  # NO POWER RELATED
        ("പവർ ഇല്ല", 18), ("കറന്റ് ഇല്ല", 20), ("വൈദ്യുതി ഇല്ല", 20), ("ലൈറ്റ് ഇല്ല", 16),
        ("കറന്റ് പോയി", 14), ("വൈദ്യുതി പോയി", 14), ("പവർ പോയി", 16), ("കറണ്ട് ഇല്ല", 20),
        ("കറന്റില്ല", 20), ("പവർ ഇല്ലാത്ത", 18), ("ഫ്യൂസ് ഓഫ്", 14), ("ഫ്യൂസ് ഓഫായി", 14),
        ("കറന്റ് ഓഫ്", 14), ("ഒരു ഫേസ് മാത്രം പോയി", 24), ("രണ്ട് ഫേസ് പോയി", 24),
        ("സിംഗിൾ ഫേസ് പോയി", 22), ("ടൂ ഫേസ് പോയി", 22),
        ("no power", 20), ("power is off", 18), ("electricity is off", 18), ("power cut", 10),
        ("power illa", 18), ("current illa", 20), ("karantu illa", 18), ("current poyi", 16),
        ("current pokunnu", 12), ("power cut ayi", 14), ("fuse off", 12), ("no electricity", 20),
        ("ഓഫാക്കിയ കറന്റ്", 8), ("വീട്ടിൽ വിളക്ക് കത്തുന്നില്ല", 10),
        ("ലൈറ്റ് പോയി", 18), ("ലൈറ്റ് പോയിരിക്കുന്നു", 16), ("ലൈറ്റില്ല", 16),
        ("ലൈറ്റ് പോയി", 18), ("ലൈറ്റ് പോയിരിക്കുന്നു", 16), ("ലൈറ്റില്ല", 16),
    ],
    2: [  # LINE RELATED
        ("ലൈൻ ലോ", 22), ("വയർ തൂങ്ങി", 20), ("ലൈൻ താഴെ", 22), ("ലൈൻ താഴേക്ക്", 24),
        ("തൂങ്ങിയിരിക്കുന്ന കമ്പി", 18), ("തൂങ്ങിയിരിക്കുന്ന വയർ", 18), ("താഴേക്ക് തൂങ്ങി", 16),
        ("ലൈനിൽ സ്പാർക്ക്", 26), ("വയറിൽ സ്പാർക്ക്", 22), ("ലൈനിൽ ഫയർ", 22),
        ("മരം വീണു", 16), ("മരം വീണിട്ടുണ്ട്", 18), ("മരം പൊക്കിച്ചു", 16),
        ("വയർ കൂട്ടി", 20), ("വയറുകൾ തൊടുന്നു", 18), ("ഷോർട്ട് സർക്യൂട്ട്", 20), ("ഷോർട്ട് സർക്യൂട്ടു", 20),
        ("വയർ ഒടിയാനായി", 26), ("വയർ പൊട്ടാനായി", 26), ("സ്ട്രാൻഡ്", 22), ("ഒറ്റ കമ്പി", 16), ("സിംഗിൾ സ്ട്രാൻഡ്", 26),
        ("വയറിന് സ്പാർക്ക്", 22), ("ഫയർ സ്പാർക്ക്", 14),
        ("കൊമ്പുകൾ ലൈനിൽ", 24), ("കമ്പള്ളി", 18), ("കമ്പള്ളികൾ", 20), ("വള്ളിച്ചെടി", 14),
        ("വയർ മരത്തിന്റെ", 14), ("മരത്തിന്റെ കൊമ്പ്", 20), ("മരത്തിന്റെ ചില്ല", 20),
        ("line low lying", 26), ("low lying", 20), ("spark on line", 26), ("line sparking", 22),
        ("spark on the line", 22), ("tree fell on line", 28), ("tree on line", 20),
        ("line short circuit", 24), ("bunched", 20), ("conductor", 16), ("about to snap", 26),
        ("branches touching", 26), ("branch touching line", 24), ("creepers line", 24),
        ("line drawn without prior consent", 60), ("consent without line", 26),
        ("അനുമതി ഇല്ലാതെ ലൈൻ", 24), ("സമ്മതം കൂടാതെ ലൈൻ", 26), ("സമ്മതം കൂടാതെ വയർ", 20),
        ("overhead wire", 16),  ("ലൈൻ അപകട", 18), ("ലൈൻ പ്രശ്നം", 14), ("തൂങ്ങിയിരിക്കുന്ന ലൈൻ", 24),
        ("മെയിൻ ലൈൻ", 10),
        ("വയർ റോഡിൽ", 24), ("ലൈൻ റോഡിൽ", 24), ("വയർ തറയിൽ", 24), ("ലൈൻ തറയിൽ", 24),
        ("വയർ നിലത്ത്", 24), ("ലൈൻ നിലത്ത്", 24), ("ലൈൻ തറയിലേക്ക്", 26), ("വയർ തറയിലേക്ക്", 26),
        ("വയർ താഴെ", 20), ("കമ്പി തറയിൽ", 22), ("തെരുവിൽ വയർ", 18),
        ("roadil wire", 18), ("wire low", 18), ("koothiyittu", 16), ("wire thazhe", 22), ("line thazhe", 22),
    ],
    3: [  # POLE RELATED
        ("പോൾ ഒടിഞ്ഞു", 32), ("പോൾ ഒടിഞ്ഞിട്ടുണ്ട്", 34), ("പോൾ പൊട്ടി", 30), ("പോൾ അറ്റക്ക്", 26),
        ("പോൾ ചരിഞ്ഞു", 30), ("ചരിഞ്ഞ പോൾ", 30), ("പോൾ ചരിഞ്ഞു കിടക്കുന്നു", 34), ("പോൾ താഴേക്ക് ചരിഞ്ഞു", 26),
        ("പോളിൽ സ്പാർക്ക്", 32), ("പോളിൽ സ്പാർക്കു", 30), ("സ്പാർക്ക് പോൾ", 22),
        ("പോൾ ഇരുമ്പിൽ", 28), ("പോൾ റസ്റ്റ്", 28), ("പോൾ ഇരുമ്പു", 26), ("പോൾ ദുർബലം", 24), ("ദുർബലമായ പോൾ", 26),
        ("ഫ്യൂസ് കാരിയർ", 22), ("പോളിലെ ഫ്യൂസ്", 26),
        ("സമ്മതം കൂടാതെ പോൾ", 30), ("പോൾ സ്ഥാപിച്ചു", 12),
        ("pole broken", 30), ("broken pole", 30), ("pole leaning", 30), ("leaning pole", 30), ("slanted pole", 30),
        ("spark on pole", 32), ("sparking at pole", 32), ("rusted pole", 30), ("pole rusted", 30),
        ("section fuse carrier", 30), ("fuse carrier missing", 26),
        ("pole erected without prior consent", 65), ("pole erected without", 45),
        ("പോൾ പ്രശ്നം", 18), ("പോൾ അപകടം", 18), ("ഇലക്ട്രിക്കൽ പോൾ", 14), ("വൈദ്യുതി പോൾ", 14),
    ],
    4: [  # TRANSFORMER RELATED
        ("ട്രാൻസ്ഫോർമർ", 28), ("ട്രാൻസ് ഫോർമർ", 28), ("transformer", 28), ("ട്രാൻസ്ഫോമർ", 26),
        ("ട്രാൻസ്ഫോർമറിൽ", 32), ("ട്രാൻസ്ഫോർമറിന്റെ", 30),
        ("ട്രാൻസ്ഫോർമറിൽ പുക", 36), ("ട്രാൻസ്ഫോർമറിൽ തീ", 36), ("ട്രാൻസ്ഫോർമറിൽ ഫയർ", 34),
    ],
    5: [  # SERVICE WIRE RELATED
        ("സർവീസ് വയർ", 34), ("സർവിസ് വയർ", 34), ("സർവീസ് വയറ്", 32), ("സർവീസ് ലൈൻ", 24),
        ("service wire", 34), ("സർവീസ് കമ്പി", 28), ("സർവീസ് വയർ ഡാമേജ്", 36),
        ("വീട്ടിലേക്കുള്ള വയർ", 20), ("വീട്ടിലേക്കുള്ള കമ്പി", 20), ("വീട്ടിലെത്തുന്ന വയർ", 22),
        ("ഗയ് വയർ", 26), ("ഗൈ വയർ", 26), ("stay wire", 26), ("guy wire", 26),
        ("s/w drawn", 60), ("സമ്മതം കൂടാതെ സർവീസ്", 38),
    ],
    6: [  # VOLTAGE RELATED
        ("വോൾട്ടേജ്", 26), ("വോൾട്ടേജ്", 26), ("voltage", 26), ("വോൾട്ട്", 20), ("പ്രഷർ കുറവ്", 16),
        ("വോൾട്ടേജ് കുറവ്", 32), ("വോൾട്ടേജ് കുറഞ്ഞു", 32), ("ലോ വോൾട്ടേജ്", 32), ("low voltage", 32),
        ("വോൾട്ടേജ് കൂടുതൽ", 32), ("വോൾട്ടേജ് കൂടി", 32), ("ഹൈ വോൾട്ടേജ്", 32), ("high voltage", 32),
        ("വോൾട്ടേജ് ഫ്ലക്ചുവേഷൻ", 34), ("വോൾട്ടേജ് ഫ്ലക്ചുവേഷന്", 32), ("വോൾട്ടേജ് ഏറ്റക്കുറച്ചില്", 30),
        ("വോൾട്ടേജ് ഏറ്റക്കുറച്ചിൽ", 30), ("വോൾട്ടേജ് മാറി", 20), ("വോൾട്ടേജ് മാറിമാറി", 28), ("fluctuation", 30),
        ("വോൾട്ടേജ് ഫ്ലക്ചുവേഷൻ ആവുന്നു", 34), ("ഫ്ലക്ചുവേഷൻ", 26), ("വോൾട്ടേജ് ചാഞ്ചാടുന്നു", 30),
    ],
    7: [  # FREQUENT INTERRRUPTION (official WSS spelling in DB)
        ("പതിവായി കറന്റ്", 32), ("പതിവായി പവർ", 32), ("പതിവായി വൈദ്യുതി", 32), ("പതിവായി പവർ കടക്കുന്നു", 36),
        ("വീണ്ടും വീണ്ടും കറന്റ്", 28), ("അടിക്കടി കറന്റ്", 28), ("ഇടയ്ക്കിടെ കറന്റ്", 30),
        ("ആവട്ടെക്കിടെ", 22), ("പവർ കടക്കുന്നു", 28), ("കറന്റ് പല തവണ", 30), ("പവർ പല തവണ", 30),
        ("പവർ ട്രിപ്", 20), ("ട്രിപ്പ് ആകുന്നു", 20), ("ട്രിപ് ആകുന്നു", 20),
        ("frequent interruption", 34), ("frequent power", 32), ("frequent supply", 32),
        ("frequent current", 24), ("current cut aavunnu", 24), ("current frequent", 20),
        ("power goes frequently", 32), ("frequently power", 30), ("frequent low voltage", 36),
        ("പതിവായി ലോ വോൾട്ടേജ്", 34), ("പതിവായി വോൾട്ടേജ് കുറയുന്നു", 34), ("പതിവായി വോൾട്ടേജ് കുറവ്", 32),
    ],
    8: [  # METER RELATED
        ("മീറ്റർ", 26), ("മീറ്ററ്", 26), ("meter", 26),
        ("മീറ്റർ കത്തി", 36), ("മീറ്റർ ബർന്ന്", 34), ("മീറ്റർ കത്തിപ്പോയി", 38), ("മീറ്ററിൽ പുക", 34),
        ("മീറ്റർ ടെർമിനൽ", 36), ("മീറ്റർ കേടായി", 34), ("മീറ്റർ ഫോൾട്ടി", 36), ("faulty meter", 36),
        ("മീറ്റർ ഡിസ്പ്ലേ", 36), ("മീറ്റർ ഓവർ റീഡിങ്ങ്", 38), ("മീറ്റർ ഓവർ റീഡിംഗ്", 38),
        ("over reading meter", 38), ("burnt meter", 38), ("meter burnt", 38), ("meter display", 36),
        ("display damaged", 20), ("meter terminal", 36),
    ],
    9: [  # STREETLIGHT RELATED
        ("തെരുവ് വിളക്ക്", 32), ("തെരുവ് വിളക്കു", 32), ("സ്ട്രീറ്റ് ലൈറ്റ്", 32), ("സ്ട്രീട്ട് ലൈറ്റ്", 32),
        ("street light", 32), ("streetlight", 32), ("സ്ട്രീറ്റ്‌ലൈറ്റ്", 32), ("തെരുവുദീപം", 28),
        ("പുറത്തുള്ള വിളക്ക് പ്രവർത്തിക്കുന്നില്ല", 24), ("സ്ട്രീറ്റ് ലൈറ്റ് പകൽ", 34),
        ("street light position change", 65), ("വിളക്കിന്റെ സ്ഥാനം മാറ്റ", 36), ("വിളക്ക് സ്ഥാനം മാറ്റ", 32),
    ],
    10: [  # ACCIDENT/EMERGENCY RELATED
        ("ഷോക്ക് അടിച്ചു", 40), ("ഷോക്കേറ്റ്", 40), ("ഷോക്ക് ഏൽക്കുകയാണെന്ന്", 30),
        ("കറന്റ് ഘട്ടം", 40), ("കറന്റ് ഘട്ടം തട്ടി", 44), ("വൈദ്യുതി ഘട്ടം", 42), ("വൈദ്യുതി ഘട്ടം തട്ടി", 46),
        ("ഇലക്ട്രിക് ഷോക്ക്", 42), ("electrocuted", 45), ("electrocution", 45), ("electric shock", 42),
        ("വയറിൽ ആള്", 32), ("കറന്റിൽ പെട്ടു", 38), ("കറന്റിൽ കുടുങ്ങി", 38), ("കറന്റിൽ കുടുങ്ങിയിരിക്കുന്നു", 40),
        ("ഷോക്ക് കിട്ടി", 36), ("ഷോക്ക് കിട്ടിയതിനാൽ", 34), ("അടിയന്തിര സഹായം", 26), ("emergency accident", 36),
        ("വൈദ്യുതി അപകടം റിപ്പോർട്ട്", 36), ("accident/emergency related", 60),
    ],
    11: [  # HAZARD/ACCIDENT RELATED (non-injury hazard or general hazard category)
        ("ഹസാർഡ്", 36), ("ഹസ്സാർഡ്", 36), ("hazard/accident related", 65), ("hazard report", 34),
        ("hazard reporting", 30), ("അപകട സാധ്യത", 30), ("സുരക്ഷാ അപകട സാധ്യത", 32),
        ("ഹസാർഡ് റിപ്പോർട്ട്", 40), ("സുരക്ഷിതത്വ പ്രശ്നം", 22), ("സുരക്ഷാ പ്രശ്നം റിപ്പോർട്ട്", 24),
    ],
    12: [  # BILLING RELATED
        ("ബിൽ", 24), ("ബില്ല്", 24), ("ബില്ലിംഗ്", 28), ("billing", 28), ("bill ", 18),
        ("ബിൽ കൂടി", 32), ("ബിൽ അധികം", 32), ("ബിൽ ഫീസ്", 16), ("ബിൽ തീയതി", 32),
        ("ഡോർലോക്ക്", 36), ("ഡോർ ലോക്ക്", 34), ("doorlock", 36), ("door lock", 34),
        ("ഡിപ്പോസിറ്റ്", 26), ("deposit", 24), ("എസിഡി", 32), ("എ സി ഡി", 32), ("acd issue", 34), ("acd issues", 36),
        ("റീഡിങ്ങ് തീയതി", 34), ("meter reading date", 32), ("bill date", 30),
        ("security deposit refund", 45), ("സെക്യൂരിറ്റി ഡിപ്പോസിറ്റ്", 32), ("ഡിപ്പോസിറ്റ് റീഫണ്ട്", 38),
        ("റീഡർ വന്നില്ല", 36), ("മീറ്റർ റീഡിങ്ങ് വൈകി", 34), ("മീറ്റർ റീഡിങ്ങ് നടക്കുന്നില്ല", 32),
        ("delay in meter reading", 40), ("excess bill", 44), ("എക്സെസ് ബിൽ", 34),
        ("interim bill issues", 45), ("inspection/interim bill", 40), ("സോളാർ ബിൽ", 36), ("solar billing issue", 45),
        ("ബില്ലിംഗ് ഇഷ്യു", 30), ("ബില്ലിംഗ് പ്രശ്നം", 26), ("ബിൽ തർക്കം", 30), ("billing related", 45),
    ],
    13: [  # SERVICE AT DOORSTEPS
        ("സർവീസ് അറ്റ് ഡോർസ്റ്റെപ്സ്", 50), ("service at doorsteps", 55), ("service at doorstep", 55),
        ("വീട്ടിലെത്തുന്ന സേവനം", 36), ("service door step", 40), ("സർവീസ് അറ്റ് ഡോർസ്റ്റെപ്പ്", 50),
        ("ownership change", 42), ("load change", 42), ("tariff change", 42), ("meter shifting", 42),
        ("phase conversion", 42), ("phase conversion", 42), ("realignment", 42),
        ("lt pole/line shifting", 44), ("ht pole shifting", 44), ("request reconnection", 44),
        ("temporary disconnection", 44), ("temporary extension", 44), ("dismantling", 42),
        ("ടാരിഫ് മാറ്റ", 36), ("ടാരിഫ് മാറ്റുക", 36), ("ടാരിഫ് മാറ്റാൻ", 36), ("ടാരിഫ് ചേഞ്ച്", 34),
        ("മീറ്റർ മാറ്റണം", 36), ("മീറ്റർ മാറ്റാൻ", 36), ("മീറ്റർ ഷിഫ്റ്റ്", 32), ("മീറ്റർ ഷിഫ്റ്റിങ്ങ്", 32),
        ("പോൾ മാറ്റാൻ", 26), ("പോൾ മാറ്റണം", 26), ("പോൾ ഷിഫ്റ്റിങ്ങ്", 28), ("ലൈൻ റീഅലൈൻമെന്റ്", 36),
        ("ഉടമസ്ഥാവകാശം മാറ്റ", 38), ("പേര് മാറ്റുക", 26), ("പേര് മാറ്റാൻ", 28), ("പുതിയ ഉടമയുടെ പേര്", 30),
        ("സിംഗിൾ ഫേസിൽ നിന്ന് ത്രീ ഫേസ്", 38), ("ത്രീ ഫേസിലേക്ക് മാറ്റ", 36), ("ഫേസ് കൺവേർഷൻ", 38),
        ("ഫേസ് മാറ്റാൻ", 30), ("ബാക്കി അടച്ച് കണക്ഷൻ", 34), ("റീകണക്ഷന്", 26), ("റീകണക്ഷൻ വേണം", 36), ("റീകണക്ഷൻ അപേക്ഷ", 36),
        ("താൽക്കാലിക ഡിസ്കണക്ഷൻ", 38), ("താൽക്കാലികമായി ഡിസ്കണക്ട്", 38), ("ടെമ്പററി ഡിസ്കണക്ഷൻ", 38),
        ("ടെമ്പററി എക്സ്റ്റെൻഷൻ", 38), ("താൽക്കാലിക വിപുലീകരണം", 36), ("ഡിസ്മാന്റ്ലിങ്ങ്", 36),
        ("ഇന്ററിം ബിൽ എടുക്ക", 34), ("ഇന്ററിം ബിൽ വേണം", 34), ("interim bill", 14),
        ("load കൂട്ട", 32), ("ലോഡ് കൂട്ട", 32), ("ലോഡ് കൂട്ടാൻ", 34), ("ലോഡ് കുറയ്ക്ക", 34), ("കണക്ടഡ് ലോഡ് മാറ്റ", 38),
        ("ലോഡ് മാറ്റാൻ", 34), ("load കുറയ്ക്കാൻ", 34), ("ഹെച്ച് ടി പോൾ", 26), ("എൽ ടി പോൾ", 24),
        ("അപേക്ഷ നൽകണം", 12), ("സർവീസ് റിക്വസ്റ്റ് അപേക്ഷ", 20),
    ],
    14: [  # NEW CONNECTION AT DOORSTEPS
        ("പുതിയ കണക്ഷൻ", 36), ("പുതിയ വൈദ്യുതി", 36), ("പുതിയതായി വൈദ്യുതി", 40), ("പുതിയ ലൈറ്റ് കണക്ഷൻ", 36),
        ("ന്യൂ കണക്ഷൻ", 38), ("ന്യൂ കണെക്ഷൻ", 38), ("ന്യൂ കണക്ഷന്", 38), ("ന്യൂ കണക്ഷനുള്ള", 38),
        ("new connection", 40), ("പുതിയ വൈദ്യുതി കണക്ഷൻ", 44), ("പുതിയ കണക്ഷന് അപേക്ഷ", 46),
        ("പുതിയ കണക്ഷൻ അപേക്ഷ", 46), ("new connection at doorsteps", 60), ("പുതിയ കണക്ഷൻ അറ്റ് ഡോർസ്റ്റെപ്സ്", 50),
        ("ഇലക്ട്രിസിറ്റി കണക്ഷൻ വേണം", 36), ("വൈദ്യുതി കണക്ഷൻ വേണം", 40), ("വൈദ്യുതി എടുക്കാൻ", 32),
    ],
    15: [  # DATA CORRECTION
        ("പേര് തിരുത്ത", 44), ("നാമം തിരുത്ത", 44), ("വിലാസം തിരുത്ത", 44), ("അഡ്രസ് തിരുത്ത", 44),
        ("പേരിലെ തെറ്റ്", 42), ("പേരിൽ തെറ്റ്", 40), ("പേര് തെറ്റായി", 42), ("പേര് ചുരുങ്ങിയിട്ട്", 24),
        ("വിലാസത്തിൽ തെറ്റ്", 42), ("വിലാസം തെറ്റായി", 40), ("പിൻകോഡ് തെറ്റ്", 30),
        ("data correction", 48), ("name correction", 44), ("address correction", 44), ("ഡാറ്റ കറക്ഷൻ", 44),
        ("ഡാറ്റാ കറക്ഷൻ", 44), ("ഡാറ്റ തിരുത്തൽ", 42), ("മൊബൈൽ നമ്പർ റജിസ്റ്റർ", 40), ("മൊബൈൽ നമ്പർ രജിസ്റ്റർ", 40),
        ("register mobile", 44), ("registermobile", 44), ("റജിസ്റ്റർ മൊബൈൽ", 40),
        ("റെജിസ്റ്റർ ചെയ്ത മൊബൈൽ", 32), ("ഫോൺ നമ്പർ മാറ്റാൻ KSEB", 28), ("മൊബൈൽ നമ്പർ മാറ്റാനുള്ള ഓഫീസ്", 36),
        ("പേര് കറക്റ്റ്", 34), ("വിലാസം കറക്റ്റ്", 34), ("സ്പെല്ലിംഗ് തെറ്റ്", 38), ("കണക്ഷന്റെ പേരിൽ തെറ്റ്", 40),
    ],
    16: [  # SOLAR RELATED
        ("സോളാർ", 34), ("solar", 32), ("സൂര്യോർജ്ജ", 32), ("സോളർ", 34), ("സോളാർ", 34),
        ("solar related", 50), ("സോളാർ ഫീസിബിലിറ്റി", 40), ("സോളാർ നെറ്റ് മീറ്റർ", 40),
        ("rooftop solar", 36), ("റൂഫ്ടോപ്പ് സോളാർ", 34),
    ],
    17: [  # GRIEVANCE ON SERVICE REQUEST
        ("grievance on service request", 65), ("ഗ്രീവൻസ് ഓൺ സർവീസ്", 55), ("ഗ്രീവൻസ്", 26), ("ഗ്രിവൻസ്", 28),
        ("അപേക്ഷയിൽ വൈകി", 38), ("അപേക്ഷ വൈകി", 38), ("അപേക്ഷയിൽ വൈകല്യം", 38), ("അപേക്ഷ വൈകുന്നു", 38),
        ("സർവീസ് റിക്വസ്റ്റിൽ", 34), ("സർവീസ് റിക്വസ്റ്റിൽ വൈകി", 44), ("ആവശ്യപ്പെട്ട രേഖകൾ ലഭിക്കുന്നില്ല", 30),
        ("ഫിസിക്കൽ ഡോക്യുമെന്റുകൾ", 34), ("requested for physical documents", 65), ("ഫിസിക്കൽ ഡോക്യുമെന്റുകൾ ആവശ്യപ്പെട്ടു", 40),
        ("delay in new connection", 55), ("delay in request for", 55), ("delay in meter shifting", 55),
        ("delay in power feasibility", 55), ("delay in tariff", 50), ("delay in ownership", 50), ("delay in phase", 50),
        ("delay in pole", 50), ("delay in temporary extension", 55), ("delay in connected load", 50),
        ("പുതിയ കണക്ഷന് വൈകി", 45), ("ന്യൂ കണക്ഷൻ വൈകി", 46), ("ന്യൂ കണക്ഷൻ അപേക്ഷയ്ക്ക് വൈകി", 46),
        ("ന്യൂ കണക്ഷന് ഇതുവരെ ലഭിച്ചില്ല", 42), ("ന്യൂ കണക്ഷൻ ലഭിക്കാത്തത്", 42), ("ന്യൂ കണക്ഷൻ നൽകിയില്ല", 40),
        ("ന്യൂ കണക്ഷൻ ഇതുവരെ", 36), ("പുതിയ കണക്ഷൻ ലഭിക്കാതെ", 44), ("കണക്ഷൻ ലഭിക്കാൻ വൈകുന്നു", 38),
        ("ന്യൂ കണക്ഷൻ നൽകാൻ വൈകി", 42),
    ],
    18: [  # THEFT RELATED
        ("മോഷണം", 36), ("മോഷ്ടിക്കുന്നു", 36), ("മോഷ്ടിക്കുന്നത്", 34), 
        ("theft related", 50), ("theft from", 48), ("power theft", 44), ("electricity theft", 44),
        ("current theft", 40), ("current മോഷണം", 42), ("വൈദ്യുതി മോഷണം", 44), ("വൈദ്യുതി മോഷ്ടിക്കുന്നത്", 44),
         ("മീറ്റർ ടാംപർ", 36), ("മീറ്റർ ബൈപ്പാസ്", 36), ("meter tampering", 36), ("meter bypass", 36),
        ("ടാരിഫ് മിസ്കണ്ടക്ട്", 30), ("tariff misuse", 48), ("unauthorised connected load", 55),
        ("unauthorized connected load", 55), ("unauthorised load", 42), ("അനധികൃത ലോഡ്", 34),
        ("കമ്പി മോഷ്ടിക്കുകയല്ല", 10), ("അനധികൃതമായി വയർ വലിക്കുന്നു", 36), ("ഹുക്ക് ഇട്ടു കറന്റ്", 34),
        ("കറന്റ് മോഷണം", 42), ("കറന്റ് മോഷ്ടിക്കുന്നു", 40), ("ബിജ്ലി മോഷണം", 26),
        ("current chori", 34), ("power chori", 32), ("karentu chori", 34),
    ],
    19: [  # MISCONDUCT BY EMPLOYEES
        ("മിസ്കണ്ടക്ട്", 40), ("misconduct", 42), ("misconduct by employees", 65),
        ("ജീവനക്കാരന്റെ കുമ്മി", 38), ("ജീവനക്കാരന്റെ പെരുമാറ്റക്കേട്", 38), ("ജീവനക്കാരന്റെ പെരുമാറ്റം", 32),
        ("സ്റ്റാഫിന്റെ പെരുമാറ്റക്കേട്", 38), ("സ്റ്റാഫിന്റെ പെരുമാറ്റം", 34), ("ഓഫീസ് ജീവനക്കാരന്റെ പെരുമാറ്റം", 32),
        ("ലഞ്ചം വാങ്ങി", 36), ("ലഞ്ചം ആവശ്യപ്പെട്ടു", 36), ("കൈക്കൂലി വാങ്ങി", 36), ("കൈക്കൂലി ആവശ്യപ്പെട്ടു", 36),
        ("ലഞ്ചം", 30), ("കൈക്കൂലി", 30), ("അസംബോധനം", 24), ("പെരുമാറ്റക്കേട്", 26),
        ("kseb ജീവനക്കാരൻ കൈക്കൂലി", 40), ("കെ എസ് ഇ ബി ജീവനക്കാരന്റെ", 22),
    ],
}


CATEGORY_SIGNALS[7].extend([
    ("ഫ്രീക്വൻ്റ്", 34), ("ഫ്രീക്വണ്ട്", 34), ("ഫ്രീക്വെന്റ്", 34),
    ("ഇന്ററപ്ഷൻ പ്രശ്നം", 16), ("പതിവായി വോൾട്ടേജ്", 34), ("പതിവായി കറന്റ് പോകുന്നു", 38),
])
CATEGORY_SIGNALS[10].extend([
    ("ഷോക്ക്", 36), ("കറന്റ് കുത്തി", 30), ("ആൾ അകപ്പെട്ടി", 32), ("അകപ്പെട്ടിരിക്കുന്നു", 26),
    ("വയറിൽ ആളൊരു", 32), ("കമ്പിയിൽ ആൾ", 26), ("ഘട്ടം തട്ടി", 32),
])
CATEGORY_SIGNALS[12].extend([
    ("എക്സെസ്", 20), ("എക്സെസ് ബിൽ", 34), ("ബില്ലിലെ തീയതി", 32), ("റീഡിങ്ങ് ഡേറ്റ്", 32),
])
CATEGORY_SIGNALS[18].extend([("വൈദ്യുതി മോഷണം", 45), ("മോഷണം", 40)])
CATEGORY_SIGNALS[2].extend([("lineil", 14), ("linil", 14), ("lineil spark", 26), ("line spark", 24), ("line prashnam", 14)])
CATEGORY_SIGNALS[3].extend([("poleil", 16), ("polil", 16), ("polum", 4), ("pole", 12)])
CATEGORY_SIGNALS[8].extend([("meteril", 16), ("metter", 14), ("meetr", 14)])
CATEGORY_SIGNALS[12].extend([("billil", 14), ("billekku", 14), ("buildu", 6)])
CATEGORY_SIGNALS[8].extend([("over reading", 28), ("overreading", 28)])


# Subcategory-level signal words within a chosen category (and also boosts category when matched).
SUBCAT_KEYWORDS: dict[tuple[int, str], list[str]] = {
    # Cat 1
    (1, "NO POWER"): ["പൂർണ്ണമായി പവർ ഇല്ല", "പൂർണ്ണ കറന്റ് ഇല്ല", "ഫ്യൂസ് ഓഫ്", "വീട് മുഴുവൻ പോയി", "റോഡിലും പോയി", "no power", "full power off", "പൂർണ്ണമായി വൈദ്യുതി ഇല്ല", "എല്ലാ വിളക്കും പോയി"],
    (1, "NO POWER SINGLE PHASE"): ["സിംഗിൾ ഫേസ്", "ഒരു ഫേസ്", "single phase", "ഒരു ഫേസ് മാത്രം", "one phase"],
    (1, "NO POWER TWO PHASE"): ["ടൂ ഫേസ്", "രണ്ട് ഫേസ്", "two phase", "2 ഫേസ്"],
    # Cat 2
    (2, "LINE LOW LYING"): ["താഴേക്ക് തൂങ്ങി", "താഴേക്ക്", "തൂങ്ങിയിരിക്കുന്ന", "താഴെ തൂങ്ങി", "താഴെ വന്നു", "low lying", "low lying line", "തൂങ്ങി", "wire low", "line low"],
    (2, "SPARK ON LINE"): ["സ്പാർക്ക്", "സ്പാർക്ക് പാറുന്നു", "spark on line", "sparking on line", "spark", "ലൈനിൽ സ്പാർക്ക്"],
    (2, "TREE FELL ON LINE"): ["മരം വീണു", "മരം വീണിട്ടുണ്ട്", "മരം തകർന്നു വീണു", "മരം വീണ്", "tree fell", "tree on line", "മരം", "മരം ട്രീ"],
    (2, "LINE BUNCHED/SHORT CIRCUITED"): ["കൂട്ടി", "പിണഞ്ഞു", "ചോർച്ച", "ഷോർട്ട്", "തൊട്ടുപോയി", "bunched", "short circuit", "short circuited", "wires touching"],
    (2, "SINGLE STRANDED CONDUCTOR/LINE ABOUT TO SNAP/BREAK"): ["ഒടിയാനായി", "പൊട്ടാനായി", "സ്ട്രാൻഡ്", "ഒറ്റ ചരട്", "ഒറ്റ കമ്പി", "snap", "about to snap", "about to break", "stranded", "about to break"],
    (2, "TREE BRANCHES TOUCHING /CREEPERS LINE"): ["കൊമ്പ്", "കൊമ്പുകൾ", "കമ്പള്ളി", "കമ്പള്ളികൾ", "വള്ളിച്ചെടി", "branches", "branch", "creeper", "creepers", "touching line"],
    (2, "LINE DRAWN WITHOUT PRIOR CONSENT"): ["consent", "സമ്മതം", "സമ്മതം കൂടാതെ", "പേഴ്സണലായി വലിച്ച", "priya", "prior consent", "permission illathe"],
    # Cat 3
    (3, "POLE BROKEN"): ["ഒടിഞ്ഞു", "ഒടിഞ്ഞിട്ടുണ്ട്", "പൊട്ടി", "broken", " snapped", "broken pole", "pole broken", "കീഴിലേക്ക് ഒടിഞ്ഞു"],
    (3, "POLE LEANING /SLANTED"): ["ചരിഞ്ഞു", "ചരിഞ്ഞു കിടക്കുന്നു", "ചരിഞ്ഞിരിക്കുന്നു", "ലീനിങ്ങ്", "leaning", "slanted", "കോണിൽ ചരിഞ്ഞ"],
    (3, "SPARK ON POLE"): ["സ്പാർക്ക്", "spark", "spark on pole", "sparking"],
    (3, "POLE RUSTED"): ["ഇരുമ്പിൽ", "ഇരുമ്പു", "റസ്റ്റ്", "രസ്റ്റ്", "rusted", "rust", "കേട്", "ദുർബലം", "ദുർബലമായ"],
    (3, "SECTION FUSE CARRIER MISSING"): ["ഫ്യൂസ് കാരിയർ", "fuse carrier", "സെക്ഷൻ ഫ്യൂസ്", "കാരിയർ"],
    (3, "POLE ERECTED WITHOUT PRIOR CONSENT"): ["consent", "സമ്മതം", "സമ്മതം കൂടാതെ", "prior consent", "നാട്ടുകാരുടെ അനുമതി കൂടാതെ"],
    # Cat 4
    (4, "SMOKE/FLAME FROM TRANSFORMER"): ["പുക", "തീ", "smoke", "flame", "fire", "കത്തുന്നു", "ഫയർ", "തീ പിടിച്ചു", "പുക ഉയരുന്നു"],
    (4, "SPARKING AT TERMINALS/FUSE"): ["സ്പാർക്ക്", "spark", "sparking", "പാറ്റിക്കുന്ന", "ഫയർ"],
    (4, "NO FUSE CARRIER/OPEN FUSE UNIT"): ["ഫ്യൂസ് യൂണിറ്റ്", "ഫ്യൂസ് കാരിയർ", "open fuse", "fuse unit", "തുറന്നു", "ഫ്യൂസ് ഇല്ല", "ഫ്യൂസ് മിസ്സിങ്ങ്", "ഫ്യൂസ് ഓപ്പൺ"],
    (4, "TRANSFORMER OIL LEAKAGE"): ["ഓയിൽ", "oil", "ലീക്ക്", "leak", "oil leakage", "ചോരുന്നു", "കാലുകൾ പോലെ"],
    (4, "NO FENCING/SAFETY ISSUES"): ["ഫെൻസിങ്ങ്", "ഫെൻസ്", "fencing", "ഫെൻസ് ഇല്ല", "ചുറ്റുമതിൽ ഇല്ല", "no fence", "fence"],
    (4, "TOUCHING/CREEPERS AT TRANSFORMER YARD"): ["കമ്പള്ളി", "കമ്പള്ളികൾ", "മരം", "കൊമ്പ്", "വള്ളിച്ചെടി", "creeper", "creepers", "yard", "ചെടി"],
    # Cat 5
    (5, "SERVICE WIRE DAMAGED/BROKEN"): ["ഒടിഞ്ഞു", "ഒടിഞ്ഞിട്ടുണ്ട്", "പൊട്ടി", "ബ്രോക്കൺ", "damaged", "broken", "പിഴിഞ്ഞു", "അറ്റുവീണു"],
    (5, "SERVICE WIRE LOOSE"): ["ഇളിഞ്ഞു", "ഇളക്തം", "ലൂസ്", "loose", "ഇളിഞ്ഞിരിക്കുന്നു", "ഇളിഞ്ഞു നിൽക്കുന്നു"],
    (5, "SERVICE WIRE LOW LYING"): ["താഴെ", "താഴേക്ക്", "തൂങ്ങി", "low lying", "low"],
    (5, "GUY WIRE DAMAGED"): ["ഗയ്", "ഗൈ", "guy wire", "stay wire", "stay", "ഗയ് വയർ", "താങ്ങ് കമ്പി"],
    (5, "S/W DRAWN  WITHOUT PRIOR CONSENT"): ["consent", "സമ്മതം", "സമ്മതം കൂടാതെ", "prior consent", "s/w"],
    # Cat 6
    (6, "LOW VOLTAGE"): ["കുറവ്", "കുറഞ്ഞു", "കുറവാണ്", "low", "ലോ", "ലൈറ്റ് മങ്ങുന്നു", "പ്രഷർ കുറവ്"],
    (6, "HIGH VOLTAGE"): ["കൂടുതൽ", "കൂടി", "കൂടിപ്പോയി", "high", "ഹൈ", "ഏറിപ്പോയി"],
    (6, "VOLTAGE FLUCTUATION"): ["ഫ്ലക്ചുവേഷൻ", "ഫ്ലക്ചുവേഷന്", "ചാഞ്ചാടി", "മാറിമാറി", "fluctuation", "fluctuating", "ഏറ്റക്കുറച്ചിൽ", "പല സ്ഥിതിയാകുന്നു", "മാറ്റം"],
    # Cat 7
    (7, "FREQUENT SUPPLY INTERRUPTION"): ["പവർ കടക്കുന്നു", "പവർ പോകുന്നു", "കറന്റ് പോകുന്നു", "interruption", "supply", "പവർ കടക്കുന്നത്", "ട്രിപ്പ്"],
    (7, "FREQUENT LOW VOLTAGE"): ["വോൾട്ടേജ് കുറവ്", "ലോ വോൾട്ടേജ്", "low voltage", "വോൾട്ടേജ് കുറയുന്നു", "കുറവ്"],
    # Cat 8
    (8, "METER BURNT"): ["കത്തി", "കത്തിപ്പോയി", "ബർന്ന്", "ബർന്‍", "burnt", "burn", "പുക", "തീ", "കത്തിനശിച്ചു"],
    (8, "METER TERMINAL LOOSE"): ["ടെർമിനൽ", "terminal", "loose", "ഇളിഞ്ഞു", "ലൂസ്"],
    (8, "FAULTY METER"): ["കേടായി", "കേടാണ്", "ഫോൾട്ടി", "faulty", "പ്രവർത്തിക്കുന്നില്ല", "ശരിയായി പ്രവർത്തിക്കുന്നില്ല", "നോക്കമറ്റ്"],
    (8, "METER DISPLAY DAMAGED"): ["ഡിസ്പ്ലേ", "display", "സ്ക്രീൻ", "സ്ക്രീൻ കാണുന്നില്ല", "blank", "ഡിസ്പ്ലേ വരുന്നില്ല"],
    (8, "OVER READING"): ["ഓവർ റീഡിങ്ങ്", "ഓവർ റീഡിംഗ്", "over reading", "കൂടുതൽ റീഡിങ്ങ്", "കൂടുതൽ യൂണിറ്റ്"],
    # Cat 9
    (9, "STREET LIGHT NOT WORKING"): ["പ്രവർത്തിക്കുന്നില്ല", "കത്തുന്നില്ല", "ബന്ധിക്കുന്നില്ല", "off", "not working", "ഇല്ല", "കത്തിയിട്ടില്ല"],
    (9, "STREET LIGHT LOOSE CONTACT /FLICKERING"): ["മിന്നി", "മിന്നിമിന്നുങ്ങുന്നു", "മിന്നുമാറി", "ലൂസ്", "loose", "flickering", "contact", "ചെറുസ്പാർക്ക്"],
    (9, "STREET LIGHT NOT SWITCHED OFF"): ["പകൽ", "പകലും", "ദിവസവും", "രാത്രിയല്ലാതെ", "കത്തിക്കൊണ്ടിരിക്കുന്നു", "off ആകുന്നില്ല", "not switched off", "പകൽ സമയത്ത്"],
    (9, "STREET LIGHT POSITION CHANGE"): ["സ്ഥാനം മാറ്റ", "സ്ഥാനം മാറ്റുക", "position change", "position", "മാറ്റാൻ അഭ്യർത്ഥന", "സ്ഥലം മാറ്റ"],
    # Cat 12
    (12, "EXCESS BILL"): ["അധികം", "കൂടി", "കൂടുതൽ", "excess", "high bill", "ഏറിയ", "നൂറ് യൂണിറ്റ്", "ഹെക്ടറിലെ"],
    (12, "DELAY IN METER READING"): ["റീഡിങ്ങ്", "റീഡർ", "reading", "എടുക്കാൻ വന്നില്ല", "ലെസ്സം", "delay in meter reading", "reader"],
    (12, "DOORLOCK BILL ISSUES"): ["ഡോർലോക്ക്", "ഡോർ ലോക്ക്", "doorlock", "door lock", "വാതിൽ അടഞ്ഞ", "വാതിൽ തന്നെ അടഞ്ഞു"],
    (12, "BILL DATE /METER READING DATE ISSUE"): ["തീയതി", "date", "bill date", "ഡേറ്റ്", "ഡ്യൂ ഡേറ്റ്"],
    (12, "SECURITY DEPOSIT REFUND"): ["സെക്യൂരിറ്റി", "security deposit", "deposit refund", "ഡിപ്പോസിറ്റ് റീഫണ്ട്", "റീഫണ്ട്"],
    (12, "ACD ISSUES"): ["acd", "എസിഡി", "എ സി ഡി", "additional cash deposit", "അഡീഷണൽ ക്യാഷ്"],
    (12, "SOLAR BILLING ISSUE"): ["സോളാർ", "solar", "നെറ്റ് മീറ്ററിങ്ങ്", "net metering", "solar billing"],
    (12, "INSPECTION/INTERIM BILL ISSUES"): ["ഇൻസ്പെക്ഷൻ", "ഇൻസ്പക്ഷൻ", "inspection", "ഇന്ററിം", "interim", "ആസസ്മെന്റ്", "inspection/interim"],
    # Cat 13
    (13, "OWNERSHIP CHANGE"): ["ഉടമസ്ഥാവകാശം", "ownership", "പുതിയ ഉടമ", "പേര് മാറ്റ", "യജമാന്തരം", "വില്ലാടർ"],
    (13, "CONNECTED LOAD CHANGE"): ["ലോഡ്", "load", "കിലോവാട്ട്", "kw", "വാട്ട്", "ഹെച്ച് പി"],
    (13, "TARIFF CHANGE"): ["ടാരിഫ്", "tariff", "ഉപയോഗം മാറ്റ"],
    (13, "PHASE CONVERSION"): ["ഫേസ്", "phase", "ത്രീ ഫേസ്", "സിംഗിൾ ഫേസ്", "single phase to three", "three phase"],
    (13, "METER SHIFTING"): ["മീറ്റർ", "meter shifting", "meter shifting", "മീറ്റർ ഷിഫ്റ്റ്", "ഷിഫ്റ്റ്"],
    (13, "S/W REALIGNMENT/LT POLE SHIFTING"): ["റീഅലൈൻമെന്റ്", "realignment", "l. t", "lt", "എൽ ടി", "സർവീസ് വയർ മാറ്റ"],
    (13, "LT POLE/LINE SHIFTING - NON CONSUMER"): ["non consumer", "നോൺ കൺസ്യൂമർ", "lt", "എൽ ടി", "പൊതു സ്ഥലത്തെ", "സർക്കാർ റോഡിലെ"],
    (13, "HT POLE SHIFTING - CONSUMER"): ["ht", "ഹെച്ച് ടി", "consumer", "ഉപഭോക്താവിന്റെ", "വീട്ടിന്റെ"],
    (13, "HT POLE SHIFTING - NON CONSUMER"): ["non consumer", "നോൺ കൺസ്യൂമർ", "ht", "ഹെച്ച് ടി", "പൊതുസ്ഥലത്ത്"],
    (13, "REQUEST RECONNECTION"): ["റീകണക്ഷൻ", "reconnection", "reconnect", "വീണ്ടും കണക്ഷൻ", "ബാക്കി അടച്ച്", "connect back"],
    (13, "TEMPORARY DISCONNECTION"): ["ഡിസ്കണക്ഷൻ", "disconnection", "ഫോറം", "താൽക്കാലികമായി", "ടെമ്പററി"],
    (13, "TEMPORARY EXTENSION"): ["എക്സ്റ്റെൻഷൻ", "extension", "വിപുലീകരണം", "വിപുലീകരണത്തിന്", "ടെമ്പററി എക്സ്റ്റെൻഷൻ"],
    (13, "INTERIM BILL"): ["ഇന്ററിം ബിൽ", "interim bill", "ഇന്ററിം"],
    (13, "DISMANTLING"): ["ഡിസ്മാന്റ്ലിങ്ങ്", "dismantling", "മാറ്റിക്കളയാൻ", "നീക്കം ചെയ്യാൻ"],
    # Cat 16
    (16, "DELAY IN ISSUING FEASIBILITY"): ["ഫീസിബിലിറ്റി", "feasibility", "സോളാർ ഫീസിബിലിറ്റി"],
    (16, "DELAY IN EFFECTING NET METER"): ["നെറ്റ് മീറ്റർ", "net meter", "net-meter"],
    (16, "REGISTRATION FEE REFUND"): ["രജിസ്ട്രേഷൻ ഫീസ്", "registration fee", "റീഫണ്ട്", "refund", "ഫീസ് തിരികെ"],
    (16, "INCENTIVE NOT RECEIVED"): ["സബ്സിഡി", "ഇൻസെന്റീവ്", "incentive", "സബ്സിഡി ലഭിച്ചില്ല"],
    # Cat 17 — delay in specific service request
    (17, "DELAY IN NEW CONNECTION"): ["ന്യൂ കണക്ഷൻ", "പുതിയ കണക്ഷൻ", "new connection", "ലൈറ്റ് കണക്ഷൻ"],
    (17, "DELAY IN REQUEST FOR RECONNECTION"): ["റീകണക്ഷൻ", "reconnection", "റീ കണക്ഷൻ"],
    (17, "DELAY IN REQUEST FOR DISCONNECTION"): ["ഡിസ്കണക്ഷൻ", "disconnection"],
    (17, "DELAY IN REQUEST FOR DISMANTLING"): ["ഡിസ്മാന്റ്ലിങ്ങ്", "dismantling"],
    (17, "DELAY IN METER SHIFTING"): ["മീറ്റർ", "meter", "ഷിഫ്റ്റ്"],
    (17, "DELAY IN POWER FEASIBILITY"): ["പവർ ഫീസിബിലിറ്റി", "power feasibility", "ഫീസിബിലിറ്റി അനുമതി"],
    (17, "DELAY IN TARIFF CHANGE"): ["ടാരിഫ്", "tariff"],
    (17, "DELAY IN OWNERSHIP CHANGE"): ["ഉടമസ്ഥ", "ownership", "പേര് മാറ്റ"],
    (17, "DELAY IN CONNECTED LOAD CHANGE"): ["ലോഡ്", "load"],
    (17, "DELAY IN PHASE CHANGE"): ["ഫേസ് മാറ്റ", "phase change", "ഫേസ് കൺവേർഷൻ", "phase"],
    (17, "DELAY IN POLE SHIFTING"): ["പോൾ", "pole shifting", "pole"],
    (17, "DELAY IN TEMPORARY EXTENSION"): ["ടെമ്പററി എക്സ്റ്റെൻഷൻ", "temporary extension", "വിപുലീകരണം"],
    (17, "REQUESTED FOR PHYSICAL DOCUMENTS"): ["physical documents", "ഫിസിക്കൽ ഡോക്യുമെന്റ്", "യഥാർത്ഥ രേഖ", "ഫിസിക്കൽ ഡോക്യുമെന്റുകൾ", "original document"],
    # Cat 18
    (18, "THEFT FROM LINE"): ["ലൈനിൽ നിന്ന്", "മെയിൻ ലൈൻ", "main line", "from line", "ഹുക്ക്", "hook", "നേരിട്ട് ലൈൻ"],
    (18, "THEFT FROM METER"): ["മീറ്ററിൽ നിന്ന്", "മീറ്റർ", "meter", "bypass", "ബൈപ്പാസ്", "ടാംപർ"],
    (18, "TARIFF MISUSE"): ["ടാരിഫ്", "tariff", "കച്ചവടം", "ക്ലിനിക്", "ഷോപ്പ്", "ഉപയോഗരീതി"],
    (18, "UNAUTHORISED CONNECTED LOAD"): ["ലോഡ്", "load", "അനുമതിയില്ലാതെ", "അനധികൃത ലോഡ്", "unauthorised", "unauthorized"],
    # Cat 19
    (19, "MISCONDUCT - AE AND BELOW"): ["ae and below", "assistant engineer", "എസ് ടി", "ആസിസ്റ്റന്റ് എഞ്ചിനീയർ", "അസിസ്റ്റന്റ് എഞ്ചിനീയർ", "എസ്. ഈ.", "എഞ്ചിനീയറ", "എഞ്ചിനീയർ"],
    (19, "MISCONDUCT - AEE AND ABOVE"): ["aee and above", "aee", "executive", "ആസിസ്റ്റന്റ് എക്സിക്യൂട്ടീവ്", "എക്സിക്യൂട്ടീവ് എഞ്ചിനീയർ", "എസിക്യൂട്ടീവ്"],
}

# Explicit name aliases for exact subcategory phrases (normalized without extra spaces)
def _norm(s: str) -> str:
    return " ".join((s or "").lower().split())


def ml_key(s: str) -> str:
    """Malayalam-friendly matching form: removes chandrakkala (്) and normalizes spaces.

    This handles common inflections like 'കറന്റ്'/'കറന്റ് കിട്ടുന്നില്ല'/'കറന്റില്ല',
    'മീറ്റർ'/'മീറ്ററിന്റെ'/'മീറ്ററിനോട്', 'കുറവ്'/'കുറവാണ്' seamlessly.
    """
    t = (s or "").lower().replace("\u0d4d", "")
    t = re.sub(r"[,،;.!?।:'\"()\-\\/]", " ", t)
    return " ".join(t.split())


def is_consent_phrase(t_low: str) -> bool:
    return any(w in t_low for w in ("consent", "സമ്മതം കൂടാതെ", "സമ്മതം ചെയ്യാതെ", "അനുമതിയില്ലാതെ പോൾ", "അനുമതി കൂടാതെ ലൈൻ"))


# Emergency phrases: life-safety emergencies (accident/electrocution/person/vehicle caught in live wire/fire on person)
EMERGENCY_KEYWORDS = [
    "ഷോക്ക് അടിച്ചു", "ഷോക്ക് അടിച്ച്", "ഷോക്കേറ്റു", "ഷോക്കേറ്റ്", "ഷോക്ക് കിട്ടി",
    "വൈദ്യുതി ഘട്ടം", "കറന്റ് ഘട്ടം", "ഇലക്ട്രിക് ഷോക്ക്", "electric shock", "electrocut",
    "വയറിൽ ആള് കുടുങ്ങി", "കറന്റിൽ കുടുങ്ങി", "കറന്റിൽ പെട്ടു", "മനുഷ്യനെ വയർ",
    "വയറിൽ ആളൊരു", "ആൾ അകപ്പെട്ടി", "അകപ്പെട്ടിരിക്കുന്നു", "ബൈക്കിന് മുകളിൽ വയർ",
    "വാഹനത്തിൽ വയർ വീണു", "വയർ കാറിന് മുകളിൽ", "വയർ വണ്ടിക്ക് മുകളിൽ",
    "ജീവൻ പോയി", "ആള് ചത്തു", "ആൾ വീണു കമ്പിക്ക്", "emergency help", "ജീവന് അപകടം",
    "തീ പിടിച്ച് ആൾ", "തീപ്പിടുത്തം", "ഷോക്ക് ആയിട്ട് വീണു", "കറന്റ് കുത്തിച്ചു",
    "വയറിൽ ഷോക്ക് അടിച്ച", "ഷോക്ക് അടിച്ച് ആളൊരു", "ഷോക്ക് അടിച്ച് വീണു",
]

INJURY_OR_ACTIVE_RISK_KEYWORDS = [
    "ഷോക്ക്", "പരിക്കേറ്റു", "പരിക്ക്", "ആൾ കുടുങ്ങി", "ആള് കുടുങ്ങി", "കുടുങ്ങിയിരിക്കുന്നു",
    "നിലം കണ്ടിരിക്കുന്നു", "ചത്തു", "മരണം", "തീപ്പിടുത്തം", "ഇപ്പോൾ കമ്പിയിൽ സ്പാർക്ക്",
    "ആൾ വയറിൽ", "injured", "electrocut", "shock", "unconscious", "ആർക്കെങ്കിലും പരിക്ക്",
    "ആൾ അകപ്പെട്ടി", "അപകടം നടന്നിരിക്കുന്നു", "ആളൊരു വീണു",
]

NO_ONE_AT_RISK_KEYWORDS = [
    "ഇപ്പോൾ ആരെയും അപകടം സംഭവിച്ചിട്ടില്ല", "ആരെയും അപകടം സംഭവിച്ചിട്ടില്ല",
    "ആരെയും പരിക്കേൽക്കിച്ചിട്ടില്ല", "ആരെക്കും പരിക്കില്ല", "ആരെയും പരിക്കില്ല",
    "ആരും അപകടത്തിൽ പെട്ടിട്ടില്ല", "അപകടം നടന്നിട്ടില്ല", "ജീവനുഭയം ഇല്ല",
    "നിലവിൽ ജീവനുഭയമില്ല", "no one is injured", "nobody injured", "no one injured",
    "nobody at risk", "no one at risk",
]


def load_taxonomy(conn: sqlite3.Connection) -> dict[str, Any]:
    cats = [dict(r) for r in conn.execute("SELECT * FROM complaint_categories WHERE is_active=1 ORDER BY ordinal").fetchall()]
    subs = [dict(r) for r in conn.execute("SELECT * FROM complaint_subcategories ORDER BY ordinal").fetchall()]
    subs_by_cat: dict[int, list[dict]] = {}
    for s in subs:
        s["category_name"] = next(c["name"] for c in cats if c["id"] == s["category_id"])
        s["category_ordinal"] = next(c["ordinal"] for c in cats if c["id"] == s["category_id"])
        subs_by_cat.setdefault(s["category_id"], []).append(s)
    return {"categories": cats, "cats_by_id": {c["id"]: c for c in cats}, "cats_by_ordinal": {c["ordinal"]: c for c in cats}, "subs": subs, "subs_by_cat": subs_by_cat}


def detect_emergency(text: str) -> bool:
    k = ml_key(text)
    for kw in EMERGENCY_KEYWORDS:
        if ml_key(kw) in k:
            return True
    return False


NO_RISK_PHRASES_EXTRA = [
    "ആരും പരിക്കിലില്ല", "ആരെയും പരിക്കില്ല", "ഒരാൾക്കും പരിക്കുമില്ല", "ഒരാൾക്കും പരിക്കില്ല",
    "പരിക്കുമില്ല", "പരിക്കില്ല", "പരിക്കിലില്ല", "ഒരു പരിക്കുമില്ല", "പരിക്കുകൾ ഇല്ല", "പരിക്കുകൾ ഇല്ലാത്ത",
    "പരിക്കേൽക്കാത്ത", "പരിക്കേൽക്കില്ല", "പരിക്ക് ഇല്ല", "പരിക്കു ഇല്ല", "ആരും അപകടത്തിലില്ല", "ആപത്തില്ല",
    "ആപത്ത് ഇല്ല", "ജീവനുഭയം ഇല്ല", "ജീവനുഭയമില്ല", "അപകടം നടന്നില്ല", "അപകടം ഉണ്ടായിട്ടില്ല",
    "ആരും ഷോക്ക് അടിച്ചിട്ടില്ല", "ഷോക്ക് അടിച്ചിട്ടില്ല", "കുടുങ്ങിയിട്ടില്ല", "ആരെയും അകപ്പെട്ടിട്ടില്ല",
    "nobody injured", "nobody is injured", "no one injured", "no one is injured",
    "nobody at risk", "no one at risk", "no injuries", "no injury", "without injury", "not injured",
    "nobody hurt", "no one hurt", "nobody got hurt", "no injuries reported",
    "പരിക്കൊന്നുമില്ല", "പരിക്കൊന്നും ഇല്ല", "പരിക്ക് ഒന്നുമില്ല", "യാതൊരു പരിക്കും ഇല്ല", "ഒന്നും പരിക്കില്ല", "ആരെയും അപകടമില്ല", "അപകടമില്ല", "അപകടം ഒന്നുമില്ല",
    "nobody is hurt", "nobody was hurt",
]

RISK_NEGATIONS_ML = [
    "പരിക്കുമില്ല", "പരിക്കൊന്നും ഇല്ല", "പരിക്കൊന്നുമില്ല", "പരിക്കില്ല", "പരിക്കിലില്ല", "പരിക്കേൽക്കില്ല", "പരിക്കേൽക്കാത്ത", "പരിക്ക് ഇല്ല", "പരിക്കു ഇല്ല",
    "പരിക്കുകൾ ഇല്ല", "പരിക്കേറ്റിട്ടില്ല", "അപകടം സംഭവിച്ചിട്ടില്ല", "അപകടം നടന്നിട്ടില്ല",     "അപകടം ഉണ്ടായിട്ടില്ല", "ഷോക്ക് അടിച്ചിട്ടില്ല", "ഷോക്ക് അടിച്ചില്ല", "ഷോക്ക് ഇല്ല", "ഷോക്ക് തട്ടിയിട്ടില്ല",
    "കുടുങ്ങിയിട്ടില്ല", "ജീവനുഭയം ഇല്ല", "ജീവനുഭയമില്ല",
    "nobody injured", "nobody is injured", "no one injured", "no one is injured", "no injuries", "no injury",
    "nobody at risk", "no one at risk", "nobody hurt", "no one hurt", "not injured", "without injury",
]

HARD_ACUTE_PHRASES = [
    "ഷോക്ക് അടിച്ചു", "ഷോക്ക് അടിച്ച്", "ഷോക്ക് അടിയ", "ഷോക്കേറ്റു", "ഷോക്ക് കിട്ടി", "ഷോക്ക് അടിച്ചിട്ട്",
    "ഇലക്ട്രിക് ഷോക്ക്", "electrocut", "വയറിൽ ആള് കുടുങ്ങി", "ആൾ വയറിൽ കുടുങ്ങി", "വയറിൽ കുടുങ്ങി", "കറന്റിൽ കുടുങ്ങി",
    "ആൾ അകപ്പെട്ടി", "മനുഷ്യനെ വയർ", "മരണം", "ജീവൻ പോയി", "ചത്തുപോയി", "വാഹനത്തിൽ വയർ വീണു",
    "വയർ വണ്ടിക്ക് മുകളിൽ", "വയർ കാറിന് മുകളിൽ", "തീപ്പിടുത്തം",
]

POSITIVE_INJURY_PHRASES = [
    "ഷോക്ക്", "പരിക്കേറ്റു", "പരിക്ക്", "പരിക്കുണ്ട്", "പരിക്കേറ്റ", "പരിക്കായി", "പരിക്ക് വന്നു", "പരിക്കു വന്നു",
    "പരിക്കേറ്റിട്ടുണ്ട്", "ആൾ കുടുങ്ങി", "ആള് കുടുങ്ങി", "കുടുങ്ങിയിരിക്കുന്നു", "നിലം കണ്ടിരിക്കുന്നു", "ചത്തു",
    "മരണം", "ആൾ അകപ്പെട്ടി", "അകപ്പെട്ടിരിക്കുന്നു", "അപകടം നടന്നിരിക്കുന്നു", "ആളൊരു വീണു", "ആൾ വീണു",
    "injured", "electrocut", "unconscious", "ബോധം ഇല്ലാതായി", "apakadam nadannu",
]


def mentions_hard_shock_or_trapped(text: str) -> bool:
    t_clean = ml_key(text)
    for neg in ("ഷോക്ക് അടിച്ചിട്ടില്ല", "ഷോക്ക് അടിച്ചില്ല", "ഷോക്ക് ഇല്ല"):
        t_clean = t_clean.replace(ml_key(neg), " ")
    return any(ml_key(h) in t_clean for h in HARD_ACUTE_PHRASES)


def mentions_no_one_at_risk(text: str) -> bool:
    t = (text or "").lower()
    if mentions_hard_shock_or_trapped(text):
        return False
    return any(k in t for k in (list(NO_ONE_AT_RISK_KEYWORDS) + NO_RISK_PHRASES_EXTRA))


def mentions_injury_or_active_risk(text: str) -> bool:
    if mentions_hard_shock_or_trapped(text):
        return True
    t = ml_key(text)
    for neg in RISK_NEGATIONS_ML:
        nk = ml_key(neg)
        if nk:
            t = t.replace(nk, " ")
    if mentions_no_one_at_risk(text):
        return False
    return any(ml_key(k) in t for k in POSITIVE_INJURY_PHRASES)


SUB_KW_CLEAN: dict[tuple[int, str], list[str]] = {
    (1, "NO POWER"): ["പൂർണ്ണ", "എല്ലാ വിളക്കും", "full power", "no power", "full outage"],
    (1, "NO POWER SINGLE PHASE"): ["സിംഗിൾ ഫേസ്", "സിങ്കിൾ ഫേസ്", "ഒരു ഫേസ്", "one phase", "single phase", "സിംഗിൾഫേസ്", "1 ഫേസ്"],
    (1, "NO POWER TWO PHASE"): ["ടൂ ഫേസ്", "രണ്ട് ഫേസ്", "two phase", "2 ഫേസ്", "ടുഫേസ്"],

    (2, "LINE LOW LYING"): ["താഴേക്ക് തൂങ്ങി", "താഴെ തൂങ്ങി", "താഴേക്ക്", "താഴെ", "low lying", "low lying line", "തൂങ്ങി നിൽക്കുന്നു", "തൂങ്ങിയിരിക്കുന്ന", "തൂങ്ങുന്നു", "wire low", "line low", "wire thazhe", "line thazhe", "തൂങ്ങി കിടക്കുന്നു"],
    (2, "SPARK ON LINE"): ["സ്പാർക്ക് പാറുന്നു", "ലൈനിൽ സ്പാർക്ക്", "സ്പാർക്ക്", "spark on line", "spark", "sparking"],
    (2, "TREE FELL ON LINE"): ["മരം ലൈനിൽ വീണ", "മരം വീണ", "വീണിട്ടുണ്ട്", "മരം വീഴ", "മരം തകർന്ന", "മരം പൊക്കിച്ച", "tree fell", "tree on line", "tree fallen"],
    (2, "LINE BUNCHED/SHORT CIRCUITED"): ["ബഞ്ച്ഡ്", "ബഞ്ച്ഡ്", "ബഞ്ചഡ്", "ബഞ്ചഡ്", "ലൈൻ ബഞ്ച്", "വയറുകൾ കൂട്ടി", "കൂട്ടി", "പിണഞ്ഞ", "ചോർച്ച", "ഷോർട്ട്", "തൊട്ടുപോയി", "bunched", "short circuit", "short circuited", "conductors touching"],
    (2, "SINGLE STRANDED CONDUCTOR/LINE ABOUT TO SNAP/BREAK"): ["ഒടിയാനായി", "പൊട്ടാനായി", "സ്ട്രാൻഡ്", "ഒറ്റ കമ്പി", "ഒറ്റ ചരട്", "snap", "stranded", "break", "about to snap"],
    (2, "TREE BRANCHES TOUCHING /CREEPERS LINE"): ["കമ്പള്ളി", "കമ്പള്ളികൾ", "വള്ളിച്ചെടി", "കൊമ്പുകൾ ലൈനിൽ തൊടുന്ന", "മരത്തിന്റെ കൊമ്പ്", "branches touching", "branch touching", "creepers", "creeper"],
    (2, "LINE DRAWN WITHOUT PRIOR CONSENT"): ["consent", "സമ്മതം"],

    (3, "POLE BROKEN"): ["ഒടിഞ്ഞ", "ഒടിയാനായി", "പൊട്ടി", "broken", "pole broken"],
    (3, "POLE LEANING /SLANTED"): ["ചരിഞ്ഞ", "ചരിയുക", "ലീനിങ്ങ്", "leaning", "slanted"],
    (3, "SPARK ON POLE"): ["സ്പാർക്ക്", "spark", "sparking"],
    (3, "POLE RUSTED"): ["ഇരുമ്പ", "റസ്റ്റ്", "രസ്റ്റ്", "rusted", "rust", "ദുർബല"],
    (3, "SECTION FUSE CARRIER MISSING"): ["ഫ്യൂസ് കാരിയർ", "fuse carrier", "കാരിയർ", "കാരിയെർ"],
    (3, "POLE ERECTED WITHOUT PRIOR CONSENT"): ["consent", "സമ്മതം"],

    (4, "SMOKE/FLAME FROM TRANSFORMER"): ["പുക", "തീ പിടിച്ച", "തീ ", "smoke", "flame", "കത്തുന്നു", "ഫയർ", "പുക ഉയരുന്നു"],
    (4, "SPARKING AT TERMINALS/FUSE"): ["സ്പാർക്ക്", "spark", "sparking", "പാറ്റിക്ക"],
    (4, "NO FUSE CARRIER/OPEN FUSE UNIT"): ["ഫ്യൂസ് യൂണിറ്റ്", "ഫ്യൂസ് കാരിയർ", "open fuse", "fuse unit", "തുറന്നു", "ഫ്യൂസ് ഇല്ല", "ഫ്യൂസ് മിസ്സിങ്ങ്", "ഫ്യൂസ് ഓപ്പൺ", "ഫ്യൂസ്", "fuse"],
    (4, "TRANSFORMER OIL LEAKAGE"): ["ഓയിൽ", "oil", "ലീക്ക്", "leak", "ചോരുന്ന", "ചോരുന്നു", "ഓയിൽ ചോർച്ച"],
    (4, "NO FENCING/SAFETY ISSUES"): ["ഫെൻസിങ്ങ്", "ഫെൻസ്", "fencing", "ചുറ്റുമതിൽ", "no fence", "fence", "സേഫ്റ്റി", "സുരക്ഷ"],
    (4, "TOUCHING/CREEPERS AT TRANSFORMER YARD"): ["കമ്പള്ളി", "മരം", "കൊമ്പ്", "വള്ളിച്ചെടി", "creeper", "creepers", "ചെടി", "തൊടുന്ന"],

    (5, "SERVICE WIRE DAMAGED/BROKEN"): ["ഒടിഞ്ഞ", "പൊട്ടി", "damaged", "broken", "പിഴിഞ്ഞ", "ബ്രോക്കൺ", "ഡാമേജ്", "odi poyi", "wire odi"],
    (5, "SERVICE WIRE LOOSE"): ["ഇളിഞ്ഞ", "ഇളക്", "ലൂസ്", "loose"],
    (5, "SERVICE WIRE LOW LYING"): ["താഴെ", "താഴേക്ക്", "തൂങ്ങി", "low lying"],
    (5, "GUY WIRE DAMAGED"): ["ഗയ്", "ഗൈ", "guy wire", "stay wire", "stay", "താങ്ങ് കമ്പി", "ഗൈവയർ"],
    (5, "S/W DRAWN  WITHOUT PRIOR CONSENT"): ["consent", "സമ്മതം"],

    (6, "LOW VOLTAGE"): ["കുറവ", "കുറഞ്ഞ", "ലോ വോൾട്ടേജ്", "low voltage", "വോൾട്ടേജ് പ്രഷർ", "ലൈറ്റ് മങ്ങ"],
    (6, "HIGH VOLTAGE"): ["കൂടുതല", "കൂടിയ", "കൂടിപ്പോയ", "ഹൈ വോൾട്ടേജ്", "high voltage", "ഏറിപ്പോയ"],
    (6, "VOLTAGE FLUCTUATION"): ["ഫ്ലക്ചുവേഷന", "ചാഞ്ചാട", "മാറിമാറി", "ഏറ്റക്കുറച്ച", "fluctuat", "മാറി കൂടുകയോ", "വോൾട്ടേജ് മാറുന്ന"],

    (7, "FREQUENT SUPPLY INTERRUPTION"): ["പവർ കടക്ക", "പവർ പോകുന്നു", "പവർ പോയി", "കറന്റ് പോകുന്നു", "കറന്റ് പോയി", "interruption", "supply", "ട്രിപ്പ്", "ട്രിപ്", "power cut", "പവർ ട്രിപ്പ്", "current cut", "current frequent", "frequent current"],
    (7, "FREQUENT LOW VOLTAGE"): ["വോൾട്ടേജ് കുറവ", "ലോ വോൾട്ടേജ്", "low voltage", "വോൾട്ടേജ് കുറയുന്ന", "വോൾട്ടേജ്"],

    (8, "METER BURNT"): ["കത്തി", "ബർന്ന്", "burnt", "burn", "പുക", "തീ"],
    (8, "METER TERMINAL LOOSE"): ["ടെർമിനൽ", "terminal"],
    (8, "FAULTY METER"): ["കേടായ", "കേടാണ്", "ഫോൾട്ടി", "faulty", "പ്രവർത്തിക്കുന്നില്ല", "ശരിയായി പ്രവർത്തിക്കുന്നില്ല", "മെറ്റർ"],
    (8, "METER DISPLAY DAMAGED"): ["ഡിസ്പ്ല", "display", "സ്ക്രീൻ", "ബ്ലാങ്ക്", "blank"],
    (8, "OVER READING"): ["ഓവർ റീഡിങ്ങ്", "ഓവർ റീഡിംഗ്", "over reading", "കൂടുതൽ റീഡിങ്ങ്", "കൂടുതൽ യൂണിറ്റ്", "ഓവർ"],

    (9, "STREET LIGHT NOT WORKING"): ["പ്രവർത്തിക്കുന്നില്ല", "കത്തുന്നില്ല", "കത്തിയില്ല", "ബന്ധിക്കുന്നില്ല", "not working", "work", "kathunilla", "kathunnilla", "kathiyilla"],
    (9, "STREET LIGHT LOOSE CONTACT /FLICKERING"): ["മിന്നി", "മിന്നിമിന്നുങ്ങുന്ന", "മിന്നുമാറി", "ലൂസ്", "loose", "flicker", "contact", "ലൂസ് കോൺടാക്റ്റ്"],
    (9, "STREET LIGHT NOT SWITCHED OFF"): ["പകൽ", "പകലും", "ദിവസവും", "കത്തിക്കൊണ്ടിരിക്കുന്നു", "off ആകുന്നില്ല", "not switched off", "കത്തിയിരിക്കുന്നു"],
    (9, "STREET LIGHT POSITION CHANGE"): ["സ്ഥാനം മാറ്റ", "സ്ഥാനം", "position change", "position", "സ്ഥലം മാറ്റ"],

    (12, "EXCESS BILL"): ["അധികം", "അധിക", "ബിൽ കൂടി", "എക്സെസ്", "excess", "high bill", "ഏറിയ", "ബിൽ പഞ്ഞ"],
    (12, "DELAY IN METER READING"): ["റീഡിങ്ങ് വൈകി", "റീഡിങ്ങ് നടക്കുന്നില്ല", "റീഡർ വന്നില്ല", "റീഡർ വരുന്നില്ല", "മീറ്റർ റീഡർ", "delay in meter reading", "reader delay", "ലെസ്സം", "എടുക്കാൻ വന്നില്ല", "റീഡർ", "റീഡിങ്ങ് ഡിലേ"],
    (12, "DOORLOCK BILL ISSUES"): ["ഡോർലോക്ക്", "ഡോർ ലോക്ക്", "doorlock", "door lock", "വാതിൽ അടഞ്ഞ", "വാതിൽ അടച്ച"],
    (12, "BILL DATE /METER READING DATE ISSUE"): ["തീയതി", "bill date", "date issue", "ഡേറ്റ്", "ഡ്യൂ ഡേറ്റ്", "ബിൽ ഡേറ്റ്"],
    (12, "SECURITY DEPOSIT REFUND"): ["സെക്യൂരിറ്റി", "security deposit", "deposit refund", "ഡിപ്പോസിറ്റ് റീഫണ്ട്", "ഡിപ്പോസിറ്റ് തിരികെ", "റീഫണ്ട്"],
    (12, "ACD ISSUES"): ["acd", "എസിഡി", "എ സി ഡി", "additional cash deposit", "അഡീഷണൽ ക്യാഷ്"],
    (12, "SOLAR BILLING ISSUE"): ["സോളാർ ബിൽ", "solar billing", "സോളാർ ബില്ല്", "നെറ്റ് മീറ്ററിങ്ങ്", "net metering", "solar"],
    (12, "INSPECTION/INTERIM BILL ISSUES"): ["ഇൻസ്പെക്ഷൻ", "ഇൻസ്പക്ഷൻ", "inspection", "interim bill", "inspection/interim", "ആസസ്മെന്റ്"],

    (13, "OWNERSHIP CHANGE"): ["ownership change", "ഉടമസ്ഥാവകാശം", "പുതിയ ഉടമ", "പേര് മാറ്റ", "പേര് മാറ്റാൻ", "പേര് മാറ്റുക", "യജമാനത"],
    (13, "CONNECTED LOAD CHANGE"): ["ലോഡ് കൂട്ട", "ലോഡ് കുറയ്ക്ക", "ലോഡ് മാറ്റ", "load change", "load കൂട്ട", "load കുറയ്ക്ക", "കണക്ടഡ് ലോഡ്", "കിലോവാട്ട്", "ലോഡ് ചേഞ്ച്"],
    (13, "TARIFF CHANGE"): ["ടാരിഫ് മാറ്റ", "ടാരിഫ് മാറ്റാൻ", "ടാരിഫ് മാറ്റുക", "tariff change", "ടാരിഫ് ചേഞ്ച്", "ടാരിഫ്", "tariff"],
    (13, "PHASE CONVERSION"): ["ഫേസ് കൺവേർഷൻ", "ത്രീ ഫേസിലേക്ക്", "ത്രീ ഫേസ്", "phase conversion", "സിംഗിൾ ഫേസിൽ നിന്ന്", "ഫേസ് മാറ്റ", "സിംഗിൾ ഫേസ്"],
    (13, "METER SHIFTING"): ["മീറ്റർ മാറ്റ", "മീറ്റർ ഷിഫ്റ്റ", "meter shifting", "മീറ്റർ സ്ഥലം", "മീറ്റർ മാറ്റാൻ", "മീറ്റർ മറ്റൊരു"],
    (13, "S/W REALIGNMENT/LT POLE SHIFTING"): ["realignment", "റീഅലൈൻമെന്റ്", "സർവീസ് വയർ മാറ്റ", "sw realignment", "എൽ ടി ലൈൻ", "lt line"],
    (13, "LT POLE/LINE SHIFTING - NON CONSUMER"): ["lt pole/line shifting - non consumer", "lt pole/line shifting", "നോൺ കൺസ്യൂമർ", "non consumer", "lt pole shifting - non consumer"],
    (13, "HT POLE SHIFTING - CONSUMER"): ["ht pole shifting - consumer", "ഹെച്ച് ടി പോൾ ഷിഫ്റ്റിങ്ങ് കൺസ്യൂമർ", "ht pole shifting - consumer"],
    (13, "HT POLE SHIFTING - NON CONSUMER"): ["ht pole shifting - non consumer", "നോൺ കൺസ്യൂമർ ht", "ഹെച്ച് ടി പോൾ ഷിഫ്റ്റിങ്ങ് നോൺ"],
    (13, "REQUEST RECONNECTION"): ["റീകണക്ഷൻ", "request reconnection", "reconnection", "വീണ്ടും കണക്ഷൻ", "ബാക്കി അടച്ച് കണക്ഷൻ"],
    (13, "TEMPORARY DISCONNECTION"): ["താൽക്കാലിക ഡിസ്കണക്ഷൻ", "താൽക്കാലികമായി ഡിസ്കണക്ട്", "ടെമ്പററി ഡിസ്കണക്ഷൻ", "temporary disconnection"],
    (13, "TEMPORARY EXTENSION"): ["ടെമ്പററി എക്സ്റ്റെൻഷൻ", "താൽക്കാലിക വിപുലീകരണം", "temporary extension"],
    (13, "INTERIM BILL"): ["ഇന്ററിം ബിൽ", "interim bill"],
    (13, "DISMANTLING"): ["ഡിസ്മാന്റ്ലിങ്ങ്", "dismantling", "നീക്കം ചെയ്യാൻ"],

    (16, "DELAY IN ISSUING FEASIBILITY"): ["ഫീസിബിലിറ്റി", "feasibility"],
    (16, "DELAY IN EFFECTING NET METER"): ["നെറ്റ് മീറ്റർ", "net meter", "നെറ്റ്മീറ്റർ"],
    (16, "REGISTRATION FEE REFUND"): ["രജിസ്ട്രേഷൻ ഫീസ്", "registration fee", "registraction fee", "റജിസ്ട്രേഷൻ ഫീസ്", "ഫീസ് റീഫണ്ട്", "റീഫണ്ട്", "refund"],
    (16, "INCENTIVE NOT RECEIVED"): ["സബ്സിഡി", "ഇൻസെന്റീവ്", "incentive"],

    (17, "DELAY IN NEW CONNECTION"): ["ന്യൂ കണക്ഷൻ", "പുതിയ കണക്ഷൻ", "new connection", "ലൈറ്റ് കണക്ഷൻ"],
    (17, "DELAY IN REQUEST FOR RECONNECTION"): ["റീകണക്ഷൻ", "reconnection"],
    (17, "DELAY IN REQUEST FOR DISCONNECTION"): ["ഡിസ്കണക്ഷൻ", "disconnection"],
    (17, "DELAY IN REQUEST FOR DISMANTLING"): ["ഡിസ്മാന്റ്ലിങ്ങ്", "dismantling"],
    (17, "DELAY IN METER SHIFTING"): ["മീറ്റർ ഷിഫ്റ്റ", "മീറ്റർ മാറ്റ", "meter shifting", "മീറ്ററിന്റെ മാറ്റം", "മീറ്റർ ഷിഫ്റ്റിങ്ങ്"],
    (17, "DELAY IN POWER FEASIBILITY"): ["പവർ ഫീസിബിലിറ്റി", "power feasibility", "ഫീസിബിലിറ്റി അനുമതി"],
    (17, "DELAY IN TARIFF CHANGE"): ["ടാരിഫ് മാറ്റ", "tariff change", "ടാരിഫ് ചേഞ്ച്", "ടാരിഫ്"],
    (17, "DELAY IN OWNERSHIP CHANGE"): ["ഉടമസ്ഥ", "ownership", "പേര് മാറ്റ"],
    (17, "DELAY IN CONNECTED LOAD CHANGE"): ["ലോഡ്", "load"],
    (17, "DELAY IN PHASE CHANGE"): ["ഫേസ് മാറ്റ", "phase change", "ഫേസ് കൺവേർഷൻ"],
    (17, "DELAY IN POLE SHIFTING"): ["പോൾ ഷിഫ്റ്റ", "പോൾ മാറ്റ", "pole shifting", "പോൾ ഷിഫ്റ്റിങ്ങ്"],
    (17, "DELAY IN TEMPORARY EXTENSION"): ["ടെമ്പററി എക്സ്റ്റെൻഷൻ", "temporary extension", "വിപുലീകരണം"],
    (17, "REQUESTED FOR PHYSICAL DOCUMENTS"): ["physical documents", "ഫിസിക്കൽ ഡോക്യുമെന്റ്", "യഥാർത്ഥ രേഖ", "ഫിസിക്കൽ ഡോക്യുമെന്റുകൾ", "ഫിസിക്കൽ"],

    (18, "THEFT FROM LINE"): ["ലൈനിൽ നിന്ന്", "മെയിൻ ലൈനിൽ നിന്ന്", "main line", "from line", "ഹുക്ക്", "hook", "നേരിട്ട് ലൈൻ", "ലൈനിൽ", "വയറിൽ നിന്ന്", "വയറിൽ മോഷണം"],
    (18, "THEFT FROM METER"): ["മീറ്ററിൽ നിന്ന്", "മീറ്റർ", "meter", "ബൈപ്പാസ്", "bypass", "ടാംപർ", "മീറ്ററിനോട്"],
    (18, "TARIFF MISUSE"): ["ടാരിഫ്", "tariff", "കച്ചവടം", "ഡോമസ്റ്റിക് ടാരിഫിൽ", "ഷോപ്പ്", "ടാരിഫ് ഉപയോഗ"],
    (18, "UNAUTHORISED CONNECTED LOAD"): ["unauthorised connected load", "unauthorized connected load", "അനധികൃത ലോഡ്", "ലോഡ്", "load", "അനുമതിയില്ലാതെ"],

    (19, "MISCONDUCT - AE AND BELOW"): ["ae and below", "assistant engineer", "ആസിസ്റ്റന്റ് എഞ്ചിനീയർ", "അസിസ്റ്റന്റ് എഞ്ചിനീയർ", "assistant engineers", "എസ് ഈ", "എഞ്ചിനീയറ", "എഞ്ചിനീയർ"],
    (19, "MISCONDUCT - AEE AND ABOVE"): ["aee and above", "aee", "executive engineer", "assistant executive engineer", "ആസിസ്റ്റന്റ് എക്സിക്യൂട്ടീവ്", "അസിസ്റ്റന്റ് എക്സിക്യൂട്ടീവ്", "എക്സിക്യൂട്ടീവ്", "executive", "aee rank"],
}


def match_subcategory_from_candidates(text: str, candidates: list[dict]) -> tuple[dict | None, float, list[dict]]:
    """Match user's Malayalam/English text against official subcategories in candidates."""
    raw = (text or "").strip()
    k = ml_key(raw)
    t_norm = _norm(raw)
    if not candidates:
        return None, 0.0, []
    if len(candidates) == 1:
        return candidates[0], 1.0, [candidates[0]]

    # 0. Exact official subcategory string (with or without chandrakkala diff) -> strongest
    best_exact_len = 0
    best_exact: list[dict] = []
    for sub in candidates:
        if sub["is_placeholder"]:
            continue
        en_norm = _norm(sub["name_en"])
        en_k = ml_key(sub["name_en"])
        if len(en_norm) >= 4 and (en_norm in t_norm or en_k in k):
            ln = len(en_norm)
            if ln > best_exact_len:
                best_exact_len = ln
                best_exact = [sub]
            elif ln == best_exact_len:
                best_exact.append(sub)
    # For NO POWER: do not let bare 'NO POWER' beat 'NO POWER SINGLE PHASE' (longest wins already).
    if len(best_exact) == 1:
        return best_exact[0], 0.99, best_exact

    # Explicit voltage fluctuation stems must beat HIGH VOLTAGE generic word
    if candidates and candidates[0].get("category_ordinal") == 6:
        if any(w in k for w in ("ഫ്ലക്ചുവേഷൻ", "ചാഞ്ചാടി", "മാറിമാറി", "fluctuat", "ഏറ്റക്കുറച്ചിൽ", "കൂടിയും കുറയുക", "ഏറ്റക്കുറച്ചില്")):
            for cand in candidates:
                if cand["display_name_en"] == "VOLTAGE FLUCTUATION":
                    return cand, 0.96, [cand]

    # 1. Keyword scoring on ml_key(text)
    cat_ord = candidates[0].get("category_ordinal")
    scored: list[tuple[float, dict]] = []
    for sub in candidates:
        score = 0.0
        kws = SUB_KW_CLEAN.get((cat_ord, sub["display_name_en"]), [])
        is_excluded_sub = ("WITHOUT PRIOR CONSENT" in sub["name_en"] or sub["display_name_en"] == "STREET LIGHT POSITION CHANGE")
        # Solar "DELAY IN ..." subs must NEVER match from bare topic words (e.g. "net meter") — require delay wording:
        if cat_ord == 16 and sub["display_name_en"].startswith("DELAY IN"):
            delay_markers = ("വൈകി", "വൈകുന്ന", "വൈകല്യ", "വൈകിയ", "ലഭിച്ചിട്ടില്ല", "കിട്ടിയില്ല", "ലഭ്യമാക്കിയിട്ടില്ല", "നൽകിയിട്ടില്ല", "ഇതുവരെ", "delay", "delayed", "pending")
            if not any(d in k or d in t_norm for d in delay_markers):
                score = 0.0
                scored.append((score, sub))
                continue
        for kw in kws:
            kk = ml_key(kw)
            if len(kk) >= 2 and kk in k:
                # Multi-word phrases carry much higher weight than single words
                base = 16.0 if (" " in kk.strip()) else 10.0
                w = base + min(len(kk), 20) * 0.5
                score += w
        # Penalise consent/position-change subcats unless user explicitly says consent or position:
        if is_excluded_sub and not any(w in k for w in (ml_key("സമ്മതം"), "consent", ml_key("സ്ഥാനം"), "position")):
            score = 0.0
        # Penalise LINE consent if 'പോൾ' context only? handled by deterministic consent branch.
        scored.append((score, sub))

    for idx, (sc, sub_d) in enumerate(scored):
        if sub_d["display_name_en"] == "MISCONDUCT - AE AND BELOW" and ("executive" in k or "എക്സിക്യൂട്ടീവ്" in k or "aee" in k):
            scored[idx] = (0.0, sub_d)
        if sub_d["display_name_en"] == "MISCONDUCT - AEE AND ABOVE" and ("ae and below" in t_norm or ("ആസിസ്റ്റന്റ് എഞ്ചിനീയർ" in ml_key(raw) or "assistant engineer" in t_norm and "executive" not in t_norm)):
            if "executive" not in t_norm and "aee" not in t_norm:
                scored[idx] = (sc * 0.3, sub_d)
    scored.sort(key=lambda x: -x[0])
    top_score = scored[0][0]
    if top_score <= 0:
        return None, 0.0, [s for _, s in scored[:6]]

    second_score = scored[1][0] if len(scored) > 1 else 0.0
    margin = top_score - second_score

    # Confident unique leader
    if margin >= 6 or (second_score == 0 and top_score >= 10):
        conf = min(0.98, 0.72 + top_score / 120.0)
        if margin >= 12 or second_score == 0:
            conf = min(0.98, conf + 0.12)
        return scored[0][1], conf, [s for sc, s in scored if sc >= top_score * 0.4][:4]

    # Near tie between 2+ subcategories -> ask follow-up choice
    contenders = [s for sc, s in scored if sc >= top_score * 0.7 and sc > 0][:5]
    return None, 0.45, contenders


def score_categories(text: str) -> list[tuple[int, float, list[str]]]:
    t_low = (text or "").lower()
    k = ml_key(text)
    scores: dict[int, float] = {}
    for cat_ord, sigs in CATEGORY_SIGNALS.items():
        sc = 0.0
        for phrase, w in sigs:
            if w <= 0:
                continue
            # Check both raw lowercase (great for Latin phrases with spaces) and ml_key (sandhi robust)
            pk = ml_key(phrase)
            if phrase.lower() in t_low or (pk and pk in k):
                # Avoid double counting — one weight per phrase
                sc += w
        scores[cat_ord] = sc

    # Also reward subcategory keyword hits gently as category evidence (very helpful for Malayalam inflections!)
    for (cat_ord, sub_clean), kws in SUB_KW_CLEAN.items():
        bonus = 0.0
        for kw in kws:
            kk = ml_key(kw)
            if len(kk) >= 3 and kk in k:
                bonus += 8.0
        # Cap category sub-signal bonus so specific signals still dominate
        scores[cat_ord] = scores.get(cat_ord, 0) + min(bonus, 28.0)

    score_map = dict(scores)

    # --- Cross-category disambiguation rules ---
    # Consent subtypes belong to specific categories
    if is_consent_phrase(t_low):
        if "പോൾ" in t_low or "pole" in t_low:
            score_map[3] = max(score_map.get(3, 0), 0) + 200
        elif "സർവീസ്" in t_low or "service" in t_low or "s/w" in t_low:
            score_map[5] = score_map.get(5, 0) + 200
        else:
            score_map[2] = score_map.get(2, 0) + 200

    # Transformer dominates generic spark/fuse/etc.
    if score_map.get(4, 0) >= 20 and any(w in t_low for w in ("ട്രാൻസ്ഫോർമർ", "transformer", "ട്രാൻസ്ഫോമർ", "ട്രാൻസ് ഫോർമർ")):
        score_map[4] += 35
        score_map[3] = max(0, score_map.get(3, 0) - 40)
        score_map[2] = max(0, score_map.get(2, 0) - 20)
        score_map[6] = max(0, score_map.get(6, 0) - 20)

    # Billing vs METER hardware
    has_bill = any(w in t_low for w in ("ബിൽ", "ബില്ല്", "ബില്ലിംഗ്", "billing", "bill "))
    if has_bill:
        score_map[12] = score_map.get(12, 0) + 35
        if not any(x in t_low for x in ("മീറ്റർ കത്തി", "മീറ്റർ കത്തിപ്പോയി")):
            score_map[8] = max(0, score_map.get(8, 0) - 45)
        if any(w in t_low for w in ("റീഡിങ്ങ്", "റീഡർ", "മീറ്റർ")):
            score_map[12] += 20
            score_map[8] = max(0, score_map.get(8, 0) - 20)

    # Streetlight overrides NO POWER ('തെരുവ് വിളക്ക് കത്തുന്നില്ല' etc.)
    if any(w in t_low for w in ("തെരുവ് വിളക്ക്", "തെരുവ് വിളക്കു", "സ്ട്രീറ്റ് ലൈറ്റ്", "street light", "streetlight", "സ്ട്രീറ്റ്‌ലൈറ്റ്")):
        score_map[9] = score_map.get(9, 0) + 35
        score_map[1] = max(0, score_map.get(1, 0) - 30)

    # Solar billing -> cat 12; solar non-bill grievances -> cat 16
    if any(kw in t_low for kw in ("സോളാർ ബിൽ", "solar billing", "സോളാർ ബില്ല്", "സോളർ ബിൽ")):
        score_map[12] = score_map.get(12, 0) + 50
        score_map[16] = max(0, score_map.get(16, 0) - 30)

    # Delay on service requests -> cat 17, except solar delays -> cat 16
    delay_words = ["വൈകി", "വൈകുന്ന", "താമസം", "വൈകല്യം", "ലഭിക്കാതെ", "ലഭിക്കുന്നില്ല", "delay", "ഇതുവരെ ലഭിച്ചില്ല", "നൽകിയില്ല", "കിട്ടിയില്ല", "ലഭിച്ചിട്ടില്ല", "ലഭിക്കാത്ത"]
    service_words = [
        "ന്യൂ കണക്ഷൻ", "പുതിയ കണക്ഷൻ", "new connection", "മീറ്റർ മാറ്റ", "മീറ്റർ ഷിഫ്റ്റ", "meter shifting",
        "ടാരിഫ്", "tariff", "ഉടമസ്ഥ", "ownership", "ലോഡ്", "load", "ഫേസ് മാറ്റ", "ഫേസ് കൺവേർഷൻ", "phase",
        "പോൾ ഷിഫ്റ്റ", "പോൾ മാറ്റ", "pole shifting", "റീകണക്ഷൻ", "reconnection", "ഡിസ്കണക്ഷൻ", "disconnection",
        "ഡിസ്മാന്റ്ലിങ്ങ്", "dismantling", "ടെമ്പററി എക്സ്റ്റെൻഷൻ", "temporary extension", "വിപുലീകരണം",
        "പവർ ഫീസിബിലിറ്റി", "power feasibility", "അപേക്ഷ", "application", "സർവീസ് റിക്വസ്റ്റ്", "service request",
        "ഗ്രീവൻസ്", "ഗ്രിവൻസ്", "ഡിലേ",
    ]
    is_solar_g = any(w in t_low for w in ("സോളാർ", "solar", "സോളർ", "solar"))
    has_delay = any(ml_key(w) in ml_key(text) for w in delay_words)
    has_svc = any(w in t_low for w in service_words)
    # Meter display / burnt not delay unless explicit delay words
    if has_delay and (has_svc or "ഫിസിക്കൽ ഡോക്യുമെന്റ്" in t_low or "physical documents" in t_low or "ഫിസിക്കൽ" in t_low):
        if is_solar_g:
            score_map[16] = score_map.get(16, 0) + 45
            score_map[17] = max(0, score_map.get(17, 0) - 45)
        else:
            score_map[17] = score_map.get(17, 0) + 65
            score_map[13] = max(0, score_map.get(13, 0) - 40)
            score_map[14] = max(0, score_map.get(14, 0) - 60)
            score_map[8] = max(0, score_map.get(8, 0) - 50)

    # Physical documents requested explicitly -> Grievance on service request (#17)
    if any(w in t_low for w in ("requested for physical documents", "ഫിസിക്കൽ ഡോക്യുമെന്റുകൾ", "ഫിസിക്കൽ ഡോക്യുമെന്റ്")):
        score_map[17] = score_map.get(17, 0) + 50

    # SADS specific keywords when not delay
    if not has_delay:
        if any(w in t_low for w in ("സർവീസ് അറ്റ് ഡോർസ്റ്റെപ്സ്", "service at doorsteps", "service at doorstep", "സർവീസ് അറ്റ് ഡോർസ്റ്റെപ്പ്")):
            score_map[13] = score_map.get(13, 0) + 45
            if not ("ന്യൂ കണക്ഷൻ" in t_low or "പുതിയ കണക്ഷൻ" in t_low):
                score_map[14] = max(0, score_map.get(14, 0) - 15)
        # Explicit SADS action verbs (മാറ്റാൻ അപേക്ഷ / ലോഡ് കൂട്ടാൻ / ടാരിഫ് മാറ്റാൻ) vs NO POWER frequency confusion
        if any(w in t_low for w in ("ടാരിഫ് മാറ്റ", "ടാരിഫ് ചേഞ്ച്", "tariff change", "ലോഡ് കൂട്ട", "load change", "പോൾ ഷിഫ്റ്റ", "മീറ്റർ ഷിഫ്റ്റ", "മീറ്റർ മാറ്റാൻ", "പേര് മാറ്റാൻ", "പേര് മാറ്റുക", "phase conversion", "ഫേസ് കൺവേർഷൻ")):
            score_map[13] = score_map.get(13, 0) + 35
            score_map[6] = max(0, score_map.get(6, 0) - 10)
            if "ന്യൂ" not in t_low and "പുതിയ" not in t_low:
                score_map[14] = max(0, score_map.get(14, 0) - 20)

    # Theft & misconduct
    if any(w in t_low for w in ("മോഷണം", "മോഷ്ടിക്കുന്നു", "മോഷ്ടിക്കുന്നത്", "theft", "മീറ്റർ ടാംപർ", "മീറ്റർ ബൈപ്പാസ്", "tariff misuse", "unauthorised connected load", "unauthorized connected load", "അനധികൃത ലോഡ്")):
        score_map[18] = score_map.get(18, 0) + 45
        if "consent" not in t_low and "സമ്മതം കൂടാതെ" not in t_low:
            score_map[8] = max(0, score_map.get(8, 0) - 30)
    if any(w in t_low for w in ("മിസ്കണ്ടക്ട്", "misconduct", "ലഞ്ചം", "കൈക്കൂലി", "പെരുമാറ്റക്കേട്", "പെരുമാറ്റം", "കുമ്മി")):
        if any(w in t_low for w in ("ജീവനക്കാര", "ഓഫീസ്", "സ്റ്റാഫ്", "misconduct", "മിസ്കണ്ടക്ട്", "employee", "ലഞ്ചം", "കൈക്കൂലി", "എഞ്ചിനീയർ")):
            score_map[19] = score_map.get(19, 0) + 50

    # Data correction
    if any(w in t_low for w in ("തിരുത്ത", "തെറ്റായി", "തെറ്റ്", "spelling", "കറക്ഷൻ", "correction", "register mobile", "റജിസ്റ്റർ ചെയ്യാൻ ഔദ്യോഗിക", "രജിസ്റ്റർ ചെയ്ത മൊബൈൽ")):
        if any(w in t_low for w in ("പേര്", "നാമം", "വിലാസം", "അഡ്രസ്", "address", "name", "മൊബൈൽ", "ഫോൺ", "data", "ഡാറ്റ", "പിൻകോഡ്", "അക്ഷരങ്ങൾ")):
            score_map[15] = score_map.get(15, 0) + 60
            score_map[13] = max(0, score_map.get(13, 0) - 35)
            score_map[12] = max(0, score_map.get(12, 0) - 20)

    # Frequent interruption (cat 7) outranks simple no power (cat 1)
    if any(w in t_low for w in ("പതിവായി", "അടിക്കടി", "ഇടയ്ക്കിടെ", "വീണ്ടും വീണ്ടും", "frequent", "ഫ്രീക്വൻ്റ്", "ഫ്രീക്വണ്ട്")) and any(w in t_low for w in ("കറന്റ്", "പവർ", "വൈദ്യുതി", "വോൾട്ടേജ്", "power", "voltage", "ഇന്ററപ്ഷൻ")):
        score_map[7] = score_map.get(7, 0) + 50
        score_map[1] = max(0, score_map.get(1, 0) - 40)
        if "വോൾട്ടേജ്" in t_low and "പതിവായി" in t_low and "പവർ കടക്ക" not in t_low and "പവർ പോയി" not in t_low:
            # If voltage repeatedly drops -> could be cat 7 FREQUENT LOW VOLTAGE (official WSS!) which is expected here
            score_map[6] = max(0, score_map.get(6, 0) - 45)

    # Single / Two phase explicit -> NO POWER category
    if any(w in t_low for w in ("ഒരു ഫേസ്", "രണ്ട് ഫേസ്", "single phase", "two phase", "സിംഗിൾ ഫേസ്")) and any(w in t_low for w in ("പോയി", "പോയിട്ട്", "കറന്റ് ഇല്ല", "പവർ ഇല്ല", "ഇല്ല", "off", "പ്രശ്നം")):
        if "മാറ്റ" not in t_low and "അപേക്ഷ" not in t_low and "conversion" not in t_low:
            score_map[1] = score_map.get(1, 0) + 30

    # LINE low lying / spark / tree explicit beats general cat 1 (when power not explicit or line hazard words strong)
    if "മരം" in t_low and any(w in t_low for w in ("വീണു", "വീണിട്ട", "വീണ്", "വീഴ")):
        score_map[2] = score_map.get(2, 0) + 40

    return sorted([(o, sc, []) for o, sc in score_map.items()], key=lambda x: -x[1])


def classify(text: str, tax: dict) -> dict[str, Any]:
    """Classify free Malayalam/English/Manglish text into category & subcategory."""
    t_low = (text or "").lower()
    emergency_kw = detect_emergency(text) or mentions_injury_or_active_risk(text)

    # Explicit position change on streetlight (Out of scope -> inform & redirect)
    if ("സ്ഥാനം" in t_low or "position" in t_low) and any(w in t_low for w in ("തെരുവ് വിളക്ക്", "വിളക്ക്", "street light", "position change")) and "മാറ്റ" in t_low:
        cat9 = tax["cats_by_ordinal"][9]
        sub9 = next(s for s in tax["subs_by_cat"][cat9["id"]] if s["display_name_en"] == "STREET LIGHT POSITION CHANGE")
        return {
            "category": cat9, "subcategory": sub9, "confidence": 0.99, "ambiguous": False,
            "candidates": [cat9], "emergency": False, "prefilled_slots": {},
        }

    # Consent-excluded specific routes (Sheet 2 exact strings)
    if is_consent_phrase(t_low):
        target_cat_ord = 2
        if "പോൾ" in t_low or "pole" in t_low:
            target_cat_ord = 3
        elif "സർവീസ്" in t_low or "service" in t_low or "s/w" in t_low:
            target_cat_ord = 5
        tc = tax["cats_by_ordinal"][target_cat_ord]
        tsub = next(s for s in tax["subs_by_cat"][tc["id"]] if "CONSENT" in s["name_en"])
        return {
            "category": tc, "subcategory": tsub, "confidence": 0.99, "ambiguous": False,
            "candidates": [tc], "emergency": False, "prefilled_slots": {},
        }

    ranked = score_categories(text)
    cats_ord = tax["cats_by_ordinal"]
    cat_results = []
    for ord_, sc, _ in ranked:
        c = cats_ord[ord_]
        cat_results.append((c, sc, []))

    # If explicit HAZARD category phrase used and nobody injured -> keep #11 so non-immediate hazard report can be logged in DB
    explicit_hazard_11 = ("hazard/accident related" in t_low) or (any(w in t_low for w in ("ഹസാർഡ്", "ഹസ്സാർഡ്", "hazard report", "അപകട സാധ്യത റിപ്പോർട്ട്")) and not mentions_injury_or_active_risk(text))

    # Emergency safety override for cat 10 keywords:
    if emergency_kw and not (explicit_hazard_11 and mentions_no_one_at_risk(t_low)):
        cat10 = cats_ord[10]
        sub10 = next(s for s in tax["subs_by_cat"][cat10["id"]] if s["is_placeholder"])
        return {
            "category": cat10, "subcategory": sub10, "confidence": 0.99, "ambiguous": False,
            "candidates": [cat10], "emergency": True, "prefilled_slots": {},
        }

    top_cat, top_score, _ = cat_results[0]
    second_score = cat_results[1][1] if len(cat_results) > 1 else 0.0

    # If category score is low or two different handler groups tie closely -> ask category clarification
    same_group_low_risk = (
        (top_cat["handler_type"] == cat_results[1][0]["handler_type"] == "direct")
        if len(cat_results) > 1 else False
    )
    need_cat_clarify = (top_score < 10) or (second_score >= 20 and (top_score - second_score) < 8 and not same_group_low_risk)
    if need_cat_clarify:
        cand_cats = [c for c, sc, _ in cat_results if sc > 0][:4]
        if not cand_cats:
            cand_cats = [c for c, _, _ in cat_results[:5]]
        return {
            "category": None if top_score < 10 else top_cat,
            "subcategory": None, "confidence": min(0.5, top_score / 40.0),
            "ambiguous": True, "reason": "need_category_choice",
            "candidates": cand_cats,
            "emergency": emergency_kw,
            "prefilled_slots": {},
        }

    subs = tax["subs_by_cat"][top_cat["id"]]
    placeholders = [s for s in subs if s["is_placeholder"]]
    if placeholders:
        sub = placeholders[0]
        return {
            "category": top_cat, "subcategory": sub,
            "confidence": min(0.98, 0.7 + top_score / 150.0),
            "ambiguous": False, "need_subcategory_choice": False,
            "candidates": [top_cat],
            "emergency": bool(emergency_kw or top_cat["ordinal"] == 10),
            "prefilled_slots": _prefill_slots(top_cat, sub, text),
        }

    # Special convenience: NO POWER generic if specific single/two-phase words NOT present -> NO POWER subcategory
    if top_cat["ordinal"] == 1:
        # Check specific phases first
        sub_phase, _, _ = match_subcategory_from_candidates(text, subs)
        phase_sub = next(s for s in subs if s["display_name_en"] == "NO POWER")
        matched_specific = None
        for s in subs:
            if s["display_name_en"] != "NO POWER" and _sub_matches_keywords(text, s["category_ordinal"], s["display_name_en"]):
                matched_specific = s
                break
        chosen = matched_specific or phase_sub
        return {
            "category": top_cat, "subcategory": chosen,
            "confidence": 0.92, "ambiguous": False, "need_subcategory_choice": False,
            "candidates": [top_cat], "emergency": False,
            "prefilled_slots": _prefill_slots(top_cat, chosen, text),
        }

    sub, s_conf, s_contenders = match_subcategory_from_candidates(text, subs)
    if sub is not None and s_conf >= 0.70:
        return {
            "category": top_cat, "subcategory": sub,
            "confidence": min(0.98, (min(1.0, top_score / 45.0) + s_conf) / 2),
            "ambiguous": False, "need_subcategory_choice": False,
            "candidates": [top_cat],
            "emergency": bool(emergency_kw or top_cat["ordinal"] == 10),
            "sub_contenders": s_contenders,
            "prefilled_slots": _prefill_slots(top_cat, sub, text),
        }

    return {
        "category": top_cat, "subcategory": None,
        "confidence": min(0.85, top_score / 40.0),
        "ambiguous": False, "need_subcategory_choice": True,
        "sub_candidates": [s for s in subs if not s["is_placeholder"]],
        "candidates": [top_cat],
        "emergency": bool(emergency_kw or top_cat["ordinal"] == 10),
        "prefilled_slots": _prefill_slots(top_cat, None, text),
    }


def _sub_matches_keywords(text: str, cat_ord: int, sub_clean: str) -> bool:
    k = ml_key(text)
    kws = SUB_KW_CLEAN.get((cat_ord, sub_clean), [])
    for kw in kws:
        kk = ml_key(kw)
        if len(kk) >= 3 and kk in k:
            return True
    return False



def _prefill_slots(cat: dict, sub: dict | None, text: str) -> dict[str, str]:
    """Extract info caller ALREADY provided so the state machine never asks it again."""
    out: dict[str, str] = {}
    handler = cat["handler_type"]
    effective_handler = handler
    if sub is not None and sub["tier"].startswith("Out of scope"):
        effective_handler = "guidance_only"

    if effective_handler == "direct":
        for slot in ("outage_scope", "wire_condition", "since_when", "neighbours_affected", "frequency_pattern", "symptom_details"):
            val = extract_slot_answer(slot, text)
            if val:
                out[slot] = val
        if cat["ordinal"] == 8 and sub is not None:
            out["symptom_details"] = f"{sub['display_name_en']} — " + text.strip()[:120]
        if cat["ordinal"] == 1:
            for k in ("symptom_details", "wire_condition", "since_when", "frequency_pattern"):
                out.pop(k, None)
    elif effective_handler == "public_report" or cat["ordinal"] == 11:
        loc = extract_slot_answer("location", text)
        if loc:
            out["location"] = loc
        lm = extract_landmark(text)
        if lm:
            out["landmark"] = lm
    return out




def extract_landmark(text: str) -> str:
    t = text or ""
    import re
    m = re.search(r"(?:near|അടുത്ത്|സമീപം|ഒപ്പം)\s+([\w\u0d00-\u0d7f\s]{2,35})", t, flags=re.IGNORECASE)
    if m:
        return m.group(1).strip()[:60]
    return ""


def match_office(text: str, offices: list[dict]) -> int | None:
    """Deterministically match a fictional office id from location text keywords. Never random."""
    t = (text or "").lower()
    if not t:
        return None
    # Import keyword table from seed module (kept static)
    from .seed import FICTIONAL_OFFICES
    scores = {off["code"]: 0 for off in FICTIONAL_OFFICES}
    for off in FICTIONAL_OFFICES:
        for kw in off["area_keywords"]:
            if kw.lower() in t:
                scores[off["code"]] += len(kw)
        # Also match office name tokens like 'Thalassery North' or code 'FIC-01'
        if off["code"].lower() in t:
            scores[off["code"]] += 50
        name_part = off["name"].replace("FICTIONAL - ", "").replace(" Demo Section", "")
        if name_part.lower() in t:
            scores[off["code"]] += 40
    best = sorted(scores.items(), key=lambda kv: -kv[1])
    if best and best[0][1] > 0:
        if len(best) == 1 or best[0][1] > best[1][1]:
            code = best[0][0]
            for o in offices:
                if o["code"] == code:
                    return o["id"]
    # Explicit office number like 'ഓഫീസ് 2' or 'office 3'
    import re
    m = re.search(r"(?:office|ഓഫീസ്|സെക്ഷൻ)\s*(\d)", t)
    if m:
        idx = int(m.group(1))
        for o in offices:
            if o["code"] == f"FIC-{idx:02d}":
                return o["id"]
    return None
