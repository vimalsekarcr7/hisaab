// sandbox: "Try it yourself". One tap on the setup screen creates a private 24-hour copy of the demo diary
// (POST /api/sandbox/start), logs the visitor in, shows the Hisaab ID + PIN once, then opens Home.
// Home shows a small dismissible chip while the copy lives. Backend: sandbox.py, routes/sandbox.py.
// Strings: sandbox-strings.js. Doc: docs/dev/SANDBOX.md.
import { STRINGS } from './sandbox-strings.js';

const TTL_MS = 24 * 3600 * 1000;

export function register(app) {
  const { state, esc, T } = app;
  const S = state.sandbox = { fresh: null, busy: false };
  app.addStrings(STRINGS);

  try {   // own stylesheet, so index.html needs no new link tag
    if (!document.querySelector('link[data-sandbox-css]')) {
      const l = document.createElement('link');
      l.rel = 'stylesheet'; l.href = 'css/features/sandbox.css'; l.setAttribute('data-sandbox-css', '1');
      document.head.appendChild(l);
    }
  } catch (e) { /* ignore */ }

  const idn = () => app.identity;
  const isCopy = (w) => !!(w && /^HS-S/i.test(w.hisaab_id || ''));
  const chipKey = (w) => 'hisaab_sbx_chip_' + w.hisaab_id;
  const available = () => { const d = state.identity && state.identity.demo; return !!(d && d.available); };

  /* ---------------- setup screen pieces (called from screens/setup.js) ---------------- */
  app.sandbox = {
    available,
    // the primary "Try it yourself" button + one explaining line; `compact` = quieter variant
    primary(compact) {
      if (!available()) return '';
      return `<div class="sbx-try${compact ? ' sbx-compact' : ''}"><button class="btn ${compact ? 'btn-ghost' : 'btn-green'} sbx-btn" data-action="sandbox-start">🧪 ${esc(T('sbx_try'))}</button>`
        + `<p class="sbx-hint">${esc(T('sbx_try_hint'))}</p></div>`;
    },
    presenterLabel(d) { return T('sbx_presenter', { name: d.name.split(' ')[0], pin: d.pin }); },
  };

  // after a copy is made: show its Hisaab ID and PIN once (wraps the setup screen, no change to setup.js stages)
  const setup0 = app.screens.setup;
  app.screens.setup = () => {
    const f = S.fresh;
    if (!f) return setup0();
    return `<div class="sbx-ready"><h1>🧪 ${esc(T('sbx_ready'))}</h1>
      <div class="card id-idcard"><div class="id-hid">${esc(f.hisaab_id)}</div>
      <p class="sbx-pinlabel">${esc(T('sbx_pin_label'))}</p><div class="sbx-pin" aria-live="polite">${esc(f.pin)}</div>
      <p>${esc(T('sbx_ready_note'))}</p></div>
      <button class="btn btn-green" data-action="sandbox-go">${esc(T('sbx_go'))} ▶</button></div>`;
  };

  /* ---------------- Home chip ---------------- */
  const hoursLeft = (w) => {
    const t = Date.parse(w.created_at || '');
    if (!t) return 24;
    return Math.max(1, Math.min(24, Math.ceil((t + TTL_MS - Date.now()) / 3600000)));
  };
  app.slots.homeTop.unshift(() => {   // first, so the chip sits right under the balance
    const w = state.worker;
    if (!isCopy(w) || app.store.get(chipKey(w)) === '1') return '';
    return `<div class="sbx-chip" role="status"><span aria-hidden="true">🧪</span><span class="sbx-chip-t">${esc(T('sbx_chip', { h: hoursLeft(w) }))}</span>`
      + `<button class="sbx-chip-x" data-action="sandbox-chip-close" aria-label="${esc(T('sbx_close'))}">✕</button></div>`;
  });

  /* ---------------- actions ---------------- */
  Object.assign(app.actions, {
    'sandbox-start'(el) {
      if (S.busy) return;
      app.guard(el, async () => {
        S.busy = true;
        const lang = (state.setup && state.setup.lang) || state.lang;
        const label = el.innerHTML; el.textContent = '⏳ ' + T('sbx_busy');
        try {
          const r = await idn().idFetch('/sandbox/start', 'POST', { language: lang }, null);
          if (r.status !== 200) {
            const m = r.data && r.data.message;
            app.toast(r.status === 429 && m ? m : T('sbx_fail'), 'err');
            return;
          }
          S.fresh = { hisaab_id: r.data.worker.hisaab_id, pin: r.data.pin };
          idn().applySession(r.data);
          app.render();
        } finally { S.busy = false; if (el.isConnected) el.innerHTML = label; }
      });
    },
    'sandbox-go'() {
      S.fresh = null;
      if (state.setup) { state.setup.stage = undefined; state.setup.created = null; }
      app.go('home');
    },
    'sandbox-chip-close'() {
      if (state.worker) app.store.set(chipKey(state.worker), '1');
      app.render();
    },
  });
}
