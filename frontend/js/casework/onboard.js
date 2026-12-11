// Caseworker "Helpdesk tools": register a worker (assisted onboarding + printable ID card), family access
// requests (two steps) and PIN reset codes. Self-contained: it adds one sidebar button to the existing
// dashboard and draws its own panel, so casework/main.js is not edited. Backend: routes/access.py.
const root = document.getElementById('casework-root');
const $ = (s, r = document) => r.querySelector(s);
const esc = (s) => String(s ?? '').replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
const tok = () => { try { return sessionStorage.getItem('cw_token'); } catch (e) { return null; } };
const LANGS = [['hi-IN', 'हिन्दी'], ['bn-IN', 'বাংলা'], ['od-IN', 'ଓଡ଼ିଆ'], ['ta-IN', 'தமிழ்'], ['te-IN', 'తెలుగు'], ['kn-IN', 'ಕನ್ನಡ'], ['ml-IN', 'മലയാളം'], ['en-IN', 'English']];
const PURPOSES = [['voice_recordings', 'Voice recordings', true], ['photos', 'Photos and documents', true], ['location', 'Location', false], ['share_helpdesk', 'Share the diary with this helpdesk (needed)', true], ['research', 'Anonymous research use', false]];
const REASONS = [['death', 'Death'], ['serious_injury', 'Serious injury'], ['missing', 'Missing']];

try { // own stylesheet
  const l = document.createElement('link'); l.rel = 'stylesheet'; l.href = 'css/features/access.css'; document.head.appendChild(l);
} catch (e) { /* ignore */ }

const P = { open: false, tab: 'register', lang: 'hi-IN', notice: null, result: null, onboarded: [], workers: [], nominees: [], requests: [], me: null, reset: null, issued: null, msg: '', err: '', busy: false };

async function api(path, opts = {}) {
  const headers = { ...(opts.headers || {}) };
  if (tok()) headers.Authorization = 'Bearer ' + tok();
  if (opts.body) headers['Content-Type'] = 'application/json';
  const r = await fetch('/api' + path, { ...opts, headers });
  const ct = r.headers.get('content-type') || '';
  const data = ct.includes('json') ? await r.json().catch(() => null) : await r.text();
  if (!r.ok) {
    const d = data && typeof data === 'object' ? (typeof data.detail === 'object' ? data.detail : data) : {};
    const e = new Error(d.message || (typeof data === 'string' ? data : '') || 'HTTP ' + r.status); e.status = r.status; e.code = d.error; throw e;
  }
  return data;
}
const post = (p, b) => api(p, { method: 'POST', body: JSON.stringify(b || {}) });

/* ---------------- attach to the dashboard ---------------- */
function attach() {
  const nav = $('.cw-nav', root);
  if (nav && !$('#acc-nav', nav)) {
    const b = document.createElement('button'); b.id = 'acc-nav'; b.type = 'button'; b.innerHTML = '<span aria-hidden="true">🧰</span>Helpdesk tools';
    b.addEventListener('click', () => { P.open = true; P.err = ''; P.msg = ''; load(); });
    nav.appendChild(b);
  }
  if (!nav) P.open = false;
  const main = $('.cw-main', root);
  if (P.open && main && !main.dataset.acc) draw();
}
new MutationObserver(attach).observe(root, { childList: true, subtree: true });
attach();
document.addEventListener('click', (ev) => { // any other dashboard navigation leaves the panel
  const b = ev.target.closest('.cw-nav button[data-act]'); if (b) P.open = false;
}, true);

async function load() {
  try {
    const [onb, ws, rq] = await Promise.all([api('/access/onboarded'), api('/casework/workers'), api('/access/family/requests')]);
    P.onboarded = onb.items; P.workers = Array.isArray(ws) ? ws : []; P.requests = rq.items; P.me = rq.me;
    if (!P.notice) { try { P.notice = (await api('/identity/notice')).languages; } catch (e) { P.notice = null; } }
  } catch (e) { P.err = e.message; }
  draw();
}

/* ---------------- views ---------------- */
function tabs() {
  const t = [['register', 'Register a worker'], ['family', 'Family access'], ['reset', 'Reset a PIN']];
  return `<div class="acc-cw-tabs" role="tablist">${t.map(([k, l]) => `<button type="button" role="tab" data-acc="tab" data-tab="${k}" aria-pressed="${P.tab === k}">${l}</button>`).join('')}</div>`;
}
const wopts = () => P.workers.map((w) => `<option value="${w.id}">${esc(w.name)} (${esc(w.city || '')})</option>`).join('');
const note = () => (P.err ? `<div class="callout red" role="alert">${esc(P.err)}</div>` : '') + (P.msg ? `<div class="callout" role="status">${esc(P.msg)}</div>` : '');

function noticeBlock() {
  const n = P.notice && (P.notice[P.lang] || P.notice['en-IN']);
  if (!n) return '';
  const items = Object.values(n.items || {}).map((x) => `<li>${esc(x)}</li>`).join('');
  return `<div class="acc-cw-notice" lang="${esc(P.lang.slice(0, 2))}"><p><b>${esc(n.intro)}</b></p><ul>${items}</ul><p>${esc(n.withdraw)}</p></div>`;
}

function registerView() {
  if (P.result) {
    const r = P.result;
    return `<div class="cw-card"><h3>Worker registered</h3><dl class="kv"><dt>Name</dt><dd>${esc(r.worker.name)}</dd><dt>Hisaab ID</dt><dd><b>${esc(r.hisaab_id)}</b></dd></dl>
      <p>Temporary PIN. Tell it to the worker now.</p><div class="acc-cw-secret" aria-label="Temporary PIN">${esc(r.temporary_pin)}</div>
      <div class="acc-cw-once">Shown only once. The worker must choose their own PIN the first time they log in, and within 7 days. The ID card never shows the PIN.</div>
      <div class="row"><button class="btn primary acc-cw-btn" data-acc="card" data-id="${r.worker.id}" data-size="a6">Print ID card (A6)</button>
      <button class="btn acc-cw-btn" data-acc="card" data-id="${r.worker.id}" data-size="card">Print card size</button>
      <button class="btn acc-cw-btn" data-acc="another">Register another worker</button></div></div>`;
  }
  const langOpts = LANGS.map(([c, n]) => `<option value="${c}" ${P.lang === c ? 'selected' : ''}>${esc(n)} (${c})</option>`).join('');
  const cons = PURPOSES.map(([k, l, d]) => `<label class="acc-cw-check"><input type="checkbox" id="c-${k}" ${d ? 'checked' : ''} ${k === 'share_helpdesk' ? 'disabled' : ''}><span>${esc(l)}</span></label>`).join('');
  const recent = P.onboarded.length ? `<div class="cw-card"><h3>Recently registered here</h3><table class="cw-t"><thead><tr><th>Name</th><th>Hisaab ID</th><th>From</th><th>PIN</th><th></th></tr></thead><tbody>${P.onboarded.map((o) => `<tr><td>${esc(o.name)}</td><td>${esc(o.hisaab_id)}</td><td>${esc([o.home_district, o.home_state].filter(Boolean).join(', '))}</td><td>${o.temp_pin_pending ? 'temporary' : 'own PIN'}</td><td><button class="btn sm" data-acc="card" data-id="${o.worker_id}" data-size="a6">Print card</button></td></tr>`).join('')}</tbody></table></div>` : '';
  return `${note()}<div class="cw-card"><h3>Register a worker in person</h3>
    <p class="small muted">Use this only with the worker in front of you. Read the privacy notice aloud in their language, then record what they chose.</p>
    <div class="cw-grid g2"><div><label class="f" for="o-name">Name</label><input class="i" id="o-name" autocomplete="off"></div>
    <div><label class="f" for="o-lang">Language</label><select class="i" id="o-lang">${langOpts}</select></div>
    <div><label class="f" for="o-state">Home state</label><input class="i" id="o-state" autocomplete="off"></div>
    <div><label class="f" for="o-district">Home district</label><input class="i" id="o-district" autocomplete="off"></div>
    <div><label class="f" for="o-phone">Phone (optional)</label><input class="i" id="o-phone" inputmode="tel" autocomplete="off"></div>
    <div><label class="f" for="o-hd">Helpdesk phone for the card (optional)</label><input class="i" id="o-hd" inputmode="tel" autocomplete="off"></div></div>
    <h3 style="margin-top:16px">Privacy notice, to read aloud</h3>${noticeBlock()}
    <h3>What the worker chose</h3>${cons}
    <h3>You confirm</h3>
    <label class="acc-cw-check"><input type="checkbox" id="a-present"><span>The worker was present in person.</span></label>
    <label class="acc-cw-check"><input type="checkbox" id="a-read"><span>I read the notice aloud in the worker's language and they agreed to the choices above.</span></label>
    <label class="acc-cw-check"><input type="checkbox" id="a-18"><span>The worker is 18 or older.</span></label>
    <div style="height:10px"></div><button class="btn primary acc-cw-btn" data-acc="register" ${P.busy ? 'disabled' : ''}>Register worker</button></div>${recent}`;
}

// fix5: cooling-off start time in IST
const istTime = (iso) => { try { return new Date(iso).toLocaleString('en-IN', { day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit', timeZone: 'Asia/Kolkata' }) + ' IST'; } catch (e) { return iso; } };

function familyView() {
  const nom = P.nominees.map((n) => `<option value="${n.id}">${esc(n.name)} (${esc(n.relation)})</option>`).join('');
  const form = `<div class="cw-card"><h3>Step 1: open a family access request</h3>
    <p class="small muted">Only after you have seen proof. Nothing is given to the family yet. A second check is needed in step 2, and the worker is told if a WhatsApp number is linked.</p>
    <div class="cw-grid g2"><div><label class="f" for="f-w">Worker</label><select class="i" id="f-w"><option value="">Choose</option>${wopts()}</select></div>
    <div><label class="f" for="f-n">Nominee</label><select class="i" id="f-n">${nom || '<option value="">Choose a worker first</option>'}</select></div>
    <div><label class="f" for="f-r">Reason</label><select class="i" id="f-r">${REASONS.map(([k, l]) => `<option value="${k}">${l}</option>`).join('')}</select></div></div>
    <label class="f" for="f-p">What proof did you see? (certificate, hospital or police report, ...)</label><textarea class="i" id="f-p"></textarea>
    <label class="acc-cw-check"><input type="checkbox" id="f-id"><span>I checked the nominee's photo ID in person.</span></label>
    <button class="btn primary acc-cw-btn" data-acc="fam-open">Record request</button></div>`;
  const rows = P.requests.map((r) => {
    const act = r.status === 'pending'
      ? `<div class="row"><input class="i grow" id="cn-${r.id}" placeholder="What did you re-check?"><label class="acc-cw-check"><input type="checkbox" id="cr-${r.id}"><span>I re-checked the proof</span></label>
         <button class="btn green acc-cw-btn" data-acc="fam-confirm" data-id="${r.id}">Step 2: confirm</button><button class="btn acc-cw-btn" data-acc="fam-reject" data-id="${r.id}">Decline</button></div>
         ${r.opened_by === P.me ? '<p class="small muted">You opened this one. A different caseworker confirms it, unless you are the only one at this helpdesk.</p>' : ''}`
      : r.status === 'confirmed' ? `<button class="btn acc-cw-btn" data-acc="fam-revoke" data-id="${r.id}">Stop access</button>` : '';
    return `<tr><td>#${r.id}</td><td>${esc(r.worker_name)} (${esc(r.hisaab_id)})</td><td>${esc(r.nominee_name)} (${esc(r.nominee_relation)})</td><td>${esc(r.reason)}</td><td>${esc(r.status)}${r.code ? '<br><span class="small muted">' + (r.code.active_from ? 'active from ' + esc(istTime(r.code.active_from)) + ', ' : '') + 'until ' + esc(String(r.code.expires_at).slice(0, 10)) + '</span>' : ''}</td><td>${act}</td></tr>`;
  }).join('');
  const issued = P.issued ? `<div class="cw-card"><h3>Access code</h3><div class="acc-cw-secret">${esc(P.issued.access_code)}</div>
    <div class="acc-cw-once">Shown only once. Give it to the nominee in person. It is read-only and works for 30 days (until ${esc(String(P.issued.expires_at).slice(0, 10))}).${P.issued.active_from ? ' <b>Cooling-off: the code starts working at ' + esc(istTime(P.issued.active_from)) + '.</b> The worker has been told and can stop it.' : ''} The nominee opens ${esc(location.origin)}/family.html.</div></div>` : '';
  return `${note()}${issued}${form}<div class="cw-card cw-scroll"><h3>Requests at this helpdesk</h3>${rows ? `<table class="cw-t"><thead><tr><th>#</th><th>Worker</th><th>Nominee</th><th>Reason</th><th>Status</th><th></th></tr></thead><tbody>${rows}</tbody></table>` : '<span class="muted">No requests yet.</span>'}</div>`;
}

function resetView() {
  const out = P.reset ? `<div class="cw-card"><h3>Reset code</h3><div class="acc-cw-secret">${esc(P.reset.reset_code)}</div>
    <div class="acc-cw-once">Shown only once. Valid until ${esc(String(P.reset.expires_at).slice(0, 16).replace('T', ' '))} (2 hours). Hisaab ID: ${esc(P.reset.hisaab_id)}. The worker taps "Forgot your PIN or have a reset code?" on the Hisaab login screen.</div></div>` : '';
  return `${note()}${out}<div class="cw-card"><h3>Reset a worker's PIN (phone lost or PIN forgotten)</h3>
    <p class="small muted">Check who they are before you issue a code. A worker waiting for account deletion cannot be reset: they must restore the account first.</p>
    <label class="f" for="r-w">Worker</label><select class="i" id="r-w"><option value="">Choose</option>${wopts()}</select>
    <label class="acc-cw-check"><input type="checkbox" id="r-id"><span>I saw a photo ID in person.</span></label>
    <label class="acc-cw-check"><input type="checkbox" id="r-face"><span>The face matches the ID.</span></label>
    <label class="acc-cw-check"><input type="checkbox" id="r-det"><span>The worker's details match (name, village, employer or site).</span></label>
    <label class="f" for="r-note">Note (optional)</label><input class="i" id="r-note">
    <div style="height:10px"></div><button class="btn primary acc-cw-btn" data-acc="reset-issue">Issue one-time code</button></div>`;
}

function draw() {
  const main = $('.cw-main', root); if (!main || !P.open) return;
  main.dataset.acc = '1';
  root.querySelectorAll('.cw-nav button').forEach((b) => { if (b.id === 'acc-nav') b.setAttribute('aria-current', 'page'); else b.removeAttribute('aria-current'); });
  const body = { register: registerView, family: familyView, reset: resetView }[P.tab]();
  main.innerHTML = `<div class="cw-top"><h1>Helpdesk tools</h1><span class="cw-sp"></span></div>${tabs()}${body}`;
  const l = $('#o-lang', main);
  if (l) l.addEventListener('change', () => { P.lang = l.value; const keep = snapshot(); draw(); restore(keep); });
  const fw = $('#f-w', main);
  if (fw) fw.addEventListener('change', async () => {
    try { P.nominees = fw.value ? (await api(`/access/workers/${fw.value}/nominees`)).nominees : []; } catch (e) { P.err = e.message; }
    const v = fw.value; draw(); const s = $('#f-w'); if (s) s.value = v;
  });
}
const FIELDS = ['o-name', 'o-state', 'o-district', 'o-phone', 'o-hd'];
const snapshot = () => Object.fromEntries(FIELDS.map((k) => [k, ($('#' + k) || {}).value || '']));
const restore = (s) => FIELDS.forEach((k) => { const el = $('#' + k); if (el) el.value = s[k]; });
const val = (id) => (($('#' + id) || {}).value || '').trim();
const chk = (id) => !!($('#' + id) || {}).checked;

/* ---------------- actions ---------------- */
async function openCard(id, size) {
  const w = window.open('', '_blank');   // synchronously, so popup blockers allow it
  try {
    const html = await api(`/access/card/${id}?size=${size}`);
    const url = URL.createObjectURL(new Blob([html], { type: 'text/html' }));
    if (w) w.location.href = url; else window.location.href = url;
  } catch (e) { if (w) w.close(); P.err = e.message; draw(); }
}

const ACTIONS = {
  tab: (el) => { P.tab = el.dataset.tab; P.err = ''; P.msg = ''; P.issued = null; P.reset = null; draw(); },
  another: () => { P.result = null; draw(); },
  card: (el) => openCard(el.dataset.id, el.dataset.size),
  register: async () => {
    P.err = ''; P.msg = '';
    const body = { name: val('o-name'), language: P.lang, home_state: val('o-state') || null, home_district: val('o-district') || null,
      phone: val('o-phone') || null, helpdesk_phone: val('o-hd') || null, over18: chk('a-18'), worker_present: chk('a-present'), notice_read_aloud: chk('a-read'),
      consents: Object.fromEntries(PURPOSES.map(([k]) => [k, k === 'share_helpdesk' ? true : chk('c-' + k)])) };
    if (!body.name) { P.err = 'Enter the worker\'s name.'; draw(); return; }
    try { P.result = await post('/access/onboard', body); P.onboarded = (await api('/access/onboarded')).items; P.workers = await api('/casework/workers'); }
    catch (e) { P.err = e.message; }
    draw();
  },
  'fam-open': async () => {
    P.err = ''; P.msg = '';
    try {
      await post('/access/family/requests', { worker_id: Number(val('f-w')), nominee_id: Number(val('f-n')), reason: val('f-r'), proof_notes: val('f-p'), nominee_id_seen: chk('f-id') });
      P.msg = 'Request recorded. Step 2 is still needed before the family gets anything.'; P.requests = (await api('/access/family/requests')).items;
    } catch (e) { P.err = e.message; }
    draw();
  },
  'fam-confirm': async (el) => {
    P.err = ''; P.msg = '';
    try {
      P.issued = await post(`/access/family/requests/${el.dataset.id}/confirm`, { confirm_note: val('cn-' + el.dataset.id), proof_rechecked: chk('cr-' + el.dataset.id) });
      P.requests = (await api('/access/family/requests')).items;
    } catch (e) { P.err = e.message; }
    draw();
  },
  'fam-reject': async (el) => { try { await post(`/access/family/requests/${el.dataset.id}/reject`, { note: val('cn-' + el.dataset.id) }); P.requests = (await api('/access/family/requests')).items; } catch (e) { P.err = e.message; } draw(); },
  'fam-revoke': async (el) => { try { await post(`/access/family/requests/${el.dataset.id}/revoke`); P.msg = 'Access stopped.'; P.requests = (await api('/access/family/requests')).items; } catch (e) { P.err = e.message; } draw(); },
  'reset-issue': async () => {
    P.err = ''; P.msg = ''; P.reset = null;
    try { P.reset = await post('/access/recovery/issue', { worker_id: Number(val('r-w')), photo_id_seen: chk('r-id'), face_matches: chk('r-face'), details_match: chk('r-det'), note: val('r-note') }); }
    catch (e) { P.err = e.message; }
    draw();
  },
};
root.addEventListener('click', (ev) => {
  const el = ev.target.closest('[data-acc]'); if (!el || !ACTIONS[el.dataset.acc] || P.busy) return;
  P.busy = true;
  Promise.resolve(ACTIONS[el.dataset.acc](el)).catch((e) => { P.err = e.message; draw(); }).finally(() => { P.busy = false; });
});
