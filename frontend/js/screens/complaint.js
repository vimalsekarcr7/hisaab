// Complaint screen: official-language picker, spoken summary, printable PDF page, WhatsApp share.
export function register(app) {
  app.addStrings({ underpaid_days: { 'en-IN': 'Underpaid days', 'hi-IN': 'कम मज़दूरी के दिन', 'bn-IN': 'কম মজুরির দিন', 'od-IN': 'କମ୍ ମଜୁରୀ ଦିନ', 'ta-IN': 'குறைந்த கூலி நாட்கள்', 'te-IN': 'తక్కువ కూలీ రోజులు', 'kn-IN': 'ಕಡಿಮೆ ಕೂಲಿಯ ದಿನಗಳು', 'ml-IN': 'കുറഞ്ഞ കൂലി ദിവസങ്ങൾ', 'mr-IN': 'कमी मजुरीचे दिवस', 'gu-IN': 'ઓછી મજૂરીના દિવસ', 'pa-IN': 'ਘੱਟ ਮਜ਼ਦੂਰੀ ਵਾਲੇ ਦਿਨ', 'as-IN': 'কম মজুৰিৰ দিন' } });   // ui-audit: was a second "days"
  const { state, esc, T, inr, num } = app;
  const cityOf = (name) => app.CITIES.find((c) => c.name === name) || app.CITIES[0];

  function officialDefault() {
    if (state.official) return state.official;
    const c = state.worker && state.cfg && (state.cfg.cities || []).find((x) => x.name === state.worker.city);
    return (c && c.official_language) || cityOf(state.worker && state.worker.city).official;
  }
  function officialOptions() {
    const fromCfg = {};
    ((state.cfg && state.cfg.cities) || []).forEach((c) => { if (c.official_language) fromCfg[c.official_language] = c.official_language_label; });
    return app.OFFICIAL.map((o) => ({ code: o.code, label: fromCfg[o.code] || o.label }));
  }
  function prefetchComplaint() {
    if (!state.worker) return Promise.resolve(null);
    const ol = officialDefault(), key = state.worker.id + ':' + ol;
    if (state.complaint[key]) return Promise.resolve(state.complaint[key]);
    const p = app.api.complaintSummary(state.worker.id, ol).then((r) => { state.complaint[key] = r; return r; });
    p.catch(() => {});
    return p;
  }
  app.officialDefault = officialDefault;
  app.prefetchComplaint = prefetchComplaint;

  app.loaders.complaint = () => app.loadData(false);
  app.hooks.afterData.push((screen) => { if (screen === 'complaint') prefetchComplaint(); });

  app.screens.complaint = () => {
    const ol = officialDefault(); const sm = state.summary;
    const opts = officialOptions().map((o) => `<button class="opt" data-action="official" data-code="${o.code}" aria-pressed="${o.code === ol}">${esc(o.label)}</button>`).join('');
    const stats = sm ? `<div class="sum-card"><div><span class="small muted">${esc(T('days'))}</span><b>${num(sm.days_worked)}</b></div><div><span class="small muted">${esc(T('pending'))}</span><b>${inr(sm.total_pending)}</b></div>
    <div><span class="small muted">${esc(T('total_short'))}</span><b style="color:var(--signal)">${inr(sm.total_shortfall)}</b></div><div><span class="small muted">⚠️ ${esc(T('underpaid_days'))}</span><b>${num(sm.underpaid_days)}</b></div></div><div style="height:14px"></div>` : '';
    return `<h1>📣 ${esc(T('complaint'))}</h1><p class="muted">${esc(T('complaint_intro'))}</p>${stats}
    <h2>🏛️ ${esc(T('official_lang'))}</h2><div class="opt-grid">${opts}</div><div style="height:16px"></div>
    <div class="confirm-actions">
    <button class="btn btn-primary" data-action="speak-complaint">🔊 ${esc(T('hear_complaint'))}</button>
    <button class="btn btn-ghost" data-action="open-pdf">📄 ${esc(T('open_pdf'))}</button>
    <button class="btn btn-wa" data-action="share-wa">💬 ${esc(T('share_wa'))}</button></div>${app.slot('complaintExtras')}`;
  };

  Object.assign(app.actions, {
    official(el) { state.official = el.dataset.code; app.render(); prefetchComplaint(); },
    'speak-complaint'(el) {
      app.guard(el, async () => { const r = await prefetchComplaint(); if (r) await app.speak(r.spoken_summary, (state.worker && state.worker.language) || state.lang, null); });
    },
    // pdflink: a plain new tab has no login, so ask the server for a short-lived signed link first
    'open-pdf'(el) {
      const tab = window.open('', '_blank');
      app.guard(el, async () => {
        try {
          const r = await app.api.request(`/workers/${state.worker.id}/complaint/link?official_language=${encodeURIComponent(officialDefault())}`, { method: 'POST' });
          if (tab && !tab.closed) tab.location.href = r.url; else window.open(r.url, '_blank');
        } catch (e) { if (tab && !tab.closed) tab.close(); throw e; }
      });
    },
    'share-wa'() {
      const key = state.worker.id + ':' + officialDefault();
      const mk = (r) => (r && r.whatsapp_text ? 'https://wa.me/?text=' + encodeURIComponent(r.whatsapp_text) : null);
      if (state.complaint[key]) window.open(mk(state.complaint[key]), '_blank', 'noopener');
      else app.openAfter(() => prefetchComplaint().then(mk));
    },
  });
}
