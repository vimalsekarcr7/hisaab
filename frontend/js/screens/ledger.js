// Ledger screen: grouped by engagement (contractor x site) with balance cards, overdue badges,
// the leave-site settlement button, an advances note and the tamper-evident badge.
// Actions used here (lg-*) are registered by features/ledger.js.
export function register(app) {
  const { state, esc, T, inr, num, fmtDate } = app;
  const PREVIEW = 5;      // entries shown per engagement until "show all"

  app.loaders.ledger = () => app.loadData(true);

  function weekKey(iso) {
    const d = new Date(iso + 'T00:00:00'); if (isNaN(d)) return iso;
    d.setDate(d.getDate() - ((d.getDay() + 6) % 7));
    return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`;
  }
  const sum = (a, k) => a.reduce((s, x) => s + (Number(x[k]) || 0), 0);
  // weekly groups (kept for other screens / features that want a weekly view)
  function groupWeeks(list) {
    const entries = list || state.entries || [];
    const weeks = (state.summary && state.summary.weeks) || [];
    const map = new Map();
    for (const e of entries) {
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

  const ICON = () => (app.ledgerTypes && app.ledgerTypes.icon) || {};
  const money = (n) => inr(Number(n) || 0);

  function entryHtml(e) {
    const t = e.entry_type || 'work';
    const d = new Date(e.work_date + 'T00:00:00');
    const day = isNaN(d) ? '' : d.getDate();
    const mon = fmtDate(e.work_date, state.lang, { month: 'short' });
    const dcol = `<div class="d">${esc(day)}<small>${esc(mon)}</small></div>`;
    const extras = app.slot('ledgerEntryExtras', e);
    if (t === 'work' || t === 'piece_work') {
      const under = Number(e.shortfall) > 0;
      const piece = t === 'piece_work' && e.meta && e.meta.units ? T('units_pcs', { n: num(e.meta.units) }) + (e.meta.piece_unit ? ' · ' + e.meta.piece_unit : '') : '';
      const meta = [e.contractor, e.hours != null ? `${num(e.hours)} ${T('hours')}` : '', piece].filter(Boolean).join(' · ');
      const main = t === 'piece_work' ? money(e.amount) : money(e.amount_paid);
      return `<div class="entry ${under ? 'under' : ''}" data-entry-id="${esc(e.id)}">${dcol}
      <div class="m"><b>${t === 'piece_work' ? '🧱 ' : ''}${esc(e.site || '—')}</b><span class="small muted">${esc(meta)}</span></div>
      <div class="amt">${main}${Number(e.amount_pending) ? `<small>⏳ ${money(e.amount_pending)}</small>` : ''}${Number(e.advance) ? `<small>🪙 ${money(e.advance)}</small>` : ''}</div>
      ${under ? `<div class="flag">⚠️ ${esc(T('underpaid', { amt: money(e.shortfall) }))}</div>` : ''}${extras}</div>`;
    }
    // money-flow rows
    const amount = t === 'payment' ? e.amount_paid : t === 'advance' ? e.advance : t === 'settlement' ? (e.amount_paid || e.amount) : e.amount;
    const reason = e.meta && e.meta.reason ? e.meta.reason : '';
    const cls = { payment: 'in', settlement: 'in', advance: 'out', kharchi: 'out', deduction: 'out', withheld: 'hold' }[t] || 'plain';
    const sub = [reason, t === 'settlement' && e.meta && e.meta.owed_final > 0 ? T('final_due') + ' ' + money(e.meta.owed_final) : '', e.notes].filter(Boolean).join(' · ');
    return `<div class="entry lg-ty ${cls}" data-entry-id="${esc(e.id)}">${dcol}
    <div class="m"><b>${ICON()[t] || '•'} ${esc(T('et_' + t))}</b>${sub ? `<span class="small muted">${esc(sub)}</span>` : ''}</div>
    <div class="amt">${Number(amount) ? money(amount) : ''}</div>${extras}</div>`;
  }

  function statusPill(eng) {
    if (eng.legacy) return '';
    if (eng.status === 'left') return `<span class="pill lg-left">🚪 ${esc(T('eng_left'))}</span>`;
    if (eng.status === 'settled') return `<span class="pill g">✓ ${esc(T('eng_settled'))}</span>`;
    return eng.is_current ? `<span class="pill g">● ${esc(T('eng_current'))}</span>` : '';
  }

  function engCard(it) {
    const eng = it.engagement, b = it.balance, od = it.overdue;
    const list = (state.entries || []).filter((e) => (e.engagement_id == null ? null : e.engagement_id) === (it.id == null ? null : it.id));
    const open = !!state.ledger.open[it.id];
    const shown = open ? list : list.slice(0, PREVIEW);
    const owed = Number(b.owed) || 0;
    const title = it.id == null ? T('eng_unassigned') + (it.label ? ' · ' + it.label : '') : it.label;
    const site = eng.contractor_name && eng.site_name ? `<div class="small muted">📍 ${esc(eng.site_name)}${eng.principal_employer ? ' · 🏢 ' + esc(eng.principal_employer) : ''}</div>` : '';
    const pills = [
      `<span class="pill">${num(b.days)} ${esc(T('days'))}</span>`,
      `<span class="pill g">${money(b.paid)} ${esc(T('paid'))}</span>`,
      b.advance ? `<span class="pill">🪙 ${money(b.advance)}</span>` : '',
      b.kharchi ? `<span class="pill">🧾 ${money(b.kharchi)}</span>` : '',
      b.deduction ? `<span class="pill r">✂️ ${money(b.deduction)}</span>` : '',
      b.withheld ? `<span class="pill o">🔒 ${money(b.withheld)}</span>` : '',
      b.no_work_days ? `<span class="pill">🚫 ${num(b.no_work_days)}</span>` : '',
    ].join('');
    const overdue = od && od.amount > 0 ? `<div class="lg-overdue" role="alert">⏰ <b>${esc(T('overdue_badge', { amt: money(od.amount) }))}</b>
      <small>${esc(T('claim_until', { date: fmtDate(od.limitation_until, state.lang, { day: 'numeric', month: 'short', year: 'numeric' }) }))}</small></div>` : '';
    const acts = it.id == null ? '' : `<div class="lg-acts">
      ${eng.status === 'active' ? `<button class="btn btn-ghost" data-action="lg-open-settle" data-id="${it.id}">🚪 ${esc(T('leaving_site'))}</button>` : (owed > 0 ? `<button class="btn btn-ghost" data-action="lg-open-settle" data-id="${it.id}">🤝 ${esc(T('et_settlement'))}</button>` : '')}
      <button class="btn btn-ghost small-btn" data-action="lg-edit-eng" data-id="${it.id}">✏️ ${esc(T('eng_edit'))}</button>
      ${eng.status === 'active' && !eng.is_current ? `<button class="btn btn-ghost small-btn" data-action="lg-set-current" data-id="${it.id}">● ${esc(T('eng_set_current'))}</button>` : ''}</div>`;
    return `<section class="lg-eng ${eng.status !== 'active' && !eng.legacy ? 'closed' : ''}" aria-label="${esc(title)}">
    <header><div class="grow"><h2>👷 ${esc(title)}</h2>${site}</div>${statusPill(eng)}</header>${app.slot('ledgerEngExtras', it)}
    <div class="lg-bal"><div><span class="lbl">${esc(owed >= 0 ? T('owed') : T('took_more'))}</span><span class="big ${owed < 0 ? 'neg' : ''}">${money(Math.abs(owed))}</span></div>
    <button class="speak" data-action="lg-speak-eng" data-id="${esc(it.id)}" aria-label="${esc(T('hear'))}">🔊</button></div>
    <div class="wk-sum">${pills}</div>${overdue}${acts}
    <div class="lg-entries">${shown.map(entryHtml).join('')}${list.length > PREVIEW ? `<button class="link-btn" data-action="lg-toggle" data-id="${esc(it.id)}">${esc(open ? T('show_less') : T('show_all') + ' (' + list.length + ')')}</button>` : ''}</div></section>`;
  }

  app.screens.ledger = () => {
    if (!state.summary && !state.entries) {
      return state.dataError ? `<div class="err-box"><div class="ic">⚠️</div><p>${esc(state.dataError)}</p><button class="btn btn-primary" data-action="reload-data">${esc(T('retry'))}</button></div>`
        : `<div class="center-load"><div class="spinner"></div><p>${esc(T('loading'))}</p></div>`;
    }
    const sm = state.summary || {};
    const valid = sm.chain_valid !== false;
    const badge = `<div class="badge ${valid ? 'ok' : 'bad'}" role="status">${valid ? '🔒 ' + esc(T('locked')) : '⚠️ ' + esc(T('broken'))}</div>`;
    const top = `<div class="sum-card"><div><span class="small muted">${esc(T('owed'))}</span><b>${money(sm.net_owed)}</b></div>
    <div><span class="small muted">${esc(T('total_short'))}</span><b style="color:var(--signal)">${money(sm.total_shortfall)}</b></div></div>
    <div style="height:8px"></div><button class="speak" data-action="speak-summary" style="width:100%">🔊 ${esc(T('hear_summary'))}</button>${app.slot('ledgerTop')}`;
    const adv = sm.advances && sm.advances.outstanding_total > 0 ? `<div class="lg-note"><b>🪙 ${esc(T('adv_title'))}: ${money(sm.advances.outstanding_total)}</b>
      <small>${esc(T('adv_ext'))} <em class="lg-verify">${esc(T('verify_cw'))}</em></small></div>` : '';
    const od = sm.overdue && sm.overdue.amount > 0 ? `<div class="lg-alert slim" role="alert"><span class="ic" aria-hidden="true">⏰</span><div class="grow"><b>${esc(T('overdue_title'))}: ${money(sm.overdue.amount)}</b></div>
      <button class="speak" data-action="lg-speak-overdue" aria-label="${esc(T('hear'))}">🔊</button></div>` : '';
    const rank = (i) => (i.engagement.status === 'active' ? (i.engagement.is_current ? 0 : 1) : (i.id == null ? 3 : 2));
    const its = [...(sm.engagements || [])].sort((a, b) => rank(a) - rank(b));
    const add = `<button class="btn btn-ghost" data-action="lg-add-eng">＋ ${esc(T('eng_add'))}</button>`;
    if (!(state.entries || []).length && !its.length) return `${badge}${top}<div class="empty"><div class="ic">📒</div><p>${esc(T('no_entries'))}</p></div>${add}`;
    return `${badge}${top}${od}${adv}${its.map(engCard).join('')}<div style="height:6px"></div>${add}`;
  };

  // kept for compatibility with the old weekly view
  app.actions['speak-week'] = (el) => {
    const g = groupWeeks()[Number(el.dataset.i)]; if (!g) return;
    const r = (n) => `${num(n)} ${T('rupees')}`; const s = g.stats;
    app.speak(T('week_say', { days: num(s.days), paid: r(s.paid), pending: r(s.pending), advance: r(s.advance || 0) }), state.lang, el);
  };
}
