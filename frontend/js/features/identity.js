// Feature module: identity, consent and safety (owned by the identity agent).
// Hisaab ID + PIN, per-profile tokens, PIN pad, spoken consent, privacy + safety screens,
// discreet mode with quick exit, auto-lock, duress PIN, deletion with escrow.
// Public surface for other modules: app.identity = { consent(purpose), isDiscreet(), lock(), applyUi(ui), ... }
import { STRINGS } from './identity-strings.js';

const PURPOSES = ['voice_recordings', 'photos', 'location', 'share_helpdesk', 'research'];
const IDLE_MS = 5 * 60 * 1000;
const PROFILES_KEY = 'hisaab_profiles';

export function register(app) {
  const { state, esc, T, store, $ } = app;
  app.addStrings(STRINGS);

  const id = state.identity = {
    profiles: [], token: null, consents: {}, discreet: false, hasDuress: false,
    locked: false, reveal: false, notice: null, demo: null, pad: null,
    privacy: null, safetyConfirm: false,
  };
  try { id.profiles = JSON.parse(store.get(PROFILES_KEY) || '[]').filter((p) => p && p.hisaab_id); } catch (e) { id.profiles = []; }
  const saveProfiles = () => store.set(PROFILES_KEY, JSON.stringify(id.profiles));
  const profileOf = (hid) => id.profiles.find((p) => p.hisaab_id === hid);
  const activeProfile = () => (state.worker && id.profiles.find((p) => p.hisaab_id === state.worker.hisaab_id)) || null;
  // token of the profile that was active last time (core stores the worker id)
  { const last = (() => { try { return JSON.parse(store.get('hisaab_worker') || 'null'); } catch (e) { return null; } })();
    const p = last && id.profiles.find((x) => x.hisaab_id === last.hisaab_id); if (p) id.token = p.token; }

  const lang = () => (state.worker && state.worker.language) || state.setup.lang || state.lang;
  const consent = (p) => !!(id.consents && id.consents[p]);
  const say = (text, l) => { if (text) app.speak(text, l || lang(), null, { quiet: true }); };

  /* ---------------- low-level fetch (returns {status, data}; never throws) ---------------- */
  async function idFetch(path, method = 'GET', body, token) {
    const headers = {};
    if (body !== undefined) headers['Content-Type'] = 'application/json';
    const t = token === undefined ? id.token : token;
    if (t) headers.Authorization = 'Bearer ' + t;
    try {
      const r = await fetch('/api' + path, { method, headers, body: body !== undefined ? JSON.stringify(body) : undefined });
      let data = {}; try { data = await r.json(); } catch (e) { data = {}; }
      return { status: r.status, data: data || {} };
    } catch (e) { return { status: 0, data: {} }; }
  }
  const errText = (r) => {
    if (r.status === 401 && r.data.error === 'bad_pin') return T('id_wrong_pin', { n: r.data.attempts_left });
    if (r.status === 429) return T('id_locked', { m: Math.max(1, Math.ceil((r.data.retry_after || 300) / 60)) });
    if (r.status === 0) return T('api_down');
    return T('error');
  };

  /* ---------------- hooks into the core app ---------------- */
  app.hooks.beforeRequest.push((opts) => {
    if (!id.token) return opts;
    const h = { ...(opts.headers || {}) };
    if (!h.Authorization) h.Authorization = 'Bearer ' + id.token;
    return { ...opts, headers: h };
  });
  app.hooks.onError.push((status, path) => {
    if (status === 401 && state.worker && state.screen !== 'boot' && !String(path).startsWith('/identity/') && !id.locked) {
      lock(); // session ended: ask for the PIN again
    }
  });
  // GPS only with location consent (confirm.js calls app.geo() on save)
  const geo0 = app.geo; app.geo = () => (consent('location') ? geo0() : Promise.resolve({}));
  app.hooks.beforeSave.push((entry) => { if (!consent('location')) { delete entry.latitude; delete entry.longitude; } return entry; });
  // neutral notifications in discreet mode
  const toast0 = app.toast;
  app.toast = (msg, kind, ms) => toast0(id.discreet ? T(kind === 'err' ? 'id_neutral_err' : 'id_neutral_ok') : msg, kind, ms);

  /* ---------------- sessions / profiles ---------------- */
  function applySession(data) {
    const w = data.worker;
    id.token = data.token;
    const p = { hisaab_id: w.hisaab_id, id: w.id, name: w.name, language: w.language, token: data.token, expires_at: data.expires_at };
    id.profiles = [...id.profiles.filter((x) => x.hisaab_id !== w.hisaab_id), p]; saveProfiles();
    id.consents = data.consents || {}; id.discreet = !!data.discreet; id.hasDuress = !!data.has_duress;
    if (!state.worker || state.worker.id !== w.id) app.setWorker(w);
    id.locked = false; id.reveal = false; resetIdle(); paintMode();
  }
  async function loginWith(hid, pin) {
    const r = await idFetch('/identity/login', 'POST', { hisaab_id: hid, pin }, null);
    if (r.status === 200) { applySession(r.data); return { ok: true }; }
    if (r.status === 404) { id.profiles = id.profiles.filter((p) => p.hisaab_id !== hid); saveProfiles(); return { error: T('error'), gone: true }; }
    return { error: errText(r) };
  }
  function forgetLocal() {
    id.token = null; id.consents = {}; id.discreet = false; id.hasDuress = false; id.locked = false;
    state.worker = null; state.summary = null; state.entries = null;
    store.del('hisaab_worker_id'); store.del('hisaab_worker'); paintMode();
  }
  app.identity = {
    consent, isDiscreet: () => id.discreet, lock, loginWith, idFetch, openPad, closePad, say,
    applyUi(ui) { if (!ui) return; if (ui.identity === 'lock') lock(); if (ui.identity === 'discreet') { id.discreet = !!ui.on; paintMode(); } },
  };

  /* ---------------- PIN pad (modal, or full-screen lock) ---------------- */
  function padEl() {
    let el = $('#id-pad');
    if (!el) { el = document.createElement('div'); el.id = 'id-pad'; el.className = 'id-pad'; el.setAttribute('role', 'dialog'); el.setAttribute('aria-modal', 'true'); document.body.appendChild(el); }
    return el;
  }
  // cfg: {title, sub, onSubmit(pin) -> {ok}|{error}, onCancel?, lock?, speak?}
  function openPad(cfg) {
    id.pad = { ...cfg, value: '', error: '', busy: false };
    renderPad();
    if (cfg.speak !== false) say(cfg.title, cfg.lang);
  }
  function closePad() { id.pad = null; const el = $('#id-pad'); if (el) el.remove(); }
  function renderPad() {
    const p = id.pad; if (!p) return;
    const el = padEl();
    const dots = [0, 1, 2, 3].map((i) => `<span class="id-dot${i < p.value.length ? ' on' : ''}"></span>`).join('');
    const keys = ['1', '2', '3', '4', '5', '6', '7', '8', '9', 'speak', '0', 'back'].map((k) => {
      if (k === 'speak') return `<button class="id-key id-key-sm" data-action="id-key" data-k="speak" aria-label="${esc(T('id_listen'))}">🔊</button>`;
      if (k === 'back') return `<button class="id-key id-key-sm" data-action="id-key" data-k="back" aria-label="⌫">⌫</button>`;
      return `<button class="id-key" data-action="id-key" data-k="${k}">${k}</button>`;
    }).join('');
    el.classList.toggle('lock', !!p.lock);
    el.innerHTML = `<div class="id-pad-card">
      <h2 class="id-pad-title">${esc(p.title)}</h2>
      ${p.sub ? `<p class="id-pad-sub">${esc(p.sub)}</p>` : ''}
      <div class="id-dots" aria-hidden="true">${dots}</div>
      <p class="id-err" role="alert">${esc(p.error || '')}</p>
      <div class="id-keys">${keys}</div>
      ${p.onCancel ? `<button class="btn btn-ghost" data-action="id-pad-cancel">${esc(T('id_cancel'))}</button>` : ''}
      ${p.extra || ''}</div>`;
  }
  async function padInput(k) {
    const p = id.pad; if (!p || p.busy) return;
    if (k === 'speak') { say(p.title, p.lang); return; }
    if (k === 'back') p.value = p.value.slice(0, -1);
    else if (/^\d$/.test(k) && p.value.length < 4) p.value += k;
    p.error = ''; renderPad();
    if (p.value.length !== 4) return;
    p.busy = true;
    const pin = p.value;
    let res; try { res = await p.onSubmit(pin); } catch (e) { res = { error: T('error') }; }
    if (id.pad !== p) return;           // onSubmit opened the next pad
    if (res && res.error) { p.error = res.error; p.value = ''; p.busy = false; renderPad(); say(res.error, p.lang); return; }
    closePad();
  }
  app.actions['id-key'] = (el) => padInput(el.dataset.k);
  app.actions['id-pad-cancel'] = () => { const p = id.pad; closePad(); if (p && p.onCancel) p.onCancel(); };
  document.addEventListener('keydown', (ev) => {
    if (!id.pad || ev.metaKey || ev.ctrlKey) return;
    if (/^\d$/.test(ev.key)) padInput(ev.key); else if (ev.key === 'Backspace') padInput('back');
  });

  // two-step "choose a PIN": onDone(pin) -> {ok}|{error}
  function choosePin(titleKey, onDone, onCancel, l) {
    const first = () => openPad({ title: T(titleKey), lang: l, onCancel, onSubmit: (pin1) => { second(pin1); return { ok: true }; } });
    const second = (pin1) => openPad({
      title: T('id_repeat_pin'), lang: l, onCancel,
      onSubmit: async (pin2) => {
        if (pin1 !== pin2) { first(); const p = id.pad; p.error = T('id_mismatch'); renderPad(); say(T('id_mismatch'), l); return { ok: true }; }
        return onDone(pin2);
      },
    });
    first();
  }

  /* ---------------- lock, cover (calculator), quick exit, idle ---------------- */
  let idleTimer = null;
  function resetIdle() {
    clearTimeout(idleTimer);
    if (id.discreet && state.worker && !id.locked) idleTimer = setTimeout(() => lock(), IDLE_MS);
  }
  ['pointerdown', 'keydown', 'touchstart'].forEach((ev) => document.addEventListener(ev, resetIdle, { passive: true }));
  document.addEventListener('visibilitychange', () => { if (document.hidden && id.discreet && state.worker) lock(); });

  function lock() {
    if (!state.worker || id.locked) return;
    id.locked = true; id.reveal = false; app.stopSpeech(); closePad(); clearTimeout(idleTimer);
    document.body.classList.add('id-locked'); paintMode();
    const hid = state.worker.hisaab_id; const name = state.worker.name;
    if (id.discreet) { showCover(hid); return; }
    openPad({ lock: true, title: T('id_pin_for', { name }), sub: '', speak: true, lang: lang(),
      onSubmit: async (pin) => { const r = await loginWith(hid, pin); if (r.ok) { document.body.classList.remove('id-locked'); app.render(); } return r; },
      extra: `<button class="link-btn id-switch" data-action="id-switch">${esc(T('switch_worker'))}</button>` });
  }
  app.actions['id-switch'] = () => { closePad(); id.locked = false; document.body.classList.remove('id-locked'); state.setup.stage = 'who'; app.go('setup'); };
  app.actions['id-lock'] = () => lock();

  function showCover(hid) {
    let el = $('#id-cover');
    if (!el) { el = document.createElement('div'); el.id = 'id-cover'; document.body.appendChild(el); }
    document.title = 'Calculator';
    let expr = '', shown = '0';
    const draw = () => {
      const k = (l, cls = '') => `<button class="cv-k ${cls}" data-k="${l}">${l}</button>`;
      el.innerHTML = `<div class="cv"><div class="cv-title">${esc(T('id_notes'))}</div><div class="cv-disp" aria-live="polite">${esc(shown)}</div>
        <div class="cv-grid">${['C', '⌫', '÷', '×', '7', '8', '9', '−', '4', '5', '6', '+', '1', '2', '3', '=', '0', '.'].map((l) => k(l, '+−×÷='.includes(l) ? 'op' : l === 'C' || l === '⌫' ? 'fn' : (l === '0' ? 'z' : ''))).join('')}</div></div>`;
      el.querySelectorAll('.cv-k').forEach((b) => b.addEventListener('click', () => press(b.dataset.k)));
    };
    const calc = (s) => {
      const e = s.replace(/×/g, '*').replace(/÷/g, '/').replace(/−/g, '-');
      if (!/^[0-9+\-*/. ]+$/.test(e)) return 'Error';
      try { const v = Function('"use strict";return (' + e + ')')(); return Number.isFinite(v) ? String(Math.round(v * 1e8) / 1e8) : 'Error'; } catch (x) { return 'Error'; }
    };
    const press = async (k) => {
      if (k === 'C') { expr = ''; shown = '0'; }
      else if (k === '⌫') { expr = expr.slice(0, -1); shown = expr || '0'; }
      else if (k === '=') {
        if (/^\d{4}$/.test(expr)) {            // a bare 4-digit number then "=" is the PIN
          const r = await loginWith(hid, expr);
          if (r.ok) { hideCover(); app.render(); return; }
        }
        if (expr) { shown = calc(expr); expr = shown === 'Error' ? '' : shown; }
      } else { expr += k; shown = expr; }
      draw();
    };
    el.hidden = false; draw();
  }
  function hideCover() { const el = $('#id-cover'); if (el) el.remove(); document.body.classList.remove('id-locked'); id.locked = false; paintMode(); }
  app.actions['id-quick-exit'] = () => lock();
  app.actions['id-reveal'] = () => { id.reveal = !id.reveal; paintMode(); };

  /* ---------------- discreet look ---------------- */
  function paintMode() {
    document.body.classList.toggle('id-discreet', !!(id.discreet && state.worker));
    document.body.classList.toggle('id-reveal', !!id.reveal);
    document.title = id.discreet && state.worker ? T('id_notes') : 'Hisaab — Your Work, Your Record';
    let q = $('#id-qx');
    const want = id.discreet && state.worker && !id.locked;
    if (want && !q) { q = document.createElement('button'); q.id = 'id-qx'; q.className = 'id-qx'; q.setAttribute('data-action', 'id-quick-exit'); q.textContent = '✕'; document.body.appendChild(q); }
    if (q) { q.hidden = !want; q.setAttribute('aria-label', T('id_quick_exit')); q.title = T('id_quick_exit'); }
  }
  app.hooks.afterRender.push((root) => {
    paintMode();
    if (id.discreet && state.worker) {
      const b = $('#header .brand'); if (b) b.innerHTML = `<span class="logo" aria-hidden="true">📝</span><span>${esc(T('id_notes'))}</span>`;
      const bal = $('.balance', root); if (bal) { bal.setAttribute('data-action', 'id-reveal'); bal.setAttribute('role', 'button'); }
    }
  });

  /* ---------------- boot: validate the stored session, lock if discreet ---------------- */
  app.hooks.onBoot.push(async () => {
    try { const d = await idFetch('/identity/demo', 'GET', undefined, null); id.demo = d.status === 200 ? d.data : null; } catch (e) { id.demo = null; }
    if (!state.worker) return;
    const r = await idFetch('/identity/me');
    if (r.status === 200) {
      id.consents = r.data.consents || {}; id.discreet = !!r.data.discreet; id.hasDuress = !!r.data.has_duress;
      paintMode();
      if (id.discreet) setTimeout(() => lock(), 0);
    } else if (r.status === 0) { /* offline: keep cached worker */ }
    else {
      const hid = state.worker.hisaab_id;                    // session ended or never had a PIN
      forgetLocal();
      if (hid && profileOf(hid)) state.setup.autoPick = hid;
    }
  });
  app.hooks.onScreen.push((name) => {
    if (name === 'setup' && state.setup.autoPick) { const h = state.setup.autoPick; state.setup.autoPick = null; app.actions['pick-profile']({ dataset: { hid: h } }); }
    paintMode();
  });

  /* ---------------- notice + consent (used by setup and the privacy screen) ---------------- */
  async function loadNotice() {
    if (id.notice) return id.notice;
    const r = await idFetch('/identity/notice', 'GET', undefined, null);
    if (r.status === 200) id.notice = r.data;
    return id.notice;
  }
  const noticeFor = (l) => id.notice && (id.notice.languages[l] || id.notice.languages['en-IN']);
  const fullNotice = (l) => { const n = noticeFor(l); return n ? [n.intro, ...PURPOSES.map((p) => n.items[p]), n.withdraw].join(' ') : ''; };
  app.identity.loadNotice = loadNotice; app.identity.noticeFor = noticeFor; app.identity.fullNotice = fullNotice;

  function consentRows(values, action, l) {
    const n = noticeFor(l); if (!n) return `<div class="center-load"><div class="spinner"></div></div>`;
    return PURPOSES.map((p) => {
      const on = !!values[p];
      return `<div class="id-row"><div class="id-row-txt"><b>${esc(T('id_p_' + p))}</b><div class="small">${esc(n.items[p])}</div>
        ${p === 'share_helpdesk' ? `<div class="small muted">${esc(T('id_helpdesk_hint'))}</div>` : ''}</div>
        <button class="id-switch-btn" role="switch" aria-checked="${on}" data-action="${action}" data-p="${p}" aria-label="${esc(T('id_p_' + p))}"><span>${esc(T(on ? 'id_on' : 'id_off'))}</span></button></div>`;
    }).join('');
  }
  app.identity.consentRows = consentRows;

  /* ---------------- privacy screen ---------------- */
  app.loaders.privacy = async () => {
    if (!state.worker) return;
    await loadNotice();
    const wid = state.worker.id;
    const [c, a] = await Promise.all([idFetch(`/identity/workers/${wid}/consents`), idFetch(`/identity/workers/${wid}/access-log`)]);
    id.privacy = { history: c.status === 200 ? c.data.history : [], access: a.status === 200 ? a.data.entries : [] };
    if (c.status === 200) id.consents = c.data.consents;
    if (state.screen === 'privacy') app.render();
  };
  const fmt = (iso) => app.fmtDate ? app.fmtDate((iso || '').slice(0, 10), state.lang, { day: 'numeric', month: 'short' }) : (iso || '').slice(0, 10);
  app.screens.privacy = () => {
    const l = lang(); const pv = id.privacy;
    const acc = pv ? (pv.access.length ? pv.access.slice(0, 15).map((e) => {
      const who = e.actor_name ? `${e.actor_name} (${e.org_name || ''})` : 'Hisaab';
      const key = e.action === 'export' ? 'id_act_export' : e.action === 'pin_reset' ? 'id_act_pin_reset' : 'id_act_view';
      return `<li>${esc(T(key, { who }))} <span class="muted">· ${esc(fmt(e.at))}</span></li>`;
    }).join('') : `<li class="muted">${esc(T('id_none_viewed'))}</li>`) : '';
    const hist = pv ? pv.history.slice(0, 12).map((h) => `<li>${esc(T('id_p_' + h.purpose))}: <b>${esc(T(h.granted ? 'id_on' : 'id_off'))}</b> <span class="muted">· ${esc(fmt(h.at))}</span></li>`).join('') : '';
    return `<h1>🔒 ${esc(T('id_privacy'))}</h1>
    <button class="btn btn-ghost" data-action="id-hear-notice">${esc(T('id_listen'))} — ${esc(T('id_notice_title'))}</button>
    <div style="height:12px"></div>
    <div class="card">${consentRows(id.consents, 'id-consent-toggle', l)}</div>
    ${app.legalLinks ? app.legalLinks(l, true) : ''}<!-- hardening: public policy, terms, deletion -->
    <h2>👁️ ${esc(T('id_access_title'))}</h2><div class="card"><ul class="id-list">${acc || `<li class="muted">…</li>`}</ul>
    <button class="speak" data-action="id-hear-access" aria-label="${esc(T('id_listen'))}">🔊</button></div>
    <h2>🕑 ${esc(T('id_changes'))}</h2><div class="card"><ul class="id-list">${hist || `<li class="muted">…</li>`}</ul></div>`;
  };
  Object.assign(app.actions, {
    'id-hear-notice'() { app.speak(fullNotice(lang()), lang()); },
    'id-hear-access'() {
      const a = (id.privacy && id.privacy.access) || [];
      app.speak(a.length ? a.slice(0, 5).map((e) => T(e.action === 'export' ? 'id_act_export' : 'id_act_view', { who: e.actor_name || 'Hisaab' }) + ', ' + fmt(e.at)).join('. ') : T('id_none_viewed'), lang());
    },
    async 'id-consent-toggle'(el) {
      const p = el.dataset.p; const want = !id.consents[p];
      const r = await idFetch(`/identity/workers/${state.worker.id}/consents`, 'POST', { purpose: p, granted: want, method: 'tap', language: lang() });
      if (r.status === 200) { id.consents = r.data.consents; say(`${T('id_p_' + p)}: ${T(want ? 'id_on' : 'id_off')}`); app.loaders.privacy(); app.render(); }
      else app.toast(errText(r), 'err');
    },
  });

  /* ---------------- safety screen ---------------- */
  app.screens.safety = () => {
    const del = id.safetyConfirm ? `<div class="card id-warn"><p>${esc(T('id_delete_explain'))}</p>
      <button class="speak" data-action="id-hear-delete" aria-label="${esc(T('id_listen'))}">🔊</button>
      <div style="height:10px"></div>
      <div class="btn-row"><button class="btn btn-ghost" data-action="id-delete-no">${esc(T('id_cancel'))}</button><button class="btn btn-red" data-action="id-delete-yes">${esc(T('id_delete_sure'))}</button></div></div>`
      : `<button class="btn btn-ghost id-danger" data-action="id-delete">🗑️ ${esc(T('id_delete'))}</button>`;
    return `<h1>🛡️ ${esc(T('id_safety'))}</h1>
    <div class="card"><div class="id-row"><div class="id-row-txt"><b>${esc(T('id_discreet'))}</b><div class="small">${esc(T('id_discreet_desc'))}</div></div>
      <button class="id-switch-btn" role="switch" aria-checked="${id.discreet}" data-action="id-discreet-toggle" aria-label="${esc(T('id_discreet'))}"><span>${esc(T(id.discreet ? 'id_on' : 'id_off'))}</span></button></div></div>
    <button class="btn btn-primary" data-action="id-lock">🔒 ${esc(T('id_lock_now'))}</button>
    <div style="height:14px"></div>
    <div class="card"><b>${esc(T('id_duress'))}</b><div class="small">${esc(T('id_duress_desc'))}</div><div style="height:10px"></div>
      <button class="btn btn-ghost" data-action="id-duress">${esc(T(id.hasDuress ? 'id_duress_clear' : 'id_duress_set'))}</button></div>
    ${del}`;
  };
  Object.assign(app.actions, {
    async 'id-discreet-toggle'() {
      const want = !id.discreet;
      const r = await idFetch(`/identity/workers/${state.worker.id}/settings`, 'POST', { discreet: want });
      if (r.status === 200) { id.discreet = !!r.data.discreet; resetIdle(); paintMode(); app.render(); } else app.toast(errText(r), 'err');
    },
    'id-hear-delete'() { app.speak(T('id_delete_explain'), lang()); },
    'id-delete'() { id.safetyConfirm = true; app.render(); say(T('id_delete_explain')); },
    'id-delete-no'() { id.safetyConfirm = false; app.stopSpeech(); app.render(); },
    'id-delete-yes'() {
      const wid = state.worker.id, hid = state.worker.hisaab_id;
      openPad({ title: T('id_delete_pin'), lang: lang(), onCancel: () => {},
        onSubmit: async (pin) => {
          const r = await idFetch(`/identity/workers/${wid}/delete-request`, 'POST', { pin });
          if (r.status !== 200) return { error: errText(r) };
          const msg = T('id_delete_done');
          id.profiles = id.profiles.filter((p) => p.hisaab_id !== hid); saveProfiles();
          id.safetyConfirm = false; forgetLocal(); state.setup.stage = undefined;
          app.go('setup'); app.toast(msg, 'ok', 7000); say(msg);
          return { ok: true };
        } });
    },
    'id-duress'() {
      const wid = state.worker.id;
      if (id.hasDuress) {
        openPad({ title: T('id_current_pin'), lang: lang(), onCancel: () => {}, onSubmit: async (pin) => {
          const r = await idFetch(`/identity/workers/${wid}/duress-pin`, 'POST', { pin, duress_pin: null });
          if (r.status !== 200) return { error: errText(r) };
          id.hasDuress = false; app.render(); return { ok: true };
        } });
        return;
      }
      openPad({ title: T('id_current_pin'), lang: lang(), onCancel: () => {}, onSubmit: (real) => {
        choosePin('id_duress_pick', async (dpin) => {
          const r = await idFetch(`/identity/workers/${wid}/duress-pin`, 'POST', { pin: real, duress_pin: dpin });
          if (r.status !== 200) return { error: r.status === 422 ? T('id_mismatch') : errText(r) };
          id.hasDuress = true; app.render(); app.toast(T('id_duress_done'), 'ok'); return { ok: true };
        }, () => {}, lang());
        return { ok: true };
      } });
    },
  });

  /* ---------------- More menu ---------------- */
  app.slots.moreItems.push({ id: 'privacy', icon: '🔒', labelKey: 'id_privacy', screen: 'privacy' });
  app.slots.moreItems.push({ id: 'safety', icon: '🛡️', labelKey: 'id_safety', screen: 'safety' });
  app.hooks.beforeNav.push(() => { id.safetyConfirm = false; });

  Object.assign(app.identity, { choosePin, applySession, forgetLocal, profileOf, saveProfiles, errText, PURPOSES });
}
