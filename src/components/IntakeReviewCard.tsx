import React, { useEffect, useRef, useState } from 'react';
import {
  ShieldAlert, Siren, Phone, MapPin, Mic, Check, AlertTriangle, Info, Clock, Volume2,
  ChevronDown, Sparkles, Flame, Lock, ExternalLink, CheckCircle2, X, Building2, Hash, HelpCircle,
} from 'lucide-react';
import type { ClassificationResult, CategoryMeta, DistrictItem, Lang, MetaData } from '../types';
import { PRIORITY_META } from '../i18n';
import { CategoryIcon } from './CategoryIcon';
import { createSpeechRecognition, isSpeechRecognitionSupported, speakText, stopSpeaking, type SpeechRecognitionLike } from '../lib/speech';
import { api } from '../lib/api';

export function IntakeReviewCard({
  lang,
  meta,
  result,
  fieldValues,
  onFieldChange,
  onChooseCategory,
  classifying,
  speechLang,
  onCreateIntake,
  onVoiceCorrection,
  toast,
}: {
  lang: Lang;
  meta: MetaData;
  result: ClassificationResult | null;
  fieldValues: Record<string, string>;
  onFieldChange: (key: string, value: string) => void;
  onChooseCategory: (categoryId: string, source: 'ambiguity' | 'alternative' | 'manual') => void;
  classifying: boolean;
  speechLang: string;
  onCreateIntake: (confirmation: { method: 'tap' | 'voice'; phrase?: string }) => Promise<boolean>;
  onVoiceCorrection: (phrase: string) => Promise<string>;
  toast: (msg: string, type?: string) => void;
}) {
  const [sumLang, setSumLang] = useState<'ml' | 'en'>('ml');
  const [showWhy, setShowWhy] = useState(false);
  const [confirming, setConfirming] = useState(false);
  const [confirmListening, setConfirmListening] = useState(false);
  const [confirmHeard, setConfirmHeard] = useState('');
  const [confirmHint, setConfirmHint] = useState('');
  const [answeringVoice, setAnsweringVoice] = useState(false);
  const [digitMicField, setDigitMicField] = useState<string | null>(null);
  const confirmRecRef = useRef<SpeechRecognitionLike | null>(null);
  const answerRecRef = useRef<SpeechRecognitionLike | null>(null);

  useEffect(() => {
    if (result) {
      setSumLang(['ml', 'mixed', 'manglish'].includes(result.language.code) ? 'ml' : 'en');
      setConfirmHint('');
      setShowWhy(false);
    }
  }, [result?.transcript, result?.categoryId]); // set initial readback language naturally (Malayalam default highlight)

  useEffect(() => {
    return () => {
      try { confirmRecRef.current?.abort(); } catch { /* ignore */ }
      try { answerRecRef.current?.abort(); } catch { /* ignore */ }
    };
  }, []);

  if (!result) {
    return (
      <div className="result-card empty-result">
        <div className="empty-orb"><HelpCircle size={28} /></div>
        <h3>{lang === 'en' ? 'Waiting for complaint details' : 'വിശദവിവരങ്ങൾക്കായി കാത്തിരിക്കുന്നു'}</h3>
        <p>{lang === 'en' ? 'Speak or type a few words about the electricity problem. Nothing is saved automatically.' : 'മൈക്രോഫോണിലൂടെ അല്ലെങ്കിൽ ടൈപ്പ് ചെയ്ത് പ്രശ്നം പറയൂ.'}</p>
      </div>
    );
  }

  const cat = meta.categories.find((c) => c.id === result.categoryId) || result.category;
  const pr = PRIORITY_META[result.priority] || PRIORITY_META.P3;
  const isEmergency = cat.id === 'safety' || result.safety.isEmergency;
  const consVal = fieldValues.consumerNumber ?? '';
  const phoneVal = fieldValues.phone ?? '';
  const distVal = fieldValues.district || '';

  const handleConfirmTap = async () => {
    if (!result.validation.canConfirm || confirming) return;
    setConfirming(true);
    try {
      await onCreateIntake({ method: 'tap' });
    } finally {
      setConfirming(false);
    }
  };

  const stopConfirmListen = () => {
    try { confirmRecRef.current?.stop(); } catch { /* ignore */ }
    confirmRecRef.current = null;
    setConfirmListening(false);
  };

  const startVoiceConfirm = () => {
    if (confirmListening) {
      stopConfirmListen();
      return;
    }
    if (!result.validation.canConfirm) {
      setConfirmHint(lang === 'en' ? 'Resolve the highlighted items first.' : 'മുകളിലെ പ്രശ്നങ്ങൾ ആദ്യം പരിഹരിക്കുക.');
      return;
    }
    if (!isSpeechRecognitionSupported()) {
      toast('Browser speech recognition is not available here (try Chrome or Edge). You can still confirm with the button.', 'info');
      return;
    }
    stopSpeaking();
    setConfirmHint('');
    setConfirmHeard('');
    const rec = createSpeechRecognition(lang === 'ml' ? 'ml-IN' : 'ml-IN', false) || createSpeechRecognition('en-IN', false);
    if (!rec) return;
    rec.lang = 'ml-IN';
    confirmRecRef.current = rec;
    let finalText = '';
    let finishedAction = false;
    setConfirmListening(true);

    const timeout = setTimeout(() => {
      if (!finishedAction) {
        stopConfirmListen();
        setConfirmHint(lang === 'en' ? 'Did not hear confirmation — nothing saved. Tap or say "ശരി".' : 'സ്ഥിരീകരണം കേട്ടില്ല — ഒന്നും സേവ് ചെയ്തില്ല.');
      }
    }, 15000);

    rec.onresult = (e: unknown) => {
      const ev = e as { results: ArrayLike<{ isFinal: boolean; 0: { transcript: string } }> };
      let interim = '';
      for (let i = 0; i < ev.results.length; i++) {
        const txt = ev.results[i][0].transcript;
        if (ev.results[i].isFinal) finalText += (finalText ? ' ' : '') + txt;
        else interim += txt;
      }
      setConfirmHeard((finalText + ' ' + interim).trim());
    };

    rec.onerror = (ev: unknown) => {
      const err = String((ev as { error?: string })?.error || '');
      clearTimeout(timeout);
      setConfirmListening(false);
      if (err !== 'aborted') {
        setConfirmHint('Microphone issue (' + (err || 'unavailable') + '). Tap "Confirm & create intake" instead.');
      }
    };

    rec.onend = async () => {
      clearTimeout(timeout);
      setConfirmListening(false);
      confirmRecRef.current = null;
      const spoken = finalText.trim();
      if (finishedAction || !spoken) {
        if (!spoken && !finishedAction) setConfirmHint(lang === 'en' ? 'Nothing clear heard. Tap Confirm or say "ശരി".' : 'വാചകം കേട്ടില്ല. Confirm അമർത്തുക.');
        return;
      }
      finishedAction = true;
      const norm = spoken.toLowerCase();
      const negation = /(?:\bno\b|\bwrong\b|\bchange\b|\bcancel\b|\bnot\b|അല്ല|തെറ്റ്|തെറ്റാണ്|മാറ്റണം|മാറ്റണം|വേണ്ട)/i.test(norm);
      const affirmative = /(?:ശരി|അതെ|ആതെ|ഒക്കെ|ശരിയാണ്|yes|correct|confirm|submit|okay|looks right|thats right|sheri|athe)/i.test(norm);

      if (negation || !affirmative) {
        // Caller is correcting something — never submit!
        if (spoken.length >= 4 && (negation || spoken.length > 12)) {
          setConfirmHint(lang === 'en' ? `Heard "${spoken}" — applying correction…` : `"${spoken}" — മാറ്റം പരിശോധിക്കുന്നു…`);
          try {
            const msg = await onVoiceCorrection(spoken);
            setConfirmHint(msg);
            toast(msg, 'info');
          } catch {
            setConfirmHint(lang === 'en' ? 'Cancelled. Edit transcript or choose category above.' : 'റദ്ദാക്കി. കാര്യങ്ങൾ മാറ്റിയിട്ട് വീണ്ടും ശ്രമിക്കൂ.');
          }
        } else {
          setConfirmHint(lang === 'en' ? 'Cancelled. Nothing was saved.' : 'റദ്ദാക്കി. ഒന്നും സേവ് ചെയ്തില്ല.');
        }
        return;
      }

      setConfirming(true);
      try {
        await onCreateIntake({ method: 'voice', phrase: spoken });
      } finally {
        setConfirming(false);
      }
    };

    try {
      rec.start();
      // Speak a brief prompt only after recognition started is avoided to prevent mic feedback loop.
    } catch {
      setConfirmListening(false);
    }
  };

  const startAnswerByVoice = () => {
    if (answeringVoice) {
      try { answerRecRef.current?.stop(); } catch { /* ignore */ }
      return;
    }
    if (!isSpeechRecognitionSupported()) {
      toast('Voice input for answers needs Chrome/Edge — tap the option card instead.', 'info');
      return;
    }
    stopSpeaking();
    const rec = createSpeechRecognition('ml-IN', false);
    if (!rec) return;
    answerRecRef.current = rec;
    setAnsweringVoice(true);
    let spoken = '';
    rec.onresult = (e: unknown) => {
      const ev = e as { results: ArrayLike<{ isFinal: boolean; 0: { transcript: string } }> };
      let all = '';
      for (let i = 0; i < ev.results.length; i++) all += ev.results[i][0].transcript + ' ';
      spoken = all.trim();
    };
    rec.onerror = () => { setAnsweringVoice(false); };
    rec.onend = async () => {
      setAnsweringVoice(false);
      answerRecRef.current = null;
      if (!spoken) {
        toast('Did not hear a clear answer — please tap one of the two options.', 'info');
        return;
      }
      try {
        const r = await api.post<ClassificationResult>('/api/classify', { text: spoken });
        const target = result.ambiguity.options.includes(r.categoryId)
          ? r.categoryId
          : result.ambiguity.options.includes(r.modelCategoryId) ? r.modelCategoryId : null;
        if (target) {
          onChooseCategory(target, 'ambiguity');
          toast(`Heard "${spoken}" → ${meta.categories.find((c) => c.id === target)?.shortEn}`, 'success');
        } else {
          onVoiceCorrection(spoken).then((m) => toast(m, 'info'));
        }
      } catch {
        toast(`Heard "${spoken}" — please tap the matching card.`, 'info');
      }
    };
    try { rec.start(); } catch { setAnsweringVoice(false); }
  };

  const startDigitMic = (field: 'consumerNumber' | 'phone') => {
    if (digitMicField) return;
    if (!isSpeechRecognitionSupported()) {
      toast('Live dictation needs Chrome/Edge — type the digits here.', 'info');
      return;
    }
    stopSpeaking();
    const rec = createSpeechRecognition('en-IN', false);
    if (!rec) return;
    setDigitMicField(field);
    let said = '';
    rec.onresult = (e: unknown) => {
      const ev = e as { results: ArrayLike<{ isFinal: boolean; 0: { transcript: string } }> };
      let all = '';
      for (let i = 0; i < ev.results.length; i++) all += ev.results[i][0].transcript + ' ';
      said = all.trim();
    };
    rec.onerror = (e: unknown) => {
      setDigitMicField(null);
      const err = (e as { error?: string })?.error;
      if (err !== 'aborted') toast('Microphone was not available — type the digits.', 'info');
    };
    rec.onend = async () => {
      setDigitMicField(null);
      if (!said) return;
      try {
        const res = await api.post<{ runs: { digits: string }[] }>('/api/digits', { text: said });
        const runs = res.runs || [];
        const exact = field === 'consumerNumber'
          ? runs.find((r) => r.digits.length === 13) || runs.filter((r) => r.digits.length < 13).pop()
          : runs.find((r) => r.digits.length === 10) || runs[0];
        if (exact) {
          onFieldChange(field, exact.digits);
          toast(`Captured ${exact.digits} (${exact.digits.length} digits).`, exact.digits.length === 13 || field === 'phone' ? 'success' : 'warn');
        } else {
          toast(`Heard "${said}" — type the digits directly if clearer.`, 'warn');
        }
      } catch {
        toast(`Heard "${said}"`, 'info');
      }
    };
    try { rec.start(); } catch { setDigitMicField(null); }
  };

  const altItems = result.scores.filter((s) => s.id !== result.categoryId).slice(0, 2);

  const gateShortLabels: Record<string, { en: string; ml: string }> = {
    intent: { en: 'Category', ml: 'വിഭാഗം' },
    safety: { en: 'Safety', ml: 'സുരക്ഷ' },
    id: { en: 'Consumer ID', ml: 'നമ്പർ' },
    location: { en: 'Location', ml: 'സ്ഥലം' },
    consent: { en: 'Caller OK', ml: 'സ്ഥിരീകരണം' },
  };

  const subIssueOptions = [
    { id: 'new', en: 'New connection', ml: 'പുതിയ കണക്ഷൻ' },
    { id: 'load', en: 'Load increase', ml: 'ലോഡ് വർധനവ്' },
    { id: 'tariff', en: 'Tariff change', ml: 'ടാരിഫ് മാറ്റം' },
    { id: 'ownership', en: 'Name / ownership transfer', ml: 'പേര് മാറ്റം' },
    { id: 'temporary', en: 'Temporary connection', ml: 'താത്കാലിക കണക്ഷൻ' },
    { id: 'shift', en: 'Line / meter shifting', ml: 'സ്ഥാനം മാറ്റൽ' },
  ];

  const missingLocation = !result.validation.hasLocation && cat.requiresLocation;

  return (
    <div className={`result-card ${isEmergency ? 'is-emergency-card' : ''}`} data-testid="result-card">
      <div className="result-card-topbar">
        <div className="result-title-group">
          <span className="step-chip">STEP 2</span>
          <h2>{lang === 'en' ? 'Verified intake review' : 'പരിശോധിത പരിശോധന കാർഡ്'}</h2>
        </div>
        <div className="result-meta-pills">
          <span className="lang-detect-pill" title="Detected language of speech/text">{result.language.labelEn}</span>
          {result.latencyMs !== undefined && <span className="latency-tag">{result.latencyMs} ms</span>}
        </div>
      </div>

      {isEmergency && (
        <div className="emergency-callout">
          <div className="emergency-callout-title">
            <Siren size={22} />
            <div>
              <strong>ELECTRICAL EMERGENCY · വൈദ്യുതി അപകടം</strong>
              <span>Do not touch fallen wires or poles. Stay at least 8 metres (30 ft) away.</span>
            </div>
          </div>
          <p className="emergency-ml">വയറോ പോസ്റ്റോ തൊടരുത്. കുറഞ്ഞത് 8 മീറ്റർ അകലെ മാറ്റുക. ജീവനോ മരണോ അപകടമോ തീയോയുള്ള പ്രശ്നമോ ഉണ്ടെങ്കിൽ ഉടൻ വിളിക്കൂ.</p>
          <div className="emergency-btns">
            <a href="tel:9496010101" className="btn-emergency-solid"><Phone size={15} /> Call 9496010101</a>
            <a href="tel:112" className="btn-emergency-outline"><Phone size={15} /> 112 · Fire / Injury</a>
          </div>
        </div>
      )}

      <div className="category-hero" style={{ borderLeftColor: cat.color }}>
        <div className="cat-icon-box" style={{ background: cat.softColor, color: cat.color }}>
          <CategoryIcon id={cat.id} icon={cat.icon} size={25} strokeWidth={2.1} />
        </div>
        <div className="cat-title-box">
          <div className="cat-code-row">
            <span className="cat-code">{cat.code}</span>
            <span className={`prio-pill ${pr.cls}`}>{pr.en}</span>
            {(result.wasOverridden || result.isManualSelection) && (
              <span className="user-chosen-pill">{result.wasOverridden ? 'Your choice' : 'Selected'}</span>
            )}
          </div>
          <h3 className="cat-name-en">{cat.nameEn}</h3>
          <p className="cat-name-ml">{cat.nameMl} · <span>{cat.subMl}</span></p>
        </div>
        <div className="conf-ring-wrap" title="Classification confidence — never used to skip caller confirmation">
          <svg width="64" height="64" viewBox="0 0 64 64">
            <circle cx="32" cy="32" r="26" fill="none" stroke="#ecebe4" strokeWidth="6" />
            <circle
              cx="32" cy="32" r="26" fill="none"
              stroke={result.confidence >= 85 ? '#168558' : result.confidence >= 65 ? '#d98b0b' : '#d93d2b'}
              strokeWidth="6" strokeLinecap="round"
              strokeDasharray={`${(result.confidence / 100) * 163.36} 163.36`}
              transform="rotate(-90 32 32)"
            />
            <text x="32" y="36" textAnchor="middle" fontSize="15" fontWeight="800" fill="#102c30">{result.confidence}%</text>
          </svg>
          <span className="conf-caption">{result.confidenceBand === 'high' ? 'High' : result.confidenceBand === 'medium' ? 'Check' : 'Low'} conf.</span>
        </div>
      </div>

      {result.ambiguity.needed && (
        <div className="ambiguity-box" data-testid="ambiguity-box">
          <div className="ambiguity-head">
            <span className="zero-guess-badge"><AlertTriangle size={12} /> ZERO GUESSING</span>
            <span className="ambiguity-reason">{result.ambiguity.reasonEn}</span>
          </div>
          <p className="ambiguity-prompt-ml">{result.ambiguity.promptMl}</p>
          <p className="ambiguity-prompt-en">{result.ambiguity.promptEn}</p>
          <div className={`ambiguity-options ${result.ambiguity.options.length > 3 ? 'four-cols' : ''}`}>
            {result.ambiguity.options.map((optId) => {
              const optCat = meta.categories.find((c) => c.id === optId);
              if (!optCat) return null;
              return (
                <button
                  key={optId}
                  className={`ambiguity-opt ${optId === result.categoryId ? 'soft-picked' : ''}`}
                  onClick={() => onChooseCategory(optId, 'ambiguity')}
                  data-testid={`ambiguity-opt-${optId}`}
                >
                  <span className="amb-opt-icon" style={{ background: optCat.softColor, color: optCat.color }}>
                    <CategoryIcon id={optCat.id} icon={optCat.icon} size={18} />
                  </span>
                  <span className="amb-opt-txt">
                    <b>{optCat.shortEn}</b>
                    <small>{optCat.nameMl}</small>
                  </span>
                </button>
              );
            })}
          </div>
          <button className={`answer-voice-btn ${answeringVoice ? 'listening' : ''}`} onClick={startAnswerByVoice}>
            <Mic size={14} />
            {answeringVoice
              ? (lang === 'en' ? 'Listening for your answer… tap to stop' : 'ശ്രവിക്കുന്നു…')
              : (lang === 'en' ? 'Speak your answer ("Meter" / "മീറ്റർ")' : 'ശബ്ദത്തിലൂടെ ഉത്തരം പറയൂ')}
          </button>
        </div>
      )}

      <div className="alternatives-row">
        <div className="alt-chips">
          <span className="alt-label">Also considered:</span>
          {altItems.map((s) => (
            <button
              key={s.id}
              className="alt-chip"
              onClick={() => onChooseCategory(s.id, 'alternative')}
              title={`Switch to ${s.nameEn} (${s.nameMl})`}
            >
              {s.shortEn} <b>{s.probability}%</b>
            </button>
          ))}
        </div>
        <label className="manual-cat-select" title="Choose from all 10 KSEB categories">
          <select value={result.categoryId} onChange={(e) => onChooseCategory(e.target.value, 'manual')} aria-label="Choose category manually">
            {meta.categories.map((c) => (
              <option key={c.id} value={c.id}>{c.shortEn} · {c.nameMl}</option>
            ))}
          </select>
          <ChevronDown size={12} />
        </label>
      </div>

      <div className="why-toggle-line">
        <button className="text-link-btn" onClick={() => setShowWhy((v) => !v)}>
          <Sparkles size={13} /> {showWhy ? 'Hide reasoning' : 'Why this category?'} {classifying && <em className="tiny-pulse">updating…</em>}
        </button>
        <span className="engine-tag">Rules + Malayalam TF-IDF model</span>
      </div>

      {showWhy && (
        <div className="why-panel">
          <div className="why-row">
            <b>Rule engine top:</b> {result.scorerBreakdown.rulesTop.filter((r) => r.score > 0).slice(0, 2).map((r) => `${r.label} (${r.score})`).join(', ') || 'Low direct phrase match'}
          </div>
          <div className="why-row">
            <b>Statistical model:</b> {result.scorerBreakdown.modelTop.slice(0, 2).map((r) => `${r.label} (${r.score}%)`).join(', ')}
            {' · '}
            <b>{result.scorerBreakdown.rulesAgreeWithModel || result.scorerBreakdown.rulePriorityApplied ? 'Cross-checked alignment' : 'Rule priority resolved overlap'}</b>
          </div>
          {result.scorerBreakdown.matchedSignals.length > 0 && (
            <div className="signal-tags">
              {result.scorerBreakdown.matchedSignals.map((m) => <span key={m}>{m}</span>)}
            </div>
          )}
          {result.scorerBreakdown.modelReferences?.length > 0 && (
            <div className="ref-examples">
              <span>Closest phrases in model memory:</span>
              {result.scorerBreakdown.modelReferences.map((r) => <em key={r}>“{r}”</em>)}
            </div>
          )}
        </div>
      )}

      <div className="entity-section">
        <div className="entity-grid">
          <label className="field">
            <span className="field-label">Locality / landmark</span>
            <div className="input-icon-wrap">
              <MapPin size={14} />
              <input
                value={fieldValues.landmark ?? ''}
                onChange={(e) => onFieldChange('landmark', e.target.value)}
                placeholder="Town, junction, road…"
                data-testid="landmark-input"
              />
            </div>
          </label>

          <label className="field">
            <span className="field-label">District</span>
            <select
              value={distVal}
              onChange={(e) => onFieldChange('district', e.target.value)}
              className={missingLocation ? 'input-attention' : ''}
              data-testid="district-select"
            >
              <option value="">Select district</option>
              {meta.districts.map((d: DistrictItem) => (
                <option key={d.id} value={d.id}>{d.id} · {d.ml}</option>
              ))}
            </select>
          </label>

          <div className="field">
            <div className="field-label-row">
              <label className="field-label" htmlFor="cons-input">13-digit consumer no.</label>
              <span className={`digit-counter ${consVal.length === 13 ? 'ok' : consVal.length ? 'warn' : ''}`}>
                {consVal.length}/13 {consVal.length === 13 && '✓'}
              </span>
            </div>
            <div className="input-with-action">
              <Hash size={13} className="input-left-hash" />
              <input
                id="cons-input"
                className={`mono-input ${consVal.length > 0 && consVal.length !== 13 ? 'input-invalid' : ''}`}
                value={consVal}
                onChange={(e) => onFieldChange('consumerNumber', e.target.value.replace(/\D/g, '').slice(0, 16))}
                placeholder="13 digits"
                inputMode="numeric"
                data-testid="consumer-input"
              />
              <button
                type="button"
                className={`mini-mic-btn ${digitMicField === 'consumerNumber' ? 'active' : ''}`}
                onClick={() => startDigitMic('consumerNumber')}
                title="Speak 13 consumer digits"
                aria-label="Speak consumer number digits"
              >
                {digitMicField === 'consumerNumber' ? <Volume2 size={14} /> : <Mic size={14} />}
              </button>
            </div>
          </div>

          <label className="field">
            <span className="field-label">Mobile (callback)</span>
            <input
              value={phoneVal}
              onChange={(e) => onFieldChange('phone', e.target.value.replace(/\D/g, '').slice(0, 11))}
              placeholder="10-digit mobile (optional)"
              inputMode="numeric"
            />
          </label>

          {(cat.id === 'outage' || cat.id === 'transformer') && (
            <div className="field field-span-2 compact-context-row">
              {cat.id === 'outage' && (
                <div className="mini-chip-group">
                  <span className="micro-label-inline">Scope</span>
                  {[
                    { v: 'premises_only', label: 'Only my house' },
                    { v: 'neighbourhood', label: 'Neighbours too' },
                    { v: 'unknown', label: 'Not sure' },
                  ].map((o) => (
                    <button
                      key={o.v}
                      type="button"
                      className={`chip-toggle ${(fieldValues.scope || 'unknown') === o.v ? 'active' : ''}`}
                      onClick={() => onFieldChange('scope', o.v)}
                    >
                      {o.label}
                    </button>
                  ))}
                </div>
              )}
              <div className="mini-chip-group">
                <span className="micro-label-inline">Area</span>
                {[
                  { v: 'urban', label: 'Urban' },
                  { v: 'rural', label: 'Rural' },
                  { v: 'difficult', label: 'Difficult' },
                ].map((o) => (
                  <button
                    key={o.v}
                    type="button"
                    className={`chip-toggle ${(fieldValues.areaType || 'urban') === o.v ? 'active' : ''}`}
                    onClick={() => onFieldChange('areaType', o.v)}
                  >
                    {o.label}
                  </button>
                ))}
              </div>
            </div>
          )}

          {cat.id === 'billing' && (
            <>
              <label className="field">
                <span className="field-label">Disputed bill (₹)</span>
                <input value={fieldValues.billAmount || ''} onChange={(e) => onFieldChange('billAmount', e.target.value.replace(/[^0-9.]/g, ''))} placeholder="e.g. 4800" inputMode="numeric" />
              </label>
              <label className="field">
                <span className="field-label">Usual bill (₹)</span>
                <input value={fieldValues.normalAmount || ''} onChange={(e) => onFieldChange('normalAmount', e.target.value.replace(/[^0-9.]/g, ''))} placeholder="e.g. 850" inputMode="numeric" />
              </label>
            </>
          )}

          {cat.id === 'connection' && (
            <label className="field field-span-2">
              <span className="field-label">Service request type</span>
              <select value={fieldValues.subIssue || 'new'} onChange={(e) => onFieldChange('subIssue', e.target.value)}>
                {subIssueOptions.map((s) => <option key={s.id} value={s.id}>{s.en} — {s.ml}</option>)}
              </select>
            </label>
          )}

          {(fieldValues.durationText || cat.id === 'outage' || cat.id === 'transformer') && cat.id !== 'connection' && (
            <label className="field field-span-2 compact-duration-row">
              <span className="field-label inline-label">Duration / started:</span>
              <input
                className="inline-duration-input"
                value={fieldValues.durationText || ''}
                onChange={(e) => onFieldChange('durationText', e.target.value)}
                placeholder="e.g. 3 hours / രാവിലെ മുതൽ"
              />
            </label>
          )}

          {cat.id === 'streetlight' && (
            <label className="field field-span-2 compact-duration-row">
              <span className="field-label inline-label">Pole number (if written on pole):</span>
              <input
                className="inline-duration-input"
                value={fieldValues.poleNumber || ''}
                onChange={(e) => onFieldChange('poleNumber', e.target.value)}
                placeholder="e.g. KL-042 (optional)"
              />
            </label>
          )}

          {cat.id === 'voltage' && (
            <label className="field field-span-2 compact-duration-row">
              <span className="field-label inline-label">Voltage reading (V):</span>
              <input
                className="inline-duration-input"
                value={fieldValues.voltageReading || ''}
                onChange={(e) => onFieldChange('voltageReading', e.target.value)}
                placeholder="e.g. 160–230 V"
              />
            </label>
          )}
        </div>
      </div>

      {(result.advisories.length > 0 || result.warnings.some((w) => w.code === 'CONSUMER_DIGIT_COUNT')) && (
        <div className="advisory-stack">
          {result.warnings.filter((w) => w.code === 'CONSUMER_DIGIT_COUNT').map((w) => (
            <div key={w.code} className="advisory-item warning">
              <AlertTriangle size={15} />
              <div><b>Consumer number digit count</b><p>{lang === 'ml' ? w.textMl : w.textEn}</p></div>
            </div>
          ))}
          {result.advisories.slice(0, 1).map((a, idx) => (
            <div key={idx} className={`advisory-item ${a.tone}`}>
              {a.tone === 'danger' ? <ShieldAlert size={16} /> : a.tone === 'warning' ? <AlertTriangle size={15} /> : <Info size={15} />}
              <div>
                <b>{lang === 'ml' ? a.titleMl : a.titleEn}</b>
                <p>{lang === 'ml' ? a.bodyMl : a.bodyEn}</p>
              </div>
            </div>
          ))}
        </div>
      )}

      <div className="routing-sla-strip">
        <div className="routing-dept">
          <Building2 size={16} />
          <div>
            <b>{lang === 'ml' ? cat.deptMl : cat.deptEn}</b>
            <span>{cat.deptEn !== cat.deptMl && (lang === 'ml' ? cat.deptEn : '')}</span>
          </div>
        </div>
        <div className="routing-sla" title={`${result.sla.basis}. ${result.sla.ref}`}>
          <Clock size={14} />
          <div>
            <b>{lang === 'ml' ? result.sla.labelMl : result.sla.labelEn}</b>
            <span>KSERC SoP ref.*</span>
          </div>
          <a href={meta.officialChannels.knowSectionUrl || 'https://kseb.in/contact'} target="_blank" rel="noopener noreferrer" className="section-link" title="Find official Electrical Section on kseb.in">
            Section <ExternalLink size={10} />
          </a>
        </div>
      </div>

      <div className="readback-box">
        <div className="readback-top">
          <span className="readback-title">Caller read-back summary</span>
          <div className="readback-tools">
            <div className="mini-lang-tabs">
              <button className={sumLang === 'ml' ? 'active' : ''} onClick={() => setSumLang('ml')}>മലയാളം</button>
              <button className={sumLang === 'en' ? 'active' : ''} onClick={() => setSumLang('en')}>EN</button>
            </div>
            <button
              className="speak-summary-btn"
              onClick={() => speakText(sumLang === 'ml' ? result.readbackMl : result.readbackEn, sumLang === 'ml' ? 'ml-IN' : 'en-IN')}
              title="Speak the summary aloud"
            >
              <Volume2 size={14} /> Listen
            </button>
          </div>
        </div>
        <p className={`summary-text ${sumLang === 'ml' ? 'ml-summary' : ''}`} data-testid="summary-text">
          {sumLang === 'ml' ? result.summaryMl : result.summaryEn}
        </p>
      </div>

      <div className="gates-strip" title="Five Zero-Error gates">
        {result.gates.map((g) => {
          const lbl = gateShortLabels[g.id] || { en: g.titleEn, ml: g.titleMl };
          const isOk = ['passed', 'confirmed_user'].includes(g.status);
          const isEmerg = g.status === 'emergency';
          const isWarn = g.status === 'warning';
          const icon = isOk ? <Check size={13} strokeWidth={3} />
            : isEmerg ? <Flame size={13} />
            : g.id === 'consent' ? <Clock size={12} />
            : <AlertTriangle size={12} />;
          return (
            <div key={g.id} className={`gate-mini ${isOk ? 'ok' : isEmerg ? 'emerg' : isWarn ? 'warn' : 'act'}`} title={lang === 'ml' ? `${g.titleMl}: ${g.detailMl}` : `${g.titleEn}: ${g.detailEn}`}>
              <span className="gate-ico">{icon}</span>
              <span className="gate-lbl">{lang === 'ml' ? lbl.ml : lbl.en}</span>
            </div>
          );
        })}
      </div>

      {!result.validation.canConfirm && (
        <div className="blocker-banner">
          <AlertTriangle size={14} />
          <div>
            <b>{lang === 'ml' ? result.validation.blockersMl[0] : result.validation.blockersEn[0]}</b>
            {missingLocation && (
              <div className="quick-district-chips">
                {['Thiruvananthapuram', 'Ernakulam', 'Kozhikode', 'Thrissur', 'Palakkad'].map((d) => (
                  <button key={d} onClick={() => onFieldChange('district', d)}>+ {d}</button>
                ))}
              </div>
            )}
          </div>
        </div>
      )}

      {confirmListening ? (
        <div className="confirm-listening-box" data-testid="confirm-listening-box">
          <div className="confirm-listening-pulse"><Mic size={20} /></div>
          <div className="confirm-listening-txt">
            <b>{lang === 'ml' ? 'സ്ഥിരീകരണം ഷ്രവിക്കുന്നു…' : 'Listening for your confirmation…'}</b>
            <p>{confirmHeard ? `“${confirmHeard}”` : lang === 'ml' ? 'വിവരം ശരിയെങ്കിൽ "ശരി", അല്ലെങ്കിൽ എന്താണ് മാറ്റം എന്ന് പറയുക' : 'Say "ശരി" / "Yes" if correct, or tell me what to change'}</p>
          </div>
          <button className="icon-close-btn" onClick={stopConfirmListen} aria-label="Cancel voice confirmation"><X size={17} /></button>
        </div>
      ) : (
        <div className="confirm-buttons">
          <button
            className="btn-confirm-main"
            onClick={handleConfirmTap}
            disabled={!result.validation.canConfirm || confirming || classifying}
            data-testid="confirm-intake-btn"
          >
            <CheckCircle2 size={18} />
            <span>{confirming ? (lang === 'en' ? 'Saving verified intake…' : 'സേവ് ചെയ്യുന്നു…') : (lang === 'en' ? 'Confirm & create intake' : 'സ്ഥിരീകരിച്ച് സേവ് ചെയ്യൂ')}</span>
          </button>
          <button
            className="btn-confirm-voice"
            onClick={startVoiceConfirm}
            disabled={!result.validation.canConfirm}
            title='Confirm by speaking "ശരി" or "Yes"'
          >
            <Mic size={16} />
            <span>{lang === 'ml' ? '"ശരി" പറയൂ' : 'Say "ശരി"'}</span>
          </button>
        </div>
      )}

      {confirmHint && <p className="confirm-hint-text">{confirmHint}</p>}

      <div className="confirm-foot-note">
        <Lock size={11} />
        <span>{lang === 'en' ? 'Nothing is auto-sent. You confirm first, then lodge with official KSEB channels (free).' : 'സ്ഥിരീകരിക്കാതെ ഒന്നും അയയ്ക്കില്ല.'}</span>
      </div>
    </div>
  );
}
