import type { SampleClip } from '../types';

export const DEFAULT_PREVIEW_TRANSCRIPT =
  'നമസ്കാരം, ഞങ്ങളുടെ പ്രദേശത്ത് കഴിഞ്ഞ രണ്ട് മണിക്കൂറായി വൈദ്യുതി ഇല്ല. അയൽവാസികളുടെ വീട്ടിലും കറന്റ് ഇല്ല. Thondayad Bypass, Kozhikode. Consumer number 1234567890123.';

export const SAMPLE_CLIPS: SampleClip[] = [
  {
    id: 'outage-kozhikode',
    titleEn: 'Power cut · 3 hours',
    titleMl: 'കോഴിക്കോട് കറന്റ് ഇല്ല',
    langTag: 'മലയാളം',
    tagColor: '#1d6fa5',
    speechLang: 'ml-IN',
    durationLabel: '0:19',
    accent: '#1d6fa5',
    hintEn: 'Malayalam outage with 13-digit ID',
    transcript:
      'കോഴിക്കോട് തൊണ്ടയാട് പ്രദേശത്ത് കഴിഞ്ഞ മൂന്ന് മണിക്കൂറായി വൈദ്യുതി ഇല്ല, അയൽവാസികളുടെ വീട്ടിലും ഇല്ല. Consumer number 1234567890123.',
  },
  {
    id: 'safety-pattom',
    titleEn: 'Fallen wire sparking',
    titleMl: 'വയർ വീണ് സ്പാർക്ക്',
    langTag: 'Emergency',
    tagColor: '#d93d2b',
    speechLang: 'en-IN',
    durationLabel: '0:12',
    accent: '#d93d2b',
    hintEn: 'Safety override · Pattom, Thiruvananthapuram',
    transcript:
      'Emergency! A fallen electric wire on the road at Pattom, Thiruvananthapuram is sparking heavily and smoking. People are standing nearby.',
  },
  {
    id: 'reconnect-palakkad',
    titleEn: 'Paid bill, still off',
    titleMl: 'ബിൽ അടച്ചിട്ടും current ഇല്ല',
    langTag: 'Manglish',
    tagColor: '#ea580c',
    speechLang: 'en-IN',
    durationLabel: '0:21',
    accent: '#ea580c',
    hintEn: 'Manglish script → reconnection (not billing)',
    transcript:
      'Bill adachittum current varunnilla, paisa online adachu kazhinju randu divasamayi. Ottapalam, Palakkad. Consumer number 3309456781234.',
  },
  {
    id: 'voltage-thrissur',
    titleEn: '165V · lights dimming',
    titleMl: 'വോൾട്ടേജ് കുറവ്',
    langTag: 'English',
    tagColor: '#7c3aed',
    speechLang: 'en-IN',
    durationLabel: '0:22',
    accent: '#7c3aed',
    hintEn: 'Voltage reading + fan damage',
    transcript:
      'Voltage keeps dropping to 165 volts every evening and lights flicker in Thrissur Ayyanthole. Two fans got burnt since two days, consumer number 3417801234567.',
  },
  {
    id: 'bill-kochi',
    titleEn: 'High bill dispute',
    titleMl: 'ബിൽ കൂടുതൽ വന്നു',
    langTag: 'മലയാളം',
    tagColor: '#2563eb',
    speechLang: 'ml-IN',
    durationLabel: '0:25',
    accent: '#2563eb',
    hintEn: '"കറന്റ് ബിൽ" → billing, not power cut',
    transcript:
      'ഞങ്ങളുടെ കറന്റ് ബിൽ ഈ മാസം 4800 രൂപ ആയി വന്നു. സാധാരണ ബിൽ 850 രൂപ മാത്രമാണ്, വീട്ടിൽ ആരും ഉണ്ടായിരുന്നില്ല. Ernakulam Kakkanad, consumer number 4321098765432.',
  },
  {
    id: 'ambiguity-test',
    titleEn: 'Unsure: meter or bill?',
    titleMl: 'മീറ്ററോ ബില്ലോ? വ്യക്തമല്ല',
    langTag: 'Zero-guess check',
    tagColor: '#b45309',
    speechLang: 'en-IN',
    durationLabel: '0:14',
    accent: '#b45309',
    hintEn: 'Pauses & asks instead of guessing',
    transcript:
      'I have a complaint about my electricity meter or bill, and I am not sure which one is the problem. This is in Alappuzha Cherthala.',
  },
];
