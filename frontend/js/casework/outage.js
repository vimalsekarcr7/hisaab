// depth: caseworker add-on (loaded by casework.html after main.js, like callbacks.js). It watches the dashboard DOM
// and, for an ADMIN on the Overview page (the one with the "Voice usage today" card), adds the card
// "Show the AI-outage fallback": a big button that simulates a Sarvam outage for up to 15 minutes, a live countdown
// and "End now". While it runs it also shows a calm amber banner. The red "credits exhausted" banner is only for a
// real no-credits flag (main.js); a simulated outage never triggers it.
// API: backend/app/routes/depth.py (GET/POST/DELETE /api/platform/simulate-outage, admin only). English only.
const root = document.getElementById('casework-root');
const tok = () => { try { return sessionStorage.getItem('cw_token'); } catch (e) { return null; } };
const esc = (s) => String(s ?? '').replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
const O = { st: null, end: 0, denied: null, at: 0, tick: null, busy: false, err: null };

async function api(method, body) {
  const headers = {};
  if (tok()) headers.Authorization = 'Bearer ' + tok();
  if (body) headers['Content-Type'] = 'application/json';
  const res = await fetch('/api/platform/simulate-outage', { method, headers, body: body ? JSON.stringify(body) : undefined });
  const data = await res.json().catch(() => null);
  if (!res.ok) { const e = new Error((data && (data.message || data.detail)) || 'HTTP ' + res.status); e.status = res.status; throw e; }
  return data;
}

const setSt = (st) => { O.st = st; O.end = st && st.active ? Date.now() + st.seconds_left * 1000 : 0; };   // server-relative: no clock skew
const left = () => (O.st && O.st.active ? Math.max(0, Math.round((O.end - Date.now()) / 1000)) : 0);
const mmss = (s) => `${Math.floor(s / 60)}:${String(s % 60).padStart(2, '0')}`;

function cardHtml() {
  const s = O.st || {};
  const on = !!s.active;
  const min = s.default_minutes || 5;
  const body = on
    ? `<div style="display:flex;gap:16px;align-items:center;flex-wrap:wrap;margin:10px 0">
        <div><div class="small muted">Fallbacks active, ends by itself in</div><div id="depth-left" style="font-size:40px;font-weight:800;line-height:1.1;color:var(--amber-ink)">${mmss(left())}</div></div>
        <button class="btn" data-depth="off" ${O.busy ? 'disabled' : ''} style="min-height:48px;font-size:16px">End now</button></div>
       <div class="small"><b>This affects every user while it is on</b> (all workers, WhatsApp and this dashboard's voice features)${s.by ? '; started by ' + esc(s.by) : ''}.</div>`
    : `<div style="margin:10px 0"><button class="btn primary" data-depth="on" ${O.busy || s.real ? 'disabled' : ''} style="min-height:56px;font-size:18px;padding:0 24px">Simulate AI outage (${min} min)</button></div>
       ${s.real ? `<div class="small"><b>A real ${esc(s.real.reason)} flag is already active.</b> Nothing to simulate until it ends.</div>` : `<div class="small muted">Affects all users while on. Maximum ${s.max_minutes || 15} minutes, ends by itself, admins only, recorded in the audit log.</div>`}`;
  return `<div class="cw-card" id="depth-outage" style="margin-top:16px"><h3>Show the AI-outage fallback ${on ? '<span class="badge b-legal_notice">ON</span>' : ''}</h3>
    <p style="margin:4px 0">Switch the AI off on purpose to watch Hisaab keep working: the mic rests and Hisaab's own rule parser takes typed entries, read-backs fall back to the browser's voice, and WhatsApp replies become text-only. <a href="/how.html#fallbacks" target="_blank" rel="noopener">How it works</a></p>
    ${body}${O.err ? `<div class="callout red" role="alert" style="margin-top:8px">${esc(O.err)}</div>` : ''}</div>`;
}

function bannerHtml() {
  return '<div class="callout" id="depth-sim-banner" role="status"><b>Simulated outage</b> &mdash; fallbacks active. Voice, speech and WhatsApp are on their fallbacks until it ends.</div>';
}

function paint() {
  const usage = root && root.querySelector('#voice-usage');
  const old = root && root.querySelector('#depth-outage');
  if (usage && O.st && !O.denied) {
    if (!old) usage.insertAdjacentHTML('beforebegin', cardHtml());
    else if (old.dataset.sig !== sig()) { old.outerHTML = cardHtml(); }
    const c = root.querySelector('#depth-outage'); if (c) c.dataset.sig = sig();
  } else if (old && !usage) { /* page changed: main.js re-rendered without it */ }
  const top = root && root.querySelector('.cw-top');
  const ban = root && root.querySelector('#depth-sim-banner');
  const showBanner = usage && O.st && O.st.active && !O.denied;
  if (showBanner && !ban && top) top.insertAdjacentHTML('afterend', bannerHtml());
  if (!showBanner && ban) ban.remove();
  const foot = root && root.querySelector('footer');   // link to the public page from the dashboard footer
  if (foot && !foot.querySelector('a[href="/how.html"]')) foot.insertAdjacentHTML('beforeend', ' &middot; <a href="/how.html">How Hisaab is built</a>');
}
const sig = () => [O.st && O.st.active, O.st && O.st.real && O.st.real.reason, O.busy, O.err].join('|');

async function refresh(force) {
  if (!tok()) { setSt(null); O.denied = null; return; }
  if (O.denied === tok()) return;
  if (!force && O.st && Date.now() - O.at < 15000) return;
  O.at = Date.now();
  try { setSt(await api('GET')); O.denied = null; }
  catch (e) { if (e.status === 401 || e.status === 403) { O.denied = tok(); setSt(null); } }
  paint(); ticker();
}

function ticker() {
  clearInterval(O.tick); O.tick = null;
  if (!(O.st && O.st.active)) return;
  O.tick = setInterval(() => {
    const el = root.querySelector('#depth-left');
    const s = left();
    if (el) el.textContent = mmss(s);
    if (s <= 0) { setSt({ ...O.st, active: false }); clearInterval(O.tick); O.tick = null; refresh(true); }
  }, 1000);
}

async function act(kind) {
  if (O.busy) return;
  O.busy = true; O.err = null; paint();
  try { setSt(kind === 'on' ? await api('POST', { minutes: (O.st && O.st.default_minutes) || 5 }) : await api('DELETE')); }
  catch (e) { O.err = e.message; }
  O.busy = false; O.at = Date.now(); paint(); ticker();
}

if (root) {
  let pending = false;
  new MutationObserver(() => {
    if (pending) return;
    pending = true;
    requestAnimationFrame(() => {
      pending = false;
      if (root.querySelector('#voice-usage') || root.querySelector('footer')) { if (O.st || O.denied === tok()) paint(); refresh(false); }
    });
  }).observe(root, { childList: true, subtree: true });
  root.addEventListener('click', (ev) => {
    const b = ev.target.closest && ev.target.closest('[data-depth]');
    if (b) act(b.dataset.depth);
  });
}
