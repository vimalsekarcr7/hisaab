// Home-screen voice flow: hold/tap the mic -> record -> transcribe -> extract -> confirm screen.
// Uses the shared app.recorder, so other features (e.g. a global push-to-talk) can reuse the
// same mic: app.recorder.isBusy() is true while this flow is recording.
export function register(app) {
  const { state, esc, T, $ } = app;
  let holding = false;
  const fmtTimer = (ms) => { const s = Math.floor(ms / 1000); return `0:${String(s).padStart(2, '0')} / 0:30`; };
  const cbs = {
    onTick: (ms) => { const el = $('#rec-timer'); if (el) el.textContent = fmtTimer(ms); },
    onAuto: () => finishRecording(),
    onLevel: (lv) => { const c = $('#rec-core'); if (c) c.style.transform = `scale(${1 + lv * 0.35})`; },
  };

  function recordingOverlay() {
    app.overlay(`<div class="rec-pulse"><div class="core" id="rec-core">🎤</div></div>
    <h1>${esc(T('listening'))}</h1><div class="timer" id="rec-timer" aria-live="off">0:00 / 0:30</div>
    <p>${esc(T('release_hint'))}</p>
    <button class="btn btn-red" data-action="stop-rec" aria-label="${esc(T('stop'))}">⏹ ${esc(T('stop'))}</button>`);
  }

  async function micDown(e) {
    e.preventDefault();
    if (state.busy || app.recorder.isBusy()) return;
    if (!app.recorder.supported()) { app.toast(T('mic_denied'), 'err'); return; }
    if (app.voiceResting && app.voiceResting() && !(await app.voiceReady())) { app.toast(T('voice_resting_type'), '', 6000); if (app.actions['va-type']) app.actions['va-type'](); return; }   // mic-resting
    try { e.currentTarget.setPointerCapture(e.pointerId); } catch (x) { /* ignore */ }
    holding = true;
    app.stopSpeech();
    try {
      await app.recorder.start(cbs);
    } catch (err) {
      holding = false; app.overlay(null);
      app.toast(T('mic_denied'), 'err', 6000); return;
    }
    if (app.recorder.state() === 'recording') recordingOverlay();
  }
  function micUp() {
    if (!holding) return;
    holding = false;
    // Long press = hold-to-talk, release sends. Quick tap = tap-to-start, tap Stop to send.
    if (app.recorder.state() === 'recording' && Date.now() - app.recorder.startedAt() > 600) finishRecording();
  }

  async function finishRecording() {
    if (app.recorder.state() !== 'recording' || state.busy) return;
    state.busy = true; app.busyOverlay('transcribing');
    const r = await app.recorder.stop();
    try {
      if (!r || r.ms < 700 || r.blob.size < 500) { app.overlay(null); app.toast(T('too_short')); return; }
      const auto = !!(app.langdetect && app.langdetect.enabled());   // langdetect:
      const out = await app.recorder.transcribe(r, state.lang, undefined, { autoDetect: auto });
      const text = (out && out.transcript || '').trim();
      if (!text) { app.overlay(null); app.toast(T('empty_transcript')); return; }
      const used = (auto && out.language_used) || state.lang;   // langdetect: extraction + read-back in the spoken language
      // mic-route: the big Home mic records work entries; a question or command ("मेरा कितना बाकी है?",
      // "पर्ची दिखाओ") goes to the voice assistant instead, so it is answered and never mistaken for an entry.
      if (/[?？]\s*$/.test(text) && app.actions['va-try']) { app.overlay(null); app.actions['va-try']({ dataset: { text } }); return; }
      await runExtract(text, used, out, { fromMic: true });
      if (auto && app.langdetect) app.langdetect.note(used);
    } catch (e) {
      app.overlay(null);
      if (e instanceof app.ApiError && (e.status === 503 || e.code === 'key_not_set')) {
        state.health = { ...(state.health || {}), sarvam_key_set: false };
        app.toast(T('key_missing'), '', 6000);
        if (state.screen === 'home') { app.render(); const s = $('#samples'); s && s.scrollIntoView({ behavior: 'smooth' }); }
      } else app.toast(app.errMsg(e), 'err');
    } finally { state.busy = false; }
  }

  // transcribeRes (optional) is the /api/transcribe response; it is kept on draftMeta so
  // features (e.g. evidence) can read audio_id etc. in a beforeSave hook.
  // mic-route: does an extracted draft record anything (hours, times, money, piece work, no-work day)?
  const pos = (v) => Number(v) > 0;
  function hasEntry(d) {
    if (!d) return false;
    if (d.entry_type === 'no_work' || d.no_work) return true;
    return !!(d.hours || (d.start_time && d.end_time) || pos(d.amount_paid) || pos(d.amount_pending) || pos(d.advance)
      || pos(d.amount) || pos(d.kharchi) || pos(d.units));
  }
  async function runExtract(transcript, language, transcribeRes, opts = {}) {
    app.busyOverlay('understanding');
    try {
      const res = await app.api.extract(state.worker.id, transcript, language);
      if (opts.fromMic && !hasEntry(res.draft) && app.actions['va-try']) {   // mic-route: not a work entry: let the assistant answer
        app.overlay(null); app.actions['va-try']({ dataset: { text: transcript } }); return;
      }
      state.draft = { ...(res.draft || {}) };
      state.draftMeta = { transcript, language, missing: res.missing_fields || [], confirmation_text: res.confirmation_text || '', wage: res.wage_check || null, source: res.source, transcribe: transcribeRes || null };
      state.editing = false;
      app.overlay(null);
      app.go('confirm');
      if (state.draftMeta.confirmation_text) app.speak(state.draftMeta.confirmation_text, language, $('#btn-replay'), { quiet: true });
    } catch (e) { app.overlay(null); app.toast(app.errMsg(e), 'err'); }
  }
  app.runExtract = runExtract;

  app.hooks.afterRender.push((root) => {
    const mic = $('#mic', root);
    if (!mic) return;
    mic.addEventListener('pointerdown', micDown);
    mic.addEventListener('pointerup', micUp);
    mic.addEventListener('pointercancel', micUp);
    mic.addEventListener('contextmenu', (e) => e.preventDefault());
    mic.addEventListener('keydown', (e) => { if ((e.key === 'Enter' || e.key === ' ') && !e.repeat) { e.preventDefault(); micDown({ preventDefault() {}, currentTarget: mic, pointerId: 0 }); } });
  });

  Object.assign(app.actions, {
    'stop-rec'() { holding = false; finishRecording(); },
    sample(el) {
      if (state.busy) return;
      const s = state.samples.find((x) => x.id === el.dataset.id); if (!s) return;
      state.busy = true;
      runExtract(s.transcript, s.language || state.lang).finally(() => { state.busy = false; });
    },
  });
}
