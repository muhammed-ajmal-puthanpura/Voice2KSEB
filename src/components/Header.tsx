import React, { useEffect, useState } from 'react';
import { Mic, LayoutDashboard, Phone, ShieldAlert, ShieldCheck, Globe, ArrowUpRight } from 'lucide-react';
import type { Lang } from '../types';

export function Header({
  view,
  onViewChange,
  lang,
  onLangChange,
  onOpenZeroError,
  onOpenChannels,
  liveCount,
  ledgerIntact,
}: {
  view: 'desk' | 'control';
  onViewChange: (v: 'desk' | 'control') => void;
  lang: Lang;
  onLangChange: (l: Lang) => void;
  onOpenZeroError: () => void;
  onOpenChannels: () => void;
  liveCount: number | null;
  ledgerIntact: boolean | null;
}) {
  const [clock, setClock] = useState('');
  useEffect(() => {
    const tick = () => {
      try {
        setClock(new Intl.DateTimeFormat('en-GB', {
          timeZone: 'Asia/Kolkata', hour: '2-digit', minute: '2-digit', second: '2-digit', hour12: false,
        }).format(new Date()));
      } catch {
        setClock(new Date().toTimeString().slice(0, 8));
      }
    };
    tick();
    const t = setInterval(tick, 1000);
    return () => clearInterval(t);
  }, []);

  return (
    <>
      <div className="utility-strip">
        <div className="shell utility-strip-inner">
          <div className="strip-left">
            <span className="strip-dot" />
            <span className="strip-brand">
              KSEB Consumer Voice Intake · കേരളം
            </span>
            <span className="strip-sep">|</span>
            <button className="strip-link" onClick={onOpenZeroError}>
              <ShieldCheck size={13} />
              <span>{lang === 'en' ? 'Zero-unverified-error rule active' : 'സ്ഥിരീകരണമില്ലാതെ സേവ് ചെയ്യില്ല'}</span>
            </button>
          </div>
          <div className="strip-right">
            <a href="tel:9496010101" className="strip-emergency" title="KSEB State Emergency Number for electrical accidents">
              <ShieldAlert size={13} />
              <span>Emergency <b>9496010101</b></span>
            </a>
            <a href="tel:1912" className="strip-phone" title="24x7 Toll free inside Kerala">
              <Phone size={13} />
              <span>Helpline <b>1912</b></span>
            </a>
            <span className="strip-clock" title="Indian Standard Time (IST)">{clock} IST</span>
          </div>
        </div>
      </div>

      <header className="main-header">
        <div className="shell header-inner">
          <button className="brand-btn" onClick={() => onViewChange('desk')} aria-label="Voice2KSEB home">
            <span className="brand-mark">
              <svg viewBox="0 0 40 40" width="40" height="40" aria-hidden="true">
                <rect width="40" height="40" rx="12" fill="#103a3e" />
                <path d="M22.8 7.5 13.5 22.2h6.2l-2 10.3 10.1-15.5h-6.6l1.6-9.5Z" fill="#f7b032" />
                <path d="M7.5 18v4M32.5 17v6" stroke="#8fd6d2" strokeWidth="2.2" strokeLinecap="round" />
              </svg>
            </span>
            <span className="brand-text">
              <span className="brand-name">Voice<span>2</span>KSEB</span>
              <span className="brand-sub">Malayalam · Manglish · English</span>
            </span>
          </button>

          <nav className="main-nav" aria-label="Primary">
            <button
              className={`nav-tab ${view === 'desk' ? 'active' : ''}`}
              onClick={() => onViewChange('desk')}
            >
              <Mic size={16} />
              <span>{lang === 'en' ? 'Voice Desk' : 'വോയ്സ് ഡെസ്ക്'}</span>
              {lang === 'en' && <small className="nav-ml">വോയ്സ്</small>}
            </button>
            <button
              className={`nav-tab ${view === 'control' ? 'active' : ''}`}
              onClick={() => onViewChange('control')}
            >
              <LayoutDashboard size={16} />
              <span>{lang === 'en' ? 'Control Room' : 'കൺട്രോൾ റൂം'}</span>
              {liveCount !== null && <span className="nav-count" title="Total live intakes saved">{liveCount}</span>}
            </button>
          </nav>

          <div className="header-actions">
            {ledgerIntact !== null && (
              <button className={`ledger-pill ${ledgerIntact ? 'ok' : 'bad'}`} onClick={onOpenZeroError} title="SHA-256 hash-chained audit ledger">
                <ShieldCheck size={14} />
                <span>{ledgerIntact ? 'Audit chain intact' : 'Ledger check needed'}</span>
              </button>
            )}
            <button className="header-link-btn" onClick={onOpenChannels}>
              <span>{lang === 'en' ? 'KSEB numbers' : 'KSEB നമ്പറുകൾ'}</span>
              <ArrowUpRight size={14} />
            </button>
            <button
              className="lang-toggle"
              onClick={() => onLangChange(lang === 'en' ? 'ml' : 'en')}
              aria-label="Switch interface language"
              title="Switch interface language"
            >
              <Globe size={14} />
              <span>{lang === 'en' ? 'മലയാളം' : 'English'}</span>
            </button>
          </div>
        </div>
      </header>
    </>
  );
}
