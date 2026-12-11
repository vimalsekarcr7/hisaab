// Confirm screen: shows the extracted draft, edit mode, save.
export function register(app) {
  const { state, esc, T, inr, num, fmtDate, $ } = app;

  function rowHtml(ic, k, v, cls = '', missing = false) {
    return `<div class="row ${cls}"><span class="ic" aria-hidden="true">${ic}</span><div class="grow"><div class="k">${esc(k)}</div>
    ${missing ? `<div class="v missing">${esc(T('missing'))}</div>` : `<div class="v">${esc(v)}</div>`}</div></div>`;
  }

  app.screens.confirm = () => {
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
    ${app.slot('confirmExtras')}
    <div class="confirm-actions"><button class="btn btn-green" data-action="save" id="btn-save">✓ ${esc(T('save'))}</button>
    <button class="btn btn-red" data-action="again">🎤 ${esc(T('say_again'))}</button></div>
    <p class="muted small" style="text-align:center">${esc(T('location_note'))}</p>`;
  };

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
  app.readEdit = readEdit;
  app.hooks.beforeNav.push(() => { if (state.editing) readEdit(); });

  Object.assign(app.actions, {
    'speak-confirm'(el) { if (state.draftMeta) app.speak(state.draftMeta.confirmation_text, state.draftMeta.language, el); },
    edit() { state.editing = true; app.render(); },
    'edit-done'() { readEdit(); app.render(); },
    again() { app.stopSpeech(); state.draft = null; state.draftMeta = null; state.editing = false; app.go('home'); },
    save(el) {
      app.guard(el, async () => {
        if (state.editing) readEdit();
        const d = state.draft, m = state.draftMeta; if (!d || !m) return;
        // Ledger is append-only: never save a row with no hours, times or money.
        const hasData = Number(d.hours) > 0 || (d.start_time && d.end_time)
          || ['amount_paid', 'amount_pending', 'advance'].some((k) => Number(d[k]) > 0);
        if (!hasData) { app.toast(T('need_details'), 'err', 6000); state.editing = true; app.render(); return; }
        const g = await app.geo();
        let entry = { worker_id: state.worker.id, transcript: m.transcript, language: m.language, ...g, ...d,
          amount_paid: d.amount_paid || 0, amount_pending: d.amount_pending || 0, advance: d.advance || 0 };
        for (const fn of app.hooks.beforeSave) {          // may add fields (audio_id, meta, entry_type...) or cancel
          const out = await fn(entry);
          if (out === false) return;
          if (out) entry = out;
        }
        const saved = await app.api.saveEntry(entry);
        app.toast('✓ ' + T('saved'), 'ok', 2500);
        state.draft = null; state.draftMeta = null; state.summary = null; state.entries = null;
        await app.runHooks('afterSave', saved);
        app.go('home');
        await app.loadData(true);
        if (state.summary && state.screen === 'home' && state.summary.spoken_summary) app.speak(state.summary.spoken_summary, state.worker.language || state.lang, null, { quiet: true });
      });
    },
  });
}
