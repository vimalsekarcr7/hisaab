// Caseworker dashboard (owned by the casework agent). Plain ES module, no build step.
// API: backend/app/routes/casework.py (guarded by auth.require_caseworker). Login: POST /api/identity/caseworker/login.
import './welfare-reg.js'; // welfare-reg: adds a registration column to the workers table
const root = document.getElementById('casework-root');
const $ = (s, r = document) => r.querySelector(s);
const esc = (s) => String(s ?? '').replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
const nf = new Intl.NumberFormat('en-IN', { maximumFractionDigits: 2 });
const inr = (n) => '₹' + nf.format(Number(n) || 0);
const pct = (x) => (x == null ? '-' : Math.round(x * 100) + '%');
const day = (iso) => (iso ? String(iso).slice(0, 10) : '-');
const store = {
  get(k) { try { return sessionStorage.getItem(k); } catch (e) { return null; } },
  set(k, v) { try { sessionStorage.setItem(k, v); } catch (e) { /* ignore */ } },
  del(k) { try { sessionStorage.removeItem(k); } catch (e) { /* ignore */ } },
};

const STATUS_LABEL = { new: 'New', contacted: 'Contacted', mediation: 'Mediation', legal_notice: 'Legal notice', claim_filed: 'Claim filed', resolved: 'Resolved', closed_unresolved: 'Closed, unresolved' };
const STATUSES = Object.keys(STATUS_LABEL);
const LANG_NATIVE = { 'hi-IN': 'हिन्दी', 'bn-IN': 'বাংলা', 'od-IN': 'ଓଡ଼ିଆ', 'ta-IN': 'தமிழ்', 'te-IN': 'తెలుగు', 'kn-IN': 'ಕನ್ನಡ', 'ml-IN': 'മലയാളം', 'en-IN': 'English' };
const FLAG_LABEL = { low_confidence: 'Low confidence', edited: 'Edited' };

const S = { token: store.get('cw_token'), cw: null, view: 'overview', id: null, filters: { status: 'open', q: '' }, data: {}, loginError: null, demoHint: false, busy: false };

/* ---------------------------------------------------------------- api */
class ApiErr extends Error { constructor(m, status) { super(m); this.status = status; } }
async function api(path, opts = {}) {
  const headers = { ...(opts.headers || {}) };
  if (S.token) headers.Authorization = 'Bearer ' + S.token;
  if (opts.body && !headers['Content-Type']) headers['Content-Type'] = 'application/json';
  let res;
  try { res = await fetch('/api' + path, { ...opts, headers }); } catch (e) { throw new ApiErr('Network error', 0); }
  const ct = res.headers.get('content-type') || '';
  const data = ct.includes('json') ? await res.json().catch(() => null) : await res.text();
  if (!res.ok) throw new ApiErr((data && (data.message || data.detail)) || 'HTTP ' + res.status, res.status);
  return data;
}
const post = (p, b) => api(p, { method: 'POST', body: JSON.stringify(b || {}) });
function toast(msg, err) {
  const t = $('#cw-toast'); t.textContent = msg; t.className = 'cw-toast' + (err ? ' err' : ''); t.hidden = false;
  clearTimeout(toast.t); toast.t = setTimeout(() => { t.hidden = true; }, 4000);
}
async function guard(fn) {
  if (S.busy) return; S.busy = true;
  try { await fn(); } catch (e) {
    if (e.status === 401) { logout(true); } else toast(e.message || 'Something went wrong', true);
  } finally { S.busy = false; }
}

/* ---------------------------------------------------------------- session */
async function boot() {
  try { S.cw = await api('/casework/me'); await go('overview'); } catch (e) {
    if (e.status === 401 || e.status === 403) showLogin(); else { S.loginError = e.message; showLogin(); }
  }
}
function logout(expired) { S.token = null; store.del('cw_token'); S.cw = null; S.loginError = expired ? 'Session expired. Please sign in again.' : null; showLogin(); }
function showLogin() {
  root.innerHTML = `<div class="cw-login"><div class="cw-card"><div class="cw-brand" style="color:var(--tarp-deep)"><span class="cw-logo" style="background:var(--tarp);color:#fff">₹</span> Hisaab</div>
    <h1>Caseworker sign in</h1><p class="muted">Helpdesk dashboard for wage cases. Workers share their diary with your helpdesk only after they consent.</p>
    <form id="login-form"><label class="f" for="org">Helpdesk code</label><input class="i" id="org" autocomplete="username" value="DEMO" required>
    <label class="f" for="pin">PIN</label><input class="i" id="pin" type="password" inputmode="numeric" autocomplete="current-password" required>
    <div style="height:14px"></div><button class="btn primary" style="width:100%;justify-content:center" type="submit">Sign in</button></form>
    ${S.loginError ? `<p class="cw-err" role="alert">${esc(S.loginError)}</p>` : ''}
    <p class="small muted">Demo: code DEMO, PIN 2468.</p>
    <button class="btn sm" id="demo-go" type="button">Continue in demo mode</button></div></div>`;
  $('#login-form').addEventListener('submit', (ev) => { ev.preventDefault(); doLogin($('#org').value.trim(), $('#pin').value.trim()); });
  $('#demo-go').addEventListener('click', () => { S.token = null; store.del('cw_token'); boot(); });
}
async function doLogin(org_code, pin) {
  S.loginError = null;
  try {
    const r = await post('/identity/caseworker/login', { org_code, pin });
    S.token = r.token; store.set('cw_token', r.token); S.cw = null;
    await boot();
  } catch (e) {
    if (e.status === 404 || e.status === 405) { S.demoHint = true; S.token = null; await boot(); return; }   // identity agent not merged yet: placeholder auth
    S.loginError = e.status === 401 || e.status === 403 ? 'Wrong code or PIN.' : e.message;
    showLogin();
  }
}

/* ---------------------------------------------------------------- navigation + data */
async function go(view, id) {
  S.view = view; S.id = id || null; S.data = {}; render(true);
  try {
    if (view === 'overview') {
      const [m, cases, usage] = await Promise.all([api('/casework/metrics'), api('/casework/cases?status=open'),
        S.cw && S.cw.is_admin ? api('/platform/usage').catch(() => null) : null]);   // hardening: admin voice-usage card
      S.data = { metrics: m, recent: cases.slice(0, 6), usage };
    } else if (view === 'cases') {
      S.data = { cases: await api(casesUrl()) };
    } else if (view === 'case') {
      const d = await api('/casework/cases/' + id);
      d.evidence = null;
      S.data = d; render();
      if (d.access) loadEvidence(d.case.worker_id);
      return;
    } else if (view === 'workers') {
      S.data = { workers: await api('/casework/workers') };
    } else if (view === 'worker') {
      S.data = await api('/casework/workers/' + id); S.data.evidence = null; render();
      loadEvidence(id);
      return;
    }
  } catch (e) { if (e.status === 401) return logout(true); S.data = { error: e.message }; }
  render();
}
const casesUrl = () => '/casework/cases?' + new URLSearchParams({ ...(S.filters.status ? { status: S.filters.status } : {}), ...(S.filters.q ? { q: S.filters.q } : {}) });
async function loadEvidence(workerId) {
  try {
    const ev = await api(`/workers/${workerId}/evidence`);
    S.data.evidence = Array.isArray(ev) ? ev : (ev && (ev.items || ev.evidence)) || [];
  } catch (e) { S.data.evidence = e.status === 404 ? 'none' : 'error'; }   // 404: evidence feature not deployed
  if (['case', 'worker'].includes(S.view)) render();
}

/* ---------------------------------------------------------------- views */
const badge = (s) => `<span class="badge b-${esc(s)}">${esc(STATUS_LABEL[s] || s)}</span>`;
const langTag = (c) => `${esc(LANG_NATIVE[c] || c)} <span class="lang-tag">${esc(c)}</span>`;
const kpi = (k, v, s, cls = '') => `<div class="kpi ${cls}"><div class="k">${esc(k)}</div><div class="v">${v}</div>${s ? `<div class="s">${esc(s)}</div>` : ''}</div>`;

function overview() {
  const m = (S.data.metrics) || null;
  if (!m) return loading();
  const max = Math.max(1, ...Object.values(m.by_status));
  const bars = STATUSES.map((s) => `<div class="bar"><span class="lab">${esc(STATUS_LABEL[s])}</span><span class="track"><span class="fill" style="width:${(m.by_status[s] / max) * 100}%"></span></span><span class="num">${m.by_status[s]}</span></div>`).join('');
  const recent = (S.data.recent || []).map((c) => `<tr class="click" data-act="open-case" data-id="${c.id}"><td>#${c.id}</td><td>${esc(c.worker_name)}</td><td>${badge(c.status)}</td><td class="n">${inr(c.claimed_amount)}</td><td>${esc(c.next_action || '-')}</td></tr>`).join('');
  return `${usageBanner(S.data.usage)}<div class="cw-grid g4">${kpi('Open cases', m.open_cases, `${m.total_cases} total`)}
    ${kpi('Claimed', inr(m.claimed_total), 'across all cases')}${kpi('Recovered', inr(m.recovered_total), 'worker-reported outcomes', 'good')}
    ${kpi('Recovery ratio', pct(m.recovery_ratio), 'recovered / claimed on closed cases', 'good')}</div>
    <div style="height:14px"></div><div class="cw-grid g4">${kpi('Median days to resolution', m.median_days_to_resolution == null ? '-' : m.median_days_to_resolution, 'resolved cases')}
    ${kpi('Closed within 15 days', pct(m.resolved_within_15_days), 'of closed cases')}${kpi('Closed within 30 days', pct(m.resolved_within_30_days), 'of closed cases')}
    ${kpi('Linked workers', m.linked_workers, 'sharing their diary', 'warn')}</div>
    <div class="cw-grid g2" style="margin-top:16px"><div class="cw-card"><h3>Cases by status</h3>${bars}</div>
    <div class="cw-card"><h3>Open cases</h3>${recent ? `<table class="cw-t"><thead><tr><th>#</th><th>Worker</th><th>Status</th><th class="n">Claimed</th><th>Next action</th></tr></thead><tbody>${recent}</tbody></table>` : '<div class="cw-empty">No open cases.</div>'}</div></div>${usageCard(S.data.usage)}`;
}

// hardening: voice usage today (admin only; workers are masked by the API)
function usageBanner(u) {
  if (!u || !u.credits_exhausted) return '';
  return '<div class="callout red" role="alert"><b>Sarvam credits exhausted</b> - top up at dashboard.sarvam.ai; app is running in fallback mode.</div>';
}
function usageCard(u) {
  if (!u) return '';
  const k = u.calls_by_kind || {};
  const rows = ['stt', 'tts', 'chat', 'translate'].map((n) => `<tr><td>${esc({ stt: 'Speech to text', tts: 'Text to speech', chat: 'Chat / extraction', translate: 'Translate' }[n])}</td><td class="n">${nf.format((k[n] || {}).calls || 0)}</td><td class="n">${nf.format((k[n] || {}).units || 0)} <span class="muted small">${n === 'stt' ? 's' : n === 'chat' ? 'tokens' : 'chars'}</span></td></tr>`).join('');
  const top = (u.top_workers || []).map((w) => `<tr><td>${esc(w.worker)}</td><td class="n">${nf.format(w.calls)}</td></tr>`).join('');
  const state = u.voice === 'ok' ? '<span class="badge b-resolved">Voice OK</span>' : `<span class="badge b-legal_notice">${u.voice === 'over_budget' ? 'Over daily budget: fallback mode' : 'Degraded: ' + esc(u.degraded_reason || '') + ' (fallback mode)'}</span>`;
  return `<div class="cw-card" id="voice-usage" style="margin-top:16px"><h3>Voice usage today <span class="small muted">${esc(u.day)}</span></h3>
    <div class="row" style="gap:10px;margin-bottom:8px">${state}<span class="small muted">Budget used: <b>${u.budget_used_pct}%</b> (${nf.format(u.total_calls)} of ${nf.format(u.budget)} calls)</span></div>
    <div class="cw-grid g2"><div><table class="cw-t"><thead><tr><th>Kind</th><th class="n">Calls</th><th class="n">Units</th></tr></thead><tbody>${rows}</tbody></table></div>
    <div><table class="cw-t"><thead><tr><th>Top workers (masked)</th><th class="n">Calls</th></tr></thead><tbody>${top || '<tr><td colspan="2" class="muted">No usage yet today.</td></tr>'}</tbody></table></div></div></div>`;
}

function casesView() {
  if (S.data.error) return `<div class="callout red">${esc(S.data.error)}</div>`;
  const rows = (S.data.cases || []).map((c) => `<tr class="click" data-act="open-case" data-id="${c.id}"><td>#${c.id}</td><td>${esc(c.worker_name)}<br><span class="small muted">${esc(c.worker_city || '')} - ${esc(LANG_NATIVE[c.worker_language] || '')}</span></td>
    <td>${esc(c.title)}</td><td>${badge(c.status)}</td><td class="n">${inr(c.claimed_amount)}</td><td class="n">${inr(c.recovered_amount)}</td><td class="n">${c.days_open ?? '-'}</td>
    <td>${esc(c.next_action || '-')}${c.next_action_date ? `<br><span class="small muted">${esc(c.next_action_date)}</span>` : ''}</td></tr>`).join('');
  const statusOpts = [['', 'All'], ['open', 'Open'], ['closed', 'Closed'], ...STATUSES.map((s) => [s, STATUS_LABEL[s]])].map(([v, l]) => `<option value="${v}" ${S.filters.status === v ? 'selected' : ''}>${esc(l)}</option>`).join('');
  return `<div class="filters"><select class="i" id="f-status" aria-label="Status">${statusOpts}</select><input class="i" id="f-q" placeholder="Search worker, title or case #" value="${esc(S.filters.q)}" aria-label="Search">
    <button class="btn" data-act="apply-filters">Filter</button><span class="cw-sp"></span><button class="btn primary" data-act="new-case">New case</button></div>
    <div class="cw-card cw-scroll">${rows ? `<table class="cw-t"><thead><tr><th>#</th><th>Worker</th><th>Case</th><th>Status</th><th class="n">Claimed</th><th class="n">Recovered</th><th class="n">Days</th><th>Next action</th></tr></thead><tbody>${rows}</tbody></table>` : '<div class="cw-empty">No cases match.</div>'}</div>
    <div id="new-case-box"></div>`;
}

function workersView() {
  if (S.data.error) return `<div class="callout red">${esc(S.data.error)}</div>`;
  const rows = (S.data.workers || []).map((w) => `<tr class="click" data-act="open-worker" data-id="${w.id}"><td>${esc(w.name)}</td><td>${esc(w.phone_masked)}</td><td>${langTag(w.language)}</td><td>${esc(w.city)}</td><td>${esc(w.last_entry || '-')}</td><td>${esc(day(w.linked_since))}</td><td class="n">${w.cases}</td></tr>`).join('');
  return `<p class="muted">Workers who chose to share their diary with your helpdesk. Phone numbers are masked; revealing one is logged.</p>
    <div class="cw-card cw-scroll">${rows ? `<table class="cw-t"><thead><tr><th>Worker</th><th>Phone</th><th>Language</th><th>City</th><th>Last entry</th><th>Linked since</th><th class="n">Cases</th></tr></thead><tbody>${rows}</tbody></table>` : '<div class="cw-empty">No linked workers yet.</div>'}</div>`;
}

function whoBlock(wd) {
  const w = wd.worker, e = wd.context.employer || {}, od = wd.context.overdue, rate = wd.context.rate, sm = wd.summary;
  const rateTxt = rate ? `${inr(rate.total)} <span class="badge ${rate.verify ? 'b-verify' : ''}">${rate.verify ? 'verify' : 'verified'}</span><br><span class="small muted">${esc(rate.state)}, ${esc(rate.zone)}, ${esc(rate.skill)}; from ${esc(rate.effective_from)}</span><details class="small muted"><summary>Source and notes</summary>${esc(rate.source || '')}${rate.notes ? '<br>' + esc(rate.notes) : ''}</details>` : '-';
  return `<div class="cw-grid g2"><div class="cw-card"><h3>Who is who</h3><dl class="kv"><dt>Worker</dt><dd>${esc(w.name)}</dd><dt>Language</dt><dd>${langTag(w.language)}</dd><dt>City</dt><dd>${esc(w.city)}</dd>
    <dt>Phone</dt><dd>${esc(w.phone_masked)} <button class="btn sm" data-act="reveal" data-id="${w.id}">Reveal</button></dd>
    <dt>Contractor</dt><dd>${esc(e.contractor || '-')}</dd><dt>Contractor phone</dt><dd>${esc(e.contractor_phone || '-')}</dd><dt>Chain above</dt><dd>${esc(e.chain || '-')}</dd>
    <dt>Principal employer</dt><dd>${esc(e.principal_employer || '-')}</dd><dt>Site</dt><dd>${esc(e.site || '-')}</dd></dl>
    ${!e.principal_employer ? '<p class="small muted">No principal employer recorded yet. s.43 and OSH Code s.55(3) need one.</p>' : ''}</div>
    <div class="cw-card"><h3>Money</h3><dl class="kv"><dt>Days worked</dt><dd>${sm.days_worked}</dd><dt>Earned (paid + pending)</dt><dd>${inr(sm.total_paid + sm.total_pending)}</dd><dt>Paid</dt><dd>${inr(sm.total_paid)}</dd>
    <dt>Pending</dt><dd>${inr(sm.total_pending)}</dd><dt>Advances</dt><dd>${inr(sm.total_advance)}</dd><dt>Overdue (s.17)</dt><dd>${inr(od.amount)}${od.oldest_due ? ` <span class="small muted">since ${esc(od.oldest_due)}; limitation to ${esc(od.limitation_until)}</span>` : ''}</dd>
    <dt>Below minimum wage</dt><dd>${inr(sm.total_shortfall)} (${sm.underpaid_days} days)</dd><dt>Notified rate</dt><dd>${rateTxt}</dd>
    <dt>Evidence / witnesses</dt><dd>${wd.context.counts.evidence} / ${wd.context.counts.witnesses}</dd><dt>Ledger integrity</dt><dd>${wd.verify.valid ? 'Chain verified' : '<b style="color:var(--signal)">Chain broken</b>'}</dd></dl></div></div>`;
}

function ledgerBlock(wd) {
  const rows = wd.entries.slice().reverse().map((e) => `<tr class="${e.flags.length ? 'flag' : ''}"><td>${esc(e.work_date)}</td><td>${esc(e.site || '-')}</td><td class="n">${e.hours ?? '-'}</td><td class="n">${inr(e.amount_paid)}</td><td class="n">${inr(e.amount_pending)}</td><td class="n">${inr(e.advance)}</td><td class="n">${inr(e.shortfall)}</td>
    <td>${e.flags.map((f) => `<span class="badge b-flag">${esc(FLAG_LABEL[f] || f)}</span>`).join(' ')}</td><td class="small" lang="${esc(e.language || '')}">${esc((e.transcript || '').slice(0, 90))}</td><td class="hash">${esc(e.hash.slice(0, 8))}</td></tr>`).join('');
  const flagged = wd.flagged.length ? `<div class="callout"><b>${wd.flagged.length} entr${wd.flagged.length === 1 ? 'y' : 'ies'} to review</b> (low extraction confidence or edited after capture). Highlighted below.</div>` : '';
  return `<div class="cw-card"><h3>Ledger (${wd.entries.length})</h3>${flagged}<div class="cw-scroll"><table class="cw-t"><thead><tr><th>Date</th><th>Site</th><th class="n">Hrs</th><th class="n">Paid</th><th class="n">Pending</th><th class="n">Advance</th><th class="n">Short</th><th>Review</th><th>Worker's words</th><th>Hash</th></tr></thead><tbody>${rows || '<tr><td colspan="10">No entries.</td></tr>'}</tbody></table></div></div>`;
}

// welfare: injuries the worker recorded (each is also a hash-chained ledger entry)
function injuryBlock(wd) {
  const inj = wd.injuries || [];
  if (!inj.length) return '';
  const rows = inj.map((i) => `<tr><td>${esc(i.injury_date)}${i.injury_time ? ' ' + esc(i.injury_time) : ''}</td><td>${esc(i.site || '-')}</td><td>${esc(i.what_happened)}${i.body_part ? ` <span class="small muted">(${esc(i.body_part)})</span>` : ''}</td><td class="n">${i.days_lost}</td><td class="n">${inr(i.medical_cost)}</td><td>${esc(i.medical_paid_by)}</td><td class="small">#${i.entry_id} ${esc((i.entry_hash || '').slice(0, 10))}</td></tr>`).join('');
  return `<div class="cw-card"><h3>Injuries at work (${inj.length})</h3><div class="cw-scroll"><table class="cw-t"><thead><tr><th>Date</th><th>Site</th><th>What happened</th><th class="n">Days off</th><th class="n">Medical cost</th><th>Paid by</th><th>Ledger</th></tr></thead><tbody>${rows}</tbody></table></div>
    <p class="small muted">Possible asks: medical costs, wages for days lost, employee's compensation under the Social Security Code 2020 (verify with caseworker).</p></div>`;
}

function evidenceBlock() {
  const ev = S.data.evidence;
  let inner;
  if (ev === null || ev === undefined) inner = '<span class="muted">Loading...</span>';
  else if (ev === 'none') inner = '<span class="muted">Evidence capture is not enabled on this server.</span>';
  else if (ev === 'error') inner = '<span class="muted">Could not load evidence.</span>';
  else if (!ev.length) inner = '<span class="muted">No evidence items yet.</span>';
  else inner = `<table class="cw-t"><tbody>${ev.map((x) => `<tr><td>${esc(x.kind || x.type || x.media_type || 'item')}</td><td>${esc(x.title || x.description || x.filename || x.name || '')}</td><td class="small">${esc(day(x.created_at || x.captured_at))}</td></tr>`).join('')}</tbody></table>`;
  return `<div class="cw-card"><h3>Evidence</h3>${inner}</div>`;
}

function caseView() {
  const d = S.data; if (d.error) return `<div class="callout red">${esc(d.error)}</div>`; if (!d.case) return loading();
  const c = d.case, wd = d.worker_detail;
  const statusOpts = STATUSES.map((s) => `<option value="${s}" ${c.status === s ? 'selected' : ''}>${esc(STATUS_LABEL[s])}</option>`).join('');
  const langOpts = Object.entries(LANG_NATIVE).map(([k, v]) => `<option value="${k}" ${k === 'en-IN' ? 'selected' : ''}>${esc(v)} (${k})</option>`).join('');
  const events = d.events.map((e) => `<li><b>${esc(e.kind === 'status' ? (STATUS_LABEL[e.status] || e.status) : e.kind === 'outcome' ? 'Outcome: ' + (STATUS_LABEL[e.status] || e.status) + (e.amount != null ? ' - ' + inr(e.amount) : '') : 'Case opened')}</b>
    <br><span class="small muted">${esc(String(e.at).slice(0, 16).replace('T', ' '))}${e.by_name ? ' - ' + esc(e.by_name) : ''}</span>${e.note ? `<br>${esc(e.note)}` : ''}</li>`).join('');
  const notes = d.notes.map((n) => `<div class="note">${esc(n.text)}<br><small>${esc(n.author)} - ${esc(String(n.at).slice(0, 16).replace('T', ' '))}</small></div>`).join('');
  const left = wd ? `${wd.context.flags.bonded ? '<div class="callout red"><b>Bonded-labour indicators reported by the worker.</b> A wage claim is not the right first step: involve the District Magistrate and police.</div>' : ''}${whoBlock(wd)}${ledgerBlock(wd)}${injuryBlock(wd)}${evidenceBlock()}`
    : '<div class="callout">This worker stopped sharing their diary with your helpdesk. The case history is kept; the ledger is closed.</div>';
  return `<div class="row" style="margin-bottom:12px"><button class="btn sm" data-act="nav" data-view="cases">&larr; Cases</button><h2 style="margin:0">#${c.id} ${esc(c.title)}</h2>${badge(c.status)}<span class="cw-sp"></span>
    <select class="i" id="packet-lang" style="width:auto" aria-label="Packet language">${langOpts}</select><button class="btn green" data-act="packet" data-id="${c.id}" ${wd ? '' : 'disabled'}>Generate case packet</button></div>
    <div class="cw-grid g-case"><div>${left}</div><div>
    <div class="cw-card"><h3>Case</h3><dl class="kv"><dt>Worker</dt><dd>${esc(c.worker_name)} - ${esc(c.worker_city || '')}</dd><dt>Claimed</dt><dd>${inr(c.claimed_amount)}</dd><dt>Recovered</dt><dd>${inr(c.recovered_amount)}</dd>
    <dt>Opened</dt><dd>${esc(day(c.opened_at))} (${c.days_open ?? '-'} days)</dd><dt>Source</dt><dd>${esc(c.source)}</dd><dt>Next action</dt><dd>${esc(c.next_action || '-')}${c.next_action_date ? ` (${esc(c.next_action_date)})` : ''}</dd>${c.resolution ? `<dt>Resolution</dt><dd>${esc(c.resolution)}</dd>` : ''}</dl></div>
    <div class="cw-card"><h3>Update status</h3><label class="f" for="st">Status</label><select class="i" id="st">${statusOpts}</select>
    <label class="f" for="st-note">Note</label><textarea class="i" id="st-note" placeholder="What happened?"></textarea>
    <div class="cw-grid g2"><div><label class="f" for="st-next">Next action</label><input class="i" id="st-next"></div><div><label class="f" for="st-date">Date</label><input class="i" id="st-date" type="date"></div></div>
    <div style="height:10px"></div><button class="btn primary" data-act="set-status" data-id="${c.id}">Save status</button></div>
    <div class="cw-card"><h3>Record outcome</h3><div class="cw-grid g2"><div><label class="f" for="oc-amt">Recovered (Rs)</label><input class="i" id="oc-amt" type="number" min="0" value="${c.recovered_amount || 0}"></div>
    <div><label class="f" for="oc-st">Result</label><select class="i" id="oc-st"><option value="resolved">Resolved</option><option value="closed_unresolved">Closed, unresolved</option></select></div></div>
    <label class="f" for="oc-res">How it ended</label><textarea class="i" id="oc-res" placeholder="e.g. contractor paid in cash at the site office">${esc(c.resolution || '')}</textarea>
    <div style="height:10px"></div><button class="btn" data-act="outcome" data-id="${c.id}">Save outcome</button></div>
    <div class="cw-card"><h3>Notes</h3><textarea class="i" id="note-text" placeholder="Add a note"></textarea><div style="height:8px"></div><button class="btn sm" data-act="add-note" data-id="${c.id}">Add note</button><div style="height:12px"></div>${notes || '<span class="muted small">No notes yet.</span>'}</div>
    <div class="cw-card"><h3>History</h3><ul class="timeline">${events}</ul></div></div></div>`;
}

function workerView() {
  const wd = S.data; if (wd.error) return `<div class="callout red">${esc(wd.error)}</div>`; if (!wd.worker) return loading();
  const cases = (wd.cases || []).map((c) => `<tr class="click" data-act="open-case" data-id="${c.id}"><td>#${c.id}</td><td>${esc(c.title)}</td><td>${badge(c.status)}</td><td class="n">${inr(c.claimed_amount)}</td><td class="n">${inr(c.recovered_amount)}</td></tr>`).join('');
  return `<div class="row" style="margin-bottom:12px"><button class="btn sm" data-act="nav" data-view="workers">&larr; Workers</button><h2 style="margin:0">${esc(wd.worker.name)}</h2><span class="cw-sp"></span>
    <button class="btn primary" data-act="case-for" data-id="${wd.worker.id}">Open a case</button></div>
    ${wd.context.flags.bonded ? '<div class="callout red"><b>Bonded-labour indicators reported by the worker.</b></div>' : ''}${whoBlock(wd)}
    <div class="cw-card"><h3>Cases</h3>${cases ? `<table class="cw-t"><tbody>${cases}</tbody></table>` : '<span class="muted">No cases yet.</span>'}</div>${ledgerBlock(wd)}${injuryBlock(wd)}${evidenceBlock()}`;
}

const loading = () => '<div class="cw-empty">Loading...</div>';
const TITLES = { overview: 'Overview', cases: 'Case queue', case: 'Case', workers: 'Linked workers', worker: 'Worker' };

function render(first) {
  if (!S.cw) return;
  const navBtn = (v, ic, l) => `<button data-act="nav" data-view="${v}" ${S.view === v || (v === 'cases' && S.view === 'case') || (v === 'workers' && S.view === 'worker') ? 'aria-current="page"' : ''}><span aria-hidden="true">${ic}</span>${l}</button>`;
  const body = first ? loading() : ({ overview, cases: casesView, case: caseView, workers: workersView, worker: workerView }[S.view] || loading)();
  const scroll = window.scrollY;
  root.innerHTML = `<div class="cw-shell"><aside class="cw-side"><div class="cw-brand"><span class="cw-logo">₹</span>Hisaab</div>
    <nav class="cw-nav" aria-label="Main">${navBtn('overview', '📊', 'Overview')}${navBtn('cases', '📋', 'Cases')}${navBtn('workers', '👷', 'Workers')}</nav>
    <div class="cw-user"><b>${esc(S.cw.name)}</b>${esc(S.cw.org_name || S.cw.org_id)}${S.cw.demo_reset ? '<button data-act="reset-demo-open" class="cw-reset-btn">Reset demo data</button>' : ''}<button data-act="logout">Sign out</button></div></aside>
    <main class="cw-main"><div class="cw-top"><h1>${esc(TITLES[S.view])}</h1><span class="cw-sp"></span><span class="small muted">English dashboard. Worker words are shown in the worker's language.</span></div>${body}<footer class="small muted" style="margin-top:24px"><a href="/privacy.html">Privacy policy</a> &middot; <a href="/terms.html">Terms</a> &middot; <a href="/data-deletion.html">Data deletion</a></footer></main></div>`;   // hardening: legal links
  if (!first) window.scrollTo(0, scroll);
}

/* ---------------------------------------------------------------- actions */
const val = (id) => ($('#' + id) || {}).value || '';
const ACTIONS = {
  nav: (el) => go(el.dataset.view),
  logout: () => logout(false),
  // reset: in-page confirmation modal (no native dialogs) for the one-tap demo reset
  'reset-demo-open': () => {
    const m = document.createElement('div');
    m.className = 'cw-modal'; m.id = 'reset-modal'; m.setAttribute('role', 'dialog'); m.setAttribute('aria-modal', 'true'); m.setAttribute('aria-labelledby', 'reset-title');
    m.innerHTML = `<div class="cw-modal-box"><h3 id="reset-title">Reset demo data?</h3>
      <p>Only the demo worker Ramesh (HS-1001) is reset to the 12-day demo diary. Real workers are never affected.</p>
      <p class="small muted">His entries, team, injuries, evidence and cases are replaced by the original demo data.</p>
      <div id="reset-result" class="small" role="status"></div>
      <div class="row" style="margin-top:14px;gap:8px;justify-content:flex-end"><button class="btn" data-act="reset-demo-close" id="reset-cancel">Cancel</button><button class="btn primary" data-act="reset-demo-go" id="reset-go">Reset demo data</button></div></div>`;
    document.body.appendChild(m); $('#reset-cancel').focus();
  },
  'reset-demo-close': () => { const m = $('#reset-modal'); if (m) m.remove(); },
  'reset-demo-go': async () => {
    const out = $('#reset-result'); $('#reset-go').disabled = true; out.textContent = 'Resetting...';
    try {
      const r = await post('/casework/admin/reset-demo');
      out.innerHTML = `<b>Done.</b> ${r.entries} entries, balance owed ${inr(r.balance)}, ${r.cases} cases, ledger chain ${r.chain_valid ? 'verified' : 'BROKEN'}.`;
      $('#reset-go').hidden = true; $('#reset-cancel').textContent = 'Close';
      go(S.view === 'case' || S.view === 'worker' ? 'overview' : S.view);
    } catch (e) { out.textContent = e.message || 'Reset failed'; $('#reset-go').disabled = false; }
  },
  'open-case': (el) => go('case', el.dataset.id),
  'open-worker': (el) => go('worker', el.dataset.id),
  'apply-filters': () => { S.filters = { status: val('f-status'), q: val('f-q').trim() }; return go('cases'); },
  'new-case': async () => {
    const ws = await api('/casework/workers');
    const box = $('#new-case-box');
    box.innerHTML = `<div class="cw-card"><h3>New case</h3><div class="cw-grid g3"><div><label class="f" for="nc-w">Worker</label><select class="i" id="nc-w">${ws.map((w) => `<option value="${w.id}">${esc(w.name)} (${esc(w.city)})</option>`).join('')}</select></div>
      <div><label class="f" for="nc-t">Title (optional)</label><input class="i" id="nc-t"></div><div><label class="f" for="nc-a">Claimed Rs (blank = from ledger)</label><input class="i" id="nc-a" type="number" min="0"></div></div>
      <div style="height:10px"></div><button class="btn primary" data-act="create-case">Create case</button></div>`;
  },
  'case-for': async (el) => { const c = await post('/casework/cases', { worker_id: Number(el.dataset.id) }); toast(`Case #${c.id} ready`); await go('case', c.id); },
  'create-case': async () => {
    const a = val('nc-a');
    const c = await post('/casework/cases', { worker_id: Number(val('nc-w')), title: val('nc-t') || null, claimed_amount: a === '' ? null : Number(a) });
    toast(`Case #${c.id} ${c.created === false ? 'updated' : 'created'}`); await go('case', c.id);
  },
  'set-status': async (el) => {
    await post(`/casework/cases/${el.dataset.id}/status`, { status: val('st'), note: val('st-note') || null, next_action: val('st-next') || null, next_action_date: val('st-date') || null });
    toast('Status saved'); await go('case', el.dataset.id);
  },
  outcome: async (el) => {
    await post(`/casework/cases/${el.dataset.id}/outcome`, { recovered_amount: Number(val('oc-amt')) || 0, resolution: val('oc-res'), status: val('oc-st') });
    toast('Outcome recorded'); await go('case', el.dataset.id);
  },
  'add-note': async (el) => {
    if (!val('note-text').trim()) return;
    await post(`/casework/cases/${el.dataset.id}/notes`, { text: val('note-text') }); await go('case', el.dataset.id);
  },
  reveal: async (el) => {
    const r = await post(`/casework/workers/${el.dataset.id}/reveal-phone`);
    el.parentElement.textContent = r.phone || 'no phone on file';
  },
  packet: async (el) => {
    const w = window.open('', '_blank');   // open synchronously so popup blockers allow it
    try {
      const html = await api(`/casework/cases/${el.dataset.id}/packet?lang=${encodeURIComponent(val('packet-lang') || 'en-IN')}`);
      const url = URL.createObjectURL(new Blob([html], { type: 'text/html' }));
      if (w) w.location.href = url; else window.location.href = url;
    } catch (e) { if (w) w.close(); throw e; }
  },
};
document.addEventListener('click', (ev) => {
  const el = ev.target.closest('[data-act]'); if (!el || !ACTIONS[el.dataset.act]) return;
  guard(() => ACTIONS[el.dataset.act](el));
});
document.addEventListener('keydown', (ev) => { if (ev.key === 'Enter' && ev.target.id === 'f-q') guard(ACTIONS['apply-filters']); });

boot();
