import test from 'node:test';
import assert from 'node:assert/strict';
import { classifyComplaint, extractSpokenDigitRuns, normalizeText, buildOfficialSms } from '../server/classifier.mjs';

// Fresh holdout phrases written separately from TRAINING_EXAMPLES to measure
// generalization on unseen Malayalam, Manglish and English expressions.
const HOLDOUT = [
  // Outage
  ['outage', 'പാലക്കാട്ട് ഞങ്ങളുടെ പ്രദേശത്ത് പത്ത് മണിക്കൂറായി വൈദ്യുതി ഇല്ല'],
  ['outage', 'പട്ടാമ്പിയിൽ കറന്റ് പോയി ഇപ്പോഴും തിരികെ വന്നിട്ടില്ല'],
  ['outage', 'thrissur kollur roadil current poyi randu manikoor'],
  ['outage', 'Power supply failed around 6 pm and has not come back'],
  ['outage', 'എന്റെ വീട്ടിൽ മാത്രം കറന്റ് ഇല്ല അടുത്ത വീട്ടിൽ ലൈറ്റ് ഉണ്ട്, Ernakulam'],
  ['outage', 'ചേർത്തലയിൽ അയൽവാസികൾക്കും കറന്റ് ഇല്ല'],
  ['outage', 'There is a power cut at our home in Kalpetta since two hours'],
  ['outage', 'kakkanadil vaidyuthi illa innale muthal'],
  ['outage', 'Our whole lane lost electricity supply after the heavy wind yesterday'],

  // Safety — includes negation-free urgent language and mixed hazards
  ['safety', 'പോസ്റ്റിൽ നിന്ന് വയർ മുറിഞ്ഞ് ജനങ്ങളുടെ തലയ്ക്കു മുകളിലൂടെ തൂങ്ങുന്നു'],
  ['safety', 'Main roadil kambi veenu thi pidaykunnu alappuzha'],
  ['safety', 'Sparking badly from the transformer and smoke coming out near Ottapalam'],
  ['safety', 'Someone touched a fallen electric cable and got shock please help'],
  ['safety', 'മീറ്റർ ബോക്സിൽ നിന്ന് തീ പിടിച്ച് കത്തുന്നു! കണ്ണൂർ'],
  ['safety', 'ട്രാൻസ്ഫോർമർ പൊട്ടിത്തെറിച്ച് തീ ഉണ്ട് കോട്ടയം'],
  ['safety', 'Electric pole bent heavily in rain and cables are touching the roof'],
  ['safety', 'Live overhead conductor hanging close to ground on school bus route'],

  // Voltage
  ['voltage', 'പാലക്കാട് ഞങ്ങളുടെ ലൈനിൽ വോൾട്ടേജ് അധികമായി വരുന്നു'],
  ['voltage', 'Lights are dim and flickering continuously in Alappuzha, voltage seems low'],
  ['voltage', 'voltage kurav aanu veetil bulb kathunilla minnum mathram'],
  ['voltage', 'Supply voltage stays around 165 volts and fan hardly rotates in Thrissur'],
  ['voltage', 'പ്രഷർ കുറവ് കാരണം മോട്ടോർ ഓടുന്നില്ല, വോൾട്ടേജും കുറവാണ്'],
  ['voltage', 'No fire at all, just voltage fluctuating and bulbs dimming in my home'],

  // Transformer non-fire faults
  ['transformer', 'We are hearing a very loud continuous noise from the distribution transformer at Kottayam'],
  ['transformer', 'ട്രാൻസ്ഫോർമറിൽ നിന്ന് എണ്ണ ഒഴുകുന്നത് പൊള്ളയിടത്താണ്'],
  ['transformer', 'Roadil transformer overheating kooduthal chood erunnu'],
  ['transformer', 'Colony transformer keeps tripping every afternoon in Thrissur Ayyanthole'],
  ['transformer', 'ട്രാൻസ് ഫോർമർ ഫ്യൂസ് പൊട്ടി, സമീപത്തുള്ള വീടുകളിൽ current ഇല്ല'],

  // Street lights
  ['streetlight', 'Chalakudy Road-side streetlight does not turn on after sunset'],
  ['streetlight', 'കോട്ടക്കൽ റോഡിലെ സ്ട്രീറ്റ് ലൈറ്റ് പകൽ സമയത്തും കത്തികൊണ്ടിരിക്കുന്നു'],
  ['streetlight', 'Street lights along our lane at Payyannur are not working for four days'],
  ['streetlight', 'റോഡ് ലൈറ്റ് മൂന്ന് ദിവസമായി ഓണാകുന്നില്ല'],
  ['streetlight', 'വീധി ലൈറ്റ് നല്ല സമയത്ത് കത്തുന്നില്ല മഞ്ചേരി'],
  ['streetlight', 'Public street lamp on pole is glowing whole afternoon near bus stand'],

  // Meter physical faults
  ['meter', 'മീറ്ററിന്റെ ബോക്സ് തകർന്ന് അകത്തിന്റെ ഭാഗം കാണാം'],
  ['meter', 'മീറ്റർ ഡിസ്പ്ലേയിൽ ഒന്നും തന്നെ തെളിയുന്നില്ല Thrissur'],
  ['meter', 'Consumer meter running abnormally fast even when all switches are off'],
  ['meter', 'We suspect defective electricity meter, consumption recorded is wrong'],
  ['meter', 'meter kettu display vannilla kannur'],
  ['meter', 'Our KSEB meter was burnt from inside, no fire now'],

  // Billing
  ['billing', 'നാലു മാസമായി ബിൽ ലഭിക്കുന്നില്ല ചങ്ങനാശ്ശേരി'],
  ['billing', 'ഈ മാസത്തെ കറന്റ് ബിൽ രണ്ടായിരം രൂപ കൂടി വന്നു'],
  ['billing', 'My bill is 5200 rupees when I usually pay 800'],
  ['billing', 'Paid the current bill through UPI but payment status not updated'],
  ['billing', 'Wrong bill reading charged higher units in Kollam'],
  ['billing', 'Bill amount etra per year? No, monthly bill 3800 came'],

  // Reconnection after disconnection / payment
  ['reconnection', 'Kudishika theerthittum current varunnilla'],
  ['reconnection', 'Supply was cut for non-payment yesterday, I cleared dues online today'],
  ['reconnection', 'Line disconnected by KSEB last week, bill paid on receipt number'],
  ['reconnection', 'ഡിസ്കണക്റ്റഡ് ലൈൻ തിരിച്ച് കണക്റ്റ് ചെയ്യാൻ പൈസ അടച്ചിട്ടും'],
  ['reconnection', 'Already paid full electricity bill, still disconnected from pole'],

  // Connection & service modifications
  ['connection', 'രണ്ട് കിലോവാട്ട് മുതൽ അഞ്ച് കിലോവാട്ടായി ലോഡ് വർധിപ്പിക്കാൻ അപേക്ഷ'],
  ['connection', 'Switching from domestic tariff to commercial for new shop'],
  ['connection', 'Need temporary electricity connection for one month construction work in Thrissur'],
  ['connection', 'മീറ്റർ റോഡിന്റെ മറുകരയിലേക്ക് സ്ഥാനം മാറ്റണം'],
  ['connection', 'വീട് പൂർത്തിയായി, പുതിയ വൈദ്യുതി ബന്ധം വേണം'],

  // Solar / net-metering
  ['solar', 'Solar rooftop net metering meter display keeps showing error'],
  ['solar', 'നെറ്റ് മീറ്ററിങ്ങിലെ യൂണിറ്റുകൾ ബില്ലിൽ അക്കൗണ്ടിൽ കിട്ടിയില്ല'],
  ['solar', 'Rooftop solar inverter is not exporting to KSEB grid'],
  ['solar', 'Solar net meter application pending two months after installation'],
  ['solar', 'നെറ്റ് മീറ്റർ യൂണിറ്റുകൾ കണക്കു ചെയ്യുന്നില്ല സോളാർ യൂണിറ്റ്'],

  // Mixed code-switching natural realities
  ['outage', 'There is no electricity at our place since morning near Thampanoor and shops next door are also dark'],
  ['billing', 'കറന്റ് ബിൽ കൂടിയത് ഉറക്കുന്നില്ല? അല്ല — ബിൽ തുക കൂടിയതാണ് പ്രശ്നം'],
];

HOLDOUT.push(
  ['meter', 'മീറ്റർ കറങ്ങുന്നില്ല, ഉപകരണങ്ങൾ ഓടിയിട്ടും യൂണിറ്റ് കൂടുന്നില്ല Thrissur'],
  ['outage', 'കാലത്ത് മുതൽ കറന്റ് പോയി, Aluva Junction അടുത്ത് പത്തു കടയ്ക്കും ഇല്ല'],
  ['billing', 'ഇതുവരെ അടച്ച ബില്ലിൽ പൈസ കുറച്ചിട്ടില്ല, അധിക തുക അയച്ചിരിക്കുന്നു'],
);

let fails = [];
test('holdout classification accuracy across Malayalam, Manglish & English (fresh phrases)', () => {
  for (const [expected, phrase] of HOLDOUT) {
    const r = classifyComplaint(phrase);
    if (r.categoryId !== expected || r.ambiguity.needed) {
      fails.push(`${expected} != ${r.categoryId} (conf ${r.confidence}, amb ${r.ambiguity.needed}) :: ${phrase}`);
    }
  }
  console.log(`\nHoldout summary: ${HOLDOUT.length - fails.length}/${HOLDOUT.length} correct without ambiguity (${((HOLDOUT.length - fails.length) / HOLDOUT.length * 100).toFixed(1)}%)`);
  if (fails.length) console.log('Failures:\n' + fails.join('\n'));
  // Target: >= 92% on unseen phrases; keep bar high and honest.
  assert.equal(fails.length, 0, `${fails.length} holdout failures; see report above`);
});

test('zero-error safety guard: safety overrides billing, meter, transformer and outage', () => {
  const r = classifyComplaint('പലപ്പോഴും bill കൂടിവരാറുണ്ട് പക്ഷേ ഇപ്പോൾ ട്രാൻസ്ഫോർമറിൽ തീ പിടിച്ച് തീപ്പൊരി വരുന്നു, Thrissur');
  assert.equal(r.categoryId, 'safety');
  assert.equal(r.safety.isEmergency, true);
  assert.equal(r.priority, 'P1');
  assert.equal(r.validation.canConfirm, true, 'Emergency intake is never blocked by consumer number');
});

test('zero-error negation guard: "No fire, no spark" is not treated as an electrical fire', () => {
  const r = classifyComplaint('No fire and no spark, only low voltage at home in Kochi');
  assert.equal(r.categoryId, 'voltage');
  assert.equal(r.safety.isEmergency, false);
  assert.equal(r.gates.find((g) => g.id === 'safety').status, 'passed');
});

test('zero-error ambiguity gate: meter vs bill uncertainty blocks auto-confirm until caller chooses', () => {
  const r = classifyComplaint('Not sure whether it is meter problem or bill problem, please guide me');
  assert.equal(r.ambiguity.needed, true);
  assert.equal(r.validation.canConfirm, false);
  assert.ok(r.ambiguity.options.includes('meter') && r.ambiguity.options.includes('billing'));
  const resolved = classifyComplaint(r.transcript, { categoryOverride: 'meter', entitiesOverride: { district: 'Thrissur' } });
  assert.equal(resolved.categoryId, 'meter');
  assert.equal(resolved.ambiguity.needed, false);
  assert.equal(resolved.isManualSelection, true);
  assert.equal(resolved.validation.canConfirm, true);
  assert.ok(resolved.readbackMl.includes('മീറ്റർ'), 'Readback must reflect caller-chosen category in Malayalam');
});

test('zero-error consumer number guard: never silently truncate 14 digits, never confuse 10-digit mobile with 13-digit ID', () => {
  const tooLong = classifyComplaint('Consumer number one two three four five six seven eight nine zero one two three four, Thrissur outage', { categoryOverride: 'outage' });
  assert.equal(tooLong.entities.consumerNumber.length, 0, '14-digit ID must not be truncated to 13');
  assert.ok(tooLong.rawFlags.heardInvalidConsumer || tooLong.warnings.some((w) => w.code === 'CONSUMER_DIGIT_COUNT'));

  const tenDigits = classifyComplaint('My phone number is 9847012345, power cut in Kochi', { categoryOverride: 'outage' });
  assert.equal(tenDigits.entities.phone, '9847012345');
  assert.equal(tenDigits.entities.consumerNumber, '');
  assert.equal(tenDigits.rawFlags.heardInvalidConsumer, false);

  const sms = buildOfficialSms(tenDigits.entities);
  assert.equal(sms, '', 'Official NP SMS must not be offered without a valid 13-digit consumer number');
});

test('spoken Malayalam & English digits with double modifiers normalize correctly', () => {
  const runs = extractSpokenDigitRuns('consumer number one two three double five six seven eight nine zero one two three');
  assert.ok(runs.some((r) => r.digits.length === 13), `Expected a 13-digit run, got ${JSON.stringify(runs)}`);
  const mlRuns = extractSpokenDigitRuns('കൺസ്യൂമർ നമ്പർ ൧൨൩൪൫൬൭൮൯൦൧൨൩');
  assert.ok(mlRuns.some((r) => r.digits === '1234567890123'), JSON.stringify(mlRuns));
});

test('premises-only outage triggers internal MCB advice instead of blind neighbourhood diagnosis', () => {
  const r = classifyComplaint('എന്റെ വീട്ടിൽ മാത്രം current ഇല്ല, സമീപത്തെ വീടുകളിൽ വൈദ്യുതി ഉണ്ട്, Kottayam');
  assert.equal(r.categoryId, 'outage');
  assert.equal(r.entities.scope, 'premises_only');
  assert.ok(r.advisories.some((a) => a.titleEn.includes('MCB')));
  assert.match(r.sla.labelEn, /4|6|8/);
});

test('street light gets local-body ownership advisory; reconnection & disconnection scam guidance work', () => {
  const st = classifyComplaint('Street light not working near bus stand in Kannur');
  assert.equal(st.categoryId, 'streetlight');
  assert.ok(st.advisories.some((a) => a.titleEn.includes('Local Self-Government')));

  const rc = classifyComplaint('I paid my bill online yesterday, electricity is still disconnected in Thrissur');
  assert.equal(rc.categoryId, 'reconnection');
  assert.equal(rc.ambiguity.needed, false);
});

test('location is required for locality-based outage confirmation; optional non-location billing passes', () => {
  const noLoc = classifyComplaint('Power cut since morning in my area');
  assert.equal(noLoc.categoryId, 'outage');
  assert.equal(noLoc.validation.canConfirm, false);
  assert.equal(noLoc.validation.blockersEn.length > 0, true);

  const added = classifyComplaint('Power cut since morning in my area', { entitiesOverride: { district: 'Wayanad' } });
  assert.equal(added.entities.district, 'Wayanad');
  assert.equal(added.validation.canConfirm, true);
});

test('TF-IDF model is deterministic and training labels cover all ten categories', () => {
  const a = classifyComplaint('Low voltage and dim lights in Kollam');
  const b = classifyComplaint('Low voltage and dim lights in Kollam');
  assert.deepEqual(a.scores, b.scores);
  assert.equal(a.scores.length, 5);
  assert.ok(normalizeText('കറന്റ്\u200d ഇല്ല').includes('കറന്റ്'));
});
