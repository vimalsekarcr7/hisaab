// Confirm screen: shows the extracted draft with its detected entry type (switchable), fields for
// that type, edit mode and save. Types: work, payment, advance, kharchi, deduction, withheld,
// piece_work, no_work, told_to_leave (see backend ledger.ENTRY_TYPES).
export function register(app) {
  const { state, esc, T, inr, num, fmtDate, $ } = app;
  const TYPES = ['work', 'payment', 'advance', 'kharchi', 'deduction', 'withheld', 'piece_work', 'no_work', 'told_to_leave'];
  const ICON = { work: '🧱', piece_work: '🧱', payment: '💵', advance: '🪙', kharchi: '🧾', deduction: '✂️', withheld: '🔒', no_work: '🚫', told_to_leave: '🚪' };
  const typeOf = (d) => (d && TYPES.includes(d.entry_type) ? d.entry_type : 'work');
  // which field holds the money for each type
  const MONEY_FIELD = { payment: 'amount_paid', advance: 'advance', kharchi: 'amount', deduction: 'amount', withheld: 'amount', piece_work: 'amount' };

  function rowHtml(ic, k, v, cls = '', missing = false) {
    return `<div class="row ${cls}"><span class="ic" aria-hidden="true">${ic}</span><div class="grow"><div class="k">${esc(k)}</div>
    ${missing ? `<div class="v missing">${esc(T('missing'))}</div>` : `<div class="v">${esc(v)}</div>`}</div></div>`;
  }
  const moneyOf = (d) => {
    const f = MONEY_FIELD[typeOf(d)];
    if (f && Number(d[f]) > 0) return Number(d[f]);
    return Number(d.amount) || Number(d.amount_paid) || Number(d.advance) || 0;
  };

  function typeSwitcher(cur) {
    return `<div class="ct-label">${esc(T('what_is_this'))}</div><div class="ct-types" role="radiogroup" aria-label="${esc(T('what_is_this'))}">${TYPES.map((t) => `<button class="ct-type ${t === cur ? 'on' : ''}" role="radio" aria-checked="${t === cur}" data-action="ct-type" data-t="${t}"><span class="ic" aria-hidden="true">${ICON[t]}</span><span>${esc(T('et_' + t))}</span></button>`).join('')}</div>`;
  }

  function readBack(d) {
    const t = typeOf(d);
    const who = d.contractor ? ' · ' + d.contractor : '';
    const amt = moneyOf(d);
    return `${T('et_' + t)}${amt ? ': ' + inr(amt) : ''}${who}`;
  }

  function fieldInputs(d, t) {
    const f = (id, label, type, val, cls = '', extra = '') => `<div class="f ${cls}"><label for="e-${id}">${esc(label)}</label><input class="input" id="e-${id}" type="${type}" ${extra} value="${esc(val ?? '')}"></div>`;
    const num_ = 'inputmode="decimal" min="0"';
    let h = f('work_date', T('date'), 'date', d.work_date, 'full') + f('contractor', T('contractor'), 'text', d.contractor, 'full') + f('site', T('site'), 'text', d.site, 'full');
    if (t === 'work') {
      h += f('start_time', T('start_time'), 'time', d.start_time) + f('end_time', T('end_time'), 'time', d.end_time)
        + f('hours', T('hours'), 'number', d.hours, 'full', 'inputmode="decimal" step="0.5" min="0" max="24"')
        + f('amount_paid', '💵 ' + T('paid'), 'number', d.amount_paid, '', 'inputmode="numeric" min="0"') + f('amount_pending', '⏳ ' + T('pending'), 'number', d.amount_pending, '', 'inputmode="numeric" min="0"')
        + f('advance', '🪙 ' + T('advance'), 'number', d.advance, 'full', 'inputmode="numeric" min="0"');
    } else if (t === 'payment') h += f('amount_paid', '💵 ' + T('amount'), 'number', d.amount_paid, 'full', num_);
    else if (t === 'advance') h += f('advance', '🪙 ' + T('amount'), 'number', d.advance, 'full', num_);
    else if (t === 'kharchi' || t === 'withheld') h += f('amount', ICON[t] + ' ' + T('amount'), 'number', d.amount, 'full', num_);
    else if (t === 'deduction') h += f('amount', '✂️ ' + T('amount'), 'number', d.amount, 'full', num_) + f('reason', T('reason'), 'text', d.reason, 'full');
    else if (t === 'piece_work') {
      h += f('units', T('units'), 'number', d.units, '', num_) + f('piece_unit', T('piece_unit'), 'text', d.piece_unit, '')
        + f('rate', T('rate'), 'number', d.rate, '', num_) + f('rate_basis', T('per_basis'), 'number', d.rate_basis, '', num_)
        + f('amount', '💰 ' + T('amount'), 'number', d.amount, 'full', num_) + f('amount_paid', '💵 ' + T('paid'), 'number', d.amount_paid, 'full', 'inputmode="numeric" min="0"');
    }
    return `<div class="edit-grid">${h}</div>`;
  }

  function viewRows(d, t, miss) {
    if (t === 'work') {
      const hrs = [d.start_time && d.end_time ? `${d.start_time}–${d.end_time}` : (d.start_time || d.end_time || ''), d.hours != null ? `${num(d.hours)} ${T('hours')}` : ''].filter(Boolean).join(' · ');
      return rowHtml('📅', T('date'), fmtDate(d.work_date, state.lang, { day: 'numeric', month: 'long', year: 'numeric' }), '', miss('work_date'))
        + rowHtml('📍', T('site'), d.site, '', miss('site') || !d.site)
        + rowHtml('👷', T('contractor'), d.contractor, '', miss('contractor') || !d.contractor)
        + rowHtml('🕗', T('hours'), hrs, '', !hrs)
        + rowHtml('💵', T('paid'), inr(d.amount_paid || 0), 'paid', miss('amount_paid'))
        + rowHtml('⏳', T('pending'), inr(d.amount_pending || 0), 'pend', miss('amount_pending'))
        + rowHtml('🪙', T('advance'), inr(d.advance || 0), '', false)
        + (Number(d.kharchi) > 0 ? rowHtml('🧾', T('kharchi'), inr(d.kharchi)) + `<p class="small muted">${esc(T('kharchi_also', { amt: inr(d.kharchi) }))}</p>` : '')
        + (d.notes ? rowHtml('📝', '', d.notes) : '')
        + `<div style="text-align:right"><button class="link-btn" data-action="edit">✏️ ${esc(T('edit'))}</button></div>`;
    }
    return '';
  }

  app.screens.confirm = () => {
    const d = state.draft, m = state.draftMeta;
    if (!d || !m) return `<div class="empty"><div class="ic">🎤</div><button class="btn btn-primary" data-action="nav" data-to="home">${esc(T('home'))}</button></div>`;
    const t = typeOf(d);
    const miss = (f) => (m.missing || []).includes(f) && (d[f] === null || d[f] === undefined || d[f] === '');
    const wage = m.wage;
    const warn = t === 'work' && wage && wage.underpaid ? `<div class="warn" role="alert"><span class="ic" aria-hidden="true">⚠️</span><div>${esc(T('underpaid', { amt: inr(wage.shortfall) }))}<small>${esc(T('underpaid_sub'))}${wage.min_daily_wage ? ' · ' + inr(wage.min_daily_wage) + '/8h' : ''}</small></div></div>` : '';
    const text = m.typeChanged ? readBack(d) : (m.confirmation_text || T('confirm_title'));
    const head = `<div class="said-row"><button class="speak" id="btn-replay" data-action="speak-confirm" aria-label="${esc(T('replay'))}">🔊</button><div class="txt">${esc(text)}</div></div>`;
    const said = m.transcript ? `<div class="said"><b>${esc(T('you_said'))}:</b> ${esc(m.transcript)}</div>` : '';
    let body;
    if (state.editing || t !== 'work') {
      body = fieldInputs(d, t);
      if (state.editing && t === 'work') body += `<button class="btn btn-ghost" style="margin-top:12px" data-action="edit-done">✔ ${esc(T('done_edit'))}</button>`;
    } else body = viewRows(d, t, miss);
    return `<h1>${esc(T('confirm_title'))}</h1>${head}${said}${typeSwitcher(t)}${warn}<div class="card">${body}</div>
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
    const has = (id) => g(id) !== undefined;
    for (const id of ['work_date', 'site', 'contractor', 'start_time', 'end_time', 'reason', 'piece_unit']) if (has(id)) d[id] = s(id);
    for (const id of ['hours', 'units', 'rate', 'rate_basis', 'amount']) if (has(id)) d[id] = n(id);
    for (const id of ['amount_paid', 'amount_pending', 'advance']) if (has(id)) d[id] = n(id) ?? 0;
    if (typeOf(d) === 'piece_work' && d.units > 0 && d.rate > 0) d.amount = Math.round(d.units / (d.rate_basis || 1) * d.rate * 100) / 100;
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
  app.hooks.beforeNav.push(() => { if (state.editing || (state.draft && state.screen === 'confirm')) readEdit(); });

  // does this draft record something? (mirrors backend ledger.entry_has_content)
  function hasData(d) {
    const t = typeOf(d);
    const pos = (k) => Number(d[k]) > 0;
    if (t === 'work') return pos('hours') || (d.start_time && d.end_time) || ['amount_paid', 'amount_pending', 'advance'].some(pos);
    if (t === 'payment') return pos('amount_paid');
    if (t === 'advance') return pos('advance');
    if (t === 'kharchi' || t === 'deduction' || t === 'withheld') return pos('amount');
    if (t === 'piece_work') return pos('amount') || (pos('units') && pos('rate'));
    return true;
  }

  function switchType(t) {
    const d = state.draft; if (!d) return;
    if ($('#e-site')) readEdit();
    const money = moneyOf(d);
    d.entry_type = t;
    if (t === 'work') { if (money && !Number(d.amount_paid) && !Number(d.amount_pending)) d.amount_paid = money; d.amount = null; }
    else if (t === 'no_work' || t === 'told_to_leave') { d.amount_paid = 0; d.amount_pending = 0; d.advance = 0; d.amount = null; }
    else {
      const keep = t === 'piece_work' ? d.amount_paid : 0;
      d.amount_paid = keep; d.amount_pending = 0; d.advance = 0; d.amount = null;
      d[MONEY_FIELD[t]] = money || null;
      if (t === 'piece_work') d.amount_paid = keep || 0;
    }
    state.draftMeta.typeChanged = true;
    state.draftMeta.missing = [];
    state.editing = false;
    app.render();
  }

  Object.assign(app.actions, {
    'speak-confirm'(el) {
      const m = state.draftMeta; if (!m) return;
      app.speak(m.typeChanged ? readBack(state.draft) : m.confirmation_text, m.language, el);
    },
    'ct-type'(el) { switchType(el.dataset.t); },
    edit() { state.editing = true; app.render(); },
    'edit-done'() { readEdit(); app.render(); },
    again() { app.stopSpeech(); state.draft = null; state.draftMeta = null; state.editing = false; app.go('home'); },
    save(el) {
      app.guard(el, async () => {
        if ($('#e-site')) readEdit();
        const d = state.draft, m = state.draftMeta; if (!d || !m) return;
        const t = typeOf(d);
        // Ledger is append-only: never save a row that records nothing.
        if (!hasData(d)) { app.toast(T(t === 'work' ? 'need_details' : 'need_amount'), 'err', 6000); state.editing = true; app.render(); return; }
        if (app.keypad && !(await app.keypad.confirmEntry(d))) return;   // voice-accuracy: large amounts are typed to confirm
        const g = await app.geo();
        const kharchi = t === 'work' ? Number(d.kharchi) || 0 : 0;
        let entry = { worker_id: state.worker.id, transcript: m.transcript, language: m.language, ...g, ...d, entry_type: t,
          amount_paid: d.amount_paid || 0, amount_pending: d.amount_pending || 0, advance: d.advance || 0 };
        delete entry.kharchi;
        for (const k of ['amount', 'units', 'rate', 'rate_basis', 'piece_unit', 'reason']) if (entry[k] == null || entry[k] === '') delete entry[k];
        for (const fn of app.hooks.beforeSave) {          // may add fields (audio_id, meta, entry_type...) or cancel
          const out = await fn(entry);
          if (out === false) return;
          if (out) entry = out;
        }
        const saved = await app.api.saveEntry(entry);
        if (kharchi > 0) {                                   // "8 ghante kaam, 200 kharchi": kharchi is its own entry
          await app.api.saveEntry({ worker_id: state.worker.id, entry_type: 'kharchi', amount: kharchi, work_date: d.work_date, contractor: d.contractor, site: d.site,
            engagement_id: saved.engagement_id, transcript: m.transcript, language: m.language });
        }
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
