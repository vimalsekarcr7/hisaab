// proof: Feature module "Who is my contractor?": contractor identity card + proof-strength meter per
// engagement. Backend: routes/proof.py (GET /proof/engagements/{id}, PATCH .../contractor, GET /proof/workers/{id}).
// Attaches to existing screens only through slots/hooks: More item, ledger engagement-card pill
// (slot `ledgerEngExtras`, with a DOM fallback so it survives a restyled ledger), voice-agent `ui.go: 'proof'`.
// Capture flows are NOT duplicated: photos go through app.evidence.startPhoto, witnesses through the evidence API.
import { STRINGS } from './proof-strings.js';

export function register(app) {
  const { state, esc, T, $ } = app;
  app.addStrings(STRINGS);

  // own stylesheet, added here so no shared HTML file needs a <link>
  if (!document.querySelector('link[data-proof-css]')) {
    const l = document.createElement('link');
    l.rel = 'stylesheet'; l.href = 'css/features/proof.css'; l.setAttribute('data-proof-css', '1');
    document.head.appendChild(l);
  }

  const S = state.proof = { eid: null, data: null, loading: false, error: null, edit: false, focus: null, levels: {}, levelsFor: null };
  app.navScreens.add('proof');
  const wid = () => state.worker && state.worker.id;
  const L = () => encodeURIComponent(state.lang);
  const fail = (e) => app.toast(app.errMsg(e), 'err');

  /* ---------- data ---------- */
  const engItems = () => ((state.summary && state.summary.engagements) || []).filter((i) => i.id != null);
  function defaultEid() {
    const items = engItems();
    const cur = state.summary && state.summary.current_engagement_id;
    return (items.find((i) => i.id === cur) || items.find((i) => i.engagement.status === 'active') || items[items.length - 1] || {}).id || null;
  }
  async function loadCard(force) {
    if (!wid()) return;
    if (!S.eid || !engItems().some((i) => i.id === S.eid)) S.eid = defaultEid();
    if (!S.eid) { S.data = null; S.loading = false; if (state.screen === 'proof') app.render(); return; }
    if (force || !S.data || S.data.engagement_id !== S.eid) { S.data = null; S.loading = true; S.error = null; if (state.screen === 'proof') app.render(); }
    try { S.data = await app.api.get(`/proof/engagements/${S.eid}?lang=${L()}`); S.error = null; } catch (e) { S.error = app.errMsg(e); }
    S.loading = false;
    if (state.screen === 'proof') app.render();
  }
  async function loadLevels() {
    if (!wid()) return;
    try {
      const out = await app.api.get(`/proof/workers/${wid()}?lang=${L()}`);
      S.levels = {}; (out.engagements || []).forEach((e) => { S.levels[e.engagement_id] = e; });
      S.levelsFor = wid();
      if (state.screen === 'ledger') app.render();
    } catch (e) { /* the pill is a bonus; the ledger works without it */ }
  }
  const refresh = () => { loadLevels(); if (state.screen === 'proof') loadCard(true); else S.data = null; };
  app.loaders.proof = () => { S.edit = false; loadCard(true); };
  app.hooks.afterData.push((screen) => { if (screen === 'ledger' || screen === 'home') loadLevels(); });

  // a saved evidence photo or confirmed edit changes the score: refresh after the evidence feature's upload
  const origPostForm = app.api.postForm;
  app.api.postForm = async function (path, ...rest) {
    const out = await origPostForm.call(this, path, ...rest);
    if (/\/evidence\/photo$/.test(String(path))) setTimeout(refresh, 400);
    return out;
  };

  /* ---------- entry points ---------- */
  app.slots.moreItems.push({ id: 'proof', icon: '🧾', labelKey: 'pf_title', screen: 'proof' });
  const pillHtml = (id) => {
    const lv = S.levels[id]; if (!lv) return '';
    return `<div class="pf pf-eng"><span class="pf-pill pf-${esc(lv.level)}" role="status">🧾 ${esc(T('pf_proof'))}: ${esc(lv.level_label)}</span>
      <button class="pf-link" data-action="pf-open" data-id="${esc(id)}">${esc(T('pf_title'))}</button></div>`;
  };
  app.slots.ledgerEngExtras = app.slots.ledgerEngExtras || [];
  app.slots.ledgerEngExtras.push((it) => (it && it.id != null ? pillHtml(it.id) : ''));
  // fallback when a restyled ledger does not call the slot: inject under each engagement header
  app.hooks.afterRender.push((root) => {
    if (state.screen !== 'ledger' || !root) return;
    root.querySelectorAll('[data-action="lg-edit-eng"][data-id]').forEach((b) => {
      const sec = b.closest('section') || b.closest('.lg-eng');
      if (!sec || sec.querySelector('.pf-eng')) return;
      const html = pillHtml(Number(b.dataset.id)); if (!html) return;
      const head = sec.querySelector('header') || sec.firstElementChild;
      if (head) head.insertAdjacentHTML('afterend', html);
    });
  });

  /* ---------- screen ---------- */
  const ICON = { done: '✅', partial: '◐', missing: '⬜' };
  const val = (v) => (v ? esc(v) : `<span class="pf-unset">${esc(T('pf_not_set'))}</span>`);
  const row = (icon, label, v) => `<div class="pf-kv"><span class="pf-k">${icon} ${esc(label)}</span><span class="pf-v">${v}</span></div>`;

  function cardHtml(d) {
    const c = d.contractor, p = d.principal, s = d.site;
    const name = c.name || '';
    const initial = (name.trim()[0] || '?').toUpperCase();
    const phone = c.phone_set ? `<span>${esc(c.phone || c.phone_masked)}</span> ${d.viewer === 'owner' && c.phone ? `<a class="pf-call" href="tel:${esc(c.phone.replace(/\s/g, ''))}">📞 ${esc(T('pf_call'))}</a>` : ''}` : '';
    const firm = [c.firm, c.licence_no].filter(Boolean).map(esc).join(' · ');
    const map = s.map_url ? ` <a class="pf-link" href="${esc(s.map_url)}" target="_blank" rel="noopener">${esc(T('pf_map'))}</a>` : '';
    return `<section class="pf-card pf-id" aria-label="${esc(T('pf_title'))}">
      <div class="pf-head"><div class="pf-avatar" aria-hidden="true">${esc(initial)}</div>
        <div class="pf-who"><h2>${name ? esc(name) : `<span class="pf-unset">${esc(T('pf_not_set'))}</span>`}</h2>
        <div class="pf-sub">${phone || `<span class="pf-unset">${esc(T('pf_not_set'))}</span>`}</div></div></div>
      ${row('💳', T('pf_upi'), val(c.upi_name))}
      ${row('🏢', T('pf_firm'), firm ? firm : val(''))}
      ${row('🏗️', T('pf_builder'), val([p.name, p.rera_no].filter(Boolean).join(' · ')))}
      ${p.address ? row('📮', T('pf_f_principal_addr'), esc(p.address)) : ''}
      ${row('📍', T('pf_site'), (s.address || s.name) ? esc(s.address || s.name) + map : val(''))}
      ${p.name ? '' : `<p class="pf-why">${esc(T('pf_why'))}</p>`}</section>`;
  }

  function meterHtml(d) {
    const pr = d.proof, filled = Math.round(pr.score / 10);
    const segs = Array.from({ length: 10 }, (_, i) => `<i class="${i < filled ? 'on' : ''}"></i>`).join('');
    const items = pr.checks.concat(pr.bonus || []).map((c) => { // settle: optional checks (contractor accepted, letter sent)
      const sub = c.status === 'done' ? [c.detail, c.value].filter(Boolean).map(esc).join(' · ') : esc(c.how_to || '');
      return `<li class="pf-row pf-${c.status}"><span class="pf-ic" aria-hidden="true">${ICON[c.status]}</span>
        <div class="pf-txt"><b>${esc(c.label)}</b>${sub ? `<small>${sub}</small>` : ''}</div>
        ${c.action && d.viewer === 'owner' ? actionBtn(c) : ''}</li>`;
    }).join('');
    return `<section class="pf-card pf-meter" aria-label="${esc(T('pf_strength'))}">
      <div class="pf-mh"><div><span class="pf-cap">${esc(T('pf_strength'))}</span>
        <span class="pf-level pf-${esc(pr.level)}">${esc(pr.level_label)}</span> <span class="pf-score">${esc(pr.score)}/100</span></div>
        <button class="pf-hear" data-action="pf-hear" aria-label="${esc(T('pf_hear'))}">🔊</button></div>
      <div class="pf-bar pf-${esc(pr.level)}" role="img" aria-label="${esc(pr.score)}/100">${segs}</div>
      <p class="pf-sum">${esc(pr.summary)}</p><ul class="pf-list">${items}</ul></section>`;
  }
  function actionBtn(c) {
    const a = c.action;
    const label = a === 'photo:site_board' ? 'pf_btn_board' : a === 'photo:upi_receipt' ? 'pf_btn_receipt' : a === 'witness' ? 'pf_btn_witness' : a === 'voice' ? 'pf_btn_voice' : 'pf_btn_add';
    return `<button class="pf-act" data-action="pf-act" data-do="${esc(a)}" data-key="${esc(c.key)}">${esc(T(label))}</button>`;
  }

  const FIELDS = [
    ['contractor_name', 'pf_f_name', (d) => d.contractor.name, 'pf-f-name'],
    ['contractor_phone', 'pf_f_phone', (d) => d.contractor.phone, 'pf-f-phone', 'tel'],
    ['contractor_upi_name', 'pf_f_upi_name', (d) => d.contractor.upi_name, 'pf-f-upi'],
    ['contractor_upi_id', 'pf_f_upi_id', (d) => d.contractor.upi_id],
    ['contractor_firm', 'pf_f_firm', (d) => d.contractor.firm],
    ['contractor_licence_no', 'pf_f_licence', (d) => d.contractor.licence_no],
    ['wage_rate', 'pf_f_wage', (d) => d.wage.rate, 'pf-f-wage', 'number'],
    ['principal_employer', 'pf_f_principal', (d) => d.principal.name, 'pf-f-principal'],
    ['site_rera_no', 'pf_f_rera', (d) => d.principal.rera_no],
    ['principal_employer_address', 'pf_f_principal_addr', (d) => d.principal.address],
    ['site_address', 'pf_f_site_address', (d) => d.site.address, 'pf-f-site'],
  ];
  const FOCUS = { contractor_id: 'pf-f-name', contractor_phone: 'pf-f-phone', wage_agreed: 'pf-f-wage', principal_employer: 'pf-f-principal', site_location: 'pf-f-site', upi_payment: 'pf-f-upi' };
  function formHtml(d) {
    const f = FIELDS.map(([k, label, get, id, type]) => {
      const v = get(d); const fid = id || 'pf-f-' + k;
      return `<div class="pf-f"><label for="${fid}">${esc(T(label))}</label><input class="pf-input" id="${fid}" data-k="${k}" ${type === 'number' ? 'type="number" min="0" inputmode="numeric"' : type === 'tel' ? 'type="tel" inputmode="tel"' : 'type="text"'} maxlength="120" value="${v == null ? '' : esc(v)}"></div>`;
    }).join('');
    return `<section class="pf-card pf-form"><h2>${esc(T('pf_edit'))}</h2>${f}
      <div class="pf-btns"><button class="pf-btn" data-action="pf-cancel">${esc(T('pf_cancel'))}</button>
      <button class="pf-btn pf-primary" data-action="pf-save">${esc(T('pf_save'))}</button></div></section>`;
  }

  app.screens.proof = () => {
    const items = engItems();
    if (!items.length) return `<div class="pf pf-screen"><h1>🧾 ${esc(T('pf_title'))}</h1><div class="empty"><div class="ic">🧾</div><p>${esc(T('pf_none'))}</p></div></div>`;
    const pick = items.length > 1 ? `<div class="pf-pick" role="group" aria-label="${esc(T('pf_pick'))}">${items.map((i) => `<button class="pf-chip${i.id === S.eid ? ' on' : ''}" data-action="pf-pick" data-id="${i.id}" aria-pressed="${i.id === S.eid}">${esc(i.label)}</button>`).join('')}</div>` : '';
    let body;
    if (S.loading && !S.data) body = `<div class="center-load"><div class="spinner"></div><p>${esc(T('loading'))}</p></div>`;
    else if (S.error && !S.data) body = `<div class="err-box"><div class="ic">⚠️</div><p>${esc(S.error)}</p><button class="pf-btn pf-primary" data-action="pf-retry">${esc(T('retry'))}</button></div>`;
    else if (!S.data) body = '';
    else {
      const d = S.data;
      body = cardHtml(d) + (S.edit && d.viewer === 'owner' ? formHtml(d)
        : (d.viewer === 'owner' ? `<button class="pf-btn pf-wide" data-action="pf-edit">✏️ ${esc(T('pf_edit'))}</button>` : '')) + meterHtml(d);
    }
    return `<div class="pf pf-screen"><h1>🧾 ${esc(T('pf_title'))}</h1>${pick}${body}</div>`;
  };
  app.hooks.afterRender.push(() => {
    if (state.screen !== 'proof' || !S.focus) return;
    const el = $('#' + S.focus); S.focus = null;
    if (el) { el.scrollIntoView({ block: 'center' }); el.focus(); }
  });

  /* ---------- actions ---------- */
  async function askWitness() {
    const entry = (state.entries || []).filter((e) => e.engagement_id === S.eid).sort((a, b) => String(b.work_date).localeCompare(String(a.work_date)))[0];
    if (!entry) { app.toast(T('pf_witness_none'), '', 5000); return; }
    const w = await app.api.post(`/workers/${wid()}/entries/${entry.id}/witness?lang=${L()}`, {});
    if (app.evidence && app.evidence.showWitness) app.evidence.showWitness(w);
  }
  Object.assign(app.actions, {
    'pf-open'(el) { S.eid = Number(el.dataset.id); S.data = null; app.go('proof'); },
    'pf-pick'(el) { S.eid = Number(el.dataset.id); S.edit = false; loadCard(true); },
    'pf-retry'() { loadCard(true); },
    'pf-hear'(el) { if (S.data) app.speak(S.data.proof.speak, state.lang, el); },
    'pf-edit'() { S.edit = true; app.render(); },
    'pf-cancel'() { S.edit = false; app.render(); },
    'pf-act'(el) {
      const a = el.dataset.do;
      if (a.startsWith('photo:')) {
        if (app.evidence && app.evidence.startPhoto) app.evidence.startPhoto({ kind: a.slice(6), engagementId: S.eid }, false);
      } else if (a === 'witness') app.guard(el, askWitness);
      else if (a === 'voice') app.go('home');
      else { S.edit = true; S.focus = FOCUS[el.dataset.key] || null; app.render(); }
    },
    'pf-save'(el) {
      const d = S.data; if (!d) return;
      const body = {};
      document.querySelectorAll('.pf-form .pf-input').forEach((i) => {
        const k = i.dataset.k, orig = FIELDS.find((f) => f[0] === k)[2](d);
        const cur = i.value.trim(), was = orig == null ? '' : String(orig);
        if (cur === was) return;
        if (k === 'wage_rate') { if (cur !== '') body[k] = Number(cur); } else body[k] = cur;
      });
      if (!Object.keys(body).length) { S.edit = false; app.render(); return; }
      app.guard(el, async () => {
        S.data = await app.api.request(`/proof/engagements/${S.eid}/contractor?lang=${L()}`, { method: 'PATCH', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) });
        S.edit = false; app.toast('✓ ' + T('pf_saved'), 'ok', 2000);
        loadLevels(); app.render();
      });
    },
  });
  app.proof = { reload: () => { refresh(); },
    // fix5: the voice agent says which engagement to show (ui.engagement_id)
    focus: (eid) => { eid = Number(eid); if (!eid) return; S.eid = eid; S.data = null; S.edit = false; if (state.screen === 'proof') loadCard(true); } };
}
