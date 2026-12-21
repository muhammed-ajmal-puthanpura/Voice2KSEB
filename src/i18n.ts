import type { Lang } from './types';

export const UI_STRINGS = {
  voiceDesk: { en: 'Voice Desk', ml: 'വോയ്സ് ഡെസ്ക്' },
  controlRoom: { en: 'Control Room', ml: 'കൺട്രോൾ റൂം' },
  officialChannels: { en: 'Official KSEB channels', ml: 'ഔദ്യോഗിക KSEB നമ്പറുകൾ' },
  zeroError: { en: 'How zero-error works', ml: 'സ്ഥിരീകരണം എങ്ങനെ?' },
  helpline24: { en: '24×7 KSEB helpline', ml: '24×7 ഹെൽപ്പ് ലൈൻ' },
  electricalEmergency: { en: 'Electrical emergency', ml: 'വൈദ്യുതി അപകടം' },
  tagline: { en: 'Voice intake & classification for Kerala electricity consumers', ml: 'കേരളത്തിലെ വൈദ്യുതി ഉപഭോക്താക്കൾക്കായി ശബ്ദ പരാതി സഹായം' },
  heroTitle: {
    en: 'Speak naturally. We verify before anything is filed.',
    ml: 'നിങ്ങളുടെ ഭാഷയിൽ പറയൂ. സ്ഥിരീകരിക്കാതെ ഒന്നും അയയ്ക്കില്ല.',
  },
  heroSub: {
    en: 'Malayalam · Manglish · English — 10 KSEB complaint & service categories, safety override, 13-digit ID checks and caller read-back confirmation.',
    ml: 'മലയാളം · മംഗ്ലീഷ് · ഇംഗ്ലീഷ് — 10 പരാതി വിഭാഗങ്ങൾ, അപകട സുരക്ഷാ പരിശോധന, 13 അക്ക നമ്പർ പരിശോധന.',
  },
  liveVoice: { en: 'Live voice booth', ml: 'നേരിട്ട് ശബ്ദം' },
  micIdleHint: { en: 'Tap the microphone to start speaking', ml: 'പറയാൻ മൈക്രോഫോൺ അമർത്തുക' },
  micListening: { en: 'Listening — tap mic to stop & classify', ml: 'ശ്രവിക്കുന്നു — അവസാനിപ്പിക്കാൻ മൈക്രോഫോൺ അമർത്തുക' },
  micAudioOnly: { en: 'Recording voice clip — describe it below too', ml: 'ശബ്ദം റെക്കോർഡ് ചെയ്യുന്നു' },
  chooseSpeechLang: { en: 'Speaking language', ml: 'സംസാരിക്കുന്ന ഭാഷ' },
  whatWeHeard: { en: 'Transcript — edit anything that sounds wrong', ml: 'കേട്ട വാചകം — തെറ്റ് ഉണ്ടെങ്കിൽ തിരുത്താം' },
  classifyBtn: { en: 'Classify complaint', ml: 'പരാതി വർഗ്ഗീകരിക്കൂ' },
  autoClassify: { en: 'Auto-analyse on stop', ml: 'ഓട്ടോ ക്ലാസിഫൈ' },
  clear: { en: 'Clear', ml: 'മായ്ക്കുക' },
  typePlaceholder: {
    en: 'Speak with the microphone above, click a sample voice note, or type the problem here…',
    ml: 'മുകളിലെ മൈക്രോഫോൺ ഉപയോഗിക്കൂ, അല്ലെങ്കിൽ ഇവിടെ ടൈപ്പ് ചെയ്യൂ…',
  },
  sampleHeading: { en: 'Try a caller voice note', ml: 'നമൂന ശബ്ദം കേൾക്കൂ' },
  sampleNote: { en: 'Simulated voice note — device voice plays and transcript streams in, just like a live caller.', ml: 'നമൂന വോയ്സ് നോട്ട് — ഉപകരണത്തിന്റെ ശബ്ദത്തിലൂടെ കേൾക്കാം' },
  intakeCardTitle: { en: 'Verified intake card', ml: 'പരിശോധിത പരാതി കാർഡ്' },
  whyCategory: { en: 'Why this category?', ml: 'ഇത് ഏതാണ്?' },
  alternatives: { en: 'Top matches — tap to switch', ml: 'മറ്റു ഓപ്ഷനുകൾ' },
  localityLabel: { en: 'Locality / landmark', ml: 'സ്ഥലം / അടയാളം' },
  districtLabel: { en: 'District', ml: 'ജില്ല' },
  selectDistrict: { en: 'Select district', ml: 'ജില്ല തിരഞ്ഞെടുക്കുക' },
  consumerIdLabel: { en: '13-digit consumer number', ml: '13 അക്ക കൺസ്യൂമർ നമ്പർ' },
  mobileLabel: { en: 'Callback mobile (optional)', ml: 'മൊബൈൽ നമ്പർ' },
  durationLabel: { en: 'Duration (e.g. 2 hours)', ml: 'എത്ര നേരം?' },
  moreDetails: { en: 'Scope & area type', ml: 'വ്യാപ്തിയും പ്രദേശമും' },
  readbackHeading: { en: 'Summary read-back — check every word', ml: 'സംക്ഷിപ്തം — ഒരിക്കൽ പരിശോധിക്കൂ' },
  readAloud: { en: 'Read aloud', ml: 'ശബ്ദത്തില് കേൾക്കൂ' },
  confirmTap: { en: 'Confirm & create intake', ml: 'സ്ഥിരീകരിച്ച് സേവ് ചെയ്യൂ' },
  confirmVoice: { en: 'Say "ശരി" / Yes', ml: '"ശരി" എന്ന് പറയൂ' },
  newIntake: { en: 'New voice complaint', ml: 'പുതിയ പരാതി' },
  samplePreviewBanner: {
    en: 'Example caller loaded so you can explore — press the mic, choose a voice note, or tap Clear to start fresh.',
    ml: 'ഉദാഹരണം പ്രദർശിപ്പിക്കുന്നു — സ്വന്തം പരാതി പറയാൻ മൈക്രോഫോൺ അമർത്തുക അല്ലെങ്കിൽ Clear അമർത്തുക.',
  },
} as const;

export function tr(key: keyof typeof UI_STRINGS, lang: Lang): string {
  return UI_STRINGS[key][lang];
}

export function both(key: keyof typeof UI_STRINGS, lang: Lang): { primary: string; secondary: string } {
  const primary = UI_STRINGS[key][lang];
  const secondary = UI_STRINGS[key][lang === 'en' ? 'ml' : 'en'];
  return { primary, secondary };
}

export const STATUS_META: Record<string, { en: string; ml: string; cls: string }> = {
  verified_intake: { en: 'Verified intake · ready to forward', ml: 'പരിശോധിതം · അയയ്ക്കാൻ സജ്ജം', cls: 'st-ready' },
  id_pending: { en: 'Consumer ID needed', ml: 'കൺസ്യൂമർ നമ്പർ വേണം', cls: 'st-wait' },
  filed_external: { en: 'Marked filed on KSEB', ml: 'KSEB-ൽ ഫയൽ ചെയ്തു', cls: 'st-filed' },
  in_progress: { en: 'In progress', ml: 'നടപടി പുരോഗമിക്കുന്നു', cls: 'st-prog' },
  resolved: { en: 'Marked resolved', ml: 'പരിഹരിച്ചു', cls: 'st-done' },
};

export const PRIORITY_META: Record<string, { en: string; ml: string; cls: string }> = {
  P1: { en: 'P1 · Emergency', ml: 'P1 · അടിയന്തിരം', cls: 'p1' },
  P2: { en: 'P2 · High priority', ml: 'P2 · പ്രാധാന്യം', cls: 'p2' },
  P3: { en: 'P3 · Service / routine', ml: 'P3 · സേവനം', cls: 'p3' },
};
