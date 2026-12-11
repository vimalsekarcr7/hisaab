// home: (1) monthly summary for the family back home, (2) "Download my full record", (3) "Call me back".
// Screens: familysum, export, callback. Backend: routes/home.py. Strings: home-strings.js. Doc: docs/dev/HOME.md.
// More rows are added with ids 'familysum', 'export', 'callback'; the merge places them in groups (more.js is not edited here).
import { STRINGS } from './home-strings.js';

export function register(app) {
  const { state, esc, T } = app;
  const S = state.home = { fam: null, preview: null, month: null, cb: null, err: null, loading: false, sentNote: false, botMsg: null, botCode: null, banner: { at: 0, cb: null, due: null } };
  app.addStrings(STRINGS);

  try {   // own stylesheet, so no shared HTML file needs a new link tag
    if (!document.querySelector('link[data-home-css]')) {
      const l = document.createElement('link');
      l.rel = 'stylesheet'; l.href = 'css/features/home.css'; l.setAttribute('data-home-css', '1');
      document.head.appendChild(l);
    }
  } catch (e) { /* ignore */ }

  const fill = (s, vars) => Object.keys(vars || {}).reduce((t, k) => t.split('{' + k + '}').join(vars[k]), s);
  const TT = (k, vars) => fill(T(k), vars);
  const wid = () => state.worker && state.worker.id;
  const discreet = () => { try { return !!(app.identity && app.identity.isDiscreet && app.identity.isDiscreet()); } catch (e) { return false; } };
  const fail = (e) => app.toast(app.errMsg(e), 'err');
  const day = (iso) => (iso ? app.fmtDate(String(iso).slice(0, 10), state.lang) : '');
  const monthName = (m) => {
    try { return new Date(m + '-15T12:00:00').toLocaleDateString(state.lang, { month: 'long', year: 'numeric' }); } catch (e) { return m; }
  };
  const monthAdd = (m, n) => { const d = new Date(m + '-15T12:00:00'); d.setMonth(d.getMonth() + n); return d.getFullYear() + '-' + String(d.getMonth() + 1).padStart(2, '0'); };
  const head = (icon, title, back) => `<div class="home-head"><button class="home-back" data-action="nav" data-to="${back || 'more'}" aria-label="${esc(T('h_back'))}">←</button><h1>${icon} ${esc(title)}</h1></div>`;
  const wait = () => `<div class="center-load"><div class="spinner"></div></div>`;
  const whenLabel = (w) => T({ now: 'h_cb_now', morning: 'h_cb_morning', evening: 'h_cb_evening' }[w] || 'h_cb_now');

  /* ---------------- entry points ---------------- */
  app.slots.moreItems.push({ id: 'familysum', icon: '🏠', labelKey: 'h_more_family', screen: 'familysum' });
  app.slots.moreItems.push({ id: 'export', icon: '📄', labelKey: 'h_more_export', screen: 'export' });
  app.slots.moreItems.push({ id: 'callback', icon: '📞', get labelKey() { return discreet() ? 'h_cn_title' : 'h_more_callback'; }, screen: 'callback' });
  ['familysum', 'export', 'callback'].forEach((s) => app.navScreens.add(s));

  // a "Call me back" button on the Help screen (not in discreet mode: the word help is not shown there)
  const helpScreen = app.screens.help;
  if (helpScreen) {
    app.screens.help = () => helpScreen() + (discreet() ? '' : `<div class="home-helpbtn"><button class="btn btn-ghost" data-action="nav" data-to="callback">📞 ${esc(T('h_more_callback'))}</button></div>`);
  }

  /* ---------------- Home banners ---------------- */
  async function loadBanners() {
    if (!wid()) return;
    const b = S.banner;
    try {
      const cb = await app.api.get(`/workers/${wid()}/home/callback`);
      b.cb = cb.open || null; S.cb = cb;
    } catch (e) { b.cb = null; }
    try {
      if (!discreet()) { const f = await app.api.get(`/workers/${wid()}/home/family`); b.due = f.due_month || null; } else b.due = null;
    } catch (e) { b.due = null; }
    if (state.screen === 'home') app.render();
  }
  app.slots.homeTop.push(() => {
    if (!state.worker) return '';
    const b = S.banner;
    if (Date.now() - b.at > 60000) { b.at = Date.now(); setTimeout(loadBanners, 0); }
    let out = '';
    if (b.cb) {
      const key = discreet() ? 'h_cn_s_requested' : 'h_cb_banner';
      out += `<button class="home-banner" data-action="nav" data-to="callback"><span aria-hidden="true">📞</span><span>${esc(TT(key, { when: whenLabel(b.cb.window) }))}</span></button>`;
    }
    if (b.due) out += `<button class="home-banner" data-action="nav" data-to="familysum"><span aria-hidden="true">🏠</span><span>${esc(T('h_fs_due'))}</span></button>`;
    return out;
  });

  /* ================= 1. family summary ================= */
  async function loadFamily(keepMonth) {
    if (!wid()) return;
    S.err = null; S.loading = true;
    try {
      S.fam = await app.api.get(`/workers/${wid()}/home/family`);
      if (!keepMonth || !S.month) S.month = S.fam.due_month || S.fam.month;
      S.preview = null;
      if (S.fam.consent && S.fam.contact) {
        try { S.preview = await app.api.get(`/workers/${wid()}/home/family/preview?month=${S.month}&language=${encodeURIComponent(state.lang)}`); } catch (e) { S.preview = null; }
      }
    } catch (e) { S.err = app.errMsg(e); }
    S.loading = false;
    if (state.screen === 'familysum') app.render();
  }
  app.loaders.familysum = () => { S.sentNote = false; S.botMsg = null; S.botCode = null; return loadFamily(false); };

  function contactForm() {
    const noms = (S.fam.nominees || []).map((n) => `<button class="opt home-nom" data-action="home-nominee" data-id="${n.id}">${esc(TT('h_fs_use', { name: n.name, relation: n.relation }))}</button>`).join('');
    return `${noms ? `<div class="opt-grid">${noms}</div>` : ''}
      <details class="home-add" ${S.fam.contact || noms ? '' : 'open'}><summary>${esc(T('h_fs_add'))}</summary>
        <label class="home-lbl" for="home-name">${esc(T('h_fs_name'))}</label><input id="home-name" class="home-in" autocomplete="off" maxlength="80">
        <label class="home-lbl" for="home-rel">${esc(T('h_fs_rel'))}</label><input id="home-rel" class="home-in" autocomplete="off" maxlength="40">
        <label class="home-lbl" for="home-phone">${esc(T('h_fs_phone'))}</label><input id="home-phone" class="home-in" inputmode="tel" autocomplete="off" maxlength="16">
        <button class="btn btn-primary" data-action="home-contact-save">${esc(T('h_save'))}</button></details>`;
  }

  function monthChips() {
    const cur = S.fam.month;
    return [0, -1, -2].map((d) => { const m = monthAdd(cur, d); return `<button class="home-chip" data-action="home-month" data-month="${m}" aria-pressed="${m === S.month}">${esc(monthName(m))}</button>`; }).join('');
  }

  function botBlock() {
    const bot = S.fam.bot || {};
    if (!bot.enabled || !S.fam.consent || !S.fam.contact) return '';
    let inner = '';
    if (bot.linked) {
      inner += `<p>${esc(TT('h_fs_bot_linked', { n: (bot.numbers || []).join(', ') }))}</p>
        <button class="btn btn-ghost" data-action="home-bot-send">${esc(T('h_fs_bot_send'))}</button>
        <button class="btn btn-ghost" data-action="home-bot-unlink">${esc(T('h_fs_bot_unlink'))}</button>`;
    } else if (S.botCode) {
      inner += `<p>${esc(T('h_fs_bot_how'))}</p><div class="home-code" translate="no">FAMILY ${esc(S.botCode.code)}</div>
        ${S.botCode.wa_me ? `<a class="btn btn-ghost" href="${esc(S.botCode.wa_me)}" target="_blank" rel="noopener">WhatsApp</a>` : ''}`;
    } else {
      inner += `<button class="btn btn-ghost" data-action="home-bot-code">${esc(T('h_fs_bot'))}</button>`;
    }
    return `<div class="card home-bot"><h2>${esc(T('h_fs_bot'))}</h2>${inner}${S.botMsg ? `<p class="banner" role="status">${esc(S.botMsg)}</p>` : ''}</div>`;
  }

  app.screens.familysum = () => {
    const f = S.fam;
    const title = T('h_more_family');
    if (!f) return head('🏠', title) + (S.err ? `<p class="banner err">${esc(S.err)}</p>` : wait());
    const c = f.contact;
    const switchBtn = `<button class="home-switch" role="switch" aria-checked="${f.consent}" data-action="home-consent" aria-label="${esc(T('h_fs_consent'))}"><span>${esc(T(f.consent ? 'h_on' : 'h_off'))}</span></button>`;
    let body = `<p class="muted">${esc(T('h_fs_intro'))}</p>
      <div class="card home-consent"><div class="home-row"><div class="home-row-txt"><b>${esc(T('h_fs_consent'))}</b><div class="small">${esc(T('h_fs_consent_desc'))}</div></div>${switchBtn}</div></div>
      <h2>${esc(T('h_fs_who'))}</h2>`;
    if (c) body += `<div class="card home-contact"><b>${esc(c.name)}</b> <span class="muted">(${esc(c.relation)}${c.phone ? ' · ' + esc(c.phone) : ''})</span>
      <label class="home-check"><input type="checkbox" data-action="home-incl" ${c.include_contractor ? 'checked' : ''}><span>${esc(T('h_fs_incl'))}</span></label>
      <button class="btn btn-ghost" data-action="home-contact-remove">${esc(T('h_fs_remove'))}</button></div>`;
    body += contactForm();
    if (f.consent && c) {
      const p = S.preview;
      body += `<h2>${esc(T('h_fs_prev'))}</h2><div class="home-chips" role="group" aria-label="${esc(T('h_month'))}">${monthChips()}</div>
        ${p ? `<div class="card home-prev"><pre class="home-pre" id="home-text">${esc(p.text)}</pre></div>
        <button class="btn btn-wa" data-action="home-send">💬 ${esc(T('h_fs_send'))}</button>${S.sentNote ? `<p class="banner" role="status">${esc(T('h_fs_sent'))}</p>` : ''}` : wait()}`;
    } else body += `<p class="muted">${esc(T('h_fs_need'))}</p>`;
    body += botBlock();
    body += `<h2>${esc(T('h_fs_hist'))}</h2>` + ((f.history || []).length ? `<ul class="home-hist">${f.history.map((h) => `<li><span>${esc(monthName(h.month))} · ${esc(h.recipient || '')}</span><small class="muted">${esc(day(h.sent_at || h.created_at))}${h.status === 'queued' ? ' ⏳' : ''}</small></li>`).join('')}</ul>` : `<p class="muted">${esc(T('h_fs_none'))}</p>`);
    return head('🏠', title) + body;
  };

  /* ================= 2. full record ================= */
  app.screens.export = () => `${head('📄', T('h_more_export'))}<p>${esc(T('h_ex_intro'))}</p>
    <button class="btn btn-primary" data-action="home-export">📄 ${esc(T('h_ex_open'))}</button>
    <p class="small muted">${esc(T('h_ex_note'))}</p><p class="small muted">🔒 ${esc(T('h_ex_verify'))}</p>`;

  /* ================= 3. call me back ================= */
  async function loadCb() {
    if (!wid()) return;
    S.err = null;
    try { S.cb = await app.api.get(`/workers/${wid()}/home/callback`); } catch (e) { S.err = app.errMsg(e); }
    if (state.screen === 'callback') app.render();
  }
  app.loaders.callback = () => { S.cbForm = { window: 'now', reason: 'other' }; return loadCb(); };

  function statusLine(r, dis) {
    if (r.status === 'requested') return TT(dis ? 'h_cn_s_requested' : 'h_cb_s_requested', { when: whenLabel(r.window) });
    if (r.status === 'called') return T(dis ? 'h_cn_s_done' : 'h_cb_s_called');
    if (r.status === 'no_answer') return T(dis ? 'h_cn_s_again' : 'h_cb_s_no_answer');
    return '';
  }

  app.screens.callback = () => {
    const c = S.cb;
    const dis = discreet() || (c && c.discreet);
    const title = T(dis ? 'h_cn_title' : 'h_more_callback');
    if (!c) return head('📞', title) + (S.err ? `<p class="banner err">${esc(S.err)}</p>` : wait());
    if (!c.linked) {
      if (dis) return `${head('📞', title)}<p>${esc(T('h_cn_unlinked'))}</p>`;
      const g = c.guidance || { helplines: [] };
      const lines = (g.helplines || []).map((h) => `<div class="card home-line"><b>${esc(h.name)}</b>
        <a class="home-phone" href="tel:${esc(String(h.phone).replace(/[^0-9+]/g, ''))}">📞 ${esc(h.phone)}</a>${h.hours ? `<div class="small muted">${esc(h.hours)}</div>` : ''}</div>`).join('');
      const checked = (g.helplines || []).map((h) => h.last_checked).filter(Boolean).sort().pop();
      return `${head('📞', title)}<div class="card home-un"><h2>${esc(T('h_cb_un_title'))}</h2><p>${esc(T('h_cb_un_how'))}</p>
        <button class="btn btn-primary" data-action="nav" data-to="help">🤝 ${esc(T('h_cb_open_help'))}</button></div>
        ${lines ? `<h2>${esc(T('h_cb_lines'))}</h2>${lines}<p class="small muted">${esc(TT('h_cb_lines_note', { date: checked ? day(checked) : '' }))}</p>` : ''}`;
    }
    const f = S.cbForm || { window: 'now', reason: 'other' };
    let status = '';
    const last = c.open || (c.requests && c.requests[0]);
    if (last) status = `<div class="card home-status st-${esc(last.status)}"><b>${esc(statusLine(last, dis))}</b>
      ${last.status === 'requested' ? `<button class="btn btn-ghost" data-action="home-cb-cancel" data-id="${last.id}">${esc(T('h_cb_cancel'))}</button>` : ''}</div>`;
    if (c.open) return `${head('📞', title)}${status}`;
    const wins = ['now', 'morning', 'evening'].map((w) => `<button class="opt home-win" data-action="home-win" data-w="${w}" aria-pressed="${f.window === w}">${esc(whenLabel(w))}</button>`).join('');
    const reasons = dis ? '' : `<h2>${esc(T('h_cb_why'))}</h2><div class="home-chips">${['wages', 'injury', 'safety', 'other'].map((r) => `<button class="home-chip" data-action="home-reason" data-r="${r}" aria-pressed="${f.reason === r}">${esc(T('h_cb_r_' + r))}</button>`).join('')}</div>`;
    return `${head('📞', title)}${status}<p>${esc(T(dis ? 'h_cn_intro' : 'h_cb_intro'))}</p>
      <h2>${esc(T('h_cb_when'))}</h2><div class="opt-grid home-wins">${wins}</div>${reasons}
      <label class="home-lbl" for="home-cb-phone">${esc(T('h_cb_phone'))}</label><input id="home-cb-phone" class="home-in" inputmode="tel" autocomplete="off" maxlength="16" value="${esc(c.phone || '')}">
      <button class="btn btn-primary" data-action="home-cb-send">${esc(T(dis ? 'h_cn_send' : 'h_cb_send'))}</button>`;
  };

  /* ---------------- actions ---------------- */
  const val = (id) => ((app.$(id) || {}).value || '').trim();
  Object.assign(app.actions, {
    'home-consent'(el) {
      app.guard(el, async () => {
        await app.api.post(`/workers/${wid()}/home/family/consent`, { granted: !S.fam.consent, language: state.lang });
        await loadFamily(true);
      });
    },
    'home-nominee'(el) { app.guard(el, async () => { await app.api.post(`/workers/${wid()}/home/family/contact`, { nominee_id: Number(el.dataset.id) }); await loadFamily(true); }); },
    'home-contact-save'(el) {
      const name = val('#home-name'), relation = val('#home-rel'), phone = val('#home-phone');
      if (!name || !relation) { app.toast(T('h_fs_need'), 'err'); return; }
      app.guard(el, async () => { await app.api.post(`/workers/${wid()}/home/family/contact`, { name, relation, phone: phone || null }); await loadFamily(true); });
    },
    'home-contact-remove'(el) { app.guard(el, async () => { await app.api.post(`/workers/${wid()}/home/family/remove`, {}); await loadFamily(true); }); },
    'home-incl'(el) {
      const c = S.fam.contact; if (!c) return;
      const on = el.checked;
      app.guard(el, async () => { await app.api.post(`/workers/${wid()}/home/family/contact`, { name: c.name, relation: c.relation, phone: c.phone, nominee_id: c.nominee_id || null, include_contractor: on }); await loadFamily(true); });
    },
    'home-month'(el) { S.month = el.dataset.month; S.sentNote = false; app.guard(el, () => loadFamily(true)); },
    'home-send'() {
      S.sentNote = true;   // open the tab first (popup-blocker safe), then record the share and point it at wa.me
      app.openAfter(() => app.api.post(`/workers/${wid()}/home/family/share`, { month: S.month, language: state.lang }).then((r) => {
        loadFamily(true).then(() => { S.sentNote = true; app.render(); });
        return r.wa_url;
      }));
    },
    'home-bot-code'(el) { app.guard(el, async () => { S.botCode = await app.api.post(`/workers/${wid()}/home/family/bot-code`, {}); app.render(); }); },
    'home-bot-send'(el) {
      app.guard(el, async () => {
        const r = await app.api.post(`/workers/${wid()}/home/family/bot-send`, { month: S.month, language: state.lang });
        S.botMsg = r.status === 'sent' ? T('h_fs_bot_sent') : r.status === 'queued' ? T('h_fs_bot_queued') : null;
        await loadFamily(true); S.botMsg = S.botMsg || null; app.render();
      });
    },
    'home-bot-unlink'(el) { app.guard(el, async () => { await app.api.post(`/workers/${wid()}/home/family/bot-unlink`, {}); S.botCode = null; await loadFamily(true); }); },
    'home-export'() {
      app.openAfter(() => app.api.post(`/workers/${wid()}/home/export/link`, {}).then((r) => r.url));
    },
    'home-win'(el) { S.cbForm.window = el.dataset.w; app.render(); },
    'home-reason'(el) { S.cbForm.reason = el.dataset.r; app.render(); },
    'home-cb-send'(el) {
      const phone = val('#home-cb-phone');
      app.guard(el, async () => {
        const r = await app.api.post(`/workers/${wid()}/home/callback`, { window: S.cbForm.window, reason: S.cbForm.reason, phone: phone || null });
        S.banner.at = 0;
        await loadCb();
        if (r && r.notice) app.toast(r.notice, 'ok');
      });
    },
    'home-cb-cancel'(el) { app.guard(el, async () => { await app.api.post(`/workers/${wid()}/home/callback/${el.dataset.id}/cancel`, {}); S.banner.at = 0; await loadCb(); }); },
  });

  // private data does not linger when the worker changes
  app.hooks.onScreen.push((name) => { if (!['familysum', 'callback'].includes(name)) { S.fam = null; S.preview = null; S.cb = null; } });
}
