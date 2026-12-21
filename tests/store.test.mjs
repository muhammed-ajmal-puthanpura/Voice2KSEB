import test from 'node:test';
import { classifyComplaint } from '../server/classifier.mjs';
import assert from 'node:assert/strict';
import { IntakeStore } from '../server/store.mjs';

test('store enforces zero-error intake confirmation, validation, ledger hashing and duplicate guard', () => {
  const store = new IntakeStore(':memory:', { seed: false });
  try {
    const transcript = 'Power cut in our area since morning in Thondayad Kozhikode, consumer number 1234567890123';
    // Without confirmation -> must fail
    assert.throws(() => store.createComplaint({ transcript, categoryId: 'outage' }), (e) => e.code === 'CONFIRMATION_REQUIRED');

    // Voice confirmation method without heard phrase -> must fail
    assert.throws(() => store.createComplaint({
      transcript, categoryId: 'outage',
      confirmation: { method: 'voice', acknowledgedSummary: true, phrase: '' },
    }), (e) => e.code === 'VOICE_PHRASE_REQUIRED');

    // Missing location on non-emergency outage -> must fail
    assert.throws(() => store.createComplaint({
      transcript: 'Power cut since morning',
      categoryId: 'outage',
      entities: { district: '', landmark: '' },
      confirmation: { method: 'tap', acknowledgedSummary: true },
    }), (e) => e.code === 'VALIDATION_FAILED');

    // Valid complaint succeeds
    const rec = store.createComplaint({
      transcript,
      categoryId: 'outage',
      confirmation: { method: 'voice', acknowledgedSummary: true, phrase: 'ശരി' },
    });
    assert.equal(rec.categoryId, 'outage');
    assert.equal(rec.source, 'live');
    assert.equal(rec.status, 'verified_intake');
    assert.equal(rec.officialSms, 'NP 1234567890123');
    assert.ok(rec.events.length >= 1);
    assert.equal(store.getStats().confirmedCount, store.getStats().total);

    // Duplicate is caught (409) unless caller explicitly overrides
    assert.throws(() => store.createComplaint({
      transcript: transcript + ' please send urgently',
      categoryId: 'outage',
      confirmation: { method: 'tap', acknowledgedSummary: true },
    }), (e) => e.statusCode === 409 && e.code === 'DUPLICATE_CANDIDATE');

    // NP SMS is NEVER attached to non-outage categories even with valid consumer number
    const bill = store.createComplaint({
      transcript: 'Bill is 4500 instead of 800 in Palakkad, consumer number 1111222233334',
      categoryId: 'billing',
      entities: { landmark: 'Palakkad', district: 'Palakkad' },
      confirmation: { method: 'tap', acknowledgedSummary: true },
    });
    assert.equal(bill.officialSms, '');
    assert.equal(bill.status, 'verified_intake');

    // Account-linked category without 13-digit ID creates ID-pending intake, not silently marked filing-ready
    const noIdBill = store.createComplaint({
      transcript: 'My electricity bill is wrong this month in Thrissur',
      categoryId: 'billing',
      entities: { district: 'Thrissur', landmark: 'Ollur' },
      confirmation: { method: 'tap', acknowledgedSummary: true },
    });
    assert.equal(noIdBill.status, 'id_pending');
    assert.equal(store.updateComplaint(noIdBill.id, { status: 'verified_intake' }).status, 'id_pending', 'Invariant keeps id_pending until 13-digit ID added');

    // Reclassification needs a reason
    assert.throws(() => store.updateComplaint(rec.id, { categoryId: 'transformer' }), (e) => e.code === 'RECLASSIFY_REASON_REQUIRED');
    const re = store.updateComplaint(rec.id, { categoryId: 'transformer', reason: 'Caller clarified transformer feeder exploded' });
    assert.equal(re.categoryId, 'transformer');
    assert.ok(re.events.some((e) => e.type === 'category_reclassified'));

    // Chain verifies before tamper, detects tamper afterwards
    const ok = store.verifyLedger();
    assert.equal(ok.intact, true);
    assert.ok(ok.totalBlocks >= 4);

    store.db.prepare("UPDATE ledger_events SET summary = 'TAMPERED' WHERE seq = 1").run();
    const after = store.verifyLedger();
    assert.equal(after.intact, false);
    assert.equal(after.brokenAt, 1);
  } finally {
    store.close();
  }
});

test('seeded dataset loads cleanly with an intact ledger and consistent official channels', () => {
  const store = new IntakeStore(':memory:', { seed: true });
  try {
    const stats = store.getStats();
    assert.ok(stats.total >= 20);
    assert.ok(stats.sampleCount >= 20);
    assert.equal(stats.liveCount, 0);
    assert.equal(store.verifyLedger().intact, true);
    const all = store.listComplaints();
    for (const r of all) {
      if (r.categoryId !== 'outage') assert.equal(r.officialSms, '');
    }
  } finally {
    store.close();
  }
});

test('server refuses ambiguity echo without explicit caller category choice, and allows resolved choice', () => {
  const store = new IntakeStore(':memory:', { seed: false });
  try {
    const text = 'എന്തോ പ്രശ്നം ഉണ്ട്, മീറ്റർ പ്രശ്നമോ ബിൽ പ്രശ്നമോ എന്ന് അറിയില്ല Kozhikode';
    const base = {
      transcript: text,
      categoryId: 'billing', // model top suggestion echoed back by an untrusted client
      entities: { district: 'Kozhikode', landmark: 'Mavoor Road', consumerNumber: '1234567890123' },
      confirmation: { method: 'tap', acknowledgedSummary: true },
    };
    assert.throws(() => store.createComplaint(base), (e) => e.statusCode === 422 && e.code === 'VALIDATION_FAILED');

    // Explicit user category choice passes; consumerIdPolicy of meter requires 13-digit ID for direct ready status
    const chosen = store.createComplaint({ ...base, categoryId: 'meter', userSelectedCategory: true, clarified: true });
    assert.equal(chosen.categoryId, 'meter');
    assert.equal(chosen.status, 'verified_intake');

    // Field refresh keeps user resolution without re-triggering ambiguity
    const refreshed = classifyComplaint(text, { categoryOverride: 'meter', fieldRefresh: true, userSelectedCategory: true });
    assert.equal(refreshed.ambiguity.needed, false);
    assert.equal(refreshed.validation.canConfirm, true);
  } finally {
    store.close();
  }
});

test('demo reset works on populated DB, reseeds cleanly with intact chain and fresh intakes work afterwards', () => {
  const store = new IntakeStore(':memory:', { seed: true });
  try {
    store.createComplaint({
      transcript: 'Kakkanad Infopark road full power cut since morning',
      categoryId: 'outage',
      entities: { district: 'Ernakulam', landmark: 'Kakkanad' },
      confirmation: { method: 'voice', phrase: 'ശരി', acknowledgedSummary: true },
    });
    assert.ok(store.getStats().liveCount >= 1);
    const stats = store.resetDemo();
    assert.equal(stats.liveCount, 0);
    assert.ok(stats.sampleCount >= 20);
    assert.equal(store.verifyLedger().intact, true);

    const afterReset = store.createComplaint({
      transcript: 'Palakkad Town Hall വരി current പോയി രണ്ട് മണിക്കൂർ ആയി',
      categoryId: 'outage',
      confirmation: { method: 'tap', acknowledgedSummary: true },
    });
    assert.ok(afterReset.intakeId.startsWith('VK-'));
    assert.equal(store.verifyLedger().intact, true);
  } finally {
    store.close();
  }
});
