// Feature module: access (assisted onboarding, shared phones, nominee / family access, recovery).
// Worker side only. The caseworker side is frontend/js/casework/onboard.js, the nominee page is family.html.
// Everything here attaches through slots, hooks and DOM additions after render: no existing screen is edited.
import { STRINGS } from './access-strings.js';

/* ---------------- pure helpers (also used by the node test) ---------------- */
export const maskName = (n) => { const s = String(n || '').trim(); return s ? Array.from(s)[0] + '•••' : '•••'; };
export const maskId = (h) => { const s = String(h || ''); return s.length > 4 ? 'HS-••' + s.slice(-2) : '••••'; };
export const parseHid = (search) => {
  try {
    const v = new URLSearchParams(search || '').get('hid');
    return v && /^HS-\d{4,6}$/i.test(v.trim()) ? v.trim().toUpperCase() : null;
  } catch (e) { return null; }
};
export const pendingByWorker = (items) => {
  const out = {};
  for (const it of items || []) { const w = it && (it.worker_id != null ? it.worker_id : it.entry && it.entry.worker_id); if (w != null) out[w] = (out[w] || 0) + 1; }
  return out;
};
export const RELATIONS = ['wife', 'husband', 'son', 'daughter', 'mother', 'father', 'brother', 'sister', 'other'];

export function register(app) {
  const { state, esc, T, store, $ } = app;
  app.addStrings(STRINGS);

  try { // own stylesheet, added from here so no shared HTML needs a new link per feature
    if (!document.querySelector('link[data-access-css]')) {
      const l = document.createElement('link'); l.rel = 'stylesheet'; l.href = '/css/features/access.css'; l.setAttribute('data-access-css', '1');
      document.head.appendChild(l);
    }
  } catch (e) { /* ignore */ }

  const A = state.access = { family: null, loading: false, error: null, form: { name: '', relation: 'wife', phone: '' }, checkedFor: null, pending: {}, prefill: parseHid(location.search), forcing: false };
  const idn = () => app.identity;
  const lang = () => (state.worker && state.worker.language) || (state.setup && state.setup.lang) || state.lang;
  const say = (text, l) => { if (text) app.speak(text, l || lang(), null, { quiet: true }); };
  const err = (e) => (e && e.code === 'rate_limited' ? T('error') : app.errMsg(e));

  /* ---------------- ?hid= from the ID card QR ---------------- */
  if (A.prefill) { try { history.replaceState(null, '', location.pathname); } catch (e) { /* ignore */ } }
  app.hooks.onBoot.push(async () => {
    if (!A.prefill) return;
    const hid = A.prefill;
    if (state.worker && state.worker.hisaab_id === hid) { A.prefill = null; return; }
    if (state.worker && idn() && idn().forgetLocal) idn().forgetLocal();   // somebody else's session must not stay open
    state.setup = { ...(state.setup || {}), stage: 'who', autoHid: hid };
  });

  /* ---------------- shared phone: profile switcher ---------------- */
  const profiles = () => state.identity.profiles || [];
  const shared = () => profiles().length >= 2;
  const paintShared = () => document.body.classList.toggle('acc-shared', shared() && state.screen === 'setup');

  async function refreshPending() {
    try { A.pending = app.offline && app.offline.queue ? pendingByWorker(await app.offline.queue()) : {}; } catch (e) { A.pending = {}; }
  }

  function switchPerson() {
    // clear everything the previous person could still see in memory, keep other profiles' tokens + queued items untouched
    app.stopSpeech(); if (idn() && idn().closePad) idn().closePad();
    if (idn() && idn().forgetLocal) idn().forgetLocal();
    state.draft = null; state.draftMeta = null; state.editing = false; state.complaint = {}; state.official = null;
    A.family = null; A.checkedFor = null; A.form = { name: '', relation: 'wife', phone: '' };
    document.body.classList.remove('id-locked');
    state.setup = { lang: state.lang, city: 'Bengaluru', name: '', stage: 'who' };
    app.go('setup');
    app.toast(T('acc_switch_done'), 'ok');
  }

  function loginHidWithPad(hid, title) {
    idn().openPad({ title, lang: state.setup.lang || state.lang, onCancel: () => {}, onSubmit: async (pin) => {
      const r = await idn().loginWith(hid, pin);
      if (r.gone) return { error: T('error') };
      if (r.ok) { state.setup.stage = undefined; state.setup.autoHid = null; app.go('home'); }
      return r;
    } });
  }

  function whoSection() {
    const st = (state.setup && state.setup.stage) || (profiles().length ? 'who' : 'lang');
    if (st !== 'who') return '';
    const hid = state.setup && state.setup.autoHid;
    const cards = profiles().map((p) => `<button class="acc-prof" data-action="acc-pick" data-hid="${esc(p.hisaab_id)}"><span class="acc-av" aria-hidden="true">${esc(Array.from(p.name || '?')[0].toUpperCase())}</span><span class="acc-pn"><b>${esc(maskName(p.name))}</b><small>${esc(maskId(p.hisaab_id))}</small></span></button>`).join('');
    const cont = hid ? `<button class="btn btn-primary acc-cont" data-action="acc-open-hid" data-hid="${esc(hid)}">${esc(T('acc_continue_as', { id: hid }))}</button>` : '';
    return `<section class="acc-who" aria-labelledby="acc-who-h"><h2 id="acc-who-h">${esc(T('acc_who_title'))}</h2>
      <p class="muted small">${esc(T('acc_who_hint'))}</p>${cont}
      ${shared() ? `<div class="acc-profs">${cards}</div>` : ''}
      <button class="btn btn-ghost" data-action="setup-stage" data-to="wapin">${esc(T('acc_have_card'))}</button></section>`;
  }
  const forgotLink = () => `<button class="link-btn acc-forgot" data-action="acc-recover">${esc(T('acc_forgot'))}</button>`;

  app.hooks.afterRender.push((root) => {
    paintShared();
    if (state.screen !== 'setup') return;
    const host = $('.id-setup', root); if (!host || $('.acc-who', host) || $('.acc-forgot', host)) return;
    const st = (state.setup && state.setup.stage) || (profiles().length ? 'who' : 'lang');
    if (!['who', 'lang', 'wapin'].includes(st)) return;
    const html = whoSection() + forgotLink();
    const anchor = $('.id-profiles', host);
    if (anchor && st === 'who') anchor.insertAdjacentHTML('beforebegin', html); else host.insertAdjacentHTML('beforeend', html);
  });
  app.hooks.afterRender.push((root) => {   // the family form keeps its values across renders
    const nm = $('#acc-nom-name', root); if (nm) nm.addEventListener('input', () => { A.form.name = nm.value; });
    const ph = $('#acc-nom-phone', root); if (ph) ph.addEventListener('input', () => { A.form.phone = ph.value; });
    const rl = $('#acc-nom-rel', root); if (rl) rl.addEventListener('change', () => { A.form.relation = rl.value; });
  });
  app.hooks.onScreen.push((name) => {
    paintShared();
    if (name === 'setup' && state.setup && state.setup.autoHid && !state.identity.pad) {
      const hid = state.setup.autoHid;
      setTimeout(() => { if (state.screen === 'setup' && !state.identity.pad) loginHidWithPad(hid, T('id_pin_for', { name: hid })); }, 200);
    }
  });

  /* ---------------- forced PIN change after assisted onboarding ---------------- */
  function forcePinChange() {
    if (A.forcing || !state.worker) return;
    A.forcing = true; const i = idn(); const l = lang();
    const ask = () => i.openPad({ title: T('acc_temp_pin'), sub: T('acc_temp_sub'), lang: l, onSubmit: (cur) => {
      i.choosePin('acc_new_pin', async (np) => {
        const r = await i.idFetch('/access/change-pin', 'POST', { current_pin: cur, new_pin: np });
        if (r.status === 200) { A.forcing = false; A.checkedFor = state.worker.id; app.toast(T('acc_pin_changed'), 'ok'); say(T('acc_pin_changed'), l); app.render(); return { ok: true }; }
        if (r.status === 422) return { error: T('acc_pin_diff') };
        ask(); app.toast(i.errText(r), 'err'); return { ok: true };
      }, null, l);
      return { ok: true };
    } });
    ask();
  }
  async function checkTemp() {
    const w = state.worker; if (!w || A.checkedFor === w.id || A.forcing) return;
    A.checkedFor = w.id;
    const r = await idn().idFetch('/access/status');
    if (r.status === 200 && r.data.must_change_pin) { A.checkedFor = null; forcePinChange(); }
  }
  app.hooks.afterRender.push(() => { if (state.worker && state.screen !== 'setup' && !(idn() && state.identity.pad)) checkTemp(); });
  app.hooks.onError.push((status, path, code) => { if (status === 403 && code === 'pin_change_required' && state.worker) forcePinChange(); });

  /* ---------------- recovery with a helpdesk reset code ---------------- */
  function overlayEl() {
    let el = $('#acc-overlay');
    if (!el) { el = document.createElement('div'); el.id = 'acc-overlay'; el.className = 'acc-overlay'; el.setAttribute('role', 'dialog'); el.setAttribute('aria-modal', 'true'); document.body.appendChild(el); }
    return el;
  }
  function openRecovery(prefillHid) {
    const el = overlayEl(); const l = (state.setup && state.setup.lang) || state.lang;
    el.innerHTML = `<div class="acc-sheet"><h2>${esc(T('acc_rc_title'))}</h2><p class="muted">${esc(T('acc_rc_hint'))}</p>
      <label for="acc-rc-hid">${esc(T('acc_hid'))}</label><input id="acc-rc-hid" class="input" placeholder="HS-1234" autocomplete="off" value="${esc(prefillHid || '')}">
      <label for="acc-rc-code">${esc(T('acc_code'))}</label><input id="acc-rc-code" class="input" inputmode="numeric" autocomplete="off" maxlength="8" placeholder="00000000">
      <p class="acc-err" id="acc-rc-err" role="alert"></p>
      <div class="acc-row"><button class="btn btn-ghost" data-action="acc-close">${esc(T('acc_close'))}</button><button class="btn btn-green" data-action="acc-rc-next">${esc(T('acc_go'))} ▶</button></div></div>`;
    say(T('acc_rc_hint'), l);
  }
  const closeOverlay = () => { const el = $('#acc-overlay'); if (el) el.remove(); };

  /* ---------------- family access screen ---------------- */
  app.loaders.family = async () => {
    if (!state.worker) return;
    A.loading = true; A.error = null;
    try { A.family = await app.api.get(`/access/workers/${state.worker.id}/family`); } catch (e) { A.error = err(e); }
    A.loading = false; if (state.screen === 'family') app.render();
  };
  app.screens.family = () => {
    const f = A.family;
    const noms = f ? (f.nominees.length ? f.nominees.map((n) => `<li class="acc-nom"><span><b>${esc(n.name)}</b> <span class="muted">${esc(T('acc_rel_' + n.relation) !== 'acc_rel_' + n.relation ? T('acc_rel_' + n.relation) : n.relation)}${n.phone ? ' · ' + esc(n.phone) : ''}</span></span>
      <button class="btn btn-ghost acc-sm" data-action="acc-nom-remove" data-id="${n.id}">${esc(T('acc_nom_remove'))}</button></li>`).join('') : `<li class="muted">${esc(T('acc_none'))}</li>`) : '<li class="muted">…</li>';
    const reqs = f && f.requests.length ? `<h2>${esc(T('acc_requests'))}</h2><div class="card"><ul class="acc-list">${f.requests.map((r) => `<li><b>${esc(T('acc_reason_' + r.reason))}</b> · ${esc(r.nominee_name)} <span class="acc-chip acc-${esc(r.status)}">${esc(T('acc_st_' + r.status))}</span></li>`).join('')}</ul>
      <button class="btn btn-ghost acc-danger" data-action="acc-stop">${esc(T('acc_stop'))}</button></div>` : '';
    const rels = RELATIONS.map((r) => `<option value="${r}" ${A.form.relation === r ? 'selected' : ''}>${esc(T('acc_rel_' + r))}</option>`).join('');
    return `<h1>👪 ${esc(T('acc_family'))}</h1>
      <div class="card"><p class="acc-lead">${esc(T('acc_family_intro'))}</p>
      <ul class="acc-rules"><li>${esc(T('acc_fam_rule1'))}</li><li>${esc(T('acc_fam_rule2'))}</li><li>${esc(T('acc_fam_rule3'))}</li></ul>
      <button class="speak" data-action="acc-say-rules" aria-label="${esc(T('id_listen'))}">🔊</button></div>
      ${A.error ? `<div class="card id-warn">${esc(A.error)}</div>` : ''}
      <h2>${esc(T('acc_nominees'))}</h2><div class="card"><ul class="acc-list">${noms}</ul></div>
      <div class="card"><label for="acc-nom-name">${esc(T('acc_nom_name'))}</label><input id="acc-nom-name" class="input" value="${esc(A.form.name)}" autocomplete="off">
      <label for="acc-nom-rel">${esc(T('acc_nom_rel'))}</label><select id="acc-nom-rel" class="input">${rels}</select>
      <label for="acc-nom-phone">${esc(T('acc_nom_phone'))}</label><input id="acc-nom-phone" class="input" inputmode="tel" value="${esc(A.form.phone)}" autocomplete="off">
      <div style="height:12px"></div><button class="btn btn-green" data-action="acc-nom-add">${esc(T('acc_nom_add'))}</button>
      <p class="muted small">${esc(T('acc_voice_hint'))}</p></div>${reqs}`;
  };

  /* ---------------- people on this phone screen ---------------- */
  app.loaders.people = async () => { await refreshPending(); if (state.screen === 'people') app.render(); };
  app.screens.people = () => {
    const cur = state.worker && state.worker.hisaab_id;
    const rows = profiles().map((p) => {
      const mine = p.hisaab_id === cur; const n = A.pending[p.id] || 0;
      return `<li class="acc-prow"><span class="acc-av" aria-hidden="true">${esc(Array.from(p.name || '?')[0].toUpperCase())}</span>
        <span class="acc-pn"><b>${esc(mine ? p.name : maskName(p.name))}</b><small>${esc(mine ? p.hisaab_id : maskId(p.hisaab_id))}${n ? ' · ' + esc(T('acc_waiting', { n })) : ''}</small></span>
        ${mine ? '' : `<button class="btn btn-ghost acc-sm" data-action="acc-remove-profile" data-hid="${esc(p.hisaab_id)}" ${n ? 'disabled' : ''}>${esc(T('acc_remove_profile'))}</button>`}</li>`;
    }).join('');
    return `<h1>👥 ${esc(T('acc_people'))}</h1><div class="card"><ul class="acc-list">${rows}</ul><p class="muted small">${esc(T('acc_remove_note'))}</p></div>
      <button class="btn btn-primary" data-action="acc-switch">🔁 ${esc(T('acc_switch'))}</button><div style="height:10px"></div>
      <button class="btn btn-ghost" data-action="acc-add-person">➕ ${esc(T('acc_add_person'))}</button>`;
  };

  // fix5: cooling-off banner on Home: family access was approved but starts later; the worker can stop it here
  const CB = { at: 0, items: [] };
  const coolWhen = (iso) => { try { return new Date(iso).toLocaleString(state.lang, { day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit', timeZone: 'Asia/Kolkata' }) + ' IST'; } catch (e) { return iso; } };
  async function loadCooling() {
    if (!state.worker) return;
    try {
      const f = await app.api.get(`/access/workers/${state.worker.id}/family`);
      const now = Date.now();
      const items = (f.requests || []).filter((r) => r.status === 'confirmed' && r.code && !r.code.revoked_at && r.code.active_from && new Date(r.code.active_from).getTime() > now);
      const changed = JSON.stringify(items.map((r) => r.id)) !== JSON.stringify(CB.items.map((r) => r.id));
      CB.items = items; if (changed && state.screen === 'home') app.render();
    } catch (e) { /* offline or signed out */ }
  }
  app.slots.homeTop.push(() => {
    if (state.worker && Date.now() - CB.at > 60000) { CB.at = Date.now(); setTimeout(loadCooling, 0); }
    const r = CB.items[0]; if (!state.worker || !r) return '';
    return `<div class="acc-cool" role="status"><span aria-hidden="true">⏳</span><span>${esc(T('acc_cool_banner', { when: coolWhen(r.code.active_from) }))}</span><button class="btn btn-ghost acc-sm" data-action="acc-stop">${esc(T('acc_cool_stop'))}</button></div>`;
  });

  app.slots.moreItems.push({ id: 'family', icon: '👪', labelKey: 'acc_family', screen: 'family' });
  app.slots.moreItems.push({ id: 'people', icon: '👥', labelKey: 'acc_people', screen: 'people' });

  /* ---------------- actions ---------------- */
  Object.assign(app.actions, {
    'acc-pick'(el) {
      const p = idn().profileOf(el.dataset.hid); if (!p) return;
      idn().openPad({ title: T('id_pin_for', { name: maskName(p.name) }), lang: p.language || state.lang, onCancel: () => {}, onSubmit: async (pin) => {
        const r = await idn().loginWith(p.hisaab_id, pin);
        if (r.gone) { app.render(); return { ok: true }; }
        if (r.ok) { state.setup.stage = undefined; app.go('home'); }
        return r;
      } });
    },
    'acc-open-hid'(el) { loginHidWithPad(el.dataset.hid, T('id_pin_for', { name: el.dataset.hid })); },
    'acc-switch'() { switchPerson(); },
    'acc-add-person'() { switchPerson(); app.actions['setup-new'](); },
    'acc-remove-profile'(el) {
      const hid = el.dataset.hid; if (!hid || (state.worker && state.worker.hisaab_id === hid)) return;
      state.identity.profiles = profiles().filter((p) => p.hisaab_id !== hid); idn().saveProfiles(); app.render();
    },
    'acc-recover'() { openRecovery(state.setup && state.setup.autoHid); },
    'acc-close'() { closeOverlay(); },
    'acc-rc-next'() {
      let hid = ($('#acc-rc-hid').value || '').trim().toUpperCase(); const code = ($('#acc-rc-code').value || '').replace(/\D/g, '');
      if (/^\d+$/.test(hid)) hid = 'HS-' + hid;
      const e = $('#acc-rc-err');
      if (!hid || code.length !== 8) { e.textContent = T('acc_rc_bad'); return; }
      const l = (state.setup && state.setup.lang) || state.lang;
      idn().choosePin('acc_new_pin', async (pin) => {
        const r = await idn().idFetch('/access/recovery/redeem', 'POST', { hisaab_id: hid, code, new_pin: pin }, null);
        if (r.status === 200) { closeOverlay(); app.toast(T('acc_rc_done'), 'ok', 6000); say(T('acc_rc_done'), l); state.setup = { ...(state.setup || {}), stage: 'wapin', wapinId: hid }; app.go('setup'); return { ok: true }; }
        if (r.status === 409) return { error: T('acc_rc_wait') };
        if (r.status === 422) return { error: T('acc_pin_diff') };
        if (r.status === 429) return { error: idn().errText(r) };
        return { error: T('acc_rc_bad') };
      }, () => {}, l);
    },
    'acc-say-rules'() { app.speak([T('acc_family_intro'), T('acc_fam_rule1'), T('acc_fam_rule2'), T('acc_fam_rule3')].join(' '), lang()); },
    'acc-nom-add'(el) {
      app.guard(el, async () => {
        const name = ($('#acc-nom-name') ? $('#acc-nom-name').value : A.form.name).trim();
        const phone = ($('#acc-nom-phone') ? $('#acc-nom-phone').value : A.form.phone).trim();
        const relation = ($('#acc-nom-rel') ? $('#acc-nom-rel').value : A.form.relation);
        if (!name) { app.toast(T('acc_nom_name'), 'err'); return; }
        try {
          await app.api.post(`/access/workers/${state.worker.id}/nominees`, { name, relation, phone: phone || null });
          A.form = { name: '', relation: 'wife', phone: '' }; app.toast(T('acc_nom_added'), 'ok'); say(T('acc_nom_added'));
          await app.loaders.family();
        } catch (e) { app.toast(err(e), 'err'); }
      });
    },
    'acc-nom-remove'(el) {
      app.guard(el, async () => {
        try { await app.api.post(`/access/workers/${state.worker.id}/nominees/${el.dataset.id}/remove`, {}); await app.loaders.family(); }
        catch (e) { app.toast(err(e), 'err'); }
      });
    },
    'acc-stop'(el) {
      app.guard(el, async () => {
        try { await app.api.post(`/access/workers/${state.worker.id}/family/revoke`, {}); app.toast(T('acc_stopped'), 'ok'); say(T('acc_stopped')); CB.items = []; CB.at = 0; await app.loaders.family(); if (state.screen === 'home') app.render(); }
        catch (e) { app.toast(err(e), 'err'); }
      });
    },
  });
}
