// Feature module: welfare. Injury log (voice / photo, hash-chained through the ledger), printable injury
// record, and the "Benefits you may get" helper (work days in the last 12 months, e-Shram and construction
// welfare board guide, work days certificate, ask the helpdesk). Backend: backend/app/routes/welfare.py.
// Every legal / benefit claim is shown with "verify with caseworker". No Aadhaar is collected here.
import { strings } from './welfare-strings.js';
import { sha256Hex, compressImage } from '../evidence/media.js';

export function register(app) {
  const { state, esc, T, $, num } = app;
  app.addStrings(strings);
  const S = state.welfare = {
    strings: false, injuries: null, totals: null, loading: false, benefits: null, benLoading: false,
    form: null, helpResult: null, uploading: false, recording: false, checks: {},
  };
  const wid = () => state.worker && state.worker.id;
  const lang = () => (state.worker && state.worker.language) || state.lang;
  const BODY = ['head', 'eye', 'face', 'neck', 'shoulder', 'arm', 'fingers', 'back', 'chest', 'leg', 'foot', 'other'];
  const BODY_ICON = { head: '🧠', eye: '👁️', face: '🙂', neck: '🧣', shoulder: '💪', arm: '✋', fingers: '☝️', back: '🧍', chest: '🫁', leg: '🦵', foot: '🦶', other: '➕' };
  const PAID = ['none', 'worker', 'contractor', 'employer', 'other'];
  const CARE = ['none', 'first_aid', 'hospital'];
  const ROLES = ['contractor', 'supervisor', 'owner', 'nobody'];
  const todayIso = () => { const d = new Date(Date.now() + 5.5 * 3600 * 1000); return d.toISOString().slice(0, 10); };
  const addDays = (iso, n) => { const d = new Date(iso + 'T00:00:00Z'); d.setUTCDate(d.getUTCDate() + n); return d.toISOString().slice(0, 10); };
  const fmt = (iso) => app.fmtDate(iso, state.lang, { day: 'numeric', month: 'short', year: 'numeric' });
  const speakBtn = (key, cls = 'speak') => `<button class="${cls}" data-action="wf-say" data-k="${esc(key)}" aria-label="${esc(T('wb_hear'))}">🔊</button>`;
  const verify = () => `<span class="wf-verify">${esc(T('wf_verify'))}</span>`;

  /* ---------- strings from the server (guide steps, documents, body parts) ---------- */
  async function ensureStrings() {
    if (S.strings) return;
    try {
      const r = await app.api.get('/welfare/strings', 10000);
      app.addStrings(r.strings || {}); S.strings = true;
      if (['injury', 'injury_new', 'benefits'].includes(state.screen)) app.render();
    } catch (e) { /* retried by the next loader */ }
  }
  const loading = () => `<div class="center-load"><div class="spinner"></div><p class="muted">${esc(T('wb_loading'))}</p></div>`;

  /* ---------- printable pages (fetched with the auth header, opened as a blob) ---------- */
  function openPage(path) {
    app.openAfter(async () => {
      const html = await app.api.get(path, 30000);
      return URL.createObjectURL(new Blob([html], { type: 'text/html;charset=utf-8' }));
    });
  }

  /* ================================================================ injury list */
  app.loaders.injury = async () => { ensureStrings(); await loadInjuries(); };
  async function loadInjuries() {
    if (!wid() || S.loading) return;
    S.loading = true;
    try {
      const r = await app.api.get(`/workers/${wid()}/injuries`);
      S.injuries = r.injuries; S.totals = r.totals;
    } catch (e) { S.injuries = S.injuries || []; app.toast(app.errMsg(e), 'err'); }
    S.loading = false;
    if (state.screen === 'injury') app.render();
  }

  function injuryCard(i) {
    const part = i.body_part ? T('w_bp_' + i.body_part) : '';
    const photos = (i.evidence || []).filter((e) => e.kind === 'photo').length;
    const wit = (i.witnesses || []).filter((w) => w.confirmed_at).length;
    const bits = [part, T('wf_days_off', { n: i.days_lost }), Number(i.medical_cost) ? T('wf_cost', { n: num(i.medical_cost) }) : '',
      photos ? '📷 ' + T('wf_photos_n', { n: photos }) : '', wit ? '🤝 ' + T('wf_witness_n', { n: wit }) : ''].filter(Boolean);
    return `<div class="card wf-card" data-injury="${i.id}">
      <div class="wf-head"><b>🩹 ${esc(fmt(i.injury_date))}${i.injury_time ? ' · ' + esc(i.injury_time) : ''}</b>
      <span class="small muted">${esc([i.site, i.contractor].filter(Boolean).join(' · '))}</span></div>
      <p class="wf-what">${esc(i.what_happened)}</p>
      <div class="wf-bits">${bits.map((b) => `<span class="pill">${esc(b)}</span>`).join('')}</div>
      ${i.entry_hash ? `<div class="wf-hash small muted">#${esc(i.entry_id)} · ${esc(i.entry_hash.slice(0, 10))}…</div>` : ''}
      <div class="btn-row wf-actions">
        <button class="btn btn-ghost" data-action="wf-add-photo" data-entry="${esc(i.entry_id)}" data-eng="${esc(i.engagement_id || '')}">📷 ${esc(T('wf_add_photo'))}</button>
        <button class="btn btn-ghost" data-action="wf-witness" data-entry="${esc(i.entry_id)}">🤝 ${esc(T('wf_ask_witness'))}</button></div>
      <button class="btn btn-ghost" data-action="wf-record" data-id="${i.id}">🖨️ ${esc(T('wf_record_btn'))}</button></div>`;
  }

  app.screens.injury = () => {
    const list = S.injuries;
    let body;
    if (list === null || !S.strings) body = loading();
    else if (!list.length) body = `<div class="empty"><div class="ic">🩹</div><p>${esc(T('wf_none'))}</p></div>`;
    else body = `<h2>${esc(T('wf_list_title'))}</h2>${list.map(injuryCard).join('')}
      <button class="btn btn-ghost" data-action="wf-record" data-id="">🖨️ ${esc(T('wf_record_btn'))}</button>
      <button class="btn btn-primary wf-gap" data-action="wf-help" data-topic="injury">🤝 ${esc(T('wf_help_btn'))}</button>
      ${helpResult()}`;
    return `<h1>🩹 ${esc(T('wf_title'))}</h1>
      <div class="card wf-intro"><p>${esc(T('wf_intro'))}</p><div class="wf-row">${speakBtn('wf_intro')}
      <span class="small muted">${esc(T('wf_ask_note'))} ${verify()}</span></div></div>
      <button class="btn btn-red wf-big" data-action="wf-new">🩹 ${esc(T('wf_report'))}</button>${body}`;
  };

  function helpResult() {
    const r = S.helpResult; if (!r) return '';
    if (r.sent) return `<div class="card wf-ok">✓ ${esc(T('wf_help_sent'))}</div>`;
    const refs = (r.referrals || []).map((x) => `<div class="card hc-ref"><b>${esc(x.name)}</b>
      ${x.phone ? `<a class="wf-phone" href="tel:${esc(String(x.phone).replace(/[^0-9+]/g, ''))}">📞 ${esc(x.phone)}</a>` : ''}
      <div class="small muted">${esc(x.note || '')}</div>${verify()}</div>`).join('');
    return `<div class="card"><p>${esc(T('wf_no_helpdesk'))}</p>${refs}
      <button class="btn btn-primary" data-action="nav" data-to="help">🤝 ${esc(T('wf_link_helpdesk'))}</button></div>`;
  }

  /* ================================================================ injury form */
  function newForm() {
    return { what: '', date: todayIso(), dateMode: 'today', time: '', part: '', told: '', role: '', care: 'none', hospital: '',
      cost: '', paidBy: 'none', days: 0, photos: [], audio_id: null, transcript: '' };
  }
  app.loaders.injury_new = () => { ensureStrings(); if (!S.form) S.form = newForm(); app.render(); };
  const F = () => S.form || (S.form = newForm());

  app.screens.injury_new = () => {
    if (!S.strings) return loading();
    const f = F();
    const chip = (act, attr, on, label) => `<button class="chip wf-chip${on ? ' on' : ''}" data-action="${act}" ${attr} aria-pressed="${on}">${esc(label)}</button>`;
    const q = (key) => `<div class="wf-q"><label>${esc(T(key))}</label>${speakBtn(key)}</div>`;
    const dateChips = [['today', 'wf_today'], ['yesterday', 'wf_yesterday'], ['other', 'wf_other_date']]
      .map(([m, k]) => chip('wf-date-mode', `data-m="${m}"`, f.dateMode === m, T(k))).join('');
    const parts = BODY.map((p) => chip('wf-part', `data-p="${p}"`, f.part === p, BODY_ICON[p] + ' ' + T('w_bp_' + p))).join('');
    const roles = ROLES.map((r) => chip('wf-role', `data-r="${r}"`, f.role === r, T('wf_role_' + r))).join('');
    const care = CARE.map((c) => chip('wf-care', `data-c="${c}"`, f.care === c, T('w_care_' + c))).join('');
    const paid = PAID.map((p) => chip('wf-paid', `data-p="${p}"`, f.paidBy === p, T('w_pb_' + p))).join('');
    const thumbs = f.photos.map((p) => `<div class="wf-thumb"><img src="${p.url}" alt=""><button class="wf-x" data-action="wf-photo-x" data-id="${p.id}" aria-label="${esc(T('wf_remove'))}">✕</button></div>`).join('');
    return `<h1>🩹 ${esc(T('wf_new_title'))}</h1>
      <div class="card wf-intro"><p>${esc(T('wf_form_guide'))}</p>
      <button class="btn btn-ghost" data-action="wf-say" data-k="wf_form_guide">🔊 ${esc(T('wf_hear'))}</button></div>
      <div class="card">${q('wf_q_what')}
        <textarea class="input wf-ta" data-wf="what" rows="3" placeholder="${esc(T('wf_ph_what'))}">${esc(f.what)}</textarea>
        <button class="btn ${S.recording ? 'btn-red' : 'btn-ghost'}" data-action="wf-mic" id="wf-mic">${S.recording ? '⏹ ' + esc(T('wf_stop')) : '🎤 ' + esc(T('wf_speak'))}</button></div>
      <div class="card">${q('wf_q_when')}<div class="wf-chips">${dateChips}</div>
        ${f.dateMode === 'other' ? `<input class="input" type="date" data-wf="date" max="${todayIso()}" value="${esc(f.date)}">` : ''}
        <label class="small muted">${esc(T('wf_time'))}</label><input class="input" type="time" data-wf="time" value="${esc(f.time)}"></div>
      <div class="card">${q('wf_q_part')}<div class="wf-chips">${parts}</div></div>
      <div class="card">${q('wf_q_told')}<div class="wf-chips">${roles}</div>
        ${f.role !== 'nobody' ? `<input class="input" data-wf="told" maxlength="80" placeholder="${esc(T('wf_ph_told'))}" value="${esc(f.told)}">` : ''}</div>
      <div class="card">${q('wf_q_care')}<div class="wf-chips">${care}</div>
        ${f.care === 'hospital' ? `<input class="input" data-wf="hospital" maxlength="120" placeholder="${esc(T('wf_ph_hospital'))}" value="${esc(f.hospital)}">` : ''}</div>
      <div class="card">${q('wf_q_cost')}<input class="input" type="number" inputmode="numeric" min="0" data-wf="cost" placeholder="₹" value="${esc(f.cost)}">
        <div class="wf-chips">${paid}</div></div>
      <div class="card">${q('wf_q_days')}<div class="wf-stepper">
        <button class="btn btn-ghost" data-action="wf-days" data-d="-1" aria-label="-1">−</button><b class="wf-days">${num(f.days)}</b>
        <button class="btn btn-ghost" data-action="wf-days" data-d="1" aria-label="+1">＋</button></div></div>
      <div class="card">${q('wf_q_photo')}<div class="wf-thumbs">${thumbs}</div>
        ${S.uploading ? `<p class="muted">${esc(T('wf_uploading'))}</p>` : ''}
        <div class="btn-row"><button class="btn btn-ghost" data-action="wf-pick" data-cam="1">📷 ${esc(T('wf_take_photo'))}</button>
        <button class="btn btn-ghost" data-action="wf-pick" data-cam="">🖼️ ${esc(T('wf_gallery'))}</button></div></div>
      <p class="small muted">${esc(T('wf_chain_note'))}</p>
      <button class="btn btn-green wf-big" data-action="wf-save" id="wf-save">✓ ${esc(T('wf_save'))}</button>`;
  };

  // keep what is typed (the screen re-renders after chip taps)
  document.addEventListener('input', (ev) => {
    const el = ev.target && ev.target.closest && ev.target.closest('[data-wf]'); if (!el || !S.form) return;
    const k = el.dataset.wf; S.form[k] = el.value;
  });
  document.addEventListener('change', (ev) => {
    const el = ev.target && ev.target.closest && ev.target.closest('[data-wf]'); if (!el || !S.form) return;
    S.form[el.dataset.wf] = el.value;
  });

  /* ---------- photos ---------- */
  const inputs = {};
  function ensureInputs() {
    if (inputs.cam) return;
    const mk = (cap) => {
      const i = document.createElement('input');
      i.type = 'file'; i.accept = 'image/*'; if (cap) i.setAttribute('capture', 'environment');
      i.style.cssText = 'position:fixed;left:-9999px;opacity:0;width:1px;height:1px'; i.tabIndex = -1; i.setAttribute('aria-hidden', 'true');
      i.addEventListener('change', () => { const f = i.files && i.files[0]; i.value = ''; if (f) onPicked(f); });
      document.body.appendChild(i); return i;
    };
    inputs.cam = mk(true); inputs.gal = mk(false);
  }
  let photoCtx = null;   // {entryId, engagementId} when adding to a saved injury, else null (new form)
  async function uploadPhoto(file, ctx) {
    const blob = await compressImage(file);
    const hash = await sha256Hex(blob);
    const fd = new FormData();
    fd.append('file', blob, 'photo.jpg'); fd.append('kind', 'injury');
    if (hash) fd.append('client_sha256', hash);
    if (ctx && ctx.entryId) fd.append('entry_id', String(ctx.entryId));
    if (ctx && ctx.engagementId) fd.append('engagement_id', String(ctx.engagementId));
    const rec = await app.api.postForm(`/workers/${wid()}/evidence/photo`, fd, 90000);
    return { rec, blob };
  }
  async function onPicked(file) {
    const ctx = photoCtx; S.uploading = true; app.render();
    try {
      const { rec, blob } = await uploadPhoto(file, ctx);
      if (ctx) { app.toast('✓ ' + T('wf_add_photo'), 'ok', 2000); S.uploading = false; await loadInjuries(); return; }
      F().photos.push({ id: rec.id, url: URL.createObjectURL(blob) });
    } catch (e) { app.toast(app.errMsg(e), 'err'); }
    S.uploading = false; app.render();
  }

  /* ---------- speaking the "what happened" ---------- */
  async function toggleMic(btn) {
    if (S.recording) {
      S.recording = false; btn.disabled = true;
      const r = await app.recorder.stop();
      try {
        if (r && r.ms > 600 && r.blob.size > 500) {
          const out = await app.recorder.transcribe(r, state.lang, wid());   // the voice is preserved as evidence
          const t = ((out && out.transcript) || '').trim(); const f = F();
          if (t) { f.what = (f.what ? f.what + ' ' : '') + t; f.transcript = (f.transcript ? f.transcript + ' ' : '') + t; }
          if (out && out.audio_id) f.audio_id = out.audio_id;
        }
      } catch (e) { app.toast(e && e.status === 503 ? T('key_missing') : app.errMsg(e), '', 5000); }
      btn.disabled = false; app.render(); return;
    }
    if (app.recorder.isBusy()) return;
    try { if (await app.recorder.start({ onAuto: () => { const b = $('#wf-mic'); if (b && S.recording) toggleMic(b); } })) { S.recording = true; app.render(); } }
    catch (e) { app.toast(T('mic_denied'), 'err'); }
  }

  async function saveForm(btn) {
    const f = F();
    if (!(f.what || '').trim()) { app.toast(T('wf_need_what'), 'err'); app.speak(T('wf_need_what'), state.lang, null, { quiet: true }); return; }
    await app.guard(btn, async () => {
      const date = f.dateMode === 'today' ? todayIso() : f.dateMode === 'yesterday' ? addDays(todayIso(), -1) : (f.date || todayIso());
      const body = {
        what_happened: f.what.trim(), injury_date: date, injury_time: f.time || null, body_part: f.part || null,
        told_name: f.role === 'nobody' ? null : (f.told || '').trim() || null, told_role: ['contractor', 'supervisor', 'owner'].includes(f.role) ? f.role : null,
        care: f.care, hospital_name: f.care === 'hospital' ? (f.hospital || '').trim() || null : null,
        medical_cost: Number(f.cost) || 0, medical_paid_by: f.paidBy, days_lost: Number(f.days) || 0,
        evidence_ids: f.photos.map((p) => p.id), audio_id: f.audio_id || null, transcript: f.transcript || null, language: lang(),
      };
      await app.api.post(`/workers/${wid()}/injuries`, body, 30000);
      f.photos.forEach((p) => { try { URL.revokeObjectURL(p.url); } catch (e) { /* ignore */ } });
      S.form = null; S.injuries = null; S.helpResult = null;
      app.toast('✓ ' + T('wf_saved'), 'ok', 4000);
      app.speak(T('wf_saved'), state.lang, null, { quiet: true });
      app.loadData(true);
      app.go('injury');
    });
  }

  async function askWitness(entryId, btn) {
    await app.guard(btn, async () => {
      const w = await app.api.post(`/workers/${wid()}/entries/${entryId}/witness`, {}, 20000);
      if (app.evidence && app.evidence.showWitness) app.evidence.showWitness(w);
    });
  }

  /* ================================================================ benefits */
  app.loaders.benefits = async () => { ensureStrings(); S.helpResult = null; await loadBenefits(); };
  async function loadBenefits() {
    if (!wid() || S.benLoading) return;
    S.benLoading = true;
    try { S.benefits = await app.api.get(`/workers/${wid()}/welfare/benefits`); }
    catch (e) { app.toast(app.errMsg(e), 'err'); }
    S.benLoading = false;
    if (state.screen === 'benefits') app.render();
  }
  const docKey = () => 'hisaab_w_docs_' + wid();
  const loadChecks = () => { try { return JSON.parse(app.store.get(docKey()) || '{}'); } catch (e) { return {}; } };

  function stepList(prefix, n) {
    return Array.from({ length: n }, (_, i) => {
      const k = `w_${prefix}_${i + 1}`;
      return `<li class="wf-step"><div><b class="small muted">${esc(T('wb_step', { n: i + 1 }))}</b><p>${esc(T(k))}</p></div>${speakBtn(k)}</li>`;
    }).join('');
  }

  app.screens.benefits = () => {
    const b = S.benefits;
    if (!b || !S.strings) return `<h1>🎁 ${esc(T('wb_title'))}</h1>${loading()}`;
    const d = b.days; const pct = Math.min(100, Math.round((d.construction / d.need) * 100));
    const checks = loadChecks();
    const engs = b.engagements.map((e) => `<div class="wf-eng"><div><b>${esc(e.site || e.contractor || '—')}</b>
      <div class="small muted">${esc(e.contractor || '')} · ${esc(e.first)} → ${esc(e.last)} · ${num(e.days)}</div></div>
      <div class="wf-seg"><button class="chip wf-chip${e.work_type === 'construction' ? ' on' : ''}" data-action="wf-wtype" data-eng="${esc(e.engagement_id ?? '')}" data-t="construction">${esc(T('wb_type_construction'))}</button>
      <button class="chip wf-chip${e.work_type === 'other' ? ' on' : ''}" data-action="wf-wtype" data-eng="${esc(e.engagement_id ?? '')}" data-t="other">${esc(T('wb_type_other'))}</button></div></div>`).join('');
    const docs = b.documents.map((k) => `<label class="wf-check"><input type="checkbox" data-action="wf-doc" data-k="${esc(k)}" ${checks[k] ? 'checked' : ''}><span>${esc(T('w_' + k))}</span></label>`).join('');
    return `<h1>🎁 ${esc(T('wb_title'))}</h1>
      <div class="card wf-days-card"><div class="lbl">${esc(T('wb_days_label'))}</div>
        <div class="wf-bignum">${num(d.total)}</div>
        <div class="wf-prog" role="progressbar" aria-valuenow="${d.construction}" aria-valuemax="${d.need}"><i style="width:${pct}%"></i></div>
        <p class="wf-line"><b>${esc(T('wb_construction_n', { n: num(d.construction) }))}</b></p>
        <p class="small muted">${esc(T('wb_need', { n: d.need }))} <span class="wf-verify">${esc(T('wb_verify90'))}</span></p>
        <p class="${d.enough ? 'wf-good' : 'wf-warn'}">${d.enough ? '✓ ' + esc(T('wb_enough')) : '⏳ ' + esc(T('wb_short', { n: d.short_by }))}</p>
        <button class="btn btn-ghost" data-action="wf-say-text" data-text="${esc(b.speak)}">🔊 ${esc(T('wb_summary'))}</button>
        <p class="small muted">${esc(T('wb_ledger_note'))}</p></div>
      ${engs ? `<div class="card"><h2>${esc(T('wb_where'))}</h2>${engs}<p class="small muted">${esc(T('wb_assumed'))}</p></div>` : ''}
      <div class="card"><h2>🪪 ${esc(T('wb_eshram_h'))}</h2><p><b>${esc(T('wb_free'))}</b></p>
        <ol class="wf-steps">${stepList('g_eshram', 4)}</ol>
        <a class="btn btn-ghost" href="${esc(b.eshram.url)}" target="_blank" rel="noopener">🌐 ${esc(T('wb_open_site'))}</a></div>
      <div class="card"><h2>🏗️ ${esc(T('wb_bocw_h'))} ${verify()}</h2>
        <ol class="wf-steps">${stepList('g_bocw', 5)}</ol></div>
      <div class="card"><h2>📋 ${esc(T('wb_docs_h'))}</h2>${docs}<p class="small muted">${esc(T('wb_no_aadhaar'))}</p></div>
      <button class="btn btn-primary" data-action="wf-cert">📄 ${esc(T('wb_cert_btn'))}</button>
      <button class="btn btn-ghost wf-gap" data-action="wf-hear-all">🔊 ${esc(T('wb_hear_all'))}</button>
      <button class="btn btn-green wf-gap" data-action="wf-help" data-topic="bocw">🤝 ${esc(T('wb_ask_help'))}</button>
      ${helpResult()}
      ${app.wreg ? app.wreg.entry() : ''}
      ${b.injuries.count ? `<div class="card"><p>🩹 ${esc(T('wb_injuries_note', { n: b.injuries.count }))} ${verify()}</p>
        <button class="btn btn-ghost" data-action="nav" data-to="injury">${esc(T('wf_title'))}</button></div>` : ''}`;  // welfare-reg: entry button to the registration helper is added above
  };

  /* ================================================================ actions */
  Object.assign(app.actions, {
    'wf-new'() { S.form = newForm(); app.go('injury_new'); },
    'wf-say'(el) { app.speak(T(el.dataset.k), state.lang, el); },
    'wf-say-text'(el) { app.speak(el.dataset.text, lang(), el); },
    'wf-date-mode'(el) { const f = F(); f.dateMode = el.dataset.m; if (f.dateMode === 'other' && !f.date) f.date = todayIso(); app.render(); },
    'wf-part'(el) { const f = F(); f.part = f.part === el.dataset.p ? '' : el.dataset.p; app.render(); },
    'wf-role'(el) { const f = F(); f.role = f.role === el.dataset.r ? '' : el.dataset.r; if (f.role === 'nobody') f.told = ''; app.render(); },
    'wf-care'(el) { F().care = el.dataset.c; app.render(); },
    'wf-paid'(el) { F().paidBy = el.dataset.p; app.render(); },
    'wf-days'(el) { const f = F(); f.days = Math.max(0, Math.min(365, (Number(f.days) || 0) + Number(el.dataset.d))); app.render(); },
    'wf-pick'(el) { photoCtx = null; ensureInputs(); (el.dataset.cam ? inputs.cam : inputs.gal).click(); },
    'wf-add-photo'(el) { photoCtx = { entryId: el.dataset.entry, engagementId: el.dataset.eng }; ensureInputs(); inputs.cam.click(); },
    'wf-photo-x'(el) {
      const f = F(); const id = Number(el.dataset.id); const p = f.photos.find((x) => x.id === id);
      f.photos = f.photos.filter((x) => x.id !== id); app.render();
      app.api.post(`/workers/${wid()}/evidence/${id}/withdraw`, {}).catch(() => {});
      if (p) try { URL.revokeObjectURL(p.url); } catch (e) { /* ignore */ }
    },
    'wf-mic'(el) { toggleMic(el); },
    'wf-save'(el) { saveForm(el); },
    'wf-witness'(el) { askWitness(Number(el.dataset.entry), el); },
    'wf-record'(el) { openPage(`/workers/${wid()}/injuries/record${el.dataset.id ? '?injury_id=' + el.dataset.id : ''}`); },
    'wf-cert'() { openPage(`/workers/${wid()}/welfare/work-days-certificate`); },
    'wf-help'(el) {
      app.guard(el, async () => {
        S.helpResult = await app.api.post(`/workers/${wid()}/welfare/help`, { topic: el.dataset.topic }, 30000);
        app.render();
        if (S.helpResult.sent) app.toast('✓ ' + T('wf_help_sent'), 'ok', 3000);
      });
    },
    'wf-wtype'(el) {
      app.guard(el, async () => {
        const eng = el.dataset.eng === '' ? null : Number(el.dataset.eng);
        await app.api.request(`/workers/${wid()}/welfare/work-type`, { method: 'PUT', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ engagement_id: eng, work_type: el.dataset.t }) });
        S.benLoading = false; await loadBenefits();
      });
    },
    'wf-doc'(el) { const c = loadChecks(); c[el.dataset.k] = el.checked; app.store.set(docKey(), JSON.stringify(c)); },
    'wf-hear-all'(el) {
      const keys = ['w_g_eshram_title', 'w_g_eshram_1', 'w_g_eshram_2', 'w_g_eshram_3', 'w_g_eshram_4', 'w_g_bocw_title', 'w_g_bocw_1', 'w_g_bocw_2', 'w_g_bocw_3', 'w_g_bocw_4', 'w_g_bocw_5'];
      app.speak(keys.map((k) => T(k)).join(' '), state.lang, el);
    },
  });
  // checkbox inputs fire "change", not "click": the delegated click handler still sees the click on the input
  // (it carries data-action), so wf-doc runs once per toggle.

  /* ================================================================ entry points */
  app.slots.moreItems.push({ id: 'injury', icon: '🩹', labelKey: 'wf_more_injury', screen: 'injury' });
  app.slots.moreItems.push({ id: 'benefits', icon: '🎁', labelKey: 'wf_more_benefits', screen: 'benefits' });
  app.slots.homeTop.push(() => (state.worker ? `<div class="wf-quick">
    <button class="wf-qbtn red" data-action="wf-new" aria-label="${esc(T('wf_report'))}">🩹 ${esc(T('wf_chip_injury'))}</button>
    <button class="wf-qbtn" data-action="nav" data-to="benefits" aria-label="${esc(T('wf_more_benefits'))}">🎁 ${esc(T('wf_chip_benefits'))}</button></div>` : ''));
  app.slots.complaintExtras.push(() => {
    const n = state.summary && state.summary.injuries && state.summary.injuries.count;
    return n ? `<div class="card wf-ok">🩹 ${esc(T('wf_complaint_note', { n }))}</div>` : '';
  });
  app.hooks.onBoot.push(() => { ensureStrings(); });
  app.hooks.onScreen.push((name) => { if (name === 'injury_new' && !S.form) S.form = newForm(); });
  if (app.ledgerTypes && app.ledgerTypes.icon) app.ledgerTypes.icon.injury = '🩹';
}
