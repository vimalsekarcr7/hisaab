// daily: Caseworker panel "Translation reports". A floating button opens a panel listing reports of wrong words
// (worker or caseworker, per language and string key), counts per language/key, a status change per report and a
// CSV export that feeds the native-review backlog (docs/dev/DAILY.md). Own <script> tag in casework.html, independent
// of main.js; it reads the same session token. API: GET /api/casework/translation-reports(.csv), PATCH .../{id}.
const esc = (s) => String(s ?? '').replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
const token = () => { try { return sessionStorage.getItem('cw_token'); } catch (e) { return null; } };
const R = { open: false, data: null, lang: '', msg: '', err: false };

async function call(path, opts = {}, raw = false) {
  const headers = { ...(opts.headers || {}) };
  if (token()) headers.Authorization = 'Bearer ' + token();
  if (opts.body) headers['Content-Type'] = 'application/json';
  const res = await fetch('/api' + path, { ...opts, headers });
  if (!res.ok) {
    const j = await res.json().catch(() => null);
    const d = j && (j.message || j.detail);
    throw new Error(typeof d === 'string' ? d : res.status === 401 ? 'Sign in as a caseworker first.' : 'HTTP ' + res.status);
  }
  return raw ? res.blob() : res.json();
}

const css = document.createElement('style');
css.textContent = `
.tr-fab{position:fixed;right:16px;bottom:74px;z-index:40;min-height:48px;padding:0 18px;border-radius:999px;border:0;background:var(--tarp-deep);color:#fff;font-weight:700;font-size:16px;cursor:pointer}
.tr-back{position:fixed;inset:0;z-index:50;background:rgba(20,33,61,.45);display:flex;justify-content:flex-start}
.tr-panel{width:min(900px,100%);height:100%;overflow:auto;background:var(--surface);padding:20px;box-sizing:border-box}
.tr-panel h2{margin:0 0 4px;font-size:22px}
.tr-top{display:flex;justify-content:space-between;align-items:center;gap:12px}
.tr-x,.tr-btn{min-width:48px;min-height:48px;border:2px solid var(--line-strong);border-radius:12px;background:var(--surface);font-size:16px;font-weight:700;cursor:pointer;padding:0 14px}
.tr-btn.go{background:var(--marigold);border-color:var(--marigold);color:var(--ink)}
.tr-bar{display:flex;gap:10px;flex-wrap:wrap;align-items:center;margin:12px 0}
.tr-bar select{min-height:48px;border:2px solid var(--line-strong);border-radius:10px;padding:0 10px;background:var(--surface);color:var(--ink)}
.tr-t{width:100%;border-collapse:collapse;font-size:14px;margin:8px 0 18px}
.tr-t th{text-align:left;padding:8px;border-bottom:2px solid var(--line);color:var(--ink-2);white-space:nowrap}
.tr-t td{padding:8px;border-bottom:1px solid var(--line);vertical-align:top}
.tr-t td.n{text-align:right;font-weight:700}
.tr-msg{margin:8px 0;font-weight:600;color:var(--paid)}.tr-msg.err{color:var(--signal-ink)}
.tr-note{color:var(--ink-2);font-size:14px}
.tr-t select{min-height:40px}
`;
document.head.appendChild(css);

const fab = document.createElement('button');
fab.className = 'tr-fab'; fab.type = 'button'; fab.textContent = 'Translation reports';
fab.addEventListener('click', () => { R.open = true; R.msg = ''; load(); });
document.body.appendChild(fab);
const host = document.createElement('div');
document.body.appendChild(host);

async function load() {
  try { R.data = await call('/casework/translation-reports' + (R.lang ? '?lang=' + encodeURIComponent(R.lang) : '')); R.err = false; }
  catch (e) { R.msg = e.message; R.err = true; R.data = null; }
  render();
}

async function download() {
  try {
    const blob = await call('/casework/translation-reports.csv', {}, true);
    const a = document.createElement('a');
    a.href = URL.createObjectURL(blob); a.download = 'translation-reports.csv';
    document.body.appendChild(a); a.click(); a.remove(); setTimeout(() => URL.revokeObjectURL(a.href), 2000);
  } catch (e) { R.msg = e.message; R.err = true; render(); }
}

function render() {
  if (!R.open) { host.innerHTML = ''; return; }
  const d = R.data;
  const langs = d ? Object.keys(d.by_lang).sort() : [];
  const keys = d ? d.by_key.map((k) => `<tr><td>${esc(k.lang)}</td><td>${esc(k.key)}</td><td class="n">${k.count}</td></tr>`).join('') : '';
  const rows = d ? d.reports.map((r) => `<tr><td>${r.id}</td><td>${esc((r.created_at || '').slice(0, 10))}</td><td>${esc(r.lang)}</td>
    <td>${esc(r.screen || '')}${r.str_key ? ' / ' + esc(r.str_key) : ''}</td><td>${esc(r.shown_text || '')}</td><td>${esc(r.correction || '')}</td>
    <td>${esc(r.source)}</td><td><select data-id="${r.id}" aria-label="Status of report ${r.id}">${['new', 'reviewed', 'fixed', 'wontfix'].map((s) => `<option${s === r.status ? ' selected' : ''}>${s}</option>`).join('')}</select></td></tr>`).join('') : '';
  host.innerHTML = `<div class="tr-back" id="tr-back"><div class="tr-panel" role="dialog" aria-modal="true" aria-label="Translation reports">
    <div class="tr-top"><h2>Translation reports</h2><button class="tr-x" id="tr-x" type="button" aria-label="Close">✕</button></div>
    <p class="tr-note">Workers and caseworkers report wrong words in the app. Counts feed the native-review backlog; export the CSV for the reviewer, then mark rows fixed.</p>
    <div class="tr-bar"><label>Language <select id="tr-lang"><option value="">All</option>${langs.map((l) => `<option${l === R.lang ? ' selected' : ''}>${esc(l)}</option>`).join('')}</select></label>
      <button class="tr-btn go" id="tr-csv" type="button">Export CSV</button><span class="tr-note">${d ? d.total : 0} reports</span></div>
    ${R.msg ? `<p class="tr-msg ${R.err ? 'err' : ''}" role="status">${esc(R.msg)}</p>` : ''}
    <h3>Counts per language and string</h3>
    <table class="tr-t"><thead><tr><th>Language</th><th>Key / screen</th><th>Reports</th></tr></thead><tbody>${keys || '<tr><td colspan="3">No reports yet.</td></tr>'}</tbody></table>
    <h3>All reports</h3>
    <div style="overflow:auto"><table class="tr-t"><thead><tr><th>#</th><th>Date</th><th>Lang</th><th>Where</th><th>Shown text</th><th>Correction</th><th>From</th><th>Status</th></tr></thead><tbody>${rows || '<tr><td colspan="8">None.</td></tr>'}</tbody></table></div>
    </div></div>`;
  const close = () => { R.open = false; render(); };
  host.querySelector('#tr-x').addEventListener('click', close);
  host.querySelector('#tr-back').addEventListener('click', (e) => { if (e.target.id === 'tr-back') close(); });
  document.onkeydown_tr && document.removeEventListener('keydown', document.onkeydown_tr);   // ui-audit: Escape closes the drawer
  document.onkeydown_tr = (e) => { if (e.key === 'Escape' && R.open) close(); };
  document.addEventListener('keydown', document.onkeydown_tr);
  host.querySelector('#tr-csv').addEventListener('click', download);
  host.querySelector('#tr-lang').addEventListener('change', (e) => { R.lang = e.target.value; load(); });
  host.querySelectorAll('select[data-id]').forEach((s) => s.addEventListener('change', async () => {
    try { await call('/casework/translation-reports/' + s.dataset.id, { method: 'PATCH', body: JSON.stringify({ status: s.value }) }); R.msg = 'Status saved.'; R.err = false; }
    catch (e) { R.msg = e.message; R.err = true; }
    load();
  }));
}
