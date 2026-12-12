// gang: Feature module: jodi / gang (team). "My team" screen (members, per-person balances), the
// "Who worked?" chip row on the confirm screen (with per-person split), team balances in the ledger,
// and the group claim (Code on Wages s.45(5)) screen. Backend: routes/gang.py, gang.py.
import { STRINGS } from './gang-strings.js';

export function register(app) {
  const { state, esc, T, inr, num, $ } = app;
  app.addStrings(STRINGS);
  const S = state.gang = {
    data: null, wid: null, loading: false, error: null, form: null, rec: false,
    sel: [], custom: false, shares: {}, suggest: null, detectFor: null,
    claim: null, claimSel: null, claimLoading: false, fromConfirm: false,
  };
  app.navScreens.add('team_claim');

  const wid = () => state.worker && state.worker.id;
  const lang = () => (state.worker && state.worker.language) || state.lang;
  const members = () => (S.data && S.wid === wid() ? S.data.members || [] : []).filter((m) => m.active);
  const relLabel = (rel) => (!rel ? '' : STRINGS['tm_rel_' + rel] ? T('tm_rel_' + rel) : rel);
  const icon = (m) => (m.gender === 'F' ? '👩' : m.gender === 'M' ? '👨' : '🧑');
  const fail = (e) => { app.toast(app.errMsg(e), 'err'); };
  const withWork = () => members().filter((m) => m.entries > 0);

  /* ---------- data ---------- */
  async function loadTeam() {
    if (!wid()) return;
    if (S.wid !== wid()) { S.data = null; S.claim = null; S.sel = []; S.form = null; }
    S.loading = !S.data;
    const id = wid();
    try { S.data = await app.api.get(`/workers/${id}/team`); S.wid = id; S.error = null; } catch (e) { S.error = app.errMsg(e); }
    S.loading = false;
    if (['team', 'ledger', 'complaint'].includes(state.screen)) app.render();
    else if (state.screen === 'confirm') refreshBlock();
  }
  app.loaders.team = () => { loadTeam(); };
  app.team = { reload: loadTeam };

  /* ---------- More menu ---------- */
  app.slots.moreItems.push({ id: 'team', icon: '👥', labelKey: 'tm_title', screen: 'team' });

  /* ---------- My team screen ---------- */
  function formHtml() {
    const f = S.form; if (!f) return '';
    const rels = ['', 'wife', 'husband', 'brother', 'sister', 'son', 'daughter', 'father', 'mother', 'coworker', 'friend', 'other'];
    const known = rels.includes(f.relation || '') ? f.relation || '' : f.relation;
    const opts = rels.map((r) => `<option value="${r}" ${known === r ? 'selected' : ''}>${r ? esc(relLabel(r)) : '-'}</option>`).join('')
      + (f.relation && !rels.includes(f.relation) ? `<option value="${esc(f.relation)}" selected>${esc(f.relation)}</option>` : '');
    const g = (v, k) => `<option value="${v}" ${(f.gender || '') === v ? 'selected' : ''}>${esc(T(k))}</option>`;
    return `<div class="card gg-form"><h2>${f.id ? esc(T('tm_edit_member')) : esc(T('tm_add'))}</h2>
    <button class="btn btn-ghost gg-mic ${S.rec ? 'rec' : ''}" data-action="gg-mic">${S.rec ? '⏹ ' + esc(T('tm_stop')) : '🎤 ' + esc(T('tm_say'))}</button>
    <p class="small muted">${esc(T('tm_say_hint'))}</p>
    <div class="edit-grid">
    <div class="f full"><label for="gg-name">${esc(T('tm_name'))}</label><input class="input" id="gg-name" maxlength="80" value="${esc(f.name || '')}"></div>
    <div class="f"><label for="gg-rel">${esc(T('tm_relation'))}</label><select class="input" id="gg-rel">${opts}</select></div>
    <div class="f"><label for="gg-gender">${esc(T('tm_gender'))}</label><select class="input" id="gg-gender">${g('', 'tm_g_none')}${g('F', 'tm_g_f')}${g('M', 'tm_g_m')}</select></div>
    <div class="f"><label for="gg-phone">${esc(T('tm_phone'))}</label><input class="input" id="gg-phone" inputmode="tel" maxlength="20" value="${esc(f.phoneRaw || '')}" placeholder="${esc(f.phone || '')}"></div>
    <div class="f"><label for="gg-rate">${esc(T('tm_rate'))}</label><input class="input" id="gg-rate" type="number" inputmode="numeric" min="0" value="${esc(f.wage_rate == null ? '' : f.wage_rate)}"></div>
    </div>
    <div class="confirm-actions"><button class="btn btn-green" data-action="gg-save">✓ ${esc(T('tm_save'))}</button>
    <button class="btn btn-ghost" data-action="gg-cancel">${esc(T('tm_cancel'))}</button></div></div>`;
  }

  function statsHtml(m) {
    const cell = (k, v, cls = '') => `<div class="${cls}"><span class="small muted">${esc(T(k))}</span><b>${v}</b></div>`;
    if (!m.entries) return `<p class="small muted gg-none">${esc(T('tm_no_work'))}</p>`;
    return `<div class="sum-card gg-grid">${cell('tm_days', num(m.days))}${cell('tm_hours', num(m.hours))}${cell('tm_earned', inr(m.earned))}${cell('tm_paid', inr(m.paid))}
      ${cell('tm_pending', inr(m.pending), m.pending > 0 ? 'gg-pend' : '')}</div>${m.shortfall > 0 ? `<div class="gg-short" role="note">⚠️ ${esc(T('tm_short', { amt: inr(m.shortfall) }))}</div>` : ''}`;
  }

  function memberCard(m) {
    const meta = [relLabel(m.relation), m.phone && m.phone !== '-' ? m.phone : ''].filter(Boolean).join(' · ');
    return `<div class="card gg-card" data-member="${m.id}"><div class="gg-top"><span class="gg-av ${m.gender === 'F' ? 'gg-f' : ''}" aria-hidden="true">${icon(m)}</span>
      <div class="grow"><b class="gg-name">${esc(m.name)}</b>${meta ? `<div class="small muted">${esc(meta)}</div>` : ''}</div>
      <button class="link-btn" data-action="gg-edit" data-id="${m.id}">✏️ ${esc(T('tm_edit'))}</button>
      <button class="link-btn gg-del" data-action="gg-remove" data-id="${m.id}" aria-label="${esc(T('tm_remove'))}">🗑</button></div>${statsHtml(m)}</div>`;
  }

  app.screens.team = () => {
    if (S.loading && !S.data) return `<div class="center-load"><div class="spinner"></div><p>${esc(T('tm_loading'))}</p></div>`;
    if (!S.data) return `<h1>👥 ${esc(T('tm_title'))}</h1><p class="banner err">${esc(S.error || T('error'))}</p>`;
    const d = S.data, ms = members();
    const back = state.draft && S.fromConfirm ? `<button class="btn btn-ghost" data-action="gg-back-confirm">← ${esc(T('confirm_title'))}</button><div style="height:10px"></div>` : '';
    const women = d.totals && d.totals.women_days > 0 ? `<div class="card gg-women">💪 ${esc(T('tm_women', { n: d.totals.women, days: d.totals.women_days, amt: inr(d.totals.women_pending) }))}</div>` : '';
    const me = d.me && d.me.entries > 0 ? `<div class="card gg-card gg-me"><div class="gg-top"><span class="gg-av" aria-hidden="true">🧑</span><div class="grow"><b class="gg-name">${esc(state.worker.name)} (${esc(T('tm_me'))})</b><div class="small muted">${esc(T('tm_me_team'))}</div></div></div>${statsHtml(d.me)}</div>` : '';
    const list = ms.length ? `<h2>${esc(T('tm_balances'))}</h2>${ms.map(memberCard).join('')}${me}${women}` : `<div class="empty"><div class="ic">👥</div><p>${esc(T('tm_empty'))}</p></div>`;
    return `<h1>👥 ${esc(T('tm_title'))}</h1>${back}<p class="muted">${esc(T('tm_intro'))}</p>
      ${S.form ? formHtml() : `<button class="btn btn-primary" data-action="gg-add">➕ ${esc(T('tm_add'))}</button><div style="height:12px"></div>`}
      ${list}
      ${ms.length ? `<div class="confirm-actions"><button class="btn btn-green" data-action="nav" data-to="home">🎤 ${esc(T('tm_work_btn'))}</button>
      <button class="btn btn-ghost" data-action="gg-claim">📣 ${esc(T('tm_claim_btn'))}</button></div>` : ''}`;
  };

  function readForm() {
    const f = S.form; if (!f) return;
    const v = (id) => { const e = $('#' + id); return e ? e.value : undefined; };
    if (v('gg-name') !== undefined) f.name = v('gg-name');
    if (v('gg-rel') !== undefined) f.relation = v('gg-rel');
    if (v('gg-gender') !== undefined) f.gender = v('gg-gender');
    if (v('gg-phone') !== undefined) f.phoneRaw = v('gg-phone');
    if (v('gg-rate') !== undefined) f.wage_rate = v('gg-rate');
  }

  async function finishMic() {
    if (!S.rec) return;
    S.rec = false;
    const r = await app.recorder.stop();
    app.busyOverlay('transcribing');
    try {
      if (!r || r.ms < 500) { app.overlay(null); app.toast(T('too_short')); app.render(); return; }
      const out = await app.recorder.transcribe(r, state.lang, wid());
      const text = (out && out.transcript || '').trim();
      if (!text) app.toast(T('empty_transcript'));
      else {
        const p = await app.api.post(`/workers/${wid()}/team/parse-member`, { transcript: text });
        if (S.form) {
          if (p.name) S.form.name = p.name;
          if (p.relation) S.form.relation = p.relation;
          if (p.gender) S.form.gender = p.gender;
        }
      }
    } catch (e) {
      if (e instanceof app.ApiError && (e.status === 503 || e.code === 'key_not_set')) app.toast(T('key_missing'), '', 6000);
      else fail(e);
    }
    app.overlay(null); app.render();
  }

  async function saveForm() {
    readForm();
    const f = S.form; if (!f) return null;
    const name = (f.name || '').trim();
    if (!name) { app.toast(T('tm_need_name'), 'err'); return null; }
    const body = { name, relation: f.relation || null, gender: f.gender || null, wage_rate: f.wage_rate === '' || f.wage_rate == null ? null : Number(f.wage_rate) };
    if (f.phoneRaw) body.phone = f.phoneRaw;
    let m;
    if (f.id) m = await app.api.request(`/workers/${wid()}/team/members/${f.id}`, { method: 'PATCH', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) }, 20000);
    else m = await app.api.post(`/workers/${wid()}/team/members`, body);
    S.form = null;
    return m;
  }

  Object.assign(app.actions, {
    'gg-add'() { S.form = { id: null, name: '', relation: '', gender: '' }; app.render(); },
    'gg-edit'(el) {
      const m = members().find((x) => String(x.id) === el.dataset.id); if (!m) return;
      S.form = { id: m.id, name: m.name, relation: m.relation || '', gender: m.gender || '', phone: m.phone && m.phone !== '-' ? m.phone : '', wage_rate: m.wage_rate };
      app.render(); const e = $('#gg-name'); if (e) e.focus();
    },
    'gg-cancel'() { if (S.rec) { app.recorder.cancel && app.recorder.cancel(); S.rec = false; } S.form = null; app.render(); },
    'gg-save'(el) {
      app.guard(el, async () => {
        const m = await saveForm(); if (!m) return;
        app.toast('✓ ' + T('tm_member_added', { name: m.name }), 'ok', 2500);
        await loadTeam();
        app.render();
      });
    },
    'gg-remove'(el) {
      const m = members().find((x) => String(x.id) === el.dataset.id); if (!m) return;
      if (!window.confirm(T('tm_remove_q', { name: m.name }))) return;
      app.guard(el, async () => {
        await app.api.request(`/workers/${wid()}/team/members/${m.id}`, { method: 'DELETE' }, 15000);
        S.sel = S.sel.filter((i) => i !== m.id);
        await loadTeam();
      });
    },
    'gg-mic'(el) {
      app.guard(el, async () => {
        if (app.recorder.state() === 'recording') { await finishMic(); return; }
        if (app.recorder.isBusy()) return;
        readForm();
        try { await app.recorder.start({ onAuto: () => finishMic() }); } catch (e) { app.toast(T('mic_denied'), 'err', 6000); return; }
        S.rec = true; app.render();
      });
    },
    'gg-back-confirm'() { S.fromConfirm = false; app.go('confirm'); },
    'gg-claim'() { app.go('team_claim'); },
  });

  /* ---------- confirm screen: "Who worked?" ---------- */
  function splitAmount(total, n) {
    total = Math.round((Number(total) || 0) * 100) / 100;
    const unit = total === Math.floor(total) ? 1 : 0.01;
    const units = Math.round(total / unit), base = Math.floor(units / n), rem = units - base * n;
    return Array.from({ length: n }, (_, i) => Math.round((base + (i < rem ? 1 : 0)) * unit * 100) / 100);
  }
  // rows for me + chosen members: {key, name, hours, paid, pending}
  function computeShares() {
    const d = state.draft || {};
    const ids = S.sel.filter((id) => members().some((m) => m.id === id));
    const people = [{ key: 'me', name: T('tm_me') }, ...ids.map((id) => ({ key: String(id), name: members().find((m) => m.id === id).name }))];
    const hours = d.hours == null || d.hours === '' ? null : Number(d.hours);
    if (!S.custom) {
      const paid = splitAmount(d.amount_paid, people.length), pend = splitAmount(d.amount_pending, people.length);
      return people.map((p, i) => ({ ...p, hours, paid: paid[i], pending: pend[i] }));
    }
    return people.map((p) => ({ ...p, ...{ hours, paid: 0, pending: 0 }, ...(S.shares[p.key] || {}) }));
  }
  function startCustom() {
    if (S.custom) return;
    S.shares = {};
    computeShares().forEach((r) => { S.shares[r.key] = { hours: r.hours, paid: r.paid, pending: r.pending }; });
    S.custom = true;
  }

  function blockInner() {
    const sg = S.suggest || {};
    const ms = members();
    const chip = (on, act, attrs, label, extra = '') => `<button class="chip gg-chip ${on ? 'on' : ''}" ${on !== null ? `aria-pressed="${on}"` : ''} data-action="${act}" ${attrs}>${label}${extra}</button>`;
    let chips = `<span class="chip gg-chip on gg-me-chip" aria-pressed="true">🧑 ${esc(T('tm_me'))}</span>`;
    chips += ms.map((m) => chip(S.sel.includes(m.id), 'gg-toggle', `data-id="${m.id}"`, `${icon(m)} ${esc(m.name)}`)).join('');
    (sg.new_names || []).forEach((n) => { chips += chip(null, 'gg-add-suggest', `data-name="${esc(n)}" data-rel="${esc((sg.relations || [])[0] || '')}"`, `➕ ${esc(T('tm_add_chip', { name: n }))}`); });
    if (!(sg.new_names || []).length) (sg.relations || []).forEach((r) => { chips += chip(null, 'gg-new-rel', `data-rel="${esc(r)}"`, `➕ ${esc(T('tm_add_chip', { name: relLabel(r) }))}`); });
    if (!ms.length && !(sg.new_names || []).length && !(sg.relations || []).length) chips += chip(null, 'gg-new-rel', 'data-rel=""', `➕ ${esc(T('tm_add'))}`);
    let h = `<h2 class="gg-h">👥 ${esc(T('tm_who'))}</h2>${sg.team_hint && !S.sel.length ? `<p class="small muted">${esc(T('tm_suggest'))}</p>` : ''}<div class="gg-chips" role="group" aria-label="${esc(T('tm_who'))}">${chips}</div>`;
    if (!S.sel.length) return h + `<p class="small muted">${esc(T('tm_just_me'))}</p>`;
    const rows = computeShares();
    const tot = rows.reduce((a, r) => ({ paid: a.paid + (Number(r.paid) || 0), pending: a.pending + (Number(r.pending) || 0) }), { paid: 0, pending: 0 });
    const inp = (r, f, v, label) => `<label class="gg-in"><span class="small muted">${esc(label)}</span><input class="input" type="number" inputmode="decimal" min="0" step="${f === 'hours' ? '0.5' : '1'}" data-key="${esc(r.key)}" data-field="${f}" value="${v == null ? '' : esc(v)}"></label>`;
    h += `<div class="gg-split">${rows.map((r) => `<div class="gg-row"><b class="gg-pn">${esc(r.name)}</b><div class="gg-ins">${inp(r, 'hours', r.hours, T('tm_hours'))}${inp(r, 'paid', r.paid, '💵 ' + T('tm_paid'))}${inp(r, 'pending', r.pending, '⏳ ' + T('tm_pending'))}</div></div>`).join('')}</div>
      <p class="small"><b>${esc(T('tm_total'))}:</b> 💵 ${inr(tot.paid)} · ⏳ ${inr(tot.pending)}</p>
      <p class="small muted">${esc(S.custom ? T('tm_split_custom') : T('tm_split_equal'))}</p>
      ${S.custom ? `<button class="link-btn" data-action="gg-reset-split">↺ ${esc(T('tm_reset_split'))}</button>` : ''}`;
    return h;
  }
  function blockVisible() {
    const d = state.draft;
    if (!d || (d.entry_type || 'work') !== 'work' || !state.worker) return false;
    const sg = S.suggest || {};
    return members().length > 0 || !!sg.team_hint;
  }
  function refreshBlock() {
    if (state.screen !== 'confirm') return;
    const b = $('#gg-block');
    if (b && blockVisible()) { b.innerHTML = blockInner(); bindInputs(); }
    else if (!state.editing) app.render();
  }
  app.slots.confirmExtras.push(() => (blockVisible() ? `<div class="card gg-who" id="gg-block">${blockInner()}</div>` : ''));

  function bindInputs() {
    document.querySelectorAll('#gg-block .gg-in input').forEach((el) => {
      el.addEventListener('change', () => {
        startCustom();
        const key = el.dataset.key, f = el.dataset.field;
        S.shares[key] = { ...(S.shares[key] || {}), [f]: el.value === '' ? null : Number(el.value) };
        refreshBlock();
      });
    });
  }
  app.hooks.afterRender.push(() => { if ($('#gg-block')) bindInputs(); });

  Object.assign(app.actions, {
    'gg-toggle'(el) {
      const id = Number(el.dataset.id);
      S.sel = S.sel.includes(id) ? S.sel.filter((x) => x !== id) : [...S.sel, id];
      S.custom = false; S.shares = {};
      refreshBlock();
    },
    'gg-reset-split'() { S.custom = false; S.shares = {}; refreshBlock(); },
    'gg-add-suggest'(el) {
      app.guard(el, async () => {
        const m = await app.api.post(`/workers/${wid()}/team/members`, { name: el.dataset.name, relation: el.dataset.rel || null });
        await loadTeam();
        if (!S.sel.includes(m.id)) S.sel = [...S.sel, m.id];
        if (S.suggest) S.suggest = { ...S.suggest, new_names: (S.suggest.new_names || []).filter((n) => n !== el.dataset.name), relations: [] };
        S.custom = false; S.shares = {};
        refreshBlock();
      });
    },
    'gg-new-rel'(el) {
      if ($('#e-site') && app.readEdit) app.readEdit();
      S.form = { id: null, name: '', relation: el.dataset.rel || '', gender: '' }; S.fromConfirm = true;
      app.go('team');
    },
  });

  app.hooks.onScreen.push((screen) => {
    if (!state.worker) return;
    if (screen === 'home') { S.detectFor = null; S.fromConfirm = false; }
    if (screen === 'team' && !state.draft) S.fromConfirm = false;
    if (['ledger', 'complaint'].includes(screen)) loadTeam();
    if (screen === 'confirm') {
      if (!S.data) loadTeam();
      const tr = state.draftMeta && state.draftMeta.transcript;
      if (S.fromConfirm) { S.fromConfirm = false; return; }       // coming back from "add a person"
      if (S.detectFor !== (tr || '')) {
        S.detectFor = tr || ''; S.sel = []; S.custom = false; S.shares = {}; S.suggest = null;
        if (tr) {
          app.api.post(`/workers/${wid()}/team/detect`, { transcript: tr }).then((r) => {
            S.suggest = r;
            S.sel = (r.mentioned || []).filter((id) => members().some((m) => m.id === id));
            refreshBlock();
          }).catch(() => {});
        }
      }
    }
  });

  // save: send the allocation with the entry (backend splits it and seals it in the hashed meta)
  app.hooks.beforeSave.push(async (entry) => {
    if (state.screen !== 'confirm' || !S.sel.length || (entry.entry_type || 'work') !== 'work') return entry;
    const team = { member_ids: S.sel.filter((id) => members().some((m) => m.id === id)) };
    if (!team.member_ids.length) return entry;
    if (S.custom) {
      const rows = computeShares();
      team.shares = {};
      rows.forEach((r) => { team.shares[r.key] = { hours: r.hours, paid: Number(r.paid) || 0, pending: Number(r.pending) || 0 }; });
      entry.amount_paid = rows.reduce((a, r) => a + (Number(r.paid) || 0), 0);
      entry.amount_pending = rows.reduce((a, r) => a + (Number(r.pending) || 0), 0);
    }
    entry.team = team;
    return entry;
  });
  app.hooks.afterSave.push(async () => {
    const had = S.sel.length;
    S.sel = []; S.custom = false; S.shares = {}; S.suggest = null; S.detectFor = null;
    if (had) loadTeam();
  });

  /* ---------- ledger: per-member balance cards + the split on each entry ---------- */
  app.slots.ledgerTop.push(() => {
    const ms = withWork();
    if (!ms.length) return '';
    const card = (m) => `<div class="gg-mini ${m.shortfall > 0 ? 'gg-mini-short' : ''}"><span aria-hidden="true">${icon(m)}</span><div class="grow"><b>${esc(m.name)}</b><div class="small muted">${num(m.days)} ${esc(T('tm_days'))} · ${num(m.hours)} ${esc(T('tm_hours'))}</div></div>
      <div class="gg-amt"><b>${inr(m.pending)}</b><small>${esc(T('tm_pending'))}</small></div></div>`;
    return `<div class="card gg-ledger"><div class="gg-top"><h2 class="grow">👥 ${esc(T('tm_ledger_title'))}</h2><button class="link-btn" data-action="nav" data-to="team">${esc(T('tm_title'))} ›</button></div>${ms.map(card).join('')}</div>`;
  });
  app.slots.ledgerEntryExtras.push((e) => {
    const ms = e && e.meta && e.meta.members;
    if (!Array.isArray(ms) || !ms.length) return '';
    return `<div class="gg-entry small">👥 ${ms.map((m) => `${esc(m.name)} ${inr((m.paid || 0) + (m.pending || 0))}`).join(' · ')}</div>`;
  });

  /* ---------- complaint: claim for the whole team ---------- */
  app.slots.complaintExtras.push(() => {
    if (!withWork().length) return '';
    return `<div style="height:10px"></div><button class="btn btn-ghost gg-claim-btn" data-action="gg-claim">👥 ${esc(T('tm_claim_btn'))}</button>`;
  });

  /* ---------- group claim screen ---------- */
  const claimQs = () => (S.claimSel ? `member_ids=${S.claimSel.join(',')}&` : '');
  async function loadClaim() {
    if (!wid()) return;
    S.claimLoading = !S.claim;
    if (state.screen === 'team_claim') app.render();
    try {
      if (!S.data) await loadTeam();
      if (!S.claimSel) S.claimSel = withWork().map((m) => m.id);
      S.claim = await app.api.get(`/workers/${wid()}/team/claim/summary?${claimQs()}official_language=${encodeURIComponent(app.officialDefault ? app.officialDefault() : 'kn-IN')}`);
    } catch (e) { S.claim = null; S.error = app.errMsg(e); }
    S.claimLoading = false;
    if (state.screen === 'team_claim') app.render();
  }
  app.loaders.team_claim = () => { S.claim = null; S.claimSel = null; loadClaim(); };

  app.screens.team_claim = () => {
    if (S.claimLoading && !S.claim) return `<div class="center-load"><div class="spinner"></div><p>${esc(T('tm_loading'))}</p></div>`;
    const c = S.claim;
    if (!c || !c.member_count) return `<h1>👥 ${esc(T('tm_claim_title'))}</h1><div class="empty"><div class="ic">👥</div><p>${esc(T('tm_claim_none'))}</p></div>
      <button class="btn btn-ghost" data-action="nav" data-to="team">${esc(T('tm_title'))}</button>`;
    const picks = withWork().map((m) => `<label class="hc-check gg-pick"><input type="checkbox" data-action="gg-claim-pick" data-id="${m.id}" ${(S.claimSel || []).includes(m.id) ? 'checked' : ''}><span>${icon(m)} ${esc(m.name)}</span></label>`).join('');
    const rows = c.people.map((p) => `<div class="gg-claim-row"><div class="grow"><b>${esc(p.name)}</b>${p.lead ? ` <small class="muted">(${esc(T('tm_me'))})</small>` : ''}
      <div class="small muted">${num(p.days)} ${esc(T('tm_days'))} · ${esc(T('tm_pending'))} ${inr(p.pending)}${p.shortfall > 0 ? ' · ' + esc(T('tm_short', { amt: inr(p.shortfall) })) : ''}</div></div><b class="gg-claimed">${inr(p.claimed)}</b></div>`).join('');
    return `<h1>👥 ${esc(T('tm_claim_title'))}</h1><p class="muted">${esc(T('tm_claim_intro'))}</p>
      <div class="card"><h2>${esc(T('tm_claim_pick'))}</h2>${picks}</div>
      <div class="card gg-claim">${rows}<div class="gg-claim-row gg-claim-total"><b class="grow">${esc(T('tm_claim_total'))}</b><b class="gg-claimed">${inr(c.total_claimed)}</b></div></div>
      <p class="small muted">${esc(T('tm_claim_note'))}</p>
      <div class="confirm-actions"><button class="btn btn-primary" data-action="gg-claim-hear">🔊 ${esc(T('tm_claim_hear'))}</button>
      <button class="btn btn-ghost" data-action="gg-claim-open">📄 ${esc(T('tm_claim_open'))}</button>
      <button class="btn btn-wa" data-action="gg-claim-share">💬 ${esc(T('tm_claim_share'))}</button></div>`;
  };

  document.addEventListener('change', (ev) => {
    const el = ev.target;
    if (!el || el.dataset.action !== 'gg-claim-pick') return;
    const id = Number(el.dataset.id);
    const cur = S.claimSel || [];
    S.claimSel = el.checked ? [...new Set([...cur, id])] : cur.filter((x) => x !== id);
    loadClaim();
  });

  Object.assign(app.actions, {
    'gg-claim-hear'(el) { if (S.claim) app.guard(el, () => app.speak(S.claim.spoken_summary, lang(), null)); },
    // pdflink: a plain new tab has no login; fetch the page with the login and write it into the tab
    'gg-claim-open'(el) {
      const tab = window.open('', '_blank');
      app.guard(el, async () => {
        try {
          const html = await app.api.request(`/workers/${wid()}/team/claim?${claimQs()}official_language=${encodeURIComponent(app.officialDefault ? app.officialDefault() : 'kn-IN')}`, {}, 20000);
          if (tab && !tab.closed) { tab.document.open(); tab.document.write(html); tab.document.close(); }
        } catch (e) { if (tab && !tab.closed) tab.close(); throw e; }
      });
    },
    'gg-claim-share'() {
      if (S.claim && S.claim.whatsapp_text) window.open('https://wa.me/?text=' + encodeURIComponent(S.claim.whatsapp_text), '_blank', 'noopener');
    },
  });

  // the voice agent may ask for these screens (ui.go); refresh=true reloads team data
  app.team.applyUi = (ui) => { if (ui && ui.refresh) loadTeam(); return false; };
}
