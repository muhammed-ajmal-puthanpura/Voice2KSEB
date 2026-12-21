"""
Interactive Malayalam Speech-to-Text UI powered by Sarvam Saaras v4.

Run on Windows (from the folder containing your .env with SARVAM_API_KEY):
    python sarvam_stt_ui.py

No extra pip packages needed beyond `sarvamai` (Python standard library only for the web server).
"""

import base64
import json
import os
from pathlib import Path
import threading
import time
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from sarvamai import SarvamAI

MODEL_ID = "saaras:v4"
ALLOWED_MODES = {"codemix", "transcribe", "translate", "translit"}
ALLOWED_EXTS = {".webm", ".wav", ".mp3", ".m4a", ".mp4", ".ogg", ".opus", ".flac", ".aac", ".aiff"}
MAX_UPLOAD_BYTES = 30 * 1024 * 1024  # 30 MB safety cap for base64 JSON payload

_client = None
_client_lock = threading.Lock()


def load_key() -> str:
    """Read SARVAM_API_KEY from environment, falling back to .env next to this script."""
    env_file = Path(__file__).resolve().parent / ".env"
    if env_file.is_file():
        for raw in env_file.read_text(encoding="utf-8-sig").splitlines():
            line = raw.strip()
            if line.startswith("SARVAM_API_KEY="):
                value = line.split("=", 1)[1].strip().strip('"').strip("'")
                if value:
                    os.environ.setdefault("SARVAM_API_KEY", value)
                    break
    return os.environ.get("SARVAM_API_KEY", "").strip()


def get_client() -> SarvamAI:
    global _client
    with _client_lock:
        if _client is None:
            key = load_key()
            if not key:
                raise RuntimeError("SARVAM_API_KEY is missing in .env. Add your key to .env and restart.")
            _client = SarvamAI(api_subscription_key=key)
        return _client


PAGE = r'''<!doctype html>
<html lang="ml">
<head>
<meta charset="utf-8" />
<meta name="viewport" content="width=device-width, initial-scale=1" />
<link rel="icon" href="data:," />
<title>Sarvam Malayalam Voice-to-Text · Saaras v4</title>
<style>
  :root {
    --teal-950: #092125; --teal-900: #0d2c31; --teal-800: #144a4f; --teal-600: #288087;
    --teal-50: #f0f9f8; --amber: #f59e0b; --amber-light: #f7b032; --amber-bg: #fff7e6;
    --bg: #f2f5f4; --card: #ffffff; --line: #d9e5e4; --ink: #102c30; --muted: #5f7c80;
    --red: #dc2626; --green: #15803d; --green-bg: #e8f8ef; --green-line: #b6e6cb;
  }
  * { box-sizing: border-box; }
  body {
    margin: 0; font-family: 'Segoe UI', system-ui, -apple-system, sans-serif;
    background: var(--bg); color: var(--ink); line-height: 1.55; padding-bottom: 48px;
  }
  .mal, .transcript-text { font-family: 'Nirmala UI', 'Kartika', 'Noto Sans Malayalam', 'Segoe UI', sans-serif; }
  .topbar { background: var(--teal-900); color: #e6f7f5; padding: 22px 0; }
  .wrap { max-width: 1040px; margin: 0 auto; padding: 0 20px; }
  .topbar-inner { display: flex; align-items: center; justify-content: space-between; gap: 16px; flex-wrap: wrap; }
  .brand { display: flex; align-items: center; gap: 12px; }
  .logo { width: 44px; height: 44px; border-radius: 12px; background: var(--amber-light); color: var(--teal-950); display: flex; align-items: center; justify-content: center; font-weight: 900; font-size: 22px; }
  h1 { font-size: 22px; margin: 0; color: #fff; font-weight: 800; letter-spacing: -0.01em; }
  .sub { font-size: 13px; color: #b8e5e2; margin-top: 2px; }
  .key-badge { font-size: 12px; font-weight: 600; padding: 6px 12px; border-radius: 99px; background: rgba(255,255,255,0.1); border: 1px solid rgba(255,255,255,0.2); }
  .key-badge.ok { background: rgba(34,197,94,0.18); color: #bbf7d0; border-color: rgba(34,197,94,0.35); }
  .key-badge.missing { background: rgba(239,68,68,0.22); color: #fecaca; }
  .grid { display: grid; grid-template-columns: 1fr; gap: 18px; margin-top: 22px; }
  .card { background: var(--card); border: 1px solid var(--line); border-radius: 18px; padding: 20px 22px; box-shadow: 0 8px 24px rgba(13,44,49,0.05); }
  h2 { margin: 0 0 4px; font-size: 17px; color: var(--teal-900); }
  .hint { font-size: 12.5px; color: var(--muted); margin: 0 0 14px; }
  .mode-pills { display: grid; grid-template-columns: repeat(4, 1fr); gap: 10px; margin-bottom: 14px; }
  .mode-btn {
    text-align: left; border: 1.5px solid var(--line); background: #fbfdfd; border-radius: 12px; padding: 11px 12px; cursor: pointer;
    transition: border-color .15s, background .15s;
  }
  .mode-btn:hover { border-color: var(--teal-600); }
  .mode-btn.active { border-color: var(--teal-800); background: var(--teal-50); box-shadow: 0 0 0 2px rgba(40,128,135,0.12); }
  .mode-btn b { display: block; font-size: 14px; color: var(--teal-900); }
  .mode-btn span { display: block; font-size: 11.5px; color: var(--muted); margin-top: 3px; line-height: 1.4; }
  .mode-btn.active b { color: #0d5d62; }
  .opt-row { display: flex; align-items: center; gap: 14px; flex-wrap: wrap; font-size: 13px; color: var(--ink); }
  .opt-row select { border: 1px solid var(--line); border-radius: 9px; padding: 7px 10px; background: #fff; font-size: 13px; }
  details { margin-top: 10px; font-size: 12.5px; color: var(--muted); }
  details summary { cursor: pointer; font-weight: 600; color: var(--teal-800); }
  details input { width: 100%; margin-top: 8px; padding: 8px 10px; border: 1px solid var(--line); border-radius: 9px; font-size: 13px; }

  .studio { display: grid; grid-template-columns: 220px 1fr; gap: 22px; align-items: center; background: linear-gradient(150deg, #0c292e, #154b51); color: #efffff; border-radius: 16px; padding: 20px; }
  .mic-col { display: flex; flex-direction: column; align-items: center; gap: 10px; }
  .mic-btn {
    position: relative; width: 96px; height: 96px; border-radius: 50%; border: none; cursor: pointer;
    background: linear-gradient(155deg, #ffc75c, #f59e0b); color: var(--teal-950); font-size: 38px;
    display: flex; align-items: center; justify-content: center;
    box-shadow: 0 8px 28px rgba(245,158,11,0.35); transition: transform .15s;
  }
  .mic-btn:hover:not(:disabled) { transform: scale(1.05); }
  .mic-btn.recording { background: linear-gradient(155deg, #ff6b5e, #dc2626); color: #fff; animation: pulse 1.3s ease-in-out infinite; }
  .mic-btn:disabled { opacity: 0.55; cursor: not-allowed; }
  @keyframes pulse { 0%, 100% { box-shadow: 0 0 0 0 rgba(239,68,68,0.5); } 50% { box-shadow: 0 0 0 16px rgba(239,68,68,0); } }
  .timer { font-family: Consolas, monospace; font-size: 18px; font-weight: 700; color: #ffd480; }
  .mic-label { font-size: 12px; color: #b8e5e2; text-align: center; }
  canvas { width: 100%; height: 56px; display: block; background: rgba(0,0,0,0.2); border-radius: 10px; }
  .budget { height: 6px; background: rgba(255,255,255,0.14); border-radius: 99px; overflow: hidden; margin-top: 10px; }
  .budget-bar { height: 100%; width: 0%; background: var(--amber-light); transition: width .2s linear; }
  .studio-status { font-size: 12.5px; color: #ccefed; margin-top: 10px; min-height: 20px; }

  .upload-row { display: flex; align-items: center; gap: 10px; flex-wrap: wrap; margin-top: 14px; }
  .btn {
    border: 1px solid var(--line); background: #fff; color: var(--teal-900); border-radius: 10px;
    padding: 10px 16px; font-size: 14px; font-weight: 700; cursor: pointer; display: inline-flex; align-items: center; gap: 8px;
  }
  .btn:hover:not(:disabled) { border-color: var(--teal-600); background: var(--teal-50); }
  .btn-primary { background: var(--teal-900); border-color: var(--teal-900); color: #fff; }
  .btn-primary:hover:not(:disabled) { background: var(--teal-800); color: #fff; }
  .btn:disabled { opacity: 0.45; cursor: not-allowed; }
  .dropzone {
    border: 2px dashed #b9d6d4; border-radius: 12px; padding: 16px 18px; text-align: center; font-size: 13px; color: var(--ink);
    cursor: pointer; background: #fbfefe; transition: background .15s, border-color .15s; margin-top: 14px;
  }
  .dropzone.drag { border-color: var(--teal-600); background: var(--teal-50); }
  .clip-bar { display: flex; align-items: center; gap: 12px; flex-wrap: wrap; margin-top: 12px; background: var(--teal-50); border: 1px solid #cfece9; border-radius: 11px; padding: 10px 14px; }
  .clip-bar audio { height: 34px; max-width: 100%; flex: 1; min-width: 220px; }
  .clip-name { font-size: 12px; font-weight: 600; color: var(--teal-900); }

  .alert { border-radius: 11px; padding: 12px 14px; font-size: 13.5px; margin-top: 14px; border: 1px solid; display: none; }
  .alert.err { display: block; background: #fef2f2; border-color: #fca5a5; color: #991b1b; }
  .alert.warn { display: block; background: var(--amber-bg); border-color: #f5d392; color: #854d0e; }

  .transcript-box {
    background: #f7fcfc; border: 1.5px solid #cde9e6; border-radius: 14px; padding: 20px;
    min-height: 130px; margin-top: 12px;
  }
  .transcript-text { font-size: 22px; line-height: 1.8; color: var(--teal-950); font-weight: 600; word-break: break-word; }
  .transcript-placeholder { color: #7da3a1; font-size: 15px; font-weight: 400; }
  .meta-line { display: flex; align-items: center; gap: 10px; flex-wrap: wrap; font-size: 12px; color: var(--muted); margin-top: 12px; }
  .pill { background: var(--green-bg); color: var(--green); border: 1px solid var(--green-line); border-radius: 99px; padding: 2px 9px; font-weight: 700; font-size: 11px; }
  .spin { display: inline-block; width: 14px; height: 14px; border: 2px solid #d3ecea; border-top-color: var(--teal-800); border-radius: 50%; animation: rot .8s linear infinite; vertical-align: middle; margin-right: 6px; }
  @keyframes rot { to { transform: rotate(360deg); } }

  .history-list { display: flex; flex-direction: column; gap: 8px; margin-top: 10px; }
  .hist-item { border: 1px solid var(--line); border-radius: 10px; background: #fbfdfd; padding: 9px 12px; cursor: pointer; text-align: left; }
  .hist-item:hover { border-color: var(--teal-600); background: var(--teal-50); }
  .hist-top { font-size: 11px; color: var(--muted); display: flex; justify-content: space-between; margin-bottom: 3px; }
  .hist-txt { font-size: 14px; color: var(--ink); overflow: hidden; display: -webkit-box; -webkit-line-clamp: 2; -webkit-box-orient: vertical; line-height: 1.6; }
  footer { text-align: center; font-size: 11.5px; color: var(--muted); margin-top: 22px; }

  @media (max-width: 760px) {
    .mode-pills { grid-template-columns: repeat(2, 1fr); }
    .studio { grid-template-columns: 1fr; }
  }
</style>
</head>
<body>
<div class="topbar">
  <div class="wrap topbar-inner">
    <div class="brand">
      <div class="logo">S</div>
      <div>
        <h1>Sarvam Malayalam Voice-to-Text</h1>
        <div class="sub">Speech to Text with <b>Saaras v4</b> (saaras:v4) · Powered by Sarvam AI</div>
      </div>
    </div>
    <span id="keyBadge" class="key-badge">Checking key…</span>
  </div>
</div>

<div class="wrap grid">
  <div class="card">
    <h2>1. Choose how you want the transcript written</h2>
    <p class="hint">Record once or pick a file — switch modes and click “Transcribe” again to compare outputs without re-speaking.</p>
    <div class="mode-pills" id="modePills">
      <button class="mode-btn active" data-mode="codemix"><b>Code-mix · മിക്സഡ്</b><span>Malayalam in മലയാളം, English words in English</span></button>
      <button class="mode-btn" data-mode="transcribe"><b>Malayalam · മലയാളം</b><span>Full Malayalam script transcription</span></button>
      <button class="mode-btn" data-mode="translate"><b>To English</b><span>Speak Malayalam → English text</span></button>
      <button class="mode-btn" data-mode="translit"><b>Manglish (Roman)</b><span>Malayalam sound in Latin letters</span></button>
    </div>
    <div class="opt-row">
      <label>Language:
        <select id="langSelect">
          <option value="ml-IN" selected>Malayalam (ml-IN)</option>
          <option value="unknown">Auto-detect (unknown)</option>
        </select>
      </label>
      <span style="font-size:12px;color:var(--muted)">Model: <b>saaras:v4</b> · Limit: <b>30 seconds</b> per clip</span>
    </div>
    <details>
      <summary>Optional: help it recognize KSEB / place names (keyterms)</summary>
      <input id="keytermsInput" placeholder="e.g. KSEB, കറന്റ്, transformer, Kozhikode, മീറ്റർ (separate with commas)" />
    </details>

    <div style="margin-top:16px" class="studio">
      <div class="mic-col">
        <button id="micBtn" class="mic-btn" title="Click to start/stop recording">🎤</button>
        <div id="timer" class="timer">00:00</div>
        <div class="mic-label" id="micLabel">Click mic & speak Malayalam</div>
      </div>
      <div>
        <canvas id="wave" width="800" height="112"></canvas>
        <div class="budget"><div class="budget-bar" id="budgetBar"></div></div>
        <div class="studio-status" id="studioStatus">Live microphone input — auto-transcribes when you press Stop. Max 28s auto-stop.</div>
      </div>
    </div>

    <div class="dropzone" id="dropzone">
      <b>…or drop / click to upload an audio file</b><br />
      <span style="font-size:11.5px;color:var(--muted)">WAV, MP3, M4A, OGG, FLAC or WebM (under 30 seconds works best)</span>
      <input id="fileInput" type="file" accept="audio/*,.m4a,.wav,.mp3,.ogg,.flac,.webm" style="display:none" />
    </div>

    <div class="clip-bar" id="clipBar" style="display:none">
      <div>
        <div class="clip-name" id="clipName"></div>
      </div>
      <audio id="player" controls></audio>
      <button class="btn btn-primary" id="transcribeBtn">✨ Transcribe</button>
      <button class="btn" id="clearBtn">Clear</button>
    </div>

    <div id="alertBox" class="alert"></div>
  </div>

  <div class="card">
    <div style="display:flex;justify-content:space-between;align-items:center;gap:10px;flex-wrap:wrap">
      <h2 style="margin:0">2. Transcript</h2>
      <div style="display:flex;gap:8px">
        <button class="btn" id="copyBtn" disabled>📋 Copy</button>
        <button class="btn" id="dlBtn" disabled>⬇ Save .txt</button>
      </div>
    </div>
    <div class="transcript-box">
      <div id="transcriptOut" class="transcript-text mal transcript-placeholder">Speak in Malayalam or upload a clip — your transcript will appear here.</div>
    </div>
    <div class="meta-line" id="metaLine"></div>
  </div>

  <div class="card" id="historyCard" style="display:none">
    <h2>Recent transcriptions</h2>
    <p class="hint">Click any item to bring it back with its audio clip.</p>
    <div class="history-list" id="historyList"></div>
  </div>
</div>
<footer>Runs locally on your PC (127.0.0.1). Only your audio clip is sent to Sarvam AI for transcription.</footer>

<script>
const $ = (id) => document.getElementById(id);
let mode = 'codemix';
let mediaRecorder = null;
let chunks = [];
let recording = false;
let audioCtx = null, analyser = null, micStream = null, drawRaf = null;
let recStart = 0, timerInt = null, autoStopTimeout = null;
let currentBlob = null, currentUrl = null, currentLabel = '';
let busy = false;
const history = [];
const MODE_LABELS = { codemix: 'Code-mix', transcribe: 'Malayalam', translate: 'To English', translit: 'Manglish' };

fetch('/api/health').then(r => r.json()).then(d => {
  const b = $('keyBadge');
  if (d.keyLoaded) { b.textContent = '✓ SARVAM_API_KEY loaded from .env'; b.classList.add('ok'); }
  else { b.textContent = '✗ SARVAM_API_KEY missing in .env'; b.classList.add('missing'); showAlert('err', 'Your SARVAM_API_KEY is not set in .env next to sarvam_stt_ui.py. Add it and restart this script.'); }
});

document.querySelectorAll('.mode-btn').forEach(btn => {
  btn.onclick = () => {
    document.querySelectorAll('.mode-btn').forEach(x => x.classList.remove('active'));
    btn.classList.add('active');
    mode = btn.dataset.mode;
  };
});

function showAlert(kind, msg) {
  const box = $('alertBox');
  box.className = 'alert ' + kind;
  box.textContent = msg;
  clearTimeout(showAlert._t);
  if (kind === 'warn') showAlert._t = setTimeout(() => { box.className = 'alert'; }, 9000);
}
function clearAlert() { $('alertBox').className = 'alert'; }

function drawIdle() {
  const c = $('wave'), ctx = c.getContext('2d');
  ctx.clearRect(0, 0, c.width, c.height);
  ctx.fillStyle = 'rgba(184,229,226,0.28)';
  for (let i = 0; i < 42; i++) ctx.fillRect(8 + i * 18.5, 52, 8, 8);
}
drawIdle();

function drawLive() {
  const c = $('wave'), ctx = c.getContext('2d');
  if (!analyser) return drawIdle();
  const data = new Uint8Array(analyser.frequencyBinCount);
  analyser.getByteFrequencyData(data);
  ctx.clearRect(0, 0, c.width, c.height);
  for (let i = 0; i < 42; i++) {
    const v = data[Math.floor((i / 42) * data.length * 0.65)] / 255;
    const h = Math.max(8, v * 96);
    ctx.fillStyle = v > 0.28 ? '#f7b032' : '#3c858b';
    const x = 8 + i * 18.5;
    ctx.beginPath();
    ctx.roundRect ? ctx.roundRect(x, (112 - h) / 2, 9, h, 5) : ctx.rect(x, (112 - h) / 2, 9, h);
    ctx.fill();
  }
  drawRaf = requestAnimationFrame(drawLive);
}

function fmtTime(sec) {
  const m = String(Math.floor(sec / 60)).padStart(2, '0');
  const s = String(sec % 60).padStart(2, '0');
  return m + ':' + s;
}

async function toggleMic() {
  clearAlert();
  if (recording) { stopMic(); return; }
  if (!navigator.mediaDevices || !navigator.mediaDevices.getUserMedia) {
    return showAlert('err', 'Browser microphone API not available here. Please open this page in Chrome or Edge at http://localhost or http://127.0.0.1, or upload an audio file instead.');
  }
  try {
    micStream = await navigator.mediaDevices.getUserMedia({ audio: true });
  } catch (e) {
    return showAlert('err', 'Microphone access was blocked or unavailable (' + (e.name || e.message) + '). Allow microphone access in your browser address bar, or upload an audio file.');
  }

  const candidates = ['audio/webm;codecs=opus', 'audio/webm', 'audio/mp4', 'audio/ogg'];
  const mime = candidates.find(m => window.MediaRecorder && MediaRecorder.isTypeSupported(m)) || '';
  try {
    mediaRecorder = mime ? new MediaRecorder(micStream, { mimeType: mime }) : new MediaRecorder(micStream);
  } catch (e) {
    return showAlert('err', 'Could not start MediaRecorder in this browser. Try Chrome or Edge on Windows.');
  }

  chunks = [];
  mediaRecorder.ondataavailable = (ev) => { if (ev.data && ev.data.size) chunks.push(ev.data); };
  mediaRecorder.onstop = onMicStopped;

  try {
    audioCtx = new (window.AudioContext || window.webkitAudioContext)();
    const src = audioCtx.createMediaStreamSource(micStream);
    analyser = audioCtx.createAnalyser();
    analyser.fftSize = 512;
    src.connect(analyser);
    drawLive();
  } catch (e) { analyser = null; }

  recording = true;
  recStart = Date.now();
  mediaRecorder.start(250);
  $('micBtn').classList.add('recording');
  $('micBtn').textContent = '■';
  $('micLabel').textContent = 'Recording — click ■ to stop';
  $('studioStatus').textContent = 'Listening… speak clearly in Malayalam (or Malayalam + English mix).';
  timerInt = setInterval(() => {
    const sec = Math.floor((Date.now() - recStart) / 1000);
    $('timer').textContent = fmtTime(sec);
    $('budgetBar').style.width = Math.min(100, (sec / 30) * 100) + '%';
    $('budgetBar').style.background = sec >= 24 ? '#ef4444' : '#f7b032';
  }, 200);
  autoStopTimeout = setTimeout(() => { if (recording) { showAlert('warn', 'Auto-stopped at 28 seconds — Saaras REST transcribes up to 30 seconds per request.'); stopMic(); } }, 28000);
}

function stopMic() {
  recording = false;
  clearInterval(timerInt);
  clearTimeout(autoStopTimeout);
  try { if (mediaRecorder && mediaRecorder.state !== 'inactive') mediaRecorder.stop(); } catch (e) {}
  if (micStream) micStream.getTracks().forEach(t => t.stop());
  if (drawRaf) cancelAnimationFrame(drawRaf);
  analyser = null;
  setTimeout(() => { if (audioCtx) { audioCtx.close(); audioCtx = null; } drawIdle(); }, 80);
  $('micBtn').classList.remove('recording');
  $('micBtn').textContent = '🎤';
  $('micLabel').textContent = 'Click mic & speak again';
}

async function onMicStopped() {
  const type = (mediaRecorder && mediaRecorder.mimeType) || 'audio/webm';
  const blob = new Blob(chunks, { type });
  if (blob.size < 500) {
    showAlert('warn', 'Recording was very short — try speaking for a couple of seconds.');
    return;
  }
  const ext = type.includes('mp4') ? 'm4a' : type.includes('ogg') ? 'ogg' : 'webm';
  setClip(blob, 'Mic recording (' + ext.toUpperCase() + ', ' + Math.round(blob.size / 1024) + ' KB)', 'recording.' + ext);
  transcribeNow();
}

function setClip(blob, label, filename) {
  if (currentUrl) URL.revokeObjectURL(currentUrl);
  currentBlob = blob;
  currentUrl = URL.createObjectURL(blob);
  currentLabel = label;
  $('clipBar').style.display = 'flex';
  $('clipName').textContent = label;
  $('player').src = currentUrl;
  setCurrentFilename(filename);
}
let currentFilename = 'audio.wav';
function setCurrentFilename(fn) { currentFilename = fn; }

$('micBtn').onclick = toggleMic;
$('transcribeBtn').onclick = () => transcribeNow();
$('clearBtn').onclick = () => {
  if (currentUrl) URL.revokeObjectURL(currentUrl);
  currentBlob = null; currentUrl = null; currentLabel = '';
  $('clipBar').style.display = 'none';
  $('player').removeAttribute('src');
  $('transcriptOut').textContent = 'Speak in Malayalam or upload a clip — your transcript will appear here.';
  $('transcriptOut').classList.add('transcript-placeholder');
  $('metaLine').innerHTML = '';
  $('copyBtn').disabled = true; $('dlBtn').disabled = true;
  $('timer').textContent = '00:00'; $('budgetBar').style.width = '0%';
  clearAlert();
};

function handleFile(file) {
  clearAlert();
  if (!file) return;
  if (file.size > 20 * 1024 * 1024) return showAlert('err', 'That file is larger than 20 MB. Please use a short clip under 30 seconds.');
  const durAudio = document.createElement('audio');
  const u = URL.createObjectURL(file);
  durAudio.preload = 'metadata';
  durAudio.onloadedmetadata = () => {
    if (Number.isFinite(durAudio.duration) && durAudio.duration > 30.3) {
      showAlert('warn', 'This clip is ~' + Math.round(durAudio.duration) + 's long. The quick Sarvam REST API takes clips up to 30 seconds — try recording a shorter 10–20s clip.');
    } else {
      clearAlert();
    }
    URL.revokeObjectURL(u);
  };
  durAudio.src = u;
  const cleanName = file.name.replace(/[^a-zA-Z0-9._-]/g, '_');
  setClip(file, file.name + ' (' + Math.round(file.size / 1024) + ' KB)', cleanName || 'audio.wav');
  transcribeNow();
}

$('fileInput').onchange = (e) => handleFile(e.target.files[0]);
$('dropzone').onclick = () => $('fileInput').click();
$('dropzone').ondragover = (e) => { e.preventDefault(); $('dropzone').classList.add('drag'); };
$('dropzone').ondragleave = () => $('dropzone').classList.remove('drag');
$('dropzone').ondrop = (e) => { e.preventDefault(); $('dropzone').classList.remove('drag'); handleFile(e.dataTransfer.files[0]); };

function blobToB64(blob) {
  return new Promise((resolve, reject) => {
    const fr = new FileReader();
    fr.onload = () => resolve(String(fr.result).split(',')[1] || '');
    fr.onerror = reject;
    fr.readAsDataURL(blob);
  });
}

async function transcribeNow() {
  if (busy) return;
  if (!currentBlob) return showAlert('warn', 'Record something or choose an audio file first.');
  clearAlert();
  busy = true;
  $('transcribeBtn').disabled = true;
  $('micBtn').disabled = true;
  const out = $('transcriptOut');
  out.classList.remove('transcript-placeholder');
  out.innerHTML = '<span class="spin"></span>Transcribing with Sarvam Saaras v4 (' + (mode === 'translate' ? 'translating to English' : MODE_LABELS[mode]) + ')…';
  $('metaLine').innerHTML = '';
  $('studioStatus').textContent = 'Sending audio to Sarvam Speech-to-Text…';

  const kts = $('keytermsInput').value.split(',').map(s => s.trim()).filter(Boolean).slice(0, 50).map(s => s.slice(0, 64));

  try {
    const b64 = await blobToB64(currentBlob);
    const res = await fetch('/api/transcribe', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        audio: b64,
        filename: currentFilename || 'audio.wav',
        mimeType: currentBlob.type || 'application/octet-stream',
        mode: mode,
        languageCode: $('langSelect').value,
        keyterms: kts,
      })
    });
    const data = await res.json();
    if (!res.ok || data.error) throw new Error(data.error || ('Request failed (' + res.status + ')'));

    out.textContent = data.transcript || '(Empty transcript — try speaking a bit louder or clearer, or use code-mix mode.)';
    if (!data.transcript) out.classList.add('transcript-placeholder');
    $('metaLine').innerHTML = '';
    const pill = document.createElement('span'); pill.className = 'pill';
    pill.textContent = MODE_LABELS[mode] + ' · ' + (data.languageCode || $('langSelect').value);
    $('metaLine').appendChild(pill);
    $('metaLine').appendChild(document.createTextNode((data.transcript || '').length + ' characters'));
    if (data.requestId) $('metaLine').appendChild(document.createTextNode('· req: ' + data.requestId.slice(0, 12) + '…'));
    $('copyBtn').disabled = !data.transcript;
    $('dlBtn').disabled = !data.transcript;
    $('studioStatus').textContent = 'Done! Try another mode above and click Transcribe to compare.';

    history.unshift({ time: new Date().toLocaleTimeString([], { hour: '2-digit', minute: '2-digit', second: '2-digit' }), modeLabel: MODE_LABELS[mode], lang: data.languageCode || '', text: data.transcript || '', url: currentUrl });
    if (history.length > 12) history.pop();
    renderHistory();
  } catch (e) {
    out.textContent = 'Could not transcribe this clip.';
    out.classList.add('transcript-placeholder');
    showAlert('err', e.message || String(e));
    $('studioStatus').textContent = 'Transcription failed — see message below mic area.';
  } finally {
    busy = false;
    $('transcribeBtn').disabled = !currentBlob;
    $('micBtn').disabled = false;
  }
}

function renderHistory() {
  if (!history.length) return;
  $('historyCard').style.display = 'block';
  const list = $('historyList');
  list.innerHTML = '';
  history.forEach(h => {
    const item = document.createElement('button');
    item.className = 'hist-item';
    const top = document.createElement('div'); top.className = 'hist-top';
    top.textContent = h.modeLabel + ' · ' + h.time;
    const txt = document.createElement('div'); txt.className = 'hist-txt mal'; txt.textContent = h.text || '(empty)';
    item.appendChild(top); item.appendChild(txt);
    item.onclick = () => {
      $('transcriptOut').textContent = h.text || '(empty)';
      $('transcriptOut').classList.toggle('transcript-placeholder', !h.text);
      $('copyBtn').disabled = !h.text; $('dlBtn').disabled = !h.text;
      window.scrollTo({ top: 0, behavior: 'smooth' });
    };
    list.appendChild(item);
  });
}

$('copyBtn').onclick = async () => {
  try { await navigator.clipboard.writeText($('transcriptOut').textContent); $('copyBtn').textContent = '✓ Copied!'; setTimeout(() => $('copyBtn').textContent = '📋 Copy', 1600); }
  catch (e) { showAlert('warn', 'Clipboard blocked — select the text manually.'); }
};
$('dlBtn').onclick = () => {
  const b = new Blob([$('transcriptOut').textContent], { type: 'text/plain;charset=utf-8' });
  const a = document.createElement('a');
  a.href = URL.createObjectURL(b); a.download = 'sarvam-transcript.txt'; a.click();
};
</script>
</body>
</html>'''


class STTHandler(BaseHTTPRequestHandler):
    server_version = "SarvamSTTUI/1.0"

    def _send_json(self, code: int, payload: dict):
        raw = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def log_message(self, fmt, *args):
        pass

    def do_GET(self):
        if self.path in ("/", "/index.html"):
            body = PAGE.encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
        elif self.path == "/api/health":
            self._send_json(200, {"ok": True, "model": MODEL_ID, "keyLoaded": bool(load_key())})
        else:
            self._send_json(404, {"error": "Not found"})

    def do_POST(self):
        if self.path != "/api/transcribe":
            return self._send_json(404, {"error": "Not found"})

        length = int(self.headers.get("Content-Length") or 0)
        if length <= 0 or length > MAX_UPLOAD_BYTES:
            return self._send_json(413, {"error": "Audio payload is too large. Please use a clip under 30 seconds."})

        try:
            payload = json.loads(self.rfile.read(length).decode("utf-8"))
            audio_bytes = base64.b64decode(payload.get("audio") or "")
        except Exception:
            return self._send_json(400, {"error": "Could not read the uploaded audio data."})

        if not audio_bytes:
            return self._send_json(400, {"error": "Audio clip is empty."})

        mode = payload.get("mode") if payload.get("mode") in ALLOWED_MODES else "codemix"
        language_code = str(payload.get("languageCode") or "ml-IN")
        if language_code not in ("ml-IN", "unknown"):
            language_code = "ml-IN"

        # Safe filename extension for multipart upload
        raw_name = str(payload.get("filename") or "audio.wav")
        ext = Path(raw_name).suffix.lower()
        if ext not in ALLOWED_EXTS:
            mt = str(payload.get("mimeType") or "")
            ext = ".mp4" if "mp4" in mt else ".wav" if "wav" in mt else ".ogg" if "ogg" in mt else ".webm"
        filename = f"voice{ext}"
        mime_type = str(payload.get("mimeType") or "").split(";")[0] or "application/octet-stream"

        keyterms = [str(k).strip()[:64] for k in (payload.get("keyterms") or []) if str(k).strip()][:50]
        if len(language_code) > 20:
            language_code = "ml-IN"

        t0 = time.time()
        try:
            client = get_client()
            kwargs = {
                "file": (filename, audio_bytes, mime_type),
                "model": MODEL_ID,
                "mode": mode,
                "language_code": language_code,
                "request_options": {"timeout_in_seconds": 90},
            }
            if keyterms:
                kwargs["keyterms"] = keyterms
            resp = client.speech_to_text.transcribe(**kwargs)
            elapsed = int((time.time() - t0) * 1000)
            print(f"[STT] {mode}/{language_code} {len(audio_bytes)//1024}KB -> ok in {elapsed} ms", flush=True)
            return self._send_json(200, {
                "transcript": resp.transcript or "",
                "languageCode": getattr(resp, "language_code", None) or language_code,
                "requestId": getattr(resp, "request_id", None) or "",
            })
        except Exception as e:
            msg = self._friendly_error(e)
            print(f"[STT] error: {msg}", flush=True)
            status = getattr(e, "status_code", 502)
            if not isinstance(status, int) or status < 400 or status > 599:
                status = 502
            return self._send_json(status, {"error": msg})

    @staticmethod
    def _friendly_error(e: Exception) -> str:
        body = getattr(e, "body", None)
        msg = ""
        if isinstance(body, dict):
            msg = str(body.get("message") or body.get("error") or body.get("detail") or body)
        elif body:
            msg = str(body)
        else:
            msg = str(e) or type(e).__name__
        low = msg.lower()
        if "subscription key" in low or "unauthorized" in low or "invalid" in low and "key" in low:
            msg += " (Check SARVAM_API_KEY in your .env file and restart sarvam_stt_ui.py.)"
        return msg[:900]


def main():
    key_ok = bool(load_key())
    httpd = None
    last_err = None
    for port in range(8765, 8780):
        try:
            httpd = ThreadingHTTPServer(("127.0.0.1", port), STTHandler)
            break
        except OSError as e:
            last_err = e
    if httpd is None:
        raise SystemExit(f"Could not find a free local port near 8765: {last_err}")

    url = f"http://127.0.0.1:{httpd.server_address[1]}"
    print("=" * 62)
    print("  Sarvam Malayalam Voice-to-Text UI  (Saaras v4)")
    print(f"  Open: {url}")
    print(f"  SARVAM_API_KEY loaded: {'Yes' if key_ok else 'NO — put it in .env next to sarvam_stt_ui.py and restart'}")
    print("  Press Ctrl+C here to stop the UI server.")
    print("=" * 62, flush=True)

    threading.Timer(0.8, lambda: webbrowser.open(url)).start()
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        print("\nStopped.")
    finally:
        httpd.server_close()


if __name__ == "__main__":
    main()
