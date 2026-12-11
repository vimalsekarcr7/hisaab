// Nominee page: read-only view of a worker's record with the access code a helpdesk gave the family.
// The code lives in memory only (never in storage or the URL). Backend: routes/access.py (/api/access/family/*).
import { STRINGS, LANG_CODES } from './features/access-strings.js';

const root = document.getElementById('acc-f-root');
const esc = (s) => String(s ?? '').replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
const NATIVE = { 'hi-IN': 'हिन्दी', 'bn-IN': 'বাংলা', 'od-IN': 'ଓଡ଼ିଆ', 'ta-IN': 'தமிழ்', 'te-IN': 'తెలుగు', 'kn-IN': 'ಕನ್ನಡ', 'ml-IN': 'മലയാളം', 'en-IN': 'English' };
const inr = (n) => '₹' + new Intl.NumberFormat('en-IN', { maximumFractionDigits: 2 }).format(Number(n) || 0);
const S = { lang: pickLang(), code: '', data: null, error: '', busy: false };

function pickLang() {
  try { const v = localStorage.getItem('hisaab_lang'); if (v && LANG_CODES.includes(v)) return v; } catch (e) { /* ignore */ }
  return 'hi-IN';
}
const T = (k, v = {}) => {
  const row = STRINGS[k]; let s = (row && (row[S.lang] || row['en-IN'])) || k;
  for (const [a, b] of Object.entries(v)) s = s.replace('{' + a + '}', b);
  return s;
};

// fix5: the cooling-off start time in IST
const whenIst = (iso) => { try { return new Date(iso).toLocaleString(S.lang, { day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit', timeZone: 'Asia/Kolkata' }) + ' IST'; } catch (e) { return iso; } };

async function call(path, asText) {
  const r = await fetch('/api' + path, { headers: { 'X-Family-Code': S.code } });
  if (!r.ok) { let d = {}; try { d = await r.json(); } catch (e) { /* ignore */ } const e = new Error(d.error || 'http'); e.status = r.status; e.activeFrom = d.active_from || ''; throw e; }
  return asText === 'blob' ? r.blob() : (asText ? r.text() : r.json());
}

function render() {
  document.documentElement.lang = S.lang.slice(0, 2);
  const langs = LANG_CODES.map((c) => `<option value="${c}" ${c === S.lang ? 'selected' : ''}>${esc(NATIVE[c])}</option>`).join('');
  const bar = `<div class="acc-f-bar"><span class="acc-f-brand">₹ Hisaab</span><select id="lang" aria-label="Language">${langs}</select></div>`;
  root.innerHTML = bar + (S.data ? view() : login());
  document.getElementById('lang').addEventListener('change', (ev) => { S.lang = ev.target.value; try { localStorage.setItem('hisaab_lang', S.lang); } catch (e) { /* ignore */ } render(); });
  const f = document.getElementById('code-form');
  if (f) f.addEventListener('submit', (ev) => { ev.preventDefault(); open(document.getElementById('code').value); });
  root.querySelectorAll('[data-ev]').forEach((b) => b.addEventListener('click', () => openFile(b.dataset.ev)));
  const cl = document.getElementById('claim'); if (cl) cl.addEventListener('click', openClaim);
}

function login() {
  return `<h1>${esc(T('acc_f_title'))}</h1><p>${esc(T('acc_f_lead'))}</p>
    <form id="code-form" class="acc-f-card"><label for="code"><b>${esc(T('acc_code'))}</b></label>
    <input id="code" class="input" autocomplete="off" autocapitalize="characters" spellcheck="false" placeholder="XXXX-XXXX-XXXX" value="${esc(S.code)}">
    <p class="acc-f-err" role="alert">${esc(S.error)}</p><button class="acc-f-btn" type="submit" ${S.busy ? 'disabled' : ''}>${esc(T('acc_f_open'))}</button></form>`;
}

function view() {
  const d = S.data, w = d.worker, sm = d.summary || {};
  const rows = (d.entries || []).slice(0, 200).map((e) => `<tr><td>${esc(e.work_date)}</td><td>${esc(e.site || '')}</td><td class="n">${e.hours ?? ''}</td><td class="n">${inr(e.amount_paid)}</td><td class="n">${inr(e.amount_pending)}</td></tr>`).join('');
  const ev = (d.evidence || []).map((x) => `<div class="acc-f-ev"><span>${esc(x.kind || x.subkind || 'item')} ${esc(x.caption || '')} <span class="muted">${esc(String(x.received_at || x.created_at || '').slice(0, 10))}</span></span>
    <button class="acc-f-btn alt" style="margin:0" data-ev="${x.id}">${esc(T('acc_f_open_file'))}</button></div>`).join('');
  const until = String(d.expires_at || '').slice(0, 10);
  return `<h1>${esc(w.name)}</h1><div class="acc-f-ro" role="status">${esc(T('acc_f_ro'))} <span>${esc(T('acc_f_until', { d: until }))}</span></div>
    <div class="acc-f-hero"><div>${esc(T('acc_f_owed'))}</div><div class="big">${inr(sm.net_owed)}</div><div>${esc(w.hisaab_id)} · ${esc(d.nominee.name)} (${esc(d.nominee.relation)})</div></div>
    <button class="acc-f-btn" id="claim">${esc(T('acc_f_claim'))}</button>
    <div class="acc-f-card" style="margin-top:14px"><h2>${esc(T('acc_f_ledger'))}</h2><div class="acc-f-scroll"><table class="acc-f-table"><thead><tr><th>Date</th><th>Site</th><th class="n">Hrs</th><th class="n">Paid</th><th class="n">Pending</th></tr></thead><tbody>${rows}</tbody></table></div></div>
    <div class="acc-f-card"><h2>${esc(T('acc_f_evidence'))}</h2>${ev || '<p class="muted">-</p>'}</div>
    <div class="acc-f-card"><h2>${esc(T('acc_f_guide'))}</h2><ul class="acc-f-guide">${['g1', 'g2', 'g3', 'g4', 'g5'].map((k) => `<li>${esc(T('acc_f_' + k))}</li>`).join('')}</ul>
    <p class="acc-f-lawyer">${esc(T('acc_f_lawyer'))}</p></div>`;
}

async function open(code) {
  S.code = (code || '').trim(); S.error = ''; S.busy = true; render();
  try { S.data = await call('/access/family/view'); }
  catch (e) { S.data = null; S.error = e.status === 429 ? T('acc_f_locked') : (e.message === 'access_not_started' ? T('acc_f_wait', { when: whenIst(e.activeFrom) }) : T('acc_f_bad')); }  // fix5: cooling-off
  S.busy = false; render();
}
async function openFile(id) {
  const tab = window.open('', '_blank');
  try { const b = await call(`/access/family/evidence/${id}/file`, 'blob'); const u = URL.createObjectURL(b); if (tab) tab.location.href = u; }
  catch (e) { if (tab) tab.close(); }
}
async function openClaim() {
  const tab = window.open('', '_blank');
  try { const h = await call('/access/family/claim', true); const u = URL.createObjectURL(new Blob([h], { type: 'text/html' })); if (tab) tab.location.href = u; }
  catch (e) { if (tab) tab.close(); }
}

render();
