// home: caseworker add-on (loaded by casework.html after main.js). Self-contained, like directory.js: it watches the
// dashboard DOM and adds a "Call-backs" page: the queue of workers who asked this helpdesk to phone them, each with a
// prepared case summary (balance, overdue, proof level, last entries) and "Mark called" / "Couldn't reach".
// API: backend/app/routes/home.py (GET /api/casework/callbacks, POST /api/casework/callbacks/{id}/mark). English only.
const root = document.getElementById('casework-root');
const esc = (s) => String(s ?? '').replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
const tok = () => { try { return sessionStorage.getItem('cw_token'); } catch (e) { return null; } };
const nf = new Intl.NumberFormat('en-IN', { maximumFractionDigits: 2 });
const inr = (n) => '₹' + nf.format(Number(n) || 0);
const WINDOW = { now: 'Now', morning: 'Morning', evening: 'Evening' };
const REASON = { wages: 'Wages', injury: 'Injury', safety: 'Safety', other: 'Not stated' };
const STATUS = { requested: 'Waiting', called: 'Called', no_answer: "Couldn't reach", cancelled: 'Cancelled by worker' };
const C = { active: false, scope: 'open', data: null, err: null, count: null, syn: false };
let busy = false;

async function api(path, opts = {}) {
  const headers = { ...(opts.headers || {}) };
  if (tok()) headers.Authorization = 'Bearer ' + tok();
  if (opts.body) headers['Content-Type'] = 'application/json';
  const res = await fetch('/api' + path, { ...opts, headers });
  const data = await res.json().catch(() => null);
  if (!res.ok) throw new Error((data && (data.message || data.detail)) || 'HTTP ' + res.status);
  return data;
}
function toast(msg, err) {
  const t = document.getElementById('cw-toast'); if (!t) return;
  t.textContent = msg; t.className = 'cw-toast' + (err ? ' err' : ''); t.hidden = false;
  clearTimeout(toast.t); toast.t = setTimeout(() => { t.hidden = true; }, 4000);
}
const ago = (iso) => {
  const m = Math.max(0, Math.round((Date.now() - new Date(iso).getTime()) / 60000));
  return m < 60 ? m + ' min' : m < 1440 ? Math.round(m / 60) + ' h' : Math.round(m / 1440) + ' d';
};

function card(r) {
  const s = r.summary || {};
  const open = r.status === 'requested';
  const entries = (s.last_entries || []).map((e) => `<tr><td>${esc(e.date)}</td><td>${esc(e.type)}</td><td>${esc([e.site, e.contractor].filter(Boolean).join(' / '))}</td>
    <td class="n">${e.hours != null ? esc(e.hours) + ' h' : ''}</td><td class="n">${e.paid ? inr(e.paid) : ''}</td><td class="n">${e.pending ? inr(e.pending) : ''}</td></tr>`).join('');
  const proof = s.proof ? `<span class="badge ${s.proof.level === 'strong' ? 'b-resolved' : s.proof.level === 'weak' ? 'b-claim_filed' : 'b-mediation'}">${esc(s.proof.label || s.proof.level)} (${esc(s.proof.score)})</span>` : '<span class="muted">-</span>';
  const phone = r.phone ? `<a href="tel:${esc(String(r.phone).replace(/[^0-9+]/g, ''))}"><b>${esc(r.phone)}</b></a>` : '<span class="muted">No number given</span>';
  return `<div class="cw-card" data-home-card="${r.id}" ${open ? '' : 'style="opacity:.8"'}>
    <div class="row" style="display:flex;gap:10px;align-items:center;flex-wrap:wrap">
      <h3 style="margin:0">${esc(r.name)} <span class="muted small">${esc(r.city || '')} · ${esc(r.language)}</span></h3>
      <span class="badge ${r.window === 'now' ? 'b-claim_filed' : 'b-mediation'}">${esc(WINDOW[r.window] || r.window)}</span>
      <span class="badge">${esc(REASON[r.reason] || r.reason)}</span>
      <span class="cw-sp" style="flex:1"></span><span class="small muted">asked ${esc(ago(r.created_at))} ago · ${esc(STATUS[r.status] || r.status)}</span></div>
    <div style="margin:8px 0">Call: ${phone}</div>
    ${r.discreet ? `<div class="callout red">Discreet mode is on for this worker. Call only in the chosen window, do not leave a voicemail or message, and do not name Hisaab or your organisation if someone else answers.</div>` : ''}
    <div class="cw-grid g4" style="margin:8px 0">
      <div><div class="small muted">Balance owed</div><b>${inr(s.balance)}</b></div>
      <div><div class="small muted">Overdue</div><b style="color:${s.overdue > 0 ? 'var(--signal-ink)' : 'inherit'}">${inr(s.overdue)}</b>${s.overdue > 0 ? `<span class="small muted"> (${esc(s.overdue_days)} days)</span>` : ''}</div>
      <div><div class="small muted">Proof level</div>${proof}</div>
      <div><div class="small muted">Days worked</div><b>${esc(s.days_worked ?? 0)}</b>${s.chain_valid === false ? ' <span class="badge b-flag">ledger chain broken</span>' : ''}</div></div>
    ${entries ? `<div class="cw-scroll"><table class="cw-t"><thead><tr><th>Date</th><th>Type</th><th>Site / contractor</th><th class="n">Hours</th><th class="n">Paid</th><th class="n">Pending</th></tr></thead><tbody>${entries}</tbody></table></div>` : ''}
    ${open ? `<div style="display:flex;gap:10px;align-items:center;flex-wrap:wrap;margin-top:10px">
      <input class="i" id="cb-note-${r.id}" maxlength="300" placeholder="Note (optional)" aria-label="Note" style="flex:1;min-width:180px">
      <button class="btn green" data-home="mark" data-id="${r.id}" data-result="called">Mark called</button>
      <button class="btn" data-home="mark" data-id="${r.id}" data-result="no_answer">Couldn't reach</button></div>` : (r.note ? `<p class="small muted">Note: ${esc(r.note)}</p>` : '')}
  </div>`;
}

function page() {
  if (C.err) return `<div class="callout red">${esc(C.err)}</div>`;
  if (!C.data) return '<div class="cw-empty">Loading...</div>';
  const items = C.data.items;
  const tabs = `<div style="display:flex;gap:8px;margin-bottom:12px">
    <button class="btn sm ${C.scope === 'open' ? 'primary' : ''}" data-home="scope" data-scope="open">Waiting</button>
    <button class="btn sm ${C.scope === 'all' ? 'primary' : ''}" data-home="scope" data-scope="all">All requests</button></div>`;
  return `<p class="muted">Workers linked to your helpdesk who asked to be phoned. Only workers who still share their diary with you appear here. Opening this list is logged.</p>${tabs}
    ${items.length ? items.map(card).join('') : '<div class="cw-empty">No call-back requests right now.</div>'}`;
}

async function load() {
  try { C.data = await api('/casework/callbacks?status=' + C.scope); C.err = null; } catch (e) { C.err = e.message; }
  if (C.scope === 'open' && C.data) C.count = C.data.items.length;
  paint();
}

function paint() {
  const nav = root.querySelector('.cw-nav');
  const btn = nav && nav.querySelector('[data-home-nav]');
  if (btn) btn.innerHTML = `<span aria-hidden="true">📞</span> Call-backs${C.count ? ` <span class="badge b-claim_filed" style="margin-left:auto">${C.count}</span>` : ''}`;
  const main = root.querySelector('.cw-main'); if (!main || !C.active) return;
  const top = main.querySelector('.cw-top');
  Array.from(main.children).forEach((c) => { if (c !== top && !c.hasAttribute('data-home-page')) c.style.display = 'none'; });
  const h = top && top.querySelector('h1'); if (h) h.textContent = 'Call-back requests';
  let box = main.querySelector('[data-home-page]');
  if (!box) { box = document.createElement('div'); box.setAttribute('data-home-page', '1'); main.appendChild(box); }
  box.innerHTML = page();
}

function enhance() {
  if (!root.querySelector('.cw-shell')) return;
  const nav = root.querySelector('.cw-nav');
  if (nav && !nav.querySelector('[data-home-nav]')) {
    const b = document.createElement('button'); b.setAttribute('data-home-nav', '1');
    b.innerHTML = '<span aria-hidden="true">📞</span> Call-backs';
    if (C.active) b.setAttribute('aria-current', 'page');
    nav.appendChild(b);
    if (C.count == null) refreshCount();
  }
  if (C.active) {
    if (!root.querySelector('[data-home-page]')) { if (C.data) paint(); else load(); }
    nav && nav.querySelectorAll('[data-act="nav"]').forEach((n) => n.removeAttribute('aria-current'));
  }
}
async function refreshCount() {
  try { const d = await api('/casework/callbacks?status=open'); C.count = d.items.length; if (!C.active) paint(); } catch (e) { /* not signed in yet */ }
}

let timer = null;
new MutationObserver(() => { clearTimeout(timer); timer = setTimeout(enhance, 60); }).observe(root, { childList: true, subtree: true });
setInterval(() => { if (root.querySelector('.cw-shell') && !document.hidden) { if (C.active) load(); else refreshCount(); } }, 60000);

document.addEventListener('click', async (ev) => {
  const nb = ev.target.closest('[data-home-nav]');
  if (nb) {
    // go through the dashboard's own Overview first so the other add-ons drop their pages, then show ours
    const ov = root.querySelector('[data-act="nav"][data-view="overview"]');
    C.active = true; C.data = null; C.scope = 'open';
    if (ov) { C.syn = true; ov.click(); C.syn = false; }
    setTimeout(() => { enhance(); load(); }, 250);
    return;
  }
  if (!C.syn && ev.target.closest('.cw-nav button')) C.active = false;   // any other nav button leaves our page
  const el = ev.target.closest('[data-home]'); if (!el || busy) return;
  busy = true;
  try {
    const a = el.dataset.home;
    if (a === 'scope') { C.scope = el.dataset.scope; C.data = null; paint(); await load(); }
    else if (a === 'mark') {
      const note = (document.getElementById('cb-note-' + el.dataset.id) || {}).value || '';
      await api(`/casework/callbacks/${el.dataset.id}/mark`, { method: 'POST', body: JSON.stringify({ result: el.dataset.result, note: note || null }) });
      toast(el.dataset.result === 'called' ? 'Marked as called' : 'Marked as not reached'); await load();
    }
  } catch (e) { toast(e.message || 'Something went wrong', true); } finally { busy = false; }
});
enhance();
