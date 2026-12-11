// Feature module: automatic spoken-language detection (langdetect:).
// The server decides the working language of each voice turn (backend/app/langdetect.py). This module
// owns the per-device setting "Detect my language automatically" (default ON, More -> that screen) and
// the small chip "Heard Tamil - switch app to Tamil?" shown when the language used differs from the UI.
// The UI language is never changed automatically: the worker taps the chip.
export function register(app) {
  const { state, esc, T } = app;
  const L = (en, hi, bn, od, ta, te, kn, ml) => ({ 'en-IN': en, 'hi-IN': hi, 'bn-IN': bn, 'od-IN': od, 'ta-IN': ta, 'te-IN': te, 'kn-IN': kn, 'ml-IN': ml });
  const NAMES = { 'hi-IN': 'हिन्दी', 'bn-IN': 'বাংলা', 'od-IN': 'ଓଡ଼ିଆ', 'ta-IN': 'தமிழ்', 'te-IN': 'తెలుగు', 'kn-IN': 'ಕನ್ನಡ', 'ml-IN': 'മലയാളം', 'en-IN': 'English' };
  const EN_NAMES = { 'hi-IN': 'Hindi', 'bn-IN': 'Bengali', 'od-IN': 'Odia', 'ta-IN': 'Tamil', 'te-IN': 'Telugu', 'kn-IN': 'Kannada', 'ml-IN': 'Malayalam', 'en-IN': 'English' };
  Object.assign(NAMES, { 'mr-IN': 'मराठी', 'gu-IN': 'ગુજરાતી', 'pa-IN': 'ਪੰਜਾਬੀ', 'as-IN': 'অসমীয়া' });   // lang:
  Object.assign(EN_NAMES, { 'mr-IN': 'Marathi', 'gu-IN': 'Gujarati', 'pa-IN': 'Punjabi', 'as-IN': 'Assamese' });   // lang:
  app.addStrings({
    ld_title: L('Language detection', 'भाषा पहचान', 'ভাষা শনাক্তকরণ', 'ଭାଷା ଚିହ୍ନଟ', 'மொழி கண்டறிதல்', 'భాష గుర్తింపు', 'ಭಾಷೆ ಪತ್ತೆ', 'ഭാഷ തിരിച്ചറിയൽ'),
    ld_setting: L('Detect my language automatically', 'मेरी भाषा अपने आप पहचानें', 'আমার ভাষা নিজে থেকে শনাক্ত করুন', 'ମୋ ଭାଷା ନିଜେ ଚିହ୍ନଟ କରନ୍ତୁ', 'என் மொழியை தானாகக் கண்டறி', 'నా భాషను ఆటోమేటిక్‌గా గుర్తించు', 'ನನ್ನ ಭಾಷೆಯನ್ನು ತಾನಾಗಿ ಪತ್ತೆಹಚ್ಚಿ', 'എന്റെ ഭാഷ സ്വയം തിരിച്ചറിയുക'),
    ld_hint: L('When you speak a different language than the app, Hisaab understands and answers in the language you spoke. The app language does not change by itself.', 'आप ऐप से अलग भाषा बोलें तो हिसाब उसी भाषा में समझता और जवाब देता है। ऐप की भाषा अपने आप नहीं बदलती।', 'আপনি অ্যাপের থেকে আলাদা ভাষায় বললে হিসাব সেই ভাষাতেই বোঝে ও উত্তর দেয়। অ্যাপের ভাষা নিজে বদলায় না।', 'ଆପଣ ଆପ୍ ଠାରୁ ଭିନ୍ନ ଭାଷାରେ କହିଲେ ହିସାବ ସେହି ଭାଷାରେ ବୁଝେ ଓ ଉତ୍ତର ଦିଏ। ଆପ୍ ଭାଷା ନିଜେ ବଦଳେ ନାହିଁ।', 'நீங்கள் ஆப்பிலிருந்து வேறு மொழியில் பேசினால், ஹிசாப் அதே மொழியில் புரிந்து பதிலளிக்கும். ஆப் மொழி தானாக மாறாது.', 'మీరు యాప్ కంటే వేరే భాషలో మాట్లాడితే హిసాబ్ ఆ భాషలోనే అర్థం చేసుకొని జవాబిస్తుంది. యాప్ భాష దానంతట అదే మారదు.', 'ನೀವು ಆ್ಯಪ್‌ಗಿಂತ ಬೇರೆ ಭಾಷೆಯಲ್ಲಿ ಮಾತನಾಡಿದರೆ ಹಿಸಾಬ್ ಅದೇ ಭಾಷೆಯಲ್ಲಿ ಅರ್ಥಮಾಡಿ ಉತ್ತರಿಸುತ್ತದೆ. ಆ್ಯಪ್ ಭಾಷೆ ತಾನಾಗಿ ಬದಲಾಗುವುದಿಲ್ಲ.', 'നിങ്ങൾ ആപ്പിൽ നിന്ന് വ്യത്യസ്തമായ ഭാഷയിൽ സംസാരിച്ചാൽ ഹിസാബ് ആ ഭാഷയിൽ തന്നെ മനസ്സിലാക്കി മറുപടി നൽകും. ആപ്പ് ഭാഷ സ്വയം മാറില്ല.'),
    ld_on: L('On', 'चालू', 'চালু', 'ଚାଲୁ', 'இயக்கத்தில்', 'ఆన్', 'ಆನ್', 'ഓൺ'),
    ld_off: L('Off', 'बंद', 'বন্ধ', 'ବନ୍ଦ', 'அணைப்பு', 'ఆఫ్', 'ಆಫ್', 'ഓഫ്'),
    ld_heard: L('Heard {lang} - switch app to {lang}?', '{lang} सुनाई दी - ऐप को {lang} में बदलें?', '{lang} শোনা গেছে - অ্যাপ {lang}-এ বদলাবেন?', '{lang} ଶୁଣାଗଲା - ଆପ୍ {lang} କୁ ବଦଳାଇବେ?', '{lang} கேட்டது - ஆப்பை {lang} மொழிக்கு மாற்றவா?', '{lang} వినిపించింది - యాప్‌ను {lang} కి మార్చాలా?', '{lang} ಕೇಳಿಸಿತು - ಆ್ಯಪ್ ಅನ್ನು {lang} ಗೆ ಬದಲಿಸಬೇಕೆ?', '{lang} കേട്ടു - ആപ്പ് {lang} ഭാഷയിലേക്ക് മാറ്റണോ?'),
    ld_dismiss: L('Dismiss', 'बंद करें', 'বন্ধ করুন', 'ବନ୍ଦ କରନ୍ତୁ', 'மூடு', 'మూసివేయి', 'ಮುಚ್ಚಿ', 'അടയ്ക്കുക'),
  });

  const KEY = 'hisaab_autolang';   // per device; '0' = off, anything else (or unset) = on
  const enabled = () => app.store.get(KEY) !== '0';
  const setEnabled = (v) => { app.store.set(KEY, v ? '1' : '0'); };
  const nameOf = (code) => (state.lang === 'en-IN' ? EN_NAMES : NAMES)[code] || code;
  let timer = null;

  function hide() { const c = document.getElementById('ld-chip'); if (c) c.remove(); clearTimeout(timer); }
  // `used` = language the server used for this turn; show the chip only when it differs from the UI language
  function note(used) {
    hide();
    if (!used || used === state.lang || !NAMES[used]) return;
    const c = document.createElement('div');
    c.id = 'ld-chip'; c.className = 'ld-chip'; c.setAttribute('role', 'status');
    c.innerHTML = `<button class="ld-chip-go" data-action="ld-switch" data-lang="${esc(used)}">🌐 ${esc(T('ld_heard', { lang: nameOf(used) }))}</button>`
      + `<button class="ld-chip-x" data-action="ld-dismiss" aria-label="${esc(T('ld_dismiss'))}">✕</button>`;
    document.body.appendChild(c);
    timer = setTimeout(hide, 15000);
  }
  app.langdetect = { enabled, setEnabled, note, hide };

  app.actions['ld-switch'] = (el) => { const code = el.dataset.lang; hide(); app.actions.lang({ dataset: { lang: code } }); };
  app.actions['ld-dismiss'] = () => hide();
  app.actions['ld-toggle'] = () => { setEnabled(!enabled()); app.render(); };

  app.slots.moreItems.push({ id: 'langdetect', icon: '🌐', labelKey: 'ld_title', screen: 'langdetect' });
  app.screens.langdetect = () => `<h1>🌐 ${esc(T('ld_title'))}</h1>
    <div class="card"><div class="ld-row"><b id="ld-label">${esc(T('ld_setting'))}</b>
    <button class="ld-switch" role="switch" aria-checked="${enabled()}" aria-labelledby="ld-label" data-action="ld-toggle">${esc(T(enabled() ? 'ld_on' : 'ld_off'))}</button></div>
    <p class="muted">${esc(T('ld_hint'))}</p></div>`;
  app.hooks.onScreen.push(() => hide());
}
