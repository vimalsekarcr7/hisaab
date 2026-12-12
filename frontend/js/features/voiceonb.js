// voiceonb: voice onboarding. On the setup screen the worker can say "my name is ..., I'm from ..., I work in ..."
// instead of typing. The sentence goes through the shared mic + /api/transcribe, then POST /api/onboard/parse
// (offline rules, plus the LLM when voice is healthy). The fields are read back aloud; yes/no by voice or tap;
// "no" lets the worker say it again or fix one field ("name is Rakesh"), and every line can be tapped to edit.
// After that the normal flow continues: age check, spoken consent, then the PIN pad. The PIN is NEVER spoken.
// The typed form stays as the fallback (voice unavailable, mic denied, or the worker prefers it).
// setup.js is not edited: this module wraps app.screens.setup and a few setup actions. Docs: docs/dev/VOICEONB.md
import { STRINGS } from './voiceonb-strings.js';

export function register(app) {
  const { state, esc, T, $ } = app;
  app.addStrings(STRINGS);

  const fresh = () => ({ phase: 'ask', name: '', home_state: '', state_label: '', work_city: '', city_known: false,
    edit: null, draft: '', fix: false, msg: '', pinWarn: false, rec: false, mode: 'fill' });
  const vo = state.voiceonb = fresh();
  const sl = () => state.setup.lang || state.lang;
  const say = (text) => { if (text) app.speak(text, sl(), null, { quiet: true }); };
  const cityLabel = (c) => { const k = app.CITIES.find((x) => x.name === c); return k ? (k.names[sl()] || k.names['hi-IN'] || k.name) : c; };

  // ---- can the worker use voice right now? (mic present, key set, Sarvam healthy, online)
  function voiceOK() {
    const h = state.health || {};
    return app.recorder.supported() && app.keySet() && !['degraded', 'over_budget'].includes(h.voice) && navigator.onLine !== false;
  }

  // ---- read-back text (also what is spoken)
  const stateText = () => vo.state_label || vo.home_state;
  const cityText = () => (vo.city_known ? cityLabel(vo.work_city) : vo.work_city);
  function readback() {
    const parts = [];
    if (vo.name) parts.push(T('vo_rb_name', { name: vo.name }));
    if (vo.home_state) parts.push(T('vo_rb_state', { state: stateText() }));
    if (vo.work_city) parts.push(T('vo_rb_city', { city: cityText() }));
    parts.push(T('vo_rb_ask'));
    return parts.join(' ');
  }
  const complete = () => !!(vo.name && vo.work_city && vo.city_known);

  // ---- screens
  function rows() {
    const row = (f, label, val) => {
      if (vo.edit === f) {
        if (f === 'city') return `<div class="vo-row editing"><span class="vo-lab">${esc(label)}</span>${cityChips()}</div>`;
        return `<div class="vo-row editing"><span class="vo-lab">${esc(label)}</span><div class="vo-edit"><input id="vo-input" class="input" value="${esc(vo.draft)}" autocomplete="off" aria-label="${esc(label)}"><button class="btn btn-green" data-action="vo-save">${esc(T('vo_save'))}</button></div></div>`;
      }
      return `<button class="vo-row${val ? '' : ' empty'}" data-action="vo-edit" data-f="${f}"><span class="vo-lab">${esc(label)}</span><span class="vo-val">${esc(val || T('vo_add'))}</span><span class="vo-pen" aria-hidden="true">✎</span></button>`;
    };
    const needCity = !vo.city_known && vo.edit !== 'city';
    return `${row('name', T('vo_f_name'), vo.name)}${row('state', T('vo_f_state'), stateText())}${row('city', T('vo_f_city'), cityText())}
    ${needCity ? `<p class="vo-note">${esc(T('vo_pick_city'))}</p>${cityChips()}` : ''}`;
  }
  function cityChips() {
    return `<div class="opt-grid vo-cities">${app.CITIES.map((c) => `<button class="opt" data-action="vo-city" data-city="${esc(c.name)}" aria-pressed="${vo.city_known && c.name === vo.work_city}">${esc(c.names[sl()] || c.names['hi-IN'] || c.name)}</button>`).join('')}</div>`;
  }
  function micBtn(mode, labelKey) {
    if (vo.rec) return `<button class="btn btn-red vo-mic on" data-action="vo-mic" data-mode="${mode}"><span class="vo-pulse" aria-hidden="true"></span>⏹ ${esc(T('vo_stop'))}</button>`;
    return `<button class="btn ${mode === 'fill' ? 'btn-green' : 'btn-ghost'} vo-mic" data-action="vo-mic" data-mode="${mode}">🎤 ${esc(T(labelKey))}</button>`;
  }
  const pinNote = () => `<p class="vo-pin${vo.pinWarn ? ' warn' : ''}" role="note">🔢 ${esc(T('vo_pin_note'))}</p>`;

  function voiceScreen() {
    const backBtn = `<button class="link-btn id-back" data-action="setup-stage" data-to="lang">${esc(T('id_back'))}</button>`;
    if (vo.phase === 'unavail') {
      return `${backBtn}<h1>${esc(T('vo_title'))}</h1><div class="card"><p class="id-big-p">${esc(T('vo_unavail'))}</p></div>
      <button class="btn btn-green" data-action="vo-type">${esc(T('vo_type'))} ▶</button>`;
    }
    if (vo.phase === 'busy') {
      return `<div class="center-load vo-busy"><div class="spinner"></div><p>${esc(T('vo_hearing'))}</p></div>`;
    }
    if (vo.phase === 'read') {
      return `${backBtn}<h1>${esc(T('vo_title'))}</h1>
      <div class="card vo-card"><p class="vo-read" aria-live="polite">${esc(readback())}</p>
      <button class="speak" data-action="vo-hear" aria-label="${esc(T('id_listen'))}">🔊</button></div>
      ${rows()}
      ${vo.fix ? `<p class="vo-note">${esc(T('vo_fix'))}</p>` : `<p class="vo-note">${esc(T('vo_edit_hint'))}</p>`}
      ${vo.msg ? `<p class="vo-msg" role="alert">${esc(vo.msg)}</p>` : ''}
      ${vo.pinWarn ? pinNote() : ''}
      <div class="btn-row vo-yn"><button class="btn btn-green" data-action="vo-yes"${complete() ? '' : ' disabled'}>${esc(T('id_yes'))}</button><button class="btn btn-red" data-action="vo-no">${esc(T('id_no'))}</button></div>
      ${micBtn(vo.fix ? 'fix' : 'confirm', vo.fix ? 'vo_again' : 'vo_yn_hint')}
      <button class="link-btn" data-action="vo-type">${esc(T('vo_type'))}</button>${pinNote()}`;
    }
    // ask
    return `${backBtn}<h1>${esc(T('vo_title'))}</h1>
    <div class="card"><p class="id-big-p">${esc(T('vo_say'))}</p><p class="vo-example">${esc(T('vo_example'))}</p>
    <button class="speak" data-action="vo-hear-ask" aria-label="${esc(T('id_listen'))}">🔊</button></div>
    ${vo.msg ? `<p class="vo-msg" role="alert">${esc(vo.msg)}</p>` : ''}
    ${micBtn('fill', 'vo_tap')}
    <button class="link-btn" data-action="vo-type">${esc(T('vo_type'))}</button>${pinNote()}`;
  }

  // ---- wrap the setup screen (no edit to screens/setup.js)
  const origSetup = app.screens.setup;
  app.screens.setup = () => {
    const st = state.setup.stage || (state.identity.profiles.length ? 'who' : 'lang');
    if (st === 'voice') return `<div class="id-setup vo">${voiceScreen()}</div>`;
    const html = origSetup();
    if (st !== 'lang') return html;
    // find the "Next" button by its action, whatever style the sandbox gives it (green or ghost)
    const m = html.match(/<button class="btn [^"]*" data-action="setup-next">/);
    if (!m) return html;
    const marker = m[0];
    if (!voiceOK()) return html.replace(marker, `<p class="vo-note vo-off">🎤 ${esc(T('vo_unavail'))}</p>${marker}`);
    return html.replace(marker, `<button class="btn btn-green vo-entry" data-action="vo-start">🎤 ${esc(T('vo_btn'))}</button><div style="height:10px"></div>` +
      marker.replace('btn-green', 'btn-ghost'));
  };

  // ---- recording
  async function toggleMic(mode) {
    if (vo.rec) return stopAndParse();
    if (app.recorder.isBusy() || state.busy) return;
    vo.mode = mode; vo.msg = '';
    try {
      app.stopSpeech();
      const ok = await app.recorder.start({ onAuto: () => stopAndParse() });
      if (!ok) return;
    } catch (e) { vo.msg = T('mic_denied'); app.render(); return; }
    vo.rec = true; app.render();
  }
  async function stopAndParse() {
    if (!vo.rec) return;
    vo.rec = false; const prev = vo.phase; vo.phase = 'busy'; app.render();
    const r = await app.recorder.stop();
    if (!r || r.ms < 700 || r.blob.size < 500) { vo.phase = prev; vo.msg = T('too_short'); app.render(); return; }
    let text = '';
    try {
      const out = await app.recorder.transcribe(r, sl(), null);   // no worker yet: nothing is stored server-side
      text = (out && out.transcript || '').trim();
    } catch (e) {
      if (e instanceof app.ApiError && (e.status === 503 || e.status === 429 || e.code === 'key_not_set')) { vo.phase = 'unavail'; app.render(); return; }
      vo.phase = prev; vo.msg = app.errMsg(e); app.render(); return;
    }
    if (!text) { vo.phase = prev; vo.msg = T('empty_transcript'); app.render(); return; }
    await handleText(text, prev);
  }

  // The one place a sentence (spoken -> transcript, or typed in tests) is understood.
  async function handleText(text, prevPhase) {
    const was = prevPhase || vo.phase;
    let res;
    try {
      res = await app.api.post('/onboard/parse', { text, language: sl(), expect: was === 'read' ? 'confirm' : undefined });
    } catch (e) { vo.phase = was === 'busy' ? 'ask' : was; vo.msg = app.errMsg(e); app.render(); return; }
    vo.pinWarn = !!res.pin_warning; vo.msg = '';
    if (was === 'read') {
      if (res.answer === 'yes' && !res.name && !res.home_state && !res.work_city) { vo.phase = 'read'; if (complete()) return accept(); app.render(); return; }
      merge(res);
      if (res.answer === 'no' && !res.name && !res.home_state && !res.work_city) { vo.fix = true; vo.phase = 'read'; app.render(); say(`${T('vo_fix')}`); return; }
      vo.phase = 'read'; vo.fix = false; app.render(); say(readback()); return;
    }
    merge(res);
    if (!vo.name && !vo.work_city && !vo.home_state) { vo.phase = 'ask'; vo.msg = T('vo_unclear'); app.render(); say(T('vo_unclear')); return; }
    vo.phase = 'read'; vo.fix = false; app.render(); say(readback());
  }
  function merge(res) {
    if (res.name) vo.name = res.name;
    if (res.home_state) { vo.home_state = res.home_state; vo.state_label = res.home_state_said || ''; }
    if (res.work_city) { vo.work_city = res.work_city; vo.city_known = !!res.work_city_known; }
  }

  function accept() {
    app.stopSpeech();
    state.setup.name = vo.name; state.setup.city = vo.work_city; state.setup.voiceOK = true; state.setup.homeState = vo.home_state;
    app.actions['setup-stage']({ dataset: { to: 'age' } });   // age check -> spoken consent -> PIN (details form is skipped)
  }

  // ---- PIN: the note stays visible on the pad; the PIN itself is only ever keypad input
  function notePin() {
    const p = state.identity && state.identity.pad;
    if (state.setup.voiceOK && p && !p.sub && p.value === '') { p.sub = T('vo_pin_note'); origKey({ dataset: { k: 'back' } }); }
  }
  const origKey = app.actions['id-key'];
  if (origKey) app.actions['id-key'] = async (el) => { await origKey(el); notePin(); };
  new MutationObserver(() => { if (state.setup && state.setup.voiceOK && state.identity.pad) notePin(); })
    .observe(document.body, { childList: true, subtree: true });

  // ---- actions
  const origOk = app.actions['notice-ok'];
  Object.assign(app.actions, {
    'vo-start'() {
      Object.assign(vo, fresh()); state.setup.voiceOK = false; state.setup.stage = 'voice';
      if (!voiceOK()) vo.phase = 'unavail';
      app.render(); if (vo.phase === 'ask') say(`${T('vo_say')}`);
    },
    'vo-mic'(el) { toggleMic(el.dataset.mode || 'fill'); },
    'vo-hear-ask'() { say(`${T('vo_say')} ${T('vo_example')}`); },
    'vo-hear'() { say(readback()); },
    'vo-yes'() { if (complete()) accept(); },
    'vo-no'() { vo.fix = true; vo.msg = ''; app.render(); say(T('vo_fix')); },
    'vo-type'() {   // the typed form: age -> consent -> city + name
      if (app.recorder.state() === 'recording') app.recorder.cancel();
      vo.rec = false; state.setup.voiceOK = false;
      if (vo.name) state.setup.name = vo.name;
      app.actions['setup-stage']({ dataset: { to: 'age' } });
    },
    'vo-edit'(el) {
      const f = el.dataset.f; vo.edit = f;
      vo.draft = f === 'name' ? vo.name : f === 'state' ? stateText() : '';
      app.render(); const i = $('#vo-input'); if (i) i.focus();
    },
    'vo-save'() {
      const f = vo.edit; const v = (vo.draft || '').trim(); vo.edit = null;
      if (f === 'name') vo.name = v;
      if (f === 'state') { vo.home_state = v; vo.state_label = ''; }
      app.render();
    },
    'vo-city'(el) { vo.work_city = el.dataset.city; vo.city_known = true; vo.edit = null; app.render(); },
    'notice-ok'(el) {
      if (state.setup.voiceOK && state.setup.name && state.setup.city) { app.actions['setup-start'](); notePin(); } else origOk(el);
    },
  });
  // leaving the voice path (typed "Next", new person, switch) forgets the voice choice, so the typed form shows again
  for (const name of ['setup-next', 'setup-new', 'switch']) {
    const o = app.actions[name];
    if (o) app.actions[name] = (el, ev) => { state.setup.voiceOK = false; Object.assign(vo, fresh()); return o(el, ev); };
  }

  app.hooks.afterRender.push((root) => {
    const i = $('#vo-input', root);
    if (i) i.addEventListener('input', () => { vo.draft = i.value; });
  });

  // for tests and the headless smoke check (no microphone there): feed a sentence through the same parse path
  app.voiceonb = { handleText: (t) => handleText(t), state: vo, voiceOK };
}
