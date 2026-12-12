// Home screen: hero (amount owed + worker illustration), hold-to-speak mic, demo samples. The mic flow itself is in ../mic.js.
export function register(app) {
  const { state, esc, T, inr, num } = app;

  app.loaders.home = () => app.loadData(false);

  // advance on Home: money already taken ahead (advance + kharchi + deductions), so pending − this = owed
  const advTaken = (sm) => (Number(sm.total_advance) || 0) + (Number(sm.total_kharchi) || 0) + (Number(sm.total_deduction) || 0);
  const advTile = (sm) => {
    const a = advTaken(sm);
    if (!(a > 0)) return '';
    const only = !(Number(sm.total_kharchi) || 0) && !(Number(sm.total_deduction) || 0);
    return `<div class="stat adv"><b>−${inr(a)}</b><span>${esc(T(only ? 'advance' : 'adv_cuts'))}</span></div>`;
  };
  app.addStrings({ adv_cuts: { 'hi-IN': 'एडवांस/कटौती', 'en-IN': 'Advance & cuts' } });
  // ui-audit: the strip's pending is before the advance (pending - advance = the big "owed" number), say so
  app.addStrings({ pending_gross: { 'en-IN': 'Pending before advance', 'hi-IN': 'एडवांस से पहले बाकी', 'bn-IN': 'অগ্রিমের আগে বাকি', 'od-IN': 'ଅଗ୍ରିମ ପୂର୍ବରୁ ବାକି', 'ta-IN': 'முன்பணத்துக்கு முன் பாக்கி', 'te-IN': 'అడ్వాన్స్‌కు ముందు బాకీ', 'kn-IN': 'ಮುಂಗಡಕ್ಕೂ ಮುನ್ನ ಬಾಕಿ', 'ml-IN': 'അഡ്വാൻസിന് മുമ്പ് ബാക്കി', 'mr-IN': 'ॲडव्हान्सआधी बाकी', 'gu-IN': 'ઉપાડ પહેલાં બાકી', 'pa-IN': 'ਐਡਵਾਂਸ ਤੋਂ ਪਹਿਲਾਂ ਬਾਕੀ', 'as-IN': 'অগ্ৰিমৰ আগত বাকী' } });

  app.screens.home = () => {
    const sm = state.summary;
    let bal;
    const ART = '<img class="hero-art" src="/img/hero-worker.svg" alt="" width="152" height="159" decoding="async">';
    if (sm) {
      const owed = Number(sm.net_owed) || 0;
      const txt = inr(owed);
      const size = txt.length > 8 ? 'xl' : txt.length > 6 ? 'lg' : '';
      bal = `<div class="hero-top"><div class="hero-copy"><div class="lbl">${esc(T('owed'))}</div><div class="big ${size}" data-v="${owed}">${txt}</div>
      <button class="speak" data-action="speak-summary" aria-label="${esc(T('hear_summary'))}">🔊</button></div>${ART}</div>
      <div class="stats board${advTaken(sm) > 0 ? ' four' : ''}"><div class="stat"><b>${inr(sm.total_paid)}</b><span>${esc(T('paid'))}</span></div>
      <div class="stat"><b>${inr(sm.total_pending)}</b><span>${esc(T(advTaken(sm) > 0 ? 'pending_gross' : 'pending'))}</span></div>
      ${advTile(sm)}<div class="stat"><b>${num(sm.days_worked)}</b><span>${esc(T('days'))}</span></div></div>`;
    } else if (state.dataError) {
      bal = `<div class="hero-top"><div class="hero-copy"><div class="lbl">⚠️ ${esc(state.dataError)}</div><button class="btn btn-primary" style="margin-top:10px" data-action="reload-data">${esc(T('retry'))}</button></div>${ART}</div>`;
    } else bal = `<div class="hero-top"><div class="hero-copy"><div class="lbl">${esc(T('loading'))}</div><div class="big">₹ …</div></div>${ART}</div>`;

    const prominent = !app.keySet();
    const sorted = [...state.samples].sort((a, b) => (b.language === state.lang) - (a.language === state.lang));
    const samples = sorted.length ? `<section class="samples ${prominent ? 'prominent' : ''}" id="samples" aria-label="${esc(T('try_sample'))}">
    <h2>🧪 ${esc(T('try_sample'))}</h2>
    ${sorted.map((s) => `<button class="sample ${prominent ? 'go' : ''}" data-action="sample" data-id="${esc(s.id)}"><span class="tag">${esc((app.LANGS.find((l) => l.code === s.language) || { short: s.language }).short)}</span><span>${esc(s.title || s.transcript)}</span></button>`).join('')}</section>` : '';
    const mic = `<div class="mic-wrap">
    <button class="mic" id="mic" aria-label="${esc(T('hold_to_speak'))}"><svg viewBox="0 0 24 24" aria-hidden="true"><path fill="currentColor" d="M12 15a4 4 0 0 0 4-4V6a4 4 0 0 0-8 0v5a4 4 0 0 0 4 4zm6-4a1 1 0 1 1 2 0 8 8 0 0 1-7 7.94V21h3a1 1 0 1 1 0 2H8a1 1 0 1 1 0-2h3v-2.06A8 8 0 0 1 4 11a1 1 0 1 1 2 0 6 6 0 0 0 12 0z"/></svg></button>
    <div class="mic-label">${esc(T('hold_to_speak'))}</div><div class="mic-hint muted small">${esc(T('tap_hint'))}</div></div>`;
    return `<div class="balance hero">${bal}</div>${app.slot('homeTop')}${prominent ? samples + mic : mic + samples}${app.slot('homeBottom')}`;
  };

  // the one orchestrated moment: the amount counts up once per page load (skipped for reduced motion)
  let counted = false;
  app.hooks.afterRender.push((root) => {
    const el = root.querySelector('.hero .big[data-v]');
    if (!el || counted) return;
    counted = true;
    const v = Number(el.dataset.v) || 0;
    if (!v || (window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)').matches)) return;
    const t0 = performance.now(), D = 900;
    const step = (now) => {
      const k = Math.min(1, (now - t0) / D), e = 1 - Math.pow(1 - k, 3);
      el.textContent = inr(k < 1 ? Math.round(v * e) : v);
      if (k < 1) requestAnimationFrame(step);
    };
    el.textContent = inr(0);
    requestAnimationFrame(step);
  });

  app.actions['speak-summary'] = (el) => {
    const s = state.summary && state.summary.spoken_summary;
    if (!s) return app.toast(T('loading'));
    app.speak(s, (state.worker && state.worker.language) || state.lang, el);
  };
}
