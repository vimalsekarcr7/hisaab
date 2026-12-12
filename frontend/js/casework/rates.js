// Caseworker panel: minimum-wage rates (table min_wage_rates). A floating "Wage rates" button opens a
// panel that lists the rows and adds a new rate with an effective date and a source URL. Loaded by its
// own <script> tag in casework.html and independent of main.js; it reads the same session token.
// API: GET /api/rules/rates, POST /api/rules/rates (caseworker only).
const SKILLS = [['unskilled', 'Unskilled'], ['semi_skilled', 'Semi-skilled'], ['skilled', 'Skilled'], ['highly_skilled', 'Highly skilled']];
const esc = (s) => String(s ?? '').replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
const token = () => { try { return sessionStorage.getItem('cw_token'); } catch (e) { return null; } };
const nf = new Intl.NumberFormat('en-IN', { maximumFractionDigits: 2 });
const R = { open: false, rows: [], msg: '', err: false, busy: false };

async function api(path, opts = {}) {
  const headers = { ...(opts.headers || {}) };
  if (token()) headers.Authorization = 'Bearer ' + token();
  if (opts.body) headers['Content-Type'] = 'application/json';
  const res = await fetch('/api' + path, { ...opts, headers });
  const data = await res.json().catch(() => null);
  if (!res.ok) {
    const d = data && (data.message || data.detail);
    throw new Error(typeof d === 'string' ? d : res.status === 401 ? 'Sign in as a caseworker first.' : 'HTTP ' + res.status);
  }
  return data;
}

const css = document.createElement('style');
css.textContent = `
.rt-fab{position:fixed;right:16px;bottom:16px;z-index:40;min-height:48px;padding:0 18px;border-radius:999px;border:0;background:var(--tarp);color:#fff;font-weight:700;font-size:16px;cursor:pointer}
.rt-back{position:fixed;inset:0;z-index:50;background:rgba(20,33,61,.45);display:flex;justify-content:flex-end}
.rt-panel{width:min(760px,100%);height:100%;overflow:auto;background:var(--surface);padding:20px;box-sizing:border-box}
.rt-panel h2{margin:0 0 4px;font-size:22px}
.rt-top{display:flex;justify-content:space-between;align-items:center;gap:12px}
.rt-x{min-width:48px;min-height:48px;border:2px solid var(--line-strong);border-radius:12px;background:var(--surface);font-size:20px;cursor:pointer}
.rt-form{display:grid;grid-template-columns:repeat(auto-fit,minmax(170px,1fr));gap:10px;margin:14px 0;padding:14px;border:2px solid var(--line);border-radius:14px}
.rt-form label{display:block;font-size:13px;font-weight:600;color:var(--ink-2);margin-bottom:4px}
.rt-form input,.rt-form select{width:100%;min-height:48px;box-sizing:border-box;border:2px solid var(--line-strong);border-radius:10px;padding:8px 10px;background:var(--surface);color:var(--ink)}
.rt-form .wide{grid-column:1/-1}
.rt-go{min-height:48px;border:0;border-radius:12px;background:var(--marigold);color:var(--ink);font-weight:700;padding:0 20px;cursor:pointer}
.rt-t{width:100%;border-collapse:collapse;font-size:14px}
.rt-t th{text-align:left;padding:8px;border-bottom:2px solid var(--line);color:var(--ink-2);white-space:nowrap}
.rt-t td{padding:8px;border-bottom:1px solid var(--line);vertical-align:top}
.rt-t td.n{text-align:right;white-space:nowrap;font-weight:700}
.rt-pill{display:inline-block;padding:2px 10px;border-radius:999px;font-size:12px;font-weight:700}
.rt-pill.v{background:var(--paid-tint);color:var(--paid)}
.rt-pill.u{background:var(--marigold-tint);color:var(--amber-ink)}
.rt-msg{margin:8px 0;font-weight:600;color:var(--paid)}
.rt-msg.err{color:var(--signal-ink)}
.rt-note{color:var(--ink-2);font-size:14px;margin:4px 0 0}
`;
document.head.appendChild(css);

const fab = document.createElement('button');
fab.className = 'rt-fab'; fab.type = 'button'; fab.textContent = 'Wage rates';
fab.addEventListener('click', () => { R.open = true; R.msg = ''; load(); });
document.body.appendChild(fab);
const host = document.createElement('div');
document.body.appendChild(host);

async function load() {
  try { R.rows = (await api('/rules/rates')).rows; } catch (e) { R.msg = e.message; R.err = true; }
  render();
}

function render() {
  if (!R.open) { host.innerHTML = ''; return; }
  const today = new Date().toISOString().slice(0, 10);
  const rows = R.rows.map((r) => `<tr><td>${esc(r.state)}${r.zone ? ' · ' + esc(r.zone) : ''}</td><td>${esc(r.category)}</td><td>${esc(r.skill.replace('_', '-'))}</td>
    <td class="n">₹${nf.format(r.amount_per_day)}</td><td>${esc(r.effective_from)}</td>
    <td><span class="rt-pill ${r.verified ? 'v' : 'u'}">${r.verified ? 'verified' : 'verify'}</span></td>
    <td>${/^https?:\/\//.test(r.source_url || '') ? `<a href="${esc(r.source_url)}" target="_blank" rel="noopener noreferrer">source</a>` : '<span class="rt-note">none</span>'}</td></tr>`).join('');
  host.innerHTML = `<div class="rt-back" id="rt-back"><div class="rt-panel" role="dialog" aria-modal="true" aria-label="Minimum wage rates">
    <div class="rt-top"><h2>Minimum wage rates</h2><button class="rt-x" id="rt-x" type="button" aria-label="Close">✕</button></div>
    <p class="rt-note">Rates are revised twice a year (VDA). The rate in force on the entry date is used. Add a new row; old rows are never edited.</p>
    <form class="rt-form" id="rt-form">
      <div><label for="rt-state">State</label><input id="rt-state" required placeholder="Karnataka"></div>
      <div><label for="rt-skill">Skill level</label><select id="rt-skill">${SKILLS.map(([v, l]) => `<option value="${v}">${l}</option>`).join('')}</select></div>
      <div><label for="rt-amt">Amount per day (₹)</label><input id="rt-amt" type="number" min="1" step="0.01" required inputmode="decimal"></div>
      <div><label for="rt-eff">Effective from</label><input id="rt-eff" type="date" required value="${today}"></div>
      <div><label for="rt-zone">Zone (optional)</label><input id="rt-zone" placeholder="Zone 1"></div>
      <div><label for="rt-ver">Checked against notification?</label><select id="rt-ver"><option value="0">No, verify</option><option value="1">Yes, verified</option></select></div>
      <div class="wide"><label for="rt-src">Source URL (notification)</label><input id="rt-src" type="url" placeholder="https://..."></div>
      <div class="wide"><label for="rt-note">Note (optional)</label><input id="rt-note" maxlength="500"></div>
      <div class="wide"><button class="rt-go" type="submit"${R.busy ? ' disabled' : ''}>Add rate</button></div>
    </form>
    ${R.msg ? `<p class="rt-msg ${R.err ? 'err' : ''}" role="status">${esc(R.msg)}</p>` : ''}
    <div style="overflow:auto"><table class="rt-t"><thead><tr><th>State</th><th>Category</th><th>Skill</th><th>Per day</th><th>From</th><th>Status</th><th>Source</th></tr></thead><tbody>${rows || '<tr><td colspan="7">No rates yet.</td></tr>'}</tbody></table></div>
    </div></div>`;
  const close = () => { R.open = false; render(); };
  host.querySelector('#rt-x').addEventListener('click', close);
  host.querySelector('#rt-back').addEventListener('click', (e) => { if (e.target.id === 'rt-back') close(); });
  document.onkeydown_rt && document.removeEventListener('keydown', document.onkeydown_rt);   // ui-audit: Escape closes the drawer
  document.onkeydown_rt = (e) => { if (e.key === 'Escape' && R.open) close(); };
  document.addEventListener('keydown', document.onkeydown_rt);
  host.querySelector('#rt-form').addEventListener('submit', async (ev) => {
    ev.preventDefault();
    const v = (id) => host.querySelector('#' + id).value.trim();
    R.busy = true; R.msg = ''; R.err = false;
    try {
      await api('/rules/rates', { method: 'POST', body: JSON.stringify({
        state: v('rt-state'), skill: v('rt-skill'), amount_per_day: Number(v('rt-amt')), effective_from: v('rt-eff'),
        zone: v('rt-zone') || null, verified: v('rt-ver') === '1', source_url: v('rt-src') || null, note: v('rt-note') || null }) });
      R.msg = 'Rate added.';
      R.busy = false; await load(); return;
    } catch (e) { R.msg = e.message; R.err = true; }
    R.busy = false; render();
  });
}
