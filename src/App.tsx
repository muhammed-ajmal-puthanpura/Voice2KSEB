import React, { useCallback, useEffect, useState } from 'react';
import { Phone, ShieldCheck, Info, X, MessageSquare, ExternalLink } from 'lucide-react';
import type { IntakeRecord, Lang, MetaData } from './types';
import { api } from './lib/api';
import { Header } from './components/Header';
import { VoiceDesk } from './components/VoiceDesk';
import { ControlRoom } from './components/ControlRoom';
import { ZeroErrorModal, ChannelsModal } from './components/Modals';

interface ToastItem {
  id: number;
  msg: string;
  type: string;
}

export function App() {
  const [view, setView] = useState<'desk' | 'control'>('desk');
  const [lang, setLang] = useState<Lang>(() => (localStorage.getItem('v2k-lang') === 'en' ? 'en' : 'ml'));
  const [meta, setMeta] = useState<MetaData | null>(null);
  const [cloudWhisper, setCloudWhisper] = useState(false);
  const [ledgerIntact, setLedgerIntact] = useState(true);
  const [liveCount, setLiveCount] = useState(0);
  const [controlOpenId, setControlOpenId] = useState<string | null>(null);
  const [zeroModal, setZeroModal] = useState(false);
  const [channelsModal, setChannelsModal] = useState(false);
  const [metaError, setMetaError] = useState('');
  const [toasts, setToasts] = useState<ToastItem[]>([]);

  const toast = useCallback((msg: string, type = 'info') => {
    const id = Date.now() + Math.random();
    setToasts((prev) => [...prev.slice(-3), { id, msg, type }]);
    setTimeout(() => {
      setToasts((prev) => prev.filter((t) => t.id !== id));
    }, 5200);
  }, []);

  const handleLangChange = (l: Lang) => {
    setLang(l);
    localStorage.setItem('v2k-lang', l);
  };

  const refreshSignals = useCallback(async () => {
    try {
      const [st, lv] = await Promise.all([
        api.get<{ liveCount: number }>('/api/stats'),
        api.get<{ intact: boolean }>('/api/ledger/verify'),
      ]);
      setLiveCount(st.liveCount);
      setLedgerIntact(lv.intact);
    } catch { /* offline blip ignored */ }
  }, []);

  useEffect(() => {
    let cancelled = false;
    (async () => {
      try {
        const [m, h] = await Promise.all([
          api.get<MetaData>('/api/meta'),
          api.get<{ cloudWhisperConfigured?: boolean }>('/api/health'),
        ]);
        if (!cancelled) {
          setMeta(m);
          setCloudWhisper(Boolean(h.cloudWhisperConfigured));
          setMetaError('');
        }
      } catch (e) {
        if (!cancelled) setMetaError((e as Error).message || 'Server is starting up…');
      }
      refreshSignals();
    })();
    const metaRetry = setInterval(async () => {
      try {
        const [m, h] = await Promise.all([
          api.get<MetaData>('/api/meta'),
          api.get<{ cloudWhisperConfigured?: boolean }>('/api/health'),
        ]);
        if (!cancelled) {
          setMeta(m);
          setCloudWhisper(Boolean(h.cloudWhisperConfigured));
          setMetaError('');
        }
      } catch { /* retry next tick */ }
    }, 4000);
    const timer = setInterval(refreshSignals, 30000);
    return () => { cancelled = true; clearInterval(timer); clearInterval(metaRetry); };
  }, [refreshSignals]);

  const onPatchRecord = useCallback(async (id: string, patch: Record<string, unknown>) => {
    const res = await api.patch<{ complaint: IntakeRecord }>(`/api/complaints/${encodeURIComponent(id)}`, patch);
    return res.complaint;
  }, []);

  const onViewInControlRoom = useCallback((id: string) => {
    setControlOpenId(id);
    setView('control');
  }, []);

  return (
    <div className="app-shell">
      <Header
        view={view}
        onViewChange={setView}
        lang={lang}
        onLangChange={handleLangChange}
        onOpenZeroError={() => setZeroModal(true)}
        onOpenChannels={() => setChannelsModal(true)}
        liveCount={liveCount}
        ledgerIntact={ledgerIntact}
      />

      <main className="app-main">
        {meta ? (
          <>
            {view === 'desk' ? (
              <VoiceDesk
                lang={lang}
                meta={meta}
                cloudWhisperConfigured={cloudWhisper}
                onPatchRecord={onPatchRecord}
                onViewInControlRoom={onViewInControlRoom}
                onStatsRefresh={refreshSignals}
                toast={toast}
              />
            ) : (
              <ControlRoom
                lang={lang}
                meta={meta}
                initialOpenId={controlOpenId}
                onConsumedInitialOpen={() => setControlOpenId(null)}
                onNewVoiceIntake={() => setView('desk')}
                onOpenZeroError={() => setZeroModal(true)}
                toast={toast}
                onLiveCountChange={setLiveCount}
              />
            )}
          </>
        ) : (
          <div className="boot-screen">
            <div className="spinner" />
            <p>{metaError || 'Connecting to Voice2KSEB verification server…'}</p>
            {metaError && <p className="boot-sub">If the server just started, it will retry automatically in a moment.</p>}
          </div>
        )}
      </main>

      <footer className="app-footer">
        <div className="shell footer-inner">
          <div className="footer-left">
            <span className="footer-brand">Voice2KSEB</span>
            <p className="footer-disclaimer">
              Independent bilingual voice-intake companion — <b>not an official KSEB server</b>. Complaints are transmitted to KSEB only when you send them via official KSEB channels.
            </p>
          </div>
          <div className="footer-links">
            <a href="tel:1912" className="footer-tel"><Phone size={13} /> 1912</a>
            <a href="tel:9496010101" className="footer-tel emergency"><Phone size={13} /> Emergency 9496010101</a>
            <button className="footer-link-btn" onClick={() => setChannelsModal(true)}>
              <MessageSquare size={13} /> Official KSEB channels <ExternalLink size={11} />
            </button>
            <button className="footer-link-btn" onClick={() => setZeroModal(true)}>
              <ShieldCheck size={13} /> How zero-error is enforced
            </button>
          </div>
        </div>
      </footer>

      {zeroModal && <ZeroErrorModal onClose={() => setZeroModal(false)} />}
      {channelsModal && <ChannelsModal onClose={() => setChannelsModal(false)} />}

      <div className="toast-stack" aria-live="polite">
        {toasts.map((t) => (
          <div key={t.id} className={`toast toast-${t.type}`}>
            <Info size={16} />
            <span>{t.msg}</span>
            <button onClick={() => setToasts((prev) => prev.filter((x) => x.id !== t.id))} aria-label="Dismiss">
              <X size={14} />
            </button>
          </div>
        ))}
      </div>
    </div>
  );
}
