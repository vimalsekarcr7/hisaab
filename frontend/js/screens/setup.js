// Setup / onboarding: "who is speaking?" (profiles on this phone), new worker flow
// (language -> 18+ check -> spoken privacy notice with itemised consent -> city + name -> PIN -> Hisaab ID),
// demo worker (one tap, PIN shown), restore a deleted account. PIN pad + sessions live in features/identity.js.
export function register(app) {
  const { state, esc, T, $ } = app;
  const { LANGS, CITIES } = app;
  const idn = () => app.identity;
  const say = (text, l) => { if (text) app.speak(text, l || state.setup.lang || state.lang, null, { quiet: true }); };
  const sl = () => state.setup.lang || state.lang;

  app.loaders.setup = async () => {
    const i = idn(); if (!i) return;
    if (!state.identity.demo) { const d = await i.idFetch('/identity/demo', 'GET', undefined, null); state.identity.demo = d.status === 200 ? d.data : null; }
    if (state.screen === 'setup') app.render();
  };

  const stage = () => state.setup.stage || (state.identity.profiles.length ? 'who' : 'lang');
  const back = (to) => `<button class="link-btn id-back" data-action="setup-stage" data-to="${to}">${esc(T('id_back'))}</button>`;

  function whoScreen() {
    const ps = state.identity.profiles;
    const list = ps.map((p) => `<button class="id-profile" data-action="pick-profile" data-hid="${esc(p.hisaab_id)}"><span class="id-avatar" aria-hidden="true">${esc((p.name || '?').trim().charAt(0).toUpperCase())}</span><span class="id-pname">${esc(p.name)}<small>${esc(p.hisaab_id)}</small></span></button>`).join('');
    const d = state.identity.demo;
    const demo = d && d.available ? `<button class="btn btn-ghost sbx-presenter" data-action="demo-worker">🧑‍🔧 ${esc(app.sandbox ? app.sandbox.presenterLabel(d) : T('id_demo_btn', { name: d.name.split(' ')[0], pin: d.pin }))}</button><div style="height:10px"></div>` : '';  // sandbox: presenter label
    return `<h1>${esc(T('id_who'))}</h1>
    <div class="id-profiles">${list}</div>
    <button class="btn btn-green" data-action="setup-new">➕ ${esc(T('id_new_person'))}</button>
    ${app.sandbox ? app.sandbox.primary(true) : ''}<!-- sandbox: another private copy -->
    <div style="height:10px"></div>${demo}
    <button class="link-btn" data-action="setup-stage" data-to="restore">${esc(T('id_restore'))}</button>
    <button class="link-btn" data-action="setup-stage" data-to="wapin">${esc(T('id_wapin_btn'))}</button><!-- polish -->
    ${app.slot('setupExtras')}`;
  }
  function langScreen() {
    const cur = sl();
    const langs = LANGS.map((l) => `<button class="opt" data-action="setup-lang" data-lang="${l.code}" aria-pressed="${l.code === cur}">${esc(l.label)}</button>`).join('');
    const d = state.identity.demo;
    const demo = d && d.available && !state.identity.profiles.length ? `<div style="height:10px"></div><button class="btn btn-ghost sbx-presenter" data-action="demo-worker">🧑‍🔧 ${esc(app.sandbox ? app.sandbox.presenterLabel(d) : T('id_demo_btn', { name: d.name.split(' ')[0], pin: d.pin }))}</button>` : '';  // sandbox: smaller, labelled for the presenter
    return `${state.identity.profiles.length ? back('who') : ''}<h1>${esc(T('tagline'))}</h1>
    <h2>🗣️ ${esc(T('choose_lang'))}</h2><div class="opt-grid lang-pick">${langs}</div><div style="height:14px"></div>
    ${app.sandbox ? app.sandbox.primary() : ''}<!-- sandbox: primary action -->
    <button class="btn ${app.sandbox && app.sandbox.available() ? 'btn-ghost' : 'btn-green'}" data-action="setup-next">${esc(app.sandbox && app.sandbox.available() ? T('sbx_own') : T('id_next'))} ▶</button>${demo}
    <div style="height:10px"></div><button class="link-btn" data-action="setup-stage" data-to="wapin">${esc(T('id_wapin_btn'))}</button><!-- polish -->`;
  }
  function ageScreen() {
    return `${back('lang')}<h1 class="id-big">${esc(T('id_age_q'))}</h1>
    <button class="speak" data-action="id-say" data-key="id_age_q" aria-label="${esc(T('id_listen'))}">🔊</button><div style="height:16px"></div>
    <div class="btn-row"><button class="btn btn-green" data-action="age-yes">${esc(T('id_yes'))}</button><button class="btn btn-red" data-action="age-no">${esc(T('id_no'))}</button></div>`;
  }
  function minorScreen() {
    return `<h1>${esc(T('id_notice_title'))}</h1><div class="card id-warn"><p class="id-big-p">${esc(T('id_minor_msg'))}</p>
    <button class="speak" data-action="id-say" data-key="id_minor_msg" aria-label="${esc(T('id_listen'))}">🔊</button></div>
    <button class="btn btn-ghost" data-action="setup-stage" data-to="lang">${esc(T('id_back'))}</button>`;
  }
  function noticeScreen() {
    const l = sl(); const n = idn().noticeFor(l);
    if (!n) return `<div class="center-load"><div class="spinner"></div></div>`;
    if (!state.setup.consents) state.setup.consents = { ...state.identity.notice.defaults };
    return `${back('age')}<h1>🔒 ${esc(T('id_notice_title'))}</h1>
    <div class="card"><p class="id-big-p">${esc(n.intro)}</p>
    <button class="speak" data-action="id-hear-notice-setup" aria-label="${esc(T('id_listen'))}">${esc(T('id_listen'))}</button></div>
    <div class="card">${idn().consentRows(state.setup.consents, 'consent-toggle', l)}</div>
    <p class="id-big-p small">${esc(n.withdraw)}</p>
    ${app.legalLinks ? app.legalLinks(l) : ''}<!-- hardening: public privacy policy -->
    <button class="btn btn-green" data-action="notice-ok">${esc(T('id_understand'))} ▶</button>`;
  }
  function detailsScreen() {
    const s = state.setup;
    const cities = CITIES.map((c) => `<button class="opt" data-action="setup-city" data-city="${c.name}" aria-pressed="${c.name === s.city}">${esc(c.names[state.lang] || c.names['hi-IN'])}<small>${esc(c.name !== (c.names[state.lang] || c.names['hi-IN']) ? c.name : '')}</small></button>`).join('');
    return `${back('notice')}<h2>📍 ${esc(T('choose_city'))}</h2><div class="opt-grid">${cities}</div>
    <h2>👤 ${esc(T('your_name'))}</h2>
    <input id="setup-name" class="input" value="${esc(s.name)}" placeholder="${esc(T('name_ph'))}" autocomplete="off" aria-label="${esc(T('your_name'))}">
    ${app.slot('setupExtras')}
    <div style="height:14px"></div><button class="btn btn-green" data-action="setup-start">▶ ${esc(T('start'))}</button>`;
  }
  function doneScreen() {
    const w = state.setup.created || state.worker || {};
    return `<h1>✅ ${esc(T('id_your_id'))}</h1><div class="card id-idcard"><div class="id-hid">${esc(w.hisaab_id || '')}</div>
    <p>${esc(T('id_id_hint'))}</p><button class="speak" data-action="id-say" data-key="id_id_hint" aria-label="${esc(T('id_listen'))}">🔊</button></div>
    <button class="btn btn-green" data-action="setup-finish">${esc(T('id_continue'))} ▶</button>`;
  }
  function restoreScreen() {
    return `${back('who')}<h1>${esc(T('id_restore'))}</h1><p class="muted">${esc(T('id_delete_explain'))}</p>
    <input id="restore-id" class="input" value="${esc(state.setup.restoreId || '')}" placeholder="HS-1234" autocomplete="off" inputmode="text" aria-label="${esc(T('id_restore_id'))}">
    <div style="height:14px"></div><button class="btn btn-green" data-action="restore-next">${esc(T('id_next'))} ▶</button>`;
  }

  // polish: worker whose PIN was set through the WhatsApp link: Hisaab ID, then the normal PIN login
  function wapinScreen() {
    return `${back(state.identity.profiles.length ? 'who' : 'lang')}<h1>${esc(T('id_wapin_btn'))}</h1><p class="muted">${esc(T('id_wapin_hint'))}</p>
    <input id="wapin-id" class="input" value="${esc(state.setup.wapinId || '')}" placeholder="HS-1234" autocomplete="off" inputmode="text" aria-label="${esc(T('id_restore_id'))}">
    <div style="height:14px"></div><button class="btn btn-green" data-action="wapin-next">${esc(T('id_next'))} ▶</button>`;
  }

  app.screens.setup = () => {
    const st = stage();
    const body = { who: whoScreen, lang: langScreen, age: ageScreen, minor: minorScreen, notice: noticeScreen, details: detailsScreen, done: doneScreen, restore: restoreScreen, wapin: wapinScreen }[st]();
    const art = st === 'who' || st === 'lang' ? '<div class="setup-art"><img src="/img/setup-pair.svg" alt="" width="360" height="210" decoding="async"></div>' : '';
    return `${art}<div class="id-setup">${body}</div>`;
  };

  app.hooks.afterRender.push((root) => {
    const nm = $('#setup-name', root);
    if (nm) nm.addEventListener('input', () => { state.setup.name = nm.value; });
    const ri = $('#restore-id', root);
    if (ri) ri.addEventListener('input', () => { state.setup.restoreId = ri.value; });
    const wi = $('#wapin-id', root); // polish
    if (wi) wi.addEventListener('input', () => { state.setup.wapinId = wi.value; });
  });

  function enter(st) {
    state.setup.stage = st; app.stopSpeech(); app.render();
    if (st === 'age') say(T('id_age_q'));
    if (st === 'minor') say(T('id_minor_msg'));
    if (st === 'notice') idn().loadNotice().then(() => {
      if (!state.setup.consents) state.setup.consents = { ...(state.identity.notice ? state.identity.notice.defaults : {}) };
      if (state.setup.stage === 'notice') { app.render(); const n = idn().noticeFor(sl()); if (n) say(n.intro); }
    });
  }

  Object.assign(app.actions, {
    switch() { state.setup = { lang: state.lang, city: state.worker ? state.worker.city : 'Bengaluru', name: '', stage: state.identity.profiles.length ? 'who' : 'lang' }; app.go('setup'); },
    'setup-stage'(el) { enter(el.dataset.to); },
    'setup-new'() { state.setup.lang = state.setup.lang || state.lang; state.setup.name = ''; state.setup.consents = null; enter('lang'); },
    'setup-lang'(el) {
      state.setup.lang = el.dataset.lang; state.lang = el.dataset.lang; app.store.set('hisaab_lang', state.lang); app.render();
      const l = LANGS.find((x) => x.code === state.lang); app.stopSpeech(); app.browserSpeak(l.label.split('/')[0].trim(), l.code, true);
    },
    'setup-city'(el) { state.setup.city = el.dataset.city; app.render(); },
    'setup-next'() { enter('age'); },
    'age-yes'() { state.setup.over18 = true; state.setup.consents = null; enter('notice'); },
    'age-no'() { state.setup.over18 = false; enter('minor'); },
    'id-say'(el) { app.speak(T(el.dataset.key), sl(), el); },
    'id-hear-notice-setup'(el) { app.speak(idn().fullNotice(sl()), sl(), el); },
    'consent-toggle'(el) {
      const p = el.dataset.p; const c = state.setup.consents || (state.setup.consents = {});
      c[p] = !c[p]; app.render();
      const n = idn().noticeFor(sl()); say(`${T('id_p_' + p)}. ${n.items[p]} ${T(c[p] ? 'id_on' : 'id_off')}`);
    },
    'notice-ok'() { enter('details'); },
    'setup-start'() {
      const name = ($('#setup-name') ? $('#setup-name').value : state.setup.name).trim() || 'Worker';
      state.setup.name = name;
      const l = sl();
      idn().choosePin('id_choose_pin', async (pin) => {
        const body = { name, language: l, city: state.setup.city, pin, over18: true, consents: state.setup.consents || {},
          notice_version: state.identity.notice && state.identity.notice.version, method: 'tap' };
        const r = await idn().idFetch('/identity/register', 'POST', body, null);
        if (r.status === 403) { enter('minor'); return { ok: true }; }
        if (r.status !== 200) return { error: idn().errText(r) };
        idn().applySession(r.data); state.setup.created = r.data.worker; state.setup.stage = 'done'; app.render();
        say(`${T('id_your_id')}: ${r.data.worker.hisaab_id.split('').join(' ')}. ${T('id_id_hint')}`, l);
        return { ok: true };
      }, () => {}, l);
    },
    'setup-finish'() { state.setup.stage = undefined; state.setup.created = null; app.go('home'); },
    'pick-profile'(el) {
      const p = idn().profileOf(el.dataset.hid); if (!p) return;
      idn().openPad({ title: T('id_pin_for', { name: p.name }), lang: p.language || state.lang,
        extra: `<p class="id-pad-sub">${esc(T('id_forgot'))}</p>`,
        onCancel: () => {},
        onSubmit: async (pin) => {
          const r = await idn().loginWith(p.hisaab_id, pin);
          if (r.gone) { app.render(); return { ok: true }; }
          if (r.ok) { state.setup.stage = undefined; app.go('home'); }
          return r;
        } });
    },
    'demo-worker'(el) {
      app.guard(el, async () => {
        const d = state.identity.demo; if (!d || !d.available) { app.toast(T('no_demo'), 'err'); return; }
        const r = await idn().loginWith(d.hisaab_id, d.pin);
        if (!r.ok) { app.toast(r.error, 'err'); return; }
        state.setup.stage = undefined; app.go('home');
      });
    },
    'wapin-next'() { // polish
      let hid = ($('#wapin-id') ? $('#wapin-id').value : state.setup.wapinId || '').trim().toUpperCase();
      if (/^\d+$/.test(hid)) hid = 'HS-' + hid;
      if (!hid) return;
      state.setup.wapinId = hid;
      idn().openPad({ title: T('id_pin_for', { name: hid }), lang: sl(), onCancel: () => {}, onSubmit: async (pin) => {
        const r = await idn().loginWith(hid, pin);
        if (r.gone) return { error: T('error') };
        if (r.ok) { state.setup.stage = undefined; state.setup.wapinId = ''; app.go('home'); }
        return r;
      } });
    },
    'restore-next'() {
      const hid = ($('#restore-id') ? $('#restore-id').value : state.setup.restoreId || '').trim();
      if (!hid) return;
      idn().openPad({ title: T('id_current_pin'), lang: sl(), onCancel: () => {}, onSubmit: async (pin) => {
        const r = await idn().idFetch('/identity/cancel-deletion', 'POST', { hisaab_id: hid, pin }, null);
        if (r.status !== 200) return { error: r.status === 404 ? T('error') : idn().errText(r) };
        idn().applySession(r.data); state.setup.stage = undefined; app.go('home'); app.toast(T('id_restored'), 'ok'); say(T('id_restored'));
        return { ok: true };
      } });
    },
  });
}
