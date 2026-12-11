// settle: "Ask Suresh to pay" (demand letter) and "Ask Suresh to confirm" (public confirmation link).
// Backend: routes/settle.py. Entry points through existing slots only: the ledger engagement card
// (slot `ledgerEngExtras`) and a More row (id 'settle'). The worker sends everything from their own
// WhatsApp (wa.me); Hisaab never sends a message to the contractor.
import { STRINGS } from './settle-strings.js';

export function register(app) {
  const { state, esc, T } = app;
  app.addStrings(STRINGS);

  if (!document.querySelector('link[data-settle-css]')) {
    const l = document.createElement('link');
    l.rel = 'stylesheet'; l.href = 'css/features/settle.css'; l.setAttribute('data-settle-css', '1');
    document.head.appendChild(l);
  }

  const S = state.settle = { eid: null, mode: 'pay', data: null, letter: null, msg: null, lang: null, days: 7,
    statuses: {}, statusesFor: null, loading: false, error: null, auto: null };
  app.navScreens.add('settle');
  const wid = () => state.worker && state.worker.id;
  const fail = (e) => app.toast(app.errMsg(e), 'err');
  const day = (iso) => (iso ? app.fmtDate(String(iso).slice(0, 10), state.lang, { day: 'numeric', month: 'short', year: 'numeric' }) : '');
  const money = (n) => app.inr(n);
  const firstName = (n) => String(n || '').trim().split(/\s+/)[0] || '';
  const nameOf = (eng) => firstName(eng && eng.contractor_name) || T('st_contractor');

  /* ---------- data ---------- */
  const engItems = () => ((state.summary && state.summary.engagements) || []).filter((i) => i.id != null);
  const itemOf = (id) => engItems().find((i) => i.id === id);
  function defaultEid() {
    const items = engItems().filter((i) => i.balance && i.balance.days > 0);
    const owed = items.filter((i) => i.balance.owed > 0)
      .sort((a, b) => ((b.overdue && b.overdue.amount) || 0) - ((a.overdue && a.overdue.amount) || 0) || b.balance.owed - a.balance.owed);
    const cur = state.summary && state.summary.current_engagement_id;
    return ((owed[0] || items.find((i) => i.id === cur) || items[items.length - 1] || {}).id) || null;
  }
  async function loadStatuses() {
    if (!wid()) return;
    try {
      const out = await app.api.get(`/settle/workers/${wid()}`);
      S.statuses = {}; (out.engagements || []).forEach((e) => { S.statuses[e.engagement_id] = e; });
      S.statusesFor = wid();
      if (state.screen === 'ledger') app.render();
    } catch (e) { /* the status line is a bonus; the ledger works without it */ }
  }
  async function load(force) {
    if (!wid()) return;
    if (!S.eid || !itemOf(S.eid)) S.eid = defaultEid();
    if (!S.eid) { S.data = null; S.loading = false; if (state.screen === 'settle') app.render(); return; }
    if (S.data && S.data.engagement_id === S.eid && !force) return;
    S.loading = true; S.error = null; if (state.screen === 'settle') app.render();
    try {
      const d = await app.api.get(`/settle/engagements/${S.eid}`);
      S.data = d;
      if (!S.lang || !d.letter_langs.includes(S.lang)) S.lang = d.letter_langs[0];
      // show the latest letter again when coming back to the screen
      if (S.mode === 'pay' && !S.letter && d.letter) S.letter = await app.api.get(`/settle/letters/${d.letter.id}`).catch(() => null);
    } catch (e) { S.error = app.errMsg(e); S.data = null; }
    S.loading = false;
    if (state.screen === 'settle') app.render();
    loadStatuses();
    if (S.auto === 'letter') { S.auto = null; if (S.data && S.data.numbers.pending > 0) makeLetter(); }
  }
  app.loaders.settle = () => { app.loadData(false).then(() => load(true)).catch(() => load(true)); };
  app.hooks.afterData.push((screen) => { if (screen === 'ledger' || screen === 'home') loadStatuses(); });

  async function makeLetter() {
    const body = { lang: S.lang, pay_days: S.days };
    S.letter = null; S.msg = null;
    if (S.mode === 'pay') S.letter = await app.api.post(`/settle/engagements/${S.eid}/letter`, body);
    else S.msg = await app.api.post(`/settle/engagements/${S.eid}/confirm-link`, { lang: S.lang });
    S.data = null; await load(true);
  }

  /* ---------- entry points ---------- */
  app.slots.moreItems.push({ id: 'settle', icon: '✉️', labelKey: 'st_more', screen: 'settle' });
  const statusLine = (st) => {
    if (!st) return '';
    if (st.state === 'confirmed') return `<p class="st-status st-ok" role="status">✔ ${esc(T('st_s_confirmed', { date: day(st.ack.at) }))}</p>`;
    if (st.state === 'disputed') return `<p class="st-status st-bad" role="status">✘ ${esc(st.ack.reason ? T('st_s_disputed', { reason: st.ack.reason }) : T('st_s_disputed_nr'))}</p>`;
    if (st.state === 'waiting') return `<p class="st-status st-wait" role="status">⏳ ${esc(T('st_s_wait'))}</p>`;
    return '';
  };
  const extras = (it) => {
    if (!it || it.id == null || !it.balance || !(it.balance.days > 0)) return '';
    const name = nameOf(it.engagement);
    const pay = it.balance.owed > 0 ? `<button class="st-btn st-pay" data-action="st-open" data-id="${esc(it.id)}" data-mode="pay">✉️ ${esc(T('st_ask_pay', { name }))}</button>` : '';
    const ok = `<button class="st-btn" data-action="st-open" data-id="${esc(it.id)}" data-mode="confirm">✔ ${esc(T('st_ask_confirm', { name }))}</button>`;
    return `<div class="st st-eng">${statusLine(S.statuses[it.id])}<div class="st-btns">${pay}${ok}</div></div>`;
  };
  app.slots.ledgerEngExtras = app.slots.ledgerEngExtras || [];
  app.slots.ledgerEngExtras.push(extras);
  // fallback when a restyled ledger does not call the slot
  app.hooks.afterRender.push((root) => {
    if (state.screen !== 'ledger' || !root) return;
    root.querySelectorAll('[data-action="lg-edit-eng"][data-id]').forEach((b) => {
      const sec = b.closest('section') || b.closest('.lg-eng');
      if (!sec || sec.querySelector('.st-eng')) return;
      const html = extras(itemOf(Number(b.dataset.id))); if (!html) return;
      const head = sec.querySelector('header') || sec.firstElementChild;
      if (head) head.insertAdjacentHTML('afterend', html);
    });
  });
  // voice: ui = {go: 'settle', engagement_id, settle_action: 'letter'} (wraps the ledger's ui hook, which the voice agent calls first)
  const prevApply = app.ledger && app.ledger.applyUi;
  app.ledger = app.ledger || {};
  app.ledger.applyUi = (ui) => {
    if (ui && ui.go === 'settle' && ui.engagement_id) {
      S.eid = Number(ui.engagement_id); S.mode = 'pay'; S.letter = null; S.msg = null; S.data = null;
      S.auto = ui.settle_action === 'letter' ? 'letter' : null;
    }
    return prevApply ? prevApply(ui) : false;
  };

  /* ---------- screen ---------- */
  const langLabel = (c) => ((app.LANGS.find((l) => l.code === c) || {}).label) || c;
  function linkBlock(link) {
    if (!link) return '';
    if (link.state !== 'active') return `<p class="st-note">${esc(T('st_link_dead'))}</p>`;
    return `<div class="st-link"><b>${esc(T('st_link_h'))}</b><small>${esc(T('st_link_until', { date: day(link.expires_at) }))}</small>
      <button class="st-btn st-quiet" data-action="st-revoke" data-id="${esc(link.id)}">⛔ ${esc(T('st_revoke'))}</button></div>`;
  }
  function resultBlock() {
    const L = S.mode === 'pay' ? S.letter : S.msg;
    if (!L) return '';
    const sent = S.mode === 'pay' ? (L.sent_at
      ? `<p class="st-status st-ok">✔ ${esc(T('st_sent_on', { date: day(L.sent_at) }))}. ${esc(T('st_recorded'))}</p>`
      : `<button class="st-btn st-pay" data-action="st-sent" data-id="${esc(L.id)}">✔ ${esc(T('st_sent'))}</button>`) : '';
    const print = S.mode === 'pay' ? `<button class="st-btn" data-action="st-print">🖨️ ${esc(T('st_print'))}</button>` : '';
    return `<section class="st-card"><h2>${esc(T(S.mode === 'pay' ? 'st_letter_h' : 'st_msg_h'))}</h2>
      <pre class="st-letter" lang="${esc((L.lang || 'en-IN').slice(0, 2))}">${esc(L.text)}</pre>
      <div class="st-btns"><button class="st-btn st-wa" data-action="st-wa">💬 ${esc(T('st_wa'))}</button>${print}
      <button class="st-btn" data-action="st-copy">📋 ${esc(T('st_copy'))}</button></div>${sent}${linkBlock(L.link)}</section>`;
  }
  function body() {
    const d = S.data;
    if (S.loading && !d) return `<div class="center-load"><div class="spinner"></div><p>${esc(T('loading'))}</p></div>`;
    if (S.error) return `<div class="err-box"><div class="ic">⚠️</div><p>${esc(S.error)}</p><button class="btn btn-primary" data-action="st-retry">${esc(T('retry'))}</button></div>`;
    if (!S.eid || !d) return `<div class="empty"><div class="ic">📒</div><p>${esc(T('st_no_eng'))}</p></div>`;
    const n = d.numbers, name = d.contractor ? firstName(d.contractor) : T('st_contractor');
    const picks = engItems().filter((i) => i.balance && i.balance.days > 0);
    const chips = picks.length > 1 ? `<div class="st-chips" role="group">${picks.map((i) => `<button class="st-chip" aria-pressed="${i.id === S.eid}" data-action="st-pick-eng" data-id="${esc(i.id)}">${esc(i.label)}</button>`).join('')}</div>` : '';
    const seg = `<div class="st-seg" role="group"><button class="st-chip" aria-pressed="${S.mode === 'pay'}" data-action="st-mode" data-mode="pay">✉️ ${esc(T('st_ask_pay', { name }))}</button>
      <button class="st-chip" aria-pressed="${S.mode === 'confirm'}" data-action="st-mode" data-mode="confirm">✔ ${esc(T('st_ask_confirm', { name }))}</button></div>`;
    const money1 = `<p class="st-money">${esc(n.overdue > 0 ? T('st_pending_line', { amt: money(n.pending), od: money(n.overdue) }) : T('st_pending_only', { amt: money(n.pending) }))}</p>`;
    const langs = `<h3>${esc(T('st_lang_h'))}</h3><div class="st-chips" role="group">${d.letter_langs.map((c) => `<button class="st-chip" aria-pressed="${c === S.lang}" data-action="st-lang" data-lang="${esc(c)}">${esc(langLabel(c))}</button>`).join('')}</div>`;
    const daysRow = S.mode === 'pay' ? `<h3>${esc(T('st_days_h'))}</h3><div class="st-chips" role="group">${[3, 7, 14].map((k) => `<button class="st-chip" aria-pressed="${k === S.days}" data-action="st-days" data-n="${k}">${esc(T('st_days_n', { n: k }))}</button>`).join('')}</div>` : '';
    const blocked = S.mode === 'pay' && !(n.pending > 0);
    const make = blocked ? `<p class="st-note">${esc(T('st_nothing'))}</p>`
      : `<button class="st-btn st-primary" data-action="st-make">${esc(T(S.mode === 'pay' ? 'st_make' : 'st_make_link'))}</button>`;
    return `${chips}${seg}${statusLine(d)}<section class="st-card"><p>${esc(T(S.mode === 'pay' ? 'st_intro_pay' : 'st_intro_confirm'))}</p>${money1}
      ${langs}${daysRow}${make}<p class="st-note">${esc(T('st_sees'))}</p></section>${resultBlock()}<p class="st-note">${esc(T('st_verify'))}</p>`;
  }
  app.screens.settle = () => `<div class="st st-screen"><h1>✉️ ${esc(T('st_more'))}</h1>${body()}</div>`;

  /* ---------- actions ---------- */
  function copy(text) {
    if (navigator.clipboard && navigator.clipboard.writeText) return navigator.clipboard.writeText(text);
    const ta = document.createElement('textarea'); ta.value = text; document.body.appendChild(ta); ta.select();
    try { document.execCommand('copy'); } finally { ta.remove(); }
    return Promise.resolve();
  }
  Object.assign(app.actions, {
    'st-open'(el) {
      S.eid = Number(el.dataset.id); S.mode = el.dataset.mode === 'confirm' ? 'confirm' : 'pay';
      S.letter = null; S.msg = null; S.data = null; S.auto = null; app.go('settle');
    },
    'st-pick-eng'(el) { S.eid = Number(el.dataset.id); S.letter = null; S.msg = null; S.data = null; load(true); },
    'st-mode'(el) { S.mode = el.dataset.mode; S.letter = null; S.msg = null; S.data = null; load(true); },
    'st-lang'(el) { S.lang = el.dataset.lang; app.render(); },
    'st-days'(el) { S.days = Number(el.dataset.n); app.render(); },
    'st-retry'() { load(true); },
    'st-make'(el) { app.guard(el, async () => { try { await makeLetter(); } catch (e) { fail(e); } }); },
    'st-wa'() { const L = S.mode === 'pay' ? S.letter : S.msg; if (L) window.open(L.wa_url, '_blank', 'noopener'); },
    'st-print'() {
      const L = S.letter; if (!L) return;
      const w = window.open(URL.createObjectURL(new Blob([L.html], { type: 'text/html' })), '_blank');
      if (!w) app.toast(T('st_failed'), 'err');
    },
    'st-copy'(el) { const L = S.mode === 'pay' ? S.letter : S.msg; if (L) app.guard(el, async () => { await copy(L.text); app.toast('✓ ' + T('st_copied'), 'ok', 1800); }); },
    'st-sent'(el) {
      app.guard(el, async () => {
        await app.api.post(`/settle/letters/${el.dataset.id}/sent`, {});
        S.letter = await app.api.get(`/settle/letters/${el.dataset.id}`);
        app.toast('✓ ' + T('st_recorded'), 'ok', 2500);
        app.loadData(true); S.data = null; load(true);
      });
    },
    'st-revoke'(el) {
      app.guard(el, async () => {
        await app.api.post(`/settle/links/${el.dataset.id}/revoke`, {});
        app.toast(T('st_revoked'), 'ok', 2000); S.letter = null; S.msg = null; S.data = null; load(true);
      });
    },
  });
  app.settle = { reload: () => { S.data = null; loadStatuses(); if (state.screen === 'settle') load(true); } };
}
