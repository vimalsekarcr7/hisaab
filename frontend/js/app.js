import { LANGS, CITIES, OFFICIAL, t, inr, num, fmtDate } from './i18n.js';
import { api, ApiError } from './api.js';
import { Recorder } from './recorder.js';

const $ = (s, r = document) => r.querySelector(s);
const esc = (s) => String(s ?? '').replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
const store = {
  get(k) { try { return localStorage.getItem(k); } catch (e) { return null; } },
  set(k, v) { try { localStorage.setItem(k, v); } catch (e) { /* private mode */ } },
  del(k) { try { localStorage.removeItem(k); } catch (e) { /* ignore */ } },
};
const HTML_LANG = { 'hi-IN': 'hi', 'bn-IN': 'bn', 'od-IN': 'or', 'ta-IN': 'ta', 'te-IN': 'te', 'kn-IN': 'kn', 'ml-IN': 'ml', 'en-IN': 'en' };

const state = {
  lang: LANGS.some((l) => l.code === store.get('hisaab_lang')) ? store.get('hisaab_lang') : 'hi-IN',
  screen: 'boot', worker: null, cfg: null, health: null, samples: [],
  summary: null, entries: null, loadingData: false, dataError: null,
  draft: null, draftMeta: null, editing: false,
  setup: { lang: null, city: 'Bengaluru', name: '' }, workers: null,
  official: null, complaint: {}, busy: false,
};
const L = () => state.lang;
const T = (k, v) => t(k, state.lang, v);
const cityOf = (name) => CITIES.find((c) => c.name === name) || CITIES[0];
const keySet = () => !(state.health && state.health.sarvam_key_set === false);

/* ---------- toast ---------- */
let toastTimer;
function toast(msg, kind = '', ms = 4200) {
  const el = $('#toast');
  el.className = 'toast ' + kind; el.textContent = msg; el.hidden = false;
  clearTimeout(toastTimer); toastTimer = setTimeout(() => { el.hidden = true; }, ms);
}
function errMsg(e) {
  if (e instanceof ApiError) return e.code === 'network' ? T('api_down') : (e.message && e.status < 500 ? e.message : T('error'));
  return T('error');
}

/* ---------- speech (server TTS with browser fallback) ---------- */
let curAudio = null, curBtn = null;
function stopSpeech() {
  if (curAudio) { try { curAudio.pause(); } catch (e) { /* ignore */ } curAudio = null; }
  try { window.speechSynthesis && window.speechSynthesis.cancel(); } catch (e) { /* ignore */ }
  if (curBtn) { curBtn.classList.remove('on'); curBtn = null; }
}
function browserSpeak(text, lang, silentIfNoVoice) {
  return new Promise((resolve) => {
    const ss = window.speechSynthesis;
    if (!ss || !window.SpeechSynthesisUtterance) { if (!silentIfNoVoice) toast(T('tts_unavailable')); return resolve(false); }
    const u = new SpeechSynthesisUtterance(text);
    u.lang = lang;
    const voices = ss.getVoices ? ss.getVoices() : [];
    const pre = lang.slice(0, 2).toLowerCase();
    const v = voices.find((x) => x.lang && x.lang.toLowerCase() === lang.toLowerCase()) || voices.find((x) => x.lang && x.lang.toLowerCase().startsWith(pre));
    if (v) u.voice = v;
    else if (voices.length && !silentIfNoVoice) toast(T('tts_unavailable'));
    u.onend = () => resolve(true); u.onerror = () => resolve(false);
    try { ss.cancel(); ss.speak(u); } catch (e) { resolve(false); }
  });
}
async function speak(text, lang, btn, opts = {}) {
  stopSpeech();
  if (!text) return;
  if (btn) { btn.classList.add('on'); curBtn = btn; }
  const done = () => { if (btn) btn.classList.remove('on'); if (curBtn === btn) curBtn = null; };
  try {
    const r = await api.tts(text, lang);
    if (r && r.audio_base64) {
      const a = new Audio(`data:${r.mime || 'audio/wav'};base64,${r.audio_base64}`);
      curAudio = a;
      a.onended = done; a.onerror = done;
      try { await a.play(); } catch (e) { done(); if (!opts.quiet) toast(T('replay') + ' ▶'); }
      return;
    }
    await browserSpeak(text, lang, opts.quiet);
  } catch (e) {
    await browserSpeak(text, lang, opts.quiet);
  }
  done();
}

/* ---------- recording ---------- */
let holding = false;
const rec = new Recorder({
  onTick: (ms) => { const el = $('#rec-timer'); if (el) el.textContent = fmtTimer(ms); },
  onAuto: () => finishRecording(),
  onLevel: (lv) => { const c = $('#rec-core'); if (c) c.style.transform = `scale(${1 + lv * 0.35})`; },
});
const fmtTimer = (ms) => { const s = Math.floor(ms / 1000); return `0:${String(s).padStart(2, '0')} / 0:30`; };

function overlay(html, busy) {
  const o = $('#rec-overlay');
  if (!html) { o.hidden = true; o.innerHTML = ''; o.classList.remove('busy'); return; }
  o.hidden = false; o.innerHTML = html; o.classList.toggle('busy', !!busy);
}
function busyOverlay(key) {
  overlay(`<div class="spinner" aria-hidden="true"></div><h1>${esc(T(key))}</h1>`, true);
}
function recordingOverlay() {
  overlay(`<div class="rec-pulse"><div class="core" id="rec-core">🎤</div></div>
    <h1>${esc(T('listening'))}</h1><div class="timer" id="rec-timer" aria-live="off">0:00 / 0:30</div>
    <p>${esc(T('release_hint'))}</p>
    <button class="btn btn-red" data-action="stop-rec" aria-label="${esc(T('stop'))}">⏹ ${esc(T('stop'))}</button>`);
}

async function micDown(e) {
  e.preventDefault();
  if (state.busy || rec.state !== 'idle') return;
  if (!Recorder.supported()) { toast(T('mic_denied'), 'err'); return; }
  try { e.currentTarget.setPointerCapture(e.pointerId); } catch (x) { /* ignore */ }
  holding = true;
  stopSpeech();
  try {
    await rec.start();
  } catch (err) {
    holding = false; overlay(null);
    toast(T('mic_denied'), 'err', 6000); return;
  }
  if (rec.state === 'recording') recordingOverlay();
}
function micUp() {
  if (!holding) return;
  holding = false;
  // Long press = hold-to-talk, release sends. Quick tap = tap-to-start, tap Stop to send.
  if (rec.state === 'recording' && Date.now() - rec.t0 > 600) finishRecording();
}
async function finishRecording() {
  if (rec.state !== 'recording' || state.busy) return;
  state.busy = true; busyOverlay('transcribing');
  const r = await rec.stop();
  try {
    if (!r || r.ms < 700 || r.blob.size < 500) { overlay(null); toast(T('too_short')); return; }
    const out = await api.transcribe(r.blob, state.lang, 'recording.' + r.ext);
    const text = (out && out.transcript || '').trim();
    if (!text) { overlay(null); toast(T('empty_transcript')); return; }
    await runExtract(text, state.lang);
  } catch (e) {
    overlay(null);
    if (e instanceof ApiError && (e.status === 503 || e.code === 'key_not_set')) {
      state.health = { ...(state.health || {}), sarvam_key_set: false };
      toast(T('key_missing'), '', 6000);
      if (state.screen === 'home') { render(); const s = $('#samples'); s && s.scrollIntoView({ behavior: 'smooth' }); }
    } else toast(errMsg(e), 'err');
  } finally { state.busy = false; }
}
async function runExtract(transcript, language) {
  busyOverlay('understanding');
  try {
    const res = await api.extract(state.worker.id, transcript, language);
    state.draft = { ...(res.draft || {}) };
    state.draftMeta = { transcript, language, missing: res.missing_fields || [], confirmation_text: res.confirmation_text || '', wage: res.wage_check || null, source: res.source };
    state.editing = false;
    overlay(null);
    go('confirm');
    if (state.draftMeta.confirmation_text) speak(state.draftMeta.confirmation_text, language, $('#btn-replay'), { quiet: true });
  } catch (e) { overlay(null); toast(errMsg(e), 'err'); }
}

/* ---------- navigation / data ---------- */
let lastScreen = null;
function go(screen) {
  stopSpeech();
  if (state.editing) readEdit();
  state.screen = screen; render();
  const s = $('#screen'); if (s) s.scrollTop = 0;
  if (screen === 'home' || screen === 'complaint') loadData(false);
  if (screen === 'ledger') loadData(true);
  if (screen === 'setup') loadWorkers();
}
async function loadData(force) {
  if (!state.worker) return;
  const id = state.worker.id;
  state.loadingData = true; state.dataError = null;
  if (force || !state.summary) render();
  try {
    const [summary, entries] = await Promise.all([api.summary(id), api.entries(id)]);
    if (!state.worker || state.worker.id !== id) return;
    state.summary = summary; state.entries = entries;
  } catch (e) {
    state.dataError = errMsg(e);
    if (!state.summary) toast(state.dataError, 'err');
  }
  state.loadingData = false;
  if (['home', 'ledger', 'complaint'].includes(state.screen)) render();
  if (state.screen === 'complaint') prefetchComplaint();
}
async function loadWorkers() {
  try { state.workers = await api.workers(); } catch (e) { state.workers = []; }
  if (state.screen === 'setup') render();
}
function setWorker(w) {
  state.worker = w; state.summary = null; state.entries = null; state.complaint = {};
  state.official = null;
  store.set('hisaab_worker_id', String(w.id)); store.set('hisaab_worker', JSON.stringify(w));
  if (w.language && LANGS.some((l) => l.code === w.language)) { state.lang = w.language; store.set('hisaab_lang', w.language); }
}
function geo() {
  return new Promise((resolve) => {
    if (!navigator.geolocation) return resolve({});
    const t0 = setTimeout(() => resolve({}), 3500);
    try {
      navigator.geolocation.getCurrentPosition(
        (p) => { clearTimeout(t0); resolve({ latitude: p.coords.latitude, longitude: p.coords.longitude }); },
        () => { clearTimeout(t0); resolve({}); }, { timeout: 3000, maximumAge: 600000 });
    } catch (e) { clearTimeout(t0); resolve({}); }
  });
}

/* ---------- rendering ---------- */
function render() {
  const animate = lastScreen !== state.screen; lastScreen = state.screen;
  document.documentElement.lang = HTML_LANG[state.lang] || 'en';
  renderHeader(); renderBanner(); renderNav();
  const el = $('#screen');
  const fn = { setup: vSetup, home: vHome, confirm: vConfirm, ledger: vLedger, complaint: vComplaint }[state.screen];
  el.innerHTML = fn ? `<div class="${animate ? 'enter' : ''}">${fn()}</div>` : `<div class="center-load"><div class="spinner"></div></div>`;
  bind(el);
}
function renderHeader() {
  const h = $('#header');
  h.hidden = state.screen === 'boot';
  const w = state.worker && state.screen !== 'setup' ? `<button class="worker-btn" data-action="switch" aria-label="${esc(T('switch_worker'))}">👤 ${esc(state.worker.name)}</button>` : '';
  // 8 languages do not fit as buttons on a phone header: use a native picker
  const langs = LANGS.map((l) => `<option value="${l.code}"${l.code === state.lang ? ' selected' : ''}>${esc(l.label)}</option>`).join('');
  h.classList.toggle('has-worker', !!w);
  h.innerHTML = `<div class="brand"><span class="logo" aria-hidden="true">₹</span><span>Hisaab</span></div>${w}<label class="lang-sw"><span aria-hidden="true">🌐</span><select id="lang-select" aria-label="${esc(T('language'))}">${langs}</select></label>`;
}
function renderBanner() {
  const b = $('#banner');
  if (state.health === null && state.screen !== 'boot') b.innerHTML = `<div class="banner err" role="alert">⚠️ ${esc(T('api_down'))} <button class="link-btn" data-action="reboot">${esc(T('retry'))}</button></div>`;
  else if (!keySet() && ['home', 'setup'].includes(state.screen)) b.innerHTML = `<div class="banner" role="status">🧪 ${esc(T('demo_banner'))}</div>`;
  else b.innerHTML = '';
}
function renderNav() {
  const n = $('#nav');
  const show = ['home', 'ledger', 'complaint'].includes(state.screen);
  n.hidden = !show; if (!show) return;
  const items = [['home', '🏠', 'home'], ['ledger', '📒', 'ledger'], ['complaint', '📣', 'complaint']];
  n.innerHTML = items.map(([id, ic, k]) => `<button data-action="nav" data-to="${id}" ${state.screen === id ? 'aria-current="page"' : ''} aria-label="${esc(T(k))}"><span class="ic" aria-hidden="true">${ic}</span>${esc(T(k))}</button>`).join('');
}

function vSetup() {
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
  ${ex}`;
}

function vHome() {
  const sm = state.summary;
  let bal;
  if (sm) {
    const owed = Number(sm.net_owed) || 0;
    bal = `<div class="balance-top"><div><div class="lbl">${esc(T('owed'))}</div><div class="big">${inr(owed)}</div></div>
      <button class="speak" data-action="speak-summary" aria-label="${esc(T('hear_summary'))}">🔊</button></div>
      <div class="stats"><div class="stat"><b>${inr(sm.total_paid)}</b><span>${esc(T('paid'))}</span></div>
      <div class="stat"><b>${inr(sm.total_pending)}</b><span>${esc(T('pending'))}</span></div>
      <div class="stat"><b>${num(sm.days_worked)}</b><span>${esc(T('days'))}</span></div></div>`;
  } else if (state.dataError) {
    bal = `<div class="lbl">⚠️ ${esc(state.dataError)}</div><button class="btn btn-ghost" style="margin-top:10px" data-action="reload-data">${esc(T('retry'))}</button>`;
  } else bal = `<div class="lbl">${esc(T('loading'))}</div><div class="big">₹ …</div>`;

  const prominent = !keySet();
  const sorted = [...state.samples].sort((a, b) => (b.language === state.lang) - (a.language === state.lang));
  const samples = sorted.length ? `<section class="samples ${prominent ? 'prominent' : ''}" id="samples" aria-label="${esc(T('try_sample'))}">
    <h2>🧪 ${esc(T('try_sample'))}</h2>
    ${sorted.map((s) => `<button class="sample ${prominent ? 'go' : ''}" data-action="sample" data-id="${esc(s.id)}"><span class="tag">${esc((LANGS.find((l) => l.code === s.language) || { short: s.language }).short)}</span><span>${esc(s.title || s.transcript)}</span></button>`).join('')}</section>` : '';
  const mic = `<div class="mic-wrap">
    <button class="mic" id="mic" aria-label="${esc(T('hold_to_speak'))}">🎤</button>
    <div class="mic-label">${esc(T('hold_to_speak'))}</div><div class="mic-hint muted small">${esc(T('tap_hint'))}</div></div>`;
  return `<div class="balance">${bal}</div>${prominent ? samples + mic : mic + samples}`;
}

function rowHtml(ic, k, v, cls = '', missing = false) {
  return `<div class="row ${cls}"><span class="ic" aria-hidden="true">${ic}</span><div class="grow"><div class="k">${esc(k)}</div>
    ${missing ? `<div class="v missing">${esc(T('missing'))}</div>` : `<div class="v">${esc(v)}</div>`}</div></div>`;
}
function vConfirm() {
  const d = state.draft, m = state.draftMeta;
  if (!d || !m) return `<div class="empty"><div class="ic">🎤</div><button class="btn btn-primary" data-action="nav" data-to="home">${esc(T('home'))}</button></div>`;
  const miss = (f) => (m.missing || []).includes(f) && (d[f] === null || d[f] === undefined || d[f] === '');
  const wage = m.wage;
  const warn = wage && wage.underpaid ? `<div class="warn" role="alert"><span class="ic" aria-hidden="true">⚠️</span><div>${esc(T('underpaid', { amt: inr(wage.shortfall) }))}<small>${esc(T('underpaid_sub'))}${wage.min_daily_wage ? ' · ' + inr(wage.min_daily_wage) + '/8h' : ''}</small></div></div>` : '';
  const head = `<div class="said-row"><button class="speak" id="btn-replay" data-action="speak-confirm" aria-label="${esc(T('replay'))}">🔊</button><div class="txt">${esc(m.confirmation_text || T('confirm_title'))}</div></div>`;
  const said = m.transcript ? `<div class="said"><b>${esc(T('you_said'))}:</b> ${esc(m.transcript)}</div>` : '';
  let body;
  if (state.editing) {
    const f = (id, label, type, val, cls = '', extra = '') => `<div class="f ${cls}"><label for="e-${id}">${esc(label)}</label><input class="input" id="e-${id}" type="${type}" ${extra} value="${esc(val ?? '')}"></div>`;
    body = `<div class="edit-grid">${f('work_date', T('date'), 'date', d.work_date, 'full')}${f('site', T('site'), 'text', d.site, 'full')}${f('contractor', T('contractor'), 'text', d.contractor, 'full')}
      ${f('start_time', T('start_time'), 'time', d.start_time)}${f('end_time', T('end_time'), 'time', d.end_time)}
      ${f('hours', T('hours'), 'number', d.hours, 'full', 'inputmode="decimal" step="0.5" min="0" max="24"')}
      ${f('amount_paid', '💵 ' + T('paid'), 'number', d.amount_paid, '', 'inputmode="numeric" min="0"')}${f('amount_pending', '⏳ ' + T('pending'), 'number', d.amount_pending, '', 'inputmode="numeric" min="0"')}
      ${f('advance', '🪙 ' + T('advance'), 'number', d.advance, 'full', 'inputmode="numeric" min="0"')}</div>
      <button class="btn btn-ghost" style="margin-top:12px" data-action="edit-done">✔ ${esc(T('done_edit'))}</button>`;
  } else {
    const hrs = [d.start_time && d.end_time ? `${d.start_time}–${d.end_time}` : (d.start_time || d.end_time || ''), d.hours != null ? `${num(d.hours)} ${T('hours')}` : ''].filter(Boolean).join(' · ');
    body = rowHtml('📅', T('date'), fmtDate(d.work_date, state.lang, { day: 'numeric', month: 'long', year: 'numeric' }), '', miss('work_date'))
      + rowHtml('📍', T('site'), d.site, '', miss('site') || !d.site)
      + rowHtml('👷', T('contractor'), d.contractor, '', miss('contractor') || !d.contractor)
      + rowHtml('🕗', T('hours'), hrs, '', !hrs)
      + rowHtml('💵', T('paid'), inr(d.amount_paid || 0), 'paid', miss('amount_paid'))
      + rowHtml('⏳', T('pending'), inr(d.amount_pending || 0), 'pend', miss('amount_pending'))
      + rowHtml('🪙', T('advance'), inr(d.advance || 0), '', false)
      + (d.notes ? rowHtml('📝', '', d.notes) : '')
      + `<div style="text-align:right"><button class="link-btn" data-action="edit">✏️ ${esc(T('edit'))}</button></div>`;
  }
  return `<h1>${esc(T('confirm_title'))}</h1>${head}${said}${warn}<div class="card">${body}</div>
    <div class="confirm-actions"><button class="btn btn-green" data-action="save" id="btn-save">✓ ${esc(T('save'))}</button>
    <button class="btn btn-red" data-action="again">🎤 ${esc(T('say_again'))}</button></div>
    <p class="muted small" style="text-align:center">${esc(T('location_note'))}</p>`;
}
function readEdit() {
  const g = (id) => { const e = $('#e-' + id); return e ? e.value : undefined; };
  if (!$('#e-site') || !state.draft) { state.editing = false; return; }
  const d = state.draft;
  const s = (id) => { const v = (g(id) || '').trim(); return v === '' ? null : v; };
  const n = (id) => { const v = g(id); return v === '' || v === undefined || isNaN(Number(v)) ? null : Number(v); };
  Object.assign(d, { work_date: s('work_date'), site: s('site'), contractor: s('contractor'), start_time: s('start_time'), end_time: s('end_time'),
    hours: n('hours'), amount_paid: n('amount_paid') ?? 0, amount_pending: n('amount_pending') ?? 0, advance: n('advance') ?? 0 });
  // re-evaluate wage warning locally if backend gave us the minimum wage
  const w = state.draftMeta && state.draftMeta.wage;
  if (w && w.min_daily_wage && d.hours) {
    const min = Number(w.min_daily_wage);
    const expected = min + Math.max(0, d.hours - 8) * (min / 8) * 2;
    const day = (d.amount_paid || 0) + (d.amount_pending || 0);
    const short = day > 0 ? Math.max(0, expected - day) : 0;
    state.draftMeta.wage = { ...w, expected, shortfall: Math.round(short), underpaid: short > 0 };
  }
  state.editing = false;
}

function weekKey(iso) {
  const d = new Date(iso + 'T00:00:00'); if (isNaN(d)) return iso;
  d.setDate(d.getDate() - ((d.getDay() + 6) % 7));
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`;
}
function groupWeeks() {
  const weeks = (state.summary && state.summary.weeks) || [];
  const map = new Map();
  for (const e of state.entries || []) {
    const sw = weeks.find((w) => w.week_start <= e.work_date && e.work_date <= w.week_end);
    const key = sw ? sw.week_start : weekKey(e.work_date);
    if (!map.has(key)) map.set(key, { start: key, end: sw ? sw.week_end : null, stats: sw || null, items: [] });
    map.get(key).items.push(e);
  }
  const out = [...map.values()].sort((a, b) => (a.start < b.start ? 1 : -1));
  for (const g of out) {
    if (!g.stats) g.stats = { days: new Set(g.items.map((e) => e.work_date)).size, paid: sum(g.items, 'amount_paid'), pending: sum(g.items, 'amount_pending'), advance: sum(g.items, 'advance'), shortfall: sum(g.items, 'shortfall') };
  }
  return out;
}
const sum = (a, k) => a.reduce((s, x) => s + (Number(x[k]) || 0), 0);

function vLedger() {
  if (!state.summary && !state.entries) {
    return state.dataError ? `<div class="err-box"><div class="ic">⚠️</div><p>${esc(state.dataError)}</p><button class="btn btn-primary" data-action="reload-data">${esc(T('retry'))}</button></div>`
      : `<div class="center-load"><div class="spinner"></div><p>${esc(T('loading'))}</p></div>`;
  }
  const sm = state.summary || {};
  const valid = sm.chain_valid !== false;
  const badge = `<div class="badge ${valid ? 'ok' : 'bad'}" role="status">${valid ? '🔒 ' + esc(T('locked')) : '⚠️ ' + esc(T('broken'))}</div>`;
  const top = `<div class="sum-card"><div><span class="small muted">${esc(T('owed'))}</span><b>${inr(sm.net_owed)}</b></div>
    <div><span class="small muted">${esc(T('total_short'))}</span><b style="color:var(--red)">${inr(sm.total_shortfall)}</b></div></div>
    <div style="height:8px"></div><button class="speak" data-action="speak-summary" style="width:100%">🔊 ${esc(T('hear_summary'))}</button>`;
  const groups = groupWeeks();
  if (!groups.length) return `${badge}${top}<div class="empty"><div class="ic">📒</div><p>${esc(T('no_entries'))}</p></div>`;
  const html = groups.map((g, i) => {
    const s = g.stats;
    const range = g.end ? `${fmtDate(g.start, state.lang)} – ${fmtDate(g.end, state.lang)}` : fmtDate(g.start, state.lang);
    return `<div class="week-h"><h2>📆 ${esc(T('week'))} · ${esc(range)}</h2>
      <button class="speak" data-action="speak-week" data-i="${i}" aria-label="${esc(T('hear_week'))}">🔊 ${esc(T('hear_week'))}</button></div>
      <div class="wk-sum"><span class="pill">${num(s.days)} ${esc(T('days'))}</span><span class="pill g">${inr(s.paid)} ${esc(T('paid'))}</span><span class="pill o">${inr(s.pending)} ${esc(T('pending'))}</span>${Number(s.advance) ? `<span class="pill">${inr(s.advance)} ${esc(T('advance'))}</span>` : ''}${Number(s.shortfall) > 0 ? `<span class="pill r">⚠️ ${inr(s.shortfall)} ${esc(T('short'))}</span>` : ''}</div>
      ${g.items.map(entryHtml).join('')}`;
  }).join('');
  return badge + top + html;
}
function entryHtml(e) {
  const under = Number(e.shortfall) > 0;
  const d = new Date(e.work_date + 'T00:00:00');
  const day = isNaN(d) ? '' : d.getDate();
  const mon = fmtDate(e.work_date, state.lang, { month: 'short' });
  const meta = [e.contractor, e.hours != null ? `${num(e.hours)} ${T('hours')}` : ''].filter(Boolean).join(' · ');
  return `<div class="entry ${under ? 'under' : ''}"><div class="d">${esc(day)}<small>${esc(mon)}</small></div>
    <div class="m"><b>${esc(e.site || '—')}</b><span class="small muted">${esc(meta)}</span></div>
    <div class="amt">${inr(e.amount_paid)}${Number(e.amount_pending) ? `<small>⏳ ${inr(e.amount_pending)}</small>` : ''}${Number(e.advance) ? `<small>🪙 ${inr(e.advance)}</small>` : ''}</div>
    ${under ? `<div class="flag">⚠️ ${esc(T('underpaid', { amt: inr(e.shortfall) }))}</div>` : ''}</div>`;
}

function officialDefault() {
  if (state.official) return state.official;
  const c = state.worker && state.cfg && (state.cfg.cities || []).find((x) => x.name === state.worker.city);
  return (c && c.official_language) || cityOf(state.worker && state.worker.city).official;
}
function officialOptions() {
  const fromCfg = {};
  ((state.cfg && state.cfg.cities) || []).forEach((c) => { if (c.official_language) fromCfg[c.official_language] = c.official_language_label; });
  return OFFICIAL.map((o) => ({ code: o.code, label: fromCfg[o.code] || o.label }));
}
function vComplaint() {
  const ol = officialDefault(); const sm = state.summary;
  const opts = officialOptions().map((o) => `<button class="opt" data-action="official" data-code="${o.code}" aria-pressed="${o.code === ol}">${esc(o.label)}</button>`).join('');
  const stats = sm ? `<div class="sum-card"><div><span class="small muted">${esc(T('days'))}</span><b>${num(sm.days_worked)}</b></div><div><span class="small muted">${esc(T('pending'))}</span><b>${inr(sm.total_pending)}</b></div>
    <div><span class="small muted">${esc(T('total_short'))}</span><b style="color:var(--red)">${inr(sm.total_shortfall)}</b></div><div><span class="small muted">⚠️ ${esc(T('days'))}</span><b>${num(sm.underpaid_days)}</b></div></div><div style="height:14px"></div>` : '';
  return `<h1>📣 ${esc(T('complaint'))}</h1><p class="muted">${esc(T('complaint_intro'))}</p>${stats}
    <h2>🏛️ ${esc(T('official_lang'))}</h2><div class="opt-grid">${opts}</div><div style="height:16px"></div>
    <div class="confirm-actions">
    <button class="btn btn-primary" data-action="speak-complaint">🔊 ${esc(T('hear_complaint'))}</button>
    <button class="btn btn-ghost" data-action="open-pdf">📄 ${esc(T('open_pdf'))}</button>
    <button class="btn btn-wa" data-action="share-wa">💬 ${esc(T('share_wa'))}</button></div>`;
}
function prefetchComplaint() {
  if (!state.worker) return Promise.resolve(null);
  const ol = officialDefault(), key = state.worker.id + ':' + ol;
  if (state.complaint[key]) return Promise.resolve(state.complaint[key]);
  const p = api.complaintSummary(state.worker.id, ol).then((r) => { state.complaint[key] = r; return r; });
  p.catch(() => {});
  return p;
}

/* ---------- events ---------- */
function bind(root) {
  const mic = $('#mic', root);
  if (mic) {
    mic.addEventListener('pointerdown', micDown);
    mic.addEventListener('pointerup', micUp);
    mic.addEventListener('pointercancel', micUp);
    mic.addEventListener('contextmenu', (e) => e.preventDefault());
    mic.addEventListener('keydown', (e) => { if ((e.key === 'Enter' || e.key === ' ') && !e.repeat) { e.preventDefault(); micDown({ preventDefault() {}, currentTarget: mic, pointerId: 0 }); } });
  }
  const nm = $('#setup-name', root);
  if (nm) nm.addEventListener('input', () => { state.setup.name = nm.value; });
}
document.addEventListener('change', (ev) => {
  if (ev.target && ev.target.id === 'lang-select') actions.lang({ dataset: { lang: ev.target.value } });
});
document.addEventListener('click', (ev) => {
  const el = ev.target.closest('[data-action]'); if (!el) return;
  const a = el.dataset.action;
  const H = actions[a]; if (H) H(el, ev);
});
async function guard(btn, fn) {
  if (btn.disabled) return; btn.disabled = true;
  try { await fn(); } catch (e) { toast(errMsg(e), 'err'); } finally { btn.disabled = false; }
}
function openAfter(getUrl) {
  // open a tab synchronously (popup-blocker safe), then point it at the URL
  const w = window.open('', '_blank');
  return Promise.resolve(getUrl()).then((u) => { if (!u) { w && w.close(); return; } if (w) { w.opener = null; w.location.href = u; } else window.location.href = u; })
    .catch((e) => { w && w.close(); toast(errMsg(e), 'err'); });
}

const actions = {
  lang(el) { if (state.editing) readEdit(); state.lang = el.dataset.lang; store.set('hisaab_lang', state.lang); if (state.screen === 'setup') state.setup.lang = state.lang; render(); },
  nav(el) { go(el.dataset.to); },
  switch() { state.setup = { lang: state.lang, city: state.worker ? state.worker.city : 'Bengaluru', name: '' }; go('setup'); },
  reboot() { boot(); },
  'reload-data'() { loadData(true); },
  'setup-lang'(el) { state.setup.lang = el.dataset.lang; state.lang = el.dataset.lang; store.set('hisaab_lang', state.lang); render(); const l = LANGS.find((x) => x.code === state.lang); stopSpeech(); browserSpeak(l.label.split('/')[0].trim(), l.code, true); },
  'setup-city'(el) { state.setup.city = el.dataset.city; render(); },
  'setup-start'(el) {
    guard(el, async () => {
      const name = ($('#setup-name') ? $('#setup-name').value : state.setup.name).trim() || 'Worker';
      const w = await api.createWorker({ name, language: state.setup.lang || state.lang, city: state.setup.city });
      setWorker(w); go('home');
    });
  },
  'demo-worker'(el) {
    guard(el, async () => {
      const list = await api.workers(); state.workers = list;
      const w = list.find((x) => x.id === 1);
      if (!w) { toast(T('no_demo'), 'err'); render(); return; }
      setWorker(w); go('home');
    });
  },
  'pick-worker'(el) { const w = (state.workers || []).find((x) => String(x.id) === el.dataset.id); if (w) { setWorker(w); go('home'); } },
  'speak-summary'(el) {
    const s = state.summary && state.summary.spoken_summary;
    if (!s) return toast(T('loading'));
    speak(s, (state.worker && state.worker.language) || state.lang, el);
  },
  'speak-confirm'(el) { if (state.draftMeta) speak(state.draftMeta.confirmation_text, state.draftMeta.language, el); },
  'speak-week'(el) {
    const g = groupWeeks()[Number(el.dataset.i)]; if (!g) return;
    const r = (n) => `${num(n)} ${T('rupees')}`; const s = g.stats;
    speak(T('week_say', { days: num(s.days), paid: r(s.paid), pending: r(s.pending), advance: r(s.advance || 0) }), state.lang, el);
  },
  sample(el) {
    if (state.busy) return;
    const s = state.samples.find((x) => x.id === el.dataset.id); if (!s) return;
    state.busy = true;
    runExtract(s.transcript, s.language || state.lang).finally(() => { state.busy = false; });
  },
  'stop-rec'() { holding = false; finishRecording(); },
  edit() { state.editing = true; render(); },
  'edit-done'() { readEdit(); render(); },
  again() { stopSpeech(); state.draft = null; state.draftMeta = null; state.editing = false; go('home'); },
  save(el) {
    guard(el, async () => {
      if (state.editing) readEdit();
      const d = state.draft, m = state.draftMeta; if (!d || !m) return;
      // Ledger is append-only: never save a row with no hours, times or money.
      const hasData = Number(d.hours) > 0 || (d.start_time && d.end_time)
        || ['amount_paid', 'amount_pending', 'advance'].some((k) => Number(d[k]) > 0);
      if (!hasData) { toast(T('need_details'), 'err', 6000); state.editing = true; render(); return; }
      const g = await geo();
      const entry = { worker_id: state.worker.id, transcript: m.transcript, language: m.language, ...g, ...d,
        amount_paid: d.amount_paid || 0, amount_pending: d.amount_pending || 0, advance: d.advance || 0 };
      await api.saveEntry(entry);
      toast('✓ ' + T('saved'), 'ok', 2500);
      state.draft = null; state.draftMeta = null; state.summary = null; state.entries = null;
      go('home');
      await loadData(true);
      if (state.summary && state.screen === 'home' && state.summary.spoken_summary) speak(state.summary.spoken_summary, state.worker.language || state.lang, null, { quiet: true });
    });
  },
  official(el) { state.official = el.dataset.code; render(); prefetchComplaint(); },
  'speak-complaint'(el) {
    guard(el, async () => { const r = await prefetchComplaint(); if (r) await speak(r.spoken_summary, (state.worker && state.worker.language) || state.lang, null); });
  },
  'open-pdf'() { window.open(api.complaintUrl(state.worker.id, officialDefault()), '_blank', 'noopener'); },
  'share-wa'() {
    const key = state.worker.id + ':' + officialDefault();
    const mk = (r) => (r && r.whatsapp_text ? 'https://wa.me/?text=' + encodeURIComponent(r.whatsapp_text) : null);
    if (state.complaint[key]) window.open(mk(state.complaint[key]), '_blank', 'noopener');
    else openAfter(() => prefetchComplaint().then(mk));
  },
};

/* ---------- boot ---------- */
async function boot() {
  state.screen = 'boot'; render();
  const [h, c, s] = await Promise.allSettled([api.health(), api.config(), api.samples()]);
  state.health = h.status === 'fulfilled' ? h.value : null;
  state.cfg = c.status === 'fulfilled' ? c.value : null;
  state.samples = s.status === 'fulfilled' && Array.isArray(s.value) ? s.value : [];
  if (h.status === 'rejected') toast(T('api_down'), 'err', 6000);
  if (!state.health && state.cfg && state.cfg.sarvam_key_set !== undefined) state.health = { sarvam_key_set: state.cfg.sarvam_key_set };

  const id = store.get('hisaab_worker_id');
  if (id) {
    try { setWorker(await api.worker(id)); }
    catch (e) {
      if (e instanceof ApiError && e.status === 404) { store.del('hisaab_worker_id'); store.del('hisaab_worker'); }
      else { try { const cached = JSON.parse(store.get('hisaab_worker') || 'null'); if (cached && cached.id) state.worker = cached; } catch (x) { /* ignore */ } }
    }
  }
  if (state.worker) go('home'); else { state.setup.lang = state.lang; go('setup'); }
}
if (window.speechSynthesis && window.speechSynthesis.getVoices) { try { window.speechSynthesis.getVoices(); } catch (e) { /* warm up */ } }
boot().catch((e) => { console.error(e); state.screen = 'setup'; render(); toast(T('error'), 'err'); });
