import express from 'express';
import http from 'node:http';
import path from 'node:path';
import fs from 'node:fs';
import { fileURLToPath } from 'node:url';
import { IntakeStore } from './store.mjs';
import { classifyComplaint, extractSpokenDigitRuns } from './classifier.mjs';
import { CATEGORIES, DISTRICTS, OFFICIAL_CHANNELS } from './taxonomy.mjs';

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const rootDir = path.resolve(__dirname, '..');

const argv = process.argv.slice(2);
const isDev = argv.includes('--dev') || process.env.VITE_DEV === 'true';

function getArgValue(flag) {
  const idx = argv.indexOf(flag);
  if (idx !== -1 && argv[idx + 1]) return argv[idx + 1];
  const inline = argv.find((a) => a.startsWith(`${flag}=`));
  return inline ? inline.split('=')[1] : null;
}

const PORT = Number(getArgValue('--port') || process.env.PORT || (isDev ? 5173 : 3000));
const HOST = process.env.HOST || '0.0.0.0';

const store = new IntakeStore(process.env.V2K_DB_PATH || path.join(rootDir, 'data/voice2kseb.db'), { seed: true });
const app = express();

app.disable('x-powered-by');
app.use((req, res, next) => {
  res.setHeader('X-Content-Type-Options', 'nosniff');
  next();
});
app.use(express.json({ limit: '28mb' }));
app.use(express.urlencoded({ extended: true, limit: '5mb' }));

app.get('/api/health', (_req, res) => {
  res.json({
    ok: true,
    version: '2.0.0',
    mode: isDev ? 'development' : 'production',
    categories: CATEGORIES.length,
    engine: 'Hybrid weighted context rules + Malayalam/Manglish/English TF-IDF retrieval & centroid classifier',
    curatedHoldoutNote: 'Curated test suite passing (see npm test). Real-world accuracy is never assumed — caller confirmation is mandatory.',
    directKsebServerIntegration: false,
    officialChannelsProvided: true,
    cloudWhisperConfigured: Boolean(process.env.OPENAI_API_KEY),
  });
});

app.get('/api/meta', (_req, res) => {
  res.json({
    categories: CATEGORIES,
    districts: DISTRICTS.map(({ id, ml }) => ({ id, ml })),
    officialChannels: OFFICIAL_CHANNELS,
  });
});

app.post('/api/classify', (req, res) => {
  const text = String(req.body?.text || '').slice(0, 12000);
  const categoryOverride = req.body?.categoryOverride || null;
  const entitiesOverride = req.body?.entitiesOverride || undefined;
  const t0 = performance.now();
  const result = classifyComplaint(text, { categoryOverride, entitiesOverride, fieldRefresh: Boolean(req.body?.fieldRefresh), userSelectedCategory: Boolean(req.body?.userSelectedCategory) });
  result.latencyMs = Math.round((performance.now() - t0) * 10) / 10;
  res.json(result);
});

app.post('/api/digits', (req, res) => {
  const runs = extractSpokenDigitRuns(String(req.body?.text || '').slice(0, 3000));
  res.json({ runs });
});

// Optional server-side speech-to-text via OpenAI Whisper when OPENAI_API_KEY is configured.
// Without a key, browser Web Speech API + MediaRecorder audio clips work locally with no network dependency.
app.post('/api/transcribe', async (req, res) => {
  if (!process.env.OPENAI_API_KEY) {
    return res.status(503).json({
      ok: false,
      code: 'CLOUD_ASR_NOT_CONFIGURED',
      message: 'Server-side Whisper API key is not configured. Live browser speech recognition (Chrome/Edge) works without any key; you can also record & replay your voice clip or type.',
    });
  }
  const b64 = String(req.body?.audioBase64 || '');
  if (!b64 || b64.length > 25 * 1024 * 1024) {
    return res.status(400).json({ ok: false, code: 'INVALID_AUDIO', message: 'Audio payload missing or too large (max ~18 MB).' });
  }
  try {
    const mimeType = String(req.body?.mimeType || 'audio/webm').split(';')[0];
    const buffer = Buffer.from(b64, 'base64');
    const ext = mimeType.includes('wav') ? 'wav' : mimeType.includes('mp4') ? 'mp4' : mimeType.includes('ogg') ? 'ogg' : 'webm';
    const form = new FormData();
    form.append('file', new Blob([buffer], { type: mimeType }), `complaint.${ext}`);
    form.append('model', 'whisper-1');
    form.append('response_format', 'verbose_json');
    form.append('prompt', 'Malayalam electricity complaint KSEB, കറന്റ്, വൈദ്യുതി, മീറ്റർ, ട്രാൻസ്ഫോർമർ, ബിൽ, കണക്ഷൻ, വീധി ലൈറ്റ്, കോഴിക്കോട്, പാലക്കാട്, തൃശ്ശൂർ, കോട്ടയം, എറണാകുളം.');
    const lang = req.body?.language;
    if (lang === 'ml' || lang === 'en') form.append('language', lang);

    const controller = new AbortController();
    const timer = setTimeout(() => controller.abort(), 45000);
    let response;
    try {
      response = await fetch('https://api.openai.com/v1/audio/transcriptions', {
        method: 'POST',
        headers: { Authorization: `Bearer ${process.env.OPENAI_API_KEY}` },
        body: form,
        signal: controller.signal,
      });
    } finally {
      clearTimeout(timer);
    }
    const json = await response.json();
    if (!response.ok) {
      return res.status(502).json({ ok: false, code: 'CLOUD_ASR_ERROR', message: json?.error?.message || 'Whisper transcription failed.' });
    }
    return res.json({ ok: true, text: json.text || '', language: json.language || '', provider: 'openai-whisper', duration: json.duration });
  } catch (err) {
    return res.status(502).json({ ok: false, code: 'CLOUD_ASR_UNREACHABLE', message: err?.message || 'Could not reach cloud speech service.' });
  }
});

app.get('/api/complaints', (req, res) => {
  const items = store.listComplaints({
    category: req.query.category,
    status: req.query.status,
    district: req.query.district,
    source: req.query.source,
    q: req.query.q,
  });
  res.json({ items, total: items.length });
});

app.get('/api/stats', (_req, res) => {
  res.json(store.getStats());
});

app.get('/api/ledger/verify', (_req, res) => {
  res.json(store.verifyLedger());
});

app.get('/api/complaints/:id', (req, res) => {
  const record = store.getComplaint(req.params.id);
  if (!record) return res.status(404).json({ error: 'Complaint intake not found.' });
  res.json(record);
});

app.post('/api/complaints', (req, res, next) => {
  try {
    const complaint = store.createComplaint(req.body || {});
    res.status(201).json({ complaint, ledger: store.verifyLedger() });
  } catch (err) {
    next(err);
  }
});

app.patch('/api/complaints/:id', (req, res, next) => {
  try {
    const complaint = store.updateComplaint(req.params.id, req.body || {});
    res.json({ complaint });
  } catch (err) {
    next(err);
  }
});

app.post('/api/demo/reset', (_req, res, next) => {
  try {
    res.json({ ok: true, stats: store.resetDemo(), ledger: store.verifyLedger() });
  } catch (err) {
    next(err);
  }
});

app.get('/api/export.csv', (req, res) => {
  const items = store.listComplaints({
    category: req.query.category,
    status: req.query.status,
    district: req.query.district,
    source: req.query.source,
    q: req.query.q,
  });
  const esc = (v) => `"${String(v ?? '').replace(/"/g, '""')}"`;
  const header = [
    'Intake ID', 'Created At', 'Data Type', 'Category (EN)', 'Category (ML)', 'Priority', 'Status',
    'Confidence %', 'District', 'Locality / Landmark', '13-digit Consumer No', 'Mobile',
    'Official KSEB Channel', 'Official KSEB Complaint Ref', 'Confirmed Via', 'Confirmed At',
    'Model Original Category', 'Caller Override', 'Transcript', 'Note',
  ];
  const lines = [header.map(esc).join(',')];
  for (const r of items) {
    lines.push([
      r.intakeId, r.createdAt, r.source === 'sample' ? 'SAMPLE DEMO' : 'LIVE INTAKE', r.catMeta?.nameEn, r.catMeta?.nameMl,
      r.priority, r.status, r.confidence, r.district, r.landmark, r.entities?.consumerNumber, r.entities?.phone,
      r.officialChannel, r.officialRef, r.confirmation?.method, r.confirmation?.confirmedAt,
      r.modelCategoryId, r.wasOverridden ? 'yes' : 'no', r.transcript, r.note,
    ].map(esc).join(','));
  }
  const csv = '\uFEFF' + lines.join('\r\n');
  res.setHeader('Content-Type', 'text/csv; charset=utf-8');
  res.setHeader('Content-Disposition', `attachment; filename="voice2kseb-intakes-${new Date().toISOString().slice(0, 10)}.csv"`);
  res.send(csv);
});

// Central error handler for our known status codes (never leak stack traces to browser)
app.use((err, _req, res, _next) => {
  const status = err.statusCode || 500;
  res.status(status).json({
    error: err.message || 'Unexpected server error.',
    code: err.code || 'INTERNAL_ERROR',
    details: err.details || undefined,
  });
});

const httpServer = http.createServer(app);

async function start() {
  if (isDev) {
    const { createServer: createViteServer } = await import('vite');
    const vite = await createViteServer({
      root: rootDir,
      configFile: path.join(rootDir, 'vite.config.ts'),
      server: {
        middlewareMode: true,
        hmr: { server: httpServer },
      },
      appType: 'spa',
    });
    app.use(vite.middlewares);
  } else {
    const distDir = path.join(rootDir, 'dist');
    if (fs.existsSync(distDir)) {
      app.use(express.static(distDir, { maxAge: '1h' }));
      app.get('*', (req, res, next) => {
        if (req.path.startsWith('/api/')) return next();
        res.sendFile(path.join(distDir, 'index.html'));
      });
    } else {
      app.get('/', (_req, res) => res.status(200).send('Voice2KSEB server is running. Build the client with `npm run build`.'));
    }
  }

  httpServer.listen(PORT, HOST, () => {
    console.log(`Voice2KSEB (${isDev ? 'dev + Vite middleware' : 'production'}) listening on http://${HOST}:${PORT}`);
  });
}

process.on('SIGINT', () => { store.close(); process.exit(0); });
process.on('SIGTERM', () => { store.close(); process.exit(0); });

start().catch((err) => {
  console.error('Failed to start Voice2KSEB server:', err);
  process.exit(1);
});
