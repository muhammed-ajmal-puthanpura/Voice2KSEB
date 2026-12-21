import React, { useEffect } from 'react';
import {
  X, ShieldCheck, CheckCircle2, Flame, Scale, Hash, Phone, MessageSquare, Globe,
  Siren, Info, ExternalLink, Mic, AlertTriangle, Lock, Layers,
} from 'lucide-react';

function ModalShell({ title, subtitle, onClose, children, wide = false }: {
  title: string;
  subtitle?: string;
  onClose: () => void;
  children: React.ReactNode;
  wide?: boolean;
}) {
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => { if (e.key === 'Escape') onClose(); };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [onClose]);

  return (
    <div className="modal-backdrop" onClick={onClose}>
      <div className={`modal-card info-modal ${wide ? 'wide-modal' : ''}`} onClick={(e) => e.stopPropagation()} role="dialog" aria-modal="true">
        <div className="info-modal-head">
          <div>
            <h2>{title}</h2>
            {subtitle && <p>{subtitle}</p>}
          </div>
          <button className="icon-close-btn" onClick={onClose} aria-label="Close dialog"><X size={20} /></button>
        </div>
        <div className="info-modal-body">{children}</div>
      </div>
    </div>
  );
}

export function ZeroErrorModal({ onClose }: { onClose: () => void }) {
  return (
    <ModalShell
      title='An honest promise: zero unverified errors'
      subtitle="No AI or microphone is magic — so Voice2KSEB never files on model confidence alone."
      onClose={onClose}
      wide
    >
      <div className="honesty-banner">
        <ShieldCheck size={24} />
        <div>
          <b>No speech model can truthfully guarantee 0% raw mistakes on every accent, noise level or phrase.</b>
          <p>Instead, Voice2KSEB enforces a rule the server cannot bypass: <strong>nothing is saved without passing checks and explicit caller confirmation</strong>, and every later edit is permanently hash-linked.</p>
        </div>
      </div>

      <div className="pillars-grid">
        <div className="pillar-card">
          <div className="pillar-icon blue"><Layers size={20} /></div>
          <h3>1. Built for Malayalam reality</h3>
          <p>Hybrid context-weighted rules + a local Malayalam/Manglish/English TF-IDF model. It knows <b>“കറന്റ് ബിൽ / current bill”</b> is billing, not a power cut; <b>“net meter”</b> is solar, not a meter defect; and <b>“No fire / തീ ഇല്ല”</b> is negated.</p>
        </div>
        <div className="pillar-card">
          <div className="pillar-icon red"><Flame size={20} /></div>
          <h3>2. Safety override first</h3>
          <p>Fallen wires, sparking, fire, shocks and collapsing poles lock the highest emergency priority <code>EMG-00</code>, show 8-metre distance safety steps and put KSEB emergency <b>9496010101</b> and <b>112</b> in front of the caller.</p>
        </div>
        <div className="pillar-card">
          <div className="pillar-icon amber"><Scale size={20} /></div>
          <h3>3. Never guess ambiguous calls</h3>
          <p>Unsure speech like “meter or bill — not sure” triggers an explicit question in Malayalam and English with two clear choices. Confirmation is <b>blocked in both UI and API</b> until the caller chooses.</p>
        </div>
        <div className="pillar-card">
          <div className="pillar-icon green"><Lock size={20} /></div>
          <h3>4. Digits & locations checked</h3>
          <p>KSEB consumer numbers must be exactly <b>13 digits</b>. A 14-digit mis-transcription is <b>never silently truncated</b>; 10-digit numbers are treated as mobile numbers, not broken IDs. Spoken digits (“one two…”, “൧൨…” and “double five”) are decoded.</p>
        </div>
        <div className="pillar-card">
          <div className="pillar-icon teal"><Mic size={20} /></div>
          <h3>5. Caller hears it & confirms</h3>
          <p>Summary is read back in Malayalam or English via device speech synthesis. Caller confirms by tapping or saying <b>“ശരി” / “Yes”</b>. Saying a correction (“no, meter issue”) updates details instead of submitting.</p>
        </div>
        <div className="pillar-card">
          <div className="pillar-icon slate"><Hash size={20} /></div>
          <h3>6. Hash-chained audit ledger</h3>
          <p>Intakes are saved in SQLite with SHA-256 hash chaining across events. Operator reclassification requires a <b>mandatory written reason</b>, and duplicates in the last 6 hours are flagged before saving.</p>
        </div>
      </div>

      <div className="benchmark-note">
    <h4><CheckCircle2 size={16} /> Measured honesty vs. marketing claims</h4>
        <p>
          Automated tests (<code>npm test</code>) run <b>66 fresh holdout phrases</b> never used in model training, across Malayalam script, Manglish and English, plus adversarial safety, negation, digit-count, duplicate and hash-chain tampering tests — all currently pass.
        </p>
        <p className="disclaimer-bold">That is a curated test benchmark, <u>not</u> a promise of zero error in real noisy conditions. That is precisely why step 5 — caller confirmation — is non-negotiable.</p>
      </div>

      <div className="official-boundary-box">
        <b>Boundary of this deployment</b>
        <p>Voice2KSEB is an independent voice-intake & verification companion — it is <b>not an official KSEB server or portal</b>, and no complaint is transmitted automatically to KSEB. After confirmation, it prepares your exact verified summary for KSEB's official free channels (1912, WhatsApp/IVR 9496001912, official NP SMS or wss.kseb.in) and lets you record KSEB's official complaint number back in the Control Room.</p>
      </div>
    </ModalShell>
  );
}

export function ChannelsModal({ onClose }: { onClose: () => void }) {
  return (
    <ModalShell
      title="Official KSEB helplines & filing channels"
      subtitle="Verified from KSEB's official website and customer-care pages (kseb.in). All official complaint channels below are free."
      onClose={onClose}
      wide
    >
      <div className="channels-grid">
        <a href="tel:1912" className="off-channel-card">
          <span className="ch-icon blue"><Phone size={20} /></span>
          <div>
            <span className="ch-label">24×7 Toll-free inside Kerala</span>
            <h3>1912</h3>
            <p>Dial <b>9</b> when prompted to speak with a Customer Relation Assistant (CRA), per KSEB's Customer Care overview.</p>
          </div>
          <ExternalLink size={15} />
        </a>

        <a href="tel:04712555544" className="off-channel-card">
          <span className="ch-icon blue"><Phone size={20} /></span>
          <div>
            <span className="ch-label">Toll-free from outside Kerala</span>
            <h3>0471-2555544</h3>
            <p>Official 24×7 customer-care landline for callers outside Kerala.</p>
          </div>
          <ExternalLink size={15} />
        </a>

        <a href="https://wa.me/919496001912" target="_blank" rel="noopener noreferrer" className="off-channel-card">
          <span className="ch-icon green"><MessageSquare size={20} /></span>
          <div>
            <span className="ch-label">Cloud Telephony IVR & WhatsApp</span>
            <h3>9496001912</h3>
            <p>Automated IVR + WhatsApp chatbot — complaint/service registration & billing info without waiting in a call queue.</p>
          </div>
          <ExternalLink size={15} />
        </a>

        <div className="off-channel-card">
          <span className="ch-icon amber"><Phone size={20} /></span>
          <div>
            <span className="ch-label">Official automated SMS (No Power)</span>
            <h3 className="sms-format">NP &lt;13-digit consumer number&gt;</h3>
            <p>Send via SMS to <b>9496001912</b> — official format published for consumers without smartphones. Only for power cuts.</p>
          </div>
        </div>

        <a href="tel:9496010101" className="off-channel-card emergency">
          <span className="ch-icon red"><Siren size={20} /></span>
          <div>
            <span className="ch-label">KSEB State Emergency — Electrical Accidents</span>
            <h3>9496010101</h3>
            <p>For fallen wires, electrical accidents and urgent danger — routes immediate action to the section office.</p>
          </div>
          <ExternalLink size={15} />
        </a>

        <a href="tel:112" className="off-channel-card emergency">
          <span className="ch-icon red"><Phone size={20} /></span>
          <div>
            <span className="ch-label">National Emergency (Life / Fire / Injury)</span>
            <h3>112</h3>
            <p>For spreading fire, injury, electrocution or immediate danger to human life.</p>
          </div>
          <ExternalLink size={15} />
        </a>
      </div>

      <div className="scam-warning-box">
        <AlertTriangle size={22} />
        <div>
          <b>Beware of "power disconnection tonight" SMS scams</b>
          <p>
            KSEB states official automated voice alerts come from <b>8048214203</b>, and official SMS sender IDs end with <b>KSEBIT</b> (such as <code>VM-KSEBIT</code>). Never pay through personal UPI numbers, click links from unknown mobile numbers, share OTPs, or install screen-sharing apps. Verify bills only on official WSS or via 1912.
          </p>
        </div>
      </div>

      <div className="official-links-row">
        <a href="https://wss.kseb.in/" target="_blank" rel="noopener noreferrer" className="official-link-btn">
          <Globe size={16} /> KSEB Web Self Service (wss.kseb.in) <ExternalLink size={13} />
        </a>
        <a href="https://kseb.in/contact" target="_blank" rel="noopener noreferrer" className="official-link-btn">
          <Info size={16} /> Know Your Section / Circle offices <ExternalLink size={13} />
        </a>
      </div>
      <p className="source-footnote">Sources: kseb.in (Home, Contact & Customer Care overview updated April 2024), wss.kseb.in, and KSERC Standards of Performance reference benchmarks. Service timelines marked “*” are reference benchmarks — confirm prevailing limits with KSEB.</p>
    </ModalShell>
  );
}
