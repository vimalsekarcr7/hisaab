// slip: the weekly / monthly wage slip ("हिसाब पर्ची"): work money, money received and the balance, one row per day.
// Screen: slip. Backend: routes/slip.py (numbers + labels in the asked language). Strings: slip-strings.js. Doc: docs/dev/SLIP.md.
// Entry points: Home button, More > My money, voice ("इस महीने की पर्ची दिखाओ" -> ui.slip_period), app.slip.setPeriod().
import { STRINGS } from './slip-strings.js';

export function register(app) {
  const { state, esc, T } = app;
  const S = state.slip = { kind: 'week', ref: null, data: null, err: null, loading: false, seq: 0 };
  app.addStrings(STRINGS);

  try {
    if (!document.querySelector('link[data-slip-css]')) {
      const l = document.createElement('link');
      l.rel = 'stylesheet'; l.href = 'css/features/slip.css'; l.setAttribute('data-slip-css', '1');
      document.head.appendChild(l);
    }
  } catch (e) { /* ignore */ }

  const wid = () => state.worker && state.worker.id;
  const money = (v) => {
    const n = Math.round(Number(v) || 0), neg = n < 0;
    return (neg ? '-' : '') + '₹' + Math.abs(n).toLocaleString('en-IN');
  };
  const iso = (d) => d.getFullYear() + '-' + String(d.getMonth() + 1).padStart(2, '0') + '-' + String(d.getDate()).padStart(2, '0');
  const day = (s) => { try { return app.fmtDate(String(s).slice(0, 10), state.lang); } catch (e) { return s; } };
  const ICON = { work: '🧱', piece: '📦', withheld: '✋', no_work: '⏸️', paid: '💵', advance: '🤝', kharchi: '🍚', cut: '✂️' };

  /* ---------------- entry points ---------------- */
  app.slots.moreItems.push({ id: 'slip', icon: '📄', labelKey: 'slip_more', screen: 'slip' });
  app.navScreens.add('slip');
  app.slots.homeTop.unshift(() => (state.worker && state.summary   // first: right under the money numbers it explains
    ? `<button class="slip-homebtn" data-action="slip-open" data-kind="week">📄 <span>${esc(T('slip_home'))}</span><span aria-hidden="true" class="slip-chev">›</span></button>` : ''));

  // voice: "पिछले महीने की पर्ची" -> setPeriod('last_month')
  app.slip = {
    setPeriod(p) {
      const today = new Date();
      if (p === 'month' || p === 'last_month') {
        S.kind = 'month';
        const d = new Date(today.getFullYear(), today.getMonth() - (p === 'last_month' ? 1 : 0), 1);
        S.ref = iso(d);
      } else {
        S.kind = 'week';
        const d = new Date(today); if (p === 'last_week') d.setDate(d.getDate() - 7);
        S.ref = iso(d);
      }
      S.data = null;
      if (state.screen === 'slip') load();
    },
  };

  async function load() {
    if (!wid()) return;
    const my = ++S.seq;
    S.loading = true; S.err = null;
    if (state.screen === 'slip') app.render();
    try {
      const q = new URLSearchParams({ period: S.kind, language: state.lang });
      if (S.ref) q.set('date', S.ref);
      const d = await app.api.get(`/workers/${wid()}/slip?${q}`);
      if (my !== S.seq) return;
      S.data = d;
    } catch (e) {
      if (my !== S.seq) return;
      S.err = app.errMsg(e);
    }
    S.loading = false;
    if (state.screen === 'slip') app.render();
  }
  app.loaders.slip = () => { if (!S.data || S.data.language !== state.lang) load(); };

  /* ---------------- screen ---------------- */
  function boxes(d, L) {
    const t = d.totals, neg = d.closing < -0.5, got = t.received + t.cut;
    return `<div class="slip-boxes">
      <div class="slip-box earn"><span class="ic" aria-hidden="true">💼</span><span class="l">${esc(L.earned)}</span><b>${money(t.earned)}</b></div>
      <div class="slip-box got"><span class="ic" aria-hidden="true">💵</span><span class="l">${esc(t.cut ? L.received_cut : L.received)}</span><b>${money(got)}</b></div>
      <div class="slip-box bal${neg ? ' neg' : ''}"><span class="ic" aria-hidden="true">⏳</span><span class="l">${esc(neg ? L.took_more_h : L.balance)}</span><b>${money(Math.abs(d.closing))}</b></div>
    </div>`;
  }
  function what(kinds, L) {
    return kinds.map(([k, v]) => `<span class="slip-k k-${esc(k)}" title="${esc(L['k_' + k] || k)}">${ICON[k] || ''}<span class="kt"> ${esc(L['k_' + k] || k)}</span>${k === 'work' && v ? ` ${esc(String(v))}h` : ''}</span>`).join(' ') || '—';
  }
  function table(d, L) {
    const t = d.totals;
    const open = Math.abs(d.opening) > 0.5;
    if (!d.rows.length && !open) return `<div class="slip-empty">${esc(L.none)}</div>`;
    const cell = (v, c) => `<td class="n ${c || ''}">${v ? money(v) : '—'}</td>`;
    let body = open ? `<tr class="open"><td>${esc(day(d.start))}</td><td>↩️ ${esc(L.opening)}</td><td class="n">—</td><td class="n">—</td><td class="n bal">${money(d.opening)}</td></tr>` : '';
    body += d.rows.map((r) => `<tr><td>${esc(day(r.date))}</td><td>${what(r.kinds, L)}</td>${cell(r.earned)}${cell(r.received + r.cut, 'got')}<td class="n bal">${money(r.balance)}</td></tr>`).join('');
    body += `<tr class="tot"><td colspan="2">${esc(L.total)}</td>${cell(t.earned)}${cell(t.received + t.cut, 'got')}<td class="n bal">${money(d.closing)}</td></tr>`;
    return `<div class="slip-scroll"><table class="slip-t"><thead><tr><th>${esc(L.col_date)}</th><th>${esc(L.col_what)}</th><th class="n">${esc(L.col_earned)}</th><th class="n">${esc(t.cut ? L.received_cut : L.col_got)}</th><th class="n">${esc(L.col_bal)}</th></tr></thead><tbody>${body}</tbody></table></div>`;
  }

  app.screens.slip = () => {
    const d = S.data;
    const L = (d && d.labels) || {};
    if (d && d.language !== state.lang && !S.loading) setTimeout(load, 0);   // the language was changed on this screen
    const head = `<div class="slip-head"><button class="slip-back" data-action="nav" data-to="home" aria-label="${esc(T('h_back'))}">←</button><h1>📄 ${esc(T('slip_more'))}</h1></div>`;
    const tabs = `<div class="slip-tabs" role="tablist">
      <button role="tab" data-action="slip-kind" data-kind="week" aria-selected="${S.kind === 'week'}">${esc(L.week || '7')}</button>
      <button role="tab" data-action="slip-kind" data-kind="month" aria-selected="${S.kind === 'month'}">${esc(L.month || '30')}</button></div>`;
    if (!d) {
      if (S.err) return `${head}${tabs}<div class="card"><p>⚠️ ${esc(S.err)}</p><button class="btn btn-primary" data-action="slip-reload">${esc(T('retry'))}</button></div>`;
      return `${head}${tabs}<div class="center-load"><div class="spinner"></div></div>`;
    }
    const nav = `<div class="slip-period">
      <button class="slip-step" data-action="slip-step" data-to="${esc(d.prev)}" aria-label="◀">◀</button>
      <div class="slip-plabel">🗓️ ${esc(d.label)}</div>
      <button class="slip-step" data-action="slip-step" data-to="${esc(d.next)}" aria-label="▶" ${d.has_next ? '' : 'disabled'}>▶</button></div>`;
    const t = d.totals;
    const facts = [`🧱 ${esc(L.days_worked)}: <b>${d.days_worked}</b>`];
    if (d.contractors && d.contractors.length) facts.push(`👷 ${esc(L.contractor)}: <b>${esc(d.contractors.join(', '))}</b>`);
    if (t.advance) facts.push(`🤝 ${esc(L.k_advance)}: <b>${money(t.advance)}</b>`);
    if (t.cut) facts.push(`✂️ ${esc(L.cut)}: <b>${money(t.cut)}</b>`);
    const actions = `<div class="slip-actions">
      <button class="btn btn-primary" data-action="slip-pdf">📥 ${esc(L.print)}</button>
      <div class="slip-row2"><button class="btn btn-ghost" data-action="slip-hear">🔊 ${esc(L.hear)}</button>
      <button class="btn btn-ghost" data-action="slip-share">💬 ${esc(L.share)}</button></div></div>`;
    return `${head}${tabs}${nav}<div class="slip-wrap${S.loading ? ' loading' : ''}">${boxes(d, L)}
      <p class="slip-facts">${facts.join(' · ')}</p>${table(d, L)}
      ${d.estimated ? `<p class="slip-note">* ${esc(L.estimated)}</p>` : ''}
      <p class="slip-note">ℹ️ ${esc(L.own_record)} ${d.chain && d.chain.valid ? '✅' : '⚠️'}</p>${actions}</div>`;
  };

  /* ---------------- actions ---------------- */
  Object.assign(app.actions, {
    'slip-open'(el) { app.slip.setPeriod(el.dataset.kind === 'month' ? 'month' : 'week'); app.go('slip'); },
    'slip-kind'(el) { if (S.kind === el.dataset.kind) return; app.slip.setPeriod(el.dataset.kind); },
    'slip-step'(el) { S.ref = el.dataset.to; load(); },
    'slip-reload'() { load(); },
    'slip-hear'(el) { if (S.data) app.speak(S.data.spoken, S.data.language || state.lang, el); },
    'slip-share'() {
      if (!S.data) return;
      app.openAfter(() => 'https://wa.me/?text=' + encodeURIComponent(S.data.share_text));
    },
    'slip-pdf'() {
      if (!S.data) return;
      app.openAfter(() => app.api.post(`/workers/${wid()}/slip/link`, { period: S.kind, date: S.data.start, language: state.lang }).then((r) => r.url));
    },
  });

  // fresh numbers after a new entry; nothing lingers when the worker changes
  app.hooks.afterData.push(() => { if (state.screen === 'slip') load(); else S.data = null; });
  app.hooks.onScreen.push((name) => { if (name !== 'slip' && !state.worker) { S.data = null; S.ref = null; } });
}
