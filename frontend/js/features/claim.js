// claim: after the claim PDF. Screens: where to file (claimguide), My case (mycase), report without
// my name (anon) and private help (privatehelp). Backend: routes/claim.py. Strings: claim-strings.js.
import { STRINGS } from './claim-strings.js';

export function register(app) {
  const { state, esc, T } = app;
  const S = state.claim = { guide: null, my: null, anon: null, anonOut: null, notes: null, orgs: [], draft: '', rec: false, loading: false, err: null };
  app.addStrings(STRINGS);

  try {   // own stylesheet, so no shared HTML file needs a new link tag
    if (!document.querySelector('link[data-claim-css]')) {
      const l = document.createElement('link');
      l.rel = 'stylesheet'; l.href = 'css/features/claim.css'; l.setAttribute('data-claim-css', '1');
      document.head.appendChild(l);
    }
  } catch (e) { /* ignore */ }

  const fill = (s, vars) => Object.keys(vars || {}).reduce((t, k) => t.split('{' + k + '}').join(vars[k]), s);
  const TT = (k, vars) => fill(T(k), vars);
  const wid = () => state.worker && state.worker.id;
  const day = (iso) => (iso ? app.fmtDate(String(iso).slice(0, 10), state.lang) : '');
  const dayY = (iso) => (iso ? app.fmtDate(String(iso).slice(0, 10), state.lang, { day: 'numeric', month: 'short', year: 'numeric' }) : '');   // polish: deadlines years away need the year
  const fail = (e) => app.toast(app.errMsg(e), 'err');
  const VIOLATIONS = ['wages_unpaid', 'below_min_wage', 'overtime_unpaid', 'no_safety', 'documents_withheld', 'confinement', 'no_registration', 'no_records'];

  // entry points: More list and the complaint screen
  app.slots.moreItems.push({ id: 'mycase', icon: '📌', labelKey: 'claim_more_mycase', screen: 'mycase' });
  app.slots.moreItems.push({ id: 'privatehelp', icon: '🛡️', labelKey: 'claim_more_safety', screen: 'privatehelp' }); // fix: own screen name (was 'safety', which hid the identity Safety screen)
  ['claimguide', 'anon', 'mycase', 'privatehelp'].forEach((s) => app.navScreens.add(s));
  app.slots.complaintExtras.push(() => `<div class="claim-links">
    <button class="btn btn-ghost" data-action="nav" data-to="claimguide">🏛️ ${esc(T('claim_where'))}</button>
    <button class="btn btn-ghost" data-action="nav" data-to="mycase">📌 ${esc(T('claim_more_mycase'))}</button></div>`);

  // fix5: Home banner for a shared hearing today or tomorrow (same slot pattern as the welfare-reg banner)
  const HB = { at: 0, items: [] };
  async function loadHearing() {
    if (!wid()) return;
    try {
      const r = await app.api.get(`/workers/${wid()}/fix5/hearing-banner`);
      const items = r.banners || [];
      const changed = JSON.stringify(items) !== JSON.stringify(HB.items);
      HB.items = items; if (changed && state.screen === 'home') app.render();
    } catch (e) { /* offline or signed out: no banner */ }
  }
  app.slots.homeTop.push(() => {
    if (state.worker && Date.now() - HB.at > 60000) { HB.at = Date.now(); setTimeout(loadHearing, 0); }
    const b = HB.items[0]; if (!state.worker || !b) return '';
    return `<button class="claim-hearing${b.when === 'today' ? ' urgent' : ''}" data-action="nav" data-to="mycase"><span aria-hidden="true">⚖️</span><span>${esc(T(b.when === 'today' ? 'claim_hear_today' : 'claim_hear_tomorrow', { d: day(b.date) }))}</span></button>`;
  });

  async function get(path, key) {
    if (!wid() || S.loading) return;
    S.loading = true; S.err = null;
    try { S[key] = await app.api.get(`/workers/${wid()}/claim/${path}`); } catch (e) { S.err = app.errMsg(e); }
    S.loading = false;
    if (['claimguide', 'mycase', 'privatehelp', 'anon'].includes(state.screen)) app.render();
  }
  app.loaders.claimguide = () => get('guide', 'guide');
  app.loaders.mycase = () => get('mycase', 'my');
  app.loaders.anon = () => { S.anonOut = null; S.anon = S.anon || { picks: [], count: '' }; return get('guide', 'guide'); };
  app.loaders.privatehelp = () => get('safety/notes', 'notesRaw').then(() => { if (S.notesRaw) { S.notes = S.notesRaw.notes; S.orgs = S.notesRaw.orgs; } app.render(); });

  const head = (icon, key, back) => `<div class="claim-head"><button class="claim-back" data-action="nav" data-to="${back || 'complaint'}" aria-label="${esc(T('claim_back'))}">←</button><h1>${icon} ${esc(T(key))}</h1></div>`;
  const wait = () => `<div class="center-load"><div class="spinner"></div></div>`;

  /* ---------------- where to file ---------------- */
  function dirCard(a) {
    const kind = T('claim_k_' + a.kind);
    const phone = a.phone ? `<a class="claim-phone" href="tel:${esc(String(a.phone).replace(/[^0-9+]/g, ''))}">📞 ${esc(a.phone)}</a>` : '';
    const flag = a.verified
      ? `<span class="claim-ok">✓ ${esc(TT('claim_verified', { date: day(a.last_checked) }))}</span>`
      : `<span class="claim-warn">⚠ ${esc(T('claim_check'))}</span>`;
    return `<div class="card claim-auth"><span class="claim-kind">${esc(kind)}</span><b>${esc(a.name)}</b>
      ${a.address ? `<div>${esc(a.address)}</div>` : ''}${a.hours ? `<div class="small muted">${esc(a.hours)}</div>` : ''}${phone}
      <div class="small">${flag}</div></div>`;
  }
  app.screens.claimguide = () => {
    const g = S.guide;
    if (!g) return head('🏛️', 'claim_where') + (S.err ? `<p class="banner err">${esc(S.err)}</p>` : wait());
    const lim = g.limitation, cl = g.checklist;
    const limit = lim.until ? TT('claim_limit', { oldest: dayY(lim.oldest_due), until: dayY(lim.until) }) : T('claim_limit_none');
    const items = [T('claim_c_pdf'), T('claim_c_id'), TT('claim_c_ev', { n: cl.evidence }), TT('claim_c_wit', { n: cl.witnesses }), T('claim_c_emp')];
    const steps = [1, 2, 3, 4, 5].map((i) => `<li>${esc(T('claim_s' + i))}</li>`).join('');
    const group = g.group && g.group.group_claim_possible
      ? `<div class="card claim-group"><b>👥 ${esc(T('claim_group_title'))}</b><p>${esc(TT('claim_group_body', { n: g.group.coworkers }))}</p></div>` : '';
    return `${head('🏛️', 'claim_where')}
      <div class="card claim-limit">⏳ ${esc(limit)}</div>
      <h2>${esc(TT('claim_near', { place: g.location.district + ', ' + g.location.state }))}</h2>
      ${g.entries.length ? g.entries.map(dirCard).join('') : `<p class="muted">${esc(T('claim_dir_none'))}</p>`}
      <h2>🎒 ${esc(T('claim_bring'))}</h2><ul class="claim-list">${items.map((i) => `<li>${esc(i)}</li>`).join('')}</ul>
      <button class="btn btn-ghost" data-action="nav" data-to="complaint">📄 ${esc(T('open_pdf'))}</button>
      <h2>🪜 ${esc(T('claim_next_title'))}</h2><ol class="claim-steps">${steps}</ol>${group}
      <button class="btn btn-ghost" data-action="nav" data-to="anon">🕶️ ${esc(T('claim_anon_btn'))}</button>`;
  };

  /* ---------------- my case ---------------- */
  function updateLine(u) {
    let t = '';
    if (u.kind === 'status') t = TT('claim_upd_status', { s: u.status_text || u.status });
    else if (u.kind === 'hearing') t = TT('claim_upd_hearing', { d: day(u.hearing_date) });
    else if (u.kind === 'handover') t = T('claim_upd_handover');
    else t = u.text || '';
    return `<li><span>${esc(t)}</span><small class="muted">${esc(day(u.created_at))}</small></li>`;
  }
  app.screens.mycase = () => {
    const d = S.my;
    if (!d) return head('📌', 'claim_more_mycase', 'more') + (S.err ? `<p class="banner err">${esc(S.err)}</p>` : wait());
    const reqs = d.handover_requests.map((h) => `<div class="card claim-hand"><b>🤝 ${esc(TT('claim_hand_title', { to: h.to_org_name }))}</b>
      <p>${esc(TT('claim_hand_body', { from: h.from_org_name || '', to: h.to_org_name }))}</p>
      <button class="btn btn-green" data-action="claim-hand" data-id="${h.id}" data-agree="1">${esc(T('claim_yes_allow'))}</button>
      <div style="height:8px"></div><button class="btn btn-ghost" data-action="claim-hand" data-id="${h.id}" data-agree="0">${esc(T('claim_no_allow'))}</button></div>`).join('');
    const cases = d.cases.length ? d.cases.map((c) => `<div class="card claim-case"><div class="claim-case-top"><b>${esc(c.org_name)}</b><span class="claim-pill">${esc(c.status_text)}</span></div>
      <div class="claim-next">📅 ${esc(T('claim_next_date'))}: <b>${esc(c.next_date ? day(c.next_date) : T('claim_no_next'))}</b></div>
      <div class="small muted">${esc(T('case_claimed'))} ${app.inr(c.claimed_amount)} · ${esc(T('case_recovered'))} ${app.inr(c.recovered_amount)}</div>
      <ul class="claim-tl">${c.updates.map(updateLine).join('')}</ul></div>`).join('') : `<p class="muted">${esc(T('claim_my_none'))}</p>`;
    return `${head('📌', 'claim_more_mycase', 'more')}${reqs}${cases}<button class="btn btn-ghost" data-action="nav" data-to="claimguide">🏛️ ${esc(T('claim_where'))}</button>`;
  };

  /* ---------------- report without my name ---------------- */
  app.screens.anon = () => {
    const a = S.anon || { picks: [], count: '' };
    const g = S.guide;
    const nudge = g && g.group && g.group.group_claim_possible ? `<div class="card claim-group"><b>👥 ${esc(T('claim_group_title'))}</b><p>${esc(TT('claim_group_body', { n: g.group.coworkers }))}</p></div>` : '';
    const boxes = VIOLATIONS.map((v) => `<label class="claim-check"><input type="checkbox" data-action="claim-pick" data-v="${v}" ${a.picks.includes(v) ? 'checked' : ''}><span>${esc(T('claim_v_' + v))}</span></label>`).join('');
    let out = '';
    if (S.anonOut) {
      const o = S.anonOut;
      out = `<div class="card claim-out"><pre class="claim-pre">${esc(o.text)}</pre>
        <div class="small muted">${esc(T('claim_anon_count'))}: <b>${o.workers_affected}</b></div>
        ${o.warnings.includes('lone_worker') ? `<p class="banner claim-lone" role="alert">⚠ ${esc(T('claim_anon_lone'))}</p>` : ''}
        <button class="btn btn-primary" data-action="claim-copy">📋 ${esc(T('claim_anon_copy'))}</button><div style="height:8px"></div>
        <button class="btn btn-ghost" data-action="claim-page">📄 ${esc(T('claim_anon_print'))}</button></div>`;
    }
    return `${head('🕶️', 'claim_anon_btn', 'claimguide')}<p class="muted">${esc(T('claim_anon_intro'))}</p>${nudge}
      <h2>${esc(T('claim_anon_pick'))}</h2><div class="claim-checks">${boxes}</div>
      <button class="btn btn-primary" data-action="claim-make" ${a.picks.length ? '' : 'disabled'}>${esc(T('claim_anon_make'))}</button>${out}`;
  };

  /* ---------------- private help ---------------- */
  function noteCard(n) {
    const org = (S.orgs || [])[0];
    const shareBtn = n.shared_org
      ? `<span class="claim-ok">${esc(TT('claim_safe_shared', { org: (S.orgs.find((o) => o.org_id === n.shared_org) || { org_name: n.shared_org }).org_name }))}</span>
         <button class="btn btn-ghost" data-action="claim-unshare" data-id="${n.id}">${esc(T('claim_safe_unshare'))}</button>`
      : (org ? `<button class="btn btn-ghost" data-action="claim-share" data-id="${n.id}" data-org="${esc(org.org_id)}">${esc(TT('claim_safe_share', { org: org.org_name }))}</button>` : '');
    return `<div class="card claim-note"><p>${n.kind === 'voice' ? '🎙️ ' : ''}${esc(n.text)}</p><small class="muted">${esc(day(n.created_at))}</small>
      <div class="claim-note-actions">${shareBtn}<button class="btn btn-ghost" data-action="claim-note-del" data-id="${n.id}">${esc(T('claim_safe_del'))}</button></div></div>`;
  }
  app.screens.privatehelp = () => {
    const notes = S.notes;
    return `<div class="claim-head"><button class="claim-back" data-action="nav" data-to="more" aria-label="${esc(T('claim_back'))}">←</button><h1>🛡️ ${esc(T('claim_safe_title'))}</h1>
      <button class="claim-exit" data-action="claim-exit">${esc(T('claim_safe_exit'))}</button></div>
      <p>${esc(T('claim_safe_intro'))}</p><div class="card claim-law"><p>${esc(T('claim_safe_law'))}</p>
      <p><a class="claim-phone" href="tel:14490">📞 ${esc(T('claim_safe_line'))}</a></p><p class="small muted">${esc(T('claim_safe_nohelp'))}</p></div>
      <h2>${esc(T('claim_safe_note_title'))}</h2><p class="small muted">🔒 ${esc(T('claim_safe_private'))}</p>
      <textarea id="claim-note-text" class="claim-ta" rows="4" aria-label="${esc(T('claim_safe_note_title'))}">${esc(S.draft)}</textarea>
      <button class="btn btn-primary" data-action="claim-note-save">${esc(T('claim_safe_save'))}</button><div style="height:8px"></div>
      <button class="btn btn-ghost" data-action="claim-rec">${S.rec ? '⏹ ' + esc(T('claim_safe_stop')) : '🎙️ ' + esc(T('claim_safe_rec'))}</button>
      <div style="height:12px"></div>${notes === null ? wait() : notes.length ? notes.map(noteCard).join('') : `<p class="muted">${esc(T('claim_safe_empty'))}</p>`}`;
  };

  /* ---------------- actions ---------------- */
  const reload = () => app.loaders.privatehelp();
  Object.assign(app.actions, {
    'claim-hand'(el) {
      app.guard(el, async () => {
        await app.api.post(`/workers/${wid()}/claim/handover/${el.dataset.id}/consent`, { agree: el.dataset.agree === '1' });
        await get('mycase', 'my');
      });
    },
    'claim-pick'(el) {
      const a = S.anon; const v = el.dataset.v;
      a.picks = el.checked ? [...new Set([...a.picks, v])] : a.picks.filter((x) => x !== v);
      app.render();
    },
    'claim-make'(el) {
      app.guard(el, async () => {
        S.anonOut = await app.api.post(`/workers/${wid()}/claim/anonymous-report`, { violations: S.anon.picks });
        app.render();
      });
    },
    'claim-copy'() {
      const t = S.anonOut && S.anonOut.text; if (!t) return;
      try { navigator.clipboard.writeText(t).then(() => app.toast(T('claim_copied'), 'ok')); } catch (e) { /* ignore */ }
    },
    'claim-page'(el) {
      app.guard(el, async () => {
        const html = await app.api.request(`/workers/${wid()}/claim/anonymous-report/page`, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ violations: S.anon.picks }) }, 20000);
        const url = URL.createObjectURL(new Blob([typeof html === 'string' ? html : S.anonOut.html], { type: 'text/html' }));
        window.open(url, '_blank', 'noopener');
      });
    },
    'claim-note-save'(el) {
      const v = ((app.$('#claim-note-text') || {}).value || '').trim(); if (!v) return;
      app.guard(el, async () => { await app.api.post(`/workers/${wid()}/claim/safety/notes`, { text: v, kind: 'text' }); S.draft = ''; await reload(); });
    },
    'claim-note-del'(el) { app.guard(el, async () => { await app.api.request(`/workers/${wid()}/claim/safety/notes/${el.dataset.id}`, { method: 'DELETE' }, 15000); await reload(); }); },
    'claim-share'(el) { app.guard(el, async () => { await app.api.post(`/workers/${wid()}/claim/safety/notes/${el.dataset.id}/share`, { org_id: el.dataset.org }); await reload(); }); },
    'claim-unshare'(el) { app.guard(el, async () => { await app.api.post(`/workers/${wid()}/claim/safety/notes/${el.dataset.id}/unshare`, {}); await reload(); }); },
    async 'claim-rec'() {
      const ta = app.$('#claim-note-text'); if (ta) S.draft = ta.value;
      if (!S.rec) { if (await app.recorder.start({})) { S.rec = true; app.render(); } return; }
      S.rec = false;
      const r = await app.recorder.stop();
      app.render();
      if (!r || r.ms < 500) return;
      try {   // null worker id: the recording is not stored; only the words are kept, as a private note
        const out = await app.recorder.transcribe(r, state.lang, null);
        const text = ((out && out.transcript) || '').trim();
        if (text) { await app.api.post(`/workers/${wid()}/claim/safety/notes`, { text, kind: 'voice' }); await reload(); }
      } catch (e) { fail(e); }
    },
    'claim-exit'() {
      S.notes = null; S.draft = ''; S.rec = false;
      try { if (app.recorder.isBusy()) app.recorder.cancel(); } catch (e) { /* ignore */ }
      try { if (app.identity && app.identity.isDiscreet && app.identity.isDiscreet()) app.identity.lock(); } catch (e) { /* ignore */ }
      try { history.replaceState(null, '', location.pathname); } catch (e) { /* ignore */ }
      app.go('home');
    },
  });

  // private data never lingers after the worker changes or leaves the screen
  app.hooks.onScreen.push((name) => { if (name !== 'privatehelp') { S.notes = null; S.draft = ''; } });
}
