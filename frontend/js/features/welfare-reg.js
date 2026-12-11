// Feature module: welfare-reg. Government registration helper for e-Shram and the state construction
// welfare board (BOCW): eligibility check with construction days counted from the worker's own ledger,
// papers checklist, steps, official links only, status tracking (number masked for everyone but the
// owner), renewal / "you can apply" banner, printable work record. Backend: routes/welfare_reg.py.
// Every rule is shown as general guidance with "verify"; no Aadhaar number is collected.
import { strings } from './welfare-reg-strings.js';

export function register(app) {
  const { state, esc, T } = app;
  app.addStrings(strings);
  const S = state.wreg = { status: null, check: null, loading: false, age: '', epfo: null, tax: null,
    edit: {}, form: {}, alerts: [], loadedAt: 0, tried: 0, board: null, checkedOn: '' };
  const wid = () => state.worker && state.worker.id;
  const SCHEMES = ['eshram', 'bocw'];
  const scheme = (s) => T('wr_scheme_' + s);
  const verify = () => `<span class="wr-verify">${esc(T('wr_verify'))}</span>`;
  const loading = () => `<div class="center-load"><div class="spinner"></div><p class="muted">${esc(T('wr_loading'))}</p></div>`;
  const speakBtn = (text) => `<button class="speak" data-action="wr-say" data-text="${esc(text)}" aria-label="${esc(T('wr_hear'))}">🔊</button>`;

  /* ---------- data ---------- */
  async function loadStatus(force) {
    if (!wid() || S.loading) return;
    if (!force && S.status && Date.now() - S.loadedAt < 60000) return;
    S.loading = true;
    try {
      const r = await app.api.get(`/workers/${wid()}/welfare-reg`);
      S.status = r.status; S.alerts = r.alerts || []; S.board = r.board; S.checkedOn = r.checked_on || ''; S.loadedAt = Date.now();
      for (const s of SCHEMES) { if (!S.form[s]) S.form[s] = formFrom(S.status[s], r.work_state); }
    } catch (e) { /* offline or signed out: the banner simply stays hidden */ }
    S.loading = false;
    if (state.screen === 'wreg' || state.screen === 'home') app.render();
  }
  function formFrom(st, workState) {
    return { registered: !!st.registered, number: st.number || '', state: st.state || workState || '', reg_on: st.registered_on || '', exp_on: st.expires_on || '' };
  }
  async function loadCheck() {
    if (!wid()) return;
    const q = new URLSearchParams();
    if (S.age) q.set('age', S.age);
    if (S.epfo !== null) q.set('epfo', S.epfo ? 'true' : 'false');
    if (S.tax !== null) q.set('taxpayer', S.tax ? 'true' : 'false');
    try { S.check = await app.api.get(`/workers/${wid()}/welfare-reg/check?${q}`); }
    catch (e) { app.toast(app.errMsg(e), 'err'); }
    if (state.screen === 'wreg') app.render();
  }
  app.loaders.wreg = async () => { S.loadedAt = 0; await Promise.all([loadStatus(true), loadCheck()]); };

  /* ---------- pieces ---------- */
  const mark = (st) => (st === 'ok' ? '<b class="wr-ok" aria-hidden="true">✓</b>' : st === 'no' ? '<b class="wr-bad" aria-hidden="true">✗</b>' : '<b class="wr-q" aria-hidden="true">?</b>');
  const stText = (st) => (st === 'ok' ? T('wr_yes') : st === 'no' ? T('wr_no') : '?');
  function checkLabel(c) {
    if (c.key === 'age') return T('wr_c_age', { lo: c.min, hi: c.max });
    if (c.key === 'epfo') return T('wr_c_epfo');
    if (c.key === 'taxpayer') return T('wr_c_tax');
    if (c.key === 'construction') return T('wr_c_construction');
    return T('wr_c_days') + (c.short_by ? ` (${T('wr_days_short', { n: c.short_by })})` : '');
  }
  const checks = (list) => `<ul class="wr-checks">${list.map((c) => `<li>${mark(c.status)}<span>${esc(checkLabel(c))}</span><span class="wr-sr"> ${esc(stText(c.status))}</span></li>`).join('')}</ul>`;
  const verdict = (v) => `<p class="wr-verdict wr-v-${v}">${esc(T('wr_res_' + v))} ${verify()}</p>`;
  const steps = (keys) => `<ol class="wr-steps">${keys.map((k, i) => `<li><div><b class="small muted">${esc(T('wr_step', { n: i + 1 }))}</b><p>${esc(T(k))}</p></div>${speakBtn(T(k))}</li>`).join('')}</ol>`;
  const docKey = () => 'hisaab_wr_docs_' + wid();
  const docChecks = () => { try { return JSON.parse(app.store.get(docKey()) || '{}'); } catch (e) { return {}; } };
  const docs = (keys, scope) => { const c = docChecks(); return keys.map((k) => `<label class="wr-check"><input type="checkbox" data-action="wr-doc" data-k="${esc(scope + k)}" ${c[scope + k] ? 'checked' : ''}><span>${esc(T(k))}</span></label>`).join(''); };
  const link = (url, label) => `<a class="btn btn-ghost wr-link" href="${esc(url)}" target="_blank" rel="noopener noreferrer">🌐 ${esc(label)}</a>`;

  function nextCard(c) {
    const n = c.next || {}; const d = c.days;
    const key = 'wr_next_' + (n.kind || 'all_set');
    const text = T(key, { n: n.short_by != null ? n.short_by : d.short_by });
    return `<div class="card wr-next"><h2>${esc(T('wr_next_h'))}</h2><p class="wr-next-text">${esc(text)}</p>${speakBtn(text)}</div>`;
  }
  function daysCard(c) {
    const d = c.days; const pct = Math.min(100, Math.round((d.construction / d.need) * 100));
    return `<div class="card wr-days"><div class="lbl">${esc(T('wr_days_h'))}</div>
      <div class="wr-big">${esc(String(d.construction))}</div><div class="small muted">${esc(T('wr_days_of', { n: d.construction, need: d.need }))}</div>
      <div class="wr-prog" role="progressbar" aria-valuenow="${d.construction}" aria-valuemin="0" aria-valuemax="${d.need}"><i style="width:${pct}%"></i></div>
      <p class="${d.enough ? 'wr-good' : 'wr-warn'}">${d.enough ? '✓ ' + esc(T('wr_days_ok')) : '⏳ ' + esc(T('wr_days_short', { n: d.short_by }))}</p>
      <p class="small muted">${esc(T('wr_days_note'))}</p></div>`;
  }
  function yn(action, cur) {
    return `<div class="wr-yn"><button class="chip${cur === true ? ' on' : ''}" data-action="${action}" data-v="1">${esc(T('wr_yes'))}</button>
      <button class="chip${cur === false ? ' on' : ''}" data-action="${action}" data-v="0">${esc(T('wr_no'))}</button></div>`;
  }
  function eshramCard(c) {
    const e = c.eshram;
    return `<div class="card"><h2>🪪 ${esc(scheme('eshram'))}</h2>
      <label class="small muted" for="wr-age">${esc(T('wr_age_q'))}</label>
      <div class="wr-agerow"><input id="wr-age" class="input" type="number" inputmode="numeric" min="10" max="100" data-wr="age" value="${esc(S.age)}">
        <button class="btn btn-ghost wr-go" data-action="wr-check">${esc(T('wr_check_h'))}</button></div>
      <p class="wr-q-label">${esc(T('wr_epfo_q'))}</p>${yn('wr-epfo', S.epfo)}
      <p class="wr-q-label">${esc(T('wr_tax_q'))}</p>${yn('wr-tax', S.tax)}
      ${checks(e.checks)}${verdict(e.verdict)}
      <h3>${esc(T('wr_steps_h'))}</h3>${steps(e.steps)}
      <h3>${esc(T('wr_docs_h'))}</h3>${docs(e.documents, 'e_')}
      ${link(e.links.portal, T('wr_open_eshram'))}${link(c.csc_locator, T('wr_find_csc'))}</div>`;
  }
  function bocwCard(c) {
    const b = c.bocw; const bd = b.board || {};
    const boardLink = bd.url ? link(bd.url, T('wr_open_board', { state: bd.state })) : `<p class="small muted">${esc(T('wr_no_board_link'))}</p>`;
    return `<div class="card"><h2>🏗️ ${esc(scheme('bocw'))} ${verify()}</h2>
      ${bd.name ? `<p class="small muted">${esc(bd.name)}</p>` : ''}
      ${checks(b.checks)}${verdict(b.verdict)}
      <h3>${esc(T('wr_steps_h'))}</h3>${steps(b.steps)}
      <h3>${esc(T('wr_docs_h'))}</h3>${docs(b.documents, 'b_')}
      ${boardLink}${link(c.csc_locator, T('wr_find_csc'))}
      <button class="btn btn-ghost wr-gap" data-action="nav" data-to="benefits">🤝 ${esc(T('wr_ask_help'))}</button></div>`;
  }
  function renewBits(st) {
    const r = st.renewal || {};
    if (!st.registered || !st.expires_on) return '';
    const cls = r.state === 'expired' ? 'wr-bad-pill' : (r.state === 'due7' || r.state === 'due30') ? 'wr-warn-pill' : 'wr-ok-pill';
    const txt = r.days_left < 0 ? T('wr_ended') : T('wr_left', { n: r.days_left });
    return `<span class="wr-pill ${cls}">${esc(txt)}</span>`;
  }
  function statusCard(sch) {
    const st = S.status[sch]; const f = S.form[sch] || formFrom(st); const editing = !!S.edit[sch];
    const summary = `<div class="wr-sum"><span class="wr-pill ${st.registered ? 'wr-ok-pill' : 'wr-none-pill'}">${esc(st.registered ? T('wr_st_yes') : T('wr_st_no'))}</span> ${renewBits(st)}
      ${st.registered ? `<div class="small">${st.number ? esc(st.number) : (st.number_masked ? esc(st.number_masked) : '')}${st.state ? ' · ' + esc(st.state) : ''}</div>
      <div class="small muted">${st.registered_on ? esc(T('wr_reg_on')) + ': ' + esc(app.fmtDate(st.registered_on, state.lang, { day: 'numeric', month: 'short', year: 'numeric' })) : ''} ${st.expires_on ? ' · ' + esc(T('wr_exp_on')) + ': ' + esc(app.fmtDate(st.expires_on, state.lang, { day: 'numeric', month: 'short', year: 'numeric' })) : ''}</div>` : ''}</div>`;
    const form = `<div class="wr-form"><p class="wr-q-label">${esc(T('wr_registered_q'))}</p>
      <div class="wr-yn"><button class="chip${f.registered ? ' on' : ''}" data-action="wr-reg" data-s="${sch}" data-v="1">${esc(T('wr_st_yes'))}</button>
      <button class="chip${!f.registered ? ' on' : ''}" data-action="wr-reg" data-s="${sch}" data-v="0">${esc(T('wr_st_no'))}</button></div>
      ${f.registered ? `<label class="small muted" for="wr-n-${sch}">${esc(T('wr_number'))}</label>
        <input id="wr-n-${sch}" class="input" maxlength="40" autocomplete="off" data-wr="number" data-s="${sch}" value="${esc(f.number)}">
        <p class="small muted">${esc(T('wr_number_note'))}</p>
        ${sch === 'bocw' ? `<label class="small muted" for="wr-st-${sch}">${esc(T('wr_state'))}</label><input id="wr-st-${sch}" class="input" maxlength="40" data-wr="state" data-s="${sch}" value="${esc(f.state)}">` : ''}
        <label class="small muted" for="wr-ro-${sch}">${esc(T('wr_reg_on'))}</label><input id="wr-ro-${sch}" class="input" type="date" data-wr="reg_on" data-s="${sch}" value="${esc(f.reg_on)}">
        <label class="small muted" for="wr-ex-${sch}">${esc(T('wr_exp_on'))}</label><input id="wr-ex-${sch}" class="input" type="date" data-wr="exp_on" data-s="${sch}" value="${esc(f.exp_on)}">` : ''}
      <button class="btn btn-green wr-gap" data-action="wr-save" data-s="${sch}">${esc(T('wr_save'))}</button></div>`;
    return `<div class="card wr-status"><h3>${esc(scheme(sch))}</h3>${summary}
      ${editing ? form : `<button class="btn btn-ghost wr-gap" data-action="wr-edit" data-s="${sch}">✏️ ${esc(T('wr_edit'))}</button>`}</div>`;
  }

  /* ---------- screen ---------- */
  app.screens.wreg = () => {
    const c = S.check;
    if (!c || !S.status) return `<h1>🪪 ${esc(T('wr_title'))}</h1>${loading()}`;
    return `<h1>🪪 ${esc(T('wr_title'))}</h1>
      ${nextCard(c)}${daysCard(c)}
      <div class="card wr-mine"><h2>${esc(T('wr_status_h'))}</h2>${statusCard('bocw')}${statusCard('eshram')}</div>
      ${eshramCard(c)}${bocwCard(c)}
      <div class="card"><h2>📄 ${esc(T('wr_record_h'))}</h2><p class="small">${esc(T('wr_record_note'))}</p>
        <button class="btn btn-primary" data-action="wr-record">🖨️ ${esc(T('wr_record_btn'))}</button></div>
      <p class="small muted wr-foot">${esc(T('wr_checked', { d: c.checked_on }))} ${verify()}</p>`;
  };

  /* ---------- actions ---------- */
  const F = (s) => (S.form[s] = S.form[s] || formFrom(S.status[s], null));
  Object.assign(app.actions, {
    'wr-say'(el) { app.speak(el.dataset.text, state.lang, el); },
    'wr-check'() { loadCheck(); },
    'wr-epfo'(el) { S.epfo = el.dataset.v === '1'; loadCheck(); },
    'wr-tax'(el) { S.tax = el.dataset.v === '1'; loadCheck(); },
    'wr-edit'(el) { S.edit[el.dataset.s] = !S.edit[el.dataset.s]; app.render(); },
    'wr-reg'(el) { F(el.dataset.s).registered = el.dataset.v === '1'; app.render(); },
    'wr-save'(el) {
      const s = el.dataset.s; const f = F(s);
      app.guard(el, async () => {
        await app.api.request(`/workers/${wid()}/welfare-reg/${s}`, { method: 'PUT', headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ registered: f.registered, number: f.number || null, state: f.state || null, registered_on: f.reg_on || null, expires_on: f.exp_on || null }) });
        S.edit[s] = false; S.form[s] = null; await loadStatus(true); await loadCheck();
        app.toast('✓ ' + T('wr_saved'), 'ok', 2500);
      });
    },
    'wr-record'() {
      app.openAfter(async () => {
        const html = await app.api.get(`/workers/${wid()}/welfare-reg/work-record`, 30000);
        return URL.createObjectURL(new Blob([html], { type: 'text/html;charset=utf-8' }));
      });
    },
    'wr-doc'(el) { const c = docChecks(); c[el.dataset.k] = el.checked; app.store.set(docKey(), JSON.stringify(c)); },
    'wr-go'() { app.go('wreg'); },
  });
  // text inputs: keep the form state without re-rendering (the keyboard must stay open)
  document.addEventListener('input', (ev) => {
    const el = ev.target; if (!el || !el.dataset || !el.dataset.wr) return;
    if (el.dataset.wr === 'age') { S.age = el.value.replace(/[^0-9]/g, '').slice(0, 3); return; }
    const f = F(el.dataset.s); if (f) f[el.dataset.wr] = el.value;
  });
  document.addEventListener('change', (ev) => {
    const el = ev.target; if (el && el.dataset && el.dataset.wr === 'age') loadCheck();
  });

  /* ---------- entry points ---------- */
  const bannerFor = (a) => {
    if (a.kind === 'apply90') return T('wr_ban_apply90', { n: a.n });
    if (a.kind === 'expired') return T('wr_ban_expired', { scheme: scheme(a.scheme) });
    return T('wr_ban_renew', { scheme: scheme(a.scheme), n: a.days_left });
  };
  app.wreg = {
    // one card for the benefits screen (welfare.js calls this through a one-line hook)
    entry: () => (state.worker ? `<button class="btn btn-ghost wr-entry" data-action="wr-go">🪪 ${esc(T('wr_more'))}</button>` : ''),
  };
  app.slots.moreItems.push({ id: 'wreg', icon: '🪪', labelKey: 'wr_more', screen: 'wreg' });
  app.slots.homeTop.push(() => {
    // the worker is restored after onBoot on some paths: load once per minute when the home screen asks
    if (state.worker && !S.loading && Date.now() - S.tried > 60000) { S.tried = Date.now(); setTimeout(() => loadStatus(true), 0); }
    const a = (S.alerts || [])[0];
    if (!state.worker || !a) return '';
    const urgent = a.kind === 'expired' || a.kind === 'renew7';
    return `<button class="wr-banner${urgent ? ' urgent' : ''}" data-action="wr-go"><span aria-hidden="true">🪪</span><span>${esc(bannerFor(a))}</span></button>`;
  });
  app.hooks.onBoot.push(() => { loadStatus(false); });
  app.hooks.onScreen.push((name) => { if (name === 'home') loadStatus(false); });
}
