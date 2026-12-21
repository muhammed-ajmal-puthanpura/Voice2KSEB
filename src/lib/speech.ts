// Browser speech helpers: live speech recognition, TTS read-back, real microphone
// analyser levels + MediaRecorder audio clip capture, and IndexedDB clip storage.

export interface SpeechRecognitionLike {
  lang: string;
  continuous: boolean;
  interimResults: boolean;
  maxAlternatives: number;
  onresult: ((e: unknown) => void) | null;
  onerror: ((e: unknown) => void) | null;
  onend: (() => void) | null;
  onaudiostart?: (() => void) | null;
  start: () => void;
  stop: () => void;
  abort: () => void;
}

declare global {
  interface Window {
    SpeechRecognition?: new () => SpeechRecognitionLike;
    webkitSpeechRecognition?: new () => SpeechRecognitionLike;
  }
}

export function getSpeechRecognitionCtor() {
  if (typeof window === 'undefined') return null;
  return window.SpeechRecognition || window.webkitSpeechRecognition || null;
}

export function isSpeechRecognitionSupported(): boolean {
  return Boolean(getSpeechRecognitionCtor());
}

export function createSpeechRecognition(lang = 'ml-IN', continuous = true): SpeechRecognitionLike | null {
  const Ctor = getSpeechRecognitionCtor();
  if (!Ctor) return null;
  const rec = new Ctor();
  rec.lang = lang;
  rec.continuous = continuous;
  rec.interimResults = true;
  rec.maxAlternatives = 1;
  return rec;
}

let cachedVoices: SpeechSynthesisVoice[] = [];
if (typeof window !== 'undefined' && 'speechSynthesis' in window) {
  try {
    const loadVoices = () => { cachedVoices = window.speechSynthesis.getVoices(); };
    loadVoices();
    window.speechSynthesis.onvoiceschanged = loadVoices;
  } catch {
    // Headless or restricted environment — ignore
  }
}

export function pickVoice(langTag: string): SpeechSynthesisVoice | undefined {
  const target = langTag.toLowerCase();
  const prefix = target.split('-')[0];
  return (
    cachedVoices.find((v) => v.lang?.toLowerCase() === target) ||
    cachedVoices.find((v) => v.lang?.toLowerCase().replace('_', '-').startsWith(prefix)) ||
    (prefix === 'ml' ? cachedVoices.find((v) => /malayalam|ml-/i.test(`${v.name} ${v.lang}`)) : undefined) ||
    (prefix === 'en' ? cachedVoices.find((v) => v.lang?.toLowerCase().startsWith('en-in')) || cachedVoices.find((v) => v.lang?.toLowerCase().startsWith('en')) : undefined)
  );
}

export function speakText(text: string, langTag = 'ml-IN', onEnd?: () => void): { cancel: () => void } | null {
  if (typeof window === 'undefined' || !('speechSynthesis' in window)) {
    onEnd?.();
    return null;
  }
  try {
    window.speechSynthesis.cancel();
    const utter = new SpeechSynthesisUtterance(text);
    utter.lang = langTag;
    const voice = pickVoice(langTag);
    if (voice) utter.voice = voice;
    utter.rate = langTag.startsWith('ml') ? 0.92 : 0.96;
    utter.pitch = 1;
    let finished = false;
    const finish = () => {
      if (finished) return;
      finished = true;
      clearTimeout(timer);
      onEnd?.();
    };
    const approxMs = Math.max(4500, Math.min(35000, text.length * (langTag.startsWith('ml') ? 120 : 62)));
    const timer = setTimeout(finish, approxMs);
    utter.onend = finish;
    utter.onerror = finish;
    window.speechSynthesis.speak(utter);
    return {
      cancel: () => {
        try { window.speechSynthesis.cancel(); } catch { /* ignore */ }
        finish();
      },
    };
  } catch {
    onEnd?.();
    return null;
  }
}

export function stopSpeaking() {
  if (typeof window !== 'undefined' && 'speechSynthesis' in window) {
    try { window.speechSynthesis.cancel(); } catch { /* ignore */ }
  }
}

// ---------------------------------------------------------------------------
// Real microphone stream: Web Audio analyser bars + MediaRecorder clip for replay.
// Runs independently from Web Speech API so one failing never kills the other.
// ---------------------------------------------------------------------------
export interface MicCaptureHandle {
  stream: MediaStream | null;
  getLevels: (count?: number) => number[];
  stop: () => Promise<{ blob: Blob | null; durationSec: number; mimeType: string }>;
}

export async function startMicCapture(): Promise<MicCaptureHandle> {
  if (!navigator.mediaDevices?.getUserMedia) {
    throw new Error('Microphone access is not supported in this browser.');
  }
  const stream = await navigator.mediaDevices.getUserMedia({
    audio: { echoCancellation: true, noiseSuppression: true, autoGainControl: true },
  });

  let ctx: AudioContext | null = null;
  let analyser: AnalyserNode | null = null;
  let freqData: Uint8Array<ArrayBuffer> | null = null;
  try {
    const AudioCtx = window.AudioContext || (window as unknown as { webkitAudioContext: typeof AudioContext }).webkitAudioContext;
    ctx = new AudioCtx();
    await ctx.resume().catch(() => undefined);
    const src = ctx.createMediaStreamSource(stream);
    analyser = ctx.createAnalyser();
    analyser.fftSize = 128;
    analyser.smoothingTimeConstant = 0.78;
    src.connect(analyser);
    freqData = new Uint8Array(new ArrayBuffer(analyser.frequencyBinCount));
  } catch {
    ctx = null;
  }

  let mediaRecorder: MediaRecorder | null = null;
  let chunks: BlobPart[] = [];
  const mimeCandidates = ['audio/webm;codecs=opus', 'audio/webm', 'audio/mp4'];
  let chosenMime = '';
  try {
    if (typeof MediaRecorder !== 'undefined') {
      chosenMime = mimeCandidates.find((m) => MediaRecorder.isTypeSupported(m)) || '';
      mediaRecorder = new MediaRecorder(stream, chosenMime ? { mimeType: chosenMime } : undefined);
      mediaRecorder.ondataavailable = (e) => {
        if (e.data && e.data.size > 0) chunks.push(e.data);
      };
      mediaRecorder.start(500);
    }
  } catch {
    mediaRecorder = null;
  }

  const startedAt = Date.now();
  let stopped = false;

  return {
    stream,
    getLevels(count = 40) {
      const levels: number[] = [];
      if (analyser && freqData && !stopped) {
        analyser.getByteFrequencyData(freqData);
        const bins = freqData.length;
        for (let i = 0; i < count; i++) {
          const idx = Math.min(bins - 1, Math.floor((i / count) * bins * 0.7) + 1);
          const val = freqData[idx] / 255;
          levels.push(Math.max(0.06, Math.min(1, val * 1.45)));
        }
      } else {
        for (let i = 0; i < count; i++) levels.push(0.06);
      }
      return levels;
    },
    stop() {
      stopped = true;
      const durationSec = Math.max(1, Math.round((Date.now() - startedAt) / 1000));
      return new Promise<{ blob: Blob | null; durationSec: number; mimeType: string }>((resolve) => {
        const finish = () => {
          try { stream.getTracks().forEach((t) => t.stop()); } catch { /* ignore */ }
          if (ctx) ctx.close().catch(() => undefined);
          const mimeType = chosenMime || (chunks[0] instanceof Blob ? chunks[0].type : 'audio/webm') || 'audio/webm';
          const blob = chunks.length ? new Blob(chunks, { type: mimeType.split(';')[0] }) : null;
          resolve({ blob, durationSec, mimeType });
        };
        if (mediaRecorder && mediaRecorder.state !== 'inactive') {
          mediaRecorder.onstop = finish;
          try { mediaRecorder.stop(); } catch { finish(); }
          setTimeout(finish, 1200);
        } else {
          finish();
        }
      });
    },
  };
}

// ---------------------------------------------------------------------------
// IndexedDB local audio clip store — keeps recorded audio on the user's device.
// (Never uploaded unless user explicitly opts into cloud ASR.)
// ---------------------------------------------------------------------------
function openAudioDb(): Promise<IDBDatabase | null> {
  return new Promise((resolve) => {
    try {
      if (!('indexedDB' in window)) return resolve(null);
      const req = indexedDB.open('voice2kseb-audio', 1);
      req.onupgradeneeded = () => {
        const db = req.result;
        if (!db.objectStoreNames.contains('clips')) db.createObjectStore('clips');
      };
      req.onsuccess = () => resolve(req.result);
      req.onerror = () => resolve(null);
    } catch {
      resolve(null);
    }
  });
}

export async function saveAudioClip(key: string, blob: Blob): Promise<boolean> {
  const db = await openAudioDb();
  if (!db) return false;
  return new Promise((resolve) => {
    try {
      const tx = db.transaction('clips', 'readwrite');
      tx.objectStore('clips').put(blob, key);
      tx.oncomplete = () => { db.close(); resolve(true); };
      tx.onerror = () => { db.close(); resolve(false); };
    } catch {
      db.close();
      resolve(false);
    }
  });
}

export async function getAudioClip(key: string): Promise<Blob | null> {
  if (!key) return null;
  const db = await openAudioDb();
  if (!db) return null;
  return new Promise((resolve) => {
    try {
      const tx = db.transaction('clips', 'readonly');
      const req = tx.objectStore('clips').get(key);
      req.onsuccess = () => { db.close(); resolve(req.result instanceof Blob ? req.result : null); };
      req.onerror = () => { db.close(); resolve(null); };
    } catch {
      db.close();
      resolve(null);
    }
  });
}
