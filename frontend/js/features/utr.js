// utr: UPI reference number (UTR) on payments. Stored by the server inside the entry's hash-covered meta (meta.utr).
//  - confirm screen: optional "UPI reference (UTR)" field (tap to add, numeric keyboard), read-back "UTR ending 8 9 0 1"
//  - ledger rows: a "UTR ••••8901" chip; tap = full number + copy + note; a calm warning when the same UTR is on an earlier entry
// Docs: docs/dev/UTR.md
import { STRINGS } from './utr-strings.js';

export function register(app) {
  const { state, esc, T, fmtDate, $ } = app;
  app.addStrings(STRINGS);
  const ui = { open: false, sheet: null };

  // same rule as backend utr.normalize: 12 digits (UPI RRN) or 16-22 letters+digits (bank UTR)
  const norm = (raw) => {
    const v = String(raw == null ? '' : raw).replace(/[\s\-_]+/g, '').toUpperCase();
    return /^\d{12}$/.test(v) || /^[A-Z0-9]{16,22}$/.test(v) ? v : null;
  };
  const last4 = (u) => String(u || '').slice(-4);
  const spaced = (u) => String(u).replace(/(.{4})/g, '$1 ').trim();
  const endingText = (v) => T('utr_ending', { d: last4(v).split('').join(' ') });
  app.utr = { norm, last4 };

  /* ---------- confirm screen ---------- */
  function confirmBlock() {
    const d = state.draft;
    if (!d || state.screen !== 'confirm') return '';
    if (!['work', 'piece_work', 'payment', 'settlement'].includes(d.entry_type || 'work')) return '';
    const paid = ['payment', 'settlement'].includes(d.entry_type) || Number(d.amount_paid) > 0;   // money received
    if (!paid && !d.utr) return '';
    if (!d.utr && !ui.open) {
      return `<button class="utr-add" data-action="utr-open">＋ ${esc(T('utr_label'))}</button>`;
    }
    const v = norm(d.utr);
    const msg = d.utr && !v ? `<div class="utr-msg bad" id="utr-msg" role="alert">${esc(T('utr_bad'))}</div>`
      : `<div class="utr-msg" id="utr-msg">${v ? esc(endingText(v)) : esc(T('utr_hint'))}</div>`;
    return `<div class="utr-field f"><label for="e-utr">${esc(T('utr_label'))}</label>
      <input class="input utr-input" id="e-utr" type="text" inputmode="numeric" autocomplete="off" autocapitalize="characters" spellcheck="false" maxlength="30" value="${esc(d.utr || '')}" placeholder="4123 4567 8901">${msg}</div>`;
  }
  app.slots.confirmExtras.push(confirmBlock);

  async function check(value) {
    const out = $('#utr-msg'); if (!out) return;
    const v = norm(value);
    if (!value) { out.className = 'utr-msg'; out.textContent = T('utr_hint'); return; }
    if (!v) { out.className = 'utr-msg bad'; out.textContent = T('utr_bad'); return; }
    out.className = 'utr-msg'; out.textContent = endingText(v);
    try {
      const r = await app.api.get(`/workers/${state.worker.id}/utr/check?utr=${encodeURIComponent(v)}`, 8000);
      if (r && r.duplicate && $('#utr-msg') && norm($('#e-utr') && $('#e-utr').value) === v) {
        out.className = 'utr-msg warn';
        out.textContent = T('utr_dup', { date: fmtDate(r.duplicate.work_date, state.lang, { day: 'numeric', month: 'short' }) });
      }
    } catch (e) { /* offline: the save still works */ }
  }
  document.addEventListener('input', (ev) => {
    if (ev.target && ev.target.id === 'e-utr' && state.draft) state.draft.utr = ev.target.value;
  });
  document.addEventListener('change', (ev) => {
    if (ev.target && ev.target.id === 'e-utr') check(ev.target.value);
  });

  // save: a typed UTR must be valid; store the canonical form (the server validates again)
  app.hooks.beforeSave.push((entry) => {
    const raw = ($('#e-utr') ? $('#e-utr').value : entry.utr);
    if (raw == null || String(raw).trim() === '') { delete entry.utr; return entry; }
    const v = norm(raw);
    if (!v) { app.toast(T('utr_bad'), 'err', 7000); if ($('#e-utr')) $('#e-utr').focus(); return false; }
    entry.utr = v;
    return entry;
  });
  app.hooks.afterSave.push(() => { ui.open = false; });

  /* ---------- ledger chip + full number sheet ---------- */
  const utrOf = (e) => (e && e.meta && typeof e.meta === 'object' ? norm(e.meta.utr) : null);
  function dupOf(e) {
    const u = utrOf(e); if (!u) return null;
    const earlier = (state.entries || []).filter((x) => x.id < e.id && utrOf(x) === u).sort((a, b) => a.id - b.id);
    return earlier[0] || null;
  }
  app.slots.ledgerEntryExtras.push((e) => {
    const u = utrOf(e); if (!u) return '';
    const dup = dupOf(e);
    return `<div class="utr-row"><button class="utr-chip" data-action="utr-show" data-id="${esc(e.id)}" aria-label="${esc(T('utr_label'))}">🧾 UTR ••••${esc(last4(u))}</button>
      ${dup ? `<span class="utr-dup" role="note">${esc(T('utr_dup', { date: fmtDate(dup.work_date, state.lang, { day: 'numeric', month: 'short' }) }))}</span>` : ''}</div>`;
  });

  function sheetEl() {
    let s = $('#utr-sheet'); if (s) return s;
    s = document.createElement('div'); s.id = 'utr-sheet'; s.className = 'utr-sheet'; s.hidden = true;
    s.setAttribute('role', 'dialog'); s.setAttribute('aria-modal', 'true');
    ($('#shell') || document.body).appendChild(s); return s;
  }
  function closeSheet() { ui.sheet = null; const s = $('#utr-sheet'); if (s) { s.hidden = true; s.innerHTML = ''; } }
  function showSheet(e) {
    const u = utrOf(e); if (!u) return;
    ui.sheet = u;
    const s = sheetEl(); s.hidden = false;
    s.innerHTML = `<div class="utr-sheet-in"><h1>🧾 ${esc(T('utr_label'))}</h1>
      <div class="utr-full" id="utr-full">${esc(spaced(u))}</div>
      <p class="utr-note">${esc(T('utr_note'))}</p>
      <button class="btn btn-primary" data-action="utr-copy">📋 ${esc(T('utr_copy'))}</button>
      <button class="btn btn-ghost" data-action="utr-close">${esc(T('cancel'))}</button></div>`;
  }

  Object.assign(app.actions, {
    'utr-open'() { ui.open = true; app.render(); const i = $('#e-utr'); if (i) i.focus(); },
    'utr-show'(el) { showSheet((state.entries || []).find((x) => String(x.id) === String(el.dataset.id))); },
    'utr-close'() { closeSheet(); },
    'utr-copy'() {
      const done = () => app.toast('✓ ' + T('utr_copied'), 'ok', 1800);
      if (navigator.clipboard) navigator.clipboard.writeText(ui.sheet || '').then(done, () => {}); else done();
    },
  });
}
