// Ledger screen: weekly groups of entries with the tamper-evident badge.
export function register(app) {
  const { state, esc, T, inr, num, fmtDate } = app;

  app.loaders.ledger = () => app.loadData(true);

  function weekKey(iso) {
    const d = new Date(iso + 'T00:00:00'); if (isNaN(d)) return iso;
    d.setDate(d.getDate() - ((d.getDay() + 6) % 7));
    return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`;
  }
  const sum = (a, k) => a.reduce((s, x) => s + (Number(x[k]) || 0), 0);
  function groupWeeks() {
    const weeks = (state.summary && state.summary.weeks) || [];
    const map = new Map();
    for (const e of state.entries || []) {
      const sw = weeks.find((w) => w.week_start <= e.work_date && e.work_date <= w.week_end);
      const key = sw ? sw.week_start : weekKey(e.work_date);
      if (!map.has(key)) map.set(key, { start: key, end: sw ? sw.week_end : null, stats: sw || null, items: [] });
      map.get(key).items.push(e);
    }
    const out = [...map.values()].sort((a, b) => (a.start < b.start ? 1 : -1));
    for (const g of out) {
      if (!g.stats) g.stats = { days: new Set(g.items.map((e) => e.work_date)).size, paid: sum(g.items, 'amount_paid'), pending: sum(g.items, 'amount_pending'), advance: sum(g.items, 'advance'), shortfall: sum(g.items, 'shortfall') };
    }
    return out;
  }
  app.groupWeeks = groupWeeks;

  function entryHtml(e) {
    const under = Number(e.shortfall) > 0;
    const d = new Date(e.work_date + 'T00:00:00');
    const day = isNaN(d) ? '' : d.getDate();
    const mon = fmtDate(e.work_date, state.lang, { month: 'short' });
    const meta = [e.contractor, e.hours != null ? `${num(e.hours)} ${T('hours')}` : ''].filter(Boolean).join(' · ');
    return `<div class="entry ${under ? 'under' : ''}" data-entry-id="${esc(e.id)}"><div class="d">${esc(day)}<small>${esc(mon)}</small></div>
    <div class="m"><b>${esc(e.site || '—')}</b><span class="small muted">${esc(meta)}</span></div>
    <div class="amt">${inr(e.amount_paid)}${Number(e.amount_pending) ? `<small>⏳ ${inr(e.amount_pending)}</small>` : ''}${Number(e.advance) ? `<small>🪙 ${inr(e.advance)}</small>` : ''}</div>
    ${under ? `<div class="flag">⚠️ ${esc(T('underpaid', { amt: inr(e.shortfall) }))}</div>` : ''}${app.slot('ledgerEntryExtras', e)}</div>`;
  }

  app.screens.ledger = () => {
    if (!state.summary && !state.entries) {
      return state.dataError ? `<div class="err-box"><div class="ic">⚠️</div><p>${esc(state.dataError)}</p><button class="btn btn-primary" data-action="reload-data">${esc(T('retry'))}</button></div>`
        : `<div class="center-load"><div class="spinner"></div><p>${esc(T('loading'))}</p></div>`;
    }
    const sm = state.summary || {};
    const valid = sm.chain_valid !== false;
    const badge = `<div class="badge ${valid ? 'ok' : 'bad'}" role="status">${valid ? '🔒 ' + esc(T('locked')) : '⚠️ ' + esc(T('broken'))}</div>`;
    const top = `<div class="sum-card"><div><span class="small muted">${esc(T('owed'))}</span><b>${inr(sm.net_owed)}</b></div>
    <div><span class="small muted">${esc(T('total_short'))}</span><b style="color:var(--red)">${inr(sm.total_shortfall)}</b></div></div>
    <div style="height:8px"></div><button class="speak" data-action="speak-summary" style="width:100%">🔊 ${esc(T('hear_summary'))}</button>${app.slot('ledgerTop')}`;
    const groups = groupWeeks();
    if (!groups.length) return `${badge}${top}<div class="empty"><div class="ic">📒</div><p>${esc(T('no_entries'))}</p></div>`;
    const html = groups.map((g, i) => {
      const s = g.stats;
      const range = g.end ? `${fmtDate(g.start, state.lang)} – ${fmtDate(g.end, state.lang)}` : fmtDate(g.start, state.lang);
      return `<div class="week-h"><h2>📆 ${esc(T('week'))} · ${esc(range)}</h2>
      <button class="speak" data-action="speak-week" data-i="${i}" aria-label="${esc(T('hear_week'))}">🔊 ${esc(T('hear_week'))}</button></div>
      <div class="wk-sum"><span class="pill">${num(s.days)} ${esc(T('days'))}</span><span class="pill g">${inr(s.paid)} ${esc(T('paid'))}</span><span class="pill o">${inr(s.pending)} ${esc(T('pending'))}</span>${Number(s.advance) ? `<span class="pill">${inr(s.advance)} ${esc(T('advance'))}</span>` : ''}${Number(s.shortfall) > 0 ? `<span class="pill r">⚠️ ${inr(s.shortfall)} ${esc(T('short'))}</span>` : ''}</div>
      ${g.items.map(entryHtml).join('')}`;
    }).join('');
    return badge + top + html;
  };

  app.actions['speak-week'] = (el) => {
    const g = groupWeeks()[Number(el.dataset.i)]; if (!g) return;
    const r = (n) => `${num(n)} ${T('rupees')}`; const s = g.stats;
    app.speak(T('week_say', { days: num(s.days), paid: r(s.paid), pending: r(s.pending), advance: r(s.advance || 0) }), state.lang, el);
  };
}
