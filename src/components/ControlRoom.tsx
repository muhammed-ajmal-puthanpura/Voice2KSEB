import React, { useCallback, useEffect, useMemo, useState } from 'react';
import {
  Download, RefreshCw, Search, Mic, ShieldCheck, ShieldAlert, ChevronRight, Filter,
  CheckCircle2, AlertTriangle, Layers, MapPin, SlidersHorizontal, RotateCcw,
} from 'lucide-react';
import type { IntakeRecord, Lang, MetaData, StatsData, LedgerVerifyData } from '../types';
import { STATUS_META } from '../i18n';
import { api } from '../lib/api';
import { CategoryIcon } from './CategoryIcon';
import { RecordDrawer } from './RecordDrawer';

function timeAgo(iso: string): string {
  const diff = Math.max(0, Date.now() - new Date(iso).getTime());
  const mins = Math.floor(diff / 60000);
  if (mins < 1) return 'Just now';
  if (mins < 60) return `${mins}m ago`;
  const hrs = Math.floor(mins / 60);
  if (hrs < 24) return `${hrs}h ago`;
  const days = Math.floor(hrs / 24);
  return `${days}d ago`;
}

export function ControlRoom({
  lang,
  meta,
  initialOpenId,
  onConsumedInitialOpen,
  onNewVoiceIntake,
  onOpenZeroError,
  toast,
  onLiveCountChange,
}: {
  lang: Lang;
  meta: MetaData;
  initialOpenId?: string | null;
  onConsumedInitialOpen?: () => void;
  onNewVoiceIntake: () => void;
  onOpenZeroError: () => void;
  toast: (msg: string, type?: string) => void;
  onLiveCountChange?: (count: number) => void;
}) {
  const [records, setRecords] = useState<IntakeRecord[]>([]);
  const [stats, setStats] = useState<StatsData | null>(null);
  const [ledger, setLedger] = useState<LedgerVerifyData | null>(null);
  const [loading, setLoading] = useState(true);
  const [verifying, setVerifying] = useState(false);

  const [q, setQ] = useState('');
  const [catFilter, setCatFilter] = useState('all');
  const [statusFilter, setStatusFilter] = useState('all');
  const [sourceFilter, setSourceFilter] = useState('all');
  const [distFilter, setDistFilter] = useState('all');
  const [sortBy, setSortBy] = useState<'newest' | 'priority'>('newest');

  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [selectedRecord, setSelectedRecord] = useState<IntakeRecord | null>(null);
  const [drawerLoading, setDrawerLoading] = useState(false);
  const [confirmReset, setConfirmReset] = useState(false);

  const loadAll = useCallback(async (showSpinner = true) => {
    if (showSpinner) setLoading(true);
    try {
      const [cRes, sRes, lRes] = await Promise.all([
        api.get<{ items: IntakeRecord[] }>('/api/complaints'),
        api.get<StatsData>('/api/stats'),
        api.get<LedgerVerifyData>('/api/ledger/verify'),
      ]);
      setRecords(cRes.items);
      setStats(sRes);
      setLedger(lRes);
      onLiveCountChange?.(sRes.liveCount);
    } catch (e) {
      toast((e as Error).message || 'Could not load control room data.', 'error');
    } finally {
      setLoading(false);
    }
  }, [onLiveCountChange, toast]);

  useEffect(() => {
    loadAll(false);
  }, [loadAll]);

  const openRecord = useCallback(async (id: string) => {
    setSelectedId(id);
    setDrawerLoading(true);
    try {
      const rec = await api.get<IntakeRecord>(`/api/complaints/${encodeURIComponent(id)}`);
      setSelectedRecord(rec);
    } catch (e) {
      toast((e as Error).message || 'Record not found.', 'error');
      setSelectedId(null);
    } finally {
      setDrawerLoading(false);
    }
  }, [toast]);

  useEffect(() => {
    if (initialOpenId) {
      openRecord(initialOpenId);
      onConsumedInitialOpen?.();
    }
  }, [initialOpenId, openRecord, onConsumedInitialOpen]);

  const updateRecord = async (id: string, patch: Record<string, unknown>) => {
    const res = await api.patch<{ complaint: IntakeRecord }>(`/api/complaints/${encodeURIComponent(id)}`, patch);
    setSelectedRecord(res.complaint);
    setRecords((prev) => prev.map((r) => (r.id === res.complaint.id ? { ...r, ...res.complaint, catMeta: res.complaint.catMeta || r.catMeta } : r)));
    try {
      const [s, l] = await Promise.all([api.get<StatsData>('/api/stats'), api.get<LedgerVerifyData>('/api/ledger/verify')]);
      setStats(s);
      setLedger(l);
      onLiveCountChange?.(s.liveCount);
    } catch { /* non-fatal */ }
  };

  const filtered = useMemo(() => {
    const needle = q.trim().toLowerCase();
    const prioWeight = (p: string) => (p === 'P1' ? 1 : p === 'P2' ? 2 : 3);
    const out = records.filter((r) => {
      if (catFilter !== 'all' && r.categoryId !== catFilter) return false;
      if (sourceFilter !== 'all' && r.source !== sourceFilter) return false;
      if (distFilter !== 'all' && r.district !== distFilter && r.entities.district !== distFilter) return false;
      if (statusFilter === 'review_needed') {
        if (!(r.status === 'id_pending' || r.wasOverridden)) return false;
      } else if (statusFilter !== 'all' && r.status !== statusFilter) return false;
      if (needle) {
        const hay = `${r.intakeId} ${r.transcript} ${r.landmark} ${r.district} ${r.officialRef} ${r.entities.consumerNumber || ''} ${r.entities.phone || ''} ${r.catMeta?.nameEn || ''} ${r.catMeta?.nameMl || ''}`.toLowerCase();
        if (!hay.includes(needle)) return false;
      }
      return true;
    });
    return out.sort((a, b) => {
      if (sortBy === 'priority') {
        const pd = prioWeight(a.priority) - prioWeight(b.priority);
        if (pd !== 0) return pd;
      }
      return new Date(b.createdAt).getTime() - new Date(a.createdAt).getTime();
    });
  }, [records, q, catFilter, statusFilter, sourceFilter, distFilter, sortBy]);

  const exportHref = useMemo(() => {
    const params = new URLSearchParams();
    if (catFilter !== 'all') params.set('category', catFilter);
    if (statusFilter !== 'all') params.set('status', statusFilter);
    if (sourceFilter !== 'all') params.set('source', sourceFilter);
    if (distFilter !== 'all') params.set('district', distFilter);
    if (q.trim()) params.set('q', q.trim());
    const qs = params.toString();
    return `/api/export.csv${qs ? `?${qs}` : ''}`;
  }, [catFilter, statusFilter, sourceFilter, distFilter, q]);

  const verifyNow = async () => {
    setVerifying(true);
    try {
      const l = await api.get<LedgerVerifyData>('/api/ledger/verify');
      setLedger(l);
      toast(
        l.intact
          ? `SHA-256 ledger intact — all ${l.totalBlocks} audit blocks re-computed and verified.`
          : 'Ledger integrity warning — see details.',
        l.intact ? 'success' : 'error',
      );
    } catch (e) {
      toast('Verification request failed.', 'error');
    } finally {
      setVerifying(false);
    }
  };

  const maxCatCount = Math.max(1, ...(stats?.byCategory.map((c) => c.count) || [1]));
  const maxDistCount = Math.max(1, ...(stats?.topDistricts.map((d) => d.count) || [1]));

  return (
    <div className="shell control-room-page">
      <div className="cr-header-row">
        <div>
          <div className="eyebrow-row">
            <span className="eyebrow-pill"><Layers size={13} /> Verified intake register</span>
            <span className="eyebrow-muted">Live intakes from this app + clearly tagged demo records</span>
          </div>
          <h1>{lang === 'ml' ? 'പരാതി കൺട്രോൾ റൂം' : 'Intake Control Room'}</h1>
          <p className="cr-sub">Audit classifications, link official KSEB complaint numbers and review every caller-confirmed summary.</p>
        </div>
        <div className="cr-header-actions">
          <button className="btn-outline" onClick={() => loadAll(true)}><RefreshCw size={14} className={loading ? 'spin' : ''} /> Refresh</button>
          <a className="btn-outline" href={exportHref}><Download size={14} /> Export CSV</a>
          <button className="btn-primary" onClick={onNewVoiceIntake}><Mic size={15} /> New voice intake</button>
        </div>
      </div>

      <div className="kpi-grid">
        <div className="kpi-card">
          <div className="kpi-top"><span>Total intakes</span><span className="kpi-icon blue"><Layers size={16} /></span></div>
          <div className="kpi-value">{stats?.total ?? '—'}</div>
          <div className="kpi-foot">{stats ? `${stats.liveCount} live from this app · ${stats.sampleCount} sample` : 'Loading…'}</div>
        </div>
        <button className="kpi-card clickable" onClick={onOpenZeroError} title="See why 100% of saved intakes are caller-confirmed">
          <div className="kpi-top"><span>Caller-confirmed</span><span className="kpi-icon green"><ShieldCheck size={16} /></span></div>
          <div className="kpi-value">{stats ? `${stats.total ? Math.round((stats.confirmedCount / stats.total) * 100) : 100}%` : '—'}</div>
          <div className="kpi-foot">{stats ? `${stats.confirmedCount} of ${stats.total} records carry confirmation` : 'Checking…'}</div>
        </button>
        <div className="kpi-card">
          <div className="kpi-top"><span>Avg. model confidence</span><span className="kpi-icon violet"><CheckCircle2 size={16} /></span></div>
          <div className="kpi-value">{stats ? `${stats.avgConfidence}%` : '—'}</div>
          <div className="kpi-foot">Model signal only — never replaces confirmation</div>
        </div>
        <button
          className={`kpi-card clickable ${statusFilter === 'review_needed' ? 'kpi-active' : ''}`}
          onClick={() => setStatusFilter(statusFilter === 'review_needed' ? 'all' : 'review_needed')}
          title="Filter table to ID-pending or operator-overridden intakes"
        >
          <div className="kpi-top"><span>Needs review</span><span className="kpi-icon amber"><AlertTriangle size={16} /></span></div>
          <div className="kpi-value">{stats?.reviewQueue ?? '—'}</div>
          <div className="kpi-foot">{stats ? `${stats.idPending} waiting for 13-digit ID · click to filter` : '…'}</div>
        </button>
      </div>

      <div className="cr-layout">
        <div className="cr-main-col">
          <div className="ledger-card">
            <div className="filter-bar">
              <div className="search-box">
                <Search size={15} />
                <input
                  value={q}
                  onChange={(e) => setQ(e.target.value)}
                  placeholder="Search intake ID, place, consumer no. or words…"
                />
              </div>
              <div className="filter-selects">
                <select value={catFilter} onChange={(e) => setCatFilter(e.target.value)} aria-label="Filter category">
                  <option value="all">All categories (10)</option>
                  {meta.categories.map((c) => <option key={c.id} value={c.id}>{c.shortEn}</option>)}
                </select>
                <select value={statusFilter} onChange={(e) => setStatusFilter(e.target.value)} aria-label="Filter status">
                  <option value="all">All statuses</option>
                  <option value="verified_intake">Verified · ready</option>
                  <option value="id_pending">ID check pending</option>
                  <option value="review_needed">Needs review (ID / override)</option>
                  <option value="filed_external">Marked filed on KSEB</option>
                  <option value="in_progress">In progress</option>
                  <option value="resolved">Resolved</option>
                </select>
                <select value={distFilter} onChange={(e) => setDistFilter(e.target.value)} aria-label="Filter district">
                  <option value="all">All districts</option>
                  {meta.districts.map((d) => <option key={d.id} value={d.id}>{d.id}</option>)}
                </select>
                <select value={sortBy} onChange={(e) => setSortBy(e.target.value as 'newest' | 'priority')} aria-label="Sort">
                  <option value="newest">Newest first</option>
                  <option value="priority">Priority first (P1→P3)</option>
                </select>
              </div>
            </div>

            <div className="filter-subbar">
              <div className="source-segment">
                {[
                  { id: 'all', label: 'All records' },
                  { id: 'live', label: `Live intakes (${stats?.liveCount ?? 0})` },
                  { id: 'sample', label: `Sample data (${stats?.sampleCount ?? 0})` },
                ].map((s) => (
                  <button key={s.id} className={sourceFilter === s.id ? 'active' : ''} onClick={() => setSourceFilter(s.id)}>
                    {s.label}
                  </button>
                ))}
              </div>
              <span className="result-count">{filtered.length} record{filtered.length === 1 ? '' : 's'} shown</span>
            </div>

            <div className="table-wrap">
              <table className="intake-table">
                <thead>
                  <tr>
                    <th>Intake</th>
                    <th>Category</th>
                    <th>Location</th>
                    <th>Consumer</th>
                    <th>Conf.</th>
                    <th>Status</th>
                    <th />
                  </tr>
                </thead>
                <tbody>
                  {filtered.map((r) => {
                    const cat = meta.categories.find((c) => c.id === r.categoryId);
                    const st = STATUS_META[r.status] || STATUS_META.verified_intake;
                    const cons = r.entities.consumerNumber || '';
                    return (
                      <tr
                        key={r.id}
                        className={`intake-row ${selectedId === r.id ? 'selected' : ''}`}
                        onClick={() => openRecord(r.id)}
                        data-testid={`record-row-${r.intakeId}`}
                      >
                        <td data-label="Intake">
                          <div className="id-cell">
                            <span className="row-ref">{r.intakeId}</span>
                            <div className="id-meta-row">
                              <span className={`src-pill ${r.source === 'sample' ? 'sample' : 'live'}`}>{r.source === 'sample' ? 'Sample' : 'LIVE'}</span>
                              <span className="time-ago">{timeAgo(r.createdAt)}</span>
                            </div>
                          </div>
                        </td>
                        <td data-label="Category">
                          <div className="cat-cell">
                            <span className="cat-dot-ico" style={{ background: cat?.softColor, color: cat?.color }}>
                              {cat && <CategoryIcon id={cat.id} icon={cat.icon} size={15} />}
                            </span>
                            <div>
                              <b>{cat?.shortEn || r.categoryId}</b>
                              <small>{cat?.nameMl}</small>
                            </div>
                            {r.priority === 'P1' && <span className="tiny-p1">P1</span>}
                          </div>
                        </td>
                        <td data-label="Location">
                          <div className="loc-cell">
                            <b>{r.landmark || r.entities.landmark || '—'}</b>
                            <small>{r.district || r.entities.district || 'Unspecified'}</small>
                          </div>
                        </td>
                        <td data-label="Consumer">
                          {cons.length === 13 ? <span className="cons-mono">…{cons.slice(-4)}</span> : <span className="no-cons">{cons ? `${cons.length}d` : 'Not given'}</span>}
                        </td>
                        <td data-label="Conf.">
                          <span className={`conf-mini ${r.confidence >= 85 ? 'high' : 'med'}`}>{r.confidence}%</span>
                        </td>
                        <td data-label="Status">
                          <div className="status-cell-wrap">
                            <span className={`status-pill ${st.cls}`}>{st.en.split(' · ')[0]}</span>
                            {r.wasOverridden && <span className="override-dot" title="Category was changed by caller or operator — check audit log">edit</span>}
                          </div>
                        </td>
                        <td className="chev-cell"><ChevronRight size={16} /></td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
              {!filtered.length && !loading && (
                <div className="empty-table">
                  <Filter size={24} />
                  <p>No intakes match these filters.</p>
                  <button className="text-link-btn" onClick={() => { setQ(''); setCatFilter('all'); setStatusFilter('all'); setSourceFilter('all'); setDistFilter('all'); }}>Reset all filters</button>
                </div>
              )}
            </div>
          </div>
        </div>

        <div className="cr-side-col">
          <div className="side-card ledger-card-dark">
            <div className="ledger-dark-top">
              <ShieldCheck size={20} />
              <div>
                <h3>SHA-256 audit chain</h3>
                <span>Tamper-evident intake history</span>
              </div>
            </div>
            <div className={`chain-badge ${ledger?.intact ? 'ok' : 'warn'}`}>
              {ledger?.intact ? <CheckCircle2 size={14} /> : <ShieldAlert size={14} />}
              <span>{ledger ? (ledger.intact ? 'Chain verified · intact' : 'Chain mismatch detected') : 'Checking…'}</span>
            </div>
            <div className="ledger-stats-row">
              <div><small>Blocks</small><b>{ledger?.totalBlocks ?? '—'}</b></div>
              <div><small>Head hash</small><b className="mono-hash">{ledger?.headHashShort ? `${ledger.headHashShort.slice(0, 10)}…` : '—'}</b></div>
            </div>
            <p className="ledger-dark-copy">Every confirmation, override, reason and status change links to the previous hash — silent edits are impossible to hide.</p>
            <button className="btn-verify-chain" onClick={verifyNow} disabled={verifying}>
              <RefreshCw size={13} className={verifying ? 'spin' : ''} /> {verifying ? 'Recomputing…' : 'Re-verify chain now'}
            </button>
          </div>

          <div className="side-card">
            <div className="side-card-head">
              <h3>By category</h3>
              {catFilter !== 'all' && <button className="text-link-btn small" onClick={() => setCatFilter('all')}>Clear</button>}
            </div>
            <div className="cat-bars">
              {(stats?.byCategory || []).map((c) => (
                <button
                  key={c.id}
                  className={`cat-bar-row ${catFilter === c.id ? 'active' : ''}`}
                  onClick={() => setCatFilter(catFilter === c.id ? 'all' : c.id)}
                  title={`Filter by ${c.nameMl}`}
                >
                  <div className="bar-label-line">
                    <span className="bar-label-dot"><i style={{ background: c.color }} />{c.shortEn}</span>
                    <b>{c.count}</b>
                  </div>
                  <div className="bar-track"><div className="bar-fill" style={{ width: `${Math.max(4, (c.count / maxCatCount) * 100)}%`, background: c.color }} /></div>
                </button>
              ))}
            </div>
          </div>

          <div className="side-card">
            <div className="side-card-head"><h3>Districts</h3><MapPin size={14} /></div>
            <div className="dist-list">
              {(stats?.topDistricts || []).map((d) => (
                <button key={d.district} className={`dist-pill-btn ${distFilter === d.district ? 'active' : ''}`} onClick={() => setDistFilter(distFilter === d.district ? 'all' : d.district)}>
                  <span>{d.district}</span>
                  <span className="dist-mini-track"><i style={{ width: `${(d.count / maxDistCount) * 100}%` }} /></span>
                  <b>{d.count}</b>
                </button>
              ))}
            </div>
          </div>

          <div className="demo-tools-box">
            <span>Demo data tools</span>
            <button className="text-link-btn small" onClick={() => setConfirmReset(true)}><RotateCcw size={12} /> Reset demo dataset</button>
          </div>
        </div>
      </div>

      {selectedId && (
        <RecordDrawer
          record={selectedRecord}
          loading={drawerLoading}
          lang={lang}
          meta={meta}
          onClose={() => { setSelectedId(null); setSelectedRecord(null); }}
          onUpdate={updateRecord}
          toast={toast}
        />
      )}

      {confirmReset && (
        <div className="modal-backdrop" onClick={() => setConfirmReset(false)}>
          <div className="modal-card small-modal" onClick={(e) => e.stopPropagation()}>
            <h3>Reset local dataset?</h3>
            <p className="modal-p">This clears all local intake records and restores the original sample records. The reset itself is recorded in a fresh hash chain.</p>
            <div className="modal-btn-row right-align">
              <button className="btn-outline" onClick={() => setConfirmReset(false)}>Cancel</button>
              <button
                className="btn-danger"
                onClick={async () => {
                  try {
                    await api.post('/api/demo/reset');
                    setConfirmReset(false);
                    setSelectedId(null);
                    setSelectedRecord(null);
                    await loadAll(false);
                    toast('Demo dataset restored.', 'success');
                  } catch (e) {
                    toast((e as Error).message, 'error');
                  }
                }}
              >
                Reset dataset
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
