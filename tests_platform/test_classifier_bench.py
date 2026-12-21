"""112-case Malayalam + Manglish (code-mixed) classifier benchmark tests.

Covers all 19 official categories, the 87 named WSS subcategories / consent exclusions,
generic Billing/SADS/Solar/Grievance/Theft/Misconduct cases that MUST ask exact subtype
(expected sub is None) and cat-10 emergencies.
"""

from __future__ import annotations

import unittest

from kseb_platform.classifier import classify, load_taxonomy
from kseb_platform.schema import connect
from kseb_platform.seed import bootstrap_database
import tempfile
from pathlib import Path

CASES_112 = [
    (1, 'NO POWER', 'സർ, നമ്മുടെ വീട്ടിൽ മുഴുവൻ പവർ ഇല്ല, കറന്റ് കിട്ടുന്നില്ല'),
    (1, 'NO POWER SINGLE PHASE', 'വീട്ടിൽ ഒരു ഫേസ് മാത്രം പോയിട്ട്, സിംഗിൾ ഫേസ് പ്രശ്നം ആണ്'),
    (1, 'NO POWER TWO PHASE', 'ടൂ ഫേസ് പോയിട്ട്, രണ്ട് ഫേസ് കറന്റ് ഇല്ല'),
    (1, 'NO POWER', 'ഞങ്ങളുടെ ഏരിയയിൽ കറന്റില്ല അതെന്ന്'),
    (1, 'NO POWER', 'നമ്മുടെ വീട്ടിൽ കറന്റില്ല'),
    (2, 'SPARK ON LINE', 'തലശ്ശേരി റോഡിൽ മെയിൻ ലൈനിൽ സ്പാർക്ക് പാറുന്നു'),
    (2, 'LINE LOW LYING', 'റോഡിലെ കമ്പി താഴേക്ക് തൂങ്ങി നിൽക്കുന്നു, നടക്കാൻ പേടിയാണ്'),
    (2, 'TREE FELL ON LINE', 'മഴക്കെടുതിയിൽ മരം ലൈനിൽ വീണിട്ടുണ്ട്'),
    (2, 'LINE BUNCHED/SHORT CIRCUITED', 'വയറുകൾ കൂട്ടിയിട്ട് ചോർച്ച ഉണ്ടാകുന്നത് പോലെ ഷോർട്ട് സർക്യൂട്ട്'),
    (2, 'LINE DRAWN WITHOUT PRIOR CONSENT', 'ഞങ്ങളുടെ സ്ഥലത്തിലൂടെ സമ്മതം കൂടാതെ വലിച്ച line drawn without prior consent പരാതിയാണ്'),
    (3, 'POLE BROKEN', 'പാടത്ത് വൈദ്യുതി പോൾ ഒടിഞ്ഞിട്ടുണ്ട്, റോഡിന് അടുത്താണ്'),
    (3, 'POLE LEANING /SLANTED', 'ഞങ്ങളുടെ തെരുവിലെ പോൾ ചരിഞ്ഞുകിടക്കുന്നു'),
    (3, 'SPARK ON POLE', 'പോളിൽ സ്പാർക്ക് ഉണ്ടാകുന്നു, ഉടൻ നോക്കണം'),
    (3, 'POLE RUSTED', 'റോഡരികിലെ പോൾ ഇരുമ്പിൽ പഴക്കം ആയിട്ട് കേട്'),
    (3, 'POLE ERECTED WITHOUT PRIOR CONSENT', 'അനുമതി ഇല്ലാതെ പോൾ നടപ്പുചെയ്തിട്ടുണ്ട്, സമ്മതം കൂടാതെ പോൾ പൊളിച്ചു'),
    (4, 'SMOKE/FLAME FROM TRANSFORMER', 'ട്രാൻസ്ഫോർമറിൽ നിന്ന് പുക വരുന്നു, തീ പിടിച്ചിരിക്കുന്നത് പോലെയാണ്'),
    (4, 'SPARKING AT TERMINALS/FUSE', 'ട്രാൻസ്ഫോർമറിന്റെ ടെർമിനലിൽ സ്പാർക്ക് ആവുന്നുണ്ട്'),
    (4, 'TRANSFORMER OIL LEAKAGE', 'ട്രാൻസ്ഫോർമറിൽ ഓയിൽ ചോരുന്നത് കാണുന്നു'),
    (4, 'NO FENCING/SAFETY ISSUES', 'ട്രാൻസ്ഫോർമർ യാർഡിൽ ഫെൻസിങ്ങ് ഇല്ല, കുട്ടികൾ പോകുന്നുണ്ട്'),
    (4, None, 'ട്രാൻസ്ഫോർമർ അപകടം പറ്റിയിട്ടുണ്ട്'),
    (5, 'SERVICE WIRE DAMAGED/BROKEN', 'ഞങ്ങളുടെ വീട്ടിലേക്കുള്ള സർവീസ് വയർ ഒടിഞ്ഞിട്ടുണ്ട്'),
    (5, 'SERVICE WIRE LOOSE', 'സർവീസ് വയർ ഇളിഞ്ഞു നിൽക്കുന്നു, പേടിയാണ്'),
    (5, 'SERVICE WIRE LOW LYING', 'വീട്ടിലേക്കുള്ള സർവീസ് വയർ താഴേക്ക് തൂങ്ങിയിരിക്കുന്നു'),
    (5, 'GUY WIRE DAMAGED', 'പോളിലെ ഗയ് വയർ അല്ലെങ്കിൽ താങ്ങ് കമ്പി കേടായി'),
    (5, 'S/W DRAWN WITHOUT PRIOR CONSENT', 'സമ്മതം കൂടാതെ വലിച്ച സർവീസ് വയർ ഏത് പോളിൽ നിന്നാണ് അറിയാനാണ്'),
    (6, 'LOW VOLTAGE', 'വീട്ടിൽ വോൾട്ടേജ് കുറവാണ്, ലൈറ്റ് മങ്ങി കത്തുന്നു'),
    (6, 'HIGH VOLTAGE', 'ഞങ്ങളുടെ പ്രദേശത്ത് വോൾട്ടേജ് കൂടുതലാണ്, ലാമ്പ് പൊട്ടുന്നു'),
    (6, 'VOLTAGE FLUCTUATION', 'വോൾട്ടേജ് കൂടിയും കുറയുകയും ചെയ്യുന്നു, ഫ്ലക്ചുവേഷൻ ഉണ്ട്'),
    (6, None, 'വോൾട്ടേജ് പ്രശ്നമുണ്ട്'),
    (6, 'LOW VOLTAGE', 'low voltage വന്ന് ഫാനും ടിവിയും പോകുന്നില്ല'),
    (7, 'FREQUENT SUPPLY INTERRUPTION', 'ഞങ്ങളുടെ ഏരിയയിൽ പതിവായി പവർ കടക്കുന്നു, ദിവസവും പത്ത് തവണ കറന്റ് പോകുന്നു'),
    (7, 'FREQUENT LOW VOLTAGE', 'പതിവായി വോൾട്ടേജ് കുറവ് വരുന്നു'),
    (7, 'FREQUENT SUPPLY INTERRUPTION', 'വീണ്ടും വീണ്ടും കറന്റ് പോകുന്നുണ്ട്, അടിക്കടി പവർ ട്രിപ്പ് ആകുന്നു'),
    (7, None, 'നമ്മുടെ മേഖലയിൽ ഫ്രീക്വൻ്റ് ഇന്ററപ്ഷൻ പ്രശ്നമുണ്ട്'),
    (7, 'FREQUENT SUPPLY INTERRUPTION', 'frequent power cut വീട്ടിൽ ഫാനുകൾ നിൽക്കാറുണ്ട്'),
    (8, 'METER BURNT', 'ഞങ്ങളുടെ വീട്ടിലെ മീറ്റർ കത്തിപ്പോയി, പുകയും വരുന്നുണ്ട്'),
    (8, 'METER TERMINAL LOOSE', 'മീറ്റർ ടെർമിനൽ ഇളിഞ്ഞു കിടക്കുന്നു'),
    (8, 'METER DISPLAY DAMAGED', 'മീറ്ററിന്റെ ഡിസ്പ്ലേ വരുന്നില്ല, സ്ക്രീൻ ബ്ലാങ്കാണ്'),
    (8, 'OVER READING', 'മീറ്റർ ഓവർ റീഡിങ്ങ് കാണിക്കുന്നത് പോലെ യൂണിറ്റ് കൂടുതലാണ്'),
    (8, 'FAULTY METER', 'മീറ്റർ കേടായി, ശരിയായി പ്രവർത്തിക്കുന്നില്ല'),
    (9, 'STREET LIGHT NOT WORKING', 'ഞങ്ങളുടെ തെരുവിലെ തെരുവ് വിളക്ക് പ്രവർത്തിക്കുന്നില്ല, കത്തുന്നില്ല'),
    (9, 'STREET LIGHT LOOSE CONTACT /FLICKERING', 'തെരുവ് വിളക്ക് മിന്നിമിന്നുങ്ങുന്നത് പോലെയാണ്, ലൂസ് കോൺടാക്റ്റ്'),
    (9, 'STREET LIGHT NOT SWITCHED OFF', 'പകൽ സമയത്തും തെരുവ് വിളക്ക് കത്തിക്കൊണ്ടിരിക്കുന്നു'),
    (9, 'STREET LIGHT POSITION CHANGE', 'തെരുവ് വിളക്കിന്റെ സ്ഥാനം മാറ്റാൻ അഭ്യർത്ഥിക്കുന്നു'),
    (9, None, 'സ്ട്രീറ്റ് ലൈറ്റ് പ്രവർത്തനം ചെയ്യുന്നില്ല'),
    (10, '(no sub-category on WSS)', 'വയറിൽ ഷോക്ക് അടിച്ച് ആളൊരു വീണു കിടക്കുന്നു!'),
    (10, '(no sub-category on WSS)', 'കറന്റ് ഘട്ടം തട്ടി മനുഷ്യൻ പരിക്കേറ്റിരിക്കുന്നു'),
    (10, '(no sub-category on WSS)', 'A person got electric shock and is unconscious now'),
    (10, '(no sub-category on WSS)', 'ബൈക്കിന് മുകളിൽ തൂങ്ങിയ വയർ വീണു, ആൾ അകപ്പെട്ടിരിക്കുന്നു'),
    (11, '(no sub-category on WSS)', 'ഹസാർഡ് റിപ്പോർട്ട് ചെയ്യണം, പഴയ പോൾ ദുർബലമായി നിൽക്കുന്നു, ഇപ്പോൾ ആരെയും അപകടം സംഭവിച്ചിട്ടില്ല'),
    (11, '(no sub-category on WSS)', 'അപകട സാധ്യത ഉള്ള സ്ഥലത്തെ റിപ്പോർട്ട് ഹസാർഡ് ചെയ്യാൻ, ആരെയും പരിക്കില്ല'),
    (10, '(no sub-category on WSS)', 'ഹസാർഡ് അത്യന്തം അടിയന്തിരം, ഷോക്ക് അടിച്ചു ഒരാൾ വീണു'),
    (12, 'EXCESS BILL', 'ഈ മാസത്തെ കറന്റ് ബിൽ അധികം വന്നിരിക്കുന്നു, എക്സെസ് ബിൽ ആണ്'),
    (12, 'DELAY IN METER READING', 'കഴിഞ്ഞ മാസം മീറ്റർ റീഡർ വന്നില്ല, മീറ്റർ റീഡിങ്ങ് വൈകി'),
    (12, 'DOORLOCK BILL ISSUES', 'വീട് പൂട്ടിയിരുന്നു, ഡോർലോക്ക് ബിൽ പ്രശ്നം ഉണ്ടായി'),
    (12, 'SECURITY DEPOSIT REFUND', 'സെക്യൂരിറ്റി ഡിപ്പോസിറ്റ് റീഫണ്ട് ലഭിച്ചില്ല, ഡിപ്പോസിറ്റ് തിരികെ വേണം'),
    (12, 'ACD ISSUES', 'എ സി ഡി ഡിപ്പോസിറ്റ് സംബന്ധിച്ച പ്രശ്നമാണ്, ACD issues'),
    (12, 'SOLAR BILLING ISSUE', 'സോളാർ ബിൽ വന്നിട്ട് യൂണിറ്റ് ക്രെഡിറ്റ് കാണുന്നില്ല, solar billing issue'),
    (12, 'BILL DATE /METER READING DATE ISSUE', 'ബില്ലിന്റെ തീയതിയും മീറ്റർ റീഡിങ്ങ് തീയതിയും തെറ്റാണ്'),
    (12, 'INSPECTION/INTERIM BILL ISSUES', 'വീട്ടിലെ ഇൻസ്പെക്ഷൻ ബില്ലിലും ഇന്ററിം ബില്ലിലും തർക്കമുണ്ട്, inspection/interim bill issues'),
    (13, 'OWNERSHIP CHANGE', 'സ്ഥലം വാങ്ങിയതിനാൽ കണക്ഷന്റെ പേര് മാറ്റാൻ അപേക്ഷിക്കണം, ownership change'),
    (13, 'CONNECTED LOAD CHANGE', 'വീട്ടിലെ ലോഡ് കൂട്ടാൻ അപേക്ഷിക്കാൻ സർവീസ് അറ്റ് ഡോർസ്റ്റെപ്സ് വേണം'),
    (13, 'TARIFF CHANGE', 'ടാരിഫ് മാറ്റാൻ അപേക്ഷിക്കണം, ഡൊമസ്റ്റിക് ടാരിഫ് ചേഞ്ച്'),
    (13, 'METER SHIFTING', 'മീറ്റർ മറ്റൊരു മതിലിലേക്ക് മാറ്റാൻ service at doorsteps ആവശ്യമാണ്'),
    (13, 'PHASE CONVERSION', 'സിംഗിൾ ഫേസിൽ നിന്ന് ത്രീ ഫേസിലേക്ക് ഫേസ് കൺവേർഷൻ ചെയ്യാൻ അപേക്ഷിക്കണം'),
    (13, 'TEMPORARY DISCONNECTION', 'വീട് പുനർനിർമ്മാണം ചെയ്യാൻ താൽക്കാലിക ഡിസ്കണക്ഷൻ വേണം'),
    (13, 'LT POLE/LINE SHIFTING - NON CONSUMER', 'നോൺ കൺസ്യൂമർ പോൾ ഷിഫ്റ്റിങ്ങ്, റോഡ് നീക്കത്തിനായി LT POLE/LINE SHIFTING - NON CONSUMER'),
    (14, 'NEW CONNECTION', 'വീട്ടിൽ പുതിയ വൈദ്യുതി കണക്ഷന് അപേക്ഷിക്കാൻ എന്താണ് ചെയ്യേണ്ടത്?'),
    (14, 'NEW CONNECTION', 'ന്യൂ കണക്ഷന് അപേക്ഷിക്കാനുള്ള രേഖകൾ എന്തൊക്കെയാണ്?'),
    (14, 'NEW CONNECTION', 'New connection at doorsteps ലൂടെ പുതിയ കണക്ഷൻ ലഭിക്കാൻ എങ്ങനെ അപേക്ഷിക്കാം?'),
    (14, 'NEW CONNECTION', 'പുതിയ കണക്ഷൻ അപേക്ഷയ്ക്ക് ഫീസ് എത്രയാണ്?'),
    (15, '(no sub-category on WSS)', 'ബില്ലിലെ പേരിൽ തെറ്റ് ഉണ്ട്, പേര് തിരുത്താൻ വേണം'),
    (15, '(no sub-category on WSS)', 'വിലാസം തിരുത്താൻ അപേക്ഷിക്കാനാണ്, address correction'),
    (15, '(no sub-category on WSS)', 'മൊബൈൽ നമ്പർ റജിസ്റ്റർ ചെയ്യാൻ ഔദ്യോഗിക മാർഗ്ഗം ഏതാണ്? register mobile'),
    (15, '(no sub-category on WSS)', 'Data correction വേണം, കണക്ഷന്റെ പേര് ചില അക്ഷരങ്ങൾ തെറ്റായി വന്നിരിക്കുന്നു'),
    (16, 'DELAY IN ISSUING FEASIBILITY', 'സോളാർ ഫീസിബിലിറ്റി ലഭിക്കാൻ വൈകി, ഫീസിബിലിറ്റി അനുമതി ഇതുവരെ കിട്ടിയില്ല'),
    (16, 'DELAY IN EFFECTING NET METER', 'സോളാർ നെറ്റ് മീറ്റർ സ്ഥാപിക്കാൻ വൈകുന്നു, net meter delay'),
    (16, 'REGISTRATION FEE REFUND', 'സോളാർ അപേക്ഷയുടെ റജിസ്ട്രേഷൻ ഫീസ് റീഫണ്ട് ലഭിച്ചില്ല, refund വേണം'),
    (16, 'INCENTIVE NOT RECEIVED', 'സോളാർ സബ്സിഡി അല്ലെങ്കിൽ ഇൻസെന്റീവ് ലഭിച്ചില്ല'),
    (16, None, 'സോളാർ അപേക്ഷ സംബന്ധിച്ച ചില സംശയങ്ങൾ'),
    (17, 'DELAY IN NEW CONNECTION', 'ന്യൂ കണക്ഷൻ അപേക്ഷ സമർപ്പിച്ചിട്ട് കുറെ മാസം ആയി, പുതിയ കണക്ഷന് വൈകി'),
    (17, 'DELAY IN TARIFF CHANGE', 'ടാരിഫ് മാറ്റാനുള്ള അപേക്ഷ സമർപ്പിച്ചിട്ടും അത് വൈകി, tariff change delay'),
    (17, 'DELAY IN METER SHIFTING', 'മീറ്റർ ഷിഫ്റ്റിങ്ങ് അപേക്ഷ കഴിഞ്ഞിട്ടും സർവീസ് റിക്വസ്റ്റിൽ വൈകി'),
    (17, 'REQUESTED FOR PHYSICAL DOCUMENTS', 'Requested for physical documents വേണ്ട കാര്യങ്ങൾ റിപ്പോർട്ട് ചെയ്യാൻ, ഫിസിക്കൽ ഡോക്യുമെന്റുകൾ റിപ്പോർട്ട്'),
    (17, 'DELAY IN POLE SHIFTING', 'പോൾ ഷിഫ്റ്റിങ്ങ് അപേക്ഷയിൽ വൈകി, പോൾ മാറ്റാൻ താമസം നീളുന്നു'),
    (18, 'THEFT FROM LINE', 'മെയിൻ ലൈനിൽ നിന്ന് അനധികൃതമായി ഹുക്ക് ഇട്ട് കറന്റ് മോഷണം നടക്കുന്നു'),
    (18, 'THEFT FROM METER', 'മീറ്ററിനോട് ചേർന്ന് ബൈപ്പാസ് ഇട്ട് വൈദ്യുതി മോഷണം ചെയ്യുന്നത് പോലെ തോന്നുന്നു'),
    (18, 'TARIFF MISUSE', 'ഡോമസ്റ്റിക് ടാരിഫിലാണ് കണക്ഷൻ പക്ഷേ കച്ചവടത്തിന് ഉപയോഗിക്കുന്നു, tariff misuse'),
    (18, 'UNAUTHORISED CONNECTED LOAD', 'സാങ്കേതിക അനുമതിയില്ലാതെ അധിക ലോഡ് ഉപയോഗിക്കുന്നു, unauthorised connected load'),
    (18, None, 'നാട്ടിൽ ഏറെ വൈദ്യുതി മോഷണം നടക്കുന്നത് പോലെ സംശയമുണ്ട്'),
    (19, 'MISCONDUCT - AE AND BELOW', 'എഞ്ചിനീയർക്ക് (AE and below) സംബന്ധിച്ച മിസ്കണ്ടക്ട് പരാതി ഫയൽ ചെയ്യണം'),
    (19, 'MISCONDUCT - AE AND BELOW', 'സെക്ഷൻ ഓഫീസിലെ അസിസ്റ്റന്റ് എഞ്ചിനീയറുടെ പെരുമാറ്റക്കേട് റിപ്പോർട്ട് ചെയ്യണം, misconduct'),
    (19, 'MISCONDUCT - AEE AND ABOVE', 'ആസിസ്റ്റന്റ് എക്സിക്യൂട്ടീവ് എഞ്ചിനീയറുടെ കൈക്കൂലി സംബന്ധിച്ച പരാതി, misconduct AEE and above'),
    (19, 'MISCONDUCT - AEE AND ABOVE', 'മിസ്കണ്ടക്ട് പരാതി എഴുതണം — Assistant Executive Engineer rank ഉള്ള ഉദ്യോഗസ്ഥൻ'),
    (19, None, 'KSEB ജീവനക്കാരന്റെ കുമ്മിയെക്കുറിച്ച് ഞങ്ങൾക്ക് പരാതി ഉണ്ട്'),
    (1, 'NO POWER', 'ente veettile current poyi, power illa'),
    (2, 'LINE LOW LYING', 'roadil wire low aanu'),
    (3, 'POLE BROKEN', 'thampuran veedinte aduthu pole broken aanu'),
    (4, 'SMOKE/FLAME FROM TRANSFORMER', 'transformeril smoke varunnu'),
    (5, 'SERVICE WIRE DAMAGED/BROKEN', 'veettilekulla service wire odi poyi'),
    (6, 'LOW VOLTAGE', 'veettile low voltage prasnam, bulb mangi varunnu'),
    (7, 'FREQUENT SUPPLY INTERRUPTION', 'daily frequent current cut aavunnu'),
    (8, 'METER BURNT', 'meter burnt aayi, veettile current ill'),
    (9, 'STREET LIGHT NOT WORKING', 'veedine munpilulla street light kathunilla'),
    (10, '(no sub-category on WSS)', 'urgent help someone got electric shock from wire'),
    (12, None, 'bill amount too high this month, bill prasnam'),
    (12, None, 'bill prasnam undu'),
    (13, 'OWNERSHIP CHANGE', 'ownership change cheyyanam enthu documents venam'),
    (14, 'NEW CONNECTION', 'kuttyazhikkal flatinu new connection edukkanam'),
    (16, None, 'solar net meter issue undo'),
    (18, None, 'vijayante ammavan current chori cheyyunnu'),
    (19, None, 'kseb staff misconduct complaint chayyanam'),
]


class ClassifierBenchmark112Tests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.db = Path(cls.tmp.name) / "bench.sqlite3"
        bootstrap_database(cls.db, with_auth=False)
        cls.conn = connect(cls.db)
        cls.tax = load_taxonomy(cls.conn)

    @classmethod
    def tearDownClass(cls):
        cls.conn.close()
        cls.tmp.cleanup()

    def test_112_benchmark_cases_all_pass(self):
        failures = []
        passed = 0
        for exp_cat, exp_sub, text in CASES_112:
            r = classify(text, self.tax)
            c = r.get("category")
            s = r.get("subcategory")
            got_cat = c["ordinal"] if c else None
            got_sub = s["display_name_en"] if s else None
            ok = (got_cat == exp_cat) and (got_sub == exp_sub)
            if ok:
                passed += 1
            else:
                failures.append((exp_cat, exp_sub, text, got_cat, got_sub))
        self.assertEqual(len(CASES_112), 112)
        self.assertEqual(failures, [], f"Classifier benchmark had {len(failures)} failures: {failures}")
        self.assertEqual(passed, 112)

    def test_hazard_category_11_never_flagged_as_immediate_emergency_by_label(self):
        # Cat 11's DB category handler_type is 'emergency' (group_code C), but non-immediate
        # hazard intent MUST NOT carry emergency=True from the classifier.
        r = classify("ഹസാർഡ് റിപ്പോർട്ട് ചെയ്യണം", self.tax)
        self.assertIsNotNone(r["category"])
        self.assertEqual(r["category"]["ordinal"], 11)
        self.assertFalse(r["emergency"])


if __name__ == "__main__":
    unittest.main()
