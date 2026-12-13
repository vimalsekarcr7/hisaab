// Hisaab app core: ONE shared `app` object that screens and feature modules plug into.
// Contract: docs/dev/FEATURE_CONTRACT.md. Keep this file generic; feature code lives in
// screens/*.js and features/*.js.
import { LANGS, CITIES, OFFICIAL, t, inr, num, fmtDate, addStrings } from './i18n.js';
import { api, ApiError } from './api.js';
import { Recorder } from './recorder.js';
import { hooks } from './hooks.js';

export const $ = (s, r = document) => r.querySelector(s);
export const esc = (s) => String(s ?? '').replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
export const store = {
  get(k) { try { return localStorage.getItem(k); } catch (e) { return null; } },
  set(k, v) { try { localStorage.setItem(k, v); } catch (e) { /* private mode */ } },
  del(k) { try { localStorage.removeItem(k); } catch (e) { /* ignore */ } },
};
const HTML_LANG = { 'hi-IN': 'hi', 'bn-IN': 'bn', 'od-IN': 'or', 'ta-IN': 'ta', 'te-IN': 'te', 'kn-IN': 'kn', 'ml-IN': 'ml', 'en-IN': 'en',
  'mr-IN': 'mr', 'gu-IN': 'gu', 'pa-IN': 'pa', 'as-IN': 'as' };   // lang: +4

const state = {
  lang: LANGS.some((l) => l.code === store.get('hisaab_lang')) ? store.get('hisaab_lang') : 'hi-IN',
  screen: 'boot', worker: null, cfg: null, health: null, samples: [],
  summary: null, entries: null, loadingData: false, dataError: null,
  draft: null, draftMeta: null, editing: false,
  setup: { lang: null, city: 'Bengaluru', name: '' }, workers: null,
  official: null, complaint: {}, busy: false,
};

export const app = {
  state,
  hooks,
  api: { ...api },
  ApiError,
  LANGS, CITIES, OFFICIAL,
  $, esc, store, inr, num, fmtDate,
  lang: () => state.lang,
  T: (k, v) => t(k, state.lang, v),
  addStrings,
  // name -> () => HTML string for the screen (state.screen picks which one renders)
  screens: {},
  // data-action name -> (el, ev) => void; one delegated click listener drives all of them
  actions: {},
  // bottom navigation tabs; features may push more: { id, icon, labelKey }
  nav: [
    { id: 'home', icon: '🏠', labelKey: 'home' },
    { id: 'ledger', icon: '📒', labelKey: 'ledger' },
    { id: 'complaint', icon: '📣', labelKey: 'complaint' },
    { id: 'more', icon: '☰', labelKey: 'more' },
  ],
  // extra screens that should also show the bottom nav (more-item screens are added automatically)
  navScreens: new Set(),
  // name -> () => void, run by go() after the screen renders (load data etc.)
  loaders: {},
  // screens whose render depends on summary/entries (re-rendered after loadData)
  dataScreens: new Set(['home', 'ledger', 'complaint']),
  // render-function arrays; each fn returns an HTML string (or '')
  slots: {
    homeTop: [], homeBottom: [], confirmExtras: [], ledgerTop: [],
    ledgerEntryExtras: [],            // fn(entry)
    complaintExtras: [], setupExtras: [],
    moreItems: [],                    // { id, icon, labelKey, screen }
  },
};

app.slot = (name, ...args) => (app.slots[name] || []).map((fn) => { try { return fn(...args) || ''; } catch (e) { console.error('slot', name, e); return ''; } }).join('');
app.runHooks = async (name, ...args) => { for (const fn of hooks[name]) { try { await fn(...args); } catch (e) { console.error('hook', name, e); } } };

/* ---------- toast + errors ---------- */
let toastTimer;
app.toast = (msg, kind = '', ms = 4200) => {
  const el = $('#toast');
  el.className = 'toast ' + kind; el.textContent = msg; el.hidden = false;
  clearTimeout(toastTimer); toastTimer = setTimeout(() => { el.hidden = true; }, ms);
};
app.errMsg = (e) => {
  if (e instanceof ApiError) return e.code === 'network' ? app.T('api_down') : (e.message && e.status < 500 ? e.message : app.T('error'));
  return app.T('error');
};
app.guard = async (btn, fn) => {
  if (btn.disabled) return; btn.disabled = true;
  try { await fn(); } catch (e) { app.toast(app.errMsg(e), 'err'); } finally { btn.disabled = false; }
};
app.keySet = () => !(state.health && state.health.sarvam_key_set === false);

/* ---------- speech (server TTS with browser fallback) ---------- */
let curAudio = null, curBtn = null;
app.stopSpeech = () => {
  if (curAudio) { try { curAudio.pause(); } catch (e) { /* ignore */ } curAudio = null; }
  try { window.speechSynthesis && window.speechSynthesis.cancel(); } catch (e) { /* ignore */ }
  if (curBtn) { curBtn.classList.remove('on'); curBtn = null; }
};
app.browserSpeak = (text, lang, silentIfNoVoice) => new Promise((resolve) => {
  const ss = window.speechSynthesis;
  if (!ss || !window.SpeechSynthesisUtterance) { if (!silentIfNoVoice) app.toast(app.T('tts_unavailable')); return resolve(false); }
  const u = new SpeechSynthesisUtterance(text);
  u.lang = lang;
  const voices = ss.getVoices ? ss.getVoices() : [];
  const pre = lang.slice(0, 2).toLowerCase();
  const v = voices.find((x) => x.lang && x.lang.toLowerCase() === lang.toLowerCase()) || voices.find((x) => x.lang && x.lang.toLowerCase().startsWith(pre));
  if (v) u.voice = v;
  else if (voices.length && !silentIfNoVoice) app.toast(app.T('tts_unavailable'));
  u.onend = () => resolve(true); u.onerror = () => resolve(false);
  try { ss.cancel(); ss.speak(u); } catch (e) { resolve(false); }
});
// speak(text, lang, btn?, {quiet?}) -> resolves when playback was started/finished
app.speak = async (text, lang, btn, opts = {}) => {
  app.stopSpeech();
  if (!text) return;
  lang = lang || state.lang;
  if (btn) { btn.classList.add('on'); curBtn = btn; }
  const done = () => { if (btn) btn.classList.remove('on'); if (curBtn === btn) curBtn = null; };
  try {
    const r = await api.tts(text, lang);
    if (r && r.audio_base64) {
      const a = new Audio(`data:${r.mime || 'audio/wav'};base64,${r.audio_base64}`);
      curAudio = a;
      a.onended = done; a.onerror = done;
      try { await a.play(); } catch (e) { done(); if (!opts.quiet) app.toast(app.T('replay') + ' ▶'); }
      return;
    }
    await app.browserSpeak(text, lang, opts.quiet);
  } catch (e) {
    await app.browserSpeak(text, lang, opts.quiet);
  }
  done();
};

/* ---------- shared recorder (single mic: a second start() is ignored while busy) ---------- */
const rec = new Recorder({});
app.recorder = {
  supported: () => Recorder.supported(),
  state: () => rec.state,                    // idle | starting | recording | stopping
  isBusy: () => rec.state !== 'idle',
  startedAt: () => rec.t0,
  // start({onTick(ms), onAuto(), onLevel(0..1)}) -> throws if the mic is denied
  async start(cbs = {}) {
    if (rec.state !== 'idle') return false;
    rec.onTick = cbs.onTick; rec.onAuto = cbs.onAuto; rec.onLevel = cbs.onLevel;
    await rec.start();
    return rec.state === 'recording';
  },
  stop: () => rec.stop(),                    // -> {blob, mime, ext, ms} | null
  cancel: () => rec.cancel(),
  // upload a stopped recording; runs hooks.afterTranscribe; returns the /api/transcribe response
  async transcribe(r, language, workerId, opts) {  // langdetect: opts.autoDetect
    const res = await api.transcribe(r.blob, language || state.lang, 'recording.' + r.ext,
      workerId !== undefined ? workerId : (state.worker && state.worker.id), !!(opts && opts.autoDetect));
    for (const fn of hooks.afterTranscribe) { try { fn(res); } catch (e) { console.error('afterTranscribe', e); } }
    return res;
  },
};

/* ---------- data / navigation ---------- */
let lastScreen = null;
app.go = (screen) => {
  app.stopSpeech();
  for (const fn of hooks.beforeNav) { try { fn(); } catch (e) { console.error(e); } }
  state.screen = screen; app.render();
  const s = $('#screen'); if (s) s.scrollTop = 0;
  const loader = app.loaders[screen]; if (loader) loader();
  for (const fn of hooks.onScreen) { try { fn(screen); } catch (e) { console.error('onScreen', e); } }
};
app.loadData = async (force) => {
  if (!state.worker) return;
  const id = state.worker.id;
  state.loadingData = true; state.dataError = null;
  if (force || !state.summary) app.render();
  try {
    const [summary, entries] = await Promise.all([api.summary(id), api.entries(id)]);
    if (!state.worker || state.worker.id !== id) return;
    state.summary = summary; state.entries = entries;
  } catch (e) {
    state.dataError = app.errMsg(e);
    if (!state.summary) app.toast(state.dataError, 'err');
  }
  state.loadingData = false;
  if (app.dataScreens.has(state.screen)) app.render();
  for (const fn of hooks.afterData) { try { fn(state.screen); } catch (e) { console.error(e); } }
};
app.setWorker = (w) => {
  state.worker = w; state.summary = null; state.entries = null; state.complaint = {};
  state.official = null;
  store.set('hisaab_worker_id', String(w.id)); store.set('hisaab_worker', JSON.stringify(w));
  if (w.language && LANGS.some((l) => l.code === w.language)) { state.lang = w.language; store.set('hisaab_lang', w.language); }
};
app.geo = () => new Promise((resolve) => {
  if (!navigator.geolocation) return resolve({});
  const t0 = setTimeout(() => resolve({}), 3500);
  try {
    navigator.geolocation.getCurrentPosition(
      (p) => { clearTimeout(t0); resolve({ latitude: p.coords.latitude, longitude: p.coords.longitude }); },
      () => { clearTimeout(t0); resolve({}); }, { timeout: 3000, maximumAge: 600000 });
  } catch (e) { clearTimeout(t0); resolve({}); }
});
app.openAfter = (getUrl) => {
  // open a tab synchronously (popup-blocker safe), then point it at the URL
  const w = window.open('', '_blank');
  return Promise.resolve(getUrl()).then((u) => { if (!u) { w && w.close(); return; } if (w) { w.opener = null; w.location.href = u; } else window.location.href = u; })
    .catch((e) => { w && w.close(); app.toast(app.errMsg(e), 'err'); });
};
app.overlay = (html, busy) => {
  const o = $('#rec-overlay');
  if (!html) { o.hidden = true; o.innerHTML = ''; o.classList.remove('busy'); return; }
  o.hidden = false; o.innerHTML = html; o.classList.toggle('busy', !!busy);
};
app.busyOverlay = (key) => app.overlay(`<div class="spinner" aria-hidden="true"></div><h1>${esc(app.T(key))}</h1>`, true);

/* ---------- rendering ---------- */
app.render = () => {
  const animate = lastScreen !== state.screen; lastScreen = state.screen;
  document.documentElement.lang = HTML_LANG[state.lang] || 'en';
  renderHeader(); renderBanner(); renderNav();
  const el = $('#screen');
  const fn = app.screens[state.screen];
  el.innerHTML = fn ? `<div class="${animate ? 'enter' : ''}">${fn()}</div>` : `<div class="center-load"><div class="spinner"></div></div>`;
  for (const h of hooks.afterRender) { try { h(el); } catch (e) { console.error('afterRender', e); } }
};
function renderHeader() {
  const T = app.T;
  const h = $('#header');
  h.hidden = state.screen === 'boot';
  const w = state.worker && state.screen !== 'setup' ? `<button class="worker-btn" data-action="switch" aria-label="${esc(T('switch_worker'))}"><span aria-hidden="true">👤</span><span class="wn">${esc(state.worker.name)}</span></button>` : '';
  // 8 languages do not fit as buttons on a phone header: use a native picker
  const langs = LANGS.map((l) => `<option value="${l.code}"${l.code === state.lang ? ' selected' : ''}>${esc(l.label)}</option>`).join('');
  h.classList.toggle('has-worker', !!w);
  // back: every screen except Home (and setup / boot) shows a Back button where the logo was
  const showBack = !!state.worker && !['home', 'setup', 'boot'].includes(state.screen);
  const left = showBack
    ? `<button class="hdr-back" data-action="hdr-back" aria-label="${esc(T('back'))}"><span class="hb-a" aria-hidden="true">←</span><span class="hb-t">${esc(T('back'))}</span></button>`
    : `<div class="brand"><span class="logo" aria-hidden="true">₹</span><span>Hisaab</span></div>`;
  h.classList.toggle('has-back', showBack);
  h.innerHTML = `${left}${w}<label class="lang-sw"><span aria-hidden="true">🌐</span><select id="lang-select" aria-label="${esc(T('language'))}">${langs}</select></label>`;
}
function renderBanner() {
  const T = app.T;
  const b = $('#banner');
  if (state.health === null && state.screen !== 'boot') b.innerHTML = `<div class="banner err" role="alert">⚠️ ${esc(T('api_down'))} <button class="link-btn" data-action="reboot">${esc(T('retry'))}</button></div>`;
  else if (!app.keySet() && ['home', 'setup'].includes(state.screen)) b.innerHTML = `<div class="banner" role="status">🧪 ${esc(T('demo_banner'))}</div>`;
  else b.innerHTML = '';
}
function navActive() {
  if (app.nav.some((i) => i.id === state.screen)) return state.screen;
  if (app.slots.moreItems.some((m) => m.screen === state.screen)) return 'more';
  return null;
}
function renderNav() {
  const n = $('#nav');
  const active = navActive();
  const show = active !== null || app.navScreens.has(state.screen);
  n.hidden = !show; if (!show) return;
  n.innerHTML = app.nav.map((it) => `<button data-action="nav" data-to="${it.id}" ${active === it.id ? 'aria-current="page"' : ''} aria-label="${esc(app.T(it.labelKey))}"><span class="ic" aria-hidden="true">${it.icon}</span>${esc(app.T(it.labelKey))}</button>`).join('');
}

/* back: header Back button. offline.js replaces app.back with screen history; this default goes Home. */
app.back = () => app.go('home');
app.actions['hdr-back'] = () => { try { app.back(); } catch (e) { app.go('home'); } };

/* ---------- events ---------- */
document.addEventListener('change', (ev) => {
  if (ev.target && ev.target.id === 'lang-select') app.actions.lang({ dataset: { lang: ev.target.value } });
});
document.addEventListener('click', (ev) => {
  const el = ev.target.closest('[data-action]'); if (!el) return;
  const H = app.actions[el.dataset.action]; if (H) H(el, ev);
});

app.actions.lang = (el) => {
  for (const fn of hooks.beforeNav) { try { fn(); } catch (e) { console.error(e); } }
  state.lang = el.dataset.lang; store.set('hisaab_lang', state.lang);
  if (state.screen === 'setup') state.setup.lang = state.lang;
  app.render();
};
app.actions.nav = (el) => app.go(el.dataset.to);
app.actions.reboot = () => app.boot();
app.actions['reload-data'] = () => app.loadData(true);
