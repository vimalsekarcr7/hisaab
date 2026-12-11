// Judges' one-page accuracy view. Reads GET /api/eval/summary (the latest eval/results/<date>.json).
(function () {
  var root = document.getElementById('ev-root');
  var LANG = { 'hi-IN': 'Hindi / Bhojpuri', 'bn-IN': 'Bengali', 'od-IN': 'Odia', 'ta-IN': 'Tamil', 'te-IN': 'Telugu',
               'kn-IN': 'Kannada', 'ml-IN': 'Malayalam', 'en-IN': 'English' };
  var METHOD = { rules: 'Rule parser', llm: 'LLM (sarvam-105b)', fast: 'Fast model (agent)' };
  var state = { cond: 'clean', method: 'llm' };
  var data = null;

  function esc(s) { return String(s).replace(/[&<>"]/g, function (c) { return { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c]; }); }
  function p(v) { return v == null ? '-' : Math.round(v * 1000) / 10 + '%'; }
  function cls(v, hi, mid, invert) {
    if (v == null) return '';
    var good = invert ? v <= hi : v >= hi, ok = invert ? v <= mid : v >= mid;
    return good ? 'g' : ok ? 'w' : 'b';
  }
  function cell(v, hi, mid, invert) { return '<td class="' + cls(v, hi, mid, invert) + '">' + p(v) + '</td>'; }
  function sec(v) { return v == null ? '-' : v.toFixed(v < 1 ? 2 : 1) + 's'; }

  function tiles() {
    var all = data.summary.ALL, c = all.clean || all.all;
    var m = c.methods[state.method] || c.methods.llm || c.methods.rules;
    var items = [
      [p(m.amount), 'amounts exactly right (' + METHOD[state.method] + ', clean audio)'],
      [p(m.hallucinated_amount), 'utterances with an amount nobody said'],
      [p(m.entry_type), 'entry type right (work, advance, kharchi, ...)'],
      [p(c.wer), 'word error rate of speech recognition (clean)'],
      [data.setup.utterances + ' / ' + data.setup.clips, 'gold utterances / audio clips']
    ];
    return '<div class="ev-tiles">' + items.map(function (t) {
      return '<div class="ev-tile"><b>' + t[0] + '</b><span>' + esc(t[1]) + '</span></div>';
    }).join('') + '</div>';
  }

  function table() {
    var rows = Object.keys(LANG).concat(['ALL']).map(function (lang) {
      var g = data.summary[lang] && data.summary[lang][state.cond];
      if (!g) return '';
      var m = g.methods[state.method];
      if (!m) return '';
      return '<tr><td>' + esc(lang === 'ALL' ? 'All languages' : LANG[lang]) + '</td>' +
        '<td>' + g.clips + '</td>' + cell(g.wer, 0.1, 0.25, true) + cell(g.cer, 0.05, 0.12, true) +
        cell(m.amount, 0.9, 0.75) + cell(m.hallucinated_amount, 0.02, 0.06, true) +
        cell(m.entry_type, 0.9, 0.75) + cell(m.hours, 0.9, 0.75) + cell(m.contractor, 0.85, 0.7) +
        cell(m.null_violation, 0.01, 0.04, true) +
        '<td>' + sec(g.stt_latency_p50_s) + ' / ' + sec(g.stt_latency_p90_s) + '</td>' +
        '<td>' + sec(m.latency_p50_s) + ' / ' + sec(m.latency_p90_s) + '</td></tr>';
    }).join('');
    return '<div class="ev-scroll"><table><thead><tr><th>Language</th><th>Clips</th><th>WER</th><th>CER</th>' +
      '<th>Amount exact</th><th>Invented amount</th><th>Entry type</th><th>Hours</th><th>Contractor</th>' +
      '<th>Invented field</th><th>STT p50 / p90</th><th>Extract p50 / p90</th></tr></thead><tbody>' + rows + '</tbody></table></div>';
  }

  function seg(name, opts) {
    return '<div class="ev-tabs" role="group" aria-label="' + name + '">' + opts.map(function (o) {
      return '<button data-' + name + '="' + o[0] + '" aria-pressed="' + (state[name] === o[0]) + '">' + esc(o[1]) + '</button>';
    }).join('') + '</div>';
  }

  function render() {
    var conds = Object.keys(data.summary.ALL).filter(function (k) { return k !== 'all'; });
    if (conds.indexOf(state.cond) < 0) state.cond = conds[0];
    root.innerHTML =
      '<h1>How accurate is Hisaab?</h1>' +
      '<p class="ev-sub">Measured on ' + esc(data.generated) + ' with the real pipeline: Sarvam speech-to-text, then three ways of turning the words into a wage entry. ' +
      'Every number comes from a script anyone can rerun (<code>eval/run_eval.py</code>).</p>' +
      (data.status_note ? '<div class="ev-note"><b>Read this first.</b> ' + esc(data.status_note) + '</div>' : '') +
      tiles() +
      '<h2>Per language</h2>' + seg('cond', conds.map(function (c) { return [c, c === 'clean' ? 'Clean audio' : c === 'noisy' ? 'Noisy phone line' : c]; })) +
      seg('method', [['rules', METHOD.rules], ['llm', METHOD.llm], ['fast', METHOD.fast]]) +
      table() +
      '<div class="ev-note"><b>Read this before quoting the numbers.</b><ul>' +
      '<li>The audio is synthetic (Sarvam text-to-speech, two voices per language). It is cleaner and slower than a real worker on a site, so real-world accuracy will be lower.</li>' +
      '<li>"Noisy" is a simulation: 8 kHz telephone band plus pink noise. It is not a substitute for real recordings.</li>' +
      '<li>' + data.setup.utterances + ' utterances (about 25 per language) is a smoke test, not a benchmark. Differences of a few points are noise.</li>' +
      '<li>The next step is a consented set of real recordings from partner organisations (300-500 clips per language).</li></ul></div>' +
      '<p class="ev-muted">Amount exact = every money field (paid, pending, advance, kharchi/deduction) equals what was said. ' +
      'Invented amount = the entry holds a rupee value nobody said. Invented field = any field that should stay empty was filled.</p>';
    root.querySelectorAll('[data-cond],[data-method]').forEach(function (b) {
      b.onclick = function () { if (b.dataset.cond) state.cond = b.dataset.cond; if (b.dataset.method) state.method = b.dataset.method; render(); };
    });
  }

  function renderPartial() {
    var t = data.rules_on_reference_text;
    var rows = Object.keys(LANG).concat(['ALL']).map(function (l) {
      var m = t[l]; if (!m) return '';
      return '<tr><td>' + esc(l === 'ALL' ? 'All languages' : LANG[l]) + '</td><td>' + m.n + '</td>' + cell(m.amount, 0.9, 0.75) +
        cell(m.hallucinated_amount, 0.02, 0.06, true) + cell(m.entry_type, 0.9, 0.75) + cell(m.hours, 0.9, 0.75) + '</tr>';
    }).join('');
    root.innerHTML = '<h1>How accurate is Hisaab?</h1>' +
      '<div class="ev-note"><b>Partial results.</b> ' + esc(data.status_note) + '</div>' +
      '<h2>Rule parser on the written utterances (no speech recognition)</h2>' +
      '<div class="ev-scroll"><table><thead><tr><th>Language</th><th>Utterances</th><th>Amount exact</th><th>Invented amount</th><th>Entry type</th><th>Hours</th></tr></thead><tbody>' + rows + '</tbody></table></div>' +
      '<p class="ev-muted">These are measured on hand-written text, so they exclude speech-recognition errors. Speech and LLM results will appear here once the evaluation is run.</p>';
  }

  fetch('/api/eval/summary').then(function (r) {
    if (!r.ok) throw new Error(r.status);
    return r.json();
  }).then(function (d) { data = d; if (d.status === 'partial') renderPartial(); else render(); }).catch(function () {
    root.innerHTML = '<h1>How accurate is Hisaab?</h1><p class="ev-muted">No evaluation results have been published on this server yet.</p>';
  });
})();
