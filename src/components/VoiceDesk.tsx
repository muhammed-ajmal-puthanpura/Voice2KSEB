import React, { useCallback, useEffect, useRef, useState } from 'react';
import {
  Mic, Square, Sparkles, Volume2, Info, AlertTriangle, X, Play, Trash2, Upload, Headphones,
  Keyboard, ShieldCheck, ArrowRight, Radio, CheckCircle2, Clock,
} from 'lucide-react';
import type { ClassificationResult, IntakeRecord, Lang, MetaData, SampleClip } from '../types';
import { both, tr } from '../i18n';
import { SAMPLE_CLIPS, DEFAULT_PREVIEW_TRANSCRIPT } from '../data/samples';
import { api, ApiError } from '../lib/api';
import {
  createSpeechRecognition, isSpeechRecognitionSupported, startMicCapture, speakText, stopSpeaking,
  saveAudioClip, type MicCaptureHandle, type SpeechRecognitionLike,
} from '../lib/speech';
import { WaveformBars } from './Waveform';
import { IntakeReviewCard } from './IntakeReviewCard';
import { ReceiptView } from './ReceiptView';

function formatTime(sec: number): string {
  const m = Math.floor(sec / 60).toString().padStart(2, '0');
  const s = (sec % 60).toString().padStart(2, '0');
  return `${m}:${s}`;
}

export function VoiceDesk({
  lang,
  meta,
  cloudWhisperConfigured,
  onPatchRecord,
  onViewInControlRoom,
  onStatsRefresh,
  toast,
}: {
  lang: Lang;
  meta: MetaData;
  cloudWhisperConfigured: boolean;
  onPatchRecord: (id: string, patch: Record<string, unknown>) => Promise<IntakeRecord>;
  onViewInControlRoom: (id: string) => void;
  onStatsRefresh: () => void;
  toast: (msg: string, type?: string) => void;
}) {
  const [text, setText] = useState(DEFAULT_PREVIEW_TRANSCRIPT);
  const [interim, setInterim] = useState('');
  const [result, setResult] = useState<ClassificationResult | null>(null);
  const [fieldValues, setFieldValues] = useState<Record<string, string>>({});
  const [classifying, setClassifying] = useState(false);
  const [isPreview, setIsPreview] = useState(true);
  const [confirmedRecord, setConfirmedRecord] = useState<IntakeRecord | null>(null);
  const [clarifiedUsed, setClarifiedUsed] = useState(false);

  const [speechMode, setSpeechMode] = useState<'malayalam' | 'english' | 'manglish'>('malayalam');
  const speechLangTag = speechMode === 'malayalam' ? 'ml-IN' : 'en-IN';

  const [micState, setMicState] = useState<'idle' | 'listening' | 'audio-only' | 'sample'>('idle');
  const [seconds, setSeconds] = useState(0);
  const [levels, setLevels] = useState<number[]>(() => Array(48).fill(0.12));
  const [notice, setNotice] = useState<string | null>(null);
  const [autoClassify, setAutoClassify] = useState(true);
  const [recordedClip, setRecordedClip] = useState<{ url: string; durationSec: number; label: string } | null>(null);
  const [activeAudioKey, setActiveAudioKey] = useState('');
  const [activeSampleId, setActiveSampleId] = useState<string | null>(null);
  const [formError, setFormError] = useState<string | null>(null);
  const [duplicateExisting, setDuplicateExisting] = useState<IntakeRecord | null>(null);

  const textareaRef = useRef<HTMLTextAreaElement | null>(null);
  const fileInputRef = useRef<HTMLInputElement | null>(null);
  const textRef = useRef(text);
  const micStateRef = useRef(micState);
  const recRef = useRef<SpeechRecognitionLike | null>(null);
  const listeningRef = useRef(false);
  const sessionBaseRef = useRef('');
  const captureRef = useRef<MicCaptureHandle | null>(null);
  const stopIntentRef = useRef(false);
  const shouldClassifyOnStopRef = useRef(true);
  const classifySeqRef = useRef(0);
  const fieldTimerRef = useRef<number | null>(null);
  const textDebounceRef = useRef<number | null>(null);
  const sampleTimerRef = useRef<number | null>(null);
  const sampleTimeoutRef = useRef<number | null>(null);
  const clearSampleTimers = useCallback(() => {
    if (sampleTimerRef.current) { clearInterval(sampleTimerRef.current); sampleTimerRef.current = null; }
    if (sampleTimeoutRef.current) { clearTimeout(sampleTimeoutRef.current); sampleTimeoutRef.current = null; }
  }, []);
  const speechReady = isSpeechRecognitionSupported();
  const lastAnalyzedTextRef = useRef('');
  const userEditedTextRef = useRef(false);
  const userCatChoiceRef = useRef<string | null>(null);

  const commitText = useCallback((val: string) => {
    textRef.current = val;
    setText(val);
  }, []);

  useEffect(() => {
    micStateRef.current = micState;
  }, [micState]);

  const clearTimers = useCallback(() => {
    if (sampleTimerRef.current) { clearInterval(sampleTimerRef.current); sampleTimerRef.current = null; }
    if (sampleTimeoutRef.current) { clearTimeout(sampleTimeoutRef.current); sampleTimeoutRef.current = null; }
    if (fieldTimerRef.current) { clearTimeout(fieldTimerRef.current); fieldTimerRef.current = null; }
    if (textDebounceRef.current) { clearTimeout(textDebounceRef.current); textDebounceRef.current = null; }
  }, []);

  const runClassify = useCallback(async (
    targetText: string,
    opts: {
      categoryOverride?: string | null;
      entitiesOverride?: Record<string, string>;
      userSelectedCategory?: boolean;
      fieldRefresh?: boolean;
      fromUserText?: boolean;
      silent?: boolean;
      clarified?: boolean;
    } = {},
  ): Promise<ClassificationResult | null> => {
    const clean = targetText.trim();
    if (clean.length < 2) {
      setResult(null);
      return null;
    }
    const seq = ++classifySeqRef.current;
    if (!opts.silent) setClassifying(true);
    try {
      const r = await api.post<ClassificationResult>('/api/classify', {
        text: clean,
        ...(opts.categoryOverride ? { categoryOverride: opts.categoryOverride } : {}),
        ...(opts.entitiesOverride ? { entitiesOverride: opts.entitiesOverride } : {}),
        ...((opts.userSelectedCategory || Boolean(userCatChoiceRef.current)) ? { userSelectedCategory: true } : {}),
        ...(opts.fieldRefresh ? { fieldRefresh: true } : {}),
      });
      if (seq !== classifySeqRef.current) return null;
      lastAnalyzedTextRef.current = clean;
      setResult(r);
      setFieldValues(Object.fromEntries(Object.entries(r.entities || {}).map(([k, v]) => [k, String(v ?? '')])));
      if (opts.clarified) setClarifiedUsed(true);
      else if (!opts.fieldRefresh && !opts.categoryOverride) setClarifiedUsed(false);
      if (!opts.fieldRefresh) setConfirmedRecord(null);
      return r;
    } catch (e) {
      if (!opts.silent) toast('Classification service is temporarily unreachable — check server.', 'error');
      return null;
    } finally {
      if (seq === classifySeqRef.current && !opts.silent) setClassifying(false);
    }
  }, [toast]);

  // Initial example classification from the real engine so initial screen shows real data
  useEffect(() => {
    runClassify(DEFAULT_PREVIEW_TRANSCRIPT, { silent: true }).then(() => setClassifying(false));
    return () => {
      listeningRef.current = false;
      clearTimers();
      clearSampleTimers();
      stopSpeaking();
      try { recRef.current?.abort(); } catch { /* ignore */ }
      if (captureRef.current) captureRef.current.stop().catch(() => undefined);
    };
  }, [runClassify, clearTimers, clearSampleTimers]);

  // Timer and waveform loop during recording / sample playback
  useEffect(() => {
    if (micState === 'idle') return;
    const started = Date.now();
    setSeconds(0);
    const timer = setInterval(() => {
      setSeconds(Math.floor((Date.now() - started) / 1000));
      if (captureRef.current && micState !== 'sample') {
        setLevels(captureRef.current.getLevels(48));
      } else {
        const t = (Date.now() - started) / 1000;
        setLevels(Array.from({ length: 48 }, (_, i) =>
          Math.max(0.08, Math.min(1, 0.25 + 0.35 * Math.abs(Math.sin(t * 3.4 + i * 0.45)) + 0.22 * Math.cos(t * 5.1 + i * 0.8))),
        ));
      }
    }, 90);
    return () => clearInterval(timer);
  }, [micState]);

  const finishCaptureToClip = async (labelPrefix = 'Recorded clip') => {
    if (!captureRef.current) return;
    const handle = captureRef.current;
    captureRef.current = null;
    try {
      const out = await handle.stop();
      if (out.blob && out.blob.size > 0) {
        const key = `clip-${Date.now()}`;
        const url = URL.createObjectURL(out.blob);
        setRecordedClip((prev) => {
          if (prev?.url) URL.revokeObjectURL(prev.url);
          return { url, durationSec: out.durationSec, label: labelPrefix };
        });
        setActiveAudioKey(key);
        await saveAudioClip(key, out.blob);
      }
    } catch {
      // Audio capture was optional — transcript path still works
    }
  };

  const stopLiveMic = useCallback((classifyAfter = true) => {
    listeningRef.current = false;
    shouldClassifyOnStopRef.current = classifyAfter;
    try { recRef.current?.stop(); } catch { /* ignore */ }
    setTimeout(() => { try { recRef.current?.stop(); } catch { /* ignore */ } }, 250);
    setInterim('');
  }, []);

  const startRecognitionInstance = useCallback((langTag: string) => {
    const rec = createSpeechRecognition(langTag, true);
    if (!rec) return null;
    let instFinal = '';
    let instInterim = '';
    recRef.current = rec;

    rec.onresult = (ev: unknown) => {
      const e = ev as { results: ArrayLike<{ isFinal: boolean; 0: { transcript: string } }> };
      instFinal = '';
      instInterim = '';
      for (let i = 0; i < e.results.length; i++) {
        const t = e.results[i][0].transcript;
        if (e.results[i].isFinal) instFinal += (instFinal ? ' ' : '') + t;
        else instInterim += (instInterim ? ' ' : '') + t;
      }
      const merged = `${sessionBaseRef.current} ${instFinal}`.trim();
      commitText(merged);
      setInterim(instInterim);
    };

    rec.onerror = (ev: unknown) => {
      const err = String((ev as { error?: string })?.error || '');
      if (err === 'not-allowed' || err === 'service-not-allowed') {
        listeningRef.current = false;
        stopIntentRef.current = true;
        shouldClassifyOnStopRef.current = false;
        setMicState(captureRef.current ? 'audio-only' : 'idle');
        setNotice(
          lang === 'ml'
            ? 'മൈക്രോഫോൺ അനുമതി ഇല്ല. ബ്രൗസറിലെ microphone permission അനുവദിക്കുക, അല്ലെങ്കിൽ താഴെയുള്ള sample voice note പ്ലേ ചെയ്യൂ.'
            : 'Microphone permission was blocked. Allow mic access in your browser bar, or click a sample voice note below (or type directly).',
        );
      } else if (err === 'network') {
        listeningRef.current = false;
        setMicState(captureRef.current ? 'audio-only' : 'idle');
        setNotice('Browser live speech-to-text needs a network connection and could not connect. Your microphone clip can still be recorded below — replay it and type, or try a sample voice note.');
      }
    };

    rec.onend = () => {
      if (listeningRef.current) {
        // Chrome ends continuous sessions on pauses; seamlessly resume.
        sessionBaseRef.current = textRef.current;
        setTimeout(() => {
          if (!listeningRef.current) return;
          const next = startRecognitionInstance(langTag);
          if (next) {
            try { next.start(); } catch { /* onend handler above handles */ }
          }
        }, 140);
      } else {
        if (captureRef.current && micStateRef.current !== 'audio-only') {
          finishCaptureToClip('Voice note').then(() => {
            setMicState('idle');
            if (shouldClassifyOnStopRef.current && textRef.current.trim().length >= 2) {
              runClassify(textRef.current, { fromUserText: true });
            }
          });
        } else if (micStateRef.current === 'listening') {
          setMicState('idle');
          if (shouldClassifyOnStopRef.current && textRef.current.trim().length >= 2) {
            runClassify(textRef.current, { fromUserText: true });
          }
        }
      }
    };

    return rec;
  }, [commitText, lang, runClassify]);

  const startLiveMic = async () => {
    if (micState !== 'idle') {
      // Stop sample if running, otherwise stop mic
      if (micState === 'sample') stopSample();
      else { await stopLiveMic(true); return; }
    }
    clearTimers();
    clearSampleTimers();
    stopSpeaking();
    setNotice(null);
    setFormError(null);
    setConfirmedRecord(null);
    setClarifiedUsed(false);
    userCatChoiceRef.current = null;

    // If sample preview or empty is loaded, fresh speech replaces it cleanly.
    const keepBase = isPreview || !textRef.current.trim() ? '' : `${textRef.current.trim()} `;
    sessionBaseRef.current = keepBase;
    commitText(keepBase);
    setIsPreview(false);
    setFieldValues({});

    // Start audio clip recording in parallel — non-fatal if unavailable
    try {
      const handle = await startMicCapture();
      captureRef.current = handle;
    } catch {
      captureRef.current = null;
    }

    if (speechReady) {
      listeningRef.current = true;
      shouldClassifyOnStopRef.current = autoClassify;
      setMicState('listening');
      const rec = startRecognitionInstance(speechLangTag);
      if (rec) {
        try {
          rec.start();
          return;
        } catch {
          // Fall through to audio-only mode
        }
      }
      listeningRef.current = false;
    }

    if (captureRef.current) {
      setMicState('audio-only');
      setNotice('Live captions are not supported in this browser (Chrome or Edge recommended). Your voice clip is recording — press Stop to replay it, then type or confirm the transcript below.');
    } else {
      setMicState('idle');
      setNotice('We could not access a microphone in this environment. No problem — click any "Sample voice note" below to watch the complete voice classification & confirmation flow, or type your complaint above.');
    }
  };

  // Stop button handles audio-only mode explicitly too
  const handleMainMicAction = async () => {
    if (micState === 'listening') {
      stopLiveMic(true);
      // Fallback stop for audio capture if speech onend takes longer than 1.4s
      setTimeout(async () => {
        if (micStateRef.current === 'listening') {
          await finishCaptureToClip('Voice note');
          setMicState('idle');
          if (textRef.current.trim().length >= 2) runClassify(textRef.current, { fromUserText: true });
        }
      }, 1400);
    } else if (micState === 'audio-only') {
      await finishCaptureToClip('Recorded voice clip');
      setMicState('idle');
    } else if (micState === 'sample') {
      stopSample();
    } else {
      startLiveMic();
    }
  };

  const stopSample = useCallback(() => {
    clearSampleTimers();
    stopSpeaking();
    setActiveSampleId(null);
    if (micStateRef.current === 'sample') setMicState('idle');
  }, [clearSampleTimers]);

  const playSample = (clip: SampleClip) => {
    listeningRef.current = false;
    try { recRef.current?.abort(); } catch { /* ignore */ }
    if (captureRef.current) {
      captureRef.current.stop().catch(() => undefined);
      captureRef.current = null;
    }
    stopSample();
    clearSampleTimers();
    stopSpeaking();

    setNotice(null);
    setFormError(null);
    setConfirmedRecord(null);
    setClarifiedUsed(false);
    userCatChoiceRef.current = null;
    setIsPreview(false);
    setInterim('');
    setActiveSampleId(clip.id);
    setMicState('sample');
    micStateRef.current = 'sample';
    setFieldValues({});
    commitText('');

    speakText(clip.transcript, clip.speechLang);

    const words = clip.transcript.split(/\s+/);
    const totalStreamMs = Math.min(6200, Math.max(2100, words.length * 230));
    const stepMs = Math.max(95, Math.round(totalStreamMs / Math.max(words.length, 1)));
    let idx = 0;
    sampleTimerRef.current = window.setInterval(() => {
      idx += 1;
      commitText(words.slice(0, idx).join(' '));
      if (idx >= words.length && sampleTimerRef.current) {
        clearInterval(sampleTimerRef.current);
        sampleTimerRef.current = null;
      }
    }, stepMs);

    sampleTimeoutRef.current = window.setTimeout(() => {
      sampleTimeoutRef.current = null;
      if (sampleTimerRef.current) { clearInterval(sampleTimerRef.current); sampleTimerRef.current = null; }
      commitText(clip.transcript);
      micStateRef.current = 'idle';
      setMicState('idle');
      setActiveSampleId(null);
      toast('Sample voice note complete — verification pipeline running.', 'info');
      runClassify(clip.transcript, { fromUserText: true });
    }, totalStreamMs + 500);
  };

  const handleTextChange = (val: string) => {
    userCatChoiceRef.current = null;
    commitText(val);
    userEditedTextRef.current = true;
    setIsPreview(false);
    setConfirmedRecord(null);
    setClarifiedUsed(false);
    userCatChoiceRef.current = null;
    if (textDebounceRef.current) clearTimeout(textDebounceRef.current);
    if (val.trim().length >= 6 && autoClassify) {
      textDebounceRef.current = window.setTimeout(() => {
        if (val.trim() && micStateRef.current === 'idle') {
          runClassify(val, { fromUserText: true });
        }
      }, 900);
    }
  };

  const handleClear = () => {
    listeningRef.current = false;
    try { recRef.current?.abort(); } catch { /* ignore */ }
    if (captureRef.current) {
      captureRef.current.stop().catch(() => undefined);
      captureRef.current = null;
    }
    stopSample();
    micStateRef.current = 'idle';
    stopSpeaking();
    clearTimers();
    clearSampleTimers();
    commitText('');
    setInterim('');
    setResult(null);
    setFieldValues({});
    setIsPreview(false);
    setConfirmedRecord(null);
    setClarifiedUsed(false);
    userCatChoiceRef.current = null;
    setNotice(null);
    setFormError(null);
    setActiveAudioKey('');
    if (recordedClip) {
      URL.revokeObjectURL(recordedClip.url);
      setRecordedClip(null);
    }
    textareaRef.current?.focus();
  };

  const handleChooseCategory = (categoryId: string, _source: 'ambiguity' | 'alternative' | 'manual') => {
    userCatChoiceRef.current = categoryId;
    if (!textRef.current.trim()) {
      // Manual category chosen on blank transcript — give user context to fill details
      toast('Speak or type what happened so the summary reflects the caller\'s problem.', 'info');
    }
    runClassify(textRef.current || meta.categories.find((c) => c.id === categoryId)?.shortReasonEn || 'Electricity complaint', {
      categoryOverride: categoryId,
      userSelectedCategory: true,
      clarified: true,
    }).then((r) => {
      if (r) toast(`Category set to ${r.category.nameEn} — read the summary and confirm.`, 'success');
    });
  };

  const handleFieldChange = (key: string, value: string) => {
    setConfirmedRecord(null);
    const next = { ...fieldValues, [key]: value };
    setFieldValues(next);
    if (fieldTimerRef.current) clearTimeout(fieldTimerRef.current);
    const catId = result?.categoryId;
    if (!textRef.current.trim()) return;
    fieldTimerRef.current = window.setTimeout(() => {
      runClassify(textRef.current, {
        categoryOverride: catId || undefined,
        userSelectedCategory: Boolean(userCatChoiceRef.current),
        entitiesOverride: next,
        fieldRefresh: true,
        silent: true,
      });
    }, key === 'consumerNumber' || key === 'phone' ? 220 : 110);
  };

  const handleVoiceCorrection = async (phrase: string): Promise<string> => {
    // Caller spoke a correction after hearing readback.
    const r = await api.post<ClassificationResult>('/api/classify', { text: phrase });
    const curId = result?.categoryId;
    const newId = r.categoryId;
    if (newId && newId !== curId && r.validation) {
      const fullText = `${textRef.current}. Correction: ${phrase}`;
      userCatChoiceRef.current = newId;
      commitText(fullText);
      setIsPreview(false);
      await runClassify(fullText, { categoryOverride: newId, clarified: true });
      return lang === 'ml'
        ? `മാറ്റം കേട്ടു — ${meta.categories.find((c) => c.id === newId)?.nameMl} ആയി മാറ്റി. വീണ്ടും സ്ഥിരീകരിക്കൂ.`
        : `Updated to ${meta.categories.find((c) => c.id === newId)?.shortEn} from your correction. Nothing saved yet — please confirm again.`;
    }
    // Not a clear category correction -> append to transcript for editing
    const merged = `${textRef.current} ${phrase}`.trim();
    commitText(merged);
    setIsPreview(false);
    await runClassify(merged, { categoryOverride: curId || undefined, fieldRefresh: true, clarified: true });
    return lang === 'ml'
      ? `Heard "${phrase}" — details updated. Please review and confirm.`
      : `Heard "${phrase}" — details updated, nothing saved yet. Review above and confirm when ready.`;
  };

  const doCreateIntake = async (
    confirmation: { method: 'tap' | 'voice'; phrase?: string },
    allowDuplicate = false,
  ): Promise<boolean> => {
    setFormError(null);
    try {
      const res = await api.post<{ complaint: IntakeRecord }>('/api/complaints', {
        transcript: textRef.current,
        categoryId: result?.categoryId,
        userSelectedCategory: Boolean(userCatChoiceRef.current),
        entities: fieldValues,
        audioId: activeAudioKey,
        clarified: clarifiedUsed,
        confirmation: {
          method: confirmation.method,
          phrase: confirmation.phrase || '',
          acknowledgedSummary: true,
        },
        allowDuplicate,
      });
      setConfirmedRecord(res.complaint);
      setIsPreview(false);
      onStatsRefresh();
      toast(`${res.complaint.intakeId} saved in the verified intake ledger.`, 'success');
      return true;
    } catch (e) {
      if (e instanceof ApiError) {
        if (e.status === 409 && e.code === 'DUPLICATE_CANDIDATE') {
          const d = e.details as { existing?: IntakeRecord } | undefined;
          if (d?.existing) {
            setDuplicateExisting(d.existing);
            return false;
          }
        }
        if (e.status === 422 && (e.details as { blockers?: string[] } | undefined)?.blockers) {
          setFormError((e.details as { blockers: string[] }).blockers.join(' · '));
        } else {
          setFormError(e.message);
        }
        toast(e.message, 'warn');
      } else {
        setFormError('Could not reach the intake server. Nothing was filed.');
        toast('Could not reach intake server.', 'error');
      }
      return false;
    }
  };

  const handleUploadAudio = async (file: File) => {
    try {
      const url = URL.createObjectURL(file);
      let durationSec = 0;
      try {
        const audio = new Audio(url);
        durationSec = await new Promise<number>((resolve) => {
          audio.onloadedmetadata = () => resolve(Math.round(audio.duration || 0));
          audio.onerror = () => resolve(0);
          setTimeout(() => resolve(0), 2500);
        });
      } catch { /* ignore */ }

      const key = `upload-${Date.now()}`;
      await saveAudioClip(key, file);
      setRecordedClip((prev) => {
        if (prev?.url) URL.revokeObjectURL(prev.url);
        return { url, durationSec, label: file.name };
      });
      setActiveAudioKey(key);
      toast('Voice clip saved on this device for playback. Type or confirm its transcript above.', 'info');

      if (cloudWhisperConfigured) {
        toast('Transcribing via Whisper server…', 'info');
        const b64 = await new Promise<string>((resolve, reject) => {
          const reader = new FileReader();
          reader.onload = () => resolve(String(reader.result).split(',')[1] || '');
          reader.onerror = reject;
          reader.readAsDataURL(file);
        });
        try {
          const r = await api.post<{ ok: boolean; text: string }>('/api/transcribe', {
            audioBase64: b64,
            mimeType: file.type || 'audio/webm',
            language: 'ml',
          });
          if (r.text) {
            commitText(r.text);
            setIsPreview(false);
            await runClassify(r.text, { fromUserText: true });
            toast('Whisper transcribed your audio — verify below.', 'success');
          }
        } catch (err) {
          toast((err as Error).message || 'Whisper transcription failed — type from the replay bar.', 'warn');
        }
      } else {
        textareaRef.current?.focus();
      }
    } catch {
      toast('Could not load that audio file.', 'error');
    }
  };

  const newFreshIntake = () => {
    userCatChoiceRef.current = null;
    handleClear();
    setIsPreview(false);
  };

  const isLiveMic = micState === 'listening' || micState === 'audio-only';
  const boothTitle = both('liveVoice', lang);
  const heroCopy = { p: tr('heroTitle', lang), s: lang === 'en' ? UI_SUB_EN : UI_SUB_ML };

  return (
    <div className="shell voice-desk-page">
      <div className="page-intro">
        <div className="intro-text">
          <div className="eyebrow-row">
            <span className="eyebrow-pill"><ShieldCheck size={13} /> Zero-error verification workflow</span>
            <span className="eyebrow-muted">Not an official KSEB portal — prepares verified intake for KSEB's official channels</span>
          </div>
          <h1>{heroCopy.p}</h1>
          <p className="intro-sub">{heroCopy.s}</p>
        </div>
        <div className="intro-stats-mini">
          <div className="mini-stat-tile">
            <b>10</b>
            <span>KSEB categories</span>
          </div>
          <div className="mini-stat-tile">
            <b>3</b>
            <span>Languages</span>
          </div>
          <div className="mini-stat-tile highlight">
            <b>0</b>
            <span>Unverified filings</span>
          </div>
        </div>
      </div>

      <div className="voice-desk-grid">
        <div className="left-col">
          <section className={`voice-booth ${micState !== 'idle' ? 'is-active' : ''} ${micState === 'sample' ? 'sample-active' : ''}`}>
            <div className="booth-top-row">
              <div className="booth-title-wrap">
                <span className="step-chip dark">STEP 1</span>
                <h2>{boothTitle.primary} <span className="booth-title-ml">{lang === 'en' ? boothTitle.secondary : ''}</span></h2>
              </div>
              <span className={`speech-cap-pill ${speechReady ? 'ready' : 'partial'}`}>
                <span className="cap-dot" />
                {speechReady ? 'Live captions ready' : 'Audio clip + type mode'}
              </span>
            </div>

            <div className="speech-lang-row">
              <span className="speech-lang-label">Speaking language:</span>
              {[
                { id: 'malayalam', label: 'മലയാളം' },
                { id: 'english', label: 'English' },
                { id: 'manglish', label: 'Manglish (Latin)' },
              ].map((opt) => (
                <button
                  key={opt.id}
                  className={`speech-lang-chip ${speechMode === opt.id ? 'active' : ''}`}
                  onClick={() => setSpeechMode(opt.id as typeof speechMode)}
                  disabled={isLiveMic}
                  title={opt.id === 'manglish' ? 'Speak Malayalam; recognition writes it in Latin letters (Manglish)' : 'Browser speech recognition language'}
                >
                  {opt.label}
                </button>
              ))}
              {speechMode === 'manglish' && <span className="ml-tiny-hint">Malayalam spoken, Latin script typed</span>}
            </div>

            <div className="booth-stage">
              <div className="mic-stage">
                <button
                  className={`mic-orb ${micState}`}
                  onClick={handleMainMicAction}
                  aria-label={micState === 'idle' ? 'Start microphone' : 'Stop microphone'}
                  data-testid="main-mic-btn"
                >
                  {micState !== 'idle' && <span className="mic-pulse-ring ring-1" />}
                  {micState !== 'idle' && <span className="mic-pulse-ring ring-2" />}
                  <span className="mic-orb-inner">
                    {isLiveMic || micState === 'sample' ? <Square size={32} fill="currentColor" /> : <Mic size={40} />}
                  </span>
                </button>
                <div className="mic-under-orb">
                  {micState !== 'idle' && <span className="rec-timer"><i /> {formatTime(seconds)}</span>}
                  <span className="mic-status-label">
                    {micState === 'listening' ? 'Listening… tap to stop' : micState === 'audio-only' ? 'Recording clip…' : micState === 'sample' ? 'Playing caller note…' : 'Tap mic to speak'}
                  </span>
                </div>
              </div>

              <div className="booth-live-box">
                <div className="booth-wave-head">
                  <span className="wave-caption">
                    {micState === 'sample' ? 'Simulated caller voice note' : isLiveMic ? 'Live microphone audio' : 'Ready when you are'}
                  </span>
                  <span className="wave-badge">{isLiveMic ? 'MIC ACTIVE' : micState === 'sample' ? 'DEMO CLIP' : 'STANDBY'}</span>
                </div>
                <WaveformBars levels={levels} active={micState !== 'idle'} height={56} color={micState === 'sample' ? '#67d4cc' : '#f7b032'} />
                <div className={`booth-live-text ${!text && !interim ? 'placeholder' : ''}`}>
                  {micState === 'idle' && !text ? (
                    <>
                      <b>“നമസ്കാരം, ഞങ്ങളുടെ വീട്ടിൽ current ഇല്ല…”</b>
                      <span>Tell us: what happened, which place, how long — and 13-digit consumer number if handy.</span>
                    </>
                  ) : (
                    <>
                      {text ? <span className="final-chunk">{text}</span> : null}
                      {interim && <span className="interim-chunk"> {interim}</span>}
                    </>
                  )}
                </div>
              </div>
            </div>

            <div className="booth-action-row">
              <button className="btn-booth-main" onClick={handleMainMicAction}>
                {isLiveMic ? <Square size={15} fill="currentColor" /> : micState === 'sample' ? <Square size={15} fill="currentColor" /> : <Mic size={16} />}
                {isLiveMic ? (micState === 'listening' ? 'Stop & classify' : 'Stop recording') : micState === 'sample' ? 'Stop sample' : 'Start speaking'}
              </button>
              <button className="btn-booth-secondary" onClick={() => fileInputRef.current?.click()}>
                <Upload size={14} /> Upload audio
              </button>
              <input
                ref={fileInputRef}
                type="file"
                accept="audio/*"
                style={{ display: 'none' }}
                onChange={(e) => {
                  const f = e.target.files?.[0];
                  if (f) handleUploadAudio(f);
                  e.target.value = '';
                }}
              />
              <button
                className="btn-booth-ghost"
                onClick={() => textareaRef.current?.focus()}
              >
                <Keyboard size={15} /> Type instead
              </button>
            </div>
          </section>

          <section className="transcript-card">
            <div className="transcript-head">
              <div>
                <h3>{tr('whatWeHeard', lang)}</h3>
                <p className="card-sub-caption">Speech recognition can mishear words — fix here before confirming.</p>
              </div>
              <div className="transcript-head-actions">
                <label className="switch-label" title="Automatically classify when you stop speaking">
                  <input
                    type="checkbox"
                    checked={autoClassify}
                    onChange={(e) => setAutoClassify(e.target.checked)}
                  />
                  <span className="switch-track" />
                  <span>Auto</span>
                </label>
                <button className="text-btn muted" onClick={handleClear}><Trash2 size={13} /> Clear</button>
                <button
                  className="btn-classify"
                  onClick={() => {
                    if (isLiveMic) stopLiveMic(true);
                    else runClassify(textRef.current, { fromUserText: true });
                  }}
                  disabled={text.trim().length < 2 || classifying}
                  data-testid="classify-btn"
                >
                  <Sparkles size={14} /> {classifying ? 'Analysing…' : 'Classify'}
                </button>
              </div>
            </div>

            {notice && (
              <div className="soft-notice-banner" data-testid="speech-notice">
                <Info size={16} />
                <p>{notice}</p>
                <button className="notice-sample-btn" onClick={() => playSample(SAMPLE_CLIPS[0])}>
                  <Play size={12} /> Try sample
                </button>
                <button className="icon-x-btn" onClick={() => setNotice(null)} aria-label="Dismiss"><X size={14} /></button>
              </div>
            )}

            <textarea
              ref={textareaRef}
              className={`transcript-area ${micState === 'sample' ? 'streaming' : ''}`}
              value={text}
              readOnly={micState === 'listening'}
              onChange={(e) => handleTextChange(e.target.value)}
              onKeyDown={(e) => {
                if ((e.ctrlKey || e.metaKey) && e.key === 'Enter') {
                  e.preventDefault();
                  runClassify(textRef.current, { fromUserText: true });
                }
              }}
              placeholder={tr('typePlaceholder', lang)}
              rows={3}
              data-testid="transcript-input"
            />

            <div className="transcript-footer">
              <div className="transcript-tags">
                {result && result.transcript === text.trim() && (
                  <span className="detected-lang-tag">{result.language.labelEn} detected</span>
                )}
                {recordedClip && (
                  <div className="recorded-clip-pill">
                    <Headphones size={13} />
                    <span className="clip-label">{recordedClip.label} ({recordedClip.durationSec}s)</span>
                    <audio controls src={recordedClip.url} />
                    <button
                      className="icon-x-btn"
                      onClick={() => {
                        URL.revokeObjectURL(recordedClip.url);
                        setRecordedClip(null);
                        setActiveAudioKey('');
                      }}
                      aria-label="Remove recorded clip"
                    >
                      <X size={12} />
                    </button>
                  </div>
                )}
              </div>
              <span className="char-count">{text.length} chars · Ctrl+↵ to classify</span>
            </div>
          </section>

          <section className="samples-section">
            <div className="samples-head">
              <div className="samples-head-left">
                <Volume2 size={17} className="samples-head-icon" />
                <h3>Try a sample caller voice note</h3>
                <span className="sim-tag">SIMULATED DEMO</span>
              </div>
              <span className="samples-sub">Device voice speaks · text streams · auto-classifies</span>
            </div>
            <div className="sample-grid">
              {SAMPLE_CLIPS.map((clip) => {
                const isThisPlaying = micState === 'sample' && activeSampleId === clip.id;
                return (
                  <button
                    key={clip.id}
                    className={`sample-card ${isThisPlaying ? 'playing' : ''}`}
                    style={{ '--sample-accent': clip.accent } as React.CSSProperties}
                    onClick={() => isThisPlaying ? stopSample() : playSample(clip)}
                    data-testid={`sample-${clip.id}`}
                  >
                    <div className="sample-card-top">
                      <span className="sample-tag" style={{ color: clip.tagColor, background: `${clip.tagColor}14` }}>{clip.langTag}</span>
                      <span className="sample-dur">{isThisPlaying ? formatTime(seconds) : clip.durationLabel}</span>
                    </div>
                    <div className="sample-title">{clip.titleEn}</div>
                    <div className="sample-ml">{clip.titleMl}</div>
                    <div className="sample-foot">
                      {isThisPlaying ? (
                        <span className="playing-now"><Radio size={12} /> Playing… tap to stop</span>
                      ) : (
                        <span className="play-hint"><Play size={12} fill="currentColor" /> Play & classify</span>
                      )}
                    </div>
                  </button>
                );
              })}
            </div>
            <p className="samples-disclaimer">
              Demo notes play with your device's text-to-speech and stream their known transcript — no real caller audio is recorded during a demo.
            </p>
          </section>
        </div>

        <div className="right-col">
          <div className="right-sticky">
            {isPreview && !confirmedRecord && (
              <div className="preview-banner">
                <Info size={15} />
                <p>{tr('samplePreviewBanner', lang)}</p>
                <button onClick={handleClear}>Clear</button>
              </div>
            )}
            {formError && (
              <div className="form-error-banner">
                <AlertTriangle size={15} />
                <span>{formError}</span>
                <button onClick={() => setFormError(null)}><X size={14} /></button>
              </div>
            )}

            {confirmedRecord ? (
              <div className="result-card">
                <ReceiptView
                  record={confirmedRecord}
                  lang={lang}
                  meta={meta}
                  onPatchRecord={async (id, patch) => {
                    const updated = await onPatchRecord(id, patch);
                    setConfirmedRecord(updated);
                  }}
                  onNewIntake={newFreshIntake}
                  onViewInControlRoom={onViewInControlRoom}
                  toast={toast}
                />
              </div>
            ) : (
              <IntakeReviewCard
                lang={lang}
                meta={meta}
                result={result}
                fieldValues={fieldValues}
                onFieldChange={handleFieldChange}
                onChooseCategory={handleChooseCategory}
                classifying={classifying || micState === 'sample'}
                speechLang={speechLangTag}
                onCreateIntake={(conf) => doCreateIntake(conf)}
                onVoiceCorrection={handleVoiceCorrection}
                toast={toast}
              />
            )}
          </div>
        </div>
      </div>

      {duplicateExisting && (
        <div className="modal-backdrop" onClick={() => setDuplicateExisting(null)}>
          <div className="modal-card small-modal" onClick={(e) => e.stopPropagation()} role="dialog" aria-modal="true">
            <div className="dup-modal-head">
              <AlertTriangle size={26} />
              <div>
                <h3>Possible duplicate complaint</h3>
                <span className="muted-small">Duplicate filing creates extra crew visits — please check first.</span>
              </div>
            </div>
            <div className="dup-record-box">
              <div><b>{duplicateExisting.intakeId}</b><span className={`src-pill ${duplicateExisting.source === 'sample' ? 'sample' : 'live'}`}>{duplicateExisting.source}</span></div>
              <p>{meta.categories.find((c) => c.id === duplicateExisting.categoryId)?.nameEn} · {duplicateExisting.landmark || duplicateExisting.district || 'location on record'}</p>
              <small>Created {Math.max(1, Math.round((Date.now() - new Date(duplicateExisting.createdAt).getTime()) / 60000))} min ago · Status: {duplicateExisting.status.replace(/_/g, ' ')}</small>
            </div>
            <div className="modal-btn-row">
              <button className="btn-outline" onClick={() => { const id = duplicateExisting.id; setDuplicateExisting(null); onViewInControlRoom(id); }}>
                Open existing intake
              </button>
              <button
                className="btn-primary"
                onClick={async () => {
                  // Keep confirmation details fresh via explicit button confirmation for intentional duplicate
                  const ok = await doCreateIntake({ method: 'tap' }, true);
                  if (ok) setDuplicateExisting(null);
                }}
              >
                Confirm this is a separate incident — create anyway
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}

const UI_SUB_EN = 'Malayalam · Manglish · English — safety override, 13-digit ID checks and caller confirmation.';
const UI_SUB_ML = 'മലയാളം · മംഗ്ലീഷ് · ഇംഗ്ലീഷ് — അപകട സുരക്ഷാ പരിശോധനയും സ്ഥിരീകരണവുമായി.';
