// Voice agent: a floating push-to-talk orb on every screen + a conversation sheet.
// The worker just talks; POST /api/agent/turn understands (rules + LLM), asks short follow-ups,
// reads money back for a yes/no, acts, and answers out loud. Tools of every feature are reachable.
import { DIGIT_WORDS as LANG_DIGIT_WORDS } from '../lang/voiceagent.js'; // lang:
export function register(app) {
  const { state, esc, T, $ } = app;

  const L = (hi, bn, od, ta, te, kn, ml, en) => ({ 'hi-IN': hi, 'bn-IN': bn, 'od-IN': od, 'ta-IN': ta, 'te-IN': te, 'kn-IN': kn, 'ml-IN': ml, 'en-IN': en });
  app.addStrings({
    va_orb: L('हिसाब से बात करें', 'হিসাবের সাথে কথা বলুন', 'ହିସାବ ସହ କଥା ହୁଅନ୍ତୁ', 'ஹிசாபிடம் பேசுங்கள்', 'హిసాబ్‌తో మాట్లాడండి', 'ಹಿಸಾಬ್ ಜೊತೆ ಮಾತನಾಡಿ', 'ഹിസാബിനോട് സംസാരിക്കൂ', 'Talk to Hisaab'),
    va_idle: L('दबाएँ और बोलें', 'চাপুন ও বলুন', 'ଦବାନ୍ତୁ ଓ କୁହନ୍ତୁ', 'தொட்டுப் பேசுங்கள்', 'నొక్కి మాట్లాడండి', 'ಒತ್ತಿ ಮಾತನಾಡಿ', 'തൊട്ട് സംസാരിക്കൂ', 'Tap and talk'),
    va_yes: L('हाँ', 'হ্যাঁ', 'ହଁ', 'ஆம்', 'అవును', 'ಹೌದು', 'അതെ', 'Yes'),
    va_no: L('नहीं', 'না', 'ନା', 'இல்லை', 'కాదు', 'ಇಲ್ಲ', 'അല്ല', 'No'),
    va_cancel: L('रद्द करें', 'বাতিল', 'ବାତିଲ୍', 'ரத்து', 'రద్దు', 'ರದ್ದು', 'റദ്ദാക്കുക', 'Cancel'),
    va_type_ph: L('यहाँ लिखें…', 'এখানে লিখুন…', 'ଏଠାରେ ଲେଖନ୍ତୁ…', 'இங்கே எழுதுங்கள்…', 'ఇక్కడ టైప్ చేయండి…', 'ಇಲ್ಲಿ ಬರೆಯಿರಿ…', 'ഇവിടെ എഴുതുക…', 'Type here…'),
    va_send: L('भेजें', 'পাঠান', 'ପଠାନ୍ତୁ', 'அனுப்பு', 'పంపండి', 'ಕಳುಹಿಸಿ', 'അയയ്ക്കുക', 'Send'),
    va_stop_speaking: L('बोलना रोकें', 'বলা থামান', 'କହିବା ବନ୍ଦ', 'பேச்சை நிறுத்து', 'మాట ఆపండి', 'ಮಾತು ನಿಲ್ಲಿಸಿ', 'സംസാരം നിർത്തുക', 'Stop speaking'),
    va_close: L('बंद करें', 'বন্ধ করুন', 'ବନ୍ଦ କରନ୍ତୁ', 'மூடு', 'మూసివేయి', 'ಮುಚ್ಚಿ', 'അടയ്ക്കുക', 'Close'),
    va_empty: L('कुछ बोलिए, मैं सुन रहा हूँ।', 'কিছু বলুন, আমি শুনছি।', 'କିଛି କୁହନ୍ତୁ, ମୁଁ ଶୁଣୁଛି।', 'ஏதாவது சொல்லுங்கள், கேட்கிறேன்.', 'ఏదైనా చెప్పండి, వింటున్నాను.', 'ಏನಾದರೂ ಹೇಳಿ, ಕೇಳುತ್ತಿದ್ದೇನೆ.', 'എന്തെങ്കിലും പറയൂ, ഞാൻ കേൾക്കുന്നു.', 'Say something, I am listening.'),
    va_busy: L('माइक अभी इस्तेमाल में है', 'মাইক এখন ব্যবহার হচ্ছে', 'ମାଇକ୍ ଏବେ ବ୍ୟବହାରରେ ଅଛି', 'மைக் இப்போது பயன்பாட்டில் உள்ளது', 'మైక్ ఇప్పుడు వాడుకలో ఉంది', 'ಮೈಕ್ ಈಗ ಬಳಕೆಯಲ್ಲಿದೆ', 'മൈക്ക് ഇപ്പോൾ ഉപയോഗത്തിലാണ്', 'The mic is in use right now'),
    va_nokey: L('आवाज़ के लिए स्पीच कुंजी चाहिए — आप लिखकर भी बोल सकते हैं।', 'কথার জন্য স্পিচ কী দরকার — আপনি লিখেও জানাতে পারেন।', 'ସ୍ୱର ପାଇଁ ସ୍ପିଚ୍ କି ଦରକାର — ଆପଣ ଲେଖି ମଧ୍ୟ କହିପାରିବେ।', 'குரலுக்கு ஸ்பீச் கீ தேவை — எழுதியும் சொல்லலாம்.', 'వాయిస్‌కు స్పీచ్ కీ కావాలి — టైప్ చేసి కూడా చెప్పవచ్చు.', 'ಧ್ವನಿಗೆ ಸ್ಪೀಚ್ ಕೀ ಬೇಕು — ಬರೆದೂ ಹೇಳಬಹುದು.', 'ശബ്ദത്തിന് സ്പീച്ച് കീ വേണം — എഴുതിയും പറയാം.', 'Voice needs the speech key. You can type instead.'),
    va_hint: L("बस मुझसे बात कीजिए — जैसे 'सुरेश का कितना बाकी है?'", "শুধু আমার সাথে কথা বলুন — যেমন 'সুরেশের কাছে আমার কত পাওনা?'", "ମୋ ସହ କଥା ହୁଅନ୍ତୁ — ଯେପରି 'ସୁରେଶଙ୍କ ପାଖରେ ମୋର କେତେ ବାକି?'", "என்னிடம் பேசுங்கள் — எ.கா. 'சுரேஷ் எனக்கு எவ்வளவு தர வேண்டும்?'", "నాతో మాట్లాడండి — ఉదా. 'సురేష్ నాకు ఎంత ఇవ్వాలి?'", "ನನ್ನೊಂದಿಗೆ ಮಾತನಾಡಿ — ಉದಾ. 'ಸುರೇಶ್ ನನಗೆ ಎಷ್ಟು ಕೊಡಬೇಕು?'", "എന്നോട് സംസാരിക്കൂ — ഉദാ. 'സുരേഷ് എനിക്ക് എത്ര തരാനുണ്ട്?'", "Just talk to me — e.g. 'How much does Suresh owe me?'"),
    va_help_title: L('मैं क्या बोल सकता हूँ?', 'আমি কী বলতে পারি?', 'ମୁଁ କଣ କହିପାରିବି?', 'நான் என்ன சொல்லலாம்?', 'నేను ఏం చెప్పవచ్చు?', 'ನಾನು ಏನು ಹೇಳಬಹುದು?', 'എനിക്ക് എന്ത് പറയാം?', 'What can I say?'),
    va_help_sub: L('किसी भी लाइन को दबाकर आज़माएँ', 'যেকোনো লাইনে চেপে চেষ্টা করুন', 'ଯେକୌଣସି ଧାଡ଼ି ଦବାଇ ଦେଖନ୍ତୁ', 'எந்த வரியையும் தொட்டு முயற்சிக்கவும்', 'ఏ లైన్‌ను అయినా నొక్కి ప్రయత్నించండి', 'ಯಾವುದೇ ಸಾಲನ್ನು ಒತ್ತಿ ಪ್ರಯತ್ನಿಸಿ', 'ഏത് വരിയിലും തൊട്ട് ശ്രമിക്കൂ', 'Tap any line to try it'),
    va_help_save: L('सेव करने से पहले मैं हमेशा पूछता हूँ।', 'সেভ করার আগে আমি সবসময় জিজ্ঞাসা করি।', 'ସେଭ୍ କରିବା ପୂର୍ବରୁ ମୁଁ ସର୍ବଦା ପଚାରେ।', 'சேமிக்கும் முன் எப்போதும் கேட்பேன்.', 'సేవ్ చేసే ముందు నేను ఎప్పుడూ అడుగుతాను.', 'ಉಳಿಸುವ ಮೊದಲು ನಾನು ಯಾವಾಗಲೂ ಕೇಳುತ್ತೇನೆ.', 'സേവ് ചെയ്യും മുൻപ് ഞാൻ എപ്പോഴും ചോദിക്കും.', 'I always ask before saving anything.'),
    va_kp_prompt: L('रकम टाइप करके पक्का करें', 'টাকার অঙ্ক টাইপ করে নিশ্চিত করুন', 'ଟଙ୍କାର ପରିମାଣ ଟାଇପ୍ କରି ନିଶ୍ଚିତ କରନ୍ତୁ', 'தொகையை டைப் செய்து உறுதிப்படுத்துங்கள்', 'మొత్తాన్ని టైప్ చేసి నిర్ధారించండి', 'ಮೊತ್ತವನ್ನು ಟೈಪ್ ಮಾಡಿ ಖಚಿತಪಡಿಸಿ', 'തുക ടൈപ്പ് ചെയ്ത് ഉറപ്പാക്കൂ', 'Type the amount to confirm'),
    va_kp_ok: L('रकम पक्की करें', 'অঙ্ক নিশ্চিত করুন', 'ପରିମାଣ ନିଶ୍ଚିତ କରନ୍ତୁ', 'தொகையை உறுதிப்படுத்து', 'మొత్తాన్ని నిర్ధారించు', 'ಮೊತ್ತ ಖಚಿತಪಡಿಸಿ', 'തുക ഉറപ്പാക്കുക', 'Confirm amount'),
    va_kp_back: L('आख़िरी अंक मिटाएँ', 'শেষ অঙ্ক মুছুন', 'ଶେଷ ଅଙ୍କ ମାଧନ୍ତୁ', 'கடைசி இலக்கத்தை அழி', 'చివరి అంకె తొలగించు', 'ಕೊನೆಯ ಅಂಕೆ ಅಳಿಸಿ', 'അവസാന അക്കം മായ്ക്കുക', 'Delete last digit'),
    va_kp_mismatch: L('रकम मेल नहीं खाई। फिर टाइप करें।', 'অঙ্ক মেলেনি। আবার টাইপ করুন।', 'ପରିମାଣ ମେଳ ଖାଇଲା ନାହିଁ। ପୁଣି ଟାଇପ୍ କରନ୍ତୁ।', 'தொகை பொருந்தவில்லை. மீண்டும் டைப் செய்யுங்கள்.', 'మొత్తం సరిపోలేదు. మళ్ళీ టైప్ చేయండి.', 'ಮೊತ್ತ ಹೊಂದಿಕೆಯಾಗಲಿಲ್ಲ. ಮತ್ತೆ ಟೈಪ್ ಮಾಡಿ.', 'തുക യോജിച്ചില്ല. വീണ്ടും ടൈപ്പ് ചെയ്യൂ.', 'Amount does not match. Type it again.'),
    va_kp_open: L('⌨ रकम टाइप करें', '⌨ টাকা টাইপ করুন', '⌨ ଟଙ୍କା ଟାଇପ୍ କରନ୍ତୁ', '⌨ தொகையை டைப் செய்', '⌨ మొత్తం టైప్ చేయండి', '⌨ ಮೊತ್ತ ಟೈಪ್ ಮಾಡಿ', '⌨ തുക ടൈപ്പ് ചെയ്യുക', '⌨ Type amount'),
    va_kp_close: L('कीपैड बंद करें', 'কিপ্যাড বন্ধ করুন', 'କୀପ୍ୟାଡ୍ ବନ୍ଦ କରନ୍ତୁ', 'விசைப்பலகையை மூடு', 'కీప్యాడ్ మూసివేయి', 'ಕೀಪ್ಯಾಡ್ ಮುಚ್ಚಿ', 'കീപാഡ് അടയ്ക്കുക', 'Close keypad'),
    va_kp_big: L('बड़ी रकम है — रकम टाइप करके पक्का करें', 'বড় অঙ্ক — টাইপ করে নিশ্চিত করুন', 'ବଡ଼ ଟଙ୍କା — ଟାଇପ୍ କରି ନିଶ୍ଚିତ କରନ୍ତୁ', 'பெரிய தொகை — டைப் செய்து உறுதிப்படுத்துங்கள்', 'పెద్ద మొత్తం — టైప్ చేసి నిర్ధారించండి', 'ದೊಡ್ಡ ಮೊತ್ತ — ಟೈಪ್ ಮಾಡಿ ಖಚಿತಪಡಿಸಿ', 'വലിയ തുക — ടൈപ്പ് ചെയ്ത് ഉറപ്പാക്കൂ', 'Large amount — type it to confirm'),
    va_help_empty: L('उदाहरण लोड नहीं हो सके।', 'উদাহরণ লোড হয়নি।', 'ଉଦାହରଣ ଲୋଡ୍ ହୋଇପାରିଲା ନାହିଁ।', 'எடுத்துக்காட்டுகளை ஏற்ற முடியவில்லை.', 'ఉదాహరణలు లోడ్ కాలేదు.', 'ಉದಾಹರಣೆಗಳು ಲೋಡ್ ಆಗಲಿಲ್ಲ.', 'ഉദാഹരണങ്ങൾ ലോഡ് ചെയ്യാനായില്ല.', 'Could not load examples.'),
  });

  const va = state.va = { open: false, status: 'idle', msgs: [], session: null, help: null, hintShown: false, last: null };
  let audio = null, epoch = 0, holding = false, startAt = 0, voiced = false, lastVoice = 0, handsFree = false, closeTimer = 0;

  /* ---------- DOM ---------- */
  const shell = $('#shell');
  const MIC = '<svg viewBox="0 0 24 24" width="30" height="30" aria-hidden="true"><path fill="currentColor" d="M12 15a4 4 0 0 0 4-4V6a4 4 0 0 0-8 0v5a4 4 0 0 0 4 4zm6-4a1 1 0 1 1 2 0 8 8 0 0 1-7 7.94V21h3a1 1 0 1 1 0 2H8a1 1 0 1 1 0-2h3v-2.06A8 8 0 0 1 4 11a1 1 0 1 1 2 0 6 6 0 0 0 12 0z"/></svg>';
  const orb = document.createElement('button');
  orb.id = 'va-orb'; orb.className = 'va-orb'; orb.type = 'button'; orb.hidden = true;
  orb.innerHTML = `<span class="va-ring"></span><span class="va-ring r2"></span><span class="va-core">${MIC}<span class="va-wave" aria-hidden="true"><i></i><i></i><i></i><i></i></span><span class="va-spin" aria-hidden="true"></span></span>`;
  const hint = document.createElement('div');
  hint.id = 'va-hint'; hint.className = 'va-hint'; hint.hidden = true; hint.setAttribute('role', 'status');
  const sheet = document.createElement('section');
  sheet.id = 'va-sheet'; sheet.className = 'va-sheet'; sheet.hidden = true;
  sheet.setAttribute('role', 'dialog'); sheet.setAttribute('aria-live', 'polite');
  shell.append(orb, hint, sheet);

  function sheetHtml() {
    return `<div class="va-grab" aria-hidden="true"></div>
    <header class="va-head"><span class="va-dot" aria-hidden="true"></span><strong id="va-status"></strong>
      <button class="va-x" data-action="va-close" aria-label="${esc(T('va_close'))}">✕</button></header>
    <div class="va-log" id="va-log" role="log"></div>
    <div class="va-meter" id="va-meter" aria-hidden="true">${[.5, .8, .6, 1, .7, .9, .55, 1, .75, .6, .95, .65, .85, .5].map((k) => `<i style="--k:${k}"></i>`).join('')}</div>
    <div class="va-chips" id="va-chips"></div>
    <div class="va-stop-row"><button class="va-stop" id="va-stop" data-action="va-stop" hidden>⏹ ${esc(T('va_stop_speaking'))}</button></div>
    <form class="va-form" id="va-form" autocomplete="off"><input id="va-input" type="text" enterkeyhint="send" placeholder="${esc(T('va_type_ph'))}" aria-label="${esc(T('va_type_ph'))}"><button class="va-send" type="submit" aria-label="${esc(T('va_send'))}">➤</button></form>`;
  }

  /* ---------- paint ---------- */
  function statusText() {
    return { idle: T('va_idle'), listening: T('listening'), thinking: T('understanding'), speaking: T('playing') }[va.status];
  }
  function bubble(m) { return `<div class="va-b ${m.who}${m.cls ? ' ' + m.cls : ''}">${esc(m.text)}</div>`; }
  function paint() {
    orb.dataset.status = va.status;
    orb.setAttribute('aria-label', va.status === 'speaking' ? T('va_stop_speaking') : T('va_orb'));
    orb.setAttribute('aria-pressed', va.status === 'listening' ? 'true' : 'false');
    sheet.dataset.status = va.status;
    sheet.hidden = !va.open;
    orb.classList.toggle('docked', va.open);
    if (!va.open) return;
    const st = $('#va-status', sheet); if (st) st.textContent = statusText();
    const log = $('#va-log', sheet);
    if (log) {
      log.innerHTML = va.msgs.length ? va.msgs.map(bubble).join('') : `<div class="va-b me ghost">${esc(T('va_empty'))}</div>`;
      log.scrollTop = log.scrollHeight;
      requestAnimationFrame(() => { log.scrollTop = log.scrollHeight; setTimeout(() => { log.scrollTop = log.scrollHeight; }, 260); });   // ui-audit: after the meter / buttons change the height
    }
    const chips = $('#va-chips', sheet);
    if (chips) {
      const s = va.last && va.last.state;
      const kpReq = s === 'confirm' && va.last.pending && va.last.pending.keypad && va.last.pending.keypad.required;   // voice-accuracy
      const list = kpReq ? [['no', 'va_no', 'bad'], ['cancel', 'va_cancel', '']]
        : s === 'confirm' ? [['yes', 'va_yes', 'ok'], ['no', 'va_no', 'bad'], ['cancel', 'va_cancel', '']]
          : s === 'need_info' ? [['cancel', 'va_cancel', '']] : [];
      chips.innerHTML = (kpReq && !kp.el ? `<button class="va-chip" data-action="va-kp-open">${esc(T('va_kp_open'))}</button>` : '')
        + list.map(([i, k, c]) => `<button class="va-chip ${c}" data-action="va-intent" data-intent="${i}">${esc(T(k))}</button>`).join('');
    }
    const stop = $('#va-stop', sheet); if (stop) stop.hidden = va.status !== 'speaking';
  }
  function setStatus(s) { va.status = s; paint(); }
  function say(who, text, cls) { va.msgs.push({ who, text, cls }); if (va.msgs.length > 40) va.msgs.shift(); }

  function showOrb() {
    const on = !!state.worker && !['boot', 'setup'].includes(state.screen);
    orb.hidden = !on; if (!on) { hint.hidden = true; if (va.open) closeSheet(); }
    return on;
  }
  function maybeHint() {
    if (va.hintShown || !showOrb() || state.screen !== 'home' || app.store.get('hisaab_va_hint')) return;
    va.hintShown = true; app.store.set('hisaab_va_hint', '1');
    hint.textContent = T('va_hint'); hint.hidden = false;
    const hide = () => { hint.hidden = true; document.removeEventListener('pointerdown', hide, true); };
    // polish: shorter, and any tap anywhere closes it so it never covers the buttons
    hint.onclick = hide; setTimeout(hide, 6000); setTimeout(() => document.addEventListener('pointerdown', hide, true), 0);
    app.hooks.beforeNav.push(hide);   // ui-audit: never follow the worker to another screen or language
  }

  function openSheet() {
    clearTimeout(closeTimer);
    hint.hidden = true;
    if (!va.open) { va.open = true; sheet.innerHTML = sheetHtml(); bindForm(); }
    paint();
  }
  function closeSheet() {
    epoch++; clearTimeout(closeTimer); handsFree = false;
    stopAudio(); if (app.recorder.state() === 'recording' && va.status === 'listening') app.recorder.cancel();
    va.open = false; va.status = 'idle'; paint();
  }
  function bindForm() {
    const f = $('#va-form', sheet);
    f.addEventListener('submit', (e) => {
      e.preventDefault();
      const inp = $('#va-input', sheet); const v = inp.value.trim(); if (!v) return;
      inp.value = ''; sendText(v);
    });
  }

  /* ---------- audio out ---------- */
  function stopAudio() {
    if (audio) { try { audio.pause(); } catch (e) { /* ignore */ } audio.dispatchEvent(new Event('ended')); audio = null; }
    app.stopSpeech();
  }
  function playReply(res) {
    return new Promise((resolve) => {
      const my = epoch;
      const done = () => { if (audio === a) audio = null; resolve(); };
      let a = null;
      if (res.local && res.reply_text) { app.speak(res.reply_text, state.lang, null, { quiet: true }).then(resolve, resolve); return; }   // voicenav:
      if (res.deferTts && res.reply_text && !res.reply_audio_base64) {   // voice-speed: the text is already on screen; fetch its voice now
        app.api.post('/agent/tts', { worker_id: state.worker.id, text: res.reply_text, language: res.reply_lang || state.lang }, 30000)
          .then((t) => { if (my !== epoch) return resolve(); playReply({ ...res, deferTts: false, reply_audio_base64: t && t.audio_base64 }).then(resolve); })
          .catch(() => { if (my !== epoch) return resolve(); app.browserSpeak(res.reply_text, res.reply_lang || state.lang, true).then(() => resolve()); });
        return;
      }
      if (res.reply_audio_base64) {
        a = new Audio(`data:audio/wav;base64,${res.reply_audio_base64}`);
        audio = a; a.onended = done; a.onerror = done;
        a.play().catch(() => { audio = null; app.browserSpeak(res.reply_text, res.reply_lang || state.lang, true).then(resolve); });
      } else if (res.reply_text) {
        app.browserSpeak(res.reply_text, res.reply_lang || state.lang, true).then(() => resolve());
      } else resolve();
      void my;
    });
  }

  /* ---------- turn ---------- */
  function base() { return { worker_id: state.worker.id, language: state.lang, session_id: va.session || '', auto_detect: !!(app.langdetect && app.langdetect.enabled()) }; }  // langdetect: auto_detect
  async function run(call) {
    const my = ++epoch;
    clearTimeout(closeTimer);
    setStatus('thinking');
    let res;
    try { res = await call(); if (res && !res.local && res.speak_deferred) res.deferTts = true; } catch (e) {
      if (my !== epoch) return;
      setStatus('idle'); app.toast(app.errMsg(e), 'err'); return;
    }
    if (my !== epoch) return;                      // the worker interrupted (barge-in / close)
    await handle(res, my);
  }
  async function handle(res, my) {
    va.session = res.session_id || va.session; if (!res.local) va.last = res;   // voicenav: a local button press never replaces the server's open question
    if (res.language_used && app.langdetect) app.langdetect.note(res.language_used);   // langdetect: chip only when it differs from the UI
    if (res.transcript && res.transcript !== va.typed) say('me', res.transcript);
    va.typed = null;
    if (res.reply_text) say('bot', res.reply_text, res.state === 'confirm' ? 'confirm' : res.state === 'error' ? 'err' : '');
    if (res.error === 'key_not_set') app.toast(T('va_nokey'), '', 6000);
    applyUi(res.ui || {});
    const needKp = res.state === 'confirm' && res.pending && res.pending.keypad && res.pending.keypad.required;
    if (needKp) { stopAudio(); app.recorder.state() === 'recording' && app.recorder.cancel(); openVoiceKeypad(res.pending.keypad); } else kpClose();
    setStatus('speaking');
    await playReply(res);
    if (my !== epoch) return;
    setStatus('idle');
    if (res.local && res.local_close) { closeTimer = setTimeout(closeSheet, 900); return; }   // voicenav: let the worker see the screen
    const ui = res.ui || {};
    if (res.state === 'done' && ui.go && ui.go !== 'home') closeTimer = setTimeout(closeSheet, 1200);
    else if (res.state === 'done' && ui.refresh) closeTimer = setTimeout(closeSheet, 2200);
    else if ((res.state === 'need_info' || res.state === 'confirm') && va.open && handsFree && !needKp) startListen(true);
  }
  function applyUi(ui) {
    if (ui.refresh) app.loadData(true);
    let handled = false;
    // feature-specific hints: settlement for an engagement, camera/witness/playback, lock/discreet
    try { if (app.ledger && app.ledger.applyUi) handled = app.ledger.applyUi(ui) || handled; } catch (e) { console.error('ledger ui', e); }
    try { if (ui.evidence_action && app.evidence && app.evidence.handleUi) { app.evidence.handleUi(ui); handled = true; } } catch (e) { console.error('evidence ui', e); }
    try { if (ui.identity && app.identity && app.identity.applyUi) app.identity.applyUi(ui); } catch (e) { console.error('identity ui', e); }
    if (ui.go === 'proof' && ui.engagement_id && app.proof && app.proof.focus) { try { app.proof.focus(ui.engagement_id); } catch (e) { console.error('proof focus', e); } }  // fix5:
    if (ui.go === 'slip' && app.slip) { try { app.slip.setPeriod(ui.slip_period || 'week'); } catch (e) { console.error('slip ui', e); } }  // slip:
    if (!handled && ui.go && app.screens[ui.go] && state.screen !== ui.go) app.go(ui.go);
  }
  // voicenav: the voice-navigation layer (press any button, back, scroll, dictate) gets every utterance first.
  // A handled one never reaches the server; the reply is shown / spoken like any other (res.local).
  function localTurn(text) {
    if (!app.voicenav) return null;
    const awaiting = !!(va.last && (va.last.state === 'need_info' || va.last.state === 'confirm'));
    const lr = app.voicenav.tryText(text, { awaiting });
    if (!lr) return null;
    return { local: true, session_id: va.session, transcript: '', reply_text: lr.reply, state: lr.keepOpen ? 'need_info' : 'done', ui: {},
      pending: null, reply_audio_base64: null, reply_lang: state.lang, local_close: !!lr.close, source: 'voicenav' };
  }
  const deferred = (p) => p.then((r) => (r && typeof r === 'object' ? { ...r, speak_deferred: true } : r));   // voice-speed: the reply text was sent without its voice
  function sendText(text) {
    openSheet(); stopAudio(); say('me', text); va.typed = text; paint();
    run(async () => localTurn(text) || deferred(app.api.post('/agent/turn', { ...base(), text, speak: false }, 60000)));   // voicenav: / voice-speed
  }
  function sendIntent(intent) {
    stopAudio(); va.typed = null;
    say('me', T({ yes: 'va_yes', no: 'va_no', cancel: 'va_cancel' }[intent])); paint();
    run(() => deferred(app.api.post('/agent/turn', { ...base(), intent, speak: false }, 60000)));
  }
  function sendKeypad(n) {                      // voice-accuracy: the amount typed on the keypad
    stopAudio(); va.typed = null;
    say('me', '⌨ ' + n); paint();
    run(() => deferred(app.api.post('/agent/turn', { ...base(), keypad_amount: n, speak: false }, 60000)));
  }
  function sendAudio(r) {
    const fd = new FormData();
    fd.append('audio', r.blob, 'recording.' + r.ext);
    const b = base(); for (const k in b) fd.append(k, b[k]);
    if (app.voicenav) {                                  // voicenav: transcribe first, let the button matcher try, else the normal turn
      fd.append('stt_only', '1');
      run(async () => {
        const s = await app.api.postForm('/agent/turn', fd, 90000);
        if (!s || !s.stt_only) return s;                 // an error / "did not hear" reply: shown as it is
        const t = (s.transcript || '').trim();
        if (t) { say('me', t); va.typed = t; paint(); }   // voice-speed: show the worker's own words as soon as they are heard
        const lr = localTurn(t);
        if (lr) return { ...lr, transcript: t };
        return deferred(app.api.post('/agent/turn', { ...base(), text: t, speak: false, stt: { language_code: s.detected_language, probability: s.language_probability } }, 60000));
      });
      return;
    }
    run(() => app.api.postForm('/agent/turn', fd, 90000));
  }

  /* ---------- listening (hold-to-talk or tap-to-toggle, with silence auto-stop) ---------- */
  function onLevel(lv) {
    shell.style.setProperty('--va-lv', lv.toFixed(2));
    if (va.status !== 'listening') return;
    const now = Date.now();
    if (lv > 0.14) { voiced = true; lastVoice = now; }
    if (holding) return;                                         // holding the orb: release decides
    if (voiced && lv < 0.09 && now - lastVoice > 1000 && now - startAt > 900) finish();   // voice-speed: 1.3 s -> 1.0 s of silence
    else if (!voiced && now - startAt > (handsFree ? 9000 : 15000)) cancelListen();
  }
  async function startListen(auto) {
    if (va.status === 'listening' || va.status === 'thinking') return;
    openSheet();
    if (app.voiceResting && app.voiceResting() && !(await app.voiceReady())) { restingNow(); return; }   // mic-resting: never fake "Listening"
    if (!app.recorder.supported()) { app.toast(T('mic_denied'), 'err', 6000); return; }
    const my = ++epoch;
    voiced = false; lastVoice = 0; startAt = Date.now();
    let ok;
    try { ok = await app.recorder.start({ onLevel, onAuto: () => finish() }); }
    catch (e) { setStatus('idle'); if (!auto) app.toast(T('mic_denied'), 'err', 6000); return; }
    if (my !== epoch) { app.recorder.cancel(); return; }
    if (ok === false) { setStatus('idle'); if (!auto) app.toast(T('va_busy')); return; }
    handsFree = true; startAt = Date.now();
    setStatus('listening');
  }
  function restingNow() {
    setStatus('idle'); handsFree = false;
    const t = T('voice_resting_type'); const last = va.msgs[va.msgs.length - 1];
    if (!last || last.text !== t) say('bot', t, 'err');
    paint();
    const i = sheet.querySelector('#va-input'); if (i) { try { i.focus({ preventScroll: true }); } catch (e) { i.focus(); } }
  }
  function cancelListen() {
    if (va.status !== 'listening') return;
    app.recorder.cancel(); setStatus('idle');
  }
  async function finish() {
    if (va.status !== 'listening') return;
    const my = epoch;
    setStatus('thinking');
    const r = await app.recorder.stop();
    if (my !== epoch) return;
    if (!r || r.ms < 600 || r.blob.size < 500) { setStatus('idle'); app.toast(T('too_short')); return; }
    if (!voiced && r.ms > 4000) { setStatus('idle'); return; }    // only silence: do not bother the server
    sendAudio(r);
  }

  /* ---------- orb gestures ---------- */
  orb.addEventListener('pointerdown', (e) => {
    e.preventDefault();
    try { orb.setPointerCapture(e.pointerId); } catch (x) { /* ignore */ }
    if (va.status === 'speaking') { epoch++; stopAudio(); setStatus('idle'); holding = true; startListen(); return; }   // barge-in
    if (va.status === 'listening') { holding = false; finish(); return; }                                              // tap again = send
    if (va.status === 'thinking') return;
    holding = true; handsFree = true; startListen();
  });
  const orbUp = () => {
    if (!holding) return; holding = false;
    if (va.status === 'listening' && Date.now() - startAt > 600) finish();                                            // long press = hold-to-talk
  };
  orb.addEventListener('pointerup', orbUp);
  orb.addEventListener('pointercancel', orbUp);
  orb.addEventListener('contextmenu', (e) => e.preventDefault());
  orb.addEventListener('keydown', (e) => {
    if ((e.key === 'Enter' || e.key === ' ') && !e.repeat) {
      e.preventDefault();
      if (va.status === 'listening') finish(); else if (va.status === 'speaking') { epoch++; stopAudio(); setStatus('idle'); startListen(); } else startListen();
    }
  });

  Object.assign(app.actions, {
    'va-type': () => { openSheet(); restingNow(); },   // mic-resting: open the sheet ready for typing
    'va-close': () => closeSheet(),
    'va-stop': () => { epoch++; stopAudio(); setStatus('idle'); },
    'va-intent': (el) => sendIntent(el.dataset.intent),
    'va-try': (el) => { const t = el.dataset.text; if (t) { openSheet(); sendText(t); } },
    'va-open': () => { openSheet(); startListen(); },
    'va-kp-open': () => { const p = va.last && va.last.pending; if (p && p.keypad) openVoiceKeypad(p.keypad); },
  });

  /* ---------- "What can I say?" screen (built from every registered tool's examples) ---------- */
  app.screens.voice_help = () => {
    const h = va.help;
    let body;
    if (!h) body = `<div class="center-load"><div class="spinner"></div></div>`;
    else if (!h.groups.length) body = `<p class="muted">${esc(T('va_help_empty'))}</p>`;
    else body = h.groups.map((g) => `<section class="va-help-group"><h2>${esc(g.title)}</h2>${g.tools.map((t) => t.examples.map((ex) => `<button class="va-ex" data-action="va-try" data-text="${esc(ex)}"><span class="q" aria-hidden="true">🎙</span><span>${esc(ex)}</span></button>`).join('')).join('')}</section>`).join('');
    return `<h1>🎙 ${esc(T('va_help_title'))}</h1><p class="muted small">${esc(T('va_help_sub'))}</p>${body}<p class="va-help-note">🔒 ${esc(T('va_help_save'))}</p>`;
  };
  app.loaders.voice_help = async () => {
    va.help = null;
    try { va.help = await app.api.get('/agent/examples?language=' + encodeURIComponent(state.lang)); } catch (e) { va.help = { groups: [] }; }
    if (state.screen === 'voice_help') app.render();
  };
  app.slots.moreItems.push({ id: 'voice_help', icon: '🎙️', labelKey: 'va_help_title', screen: 'voice_help' });

  /* ---------- amount keypad (voice-accuracy): big keys, spoken digits, no soft keyboard ---------- */
  const DIGIT_WORDS = {
    'hi-IN': 'शून्य एक दो तीन चार पाँच छह सात आठ नौ', 'bn-IN': 'শূন্য এক দুই তিন চার পাঁচ ছয় সাত আট নয়',
    'od-IN': 'ଶୂନ୍ୟ ଏକ ଦୁଇ ତିନି ଚାରି ପାଞ୍ଚ ଛଅ ସାତ ଆଠ ନଅ', 'ta-IN': 'பூஜ்யம் ஒன்று இரண்டு மூன்று நான்கு ஐந்து ஆறு ஏழு எட்டு ஒன்பது',
    'te-IN': 'సున్న ఒకటి రెండు మూడు నాలుగు ఐదు ఆరు ఏడు ఎనిమిది తొమ్మిది', 'kn-IN': 'ಸೊನ್ನೆ ಒಂದು ಎರಡು ಮೂರು ನಾಲ್ಕು ಐದು ಆರು ಏಳು ಎಂಟು ಒಂಬತ್ತು',
    'ml-IN': 'പൂജ്യം ഒന്ന് രണ്ട് മൂന്ന് നാല് അഞ്ച് ആറ് ഏഴ് എട്ട് ഒമ്പത്', 'en-IN': 'zero one two three four five six seven eight nine',
  };
  Object.assign(DIGIT_WORDS, LANG_DIGIT_WORDS); // lang: mr, gu, pa, as
  const digitCache = new Map();
  async function speakDigit(d) {
    const lang = state.lang, word = (DIGIT_WORDS[lang] || DIGIT_WORDS['en-IN']).split(' ')[d], key = lang + d;
    stopAudio();
    try {
      if (!digitCache.has(key)) { const r = await app.api.tts(word, lang); digitCache.set(key, r && r.audio_base64 ? `data:${r.mime || 'audio/wav'};base64,${r.audio_base64}` : ''); }
      const src = digitCache.get(key);
      if (src) { const a = new Audio(src); await a.play(); return; }
    } catch (e) { /* fall through to browser speech */ }
    app.browserSpeak(word, lang, true);
  }
  const kp = { el: null, val: '', cfg: null };
  function kpPaint() {
    if (!kp.el) return;
    const d = $('.va-kp-val', kp.el); if (d) d.textContent = kp.val ? Number(kp.val).toLocaleString('en-IN') : '';
    kp.el.classList.toggle('empty', !kp.val);
    const ok = $('.va-kp-ok', kp.el); if (ok) ok.disabled = !kp.val;
  }
  function kpClose() {
    if (!kp.el) return;
    kp.el.remove(); kp.el = null; kp.val = '';
    shell.classList.remove('va-kp-open'); shell.style.removeProperty('--va-kp-h');   // polish: keypad
    if (va.open) paint();
  }
  function kpOpen(cfg) {                         // cfg: { prompt, submit(n) -> bool|undefined, cancel() }
    kpClose();
    kp.cfg = cfg; kp.val = '';
    const el = document.createElement('div');
    el.className = 'va-kp'; el.setAttribute('role', 'dialog'); el.setAttribute('aria-modal', 'true'); el.setAttribute('aria-label', cfg.prompt);
    const keys = [1, 2, 3, 4, 5, 6, 7, 8, 9].map((n) => `<button type="button" class="va-key" data-kp="${n}">${n}</button>`).join('')
      + `<button type="button" class="va-key fn" data-kp="back" aria-label="${esc(T('va_kp_back'))}">⌫</button><button type="button" class="va-key" data-kp="0">0</button>`
      + `<button type="button" class="va-key okk va-kp-ok" data-kp="ok" aria-label="${esc(T('va_kp_ok'))}" disabled>✓</button>`;
    el.innerHTML = `<div class="va-kp-top"><span class="va-kp-prompt">${esc(cfg.prompt)}</span><button type="button" class="va-kp-x" data-kp="close" aria-label="${esc(T('va_kp_close'))}">✕</button></div>
      <div class="va-kp-disp" aria-live="assertive"><span class="va-kp-rs">₹</span><span class="va-kp-val"></span></div><div class="va-kp-grid">${keys}</div>`;
    shell.append(el); kp.el = el;
    // polish: keypad - lift the sheet above the keypad so the last Hisaab bubble (the read-back) stays visible
    shell.style.setProperty('--va-kp-h', el.offsetHeight + 'px'); shell.classList.add('va-kp-open');
    el.addEventListener('click', (ev) => {
      const b = ev.target.closest('[data-kp]'); if (!b || b.disabled) return;
      ev.preventDefault();
      const k = b.dataset.kp;
      if (k === 'close') { const c = kp.cfg; kpClose(); if (c && c.cancel) c.cancel(); return; }
      if (k === 'back') { kp.val = kp.val.slice(0, -1); kpPaint(); return; }
      if (k === 'ok') { kpSubmit(); return; }
      if (kp.val.length >= 7 || (kp.val === '' && k === '0')) return;
      kp.val += k; kpPaint(); speakDigit(Number(k));
    });
    kpPaint();
    if (va.open) paint();
    const lg = $('#va-log'); if (lg) lg.scrollTop = lg.scrollHeight;   // polish: keypad
  }
  async function kpSubmit() {
    const n = Number(kp.val); if (!n) return;
    const c = kp.cfg;
    const r = await c.submit(n);
    if (r === false) {                           // wrong amount: clear and let the worker try again
      kp.val = ''; kpPaint(); app.toast(T('va_kp_mismatch'), 'err', 3500);
      try { navigator.vibrate && navigator.vibrate(120); } catch (e) { /* ignore */ }
      app.speak(T('va_kp_mismatch'), state.lang, null, { quiet: true });
    } else kpClose();
  }
  function openVoiceKeypad(info) {
    kpOpen({ prompt: T('va_kp_prompt'), submit: (n) => { sendKeypad(n); }, cancel: () => paint() });
  }
  // The Home mic's confirm screen asks this before saving: resolves true when the amount may be saved.
  const MONEY_FIELDS = ['amount_paid', 'amount_pending', 'advance', 'amount', 'kharchi'];
  app.keypad = {
    open: kpOpen, close: kpClose,
    threshold: () => Number((state.cfg && state.cfg.keypad_threshold) || 2000),
    confirmEntry(d) {
      const amt = Math.max(0, ...MONEY_FIELDS.map((f) => Number(d && d[f]) || 0));
      if (amt < app.keypad.threshold()) return Promise.resolve(true);
      return new Promise((resolve) => {
        kpOpen({ prompt: T('va_kp_big'), submit: (n) => { if (n === amt) { resolve(true); return true; } return false; }, cancel: () => resolve(false) });
      });
    },
  };

  /* ---------- lifecycle ---------- */
  app.hooks.afterRender.push(() => {
    if (showOrb()) { maybeHint(); if (va.open) paint(); }
  });
  app.hooks.beforeNav.push(() => { app.stopSpeech(); });
  // changing the UI language mid-conversation: repaint the static parts
  document.addEventListener('change', (ev) => { if (ev.target && ev.target.id === 'lang-select' && va.open) { sheet.innerHTML = sheetHtml(); bindForm(); paint(); } });
}
