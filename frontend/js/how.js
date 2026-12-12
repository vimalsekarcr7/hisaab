// "How Hisaab is built": fills the page with live numbers from GET /api/platform/depth (nothing hardcoded here).
(function () {
  'use strict';
  const $ = (s) => document.querySelector(s);
  const esc = (v) => String(v == null ? '' : v).replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
  const fmt = (n) => (typeof n === 'number' ? n.toLocaleString('en-IN') : esc(n));
  const stat = (n, label, cls) => `<div class="hw-stat"><div class="n ${cls || ''}">${typeof n === 'number' ? fmt(n) : esc(n)}</div><div class="l">${esc(label)}</div></div>`;
  const put = (key, html) => { document.querySelectorAll(`[data-live="${key}"]`).forEach((el) => { el.innerHTML = html; }); };
  const mins = (s) => (s % 60 === 0 ? `${s / 60} min` : `${s} s`);

  function render(d) {
    const p = d.parser;
    put('parser', stat(p.languages, 'languages understood without the AI') + stat(p.keyword_entries, 'keyword and phrase entries') +
      stat(p.number_word_entries, 'spoken-number word forms') + stat(p.network_calls, 'network calls to parse', 'ok'));
    const r = p.sample_result || {};
    put('parser-sample', `Live now: <code>${esc(p.sample_text)}</code><br>&rarr; worked <b>${esc(r.hours)} h</b>, paid <b>&#8377;${fmt(r.amount_paid)}</b>, pending <b>&#8377;${fmt(r.amount_pending)}</b>, contractor <b>${esc(r.contractor)}</b>, type ${esc(r.entry_type)}, date ${esc(r.work_date)}.`);

    const w = d.wage_law;
    const cfg = (k) => (w.config.find((c) => c.key === k) || {}).value;
    put('law', stat(w.min_wage_rows, `minimum-wage rows (${w.min_wage_states.length} states)`) +
      stat(cfg('overtime_daily_hours') + ' h', 'normal working day, then overtime') +
      stat((cfg('overtime_multiplier') || 0) + 'x', 'overtime pay multiplier') +
      stat(w.due_rules.length, 'wage periods with their own due date'));
    put('law-table', `<table><thead><tr><th>Wage period</th><th>Wages are due</th><th>Work on ${esc(w.example_work_date)} is due</th></tr></thead><tbody>` +
      w.due_rules.map((x) => `<tr><td>${esc(x.period)}</td><td>${esc(x.rule)}</td><td>${esc(x.example_due)}</td></tr>`).join('') +
      `</tbody></table><p class="hw-small">And ${esc(w.leaving_rule)}. States in the rate table: ${esc(w.min_wage_states.join(', '))}.</p>`);

    const e = d.evidence;
    const s = e.sample;
    put('evidence', stat(e.algorithm, 'hash algorithm') +
      (s ? stat(s.valid ? 'Valid' : 'BROKEN', `chain of ${s.hisaab_id} (${s.entries} entries), checked just now`, s.valid ? 'ok' : 'bad') : stat('n/a', 'demo chain not seeded')) +
      stat(e.tamper_detected === true ? 'Caught' : (e.tamper_detected === false ? 'MISSED' : 'n/a'), 'a changed amount is detected', e.tamper_detected ? 'ok' : 'bad') +
      stat(e.evidence_items, 'evidence items hashed (photos, receipts, voice)'));
    put('evidence-note', `${esc(e.link)}.` + (s ? ` Head of the chain: <code>${esc(s.head_hash)}...</code>` : ''));

    const pr = d.proof;
    put('proof', stat(pr.checks, 'weighted checks') + stat(pr.total_weight, 'points in total') + stat(pr.levels.map((l) => `${l.level} ${l.min_score}+`).join(' / '), 'levels'));
    const max = Math.max(...pr.weights.map((x) => x.weight));
    put('proof-bars', pr.weights.map((x) => `<div class="hw-bar"><span>${esc(x.check.replace(/_/g, ' '))}</span><span class="t"><i style="width:${(100 * x.weight) / max}%"></i></span><b>${x.weight}</b></div>`).join(''));

    const a = d.agent;
    put('agent', stat(a.tools, 'registered tools') + stat(a.offline_tools, 'reachable by keyword, no AI model') +
      `<div class="hw-stat" style="grid-column:1/-1"><div class="l">${esc(a.tool_names.slice(0, 18).join(', '))}${a.tool_names.length > 18 ? ', ...' : ''}</div></div>`);

    const f = d.fallbacks;
    const nice = { ok: 'Voice ok', degraded: 'Fallbacks ON', over_budget: 'Over budget' };
    put('fallbacks', stat(nice[f.voice] || f.voice, f.reason ? `circuit breaker (${f.reason})` : 'circuit breaker state now', f.voice === 'ok' ? 'ok' : 'bad') +
      stat(f.budget_per_day, `Sarvam calls per day budget (${fmt(f.calls_today)} used today)`) +
      stat(`${f.quotas.stt_calls_per_worker_day} / ${fmt(f.quotas.tts_chars_per_worker_day)} / ${f.quotas.chat_calls_per_worker_day}`, 'per worker per day: voice turns / speech characters / LLM calls') +
      stat(`${mins(f.breaker.no_credits_seconds)} / ${mins(f.breaker.outage_seconds)}`, `trip time: no credits / outage (${f.breaker.failures_to_trip} failures in ${f.breaker.window_seconds} s)`));
    const sim = d.simulate;
    put('sim-state', sim.active ? `A simulated outage is ON right now (${sim.seconds_left} s left). Voice and speech are on their fallbacks.`
      : (sim.real ? `A real ${esc(sim.real.reason)} flag is active.` : 'No simulated outage is running now.'));

    const l = d.languages;
    put('languages', stat(l.count, 'languages') + stat(`${l.stt}/${l.count}`, 'speech to text') + stat(`${l.tts}/${l.count}`, 'text to speech') +
      stat(`${l.translate}/${l.count}`, 'translation') + stat(`${l.native_reviewed}/${l.count}`, 'wording reviewed by a native speaker'));
    const yn = (b) => (b ? '<td class="y">yes</td>' : '<td class="no">no</td>');
    put('lang-table', '<table><thead><tr><th>Language</th><th>Code</th><th>Speech in</th><th>Speech out</th><th>Translate</th><th>Reviewed</th></tr></thead><tbody>' +
      l.languages.map((x) => `<tr><td>${esc(x.name)}</td><td>${esc(x.code)}</td>${yn(x.stt)}${yn(x.tts)}${yn(x.translate)}${x.reviewed ? '<td class="y">yes</td>' : '<td class="no">needs review</td>'}</tr>`).join('') + '</tbody></table>');

    const t = d.tests;
    put('tests', t.count == null ? stat('n/a', t.method) : (t.cases ? stat(t.cases.toLocaleString('en-IN'), 'test cases') : '') + stat(t.count, 'test functions') + stat(t.files, 'test files') + stat('SQLite + Postgres', 'both databases, every release'));

    const c = d.accuracy;
    put('accuracy', c.status ? stat(c.rules_utterances, 'written utterances checked by the rule parser') +
      stat(c.rules_all_core == null ? 'n/a' : Math.round(c.rules_all_core * 100) + '%', 'core fields right (in-sample: tuned on these)') +
      stat(c.live_clips, `synthetic voice clips through the real pipeline (${esc(c.status)} run, ${esc(c.generated)})`) +
      `<div class="hw-stat" style="grid-column:1/-1"><div class="l">${esc(c.caveat)}</div></div>` : `<div class="hw-stat"><div class="l">${esc(c.caveat)}</div></div>`);
  }

  fetch('/api/platform/depth', { headers: { Accept: 'application/json' } })
    .then((r) => { if (!r.ok) throw new Error(r.status); return r.json(); })
    .then((d) => { render(d); $('#hw-status').textContent = 'Live numbers, computed from the running app just now.'; })
    .catch(() => { const s = $('#hw-status'); s.textContent = 'Could not load the live numbers. Reload to try again.'; s.className = 'lg-meta hw-err'; });
})();
