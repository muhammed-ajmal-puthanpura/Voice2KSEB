import { CATEGORIES, CATEGORY_MAP, DISTRICTS, DISTRICT_ALIASES, LOCALITIES, getSlaInfo } from './taxonomy.mjs';
import { TRAINING_EXAMPLES } from './training-data.mjs';

const ML_BLOCK = '\u0D00-\u0D7F';
const CATEGORY_IDS = CATEGORIES.map((c) => c.id);

const NUMBER_WORDS = {
  // English digits (used inside numeric sequences, never for ordinary words)
  zero: '0', oh: '0', one: '1', two: '2', three: '3', four: '4', five: '5', six: '6', seven: '7', eight: '8', nine: '9',
  '1': '1', '2': '2', '3': '3', '4': '4', '5': '5', '6': '6', '7': '7', '8': '8', '9': '9', '0': '0',
  // Malayalam spoken single digits
  പൂജ്യം: '0', സീറോ: '0',
  ഒന്ന്: '1', ഒന്ന: '1',
  രണ്ട്: '2', രണ്ട: '2',
  മൂന്ന്: '3', മൂന്ന: '3',
  നാല്: '4', നാലു: '4', നാല: '4',
  അഞ്ച്: '5', അഞ്ച: '5',
  ആറ്: '6', ആറു: '6', ആറ: '6',
  ഏഴ്: '7', ഏഴു: '7', ഏഴ: '7',
  എട്ട്: '8', എട്ടു: '8', എട്ട: '8',
  ഒമ്പത്: '9', ഒമ്പത: '9', ഒൻപത്: '9', ഒൻപത: '9',
};

const ML_NUMERALS = { '൦': '0', '൧': '1', '൨': '2', '൩': '3', '൪': '4', '൫': '5', '൬': '6', '൭': '7', '൮': '8', '൯': '9' };

export function normalizeText(input = '') {
  let s = String(input || '').toLowerCase();
  s = s.replace(/[\u200d]/g, ''); // zero-width joiner after Malayalam virama
  s = s.replace(/[\u200b\u00ad]/g, '');
  s = s.replace(/[൦-൯]/g, (ch) => ML_NUMERALS[ch] || ch);
  s = s.replace(/ട്രാൻസ്\s*ഫോർമർ/g, 'ട്രാൻസ്ഫോർമർ');
  s = s.replace(/ട്രാൻസ്\s*ഫോമർ/g, 'ട്രാൻസ്ഫോർമർ');
  s = s.replace(/(\d),(?=\d)/g, '$1');
  return s;
}

export function extractSpokenDigitRuns(text) {
  const norm = normalizeText(text).replace(/[,;:.!?]/g, ' ');
  const rawTokens = norm.match(new RegExp(`[a-z0-9${ML_BLOCK}]+`, 'g')) || [];
  const runs = [];
  let current = null;

  const flush = () => {
    if (current && current.digits.length) {
      runs.push({
        digits: current.digits.join(''),
        startToken: current.start,
        endToken: current.end,
        raw: rawTokens.slice(current.start, current.end + 1).join(' '),
      });
    }
    current = null;
  };

  for (let i = 0; i < rawTokens.length; i++) {
    const t = rawTokens[i];
    const isIdContext = /consumer|consu|നമ്പർ|നമ്പറ്|number|num|phone|mobile|മൊബൈൽ|ഫോൺ/.test(rawTokens[i - 1] || '') ||
      /consumer|നമ്പർ|number/.test(rawTokens[i - 2] || '');

    // Modifiers like "double five", "triple 2", "ഡബിൾ ഫൈവ്"
    if (current && (t === 'double' || t === 'ഡബിൾ')) {
      const next = NUMBER_WORDS[rawTokens[i + 1]];
      if (next !== undefined) {
        current.digits.push(next, next);
        current.end = i + 1;
        i++;
        continue;
      }
    }
    if (current && (t === 'triple' || t === 'ട്രിപ്പിൾ')) {
      const next = NUMBER_WORDS[rawTokens[i + 1]];
      if (next !== undefined) {
        current.digits.push(next, next, next);
        current.end = i + 1;
        i++;
        continue;
      }
    }

    let digit = null;
    if (NUMBER_WORDS[t] !== undefined) digit = NUMBER_WORDS[t];
    else if (t === 'to' && current && current.digits.length >= 3 && NUMBER_WORDS[rawTokens[i + 1]]) digit = '2';

    if (digit !== null) {
      if (!current) current = { digits: [], start: i, end: i };
      current.digits.push(digit);
      current.end = i;
      continue;
    }

    // Direct numeric chunk (e.g. 1234567890123)
    if (/^\d+$/.test(t)) {
      if (!current) current = { digits: [], start: i, end: i };
      current.digits.push(...t.split(''));
      current.end = i;
      continue;
    }

    // Malayalam words like "പത്ത്" (10) or compound numbers only inside ID context and small
    if (current && isIdContext && (t === 'പത്ത്' || t === 'ten') && current.digits.length < 13) {
      current.digits.push('1', '0');
      current.end = i;
      continue;
    }

    flush();
  }
  flush();
  return runs;
}

function countMalayalam(text) {
  const m = text.match(/[\u0D00-\u0D7F]/g);
  return m ? m.length : 0;
}

const MANGLISH_CUES = [
  'current illa', 'current poyi', 'veettil', 'kattunilla', 'kathunilla', 'manikoor', 'divasam', 'divasamayi',
  'bill adachu', 'adachittum', 'kooduthal', 'kurav', 'kure', 'varunnu', 'varunilla', 'aayi', 'aanu', 'und',
  'kettu', 'poyi', 'venam', 'vena', 'akam', 'shabdam', 'choodu', 'urunnu', 'ennittum', 'ettum', 'athra',
];

export function detectLanguage(text) {
  const norm = normalizeText(text);
  const letters = norm.match(/[a-z]/g)?.length || 0;
  const mlChars = countMalayalam(norm);
  const mlRatio = mlChars / Math.max(1, mlChars + letters);
  const manglishHits = MANGLISH_CUES.filter((c) => norm.includes(c)).length;

  let code = 'en';
  let labelEn = 'English';
  let labelMl = 'ഇംഗ്ലീഷ്';
  let confidence = 0.85;

  if (mlRatio >= 0.55) {
    // Code mixing with English terms like current / street light is natural in Malayalam
    const englishWords = (norm.match(/\b[a-z]{3,}\b/g) || []).filter(
      (w) => !['the', 'and', 'my', 'for', 'is', 'in', 'not', 'near', 'from'].includes(w),
    );
    const hasStrongMl = mlChars > 15;
    code = englishWords.length >= 2 && hasStrongMl ? 'mixed' : 'ml';
    labelEn = code === 'ml' ? 'Malayalam' : 'Malayalam + English';
    labelMl = code === 'ml' ? 'മലയാളം' : 'മലയാളം + ഇംഗ്ലീഷ്';
    confidence = Math.min(0.99, 0.82 + mlRatio * 0.16);
  } else if (manglishHits >= 2 || (mlRatio > 0.15 && letters > mlChars)) {
    code = mlChars > 8 ? 'mixed' : 'manglish';
    labelEn = code === 'mixed' ? 'Malayalam (script + Manglish)' : 'Manglish (Malayalam in English letters)';
    labelMl = 'മംഗ്ലീഷ് / മിക്സഡ് മലയാളം';
    confidence = 0.86;
  } else if (mlChars > 3) {
    code = 'mixed';
    labelEn = 'Mixed Malayalam & English';
    labelMl = 'മലയാളം–ഇംഗ്ലീഷ് മിശ്രം';
    confidence = 0.84;
  }
  return { code, labelEn, labelMl, confidence: Math.round(confidence * 100) / 100 };
}

// ---------------------------------------------------------------------------
// Weighted phrase rules. Each item: [substring, weight]
// Never give bare English "current" high weight: in Malayalam "current" often just
// means electricity (current bill, current voltage, current on/off).
// ---------------------------------------------------------------------------
const RULES = {
  safety: [
    ['വയർ വീണ്', 28], ['വയർ വീണു', 28], ['കമ്പി വീണ്', 28], ['കമ്പി വീണു', 28], ['താരം വീണു', 18],
    ['വയർ മുറിഞ്ഞ', 28], ['കമ്പി മുറിഞ്ഞ', 28], ['തെന്നി വീണ', 22], ['വയർ താഴെ', 22], ['കമ്പി താഴെ', 20],
    ['വയർ പൊള്ളുന്ന', 32], ['കമ്പി പൊള്ളുന്ന', 32], ['വയർ കത്തുന്ന', 30], ['പോൾ പൊള്ളുന്ന', 28],
    ['സ്പാർക്ക്', 26], ['തീപ്പൊരി', 28], ['sparking', 28], ['sparks coming', 28], ['spark coming', 26],
    ['spark', 14], ['short circuit', 24], ['ഷോർട്ട്', 16], ['short-circuit', 24],
    ['തീ പിടിച്ച്', 30], ['തീ പിടിച്ച', 30], ['തീ പിടിക്കുന്നു', 32], ['തീപിടിച്ച്', 30], ['തീ ഉണ്ട്', 20],
    ['caught fire', 32], ['on fire', 32], ['fire coming', 30], ['caught flame', 25], ['active fire', 30],
    ['പൊട്ടിത്തെറിച്ച', 30], ['blast', 26], ['exploded', 30], ['explosion', 28], ['ബൂം', 12],
    ['പോൾ വീണു', 28], ['പോൾ വീണ്', 28], ['പോൾ തകർന്ന', 26], ['പോസ്റ്റ് വീണു', 28], ['pole fallen', 28],
    ['pole collapsed', 30], ['pole broke', 24], ['pole broken', 26], ['collapsed pole', 26], ['veenu keri', 16],
    ['ഷോക്ക്', 26], ['shock', 22], ['electrocut', 32], ['നാക്ക്', 0],
    ['പുക', 16], ['smoke from', 22], ['smoking transformer', 26], ['burning smell from meter', 16],
    ['live wire', 26], ['ലൈവ് വയർ', 26], ['ലൈവ് കമ്പി', 24], ['വൈദ്യുതി അപകടം', 30], ['വൈദ്യുതി അബാധ', 30],
    ['fallen wire', 30], ['broken wire', 28], ['snapped wire', 28], ['wire fell', 28], ['wire down', 24],
    ['wire burning', 30], ['burning wire', 28], ['dangerous wire', 24], ['hanging wire', 22], ['wire hanging', 22],
    ['hanging down wire', 22], ['loose electric wire', 22], ['electric pole collapsed', 30], ['electrical accident', 30],
    ['danger to life', 30], ['fire in transformer', 32], ['transformer on fire', 34], ['transformer caught fire', 34],
    ['കമ്പി തൊട്ട', 24], ['തറയില് വീണ', 20], ['തറയിൽ വീണ', 20], ['veenukidannu', 24], ['thirappor', 26],
    ['wire veenu', 28], ['kambi veenu', 28], ['kambi murinju', 26], ['puka varunnu', 22], ['puki', 14],
  ],
  outage: [
    ['വൈദ്യുതി ഇല്ല', 32], ['വൈദ്യുതി തടസ്സം', 32], ['വൈദ്യുതി തുടര്ന്നില്ല', 20], ['വിദ്യുത് ഇല്ല', 28],
    ['കറന്റ് ഇല്ല', 32], ['കറന്റ് പോയി', 32], ['കറന്റ് ഇല്ലാത്ത', 30], ['കറന്റ് പോകുന്നു', 26],
    ['current ഇല്ല', 32], ['current പോയി', 32], ['current off', 26], ['current cut', 26], ['current ലില്ല', 28],
    ['current ഇല്ലാത്ത', 30], ['current ഇല്ലിപ്പോൾ', 30], ['പവർ ഇല്ല', 30], ['പവർ കട്ട്', 30],
    ['കറന്റ് മുടക്കി', 22], ['വൈദ്യുതി ലൈൻ പൊട്ടി', 28], ['ലൈൻ ട്രിപ്പ്', 28], ['ട്രിപ്പ് ആയി', 22],
    ['power outage', 36], ['no power', 36], ['power cut', 32], ['power failure', 34], ['no electricity', 36],
    ['blackout', 30], ['supply failure', 30], ['power supply is off', 30], ['supply off', 24], ['power went off', 32],
    ['electricity went off', 32], ['electricity not there', 28], ['without electricity', 26], ['lost power', 28],
    ['fuse off', 26], ['fuse blew', 24], ['fuse burnt', 22], ['മെയിൻ ഫ്യൂസ്', 22], ['main fuse', 20], ['മെയിൻ ഫ്യൂസ് കത്തി', 28],
    ['power illa', 30], ['current illa', 34], ['current poyi', 34], ['current pooyi', 34], ['kurrent illa', 30],
    ['vaidyuthi illa', 32], ['vaidyuthi thadassam', 32], ['karant ill', 32], ['karant illa', 32], ['power off', 24],
    ['light ഇല്ല', 22], ['ലൈറ്റ് ഇല്ല', 26], ['light illa', 24], ['പോയിട്ട്', 6],
  ],
  voltage: [
    ['വോൾട്ടേജ്', 42], ['വോൾട്ട്', 38], ['വോള്‍ട്ടേജ്', 36], ['voltage', 42], ['volts', 32], ['volt ', 20],
    ['വോൾട്ടേജ് കുറവ്', 22], ['വോൾട്ടേജ് കൂടുതൽ', 22], ['low voltage', 32], ['high voltage', 32],
    ['voltage കുറവ്', 25], ['voltage കൂടുതൽ', 25], ['വോൾട്ടേജ് ഫ്ലക്ചുവേഷൻ', 28], ['voltage fluctuation', 34], ['fluctuation', 22],
    ['fluctuations', 22], ['സർജ്', 16], ['surge', 14], ['സർജ്ജ്', 16],
    ['ലൈറ്റ് മിന്നുന്നു', 30], ['ലൈറ്റ് മിന്നൽ', 28], ['ബൾബ് മിന്നുന്നു', 28], ['lamp flicker', 26], ['flickering', 32], ['flicker', 26],
    ['dimming', 26], ['dim lights', 26], ['dim bulb', 22], ['light മങ്ങി', 24], ['ലൈറ്റ് മങ്ങി', 26], ['ലൈറ്റ് മങ്ങുന്നു', 26],
    ['മിന്നുന്നു', 20], ['pressure കുറവ്', 24], ['പ്രഷർ കുറവ്', 26], ['കറന്റ് പ്രഷർ', 22], ['ഇലക്ട്രിക് പ്രഷർ', 20],
    ['voltage kurav', 38], ['voltage kuranju', 36], ['voltage kooduthal', 38], ['volt 160', 26], ['volt 150', 22],
    ['fan runs slow', 18], ['fan very slow', 18], ['ഫാൻ സ്ലോ', 18], ['ഫാൻ പതുക്കെ', 20], ['ഫാൻ കുറഞ്ഞു', 18],
    ['ഫാൻ പൊള്ളി', 16], ['fans burnt', 16], ['fan burnt', 14], ['appliances burnt', 22], ['കരുനാര്', 0],
  ],
  transformer: [
    ['ട്രാൻസ്ഫോർമർ', 44], ['ട്രാൻസ്ഫോമർ', 40], ['ട്രാൻസ്ഫോർമറിന്റെ', 48], ['transformer', 44], ['ഡിസ്ട്രിബ്യൂഷൻ ട്രാൻസ്ഫോർമർ', 50],
    ['distribution transformer', 20], ['ട്രാൻസ്ഫോർമർ കേട്', 18], ['ട്രാൻസ്ഫോർമർ ഓയിൽ', 18], ['transformer oil', 20],
    ['oil leaking from', 20], ['എണ്ണ വാർന്നു', 22], ['എണ്ണ ഓട്ടം', 22], ['oil leak', 24], ['leaking oil', 22], ['urunnu roadil', 12],
    ['ട്രാൻസ്ഫോർമറിൽ ശബ്ദം', 20], ['humming noise', 22], ['overheat', 24], ['overheating', 24], ['choodu', 16],
    ['transformer overheat', 20], ['transformer failed', 20], ['transformer tripping', 20], ['transformer ചൂട്', 24],
    ['transformer shabdam', 22], ['shabdam valuthayi', 12], ['bushing', 22], ['ബുഷിംഗ്', 22],
  ],
  streetlight: [
    ['സ്ട്രീറ്റ് ലൈറ്റ്', 48], ['സ്ട്രീറ്റ്ലൈറ്റ്', 48], ['സ്ട്രീറ്റ്', 36], ['സ്ട്രീട്ട്', 40], ['street light', 48],
    ['streetlight', 48], ['street lights', 48], ['road light', 44], ['road lights', 44], ['റോഡ് ലൈറ്റ്', 46],
    ['റോഡിലെ ലൈറ്റ്', 42], ['വീധി ലൈറ്റ്', 46], ['തെരുവ് ലൈറ്റ്', 46], ['തെരുവിലെ ലൈറ്റ്', 46], ['വഴിയിലെ ലൈറ്റ്', 42],
    ['പൊതു ലൈറ്റ്', 40], ['പൊതുലൈറ്റ്', 40], ['public light', 38], ['public lighting', 38], ['street lamp', 40],
    ['street lamps', 40], ['പോൾ ലൈറ്റ്', 36], ['വഴിയിലെ പോൾ ലൈറ്റ്', 40], ['roadil light', 36], ['road-il light', 36],
    ['veedhi light', 42], ['street light kath', 46], ['street light kathunilla', 50], ['streetlight', 48],
    ['streat light', 40], ['street light off', 20], ['stays on during day', 18], ['daytime', 16], ['പകൽ സമയത്തും കത്തുന്ന', 26],
    ['പകലും കത്തുന്ന', 24], ['പകൽ കത്തുന്ന', 20], ['രാത്രി ഓണാകുന്നില്ല', 16], ['സമീപത്തെ ലൈറ്റ്', 12],
  ],
  meter: [
    ['മീറ്റർ', 30], ['മീറ്റർ കേട്', 28], ['മീറ്ററിന്റെ', 32], ['മീറ്റർ ബോക്സ്', 34], ['മീറ്റർ സ്ക്രീൻ', 40],
    ['മീറ്റർ ഡിസ്പ്ലേ', 40], ['meter display', 38], ['മീറ്റർ ഓടുന്നു', 30], ['മീറ്റർ വേഗത്തിൽ', 40], ['meter running fast', 44],
    ['മീറ്റർ കറങ്ങുന്നത്', 32], ['meter kettu', 36], ['meter kett', 36], ['meter കേട്', 38], ['meter അപകടം', 20],
    ['faulty meter', 38], ['defective meter', 38], ['meter faulty', 38], ['meter problem', 32], ['meter issue', 30],
    ['meter കേടായ', 36], ['burnt meter', 36], ['മീറ്റർ തീ', 20], ['മീറ്റർ പൊള്ളി', 30], ['മീറ്റർ ബോക്സ് തെറിച്ചു', 30],
    ['meter box broken', 34], ['meter box', 30], ['മീറ്റർ ബോക്സ്', 36], ['സീൽ പൊട്ടി', 18], ['meter running', 34],
    ['screen ഇല്ല', 24], ['ഡിസ്പ്ലേ ഇല്ല', 26], ['display ഇല്ല', 26], ['display onnum kanarilla', 36], ['screen illa', 30],
    ['meter screen illa', 42], ['display poyi', 26], ['reading കാണിക്കുന്നില്ല', 24], ['meter വേണം? ഉണ്ട്', 0],
    ['slow creeping', 28], ['meter karant', 18], ['meter running', 30], ['meter testing', 28], ['calibration', 20],
    ['വിദ്യുത് മീറ്റർ', 24], ['മീറ്റർ റീഡിങ്', 18], ['meter വേഗത്തിൽ', 42], ['meter വേഗത്തില്', 40], ['മീറ്റർ സ്ഥാനം', -20],
  ],
  billing: [
    ['ബിൽ', 36], ['ബില്ല്', 36], ['bill', 36], ['കറന്റ് ബിൽ', 48], ['current ബിൽ', 48], ['current bill', 46],
    ['ബിൽ പ്രശ്നം', 24], ['bill issue', 22], ['bill problem', 24], ['bill തുക', 28], ['bill amount', 28],
    ['high bill', 36], ['huge bill', 32], ['അധിക ബിൽ', 38], ['ബിൽ കൂടുതൽ', 36], ['bill കൂടുതൽ', 40], ['bill കുടുതൽ', 36],
    ['bill kooduthal', 40], ['bill kuduthal', 38], ['currant bill', 40], ['bill amount etra', 20],
    ['ബിൽ വന്നില്ല', 34], ['ബിൽ കിട്ടിയില്ല', 36], ['ബിൽ ലഭിച്ചില്ല', 36], ['bill not received', 38], ['bill കിട്ടുന്നില്ല', 34],
    ['bill kittunilla', 38], ['bill kittiyilla', 38], ['duplicate bill', 36], ['രണ്ട് തവണ വന്നു', 24], ['രണ്ട് മാസത്തെ ബിൽ', 32],
    ['double bill', 30], ['double aayi', 16], ['അധിക യൂണിറ്റ്', 32], ['units കൂടുതൽ', 26], ['യൂണിറ്റ് കൂടുതൽ', 28],
    ['reading തെറ്റ്', 28], ['reading തെറ്റായി', 32], ['wrong meter reading', 34], ['wrong reading', 28],
    ['പേയ്മെന്റ് അക്കൗണ്ടിൽ', 24], ['payment not reflected', 34], ['payment not updated', 34], ['payment not showing', 32],
    ['payment അക്കൗണ്ടിൽ ഇല്ല', 26], ['അക്കൗണ്ടിൽ കണ്ടില്ല', 20], ['അക്കൗണ്ടിൽ കിട്ടിയില്ല', 24], ['arrears', 16], ['കുടിശ്ശിക', 18],
    ['ബിൽ അക്കൗണ്ടിൽ', 20], ['billing', 20], ['billil', 26], ['billil പ്രശ്നം', 20], ['bill adachu', -8],
  ],
  reconnection: [
    ['reconnection', 56], ['ഡിസ്കണക്റ്റഡ്', 52], ['ഡിസ്കണക്ടഡ്', 52], ['തിരിച്ച് കണക്റ്റ്', 48], ['പൈസ അടച്ചിട്ടും', 56], ['പൈസ അടച്ചു', 38], ['reconnect', 54], ['റീകണക്ഷൻ', 54], ['റീകണക്ട്', 50], ['പുനഃസ്ഥാപിക്ക', 50],
    ['പുനഃസ്ഥാപിക്കൽ', 50], ['പുനഃസ്ഥാപിക്കണം', 56], ['വീണ്ടും കണക്ഷൻ', 36], ['കണക്ഷൻ പുനഃസ്ഥാപിക്കൽ', 58],
    ['disconnected', 34], ['disconnection', 34], ['കണക്ഷൻ മുടക്കി', 44], ['കണക്ഷൻ മുടക്കിയ', 48], ['വൈദ്യുതി മുടക്കി', 42],
    ['വൈദ്യുതി കണക്ഷൻ മുടക്കി', 50], ['ബിൽ അടച്ചിട്ടും', 56], ['ബിൽ അടച്ചു', 36], ['bill അടച്ചിട്ടും', 56],
    ['പണം അടച്ചിട്ടും', 50], ['പണം കൊടുത്തു', 26], ['കുടിശ്ശിക തീർത്ത', 48], ['bill adachittum', 60], ['bill adachittu', 58],
    ['paisa adachittu', 54], ['paisa adach', 40], ['bill adachu ennittum', 62], ['bill adachu ennittum', 62],
    ['paid bill', 34], ['i paid', 24], ['payment complete', 34], ['paid through', 24], ['paid online', 32], ['paid full', 30],
    ['paid my bill', 32], ['payment ചെയ്തു', 24], ['പേയ്‌മെന്റ് ചെയ്തിട്ട്', 34], ['ചെലവഴിച്ചു', 8],
    ['line off aanu', 26], ['pinneum disconnection', 50], ['reconnect electricity supply', 30], ['arrears cleared', 44],
  ],
  connection: [
    ['പുതിയ കണക്ഷൻ', 52], ['പുതിയ കണക്ഷന്', 52], ['new connection', 54], ['പുതിയ വൈദ്യുതി കണക്ഷൻ', 56],
    ['പുതിയ വിദ്യുത് കണക്ഷൻ', 56], ['പുതിയ സർവീസ് കണക്ഷൻ', 54], ['service connection', 34], ['new electricity connection', 56],
    ['new domestic power connection', 48], ['new domestic connection', 48], ['പുതിയ വീട്ടിലേക്ക്', 30], ['പുതിയ വീട്ടില്', 24],
    ['പുതിയ കടയ്ക്ക്', 26], ['പുതിയ ബഹുനില', 22], ['പുതിയ ലൈൻ വേണം', 36], ['പുതിയ മീറ്റർ വേണം', 28], ['new meter connection', 46],
    ['പുതിയ കണക്ഷൻ അപേക്ഷ', 20], ['പുതിയ കണക്ഷൻ വേണം', 58], ['പുതിയ ലൈൻ', 20], ['കണക്ഷൻ അപേക്ഷിക്ക', 44],
    ['load വർധനവ്', 48], ['ലോഡ് വർധനവ്', 48], ['load increase', 50], ['load enhancement', 52], ['load വർധിപ്പിക്ക', 48],
    ['load vardhanam', 50], ['കണക്ടഡ് ലോഡ്', 42], ['കണക്റ്റഡ് ലോഡ്', 42], ['കണക്റ്റഡ്', 34], ['വോൾട്ട്‌', 0],
    ['ടാരിഫ്', 34], ['tariff change', 46], ['tariff മാറ്റ', 38], ['ownership change', 46], ['ownership transfer', 44],
    ['പേര് മാറ്റണം', 34], ['പേരുമാറ്റം', 32], ['പേര് മാറ്റണമെന്ന്', 34], ['താത്കാലിക കണക്ഷൻ', 52], ['temporary connection', 52],
    ['temporary power connection', 56], ['single phase to three', 38], ['സിംഗിൾ ഫേസ്', 26], ['മൂന്ന് ഫേസ്', 34], ['three phase', 30],
    ['സ്ഥാനം മാറ്റണം', 38], ['സ്ഥലം മാറ്റണം', 38], ['മാറ്റണം', 18], ['line shifting', 44], ['ശിഫ്റ്റ്', 26],
    ['line shift', 40], ['പേരിൽ നിന്ന്', 18], ['transfer of ownership', 44], ['apply for new electricity', 48],
    ['പുതിയ മീറ്റർ വേണം', 28], ['connection വേണം', 22], ['connection edukkan', 40], ['connection venam', 40],
    ['pudiya connection', 52], ['pudiya veetil', 34], ['pudiya kuda', 18], ['kilowatt venam', 32], ['kW ആക്കണം', 38],
    ['യൂണിറ്റ് വേണം', 16], ['പുതിയ മീറ്റർ', 26], ['പുതിയ ലൈൻ', 20],
  ],
  solar: [
    ['സോളാർ', 52], ['സോലാർ', 50], ['solar', 54], ['സൂര്യോർജ്ജ', 36], ['സൂര്യ ഘർ', 38], ['surya ghar', 40],
    ['നെറ്റ് മീറ്റർ', 52], ['നെറ്റ് മീറ്ററിംഗ്', 56], ['നെറ്റ്മീറ്റർ', 50], ['net meter', 54], ['net-meter', 54],
    ['net metering', 58], ['net meter-', 50], ['net-metering', 60], ['roof top solar', 52], ['rooftop solar', 56],
    ['solar panel', 42], ['solar പാനൽ', 42], ['solar പാനൽ', 42], ['സോളാർ പാനൽ', 42], ['സോളാർ സംവിധാനം', 44],
    ['solar inverter', 44], ['solar inverter', 40], ['solar unit', 42], ['solar യൂണിറ്റ്', 46], ['solar ഊർജ്ജം', 30],
    ['solar grid', 38], ['solar റീഡിങ്', 38], ['solar generation', 34], ['solar power', 30], ['നെറ്റ് മീറ്റർ', 52],
    ['export units', 40], ['exported units', 40], ['export credit', 36], ['നെറ്റ് മീറ്റർ സിങ്ക്രണൈസേഷൻ', 50],
    ['സോളാർ മീറ്റർ', 46], ['solar മീറ്റർ', 42], ['net meter status', 46], ['net meter pending', 42], ['സോളാർ അപേക്ഷ', 32],
  ],
};

const REGEX_RULES = [
  // Outage patterns (word boundaries prevent 'bill' matching billing inside words or 'connection' in disconnection)
  { id: 'outage', w: 34, label: 'lost / without electricity', re: /\b(?:no|lost|without)\s+(?:electricity|power|electric supply|power supply)\b/i },
  { id: 'outage', w: 34, label: 'power / electricity supply failed', re: /\b(?:power|electricity|electricity supply|power supply|supply)\s+(?:failed|failure|off|cut|tripped|gone|not working)\b/i },
  { id: 'outage', w: 26, label: 'whole street / lane affected', re: /\b(?:whole lane|whole street|our lane|our street|shops next door)\b[^.!?\n]{0,40}\b(?:dark|no power|lost|also)\b/i },
  { id: 'outage', w: 24, label: 'കറന്റ് / വൈദ്യുതി പോകൽ', re: /(?:കറന്റ്|കറന്റ്|വൈദ്യുതി)[^.!?\n]{0,10}(?:പോയി|ഇല്ല)/u },

  // Safety hazards
  { id: 'safety', w: 34, label: 'damaged / fallen conductor or cable', re: /\b(?:wires?|cables?|conductors?|electric line|transmission line)\b[^.!?\n]{0,28}\b(?:fallen|fell|broken|snapped|hanging|down|loose|touching|exposed)\b/i },
  { id: 'safety', w: 32, label: 'pole structurally unsafe', re: /\b(?:electric\s+)?pole\b[^.!?\n]{0,24}\b(?:bent|leaning|tilted|damaged|broken|fallen|collapsed)\b/i },
  { id: 'safety', w: 30, label: 'wires near roof / road / people', re: /\b(?:wires?|cables?)\b[^.!?\n]{0,28}\b(?:roof|ground|people|road|water)\b/i },
  { id: 'safety', w: 30, label: 'മീറ്റർ / കമ്പി തീ പിടിച്ചു', re: /(?:മീറ്റർ|മീറ്ററിൽ|മീറ്റർ ബോക്സിൽ)[^.!?\n]{0,22}തീ[^.!?\n]{0,16}പിടിച്ച/u },
  { id: 'safety', w: 28, label: 'vayar/kambi murinju or thudangu', re: /\b(?:vayar|kambi|wire)\b[^.!?\n]{0,24}\b(?:murinju|veenu|poori|chudunnu)\b/i },

  // Voltage
  { id: 'voltage', w: 34, label: 'voltage low/high/fluctuating', re: /\b(?:voltage|volts?)\b[^.!?\n]{0,20}\b(?:too\s+)?(?:low|high|fluctuating|fluctuates|unstable|varies)\b/i },
  { id: 'voltage', w: 30, label: 'low / high supply pressure', re: /\b(?:low|high|less)\s+(?:electric\s+|current\s+)?(?:pressure|volts?)\b/i },

  // Transformer
  { id: 'transformer', w: 36, label: 'transformer tripping/noise/oil', re: /\btransformer\b[^.!?\n]{0,26}\b(?:tripping|trips|noise|humming|leaking|overheating|faulty|damaged|failed)\b/i },
  { id: 'transformer', w: 34, label: 'ട്രാൻസ്ഫോർമർ ഫ്യൂസ് / ശബ്ദം / എണ്ണ', re: /(?:ട്രാൻസ്ഫോർമർ|ട്രാൻസ്ഫോർമറിൽ)[^.!?\n]{0,26}(?:ഫ്യൂസ്|ശബ്ദം|എണ്ണ|കേട്)/u },

  // Street light
  { id: 'streetlight', w: 40, label: 'streetlight / pole lamp', re: /\bstreet\s*lights?\b|\bstreetlights?\b|\broad\s+lights?\b/i },
  { id: 'streetlight', w: 38, label: 'പൊതു/വഴിയിലെ ലൈറ്റ്', re: /(?:റോഡ്|റോഡിലെ|വീധി|വഴിയിലെ|തെരുവിലെ|പൊതു)[^.!?\n]{0,8}ലൈറ്റ്/u },

  // Meter defects (physical meter, not net meter)
  { id: 'meter', w: 36, label: 'meter burnt / damaged', re: /(?:മീറ്റർ|മീറ്ററിന്റെ|\bmeter\b|\bmeters?\b)[^.!?\n]{0,28}(?:burnt|burned|തീക്കുരുക്കി|പൊള്ളി|തകർന്ന)/iu },
  { id: 'meter', w: 36, label: 'faulty / defective meter', re: /\b(?:defective|faulty|damaged)\b[^.!?\n]{0,26}\bmeter\b/i },
  { id: 'meter', w: 34, label: 'മീറ്റർ പ്രവർത്തനക്കേട്', re: /(?:മീറ്റർ)[^.!?\n]{0,20}(?:കറങ്ങുന്നില്ല|ഓടുന്നില്ല|കേട്|പ്രവർത്തിക്കുന്നില്ല|തെളിയുന്നില്ല)/u },
  { id: 'meter', w: 32, label: 'meter display blank', re: /\bmeter\b[^.!?\n]{0,20}\b(?:display|screen)\b[^.!?\n]{0,24}\b(?:blank|off|nothing|not)\b/i },

  // Billing (account ledger / tariff charge, supply still on)
  { id: 'billing', w: 34, label: 'bill high/wrong/not received', re: /\b(?:bills?)\b[^.!?\n]{0,30}\b(?:high|higher|increased|wrong|excess|double|not received|missing|unusual)\b/i },
  { id: 'billing', w: 32, label: 'ബിൽ തുക കൂടിയത് / ബിൽ ലഭിക്കാത്തത്', re: /(?:ബിൽ|ബില്ലിൽ|കറന്റ് ബിൽ)[^.!?\n]{0,20}(?:കൂടി|തെറ്റ്|ലഭിക്ക|ലഭിച്ചില്ല|വന്നില്ല|കൂടുതൽ|കൂടുതലാണ്)/u },
  { id: 'billing', w: 30, label: 'payment not reflected on bill ledger', re: /\b(?:payment|paid|upi|online payment)\b[^.!?\n]{0,28}\b(?:not updated|not reflected|not credited|status not)\b/i },
  { id: 'billing', w: 28, label: 'switching tariff ambiguity context', re: /\b(?:adach)[a-z]*\b[^.!?\n]{0,20}\badhika\b/i },

  // Reconnection (paid or disconnection cause)
  { id: 'reconnection', w: 50, label: 'ബിൽ/പണം അടച്ചിട്ടും current ഇല്ല / മുടക്കം', re: /(?:ബിൽ|പൈസ|പണം|കുടിശ്ശിക)[^.!?\n]{0,22}(?:അടച്ചിട്ടും|അടച്ച്|തീർത്തിട്ടും)[^.!?\n]{0,32}(?:മുടക്ക|വരുന്നില്ല|വന്നില്ല|കണക്ഷൻ ഇല്ല|തിരിച്ചില്ല|current|വൈദ്യുതി)/u },
  { id: 'reconnection', w: 46, label: 'Manglish kudishika theerthittum varunnilla', re: /\b(?:kudishika|kudishikka|kudhisika)\b[^.!?\n]{0,26}\b(?:varunnilla|varunilla|varan illa|vannilla)\b/i },
  { id: 'reconnection', w: 42, label: 'disconnected then paid/cleared', re: /\b(?:disconnected|disconnection|supply (?:was )?cut|line (?:was )?cut)\b[^.!?\n]{0,60}\b(?:paid|cleared|credited)\b/i },
  { id: 'reconnection', w: 42, label: 'paid then disconnected / supply off', re: /\b(?:paid|cleared)\b[^.!?\n]{0,50}\b(?:disconnected|disconnection|still off|still disconnected|no supply)\b/i },
  { id: 'reconnection', w: 44, label: 'Paid bill മലയാളം', re: /ബിൽ അടച്ചിട്ടും/u },

  // New connection / service change (strict \bconnection\b so disconnection never matches)
  { id: 'connection', w: 44, label: 'പുതിയ വൈദ്യുതി ബന്ധം / കണക്ഷൻ', re: /പുതിയ[^.!?\n]{0,18}(?:വൈദ്യുതി ബന്ധം|കണക്ഷൻ|കണക്ഷന്|ബന്ധം)/u },
  { id: 'connection', w: 40, label: 'new connection for building/shop', re: /\bnew\s+(?:electricity\s+|power\s+|electric\s+)?connection\b/i },
  { id: 'connection', w: 44, label: 'increase / enhance load', re: /\b(?:increase|enhance|upgrade|addition)\b[^.!?\n]{0,24}\b(?:load|kw|kilowatt)\b/i },
  { id: 'connection', w: 44, label: 'load increase / enhancement', re: /\b(?:load|connected load)\s+(?:increase|enhancement|addition|extension|upgrade)\b/i },
  { id: 'connection', w: 40, label: 'ലോഡ് / കിലോവാട്ട് വർധനവ്', re: /(?:ലോഡ്|കിലോവാട്ട്)[^.!?\n]{0,30}(?:വർധി|വർധിപ്പിക്ക)/u },
  { id: 'connection', w: 40, label: 'switching / changing tariff or category', re: /\b(?:switching|change|changing|converting)\b[^.!?\n]{0,34}\b(?:tariff|domestic|commercial|category)\b/i },
  { id: 'connection', w: 40, label: 'temporary / construction connection', re: /\b(?:temporary|construction)\b[^.!?\n]{0,26}\b(?:connection|power|supply)\b/i },
  { id: 'connection', w: 42, label: 'മീറ്റർ / ലൈൻ സ്ഥാനം മാറ്റൽ', re: /(?:മീറ്റർ|ലൈൻ|കമ്പി)[^.!?\n]{0,30}(?:സ്ഥാനം മാറ്റ)/u },

  // Solar / net-metering
  { id: 'solar', w: 50, label: 'നെറ്റ് മീറ്ററിംഗ് യൂണിറ്റുകൾ', re: /നെറ്റ്\s*മീറ്ററിം[^.!?\n]{0,34}(?:യൂണിറ്റ്|ബിൽ|കണക്ക)/u },
  { id: 'solar', w: 36, label: 'solar inverter exporting / grid', re: /\bsolar\s+inverter\b/i },
];

const NEGATED_GUARD_PATTERNS = [
  // Patterns where a hazard word is explicitly negated ("no spark", "തീ ഇല്ല")
  { match: ['തീ ഇല്ല', 'തീ ഇല്ലപ്പോൾ', 'തീ ഇല്ലിപ്പോൾ', 'no fire', 'no flames', 'no smoke', 'പുക ഇല്ല'], group: 'fire' },
  { match: ['സ്പാർക്ക് ഇല്ല', 'സ്പാർക്ക് ഇല്ലാത്ത', 'no spark', 'no sparks', 'without sparking', 'spark ഇല്ല'], group: 'spark' },
];

function isHazardNegated(norm, hazardWordGroup) {
  return (NEGATED_GUARD_PATTERNS.find((g) => g.group === hazardWordGroup)?.match || []).some((p) => norm.includes(p));
}

function computeRuleScores(norm) {
  const scores = {};
  const matchedBy = {};
  const pairHits = (terms) => terms.some(([t]) => norm.includes(t));

  for (const id of CATEGORY_IDS) {
    scores[id] = 0;
    matchedBy[id] = [];
    for (const [phrase, weight] of RULES[id]) {
      if (!weight) continue;
      if (norm.includes(phrase)) {
        scores[id] += weight;
        matchedBy[id].push(phrase);
      }
    }
    // Deduplicate signals for display & cap repeated overlaps slightly
  }
  for (const rr of REGEX_RULES) {
    if (rr.re.test(norm)) {
      scores[rr.id] += rr.w;
      matchedBy[rr.id].push(rr.label);
    }
  }
  for (const id of CATEGORY_IDS) {
    matchedBy[id] = [...new Set(matchedBy[id])].slice(0, 8);
  }

  // Malayalam SOV context windows (words like കമ്പി ... പൊട്ടിമുറിഞ്ഞ് ... വീണിട്ട് separated by adjuncts)
  const windowPatterns = [
    { re: /(?:വയർ|കമ്പി|താരം)[^.!?।\n]{0,34}?(?:വീണ|മുറിഞ്ഞ|പൊള്ള|കത്തി|പൊട്ടി)/u, id: 'safety', weight: 46, label: 'വയർ/കമ്പി നാട്ട് തകരം (സന്ദർഭം)' },
    { re: /(?:wire|kambi)\b[^.!?\n]{0,40}?(?:veenu|veenju|murinju|polli|kathi)/i, id: 'safety', weight: 42, label: 'wire hazard phrase' },
    { re: /(?:പോൾ|പോസ്റ്റ്|post)[^.!?\n]{0,26}?(?:വീണ|തകർന്ന|വളഞ്ഞ|കേട്)/u, id: 'safety', weight: 32, label: 'പോൾ അപകടം' },
    { re: /(?:ട്രാൻസ്ഫോർമർ|transformer)[^.!?\n]{0,32}?(?:തീ|പുക|പൊട്ടിത്തെറി|ചൂട)/iu, id: 'safety', weight: 38, label: 'transformer heat/fire/smoke context' },
    { re: /(?:ലൈറ്റ്|light)[^.!?\n]{0,16}?(?:മിന്നുന്ന|മങ്ങിയ|മങ്ങുന്ന|മിഴിക്ക)/iu, id: 'voltage', weight: 26, label: 'light flicker/dim context' },
  ];
  for (const wp of windowPatterns) {
    if (wp.re.test(norm)) {
      scores[wp.id] += wp.weight;
      matchedBy[wp.id].push(wp.label);
    }
  }

  // Explicit negation guards on safety signals — recompute safety cleanly if "no fire/spark"
  const fireNegated = isHazardNegated(norm, 'fire');
  const sparkNegated = isHazardNegated(norm, 'spark');
  if (fireNegated || sparkNegated) {
    const safetyStrong =
      (!fireNegated && (norm.includes('തീ പിടിച്ച്') || norm.includes('caught fire') || norm.includes('on fire'))) ||
      (!sparkNegated && (norm.includes('സ്പാർക്ക്') || norm.includes('sparking') || norm.includes('തീപ്പൊരി'))) ||
      norm.includes('വയർ വീണ്') || norm.includes('വയർ വീണു') || norm.includes('കമ്പി വീണ്') || norm.includes('കമ്പി വീണു') ||
      norm.includes('fallen wire') || norm.includes('live wire') || norm.includes('ഷോക്ക്') || norm.includes('shock') ||
      norm.includes('പോൾ വീണു') || norm.includes('pole collapsed');
    if (!safetyStrong) {
      scores.safety = Math.min(scores.safety, 4);
      matchedBy.safety = matchedBy.safety.filter(
        (s) => !(/തീ|പുക|സ്പാർക്ക്|spark|fire|smoke|flame/.test(s) && ((fireNegated && /തീ|പുക|fire|smoke|flame/.test(s)) || (sparkNegated && /സ്പാർക്ക്|spark/.test(s)))),
      );
    }
  }

  // Domain disambiguation adjustments (contextual priors derived from electrical practice)
  const paidSignal =
    /paid (my |full )?bill|i paid|paid online|paid full|payment done|payment complete|paid through|arrears cleared|clearing pending|bill adach|paisa adach|bill അടച്ച|bill adach|പൈസ അടച്ച|പൈസ അടച്ചു|പണം അടച്ച|കുടിശ്ശിക തീർത്ത|ബിൽ പേയ്മെന്റ്|പേയ്‌മെന്റ് ചെയ്ത|പേയ്മെന്റ് ചെയ്ത|online ബിൽ അടച്ച/.test(norm);
  const disconnectedSignal =
    /disconnected|disconnection|ഡിസ്കണക്റ്റഡ്|ഡിസ്കണക്ടഡ്|കണക്റ്റ് ചെയ്യാൻ|കണക്ഷൻ മുടക്കി|കണക്ഷൻ മുടക്കിയ|വൈദ്യുതി മുടക്കി|വൈദ്യുതി മുടക്കിയ|കണക്ഷൻ ഇല്ല|current ഇല്ല|കറന്റ് ഇല്ല|വൈദ്യുതി ഇല്ല|line off|not reconnect|reconnect|reconnection|റീകണക്ഷൻ|പുനഃസ്ഥാപിക്ക|വീണ്ടും വന്നില്ല|വന്നില്ല|varunnilla|വീണ്ടും.*കണക്ഷൻ|കണക്ഷൻ വന്നില്ല/.test(norm);

  if (paidSignal && disconnectedSignal && !/പുതിയ കണക്ഷൻ/.test(norm)) {
    scores.reconnection += 72;
    scores.outage -= 22;
    scores.billing -= 22;
    matchedBy.reconnection.push('payment made + supply disconnected');
  }

  const solarSignal = /solar|സോളാർ|സോലാർ|നെറ്റ്\s*മീറ്ററി|നെറ്റ്മീറ്ററി|net[\s-]*meter|സോളാർ പാനൽ/i.test(norm);
  if (solarSignal) {
    scores.solar += 36;
    scores.meter = Math.round(scores.meter * 0.18);
    matchedBy.meter = matchedBy.meter.filter((s) => !/നെറ്റ്/.test(s));
  }

  const shiftSignal = /മീറ്റർ[^.,]{0,14}(?:മാറ്റ|സ്ഥാനം മാറ്റ|സ്ഥലം മാറ്റ|shift)|meter[^.,]{0,20}(?:shift|relocat)|ലൈൻ മാറ്റണം|line shifting/.test(norm);
  if (shiftSignal) {
    scores.connection += 58;
    scores.meter = Math.round(scores.meter * 0.25);
  }

  const streetExplicit =
    /സ്ട്രീറ്റ്|സ്ട്രീട്ട്|street ?light|street lamp|streetlamps|റോഡ് ലൈറ്റ്|റോഡിലെ ലൈറ്റ്|വീധി ലൈറ്റ്|തെരുവ് ലൈറ്റ്|തെരുവിലെ ലൈറ്റ്|വഴിയിലെ.*ലൈറ്റ്|പൊതു ?ലൈറ്റ്|public light|പോൾ ലൈറ്റ്|roadil light|veedhi light/.test(norm);
  if (streetExplicit) {
    scores.streetlight += 30;
    // Street lamp on road is not household supply outage unless home explicitly out too
    const homeExplicit = /വീട്ടിൽ|ഞങ്ങളുടെ വീട്|my house|my home|home power|house power/.test(norm) && !/എല്ലാവരുടെയും|പൊതു/.test(norm);
    if (!homeExplicit) scores.outage = Math.round(scores.outage * 0.35);
    if (scores.meter > scores.streetlight * 0.7 && !norm.includes('മീറ്റർ')) scores.meter *= 0.5;
  }

  const transformerExplicit = /ട്രാൻസ്ഫോ|ട്രാൻസ് ഫോ|transformer/.test(norm);
  const transformerActiveFire =
    transformerExplicit && (norm.includes('തീ പിടിച്ച') || norm.includes('തീ ഉണ്ട്') || norm.includes('തീപ്പൊരി') || norm.includes('on fire') || norm.includes('caught fire') || norm.includes('തീ പിടിക്കുന്നു') || norm.includes('പൊട്ടിത്തെറിച്ച') || norm.includes('blast') || norm.includes('പുക') || norm.includes('smoke') || norm.includes('തീ പിടിച്ചു'));

  if (transformerExplicit && !transformerActiveFire) {
    scores.transformer += 22;
    // Transformer fault as explicit root cause beats generic outage if both are strong
    if (scores.outage > 0 && scores.transformer >= scores.outage * 0.6 && !/solar/.test(norm)) {
      scores.transformer += 24;
      scores.outage = Math.round(scores.outage * 0.55);
    }
  }

  const billTopic = /ബിൽ|ബില്ല്|bill/i.test(norm);
  const explicitMeterFault = /മീറ്റർ ഓടുന്നു|മീറ്റർ വേഗത്തിൽ|മീറ്റർ കേട്|മീറ്റർ സ്ക്രീൻ ഇല്ല|മീറ്റർ ഡിസ്പ്ലേ ഇല്ല|meter running fast|meter screen.*(?:illa|blank)|meter display.*(?:blank|not)|meter കേട്|defective meter|faulty meter/.test(norm);
  if (explicitMeterFault) {
    scores.meter += 45;
    scores.billing = Math.round(scores.billing * 0.45);
  }

  // Vague meter vs bill confusion — do not guess blindly
  const unsureBillMeter = /(meter.*bill|bill.*meter|മീറ്റർ.*ബിൽ|ബിൽ.*മീറ്റർ)/.test(norm) && !explicitMeterFault &&
    /not sure|അറിയില്ല|confused|or മീറ്റർ|ഓ അല്ലെങ്കിൽ|അല്ലെങ്കിൽ|കൂടെ? പ്രശ്നം അറിയില്ല|തെറ്റ്/.test(norm);

  const scamSms = /(?:sms|സന്ദേശം|മെസ്സേജ്|whatsapp)/i.test(norm) &&
    /(?:disconnect|disconnection|മുടക്കുമെന്ന്|വിച്ഛേദിക്കുമെന്ന്)/i.test(norm) &&
    /(?:personal|പേഴ്സണൽ|scam|തട്ടിപ്പ്|link|ലിങ്ക്|വന്നു|message|sms)/i.test(norm);
  if (scamSms) {
    scores.billing += 42;
    scores.reconnection = Math.round(scores.reconnection * 0.35);
    scores.outage = Math.round(scores.outage * 0.3);
    if (!matchedBy.billing.includes('suspicious disconnection message (billing/scam check)')) matchedBy.billing.push('suspicious disconnection message (billing/scam check)');
  }
  if (solarSignal) {
    scores.billing = Math.round(scores.billing * 0.4);
  }
  const resolvedByContext = (paidSignal && disconnectedSignal && !norm.includes('പുതിയ കണക്ഷൻ')) || shiftSignal || solarSignal ||
    (streetExplicit && scores.streetlight >= 30) || explicitMeterFault || scamSms;

  return {
    scores,
    matchedBy,
    resolvedByContext,
    scamSms,
    flags: {
      paidSignal,
      disconnectedSignal,
      paidAndDisconnected: paidSignal && disconnectedSignal,
      solarSignal,
      shiftSignal,
      streetExplicit,
      transformerExplicit,
      transformerActiveFire,
      billTopic,
      explicitMeterFault,
      unsureBillMeter,
    },
  };
}

// ---------------------------------------------------------------------------
// TF-IDF + centroid + retrieval statistical model over curated utterances.
// Features: word unigrams/bigrams (Malayalam + Latin) and Malayalam root prefixes.
// ---------------------------------------------------------------------------
function featuresForText(text) {
  const norm = normalizeText(text);
  const tokens = norm.match(new RegExp(`[${ML_BLOCK}]+|[a-z0-9]+`, 'g')) || [];
  const feats = {};
  const add = (k, v = 1) => { feats[k] = (feats[k] || 0) + v; };

  const STOP_UNIGRAM = new Set(['no', 'not', 'in', 'on', 'at', 'to', 'for', 'and', 'the', 'is', 'it', 'my', 'our', 'of', 'a']);
  for (const t of tokens) {
    if ((t.length >= 2 || /^[0-9]+$/.test(t)) && !STOP_UNIGRAM.has(t)) add(`w:${t}`);
    const isMl = /[\u0D00-\u0D7F]/.test(t);
    if (isMl && t.length >= 4) {
      const chars = Array.from(t);
      if (chars.length >= 5) add(`p6:${chars.slice(0, 6).join('')}`, 1.4);
      if (chars.length >= 8) add(`p8:${chars.slice(0, 8).join('')}`, 0.9);
      // 4-char prefix catches fast phonetic variations too
      if (chars.length >= 5) add(`p4:${chars.slice(0, 4).join('')}`, 0.8);
    }
    if (!isMl && t.length >= 6 && !/^\d+$/.test(t)) {
      // Helps Manglish spelling variations like "kathunilla" / "kattunilla"
      add(`l3:${t.slice(0, 3)}`, 0.35);
    }
  }
  for (let i = 0; i < tokens.length - 1; i++) {
    add(`b:${tokens[i]}_${tokens[i + 1]}`, 1.2);
  }
  return feats;
}

class LocalTfIdfModel {
  constructor(examples) {
    this.examples = examples.map(([label, text]) => ({ label, text }));
    this.df = new Map();
    const docFeats = this.examples.map((e) => featuresForText(e.text));
    this.docFeats = docFeats;
    for (const f of docFeats) {
      for (const k of Object.keys(f)) this.df.set(k, (this.df.get(k) || 0) + 1);
    }
    this.N = examples.length;
    this.idf = new Map();
    for (const [k, df] of this.df.entries()) {
      this.idf.set(k, Math.log((1 + this.N) / (1 + df)) + 1);
    }
    this.vectors = docFeats.map((f) => this.toVector(f));
    this.centroids = {};
    this.normCentroids = {};
    for (const id of CATEGORY_IDS) {
      const sum = new Map();
      let count = 0;
      this.examples.forEach((e, idx) => {
        if (e.label !== id) return;
        count++;
        for (const [k, v] of this.vectors[idx].entries()) sum.set(k, (sum.get(k) || 0) + v);
      });
      if (count) for (const [k, v] of sum.entries()) sum.set(k, v / count);
      this.centroids[id] = sum;
      const n = this.norm(sum) || 1;
      const cNorm = new Map();
      for (const [k, v] of sum.entries()) cNorm.set(k, v / n);
      this.normCentroids[id] = cNorm;
    }
  }

  toVector(feats) {
    const v = new Map();
    for (const [k, val] of Object.entries(feats)) {
      const idf = this.idf.get(k);
      if (idf) v.set(k, val * idf);
    }
    const n = this.norm(v);
    for (const [k, val] of v.entries()) v.set(k, val / (n || 1));
    return v;
  }

  norm(map) {
    let s = 0;
    for (const v of map.values()) s += v * v;
    return Math.sqrt(s);
  }

  dot(a, b) {
    let s = 0;
    for (const [k, v] of a.entries()) {
      const bv = b.get(k);
      if (bv) s += v * bv;
    }
    return s;
  }

  predict(text) {
    const q = this.toVector(featuresForText(text));
    const centroidSims = {};
    for (const id of CATEGORY_IDS) {
      centroidSims[id] = this.dot(q, this.normCentroids[id]); // vectors are unit norm except centroids normalized by norm below
    }
    const simsByClass = Object.fromEntries(CATEGORY_IDS.map((id) => [id, []]));
    const refsByClass = Object.fromEntries(CATEGORY_IDS.map((id) => [id, []]));
    this.vectors.forEach((v, idx) => {
      const sim = this.dot(q, v);
      const label = this.examples[idx].label;
      simsByClass[label].push({ sim, text: this.examples[idx].text });
    });

    const rawClass = {};
    for (const id of CATEGORY_IDS) {
      const list = simsByClass[id].sort((a, b) => b.sim - a.sim);
      const top1 = list[0]?.sim || 0;
      const top3 = list.slice(0, 3).reduce((acc, x) => acc + x.sim, 0) / Math.max(1, Math.min(3, list.length));
      rawClass[id] = { sim: Math.max(0, top1) * 0.62 + Math.max(0, top3) * 0.38, centroid: centroidSims[id] || 0, refs: list.slice(0, 2) };
    }
    // Blend class retrieval similarity with centroid cosine
    const combined = {};
    for (const id of CATEGORY_IDS) combined[id] = rawClass[id].sim * 0.74 + Math.max(0, rawClass[id].centroid) * 0.26;
    const probs = softmax(Object.values(combined).map((v) => v * 22), CATEGORY_IDS);
    const topId = Object.entries(probs).sort((a, b) => b[1] - a[1])[0][0];
    return {
      probs,
      topId,
      topSimilarity: combined[topId] || 0,
      references: rawClass[topId].refs.map((r) => r.text),
    };
  }
}

function softmax(values, labels) {
  const maxV = Math.max(...values);
  const exps = values.map((v) => Math.exp(Math.max(-50, v - maxV)));
  const sum = exps.reduce((a, b) => a + b, 0) || 1;
  return Object.fromEntries(labels.map((id, i) => [id, exps[i] / sum]));
}

let cachedModel = null;
export function getModel() {
  if (!cachedModel) cachedModel = new LocalTfIdfModel(TRAINING_EXAMPLES);
  return cachedModel;
}

// Pre-warm model lazily on first call

// ---------------------------------------------------------------------------
// Gazetteer & entity extraction
// ---------------------------------------------------------------------------
function cleanLocCandidate(raw) {
  return raw
    .replace(/\b(since|for|from|and|is|are|was|here|please|current|power|bill|meter)\b.*$/i, '')
    .replace(/(മുതൽ|മുതലായി|അവിടെ|അവിടേക്ക്|സ്ഥലത്ത്|പ്രശ്നം|കറന്റ്|വൈദ്യുതി).*$/u, '')
    .replace(/^[\s,:—-]+|[\s,:—-]+$/g, '')
    .slice(0, 48)
    .trim();
}

export function extractDistrict(text) {
  const norm = normalizeText(text);
  for (const d of DISTRICTS) {
    const aliases = DISTRICT_ALIASES[d.id] || [d.id.toLowerCase()];
    for (const a of aliases) {
      if (norm.includes(a.toLowerCase())) {
        return { district: d.id, districtMl: d.ml, matched: a };
      }
    }
  }
  return { district: '', districtMl: '', matched: '' };
}

export function extractLandmark(text) {
  const norm = normalizeText(text);
  let best = null;
  // Prefer specific localities over generic district names
  for (const loc of LOCALITIES) {
    const candidates = [
      loc.name.toLowerCase(),
      loc.ml,
      ...(loc.ml.endsWith('്') && loc.ml.length >= 5 ? [loc.ml.slice(0, -1)] : []),
      ...(loc.aliases || []),
    ];
    for (const c of candidates) {
      if (c && norm.includes(c)) {
        // Ignore "town" suffix doubling if we already have a fuller locality
        if (!best || loc.name.length > best.loc.name.length) best = { loc, matchedText: c };
      }
    }
  }
  if (best) {
    // If original matched Malayalam stem, keep readable original casing where possible
    const isMlMatch = /[\u0D00-\u0D7F]/.test(best.matchedText);
    const landmark = isMlMatch ? best.loc.ml : best.loc.name;
    return {
      landmark,
      landmarkMl: best.loc.ml,
      landmarkCanonical: best.loc.name,
      localityDistrict: best.loc.district,
    };
  }

  // Fallback: phrase after near / opposite / അടുത്ത് context
  let m = text.match(/(?:\bnear\s+(?:the\s+)?|\bopposite\s+|\bopp\.?\s+)([^,;.!?\n]{2,48})/i);
  if (m) {
    const c = cleanLocCandidate(m[1]);
    if (c.length >= 2 && !/^(my|our|the|home|house)$/i.test(c)) {
      return { landmark: c, landmarkMl: '', landmarkCanonical: '', localityDistrict: '' };
    }
  }
  // Malayalam "<place> അടുത്ത്/സമീപം"
  m = norm.match(new RegExp(`([^,;.!?\\s]+(?:\\s+[^,;.!?\\s]+){0,2})\\s+(?:അടുത്ത്|സമീപം|സമീപത്ത്)`));
  if (m) {
    const stop = new Set(['റോഡിലെ', 'റോഡിൽ', 'വീട്ടിൽ', 'ഞങ്ങളുടെ', 'വീടിന്റെ', 'മീറ്ററിന്റെ', 'പോളിന്']);
    const parts = m[1].split(/\s+/).filter((p) => !stop.has(p));
    const c = parts.slice(-2).join(' ');
    if (c && c.length >= 2) return { landmark: c, landmarkMl: c, landmarkCanonical: '', localityDistrict: '' };
  }

  // Capitalized English place phrase ending with Road/Junction/etc.
  m = text.match(/\b([A-Z][a-z]+(?:\s+[A-Z][a-z]+){0,2}\s+(?:Road|Junction|Bypass|Hospital|School|Nagar|Colony|Beach|Market))\b/);
  if (m && !/^Power|^Current|^Street Light/.test(m[1])) {
    return { landmark: m[1], landmarkMl: '', landmarkCanonical: m[1], localityDistrict: '' };
  }

  return { landmark: '', landmarkMl: '', landmarkCanonical: '', localityDistrict: '' };
}

function extractScope(norm) {
  const premisesPatterns = [
    'ഞങ്ങളുടെ വീട്ടിൽ മാത്രം', 'വീട്ടിൽ മാത്രം', 'വീട്ടില് മാത്രം', 'വീട്ടിൽ മാത്ര', 'വീട്ടിൽ മാത്രം കറന്റ് ഇല്ല',
    'only my house', 'only my home', 'my house only', 'only our house', 'premises only', 'only our premises', 'only in our premises',
    'മറ്റ് വീടുകളിൽ ഉണ്ട്', 'മറ്റുള്ളവരുടെ വീട്ടിൽ ഉണ്ട്', 'അയൽവാസികളുടെ വീട്ടിൽ ഉണ്ട്', 'neighbours have power', 'neighbors have power', 'neighbours kku current und', 'others have power', 'next house has power',
    'മറ്റുള്ളവർക്ക് current ഉണ്ട്', 'മറ്റുള്ളവരുടെയും വീട്ടിൽ', 'other houses have power',
  ];
  const neighbourhoodPatterns = [
    'അയൽവാസികളുടെ വീട്ടിലും ഇല്ല', 'അയൽവാസികൾക്കും ഇല്ല', 'അയൽവാസികളുടെ വീട്ടിലും', 'എല്ലാവരുടെയും current ഇല്ല', 'എല്ലാവരുടെയും വൈദ്യുതി',
    'neighbours also', 'neighbors also', 'neighbours um illa', 'neighbours kum illa', 'neighbours also have', 'whole street', 'entire area',
    'full area', 'whole area', 'entire colony', 'whole locality', 'nearby houses also', 'all nearby houses', 'നൂറോളം വീടുകളിൽ',
    'മുഴുവൻ പ്രദേശത്തും', 'പരിസരത്തുള്ളവരുടെ വീട്ടിലും',
  ];
  if (premisesPatterns.some((p) => norm.includes(p))) return 'premises_only';
  if (neighbourhoodPatterns.some((p) => norm.includes(p))) return 'neighbourhood';
  return 'unknown';
}

function extractAreaType(norm) {
  if (/മലയോരം|മലയിടുക്ക്|കാടിനുള്ളിൽ|വനമേഖല|hilly|difficult area|forest area|difficult terrain|tribal colony/.test(norm)) return 'difficult';
  if (/ഗ്രാമം|ഗ്രാമപ്രദേശം|പഞ്ചായത്ത്|പഞ്ചായത്തിലെ|panchayat|village|rural/.test(norm)) return 'rural';
  return 'urban';
}

function extractDuration(norm) {
  const unitMap = [
    { re: /മണിക്കൂറ്|മണിക്കൂർ|മണിക്കൂറായി|മണിക്കൂറായ്|manikoor|manikkoor|hours?|hrs?\b/, factor: 1, label: 'hours', labelMl: 'മണിക്കൂർ' },
    { re: /ദിവസം|ദിവസമായി|ദിവസക്കാലം|divasam|divasamayi|days?\b/, factor: 24, label: 'days', labelMl: 'ദിവസം' },
    { re: /മിനിറ്റ്|മിനിറ്റായി|minutes?\b|mins?\b/, factor: 1 / 60, label: 'minutes', labelMl: 'മിനിറ്റ്' },
  ];
  const wordToNum = {
    one: 1, two: 2, three: 3, four: 4, five: 5, six: 6, seven: 7, eight: 8, nine: 9, ten: 10, twelve: 12, twenty: 20, 'twenty four': 24,
    ഒന്ന്: 1, ഒരു: 1, രണ്ട്: 2, രണ്ട: 2, മൂന്ന്: 3, മൂന്ന: 3, നാല്: 4, നാലു: 4, അഞ്ച്: 5, ആറ്: 6, ഏഴ്: 7, എട്ട്: 8, ഒമ്പത്: 9, ഒൻപത്: 9,
    പത്ത്: 10, പന്ത്രണ്ട്: 12, ഇരുപത്തി: 20, ഒരാഴ്ച: 1, ഒരു: 1, ആഴ്ച: 1,
  };
  for (const u of unitMap) {
    const m = norm.match(new RegExp(`(\\d+(?:\\.\\d+)?)\\s*(${u.re.source})`));
    if (m) {
      const n = Number(m[1]);
      return { durationText: `${n} ${u.label}`, durationHours: n * u.factor, matchedPhrase: m[0] };
    }
    for (const [w, n] of Object.entries(wordToNum)) {
      const re = new RegExp(`${w}\\s+(${u.re.source})`);
      const wm = norm.match(re);
      if (wm) {
        const unitIsWeek = /ആഴ്ച/.test(w);
        const hours = unitIsWeek ? n * 24 * 7 : n * u.factor;
        const cleanNum = unitIsWeek ? `${n} week` : `${n} ${u.label}`;
        return { durationText: cleanNum, durationHours: hours, matchedPhrase: wm[0] };
      }
    }
  }
  const phrases = [
    ['since morning', 'Since this morning', 'രാവിലെ മുതൽ', 5],
    ['രാവിലെ മുതൽ', 'Since this morning', 'രാവിലെ മുതൽ', 5],
    ['since yesterday', 'Since yesterday', 'ഇന്നലെ മുതൽ', 24],
    ['ഇന്നലെ മുതൽ', 'Since yesterday', 'ഇന്നലെ മുതൽ', 24],
    ['ഇന്നലെയ്ക്ക് മുതൽ', 'Since yesterday', 'ഇന്നലെ മുതൽ', 24],
    ['innale muthal', 'Since yesterday', 'ഇന്നലെ മുതൽ', 24],
    ['since last night', 'Since last night', 'കഴിഞ്ഞ രാത്രി മുതൽ', 12],
    ['കഴിഞ്ഞ രാത്രി', 'Since last night', 'കഴിഞ്ഞ രാത്രി', 12],
    ['റാത്രി മുതൽ', 'Since last night', 'രാത്രി മുതൽ', 12],
    ['കഴിഞ്ഞ ദിവസം', 'Since yesterday', 'കഴിഞ്ഞ ദിവസം', 24],
  ];
  for (const [key, en, ml, hrs] of phrases) {
    if (norm.includes(key)) return { durationText: key === en || key === ml ? en : key, durationLabelMl: ml, durationHours: hrs, matchedPhrase: key };
  }
  return { durationText: '', durationLabelMl: '', durationHours: null, matchedPhrase: '' };
}

function extractBillAmounts(norm) {
  const results = [];
  const patterns = [
    /(?:₹|rs\.?\s*|inr\s*|rupees?\s+|രൂപ\s*)([0-9]{2,6}(?:\.[0-9]{1,2})?)/g,
    /([0-9]{2,6}(?:\.[0-9]{1,2})?)\s*(?:₹|rs\.?\b|rupees?|രൂപ)/g,
  ];
  for (const re of patterns) {
    let m;
    while ((m = re.exec(norm)) !== null) results.push(Number(m[1]));
  }
  let normalAmount = null;
  const nm = norm.match(/(?:normally|usually|സാധാരണയായി|സാധാരണം|സാധാരണം|സാധാരണം വരുന്നത്|സാധാരണം.*ബിൽ|സാധാരണ.*റീഡിങ്)[^\d₹]{0,18}(?:₹|rs\.?\s*)?(\d{2,5})/);
  if (nm) normalAmount = Number(nm[1]);
  // Pattern "normally 900 mathram" or "normally 900 aanu"
  const nm2 = norm.match(/(?:normally|usually|സാധാരണ\s+ബിൽ|സാധാരണ\s+ഉപയോഗം)\s*(?:of|is|about)?\s*(\d{2,5})/);
  if (!normalAmount && nm2) normalAmount = Number(nm2[1]);

  let billAmount = results.find((n) => n !== normalAmount) || results[0] || null;
  const billNumMatch = norm.match(/(?:bill|ബിൽ)\D{0,15}(\d{3,5})/);
  if (!billAmount && billNumMatch) billAmount = Number(billNumMatch[1]);
  return { billAmount, normalAmount };
}

function buildAdvisories(categoryId, flags, entities, transcript) {
  const advisories = [];
  const norm = normalizeText(transcript);
  if (categoryId === 'outage' && entities.scope === 'premises_only') {
    advisories.push({
      tone: 'warning',
      titleEn: 'Only your premises affected — check MCB first',
      bodyEn: 'Since nearby houses have power, first check your main MCB / RCCB trip switch. KSEB covers supply up to the service fuse/meter; internal wiring faults need a licensed electrician.',
      titleMl: 'നിങ്ങളുടെ വീട്ടിൽ മാത്രം — ആദ്യം MCB പരിശോധിക്കൂ',
      bodyMl: 'സമീപത്തെ വീടുകളിൽ കറന്റ് ഉണ്ടെങ്കിൽ ആദ്യം മെയിൻ MCB / RCCB ട്രിപ്പാകലോ എന്ന് പരിശോധിക്കുക. വീടിനകത്തിലെ വയറിംഗ് കേടിന് അനുമതിയുള്ള ഇലക്ട്രീഷ്യനെ വിളിക്കുക.',
    });
  }
  if (categoryId === 'streetlight') {
    advisories.push({
      tone: 'info',
      titleEn: 'Ownership check: KSEB or Local Self-Government',
      bodyEn: 'Some street lights are maintained by your Municipality / Panchayat rather than KSEB. Location/pole number helps route it to the right maintainer — verify at kseb.in/contact or with your local body.',
      titleMl: 'നിലനിർത്തൽ: KSEB അല്ലെങ്കിൽ ഭാരത് സ്ഥലീയ ഭരണകൂടം?',
      bodyMl: 'ചില വീധി ലൈറ്റുകൾ മുനിസിപ്പാലിറ്റി / പഞ്ചായത്താണ് പരിപാലിക്കുന്നത്. പോൾ നമ്പറോ സ്ഥലമോ അറിയിച്ചാൽ അനുയോജ്യ സ്ഥാപനത്തിലേക്ക് എത്തിക്കാം.',
    });
  }
  if (categoryId === 'safety' || flags?.transformerActiveFire) {
    advisories.push({
      tone: 'danger',
      titleEn: 'Electrical safety — stay away from live equipment',
      bodyEn: 'Stay at least 8 metres (30 ft) away. Never touch fallen wires, poles or anyone in contact with electricity. Call KSEB Electrical Emergency 9496010101 now; call 112 if anyone is injured or fire is spreading.',
      titleMl: 'വൈദ്യുതി സുരക്ഷ — 8 മീറ്റർ അകലെ നില്ക്കുക',
      bodyMl: 'വയറിലോ ട്രാൻസ്ഫോർമറിലോ പോസ്റ്റിലോ നേരിട്ട് തൊടരുത്. കുറഞ്ഞത് 8 മീറ്റർ അകലെയായി മറ്റുള്ളവരെ മാറ്റുക. ഉടൻ 9496010101-ലും ജീവനോ മരണോ അപകടമുണ്ടെങ്കിൽ 112-ലും വിളിക്കുക.',
    });
  }
  const scamSignal = Boolean(flags?.scamSms);
  if (scamSignal) {
    advisories.push({
      tone: 'warning',
      titleEn: 'Beware of disconnection SMS scams',
      bodyEn: 'Do not open links or pay personal UPI numbers from suspicious "power cut tonight" messages. Official KSEB SMS sender IDs end with KSEBIT and official automated voice alerts come from 8048214203. Verify only on wss.kseb.in or by calling 1912.',
      titleMl: 'ബിൽ മുടക്കൽ തട്ടിപ്പ് സന്ദേശങ്ങൾ പരിശോധിക്കൂ',
      bodyMl: 'തബ്ബലെ ബിൽ അടക്കാനുള്ള ലിങ്കുകളോ യു.പി.ഐ. നമ്പറുകളോ വഴി പൈസ അയക്കരുത്. ഔദ്യോഗിക SMS അയക്കുന്നതിൽ സന്ദർശക ID-യുടെ അവസാനം KSEBIT ഉണ്ടാകും. പരിശോധിക്കാൻ 1912 അല്ലെങ്കിൽ wss.kseb.in.',
    });
  }
  if (categoryId === 'connection') {
    advisories.push({
      tone: 'info',
      titleEn: 'Apply online on KSEB Web Self Service',
      bodyEn: 'New connections, load changes and tariff/ownership changes are handled through KSEB WSS applications by the Assistant Engineer of your Section. This intake prepares and pre-fills your details so you do not miss them.',
      titleMl: 'ഔദ്യോഗിക അപേക്ഷ KSEB WSS പോർട്ടൽ വഴി',
      bodyMl: 'പുതിയ കണക്ഷൻ, ലോഡ് വർധനവ്, പേര്/ടാരിഫ് മാറ്റം എന്നിവ സെക്ഷൻ അസിസ്റ്റന്റ് എഞ്ചിനിയറുടെ ഓഫീസിലൂടെയാണ്. WSS പോർട്ടലിലൂടെ ഓൺലൈനായി അപേക്ഷിക്കാം.',
    });
  }
  return advisories;
}

const PAIR_QUESTIONS = [
  {
    pair: ['billing', 'meter'],
    en: 'Is the issue with the bill amount on your bill, or with the meter itself (not running / display blank / running too fast)?',
    ml: 'പ്രശ്നം ബിലിന്റെ തുകയിലാണോ, അതോ മീറ്ററിന്റെ പ്രവർത്തനത്തിലാണോ (ഡിസ്പ്ലേ ഇല്ല / മീറ്റർ കേട് / വേഗത്തിൽ ഓടുന്നു)?',
  },
  {
    pair: ['outage', 'voltage'],
    en: 'Has electricity gone completely off, or is power still coming but too dim or fluctuating?',
    ml: 'കറന്റ് പൂർണ്ണമായി പോയോ, അതോ വൈദ്യുതി ഉണ്ട് എന്നാൽ വോൾട്ടേജ് കുറവോ മിന്നലോ ആണോ പ്രശ്നം?',
  },
  {
    pair: ['outage', 'reconnection'],
    en: 'Was your supply disconnected over unpaid bills, or is this a general power cut / fuse-off in your area?',
    ml: 'കുടിശ്ശിക ബിൽ കാരണം കണക്ഷൻ മുടക്കിയതാണോ, അതോ പ്രദേശത്ത് പൊതുവായ പവർ കട്ട്/ഫ്യൂസ് ഓഫാണോ?',
  },
  {
    pair: ['meter', 'connection'],
    en: 'Is your existing meter defective, or are you asking for a new connection / shifting / load change?',
    ml: 'നിലവിലെ മീറ്ററിൽ കേടാണോ, അതോ പുതിയ കണക്ഷൻ / ലോഡ് വർധനവ് / മീറ്റർ സ്ഥാനം മാറ്റലാണോ ആവശ്യം?',
  },
  {
    pair: ['connection', 'outage'],
    en: 'Do you already have an electricity connection that lost power, or do you need a brand-new connection?',
    ml: 'നിങ്ങൾക്ക് മുമ്പേ ഉള്ള കണക്ഷനാണ് വൈദ്യുതി പോയത്, അതോ പുതിയ കണക്ഷൻ ആവശ്യമാണോ?',
  },
  {
    pair: ['streetlight', 'outage'],
    en: 'Is it the public street light that is faulty, or power supply inside your home/premises?',
    ml: 'റോഡിലെ പൊതു വീധി ലൈറ്റാണ് കേടോ, അതോ നിങ്ങളുടെ വീടിനകത്തെ വൈദ്യുതി തടസ്സമോ?',
  },
  {
    pair: ['solar', 'billing'],
    en: 'Is it solar/net-meter export units or net meter reading, or a general high-bill problem?',
    ml: 'സോളാർ / നെറ്റ് മീറ്റർ യൂണിറ്റുകളുടെ പ്രശ്നമാണോ, അതോ പൊതുവായ ബിൽ തുകയുടെ പ്രശ്നമാണോ?',
  },
];

export function classifyComplaint(rawText, options = {}) {
  const text = String(rawText || '').trim();
  const norm = normalizeText(text);
  const language = detectLanguage(text);
  const { scores: ruleScores, matchedBy, flags, resolvedByContext, scamSms } = computeRuleScores(norm);
  const model = getModel();
  const ml = model.predict(text);

  // Blend rule-derived distribution with local TF-IDF retrieval/centroid model.
  const ruleProbs = softmax(
    CATEGORY_IDS.map((id) => {
      const raw = Math.max(0, ruleScores[id]);
      return raw <= 0 ? -4.5 : raw / 12;
    }),
    CATEGORY_IDS,
  );
  let combined = {};
  for (const id of CATEGORY_IDS) {
    combined[id] = ruleProbs[id] * 0.55 + ml.probs[id] * 0.42 + 0.03 / CATEGORY_IDS.length;
  }
  const combinedSum = Object.values(combined).reduce((a, b) => a + b, 0) || 1;
  for (const id of CATEGORY_IDS) combined[id] /= combinedSum;

  const ranked = Object.entries(combined).sort((a, b) => b[1] - a[1]);
  const topCombinedId = ranked[0][0];
  const secondCombinedId = ranked[1][0];
  const topP = ranked[0][1];
  const margin = topP - ranked[1][1];
  const maxRuleRaw = Math.max(...Object.values(ruleScores));

  const safetyMinThreshold = flags.transformerActiveFire ? 10 : 34;
  const safetyLocked = (ruleScores.safety >= safetyMinThreshold && matchedBy.safety.length > 0) ||
    (ruleScores.safety >= 22 && flags.transformerActiveFire);

  const modelCategoryId = safetyLocked ? 'safety' : topCombinedId;
  let selectedCategoryId = options.categoryOverride && CATEGORY_MAP[options.categoryOverride]
    ? options.categoryOverride
    : modelCategoryId;
  const hasValidOverride = Boolean(options.categoryOverride && CATEGORY_MAP[options.categoryOverride]);
  const isManualSelection = hasValidOverride && !options.fieldRefresh;
  const userConfirmedThisCategory = hasValidOverride && Boolean(options.userSelectedCategory);
  const wasOverridden = isManualSelection && selectedCategoryId !== modelCategoryId;

  // ---------------- Entity extraction ----------------
  const runs = extractSpokenDigitRuns(text);
  const exactConsumer = runs.find((r) => r.digits.length === 13);
  const suspiciousRuns = runs.filter((r) => {
    if (r.digits.length === 13 || r.digits.length === 10) return false;
    if (r.digits.length === 12 && r.digits.startsWith('91')) return false;
    return r.digits.length >= 11 && r.digits.length <= 16;
  });
  const phoneRun = runs.find((r) => r.digits.length === 10 && /^[6-9]/.test(r.digits)) ||
    runs.find((r) => r.digits.length === 12 && r.digits.startsWith('91') && /^[6-9]/.test(r.digits.slice(2)));

  const districtInfo = extractDistrict(text);
  const landmarkInfo = extractLandmark(text);
  const district = districtInfo.district || landmarkInfo.localityDistrict || '';
  const scope = extractScope(norm);
  const areaType = extractAreaType(norm);
  const duration = extractDuration(norm);
  const amounts = extractBillAmounts(norm);

  const voltMatch = norm.match(/(\d{2,3})\s*(?:v\b|volts?|വോൾട്ട്|വോൾട്ടേജ്)/);
  const voltRange = norm.match(/(\d{2,3})\s*(?:to|-|–)\s*(\d{2,3})\s*(?:volts?|വോൾട്ട്)?/);
  const voltageReading = voltRange
    ? (Number(voltRange[1]) <= Number(voltRange[2]) ? `${voltRange[1]}–${voltRange[2]} V` : `${voltRange[2]}–${voltRange[1]} V`)
    : voltMatch ? `${voltMatch[1]} V` : '';

  const loadMatch = norm.match(/(\d+(?:\.\d+)?)\s*(?:kw\b|k\.w|kilowatt|കെ ഡബ്ല്യു|കിലോവാട്ട്)/);
  const loadKw = loadMatch ? `${loadMatch[1]} kW` : '';

  const poleMatch = norm.match(/(?:pole\s*(?:no\.?|number|#)\s*[:#]?\s*([a-z0-9/-]{2,18})|പോൾ\s*നമ്പർ\s*([0-9]{1,6})|പോസ്റ്റ്\s*(?:നമ്പർ)?\s*([0-9]{1,6}))/);
  const poleNumber = poleMatch ? (poleMatch[1] || poleMatch[2] || poleMatch[3] || '').toUpperCase() : '';

  let subIssue = '';
  if (/പുതിയ കണക്ഷൻ|new connection|new electricity connection|പുതിയ വീട്ടിലേക്ക്|pudiya connection|പുതിയ വൈദ്യുതി ബന്ധം|പുതിയ വൈദ്യുതി|പുതിയ ബന്ധം/.test(norm)) subIssue = 'new';
  else if (/load വർധനവ്|ലോഡ് വർധനവ്|load increase|load enhancement|load vardhanam|kw ആക്കണം|വർധിപ്പിക്കാൻ അപേക്ഷ|increase.*(?:load|kw)/.test(norm)) subIssue = 'load';
  else if (/tariff|ടാരിഫ്|switching.*(?:domestic|commercial)/.test(norm)) subIssue = 'tariff';
  else if (/ownership|പേര് മാറ്റ|പേരുമാറ്റം|name transfer|ഉടമസ്ഥ/.test(norm)) subIssue = 'ownership';
  else if (/താത്കാലിക|temporary/.test(norm)) subIssue = 'temporary';
  else if (/സ്ഥാനം മാറ്റ|സ്ഥലം മാറ്റ|shifting|line shift|മീറ്റർ മാറ്റ|ലൈൻ മാറ്റ/.test(norm)) subIssue = 'shift';

  const longRun = runs.find((r) => r.digits.length > 13 && r.digits.length <= 16);
  const partialConsumer = suspiciousRuns.find((r) => r.digits.length < 13);
  let consumerNumber = exactConsumer ? exactConsumer.digits : '';
  if (longRun && !exactConsumer) consumerNumber = '';
  const invalidConsumerLength = longRun ? longRun.digits.length : partialConsumer ? partialConsumer.digits.length : (suspiciousRuns[0]?.digits.length || 0);
  const invalidConsumerRaw = longRun?.digits || partialConsumer?.digits || (invalidConsumerLength ? suspiciousRuns[0]?.raw : '') || '';

  const entities = {
    consumerNumber,
    phone: phoneRun ? (phoneRun.digits.length === 12 ? phoneRun.digits.slice(2) : phoneRun.digits) : '',
    landmark: landmarkInfo.landmark || '',
    landmarkMl: landmarkInfo.landmarkMl || '',
    landmarkCanonical: landmarkInfo.landmarkCanonical || '',
    district,
    areaType,
    scope,
    durationText: duration.durationText || '',
    billAmount: amounts.billAmount || '',
    normalAmount: amounts.normalAmount || '',
    voltageReading,
    loadKw,
    poleNumber,
    subIssue,
  };

  const entitiesOverride = options.entitiesOverride || {};
  const allowedFields = [
    'consumerNumber', 'phone', 'landmark', 'district', 'areaType', 'scope',
    'durationText', 'billAmount', 'normalAmount', 'voltageReading', 'loadKw', 'poleNumber', 'subIssue',
  ];
  for (const key of allowedFields) {
    if (Object.prototype.hasOwnProperty.call(entitiesOverride, key)) {
      const v = entitiesOverride[key];
      entities[key] = (key === 'consumerNumber' || key === 'phone')
        ? String(v ?? '').replace(/\D/g, '')
        : (v ?? '');
    }
  }
  if (entities.district && !DISTRICTS.some((d) => d.id === entities.district)) entities.district = '';

  // ---------------- Ambiguity & Confidence Gate ----------------
  const domainVocab = /(?:current|കറന്റ്|power|electricity|vaidyuthi|വൈദ്യുതി|വിദ്യുത്|voltage|വോൾട്ടേജ്|വോൾട്ട്|meter|മീറ്റർ|bill|ബിൽ|billing|connection|കണക്ഷൻ|transformer|ട്രാൻസ്ഫോർമർ|solar|സോളാർ|സോലാർ|street\s*light|സ്ട്രീറ്റ്|വീധി|wire|വയർ|കമ്പി|kambi|vayar|pole|പോൾ|പോസ്റ്റ്|line|ലൈൻ|fuse|ഫ്യൂസ്|kseb|reconnect|disconnected|മുടക്ക|supply)/i.test(norm);
  const greetingOnly = text.length > 0 && text.length < 30 &&
    /^(hi|hello|hey|namaste|namaskaram|നമസ്കാരം|ഹലോ|helloo)\b[!. ]*$/i.test(text);
  const outOfScope = !safetyLocked && !domainVocab && maxRuleRaw < 15 && ml.topSimilarity < 0.22;

  const marginP = Math.max(0, Math.min(1, margin / 0.35));
  const strength = Math.min(1, Math.min(1, maxRuleRaw / 48) * 0.5 + Math.min(1, ml.topSimilarity / 0.5) * 0.5);
  let confidence;
  if (safetyLocked) {
    confidence = ruleScores.safety >= 60 ? 97 : ruleScores.safety >= 40 ? 95 : 91;
  } else if (outOfScope || greetingOnly) {
    confidence = Math.max(24, Math.min(40, Math.round(28 + ml.topSimilarity * 60)));
  } else if (maxRuleRaw >= 12 || ml.topSimilarity >= 0.24) {
    confidence = Math.min(97, Math.round(56 + 34 * marginP + 10 * strength));
  } else {
    confidence = Math.max(40, Math.round(34 + strength * 95 + 12 * marginP));
  }

  let ambiguity = { needed: false, reasonEn: '', reasonMl: '', promptEn: '', promptMl: '', options: [], resolvedByCaller: false, outOfScope: false };
  const unsurePhrase = /അറിയില്ല|not sure|confused|confusion|sure അല്ല|sure അല്ലാത്ത|\bmaybe\b|\bperhaps\b|അല്ലെങ്കിൽ ഏതോ|മീറ്റർ പ്രശ്നമോ ബിൽ പ്രശ്നമോ/i.test(norm);
  const mentionsMeter = /മീറ്റർ|മീറ്ററിലെ|\bmeter\b/i.test(norm);
  const mentionsBill = /ബിൽ|ബില്ല്|\bbill\b/i.test(norm);

  if (isManualSelection || userConfirmedThisCategory) {
    ambiguity.needed = false;
    ambiguity.resolvedByCaller = true;
    if (isManualSelection) confidence = Math.max(confidence, wasOverridden ? 88 : 92);
  } else if (safetyLocked) {
    // Never ask trivia between safety hazard and another class
  } else {
    let a = modelCategoryId;
    let b = secondCombinedId !== a ? secondCombinedId : ranked.find(([id]) => id !== a)?.[0];

    if (flags.unsureBillMeter || (unsurePhrase && mentionsMeter && mentionsBill)) {
      a = ruleScores.meter >= ruleScores.billing ? 'meter' : 'billing';
      b = a === 'meter' ? 'billing' : 'meter';
    }

    const closeTopicPair = !resolvedByContext && Math.abs(combined[a] - combined[b]) < 0.06 && confidence < 76 && combined[b] > 0.16;
    const explicitUnsure = flags.unsureBillMeter || (unsurePhrase && (domainVocab || ruleScores[a] > 0));

    if (outOfScope || greetingOnly) {
      ambiguity = {
        needed: true,
        outOfScope: true,
        reasonEn: 'This did not sound like an electricity complaint yet',
        reasonMl: 'ഇത് വൈദ്യുതി പരാതിയായി വ്യക്തമല്ല',
        promptEn: 'Which of these best matches what happened? You can also speak again in your own words.',
        promptMl: 'നിങ്ങൾ പറയുന്ന പ്രശ്നം ഇതിൽ ഏതാണ്? അല്ലെങ്കിൽ വീണ്ടും പറയൂ.',
        options: ['outage', 'billing', 'meter', 'safety'],
        resolvedByCaller: false,
      };
      selectedCategoryId = outOfScope ? modelCategoryId : selectedCategoryId;
      confidence = Math.min(confidence, 38);
    } else if (explicitUnsure || closeTopicPair) {
      const pair = [a, b].filter(Boolean);
      const qpair = PAIR_QUESTIONS.find((q) => (q.pair[0] === pair[0] && q.pair[1] === pair[1]) || (q.pair[1] === pair[0] && q.pair[0] === pair[1]));
      ambiguity = {
        needed: true,
        outOfScope: false,
        reasonEn: explicitUnsure ? 'Caller sounded unsure between two types of issue' : 'Two categories have similar scores',
        reasonMl: explicitUnsure ? 'ഉപഭോക്താവ് തനിക്ക് ഉറപ്പില്ലാതെ രണ്ട് വിഷയങ്ങൾ ചേർത്ത് പറഞ്ഞു' : 'രണ്ട് വിഭാഗങ്ങൾക്കും ഏറ്റക്കുറച്ച് സമാന സ്കോർ',
        promptEn: qpair ? qpair.en : `Which fits better: ${CATEGORY_MAP[pair[0]].shortReasonEn} or ${CATEGORY_MAP[pair[1]].shortReasonEn}?`,
        promptMl: qpair ? qpair.ml : `${CATEGORY_MAP[pair[0]].nameMl} അല്ലെങ്കിൽ ${CATEGORY_MAP[pair[1]].nameMl} — ഏതാണ്?`,
        options: pair,
        resolvedByCaller: false,
      };
      confidence = Math.min(confidence, explicitUnsure ? 66 : 68);
    } else if (resolvedByContext) {
      confidence = Math.max(confidence, 88);
    }
  }

  const cat = CATEGORY_MAP[selectedCategoryId] || CATEGORIES[0];
  if (selectedCategoryId === 'connection' && !entities.subIssue) {
    entities.subIssue = entities.consumerNumber ? 'load' : 'new';
  }
  const districtMl = DISTRICTS.find((d) => d.id === entities.district)?.ml || '';

  const selectedRuleAgreement = isManualSelection ||
    safetyLocked ||
    selectedCategoryId === ml.topId ||
    selectedCategoryId === Object.entries(ruleProbs).sort((x, y) => y[1] - x[1])[0][0];

  const scoresList = CATEGORIES.map((c) => ({
    id: c.id,
    code: c.code,
    nameEn: c.nameEn,
    shortEn: c.shortEn,
    nameMl: c.nameMl,
    color: c.color,
    icon: c.icon,
    probability: Math.round((combined[c.id] || 0) * 100),
  })).sort((x, y) => y.probability - x.probability);

  // ---------------- Validation & readiness ----------------
  const hasConsumerId = entities.consumerNumber.length === 13;
  const consumerIdValid = hasConsumerId || entities.consumerNumber.length === 0;
  const hasLocation = Boolean(String(entities.district || '').trim() || String(entities.landmark || '').trim());
  const hasPhone = !entities.phone || (entities.phone.length === 10 && /^[6-9]/.test(entities.phone));

  const blockersEn = [];
  const blockersMl = [];
  if (!isManualSelection && ambiguity.needed) {
    blockersEn.push(ambiguity.outOfScope ? 'Choose which electricity issue you meant' : 'Choose the right category above to confirm');
    blockersMl.push('ശരിയായ പരാതി വിഭാഗം മുകളിൽ തിരഞ്ഞെടുക്കുക');
  }
  if (cat.requiresLocation && !hasLocation) {
    blockersEn.push('Add your locality / landmark or choose a district');
    blockersMl.push('സ്ഥലം / പ്രദേശം ചേർക്കുക അല്ലെങ്കിൽ ജില്ല തിരഞ്ഞെടുക്കുക');
  }
  if (!consumerIdValid) {
    blockersEn.push(`Consumer number must be exactly 13 digits (currently ${entities.consumerNumber.length})`);
    blockersMl.push(`കൺസ്യൂമർ നമ്പർ കൃത്യം 13 അക്കങ്ങൾ ആയിരിക്കണം (ഇപ്പോൾ ${entities.consumerNumber.length})`);
  }
  if (!hasPhone) {
    blockersEn.push('Mobile number must be 10 digits starting with 6–9 (or clear it)');
    blockersMl.push('മൊബൈൽ നമ്പർ 6–9 തുടങ്ങുന്ന 10 അക്കങ്ങൾ ആയിരിക്കണം (അല്ലെങ്കിൽ ശൂന്യമാക്കുക)');
  }

  const needsConsumerForDirectFiling = cat.consumerIdPolicy === 'required' && !hasConsumerId;
  const warnings = [];
  if (invalidConsumerLength && !hasConsumerId) {
    warnings.push({
      code: 'CONSUMER_DIGIT_COUNT',
      textEn: `Heard ${invalidConsumerLength} digits ("${invalidConsumerRaw.slice(0, 24)}") — KSEB consumer numbers have 13 digits. Check your bill and re-enter; nothing was auto-truncated.`,
      textMl: `${invalidConsumerLength} അക്കങ്ങളാണ് കേട്ടത്. കൺസ്യൂമർ നമ്പർ 13 അക്കമാണ്. ബിൽ നോക്കി ശരിയാക്കുക — സ്വയം ചുരുക്കിയിട്ടില്ല.`,
    });
  }
  if (needsConsumerForDirectFiling) {
    warnings.push({ code: 'CONSUMER_ID_FOR_FILING', textEn: cat.consumerIdNoteEn, textMl: cat.consumerIdNoteMl });
  }
  if (safetyLocked && isManualSelection && selectedCategoryId !== 'safety') {
    warnings.push({
      code: 'SAFETY_OVERRIDE_NOTICE',
      textEn: 'Warning: this transcript also contains electrical hazard words. If a wire is down, sparking or burning right now, treat it as an emergency and call 9496010101.',
      textMl: 'ഈ വിവരണത്തിൽ വൈദ്യുതി അപകട സൂചകങ്ങൾ ഉണ്ട്. വയർ വീണോ തീയോ ഉണ്ടെങ്കിൽ ഉടൻ 9496010101-ൽ വിളിക്കുക.',
    });
  }

  const consumerStatus = hasConsumerId ? 'valid' : entities.consumerNumber.length > 0 ? 'invalid' : invalidConsumerLength ? 'heard_wrong_length' : 'missing';
  const sla = getSlaInfo(selectedCategoryId, { areaType: entities.areaType, scope: entities.scope });
  const priority = computePriority(selectedCategoryId, cat.defaultPriority, norm, entities, isManualSelection);
  const readback = buildSummaries(selectedCategoryId, entities, districtMl, { includeFullDigits: true });
  const safetyInfo = buildSafetyInfo(selectedCategoryId, safetyLocked || selectedCategoryId === 'safety', flags, norm);
  const readyForOfficialFiling = blockersEn.length === 0 && !needsConsumerForDirectFiling;

  const gates = [
    {
      id: 'intent',
      titleEn: 'Category cross-checked',
      titleMl: 'പരാതി തരം പരിശോധിച്ചു',
      status: isManualSelection ? 'confirmed_user' : ambiguity.needed ? 'action' : confidence >= 80 && selectedRuleAgreement ? 'passed' : 'review',
      detailEn: isManualSelection
        ? (wasOverridden ? `You changed model suggestion (${CATEGORY_MAP[modelCategoryId]?.shortEn || modelCategoryId}) to ${cat.shortEn}` : `You explicitly chose ${cat.shortEn}`)
        : ambiguity.needed
          ? 'Waiting for you to choose from the options above'
          : `${confidence}% confidence · ${selectedRuleAgreement ? 'rules & model aligned' : 'rules priority applied'}`,
      detailMl: isManualSelection ? `നിങ്ങൾ തിരഞ്ഞെടുത്തത്: ${cat.nameMl}` : ambiguity.needed ? 'വിഭാഗം തിരഞ്ഞെടുക്കണം' : `${confidence}% ആത്മവിശ്വാസം`,
    },
    {
      id: 'safety',
      titleEn: 'Hazard & fire screened',
      titleMl: 'അപകട സാധ്യത പരിശോധിച്ചു',
      status: selectedCategoryId === 'safety' || safetyLocked ? 'emergency' : 'passed',
      detailEn: selectedCategoryId === 'safety' || safetyLocked
        ? 'Electrical hazard priority — emergency handling enabled'
        : 'No unnegated fallen-wire, fire or shock emergency signal found',
      detailMl: selectedCategoryId === 'safety' || safetyLocked ? 'അടിയന്തിര പ്രാധാന്യം' : 'അപകട സൂചകങ്ങൾ കണ്ടെത്തിയിട്ടില്ല',
    },
    {
      id: 'id',
      titleEn: 'Consumer ID & contact',
      titleMl: 'കൺസ്യൂമർ നമ്പർ',
      status: hasConsumerId ? 'passed' : consumerStatus === 'invalid' || consumerStatus === 'heard_wrong_length' ? 'action' : cat.consumerIdPolicy === 'required' ? 'warning' : 'passed',
      detailEn: hasConsumerId
        ? '13 digits — exact length verified'
        : consumerStatus === 'invalid'
          ? `Only ${entities.consumerNumber.length} digits — must be 13`
          : cat.consumerIdPolicy === 'required'
            ? '13 digits needed for official KSEB filing (can be added after intake)'
            : cat.consumerIdPolicy === 'service' && entities.subIssue === 'new'
              ? 'New connection — consumer number not applicable yet'
              : 'Optional for this category',
      detailMl: hasConsumerId ? '13 അക്കങ്ങൾ ഉണ്ട്' : cat.consumerIdPolicy === 'required' ? '13 അക്ക നമ്പർ ആവശ്യം' : 'നിർബന്ധമില്ല',
    },
    {
      id: 'location',
      titleEn: 'Location attached',
      titleMl: 'സ്ഥലം ഉണ്ട്',
      status: hasLocation ? 'passed' : cat.requiresLocation ? 'action' : 'warning',
      detailEn: hasLocation
        ? [entities.landmark && entities.landmark !== entities.district ? entities.landmark : '', entities.district].filter(Boolean).join(', ')
        : cat.requiresLocation
          ? 'Select your district or mention locality/landmark'
          : 'Optional — account identified by consumer number',
      detailMl: hasLocation
        ? [entities.landmarkMl || (entities.landmark && entities.landmark !== entities.district ? entities.landmark : ''), districtMl || entities.district].filter(Boolean).join(', ')
        : 'സ്ഥലം ചേർക്കുക',
    },
    {
      id: 'consent',
      titleEn: 'Caller confirmation',
      titleMl: 'ഉപഭോക്താവിന്റെ സ്ഥിരീകരണം',
      status: 'pending',
      detailEn: 'Required before intake is saved — say "ശരി" or tap Confirm',
      detailMl: 'സേവ് ചെയ്യുന്നതിന് മുമ്പ് സ്ഥിരീകരിക്കണം',
    },
  ];

  const advisories = buildAdvisories(selectedCategoryId, { ...flags, scamSms }, entities, text);

  return {
    transcript: text,
    language,
    categoryId: selectedCategoryId,
    modelCategoryId,
    category: cat,
    wasOverridden,
    isManualSelection,
    confidence: Math.max(0, Math.min(99, Math.round(confidence))),
    confidenceBand: confidence >= 85 ? 'high' : confidence >= 70 ? 'medium' : 'low',
    margin: Math.round(margin * 100) / 100,
    scores: scoresList.slice(0, 5).map((s) => ({ ...s, isSelected: s.id === selectedCategoryId })),
    scorerBreakdown: {
      rulesTop: Object.entries(ruleScores).sort((a, b) => b[1] - a[1]).slice(0, 3).map(([id, s]) => ({ id, label: CATEGORY_MAP[id]?.shortEn || id, score: Math.max(0, Math.round(s)) })),
      modelTop: Object.entries(ml.probs).sort((a, b) => b[1] - a[1]).slice(0, 3).map(([id, p]) => ({ id, label: CATEGORY_MAP[id]?.shortEn || id, score: Math.round(p * 100) })),
      rulesAgreeWithModel: Object.entries(ruleProbs).sort((a, b) => b[1] - a[1])[0][0] === ml.topId || safetyLocked,
      safetyLockApplied: safetyLocked,
      rulePriorityApplied: Boolean(resolvedByContext && !safetyLocked),
      modelReferences: ml.references,
      matchedSignals: (matchedBy[selectedCategoryId] || []).filter((s) => typeof s === 'string').slice(0, 8),
      flags: {
        paidAndDisconnected: flags.paidAndDisconnected,
        premisesOnly: entities.scope === 'premises_only',
        neighbourhood: entities.scope === 'neighbourhood',
      },
    },
    entities,
    rawFlags: {
      heardInvalidConsumer: !hasConsumerId && invalidConsumerLength > 0,
      heardDigits: invalidConsumerRaw,
    },
    ambiguity,
    advisories,
    warnings,
    sla,
    priority,
    safety: safetyInfo,
    validation: {
      hasLocation,
      hasConsumerId,
      consumerStatus,
      phoneValid: hasPhone,
      canConfirm: blockersEn.length === 0,
      blockers: blockersEn,
      blockersEn,
      blockersMl,
      readyForOfficialFiling,
      needsConsumerForDirectFiling,
    },
    gates,
    summaryEn: readback.summaryEn,
    summaryMl: readback.summaryMl,
    readbackEn: readback.readbackEn,
    readbackMl: readback.readbackMl,
  };
}

function computePriority(categoryId, defaultPriority, norm, entities, manual) {
  if (categoryId === 'safety') return 'P1';
  if (categoryId === 'outage' && entities.scope === 'neighbourhood') return 'P2';
  if (categoryId === 'voltage' && (norm.includes('പൊള്ളി') || norm.includes('burn') || norm.includes('appliance'))) return 'P2';
  if (categoryId === 'meter' && /പൊള്ളി|burnt|തെറിച്ചു|melted/.test(norm)) return 'P2';
  return defaultPriority;
}

function buildSafetyInfo(categoryId, emergencyClassified, flags, norm) {
  const lifeThreat =
    emergencyClassified &&
    /injur|hospital|electrocut|ഷോക്ക്|shock|മരണം|ഭൂതകാലം|ആൾ വീണ്|പശു|boy touched|child touched|ആളുകൾ സമീപത്ത്.*തീ|ആശുപത്രി|life danger|danger to life/.test(norm);
  const isEmergency = categoryId === 'safety';
  const signals = [
    [/വയർ വീണ്|വയർ വീണു|കമ്പി വീണ്|കമ്പി വീണു|fallen wire|wire down/, 'Fallen wire'],
    [/സ്പാർക്ക്|തീപ്പൊരി|sparking|sparks|spark/, 'Sparking'],
    [/തീ|പൊട്ടിത്തെറിച്ച|blast|fire|flame/, 'Fire / smoke'],
    [/പോൾ വീണു|പോൾ തകർന്ന|pole collapsed|pole broken/, 'Damaged / fallen pole'],
    [/ഷോക്ക്|shock|electrocut/, 'Electric shock'],
    [/ട്രാൻസ്ഫോർമർ.*ചൂട്|transformer.*overheat/, 'Transformer overheating'],
  ].filter(([re]) => re.test(norm)).map(([, label]) => label);

  return {
    isEmergency,
    lifeThreat,
    signals: [...new Set(signals)],
    helpline: '9496010101',
    lifeHelpline: '112',
    adjacentHazardMentioned: /തീ|പുക|സ്പാർക്ക്|spark|smoke/.test(norm),
  };
}

export function formatConsumerForSpeech(num) {
  if (!num) return '';
  // Group 4-4-4-1 with spaces so speech synthesis speaks cleanly
  return num.match(/.{1,4}/g)?.join(' ') || num;
}

export function formatConsumerForDisplay(num) {
  if (!num || num.length < 5) return num || '';
  return num.match(/.{1,4}/g)?.join(' ') || num;
}

export function buildSummaries(categoryId, e, districtMl = '', { includeFullDigits = true } = {}) {
  const cat = CATEGORY_MAP[categoryId] || CATEGORIES[0];
  const dName = e.district || '';
  const dMl = districtMl || DISTRICTS.find((d) => d.id === dName)?.ml || dName;
  const locEn = [e.landmark && e.landmark !== dName ? e.landmark : '', dName].filter(Boolean).filter((v, i, a) => a.indexOf(v) === i).join(', ');
  const locMlParts = [];
  if (e.landmark && e.landmark !== dName) locMlParts.push(e.landmarkMl || (typeof e.landmark === 'string' ? e.landmark : ''));
  if (dName || dMl) locMlParts.push(dMl || dName);
  const locMl = locMlParts.filter(Boolean).filter((v, i, a) => a.indexOf(v) === i).join(', ');
  const whereEn = locEn ? `at ${locEn}` : 'location to be shared on callback';
  const whereMl = locMl ? `${locMl} എന്ന സ്ഥലത്ത്` : 'സ്ഥലം കോൾബാക്ക് സമയത്ത് അറിയിക്കും';

  const extraEn = [];
  const extraMl = [];

  if (e.scope === 'premises_only') {
    extraEn.push('only this premises affected (neighbours have power)');
    extraMl.push('ഈ വീട്ടിൽ മാത്രം പ്രശ്നം (സമീപത്തെ വീടുകളിൽ വൈദ്യുതി ഉണ്ട്)');
  } else if (e.scope === 'neighbourhood') {
    extraEn.push('neighbouring premises also affected');
    extraMl.push('സമീപത്തെ വീടുകളിലും പ്രശ്നം');
  }
  if (e.durationText) {
    const dm = e.durationText.match(/^(\d+)\s*(hours?|days?|minutes?)$/i);
    if (dm) {
      const n = Number(dm[1]);
      const unitMl = dm[2].startsWith('hour') ? 'മണിക്കൂർ' : dm[2].startsWith('day') ? 'ദിവസം' : 'മിനിറ്റ്';
      extraEn.push(`ongoing for ${e.durationText}`);
      extraMl.push(`${n} ${unitMl} ആയി തുടരുന്നു`);
    } else {
      extraEn.push(`duration: ${e.durationText}`);
      extraMl.push(`സമയം: ${e.durationText}`);
    }
  }
  if (e.voltageReading) {
    extraEn.push(`measured voltage around ${e.voltageReading}`);
    extraMl.push(`വോൾട്ടേജ് ഏകദേശം ${e.voltageReading}`);
  }
  if (e.poleNumber) {
    extraEn.push(`pole no. ${e.poleNumber}`);
    extraMl.push(`പോൾ നമ്പർ ${e.poleNumber}`);
  }
  if (e.loadKw) {
    extraEn.push(`load ${e.loadKw}`);
    extraMl.push(`ലോഡ് ${e.loadKw}`);
  }
  if (e.billAmount) {
    extraEn.push(`billed amount about ₹${e.billAmount}`);
    extraMl.push(`ബിൽ തുക ഏകദേശം ${e.billAmount} രൂപ`);
    if (e.normalAmount) {
      extraEn.push(`(usual bill around ₹${e.normalAmount})`);
      extraMl.push(`(സാധാരണ ബിൽ ഏകദേശം ${e.normalAmount} രൂപ)`);
    }
  }

  const subEnMap = {
    new: 'Requesting a brand-new electricity connection',
    load: 'Requesting connected load increase',
    tariff: 'Requesting electricity tariff category change',
    ownership: 'Requesting ownership / name transfer of connection',
    temporary: 'Requesting temporary electricity connection',
    shift: 'Requesting line / meter position shifting',
  };
  const subMlMap = {
    new: 'പുതിയ വൈദ്യുതി കണക്ഷന് അപേക്ഷ',
    load: 'ലോഡ് വർധനവ് ആവശ്യം',
    tariff: 'ടാരിഫ് (കണക്ഷൻ വിഭാഗം) മാറ്റം',
    ownership: 'കണക്ഷന്റെ ഉടമസ്ഥത / പേര് മാറ്റം',
    temporary: 'താത്കാലിക വൈദ്യുതി കണക്ഷൻ',
    shift: 'ലൈൻ / മീറ്റർ സ്ഥാനം മാറ്റം',
  };

  let coreEn = cat.shortReasonEn;
  let coreMl = cat.nameMl;

  if (categoryId === 'connection') {
    coreEn = subEnMap[e.subIssue || 'new'] || cat.shortReasonEn;
    coreMl = subMlMap[e.subIssue || 'new'] || cat.nameMl;
  } else if (categoryId === 'outage') {
    coreEn = 'Power outage / no electricity supply';
    coreMl = 'വൈദ്യുതി തടസ്സം (കറന്റ് ഇല്ല)';
  }


  let idEn = '';
  let idMl = '';
  if (e.consumerNumber && e.consumerNumber.length === 13 && includeFullDigits) {
    const grouped = formatConsumerForSpeech(e.consumerNumber);
    idEn = ` Consumer number ${grouped}.`;
    idMl = ` കൺസ്യൂമർ നമ്പർ ${grouped}.`;
  } else if (e.consumerNumber && e.consumerNumber.length === 13) {
    idEn = ` Consumer number ending in ${e.consumerNumber.slice(-4)}.`;
    idMl = ` കൺസ്യൂമർ നമ്പരിന്റെ അവസാന അക്കങ്ങൾ ${e.consumerNumber.slice(-4)}.`;
  }

  let phoneEn = '';
  let phoneMl = '';
  if (e.phone && e.phone.length === 10) {
    phoneEn = ` Callback mobile ${formatConsumerForSpeech(e.phone)}.`;
    phoneMl = ` ബന്ധപ്പെടേണ്ട മൊബൈൽ നമ്പർ ${formatConsumerForSpeech(e.phone)}.`;
  }



  const cleanSummaryEn = `${coreEn}, ${whereEn}${extraEn.length ? '. ' + extraEn.join(', ') : ''}.${idEn ? idEn.trim() : ''}${phoneEn ? phoneEn.trim() : ''}`;
  const cleanSummaryMl = `${coreMl}, ${whereMl}${extraMl.length ? '. ' + extraMl.join(', ') : ''}.${idMl ? idMl.trim() : ''}${phoneMl ? phoneMl.trim() : ''}`;

  const readbackEn = `${cat.nameEn}. ${cleanSummaryEn} Is this correct? Say "Yes" to confirm or tell me what to change.`;
  const readbackMl = `${cat.nameMl} പ്രശ്നമാണ്. ${cleanSummaryMl} ഇത് ശരിയാണോ? ശരിയാണെങ്കിൽ "ശരി" എന്ന് പറയുക അല്ലെങ്കിൽ എന്താണ് മാറ്റം എന്ന് പറയുക.`;

  return { summaryEn: cleanSummaryEn, summaryMl: cleanSummaryMl, readbackEn, readbackMl };
}

// Official KSEB filing message helpers (shared with receipt and drawer)
export function buildOfficialMessage(complaintLike) {
  const e = complaintLike.entities || complaintLike;
  const cid = complaintLike.categoryId || complaintLike.category?.id || 'outage';
  const cat = CATEGORY_MAP[cid] || CATEGORIES[0];
  const lines = [
    `KSEB Complaint — ${cat.nameEn} (${cat.nameMl})`,
    `Priority: ${complaintLike.priority || cat.defaultPriority}`,
    `Consumer No (13 digits): ${e.consumerNumber || 'Not available — please assist via 1912/landmark'}`,
    e.phone ? `Mobile: ${e.phone}` : '',
    `Locality / Landmark: ${e.landmark || 'Not specified'}`,
    `District: ${e.district || 'Not specified'}`,
    (cid === 'outage' || cid === 'transformer') ? `Area type: ${e.areaType === 'rural' ? 'Rural' : e.areaType === 'difficult' ? 'Difficult terrain' : 'Urban'}` : '',
    e.durationText ? `Duration / started: ${e.durationText}` : '',
    e.poleNumber ? `Pole No: ${e.poleNumber}` : '',
    e.billAmount ? `Disputed bill amount: Rs. ${e.billAmount}` : '',
    e.voltageReading ? `Observed voltage: ${e.voltageReading}` : '',
    e.loadKw ? `Requested load: ${e.loadKw}` : '',
    `Problem description (caller words): ${complaintLike.transcript}`,
    complaintLike.intakeId ? `Voice2KSEB verified intake ref: ${complaintLike.intakeId}` : '',
  ].filter(Boolean);
  return lines.join('\n');
}

export function buildOfficialSms(entities) {
  const num = (entities?.consumerNumber || '').replace(/\D/g, '');
  if (num.length === 13) return `NP ${num}`;
  return '';
}
