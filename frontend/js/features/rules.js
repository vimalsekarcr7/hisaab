// Feature module: wage-rule checks. Overtime, suspicious deductions, piece-rate counting, equal pay
// and the "rates last updated" note. Everything shown here is an estimate computed by the backend
// (backend/app/rules.py) next to the existing figures; nothing changes a balance or an entry.
// Slots used: confirmExtras, ledgerTop, ledgerEntryExtras, moreItems. Screen: rules.
import { STRINGS, SKILLS } from './rules-strings.js';

export function register(app) {
  const { state, esc, T, inr, num, $ } = app;
  app.addStrings(STRINGS);
  try {   // own stylesheet, linked from here so no shared HTML file changes
    if (!document.querySelector('link[data-rules-css]')) {
      const l = document.createElement('link'); l.rel = 'stylesheet'; l.href = 'css/features/rules.css'; l.setAttribute('data-rules-css', '1');
      document.head.appendChild(l);
    }
  } catch (e) { /* ignore */ }

  const R = state.rules = { data: null, loading: false, draftKey: null, draft: null, form: { mine: '', theirs: '', rate: '', unit: '', item: '' }, busy: false };
  const wid = () => state.worker && state.worker.id;
  const lang = () => state.lang;

  /* ---------- data ---------- */
  async function load(rerender = true) {
    if (!wid() || R.loading) return;
    R.loading = true;
    try {
      R.data = await app.api.get(`/workers/${wid()}/rules?lang=${encodeURIComponent(lang())}`);
    } catch (e) { R.data = R.data || null; }
    R.loading = false;
    if (rerender && ['ledger', 'rules'].includes(state.screen)) app.render();
  }
  app.hooks.onScreen.push((name) => { if (name === 'rules') load(); });
  app.hooks.afterData.push((name) => { if (name === 'ledger') load(); });
  app.hooks.afterSave.push(async () => { R.data = null; R.draftKey = null; });

  /* ---------- confirm screen: one calm line + deduction warnings ---------- */
  const draftKey = () => {
    const d = state.draft; if (!d || state.screen !== 'confirm') return null;
    return JSON.stringify([d.entry_type, d.work_date, d.hours, d.amount_paid, d.amount_pending, d.amount, d.reason, lang()]);
  };
  async function checkDraft() {
    const key = draftKey(); if (!key || key === R.draftKey || !wid()) return;
    R.draftKey = key;
    try {
      const d = state.draft;
      const out = await app.api.post('/rules/check', { worker_id: wid(), draft: { ...d, entry_type: d.entry_type || 'work' }, lang: lang() });
      if (R.draftKey === key) { R.draft = out; if (state.screen === 'confirm') app.render(); }
    } catch (e) { R.draft = null; }
  }
  app.hooks.afterRender.push(() => { if (state.screen === 'confirm') checkDraft(); });
  app.hooks.onScreen.push((name) => { if (name === 'confirm') { R.draftKey = null; R.draft = null; } });

  const underpaid = () => { const w = state.draftMeta && state.draftMeta.wage; return !!(w && w.underpaid); };
  function confirmBlock() {
    const c = R.draft; if (!c || state.screen !== 'confirm') return '';
    const lines = (c.lines || []).map((l) => `<div class="rl-line ${l.kind === 'deduction' ? 'rl-warn' : 'rl-info'}" role="${l.kind === 'deduction' ? 'alert' : 'note'}"><span class="ic" aria-hidden="true">${l.kind === 'deduction' ? '✂️' : '⏱️'}</span><span>${esc(l.text)}</span></div>`).join('');
    const rate = underpaid() && c.rate && c.rate.text ? `<p class="rl-note small muted">${esc(c.rate.text)}${c.rate.verified === false ? ' · ' + esc(T('rl_verify')) : ''}</p>` : '';
    if (!lines && !rate) return '';
    return `<div class="rl-block">${lines}${rate}</div>`;
  }
  app.slots.confirmExtras.push(confirmBlock);

  /* ---------- ledger: totals on top, flags on rows ---------- */
  function ledgerBlock() {
    const a = R.data; if (!a) return '';
    const parts = [];
    const ot = a.overtime;
    if (ot && ot.total_owed_estimate > 0) parts.push(`<div class="rl-line rl-info"><span class="ic" aria-hidden="true">⏱️</span><span><b>${esc(T('rl_ot_total'))}: ${inr(ot.total_owed_estimate)}</b><small>${esc(T('rl_ot_hours', { h: num(ot.total_ot_hours) }))}</small></span></div>`);
    if (a.deduction_flag_count > 0) parts.push(`<div class="rl-line rl-warn"><span class="ic" aria-hidden="true">✂️</span><span>${esc(T('rl_ledger_flags', { n: a.deduction_flag_count }))}</span></div>`);
    if (a.measurement_at_stake > 0) parts.push(`<div class="rl-line rl-warn"><span class="ic" aria-hidden="true">📏</span><span>${esc(T('rl_meas_stake', { amt: inr(a.measurement_at_stake) }))}</span></div>`);
    for (const f of (a.equal_pay || [])) parts.push(`<div class="rl-line rl-warn"><span class="ic" aria-hidden="true">⚖️</span><span>${esc(f.text)}</span></div>`);
    const anyShort = (state.entries || []).some((e) => Number(e.shortfall) > 0);
    if (anyShort && a.rate) parts.push(`<p class="rl-note small muted">${esc(a.rate.text)}${a.rate.verified === false ? ' · ' + esc(T('rl_verify')) : ''}</p>`);
    parts.push(`<button class="rl-link" data-action="rl-open">${esc(T('rl_title'))} ›</button>`);
    return `<div class="rl-block">${parts.join('')}</div>`;
  }
  app.slots.ledgerTop.push(ledgerBlock);
  app.slots.ledgerEntryExtras.push((e) => {
    const a = R.data; if (!a || !e) return '';
    const out = [];
    const ot = a.overtime && a.overtime.entries[String(e.id)];
    if (ot) out.push(`<div class="rl-row rl-info">⏱️ ${esc(ot.text)}</div>`);
    for (const f of (a.deductions[String(e.id)] || [])) out.push(`<div class="rl-row rl-warn">✂️ ${esc(f.text)}</div>`);
    return out.join('');
  });

  /* ---------- the "check my pay" screen ---------- */
  app.screens.rules = () => {
    const a = R.data;
    if (!a) return `<h1>🧮 ${esc(T('rl_title'))}</h1><div class="center-load"><div class="spinner"></div></div>`;
    const ot = a.overtime;
    const otBox = ot.total_owed_estimate > 0
      ? `<div class="rl-big">${inr(ot.total_owed_estimate)}</div><p class="small muted">${esc(T('rl_ot_hours', { h: num(ot.total_ot_hours) }))} · ${esc(ot.note)}</p>${ot.verify ? `<p class="small rl-verify">${esc(T('rl_verify'))}</p>` : ''}`
      : `<p class="muted">${esc(T('rl_ot_none'))}</p>`;
    const dedFlags = Object.values(a.deductions || {}).flat();
    const dedBox = dedFlags.length ? dedFlags.map((f) => `<div class="rl-line rl-warn"><span class="ic" aria-hidden="true">✂️</span><span>${esc(f.text)}</span></div>`).join('') : `<p class="muted">${esc(T('rl_ded_none'))}</p>`;
    const f = R.form;
    const meas = (a.measurements || []).slice(0, 5).map((m) => `<div class="rl-line ${m.flag ? 'rl-warn' : 'rl-ok'}"><span class="ic" aria-hidden="true">📏</span><span>${esc(m.flag ? m.text : T('rl_meas_match'))}${m.evidence_id ? ' 📷' : ''}</span></div>`).join('');
    const inp = (id, label, val, mode = 'decimal') => `<div class="f"><label for="rl-${id}">${esc(label)}</label><input class="input" id="rl-${id}" data-rl="${id}" inputmode="${mode}" value="${esc(val)}"></div>`;
    const form = `<div class="rl-form"><div class="rl-two">${inp('mine', T('rl_meas_mine'), f.mine)}${inp('theirs', T('rl_meas_theirs'), f.theirs)}</div>
      <div class="rl-two">${inp('rate', T('rl_meas_rate'), f.rate)}${inp('unit', T('rl_meas_unit'), f.unit, 'text')}</div>
      <div class="btn-row"><button class="btn btn-ghost" data-action="rl-photo">📷 ${esc(T('rl_meas_photo'))}</button><button class="btn btn-primary" data-action="rl-meas-save">${esc(T('rl_meas_save'))}</button></div>
      ${a.unlinked_photos ? `<p class="small rl-ok-t">✔ ${esc(T('rl_meas_photo_ready'))}</p>` : ''}</div>`;
    const g = a.my_gender || '';
    const gbtn = (v, key) => `<button class="chip rl-chip ${g === v ? 'on' : ''}" data-action="rl-gender" data-g="${v}" aria-pressed="${g === v}">${esc(T(key))}</button>`;
    const ep = (a.equal_pay || []).length ? a.equal_pay.map((x) => `<div class="rl-line rl-warn"><span class="ic" aria-hidden="true">⚖️</span><span>${esc(x.text)}</span></div>`).join('') : `<p class="muted">${esc(T('rl_ep_none'))}</p>`;
    const sites = ((state.summary && state.summary.engagements) || []).filter((i) => i.id != null && i.engagement.status === 'active');
    const siteRows = sites.map((it) => {
      const r = (R.eng && R.eng[it.id]) || { skill: 'unskilled', agreed_food_room_per_day: '' };
      return `<div class="rl-site"><b>${esc(it.label || it.engagement.contractor_name || it.engagement.site_name || '')}</b>
        <label class="small muted" for="rl-skill-${it.id}">${esc(T('rl_skill_title'))}</label>
        <select class="input" id="rl-skill-${it.id}" data-rl-skill="${it.id}">${SKILLS.map((s) => `<option value="${s}" ${r.skill === s ? 'selected' : ''}>${esc(T('rl_skill_' + s))}</option>`).join('')}</select>
        <label class="small muted" for="rl-food-${it.id}">${esc(T('rl_food_room'))}</label>
        <input class="input" id="rl-food-${it.id}" data-rl-food="${it.id}" inputmode="decimal" value="${esc(r.agreed_food_room_per_day ?? '')}">
        <button class="btn btn-ghost" data-action="rl-site-save" data-id="${it.id}">${esc(T('rl_save'))}</button></div>`;
    }).join('');
    return `<h1>🧮 ${esc(T('rl_title'))}</h1>
      <div class="card"><h2 class="rl-h">⏱️ ${esc(T('rl_ot_title'))}</h2>${otBox}</div>
      <div class="card"><h2 class="rl-h">✂️ ${esc(T('rl_ded_title'))}</h2>${dedBox}</div>
      <div class="card"><h2 class="rl-h">📏 ${esc(T('rl_meas_title'))}</h2>${meas}${form}</div>
      <div class="card"><h2 class="rl-h">⚖️ ${esc(T('rl_ep_title'))}</h2>${ep}
        <div class="rl-g"><b class="small">${esc(T('rl_gender'))}</b><div>${gbtn('F', 'rl_g_F')}${gbtn('M', 'rl_g_M')}${gbtn('O', 'rl_g_O')}${gbtn('', 'rl_g_none')}</div><p class="small muted">${esc(T('rl_gender_hint'))}</p></div></div>
      ${siteRows ? `<div class="card"><h2 class="rl-h">🏗️ ${esc(T('rl_sites'))}</h2>${siteRows}</div>` : ''}
      <p class="small muted rl-note">${esc(a.rate.text)}${a.rate.verified === false ? ' · ' + esc(T('rl_verify')) : ''}</p>
      <p class="small muted rl-note">${esc(a.disclaimer)}</p>`;
  };
  app.slots.moreItems.push({ id: 'rules', icon: '🧮', labelKey: 'rl_title', screen: 'rules' });

  async function loadEng() {
    R.eng = R.eng || {};
    const sites = ((state.summary && state.summary.engagements) || []).filter((i) => i.id != null);
    await Promise.all(sites.map(async (it) => {
      try { R.eng[it.id] = await app.api.get(`/workers/${wid()}/engagements/${it.id}/rules`); } catch (e) { /* ignore */ }
    }));
    if (state.screen === 'rules') app.render();
  }
  app.hooks.onScreen.push((name) => { if (name === 'rules') loadEng(); });

  // keep typed values across re-renders
  app.hooks.afterRender.push((root) => {
    if (state.screen !== 'rules') return;
    (root || document).querySelectorAll('[data-rl]').forEach((el) => {
      el.addEventListener('input', () => { R.form[el.dataset.rl] = el.value; });
    });
  });

  Object.assign(app.actions, {
    'rl-open'() { app.go('rules'); },
    'rl-photo'() {
      if (app.evidence && app.evidence.startPhoto) app.evidence.startPhoto({ kind: 'measurement' }, false);
    },
    'rl-meas-save'(el) {
      app.guard(el, async () => {
        const f = R.form;
        const mine = Number(f.mine), theirs = Number(f.theirs), rate = Number(f.rate);
        if (f.mine === '' || f.theirs === '' || f.rate === '' || [mine, theirs, rate].some((x) => isNaN(x) || x < 0)) { app.toast(T('rl_meas_need'), 'err', 4000); return; }
        await app.api.post(`/workers/${wid()}/measurements?lang=${encodeURIComponent(lang())}`, {
          worker_units: mine, contractor_units: theirs, unit_rate: rate, unit: f.unit || null, attach_latest_photo: true,
          engagement_id: state.summary && state.summary.current_engagement_id || null });
        R.form = { mine: '', theirs: '', rate: '', unit: '', item: '' };
        app.toast('✓ ' + T('rl_saved'), 'ok', 2500);
        await load();
      });
    },
    'rl-gender'(el) {
      app.guard(el, async () => {
        await app.api.request(`/workers/${wid()}/rules/gender`, { method: 'PUT', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ gender: el.dataset.g || null }) });
        await load();
      });
    },
    'rl-site-save'(el) {
      app.guard(el, async () => {
        const id = el.dataset.id;
        const skill = ($(`#rl-skill-${id}`) || {}).value || 'unskilled';
        const food = ($(`#rl-food-${id}`) || {}).value;
        const body = { skill, agreed_food_room_per_day: food === '' || food == null ? null : Number(food) };
        R.eng = R.eng || {};
        R.eng[id] = await app.api.request(`/workers/${wid()}/engagements/${id}/rules`, { method: 'PUT', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) });
        app.toast('✓ ' + T('rl_saved'), 'ok', 2500);
        await load();
      });
    },
  });
}
