// Setup screen: language, city, name, demo worker, existing workers.
export function register(app) {
  const { state, esc, T, $ } = app;
  const { LANGS, CITIES } = app;

  async function loadWorkers() {
    try { state.workers = await app.api.workers(); } catch (e) { state.workers = []; }
    if (state.screen === 'setup') app.render();
  }
  app.loaders.setup = loadWorkers;

  app.screens.setup = () => {
    const s = state.setup; const cur = s.lang || state.lang;
    const langs = LANGS.map((l) => `<button class="opt" data-action="setup-lang" data-lang="${l.code}" aria-pressed="${l.code === cur}">${esc(l.label)}</button>`).join('');
    const cities = CITIES.map((c) => `<button class="opt" data-action="setup-city" data-city="${c.name}" aria-pressed="${c.name === s.city}">${esc(c.names[state.lang])}<small>${esc(c.name !== c.names[state.lang] ? c.name : '')}</small></button>`).join('');
    const ex = (state.workers || []).length ? `<h2>${esc(T('existing_workers'))}</h2><div>${state.workers.map((w) => `<button class="chip" data-action="pick-worker" data-id="${w.id}">👤 ${esc(w.name)}</button>`).join('')}</div>` : '';
    return `<h1>${esc(T('tagline'))}</h1>
  <h2>🗣️ ${esc(T('choose_lang'))}</h2><div class="opt-grid lang-pick">${langs}</div>
  <h2>📍 ${esc(T('choose_city'))}</h2><div class="opt-grid">${cities}</div>
  <h2>👤 ${esc(T('your_name'))}</h2>
  <input id="setup-name" class="input" value="${esc(s.name)}" placeholder="${esc(T('name_ph'))}" autocomplete="off" aria-label="${esc(T('your_name'))}">
  <div style="height:14px"></div>
  <button class="btn btn-green" data-action="setup-start">▶ ${esc(T('start'))}</button>
  <div style="height:10px"></div>
  <button class="btn btn-ghost" data-action="demo-worker">🧑‍🔧 ${esc(T('demo_worker'))}</button>
  ${app.slot('setupExtras')}
  ${ex}`;
  };

  app.hooks.afterRender.push((root) => {
    const nm = $('#setup-name', root);
    if (nm) nm.addEventListener('input', () => { state.setup.name = nm.value; });
  });

  Object.assign(app.actions, {
    switch() { state.setup = { lang: state.lang, city: state.worker ? state.worker.city : 'Bengaluru', name: '' }; app.go('setup'); },
    'setup-lang'(el) {
      state.setup.lang = el.dataset.lang; state.lang = el.dataset.lang; app.store.set('hisaab_lang', state.lang); app.render();
      const l = LANGS.find((x) => x.code === state.lang); app.stopSpeech(); app.browserSpeak(l.label.split('/')[0].trim(), l.code, true);
    },
    'setup-city'(el) { state.setup.city = el.dataset.city; app.render(); },
    'setup-start'(el) {
      app.guard(el, async () => {
        const name = ($('#setup-name') ? $('#setup-name').value : state.setup.name).trim() || 'Worker';
        const w = await app.api.createWorker({ name, language: state.setup.lang || state.lang, city: state.setup.city });
        app.setWorker(w); app.go('home');
      });
    },
    'demo-worker'(el) {
      app.guard(el, async () => {
        const list = await app.api.workers(); state.workers = list;
        const w = list.find((x) => x.id === 1);
        if (!w) { app.toast(T('no_demo'), 'err'); app.render(); return; }
        app.setWorker(w); app.go('home');
      });
    },
    'pick-worker'(el) { const w = (state.workers || []).find((x) => String(x.id) === el.dataset.id); if (w) { app.setWorker(w); app.go('home'); } },
  });
}
