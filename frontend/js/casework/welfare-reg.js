// welfare-reg: read-only registration column for the caseworker's linked-workers table.
// Self-contained (loaded by one import line in main.js). It watches the page, and when the "Linked workers"
// table is on screen it fetches /api/casework/welfare-reg/statuses (linked + consented workers only,
// numbers masked by the server) and appends a "Registration" cell to each row. It never writes anything.
const root = document.getElementById('casework-root');
let cache = null; let inFlight = false; let applying = false;

const token = () => { try { return sessionStorage.getItem('cw_token'); } catch (e) { return null; } };
const esc = (s) => String(s ?? '').replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));

function badge(st) {
  if (!st) return '<span class="badge">-</span>';
  const parts = [];
  for (const [k, label] of [['bocw', 'Board card'], ['eshram', 'e-Shram']]) {
    const s = st[k]; if (!s) continue;
    const r = (s.renewal || {}).state;
    const bad = r === 'expired' || r === 'due7';
    const cls = !s.registered ? '' : bad ? 'b-verify' : '';
    const txt = !s.registered ? 'not registered' : (s.number_masked || 'registered') + (s.expires_on ? ' · till ' + s.expires_on : '');
    parts.push(`<div class="small"><span class="badge ${cls}">${esc(label)}</span> ${esc(txt)}${bad ? ' (renewal due)' : ''}</div>`);
  }
  return parts.join('');
}

async function load() {
  if (inFlight) return; inFlight = true;
  try {
    const res = await fetch('/api/casework/welfare-reg/statuses', { headers: token() ? { Authorization: 'Bearer ' + token() } : {} });
    cache = res.ok ? (await res.json()).statuses || {} : {};
  } catch (e) { cache = {}; }
  inFlight = false; apply();
}

function apply() {
  if (applying || !cache) return;
  const table = [...root.querySelectorAll('table.cw-t')].find((t) => t.querySelector('th') && /Linked since/.test(t.textContent) && /Worker/.test(t.textContent));
  if (!table || table.dataset.wreg) return;
  applying = true;
  table.dataset.wreg = '1';
  const head = table.querySelector('thead tr'); const th = document.createElement('th'); th.textContent = 'Registration'; head.appendChild(th);
  table.querySelectorAll('tbody tr[data-id]').forEach((tr) => { const td = document.createElement('td'); td.innerHTML = badge(cache[tr.dataset.id]); tr.appendChild(td); });
  applying = false;
}

new MutationObserver(() => {
  if (applying) return;
  const t = [...root.querySelectorAll('table.cw-t')].find((x) => /Linked since/.test(x.textContent) && !x.dataset.wreg);
  if (!t) return;
  if (cache) apply(); else load();
}).observe(root, { childList: true, subtree: true });
// refresh the cache whenever the table is rebuilt for a new visit
root.addEventListener('click', () => { cache = null; });
