import React, { useEffect, useState } from 'react';
import {
  CheckCircle2, Copy, Download, ExternalLink, MessageSquare, Phone, Globe, ShieldCheck,
  ArrowRight, RotateCcw, Hash, Siren, Volume2, Play, Info, Check, Pencil,
} from 'lucide-react';
import type { IntakeRecord, Lang, MetaData } from '../types';
import { STATUS_META, PRIORITY_META } from '../i18n';
import { CategoryIcon } from './CategoryIcon';
import { speakText } from '../lib/speech';
import { getAudioClip } from '../lib/speech';

export function ReceiptView({
  record,
  lang,
  meta,
  onPatchRecord,
  onNewIntake,
  onViewInControlRoom,
  toast,
}: {
  record: IntakeRecord;
  lang: Lang;
  meta: MetaData;
  onPatchRecord: (id: string, patch: Record<string, unknown>) => Promise<void>;
  onNewIntake: () => void;
  onViewInControlRoom: (id: string) => void;
  toast: (msg: string, type?: string) => void;
}) {
  const [copied, setCopied] = useState(false);
  const [officialRef, setOfficialRef] = useState(record.officialRef || '');
  const [savingRef, setSavingRef] = useState(false);
  const [audioUrl, setAudioUrl] = useState<string | null>(null);
  const [savedPlaying, setSavedPlaying] = useState(false);

  const cat = record.catMeta || meta.categories.find((c) => c.id === record.categoryId)!;
  const st = STATUS_META[record.status] || STATUS_META.verified_intake;
  const pr = PRIORITY_META[record.priority] || PRIORITY_META.P3;
  const waNum = meta.officialChannels.whatsappNumber || '919496001912';
  const waUrl = `https://wa.me/${waNum}?text=${encodeURIComponent(record.officialMessage || record.transcript)}`;
  const smsUrl = `sms:9496001912?body=${encodeURIComponent(record.officialSms || '')}`;

  useEffect(() => {
    setOfficialRef(record.officialRef || '');
  }, [record.officialRef]);

  useEffect(() => {
    let revoked = false;
    setAudioUrl(null);
    if (!record.audioId) return;
    getAudioClip(record.audioId).then((blob) => {
      if (!blob || revoked) return;
      const u = URL.createObjectURL(blob);
      setAudioUrl(u);
    });
    return () => {
      revoked = true;
      setAudioUrl((prev) => { if (prev) URL.revokeObjectURL(prev); return prev; });
    };
  }, [record.audioId]);

  const copyId = async () => {
    try {
      await navigator.clipboard.writeText(record.intakeId);
      setCopied(true);
      setTimeout(() => setCopied(false), 2000);
    } catch {
      toast(`Intake ID: ${record.intakeId}`, 'info');
    }
  };

  const downloadReceipt = () => {
    const text = [
      'VOICE2KSEB — VERIFIED INTAKE RECEIPT',
      '(Local verified intake ledger — separate from official KSEB registration)',
      '=========================================================',
      `Voice2KSEB Intake ID : ${record.intakeId}`,
      `Created             : ${new Date(record.createdAt).toLocaleString('en-IN', { timeZone: 'Asia/Kolkata' })} IST`,
      `Category            : ${cat.nameEn} / ${cat.nameMl} (${cat.code})`,
      `Priority            : ${record.priority}`,
      `Department          : ${cat.deptEn}`,
      `Status              : ${st.en}`,
      `District            : ${record.entities.district || '-'}`,
      `Locality / Landmark : ${record.entities.landmark || '-'}`,
      `Consumer Number     : ${record.entities.consumerNumber || 'Not provided'}`,
      `Mobile              : ${record.entities.phone || '-'}`,
      `Confirmation        : ${record.confirmation.method === 'voice' ? `Voice ("${record.confirmation.phrase}")` : 'Tap button'}`,
      `Confirmed at        : ${record.confirmation.confirmedAt}`,
      '',
      'SUMMARY (EN): ' + record.readbackEn,
      'SUMMARY (ML): ' + record.readbackMl,
      '',
      'CALLER TRANSCRIPT:',
      record.transcript,
      '',
      '---------------------------------------------------------',
      'TO LODGE WITH OFFICIAL KSEB (free official channels):',
      '• KSEB 24×7 toll-free (Kerala): 1912  |  Outside Kerala: 0471-2555544',
      '• Press 9 on 1912 to reach a Customer Relation Assistant.',
      '• Official WhatsApp: 9496001912 | Official Cloud IVR: 9496001912',
      record.officialSms ? `• Official No-Power SMS: ${record.officialSms} to 9496001912` : '',
      '• Electrical accident emergency: 9496010101 | Life emergency: 112',
      `• Official KSEB Web Self Service: ${meta.officialChannels.wssUrl || 'https://wss.kseb.in/'}`,
      '=========================================================',
    ].filter(Boolean).join('\n');
    const blob = new Blob([text], { type: 'text/plain;charset=utf-8' });
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    a.download = `${record.intakeId}-receipt.txt`;
    document.body.appendChild(a);
    a.click();
    a.remove();
    setTimeout(() => URL.revokeObjectURL(url), 3000);
  };

  const saveOfficialRef = async () => {
    setSavingRef(true);
    try {
      await onPatchRecord(record.id, { officialRef, status: officialRef.trim() ? record.status : record.status });
      toast('Official KSEB reference saved to audit trail.', 'success');
    } catch (e) {
      toast((e as Error).message, 'error');
    } finally {
      setSavingRef(false);
    }
  };

  return (
    <div className="receipt-wrap" data-testid="receipt-view">
      <div className="receipt-success-head">
        <div className="receipt-check-icon"><CheckCircle2 size={26} /></div>
        <div className="receipt-head-txt">
          <div className="receipt-title-row">
            <h2>{lang === 'en' ? 'Verified intake created' : 'പരിശോധിത പരാതി സേവ് ചെയ്തു'}</h2>
            <span className="src-pill live">LIVE INTAKE</span>
          </div>
          <p>{cat.nameMl} · {cat.nameEn}</p>
        </div>
      </div>

      <div className="intake-id-bar">
        <div>
          <span className="micro-label">VOICE2KSEB INTAKE ID (LOCAL LEDGER)</span>
          <strong className="intake-id-text">{record.intakeId}</strong>
        </div>
        <button className="small-outline-btn" onClick={copyId}>
          {copied ? <Check size={14} /> : <Copy size={14} />}
          <span>{copied ? 'Copied' : 'Copy'}</span>
        </button>
      </div>

      <div className="honest-scope-note">
        <ShieldCheck size={16} />
        <div>
          <b>{lang === 'en' ? 'Saved in your local Voice2KSEB ledger — not yet on KSEB servers.' : 'ലോക്കൽ Voice2KSEB ലെഡ്ജറിൽ സേവ് ചെയ്തു — ഇതുവരെ KSEB സെർവറിലേക്ക് അയച്ചിട്ടില്ല.'}</b>
          <span>{lang === 'en' ? 'One tap below lodges it on an official KSEB channel (free) and gives you KSEB\'s official complaint number.' : 'താഴെയുള്ള ഔദ്യോഗിക ചാനലുകളിലൂടെ KSEB-ൽ പരാതി രജിസ്റ്റർ ചെയ്യാം.'}</span>
        </div>
      </div>

      {cat.id === 'safety' && (
        <div className="emergency-callout compact-emergency">
          <div className="emergency-callout-title">
            <Siren size={20} />
            <strong>Electrical Emergency — call now · അടിയന്തിര നമ്പർ</strong>
          </div>
          <p>Never touch fallen wires or poles. Stay 8 metres (30 ft) away. Record the intake below, but do not rely on internet-only reporting in an emergency.</p>
          <div className="emergency-btns">
            <a href="tel:9496010101" className="btn-emergency-solid"><Phone size={16} /> Call 9496010101</a>
            <a href="tel:112" className="btn-emergency-outline"><Phone size={16} /> 112 (Life danger)</a>
          </div>
        </div>
      )}

      <div className="official-file-box">
        <div className="official-file-head">
          <div>
            <h3>{lang === 'en' ? 'Lodge with official KSEB (free)' : 'ഔദ്യോഗിക KSEB-ൽ പരാതി നൽകൂ'}</h3>
            <span className="micro-muted">Pre-filled from your confirmed summary</span>
          </div>
          <span className={`status-pill ${st.cls}`}>{st.en}</span>
        </div>

        <a href={waUrl} target="_blank" rel="noopener noreferrer" className="wa-btn" onClick={() => toast('Opened WhatsApp for official KSEB 9496001912. Review and press Send there.', 'info')}>
          <MessageSquare size={18} />
          <span className="wa-btn-text">
            <b>{lang === 'en' ? 'Open official KSEB WhatsApp' : 'ഔദ്യോഗിക WhatsApp തുറക്കൂ'}</b>
            <small>9496001912 · pre-filled Malayalam/English details</small>
          </span>
          <ExternalLink size={16} />
        </a>
        {record.status !== 'filed_external' && (
          <button
            className="mark-sent-btn"
            onClick={async () => {
              try {
                await onPatchRecord(record.id, { status: 'filed_external', officialChannel: 'whatsapp', allowUnreferencedFiling: true });
                toast('Marked as sent via WhatsApp (recorded in audit log).', 'success');
              } catch (e) {
                toast((e as Error).message, 'error');
              }
            }}
          >
            <Check size={14} /> I sent it on WhatsApp — mark as filed on KSEB
          </button>
        )}

        {record.officialSms ? (
          <div className="sms-card">
            <div className="sms-top">
              <span className="sms-badge">Official No-Power SMS</span>
              <code>{record.officialSms} → 9496001912</code>
            </div>
            <p>For power cuts, KSEB's automated SMS service accepts <b>NP &lt;13-digit consumer number&gt;</b> to <b>9496001912</b>.</p>
            <div className="sms-actions">
              <a className="small-solid-btn" href={smsUrl}><Phone size={14} /> Open SMS app</a>
              <button
                className="small-outline-btn"
                onClick={async () => {
                  try {
                    await navigator.clipboard.writeText(record.officialSms || '');
                    toast('Copied SMS text.', 'success');
                  } catch {
                    toast(record.officialSms || '', 'info');
                  }
                }}
              >
                Copy text
              </button>
            </div>
          </div>
        ) : record.categoryId === 'outage' && record.entities.consumerNumber.length !== 13 ? (
          <div className="micro-info-line">
            <Info size={13} /> Official <code>NP</code> SMS needs a 13-digit consumer number; use WhatsApp or 1912 with locality above.
          </div>
        ) : null}

        <div className="official-other-grid">
          <a href="tel:1912" className="channel-tile">
            <Phone size={17} />
            <span><b>Call 1912</b><small>Toll-free in Kerala</small></span>
          </a>
          <a href={meta.officialChannels.wssUrl || 'https://wss.kseb.in/'} target="_blank" rel="noopener noreferrer" className="channel-tile">
            <Globe size={17} />
            <span><b>KSEB WSS ↗</b><small>Web Self Service</small></span>
          </a>
        </div>
        <div className="ivrs-hint">On <b>1912</b>, press <b>9</b> when prompted to speak with a Customer Relation Assistant (CRA). Outside Kerala dial <b>0471-2555544</b>.</div>

        <div className="official-ref-row">
          <label>
            <span>Official KSEB complaint no. (from SMS / 1912 — optional)</span>
            <input
              value={officialRef}
              onChange={(e) => setOfficialRef(e.target.value)}
              placeholder="e.g. official reference number"
            />
          </label>
          <button className="small-solid-btn align-end" onClick={saveOfficialRef} disabled={savingRef}>
            {savingRef ? '…' : 'Save'}
          </button>
        </div>
      </div>

      <div className="receipt-summary-box">
        <div className="receipt-summary-top">
          <span className={`prio-pill ${pr.cls}`}>{pr.en}</span>
          <button
            className="read-aloud-inline"
            onClick={() => speakText(record.readbackMl, 'ml-IN')}
          >
            <Volume2 size={14} /> കേൾക്കൂ (മലയാളം)
          </button>
        </div>
        <p className="ml-text">{record.readbackMl}</p>
        <p className="muted-small">{cat.deptEn} · {cat.nameEn}</p>
        {audioUrl && (
          <div className="audio-replay-bar">
            {savedPlaying ? <Volume2 size={16} /> : <Play size={16} />}
            <span>Your recorded voice clip</span>
            <audio
              controls
              src={audioUrl}
              onPlay={() => setSavedPlaying(true)}
              onPause={() => setSavedPlaying(false)}
              onEnded={() => setSavedPlaying(false)}
            />
          </div>
        )}
      </div>

      <div className="receipt-bottom-actions">
        <button className="small-outline-btn" onClick={downloadReceipt}><Download size={14} /> Receipt</button>
        <button className="small-outline-btn" onClick={() => onViewInControlRoom(record.id)}>
          <Hash size={14} /> Control Room <ArrowRight size={13} />
        </button>
      </div>

      <button className="btn-primary full-width new-intake-btn" onClick={onNewIntake}>
        <RotateCcw size={16} /> {lang === 'en' ? 'New voice complaint' : 'പുതിയ വോയ്സ് പരാതി'}
      </button>
    </div>
  );
}
