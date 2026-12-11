// Feature module: evidence. Original voice + photos + co-worker witnesses.
// Backend: backend/app/routes/evidence.py. Contract: docs/dev/FEATURE_CONTRACT.md.
import { strings, KINDS, KIND_ICON } from '../evidence/strings.js';
import { sha256Hex, compressImage } from '../evidence/media.js';

const PUBLIC_BASE = 'https://hisaab-indol-six.vercel.app';

export function register(app) {
  const { state, esc, T, $ } = app;
  app.addStrings(strings);
  const ev = state.evidence = { list: null, summary: null, loading: false, pending: [], pendingFor: null, kind: 'upi_receipt', sheet: null };
  const urlCache = new Map();   // evidence id -> Promise<objectURL>
  let audio = null;
  const wid = () => state.worker && state.worker.id;
  const kindLabel = (k) => T('ev_kind_' + k);
  const shortHash = (h) => (h ? h.slice(0, 8) + '…' + h.slice(-4) : '');
  const fmtTime = (iso) => { const d = new Date(iso); return isNaN(d) ? '' : d.toLocaleString(state.lang, { day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit' }); };

  /* ---------- fetching bytes (img/audio tags cannot send the auth header) ---------- */
  async function fetchBlob(path) {
    let opts = {};
    for (const h of app.hooks.beforeRequest) opts = (await h(opts, path)) || opts;
    const res = await fetch('/api' + path, opts);
    if (!res.ok) throw new Error('HTTP ' + res.status);
    return res.blob();
  }
  function blobUrl(id, quiet) {
    if (!urlCache.has(id)) {
      const p = fetchBlob(`/workers/${wid()}/evidence/${id}/file${quiet ? '?quiet=true' : ''}`).then((b) => URL.createObjectURL(b));
      p.catch(() => urlCache.delete(id));
      urlCache.set(id, p);
    }
    return urlCache.get(id);
  }
  function hydrateImages(root) {
    (root || document).querySelectorAll('img[data-ev-img]').forEach((img) => {
      if (img.getAttribute('src')) return;
      blobUrl(Number(img.dataset.evImg), true).then((u) => { img.src = u; }).catch(() => { img.alt = '⚠️'; });
    });
  }

  /* ---------- data ---------- */
  async function loadEvidence() {
    if (!wid() || ev.loading) return;
    ev.loading = true;
    try {
      const [list, summary] = await Promise.all([app.api.get(`/workers/${wid()}/evidence`), app.api.get(`/workers/${wid()}/evidence/summary`)]);
      ev.list = list; ev.summary = summary;
    } catch (e) { ev.error = app.errMsg(e); if (!ev.list) ev.list = []; }
    ev.loading = false;
    if (state.screen === 'evidence' || state.screen === 'ledger') app.render();
  }
  const invalidate = () => { ev.list = null; ev.summary = null; };
  app.loaders.evidence = () => { ev.list = null; loadEvidence(); };

  /* ---------- screen ---------- */
  function itemHtml(e) {
    const isPhoto = e.kind === 'photo';
    const title = isPhoto ? `${KIND_ICON[e.subkind] || '📷'} ${kindLabel(e.subkind || 'other')}` : e.kind === 'witness_voice' ? `🤝 ${T('ev_witness_voice')}` : `🎙️ ${T('ev_voice_note')}`;
    const thumb = isPhoto ? `<button class="ev-thumb" data-action="ev-open" data-id="${e.id}" aria-label="${esc(title)}"><img data-ev-img="${e.id}" alt="" loading="lazy"></button>`
      : `<button class="ev-thumb voice" data-action="ev-play" data-id="${e.id}" aria-label="${esc(T('ev_play'))}">▶</button>`;
    const match = e.hash_match === true ? `<span class="ev-ok">✔ ${esc(T('ev_match_ok'))}</span>` : e.hash_match === false ? `<span class="ev-bad">⚠️ ${esc(T('ev_match_bad'))}</span>` : '';
    return `<div class="ev-item">${thumb}<div class="ev-info"><b>${esc(title)}</b>
      <span class="small muted">${esc(fmtTime(e.received_at))}${e.entry_id ? ` · ${esc(T('ev_entry'))} #${e.entry_id}` : ''}</span>
      ${e.caption ? `<span class="ev-cap">${esc(e.caption)}</span>` : ''}
      <span class="ev-hash" title="${esc(e.sha256)}">🔏 ${esc(T('ev_fingerprint'))}: ${esc(shortHash(e.sha256))}</span>${match}
      <button class="link-btn ev-wd" data-action="ev-withdraw" data-id="${e.id}">${esc(T('ev_withdraw'))}</button></div></div>`;
  }
  app.screens.evidence = () => {
    const chips = KINDS.map((k) => `<button class="chip ev-chip${ev.kind === k ? ' on' : ''}" data-action="ev-pick-kind" data-kind="${k}" aria-pressed="${ev.kind === k}">${KIND_ICON[k]} ${esc(kindLabel(k))}</button>`).join('');
    const add = `<div class="card ev-add"><b>${esc(T('ev_choose_kind'))}</b><div class="ev-chips">${chips}</div>
      <div class="btn-row"><button class="btn btn-primary" data-action="ev-add" id="ev-add-btn">📷 ${esc(T('ev_add_photo'))}</button>
      <button class="btn btn-ghost" data-action="ev-add-gallery">🖼️ ${esc(T('ev_from_gallery'))}</button></div></div>`;
    let body;
    if (ev.list === null) body = `<div class="center-load"><div class="spinner"></div></div>`;
    else if (!ev.list.length) body = `<div class="empty"><div class="ic">📎</div><p>${esc(T('ev_empty'))}</p></div>`;
    else body = ev.list.map(itemHtml).join('');
    return `<h1>📎 ${esc(T('ev_title'))}</h1>${add}${body}
      <a class="btn btn-ghost ev-cert" href="/api/workers/${wid()}/evidence/certificate" target="_blank" rel="noopener">⚖️ ${esc(T('ev_open_cert'))}</a>`;
  };
  app.slots.moreItems.push({ id: 'evidence', icon: '📎', labelKey: 'ev_title', screen: 'evidence' });
  app.hooks.afterRender.push((root) => hydrateImages(root));

  /* ---------- photo capture sheet ---------- */
  const inputs = {};
  function ensureInputs() {
    if (inputs.cam) return;
    const mk = (cap) => {
      const i = document.createElement('input');
      i.type = 'file'; i.accept = 'image/*'; if (cap) i.setAttribute('capture', 'environment');
      i.className = 'ev-file'; i.tabIndex = -1; i.setAttribute('aria-hidden', 'true');
      i.addEventListener('change', () => { const f = i.files && i.files[0]; i.value = ''; if (f) onPicked(f); });
      document.body.appendChild(i); return i;
    };
    inputs.cam = mk(true); inputs.gal = mk(false);
  }
  function startPhoto(ctx, gallery) {
    ensureInputs(); ev.ctx = ctx;
    (gallery ? inputs.gal : inputs.cam).click();
  }
  async function onPicked(file) {
    const ctx = ev.ctx || {};
    app.busyOverlay('ev_preparing');
    try {
      const blob = await compressImage(file);
      const hash = await sha256Hex(blob);
      app.overlay(null);
      openSheet({ blob, hash, url: URL.createObjectURL(blob), kind: ctx.kind || ev.kind, ctx });
    } catch (e) { app.overlay(null); app.toast(T('ev_bad_image'), 'err'); }
  }
  function sheetEl() {
    let s = $('#ev-sheet'); if (s) return s;
    s = document.createElement('div'); s.id = 'ev-sheet'; s.className = 'ev-sheet'; s.hidden = true;
    s.setAttribute('role', 'dialog'); s.setAttribute('aria-modal', 'true');
    ($('#shell') || document.body).appendChild(s); return s;
  }
  function closeSheet() {
    if (ev.sheet && ev.sheet.url) URL.revokeObjectURL(ev.sheet.url);
    ev.sheet = null; const s = $('#ev-sheet'); if (s) { s.hidden = true; s.innerHTML = ''; }
  }
  function openSheet(sh) {
    ev.sheet = sh; const s = sheetEl(); s.hidden = false;
    const chips = KINDS.map((k) => `<button class="chip ev-chip${sh.kind === k ? ' on' : ''}" data-action="ev-sheet-kind" data-kind="${k}" aria-pressed="${sh.kind === k}">${KIND_ICON[k]} ${esc(kindLabel(k))}</button>`).join('');
    s.innerHTML = `<div class="ev-sheet-in"><h1>📷 ${esc(T('ev_add_photo'))}</h1><img class="ev-preview" src="${sh.url}" alt="">
      <div class="ev-chips">${chips}</div>
      <div class="ev-capwrap"><input class="input" id="ev-caption" maxlength="200" placeholder="${esc(T('ev_caption_ph'))}" aria-label="${esc(T('ev_caption_ph'))}">
      <button class="speak" id="ev-cap-mic" data-action="ev-cap-mic" aria-label="${esc(T('ev_speak_caption'))}">🎤</button></div>
      <div class="btn-row"><button class="btn btn-ghost" data-action="ev-sheet-cancel">${esc(T('ev_cancel'))}</button>
      <button class="btn btn-green" data-action="ev-sheet-save" id="ev-save-btn">✓ ${esc(T('ev_save_photo'))}</button></div></div>`;
  }
  async function saveSheet(btn) {
    const sh = ev.sheet; if (!sh) return;
    await app.guard(btn, async () => {
      const fd = new FormData();
      fd.append('file', sh.blob, 'photo.jpg'); fd.append('kind', sh.kind);
      const cap = ($('#ev-caption') || {}).value || ''; if (cap.trim()) fd.append('caption', cap.trim());
      if (sh.hash) fd.append('client_sha256', sh.hash);
      if (sh.ctx.entryId) fd.append('entry_id', String(sh.ctx.entryId));
      if (sh.ctx.engagementId) fd.append('engagement_id', String(sh.ctx.engagementId));
      const rec = await app.api.postForm(`/workers/${wid()}/evidence/photo`, fd, 90000);
      if (sh.ctx.pending) { if (ev.pendingFor !== state.draftMeta) ev.pending = []; ev.pendingFor = state.draftMeta; ev.pending.push(rec.id); }
      closeSheet(); invalidate();
      app.toast('✓ ' + T('ev_photo_saved'), 'ok', 2500);
      if (state.screen === 'evidence') loadEvidence(); else if (state.screen === 'ledger') { loadEvidence(); } else app.render();
    });
  }
  let capRec = false;
  async function capMic(btn) {
    if (capRec) {
      capRec = false; btn.classList.remove('on'); btn.disabled = true;
      const r = await app.recorder.stop();
      try {
        if (r && r.ms > 600 && r.blob.size > 500) {
          const out = await app.recorder.transcribe(r, state.lang, null);   // null worker: the caption audio is not stored as evidence
          const t = (out && out.transcript || '').trim(); const f = $('#ev-caption'); if (t && f) f.value = t;
        }
      } catch (e) { app.toast(e && e.status === 503 ? T('key_missing') : app.errMsg(e), '', 5000); }
      btn.disabled = false; return;
    }
    if (app.recorder.isBusy()) return;
    try { if (await app.recorder.start({ onAuto: () => capMic(btn) })) { capRec = true; btn.classList.add('on'); } }
    catch (e) { app.toast(T('mic_denied'), 'err'); }
  }

  /* ---------- playing / viewing ---------- */
  async function play(id, btn) {
    if (audio) { try { audio.pause(); } catch (e) { /* ignore */ } audio = null; }
    try {
      const b = await fetchBlob(`/workers/${wid()}/evidence/${id}/file`);
      audio = new Audio(URL.createObjectURL(b)); await audio.play();
    } catch (e) { app.toast(T('error'), 'err'); }
  }
  async function openPhoto(id) {
    const s = sheetEl(); s.hidden = false; s.innerHTML = `<div class="ev-sheet-in"><div class="center-load"><div class="spinner"></div></div></div>`;
    try {
      const b = await fetchBlob(`/workers/${wid()}/evidence/${id}/file`);   // logged as 'viewed'
      const u = URL.createObjectURL(b); ev.sheet = { url: u };
      s.innerHTML = `<div class="ev-sheet-in"><img class="ev-preview big" src="${u}" alt=""><button class="btn btn-ghost" data-action="ev-sheet-cancel">${esc(T('ev_cancel'))}</button></div>`;
    } catch (e) { closeSheet(); app.toast(T('error'), 'err'); }
  }

  /* ---------- witness ---------- */
  function baseUrl() {
    const h = location.hostname;
    const cfgBase = state.cfg && state.cfg.public_base_url;
    if (/^https?:$/.test(location.protocol) && h !== 'localhost' && h !== '127.0.0.1') return location.origin;
    return app.store.get('hisaab_public_url') || cfgBase || PUBLIC_BASE;
  }
  function showWitness(w) {
    const link = `${baseUrl()}/witness.html?code=${w.code}`;
    const msg = T('ev_witness_msg', { link, code: w.code });
    const s = sheetEl(); s.hidden = false; ev.sheet = { witness: w, link, msg };
    s.innerHTML = `<div class="ev-sheet-in ev-wit"><h1>🤝 ${esc(T('ev_witness_ask'))}</h1><p>${esc(T('ev_witness_hint'))}</p>
      <div class="ev-code" aria-label="${esc(T('ev_code'))}">${esc(w.code)}</div><div class="small muted ev-link">${esc(link)}</div>
      <div class="btn-row"><button class="speak" data-action="ev-say-code" aria-label="${esc(T('ev_code'))}">🔊</button>
      <button class="btn btn-wa" data-action="ev-share">📤 ${esc(T('ev_share'))}</button></div>
      <button class="btn btn-ghost" data-action="ev-copy">📋 ${esc(T('ev_copy'))}</button>
      <button class="btn btn-ghost" data-action="ev-sheet-cancel">${esc(T('ev_cancel'))}</button></div>`;
  }
  async function askWitness(entryId) {
    const w = await app.api.post(`/workers/${wid()}/entries/${entryId}/witness?lang=${encodeURIComponent(state.lang)}`, {});
    showWitness(w);
  }

  /* ---------- ledger + confirm slots ---------- */
  app.slots.ledgerEntryExtras.push((e) => {
    const s = ((ev.summary && ev.summary.by_entry) || {})[String(e.id)] || {};
    const b = [];
    if (e.audio_id) b.push(`<button class="ev-b" data-action="ev-play" data-id="${e.audio_id}" aria-label="${esc(T('ev_play'))}">🎙️ ▶</button>`);
    const photos = (s.photo || 0);
    if (photos) b.push(`<button class="ev-b" data-action="nav" data-to="evidence" aria-label="${esc(T('ev_title'))}">📷 ${photos}</button>`);
    if (s.witnesses) b.push(`<span class="ev-b ok">🤝 ${esc(T('ev_confirmed_by', { n: s.witnesses }))}</span>`);
    b.push(`<button class="ev-b add" data-action="ev-add-entry" data-entry="${e.id}" data-eng="${esc(e.engagement_id || '')}" aria-label="${esc(T('ev_add_photo'))}">📷＋</button>`);
    b.push(`<button class="ev-b add" data-action="ev-witness" data-entry="${e.id}" aria-label="${esc(T('ev_witness_ask'))}">🤝＋</button>`);
    return `<div class="ev-badges">${b.join('')}</div>`;
  });
  app.slots.confirmExtras.push(() => {
    const ids = ev.pendingFor === state.draftMeta ? ev.pending : [];
    const thumbs = ids.map((id) => `<img class="ev-mini" data-ev-img="${id}" alt="">`).join('');
    return `<div class="card ev-confirm"><button class="btn btn-ghost" data-action="ev-add-confirm">📷 ${esc(T('ev_add_photo_confirm'))}</button>
      ${ids.length ? `<div class="ev-attached">✔ ${esc(T('ev_photos_attached', { n: ids.length }))} ${thumbs}</div>` : ''}</div>`;
  });
  app.hooks.afterData.push((screen) => { if (screen === 'ledger') { ev.summary = null; loadEvidence(); } });

  /* ---------- hooks into the save / upload flow ---------- */
  app.hooks.beforeRequest.push(async (opts, path) => {   // browser-side SHA-256 of the recording
    try {
      if (path === '/transcribe' && opts && opts.body instanceof FormData && !opts.body.has('client_sha256')) {
        const f = opts.body.get('audio'); const h = f ? await sha256Hex(f) : null;
        if (h) opts.body.append('client_sha256', h);
      }
    } catch (e) { /* hash is a bonus; never block the upload */ }
    return opts;
  });
  app.hooks.beforeSave.push(async (entry) => {
    const tr = state.draftMeta && state.draftMeta.transcribe;
    if (tr && tr.audio_id && entry.audio_id == null) entry.audio_id = tr.audio_id;
    if (ev.pendingFor === state.draftMeta && ev.pending.length) entry.evidence_ids = [...ev.pending];
    return entry;
  });
  app.hooks.afterSave.push(async () => { ev.pending = []; ev.pendingFor = null; invalidate(); });

  /* ---------- actions ---------- */
  Object.assign(app.actions, {
    'ev-pick-kind'(el) { ev.kind = el.dataset.kind; document.querySelectorAll('.ev-add .ev-chip').forEach((c) => { const on = c.dataset.kind === ev.kind; c.classList.toggle('on', on); c.setAttribute('aria-pressed', on); }); },
    'ev-add'() { startPhoto({ kind: ev.kind }, false); },
    'ev-add-gallery'() { startPhoto({ kind: ev.kind }, true); },
    'ev-add-confirm'() { startPhoto({ kind: 'upi_receipt', pending: true }, false); },
    'ev-add-entry'(el) { startPhoto({ kind: ev.kind, entryId: Number(el.dataset.entry), engagementId: el.dataset.eng ? Number(el.dataset.eng) : null }, false); },
    'ev-sheet-kind'(el) { if (!ev.sheet) return; ev.sheet.kind = el.dataset.kind; document.querySelectorAll('#ev-sheet .ev-chip').forEach((c) => { const on = c.dataset.kind === ev.sheet.kind; c.classList.toggle('on', on); c.setAttribute('aria-pressed', on); }); },
    'ev-sheet-cancel'() { if (capRec) app.recorder.cancel(); capRec = false; closeSheet(); },
    'ev-sheet-save'(el) { saveSheet(el); },
    'ev-cap-mic'(el) { capMic(el); },
    'ev-play'(el) { play(Number(el.dataset.id), el); },
    'ev-open'(el) { openPhoto(Number(el.dataset.id)); },
    'ev-withdraw'(el) {
      if (!window.confirm(T('ev_withdraw_q'))) return;
      app.guard(el, async () => { await app.api.post(`/workers/${wid()}/evidence/${el.dataset.id}/withdraw`, {}); invalidate(); await loadEvidence(); });
    },
    'ev-witness'(el) { app.guard(el, () => askWitness(Number(el.dataset.entry))); },
    'ev-say-code'() { const w = ev.sheet && ev.sheet.witness; if (w) app.speak(w.code.split('').join(' '), state.lang); },
    'ev-share'() {
      const sh = ev.sheet; if (!sh || !sh.witness) return;
      if (navigator.share) navigator.share({ text: sh.msg }).catch(() => {});
      else window.open('https://wa.me/?text=' + encodeURIComponent(sh.msg), '_blank', 'noopener');
    },
    'ev-copy'() {
      const sh = ev.sheet; if (!sh || !sh.msg) return;
      const done = () => app.toast('✓ ' + T('ev_copied'), 'ok', 1800);
      if (navigator.clipboard) navigator.clipboard.writeText(sh.msg).then(done, () => {}); else done();
    },
  });

  /* ---------- hook for the voice agent: ui = {go:'evidence', evidence_action, ...} ---------- */
  app.evidence = {
    handleUi(ui) {
      if (!ui) return;
      if (ui.kind) ev.kind = ui.kind;
      if (ui.evidence_action === 'play' && ui.evidence_id) { if (state.screen !== 'evidence') app.go('evidence'); play(Number(ui.evidence_id)); }
      else if (ui.evidence_action === 'share_witness' && ui.code) showWitness({ code: ui.code, entry_id: ui.entry_id });
      else if (ui.evidence_action === 'add_photo') { app.go('evidence'); app.toast('📷 ' + T('ev_add_photo'), '', 5000); setTimeout(() => { const b = $('#ev-add-btn'); if (b) { b.scrollIntoView({ block: 'center' }); b.focus(); } }, 150); }
    },
    startPhoto, showWitness, reload: () => { invalidate(); return loadEvidence(); },
  };
}
