// claim: caseworker add-on (loaded by casework.html after main.js). Self-contained: it watches the
// dashboard DOM and adds (1) a Directory page (where-to-file authorities, admin edit), (2) "Tell the
// worker" and "Hand over" cards on a case, (3) notes a worker chose to show this helpdesk.
// API: backend/app/routes/claim.py. English only, like the rest of the dashboard.
const root = document.getElementById('casework-root');
const esc = (s) => String(s ?? '').replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
const tok = () => { try { return sessionStorage.getItem('cw_token'); } catch (e) { return null; } };
const KIND = { labour_office: 'Labour office', inter_state_migrant_cell: 'Inter-state migrant cell', bocw_board: 'Construction workers welfare board', legal_aid: 'Legal aid', helpline: 'Helpline', ngo: 'NGO' };
const D = { active: false, data: null, edit: null, err: null };
let busy = false;

async function api(path, opts = {}) {
  const headers = { ...(opts.headers || {}) };
  if (tok()) headers.Authorization = 'Bearer ' + tok();
  if (opts.body) headers['Content-Type'] = 'application/json';
  const res = await fetch('/api' + path, { ...opts, headers });
  const data = await res.json().catch(() => null);
  if (!res.ok) throw new Error((data && (data.message || data.detail)) || 'HTTP ' + res.status);
  return data;
}
const post = (p, b) => api(p, { method: 'POST', body: JSON.stringify(b || {}) });
function toast(msg, err) {
  const t = document.getElementById('cw-toast'); if (!t) return;
  t.textContent = msg; t.className = 'cw-toast' + (err ? ' err' : ''); t.hidden = false;
  clearTimeout(toast.t); toast.t = setTimeout(() => { t.hidden = true; }, 4000);
}
const val = (id) => (document.getElementById(id) || {}).value || '';

/* ---------------- directory page ---------------- */
function authForm(a) {
  a = a || {};
  const kinds = Object.entries(KIND).map(([k, l]) => `<option value="${k}" ${a.kind === k ? 'selected' : ''}>${esc(l)}</option>`).join('');
  return `<div class="cw-card"><h3>${a.id ? 'Edit entry #' + a.id : 'Add an entry'}</h3>
    <div class="cw-grid g3"><div><label class="f" for="cd-kind">Type</label><select class="i" id="cd-kind">${kinds}</select></div>
    <div><label class="f" for="cd-state">State (blank = national)</label><input class="i" id="cd-state" value="${esc(a.state || '')}"></div>
    <div><label class="f" for="cd-district">District</label><input class="i" id="cd-district" value="${esc(a.district || '')}"></div></div>
    <label class="f" for="cd-name">Name</label><input class="i" id="cd-name" value="${esc(a.name || '')}">
    <label class="f" for="cd-address">Address</label><input class="i" id="cd-address" value="${esc(a.address || '')}">
    <div class="cw-grid g3"><div><label class="f" for="cd-phone">Phone</label><input class="i" id="cd-phone" value="${esc(a.phone || '')}"></div>
    <div><label class="f" for="cd-hours">Hours</label><input class="i" id="cd-hours" value="${esc(a.hours || '')}"></div>
    <div><label class="f" for="cd-src">Source URL (official page)</label><input class="i" id="cd-src" value="${esc(a.source_url || '')}"></div></div>
    <label class="f" for="cd-note">Note for workers</label><input class="i" id="cd-note" value="${esc(a.note || '')}">
    <label class="f" style="display:flex;gap:8px;align-items:center"><input type="checkbox" id="cd-ver" ${a.verified ? 'checked' : ''}> Verified from the source page (needs a source URL; today's date is recorded)</label>
    <div style="height:10px"></div><button class="btn primary" data-claim="dir-save" data-id="${a.id || ''}">Save</button>
    ${a.id ? '<button class="btn" data-claim="dir-cancel">Cancel</button>' : ''}</div>`;
}
function dirPage() {
  if (D.err) return `<div class="callout red">${esc(D.err)}</div>`;
  if (!D.data) return '<div class="cw-empty">Loading...</div>';
  const d = D.data;
  const rows = d.items.map((a) => `<tr class="${a.active ? '' : 'flag'}"><td>${esc(KIND[a.kind] || a.kind)}</td><td>${esc(a.state || 'National')}${a.district ? '<br><span class="small muted">' + esc(a.district) + '</span>' : ''}</td>
    <td><b>${esc(a.name)}</b>${a.address ? '<br><span class="small">' + esc(a.address) + '</span>' : ''}${a.note ? '<br><span class="small muted">' + esc(a.note) + '</span>' : ''}</td>
    <td>${esc(a.phone || '-')}${a.hours ? '<br><span class="small muted">' + esc(a.hours) + '</span>' : ''}</td>
    <td>${a.verified ? `<span class="badge b-resolved">Verified ${esc(a.last_checked || '')}</span>` : '<span class="badge b-verify">Check before going</span>'}${a.source_url ? `<br><a class="small" href="${esc(a.source_url)}" target="_blank" rel="noopener">source</a>` : ''}</td>
    <td>${d.can_edit ? `<button class="btn sm" data-claim="dir-edit" data-id="${a.id}">Edit</button> ${a.active ? `<button class="btn sm" data-claim="dir-del" data-id="${a.id}">Hide</button>` : '<span class="small muted">hidden</span>'}` : ''}</td></tr>`).join('');
  return `<p class="muted">Offices a worker is shown on the "Where to file" screen. Only mark an entry verified after reading it on the official page.</p>
    <div class="cw-card cw-scroll"><table class="cw-t"><thead><tr><th>Type</th><th>Place</th><th>Name</th><th>Contact</th><th>Status</th><th></th></tr></thead><tbody>${rows}</tbody></table></div>
    ${d.can_edit ? authForm(D.edit) : '<p class="small muted">Only an admin caseworker can add or edit entries.</p>'}`;
}
async function loadDir() {
  try { D.data = await api('/casework/directory'); D.err = null; } catch (e) { D.err = e.message; }
  paintDir();
}
function paintDir() {
  const main = root.querySelector('.cw-main'); if (!main || !D.active) return;
  const top = main.querySelector('.cw-top');
  main.querySelectorAll('[data-claim-page]').forEach((n) => n.remove());
  Array.from(main.children).forEach((c) => { if (c !== top && !c.hasAttribute('data-claim-page')) c.style.display = 'none'; });
  const h = top && top.querySelector('h1'); if (h) h.textContent = 'Directory';
  const box = document.createElement('div'); box.setAttribute('data-claim-page', '1'); box.innerHTML = dirPage();
  main.appendChild(box);
}

/* ---------------- case cards ---------------- */
function caseCard(caseId) {
  return `<div class="cw-card" data-claim-card="update"><h3>Tell the worker</h3>
    <p class="small muted">Shown in the worker's "My case" and sent on WhatsApp if linked. Status changes above are shared automatically; private notes never are.</p>
    <div class="cw-grid g2"><div><label class="f" for="cu-date">Hearing date</label><input class="i" id="cu-date" type="date"></div>
    <div><label class="f" for="cu-note">Message to share with worker</label><input class="i" id="cu-note" maxlength="300"></div></div>
    <div style="height:10px"></div><button class="btn" data-claim="send-update" data-id="${caseId}">Share with worker</button></div>
    <div class="cw-card" data-claim-card="handover"><h3>Hand over to another helpdesk</h3>
    <p class="small muted">For example home-state and work-state NGOs. The worker must agree in the app first; every step is logged.</p>
    <div class="cw-grid g2"><div><label class="f" for="ho-org">Helpdesk code</label><input class="i" id="ho-org" autocapitalize="characters"></div>
    <div><label class="f" for="ho-mode">How</label><select class="i" id="ho-mode"><option value="share">Share (you keep the case)</option><option value="transfer">Transfer (case moves)</option></select></div></div>
    <div style="height:10px"></div><button class="btn" data-claim="ho-request" data-id="${caseId}">Ask the worker to agree</button>
    <div id="ho-list" class="small" style="margin-top:10px"></div></div>`;
}
async function loadHandovers(caseId) {
  const el = document.getElementById('ho-list'); if (!el) return;
  try {
    const rows = await api(`/casework/cases/${caseId}/handovers`);
    const label = { requested: 'waiting for the worker', consented: 'worker agreed', declined: 'worker said no', done: 'done', cancelled: 'cancelled' };
    el.innerHTML = rows.length ? rows.map((h) => `<div>${esc(h.mode)} to <b>${esc(h.to_org_name || h.to_org)}</b>: ${esc(label[h.state] || h.state)}
      ${h.state === 'consented' ? `<button class="btn sm" data-claim="ho-complete" data-id="${h.id}" data-case="${caseId}">Complete handover</button>` : ''}</div>`).join('') : '<span class="muted">No handovers yet.</span>';
  } catch (e) { el.textContent = e.message; }
}
async function loadSharedNotes(workerId, host) {
  try {
    const rows = await api(`/casework/workers/${workerId}/shared-safety-notes`);
    if (!rows.length) return;
    const card = document.createElement('div'); card.className = 'cw-card'; card.setAttribute('data-claim-card', 'safety');
    card.innerHTML = `<h3>Private notes the worker chose to show you</h3>${rows.map((n) => `<div class="note">${esc(n.text)}<br><small>${esc(String(n.shared_at).slice(0, 10))}</small></div>`).join('')}
      <p class="small muted">Handle with care. Do not copy these into packets or share further without her say-so.</p>`;
    host.after(card);
  } catch (e) { /* not linked or none */ }
}

function enhance() {
  if (!root.querySelector('.cw-shell')) return;
  const nav = root.querySelector('.cw-nav');
  if (nav && !nav.querySelector('[data-claim-nav]')) {
    const b = document.createElement('button'); b.setAttribute('data-claim-nav', '1'); b.innerHTML = '<span aria-hidden="true">📍</span> Directory';
    if (D.active) b.setAttribute('aria-current', 'page');
    nav.appendChild(b);
  }
  if (D.active) {
    if (!root.querySelector('[data-claim-page]')) { if (D.data) paintDir(); else loadDir(); }
    nav && nav.querySelectorAll('[data-act="nav"]').forEach((n) => n.removeAttribute('aria-current'));
    return;
  }
  const save = root.querySelector('[data-act="set-status"][data-id]');
  if (save && !root.querySelector('[data-claim-card="update"]')) {
    const id = save.dataset.id;
    save.closest('.cw-card').insertAdjacentHTML('afterend', caseCard(id));
    loadHandovers(id);
  }
  const open = root.querySelector('[data-act="case-for"][data-id]');
  if (open && !root.querySelector('[data-claim-card="safety"]')) {
    const host = open.closest('.row'); if (host && !host.hasAttribute('data-claim-safety-asked')) { host.setAttribute('data-claim-safety-asked', '1'); loadSharedNotes(open.dataset.id, host); }
  }
}

let timer = null;
new MutationObserver(() => { clearTimeout(timer); timer = setTimeout(enhance, 60); }).observe(root, { childList: true, subtree: true });

document.addEventListener('click', async (ev) => {
  const nb = ev.target.closest('[data-claim-nav]');
  if (nb) { D.active = true; D.data = null; D.edit = null; root.querySelectorAll('.cw-main > *').forEach((c) => { if (!c.classList.contains('cw-top')) c.style.display = 'none'; }); loadDir(); enhance(); return; }
  if (ev.target.closest('[data-act="nav"]')) D.active = false;   // main.js re-renders the chosen view
  const el = ev.target.closest('[data-claim]'); if (!el || busy) return;
  busy = true;
  try {
    const a = el.dataset.claim;
    if (a === 'dir-edit') { D.edit = D.data.items.find((x) => String(x.id) === el.dataset.id); paintDir(); window.scrollTo(0, document.body.scrollHeight); }
    else if (a === 'dir-cancel') { D.edit = null; paintDir(); }
    else if (a === 'dir-del') { await api(`/casework/directory/${el.dataset.id}`, { method: 'DELETE' }); toast('Entry hidden'); await loadDir(); }
    else if (a === 'dir-save') {
      const body = { kind: val('cd-kind'), state: val('cd-state'), district: val('cd-district'), name: val('cd-name'), address: val('cd-address'),
        phone: val('cd-phone'), hours: val('cd-hours'), source_url: val('cd-src'), note: val('cd-note'), verified: document.getElementById('cd-ver').checked };
      if (el.dataset.id) await api(`/casework/directory/${el.dataset.id}`, { method: 'PUT', body: JSON.stringify(body) });
      else await post('/casework/directory', body);
      D.edit = null; toast('Saved'); await loadDir();
    } else if (a === 'send-update') {
      await post(`/casework/cases/${el.dataset.id}/worker-update`, { hearing_date: val('cu-date') || null, note: val('cu-note') || null });
      document.getElementById('cu-date').value = ''; document.getElementById('cu-note').value = ''; toast('Shared with the worker');
    } else if (a === 'ho-request') {
      await post(`/casework/cases/${el.dataset.id}/handover`, { to_org: val('ho-org'), mode: val('ho-mode') });
      toast('Request sent to the worker'); await loadHandovers(el.dataset.id);
    } else if (a === 'ho-complete') {
      await post(`/casework/handovers/${el.dataset.id}/complete`); toast('Handed over'); await loadHandovers(el.dataset.case);
    }
  } catch (e) { toast(e.message || 'Something went wrong', true); } finally { busy = false; }
});
enhance();
