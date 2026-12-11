// Feature module: smarter ledger (engagements, money-flow entries, overdue wages, leave-site settlement).
// Owned by the ledger agent (docs/dev/FEATURE_CONTRACT.md). Screens: quick, settlement, engagement.
// The engagement-grouped ledger screen itself lives in screens/ledger.js; this module adds the
// home alert + quick-action chips, the one-tap flows and the settlement ("before I leave") screen.
import { STRINGS } from './ledger-strings.js';

export function register(app) {
  const { state, esc, T, inr, num, fmtDate, $ } = app;
  app.addStrings(STRINGS);
  state.ledger = { open: {}, quick: null, settle: null, edit: null };
  ['quick', 'settlement', 'engagement'].forEach((s) => app.navScreens.add(s));

  /* ---------- helpers ---------- */
  const lang = () => (state.worker && state.worker.language) || state.lang;
  const todayIso = () => { const d = new Date(); return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`; };
  const items = () => (state.summary && state.summary.engagements) || [];
  const activeItems = () => items().filter((i) => i.id != null && i.engagement.status === 'active');
  const nameOf = (eng) => (eng && (eng.contractor_name || eng.site_name)) || '';
  const labelOf = (it) => it.label || nameOf(it.engagement) || '';
  const currentId = () => {
    const sm = state.summary || {};
    if (sm.current_engagement_id) return sm.current_engagement_id;
    const a = activeItems(); return a.length === 1 ? a[0].id : (a[0] && a[0].id) || null;
  };
  const itemById = (id) => items().find((i) => String(i.id) === String(id));
  const ET_ICON = { work: '🧱', piece_work: '🧱', payment: '💵', advance: '🪙', kharchi: '🧾', deduction: '✂️', withheld: '🔒', no_work: '🚫', told_to_leave: '🚪', settlement: '🤝' };
  app.ledgerTypes = { icon: ET_ICON, label: (t) => T('et_' + (ET_ICON[t] ? t : 'work')), needsAmount: (t) => ['kharchi', 'deduction', 'withheld'].includes(t) };

  async function reload() { state.summary = null; state.entries = null; await app.loadData(true); }
  function speakItem(id, btn) {
    const it = itemById(id); if (it && it.spoken) app.speak(it.spoken, lang(), btn);
  }
  const money = (n) => inr(Number(n) || 0);

  /* ---------- home: overdue alert + quick-action chips ---------- */
  function overdueAlert() {
    const od = state.summary && state.summary.overdue;
    if (!od || !(od.amount > 0) || !od.engagements.length) return '';
    const r = od.engagements[0];
    const who = nameOf(r.engagement) || T('contractor');
    return `<div class="lg-alert" role="alert"><span class="ic" aria-hidden="true">⏰</span>
    <div class="grow"><b>${esc(T('overdue_alert', { who, amt: money(od.amount), date: fmtDate(od.claim_arises, state.lang, { day: 'numeric', month: 'short' }) }))}</b>
    <small>${esc(T('claim_until', { date: fmtDate(r.overdue.limitation_until, state.lang, { day: 'numeric', month: 'short', year: 'numeric' }) }))}</small></div>
    <button class="speak" data-action="lg-speak-overdue" aria-label="${esc(T('hear'))}">🔊</button>
    <button class="lg-go" data-action="nav" data-to="ledger" aria-label="${esc(T('see_details'))}">›</button></div>`;
  }
  function chips() {
    if (!state.worker) return '';
    const c = (act, type, ic, key) => `<button class="lg-chip" data-action="${act}" ${type ? `data-type="${type}"` : ''}><span class="ic" aria-hidden="true">${ic}</span><span>${esc(T(key))}</span></button>`;
    return `<div class="lg-chips" role="group">${c('lg-quick', 'no_work', '🚫', 'chip_no_work')}${c('lg-quick', 'payment', '💵', 'chip_paid')}${c('lg-quick', 'kharchi', '🧾', 'chip_kharchi')}${c('lg-leave', '', '🚪', 'chip_leaving')}</div>`;
  }
  app.slots.homeTop.push(overdueAlert, chips);

  /* ---------- quick entry screen (no work / got paid / kharchi / advance) ---------- */
  function startQuick(type, engId) {
    state.ledger.quick = { type, amount: '', engagement_id: engId || currentId(), date: todayIso(), transcript: '', rec: false };
    app.go('quick');
  }
  app.startQuick = startQuick;

  app.screens.quick = () => {
    const q = state.ledger.quick;
    if (!q) return `<div class="empty"><div class="ic">🏠</div><button class="btn btn-primary" data-action="nav" data-to="home">${esc(T('home'))}</button></div>`;
    const needs = q.type !== 'no_work' && q.type !== 'told_to_leave';
    const act = activeItems();
    const sel = act.length > 1 ? `<div class="f"><label for="lq-eng">${esc(T('contractor'))}</label><select class="input" id="lq-eng">${act.map((i) => `<option value="${i.id}" ${String(i.id) === String(q.engagement_id) ? 'selected' : ''}>${esc(labelOf(i))}</option>`).join('')}</select></div>`
      : (act.length === 1 ? `<p class="lg-who">👷 ${esc(labelOf(act[0]))}</p>` : '');
    const amount = needs ? `<div class="f"><label for="lq-amount">${esc(T('amount'))}</label>
      <input class="input lg-amount" id="lq-amount" type="number" inputmode="numeric" min="0" value="${esc(q.amount)}" placeholder="0"></div>
      <button class="btn btn-ghost lg-mic ${q.rec ? 'rec' : ''}" data-action="lg-mic">${q.rec ? '⏹ ' + esc(T('stop')) : '🎤 ' + esc(T('say_amount'))}</button>
      ${q.type === 'deduction' ? `<div class="f"><label for="lq-reason">${esc(T('reason'))}</label><input class="input" id="lq-reason" value="${esc(q.reason || '')}"></div>` : ''}` : '';
    return `<h1>${ET_ICON[q.type]} ${esc(T('et_' + q.type))}</h1>
    <div class="card"><div class="edit-grid"><div class="f full">${sel}</div>${amount ? `<div class="f full">${amount}</div>` : ''}
    <div class="f full"><label for="lq-date">${esc(T('date'))}</label><input class="input" id="lq-date" type="date" value="${esc(q.date)}"></div></div></div>
    <div class="confirm-actions"><button class="btn btn-green" data-action="lg-save-quick">✓ ${esc(T('save'))}</button>
    <button class="btn btn-ghost" data-action="lg-cancel-quick">${esc(T('cancel'))}</button></div>`;
  };

  function readQuick() {
    const q = state.ledger.quick; if (!q) return;
    const v = (id) => { const e = $('#' + id); return e ? e.value : undefined; };
    if (v('lq-amount') !== undefined) q.amount = v('lq-amount');
    if (v('lq-eng')) q.engagement_id = Number(v('lq-eng'));
    if (v('lq-date')) q.date = v('lq-date');
    if (v('lq-reason') !== undefined) q.reason = v('lq-reason');
  }

  async function saveEntryWithHooks(entry) {
    for (const fn of app.hooks.beforeSave) { const out = await fn(entry); if (out === false) return null; if (out) entry = out; }
    const saved = await app.api.saveEntry(entry);
    await app.runHooks('afterSave', saved);
    return saved;
  }
  app.saveLedgerEntry = saveEntryWithHooks;

  Object.assign(app.actions, {
    'lg-quick'(el) { startQuick(el.dataset.type); },
    'lg-leave'() { openSettlement(currentId()); },
    'lg-cancel-quick'() { app.recorder.cancel && app.recorder.isBusy() && app.recorder.cancel(); state.ledger.quick = null; app.go('home'); },
    'lg-speak-overdue'(el) { const s = state.summary && state.summary.overdue; if (s && s.spoken) app.speak(s.spoken, lang(), el); },
    'lg-speak-eng'(el) { speakItem(el.dataset.id, el); },
    'lg-save-quick'(el) {
      app.guard(el, async () => {
        readQuick();
        const q = state.ledger.quick; if (!q) return;
        const needs = q.type !== 'no_work' && q.type !== 'told_to_leave';
        const amount = Number(q.amount);
        if (needs && !(amount > 0)) { app.toast(T('need_amount'), 'err'); return; }
        const entry = { worker_id: state.worker.id, entry_type: q.type, work_date: q.date, language: lang(), transcript: q.transcript || '' };
        if (q.engagement_id) entry.engagement_id = q.engagement_id;
        if (needs) entry.amount = amount;
        if (q.type === 'deduction' && q.reason) entry.reason = q.reason;
        const saved = await saveEntryWithHooks(entry);
        if (!saved) return;
        app.toast('✓ ' + T('saved'), 'ok', 2500);
        state.ledger.quick = null;
        await reload();
        app.go('home');
        const it = itemById(saved.engagement_id);
        if (it && it.spoken) app.speak(it.spoken, lang(), null, { quiet: true });
      });
    },
    'lg-mic'(el) {
      app.guard(el, async () => {
        const q = state.ledger.quick; if (!q) return;
        if (app.recorder.state() === 'recording') { await finishQuickMic(); return; }
        if (app.recorder.isBusy()) return;
        readQuick();
        try { await app.recorder.start({ onAuto: () => finishQuickMic() }); } catch (e) { app.toast(T('mic_denied'), 'err', 6000); return; }
        q.rec = true; app.render();
      });
    },
  });

  async function finishQuickMic() {
    const q = state.ledger.quick; if (!q || !q.rec) return;
    q.rec = false;
    const r = await app.recorder.stop();
    app.busyOverlay('transcribing');
    try {
      if (!r || r.ms < 500) { app.overlay(null); app.toast(T('too_short')); app.render(); return; }
      const out = await app.recorder.transcribe(r, state.lang);
      const text = (out && out.transcript || '').trim();
      if (text) {
        q.transcript = text;
        const res = await app.api.extract(state.worker.id, text, state.lang);
        const d = res.draft || {};
        const v = d.amount || d.amount_paid || d.advance;
        if (v) q.amount = String(v);
        if (d.reason && q.type === 'deduction') q.reason = d.reason;
      } else app.toast(T('empty_transcript'));
    } catch (e) {
      if (e instanceof app.ApiError && (e.status === 503 || e.code === 'key_not_set')) app.toast(T('key_missing'), '', 6000);
      else app.toast(app.errMsg(e), 'err');
    }
    app.overlay(null); app.render();
  }

  /* ---------- settlement: "before I leave this site" ---------- */
  function openSettlement(id) {
    if (!id) { app.toast(T('eng_none')); app.go('ledger'); return; }
    state.ledger.settle = { id, date: todayIso(), data: null, loading: true, received: '', done: false };
    app.go('settlement');
  }
  // public surface for other modules (the voice agent applies tool ui hints through this)
  app.ledger = {
    openSettlement,
    applyUi(ui) {
      if (ui && ui.go === 'settlement') { openSettlement(ui.engagement_id || currentId()); return true; }
      return false;
    },
  };
  app.openSettlement = openSettlement;

  async function loadSettlement(quiet) {
    const s = state.ledger.settle; if (!s || !state.worker) return;
    s.loading = true; if (!quiet) app.render();
    try {
      s.data = await app.api.get(`/workers/${state.worker.id}/engagements/${s.id}/settlement?end_date=${encodeURIComponent(s.date)}`);
      if (s.data && s.data.engagement.status !== 'active' && !s.touchedDate) s.date = s.data.end_date;
    } catch (e) { s.error = app.errMsg(e); }
    s.loading = false;
    if (state.screen === 'settlement') {
      app.render();
      if (s.data && !quiet && !s.spoken) { s.spoken = true; app.speak(s.data.spoken, lang(), $('#ls-hear'), { quiet: true }); }
    }
  }
  app.loaders.settlement = () => {
    const s = state.ledger.settle;
    if (!s) { const id = currentId(); if (!id) { app.go('ledger'); return; } state.ledger.settle = { id, date: todayIso(), data: null, loading: true, received: '', done: false }; }
    state.ledger.settle.spoken = false;
    if (!state.summary) app.loadData(false);
    loadSettlement();
  };

  function srow(ic, k, v, cls = '') { return `<div class="row ${cls}"><span class="ic" aria-hidden="true">${ic}</span><div class="grow"><div class="k">${esc(k)}</div><div class="v">${v}</div></div></div>`; }
  app.screens.settlement = () => {
    const s = state.ledger.settle;
    if (!s || (s.loading && !s.data)) return `<div class="center-load"><div class="spinner"></div><p>${esc(T('loading'))}</p></div>`;
    if (!s.data) return `<div class="err-box"><div class="ic">⚠️</div><p>${esc(s.error || T('error'))}</p><button class="btn btn-primary" data-action="lg-back-ledger">${esc(T('back'))}</button></div>`;
    const d = s.data, b = d.balance, eng = d.engagement;
    const who = nameOf(eng) || T('contractor');
    const od = d.overdue || {};
    const settled = eng.status !== 'active';
    const owed = Math.max(0, b.owed);
    const rows = srow('📅', T('days'), esc(num(b.days)))
      + srow('💰', T('earned'), esc(money(b.earned)))
      + srow('💵', T('paid'), esc(money(b.paid)), 'paid')
      + (b.advance ? srow('🪙', T('advance'), esc(money(b.advance))) : '')
      + (b.kharchi ? srow('🧾', T('kharchi'), esc(money(b.kharchi))) : '')
      + (b.deduction ? srow('✂️', T('deductions'), esc(money(b.deduction))) : '')
      + (b.withheld ? srow('🔒', T('withheld_l'), esc(money(b.withheld))) : '');
    const overdue = od.amount > 0 ? `<div class="lg-alert slim"><span class="ic" aria-hidden="true">⏰</span><div class="grow"><b>${esc(T('overdue_badge', { amt: money(od.amount) }))}</b><small>${esc(T('claim_until', { date: fmtDate(od.limitation_until, state.lang, { day: 'numeric', month: 'short', year: 'numeric' }) }))}</small></div></div>` : '';
    const clock = owed > 0 ? `<div class="lg-clock"><span class="ic" aria-hidden="true">⏳</span><div><b>${esc(T('pay_by', { date: fmtDate(d.pay_by, state.lang, { day: 'numeric', month: 'long', year: 'numeric' }) }))}</b><small>${esc(T('pay_clock'))}</small></div></div>` : '';
    const adv = d.advances && d.advances.outstanding > 0 ? `<div class="lg-note"><b>🪙 ${esc(T('adv_title'))}: ${esc(money(d.advances.outstanding))}</b><small>${esc(T('adv_ext'))} <em class="lg-verify">${esc(T('verify_cw'))}</em></small></div>` : '';
    const cert = `<div class="lg-note"><b>📜 ${esc(T('cert_title'))}</b><small>OSH Code s.56 <em class="lg-verify">${esc(T('verify_cw'))}</em></small></div>`;
    const actions = settled && s.done ? `<div class="lg-done">✓ ${esc(T('left_done'))}</div><button class="btn btn-primary" data-action="lg-back-ledger">${esc(T('ledger'))}</button>`
      : `<div class="f"><label for="ls-recv">${esc(T('received_now'))}</label><input class="input" id="ls-recv" type="number" inputmode="numeric" min="0" value="${esc(s.received)}" placeholder="0"></div>
      <div class="confirm-actions"><button class="btn btn-green" data-action="lg-settle-commit">✓ ${esc(T('record_leave'))}</button>
      ${eng.status === 'active' ? `<button class="btn btn-ghost" data-action="lg-told-leave">🚪 ${esc(T('et_told_to_leave'))}</button>` : ''}
      <button class="btn btn-ghost" data-action="lg-back-ledger">${esc(T('back'))}</button></div>`;
    return `<h1>🚪 ${esc(T('leaving_site'))}</h1>
    <div class="said-row"><button class="speak" id="ls-hear" data-action="lg-settle-speak" aria-label="${esc(T('hear'))}">🔊</button><div class="txt"><b>${esc(who)}</b>${eng.site_name && eng.contractor_name ? ' · ' + esc(eng.site_name) : ''}</div></div>
    <div class="lg-final"><span class="lbl">${esc(T('final_due'))}</span><span class="big">${esc(money(owed))}</span></div>
    ${overdue}${clock}
    <div class="card">${rows}<div class="f" style="margin-top:8px"><label for="ls-date">${esc(T('last_day'))}</label><input class="input" id="ls-date" type="date" value="${esc(s.date)}" ${s.done ? 'disabled' : ''}></div></div>
    ${adv}${cert}${actions}`;
  };

  app.hooks.afterRender.push((root) => {
    const dt = $('#ls-date', root);
    if (dt) dt.addEventListener('change', () => { const s = state.ledger.settle; if (s) { s.date = dt.value || todayIso(); s.touchedDate = true; s.spoken = true; loadSettlement(); } });
  });

  Object.assign(app.actions, {
    'lg-back-ledger'() { app.go('ledger'); },
    'lg-settle-speak'(el) { const s = state.ledger.settle; if (s && s.data) app.speak(s.data.spoken, lang(), el); },
    'lg-settle-commit'(el) {
      app.guard(el, async () => {
        const s = state.ledger.settle; if (!s) return;
        const r = $('#ls-recv'); if (r) s.received = r.value;
        const out = await app.api.post(`/workers/${state.worker.id}/engagements/${s.id}/settlement`, { end_date: s.date, received: Number(s.received) || 0, language: state.lang });
        s.data = out.settlement; s.done = true;
        app.toast('✓ ' + T('left_done'), 'ok', 3500);
        await reload();
        app.go('settlement');
        app.speak(out.settlement.spoken, lang(), null, { quiet: true });
      });
    },
    'lg-told-leave'(el) {
      app.guard(el, async () => {
        const s = state.ledger.settle; if (!s) return;
        const saved = await saveEntryWithHooks({ worker_id: state.worker.id, entry_type: 'told_to_leave', work_date: s.date, engagement_id: s.id, language: lang() });
        if (!saved) return;
        app.toast('✓ ' + T('saved'), 'ok', 2500);
        await reload();
        await loadSettlement();
      });
    },
  });

  /* ---------- engagement editor (contractor phone, owner, rate, wage period) ---------- */
  function editEngagement(id) {
    const it = id ? itemById(id) : null;
    state.ledger.edit = { id: id || null, f: { ...(it ? it.engagement : { wage_period: 'weekly', rate_unit: 'day' }) } };
    app.go('engagement');
  }
  app.editEngagement = editEngagement;

  app.screens.engagement = () => {
    const e = state.ledger.edit; if (!e) return `<div class="empty"><button class="btn btn-primary" data-action="lg-back-ledger">${esc(T('ledger'))}</button></div>`;
    const f = e.f;
    const inp = (id, label, type = 'text', extra = '', cls = '') => `<div class="f ${cls}"><label for="eg-${id}">${esc(label)}</label><input class="input" id="eg-${id}" type="${type}" ${extra} value="${esc(f[id] ?? '')}"></div>`;
    const sel = (id, label, opts) => `<div class="f"><label for="eg-${id}">${esc(label)}</label><select class="input" id="eg-${id}">${opts.map(([v, k]) => `<option value="${v}" ${f[id] === v ? 'selected' : ''}>${esc(T(k))}</option>`).join('')}</select></div>`;
    return `<h1>👷 ${esc(e.id ? T('eng_edit') : T('eng_add'))}</h1><div class="card"><div class="edit-grid">
    ${inp('contractor_name', T('contractor'), 'text', '', 'full')}${inp('site_name', T('site'), 'text', '', 'full')}
    ${inp('contractor_phone', T('phone'), 'tel', 'inputmode="tel"', 'full')}${inp('principal_employer', T('principal'), 'text', '', 'full')}${inp('site_address', T('address'), 'text', '', 'full')}
    ${inp('wage_rate', T('wage_rate'), 'number', 'inputmode="numeric" min="0"')}${sel('rate_unit', T('rate_unit'), [['day', 'rate_day'], ['piece', 'rate_piece']])}
    ${sel('wage_period', T('wage_period'), [['daily', 'p_daily'], ['weekly', 'p_weekly'], ['fortnightly', 'p_fortnightly'], ['monthly', 'p_monthly']])}
    ${inp('start_date', T('date'), 'date')}</div></div>
    <div class="confirm-actions"><button class="btn btn-green" data-action="lg-save-eng">✓ ${esc(T('save'))}</button><button class="btn btn-ghost" data-action="lg-back-ledger">${esc(T('cancel'))}</button></div>`;
  };

  Object.assign(app.actions, {
    'lg-edit-eng'(el) { editEngagement(el.dataset.id); },
    'lg-add-eng'() { editEngagement(null); },
    'lg-set-current'(el) {
      app.guard(el, async () => {
        await app.api.post(`/workers/${state.worker.id}/engagements/${el.dataset.id}/current`, {});
        await reload(); app.go('ledger');
        const it = itemById(el.dataset.id); if (it) app.toast('✓ ' + labelOf(it), 'ok', 2000);
      });
    },
    'lg-toggle'(el) { state.ledger.open[el.dataset.id] = !state.ledger.open[el.dataset.id]; app.render(); },
    'lg-open-settle'(el) { openSettlement(Number(el.dataset.id)); },
    'lg-save-eng'(el) {
      app.guard(el, async () => {
        const e = state.ledger.edit; if (!e) return;
        const g = (id) => { const x = $('#eg-' + id); return x ? x.value.trim() : ''; };
        const body = {};
        for (const k of ['contractor_name', 'site_name', 'contractor_phone', 'principal_employer', 'site_address', 'start_date']) body[k] = g(k) || null;
        body.wage_rate = g('wage_rate') === '' ? null : Number(g('wage_rate'));
        body.rate_unit = g('rate_unit') || 'day'; body.wage_period = g('wage_period') || 'weekly';
        if (e.id) await app.api.request(`/workers/${state.worker.id}/engagements/${e.id}`, { method: 'PATCH', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) });
        else await app.api.post(`/workers/${state.worker.id}/engagements`, body);
        state.ledger.edit = null;
        app.toast('✓ ' + T('saved'), 'ok', 2000);
        await reload(); app.go('ledger');
      });
    },
  });
}
