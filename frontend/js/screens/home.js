// Home screen: balance card, hold-to-speak mic, demo samples. The mic flow itself is in ../mic.js.
export function register(app) {
  const { state, esc, T, inr, num } = app;

  app.loaders.home = () => app.loadData(false);

  app.screens.home = () => {
    const sm = state.summary;
    let bal;
    if (sm) {
      const owed = Number(sm.net_owed) || 0;
      bal = `<div class="balance-top"><div><div class="lbl">${esc(T('owed'))}</div><div class="big">${inr(owed)}</div></div>
      <button class="speak" data-action="speak-summary" aria-label="${esc(T('hear_summary'))}">🔊</button></div>
      <div class="stats"><div class="stat"><b>${inr(sm.total_paid)}</b><span>${esc(T('paid'))}</span></div>
      <div class="stat"><b>${inr(sm.total_pending)}</b><span>${esc(T('pending'))}</span></div>
      <div class="stat"><b>${num(sm.days_worked)}</b><span>${esc(T('days'))}</span></div></div>`;
    } else if (state.dataError) {
      bal = `<div class="lbl">⚠️ ${esc(state.dataError)}</div><button class="btn btn-ghost" style="margin-top:10px" data-action="reload-data">${esc(T('retry'))}</button>`;
    } else bal = `<div class="lbl">${esc(T('loading'))}</div><div class="big">₹ …</div>`;

    const prominent = !app.keySet();
    const sorted = [...state.samples].sort((a, b) => (b.language === state.lang) - (a.language === state.lang));
    const samples = sorted.length ? `<section class="samples ${prominent ? 'prominent' : ''}" id="samples" aria-label="${esc(T('try_sample'))}">
    <h2>🧪 ${esc(T('try_sample'))}</h2>
    ${sorted.map((s) => `<button class="sample ${prominent ? 'go' : ''}" data-action="sample" data-id="${esc(s.id)}"><span class="tag">${esc((app.LANGS.find((l) => l.code === s.language) || { short: s.language }).short)}</span><span>${esc(s.title || s.transcript)}</span></button>`).join('')}</section>` : '';
    const mic = `<div class="mic-wrap">
    <button class="mic" id="mic" aria-label="${esc(T('hold_to_speak'))}">🎤</button>
    <div class="mic-label">${esc(T('hold_to_speak'))}</div><div class="mic-hint muted small">${esc(T('tap_hint'))}</div></div>`;
    return `${app.slot('homeTop')}<div class="balance">${bal}</div>${prominent ? samples + mic : mic + samples}${app.slot('homeBottom')}`;
  };

  app.actions['speak-summary'] = (el) => {
    const s = state.summary && state.summary.spoken_summary;
    if (!s) return app.toast(T('loading'));
    app.speak(s, (state.worker && state.worker.language) || state.lang, el);
  };
}
