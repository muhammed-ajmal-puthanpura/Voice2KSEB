"""Self-contained HTML dashboard for the Samvaad backend (no external CDNs or internet assets)."""

DASHBOARD_HTML = r"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Samvaad Voice Agent — Complaint & Call Log Backend</title>
<style>
  :root { --bg: #0f172a; --card: #ffffff; --ink: #0f172a; --muted: #64748b; --line: #e2e8f0; --brand: #0d9488; --brand-dark: #0f766e; --amber: #b45309; }
  * { box-sizing: border-box; }
  body { margin: 0; font-family: "Segoe UI", system-ui, -apple-system, sans-serif; background: #f1f5f9; color: var(--ink); }
  header { background: var(--bg); color: #f8fafc; padding: 18px 24px; }
  header h1 { margin: 0 0 4px; font-size: 20px; }
  header p { margin: 2px 0; color: #94a3b8; font-size: 13px; }
  .wrap { max-width: 1400px; margin: 0 auto; padding: 18px 20px 40px; }
  .stats { display: grid; grid-template-columns: repeat(auto-fit, minmax(200px, 1fr)); gap: 12px; margin-bottom: 14px; }
  .stat { background: var(--card); border: 1px solid var(--line); border-radius: 12px; padding: 14px 16px; }
  .stat .num { font-size: 28px; font-weight: 700; color: var(--brand-dark); }
  .stat .lbl { font-size: 13px; color: var(--muted); }
  .box { background: var(--card); border: 1px solid var(--line); border-radius: 12px; padding: 16px; margin-bottom: 16px; }
  .box h2 { margin: 0 0 10px; font-size: 16px; }
  .row { display: flex; flex-wrap: wrap; gap: 10px; align-items: center; }
  .pill { display: inline-block; padding: 3px 10px; border-radius: 999px; background: #ecfdf5; color: #047857; font-size: 12px; font-weight: 600; }
  .pill.blue { background: #eff6ff; color: #1d4ed8; }
  button { cursor: pointer; font-family: inherit; }
  .btn { border: none; background: var(--brand); color: #fff; padding: 9px 14px; border-radius: 8px; font-size: 13px; font-weight: 600; }
  .btn:hover { background: var(--brand-dark); }
  .btn.sec { background: #e2e8f0; color: #1e293b; }
  .btn.small { padding: 4px 9px; font-size: 11.5px; border-radius: 6px; }
  pre.code { background: #0f172a; color: #e2e8f0; padding: 10px 12px; border-radius: 8px; font-size: 12px; overflow-x: auto; margin: 8px 0; }
  .grid2 { display: grid; grid-template-columns: 1fr; gap: 16px; }
  @media (min-width: 1100px) { .grid2 { grid-template-columns: 1fr 1fr; } }
  .tbl-wrap { overflow-x: auto; max-height: 560px; overflow-y: auto; }
  table { width: 100%; border-collapse: collapse; font-size: 12.5px; }
  th { position: sticky; top: 0; background: #f8fafc; text-align: left; padding: 9px 8px; border-bottom: 2px solid var(--line); color: #334155; white-space: nowrap; }
  td { padding: 8px; border-bottom: 1px solid #f1f5f9; vertical-align: top; word-break: break-word; min-width: 80px; }
  .ref { font-weight: 700; color: var(--brand-dark); white-space: nowrap; }
  .muted { color: var(--muted); font-size: 12px; }
  details pre { background: #f8fafc; border: 1px solid var(--line); padding: 8px; border-radius: 6px; max-width: 380px; max-height: 260px; overflow: auto; font-size: 11px; white-space: pre-wrap; }
  .status-line { font-size: 12px; color: var(--muted); }
</style>
</head>
<body>
<header>
  <h1>⚡ KSEB Voice Agent — Backend &amp; Database (for Samvaad)</h1>
  <p>Stores complaints sent DURING the call by your voice agent, and call logs delivered AFTER each call.</p>
  <p style="color:#cbd5e1">ഇത് നിങ്ങളുടെ പ്രോജക്ടിന്റെ ഡാറ്റാബേസ് ആണ് — ഔദ്യോഗിക KSEB WSS വെബ്സൈറ്റ് അല്ല. കോൾ ടെസ്റ്റ് ഡാറ്റ ഇവിടെ റിയൽ ടൈമിൽ വരും.</p>
</header>

<div class="wrap">
  <div class="stats">
    <div class="stat"><div class="num" id="cCount">0</div><div class="lbl">Complaints registered (during calls)</div></div>
    <div class="stat"><div class="num" id="lCount">0</div><div class="lbl">Call logs received (after calls)</div></div>
    <div class="stat"><div class="num" id="dbStatus" style="font-size:18px;color:#047857">● Online</div><div class="lbl" id="lastUpdate">Connecting…</div></div>
  </div>

  <div class="box">
    <h2>🔗 Exact URLs to paste into Samvaad</h2>
    <div class="muted" style="margin-bottom:8px">Your public base URL right now: <code id="baseUrlText"></code></div>
    <div class="row" style="margin-bottom:6px"><span class="pill">1. Post-call webhook</span> <code id="webhookUrlText"></code> <button class="btn small sec" onclick="copyText(document.getElementById('webhookUrlText').textContent)">Copy URL</button></div>
    <div class="row"><span class="pill blue">2. API tool (POST)</span> <code id="toolUrlText"></code> <button class="btn small sec" onclick="copyText(document.getElementById('toolUrlText').textContent)">Copy URL</button></div>
    <div class="row" style="margin-top:12px">
      <button class="btn" onclick="sendTestComplaint()">🧪 Send Test Complaint (POST /complaints)</button>
      <button class="btn" onclick="sendTestWebhook()">🧪 Send Test Call Log (POST /webhook/call-logs)</button>
      <button class="btn sec" onclick="loadData()">🔄 Refresh</button>
      <span class="status-line" id="liveHint">Auto-refreshes every 4 seconds.</span>
    </div>
    <div class="muted" style="margin-top:8px">Test buttons above send sample rows so you can verify this backend &amp; DB immediately. Rows from real Samvaad calls appear here automatically.</div>
    <pre class="code" id="testOut">Click one of the test buttons above to see the live JSON response here.</pre>
  </div>

  <div class="grid2">
    <div class="box">
      <h2>📋 Registered Complaints (<code>POST /complaints</code>)</h2>
      <div class="tbl-wrap">
        <table>
          <thead><tr><th>Ref ID</th><th>Category / Sub</th><th>Caller / Phone</th><th>Consumer #</th><th>Description &amp; Location</th><th>Time / Raw</th></tr></thead>
          <tbody id="complaintsBody"><tr><td colspan="6" class="muted">No complaints yet — send a test complaint or a Samvaad call!</td></tr></tbody>
        </table>
      </div>
    </div>

    <div class="box">
      <h2>☎️ Call Logs (<code>POST /webhook/call-logs</code>)</h2>
      <div class="tbl-wrap">
        <table>
          <thead><tr><th>Phone / Call ID</th><th>Duration / Status</th><th>Summary</th><th>Transcript / Raw JSON</th><th>Received</th></tr></thead>
          <tbody id="logsBody"><tr><td colspan="5" class="muted">No call logs yet — finish a call on Samvaad or send a test log!</td></tr></tbody>
        </table>
      </div>
    </div>
  </div>
</div>

<script>
function esc(s) {
  return String(s == null ? "" : s).replace(/[&<>"']/g, function (ch) {
    return { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[ch];
  });
}

function shortTime(iso) {
  if (!iso) return "";
  try {
    var d = new Date(iso);
    return d.toLocaleString("en-IN", { hour12: false });
  } catch (e) { return String(iso); }
}

function copyText(t) {
  if (navigator.clipboard && navigator.clipboard.writeText) {
    navigator.clipboard.writeText(t).then(function () {}, function () {});
  }
  document.getElementById("liveHint").textContent = "Copied URL to clipboard ✔";
}

function renderAll(d) {
  document.getElementById("cCount").textContent = d.complaints_count || 0;
  document.getElementById("lCount").textContent = d.call_logs_count || 0;
  document.getElementById("dbStatus").textContent = "● Connected";
  document.getElementById("lastUpdate").textContent = "Updated " + new Date().toLocaleTimeString();

  var cs = d.complaints || [];
  var cHtml = "";
  for (var i = 0; i < cs.length; i++) {
    var c = cs[i];
    cHtml += "<tr>" +
      '<td class="ref">' + esc(c.complaint_id) + '<div class="muted">' + esc(c.status) + "</div></td>" +
      "<td><b>" + esc(c.complaint_category || "—") + "</b>" + (c.subcategory ? '<div class="muted">' + esc(c.subcategory) + "</div>" : "") + "</td>" +
      "<td>" + esc(c.caller_name || "—") + '<div class="muted">' + esc(c.contact_number || "—") + "</div></td>" +
      "<td>" + (c.consumer_number ? "<code>" + esc(c.consumer_number) + "</code>" : '<span class="muted">not given</span>') + "</td>" +
      "<td>" + esc(c.description || "") + (c.location ? '<div class="muted">📍 ' + esc(c.location) + "</div>" : "") + "</td>" +
      '<td><div class="muted">' + esc(shortTime(c.created_at)) + '</div><details><summary style="cursor:pointer;color:#0d9488">Raw JSON</summary><pre>' + esc(JSON.stringify(c.raw, null, 2)) + "</pre></details></td>" +
      "</tr>";
  }
  if (cHtml) document.getElementById("complaintsBody").innerHTML = cHtml;

  var ls = d.call_logs || [];
  var lHtml = "";
  for (var j = 0; j < ls.length; j++) {
    var l = ls[j];
    lHtml += "<tr>" +
      "<td><b>" + esc(l.phone_number || "—") + "</b>" + (l.external_call_id ? '<div class="muted" style="font-size:10.5px">' + esc(l.external_call_id) + "</div>" : "") + "</td>" +
      "<td>" + (l.duration_seconds != null ? esc(l.duration_seconds) + "s" : "—") + '<div class="muted">' + esc(l.call_status || "") + "</div></td>" +
      "<td>" + esc(l.summary || "—") + "</td>" +
      "<td>" + (l.transcript_text ? '<details open><summary style="cursor:pointer;color:#0d9488">Transcript</summary><pre>' + esc(l.transcript_text) + "</pre></details>" : "") +
      '<details><summary style="cursor:pointer;color:#475569;font-size:11.5px">Full raw JSON</summary><pre>' + esc(JSON.stringify(l.raw, null, 2)) + "</pre></details></td>" +
      '<td class="muted">' + esc(shortTime(l.received_at)) + "</td>" +
      "</tr>";
  }
  if (lHtml) document.getElementById("logsBody").innerHTML = lHtml;
}

async function loadData() {
  try {
    var r = await fetch("/api/summary?limit=40", { cache: "no-store" });
    var d = await r.json();
    if (d.ok) renderAll(d);
  } catch (e) {
    document.getElementById("dbStatus").textContent = "⚠ Reconnecting…";
    document.getElementById("dbStatus").style.color = "#b45309";
  }
}

async function postJson(path, payload) {
  var r = await fetch(path, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload)
  });
  var d = await r.json();
  return { status: r.status, body: d };
}

var DEMO_ROUTE_SAMPLES = [
  { cn: "6000100001", name: "Sajeev Kumar K.", loc: "Logeshwaram, Thalassery North", label: "SEC-01 Thalassery North (login: sec1 / kseb123)" },
  { cn: "6000200001", name: "Suresh Babu K.", loc: "Dharmadam, Thalassery South", label: "SEC-02 Thalassery South (login: sec2 / kseb123)" },
  { cn: "6000300001", name: "Prakashan P.", loc: "Fort Road, Tellicherry Town", label: "SEC-03 Tellicherry Seaport (login: sec3 / kseb123)" },
  { cn: "6000400001", name: "Baburaj K.V.", loc: "Anjarakandy market road", label: "SEC-04 Anjarakandy (login: sec4 / kseb123)" },
  { cn: "6000500001", name: "Vijesh Kumar K.", loc: "Pinarayi panchayat road", label: "SEC-05 Pinarayi (login: sec5 / kseb123)" },
  { cn: "6000600001", name: "Thomas George", loc: "Kanichar Road, Peravoor", label: "SEC-06 Peravoor (login: sec6 / kseb123)" }
];

async function sendTestComplaint() {
  var n = Math.floor(1000 + Math.random() * 9000);
  var cats = ["NO POWER RELATED", "STREETLIGHT RELATED", "VOLTAGE RELATED", "METER RELATED", "LINE RELATED", "POLE RELATED", "BILLING RELATED"];
  var cat = cats[n % cats.length];
  var pick = DEMO_ROUTE_SAMPLES[Math.floor(Math.random() * DEMO_ROUTE_SAMPLES.length)];
  var payload = {
    consumer_number: cat === "STREETLIGHT RELATED" ? "" : pick.cn,
    complaint_category: cat,
    description: "Test call complaint from " + pick.loc + ": caller reported " + cat.toLowerCase() + ".",
    contact_number: "9" + String(Math.floor(100000000 + Math.random() * 899999999)),
    caller_name: pick.name || "Caller",
    location: pick.loc
  };
  if (!payload.consumer_number) delete payload.consumer_number;
  var res = await postJson("/complaints", payload);
  var extraLine = "";
  if (res.body && res.body.complaint_id) {
    try {
      var st = await fetch("/complaints/status?complaint_id=" + encodeURIComponent(res.body.complaint_id)).then(function (r) { return r.json(); });
      extraLine = "\n\nRouted to Section Office: " + (st.section_office_name || "Unassigned Pool") +
        (st.section_office_code ? " (" + st.section_office_code + ")" : "") +
        "\nOpen / (Officer Dashboard) -> sign in as the Section Officer for that office to see it in their queue.";
    } catch (e) {}
  }
  document.getElementById("testOut").textContent = "POST /complaints → HTTP " + res.status + "\n" + JSON.stringify(res.body, null, 2) + extraLine;
  await loadData();
}

async function sendTestWebhook() {
  var id = Math.floor(100000 + Math.random() * 899999);
  var payload = {
    call_id: "test_call_" + id,
    interaction_id: "int_" + id,
    caller_phone: "+91 98" + String(Math.floor(10000000 + Math.random() * 89999999)),
    duration_seconds: 35 + (id % 120),
    call_status: "COMPLETED",
    ai_summary: "Caller reported a power issue and received a reference number.",
    transcript: [
      { speaker: "agent", text: "നമസ്കാരം, കെ എസ് ഇ ബി സഹായ ഡെമോയിലേക്ക് സ്വാഗതം. ഏത് പ്രശ്നമാണ്?" },
      { speaker: "user", text: "ഞങ്ങളുടെ വീട്ടിൽ കഴിഞ്ഞ മൂന്ന് മണിക്കൂറായി കറന്റ് ഇല്ല." }
    ]
  };
  var res = await postJson("/webhook/call-logs", payload);
  document.getElementById("testOut").textContent = "POST /webhook/call-logs → HTTP " + res.status + "\n" + JSON.stringify(res.body, null, 2);
  await loadData();
}

(function init() {
  var origin = window.location.origin;
  document.getElementById("baseUrlText").textContent = origin;
  document.getElementById("webhookUrlText").textContent = origin + "/webhook/call-logs";
  document.getElementById("toolUrlText").textContent = origin + "/complaints";
  loadData();
  setInterval(loadData, 4000);
})();
</script>
</body>
</html>
"""
