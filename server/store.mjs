import { DatabaseSync } from 'node:sqlite';
import crypto from 'node:crypto';
import fs from 'node:fs';
import path from 'node:path';
import { CATEGORIES, CATEGORY_MAP, DISTRICTS, getSlaInfo } from './taxonomy.mjs';
import { classifyComplaint, buildOfficialMessage, buildOfficialSms } from './classifier.mjs';

const STATUSES = ['verified_intake', 'id_pending', 'filed_external', 'in_progress', 'resolved'];
const STATUS_RANK = { verified_intake: 1, id_pending: 0, filed_external: 2, in_progress: 3, resolved: 4 };

function sha256(input) {
  return crypto.createHash('sha256').update(String(input)).digest('hex');
}

function nowIso() {
  return new Date().toISOString();
}

function makeRefId() {
  const year = new Date().getFullYear();
  const rand = crypto.randomBytes(3).toString('hex').toUpperCase();
  return `VK-${year}-${rand}`;
}

function rowToRecord(r) {
  if (!r) return null;
  return {
    id: r.id,
    intakeId: r.intake_id,
    refNo: r.ref_no,
    transcript: r.transcript,
    transcriptHash: r.transcript_hash,
    categoryId: r.category_id,
    modelCategoryId: r.model_category_id,
    confidence: r.confidence,
    initialConfidence: r.initial_confidence,
    priority: r.priority,
    status: r.status,
    district: r.district,
    landmark: r.landmark,
    entities: JSON.parse(r.entities_json || '{}'),
    wasOverridden: Boolean(r.was_overridden),
    clarified: Boolean(r.clarified),
    confirmation: {
      method: r.confirmation_method,
      phrase: r.confirmation_phrase || '',
      confirmedAt: r.confirmed_at,
    },
    officialRef: r.official_ref || '',
    officialChannel: r.official_channel || '',
    note: r.note || '',
    source: r.source,
    audioId: r.audio_id || '',
    languageLabel: r.language_label || '',
    readbackEn: r.readback_en || '',
    readbackMl: r.readback_ml || '',
    createdAt: r.created_at,
    updatedAt: r.updated_at,
  };
}

export class IntakeStore {
  constructor(dbPath = path.resolve(process.cwd(), 'data/voice2kseb.db'), { seed = true } = {}) {
    this.dbPath = dbPath;
    if (dbPath !== ':memory:') fs.mkdirSync(path.dirname(dbPath), { recursive: true });
    this.db = new DatabaseSync(dbPath);
    this.db.exec('PRAGMA journal_mode = WAL;');
    this.db.exec('PRAGMA foreign_keys = ON;');
    this._migrate();
    if (seed) this._ensureSeeded();
  }

  _migrate() {
    this.db.exec(`
      CREATE TABLE IF NOT EXISTS complaints (
        id TEXT PRIMARY KEY,
        intake_id TEXT NOT NULL UNIQUE,
        ref_no INTEGER NOT NULL UNIQUE,
        transcript TEXT NOT NULL,
        transcript_hash TEXT NOT NULL,
        category_id TEXT NOT NULL,
        model_category_id TEXT NOT NULL,
        confidence INTEGER NOT NULL,
        initial_confidence INTEGER NOT NULL,
        priority TEXT NOT NULL,
        status TEXT NOT NULL,
        district TEXT NOT NULL DEFAULT '',
        landmark TEXT NOT NULL DEFAULT '',
        entities_json TEXT NOT NULL DEFAULT '{}',
        was_overridden INTEGER NOT NULL DEFAULT 0,
        clarified INTEGER NOT NULL DEFAULT 0,
        confirmation_method TEXT NOT NULL,
        confirmation_phrase TEXT NOT NULL DEFAULT '',
        confirmed_at TEXT NOT NULL,
        official_ref TEXT NOT NULL DEFAULT '',
        official_channel TEXT NOT NULL DEFAULT '',
        note TEXT NOT NULL DEFAULT '',
        source TEXT NOT NULL DEFAULT 'live',
        audio_id TEXT NOT NULL DEFAULT '',
        language_label TEXT NOT NULL DEFAULT '',
        readback_en TEXT NOT NULL DEFAULT '',
        readback_ml TEXT NOT NULL DEFAULT '',
        created_at TEXT NOT NULL,
        updated_at TEXT NOT NULL
      );
      CREATE INDEX IF NOT EXISTS idx_complaints_created ON complaints(created_at DESC);
      CREATE INDEX IF NOT EXISTS idx_complaints_category ON complaints(category_id);
      CREATE INDEX IF NOT EXISTS idx_complaints_status ON complaints(status);
      CREATE INDEX IF NOT EXISTS idx_complaints_cons ON complaints(category_id);

      CREATE TABLE IF NOT EXISTS ledger_events (
        seq INTEGER PRIMARY KEY AUTOINCREMENT,
        ts TEXT NOT NULL,
        record_id TEXT NOT NULL,
        type TEXT NOT NULL,
        actor TEXT NOT NULL,
        summary TEXT NOT NULL,
        meta_json TEXT NOT NULL DEFAULT '{}',
        prev_hash TEXT NOT NULL,
        hash TEXT NOT NULL
      );
    `);
  }

  _appendLedger({ recordId, type, actor = 'intake-system', summary, meta = {}, ts = nowIso() }) {
    const prevRow = this.db.prepare('SELECT hash FROM ledger_events ORDER BY seq DESC LIMIT 1').get();
    const prevHash = prevRow?.hash || '0'.repeat(64);
    const metaJson = JSON.stringify(meta);
    const hash = sha256(`${prevHash}|${ts}|${recordId}|${type}|${actor}|${summary}|${metaJson}`);
    const info = this.db.prepare(`
      INSERT INTO ledger_events (ts, record_id, type, actor, summary, meta_json, prev_hash, hash)
      VALUES (?, ?, ?, ?, ?, ?, ?, ?)
    `).run(ts, recordId, type, actor, summary, metaJson, prevHash, hash);
    return { seq: Number(info.lastInsertRowid), ts, recordId, type, actor, summary, meta: JSON.parse(metaJson), prevHash, hash };
  }

  _ensureSeeded() {
    const count = this.db.prepare('SELECT COUNT(*) AS c FROM complaints').get().c;
    const ledgerCount = this.db.prepare('SELECT COUNT(*) AS c FROM ledger_events').get().c;
    if (!ledgerCount) {
      this._appendLedger({
        recordId: 'SYSTEM',
        type: 'ledger_init',
        actor: 'system',
        summary: 'Voice2KSEB verified intake ledger initialized with SHA-256 hash chaining.',
      });
    }
    if (count === 0) this._seedSamples();
  }

  resetDemo() {
    this.db.exec('BEGIN');
    try {
      this.db.exec('DELETE FROM complaints;');
      this.db.exec('DELETE FROM ledger_events;');
      this._appendLedger({
        recordId: 'SYSTEM',
        type: 'ledger_init',
        actor: 'system',
        summary: 'Ledger reset with clean sample seed by operator (explicit reset action).',
      });
      this._seedSamples({ alreadyInTx: true });
      this.db.exec('COMMIT');
    } catch (err) {
      this.db.exec('ROLLBACK');
      throw err;
    }
    return this.getStats();
  }

  _seedSamples({ alreadyInTx = false } = {}) {
    const now = Date.now();
    const hour = 3600 * 1000;
    const seedSpecs = [
      { minsAgo: 22, transcript: 'നിലമ്പൂർ റോഡിൽ അയൽവാസികളുടെ വീട്ടിലും current ഇല്ല, കാലത്ത് മുതൽ ഉണ്ട്. Malappuram, consumer number 4521607891234', status: 'verified_intake', source: 'sample' },
      { minsAgo: 55, transcript: 'Street light near Vyttila mobility hub stays on during daytime, wasting electricity. Ernakulam', status: 'verified_intake', source: 'sample' },
      { minsAgo: 90, transcript: 'Bill came 3890 rupees normally 740, meter screen also flickers? Not sure meter or bill.', status: 'id_pending', source: 'sample' },
      { minsAgo: 135, transcript: 'Electrical emergency: sparks from pole near bus stand in Chalakudy Thrissur, people moving aside', status: 'in_progress', source: 'sample', officialRef: 'DEMO-KSEB-71018', channel: '1912' },
      { minsAgo: 210, transcript: 'Kottayam Pala road പുതിയ വീട്ടിലേക്ക് domestic connection വേണം load 2 kW', status: 'filed_external', source: 'sample', officialRef: 'DEMO-KSEB-58192', channel: 'wss' },
      { minsAgo: 320, transcript: 'Voltage drops to 155V every night around 7pm lights dim in Thrissur Ollur, consumer number 3417801234567', status: 'filed_external', source: 'sample', officialRef: 'DEMO-KSEB-52874', channel: 'whatsapp' },
      { minsAgo: 480, transcript: 'ബിൽ അടച്ചിട്ടും കണക്ഷൻ മുടക്കിയ നിലയിലാണ്, Palakkad Ottapalam, consumer number 3309456781234', status: 'in_progress', source: 'sample', officialRef: 'DEMO-KSEB-49930', channel: '1912' },
      { minsAgo: 640, transcript: 'Our rooftop solar net meter is not counting exported units on the bill, Kozhikode Kunnamangalam consumer 4201123456789', status: 'filed_external', source: 'sample', officialRef: 'DEMO-KSEB-45512', channel: 'wss' },
      { minsAgo: 920, transcript: 'Transformer near our shop humming loudly and oil leaking on roadside, Kollam Punalur junction', status: 'resolved', source: 'sample', officialRef: 'DEMO-KSEB-39812', channel: 'whatsapp' },
      { minsAgo: 1180, transcript: 'കറന്റ് ബിൽ കിട്ടിയിട്ട് രണ്ട് മാസമായി, Alappuzha Mavelikkara, consumer number 5612098765432', status: 'resolved', source: 'sample', officialRef: 'DEMO-KSEB-31009', channel: '1912' },
      { minsAgo: 1480, transcript: 'മീറ്ററിന്റെ ഡിസ്പ്ലേ പൂർണ്ണമായി ബ്ലാങ്കാണ്, Kochi Kadavanthra? Ernakulam Kadavanthra Road consumer number 1122334455667', status: 'resolved', source: 'sample', officialRef: 'DEMO-KSEB-27841', channel: 'wss' },
      { minsAgo: 1860, transcript: 'Live fallen wire touching compound wall during rain in Kalpetta Wayanad, very dangerous', status: 'resolved', source: 'sample', officialRef: 'DEMO-KSEB-24018', channel: '1912' },
      { minsAgo: 2400, transcript: 'Power cut since last night only my house off neighbours have power, Palakkad Shoranur consumer 3288445566778', status: 'resolved', source: 'sample', officialRef: 'DEMO-KSEB-19045', channel: 'sms' },
      { minsAgo: 2900, transcript: 'അയ്യപ്പൻകോവിൽ റോഡിലെ സ്ട്രീറ്റ് ലൈറ്റ് ഇരുട്ടിൽ കത്തുന്നില്ല, Idukki Kattappana', status: 'filed_external', source: 'sample', officialRef: 'DEMO-KSEB-14402', channel: 'whatsapp' },
      { minsAgo: 3400, transcript: 'Tariff change from commercial to domestic for my house in Kasaragod Kanhangad, consumer 7701234590012', status: 'resolved', source: 'sample', officialRef: 'DEMO-KSEB-11109', channel: 'wss' },
      { minsAgo: 3900, transcript: 'Low voltage and flickering fans across the street in Kannur Thalassery, consumer 1188556677990', status: 'resolved', source: 'sample', officialRef: 'DEMO-KSEB-9821', channel: 'sms' },
      { minsAgo: 4500, transcript: 'പയ്യന്നൂർ റോഡിൽ ഈശ്വര ക്ഷേത്രം അടുത്ത് വയർ മുറിഞ്ഞ് തറയില് വീണു, Kannur', status: 'resolved', source: 'sample', officialRef: 'DEMO-KSEB-7602', channel: '1912' },
      { minsAgo: 5200, transcript: 'Reconnection needed, paid Rs. 2100 arrears receipt downloaded, Pathanamthitta Adoor consumer 6612345678901', status: 'resolved', source: 'sample', officialRef: 'DEMO-KSEB-5233', channel: 'sms' },
      { minsAgo: 6000, transcript: 'மീറ്റർ കേട്? Power meter screen dark and tripping at home in Kozhikode Beypore, consumer 8899001122334', status: 'resolved', source: 'sample', officialRef: 'DEMO-KSEB-4102', channel: '1912' },
      { minsAgo: 6900, transcript: 'Solar panel inverter shows grid fault after power cut in Mananthavady Wayanad consumer 9045612783456', status: 'resolved', source: 'sample', officialRef: 'DEMO-KSEB-3098', channel: 'wss' },
      { minsAgo: 7900, transcript: 'High bill for closed house in Thiruvananthapuram Kovalam, units recorded 900 but house locked, consumer 5521998877665', status: 'resolved', source: 'sample', officialRef: 'DEMO-KSEB-2188', channel: '1912' },
      { minsAgo: 9000, transcript: 'No electricity in our block of flats in Thrissur Guruvayur since morning, line tripped', status: 'resolved', source: 'sample', officialRef: 'DEMO-KSEB-1402', channel: 'sms' },
    ];

    const tx = this.db.prepare(`
      INSERT INTO complaints (
        id, intake_id, ref_no, transcript, transcript_hash, category_id, model_category_id,
        confidence, initial_confidence, priority, status, district, landmark, entities_json,
        was_overridden, clarified, confirmation_method, confirmation_phrase, confirmed_at,
        official_ref, official_channel, note, source, audio_id, language_label, readback_en, readback_ml,
        created_at, updated_at
      ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
    `);

    if (!alreadyInTx) this.db.exec('BEGIN');
    try {
      for (let idx = 0; idx < seedSpecs.length; idx++) {
        const s = seedSpecs[idx];
        // Clean malformed seeded concatenation cases so samples are realistic
        const t = s.transcript.replace('Kochi Kadavanthra? Ernakulam Kadavanthra Road', 'Kadavanthra Road Ernakulam');
        const id = crypto.randomUUID();
        const ts = new Date(now - s.minsAgo * 60 * 1000).toISOString();
        const override = {
          district: extractDistrictFromText(t),
          landmark: extractLandmarkFromText(t),
        };
        const c = classifyComplaint(t, { entitiesOverride: override });
        const cat = CATEGORY_MAP[c.categoryId] || CATEGORIES[0];
        const finalStatus = s.status;
        const intakeId = `VK-2026-D${String(1000 + idx * 37).slice(-4)}`;
        tx.run(
          id,
          intakeId,
          idx + 1,
          t,
          sha256(t),
          c.categoryId,
          c.modelCategoryId,
          c.confidence,
          c.confidence,
          c.priority,
          finalStatus,
          c.entities.district || '',
          c.entities.landmark || '',
          JSON.stringify(c.entities),
          c.wasOverridden ? 1 : 0,
          0,
          idx % 2 === 0 ? 'voice' : 'tap',
          idx % 2 === 0 ? 'ശരി (demo caller)' : 'Tap confirm (demo)',
          ts,
          s.officialRef || '',
          s.channel || '',
          finalStatus === 'id_pending' ? 'Consumer number missing in sample voice — add ID to forward to KSEB billing.' : '',
          s.source,
          '',
          c.language.labelEn,
          c.readbackEn,
          c.readbackMl,
          ts,
          ts,
        );
        this._appendLedger({
          recordId: id,
          type: 'intake_created',
          actor: 'sample-seed',
          summary: `Sample intake ${intakeId} created as ${cat.nameEn} (${c.confidence}%) — caller confirmation recorded in demo dataset.`,
          meta: { categoryId: c.categoryId, modelCategoryId: c.modelCategoryId, confidence: c.confidence, source: 'sample' },
          ts,
        });
        if (s.officialRef) {
          const ts2 = new Date(new Date(ts).getTime() + 4 * 60 * 1000).toISOString();
          this._appendLedger({
            recordId: id,
            type: 'external_filing_recorded',
            actor: 'sample-seed',
            summary: `Sample filing marked via ${(s.channel || '').toUpperCase()} with demo reference ${s.officialRef}.`,
            meta: { channel: s.channel, officialRef: s.officialRef },
            ts: ts2,
          });
        }
        if (finalStatus === 'resolved' || finalStatus === 'in_progress') {
          const ts3 = new Date(new Date(ts).getTime() + 90 * 60 * 1000).toISOString();
          this._appendLedger({
            recordId: id,
            type: 'status_changed',
            actor: 'sample-seed',
            summary: `Sample status updated to ${finalStatus.replace('_', ' ')}.`,
            meta: { from: s.officialRef ? 'filed_external' : 'verified_intake', to: finalStatus },
            ts: ts3,
          });
        }
      }
      if (!alreadyInTx) this.db.exec('COMMIT');
    } catch (err) {
      if (!alreadyInTx) this.db.exec('ROLLBACK');
      throw err;
    }
  }

  createComplaint(input) {
    const transcript = String(input.transcript || '').trim();
    if (transcript.length < 2) {
      const err = new Error('Transcript is empty. Please speak or type what happened first.');
      err.statusCode = 422;
      err.code = 'EMPTY_TRANSCRIPT';
      throw err;
    }
    if (!input.categoryId || !CATEGORY_MAP[input.categoryId]) {
      const err = new Error('A valid complaint category must be selected.');
      err.statusCode = 422;
      err.code = 'CATEGORY_REQUIRED';
      throw err;
    }
    const confirmation = input.confirmation || {};
    if (confirmation.acknowledgedSummary !== true || !['voice', 'tap'].includes(confirmation.method)) {
      const err = new Error('Zero-error policy: caller confirmation (tap or verified voice confirmation) is required before intake is saved.');
      err.statusCode = 422;
      err.code = 'CONFIRMATION_REQUIRED';
      throw err;
    }
    if (confirmation.method === 'voice' && !String(confirmation.phrase || '').trim()) {
      const err = new Error('Voice confirmation requested, but no confirmation speech was heard.');
      err.statusCode = 422;
      err.code = 'VOICE_PHRASE_REQUIRED';
      throw err;
    }

    // Zero-error rule: echoing the model's tentative categoryId back is NOT caller resolution.
    // Ambiguity on the raw text may only be overridden when the caller/operator explicitly chose a category
    // (signalled by userSelectedCategory === true from an explicit option/category click or category-changing voice correction).
    const rawAmbiguityCheck = classifyComplaint(transcript, {
      entitiesOverride: input.entities || {},
    });
    const userExplicitlyChose = input.userSelectedCategory === true;
    const mayUseCategoryOverride = !rawAmbiguityCheck.ambiguity.needed || userExplicitlyChose;
    const result = classifyComplaint(transcript, {
      categoryOverride: mayUseCategoryOverride ? input.categoryId : undefined,
      userSelectedCategory: userExplicitlyChose,
      entitiesOverride: input.entities || {},
    });

    if (!result.validation.canConfirm) {
      const err = new Error(result.validation.blockersEn.join('. '));
      err.statusCode = 422;
      err.code = 'VALIDATION_FAILED';
      err.details = { blockers: result.validation.blockersEn, validation: result.validation };
      throw err;
    }

    // Duplicate guard (last 6 hours, same category and consumer number OR same phone + locality)
    const sixHoursAgo = new Date(Date.now() - 6 * 3600 * 1000).toISOString();
    const cons = result.entities.consumerNumber;
    const phone = result.entities.phone;
    const dupRows = this.db.prepare(`
      SELECT * FROM complaints
      WHERE category_id = ? AND created_at >= ? AND status != 'resolved'
    `).all(input.categoryId, sixHoursAgo);
    const duplicateFinal = dupRows.map(rowToRecord).find((d) => {
      if (cons && cons.length === 13 && d.entities.consumerNumber === cons) return true;
      if (phone && phone.length === 10 && d.entities.phone === phone) return true;
      if (result.entities.landmark && d.landmark === result.entities.landmark && d.district && d.district === result.entities.district) return true;
      return false;
    });

    if (duplicateFinal && input.allowDuplicate !== true) {
      const err = new Error('A very similar active complaint for this account/location was already created in the last few hours.');
      err.statusCode = 409;
      err.code = 'DUPLICATE_CANDIDATE';
      err.details = { existing: duplicateFinal };
      throw err;
    }

    const id = crypto.randomUUID();
    let intakeId = makeRefId();
    while (this.db.prepare('SELECT 1 FROM complaints WHERE intake_id = ?').get(intakeId)) intakeId = makeRefId();
    const maxRef = this.db.prepare('SELECT COALESCE(MAX(ref_no), 0) AS m FROM complaints').get().m;
    const refNo = Number(maxRef) + 1;

    const status = result.validation.readyForOfficialFiling ? 'verified_intake' : 'id_pending';
    const ts = nowIso();
    const note = String(input.note || '').slice(0, 600);

    this.db.exec('BEGIN');
    try {
      this.db.prepare(`
        INSERT INTO complaints (
          id, intake_id, ref_no, transcript, transcript_hash, category_id, model_category_id,
          confidence, initial_confidence, priority, status, district, landmark, entities_json,
          was_overridden, clarified, confirmation_method, confirmation_phrase, confirmed_at,
          official_ref, official_channel, note, source, audio_id, language_label, readback_en, readback_ml,
          created_at, updated_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
      `).run(
        id,
        intakeId,
        refNo,
        transcript,
        sha256(transcript),
        result.categoryId,
        result.modelCategoryId,
        result.confidence,
        result.confidence,
        result.priority,
        status,
        result.entities.district || '',
        result.entities.landmark || '',
        JSON.stringify(result.entities),
        result.wasOverridden ? 1 : 0,
        Boolean(input.clarified) ? 1 : 0,
        confirmation.method,
        confirmation.method === 'voice' ? String(confirmation.phrase).slice(0, 140) : 'Manual button confirmation',
        ts,
        '',
        '',
        note,
        'live',
        String(input.audioId || '').slice(0, 120),
        result.language.labelEn,
        result.readbackEn,
        result.readbackMl,
        ts,
        ts,
      );

      this._appendLedger({
        recordId: id,
        type: 'intake_created',
        actor: confirmation.method === 'voice' ? 'caller-voice-confirm' : 'caller-tap-confirm',
        summary: `Verified intake ${intakeId} registered as ${result.category.nameEn}. Confirmed via ${confirmation.method}${confirmation.method === 'voice' ? ` ("${confirmation.phrase}")` : ''}.`,
        meta: {
          intakeId,
          categoryId: result.categoryId,
          modelCategoryId: result.modelCategoryId,
          confidence: result.confidence,
          transcriptHash: sha256(transcript).slice(0, 16),
          wasOverridden: result.wasOverridden,
          clarificationUsed: Boolean(input.clarified),
          allowDuplicateOverride: input.allowDuplicate === true,
          status,
        },
        ts,
      });
      this.db.exec('COMMIT');
    } catch (err) {
      this.db.exec('ROLLBACK');
      throw err;
    }

    return this.getComplaint(id);
  }

  updateComplaint(idOrIntake, patch = {}) {
    const row = this.db.prepare('SELECT * FROM complaints WHERE id = ? OR intake_id = ?').get(idOrIntake, idOrIntake);
    if (!row) {
      const err = new Error('Complaint intake not found.');
      err.statusCode = 404;
      throw err;
    }
    const current = rowToRecord(row);
    const ts = nowIso();

    let categoryId = current.categoryId;
    let reclassified = null;
    if (patch.categoryId && patch.categoryId !== current.categoryId) {
      if (!CATEGORY_MAP[patch.categoryId]) {
        const e = new Error('Invalid category.'); e.statusCode = 400; throw e;
      }
      if (!String(patch.reason || '').trim() || String(patch.reason).trim().length < 3) {
        const e = new Error('Zero-error policy: an operator reclassification requires a reason (logged permanently).');
        e.statusCode = 422;
        e.code = 'RECLASSIFY_REASON_REQUIRED';
        throw e;
      }
      categoryId = patch.categoryId;
      reclassified = { from: current.categoryId, to: categoryId, reason: String(patch.reason).trim().slice(0, 300) };
    }

    let status = current.status;
    if (patch.status !== undefined) {
      if (!STATUSES.includes(patch.status)) {
        const e = new Error('Invalid status value.'); e.statusCode = 400; throw e;
      }
      status = patch.status;
    }

    const nextEntities = { ...current.entities };
    if (patch.consumerNumber !== undefined) {
      const cn = String(patch.consumerNumber || '').replace(/\D/g, '');
      if (cn && cn.length !== 13) {
        const e = new Error(`Consumer number must have 13 digits (got ${cn.length}).`);
        e.statusCode = 422;
        e.code = 'INVALID_CONSUMER_ID';
        throw e;
      }
      nextEntities.consumerNumber = cn;
    }

    let officialRef = patch.officialRef !== undefined ? String(patch.officialRef || '').slice(0, 60) : current.officialRef;
    const officialChannel = patch.officialChannel !== undefined ? String(patch.officialChannel || '').slice(0, 40) : current.officialChannel;

    // Status invariants — never pretend direct official filing is ready without required ID
    const cat = CATEGORY_MAP[categoryId];
    if (status === 'verified_intake' || status === 'filed_external') {
      const needsId = cat.consumerIdPolicy === 'required' && nextEntities.consumerNumber.length !== 13;
      if (status === 'verified_intake' && needsId) status = 'id_pending';
    }
    if (status === 'filed_external' && !officialRef && !officialChannel && !patch.allowUnreferencedFiling) {
      const e = new Error('Specify the official KSEB channel used (WhatsApp / SMS / 1912 / WSS) or its complaint number before marking "Filed on KSEB".');
      e.statusCode = 422;
      e.code = 'OFFICIAL_CHANNEL_REQUIRED';
      throw e;
    }

    if (reclassified) {
      // Re-run summary for chosen category
      const sum = classifyComplaint(current.transcript, { categoryOverride: categoryId, entitiesOverride: nextEntities });
      nextEntities.subIssue = sum.entities.subIssue;
      this.db.prepare('UPDATE complaints SET category_id = ?, readback_en = ?, readback_ml = ? WHERE id = ?')
        .run(categoryId, sum.readbackEn, sum.readbackMl, current.id);
      this._appendLedger({
        recordId: current.id,
        type: 'category_reclassified',
        actor: String(patch.actor || 'operator-desk'),
        summary: `Category changed from ${CATEGORY_MAP[reclassified.from].shortEn} to ${CATEGORY_MAP[reclassified.to].shortEn}. Reason: ${reclassified.reason}`,
        meta: reclassified,
        ts,
      });
    }

    if (nextEntities.consumerNumber !== current.entities.consumerNumber) {
      this.db.prepare('UPDATE complaints SET entities_json = ? WHERE id = ?').run(JSON.stringify(nextEntities), current.id);
      if (nextEntities.consumerNumber.length === 13 && status === 'id_pending' && patch.status === undefined) status = 'verified_intake';
      this.db.prepare('UPDATE complaints SET status = ? WHERE id = ?').run(status, current.id);
      this._appendLedger({
        recordId: current.id,
        type: 'consumer_id_updated',
        actor: String(patch.actor || 'operator-desk'),
        summary: nextEntities.consumerNumber
          ? `13-digit consumer number linked (ending ${nextEntities.consumerNumber.slice(-4)})${status !== current.status ? ' — intake is now ready for official filing.' : '.'}`
          : 'Consumer number cleared.',
        meta: { last4: nextEntities.consumerNumber.slice(-4), newStatus: status },
        ts,
      });
    }

    if (status !== current.status) {
      this._appendLedger({
        recordId: current.id,
        type: 'status_changed',
        actor: String(patch.actor || 'operator-desk'),
        summary: `Status changed from "${current.status.replace(/_/g, ' ')}" to "${status.replace(/_/g, ' ')}".`,
        meta: { from: current.status, to: status, channel: officialChannel },
        ts,
      });
    }

    if (patch.officialRef !== undefined && officialRef !== current.officialRef) {
      this._appendLedger({
        recordId: current.id,
        type: 'official_ref_updated',
        actor: String(patch.actor || 'operator-desk'),
        summary: officialRef ? `Official KSEB complaint reference recorded: ${officialRef}` : 'Official KSEB reference cleared.',
        meta: { officialRef, officialChannel },
        ts,
      });
    }

    if (patch.note !== undefined && String(patch.note) !== current.note) {
      const n = String(patch.note).slice(0, 600);
      this.db.prepare('UPDATE complaints SET note = ? WHERE id = ?').run(n, current.id);
      this._appendLedger({
        recordId: current.id,
        type: 'note_added',
        actor: String(patch.actor || 'operator-desk'),
        summary: `Desk note updated: "${n.slice(0, 90)}${n.length > 90 ? '…' : ''}"`,
        meta: { length: n.length },
        ts,
      });
    }

    this.db.prepare('UPDATE complaints SET status = ?, official_ref = ?, official_channel = ?, updated_at = ? WHERE id = ?')
      .run(status, officialRef, officialChannel, ts, current.id);

    return this.getComplaint(current.id);
  }

  getComplaint(idOrIntake) {
    const row = this.db.prepare('SELECT * FROM complaints WHERE id = ? OR intake_id = ?').get(idOrIntake, idOrIntake);
    const record = rowToRecord(row);
    if (!record) return null;
    const evRows = this.db.prepare('SELECT * FROM ledger_events WHERE record_id = ? ORDER BY seq ASC').all(record.id);
    record.events = evRows.map((e) => ({
      seq: e.seq,
      ts: e.ts,
      type: e.type,
      actor: e.actor,
      summary: e.summary,
      meta: JSON.parse(e.meta_json || '{}'),
      hash: e.hash,
      prevHash: e.prev_hash,
    }));
    record.catMeta = CATEGORY_MAP[record.categoryId] || CATEGORIES[0];
    record.sla = getSlaInfo(record.categoryId, { areaType: record.entities.areaType, scope: record.entities.scope });
    record.officialMessage = buildOfficialMessage(record);
    record.officialSms = record.categoryId === 'outage' ? buildOfficialSms(record.entities) : '';
    return record;
  }

  listComplaints(filters = {}) {
    let rows = this.db.prepare('SELECT * FROM complaints ORDER BY created_at DESC').all().map(rowToRecord);
    const { category, status, district, source, q } = filters;
    if (category && category !== 'all') rows = rows.filter((r) => r.categoryId === category);
    if (status && status !== 'all') {
      if (status === 'review_needed') rows = rows.filter((r) => r.status === 'id_pending' || r.wasOverridden);
      else rows = rows.filter((r) => r.status === status);
    }
    if (district && district !== 'all') rows = rows.filter((r) => r.district === district || r.entities.district === district);
    if (source && source !== 'all') rows = rows.filter((r) => r.source === source);
    if (q) {
      const needle = String(q).toLowerCase().trim();
      rows = rows.filter((r) =>
        r.transcript.toLowerCase().includes(needle) ||
        r.intakeId.toLowerCase().includes(needle) ||
        (r.officialRef || '').toLowerCase().includes(needle) ||
        (r.landmark || '').toLowerCase().includes(needle) ||
        (r.district || '').toLowerCase().includes(needle) ||
        (r.entities.consumerNumber || '').includes(needle) ||
        (CATEGORY_MAP[r.categoryId]?.nameEn.toLowerCase() || '').includes(needle) ||
        (CATEGORY_MAP[r.categoryId]?.nameMl || '').includes(needle),
      );
    }
    for (const r of rows) {
      r.catMeta = CATEGORY_MAP[r.categoryId] || CATEGORIES[0];
      r.officialSms = r.categoryId === 'outage' ? buildOfficialSms(r.entities) : '';
    }
    return rows;
  }

  getStats() {
    const all = this.listComplaints();
    const live = all.filter((r) => r.source === 'live');
    const sample = all.filter((r) => r.source === 'sample');
    const oneDayAgo = Date.now() - 24 * 3600 * 1000;
    const last24h = all.filter((r) => new Date(r.createdAt).getTime() >= oneDayAgo).length;

    const byCategory = CATEGORIES.map((cat) => ({
      id: cat.id,
      shortEn: cat.shortEn,
      nameMl: cat.nameMl,
      color: cat.color,
      count: all.filter((r) => r.categoryId === cat.id).length,
      liveCount: live.filter((r) => r.categoryId === cat.id).length,
    })).sort((a, b) => b.count - a.count);

    const byStatus = {};
    for (const s of STATUSES) byStatus[s] = all.filter((r) => r.status === s).length;

    const districtMap = {};
    for (const r of all) {
      const k = r.district || 'Unspecified';
      districtMap[k] = (districtMap[k] || 0) + 1;
    }
    const topDistricts = Object.entries(districtMap).sort((a, b) => b[1] - a[1]).slice(0, 7).map(([district, count]) => ({ district, count }));

    const avgConf = all.length ? Math.round(all.reduce((s, r) => s + r.confidence, 0) / all.length * 10) / 10 : 0;
    const reviewQueue = all.filter((r) => r.status === 'id_pending' || r.wasOverridden).length;

    return {
      total: all.length,
      liveCount: live.length,
      sampleCount: sample.length,
      last24h,
      confirmedCount: all.length, // server enforces confirmation on creation; samples also recorded with confirmation metadata
      avgConfidence: avgConf,
      reviewQueue,
      safetyCount: all.filter((r) => r.categoryId === 'safety').length,
      idPending: byStatus.id_pending || 0,
      byCategory,
      byStatus,
      topDistricts,
    };
  }

  verifyLedger() {
    const rows = this.db.prepare('SELECT * FROM ledger_events ORDER BY seq ASC').all();
    let expectedPrev = '0'.repeat(64);
    for (let i = 0; i < rows.length; i++) {
      const r = rows[i];
      if (r.prev_hash !== expectedPrev) {
        return { intact: false, checkedBlocks: i, totalBlocks: rows.length, brokenAt: r.seq, checkedAt: nowIso() };
      }
      const calc = sha256(`${r.prev_hash}|${r.ts}|${r.record_id}|${r.type}|${r.actor}|${r.summary}|${r.meta_json}`);
      if (calc !== r.hash) {
        return { intact: false, checkedBlocks: i, totalBlocks: rows.length, brokenAt: r.seq, checkedAt: nowIso() };
      }
      expectedPrev = r.hash;
    }
    return {
      intact: true,
      totalBlocks: rows.length,
      checkedBlocks: rows.length,
      headHash: expectedPrev,
      headHashShort: expectedPrev.slice(0, 16),
      checkedAt: nowIso(),
      message: 'Every intake, confirmation, category override and status update is linked by SHA-256 hashes — silent editing is detectable.',
    };
  }

  close() {
    this.db.close();
  }
}

function extractDistrictFromText(t) {
  const lower = t.toLowerCase();
  for (const d of DISTRICTS) {
    if (t.includes(d.ml) || lower.includes(d.id.toLowerCase())) return d.id;
  }
  const mapHints = [
    ['Punalur', 'Kollam'], ['Pala', 'Kottayam'], ['Chalakudy', 'Thrissur'], ['Ollur', 'Thrissur'], ['Ottapalam', 'Palakkad'],
    ['Kunnamangalam', 'Kozhikode'], ['Beypore', 'Kozhikode'], ['Mavelikkara', 'Alappuzha'], ['Kadavanthra', 'Ernakulam'],
    ['Kalpetta', 'Wayanad'], ['Shoranur', 'Palakkad'], ['Kattappana', 'Idukki'], ['Kanhangad', 'Kasaragod'], ['Thalassery', 'Kannur'],
    ['Adoor', 'Pathanamthitta'], ['Guruvayur', 'Thrissur'], ['Kovalam', 'Thiruvananthapuram'], ['Mananthavady', 'Wayanad'], ['Malappuram', 'Malappuram'],
    ['Payyannur', 'Kannur'],
  ];
  for (const [name, dist] of mapHints) if (t.includes(name)) return dist;
  return '';
}

function extractLandmarkFromText(t) {
  const hints = ['Punalur', 'Pala', 'Chalakudy', 'Ollur', 'Ottapalam', 'Kunnamangalam', 'Mavelikkara', 'Kalpetta', 'Shoranur', 'Kattappana', 'Kanhangad', 'Thalassery', 'Adoor', 'Kovalam', 'Mananthavady', 'Kadavanthra', 'Beypore', 'Guruvayur', 'Kozhikode', 'Thrissur'];
  for (const h of hints) if (t.includes(h)) return h;
  return '';
}
