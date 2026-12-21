import React, { useEffect, useState } from 'react';
import {
  X, Phone, MessageSquare, Globe, Volume2, ExternalLink, CheckCircle2, Clock, AlertTriangle, Copy,
  Pencil, Hash, ShieldCheck, Play, Siren, ChevronDown, Info,
} from 'lucide-react';
import type { IntakeRecord, Lang, MetaData } from '../types';
import { PRIORITY_META, STATUS_META } from '../i18n';
import { CategoryIcon } from './CategoryIcon';
import { getAudioClip, speakText } from '../lib/speech';

function istTime(iso: string) {
  try {
    return new Intl.DateTimeFormat('en-IN', {
      timeZone: 'Asia/Kolkata', day: '2-digit', month: 'short', hour: '2-digit', minute: '2-digit', hour12: true,
    }).format(new Date(iso)) + ' IST';
  } catch {
    return iso;
  }
}

export function RecordDrawer({
  record,
  loading,
  lang,
  meta,
  onClose,
  onUpdate,
  toast,
}: {
  record: IntakeRecord | null;
  loading: boolean;
  lang: Lang;
  meta: MetaData;
  onClose: () => void;
  onUpdate: (id: string, patch: Record<string, unknown>) => Promise<void>;
  toast: (msg: string, type?: string) => void;
}) {
  const [consInput, setConsInput] = useState('');
  const [refInput, setRefInput] = useState('');
  const [noteInput, setNoteInput] = useState('');
  const [reclassOpen, setReclassOpen] = useState(false);
  const [reclassId, setReclassId] = useState('');
  const [reclassReason, setReclassReason] = useState('');
  const [showChannelPick, setShowChannelPick] = useState(false);
  const [busy, setBusy] = useState(false);
  const [audioUrl, setAudioUrl] = useState<string | null>(null);

  useEffect(() => {
    if (!record) return;
    setConsInput(record.entities.consumerNumber || '');
    setRefInput(record.officialRef || '');
    setNoteInput(record.note || '');
    setReclassId(record.categoryId);
    setReclassReason('');
    setReclassOpen(false);
    setShowChannelPick(false);
  }, [record?.id, record?.updatedAt]);

  useEffect(() => {
    let active = true;
    setAudioUrl(null);
    if (!record?.audioId) return;
    getAudioClip(record.audioId).then((b) => {
      if (b && active) setAudioUrl(URL.createObjectURL(b));
    });
    return () => {
      active = false;
      setAudioUrl((u) => { if (u) URL.revokeObjectURL(u); return null; });
    };
  }, [record?.audioId]);

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.key === 'Escape') onClose();
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [onClose]);

  if (!record && !loading) return null;

  const runUpdate = async (patch: Record<string, unknown>, successMsg?: string) => {
    if (!record || busy) return;
    setBusy(true);
    try {
      await onUpdate(record.id, patch);
      if (successMsg) toast(successMsg, 'success');
    } catch (e) {
      toast((e as Error).message || 'Update failed.', 'warn');
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="drawer-backdrop" onClick={onClose}>
      <aside className="record-drawer" onClick={(e) => e.stopPropagation()} aria-label="Complaint intake details">
        {!record ? (
          <div className="drawer-loading"><div className="spinner" /> Loading verified record…</div>
        ) : (() => {
          const cat = meta.categories.find((c) => c.id === record.categoryId) || record.catMeta!;
          const st = STATUS_META[record.status] || STATUS_META.verified_intake;
          const pr = PRIORITY_META[record.priority] || PRIORITY_META.P3;
          const isMalayalam = /[\u0D00-\u0D7F]/.test(record.transcript);
          const waNum = meta.officialChannels.whatsappNumber || '919496001912';
          const waHref = `https://wa.me/${waNum}?text=${encodeURIComponent(record.officialMessage || record.transcript)}`;

          const detailPairs: [string, string][] = [
            ['District', record.entities.district || ''],
            ['Locality / landmark', record.entities.landmark || ''],
            ['Area type', record.entities.areaType ? record.entities.areaType.toUpperCase() : ''],
            ['Affected scope', record.entities.scope === 'premises_only' ? 'Only premises' : record.entities.scope === 'neighbourhood' ? 'Neighbourhood' : ''],
            ['Duration', record.entities.durationText || ''],
            ['Mobile', record.entities.phone || ''],
            ['Bill amount', record.entities.billAmount ? `₹${record.entities.billAmount}` : ''],
            ['Usual bill', record.entities.normalAmount ? `₹${record.entities.normalAmount}` : ''],
            ['Voltage reading', record.entities.voltageReading || ''],
            ['Load requested', record.entities.loadKw || ''],
            ['Pole number', record.entities.poleNumber || ''],
          ].filter(([, v]) => v) as [string, string][];

          return (
            <>
              <div className="drawer-head">
                <div className="drawer-head-top">
                  <span className={`src-pill ${record.source === 'sample' ? 'sample' : 'live'}`}>
                    {record.source === 'sample' ? 'SAMPLE RECORD' : 'LIVE INTAKE'}
                  </span>
                  <button className="icon-close-btn" onClick={onClose} aria-label="Close details"><X size={20} /></button>
                </div>
                <h2 className="drawer-ref">{record.intakeId}</h2>
                <div className="drawer-meta-row">
                  <span>{istTime(record.createdAt)}</span>
                  <span className={`prio-pill ${pr.cls}`}>{pr.en}</span>
                </div>
              </div>

              <div className="drawer-body">
                {cat.id === 'safety' && (
                  <div className="emergency-callout compact-emergency">
                    <div className="emergency-callout-title"><Siren size={19} /><strong>Electrical safety hazard</strong></div>
                    <p>For active danger call KSEB emergency 9496010101 immediately — and 112 for injury or spreading fire.</p>
                    <div className="emergency-btns">
                      <a href="tel:9496010101" className="btn-emergency-solid"><Phone size={14} /> 9496010101</a>
                      <a href="tel:112" className="btn-emergency-outline"><Phone size={14} /> 112</a>
                    </div>
                  </div>
                )}

                <div className="drawer-cat-banner" style={{ background: cat.softColor }}>
                  <span className="cat-icon-box big" style={{ background: '#ffffff', color: cat.color }}>
                    <CategoryIcon id={cat.id} icon={cat.icon} size={24} />
                  </span>
                  <div>
                    <b style={{ color: '#123236' }}>{cat.nameEn}</b>
                    <p>{cat.nameMl} · {cat.code}</p>
                  </div>
                </div>

                <div className="drawer-quick-actions">
                  <button className="small-outline-btn" onClick={() => speakText(record.transcript, isMalayalam ? 'ml-IN' : 'en-IN')}>
                    <Volume2 size={14} /> Speak transcript
                  </button>
                  <button
                    className="small-outline-btn"
                    onClick={async () => {
                      try {
                        await navigator.clipboard.writeText(record.officialMessage || record.readbackEn || record.transcript);
                        toast('Official-format summary copied — paste into WSS or read out on 1912.', 'success');
                      } catch {
                        toast('Clipboard blocked — select transcript text below to copy.', 'info');
                      }
                    }}
                  >
                    <Copy size={14} /> Copy summary
                  </button>
                  <a className="small-outline-btn wa-mini" href={waHref} target="_blank" rel="noopener noreferrer">
                    <MessageSquare size={14} /> WhatsApp KSEB <ExternalLink size={11} />
                  </a>
                  <a className="small-outline-btn" href="tel:1912">
                    <Phone size={14} /> 1912
                  </a>
                </div>

                <section className="drawer-section">
                  <h4>Status & official filing tracking</h4>
                  <div className={`current-status-banner ${st.cls}`}>
                    <Clock size={15} />
                    <span>{st.en} — {lang === 'ml' ? st.ml : st.ml}</span>
                  </div>
                  <p className="section-hint">
                    Statuses here track this local register. Marking <b>Filed on KSEB</b> means you sent it on an official channel and optionally got KSEB's own number.
                  </p>
                  <div className="status-btn-grid">
                    {[
                      { id: 'verified_intake', label: 'Ready to forward' },
                      { id: 'in_progress', label: 'In progress' },
                      { id: 'filed_external', label: 'Filed on KSEB' },
                      { id: 'resolved', label: 'Resolved' },
                    ].map((s) => (
                      <button
                        key={s.id}
                        className={`status-step-btn ${record.status === s.id ? 'active' : ''}`}
                        disabled={busy}
                        onClick={() => {
                          if (s.id === record.status) return;
                          if (s.id === 'filed_external') {
                            setShowChannelPick(!showChannelPick);
                            return;
                          }
                          if (s.id === 'verified_intake' && cat.consumerIdPolicy === 'required' && consInput.length !== 13) {
                            toast('Add the 13-digit consumer number below first — official filing needs it.', 'warn');
                            return;
                          }
                          runUpdate({ status: s.id }, `Status updated to "${s.label}".`);
                        }}
                      >
                        {s.label}
                      </button>
                    ))}
                  </div>

                  {showChannelPick && (
                    <div className="channel-pick-box">
                      <b>Which official KSEB channel did you use?</b>
                      <div className="channel-pick-btns">
                        {[
                          { id: 'whatsapp', label: 'WhatsApp' },
                          { id: 'sms', label: 'SMS (9496001912)' },
                          { id: '1912', label: 'Call 1912' },
                          { id: 'wss', label: 'WSS portal' },
                        ].map((ch) => (
                          <button
                            key={ch.id}
                            disabled={busy}
                            onClick={() => runUpdate({ status: 'filed_external', officialChannel: ch.id, officialRef: refInput }, `Recorded as filed via ${ch.label}.`)}
                          >
                            {ch.label}
                          </button>
                        ))}
                      </div>
                    </div>
                  )}

                  <div className="drawer-inline-form">
                    <label>
                      <span>Official KSEB complaint number (from KSEB SMS / IVRS)</span>
                      <input value={refInput} onChange={(e) => setRefInput(e.target.value)} placeholder="e.g. official complaint number" />
                    </label>
                    <button className="small-solid-btn" disabled={busy} onClick={() => runUpdate({ officialRef: refInput }, 'Official reference saved.')}>
                      Save ref
                    </button>
                  </div>

                  <div className="drawer-inline-form">
                    <label>
                      <span>Desk note</span>
                      <input value={noteInput} onChange={(e) => setNoteInput(e.target.value)} placeholder="Add internal tracking note…" />
                    </label>
                    <button className="small-outline-btn align-end" disabled={busy} onClick={() => runUpdate({ note: noteInput }, 'Note saved in audit trail.')}>
                      Save note
                    </button>
                  </div>
                </section>

                <section className="drawer-section">
                  <h4>Consumer number <span className="micro-muted">(13 digits)</span></h4>
                  <div className="drawer-inline-form">
                    <label>
                      <input
                        value={consInput}
                        onChange={(e) => setConsInput(e.target.value.replace(/\D/g, '').slice(0, 16))}
                        className={`mono-input ${consInput && consInput.length !== 13 ? 'input-invalid' : ''}`}
                        placeholder="13-digit consumer number"
                        inputMode="numeric"
                      />
                    </label>
                    <button className="small-solid-btn align-end" disabled={busy} onClick={() => runUpdate({ consumerNumber: consInput }, 'Consumer ID verified and saved.')}>
                      Save ID ({consInput.length})
                    </button>
                  </div>
                </section>

                <section className="drawer-section">
                  <h4>Caller transcript</h4>
                  <div className="drawer-transcript">
                    <span className="trans-lang-tag">{record.languageLabel}</span>
                    <p>{record.transcript}</p>
                  </div>
                  {audioUrl && (
                    <div className="drawer-audio-box">
                      <Volume2 size={15} />
                      <span>Original recorded voice clip</span>
                      <audio controls src={audioUrl} />
                    </div>
                  )}

                  {detailPairs.length > 0 && (
                    <div className="kv-grid">
                      {detailPairs.map(([k, v]) => (
                        <div key={k} className="kv-item"><span>{k}</span><b>{v}</b></div>
                      ))}
                    </div>
                  )}

                  <div className="confirmed-by-line">
                    <CheckCircle2 size={14} />
                    <span>
                      Confirmed by caller via <b>{record.confirmation.method}</b>
                      {record.confirmation.phrase && record.confirmation.method === 'voice' ? ` (“${record.confirmation.phrase}”)` : ''}
                      {' · '}{istTime(record.confirmation.confirmedAt)}
                    </span>
                  </div>
                  <div className="model-orig-line">
                    Initial model confidence: <b>{record.initialConfidence}%</b> ({meta.categories.find((c) => c.id === record.modelCategoryId)?.shortEn || record.modelCategoryId})
                    {record.wasOverridden && <span className="warn-inline"> · Category later changed</span>}
                  </div>
                </section>

                <section className="drawer-section reclass-section">
                  <button className="reclass-toggle" onClick={() => setReclassOpen((v) => !v)}>
                    <span><Pencil size={14} /> Reclassify with operator reason</span>
                    <ChevronDown size={15} style={{ transform: reclassOpen ? 'rotate(180deg)' : undefined }} />
                  </button>
                  {reclassOpen && (
                    <div className="reclass-form">
                      <label>
                        <span>New category</span>
                        <select value={reclassId} onChange={(e) => setReclassId(e.target.value)}>
                          {meta.categories.map((c) => <option key={c.id} value={c.id}>{c.nameEn} — {c.nameMl}</option>)}
                        </select>
                      </label>
                      <label>
                        <span>Reason (mandatory — saved permanently in audit chain)</span>
                        <textarea rows={2} value={reclassReason} onChange={(e) => setReclassReason(e.target.value)} placeholder="e.g. Caller confirmed it is a meter display fault, not billing" />
                      </label>
                      <button
                        className="btn-primary small-pad"
                        disabled={busy || reclassId === record.categoryId}
                        onClick={() => runUpdate({ categoryId: reclassId, reason: reclassReason }, 'Reclassified and recorded with reason in audit chain.').then(() => {
                          setReclassReason('');
                          setReclassOpen(false);
                        })}
                      >
                        Apply category change
                      </button>
                    </div>
                  )}
                </section>

                <section className="drawer-section">
                  <div className="audit-head-row">
                    <h4>Verification audit trail ({record.events?.length || 0})</h4>
                    <span className="hash-badge"><Hash size={11} /> Hash-linked</span>
                  </div>
                  <div className="audit-timeline">
                    {[...(record.events || [])].reverse().map((ev) => (
                      <div key={ev.seq} className={`audit-item type-${ev.type}`}>
                        <span className="audit-node" />
                        <div className="audit-item-body">
                          <p>{ev.summary}</p>
                          <div className="audit-meta">
                            <span>{istTime(ev.ts)}</span>
                            <span>· {ev.actor}</span>
                            <code title={`Block #${ev.seq} SHA-256: ${ev.hash}`}>#{String(ev.seq)} {ev.hash.slice(0, 8)}…</code>
                          </div>
                        </div>
                      </div>
                    ))}
                  </div>
                </section>

                <div className="wss-foot-note">
                  <Info size={13} /> Official status check: <a href={meta.officialChannels.wssUrl || 'https://wss.kseb.in/'} target="_blank" rel="noopener noreferrer">wss.kseb.in <ExternalLink size={10} /></a>
                </div>
              </div>
            </>
          );
        })()}
      </aside>
    </div>
  );
}
