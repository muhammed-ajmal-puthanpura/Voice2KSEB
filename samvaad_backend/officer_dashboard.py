"""Section Officer Desk HTML (served at GET / and GET /officer).

Self-contained offline UI: inline CSS + inline vanilla JS + inline SVG icons.
No external fonts, stylesheets, scripts or CDNs. Storage access is wrapped in try/catch
so it works even inside sandboxed preview iframes where sessionStorage throws SecurityError.
"""

OFFICER_DASHBOARD_HTML = r"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>KSEB Section Officer Desk</title>
<style>
  :root {
    --bg: #f3f5fa;
    --surface: #ffffff;
    --surface-soft: #f8fafc;
    --border: #e4e8f0;
    --border-strong: #cbd5e1;
    --text: #0f172a;
    --text-2: #334155;
    --muted: #64748b;
    --muted-2: #94a3b8;
    --brand: #1d4ed8;
    --brand-dark: #1e40af;
    --brand-soft: #eff6ff;
    --brand-ring: rgba(37, 99, 235, .14);
    --sidebar-bg: #0b1528;
    --sidebar-panel: #101e38;
    --sidebar-text: #cbd5e1;
    --green: #16a34a;
    --amber: #d97706;
    --red: #dc2626;
    --shadow-sm: 0 1px 2px rgba(15, 23, 42, .04), 0 1px 3px rgba(15, 23, 42, .05);
    --shadow-md: 0 4px 12px rgba(15, 23, 42, .06), 0 2px 4px rgba(15, 23, 42, .04);
    --radius: 12px;
  }

  * { box-sizing: border-box; }
  html, body { margin: 0; padding: 0; }
  body {
    font-family: "Inter", ui-sans-serif, system-ui, -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, "Nirmala UI", "Noto Sans Malayalam", sans-serif;
    background: var(--bg);
    color: var(--text);
    font-size: 14px;
    line-height: 1.45;
    -webkit-font-smoothing: antialiased;
  }
  .ml { font-family: "Nirmala UI", "Noto Sans Malayalam", "Inter", system-ui, "Segoe UI", sans-serif; }
  button { font-family: inherit; cursor: pointer; }
  button:disabled { cursor: not-allowed; opacity: .62; }
  a { color: var(--brand); text-decoration: none; }
  a:hover { text-decoration: underline; }
  .hidden { display: none !important; }
  .mono { font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, "Liberation Mono", monospace; font-size: 12.5px; }
  .num { font-variant-numeric: tabular-nums; }
  .muted { color: var(--muted); }

  svg.ic { display: inline-block; vertical-align: middle; flex-shrink: 0; }

  /* Inputs & buttons */
  .inp {
    width: 100%; height: 38px; padding: 0 12px; font-size: 13.5px; font-family: inherit;
    border: 1px solid var(--border-strong); border-radius: 8px; background: #fff; color: var(--text);
    transition: border-color .15s, box-shadow .15s;
  }
  .inp::placeholder { color: #94a3b8; }
  .inp:focus { outline: none; border-color: #3b82f6; box-shadow: 0 0 0 3px var(--brand-ring); }
  select.inp { cursor: pointer; padding-right: 30px; appearance: none; background-image: url("data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' width='14' height='14' viewBox='0 0 24 24' fill='none' stroke='%2364748b' stroke-width='2' stroke-linecap='round' stroke-linejoin='round'%3E%3Cpath d='m6 9 6 6 6-6'/%3E%3C/svg%3E"); background-repeat: no-repeat; background-position: right 10px center; }
  textarea.inp { height: auto; min-height: 72px; padding: 9px 12px; resize: vertical; line-height: 1.5; }

  .btn {
    display: inline-flex; align-items: center; justify-content: center; gap: 7px;
    height: 38px; padding: 0 15px; border-radius: 8px; border: 1px solid transparent;
    font-size: 13.5px; font-weight: 600; line-height: 1; white-space: nowrap;
    transition: background .14s, border-color .14s, box-shadow .14s, transform .1s;
  }
  .btn:active:not(:disabled) { transform: translateY(1px); }
  .btn-primary { background: var(--brand); color: #fff; box-shadow: 0 1px 2px rgba(29, 78, 216, .28); }
  .btn-primary:hover:not(:disabled) { background: var(--brand-dark); }
  .btn-dark { background: #0f172a; color: #fff; }
  .btn-dark:hover:not(:disabled) { background: #1e293b; }
  .btn-outline { background: #fff; color: var(--text-2); border-color: var(--border-strong); box-shadow: 0 1px 2px rgba(15,23,42,.03); }
  .btn-outline:hover:not(:disabled) { background: #f8fafc; border-color: #94a3b8; color: var(--text); }
  .btn-ghost { background: transparent; color: var(--text-2); }
  .btn-ghost:hover:not(:disabled) { background: #eef2f7; color: var(--text); }
  .btn-soft-blue { background: var(--brand-soft); color: var(--brand); border-color: #dbeafe; }
  .btn-soft-blue:hover:not(:disabled) { background: #dbeafe; }
  .btn-sm { height: 32px; padding: 0 11px; font-size: 12.5px; border-radius: 7px; }
  .btn-xs { height: 27px; padding: 0 9px; font-size: 11.5px; border-radius: 6px; }

  /* ================= LOGIN ================= */
  #loginView {
    min-height: 100vh; display: flex; align-items: center; justify-content: center;
    padding: 32px 18px;
    background: radial-gradient(circle at 15% 20%, #1e3a8a 0%, transparent 45%),
                radial-gradient(circle at 85% 80%, #0e7490 0%, transparent 40%),
                linear-gradient(135deg, #070f22 0%, #0c1b36 100%);
  }
  .login-shell {
    width: 100%; max-width: 1060px; display: grid; grid-template-columns: 1fr;
    background: #fff; border-radius: 22px; overflow: hidden;
    box-shadow: 0 40px 100px rgba(2, 6, 23, .55), 0 0 0 1px rgba(255, 255, 255, .08);
  }
  @media (min-width: 920px) { .login-shell { grid-template-columns: .92fr 1.08fr; } }
  .login-hero {
    position: relative; color: #e2e8f0; padding: 42px 38px;
    background: linear-gradient(165deg, #0f2147 0%, #0b172e 100%);
    display: flex; flex-direction: column; justify-content: space-between; gap: 28px; overflow: hidden;
  }
  .login-hero::before {
    content: ""; position: absolute; inset: 0; pointer-events: none; opacity: .45;
    background-image: radial-gradient(rgba(148, 163, 184, .22) 1px, transparent 1px); background-size: 24px 24px;
    mask-image: linear-gradient(to bottom, rgba(0,0,0,.8), transparent 90%);
  }
  .login-hero > * { position: relative; z-index: 1; }
  .brand-lockup { display: flex; align-items: center; gap: 13px; }
  .brand-mark {
    width: 44px; height: 44px; border-radius: 12px; display: flex; align-items: center; justify-content: center;
    background: linear-gradient(135deg, #2563eb 0%, #06b6d4 100%); color: #fff;
    box-shadow: 0 8px 24px rgba(37, 99, 235, .4);
  }
  .brand-name { font-weight: 800; font-size: 19px; color: #fff; letter-spacing: -.2px; }
  .brand-sub { font-size: 12px; color: #93c5fd; font-weight: 600; letter-spacing: .8px; text-transform: uppercase; margin-top: 1px; }
  .hero-headline { font-size: 29px; line-height: 1.2; font-weight: 800; color: #fff; letter-spacing: -.7px; margin: 22px 0 12px; }
  .hero-desc { color: #94a3b8; font-size: 14px; line-height: 1.65; margin: 0 0 26px; max-width: 360px; }
  .hero-features { list-style: none; margin: 0; padding: 0; display: grid; gap: 14px; }
  .hero-features li { display: flex; align-items: flex-start; gap: 11px; font-size: 13.5px; color: #dbeafe; }
  .hero-features .hf-ic { width: 26px; height: 26px; border-radius: 8px; background: rgba(59, 130, 246, .16); color: #60a5fa; display: flex; align-items: center; justify-content: center; flex-shrink: 0; margin-top: -2px; }
  .hero-disclaimer {
    font-size: 11.5px; color: #94a3b8; background: rgba(15, 23, 42, .45); border: 1px solid rgba(148, 163, 184, .14);
    padding: 10px 12px; border-radius: 10px; line-height: 1.5;
  }
  .hero-disclaimer b { color: #cbd5e1; }

  .login-panel { padding: 38px 38px 28px; background: #fff; }
  .login-panel h2 { margin: 0 0 6px; font-size: 22px; font-weight: 800; color: var(--text); letter-spacing: -.4px; }
  .login-sub { color: var(--muted); font-size: 13.5px; margin: 0 0 22px; }
  .fld-label { display: flex; justify-content: space-between; font-size: 12.5px; font-weight: 600; color: var(--text-2); margin-bottom: 6px; }
  .input-wrap { position: relative; margin-bottom: 14px; }
  .input-wrap > svg { position: absolute; left: 12px; top: 12px; color: #94a3b8; pointer-events: none; }
  .input-wrap .inp { padding-left: 38px; }
  .input-wrap .pass-toggle { position: absolute; right: 6px; top: 5px; height: 28px; width: 30px; border: none; background: transparent; color: #64748b; border-radius: 6px; display: flex; align-items: center; justify-content: center; }
  .input-wrap .pass-toggle:hover { background: #f1f5f9; }
  .pw-input { padding-right: 40px !important; }
  .err-box {
    background: #fef2f2; color: #b91c1c; border: 1px solid #fecaca; padding: 10px 12px;
    border-radius: 8px; font-size: 13px; margin-top: 12px; display: flex; align-items: center; gap: 8px;
  }
  .divider { display: flex; align-items: center; gap: 12px; margin: 24px 0 14px; color: var(--muted); font-size: 11.5px; font-weight: 600; letter-spacing: .6px; text-transform: uppercase; }
  .divider::before, .divider::after { content: ""; flex: 1; height: 1px; background: var(--border); }

  #quickLogins .quick-card {
    text-align: left; background: #fff; border: 1px solid var(--border); border-radius: 11px;
    padding: 11px 13px; width: 100%; transition: all .14s; display: flex; align-items: center; gap: 11px; color: var(--text);
  }
  #quickLogins .quick-card:hover { border-color: #93c5fd; background: #f8fbff; box-shadow: 0 4px 12px rgba(37, 99, 235, .08); transform: translateY(-1px); }
  #quickLogins .quick-card.admin-card { background: linear-gradient(90deg, #eff6ff 0%, #ffffff 100%); border-color: #bfdbfe; margin-bottom: 14px; padding: 12px 14px; }
  #quickLogins .quick-card.admin-card:hover { background: #eff6ff; border-color: #60a5fa; }
  .quick-grid { display: grid; grid-template-columns: repeat(2, 1fr); gap: 8px; }
  @media (max-width: 520px) { .quick-grid { grid-template-columns: 1fr; } .login-panel { padding: 28px 20px 22px; } .login-hero { padding: 30px 24px; } }
  .q-ico { width: 34px; height: 34px; border-radius: 9px; display: flex; align-items: center; justify-content: center; font-weight: 800; font-size: 12px; flex-shrink: 0; }
  .q-title { font-weight: 600; font-size: 12.5px; color: var(--text); line-height: 1.3; }
  .q-sub { font-size: 11px; color: var(--muted); margin-top: 2px; }
  .login-foot { margin-top: 20px; padding-top: 14px; border-top: 1px solid var(--border); display: flex; flex-wrap: wrap; justify-content: space-between; align-items: center; gap: 8px; font-size: 12px; color: var(--muted); }

  /* ================= APP SHELL ================= */
  .app-shell { display: flex; min-height: 100vh; }
  .sidebar {
    width: 256px; background: var(--sidebar-bg); color: var(--sidebar-text);
    position: fixed; inset: 0 auto 0 0; z-index: 40; display: flex; flex-direction: column;
    border-right: 1px solid rgba(255, 255, 255, .05); transition: transform .2s ease;
  }
  .sb-brand { padding: 20px 20px 18px; display: flex; align-items: center; gap: 11px; border-bottom: 1px solid rgba(255, 255, 255, .07); }
  .sb-brand .brand-mark { width: 36px; height: 36px; border-radius: 10px; box-shadow: none; }
  .sb-brand-title { color: #f8fafc; font-weight: 800; font-size: 14.5px; line-height: 1.25; letter-spacing: -.1px; }
  .sb-brand-sub { color: #7dd3fc; font-size: 10.5px; font-weight: 600; text-transform: uppercase; letter-spacing: .7px; margin-top: 2px; }
  .sb-scroll { flex: 1; overflow-y: auto; padding: 14px 12px 18px; }
  .sb-scroll::-webkit-scrollbar { width: 5px; }
  .sb-scroll::-webkit-scrollbar-thumb { background: rgba(255, 255, 255, .12); border-radius: 4px; }
  .sb-group-label { font-size: 10.5px; font-weight: 700; letter-spacing: .9px; text-transform: uppercase; color: #64748b; padding: 16px 11px 7px; }
  .sb-item {
    display: flex; align-items: center; gap: 10px; width: 100%; border: none; background: transparent;
    color: #cbd5e1; padding: 9px 11px; border-radius: 8px; font-size: 13px; font-weight: 500; text-align: left;
    margin-bottom: 2px; transition: background .12s, color .12s;
  }
  .sb-item:hover { background: rgba(255, 255, 255, .06); color: #fff; }
  .sb-item.active { background: rgba(59, 130, 246, .18); color: #fff; font-weight: 600; }
  .sb-item.active svg.ic { color: #60a5fa; }
  .sb-item svg.ic { color: #94a3b8; }
  .sb-badge { margin-left: auto; font-size: 11px; font-weight: 700; padding: 1px 7px; border-radius: 999px; background: rgba(255, 255, 255, .1); color: #e2e8f0; min-width: 20px; text-align: center; }
  .sb-item.active .sb-badge { background: #3b82f6; color: #fff; }
  .sb-badge.amber { background: rgba(245, 158, 11, .2); color: #fcd34d; }
  .sb-office-code { font-size: 10px; font-weight: 700; font-family: ui-monospace, Menlo, monospace; color: #94a3b8; background: rgba(255, 255, 255, .06); padding: 2px 5px; border-radius: 4px; flex-shrink: 0; }
  .sb-item.active .sb-office-code { background: rgba(59, 130, 246, .35); color: #bfdbfe; }
  .sb-myoffice-card { margin: 10px 4px 2px; padding: 12px; border-radius: 10px; background: rgba(255, 255, 255, .045); border: 1px solid rgba(255, 255, 255, .07); }
  .sb-footer { padding: 12px 16px 14px; border-top: 1px solid rgba(255, 255, 255, .07); font-size: 11.5px; color: #94a3b8; }
  .sb-status-row { display: flex; align-items: center; gap: 7px; margin-bottom: 7px; color: #cbd5e1; font-size: 11.5px; }
  .dot-live { width: 7px; height: 7px; border-radius: 50%; background: #22c55e; box-shadow: 0 0 0 3px rgba(34, 197, 94, .18); }
  .sb-footer a { color: #93c5fd; font-size: 11.5px; }

  .main-col { flex: 1; margin-left: 256px; min-width: 0; display: flex; flex-direction: column; }

  /* Topbar */
  .topbar {
    position: sticky; top: 0; z-index: 25; height: 66px; background: rgba(255, 255, 255, .92);
    backdrop-filter: blur(8px); border-bottom: 1px solid var(--border);
    display: flex; align-items: center; justify-content: space-between; padding: 0 28px; gap: 16px;
  }
  .topbar-left { display: flex; align-items: center; gap: 12px; min-width: 0; }
  .crumb-title { font-weight: 700; font-size: 15px; color: var(--text); }
  .crumb-sub { font-size: 12px; color: var(--muted); display: flex; align-items: center; gap: 6px; }
  .topbar-right { display: flex; align-items: center; gap: 9px; }
  .mobile-menu-btn { display: none; }

  .user-chip { display: flex; align-items: center; gap: 9px; padding: 4px 8px 4px 5px; border-radius: 10px; border: 1px solid var(--border); background: #fff; }
  .avatar { display: inline-flex; align-items: center; justify-content: center; border-radius: 50%; font-weight: 700; flex-shrink: 0; }
  .user-meta { line-height: 1.2; }
  .user-name { font-size: 12.5px; font-weight: 600; color: var(--text); }

  /* Page content */
  .content { padding: 24px 28px 48px; max-width: 1520px; width: 100%; margin: 0 auto; }
  .page-head { display: flex; flex-wrap: wrap; justify-content: space-between; align-items: flex-start; gap: 14px; margin-bottom: 20px; }
  .page-title { margin: 0; font-size: 23px; font-weight: 800; letter-spacing: -.45px; color: var(--text); }
  .page-sub { margin: 5px 0 0; color: var(--muted); font-size: 13px; }
  .scope-pills { display: inline-flex; background: #e8edf5; padding: 3px; border-radius: 9px; gap: 3px; }
  .scope-pill { border: none; background: transparent; padding: 6px 12px; border-radius: 7px; font-size: 12.5px; font-weight: 600; color: #475569; display: inline-flex; align-items: center; gap: 6px; transition: all .13s; }
  .scope-pill.active { background: #fff; color: var(--brand); box-shadow: 0 1px 3px rgba(15, 23, 42, .12); }

  /* Stat cards */
  .stats-grid { display: grid; grid-template-columns: repeat(6, minmax(130px, 1fr)); gap: 13px; margin-bottom: 20px; }
  @media (max-width: 1240px) { .stats-grid { grid-template-columns: repeat(3, 1fr); } }
  @media (max-width: 700px) { .stats-grid { grid-template-columns: repeat(2, 1fr); } }
  .stat-card {
    background: #fff; border: 1px solid var(--border); border-radius: var(--radius); padding: 15px 16px;
    text-align: left; box-shadow: var(--shadow-sm); position: relative; transition: all .15s; display: block; width: 100%;
  }
  .stat-card:hover { border-color: #cbd5e1; box-shadow: var(--shadow-md); transform: translateY(-1px); }
  .stat-card.active { border-color: var(--sc, var(--brand)); box-shadow: 0 0 0 3px color-mix(in srgb, var(--sc, var(--brand)) 12%, transparent); }
  .stat-top { display: flex; align-items: center; justify-content: space-between; margin-bottom: 12px; }
  .stat-icon { width: 32px; height: 32px; border-radius: 8px; display: flex; align-items: center; justify-content: center; }
  .stat-dot { font-size: 11px; font-weight: 700; color: var(--muted-2); }
  .stat-val { font-size: 28px; font-weight: 800; letter-spacing: -.8px; color: var(--text); line-height: 1.1; font-variant-numeric: tabular-nums; }
  .stat-lbl { font-size: 12px; color: var(--muted); font-weight: 500; margin-top: 5px; }

  /* Panel */
  .card { background: #fff; border: 1px solid var(--border); border-radius: var(--radius); box-shadow: var(--shadow-sm); overflow: hidden; }
  .card-head { padding: 15px 18px; display: flex; flex-wrap: wrap; align-items: center; justify-content: space-between; gap: 12px; }
  .card-title { font-weight: 700; font-size: 14.5px; color: var(--text); display: flex; align-items: center; gap: 9px; }
  .count-chip { background: #f1f5f9; color: #475569; font-weight: 700; font-size: 11.5px; padding: 2px 8px; border-radius: 999px; }

  .filter-strip { background: #fafbfd; border-top: 1px solid var(--border); border-bottom: 1px solid var(--border); padding: 12px 18px; }
  .filter-row { display: flex; flex-wrap: wrap; align-items: center; gap: 10px; }
  .search-box { position: relative; flex: 1; min-width: 250px; max-width: 540px; }
  .search-box > svg.search-l { position: absolute; left: 12px; top: 11px; color: #94a3b8; pointer-events: none; }
  .search-box .inp { padding-left: 38px; padding-right: 64px; background: #fff; height: 40px; }
  .search-clear { position: absolute; right: 36px; top: 8px; width: 24px; height: 24px; border: none; border-radius: 50%; background: #f1f5f9; color: #64748b; display: flex; align-items: center; justify-content: center; }
  .search-kbd { position: absolute; right: 10px; top: 10px; font-size: 11px; color: #94a3b8; border: 1px solid var(--border); border-radius: 4px; padding: 1px 6px; background: #f8fafc; font-family: monospace; pointer-events: none; }
  .active-chips { display: flex; flex-wrap: wrap; gap: 7px; margin-top: 10px; }
  .f-chip { display: inline-flex; align-items: center; gap: 6px; background: #eff6ff; color: #1d4ed8; border: 1px solid #dbeafe; border-radius: 999px; padding: 3px 10px; font-size: 12px; font-weight: 600; }
  .f-chip button { border: none; background: transparent; color: inherit; padding: 0; display: flex; font-size: 14px; line-height: 1; }

  /* Table */
  .tbl-wrap { overflow-x: auto; }
  table.data { width: 100%; border-collapse: collapse; font-size: 13px; table-layout: fixed; }
  table.data thead th {
    background: #fbfcfe; text-align: left; font-size: 11px; font-weight: 700; text-transform: uppercase;
    letter-spacing: .45px; color: #64748b; padding: 11px 12px; border-bottom: 1px solid var(--border); white-space: nowrap; overflow: hidden;
  }
  table.data tbody td { padding: 12px 12px; border-bottom: 1px solid #f1f5f9; vertical-align: middle; overflow: hidden; }
  .stat-card:focus { outline: none; }
  .stat-card:focus-visible { box-shadow: 0 0 0 3px var(--brand-ring); }
  @media (min-width: 1024px) { #scopeTabs { display: none !important; } }
  tr.data-row { cursor: pointer; transition: background .12s; }
  tr.data-row:hover td { background: #f8fbff; }
  tr.data-row:focus-visible { outline: 2px solid #3b82f6; outline-offset: -2px; }
  tr.data-row:last-child td { border-bottom: none; }
  .ref-id { font-weight: 700; color: var(--brand); font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace; font-size: 12.5px; white-space: nowrap; }
  .caller-cell { display: flex; align-items: center; gap: 10px; }
  .c-name { display: block; width: 100%; font-weight: 600; color: var(--text); font-size: 13px; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
  .c-phone { display: block; width: 100%; color: var(--muted); font-size: 11.5px; margin-top: 1px; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
  .c-cn { display: block; width: 100%; color: #475569; font-size: 11px; margin-top: 2px; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
  .cat-title { display: block; width: 100%; font-weight: 600; color: var(--text); font-size: 12.5px; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
  .cat-desc { display: block; width: 100%; color: var(--muted); font-size: 12px; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; margin-top: 3px; }
  .loc-cell { display: block; width: 100%; color: var(--text-2); font-size: 12.5px; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }

  .pill { display: inline-flex; align-items: center; gap: 6px; padding: 4px 10px; border-radius: 999px; font-size: 11.5px; font-weight: 600; white-space: nowrap; line-height: 1.2; }
  .pill-dot { width: 6px; height: 6px; border-radius: 50%; flex-shrink: 0; }
  .p-registered { background: #eff6ff; color: #1d4ed8; border: 1px solid #dbeafe; }
  .p-registered .pill-dot { background: #3b82f6; }
  .p-assigned { background: #fffbeb; color: #b45309; border: 1px solid #fde68a; }
  .p-assigned .pill-dot { background: #f59e0b; }
  .p-in_progress { background: #fff7ed; color: #c2410c; border: 1px solid #fed7aa; }
  .p-in_progress .pill-dot { background: #f97316; }
  .p-resolved { background: #f0fdf4; color: #15803d; border: 1px solid #bbf7d0; }
  .p-resolved .pill-dot { background: #22c55e; }
  .p-closed { background: #f8fafc; color: #475569; border: 1px solid #e2e8f0; }
  .p-closed .pill-dot { background: #94a3b8; }
  .p-scheduled { background: #eff6ff; color: #1d4ed8; border: 1px solid #dbeafe; }
  .p-scheduled .pill-dot { background: #3b82f6; }
  .p-ongoing { background: #fff7ed; color: #c2410c; border: 1px solid #fed7aa; }
  .p-ongoing .pill-dot { background: #f97316; }
  .p-completed { background: #f0fdf4; color: #15803d; border: 1px solid #bbf7d0; }
  .p-completed .pill-dot { background: #22c55e; }
  .p-cancelled { background: #fef2f2; color: #b91c1c; border: 1px solid #fecaca; }
  .p-cancelled .pill-dot { background: #ef4444; }

  .office-tag { display: inline-flex; align-items: center; gap: 6px; font-size: 12px; color: var(--text-2); font-weight: 500; white-space: nowrap; max-width: 100%; overflow: hidden; }
  .office-tag span.lbl { overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
  .office-dot { width: 7px; height: 7px; border-radius: 2px; flex-shrink: 0; }
  .office-none { display: inline-flex; align-items: center; gap: 5px; font-size: 11.5px; font-weight: 600; color: #b45309; background: #fffbeb; border: 1px dashed #fcd34d; padding: 3px 9px; border-radius: 6px; white-space: nowrap; }

  .tbl-foot { padding: 11px 18px; border-top: 1px solid var(--border); background: #fbfcfe; display: flex; justify-content: space-between; flex-wrap: wrap; gap: 10px; font-size: 12px; color: var(--muted); }

  .empty-box { text-align: center; padding: 54px 20px; }
  .empty-ic { width: 58px; height: 58px; border-radius: 16px; background: #f1f5f9; color: #64748b; display: inline-flex; align-items: center; justify-content: center; margin-bottom: 14px; }
  .empty-title { font-size: 15px; font-weight: 700; color: var(--text); margin-bottom: 5px; }
  .empty-desc { font-size: 13px; color: var(--muted); max-width: 420px; margin: 0 auto 18px; }

  @keyframes shimmer { 0% { background-position: -400px 0; } 100% { background-position: 400px 0; } }
  .skel { height: 13px; border-radius: 6px; background: linear-gradient(90deg, #f1f5f9 25%, #e2e8f0 37%, #f1f5f9 63%); background-size: 800px 100%; animation: shimmer 1.3s infinite; }

  /* ================= SLIDE-OVER DRAWER ================= */
  #modalOverlay {
    position: fixed; inset: 0; background: rgba(15, 23, 42, .42); backdrop-filter: blur(2px);
    display: none; justify-content: flex-end; z-index: 80;
  }
  .drawer {
    width: 100%; max-width: 700px; height: 100%; background: #f8fafc; display: flex; flex-direction: column;
    box-shadow: -20px 0 60px rgba(15, 23, 42, .28); animation: slideIn .2s cubic-bezier(.16, 1, .3, 1);
  }
  @keyframes slideIn { from { transform: translateX(60px); opacity: .6; } to { transform: translateX(0); opacity: 1; } }
  .drawer-head { background: #fff; border-bottom: 1px solid var(--border); padding: 18px 24px 0; }
  .drawer-top-line { display: flex; align-items: flex-start; justify-content: space-between; gap: 12px; }
  .drawer-id { font-size: 20px; font-weight: 800; color: var(--text); letter-spacing: -.4px; font-family: ui-monospace, Menlo, monospace; margin: 0; }
  .drawer-close { width: 32px; height: 32px; border-radius: 8px; border: 1px solid var(--border); background: #fff; color: #475569; display: inline-flex; align-items: center; justify-content: center; }
  .drawer-close:hover { background: #f1f5f9; color: var(--text); }
  .drawer-tabs { display: flex; gap: 20px; margin-top: 14px; }
  .drawer-nav { display: flex; align-items: center; gap: 5px; }
  .dn-btn { width: 30px; height: 30px; border-radius: 7px; border: 1px solid var(--border); background: #fff; color: #475569; display: inline-flex; align-items: center; justify-content: center; }
  .dn-btn:hover:not(:disabled) { background: #f1f5f9; color: var(--text); }
  .dn-pos { font-size: 11.5px; color: var(--muted); padding: 0 4px; font-variant-numeric: tabular-nums; }
  .dtab-btn { background: transparent; border: none; padding: 10px 2px 11px; font-size: 13px; font-weight: 600; color: var(--muted); border-bottom: 2px solid transparent; display: inline-flex; align-items: center; gap: 7px; }
  .dtab-btn.active { color: var(--brand); border-bottom-color: var(--brand); }
  .dtab-btn:hover { color: var(--text); }
  .drawer-body { flex: 1; overflow-y: auto; padding: 20px 24px 36px; }

  .d-card { display: block; background: #fff; border: 1px solid var(--border); border-radius: 11px; padding: 16px 18px; margin-bottom: 14px; box-shadow: 0 1px 2px rgba(15,23,42,.02); }
  .d-card-title { font-size: 12px; font-weight: 700; text-transform: uppercase; letter-spacing: .6px; color: #64748b; margin: 0 0 13px; display: flex; align-items: center; gap: 8px; }
  .kv-grid { display: grid; grid-template-columns: 1fr 1fr; gap: 14px 20px; }
  @media (max-width: 560px) { .kv-grid { grid-template-columns: 1fr; } }
  .kv-k { font-size: 11px; text-transform: uppercase; letter-spacing: .4px; color: var(--muted); font-weight: 600; margin-bottom: 3px; }
  .kv-v { font-size: 13.5px; font-weight: 600; color: var(--text); word-break: break-word; }
  .span-2 { grid-column: 1 / -1; }

  .quote-box { background: #f8fafc; border-left: 3px solid #3b82f6; border-radius: 0 8px 8px 0; padding: 12px 14px; font-size: 14px; line-height: 1.65; color: #1e293b; white-space: pre-wrap; }

  .quick-status-row { display: flex; flex-wrap: wrap; gap: 7px; }
  .form-2 { display: grid; grid-template-columns: 1fr 1fr; gap: 13px; }
  @media (max-width: 560px) { .form-2 { grid-template-columns: 1fr; } }
  .span-full { grid-column: 1 / -1; }
  .form-lbl { display: block; font-size: 12px; font-weight: 600; color: var(--text-2); margin-bottom: 6px; }

  .timeline { list-style: none; margin: 0; padding: 0; position: relative; }
  .tl-item { position: relative; padding: 0 0 18px 28px; }
  .tl-item:last-child { padding-bottom: 2px; }
  .tl-item::before { content: ""; position: absolute; left: 8px; top: 16px; bottom: -2px; width: 2px; background: #e2e8f0; }
  .tl-item:last-child::before { display: none; }
  .tl-dot { position: absolute; left: 1px; top: 3px; width: 16px; height: 16px; border-radius: 50%; background: #fff; border: 3px solid #94a3b8; }
  .tl-item.first .tl-dot { border-color: #2563eb; background: #dbeafe; }
  .tl-head { font-size: 12.5px; font-weight: 600; color: var(--text-2); display: flex; flex-wrap: wrap; align-items: center; gap: 6px; }
  .tl-remark { margin-top: 6px; font-size: 13px; color: #334155; background: #f8fafc; border: 1px solid #f1f5f9; padding: 8px 11px; border-radius: 7px; white-space: pre-wrap; }
  .tl-meta { font-size: 11.5px; color: var(--muted); margin-top: 5px; }

  .rel-item { display: flex; align-items: center; justify-content: space-between; gap: 10px; padding: 9px 11px; border-radius: 8px; border: 1px solid #f1f5f9; background: #fafbfd; margin-bottom: 7px; cursor: pointer; }
  .rel-item:hover { background: var(--brand-soft); border-color: #dbeafe; }

  /* Transcript chat bubbles */
  .call-meta-row { display: grid; grid-template-columns: repeat(auto-fit, minmax(130px, 1fr)); gap: 10px; background: #f8fafc; border-radius: 9px; padding: 12px; border: 1px solid var(--border); margin-bottom: 14px; }
  .cm-k { font-size: 10.5px; color: var(--muted); text-transform: uppercase; letter-spacing: .4px; }
  .cm-v { font-weight: 700; font-size: 13px; color: var(--text); margin-top: 2px; }
  .chat-list { display: flex; flex-direction: column; gap: 12px; }
  .bubble-row { display: flex; gap: 9px; align-items: flex-start; }
  .bubble-row.caller { flex-direction: row-reverse; }
  .b-avatar { width: 28px; height: 28px; border-radius: 50%; display: flex; align-items: center; justify-content: center; flex-shrink: 0; }
  .b-agent .b-avatar { background: #e0e7ff; color: #3730a3; }
  .bubble-row.caller .b-avatar { background: #ccfbf1; color: #0f766e; }
  .bubble-row:not(.caller) .b-avatar { background: #e0e7ff; color: #3730a3; }
  .bubble-wrap { max-width: 82%; }
  .bubble-row.caller .bubble-wrap { display: flex; flex-direction: column; align-items: flex-end; }
  .b-who { font-size: 10.5px; font-weight: 600; color: var(--muted); margin: 0 3px 4px; }
  .b-body { padding: 10px 13px; border-radius: 13px; font-size: 13.5px; line-height: 1.6; word-break: break-word; white-space: pre-wrap; font-family: "Nirmala UI", "Noto Sans Malayalam", system-ui, sans-serif; }
  .b-agent .b-body { background: #fff; border: 1px solid var(--border); color: #1e293b; border-top-left-radius: 4px; }
  .bubble-row.caller .b-body { background: #eaf2ff; color: #0f172a; border-top-right-radius: 4px; }

  .raw-pre { margin: 0; background: #0f172a; color: #e2e8f0; border-radius: 9px; padding: 14px; font-family: ui-monospace, Menlo, Consolas, monospace; font-size: 11.5px; line-height: 1.6; overflow: auto; max-height: 420px; white-space: pre-wrap; word-break: break-word; }

  /* Toasts */
  #toast { position: fixed; top: 18px; right: 20px; z-index: 200; display: flex; flex-direction: column; gap: 9px; pointer-events: none; max-width: min(400px, calc(100vw - 36px)); }
  .toast-msg { pointer-events: auto; display: flex; align-items: center; gap: 10px; background: #0f172a; color: #f8fafc; padding: 12px 15px; border-radius: 10px; box-shadow: 0 12px 32px rgba(15, 23, 42, .28); font-size: 13px; font-weight: 500; animation: toastIn .18s ease; }
  .toast-msg.t-success { border-left: 4px solid #22c55e; }
  .toast-msg.t-error { border-left: 4px solid #ef4444; }
  .toast-msg.t-info { border-left: 4px solid #3b82f6; }
  @keyframes toastIn { from { opacity: 0; transform: translateY(-8px); } to { opacity: 1; transform: translateY(0); } }

  @media (max-width: 1023px) {
    .sidebar { transform: translateX(-100%); box-shadow: 0 0 50px rgba(0,0,0,.3); }
    .sidebar.open { transform: translateX(0); }
    .main-col { margin-left: 0; }
    .mobile-menu-btn { display: inline-flex; }
    .topbar { padding: 0 16px; }
    .content { padding: 20px 16px 40px; }
    .user-meta { display: none; }
  }
  .cons-top-grid { display: grid; grid-template-columns: 1.15fr 1fr; gap: 16px; margin-bottom: 18px; align-items: stretch; }
  .cons-cols { min-width: 0; }
  @media (max-width: 1120px) { .cons-top-grid { grid-template-columns: 1fr; } }
  .cons-pad { padding: 16px 18px; }
  .cons-cheat-card { border: 1px solid #e2e8f0; border-radius: 10px; padding: 12px 13px; margin-bottom: 10px; background: #fbfcfe; }
  .cons-chip {
    display: inline-block; margin: 3px 3px 1px 0; padding: 3px 8px; border-radius: 6px; border: 1px solid #dbeafe;
    background: #eff6ff; color: #1e40af; font-family: ui-monospace, Menlo, Consolas, monospace; font-size: 11.5px; cursor: pointer;
  }
  .cons-chip:hover { background: #dbeafe; }
  .cons-table { width: 100%; border-collapse: collapse; font-size: 12.5px; min-width: 680px; }
  .cons-table thead th { text-align: left; font-size: 11px; text-transform: uppercase; letter-spacing: .5px; color: #64748b; font-weight: 700; padding: 10px 12px; background: #f8fafc; border-top: 1px solid var(--border); border-bottom: 1px solid var(--border); }
  .cons-table tbody td { padding: 10px 12px; border-bottom: 1px solid #f1f5f9; vertical-align: middle; color: #1e293b; }
  .cons-table tbody tr:hover { background: #f8fafc; }
  .cons-pre { background: #0f172a; color: #e2e8f0; padding: 12px; border-radius: 8px; font-size: 11.5px; overflow-x: auto; margin: 10px 0 0; line-height: 1.5; max-height: 260px; }
  .cons-msg-box { background: #f0fdf4; border: 1px solid #bbf7d0; color: #14532d; border-radius: 8px; padding: 11px 13px; font-size: 13px; line-height: 1.55; margin-top: 10px; }
  .cons-code-inline { font-family: ui-monospace, Menlo, Consolas, monospace; font-size: 11.5px; background: #f1f5f9; padding: 1px 5px; border-radius: 4px; }

  @media (max-width: 760px) {
    .topbar { height: auto; min-height: 60px; flex-wrap: nowrap; padding: 10px 12px; gap: 8px; }
    .topbar-left { flex: 1; min-width: 0; gap: 8px; }
    .crumb-title { font-size: 13.5px; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
    .crumb-sub { display: none; }
    .topbar-right { gap: 6px; flex-shrink: 0; }
    .refresh-lbl { display: none; }
    .sim-lbl-full { display: none !important; }
    .sim-lbl-short { display: inline !important; }
    .user-chip { padding: 2px; border: none; background: transparent; }
    #topAvatar { width: 28px !important; height: 28px !important; }
    .page-title { font-size: 20px; }
    .content { padding: 16px 12px 32px; }
    table.data { min-width: 900px; }
    .tbl-wrap { -webkit-overflow-scrolling: touch; }
    #toast { left: 12px; right: 12px; max-width: none; top: 10px; }
    .card-head { padding: 13px 14px; }
    .cons-pad { padding: 12px; }
    .filter-strip { padding: 11px 12px; }
    .filter-row .inp[style*="width:auto"] { flex: 1 1 45%; min-width: 0 !important; width: auto !important; }
    .drawer-head { padding: 14px 16px 0; }
    .drawer-tabs { gap: 14px; }
    .drawer-body { padding: 14px 14px 28px; }
    .d-card { padding: 14px; }
  }

  /* Compact clean dashboard additions */
  .stats-strip { display: flex; flex-wrap: wrap; gap: 6px; padding: 9px 16px; background: #fbfcfe; border-bottom: 1px solid var(--border); }
  .stat-chip-btn { border: 1px solid var(--border); background: #fff; color: #334155; font-size: 12px; font-weight: 600; padding: 4px 11px; border-radius: 999px; cursor: pointer; display: inline-flex; align-items: center; gap: 6px; transition: all .12s; font-family: inherit; }
  .stat-chip-btn:hover { border-color: #93c5fd; color: var(--brand); }
  .stat-chip-btn.active { background: var(--brand); border-color: var(--brand); color: #fff; }
  .stat-chip-n { font-weight: 800; font-variant-numeric: tabular-nums; }
  .cons-collapse { border-top: 1px solid var(--border); background: #fcfdff; }
  .cons-collapse summary { list-style: none; cursor: pointer; padding: 11px 18px; font-size: 13px; font-weight: 600; color: #1e293b; display: flex; align-items: center; justify-content: flex-start; gap: 10px; flex-wrap: wrap; user-select: none; }
  .cons-collapse summary::-webkit-details-marker { display: none; }
  .cons-collapse summary:hover { background: #f1f5f9; }
  .cons-panel-box { display: none; padding: 14px 18px 16px; background: #f8fafc; border-bottom: 1px solid var(--border); }
  .cons-collapse summary::after { content: "+"; font-size: 16px; font-weight: 600; color: #64748b; margin-left: auto; }
  .cons-collapse[open] summary { border-bottom: 1px solid var(--border); background: #f8fafc; }
  .cons-collapse[open] summary::after { content: "−"; }
  .cons-collapse-body { padding: 14px 18px 16px; background: #fff; }
  .cons-ext-card { background: #fff; border: 1px solid var(--border); border-radius: var(--radius); box-shadow: var(--shadow-sm); overflow: hidden; }
  .cons-sub-hint { font-size: 12px; color: #64748b; font-weight: 400; }
</style>
</head>
<body>

<!-- ================= LOGIN SCREEN ================= -->
<div id="loginView">
  <div class="login-shell">
    <div class="login-hero">
      <div>
        <div class="brand-lockup">
          <div class="brand-mark">
            <svg width="24" height="24" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round"><path d="M13 2L4.09 12.35a1 1 0 0 0 .77 1.65H11l-1 8 9.91-11.35a1 1 0 0 0-.77-1.65H13z"/></svg>
          </div>
          <div>
            <div class="brand-name">KSEB Section Officer Desk</div>
            <div class="brand-sub">Complaint Management Portal</div>
          </div>
        </div>
        <h1 class="hero-headline">Complaints from your voice agent, organized by section.</h1>
        <p class="hero-desc">A dedicated workspace for Section Officers and Supervising Officers to find, investigate and resolve electricity complaints arriving from Samvaad calls.</p>
        <ul class="hero-features">
          <li>
            <span class="hf-ic"><svg class="ic" width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M22 16.92v3a2 2 0 0 1-2.18 2 19.79 19.79 0 0 1-8.63-3.07 19.5 19.5 0 0 1-6-6 19.79 19.79 0 0 1-3.07-8.67A2 2 0 0 1 4.11 2h3a2 2 0 0 1 2 1.72 12.84 12.84 0 0 0 .7 2.81 2 2 0 0 1-.45 2.11L8.09 9.91a16 16 0 0 0 6 6l1.27-1.27a2 2 0 0 1 2.11-.45 12.84 12.84 0 0 0 2.81.7A2 2 0 0 1 22 16.92z"/></svg></span>
            <span><b>Live from Samvaad</b> — complaints saved the moment the caller registers them on the call.</span>
          </li>
          <li>
            <span class="hf-ic"><svg class="ic" width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M12 22s8-4 8-10V5l-8-3-8 3v7c0 6 8 10 8 10z"/></svg></span>
            <span><b>Office-level access control</b> — each Section Officer sees their own section office queue.</span>
          </li>
          <li>
            <span class="hf-ic"><svg class="ic" width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><circle cx="12" cy="12" r="10"/><path d="M12 6v6l4 2"/></svg></span>
            <span><b>Full accountability</b> — status history, crew assignment and linked caller transcripts.</span>
          </li>
        </ul>
      </div>
      <div class="hero-disclaimer">
        <b>Prototype environment:</b> Section offices (SEC-01 to SEC-06) and reference numbers (KSEB-10001+) are demo records stored in your local database (<code>is_official_kseb_ticket = 0</code>), not official KSEB WSS tickets.
      </div>
    </div>

    <div class="login-panel">
      <h2>Sign in to your desk</h2>
      <p class="login-sub">Enter your credentials, or use a one-click demo account below.</p>

      <label class="fld-label" for="loginUser">Username</label>
      <div class="input-wrap">
        <svg class="ic" width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M20 21v-2a4 4 0 0 0-4-4H8a4 4 0 0 0-4 4v2"/><circle cx="12" cy="7" r="4"/></svg>
        <input id="loginUser" class="inp" type="text" placeholder="e.g. sec2 or admin" autocomplete="username">
      </div>

      <label class="fld-label" for="loginPass">Password</label>
      <div class="input-wrap">
        <svg class="ic" width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><rect x="3" y="11" width="18" height="11" rx="2" ry="2"/><path d="M7 11V7a5 5 0 0 1 10 0v4"/></svg>
        <input id="loginPass" class="inp pw-input" type="password" placeholder="Enter your password" autocomplete="current-password" onkeydown="if(event.key==='Enter') doLogin()">
        <button type="button" class="pass-toggle" title="Show or hide password" onclick="togglePassVisible()">
          <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M1 12s4-8 11-8 11 8 11 8-4 8-11 8-11-8-11-8z"/><circle cx="12" cy="12" r="3"/></svg>
        </button>
      </div>

      <button id="loginBtn" class="btn btn-primary" style="width:100%;height:40px;margin-top:4px;font-size:14px" onclick="doLogin()">Sign in to dashboard</button>
      <div id="loginErr" class="err-box hidden"></div>

      <div class="divider">One-click demo accounts</div>
      <div id="quickLogins"></div>

      <div class="login-foot">
        <span>Demo passwords: <code>admin</code> → <b>admin123</b> · <code>sec1–sec6</code> → <b>kseb123</b></span>
        <a href="/tester" target="_blank">Raw API Tester ↗</a>
      </div>
    </div>
  </div>
</div>

<!-- ================= APP SCREEN ================= -->
<div id="appView" class="app-shell hidden">
  <aside class="sidebar" id="sidebar">
    <div class="sb-brand">
      <div class="brand-mark">
        <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.3" stroke-linecap="round" stroke-linejoin="round"><path d="M13 2L4.09 12.35a1 1 0 0 0 .77 1.65H11l-1 8 9.91-11.35a1 1 0 0 0-.77-1.65H13z"/></svg>
      </div>
      <div>
        <div class="sb-brand-title">Section Officer Desk</div>
        <div class="sb-brand-sub">KSEB · Demo Console</div>
      </div>
    </div>

    <div class="sb-scroll" id="sidebarNav"></div>

    <div class="sb-footer">
      <div style="display:flex;align-items:center;gap:7px;white-space:nowrap;font-size:11.5px;color:#94a3b8;margin-bottom:5px"><span class="dot-live"></span><span id="sbSyncText">Connected</span><a href="/tester" target="_blank" style="margin-left:auto;color:#cbd5e1;text-decoration:none;white-space:nowrap">API Tester</a></div>
      <div class="muted" style="font-size:10.5px;color:#64748b">Demo records only — not official KSEB WSS</div>
    </div>
  </aside>

  <div class="main-col">
    <header class="topbar">
      <div class="topbar-left">
        <button class="btn btn-outline btn-sm mobile-menu-btn" onclick="toggleSidebar()" title="Menu">
          <svg class="ic" width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round"><path d="M4 6h16M4 12h16M4 18h16"/></svg>
        </button>
        <div>
          <div class="crumb-title" id="crumbTitle">Complaint Queue</div>
          <div class="crumb-sub"><span class="dot-live" style="width:6px;height:6px"></span><span id="lastSyncLabel">Auto-refresh on</span></div>
        </div>
      </div>
      <div class="topbar-right">
        <button class="btn btn-outline btn-sm" onclick="refreshNow(this)" title="Refresh complaints list now">
          <svg id="refreshIcon" class="ic" width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round"><path d="M21 2v6h-6M3 12a9 9 0 0 1 15-6.7L21 8M3 22v-6h6M21 12a9 9 0 0 1-15 6.7L3 16"/></svg>
          <span class="refresh-lbl">Refresh</span>
        </button>
        <div class="user-chip">
          <div id="topAvatar" class="avatar" style="width:30px;height:30px;font-size:11px;background:#dbeafe;color:#1e40af">A</div>
          <div class="user-meta" id="whoAmI">—</div>
          <button class="btn btn-ghost btn-sm" style="padding:0 6px;margin-left:2px" onclick="doLogout()" title="Sign out">
            <svg class="ic" width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M9 21H5a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h4M16 17l5-5-5-5M21 12H9"/></svg>
          </button>
        </div>
      </div>
    </header>

    <main class="content">
      <div class="page-head" style="margin-bottom:14px">
        <div>
          <h1 class="page-title" id="officeTitle">Complaint Queue</h1>
          <p class="page-sub" id="officeSub">Loading workspace…</p>
          <div id="scopeTabs" class="hidden"></div>
        </div>
      </div>

      <div id="complaintsListWrap">
      <div class="card">
        <div class="card-head">
          <div class="card-title">
            <svg class="ic" width="17" height="17" viewBox="0 0 24 24" fill="none" stroke="#475569" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M9 11l3 3L22 4"/><path d="M21 12v7a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h11"/></svg>
            Complaint Queue <span class="count-chip" id="queueCountChip">0</span>
          </div>
          <div style="display:flex;gap:8px;align-items:center">
            <button class="btn btn-outline btn-sm" onclick="exportCsv()" title="Download the currently listed complaints as CSV (opens cleanly in Excel with Malayalam)">
              <svg class="ic" width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4M7 10l5 5 5-5M12 15V3"/></svg>
              Export CSV
            </button>
          </div>
        </div>
        <div id="statsRow" class="stats-strip"></div>

        <div class="filter-strip">
          <div class="filter-row">
            <div class="search-box">
              <svg class="ic search-l" width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round"><circle cx="11" cy="11" r="8"/><path d="m21 21-4.35-4.35"/></svg>
              <input type="text" id="searchInput" class="inp" placeholder="Search ref ID, consumer number, phone or place…" oninput="onSearchInput()">
              <button id="searchClear" class="search-clear hidden" onclick="clearSearch()" title="Clear search">✕</button>
              <span id="searchKbd" class="search-kbd">/</span>
            </div>
            <select id="statusFilter" class="inp" style="display:none" onchange="App.status=this.value; renderNavChrome(); loadList()">
              <option value="">All statuses</option>
              <option value="registered">Registered</option>
              <option value="assigned">Assigned to Staff</option>
              <option value="in_progress">In Progress</option>
              <option value="resolved">Resolved</option>
              <option value="closed">Closed</option>
              <option value="cancelled">Cancelled</option>
            </select>
            <select id="catFilter" class="inp" style="width:auto;min-width:185px;height:40px;max-width:260px" onchange="App.category=this.value; loadList()">
              <option value="">All categories</option>
            </select>
            <button id="resetFiltersBtn" class="btn btn-ghost btn-sm hidden" style="height:38px" onclick="resetFilters()">Clear filters</button>
            <button id="routeUnassignedBtn" class="btn btn-soft-blue btn-sm hidden" style="height:38px" onclick="routeUnassignedNow(this)" title="Automatically place unassigned complaints into matching section offices using consumer number, phone or area">Auto-route Unassigned</button>
          </div>
          <div id="activeChips" class="active-chips hidden"></div>
        </div>

        <div class="tbl-wrap">
          <table class="data">
            <colgroup>
              <col style="width:106px">
              <col style="width:20%">
              <col>
              <col style="width:14%">
              <col style="width:13%">
              <col style="width:112px">
              <col style="width:98px">
            </colgroup>
            <thead>
              <tr>
                <th>Reference</th>
                <th>Caller &amp; Contact</th>
                <th>Issue &amp; Complaint</th>
                <th>Location</th>
                <th>Section Office</th>
                <th>Status</th>
                <th style="text-align:right;padding-right:16px">Received</th>
              </tr>
            </thead>
            <tbody id="rowsBody"></tbody>
          </table>
        </div>

        <div class="tbl-foot">
          <span id="tblFootLeft">Showing 0 complaints</span>
          <span>Click any row to view caller transcript &amp; update status</span>
        </div>
      </div>
      </div><!-- /complaintsListWrap -->

      <div id="consumersViewWrap" class="hidden"></div>
      <div id="maintenanceViewWrap" class="hidden"></div>
    </main>
  </div>
</div>

<!-- ================= SLIDE-OVER DETAIL DRAWER ================= -->
<div id="modalOverlay" onclick="if(event.target===this) closeModal()">
  <div class="drawer" role="dialog" aria-modal="true" aria-label="Complaint details">
    <div class="drawer-head" id="modalHead">
      <div class="drawer-top-line">
        <div style="min-width:0;flex:1;padding-right:8px">
          <h2 class="drawer-id" id="modalTitle">Complaint Details</h2>
          <div class="muted" id="drawerSub" style="font-size:12px;margin-top:4px;white-space:nowrap;overflow:hidden;text-overflow:ellipsis">Loading…</div>
        </div>
        <div style="display:flex;align-items:center;gap:8px">
          <div class="drawer-nav">
            <button class="dn-btn" id="prevBtn" title="Previous complaint in current list" onclick="stepComplaint(-1)"><svg class="ic" width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round"><polyline points="15 18 9 12 15 6"/></svg></button>
            <span class="dn-pos" id="dnPos">—</span>
            <button class="dn-btn" id="nextBtn" title="Next complaint in current list" onclick="stepComplaint(1)"><svg class="ic" width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round"><polyline points="9 18 15 12 9 6"/></svg></button>
          </div>
          <button class="drawer-close" onclick="closeModal()" title="Close (Esc)">
            <svg class="ic" width="17" height="17" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round"><path d="M18 6L6 18M6 6l12 12"/></svg>
          </button>
        </div>
      </div>
      <div class="drawer-tabs" id="drawerTabs"></div>
    </div>
    <div class="drawer-body" id="modalContent">Loading…</div>
  </div>
</div>

<div id="toast"></div>

<script>
/* ================= Constants & Helpers ================= */
var STATUS_LABELS = {
  registered: "Registered",
  assigned: "Assigned",
  in_progress: "In Progress",
  resolved: "Resolved",
  closed: "Closed",
  cancelled: "Cancelled"
};
var STATUS_OPTIONS_LABEL = {
  registered: "Registered (New)",
  assigned: "Assigned to Staff",
  in_progress: "In Progress",
  resolved: "Resolved",
  closed: "Closed",
  cancelled: "Cancelled"
};

var ICONS = {
  layers: '<path d="m12 2 9 5-9 5-9-5 9-5z"/><path d="m3 12 9 5 9-5"/><path d="m3 17 9 5 9-5"/>',
  inbox: '<polyline points="22 12 16 12 14 15 10 15 8 12 2 12"/><path d="M5.45 5.11 2 12v6a2 2 0 0 0 2 2h16a2 2 0 0 0 2-2v-6l-3.45-6.89A2 2 0 0 0 16.76 4H7.24a2 2 0 0 0-1.79 1.11z"/>',
  building: '<rect x="4" y="2" width="16" height="20" rx="2"/><path d="M9 22v-4h6v4"/><path d="M8 6h.01M16 6h.01M12 6h.01M12 10h.01M8 10h.01M16 10h.01"/>',
  shield: '<path d="M12 22s8-4 8-10V5l-8-3-8 3v7c0 6 8 10 8 10z"/>',
  globe: '<circle cx="12" cy="12" r="10"/><path d="M2 12h20"/><path d="M12 2a15.3 15.3 0 0 1 4 10 15.3 15.3 0 0 1-4 10 15.3 15.3 0 0 1-4-10 15.3 15.3 0 0 1 4-10z"/>',
  file: '<path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8z"/><polyline points="14 2 14 8 20 8"/><line x1="16" y1="13" x2="8" y2="13"/><line x1="16" y1="17" x2="8" y2="17"/>',
  clock: '<circle cx="12" cy="12" r="10"/><polyline points="12 6 12 12 16 14"/>',
  calendar: '<rect x="3" y="4" width="18" height="18" rx="2"/><line x1="16" y1="2" x2="16" y2="6"/><line x1="8" y1="2" x2="8" y2="6"/><line x1="3" y1="10" x2="21" y2="10"/>',
  zap: '<polygon points="13 2 3 14 12 14 11 22 21 10 12 10 13 2"/>',
  usercheck: '<path d="M16 21v-2a4 4 0 0 0-4-4H6a4 4 0 0 0-4 4v2"/><circle cx="9" cy="7" r="4"/><polyline points="16 11 18 13 22 9"/>',
  checkcircle: '<path d="M22 11.08V12a10 10 0 1 1-5.93-9.14"/><polyline points="22 4 12 14.01 9 11.01"/>',
  closebox: '<path d="M22 13V6a2 2 0 0 0-2-2H4a2 2 0 0 0-2 2v12c0 1.1.9 2 2 2h8"/><path d="m17 11 5 5m0-5-5 5"/>',
  folder: '<path d="M22 19a2 2 0 0 1-2 2H4a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h5l2 3h9a2 2 0 0 1 2 2z"/>',
  chev: '<polyline points="9 18 15 12 9 6"/>',
  msg: '<path d="M21 15a2 2 0 0 1-2 2H7l-4 4V5a2 2 0 0 1 2-2h14a2 2 0 0 1 2 2z"/>',
  code: '<polyline points="16 18 22 12 16 6"/><polyline points="8 6 2 12 8 18"/>',
  phone: '<path d="M22 16.92v3a2 2 0 0 1-2.18 2 19.79 19.79 0 0 1-8.63-3.07 19.5 19.5 0 0 1-6-6 19.79 19.79 0 0 1-3.07-8.67A2 2 0 0 1 4.11 2h3a2 2 0 0 1 2 1.72 12.84 12.84 0 0 0 .7 2.81 2 2 0 0 1-.45 2.11L8.09 9.91a16 16 0 0 0 6 6l1.27-1.27a2 2 0 0 1 2.11-.45 12.84 12.84 0 0 0 2.81.7A2 2 0 0 1 22 16.92z"/>',
  mic: '<path d="M12 1a3 3 0 0 0-3 3v8a3 3 0 0 0 6 0V4a3 3 0 0 0-3-3z"/><path d="M19 10v2a7 7 0 0 1-14 0v-2M12 19v4"/>',
  pin: '<path d="M21 10c0 7-9 13-9 13s-9-6-9-13a9 9 0 0 1 18 0z"/><circle cx="12" cy="10" r="3"/>',
  info: '<circle cx="12" cy="12" r="10"/><path d="M12 16v-4M12 8h.01"/>',
  lock: '<rect x="3" y="11" width="18" height="11" rx="2"/><path d="M7 11V7a5 5 0 0 1 10 0v4"/>',
  user: '<path d="M20 21v-2a4 4 0 0 0-4-4H8a4 4 0 0 0-4 4v2"/><circle cx="12" cy="7" r="4"/>'
};

function icon(name, size, color) {
  var p = ICONS[name] || ICONS.file;
  var st = color ? ' style="color:' + color + '"' : '';
  return '<svg class="ic" width="' + (size || 16) + '" height="' + (size || 16) + '" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"' + st + '>' + p + '</svg>';
}

var QUICK_ACCOUNTS = [
  { u: "sec1", p: "kseb123", n: 1, name: "Thalassery North", col: "#eff6ff", fg: "#1d4ed8" },
  { u: "sec2", p: "kseb123", n: 2, name: "Thalassery South", col: "#f0fdf4", fg: "#15803d" },
  { u: "sec3", p: "kseb123", n: 3, name: "Tellicherry Seaport", col: "#ecfeff", fg: "#0e7490" },
  { u: "sec4", p: "kseb123", n: 4, name: "Anjarakandy", col: "#fefce8", fg: "#a16207" },
  { u: "sec5", p: "kseb123", n: 5, name: "Pinarayi", col: "#f5f3ff", fg: "#6d28d9" },
  { u: "sec6", p: "kseb123", n: 6, name: "Peravoor", col: "#fdf2f8", fg: "#be185d" }
];

var AVATAR_PALETTE = [
  { bg: "#dbeafe", fg: "#1e40af" },
  { bg: "#dcfce7", fg: "#166534" },
  { bg: "#fef3c7", fg: "#92400e" },
  { bg: "#ede9fe", fg: "#5b21b6" },
  { bg: "#fce7f3", fg: "#9d174d" },
  { bg: "#cffafe", fg: "#155e75" },
  { bg: "#ffedd5", fg: "#9a3412" }
];
var OFFICE_DOTS = ["#2563eb", "#16a34a", "#0891b2", "#ca8a04", "#7c3aed", "#db2777"];

var App = {
  token: "", user: null, offices: [], scope: "office", officeId: "",
  status: "", category: "", q: "", currentRows: [], categoriesCache: [], badges: {},
  view: "complaints"
};
var consState = { items: [], counts: {}, sheet: [], q: "", officeId: "", loaded: false };
var MAINT_STATUS_LABELS = { scheduled: "Scheduled", ongoing: "Ongoing", completed: "Completed", cancelled: "Cancelled" };
var maintState = { items: [], stats: null, q: "", status: "", officeId: "", loaded: false, editingId: "" };
var lastStatusCheckResult = null;
var storeFallback = {};
var searchTimer = null;
var activeComplaintCid = null;
var drawerTab = "overview";
var listReqSeq = 0;

function storeSet(k, v) { storeFallback[k] = v; try { sessionStorage.setItem(k, v); } catch (e) {} }
function storeGet(k) { try { var v = sessionStorage.getItem(k); if (v) return v; } catch (e) {} return storeFallback[k] || ""; }
function storeDel(k) { delete storeFallback[k]; try { sessionStorage.removeItem(k); } catch (e) {} }

function esc(s) {
  return String(s == null ? "" : s).replace(/[&<>"']/g, function (ch) {
    return { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[ch];
  });
}
function safeJs(s) { return esc(String(s == null ? "" : s).replace(/\\/g, "").replace(/'/g, "")); }

function cleanOfficeName(name) {
  return String(name || "").replace(/\s*(Demo\s+)?Section\s*$/i, "").trim();
}
function officeCode(o) {
  if (o && o.code) return o.code;
  var id = o ? o.id : o;
  return id ? ("SEC-" + ("0" + id).slice(-2)) : "SEC";
}
function officeDot(id) {
  var idx = (Number(id) || 1) - 1;
  return OFFICE_DOTS[((idx % OFFICE_DOTS.length) + OFFICE_DOTS.length) % OFFICE_DOTS.length];
}

function avatarInfo(name) {
  var s = String(name || "?").trim();
  var parts = s.split(/\s+/).filter(Boolean);
  var initials = parts.length >= 2 ? (parts[0][0] + parts[1][0]).toUpperCase() : s.slice(0, 2).toUpperCase();
  var h = 0;
  for (var i = 0; i < s.length; i++) h = (h * 31 + s.charCodeAt(i)) >>> 0;
  var pal = AVATAR_PALETTE[h % AVATAR_PALETTE.length];
  return { text: initials || "U", bg: pal.bg, fg: pal.fg };
}

function fmtDate(iso) {
  if (!iso) return "—";
  var d = new Date(iso);
  if (isNaN(d.getTime())) return String(iso);
  return d.toLocaleDateString("en-IN", { day: "2-digit", month: "short" }) + ", " +
    d.toLocaleTimeString("en-IN", { hour: "2-digit", minute: "2-digit", hour12: false });
}
function timeAgo(iso) {
  if (!iso) return "";
  var d = new Date(iso);
  if (isNaN(d.getTime())) return "";
  var diff = Math.max(0, (Date.now() - d.getTime()) / 1000);
  if (diff < 45) return "just now";
  if (diff < 3600) return Math.floor(diff / 60) + "m ago";
  if (diff < 86400) return Math.floor(diff / 3600) + "h ago";
  return Math.floor(diff / 86400) + "d ago";
}

function statusBadge(st, labelOverride) {
  var key = STATUS_LABELS[st] ? st : "registered";
  var lbl = labelOverride || STATUS_LABELS[st] || st || "Unknown";
  return '<span class="pill p-' + esc(key) + '"><span class="pill-dot"></span>' + esc(lbl) + "</span>";
}

function maintBadge(st) {
  var lbl = MAINT_STATUS_LABELS[st] || st || "Scheduled";
  var cls = MAINT_STATUS_LABELS[st] ? st : "scheduled";
  return '<span class="pill p-' + esc(cls) + '"><span class="pill-dot"></span>' + esc(lbl) + "</span>";
}

function toast(msg, kind) {
  var box = document.getElementById("toast");
  box.textContent = "";
  var el = document.createElement("div");
  el.className = "toast-msg t-" + (kind || "info");
  var ico = kind === "error" ? "info" : (kind === "success" ? "checkcircle" : "info");
  el.innerHTML = icon(ico, 17, kind === "error" ? "#f87171" : (kind === "success" ? "#4ade80" : "#60a5fa")) + '<span style="flex:1">' + esc(msg) + "</span>";
  box.appendChild(el);
  setTimeout(function () { if (el.parentNode) el.parentNode.removeChild(el); }, kind === "error" ? 5200 : 3400);
}

async function api(path, method, body, skipAuthRedirect) {
  var headers = { "Accept": "application/json" };
  if (body !== undefined && body !== null) headers["Content-Type"] = "application/json";
  if (App.token) headers["Authorization"] = "Bearer " + App.token;
  var r = await fetch(path, {
    method: method || "GET",
    headers: headers,
    body: body !== undefined && body !== null ? JSON.stringify(body) : undefined,
    cache: "no-store"
  });
  var data = null;
  try { data = await r.json(); } catch (e) { data = { ok: false, error: "Server returned non-JSON response (" + r.status + ")" }; }
  if (r.status === 401 && !skipAuthRedirect && path.indexOf("/api/officer/login") === -1) {
    forceLogin("Your session has expired. Please sign in again.");
    var err0 = new Error(data.error || "Please sign in");
    err0.status = 401;
    throw err0;
  }
  if (!r.ok || data.ok === false) {
    var err = new Error(data.error || ("Request failed (" + r.status + ")"));
    err.status = r.status;
    err.data = data;
    throw err;
  }
  return data;
}

/* ================= Login ================= */
function togglePassVisible() {
  var el = document.getElementById("loginPass");
  el.type = el.type === "password" ? "text" : "password";
}

function renderQuickLogins() {
  var h = '<button type="button" class="quick-card admin-card" onclick="quickLogin(\'admin\',\'admin123\')">' +
    '<div class="q-ico" style="width:38px;height:38px;background:#1d4ed8;color:#fff">' + icon("shield", 19) + '</div>' +
    '<div style="flex:1"><div class="q-title" style="font-size:13.5px">Supervising Officer · All Offices</div>' +
    '<div class="q-sub">All 6 section offices · Cross-office reassignment</div></div>' +
    '<div class="q-sub mono" style="font-weight:700;color:#1d4ed8;background:#dbeafe;padding:3px 8px;border-radius:6px">admin</div></button>';
  h += '<div class="quick-grid">';
  for (var i = 0; i < QUICK_ACCOUNTS.length; i++) {
    var a = QUICK_ACCOUNTS[i];
    var codeNum = ("0" + a.n).slice(-2);
    h += '<button type="button" class="quick-card" onclick="quickLogin(\'' + a.u + '\',\'' + a.p + '\')">' +
      '<div class="q-ico" style="background:' + a.col + ';color:' + a.fg + '">' + codeNum + '</div>' +
      '<div style="min-width:0"><div class="q-title">' + esc(a.name) + '</div>' +
      '<div class="q-sub">Username: <span class="mono" style="font-size:10.5px;color:#475569">' + a.u + '</span></div></div></button>';
  }
  h += '</div>';
  document.getElementById("quickLogins").innerHTML = h;
}

function quickLogin(u, p) {
  document.getElementById("loginUser").value = u;
  document.getElementById("loginPass").value = p;
  doLogin();
}

async function doLogin() {
  var u = document.getElementById("loginUser").value;
  var p = document.getElementById("loginPass").value;
  var errEl = document.getElementById("loginErr");
  var btn = document.getElementById("loginBtn");
  errEl.classList.add("hidden");
  btn.disabled = true;
  var oldTxt = btn.textContent;
  btn.textContent = "Signing you in…";
  try {
    var res = await api("/api/officer/login", "POST", { username: u, password: p }, true);
    App.token = res.token;
    App.user = res.user;
    App.offices = res.offices || [];
    storeSet("officer_token", App.token);
    afterLoginInit();
  } catch (e) {
    errEl.innerHTML = icon("info", 15, "#dc2626") + "<span>" + esc(e.message || "Login failed.") + "</span>";
    errEl.classList.remove("hidden");
  } finally {
    btn.disabled = false;
    btn.textContent = oldTxt;
  }
}

async function doLogout() {
  try { await api("/api/officer/logout", "POST", {}); } catch (e) {}
  storeDel("officer_token");
  forceLogin("");
  toast("You have been signed out.", "info");
}

function forceLogin(msg) {
  App.token = "";
  App.user = null;
  storeDel("officer_token");
  document.getElementById("appView").classList.add("hidden");
  document.getElementById("loginView").classList.remove("hidden");
  closeModal();
  var errEl = document.getElementById("loginErr");
  if (msg) {
    errEl.innerHTML = icon("info", 15, "#dc2626") + "<span>" + esc(msg) + "</span>";
    errEl.classList.remove("hidden");
  } else {
    errEl.classList.add("hidden");
  }
}

function afterLoginInit() {
  var isSuper = App.user && App.user.role === "super_admin";
  App.view = "complaints";
  App.scope = isSuper ? "all" : "office";
  App.officeId = "";
  App.status = "";
  App.category = "";
  App.q = "";
  consState = { items: [], counts: {}, sheet: [], q: "", officeId: "", loaded: false };
  maintState = { items: [], stats: null, q: "", status: "", officeId: "", loaded: false, editingId: "" };
  var tBox = document.getElementById("toast");
  if (tBox) tBox.innerHTML = "";
  applyViewVisibility();
  try {
    fetch("/health", { cache: "no-store" }).then(function (r) { return r.json(); }).then(function (h) {
      if (h && h.db_backend === "mysql") {
        var el = document.getElementById("sbSyncText");
        if (el) el.textContent = "Connected · MySQL";
      } else {
        var el2 = document.getElementById("sbSyncText");
        if (el2) el2.textContent = "Connected · SQLite";
      }
    }).catch(function () {});
  } catch (e) {}
  document.getElementById("searchInput").value = "";
  document.getElementById("statusFilter").value = "";
  document.getElementById("catFilter").innerHTML = '<option value="">All categories</option>';
  document.getElementById("loginView").classList.add("hidden");
  document.getElementById("appView").classList.remove("hidden");

  var dispName = isSuper ? "Supervising Officer" : cleanOfficeName(App.user.section_office_name) || App.user.username;
  document.getElementById("whoAmI").innerHTML = '<div class="user-name">' + esc(dispName) + '</div>';
  var av = avatarInfo(dispName);
  var ta = document.getElementById("topAvatar");
  ta.textContent = av.text;
  ta.style.background = av.bg;
  ta.style.color = av.fg;

  renderPageHeading();
  renderNavChrome();
  loadList();
}

/* ================= Sidebar, Nav & Page Heading ================= */
function renderNavChrome() {
  if (!App.user) return;
  var isSuper = App.user.role === "super_admin";
  var b = App.badges || {};
  var h = "";
  if (isSuper) {
    h += sbBtn("all", "globe", "All Complaints", b.all || 0, false);
    h += sbBtn("unassigned", "inbox", "Unassigned Pool", b.unassigned || 0, true);
    h += '<div class="sb-group-label">Section Offices</div>';
    var offices = App.offices || [];
    for (var i = 0; i < offices.length; i++) {
      var o = offices[i];
      var active = App.view === "complaints" && App.scope === "office" && String(App.officeId) === String(o.id);
      h += '<button class="sb-item' + (active ? ' active' : '') + '" onclick="selectOffice(' + o.id + ')" title="' + esc(o.name) + '">' +
        '<span class="sb-office-code">SEC-' + ("0" + o.id).slice(-2) + '</span>' +
        '<span style="overflow:hidden;text-overflow:ellipsis;white-space:nowrap">' + esc(cleanOfficeName(o.name)) + '</span></button>';
    }
  } else {
    var myName = cleanOfficeName(App.user.section_office_name) || "My Section Office";
    var myActive = App.view === "complaints" && App.scope !== "unassigned";
    h += '<button class="sb-item' + (myActive ? ' active' : '') + '" onclick="selectMyOffice()" title="' + esc(myName) + '">' + icon("building", 16) + '<span>My Section Office</span><span class="sb-badge">' + (b.my_office != null ? b.my_office : "") + '</span></button>';
    h += sbBtn("unassigned", "inbox", "Unassigned Pool", b.unassigned || 0, true);
  }

  var consBadge = (consState && consState.loaded && consState.items) ? consState.items.length : "";
  var maintBadgeN = (maintState && maintState.loaded && maintState.stats) ? ((maintState.stats.scheduled || 0) + (maintState.stats.ongoing || 0)) : "";
  h += '<div style="margin-top:10px;padding-top:8px;border-top:1px solid rgba(255,255,255,.08)">' +
    '<button class="sb-item' + (App.view === "consumers" ? ' active' : '') + '" onclick="openConsumersView()">' + icon("user", 16) +
    '<span>Consumers</span>' + (consBadge !== "" ? '<span class="sb-badge">' + consBadge + '</span>' : '') + '</button>' +
    '<button class="sb-item' + (App.view === "maintenance" ? ' active' : '') + '" onclick="openMaintenanceView()">' + icon("calendar", 16) +
    '<span>Scheduled Maintenance</span>' + (maintBadgeN !== "" ? '<span class="sb-badge">' + maintBadgeN + '</span>' : '') + '</button></div>';

  document.getElementById("sidebarNav").innerHTML = h;
}

function sbBtn(scopeKey, icoName, label, countVal, amber) {
  var active = App.scope === scopeKey && !App.officeId && !(scopeKey === "office");
  if (App.user && App.user.role !== "super_admin" && scopeKey === "unassigned") active = App.scope === "unassigned";
  if (scopeKey === "all") active = App.scope === "all" && !App.officeId;
  if (scopeKey === "unassigned") active = App.scope === "unassigned";
  if (App.view !== "complaints") active = false;
  var onclick = scopeKey === "all" ? "setScope('all')" : "setScope('unassigned')";
  return '<button class="sb-item' + (active ? ' active' : '') + '" onclick="' + onclick + '">' + icon(icoName, 16) +
    '<span>' + esc(label) + '</span>' +
    (countVal !== undefined && countVal !== "" ? '<span class="sb-badge' + (amber && countVal > 0 ? ' amber' : '') + '">' + countVal + '</span>' : "") + '</button>';
}

function renderTabs() {
  if (!App.user) return;
  if (App.view === "maintenance") {
    document.getElementById("scopeTabs").innerHTML = '<div class="scope-pills">' +
      '<button class="scope-pill" onclick="switchToComplaintsView()">Complaints Queue</button>' +
      '<button class="scope-pill active">Scheduled Maintenance</button></div>';
    return;
  }
  if (App.view === "consumers") {
    document.getElementById("scopeTabs").innerHTML = '<div class="scope-pills">' +
      '<button class="scope-pill" onclick="switchToComplaintsView()">Complaints Queue</button>' +
      '<button class="scope-pill active">Consumers &amp; Cheat-Sheet</button></div>';
    return;
  }
  var isSuper = App.user.role === "super_admin";
  var h = '<div class="scope-pills">';
  if (isSuper) {
    h += '<button class="scope-pill' + (App.scope === "all" ? ' active' : '') + '" onclick="setScope(\'all\')">All Section Offices</button>';
    h += '<button class="scope-pill' + (App.scope === "unassigned" ? ' active' : '') + '" onclick="setScope(\'unassigned\')">Unassigned Pool (' + ((App.badges || {}).unassigned || 0) + ')</button>';
  } else {
    h += '<button class="scope-pill' + (App.scope !== "unassigned" ? ' active' : '') + '" onclick="selectMyOffice()">My Section Office</button>';
    h += '<button class="scope-pill' + (App.scope === "unassigned" ? ' active' : '') + '" onclick="setScope(\'unassigned\')">Unassigned Pool (' + ((App.badges || {}).unassigned || 0) + ')</button>';
  }
  h += '<button class="scope-pill" onclick="openConsumersView()">Consumers &amp; Cheat-Sheet</button>';
  h += '<button class="scope-pill" onclick="openMaintenanceView()">Scheduled Maintenance</button>';
  h += '</div>';
  document.getElementById("scopeTabs").innerHTML = h;
}

function applyViewVisibility() {
  var cl = document.getElementById("complaintsListWrap");
  var cv = document.getElementById("consumersViewWrap");
  var mv = document.getElementById("maintenanceViewWrap");
  if (cl) cl.classList.toggle("hidden", App.view !== "complaints");
  if (cv) cv.classList.toggle("hidden", App.view !== "consumers");
  if (mv) mv.classList.toggle("hidden", App.view !== "maintenance");
}

function switchToComplaintsView() {
  App.view = "complaints";
  applyViewVisibility();
  renderPageHeading();
  renderNavChrome();
  renderTabs();
  loadList(true);
}

function setScope(s) {
  App.view = "complaints";
  applyViewVisibility();
  App.scope = s;
  App.officeId = "";
  document.getElementById("sidebar").classList.remove("open");
  renderPageHeading();
  renderNavChrome();
  renderTabs();
  loadList();
}

function selectMyOffice() {
  App.view = "complaints";
  applyViewVisibility();
  App.scope = "office";
  App.officeId = "";
  document.getElementById("sidebar").classList.remove("open");
  renderPageHeading();
  renderNavChrome();
  renderTabs();
  loadList();
}

function selectOffice(id) {
  App.view = "complaints";
  applyViewVisibility();
  App.scope = "office";
  App.officeId = String(id);
  document.getElementById("sidebar").classList.remove("open");
  renderPageHeading();
  renderNavChrome();
  renderTabs();
  loadList();
}

function quickFilterStatus(st) {
  App.view = "complaints";
  applyViewVisibility();
  App.status = st;
  document.getElementById("statusFilter").value = st;
  document.getElementById("sidebar").classList.remove("open");
  renderPageHeading();
  renderNavChrome();
  loadList();
}

function toggleSidebar() {
  document.getElementById("sidebar").classList.toggle("open");
}

function renderPageHeading() {
  if (!App.user) return;
  if (App.view === "maintenance") {
    var isSuperM = App.user.role === "super_admin";
    document.getElementById("officeTitle").textContent = "Scheduled Maintenance";
    document.getElementById("officeSub").textContent = isSuperM
      ? "Planned maintenance and power shutdowns across all section offices."
      : "Planned maintenance for your section office — add, edit or cancel schedules.";
    document.getElementById("crumbTitle").textContent = "Scheduled Maintenance";
    renderTabs();
    return;
  }
  if (App.view === "consumers") {
    var isSuperC = App.user.role === "super_admin";
    document.getElementById("officeTitle").textContent = "Consumers";
    document.getElementById("officeSub").textContent = isSuperC
      ? "Consumer number, name, phone and section office mapping used to route complaints."
      : "Consumers mapped to your section office (read-only).";
    document.getElementById("crumbTitle").textContent = "Consumers";
    renderTabs();
    return;
  }
  var isSuper = App.user.role === "super_admin";
  var title = "", sub = "", crumb = "";
  if (isSuper) {
    if (App.scope === "unassigned") {
      title = "Unassigned Pool";
      sub = "Complaints not yet mapped to a section office — assign them to one of the 6 section offices.";
      crumb = "Unassigned Pool";
    } else if (App.officeId) {
      var found = (App.offices || []).filter(function (x) { return String(x.id) === String(App.officeId); })[0];
      title = found ? cleanOfficeName(found.name) + " Section" : "Section Office";
      sub = found ? ("Areas served: " + found.area_text + "  ·  Filtered to this section office.") : "Filtered to selected section office.";
      crumb = found ? cleanOfficeName(found.name) : "Section Office";
    } else {
      title = "All Section Offices";
      sub = "Overview of complaints across all 6 section offices. Search or filter below to find specific tickets.";
      crumb = "All Complaints";
    }
  } else {
    var myName = cleanOfficeName(App.user.section_office_name) || "My Section Office";
    if (App.scope === "unassigned") {
      title = "Unassigned Pool";
      sub = "Unassigned complaints you can view. Saving an update assigns the complaint to " + myName + ".";
      crumb = "Unassigned Pool";
    } else {
      title = myName;
      sub = "My Section Office (" + App.user.username + ") — complaints assigned to your section office.";
      crumb = "My Section Office";
    }
  }
  document.getElementById("officeTitle").textContent = title;
  document.getElementById("officeSub").textContent = sub;
  document.getElementById("crumbTitle").textContent = crumb;
  renderTabs();
}

/* ================= List & Filters ================= */
function renderSkeletonRows() {
  var h = "";
  for (var i = 0; i < 6; i++) {
    h += '<tr><td><div class="skel" style="width:80px"></div></td>' +
      '<td><div class="skel" style="width:130px;margin-bottom:6px"></div><div class="skel" style="width:90px"></div></td>' +
      '<td><div class="skel" style="width:140px;margin-bottom:6px"></div><div class="skel" style="width:200px"></div></td>' +
      '<td><div class="skel" style="width:120px"></div></td>' +
      '<td><div class="skel" style="width:110px"></div></td>' +
      '<td><div class="skel" style="width:80px;border-radius:99px;height:22px"></div></td>' +
      '<td><div class="skel" style="width:85px;margin-left:auto"></div></td></tr>';
  }
  document.getElementById("rowsBody").innerHTML = h;
}

function onSearchInput() {
  App.q = document.getElementById("searchInput").value;
  document.getElementById("searchClear").classList.toggle("hidden", !App.q);
  document.getElementById("searchKbd").classList.toggle("hidden", !!App.q);
  if (searchTimer) clearTimeout(searchTimer);
  searchTimer = setTimeout(function () { loadList(true); }, 240);
}

function clearSearch() {
  App.q = "";
  document.getElementById("searchInput").value = "";
  document.getElementById("searchClear").classList.add("hidden");
  document.getElementById("searchKbd").classList.remove("hidden");
  loadList();
}

async function routeUnassignedNow(btn) {
  if (btn) btn.disabled = true;
  try {
    var d = await api("/api/officer/route-unassigned", "POST", {});
    toast("Moved " + (d.routed || 0) + " unassigned complaint" + ((d.routed === 1) ? "" : "s") + " to their matching section office" +
      (d.still_unassigned ? (" (" + d.still_unassigned + " still have no matching consumer or area)") : "") + ".", d.routed ? "success" : "info");
    await loadList(true);
  } catch (e) {
    toast("Could not auto-route: " + (e.message || "error"), "error");
  } finally {
    if (btn) btn.disabled = false;
  }
}

function resetFilters() {
  App.q = ""; App.status = ""; App.category = "";
  document.getElementById("searchInput").value = "";
  document.getElementById("statusFilter").value = "";
  document.getElementById("catFilter").value = "";
  document.getElementById("searchClear").classList.add("hidden");
  document.getElementById("searchKbd").classList.remove("hidden");
  loadList();
}

function renderFilterState() {
  var hasF = !!(App.q || App.status || App.category);
  document.getElementById("resetFiltersBtn").classList.toggle("hidden", !hasF);
  var ruBtn = document.getElementById("routeUnassignedBtn");
  if (ruBtn) ruBtn.classList.toggle("hidden", !(App.user && App.user.role === "super_admin" && App.scope === "unassigned"));
  var chips = "";
  if (App.q) chips += '<span class="f-chip">Search: “' + esc(App.q.length > 28 ? App.q.slice(0, 28) + "…" : App.q) + '”<button onclick="clearSearch()">×</button></span>';
  if (App.status) chips += '<span class="f-chip">Status: ' + esc(STATUS_LABELS[App.status] || App.status) + '<button onclick="App.status=\'\';document.getElementById(\'statusFilter\').value=\'\';loadList()">×</button></span>';
  if (App.category) chips += '<span class="f-chip">Category: ' + esc(App.category) + '<button onclick="App.category=\'\';document.getElementById(\'catFilter\').value=\'\';loadList()">×</button></span>';
  var ac = document.getElementById("activeChips");
  ac.innerHTML = chips;
  ac.classList.toggle("hidden", !hasF);
}

async function loadList(silent) {
  if (!App.user) return;
  var seq = ++listReqSeq;
  renderFilterState();
  if (!silent && !App.currentRows.length) renderSkeletonRows();
  try {
    var qs = "?scope=" + encodeURIComponent(App.scope) +
      "&office_id=" + encodeURIComponent(App.officeId || "") +
      "&q=" + encodeURIComponent(App.q || "") +
      "&status=" + encodeURIComponent(App.status || "") +
      "&category=" + encodeURIComponent(App.category || "") + "&limit=300";
    var d = await api("/api/officer/dashboard" + qs, "GET");
    if (seq !== listReqSeq || !App.user) return; // Ignore out-of-order responses

    if (d.offices && d.offices.length) App.offices = d.offices;
    App.badges = d.badges || App.badges;
    App.currentRows = d.complaints || [];
    renderNavChrome();
    renderTabs();

    // Category dropdown (grouped by disposition) preserves selection even when current filter excludes it
    var cats = (d.categories || []).slice();
    if (App.category && cats.indexOf(App.category) === -1) cats.unshift(App.category);
    var ch = '<option value="">All categories</option>';
    var catGroups = d.category_groups || null;
    var groupedSeen = {};
    if (catGroups) {
      var gnames = Object.keys(catGroups);
      for (var gi = 0; gi < gnames.length; gi++) {
        var gcats = catGroups[gnames[gi]] || [];
        if (!gcats.length) continue;
        ch += '<optgroup label="' + esc(gnames[gi]) + '">';
        for (var gc = 0; gc < gcats.length; gc++) {
          groupedSeen[gcats[gc]] = true;
          ch += '<option value="' + esc(gcats[gc]) + '"' + (gcats[gc] === App.category ? ' selected' : '') + '>' + esc(gcats[gc]) + "</option>";
        }
        ch += "</optgroup>";
      }
    }
    for (var c = 0; c < cats.length; c++) {
      if (groupedSeen[cats[c]]) continue;
      ch += '<option value="' + esc(cats[c]) + '"' + (cats[c] === App.category ? ' selected' : '') + '>' + esc(cats[c]) + "</option>";
    }
    document.getElementById("catFilter").innerHTML = ch;

    renderStats(d.stats || {});
    renderRows();

    var now = new Date();
    document.getElementById("lastSyncLabel").textContent = "Synced " + now.toLocaleTimeString("en-IN", { hour12: false }) + " · auto-refresh on";
  } catch (e) {
    if (seq !== listReqSeq) return;
    if (e && e.status === 401) return;
    document.getElementById("rowsBody").innerHTML =
      '<tr><td colspan="7"><div class="empty-box"><div class="empty-ic">' + icon("info", 26) + '</div><div class="empty-title">Could not load complaints</div>' +
      '<p class="empty-desc">' + esc(e.message || "Connection error") + '</p><button class="btn btn-outline btn-sm" onclick="loadList()">Try again</button></div></td></tr>';
  }
}

function renderStats(st) {
  var items = [
    { key: "", label: "All", val: st.total || 0 },
    { key: "registered", label: "Registered", val: st.registered || 0 },
    { key: "assigned", label: "Assigned", val: st.assigned || 0 },
    { key: "in_progress", label: "In Progress", val: st.in_progress || 0 },
    { key: "resolved", label: "Resolved", val: st.resolved || 0 },
    { key: "closed", label: "Closed", val: st.closed || 0 },
    { key: "cancelled", label: "Cancelled", val: st.cancelled || 0 }
  ];
  var h = "";
  for (var i = 0; i < items.length; i++) {
    var it = items[i];
    var act = App.status === it.key;
    h += '<button type="button" class="stat-chip-btn' + (act ? ' active' : '') + '" onclick="setQuickStatus(\'' + it.key + '\')">' +
      esc(it.label) + ' <span class="stat-chip-n">' + it.val + '</span></button>';
  }
  document.getElementById("statsRow").innerHTML = h;
}

function setQuickStatus(k) {
  App.status = k || "";
  var sf = document.getElementById("statusFilter");
  if (sf) sf.value = App.status;
  renderNavChrome();
  loadList(true);
}

function renderRows() {
  var cs = App.currentRows || [];
  document.getElementById("queueCountChip").textContent = cs.length;
  document.getElementById("tblFootLeft").textContent = "Showing " + cs.length + " complaint" + (cs.length === 1 ? "" : "s") + ((App.q || App.status || App.category) ? " (filtered)" : "");

  if (!cs.length) {
    var hasF = !!(App.q || App.status || App.category);
    document.getElementById("rowsBody").innerHTML =
      '<tr><td colspan="7"><div class="empty-box">' +
      '<div class="empty-ic">' + icon(hasF ? "file" : "inbox", 26) + '</div>' +
      '<div class="empty-title">' + (hasF ? "No complaints match your filters" : "No complaints in this view yet") + '</div>' +
      '<p class="empty-desc">' + (hasF ? "Try a different consumer number, phone, name or place — or clear the active filters." : "Complaints registered by your Samvaad agent appear here automatically. You can also simulate a test complaint to preview the workflow.") + '</p>' +
      (hasF ? '<button class="btn btn-outline btn-sm" onclick="resetFilters()">Clear filters</button> ' : '') +
      '<button class="btn btn-soft-blue btn-sm" onclick="simulateComplaint()">+ Simulate Test Complaint</button></div></td></tr>';
    return;
  }

  var h = "";
  for (var i = 0; i < cs.length; i++) {
    var r = cs[i];
    var cidJs = safeJs(r.complaint_id);
    var av = avatarInfo(r.caller_name || r.contact_number || "?");
    var soid = r.section_office_id;
    var officeHtml = soid
      ? '<span class="office-tag" title="' + esc(r.section_office_name) + '"><span class="office-dot" style="background:' + officeDot(soid) + '"></span><span class="lbl">' + esc(cleanOfficeName(r.section_office_name)) + '</span></span>'
      : '<span class="office-none">Unassigned</span>';
    var cnStr = r.consumer_number
      ? ('<span class="c-cn mono" title="Consumer Number: ' + esc(r.consumer_number) + '">' + esc(r.consumer_number) + '</span>')
      : '';
    var descPreview = r.description || r.subcategory || "";
    h += '<tr class="data-row" tabindex="0" onclick="openDetail(\'' + cidJs + '\')" onkeydown="if(event.key===\'Enter\')openDetail(\'' + cidJs + '\')">' +
      '<td><span class="ref-id">' + esc(r.complaint_id) + '</span><div class="muted" style="font-size:10.5px;margin-top:3px">' + esc(timeAgo(r.created_at) || "") + '</div></td>' +
      '<td><div class="caller-cell"><span class="avatar" style="width:30px;height:30px;font-size:10.5px;background:' + av.bg + ';color:' + av.fg + '">' + esc(av.text) + '</span>' +
      '<div style="min-width:0;flex:1;overflow:hidden"><span class="c-name" title="' + esc(r.caller_name || "Caller") + '">' + esc(r.caller_name || "Caller") + '</span>' +
      '<span class="c-phone mono">' + esc(r.contact_number || "No phone") + '</span>' + cnStr + '</div></div></td>' +
      '<td><span class="cat-title" title="' + esc(r.complaint_category) + '">' + esc(r.complaint_category || "General complaint") + '</span>' +
      (descPreview ? '<span class="cat-desc ml" title="' + esc(descPreview) + '">' + esc(descPreview) + '</span>' : '') + '</td>' +
      '<td><span class="loc-cell ml" title="' + esc(r.location || "") + '">' + esc(r.location || "—") + '</span></td>' +
      '<td>' + officeHtml + '</td>' +
      '<td>' + statusBadge(r.status, STATUS_LABELS[r.status] || r.status) + '</td>' +
      '<td style="text-align:right;padding-right:16px;white-space:nowrap"><div style="font-size:11.5px;font-weight:600;color:#334155" class="num">' + esc(fmtDate(r.created_at).split(",")[0] || "") + '</div><div class="muted num" style="font-size:11px">' + esc(fmtDate(r.created_at).split(",")[1] ? fmtDate(r.created_at).split(",")[1].trim() : "") + '</div></td>' +
      '</tr>';
  }
  document.getElementById("rowsBody").innerHTML = h;
}

function refreshNow(btn) {
  var ic = document.getElementById("refreshIcon");
  if (ic) ic.style.animation = "spin .6s linear";
  var done = function () {
    if (ic) ic.style.animation = "";
    toast(App.view === "consumers" ? "Consumer list refreshed." : (App.view === "maintenance" ? "Maintenance list refreshed." : "Complaint list refreshed."), "info");
  };
  if (App.view === "consumers") {
    loadConsumers(true).then(done).catch(done);
  } else if (App.view === "maintenance") {
    loadMaintenance(true).then(done).catch(done);
  } else {
    loadList(true).then(done);
  }
}
setInterval(function () {
  if (!App.user || document.getElementById("appView").classList.contains("hidden")) return;
  if (App.view === "consumers" || App.view === "maintenance") return;
  if (document.getElementById("modalOverlay").style.display === "flex") return;
  if (document.activeElement && document.activeElement.id === "searchInput" && document.activeElement.value !== App.q) return;
  loadList(true);
}, 15000);

function exportCsv() {
  var rows = App.currentRows || [];
  if (!rows.length) { toast("There are no complaints to export in the current view.", "error"); return; }
  var head = ["complaint_id", "consumer_number", "complaint_category", "subcategory", "caller_name", "contact_number", "location", "section_office_name", "status", "assigned_to_name", "created_at"];
  function csvCell(v) { return '"' + String(v == null ? "" : v).replace(/"/g, '""') + '"'; }
  var lines = [head.map(csvCell).join(",")];
  for (var i = 0; i < rows.length; i++) {
    var r = rows[i];
    lines.push(head.map(function (k) { return csvCell(r[k]); }).join(","));
  }
  try {
    var blob = new Blob(["\uFEFF" + lines.join("\r\n")], { type: "text/csv;charset=utf-8;" });
    var url = URL.createObjectURL(blob);
    var a = document.createElement("a");
    a.href = url;
    a.download = "complaints_" + new Date().toISOString().slice(0, 10) + ".csv";
    document.body.appendChild(a);
    a.click();
    document.body.removeChild(a);
    setTimeout(function () { try { URL.revokeObjectURL(url); } catch (e) {} }, 2000);
    toast("Exported " + rows.length + " complaints to CSV.", "success");
  } catch (e) {
    toast("Browser blocked file download in this preview. Try opening the page directly.", "error");
  }
}

async function simulateComplaint() {
  try {
    App.view = "complaints";
    applyViewVisibility();
    var d = await api("/api/officer/demo-sample", "POST", { office_id: App.officeId || 0 });
    toast("Sample complaint " + d.complaint_id + " created" + (d.office_name ? " in " + cleanOfficeName(d.office_name) : "") + ".", "success");
    App.q = "";
    document.getElementById("searchInput").value = "";
    if (App.scope === "unassigned") {
      if (App.user.role === "super_admin") { App.scope = "all"; App.officeId = ""; }
      else { App.scope = "office"; App.officeId = ""; }
      renderPageHeading();
    }
    await loadList(true);
    await openDetail(d.complaint_id);
  } catch (e) {
    toast("Could not create sample complaint: " + e.message, "error");
  }
}

/* ================= Detail Drawer ================= */
var currentDetail = null;

async function openDetail(cid) {
  activeComplaintCid = cid;
  drawerTab = "overview";
  document.getElementById("modalOverlay").style.display = "flex";
  document.body.style.overflow = "hidden";
  document.getElementById("modalTitle").textContent = cid;
  document.getElementById("drawerSub").textContent = "Loading complaint details…";
  updateDrawerNav(cid);
  document.getElementById("drawerTabs").innerHTML = "";
  document.getElementById("modalContent").innerHTML =
    '<div class="d-card"><div class="skel" style="width:40%;height:16px;margin-bottom:14px"></div><div class="skel" style="width:90%;height:42px;margin-bottom:12px"></div><div class="skel" style="width:70%;height:16px"></div></div>' +
    '<div class="d-card"><div class="skel" style="width:50%;height:16px;margin-bottom:14px"></div><div class="skel" style="width:100%;height:110px"></div></div>';
  try {
    var d = await api("/api/officer/complaints/" + encodeURIComponent(cid), "GET");
    if (activeComplaintCid !== cid) return;
    currentDetail = d.complaint;
    renderDetail(d.complaint);
    updateDrawerNav(cid);
  } catch (e) {
    document.getElementById("drawerTabs").innerHTML = "";
    document.getElementById("modalContent").innerHTML =
      '<div class="d-card"><div class="err-box" style="margin:0">' + icon("lock", 16, "#dc2626") + '<span>' + esc(e.message || "Could not open complaint") + '</span></div>' +
      '<div style="margin-top:12px"><button class="btn btn-outline btn-sm" onclick="closeModal()">Close</button></div></div>';
  }
}

function closeModal() {
  document.getElementById("modalOverlay").style.display = "none";
  document.body.style.overflow = "";
  activeComplaintCid = null;
}

function setDrawerTab(t) {
  drawerTab = t;
  var ids = { overview: "dtab-overview", transcript: "dtab-transcript", raw: "dtab-raw" };
  for (var k in ids) {
    if (ids.hasOwnProperty(k)) {
      var el = document.getElementById(ids[k]);
      if (el) el.style.display = (k === t) ? "" : "none";
    }
  }
  renderDrawerTabs();
}

function renderDrawerTabs() {
  if (!currentDetail) return;
  var c = currentDetail;
  var hasTx = !!(c.call_log && (c.call_log.transcript_text || c.call_log.summary));
  var tCount = (c.transcriptCountLabel || (hasTx ? "Transcript ready" : "Call info"));
  document.getElementById("drawerTabs").innerHTML =
    '<button class="dtab-btn' + (drawerTab === "overview" ? ' active' : '') + '" onclick="setDrawerTab(\'overview\')">' + icon("file", 14) + 'Overview &amp; Actions</button>' +
    '<button class="dtab-btn' + (drawerTab === "transcript" ? ' active' : '') + '" onclick="setDrawerTab(\'transcript\')">' + icon("phone", 14) + 'Call Transcript' + (hasTx ? ' <span class="count-chip" style="background:#dcfce7;color:#166534">✓</span>' : '') + '</button>' +
    '<button class="dtab-btn' + (drawerTab === "raw" ? ' active' : '') + '" onclick="setDrawerTab(\'raw\')">' + icon("code", 14) + 'Raw Data</button>';
}

function sectionCard(titleInner, bodyHtml) {
  return '<section class="d-card">' + (titleInner ? '<h3 class="d-card-title">' + titleInner + '</h3>' : '') + bodyHtml + '</section>';
}

function updateDrawerNav(cid) {
  var list = App.currentRows || [];
  var idx = -1;
  for (var i = 0; i < list.length; i++) { if (list[i].complaint_id === cid) { idx = i; break; } }
  var posEl = document.getElementById("dnPos");
  var pb = document.getElementById("prevBtn"), nb = document.getElementById("nextBtn");
  if (idx === -1) {
    posEl.textContent = "";
    pb.disabled = true; nb.disabled = true;
  } else {
    posEl.textContent = (idx + 1) + "/" + list.length;
    pb.disabled = idx <= 0;
    nb.disabled = idx >= list.length - 1;
  }
}

function stepComplaint(delta) {
  var list = App.currentRows || [];
  var cid = currentDetail && currentDetail.complaint_id;
  var idx = -1;
  for (var i = 0; i < list.length; i++) { if (list[i].complaint_id === cid) { idx = i; break; } }
  var nxt = idx + delta;
  if (idx !== -1 && nxt >= 0 && nxt < list.length) openDetail(list[nxt].complaint_id);
}

function renderDetail(c) {
  currentDetail = c;
  document.getElementById("modalTitle").textContent = c.complaint_id;
  document.getElementById("drawerSub").textContent = (c.complaint_category || "Complaint") + (c.location ? " · " + c.location : "");
  updateDrawerNav(c.complaint_id);
  renderDrawerTabs();

  var ov = ""; // Overview pane HTML (built from self-contained <section> blocks)

  ov += sectionCard("", '<div style="display:flex;flex-wrap:wrap;align-items:center;justify-content:space-between;gap:10px">' +
    '<div style="display:flex;align-items:center;gap:10px;flex-wrap:wrap">' + statusBadge(c.status, STATUS_LABELS[c.status] || c.status) +
    '<span class="muted" style="font-size:12px">Received ' + esc(fmtDate(c.created_at)) + '</span></div>' +
    '<span class="muted mono" style="font-size:11px">Demo ref · is_official_kseb_ticket = ' + esc(c.is_official_kseb_ticket) + '</span></div>');

  var kvBody = '<div class="kv-grid">' +
    '<div><div class="kv-k">Consumer Number</div><div class="kv-v">' + (c.consumer_number ? '<span class="mono" style="font-size:13px">' + esc(c.consumer_number) + '</span>' : '<span class="muted" style="font-weight:500">Not given (public / line fault)</span>') + '</div></div>' +
    '<div><div class="kv-k">Complaint Category</div><div class="kv-v">' + esc(c.complaint_category || "—") + '</div></div>' +
    '<div><div class="kv-k">Caller Name</div><div class="kv-v">' + esc(c.caller_name || "Not given") + '</div></div>' +
    '<div><div class="kv-k">Contact Phone</div><div class="kv-v">' + (c.contact_number ? '<span class="mono" style="font-size:13px">' + esc(c.contact_number) + '</span>' : "—") + '</div></div>' +
    (c.subcategory ? '<div class="span-2"><div class="kv-k">Subcategory</div><div class="kv-v">' + esc(c.subcategory) + '</div></div>' : '') +
    '<div class="span-2"><div class="kv-k">Location / Area</div><div class="kv-v ml" style="display:flex;align-items:flex-start;gap:6px">' + icon("pin", 15, "#ef4444") + '<span>' + esc(c.location || "Not provided") + '</span></div></div>' +
    '</div>' +
    '<div style="margin-top:14px"><div class="kv-k" style="margin-bottom:6px">Complaint Description</div><div class="quote-box ml">' + esc(c.description || "No description recorded.") + '</div></div>';
  ov += sectionCard(icon("phone", 14) + 'Caller &amp; Complaint Details', kvBody);

  // Update & assignment form body:
  var formHtml = "";
  if (c.can_update_status === false) {
    formHtml = '<div class="muted" style="font-size:13px">This complaint belongs to another section office. Only the Supervising Officer (admin) can reassign it.</div>';
  } else {
    var autoFlag = (c.section_office_id === null && !c.can_assign_any_office) ? "true" : "false";
    formHtml += '<div style="margin-bottom:14px"><div class="form-lbl">Quick status actions</div><div class="quick-status-row">' +
      quickStatusBtn(c.complaint_id, "registered", "New", c.status, "#3b82f6") +
      quickStatusBtn(c.complaint_id, "assigned", "Assigned", c.status, "#f59e0b") +
      quickStatusBtn(c.complaint_id, "in_progress", "In Progress", c.status, "#f97316") +
      quickStatusBtn(c.complaint_id, "resolved", "Resolved", c.status, "#22c55e") +
      quickStatusBtn(c.complaint_id, "closed", "Closed", c.status, "#64748b") +
      '</div></div>';

    var statusOpts = "";
    for (var sKey in STATUS_OPTIONS_LABEL) {
      if (STATUS_OPTIONS_LABEL.hasOwnProperty(sKey)) {
        statusOpts += '<option value="' + sKey + '"' + (sKey === c.status ? ' selected' : '') + '>' + STATUS_OPTIONS_LABEL[sKey] + '</option>';
      }
    }
    var officeField = "";
    if (c.can_assign_any_office) {
      var offOpts = '<option value="0"' + (c.section_office_id ? "" : " selected") + '>Unassigned (No section)</option>';
      for (var oi = 0; oi < App.offices.length; oi++) {
        var oo = App.offices[oi];
        offOpts += '<option value="' + oo.id + '"' + (Number(c.section_office_id) === Number(oo.id) ? " selected" : "") + ">" + esc(officeCode(oo)) + " · " + esc(cleanOfficeName(oo.name)) + "</option>";
      }
      officeField = '<div><label class="form-lbl" for="mOffice">Section Office Assignment</label><select id="mOffice" class="inp">' + offOpts + '</select></div>';
    } else {
      var targetName = c.section_office_id ? cleanOfficeName(c.section_office_name) : (cleanOfficeName(App.user.section_office_name) + " (auto on save)");
      officeField = '<div><label class="form-lbl">Section Office</label><input type="text" class="inp" value="' + esc(targetName) + '" disabled></div>';
    }

    formHtml += '<div class="form-2">' +
      '<div><label class="form-lbl" for="mStatus">Status</label><select id="mStatus" class="inp">' + statusOpts + '</select></div>' +
      officeField +
      '<div class="span-2"><label class="form-lbl" for="mStaff">Handled By (Office Staff / Team Note — optional)</label>' +
      '<input id="mStaff" type="text" class="inp" value="' + esc(c.assigned_to_name || "") + '" placeholder="e.g. Office clerk / duty team note (optional)"></div>' +
      '<div class="span-2"><label class="form-lbl" for="mRemark">Officer Remark / Action Note</label>' +
      '<input id="mRemark" type="text" class="inp" placeholder="e.g. Visited site, inspected feeder, issue resolved…" onkeydown="if(event.key===\'Enter\')saveDetailUpdate(\'' + safeJs(c.complaint_id) + '\', ' + autoFlag + ')"></div>' +
      '<div class="span-2" style="display:flex;align-items:center;justify-content:space-between;flex-wrap:wrap;gap:8px">' +
      '<span class="muted" style="font-size:11.5px">Changes are recorded in History with your username.</span>' +
      '<button id="mSaveBtn" class="btn btn-primary" onclick="saveDetailUpdate(\'' + safeJs(c.complaint_id) + '\', ' + autoFlag + ')">Save Update</button></div>' +
      '</div>';
  }
  ov += sectionCard(icon("zap", 14) + 'Update Status &amp; Assignment', formHtml);

  // Section office & staff summary card:
  var crewBody = '<div class="kv-grid">' +
    '<div><div class="kv-k">Current Section Office</div><div class="kv-v">' + (c.section_office_id ? esc(cleanOfficeName(c.section_office_name)) : '<span style="color:#b45309">Unassigned</span>') + '</div></div>' +
    '<div><div class="kv-k">Handled By (Note)</div><div class="kv-v">' + esc(c.assigned_to_name || "—") + '</div></div>' +
    (c.remarks ? '<div class="span-2"><div class="kv-k">Latest Remarks</div><div class="kv-v" style="font-weight:500;white-space:pre-wrap">' + esc(c.remarks) + '</div></div>' : "") +
    '</div>';
  ov += sectionCard(icon("building", 14) + 'Current Assignment', crewBody);

  // Linked call quick summary card:
  var callSummaryTxt = c.call_log
    ? ("Transcript recorded · " + (c.call_log.duration_seconds != null ? Math.round(c.call_log.duration_seconds) + "s duration" : "webhook received"))
    : (c.call_id ? ("Waiting for post-call webhook · ID " + esc(c.call_id)) : "No call ID linked on this complaint");
  ov += sectionCard(icon("phone", 14) + 'Caller Call Transcript',
    '<div style="display:flex;align-items:center;justify-content:space-between;gap:10px;flex-wrap:wrap">' +
    '<div style="font-weight:600;font-size:13px;color:var(--text)">' + callSummaryTxt + '</div>' +
    '<button class="btn btn-outline btn-sm" onclick="setDrawerTab(\'transcript\')">View Transcript →</button></div>');

  // Related complaints:
  if (c.related && c.related.length) {
    var relHtml = "";
    for (var ri = 0; ri < c.related.length; ri++) {
      var rr = c.related[ri];
      relHtml += '<div class="rel-item" onclick="openDetail(\'' + safeJs(rr.complaint_id) + '\')">' +
        '<div><span class="ref-id">' + esc(rr.complaint_id) + '</span> <span style="font-weight:600;font-size:12.5px;margin-left:4px">' + esc(rr.complaint_category || "") + '</span><div class="muted" style="font-size:11.5px;margin-top:2px">' + esc(fmtDate(rr.created_at)) + '</div></div>' +
        '<div style="display:flex;align-items:center;gap:6px">' + statusBadge(rr.status, STATUS_LABELS[rr.status] || rr.status) + icon("chev", 14, "#94a3b8") + '</div></div>';
    }
    ov += sectionCard(icon("layers", 14) + 'Other Complaints from Same Consumer / Phone', relHtml);
  }

  // History card:
  var histHtml = "";
  if (!c.history || !c.history.length) {
    histHtml = '<div class="muted" style="font-size:13px">No officer updates recorded yet. Initial status is Registered.</div>';
  } else {
    var itemsHtml = "";
    for (var hi = 0; hi < c.history.length; hi++) {
      var hh = c.history[hi];
      var officeChanged = hh.old_office_name !== hh.new_office_name && (hh.old_office_name || hh.new_office_name);
      itemsHtml += '<li class="tl-item' + (hi === 0 ? " first" : "") + '"><div class="tl-dot"></div>' +
        '<div class="tl-head">' + (hh.old_status && hh.old_status !== hh.new_status ? '<span class="muted" style="font-weight:500">' + esc(STATUS_LABELS[hh.old_status] || hh.old_status) + '</span> → ' : '') +
        '<b>' + esc(STATUS_LABELS[hh.new_status] || hh.new_status) + '</b></div>' +
        (officeChanged ? '<div class="muted" style="font-size:12px;margin-top:3px">Section office: <b>' + esc(hh.old_office_name || "Unassigned") + '</b> → <b>' + esc(hh.new_office_name || "Unassigned") + '</b></div>' : "") +
        (hh.remark ? '<div class="tl-remark">“' + esc(hh.remark) + '”</div>' : "") +
        '<div class="tl-meta">' + esc(hh.changed_by) + ' · ' + esc(fmtDate(hh.created_at)) + '</div></li>';
    }
    histHtml = '<ul class="timeline">' + itemsHtml + '</ul>';
  }
  ov += sectionCard(icon("clock", 14) + 'Status &amp; Assignment History', histHtml);

  var txHtml = renderTranscriptPane(c);
  var rawHtml = sectionCard("", '<div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:12px"><h3 class="d-card-title" style="margin:0">' + icon("code", 14) + 'Exact JSON received from Samvaad</h3>' +
    '<button class="btn btn-outline btn-xs" onclick="copyRawJson()">Copy JSON</button></div>' +
    '<pre class="raw-pre" id="rawJsonPre">' + esc(JSON.stringify(c.raw || {}, null, 2)) + '</pre>');

  var allHtml =
    '<div id="dtab-overview" style="display:' + (drawerTab === "overview" ? "" : "none") + '">' + ov + '</div>' +
    '<div id="dtab-transcript" style="display:' + (drawerTab === "transcript" ? "" : "none") + '">' + txHtml + '</div>' +
    '<div id="dtab-raw" style="display:' + (drawerTab === "raw" ? "" : "none") + '">' + rawHtml + '</div>';

  document.getElementById("modalContent").innerHTML = allHtml;
}

function quickStatusBtn(cid, st, label, current, dotCol) {
  if (current === st) return '<span class="btn btn-xs btn-soft-blue" style="cursor:default">' + esc(label) + '</span>';
  return '<button class="btn btn-xs btn-outline" onclick="quickSetStatus(\'' + safeJs(cid) + '\',\'' + st + '\')">' +
    '<span style="width:6px;height:6px;border-radius:50%;background:' + dotCol + ';display:inline-block"></span>' + esc(label) + '</button>';
}

function renderTranscriptPane(c) {
  var h = '<section class="d-card"><h3 class="d-card-title">' + icon("mic", 14) + 'Samvaad Voice Call &amp; Caller Transcript</h3>';
  var cl = c.call_log;
  if (cl) {
    h += '<div class="call-meta-row">' +
      '<div><div class="cm-k">Caller Phone</div><div class="cm-v mono">' + esc(cl.phone_number || c.contact_number || "—") + '</div></div>' +
      '<div><div class="cm-k">Duration</div><div class="cm-v">' + (cl.duration_seconds != null ? esc(cl.duration_seconds) + " sec" : "—") + '</div></div>' +
      '<div><div class="cm-k">Call Status</div><div class="cm-v">' + esc(cl.call_status || "Completed") + '</div></div>' +
      '<div><div class="cm-k">Log Received</div><div class="cm-v">' + esc(fmtDate(cl.received_at)) + '</div></div></div>';

    if (cl.recording_url) {
      h += '<div style="margin-bottom:14px"><a class="btn btn-outline btn-sm" href="' + esc(cl.recording_url) + '" target="_blank" rel="noopener noreferrer">' + icon("phone", 13) + 'Open Call Recording ↗</a></div>';
    }
    if (cl.summary) {
      h += '<div style="margin-bottom:14px"><div class="kv-k" style="margin-bottom:5px">AI Call Summary</div><div class="quote-box ml">' + esc(cl.summary) + '</div></div>';
    }
    if (cl.transcript_text) {
      h += '<div class="kv-k" style="margin-bottom:10px">Conversation Transcript</div><div class="chat-list">' + renderChatBubbles(cl.transcript_text) + '</div>';
    } else if (!cl.summary) {
      h += '<div class="muted" style="font-size:13px">Call webhook log is linked and saved in SQLite, but no transcript field was found inside it. Check Raw Data for the exact JSON.</div>';
    }
  } else if (c.call_id) {
    h += '<div class="empty-box" style="padding:30px 12px"><div class="empty-ic">' + icon("phone", 24) + '</div><div class="empty-title">Call transcript not arrived yet</div>' +
      '<p class="empty-desc">Complaint was saved with call ID <code class="mono">' + esc(c.call_id) + '</code>. Samvaad sends post-call transcripts via <code class="mono">POST /webhook/call-logs</code> after the caller hangs up.</p></div>';
  } else {
    h += '<div class="empty-box" style="padding:30px 12px"><div class="empty-ic">' + icon("phone", 24) + '</div><div class="empty-title">No call ID linked</div>' +
      '<p class="empty-desc">To see caller conversations automatically, add a tool parameter <code class="mono">call_id</code> in your Samvaad complaint tool mapped to the call ID variable.</p></div>';
  }
  h += "</section>";
  return h;
}

function renderChatBubbles(text) {
  var lines = String(text || "").split(/\r?\n/).filter(function (l) { return l.trim(); });
  if (!lines.length) return '<div class="muted">Empty transcript.</div>';
  var h = "";
  for (var i = 0; i < lines.length; i++) {
    var line = lines[i];
    var who = "", body = line, role = "agent";
    var m = line.match(/^\s*([^\s:：]{1,22})[:：]\s*([\s\S]*)$/);
    if (m) {
      who = m[1];
      body = m[2];
      var wl = who.toLowerCase();
      if (wl.indexOf("user") !== -1 || wl.indexOf("caller") !== -1 || wl.indexOf("customer") !== -1 || wl.indexOf("human") !== -1) role = "caller";
      else role = "agent";
    } else {
      role = i % 2 === 0 ? "agent" : "caller";
    }
    var wlbl = who.toLowerCase();
    var niceCaller = (who && wlbl !== "user") ? ("Caller (" + who + ")") : "Caller";
    var label = role === "caller" ? niceCaller : "Samvaad Voice Agent";
    var avInner = role === "caller" ? icon("user", 14) : icon("mic", 14);
    h += '<div class="bubble-row' + (role === "caller" ? " caller" : " b-agent") + '">' +
      '<div class="b-avatar">' + avInner + '</div>' +
      '<div class="bubble-wrap"><div class="b-who">' + esc(label) + '</div>' +
      '<div class="b-body ml">' + esc(body) + '</div></div></div>';
  }
  return h;
}

async function saveDetailUpdate(cid, autoClaim) {
  var body = {
    status: document.getElementById("mStatus").value,
    assigned_to_name: document.getElementById("mStaff").value,
    remark: document.getElementById("mRemark").value
  };
  var offSel = document.getElementById("mOffice");
  if (offSel) body.section_office_id = Number(offSel.value);
  if (autoClaim && App.user && App.user.section_office_id) body.section_office_id = App.user.section_office_id;

  var btn = document.getElementById("mSaveBtn");
  if (btn) { btn.disabled = true; btn.textContent = "Saving…"; }
  try {
    await api("/api/officer/complaints/" + encodeURIComponent(cid) + "/update", "POST", body);
    toast("Saved changes for " + cid + ".", "success");
    await openDetail(cid);
    await loadList(true);
  } catch (e) {
    toast("Could not save: " + e.message, "error");
    if (btn) { btn.disabled = false; btn.textContent = "Save Update"; }
  }
}

async function quickSetStatus(cid, st) {
  try {
    await api("/api/officer/complaints/" + encodeURIComponent(cid) + "/update", "POST", { status: st });
    toast(cid + " marked as " + (STATUS_LABELS[st] || st) + ".", "success");
    await openDetail(cid);
    await loadList(true);
  } catch (e) {
    toast("Could not update status: " + e.message, "error");
  }
}

function copyRawJson(btn) {
  try {
    var txt = document.getElementById("rawJsonPre").textContent;
    if (navigator.clipboard && navigator.clipboard.writeText) {
      navigator.clipboard.writeText(txt).then(function () { toast("Raw JSON copied to clipboard.", "success"); }).catch(function () { toast("Clipboard permission denied by browser.", "error"); });
    } else {
      toast("Clipboard API not available in this browser.", "error");
    }
  } catch (e) {}
}

/* ================= Consumers Master & Cheat-Sheet View ================= */
function openConsumersView() {
  if (!App.user) return;
  App.view = "consumers";
  document.getElementById("sidebar").classList.remove("open");
  applyViewVisibility();
  renderPageHeading();
  renderNavChrome();
  renderTabs();
  renderConsumersView();
  loadConsumers();
}

function renderConsumersView() {
  var wrap = document.getElementById("consumersViewWrap");
  if (!wrap || !App.user) return;
  var isSuper = App.user.role === "super_admin";
  var offices = App.offices || [];
  var offOpts = '<option value="">All 6 section offices</option>';
  for (var i = 0; i < offices.length; i++) {
    var o = offices[i];
    offOpts += '<option value="' + o.id + '"' + (String(consState.officeId) === String(o.id) ? " selected" : "") + '>' + esc(officeCode(o)) + ' - ' + esc(cleanOfficeName(o.name)) + '</option>';
  }
  var addOffOpts = "";
  for (var k = 0; k < offices.length; k++) {
    var offk = offices[k];
    addOffOpts += '<option value="' + offk.id + '">' + esc(officeCode(offk)) + ' — ' + esc(cleanOfficeName(offk.name)) + '</option>';
  }

  var h = '<div class="card" style="margin-bottom:16px">';
  h += '<div class="card-head" style="padding:12px 16px">' +
    '<div class="card-title">Consumer Master <span class="count-chip" id="consCountChip">0</span></div>' +
    '<div style="display:flex;gap:8px;flex-wrap:wrap;align-items:center">' +
      (isSuper
        ? '<button class="btn btn-primary btn-sm" onclick="focusConsumerForm()">+ Add Consumer</button>' +
          '<button class="btn btn-outline btn-sm" onclick="openConsumerCsvPanel()">Import CSV</button>'
        : '') +
      '<button class="btn btn-outline btn-sm" onclick="exportConsumersCsv()">Export CSV</button>' +
    '</div></div>';

  if (isSuper) {
    h += '<div id="consFormPanel" class="cons-panel-box">' +
        '<div class="form-2" style="max-width:760px">' +
          '<div><label class="form-lbl" for="c_add_num">Consumer Number *</label>' +
          '<input id="c_add_num" class="inp mono" placeholder="e.g. 601234567890"></div>' +
          '<div><label class="form-lbl" for="c_add_name">Consumer Name</label>' +
          '<input id="c_add_name" class="inp" placeholder="e.g. Suresh Kumar"></div>' +
          '<div><label class="form-lbl" for="c_add_office">Section Office *</label>' +
          '<select id="c_add_office" class="inp">' + addOffOpts + '</select></div>' +
          '<div><label class="form-lbl" for="c_add_area">Area / Locality</label>' +
          '<input id="c_add_area" class="inp" placeholder="e.g. Logeshwaram"></div>' +
          '<div><label class="form-lbl" for="c_add_phone">Phone Number</label>' +
          '<input id="c_add_phone" class="inp mono" placeholder="e.g. 9847012345"></div>' +
        '</div>' +
        '<div style="margin-top:12px;display:flex;align-items:center;gap:10px">' +
          '<button class="btn btn-primary btn-sm" id="c_add_btn" style="height:36px" onclick="saveConsumerForm()">Save Consumer</button>' +
          '<button class="btn btn-ghost btn-sm" onclick="closeConsumerFormPanel()">Cancel</button>' +
        '</div>' +
        '<div id="consFormMsg" style="margin-top:10px"></div>' +
      '</div>';

    h += '<div id="consCsvPanel" class="cons-panel-box">' +
        '<div style="font-size:12px;color:#475569;margin-bottom:10px">' +
          'CSV columns: <code class="cons-code-inline">consumer_number,consumer_name,section_office_id,area,phone</code> (consumer number and section office 1–6 required).' +
        '</div>' +
        '<div style="display:flex;align-items:center;gap:8px;flex-wrap:wrap;margin-bottom:8px">' +
          '<input type="file" id="consumerCsvFile" accept=".csv,text/csv" class="inp" style="height:auto;padding:6px;font-size:12px;max-width:320px;flex:1;background:#fff">' +
          '<button class="btn btn-primary btn-sm" onclick="uploadConsumerCsvFile()">Upload CSV</button>' +
          '<button class="btn btn-outline btn-sm" style="background:#fff" onclick="downloadConsumerTemplate()">Template</button>' +
          '<button class="btn btn-ghost btn-sm" onclick="closeConsumerCsvPanel()">Close</button>' +
        '</div>' +
        '<details style="margin-top:4px"><summary style="font-size:12px;color:#2563eb;cursor:pointer;list-style:none;font-weight:600">Or paste CSV text</summary>' +
          '<textarea id="consCsvPaste" class="inp" rows="3" style="height:auto;margin-top:6px;font-family:monospace;font-size:11.5px;max-width:640px;background:#fff" placeholder="consumer_number,consumer_name,section_office_id,area,phone\n6111000001,Test Person,1,Logeshwaram,9847000001"></textarea>' +
          '<button class="btn btn-soft-blue btn-sm" style="margin-top:6px" onclick="importPastedCsv()">Import Pasted CSV</button>' +
        '</details>' +
        '<div id="csvImportResult" style="margin-top:8px"></div>' +
      '</div>';
  }

  h += '<div class="filter-strip" style="padding:10px 16px"><div class="filter-row">' +
    '<div class="search-box" style="flex:1;min-width:200px;max-width:420px">' +
      '<svg class="ic search-l" width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><circle cx="11" cy="11" r="8"/><path d="m21 21-4.35-4.35"/></svg>' +
      '<input type="text" id="consSearchInp" class="inp" style="height:38px;padding-right:12px" placeholder="Search consumer number, name, phone or area…" value="' + esc(consState.q || "") + '" oninput="onConsSearchInput()">' +
    '</div>' +
    (isSuper
      ? '<select id="consOfficeFilter" class="inp" style="width:auto;min-width:210px;height:38px" onchange="consState.officeId=this.value; loadConsumers()">' + offOpts + '</select>'
      : '<span class="muted" style="font-size:12px">Only consumers in your section office</span>') +
  '</div></div>';

  h += '<div class="tbl-wrap"><table class="cons-table">' +
    '<thead><tr><th>Consumer Number</th><th>Consumer Name</th><th>Phone</th><th>Area</th><th>Section Office</th>' + (isSuper ? '<th style="width:118px">Actions</th>' : '') + '</tr></thead>' +
    '<tbody id="consTableBody"><tr><td colspan="' + (isSuper ? 6 : 5) + '" class="muted" style="padding:18px">Loading consumers…</td></tr></tbody>' +
  '</table></div>' +
  '<div class="tbl-foot" style="padding:10px 16px"><span id="consFootLeft">Showing 0 consumers</span><span class="muted" style="font-size:11.5px">' +
    (isSuper ? 'Click Edit on a row to update name, phone or office' : 'Read-only view') +
  '</span></div></div>';

  // Collapsed by default: DB validation lookup tester (clean summary only, no raw JSON dumps)
  h += '<details class="cons-ext-card cons-collapse" style="margin-bottom:12px">' +
    '<summary><span>Agent DB Validation Lookup</span><span class="cons-sub-hint">Verify consumer_name &amp; phone by consumer number, last 5 digits or phone</span></summary>' +
    '<div class="cons-collapse-body">' +
      '<div style="display:flex;gap:8px;flex-wrap:wrap;margin-bottom:10px">' +
        '<input id="consValCn" class="inp mono" style="flex:1;min-width:150px;max-width:230px" placeholder="Consumer number" onkeydown="if(event.key===\'Enter\')runConsumerValidateCheck()">' +
        '<input id="consValLast5" class="inp mono" style="flex:1;min-width:120px;max-width:170px" placeholder="Last 5 digits" onkeydown="if(event.key===\'Enter\')runConsumerValidateCheck()">' +
        '<input id="consValPhone" class="inp mono" style="flex:1;min-width:150px;max-width:210px" placeholder="Phone number" onkeydown="if(event.key===\'Enter\')runConsumerValidateCheck()">' +
        '<input id="consValArea" class="inp" style="flex:1;min-width:120px;max-width:170px" placeholder="Area (optional)" onkeydown="if(event.key===\'Enter\')runConsumerValidateCheck()">' +
        '<button class="btn btn-primary btn-sm" style="height:38px" onclick="runConsumerValidateCheck()">Look up</button>' +
        '<button class="btn btn-ghost btn-sm" style="height:38px" onclick="clearConsumerValidateCheck()">Clear</button>' +
      '</div>' +
      '<div id="consValidateResult"></div>' +
    '</div></details>';

  // Collapsed by default: simple compact consumer numbers reference (only actual DB rows, no 60 chip buttons)
  h += '<details class="cons-ext-card cons-collapse">' +
    '<summary><span>Consumer numbers</span><span class="cons-sub-hint">Seeded reference numbers</span></summary>' +
    '<div class="cons-collapse-body"><div id="cheatSheetBody" class="muted" style="font-size:12.5px">Loading…</div></div></details>';

  wrap.innerHTML = h;
  renderCheatSheet();
  renderConsumerRows();
}

function openConsumerCsvPanel() {
  var d = document.getElementById("consCsvPanel");
  var f = document.getElementById("consFormPanel");
  if (f) f.style.display = "none";
  if (d) d.style.display = (d.style.display === "block" ? "none" : "block");
}

function closeConsumerCsvPanel() {
  var d = document.getElementById("consCsvPanel");
  if (d) d.style.display = "none";
}

function closeConsumerFormPanel() {
  var d = document.getElementById("consFormPanel");
  if (d) d.style.display = "none";
}

function renderCheatSheet() {
  var el = document.getElementById("cheatSheetBody");
  if (!el) return;
  var isSuper = App.user && App.user.role === "super_admin";
  var myOffice = App.user ? Number(App.user.section_office_id || 0) : 0;
  var items = (consState.items || []).filter(function (r) { return isSuper || Number(r.section_office_id) === myOffice; });
  if (!items.length) {
    el.innerHTML = '<div>No consumers loaded yet.</div>';
    return;
  }
  var byOffice = {};
  for (var i = 0; i < items.length; i++) {
    var r = items[i];
    var oid = Number(r.section_office_id || 0);
    if (!byOffice[oid]) byOffice[oid] = { code: r.section_office_code || ("SEC-0" + oid), name: cleanOfficeName(r.section_office_name || ""), rows: [] };
    byOffice[oid].rows.push(r);
  }
  var keys = Object.keys(byOffice).sort(function (a, b) { return Number(a) - Number(b); });
  var h = "";
  for (var k = 0; k < keys.length; k++) {
    var g = byOffice[keys[k]];
    var pairs = [];
    for (var j = 0; j < g.rows.length; j++) pairs.push(String(g.rows[j].consumer_number) + " (" + (g.rows[j].phone || "no phone") + ")");
    h += '<div style="margin-bottom:5px"><b>' + esc(g.code) + '</b> ' + esc(g.name) + ': <span class="mono" style="color:#334155">' + esc(pairs.slice(0, 10).join(", ")) + '</span>' + (pairs.length > 10 ? ' <span class="muted">(+' + (pairs.length - 10) + ' more)</span>' : '') + '</div>';
  }
  el.innerHTML = h;
}

function useCheatNumber(cn) {
  var inp = document.getElementById("cnLookupInp");
  var rInp = document.getElementById("refLookupInp");
  if (inp) inp.value = cn;
  if (rInp) rInp.value = "";
  runFollowupCheck();
}

async function quickTestConsumerComplaint(cn) {
  var box = document.getElementById("cheatResultBox");
  if (box) box.innerHTML = '<div class="cons-msg-box">Registering test complaint for consumer <b>' + esc(cn) + '</b> via <code class="cons-code-inline">POST /complaints</code>…</div>';
  try {
    var cats = ["NO POWER RELATED", "VOLTAGE RELATED", "METER RELATED", "STREETLIGHT RELATED"];
    var cat = cats[Math.floor(Math.random() * cats.length)];
    var res = await fetch("/complaints", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ consumer_number: cn, complaint_category: cat, description: "പരീക്ഷണ പരാതി — പരാതി ഫോളോ-അപ്പ് പരിശോധനയ്ക്കായി", location: "Demo test via dashboard" })
    });
    var data = await res.json();
    if (!res.ok || !data.complaint_id) throw new Error((data && data.message) || ("HTTP " + res.status));
    // Immediately look up full office via public status tool to show routing result:
    var st = await fetch("/complaints/status?complaint_id=" + encodeURIComponent(data.complaint_id)).then(function (r) { return r.json(); });
    if (box) {
      box.innerHTML = '<div class="cons-msg-box" style="background:#eff6ff;border-color:#bfdbfe;color:#1e3a8a">' +
        'Logged <b>' + esc(data.complaint_id) + '</b> for consumer <b>' + esc(cn) + '</b> (' + esc(cat) + ') -> routed to <b>' +
        esc(st.section_office_name || (st.section_office_id ? "Office " + st.section_office_id : "Unassigned")) + '</b>! ' +
        '<button class="btn btn-xs btn-primary" style="margin-left:6px" onclick="openComplaintFromConsumers(\'' + safeJs(data.complaint_id) + '\')">Open in Queue</button> ' +
        '<button class="btn btn-xs btn-outline" style="margin-left:4px" onclick="openComplaintFollowup(\'' + safeJs(data.complaint_id) + '\')">Check Status</button>' +
        '</div>';
    }
    loadList(true);
  } catch (e) {
    if (box) box.innerHTML = '<div class="cons-msg-box" style="background:#fef2f2;border-color:#fecaca;color:#991b1b">Error: ' + esc(e.message || String(e)) + '</div>';
  }
}

function openComplaintFromConsumers(cid) {
  switchToComplaintsView();
  setTimeout(function () { openDetail(cid); }, 150);
}

function openComplaintFollowup(cid) {
  var r = document.getElementById("refLookupInp");
  var c = document.getElementById("cnLookupInp");
  if (r) r.value = cid;
  if (c) c.value = "";
  runFollowupCheck();
}

function copyAllDemoNumbers(btn) {
  var isSuper = App.user && App.user.role === "super_admin";
  var lines = [];
  var sheet = consState.sheet || [];
  if (sheet.length) {
    for (var i = 0; i < sheet.length; i++) {
      if (!isSuper && App.user && Number(sheet[i].office_id) !== Number(App.user.section_office_id || 0)) continue;
      lines.push(sheet[i].code + " (" + cleanOfficeName(sheet[i].name) + "): " + sheet[i].numbers.join(", "));
    }
  } else {
    for (var oid = 1; oid <= (isSuper ? 6 : 1); oid++) {
      var realOid = isSuper ? oid : Number(App.user.section_office_id || 1);
      var ns = [];
      for (var s = 1; s <= 10; s++) ns.push("600" + ("0" + realOid).slice(-2) + ("0000" + s).slice(-5));
      lines.push("SEC-" + ("0" + realOid).slice(-2) + ": " + ns.join(", "));
      if (!isSuper) break;
    }
  }
  var txt = lines.join("\n");
  if (navigator.clipboard && navigator.clipboard.writeText) {
    navigator.clipboard.writeText(txt).then(function () { toast("60 consumer numbers copied to clipboard.", "success"); }).catch(function () { toast(txt.slice(0, 60) + "…", "info"); });
  } else {
    toast("Consumer numbers start 6000100001 (SEC-01) through 6000600010 (SEC-06).", "info");
  }
}

function officeLabelById(oid) {
  for (var i = 0; i < (App.offices || []).length; i++) {
    if (Number(App.offices[i].id) === Number(oid)) return cleanOfficeName(App.offices[i].name);
  }
  return "Office " + oid;
}

var consSearchTimer = null;
function onConsSearchInput() {
  var el = document.getElementById("consSearchInp");
  consState.q = el ? el.value : "";
  if (consSearchTimer) clearTimeout(consSearchTimer);
  consSearchTimer = setTimeout(function () { loadConsumers(true); }, 230);
}

function refreshConsumersList() {
  return loadConsumers(false).then(function () { loadList(true); });
}

async function loadConsumers(silent) {
  if (!App.user) return;
  try {
    var qs = "?office_id=" + encodeURIComponent(consState.officeId || "") + "&q=" + encodeURIComponent(consState.q || "");
    var d = await api("/api/officer/consumers" + qs, "GET");
    consState.items = d.consumers || [];
    consState.counts = d.counts_by_office || {};
    consState.sheet = d.demo_consumer_sheet || consState.sheet || [];
    consState.loaded = true;
    renderCheatSheet();
    renderConsumerRows();
    renderNavChrome();
  } catch (e) {
    if (e && e.status === 401) return;
    var tb = document.getElementById("consTableBody");
    if (tb) {
      var cols = App.user && App.user.role === "super_admin" ? 6 : 5;
      tb.innerHTML = '<tr><td colspan="' + cols + '" style="padding:20px;color:#b91c1c">Could not load consumers: ' + esc(e.message || "error") + '</td></tr>';
    }
  }
}

function renderConsumerRows() {
  var tb = document.getElementById("consTableBody");
  if (!tb || !App.user) return;
  var isSuper = App.user.role === "super_admin";
  var cols = isSuper ? 6 : 5;
  var items = consState.items || [];
  var chip = document.getElementById("consCountChip");
  if (chip) chip.textContent = items.length;
  var fl = document.getElementById("consFootLeft");
  if (fl) fl.textContent = "Showing " + items.length + " consumer" + (items.length === 1 ? "" : "s") + (isSuper ? "" : " for your section office");

  if (!items.length) {
    tb.innerHTML = '<tr><td colspan="' + cols + '" style="text-align:center;padding:26px;color:#64748b">No consumers found in this view.</td></tr>';
    return;
  }
  var h = "";
  for (var i = 0; i < items.length; i++) {
    var r = items[i];
    var cnS = safeJs(r.consumer_number);
    h += '<tr>' +
      '<td class="mono" style="font-weight:700;color:#0f172a">' + esc(r.consumer_number) + '</td>' +
      '<td>' + esc(r.consumer_name || "—") + '</td>' +
      '<td class="mono">' + esc(r.phone || "—") + '</td>' +
      '<td>' + esc(r.area || "—") + '</td>' +
      '<td><span class="cons-code-inline" style="background:#e0f2fe;color:#075985">' + esc(r.section_office_code || "") + '</span> ' + esc(cleanOfficeName(r.section_office_name || "")) + '</td>';
    if (isSuper) {
      h += '<td style="white-space:nowrap"><button class="btn btn-xs btn-outline" onclick="editConsumer(\'' + cnS + '\')">Edit</button> ' +
           '<button class="btn btn-xs btn-ghost" style="color:#dc2626" title="Remove from consumer master list (never deletes complaints)" onclick="deleteConsumerByNumber(\'' + cnS + '\')">Delete</button></td>';
    }
    h += '</tr>';
  }
  tb.innerHTML = h;
}

function editConsumer(cn) {
  for (var i = 0; i < (consState.items || []).length; i++) {
    var r = consState.items[i];
    if (String(r.consumer_number) === String(cn)) {
      var setVal = function (id, v) { var el = document.getElementById(id); if (el) el.value = v; };
      setVal("c_add_num", r.consumer_number);
      setVal("c_add_name", r.consumer_name || "");
      setVal("c_add_office", r.section_office_id);
      setVal("c_add_area", r.area || "");
      setVal("c_add_phone", r.phone || "");
      var fp = document.getElementById("consFormPanel");
      if (fp) fp.style.display = "block";
      var msg = document.getElementById("consFormMsg");
      if (msg) msg.innerHTML = "";
      var numEl = document.getElementById("c_add_num");
      if (numEl && numEl.scrollIntoView) numEl.scrollIntoView({ behavior: "smooth", block: "center" });
      return;
    }
  }
}

function resetConsumerForm() {
  var setVal = function (id, v) { var el = document.getElementById(id); if (el) el.value = v; };
  setVal("c_add_num", ""); setVal("c_add_name", ""); setVal("c_add_area", ""); setVal("c_add_phone", "");
  var msg = document.getElementById("consFormMsg");
  if (msg) msg.innerHTML = "";
}

function focusConsumerForm() {
  resetConsumerForm();
  var cp = document.getElementById("consCsvPanel");
  if (cp) cp.style.display = "none";
  var fp = document.getElementById("consFormPanel");
  if (fp) fp.style.display = "block";
  var numEl = document.getElementById("c_add_num");
  if (numEl) {
    if (numEl.scrollIntoView) numEl.scrollIntoView({ behavior: "smooth", block: "center" });
    numEl.focus();
  }
}

async function saveConsumerForm() {
  var msg = document.getElementById("consFormMsg");
  var cn = (document.getElementById("c_add_num") || {}).value || "";
  var name = (document.getElementById("c_add_name") || {}).value || "";
  var offId = (document.getElementById("c_add_office") || {}).value || "";
  var area = (document.getElementById("c_add_area") || {}).value || "";
  var phone = (document.getElementById("c_add_phone") || {}).value || "";
  if (!cn.trim()) {
    if (msg) msg.innerHTML = '<div class="cons-msg-box" style="background:#fef2f2;border-color:#fecaca;color:#991b1b">Consumer number is required.</div>';
    return;
  }
  try {
    var d = await api("/api/officer/consumers", "POST", {
      consumer_number: cn.trim(), consumer_name: name.trim(),
      section_office_id: Number(offId || 1), area: area.trim(), phone: phone.trim()
    });
    if (msg) msg.innerHTML = '<div class="cons-msg-box">Consumer <b>' + esc(d.consumer.consumer_number) + '</b> ' + esc(d.action) + ' under ' + esc(d.consumer.section_office_code) + ' (' + esc(cleanOfficeName(d.consumer.section_office_name)) + ').</div>';
    toast("Consumer saved.", "success");
    closeConsumerFormPanel();
    await loadConsumers(true);
  } catch (e) {
    if (msg) msg.innerHTML = '<div class="cons-msg-box" style="background:#fef2f2;border-color:#fecaca;color:#991b1b">' + esc(e.message || "Could not save consumer") + '</div>';
  }
}

async function deleteConsumerByNumber(cn) {
  try {
    var d = await api("/api/officer/consumers/delete", "POST", { consumer_number: cn });
    toast(d.deleted ? ("Consumer " + cn + " removed from master list (complaints are kept).") : "Consumer was not in master list.", "info");
    await loadConsumers(true);
  } catch (e) {
    toast("Delete failed: " + (e.message || ""), "error");
  }
}

function downloadConsumerTemplate() {
  var lines = [
    "consumer_number,consumer_name,section_office_id,area,phone",
    "6111000001,Anu Prakash,1,Logeshwaram,9847000001",
    "6111000002,Ravi Menon,SEC-02,Dharmadam,9847000002",
    "6111000003,Leela V,Thalassery South,Chokli Road,9847000003",
    "6111000004,Salim P,3,Fort Road,9847000004",
    "6111000005,Bindu Rajan,4,Anjarakandy,9847000005",
    "6111000006,Haris K,5,Pinarayi,9847000006"
  ];
  downloadTextFile("consumer_import_template.csv", "\uFEFF" + lines.join("\r\n"), "text/csv;charset=utf-8");
  toast("Sample CSV template downloaded (shows SEC-02 / office-name headers too).", "info");
}

function downloadTextFile(filename, text, mime) {
  try {
    var blob = new Blob([text], { type: mime });
    var url = URL.createObjectURL(blob);
    var a = document.createElement("a");
    a.href = url; a.download = filename;
    document.body.appendChild(a); a.click();
    document.body.removeChild(a);
    setTimeout(function () { try { URL.revokeObjectURL(url); } catch (e) {} }, 1500);
  } catch (e) {
    toast("Browser blocked file download in this preview.", "error");
  }
}

function uploadConsumerCsvFile() {
  var fEl = document.getElementById("consumerCsvFile");
  var box = document.getElementById("csvImportResult");
  if (!fEl || !fEl.files || !fEl.files.length) {
    toast("Choose a .csv file first (or download the template to see the format).", "error");
    return;
  }
  var file = fEl.files[0];
  var reader = new FileReader();
  reader.onload = async function () {
    await sendCsvText(String(reader.result || ""), box);
  };
  reader.onerror = function () { toast("Could not read selected file.", "error"); };
  reader.readAsText(file, "utf-8");
}

async function importPastedCsv() {
  var ta = document.getElementById("consCsvPaste");
  var box = document.getElementById("csvImportResult");
  var txt = ta ? ta.value : "";
  if (!txt || !txt.trim()) {
    toast("Paste some CSV lines with header consumer_number,consumer_name,section_office_id,area", "error");
    return;
  }
  await sendCsvText(txt, box);
}

async function sendCsvText(txt, box) {
  if (box) box.innerHTML = '<div class="muted" style="font-size:12px">Importing…</div>';
  try {
    var d = await api("/api/officer/consumers/import", "POST", { csv: txt });
    var html = '<div class="cons-msg-box">Import complete: <b>' + (d.created || 0) + '</b> added, <b>' + (d.updated || 0) + '</b> updated, <b>' + (d.skipped || 0) + '</b> skipped.</div>';
    if (d.errors && d.errors.length) {
      html += '<div class="cons-pre" style="background:#fff7ed;color:#9a3412;border:1px solid #fed7aa;max-height:140px">' + esc(d.errors.join("\n")) + '</div>';
    }
    if (box) box.innerHTML = html;
    await loadConsumers(true);
  } catch (e) {
    if (box) box.innerHTML = '<div class="cons-msg-box" style="background:#fef2f2;border-color:#fecaca;color:#991b1b">CSV import failed: ' + esc(e.message || "") + '</div>';
  }
}

function exportConsumersCsv() {
  var rows = consState.items || [];
  if (!rows.length) { toast("No consumers in the current view to export.", "error"); return; }
  var head = ["consumer_number", "consumer_name", "section_office_id", "section_office_code", "area", "phone", "is_demo"];
  function cc(v) { return '"' + String(v == null ? "" : v).replace(/"/g, '""') + '"'; }
  var lines = [head.map(cc).join(",")];
  for (var i = 0; i < rows.length; i++) lines.push(head.map(function (k) { return cc(rows[i][k]); }).join(","));
  downloadTextFile("consumers_export.csv", "\uFEFF" + lines.join("\r\n"), "text/csv;charset=utf-8");
}

function clearConsumerValidateCheck() {
  ["consValCn", "consValLast5", "consValPhone", "consValArea"].forEach(function (id) {
    var el = document.getElementById(id); if (el) el.value = "";
  });
  var out = document.getElementById("consValidateResult"); if (out) out.innerHTML = "";
}

async function runConsumerValidateCheck() {
  var cn = ((document.getElementById("consValCn") || {}).value || "").trim();
  var l5 = ((document.getElementById("consValLast5") || {}).value || "").trim();
  var ph = ((document.getElementById("consValPhone") || {}).value || "").trim();
  var ar = ((document.getElementById("consValArea") || {}).value || "").trim();
  var out = document.getElementById("consValidateResult");
  if (!out) return;
  if (!cn && !l5 && !ph) {
    out.innerHTML = '<div class="cons-msg-box" style="background:#fffbeb;border-color:#fde68a;color:#92400e">Enter a consumer number, last 5 digits or phone number.</div>';
    return;
  }
  out.innerHTML = '<div class="muted" style="font-size:12px">Looking up…</div>';
  try {
    var parts = [];
    if (cn) parts.push("consumer_number=" + encodeURIComponent(cn));
    if (l5) parts.push("last5=" + encodeURIComponent(l5));
    if (ph) parts.push("phone=" + encodeURIComponent(ph));
    if (ar) parts.push("area=" + encodeURIComponent(ar));
    var resp = await fetch("/consumers/lookup?" + parts.join("&"), { method: "GET", headers: { "Accept": "application/json" } });
    var d = await resp.json();
    if (d.found && d.verified) {
      out.innerHTML = '<div class="cons-msg-box" style="background:#f0fdf4;border-color:#bbf7d0;color:#166534">' +
        '<b>' + esc(d.consumer_name || "—") + '</b> &nbsp;·&nbsp; Phone: <b>' + esc(d.phone || "—") + '</b> &nbsp;·&nbsp; Consumer No: <b class="mono">' + esc(d.consumer_number) +
        '</b><br><span style="font-size:12px">Area: ' + esc(d.area || "—") + ' &nbsp;·&nbsp; Section Office: <b>' + esc(d.section_office_short_name || cleanOfficeName(d.section_office_name || "")) + '</b></span></div>';
    } else if (d.multiple_matches) {
      var ms = d.matches || [], listHtml = "";
      for (var i = 0; i < ms.length; i++) {
        listHtml += '<div style="font-size:12px;margin-top:3px">• ' + esc(ms[i].consumer_number) + ' — <b>' + esc(ms[i].consumer_name || "—") + '</b> (' + esc(ms[i].section_office_short_name || ms[i].area || "") + ')</div>';
      }
      out.innerHTML = '<div class="cons-msg-box" style="background:#fffbeb;border-color:#fde68a;color:#92400e">' +
        '<b>' + (d.match_count || ms.length) + ' consumers share those digits — please add Area above (or phone) and click Look up again:</b>' + listHtml + '</div>';
    } else {
      out.innerHTML = '<div class="cons-msg-box" style="background:#fff7ed;border-color:#fed7aa;color:#9a3412">' + esc(d.message_for_caller || "Consumer not found in DB.") + '</div>';
    }
  } catch (e) {
    out.innerHTML = '<div class="cons-msg-box" style="background:#fef2f2;border-color:#fecaca;color:#991b1b">Lookup failed: ' + esc(e.message || String(e)) + '</div>';
  }
}

async function runFollowupCheck() {
  var ref = ((document.getElementById("refLookupInp") || {}).value || "").trim();
  var cn = ((document.getElementById("cnLookupInp") || {}).value || "").trim();
  var out = document.getElementById("followupResult");
  if (!out) return;
  if (!ref && !cn) {
    out.innerHTML = '<div class="cons-msg-box" style="background:#fffbeb;border-color:#fde68a;color:#92400e">Enter either a Reference Number (like KSEB-10001) OR a Consumer Number (or click any blue consumer number on the left).</div>';
    return;
  }
  out.innerHTML = '<div class="muted" style="font-size:12px;padding:6px 0">Querying <code class="cons-code-inline">/complaints/status</code>…</div>';
  try {
    var qs = ref ? ("ref_number=" + encodeURIComponent(ref)) : ("consumer_number=" + encodeURIComponent(cn));
    var resp = await fetch("/complaints/status?" + qs, { method: "GET", headers: { "Accept": "application/json" } });
    var d = await resp.json();
    lastStatusCheckResult = d;
    if (!d.found) {
      out.innerHTML = '<div class="cons-msg-box" style="background:#fff7ed;border-color:#fed7aa;color:#9a3412"><b>Not found (found = false)</b><br>' + esc(d.message_for_caller) + '</div>' +
        '<pre class="cons-pre">' + esc(JSON.stringify(d, null, 2)) + '</pre>';
      return;
    }
    out.innerHTML = '<div class="cons-msg-box">' +
      '<div style="display:flex;justify-content:space-between;align-items:center;gap:8px;flex-wrap:wrap;margin-bottom:6px">' +
      '<strong style="font-size:14px">' + esc(d.complaint_id) + '</strong>' + statusBadge(d.status, d.status_label) + '</div>' +
      '<div style="margin-bottom:6px">' + esc(d.message_for_caller) + '</div>' +
      '<div style="font-size:11.5px;opacity:.9">Office: <b>' + esc(d.section_office_name ? cleanOfficeName(d.section_office_name) : "Unassigned") + '</b>' +
      (d.location ? ' · Location: ' + esc(d.location) : '') + (d.matched_by ? ' · Matched by: ' + esc(d.matched_by) : '') + '</div>' +
      '</div>' +
      '<div class="muted" style="font-size:11px;margin-top:8px">Exact JSON Samvaad receives (HTTP ' + resp.status + ', Auth: None):</div>' +
      '<pre class="cons-pre">' + esc(JSON.stringify(d, null, 2)) + '</pre>';
  } catch (e) {
    out.innerHTML = '<div class="cons-msg-box" style="background:#fef2f2;border-color:#fecaca;color:#991b1b">Lookup request failed: ' + esc(e.message || "network error") + '</div>';
  }
}

function clearFollowupCheck() {
  var r = document.getElementById("refLookupInp");
  var c = document.getElementById("cnLookupInp");
  var o = document.getElementById("followupResult");
  if (r) r.value = ""; if (c) c.value = "";
  if (o) o.innerHTML = "";
}

// Global keyboard shortcuts: '/' focuses search, 'Escape' closes drawer / sidebar

/* ================= Scheduled Maintenance View ================= */
var maintSearchTimer = null;

function fmtMaintDt(iso) {
  if (!iso) return "—";
  var d = new Date(iso);
  if (isNaN(d.getTime())) return String(iso);
  return d.toLocaleDateString("en-IN", { day: "2-digit", month: "short", year: "numeric" }) + ", " +
    d.toLocaleTimeString("en-IN", { hour: "2-digit", minute: "2-digit", hour12: true });
}

function maintLocalInput(d) {
  function pad(n) { return ("0" + n).slice(-2); }
  return d.getFullYear() + "-" + pad(d.getMonth() + 1) + "-" + pad(d.getDate()) + "T" + pad(d.getHours()) + ":" + pad(d.getMinutes());
}

function openMaintenanceView() {
  if (!App.user) return;
  App.view = "maintenance";
  document.getElementById("sidebar").classList.remove("open");
  applyViewVisibility();
  renderPageHeading();
  renderNavChrome();
  renderTabs();
  renderMaintenanceView();
  loadMaintenance();
}

function renderMaintenanceView() {
  var wrap = document.getElementById("maintenanceViewWrap");
  if (!wrap || !App.user) return;
  var isSuper = App.user.role === "super_admin";
  var offices = App.offices || [];
  var offOpts = '<option value="">All sections</option>';
  var secOpts = "";
  var statusOpts = '<option value="">All statuses</option>';
  ["scheduled", "ongoing", "completed", "cancelled"].forEach(function (s) {
    statusOpts += '<option value="' + s + '"' + (maintState.status === s ? " selected" : "") + '>' + MAINT_STATUS_LABELS[s] + "</option>";
  });
  for (var i = 0; i < offices.length; i++) {
    var o = offices[i];
    var sel = String(maintState.officeId) === String(o.id) ? " selected" : "";
    offOpts += '<option value="' + o.id + '"' + sel + '>' + esc(officeCode(o)) + " - " + esc(cleanOfficeName(o.name)) + "</option>";
    secOpts += '<option value="' + o.id + '">' + esc(officeCode(o)) + " — " + esc(cleanOfficeName(o.name)) + "</option>";
  }
  var sectionField = isSuper
    ? '<div><label class="form-lbl" for="maint_section_id">Section Office *</label><select id="maint_section_id" class="inp">' + secOpts + "</select></div>"
    : '<div><label class="form-lbl">Section Office</label><div class="inp" style="display:flex;align-items:center;background:#f8fafc;color:#475569">' + esc(cleanOfficeName(App.user.section_office_name) || "Your section office") + "</div></div>";
  var formStatusOpts = statusOpts.replace('<option value="">All statuses</option>', "");
  var h = '<div class="card" style="margin-bottom:16px">';
  h += '<div class="card-head" style="padding:12px 16px">' +
    '<div class="card-title">Scheduled Maintenance <span class="count-chip" id="maintCountChip">0</span></div>' +
    '<div style="display:flex;gap:8px;flex-wrap:wrap;align-items:center">' +
      '<button class="btn btn-primary btn-sm" onclick="focusMaintenanceForm()">+ Add Maintenance</button>' +
    "</div></div>";
  h += '<div id="maintFormPanel" class="cons-panel-box">' +
      '<div id="maintFormTitle" style="font-size:13.5px;font-weight:700;color:#1e293b;margin-bottom:12px">New Scheduled Maintenance</div>' +
      '<div class="form-2" style="max-width:860px">' +
        '<div><label class="form-lbl" for="maint_title">Maintenance Title *</label>' +
        '<input id="maint_title" class="inp" placeholder="e.g. Feeder maintenance shutdown"></div>' +
        '<div><label class="form-lbl" for="maint_affected_area">Affected Area *</label>' +
        '<input id="maint_affected_area" class="inp" placeholder="e.g. Logeshwaram, Thalassery North"></div>' +
        '<div><label class="form-lbl" for="maint_start_time">Start Date &amp; Time *</label>' +
        '<input id="maint_start_time" class="inp" type="datetime-local"></div>' +
        '<div><label class="form-lbl" for="maint_end_time">End Date &amp; Time *</label>' +
        '<input id="maint_end_time" class="inp" type="datetime-local"></div>' +
        '<div><label class="form-lbl" for="maint_status">Status</label>' +
        '<select id="maint_status" class="inp">' + formStatusOpts + "</select></div>" +
        sectionField +
        '<div style="grid-column:1/-1"><label class="form-lbl" for="maint_description">Description</label>' +
        '<textarea id="maint_description" class="inp" rows="3" style="height:auto" placeholder="Reason for maintenance, work details, expected restoration note…"></textarea></div>' +
      "</div>" +
      '<div style="margin-top:12px;display:flex;align-items:center;gap:10px">' +
        '<button class="btn btn-primary btn-sm" onclick="saveMaintenanceForm()">Save Maintenance</button>' +
        '<button class="btn btn-ghost btn-sm" onclick="closeMaintenanceFormPanel()">Cancel</button>' +
      "</div>" +
      '<div id="maintFormMsg" style="margin-top:10px"></div>' +
    "</div>";
  h += '<div id="maintStatsRow" class="stats-strip"></div>';
  h += '<div class="filter-strip" style="padding:10px 16px"><div class="filter-row">' +
    '<div class="search-box" style="flex:1;min-width:200px;max-width:420px">' +
      '<svg class="ic search-l" width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><circle cx="11" cy="11" r="8"/><path d="m21 21-4.35-4.35"/></svg>' +
      '<input type="text" id="maintSearchInp" class="inp" style="height:38px;padding-right:12px" placeholder="Search title, area or description…" value="' + esc(maintState.q || "") + '" oninput="onMaintSearchInput()">' +
    "</div>" +
    '<select id="maintStatusFilter" class="inp" style="width:auto;min-width:160px;height:38px" onchange="maintState.status=this.value; loadMaintenance()">' + statusOpts + "</select>" +
    (isSuper
      ? '<select id="maintOfficeFilter" class="inp" style="width:auto;min-width:210px;height:38px" onchange="maintState.officeId=this.value; loadMaintenance()">' + offOpts + "</select>"
      : '<span class="muted" style="font-size:12px">Only maintenance in your section office</span>') +
  "</div></div>";
  h += '<div class="tbl-wrap"><table class="cons-table">' +
    "<thead><tr><th>Maintenance</th><th>Affected Area</th><th>Section Office</th><th>Start</th><th>End</th><th>Status</th><th style=\"width:132px\">Actions</th></tr></thead>" +
    '<tbody id="maintTableBody"><tr><td colspan="7" class="muted" style="padding:18px">Loading maintenance schedules…</td></tr></tbody>' +
  "</table></div>" +
  '<div class="tbl-foot" style="padding:10px 16px"><span id="maintFootLeft">Showing 0 maintenance records</span><span class="muted" style="font-size:11.5px">Use Edit to change status or Cancel to withdraw a schedule</span></div></div>';
  wrap.innerHTML = h;
  renderMaintStats();
  renderMaintenanceRows();
}

function renderMaintStats() {
  var el = document.getElementById("maintStatsRow");
  if (!el) return;
  var st = maintState.stats || { total: 0, scheduled: 0, ongoing: 0, completed: 0, cancelled: 0 };
  function chip(k, lbl, n) {
    var active = (k === "" && !maintState.status) || maintState.status === k;
    return '<button class="stat-chip-btn' + (active ? " active" : "") + '" onclick="setMaintQuickStatus(\'' + k + '\')">' + esc(lbl) + ' <span class="stat-chip-n">' + n + "</span></button>";
  }
  el.innerHTML = chip("", "All", st.total || 0) + chip("scheduled", "Scheduled", st.scheduled || 0) +
    chip("ongoing", "Ongoing", st.ongoing || 0) + chip("completed", "Completed", st.completed || 0) +
    chip("cancelled", "Cancelled", st.cancelled || 0);
}

function setMaintQuickStatus(k) {
  maintState.status = k;
  var sel = document.getElementById("maintStatusFilter");
  if (sel) sel.value = k;
  loadMaintenance();
}

async function loadMaintenance(silent) {
  var body = document.getElementById("maintTableBody");
  try {
    var qs = "?limit=1000";
    if (maintState.status) qs += "&status=" + encodeURIComponent(maintState.status);
    if (maintState.q) qs += "&q=" + encodeURIComponent(maintState.q);
    if (maintState.officeId) qs += "&section_id=" + encodeURIComponent(maintState.officeId);
    var d = await api("/api/officer/maintenance" + qs, "GET");
    maintState.items = d.maintenances || d.items || [];
    maintState.stats = d.stats || null;
    maintState.loaded = true;
    var chip = document.getElementById("maintCountChip");
    if (chip) chip.textContent = maintState.items.length;
    renderMaintStats();
    renderMaintenanceRows();
    renderNavChrome();
  } catch (e) {
    if (body) body.innerHTML = '<tr><td colspan="7" class="muted" style="padding:18px">Could not load maintenance schedules: ' + esc(e.message || "error") + "</td></tr>";
  }
}

function renderMaintenanceRows() {
  var body = document.getElementById("maintTableBody");
  if (!body) return;
  var items = maintState.items || [];
  var foot = document.getElementById("maintFootLeft");
  if (foot) foot.textContent = "Showing " + items.length + " maintenance record" + (items.length === 1 ? "" : "s");
  if (!items.length) {
    body.innerHTML = '<tr><td colspan="7"><div class="empty-box" style="padding:34px 20px"><div class="empty-title">No maintenance schedules found</div><div class="empty-desc">Add a scheduled maintenance for your section, or clear the search/status filters.</div></div></td></tr>';
    return;
  }
  var h = "";
  for (var i = 0; i < items.length; i++) {
    var r = items[i];
    var canCancel = r.status === "scheduled" || r.status === "ongoing";
    h += "<tr>" +
      '<td><div style="font-weight:600;color:#1e293b">' + esc(r.maintenance_title || r.title || "Maintenance") + "</div>" +
        (r.description ? '<div class="muted" style="font-size:12px;max-width:340px;overflow:hidden;text-overflow:ellipsis;white-space:nowrap" title="' + esc(r.description) + '">' + esc(r.description) + "</div>" : "") + "</td>" +
      "<td>" + esc(r.affected_area || r.area || "—") + "</td>" +
      '<td><span class="office-tag"><span class="sb-office-code" style="background:#dbeafe;color:#1d4ed8">' + esc(r.section_office_code || "") + '</span><span class="lbl">' + esc(cleanOfficeName(r.section_office_name || "")) + "</span></span></td>" +
      '<td style="white-space:nowrap">' + esc(fmtMaintDt(r.start_time)) + "</td>" +
      '<td style="white-space:nowrap">' + esc(fmtMaintDt(r.end_time)) + "</td>" +
      "<td>" + maintBadge(r.status) + "</td>" +
      '<td style="white-space:nowrap">' +
        '<button class="btn btn-outline btn-sm" onclick="editMaintenance(\'' + esc(r.id) + '\')">Edit</button> ' +
        (canCancel ? '<button class="btn btn-ghost btn-sm" style="color:#b91c1c" onclick="cancelMaintenanceById(\'' + esc(r.id) + '\')">Cancel</button>' : "") +
      "</td></tr>";
  }
  body.innerHTML = h;
}

function closeMaintenanceFormPanel() {
  var d = document.getElementById("maintFormPanel");
  if (d) d.style.display = "none";
}

function resetMaintenanceForm() {
  var setVal = function (id, v) { var el = document.getElementById(id); if (el) el.value = v; };
  var now = new Date();
  var start = new Date(now.getFullYear(), now.getMonth(), now.getDate() + 1, 10, 0);
  var end = new Date(now.getFullYear(), now.getMonth(), now.getDate() + 1, 12, 0);
  setVal("maint_title", "");
  setVal("maint_description", "");
  setVal("maint_affected_area", "");
  setVal("maint_start_time", maintLocalInput(start));
  setVal("maint_end_time", maintLocalInput(end));
  setVal("maint_status", "scheduled");
  var sec = document.getElementById("maint_section_id");
  if (sec) {
    var wanted = maintState.officeId || (App.user && App.user.section_office_id) || (sec.options[0] ? sec.options[0].value : "");
    sec.value = String(wanted);
  }
  var msg = document.getElementById("maintFormMsg");
  if (msg) msg.innerHTML = "";
  maintState.editingId = "";
  var ttl = document.getElementById("maintFormTitle");
  if (ttl) ttl.textContent = "New Scheduled Maintenance";
}

function focusMaintenanceForm() {
  resetMaintenanceForm();
  var d = document.getElementById("maintFormPanel");
  if (d) d.style.display = "block";
  var t = document.getElementById("maint_title");
  if (t) t.focus();
}

function editMaintenance(mid) {
  var item = null;
  var items = maintState.items || [];
  for (var i = 0; i < items.length; i++) { if (String(items[i].id) === String(mid)) { item = items[i]; break; } }
  if (!item) { toast("Maintenance record not found in the current list. Refresh and try again.", "error"); return; }
  resetMaintenanceForm();
  maintState.editingId = String(item.id);
  var setVal = function (id, v) { var el = document.getElementById(id); if (el) el.value = v; };
  setVal("maint_title", item.maintenance_title || item.title || "");
  setVal("maint_description", item.description || "");
  setVal("maint_affected_area", item.affected_area || item.area || "");
  setVal("maint_start_time", String(item.start_time || "").slice(0, 16));
  setVal("maint_end_time", String(item.end_time || "").slice(0, 16));
  setVal("maint_status", item.status || "scheduled");
  var sec = document.getElementById("maint_section_id");
  if (sec) sec.value = String(item.section_id || item.section_office_id || "");
  var ttl = document.getElementById("maintFormTitle");
  if (ttl) ttl.textContent = "Edit Scheduled Maintenance";
  var d = document.getElementById("maintFormPanel");
  if (d) d.style.display = "block";
  if (d && d.scrollIntoView) d.scrollIntoView({ behavior: "smooth", block: "nearest" });
}

function maintFormError(msgText) {
  var msg = document.getElementById("maintFormMsg");
  if (msg) msg.innerHTML = '<div class="cons-msg-box" style="background:#fef2f2;border-color:#fecaca;color:#991b1b">' + esc(msgText) + "</div>";
  toast(msgText, "error");
}

async function saveMaintenanceForm() {
  function v(id) { var el = document.getElementById(id); return el ? el.value.trim() : ""; }
  var start = v("maint_start_time");
  var end = v("maint_end_time");
  if (!v("maint_title")) { maintFormError("Please enter the maintenance title."); return; }
  if (!v("maint_affected_area")) { maintFormError("Please enter the affected area."); return; }
  if (!start || !end) { maintFormError("Please set both start and end date & time."); return; }
  if (!(end > start)) { maintFormError("End date & time must be later than the start date & time."); return; }
  var body = {
    maintenance_title: v("maint_title"),
    description: v("maint_description"),
    affected_area: v("maint_affected_area"),
    start_time: start,
    end_time: end,
    status: v("maint_status") || "scheduled"
  };
  var sec = document.getElementById("maint_section_id");
  if (sec) body.section_id = sec.value;
  var msg = document.getElementById("maintFormMsg");
  if (msg) msg.innerHTML = "";
  try {
    var editing = maintState.editingId;
    if (editing) {
      await api("/api/officer/maintenance/" + encodeURIComponent(editing) + "/update", "POST", body);
    } else {
      await api("/api/officer/maintenance", "POST", body);
    }
    toast(editing ? "Maintenance schedule updated." : "Maintenance schedule added.", "success");
    closeMaintenanceFormPanel();
    await loadMaintenance(true);
  } catch (e) {
    maintFormError(e.message || "Could not save the maintenance schedule.");
  }
}

async function cancelMaintenanceById(mid) {
  var item = null;
  var items = maintState.items || [];
  for (var i = 0; i < items.length; i++) { if (String(items[i].id) === String(mid)) { item = items[i]; break; } }
  var label = item ? (item.maintenance_title || item.title || "this maintenance") : "this maintenance";
  if (typeof confirm === "function" && !confirm("Cancel " + label + "? It will be marked as Cancelled and hidden from the public upcoming list.")) return;
  try {
    await api("/api/officer/maintenance/" + encodeURIComponent(mid) + "/cancel", "POST", {});
    toast("Maintenance cancelled.", "success");
    if (maintState.editingId === String(mid)) closeMaintenanceFormPanel();
    await loadMaintenance(true);
  } catch (e) {
    toast("Could not cancel maintenance: " + (e.message || ""), "error");
  }
}

function onMaintSearchInput() {
  var el = document.getElementById("maintSearchInp");
  maintState.q = el ? el.value : "";
  if (maintSearchTimer) clearTimeout(maintSearchTimer);
  maintSearchTimer = setTimeout(function () { loadMaintenance(true); }, 230);
}

document.addEventListener("keydown", function (ev) {
  if (ev.key === "Escape") {
    closeModal();
    document.getElementById("sidebar").classList.remove("open");
    return;
  }
  if (ev.key === "/" && App.user) {
    var tag = (document.activeElement && document.activeElement.tagName) || "";
    if (tag !== "INPUT" && tag !== "TEXTAREA" && tag !== "SELECT") {
      ev.preventDefault();
      var si = document.getElementById(App.view === "consumers" ? "consSearchInp" : (App.view === "maintenance" ? "maintSearchInp" : "searchInput"));
      if (si) si.focus();
    }
  }
});

// Inject simple spin keyframe via CSSOM-safe style rule:
var spinSt = document.createElement("style");
spinSt.textContent = "@keyframes spin { to { transform: rotate(360deg); } }";
document.head.appendChild(spinSt);

renderQuickLogins();
(function bootOfficer() {
  var saved = storeGet("officer_token");
  if (!saved) return;
  App.token = saved;
  api("/api/officer/me", "GET").then(function (d) {
    App.user = d.user;
    App.offices = d.offices || [];
    afterLoginInit();
  }).catch(function () {
    forceLogin("");
  });
})();
</script>
</body>
</html>
"""
