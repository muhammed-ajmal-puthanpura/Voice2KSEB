"""Section Officer Portal HTML (served at GET / and GET /officer — self-contained, no CDNs)."""

OFFICER_DASHBOARD_HTML = r"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Section Officer Desk — Complaint Management</title>
<style>
  :root { --navy:#0b2545; --blue:#1d4ed8; --blue-soft:#eff6ff; --teal:#0d9488; --bg:#f1f5f9; --ink:#0f172a; --muted:#64748b; --line:#e2e8f0; --green:#15803d; --amber:#b45309; --red:#b91c1c; }
  * { box-sizing:border-box; }
  body { margin:0; font-family:"Segoe UI", system-ui, -apple-system, sans-serif; background:var(--bg); color:var(--ink); font-size:14px; }
  button { font-family:inherit; cursor:pointer; }
  input, select, textarea { font-family:inherit; font-size:14px; padding:9px 11px; border:1px solid #cbd5e1; border-radius:8px; background:#fff; color:var(--ink); }
  input:focus, select:focus, textarea:focus { outline:2px solid #93c5fd; border-color:var(--blue); }
  .hidden { display:none !important; }

  /* Login */
  #loginView { min-height:100vh; background:linear-gradient(135deg, #0b2545 0%, #13315c 55%, #0f766e 100%); padding:30px 16px; }
  .login-card { max-width:980px; margin:0 auto; background:#fff; border-radius:18px; box-shadow:0 25px 60px rgba(0,0,0,.3); overflow:hidden; }
  .login-top { background:var(--navy); color:#f8fafc; padding:24px 28px; }
  .login-top h1 { margin:0 0 6px; font-size:24px; }
  .login-top p { margin:3px 0; color:#cbd5e1; font-size:14px; }
  .demo-badge { display:inline-block; background:#f59e0b; color:#1e293b; font-weight:700; font-size:11px; padding:3px 10px; border-radius:999px; margin-top:8px; }
  .login-body { display:grid; grid-template-columns:1fr; gap:24px; padding:24px 28px; }
  @media (min-width:820px){ .login-body { grid-template-columns:1fr 1.2fr; } }
  .btn { background:var(--blue); color:#fff; border:none; padding:10px 16px; border-radius:8px; font-weight:600; font-size:14px; }
  .btn:hover { background:#1e40af; }
  .btn-teal { background:var(--teal); }
  .btn-teal:hover { background:#0f766e; }
  .btn-gray { background:#e2e8f0; color:#1e293b; }
  .btn-gray:hover { background:#cbd5e1; }
  .btn-outline { background:#fff; color:var(--blue); border:1px solid #93c5fd; }
  .btn-sm { padding:6px 11px; font-size:12px; border-radius:6px; }
  .quick-card { text-align:left; background:#f8fafc; border:1px solid var(--line); border-radius:10px; padding:10px 12px; margin-bottom:8px; width:100%; transition:.15s; }
  .quick-card:hover { border-color:var(--blue); background:var(--blue-soft); }
  .err-box { background:#fef2f2; color:#991b1b; border:1px solid #fecaca; padding:9px 12px; border-radius:8px; font-size:13px; margin-top:10px; }

  /* App */
  header.appbar { background:var(--navy); color:#fff; padding:13px 22px; display:flex; flex-wrap:wrap; justify-content:space-between; align-items:center; gap:12px; }
  header.appbar h1 { margin:0; font-size:18px; }
  header.appbar .sub { font-size:12px; color:#cbd5e1; margin-top:2px; }
  .wrap { max-width:1380px; margin:0 auto; padding:18px 20px 40px; }
  .office-banner { background:#fff; border-left:5px solid var(--teal); padding:12px 16px; border-radius:10px; margin-bottom:14px; display:flex; flex-wrap:wrap; justify-content:space-between; align-items:center; gap:10px; box-shadow:0 1px 3px rgba(0,0,0,.05); }
  .tabs { display:flex; flex-wrap:wrap; gap:8px; margin-bottom:14px; align-items:center; }
  .tab-btn { background:#fff; border:1px solid var(--line); color:#334155; padding:8px 15px; border-radius:999px; font-weight:600; font-size:13px; }
  .tab-btn.active { background:var(--blue); border-color:var(--blue); color:#fff; }
  .stats { display:grid; grid-template-columns:repeat(auto-fit, minmax(140px, 1fr)); gap:10px; margin-bottom:14px; }
  .stat { background:#fff; border:1px solid var(--line); border-radius:12px; padding:12px 14px; cursor:pointer; text-align:left; }
  .stat .n { font-size:24px; font-weight:800; }
  .stat .l { font-size:12px; color:var(--muted); margin-top:2px; }
  .stat.active { border:2px solid var(--blue); background:var(--blue-soft); }
  .panel { background:#fff; border:1px solid var(--line); border-radius:12px; padding:16px; box-shadow:0 1px 3px rgba(0,0,0,.04); }
  .filters { display:flex; flex-wrap:wrap; gap:10px; align-items:center; margin-bottom:6px; }
  .filters input[type="text"] { flex:1; min-width:260px; }
  .hint { font-size:12px; color:var(--muted); margin:6px 0 12px; }
  .tbl-wrap { overflow-x:auto; }
  table { width:100%; border-collapse:collapse; font-size:13px; }
  th { background:#f8fafc; text-align:left; padding:10px 9px; border-bottom:2px solid var(--line); color:#475569; font-size:12px; white-space:nowrap; }
  td { padding:10px 9px; border-bottom:1px solid #f1f5f9; vertical-align:middle; }
  tr.row:hover td { background:#f8fafc; }
  .ref-id { font-weight:700; color:var(--blue); white-space:nowrap; }
  .mono { font-family:Consolas, monospace; font-size:12.5px; }
  .pill { display:inline-block; padding:3px 10px; border-radius:999px; font-size:11.5px; font-weight:700; white-space:nowrap; }
  .s-registered { background:#dbeafe; color:#1e40af; }
  .s-assigned { background:#fef3c7; color:#92400e; }
  .s-in_progress { background:#ffedd5; color:#9a3412; }
  .s-resolved { background:#dcfce7; color:#166534; }
  .s-closed { background:#e2e8f0; color:#334155; }
  .muted { color:var(--muted); font-size:12px; }

  /* Modal */
  #modalOverlay { position:fixed; inset:0; background:rgba(15,23,42,.55); display:none; align-items:flex-start; justify-content:center; padding:24px 12px; z-index:50; overflow-y:auto; }
  .modal { background:#fff; border-radius:14px; width:100%; max-width:940px; box-shadow:0 30px 80px rgba(0,0,0,.35); overflow:hidden; }
  .modal-head { background:var(--navy); color:#fff; padding:14px 20px; display:flex; justify-content:space-between; align-items:center; }
  .modal-body { padding:20px; max-height:80vh; overflow-y:auto; }
  .kv-grid { display:grid; grid-template-columns:repeat(auto-fit, minmax(200px, 1fr)); gap:10px; background:#f8fafc; border:1px solid var(--line); border-radius:10px; padding:12px; margin-bottom:14px; }
  .kv .k { font-size:11.5px; color:var(--muted); text-transform:uppercase; letter-spacing:.3px; }
  .kv .v { font-weight:600; margin-top:2px; word-break:break-word; }
  .sect { border:1px solid var(--line); border-radius:10px; padding:14px; margin-bottom:14px; }
  .sect h3 { margin:0 0 10px; font-size:15px; color:var(--navy); }
  .form-grid { display:grid; grid-template-columns:1fr 1fr; gap:10px; }
  @media (max-width:640px){ .form-grid { grid-template-columns:1fr; } }
  .form-grid label { display:block; font-size:12px; font-weight:600; color:#475569; margin-bottom:4px; }
  .form-grid select, .form-grid input, .form-grid textarea { width:100%; }
  .full { grid-column:1/-1; }
  .timeline { margin:0; padding-left:18px; }
  .timeline li { margin-bottom:8px; font-size:13px; }
  .hist-time { color:var(--muted); font-size:11.5px; }
  .transcript { background:#0f172a; color:#e2e8f0; padding:11px 13px; border-radius:8px; white-space:pre-wrap; font-size:12.5px; line-height:1.6; max-height:240px; overflow:auto; }
  #toast { position:fixed; bottom:22px; left:50%; transform:translateX(-50%); background:#0f172a; color:#fff; padding:11px 20px; border-radius:10px; font-weight:600; font-size:13px; box-shadow:0 8px 30px rgba(0,0,0,.3); display:none; z-index:100; }
</style>
</head>
<body>

<!-- LOGIN -->
<div id="loginView">
  <div class="login-card">
    <div class="login-top">
      <h1>⚡ KSEB Section Officer Desk</h1>
      <p>Complaint Management for Section Officers &amp; Supervising Officers</p>
      <p>സെക്ഷൻ ഓഫീസർ ഡെസ്ക് — പരാതികൾ കണ്ടെത്താനും പരിശോധിച്ച് അപ്‌ഡേറ്റ് ചെയ്യാനും</p>
      <span class="demo-badge">PROJECT DEMO PORTAL — Fictional section offices (not official KSEB portal)</span>
    </div>
    <div class="login-body">
      <div>
        <h3 style="margin:0 0 12px;color:var(--navy)">Sign in</h3>
        <div style="margin-bottom:10px">
          <label style="display:block;font-size:12px;font-weight:600;margin-bottom:4px">Username</label>
          <input id="loginUser" type="text" placeholder="e.g. sec2 or admin" style="width:100%">
        </div>
        <div style="margin-bottom:12px">
          <label style="display:block;font-size:12px;font-weight:600;margin-bottom:4px">Password</label>
          <input id="loginPass" type="password" placeholder="Password" style="width:100%" onkeydown="if(event.key==='Enter') doLogin()">
        </div>
        <button class="btn" style="width:100%" onclick="doLogin()">Sign in to Desk →</button>
        <div id="loginErr" class="err-box hidden"></div>
        <p class="muted" style="margin-top:16px">Default demo passwords:<br>• Section Officers (<code>sec1</code>–<code>sec6</code>): <code>kseb123</code><br>• Supervising Officer (<code>admin</code>): <code>admin123</code></p>
        <p class="muted"><a href="/tester" target="_blank" style="color:var(--blue)">🧪 Open Raw API Tester (/tester) ↗</a> to send test webhooks or API payloads.</p>
      </div>
      <div>
        <h3 style="margin:0 0 8px;color:var(--navy)">One-click demo login</h3>
        <div class="muted" style="margin-bottom:10px">Pick an officer card to sign in as that section office:</div>
        <div id="quickLogins"></div>
      </div>
    </div>
  </div>
</div>

<!-- APP -->
<div id="appView" class="hidden">
  <header class="appbar">
    <div>
      <h1>⚡ KSEB Section Officer Desk</h1>
      <div class="sub" id="whoAmI">Loading…</div>
    </div>
    <div style="display:flex;flex-wrap:wrap;gap:8px">
      <button class="btn btn-teal" onclick="simulateComplaint()">🧪 Simulate Samvaad Complaint</button>
      <button class="btn btn-gray" onclick="loadList()">🔄 Refresh</button>
      <button class="btn btn-gray" onclick="doLogout()">Sign out</button>
    </div>
  </header>

  <div class="wrap">
    <div class="office-banner">
      <div>
        <b id="officeTitle">—</b>
        <div class="muted" id="officeSub">—</div>
      </div>
      <div class="muted">Office assignment is enforced on server for section officers. Demo refs are stored in this backend DB (<code>is_official_kseb_ticket = 0</code>).</div>
    </div>

    <div class="tabs" id="scopeTabs"></div>

    <div class="stats" id="statsRow"></div>

    <div class="panel">
      <div class="filters">
        <input type="text" id="searchInput" placeholder="🔍 Find complaint by KSEB-… ID, Consumer No, Phone, Caller Name, Place or Complaint text…" oninput="onSearchInput()" onkeydown="if(event.key==='Enter') loadList()">
        <select id="statusFilter" onchange="App.status=this.value; loadList()">
          <option value="">All statuses</option>
          <option value="registered">Registered (New)</option>
          <option value="assigned">Assigned to Staff</option>
          <option value="in_progress">In Progress</option>
          <option value="resolved">Resolved</option>
          <option value="closed">Closed</option>
        </select>
        <select id="catFilter" onchange="App.category=this.value; loadList()">
          <option value="">All categories</option>
        </select>
        <button class="btn btn-sm" onclick="loadList()">Search</button>
        <button class="btn btn-gray btn-sm" onclick="resetFilters()">Reset</button>
      </div>
      <div class="hint">💡 ഉപഭോക്തൃ നമ്പർ, ഫോൺ നമ്പർ, KSEB നമ്പർ അല്ലെങ്കിൽ പേര് ടൈപ്പ് ചെയ്താൽ ഉടൻ ഫിൽട്ടർ ആകും. Click any row's <b>Open</b> to view details, transcript &amp; update status.</div>

      <div class="tbl-wrap">
        <table>
          <thead>
            <tr>
              <th>Ref ID</th>
              <th>Consumer #</th>
              <th>Category</th>
              <th>Caller &amp; Phone</th>
              <th>Location</th>
              <th>Section Office</th>
              <th>Status</th>
              <th>Received</th>
              <th></th>
            </tr>
          </thead>
          <tbody id="rowsBody"><tr><td colspan="9" class="muted">Loading complaints…</td></tr></tbody>
        </table>
      </div>
    </div>
  </div>
</div>

<!-- DETAIL MODAL -->
<div id="modalOverlay" onclick="if(event.target===this) closeModal()">
  <div class="modal">
    <div class="modal-head">
      <div id="modalTitle" style="font-weight:700;font-size:17px">Complaint</div>
      <button class="btn btn-gray btn-sm" onclick="closeModal()">✕ Close</button>
    </div>
    <div class="modal-body" id="modalContent">Loading…</div>
  </div>
</div>

<div id="toast"></div>

<script>
var STATUS_LABELS = {
  "registered": "Registered (New)",
  "assigned": "Assigned to Staff",
  "in_progress": "In Progress",
  "resolved": "Resolved",
  "closed": "Closed"
};
var QUICK_LOGINS = [
  { u: "admin", p: "admin123", title: "Supervising Officer (All Offices)", sub: "Sees all 6 demo offices, unassigned pool, can assign complaints to any section" },
  { u: "sec1", p: "kseb123", title: "SEC-01 · Thalassery North", sub: "Thalassery North, Logeshwaram, Neerkunnam, Palayam" },
  { u: "sec2", p: "kseb123", title: "SEC-02 · Thalassery South", sub: "Thalassery South, Dharmadam, Chokli Road, Pokkunnu" },
  { u: "sec3", p: "kseb123", title: "SEC-03 · Tellicherry Seaport", sub: "Tellicherry Town, Beach Road, Fort Road, Seaport" },
  { u: "sec4", p: "kseb123", title: "SEC-04 · Anjarakandy", sub: "Anjarakandy, Kannavam, Mambalam" },
  { u: "sec5", p: "kseb123", title: "SEC-05 · Pinarayi", sub: "Pinarayi, Keezhallur, Kadirur" },
  { u: "sec6", p: "kseb123", title: "SEC-06 · Peravoor", sub: "Peravoor, Kanichar Road, Koottupuzha Road" }
];

var App = { token: "", user: null, offices: [], scope: "office", officeId: "", status: "", category: "", q: "" };
var storeFallback = {};
var searchTimer = null;

function storeSet(k, v) { storeFallback[k] = v; try { sessionStorage.setItem(k, v); } catch (e) {} }
function storeGet(k) { try { var v = sessionStorage.getItem(k); if (v) return v; } catch (e) {} return storeFallback[k] || ""; }
function storeDel(k) { delete storeFallback[k]; try { sessionStorage.removeItem(k); } catch (e) {} }

function esc(s) {
  return String(s == null ? "" : s).replace(/[&<>"']/g, function (ch) {
    return { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[ch];
  });
}

function fmtDate(iso) {
  if (!iso) return "—";
  try { return new Date(iso).toLocaleString("en-IN", { hour12: false, day: "2-digit", month: "short", hour: "2-digit", minute: "2-digit" }); }
  catch (e) { return iso; }
}

function statusBadge(s, label) {
  var cls = "s-" + s;
  return '<span class="pill ' + cls + '">' + esc(label || STATUS_LABELS[s] || s) + "</span>";
}

function toast(msg) {
  var t = document.getElementById("toast");
  t.textContent = msg;
  t.style.display = "block";
  setTimeout(function () { t.style.display = "none"; }, 2800);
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
  try { data = await r.json(); } catch (e) { data = { ok: false, error: "Server returned non-JSON (" + r.status + ")" }; }
  if (r.status === 401 && !skipAuthRedirect && path.indexOf("/api/officer/login") === -1) {
    forceLogin("Session expired — please sign in again.");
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

/* ------------------- Login ------------------- */
function renderQuickLogins() {
  var h = "";
  for (var i = 0; i < QUICK_LOGINS.length; i++) {
    var q = QUICK_LOGINS[i];
    var border = i === 0 ? ' style="border-color:#93c5fd;background:#eff6ff"' : "";
    h += '<button class="quick-card"' + border + ' onclick="quickLogin(\'' + q.u + '\',\'' + q.p + '\')">' +
      '<div style="font-weight:700;color:#0b2545">' + esc(q.title) + '</div>' +
      '<div class="muted">' + esc(q.sub) + '</div>' +
      '<div class="muted" style="margin-top:3px">User: <code>' + esc(q.u) + '</code> · Pass: <code>' + esc(q.p) + '</code></div>' +
      "</button>";
  }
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
  errEl.classList.add("hidden");
  try {
    var res = await api("/api/officer/login", "POST", { username: u, password: p }, true);
    App.token = res.token;
    App.user = res.user;
    storeSet("officer_token", App.token);
    afterLoginInit();
  } catch (e) {
    errEl.textContent = e.message || "Login failed.";
    errEl.classList.remove("hidden");
  }
}

async function doLogout() {
  try { await api("/api/officer/logout", "POST", {}); } catch (e) {}
  storeDel("officer_token");
  forceLogin("");
}

function forceLogin(msg) {
  App.token = "";
  App.user = null;
  storeDel("officer_token");
  document.getElementById("appView").classList.add("hidden");
  document.getElementById("loginView").classList.remove("hidden");
  closeModal();
  var errEl = document.getElementById("loginErr");
  if (msg) { errEl.textContent = msg; errEl.classList.remove("hidden"); }
  else { errEl.classList.add("hidden"); }
}

function afterLoginInit() {
  App.scope = App.user.role === "super_admin" ? "all" : "office";
  App.officeId = "";
  App.status = "";
  App.category = "";
  App.q = "";
  document.getElementById("searchInput").value = "";
  document.getElementById("statusFilter").value = "";
  document.getElementById("loginView").classList.add("hidden");
  document.getElementById("appView").classList.remove("hidden");
  document.getElementById("whoAmI").textContent = App.user.full_name + " (" + (App.user.role === "super_admin" ? "Supervising Officer" : "Section Officer") + ")";
  loadList();
}

/* ------------------- Dashboard & List ------------------- */
function renderTabs() {
  var isSuper = App.user.role === "super_admin";
  var h = "";
  if (isSuper) {
    h += '<button class="tab-btn ' + (App.scope === "all" ? "active" : "") + '" onclick="setScope(\'all\')">🌐 All Section Offices</button>';
    h += '<button class="tab-btn ' + (App.scope === "unassigned" ? "active" : "") + '" onclick="setScope(\'unassigned\')">📥 Unassigned Pool</button>';
    h += '<label class="muted" style="margin-left:6px">Specific office:</label> <select onchange="onPickOffice(this.value)"><option value="">Select office…</option>';
    for (var i = 0; i < App.offices.length; i++) {
      var o = App.offices[i];
      var sel = String(o.id) === String(App.officeId) ? " selected" : "";
      h += '<option value="' + o.id + '"' + sel + ">SEC-0" + o.id + " · " + esc(o.name) + "</option>";
    }
    h += "</select>";
  } else {
    h += '<button class="tab-btn ' + (App.scope === "office" ? "active" : "") + '" onclick="setScope(\'office\')">📋 My Section Office (' + esc(App.user.section_office_name || "") + ")</button>";
    h += '<button class="tab-btn ' + (App.scope === "unassigned" ? "active" : "") + '" onclick="setScope(\'unassigned\')">📥 Unassigned Pool (claimable)</button>';
  }
  document.getElementById("scopeTabs").innerHTML = h;
}

function setScope(s) { App.scope = s; App.officeId = ""; loadList(); }
function onPickOffice(v) { App.officeId = v; App.scope = v ? "office" : "all"; loadList(); }

function onSearchInput() {
  App.q = document.getElementById("searchInput").value;
  if (searchTimer) clearTimeout(searchTimer);
  searchTimer = setTimeout(function () { loadList(); }, 250);
}

function resetFilters() {
  App.q = ""; App.status = ""; App.category = "";
  document.getElementById("searchInput").value = "";
  document.getElementById("statusFilter").value = "";
  document.getElementById("catFilter").value = "";
  loadList();
}

async function loadList() {
  try {
    var qs = "?scope=" + encodeURIComponent(App.scope) + "&q=" + encodeURIComponent(App.q) +
      "&status=" + encodeURIComponent(App.status) + "&category=" + encodeURIComponent(App.category) +
      "&office_id=" + encodeURIComponent(App.officeId);
    var d = await api("/api/officer/dashboard" + qs, "GET");
    App.offices = d.offices || App.offices || [];

    // Office banner
    var isSuper = App.user.role === "super_admin";
    if (isSuper) {
      if (App.scope === "unassigned") {
        document.getElementById("officeTitle").textContent = "Unassigned Pool — complaints not yet mapped to a section office";
        document.getElementById("officeSub").textContent = "Assign them to one of the 6 demo section offices from inside Open → Update.";
      } else if (App.scope === "office" && App.officeId) {
        var found = App.offices.filter(function (x) { return String(x.id) === String(App.officeId); })[0];
        document.getElementById("officeTitle").textContent = found ? found.name : "Selected Office";
        document.getElementById("officeSub").textContent = found ? ("Areas: " + found.area_text + " (Demo office)") : "";
      } else {
        document.getElementById("officeTitle").textContent = "All Section Offices — overall complaint view";
        document.getElementById("officeSub").textContent = "All 6 demo section offices combined (use search bar above to find specific complaints).";
      }
    } else {
      if (App.scope === "unassigned") {
        document.getElementById("officeTitle").textContent = "Unassigned Pool — claim complaints for your section office";
        document.getElementById("officeSub").textContent = "Open a complaint and save to assign it to " + (App.user.section_office_name || "your office") + ".";
      } else {
        document.getElementById("officeTitle").textContent = App.user.section_office_name || "My Section Office";
        document.getElementById("officeSub").textContent = "Section Officer Desk — complaints assigned to your section office (" + App.user.username + ")";
      }
    }

    renderTabs();

    // Stats cards (click to filter):
    var st = d.stats || {};
    var cards = [
      { key: "", label: "Total in view", val: st.total || 0, col: "#0b2545" },
      { key: "registered", label: "New / Registered", val: st.registered || 0, col: "#1d4ed8" },
      { key: "assigned", label: "Assigned", val: st.assigned || 0, col: "#b45309" },
      { key: "in_progress", label: "In Progress", val: st.in_progress || 0, col: "#c2410c" },
      { key: "resolved", label: "Resolved", val: st.resolved || 0, col: "#15803d" },
      { key: "closed", label: "Closed", val: st.closed || 0, col: "#475569" }
    ];
    var sh = "";
    for (var i = 0; i < cards.length; i++) {
      var c = cards[i];
      sh += '<div class="stat ' + (App.status === c.key ? "active" : "") + '" onclick="App.status=\'' + c.key + '\';document.getElementById(\'statusFilter\').value=\'' + c.key + '\';loadList()">' +
        '<div class="n" style="color:' + c.col + '">' + c.val + '</div><div class="l">' + c.label + "</div></div>";
    }
    document.getElementById("statsRow").innerHTML = sh;

    // Category dropdown options preserving current selection:
    var ch = '<option value="">All categories</option>';
    var cats = d.categories || [];
    for (var j = 0; j < cats.length; j++) {
      ch += '<option value="' + esc(cats[j]) + '"' + (cats[j] === App.category ? " selected" : "") + ">" + esc(cats[j]) + "</option>";
    }
    document.getElementById("catFilter").innerHTML = ch;

    var cs = d.complaints || [];
    if (!cs.length) {
      document.getElementById("rowsBody").innerHTML = '<tr><td colspan="9" class="muted" style="padding:24px;text-align:center">No complaints match your search/filter in this view.<br>Try clearing filters or click <b>🧪 Simulate Samvaad Complaint</b> above.</td></tr>';
      return;
    }
    var rowsHtml = "";
    for (var k = 0; k < cs.length; k++) {
      var r = cs[k];
      rowsHtml += '<tr class="row">' +
        '<td><span class="ref-id">' + esc(r.complaint_id) + "</span></td>" +
        '<td class="mono">' + (r.consumer_number ? esc(r.consumer_number) : '<span class="muted">—</span>') + "</td>" +
        "<td><b>" + esc(r.complaint_category || "—") + "</b>" + (r.subcategory ? '<div class="muted">' + esc(r.subcategory) + "</div>" : "") + "</td>" +
        "<td>" + esc(r.caller_name || "Caller") + '<div class="mono muted">' + esc(r.contact_number || "") + "</div></td>" +
        "<td>" + esc(r.location || "—") + "</td>" +
        "<td>" + esc(r.section_office_name || "Unassigned") + "</td>" +
        "<td>" + statusBadge(r.status, r.status_label) + "</td>" +
        '<td class="muted">' + esc(fmtDate(r.created_at)) + "</td>" +
        '<td><button class="btn btn-sm" onclick="openDetail(\'' + esc(r.complaint_id) + '\')">Open</button></td>' +
        "</tr>";
    }
    document.getElementById("rowsBody").innerHTML = rowsHtml;
  } catch (e) {
    document.getElementById("rowsBody").innerHTML = '<tr><td colspan="9" style="color:#b91c1c;padding:18px">Error loading complaints: ' + esc(e.message) + "</td></tr>";
  }
}

async function simulateComplaint() {
  try {
    var d = await api("/api/officer/demo-sample", "POST", { office_id: App.officeId || 0 });
    toast("✔ Sample complaint " + d.complaint_id + " created in " + (d.office_name || "Unassigned"));
    App.q = "";
    document.getElementById("searchInput").value = "";
    if (App.scope === "unassigned") { App.scope = App.user.role === "super_admin" ? "all" : "office"; App.officeId = ""; }
    await loadList();
    await openDetail(d.complaint_id);
  } catch (e) {
    toast("Could not create sample: " + e.message);
  }
}

/* ------------------- Detail & Update Modal ------------------- */
async function openDetail(cid) {
  document.getElementById("modalOverlay").style.display = "flex";
  document.getElementById("modalTitle").textContent = cid + " — Complaint Details";
  document.getElementById("modalContent").textContent = "Loading…";
  try {
    var d = await api("/api/officer/complaints/" + encodeURIComponent(cid), "GET");
    renderDetail(d.complaint);
  } catch (e) {
    document.getElementById("modalContent").innerHTML = '<div class="err-box">' + esc(e.message) + "</div>";
  }
}

function closeModal() {
  document.getElementById("modalOverlay").style.display = "none";
}

function renderDetail(c) {
  var h = "";
  h += '<div style="margin-bottom:12px">' + statusBadge(c.status, c.status_label) +
    ' <span class="muted">is_official_kseb_ticket = ' + c.is_official_kseb_ticket + " (project DB record, not official WSS)</span></div>";

  h += '<div class="kv-grid">' +
    '<div class="kv"><div class="k">Consumer Number</div><div class="v mono">' + esc(c.consumer_number || "Not given") + "</div></div>" +
    '<div class="kv"><div class="k">Category</div><div class="v">' + esc(c.complaint_category || "—") + "</div></div>" +
    '<div class="kv"><div class="k">Subcategory</div><div class="v">' + esc(c.subcategory || "—") + "</div></div>" +
    '<div class="kv"><div class="k">Caller Name</div><div class="v">' + esc(c.caller_name || "Not given") + "</div></div>" +
    '<div class="kv"><div class="k">Contact Phone</div><div class="v mono">' + esc(c.contact_number || "—") + "</div></div>" +
    '<div class="kv"><div class="k">Section Office</div><div class="v">' + esc(c.section_office_name) + "</div></div>" +
    '<div class="kv"><div class="k">Assigned Field Staff</div><div class="v">' + esc(c.assigned_to_name || "—") + "</div></div>" +
    '<div class="kv"><div class="k">Complaint Time (UTC)</div><div class="v">' + esc(c.created_at) + "</div></div>" +
    '<div class="kv full" style="grid-column:1/-1"><div class="k">Location</div><div class="v">' + esc(c.location || "—") + "</div></div>" +
    '<div class="kv" style="grid-column:1/-1"><div class="k">Complaint Description</div><div class="v" style="white-space:pre-wrap;font-weight:500">' + esc(c.description || "—") + "</div></div>" +
    "</div>";

  // Update form:
  h += '<div class="sect"><h3>✏️ Update Complaint Status &amp; Assignment</h3>';
  if (c.can_update_status === false) {
    h += '<div class="muted">This complaint belongs to another section office — only viewing info shared with you is restricted.</div></div>';
  } else {
    h += '<div class="form-grid">';
    h += '<div><label>Status</label><select id="mStatus">';
    for (var key in STATUS_LABELS) {
      if (STATUS_LABELS.hasOwnProperty(key)) {
        h += '<option value="' + key + '"' + (key === c.status ? " selected" : "") + ">" + STATUS_LABELS[key] + "</option>";
      }
    }
    h += "</select></div>";

    if (c.can_assign_any_office) {
      h += '<div><label>Section Office Assignment (Supervising Officer)</label><select id="mOffice"><option value="0">Unassigned</option>';
      for (var oi = 0; oi < App.offices.length; oi++) {
        var oo = App.offices[oi];
        var sel = c.section_office_id === oo.id ? " selected" : "";
        h += '<option value="' + oo.id + '"' + sel + ">SEC-0" + oo.id + " · " + esc(oo.name) + "</option>";
      }
      h += "</select></div>";
    } else {
      h += "<div><label>Your Section Office</label><input type='text' value='" + esc(c.section_office_id ? c.section_office_name : App.user.section_office_name + " (auto-assigned on save)") + "' disabled></div>";
    }

    h += '<div><label>Assign Field Staff / Line Inspector</label><input id="mStaff" type="text" value="' + esc(c.assigned_to_name || "") + '" placeholder="e.g. LI Ramesh, gang 1"></div>';
    h += '<div><label>Officer Remark / Action Note</label><input id="mRemark" type="text" placeholder="Visited spot, lineman sent, meter checked…"></div>';
    h += '<div class="full"><button class="btn btn-teal" onclick="saveDetailUpdate(\'' + esc(c.complaint_id) + '\',' + (c.section_office_id === null && !c.can_assign_any_office ? "true" : "false") + ')">💾 Save Update</button> <span class="muted">Changes are logged in history below.</span></div>';
    h += "</div></div>";
  }

  // Linked Samvaad call transcript:
  h += '<div class="sect"><h3>📞 Caller Call Info &amp; Transcript</h3>';
  if (c.call_log) {
    var cl = c.call_log;
    h += '<div class="muted" style="margin-bottom:6px">Phone: <b>' + esc(cl.phone_number || "—") + "</b> · Duration: " + esc(cl.duration_seconds != null ? cl.duration_seconds + "s" : "—") + " · Status: " + esc(cl.call_status || "") + "</div>";
    if (cl.summary) h += '<p style="margin:0 0 8px"><b>Summary:</b> ' + esc(cl.summary) + "</p>";
    if (cl.transcript_text) h += '<div class="transcript">' + esc(cl.transcript_text) + "</div>";
    if (!cl.transcript_text && !cl.summary) h += '<div class="muted">Linked call log saved; open transcript JSON below.</div>';
  } else if (c.call_id) {
    h += '<div class="muted">Call ID saved with complaint: <code>' + esc(c.call_id) + '</code> — post-call webhook log has not arrived yet (it arrives after the call ends).</div>';
  } else {
    h += '<div class="muted">No linked call ID on this complaint. (Tip: pass Samvaad call ID in tool param <code>call_id</code> to link transcripts here automatically!)</div>';
  }
  h += "</div>";

  // Related:
  if (c.related && c.related.length) {
    h += '<div class="sect"><h3>🔁 Other Complaints from Same Consumer / Phone</h3>';
    for (var ri = 0; ri < c.related.length; ri++) {
      var rr = c.related[ri];
      h += '<div style="margin-bottom:4px"><a href="#" onclick="openDetail(\'' + esc(rr.complaint_id) + '\');return false" style="color:#1d4ed8;font-weight:600">' + esc(rr.complaint_id) + "</a> — " + esc(rr.complaint_category || "") + ' <span class="muted">' + esc(rr.status) + " (" + esc(fmtDate(rr.created_at)) + ")</span></div>";
    }
    h += "</div>";
  }

  // History:
  h += '<div class="sect"><h3>🕓 Status &amp; Assignment History</h3>';
  if (!c.history || !c.history.length) {
    h += '<div class="muted">No officer updates yet. Initial status: registered.</div>';
  } else {
    h += '<ul class="timeline">';
    for (var hi = 0; hi < c.history.length; hi++) {
      var hh = c.history[hi];
      h += "<li><b>" + esc(STATUS_LABELS[hh.new_status] || hh.new_status) + "</b>" +
        (hh.old_status && hh.old_status !== hh.new_status ? " (from " + esc(STATUS_LABELS[hh.old_status] || hh.old_status) + ")" : "") +
        (hh.old_office_name !== hh.new_office_name ? " · Office: " + esc(hh.old_office_name) + " → <b>" + esc(hh.new_office_name) + "</b>" : "") +
        (hh.remark ? '<div>“' + esc(hh.remark) + '”</div>' : "") +
        '<div class="hist-time">' + esc(hh.changed_by) + " · " + esc(fmtDate(hh.created_at)) + "</div></li>";
    }
    h += "</ul>";
  }
  h += "</div>";

  // Raw JSON for debugging:
  h += '<div class="sect"><details><summary style="cursor:pointer;font-weight:600">Raw JSON sent by Samvaad</summary><div class="transcript" style="margin-top:8px">' + esc(JSON.stringify(c.raw || {}, null, 2)) + "</div></details></div>";

  document.getElementById("modalContent").innerHTML = h;
}

async function saveDetailUpdate(cid, autoClaim) {
  var body = {
    status: document.getElementById("mStatus").value,
    assigned_to_name: document.getElementById("mStaff").value,
    remark: document.getElementById("mRemark").value
  };
  var offSel = document.getElementById("mOffice");
  if (offSel) {
    body.section_office_id = Number(offSel.value);
  }
  if (autoClaim && App.user && App.user.section_office_id) {
    body.section_office_id = App.user.section_office_id;
  }
  try {
    await api("/api/officer/complaints/" + encodeURIComponent(cid) + "/update", "POST", body);
    toast("✔ Saved changes for " + cid);
    await openDetail(cid);
    await loadList();
  } catch (e) {
    toast("Could not save: " + e.message);
  }
}

// Close modal with Escape key
document.addEventListener("keydown", function (ev) {
  if (ev.key === "Escape") closeModal();
});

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
