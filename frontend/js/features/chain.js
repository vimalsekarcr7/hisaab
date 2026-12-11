// chain: Feature module: contractor chain (who pays whom), "what was promised" at hiring, mukadam lump sums
// split per person, promised-vs-paid alerts on the ledger, and the calm rights screen (bonded-labour signs).
// Backend: routes/chain.py, chain.py. Attached through slots only (moreItems, ledgerTop, ledgerEntryExtras,
// complaintExtras) and two screens: 'chain' and 'bonded'.
import { STRINGS } from './chain-strings.js';

export function register(app) {
  const { state, esc, T, inr, num, $ } = app;
  app.addStrings(STRINGS);
  const S = state.chain = {
    data: null, wid: null, loading: false, error: null, sig: '',
    linkForm: null, termsForm: null, rec: false, heardNone: false,
    lump: { total: '', people: '', days: '1', payer: '', plan: null, shares: {}, error: '' },
    tellOpen: false, tell: [],
  };
  app.navScreens.add('bonded');

  const wid = () => state.worker && state.worker.id;
  const lang = () => state.lang;
  const discreet = () => !!(app.identity && app.identity.isDiscreet && app.identity.isDiscreet());
  const fail = (e) => { app.toast(app.errMsg(e), 'err'); };
  const send = (method, path, body, ms = 20000) => app.api.request(path, {
    method, headers: { 'Content-Type': 'application/json' }, body: body === undefined ? undefined : JSON.stringify(body),
  }, ms);
  const ROLES = ['principal_employer', 'contractor', 'sub_contractor', 'mukadam', 'other'];
  const HOWS = ['', 'cash', 'upi', 'lump', 'other'];
  const TERM_OPTS = ['', 'provided', 'deducted', 'worker'];
  const alertText = (a) => (a.texts && (a.texts[lang()] || a.texts['en-IN'])) || a.text || '';
  const SIGNS = ['advance_tied', 'documents_withheld', 'phone_withheld', 'not_free_to_leave', 'unpaid_long'];

  /* ---------- data ---------- */
  async function load(force) {
    if (!wid()) return;
    if (S.wid !== wid()) { S.data = null; S.sig = ''; S.linkForm = S.termsForm = null; S.lump.plan = null; }
    if (S.loading) return;
    S.loading = !S.data;
    const id = wid();
    try {
      const d = await app.api.get(`/workers/${id}/chain`);
      const sig = JSON.stringify([d.links, d.terms, d.alerts, d.red_flags && d.red_flags.active, d.lump_sums]);
      const changed = sig !== S.sig || S.wid !== id;
      S.data = d; S.wid = id; S.error = null; S.sig = sig;
      S.loading = false;
      if (changed && ['chain', 'ledger', 'complaint', 'bonded'].includes(state.screen)) app.render();
    } catch (e) { S.error = app.errMsg(e); S.loading = false; if (state.screen === 'chain') app.render(); }
  }
  app.loaders.chain = () => { load(true); };
  app.loaders.bonded = () => { load(true); };
  app.hooks.onScreen.push((name) => { if (['ledger', 'complaint'].includes(name)) load(false); });
  app.chain = { reload: () => load(true) };
  app.slots.moreItems.push({ id: 'chain', icon: '🔗', labelKey: 'ch_title', screen: 'chain' });

  /* ---------- helpers ---------- */
  const roleLbl = (r) => T('ch_role_' + (r || 'other'));
  const opt = (v, label, sel) => `<option value="${esc(v)}" ${String(sel == null ? '' : sel) === String(v) ? 'selected' : ''}>${esc(label)}</option>`;
  const field = (id, label, value, extra = '') => `<div class="f"><label for="${id}">${esc(label)}</label><input class="input" id="${id}" value="${esc(value == null ? '' : value)}" ${extra}></div>`;
  const numField = (id, label, value) => field(id, label, value, 'type="number" inputmode="numeric" min="0"');
  const sel = (id, label, options, value) => `<div class="f"><label for="${id}">${esc(label)}</label><select class="input" id="${id}">${options.map(([v, l]) => opt(v, l, value)).join('')}</select></div>`;
  const val = (id) => { const e = $('#' + id); return e ? e.value : undefined; };
  const numOrNull = (v) => (v === undefined || v === '' || v == null ? null : Number(v));

  /* ---------- alerts block (also on the ledger) ---------- */
  function alertsHtml(limit) {
    const d = S.data; if (!d) return '';
    const al = d.alerts || [];
    if (!al.length) return d.has_terms ? `<p class="small muted ch-ok">✓ ${esc(T('ch_a_ok'))}</p>` : '';
    return al.slice(0, limit || al.length).map((a) => `<div class="ch-alert" role="note">${esc(alertText(a))}</div>`).join('');
  }

  /* ---------- the chain list ---------- */
  function linkRow(r, i, n) {
    const meta = [r.phone && r.phone !== '-' ? r.phone : '', r.how_paid ? T('ch_how_' + r.how_paid) : ''].filter(Boolean).join(' · ');
    return `<div class="ch-link" data-link="${r.id}">
      <span class="ch-pos" aria-hidden="true">${i + 1}</span>
      <div class="grow"><b class="ch-name">${esc(r.name)}</b>${r.is_demo ? ' <span class="pill o">demo</span>' : ''}
        <div class="small muted">${esc(roleLbl(r.role))}${meta ? ' · ' + esc(meta) : ''}</div></div>
      <div class="ch-btns">
        ${i > 0 ? `<button class="ch-ic" data-action="ch-move" data-id="${r.id}" data-dir="-1" aria-label="${esc(T('ch_up'))}">▲</button>` : ''}
        ${i < n - 1 ? `<button class="ch-ic" data-action="ch-move" data-id="${r.id}" data-dir="1" aria-label="${esc(T('ch_down'))}">▼</button>` : ''}
        <button class="ch-ic" data-action="ch-link-edit" data-id="${r.id}" aria-label="${esc(T('ch_edit_link'))}">✏️</button>
        <button class="ch-ic" data-action="ch-link-del" data-id="${r.id}" aria-label="${esc(T('ch_remove'))}">🗑</button>
      </div></div>`;
  }
  function linkForm() {
    const f = S.linkForm; if (!f) return '';
    return `<div class="card ch-form"><h2>${esc(f.id ? T('ch_edit_link') : T('ch_add_link'))}</h2><div class="edit-grid">
      ${field('ch-f-name', T('ch_name'), f.name, 'maxlength="80"')}
      ${sel('ch-f-role', T('ch_role'), ROLES.map((r) => [r, roleLbl(r)]), f.role || 'contractor')}
      ${field('ch-f-phone', T('ch_phone'), f.phoneRaw || '', 'inputmode="tel" maxlength="20"')}
      ${sel('ch-f-how', T('ch_how'), HOWS.map((h) => [h, h ? T('ch_how_' + h) : T('ch_none')]), f.how_paid || '')}
      </div><div class="confirm-actions"><button class="btn btn-green" data-action="ch-link-save">✓ ${esc(T('ch_save'))}</button>
      <button class="btn btn-ghost" data-action="ch-link-cancel">${esc(T('ch_cancel'))}</button></div></div>`;
  }

  /* ---------- promised terms ---------- */
  function termRows(t) {
    const rows = [];
    const add = (k, v) => { if (v) rows.push(`<div class="ch-kv"><span class="small muted">${esc(k)}</span><b>${v}</b></div>`); };
    add(T('ch_t_village') + ' / ' + T('ch_t_district') + ' / ' + T('ch_t_state'), esc(t.place || ''));
    add(T('ch_t_rec'), esc([t.recruiter_name, t.recruiter_role ? roleLbl(t.recruiter_role) : ''].filter(Boolean).join(' · ')));
    add(T('ch_t_rate'), t.promised_rate != null ? `${inr(t.promised_rate)} ${t.rate_unit === 'month' ? '/ ' + T('ch_per_monthly') : ''}` : '');
    add(T('ch_t_adv'), t.advance_amount != null ? esc(inr(t.advance_amount) + (t.repay_terms ? ' · ' + T('ch_rep_' + t.repay_terms) : '')) : '');
    ['food', 'room', 'travel'].forEach((k) => add(T('ch_lbl_' + k), t[k] ? esc(T('ch_f_' + t[k]) + (k === 'food' && t.food_deduction ? ' ' + inr(t.food_deduction) : '')) : ''));
    add(T('ch_t_days'), t.expected_days ? esc(String(t.expected_days)) : '');
    add(T('ch_t_period'), t.pay_period ? esc(T('ch_per_' + t.pay_period)) : '');
    return rows.join('');
  }
  function termsForm() {
    const f = S.termsForm; if (!f) return '';
    const o = (k) => TERM_OPTS.map((v) => [v, v ? T('ch_f_' + v) : T('ch_none')]);
    return `<div class="card ch-form"><h2>${esc(T('ch_edit_terms'))}</h2>
      <button class="btn btn-ghost ch-mic ${S.rec ? 'rec' : ''}" data-action="ch-mic">${S.rec ? '⏹ ' + esc(T('ch_stop')) : '🎤 ' + esc(T('ch_say'))}</button>
      <p class="small muted">${esc(S.heardNone ? T('ch_heard_none') : T('ch_say_hint'))}</p>
      <div class="edit-grid">
        ${field('ch-t-village', T('ch_t_village'), f.source_village)}${field('ch-t-district', T('ch_t_district'), f.source_district)}
        ${field('ch-t-state', T('ch_t_state'), f.source_state)}${field('ch-t-rec', T('ch_t_rec'), f.recruiter_name)}
        ${numField('ch-t-rate', T('ch_t_rate'), f.promised_rate)}${numField('ch-t-adv', T('ch_t_adv'), f.advance_amount)}
        ${sel('ch-t-repay', T('ch_t_repay'), [['', T('ch_none')], ['from_wages', T('ch_rep_from_wages')], ['cash', T('ch_rep_cash')]], f.repay_terms || '')}
        ${sel('ch-t-food', T('ch_lbl_food'), o(), f.food || '')}${numField('ch-t-foodded', T('ch_t_food_ded'), f.food_deduction)}
        ${sel('ch-t-room', T('ch_lbl_room'), o(), f.room || '')}${sel('ch-t-travel', T('ch_lbl_travel'), o(), f.travel || '')}
        ${numField('ch-t-days', T('ch_t_days'), f.expected_days)}
        ${sel('ch-t-period', T('ch_t_period'), [['', T('ch_none')], ['daily', T('ch_per_daily')], ['weekly', T('ch_per_weekly')], ['fortnightly', T('ch_per_fortnightly')], ['monthly', T('ch_per_monthly')]], f.pay_period || '')}
      </div><div class="confirm-actions"><button class="btn btn-green" data-action="ch-terms-save">✓ ${esc(T('ch_save'))}</button>
      <button class="btn btn-ghost" data-action="ch-terms-cancel">${esc(T('ch_cancel'))}</button></div></div>`;
  }
  function readTerms() {
    const f = S.termsForm; if (!f) return;
    const map = { source_village: 'ch-t-village', source_district: 'ch-t-district', source_state: 'ch-t-state', recruiter_name: 'ch-t-rec',
      promised_rate: 'ch-t-rate', advance_amount: 'ch-t-adv', repay_terms: 'ch-t-repay', food: 'ch-t-food', food_deduction: 'ch-t-foodded',
      room: 'ch-t-room', travel: 'ch-t-travel', expected_days: 'ch-t-days', pay_period: 'ch-t-period' };
    for (const k of Object.keys(map)) { const v = val(map[k]); if (v !== undefined) f[k] = v; }
  }
  function termsBody() {
    const out = {};
    const f = S.termsForm || {};
    for (const k of ['source_village', 'source_district', 'source_state', 'recruiter_name', 'repay_terms', 'food', 'room', 'travel', 'pay_period']) if (f[k]) out[k] = String(f[k]).trim();
    for (const k of ['promised_rate', 'advance_amount', 'food_deduction', 'expected_days']) { const n = numOrNull(f[k]); if (n != null && !Number.isNaN(n)) out[k] = n; }
    if (f.recruiter_role) out.recruiter_role = f.recruiter_role;
    if (f.rate_unit) out.rate_unit = f.rate_unit;
    if (f.hired_on) out.hired_on = f.hired_on;
    if (f.transcript) out.transcript = f.transcript;
    return out;
  }

  /* ---------- lump sum ---------- */
  function lumpHtml() {
    const L = S.lump, d = S.data;
    const plan = L.plan;
    let split = '';
    if (plan) {
      const rows = plan.persons.map((p) => `<div class="ch-share"><label for="ch-sh-${esc(p.key)}">${esc(p.is_me ? T('tm_me') : p.name)}</label>
        <input class="input" id="ch-sh-${esc(p.key)}" type="number" inputmode="numeric" min="0" value="${esc(L.shares[p.key] != null ? L.shares[p.key] : p.total)}"></div>`).join('');
      const un = plan.unnamed ? `<p class="small muted">${esc(T('ch_l_unnamed', { n: plan.unnamed }))}: ${inr(plan.unnamed_total)}<br>${esc(T('ch_l_team_hint'))}</p>` : '';
      const sh = plan.shortfall_each > 0 ? `<div class="ch-alert" role="note">${esc(T('ch_l_each_short', { each: num(plan.shortfall_each) }))}</div>` : '';
      split = `<div class="ch-split">${rows}</div>${un}${sh}<p class="small muted">${esc(T('ch_l_edit'))}</p>
        <button class="btn btn-green" data-action="ch-lump-save">✓ ${esc(T('ch_l_save'))}</button>`;
    }
    const recent = (d && d.lump_sums || []).slice(-3).reverse().map((x) => `<div class="small ch-recent">🔗 ${esc(x.work_date)} · ${esc(T('ch_l_row', { payer: x.payer || '', total: num(x.total), n: x.people }))}</div>`).join('');
    return `<div class="card ch-card"><h2>🧱 ${esc(T('ch_sec_lump'))}</h2><p class="small muted">${esc(T('ch_lump_hint'))}</p>
      <div class="edit-grid">${numField('ch-l-total', T('ch_l_total'), L.total)}${numField('ch-l-people', T('ch_l_people'), L.people)}
      ${numField('ch-l-days', T('ch_l_days'), L.days)}${field('ch-l-payer', T('ch_l_payer'), L.payer, 'maxlength="80"')}</div>
      ${L.error ? `<p class="banner err" role="alert">${esc(L.error)}</p>` : ''}
      <button class="btn btn-ghost" data-action="ch-lump-split">${esc(T('ch_l_split'))}</button>${split}
      ${recent ? `<h3 class="ch-h3">${esc(T('ch_l_recent'))}</h3>${recent}` : ''}</div>`;
  }
  function readLump() {
    const L = S.lump;
    for (const [k, id] of [['total', 'ch-l-total'], ['people', 'ch-l-people'], ['days', 'ch-l-days'], ['payer', 'ch-l-payer']]) { const v = val(id); if (v !== undefined) L[k] = v; }
    if (L.plan) for (const p of L.plan.persons) { const v = val('ch-sh-' + p.key); if (v !== undefined && v !== '') L.shares[p.key] = Number(v); }
  }
  const lumpBody = () => {
    const L = S.lump;
    const body = { total: Number(L.total) || 0, people: Number(L.people) || 0, days: Number(L.days) || 1, payer: (L.payer || '').trim() || null };
    if (L.plan) {
      const changed = L.plan.persons.some((p) => L.shares[p.key] != null && Number(L.shares[p.key]) !== Number(p.total));
      if (changed) body.shares = Object.fromEntries(L.plan.persons.map((p) => [p.key, Number(L.shares[p.key] != null ? L.shares[p.key] : p.total)]));
    }
    return body;
  };

  /* ---------- the screen ---------- */
  app.screens.chain = () => {
    if (S.loading && !S.data) return `<div class="center-load"><div class="spinner"></div></div>`;
    if (!S.data) return `<h1>🔗 ${esc(T('ch_title'))}</h1><p class="banner err">${esc(S.error || T('error'))}</p>`;
    const d = S.data, links = d.links || [];
    const rights = d.red_flags && d.red_flags.active && !discreet()
      ? `<div class="card ch-rights"><b>${esc(T('ch_b_card'))}</b><button class="btn btn-ghost" data-action="nav" data-to="bonded">${esc(T('ch_b_card_btn'))}</button></div>` : '';
    const terms = d.terms ? `<div class="ch-terms">${termRows(d.terms)}</div><p class="small muted">${esc(T('ch_terms_hint'))}</p>` : `<p class="muted">${esc(T('ch_terms_empty'))}</p>`;
    const al = alertsHtml();
    return `<h1>🔗 ${esc(T('ch_title'))}</h1><p class="muted">${esc(T('ch_intro'))}</p>${rights}
      ${al ? `<div class="card ch-card"><h2>⚖️ ${esc(T('ch_sec_alerts'))}</h2>${al}</div>` : ''}
      <div class="card ch-card"><h2>${esc(T('ch_sec_chain'))}</h2><p class="small muted">${esc(T('ch_chain_hint'))}</p>
        ${links.length ? links.map((r, i) => linkRow(r, i, links.length)).join('') : `<p class="muted">${esc(T('ch_chain_empty'))}</p>`}
        ${S.linkForm ? '' : `<button class="btn btn-primary" data-action="ch-link-add">➕ ${esc(T('ch_add_link'))}</button>`}</div>
      ${linkForm()}
      <div class="card ch-card"><h2>📜 ${esc(T('ch_sec_terms'))}</h2>${terms}
        ${S.termsForm ? '' : `<button class="btn btn-ghost" data-action="ch-terms-edit">✏️ ${esc(T('ch_edit_terms'))}</button>`}</div>
      ${termsForm()}${lumpHtml()}`;
  };

  /* ---------- rights screen: calm, never alarming; neutral look in discreet mode ---------- */
  app.screens.bonded = () => {
    if (S.loading && !S.data) return `<div class="center-load"><div class="spinner"></div></div>`;
    const quiet = discreet();
    const rf = (S.data && S.data.red_flags) || { signals: [] };
    const told = !quiet && rf.signals && rf.signals.length
      ? `<div class="card ch-card"><h2>${esc(T('ch_b_told'))}</h2><ul class="ch-list">${rf.signals.map((s) => `<li>${esc(T('ch_sg_' + s))}</li>`).join('')}</ul>
         <button class="link-btn" data-action="ch-b-clear">${esc(T('ch_b_clear'))}</button></div>` : '';
    const tell = S.tellOpen && !quiet ? `<div class="card ch-card"><p class="small muted">${esc(T('ch_b_tell_hint'))}</p>
      ${SIGNS.map((s) => `<label class="ch-check"><input type="checkbox" data-action="ch-b-sign" data-sign="${s}" ${S.tell.includes(s) ? 'checked' : ''}> <span>${esc(T('ch_sg_' + s))}</span></label>`).join('')}
      <button class="btn btn-green" data-action="ch-b-save">✓ ${esc(T('ch_save'))}</button></div>` : '';
    return `<div class="ch-bonded ${quiet ? 'ch-quiet' : ''}"><h1>${quiet ? '' : '🤝 '}${esc(quiet ? T('ch_b_title_d') : T('ch_b_title'))}</h1>
      ${quiet ? '' : `<p class="ch-lead">${esc(T('ch_b_lead'))}</p>`}${told}
      <div class="card ch-card"><h2>${esc(T('ch_b_h'))}</h2><ul class="ch-list"><li>${esc(T('ch_b_1'))}</li><li>${esc(T('ch_b_2'))}</li><li>${esc(T('ch_b_3'))}</li><li>${esc(T('ch_b_4'))}</li></ul>
      <p class="small muted">${esc(T('ch_b_law'))}</p></div>
      <button class="btn btn-green" data-action="nav" data-to="help">🤝 ${esc(T('ch_b_help'))}</button>
      ${quiet ? '' : `<div style="height:10px"></div><button class="btn btn-ghost" data-action="ch-b-tell">${esc(T('ch_b_tell'))}</button>`}${tell}</div>`;
  };

  /* ---------- actions ---------- */
  async function afterChange(msg) { await load(true); if (msg) app.toast(msg, 'ok', 2200); }

  Object.assign(app.actions, {
    'ch-link-add'() { S.linkForm = { id: null, name: '', role: S.data && S.data.links.length ? 'mukadam' : 'contractor' }; app.render(); const e = $('#ch-f-name'); if (e) e.focus(); },
    'ch-link-edit'(el) {
      const r = (S.data.links || []).find((x) => String(x.id) === el.dataset.id); if (!r) return;
      S.linkForm = { id: r.id, name: r.name, role: r.role, how_paid: r.how_paid || '', phone: r.phone, phoneRaw: '' }; app.render();
    },
    'ch-link-cancel'() { S.linkForm = null; app.render(); },
    'ch-link-save'(el) {
      const f = S.linkForm; if (!f) return;
      const name = (val('ch-f-name') || '').trim();
      if (!name) { app.toast(T('ch_need_name'), 'err'); return; }
      const body = { name, role: val('ch-f-role') || 'contractor', how_paid: val('ch-f-how') || null };
      const ph = (val('ch-f-phone') || '').trim(); if (ph) body.phone = ph;
      app.guard(el, async () => {
        if (f.id) await send('PATCH', `/workers/${wid()}/chain/links/${f.id}`, body); else await app.api.post(`/workers/${wid()}/chain/links`, body);
        S.linkForm = null; await afterChange(T('ch_saved'));
      });
    },
    'ch-link-del'(el) {
      const r = (S.data.links || []).find((x) => String(x.id) === el.dataset.id); if (!r) return;
      if (!window.confirm(T('ch_remove_q', { name: r.name }))) return;
      app.guard(el, async () => { await send('DELETE', `/workers/${wid()}/chain/links/${r.id}`); await afterChange(); });
    },
    'ch-move'(el) {
      const links = S.data.links, i = links.findIndex((x) => String(x.id) === el.dataset.id), j = i + Number(el.dataset.dir);
      if (i < 0 || j < 0 || j >= links.length) return;
      app.guard(el, async () => { await send('PATCH', `/workers/${wid()}/chain/links/${links[i].id}`, { position: links[j].position }); await afterChange(); });
    },
    'ch-terms-edit'() {
      const t = (S.data && S.data.terms) || {};
      S.termsForm = { ...t, promised_rate: t.promised_rate, advance_amount: t.advance_amount }; S.heardNone = false; app.render();
    },
    'ch-terms-cancel'() { if (S.rec) { app.recorder.cancel && app.recorder.cancel(); S.rec = false; } S.termsForm = null; app.render(); },
    'ch-terms-save'(el) {
      readTerms();
      const body = termsBody();
      app.guard(el, async () => {
        await send('PUT', `/workers/${wid()}/chain/terms`, body);
        S.termsForm = null; await afterChange(T('ch_saved'));
      });
    },
    'ch-mic'(el) {
      app.guard(el, async () => {
        if (app.recorder.state() === 'recording') { await finishMic(); return; }
        if (app.recorder.isBusy()) return;
        readTerms();
        try { await app.recorder.start({ onAuto: () => finishMic() }); } catch (e) { app.toast(T('mic_denied'), 'err', 6000); return; }
        S.rec = true; app.render();
      });
    },
    'ch-lump-split'(el) {
      readLump(); S.lump.error = '';
      app.guard(el, async () => {
        try {
          const r = await app.api.post(`/workers/${wid()}/chain/lumpsum/preview`, { ...lumpBody(), shares: undefined });
          S.lump.plan = r.plan; S.lump.shares = {};
        } catch (e) { S.lump.plan = null; S.lump.error = app.errMsg(e); }
        app.render();
      });
    },
    'ch-lump-save'(el) {
      readLump();
      app.guard(el, async () => {
        try {
          await app.api.post(`/workers/${wid()}/chain/lumpsum`, lumpBody());
          S.lump = { total: '', people: '', days: '1', payer: S.lump.payer, plan: null, shares: {}, error: '' };
          if (app.loadData) await app.loadData(true);
          await afterChange(T('ch_saved'));
        } catch (e) { S.lump.error = app.errMsg(e); app.render(); }
      });
    },
    'ch-b-tell'() { S.tellOpen = !S.tellOpen; S.tell = ((S.data && S.data.red_flags && S.data.red_flags.signals) || []).slice(); app.render(); },
    'ch-b-sign'(el) { const s = el.dataset.sign; S.tell = el.checked ? [...new Set([...S.tell, s])] : S.tell.filter((x) => x !== s); },
    'ch-b-save'(el) {
      app.guard(el, async () => { await app.api.post(`/workers/${wid()}/chain/red-flags`, { signals: S.tell }); S.tellOpen = false; await afterChange(T('ch_saved')); });
    },
    'ch-b-clear'(el) {
      app.guard(el, async () => { await app.api.post(`/workers/${wid()}/chain/red-flags`, { clear: true }); await afterChange(); });
    },
  });

  async function finishMic() {
    if (!S.rec) return;
    S.rec = false;
    const r = await app.recorder.stop();
    app.busyOverlay('transcribing');
    try {
      if (!r || r.ms < 500) { app.overlay(null); app.toast(T('too_short')); app.render(); return; }
      const out = await app.recorder.transcribe(r, state.lang, wid());
      const text = (out && out.transcript || '').trim();
      if (!text) app.toast(T('empty_transcript'));
      else {
        const p = await app.api.post(`/workers/${wid()}/chain/terms/parse`, { transcript: text });
        if (S.termsForm && p.fields && Object.keys(p.fields).length) { Object.assign(S.termsForm, p.fields, { transcript: text }); S.heardNone = false; }
        else S.heardNone = true;
      }
    } catch (e) { fail(e); }
    app.overlay(null); app.render();
  }

  /* ---------- ledger: promised vs paid, and the lump-sum / terms rows ---------- */
  app.slots.ledgerTop.push(() => {
    const d = S.data;
    if (!d || S.wid !== wid() || !(d.alerts || []).length) return '';
    return `<div class="card ch-ledger"><div class="ch-top"><h2 class="grow">⚖️ ${esc(T('ch_lg_title'))}</h2><button class="link-btn" data-action="nav" data-to="chain">${esc(T('ch_lg_open'))} ›</button></div>${alertsHtml(2)}</div>`;
  });
  app.slots.ledgerEntryExtras.push((e) => {
    const m = e && e.meta;
    if (m && m.lump) return `<div class="ch-entry small">🔗 ${esc(T('ch_entry_lump', { payer: m.lump.payer || '', total: num(m.lump.total), n: m.lump.people }))}</div>`;
    if (m && m.hiring_terms) return `<div class="ch-entry small">📜 ${esc(T('ch_entry_terms'))}</div>`;
    return '';
  });

  /* ---------- complaint: a way to the chain screen (the section itself is added by the server) ---------- */
  app.slots.complaintExtras.push(() => {
    const d = S.data;
    const bonded = d && S.wid === wid() && d.red_flags && d.red_flags.active && !discreet()
      ? `<button class="btn btn-ghost ch-claim-btn" data-action="nav" data-to="bonded">🤝 ${esc(T('ch_b_card'))}</button>` : '';
    return `<div style="height:10px"></div><button class="btn btn-ghost ch-claim-btn" data-action="nav" data-to="chain">🔗 ${esc(T('ch_open'))}</button>${bonded}`;
  });

  // forget cached data when the worker changes
  app.hooks.afterRender.push(() => { if (S.data && S.wid !== wid()) { S.data = null; S.sig = ''; } });
}
