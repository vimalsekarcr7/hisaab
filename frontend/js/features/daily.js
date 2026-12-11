// daily: Feature module. (1) Site check-in: "I'm at the site" one tap, hash-chained presence note, 30-day strip on the
// ledger card, privacy intro on first use, off switch, hidden in discreet mode. (2) Ration card away from home (One Nation
// One Ration Card) helper with a tick-list. (3) Report a wrong translation (language settings link + long-press on a
// read-back bubble). Backend: routes/daily.py. Location is sent only when the worker's location consent is ON.
import { STRINGS } from './daily-strings.js';

export function register(app) {
  const { state, esc, T, store } = app;
  app.addStrings(STRINGS);

  if (!document.querySelector('link[data-daily-css]')) {
    const l = document.createElement('link');
    l.rel = 'stylesheet'; l.href = 'css/features/daily.css'; l.setAttribute('data-daily-css', '1');
    document.head.appendChild(l);
  }

  const S = state.daily = { st: null, loading: false, loadedAt: 0, tried: 0, busy: false, on: null, items: {}, lr: { lang: null, screen: '', text: '', fix: '', source: 'settings', rec: false } };
  ['checkin', 'ration', 'langreport'].forEach((s) => app.navScreens.add(s));
  const wid = () => state.worker && state.worker.id;
  const discreet = () => !!(app.identity && app.identity.isDiscreet && app.identity.isDiscreet()) || !!(S.st && S.st.discreet);
  const wlang = () => (state.worker && state.worker.language) || state.lang;
  const lbl = (k, vars) => esc(T(k, vars));

  /* ---------- check-in data ---------- */
  async function load(force) {
    if (!wid() || S.loading) return;
    if (!force && S.st && Date.now() - S.loadedAt < 60000) return;
    S.loading = true;
    try { S.st = await app.api.get(`/workers/${wid()}/checkin`); S.loadedAt = Date.now(); } catch (e) { /* signed out or offline: the button just stays hidden */ }
    S.loading = false;
    if (['home', 'checkin', 'ledger'].includes(state.screen)) app.render();
  }
  app.loaders.checkin = () => load(true);
  app.hooks.onBoot.push(() => { load(false); });
  app.hooks.onScreen.push((n) => { if (n === 'home' || n === 'ledger') load(false); });

  function position() {
    return new Promise((resolve) => {
      if (!navigator.geolocation) return resolve({});
      const t0 = setTimeout(() => resolve({}), 6000);
      try {
        navigator.geolocation.getCurrentPosition(
          (p) => { clearTimeout(t0); resolve({ lat: p.coords.latitude, lng: p.coords.longitude, accuracy: p.coords.accuracy }); },
          () => { clearTimeout(t0); resolve({}); }, { timeout: 5500, maximumAge: 60000, enableHighAccuracy: true });
      } catch (e) { clearTimeout(t0); resolve({}); }
    });
  }

  async function doCheckin(el) {
    if (!S.st) await load(true);
    if (!S.st || !S.st.button_visible) return;
    if (!S.st.intro_seen) { app.go('checkin'); return; }
    S.busy = true; if (state.screen === 'checkin') app.render();
    await app.guard(el, async () => {
      const pos = S.st.location_consent ? await position() : {};   // never ask the browser without consent
      const r = await app.api.post(`/workers/${wid()}/checkin`, Object.assign({ engagement_id: S.st.engagement && S.st.engagement.id }, pos));
      app.toast(r.speak, r.ok ? 'ok' : '', 5000);
      if (r.speak) app.speak(r.speak, wlang(), null, { quiet: false });
      await load(true);
    });
    S.busy = false; app.render();
  }

  /* ---------- pieces ---------- */
  const locBadge = (loc) => `<span class="dy-pill dy-${esc(loc)}">${lbl(loc === 'at_site' ? 'dy_ci_at_site' : loc === 'away' ? 'dy_ci_away' : loc === 'off' ? 'dy_ci_time_only' : 'dy_ci_unknown')}</span>`;
  function stripHtml(cells) {
    const n = cells.filter(Boolean).length;
    return `<div class="dy-strip" role="img" aria-label="${esc(T('dy_strip_h'))}: ${esc(T('dy_strip_n', { n }))}">${cells.map((c) => `<i class="${c ? 'on' : ''}"></i>`).join('')}</div>`;
  }

  // home quick action (existing homeTop slot)
  app.slots.homeTop.push(() => {
    if (!state.worker) return '';
    if (!S.st && !S.loading && Date.now() - S.tried > 60000) { S.tried = Date.now(); setTimeout(() => load(true), 0); }
    const st = S.st;
    if (!st || !st.button_visible || discreet()) return '';
    if (st.today && st.today.done) {
      return `<button class="dy-done" data-action="nav" data-to="checkin"><span aria-hidden="true">✓</span><span>${lbl('dy_ci_done', { time: st.today.time })}</span></button>`;
    }
    return `<button class="dy-quick" data-action="dy-checkin"><span aria-hidden="true">📍</span><span>${lbl('dy_checkin_btn')}</span></button>`;
  });

  // a check-in note in the ledger list: time and where (the row label is the string et_note)
  app.slots.ledgerEntryExtras.push((e) => {
    if (!e || e.entry_type !== 'note' || !e.meta || e.meta.kind !== 'checkin') return '';
    let t = '';
    try { t = new Date(e.meta.at).toLocaleTimeString('en-GB', { timeZone: 'Asia/Kolkata', hour: '2-digit', minute: '2-digit' }); } catch (x) { /* keep empty */ }
    return `<div class="dy-row">${t ? `<b>${esc(t)}</b> ` : ''}${locBadge(e.meta.location || 'unknown')}</div>`;
  });

  // 30-day strip on the ledger engagement card
  app.slots.ledgerEngExtras = app.slots.ledgerEngExtras || [];
  app.slots.ledgerEngExtras.push((it) => {
    const st = S.st;
    if (!st || !st.enabled || discreet() || !it || it.id == null) return '';
    const cells = st.strip && st.strip.engagements && st.strip.engagements[String(it.id)];
    const cur = st.engagement && st.engagement.id === it.id;
    if (!cells && !cur) return '';
    const c = cells || new Array(30).fill(false);
    return `<div class="dy-eng"><b class="small">${lbl('dy_strip_h')}</b>${stripHtml(c)}<span class="small muted">${lbl('dy_strip_n', { n: c.filter(Boolean).length })}</span></div>`;
  });

  /* ---------- check-in screen ---------- */
  app.slots.moreItems.push({ id: 'checkin', icon: '📍', labelKey: 'dy_checkin_title', screen: 'checkin' });
  app.screens.checkin = () => {
    const st = S.st;
    if (!st) return `<h1>📍 ${lbl('dy_checkin_title')}</h1><div class="center-load"><div class="spinner"></div></div>`;
    const eng = st.engagement;
    let body;
    if (!st.intro_seen) {
      body = `<div class="card dy-intro"><h2>${lbl('dy_ci_intro_h')}</h2><p>${lbl('dy_ci_intro')}</p>
        <button class="btn btn-primary" data-action="dy-intro-ok">${lbl('dy_ci_ok')}</button></div>`;
    } else if (!st.enabled) {
      body = `<div class="card"><p><b>${lbl('dy_ci_is_off')}</b></p><button class="btn btn-ghost" data-action="dy-toggle" data-on="1">${lbl('dy_ci_turn_on')}</button></div>`;
    } else {
      const done = st.today && st.today.done;
      body = `<div class="card dy-main">
        ${eng ? `<p class="muted small dy-eng-name">${esc(eng.label)}</p>` : ''}
        ${done ? `<p class="dy-big">✓ ${lbl('dy_ci_done', { time: st.today.time })}</p><p>${locBadge(st.today.location)}</p>`
          : `<button class="btn btn-green dy-btn" data-action="dy-checkin" ${S.busy ? 'disabled' : ''}>📍 ${lbl(S.busy ? 'dy_ci_working' : 'dy_checkin_btn')}</button>`}
        <p class="small muted">${lbl(st.location_consent ? 'dy_ci_loc_on' : 'dy_ci_loc_off')}</p></div>
        <div class="card"><h2>${lbl('dy_strip_h')}</h2>${stripHtml((st.strip.engagements[String(eng && eng.id)] || new Array(30).fill(false)))}
        <p class="small muted">${lbl('dy_strip_n', { n: st.strip.total_days })}</p></div>
        <details class="card dy-priv"><summary>${lbl('dy_ci_intro_h')}</summary><p>${lbl('dy_ci_intro')}</p></details>
        <button class="btn btn-ghost" data-action="dy-toggle" data-on="0">${lbl('dy_ci_turn_off')}</button>`;
    }
    return `<h1>📍 ${lbl('dy_checkin_title')}</h1><p class="muted">${lbl('dy_ci_sub')}</p>${body}`;
  };

  /* ---------- ration card (ONORC) ---------- */
  app.slots.moreItems.push({ id: 'ration', icon: '🍚', labelKey: 'dy_more_ration', screen: 'ration' });
  const mineKey = () => 'dy_ration_' + wid();
  function localItems() { try { return JSON.parse(store.get(mineKey()) || '{}') || {}; } catch (e) { return {}; } }
  app.loaders.ration = async () => {
    S.items = localItems();
    try {
      const [info, cl] = await Promise.all([app.api.get(`/ration/onorc?lang=${encodeURIComponent(state.lang)}`), app.api.get(`/workers/${wid()}/ration-checklist`)]);
      S.on = info; S.items = Object.assign({}, S.items, Object.fromEntries(Object.entries(cl.items || {}).filter(([, v]) => v)));
    } catch (e) { /* offline: the page still shows the general text and the local ticks */ }
    if (state.screen === 'ration') app.render();
  };
  const verify = () => `<span class="dy-verify">${lbl('dy_verify')}</span>`;
  const hear = (text) => `<button class="speak" data-action="dy-say" data-text="${esc(text)}" aria-label="${lbl('dy_hear')}">🔊</button>`;
  const section = (h, p, v) => `<section class="card dy-sec"><div class="dy-sec-h"><h2>${lbl(h)}</h2>${hear(T(p))}</div><p>${lbl(p)} ${v ? verify() : ''}</p></section>`;
  app.screens.ration = () => {
    const on = S.on;
    const items = ['card', 'aadhaar', 'finger', 'shop'];
    const links = (on ? on.sources : []).filter((s) => s.verified).map((s) => `<li><a class="dy-link" href="${esc(s.url)}" target="_blank" rel="noopener noreferrer">${lbl(s.id === 'impds' ? 'dy_on_impds' : 'dy_on_dfpd')}</a></li>`).join('');
    return `<h1>🍚 ${lbl('dy_on_title')}</h1>
      <div class="dy-hear-row">${hear(on ? on.speak : T('dy_on_what'))}<span class="muted small">${lbl('dy_hear')}</span></div>
      ${section('dy_on_what_h', 'dy_on_what', false)}${section('dy_on_elig_h', 'dy_on_elig', true)}${section('dy_on_carry_h', 'dy_on_carry', true)}${section('dy_on_find_h', 'dy_on_find', true)}
      <section class="card dy-sec"><h2>${lbl('dy_on_list_h')}</h2><ul class="dy-list">${items.map((i) => `<li><button class="dy-tick${S.items[i] ? ' on' : ''}" role="checkbox" aria-checked="${!!S.items[i]}" data-action="dy-tick" data-item="${i}"><b aria-hidden="true">${S.items[i] ? '✓' : ''}</b><span>${lbl('dy_i_' + i)}</span></button></li>`).join('')}</ul></section>
      <section class="card dy-sec"><h2>${lbl('dy_on_official_h')}</h2>
        ${links ? `<ul class="dy-links">${links}</ul>` : ''}
        <p>${lbl('dy_on_helpline')} ${verify()}</p>
        <p class="small muted">${lbl('dy_on_checked', { date: esc(on ? on.checked_on : '2026-12-11') })}</p></section>`;
  };

  /* ---------- report a wrong translation ---------- */
  app.slots.moreItems.push({ id: 'langreport', icon: '⚑', labelKey: 'dy_more_lr', screen: 'langreport' });
  app.slots.setupExtras.push(() => `<button class="dy-lr-link" data-action="dy-lr-open">${lbl('dy_lr_link')}</button>`);
  app.screens.langreport = () => {
    const lr = S.lr; const cur = lr.lang || state.lang;
    return `<h1>⚑ ${lbl('dy_lr_title')}</h1><p class="muted">${lbl('dy_lr_sub')}</p>
      <div class="card dy-form">
        <label class="dy-f">${lbl('dy_lr_lang')}<select id="dy-lr-lang">${app.LANGS.map((l) => `<option value="${esc(l.code)}"${l.code === cur ? ' selected' : ''}>${esc(l.label)}</option>`).join('')}</select></label>
        <label class="dy-f">${lbl('dy_lr_where')}<input id="dy-lr-screen" type="text" maxlength="60" value="${esc(lr.screen)}"></label>
        <label class="dy-f">${lbl('dy_lr_text')}<textarea id="dy-lr-text" rows="3" maxlength="500">${esc(lr.text)}</textarea></label>
        <label class="dy-f">${lbl('dy_lr_fix')}<textarea id="dy-lr-fix" rows="2" maxlength="500">${esc(lr.fix)}</textarea></label>
        ${app.recorder && app.recorder.supported && app.recorder.supported() ? `<button class="btn btn-ghost" data-action="dy-lr-voice">${lr.rec ? '⏹ ' + lbl('dy_lr_stop') : '🎤 ' + lbl('dy_lr_voice')}</button>` : ''}
        <button class="btn btn-primary" data-action="dy-lr-send">${lbl('dy_lr_send')}</button>
        <p class="small muted">${lbl('dy_lr_note')}</p></div>`;
  };
  const readForm = () => {
    const g = (id) => { const e = document.getElementById(id); return e ? e.value : ''; };
    Object.assign(S.lr, { lang: g('dy-lr-lang') || S.lr.lang, screen: g('dy-lr-screen'), text: g('dy-lr-text'), fix: g('dy-lr-fix') });
  };
  function openReport(pre) {
    S.lr = Object.assign({ lang: state.lang, screen: state.screen, text: '', fix: '', source: 'settings', rec: false }, pre || {});
    app.go('langreport');
  }

  // long-press (or context menu) on a read-back / voice-agent bubble opens the report with its text
  const BUBBLE = '.said-row .txt, #va-log .va-b:not(.ghost)';
  let holdT = null;
  const clear = () => { clearTimeout(holdT); holdT = null; };
  document.addEventListener('pointerdown', (ev) => {
    const b = ev.target.closest && ev.target.closest(BUBBLE); if (!b) return;
    clear(); holdT = setTimeout(() => { holdT = null; openReport({ text: b.textContent.trim().slice(0, 500), source: 'readback', screen: state.screen }); }, 650);
  });
  ['pointerup', 'pointercancel', 'pointermove', 'scroll'].forEach((t) => document.addEventListener(t, clear, { passive: true, capture: true }));
  document.addEventListener('contextmenu', (ev) => {
    const b = ev.target.closest && ev.target.closest(BUBBLE); if (!b) return;
    ev.preventDefault(); openReport({ text: b.textContent.trim().slice(0, 500), source: 'readback', screen: state.screen });
  });

  /* ---------- actions ---------- */
  Object.assign(app.actions, {
    'dy-checkin'(el) { doCheckin(el); },
    async 'dy-intro-ok'(el) { await app.guard(el, async () => { await app.api.request(`/workers/${wid()}/checkin/settings`, { method: 'PUT', body: JSON.stringify({ intro_seen: true }), headers: { 'Content-Type': 'application/json' } }); await load(true); }); },
    async 'dy-toggle'(el) { const on = el.dataset.on === '1'; await app.guard(el, async () => { await app.api.request(`/workers/${wid()}/checkin/settings`, { method: 'PUT', body: JSON.stringify({ enabled: on }), headers: { 'Content-Type': 'application/json' } }); await load(true); }); },
    'dy-say'(el) { app.speak(el.dataset.text, state.lang, el); },
    async 'dy-tick'(el) {
      const item = el.dataset.item; const done = !S.items[item];
      S.items[item] = done; store.set(mineKey(), JSON.stringify(S.items)); app.render();
      try { await app.api.request(`/workers/${wid()}/ration-checklist`, { method: 'PUT', body: JSON.stringify({ item, done }), headers: { 'Content-Type': 'application/json' } }); } catch (e) { /* kept locally */ }
    },
    'dy-lr-open'() { openReport({ source: 'settings' }); },
    async 'dy-lr-voice'() {
      readForm();
      if (!S.lr.rec) { if (await app.recorder.start({})) { S.lr.rec = true; app.render(); } return; }
      S.lr.rec = false;
      const r = await app.recorder.stop();
      try {
        if (r && r.ms >= 500) { const out = await app.recorder.transcribe(r, S.lr.lang || state.lang, wid()); if (out && out.transcript) S.lr.fix = (S.lr.fix ? S.lr.fix + ' ' : '') + out.transcript.trim(); }
      } catch (e) { app.toast(app.errMsg(e), 'err'); }
      app.render();
    },
    async 'dy-lr-send'(el) {
      readForm();
      const lr = S.lr;
      if (!(lr.text.trim() || lr.fix.trim() || lr.screen.trim())) return app.toast(T('dy_lr_empty'), 'err');
      await app.guard(el, async () => {
        await app.api.post('/translation-reports', { worker_id: wid(), lang: lr.lang || state.lang, screen: lr.screen, shown_text: lr.text, correction: lr.fix, source: lr.source });
        app.toast(T('dy_lr_sent'), 'ok'); S.lr = { lang: null, screen: '', text: '', fix: '', source: 'settings', rec: false }; app.go('more');
      });
    },
  });
}
