// Feature module: platform / offline. Owned by the platform agent (docs/dev/FEATURE_CONTRACT.md).
//  1. PWA: registers /sw.js, captures beforeinstallprompt, "Install Hisaab" item in More.
//  2. Offline queue: an entry that cannot be saved because of the network goes into IndexedDB
//     with a client-generated id, shows a pending badge on Home and syncs when back online.
//     The server de-duplicates on client_id (409 duplicate = already synced).
//  3. Back button: screens are pushed on the browser history (works in the Android WebView).
export function register(app) {
  const { state, esc, T } = app;

  app.addStrings({
    off_saved_local: { 'hi-IN': 'फ़ोन में सेव हो गया। इंटरनेट आने पर अपने-आप भेज दिया जाएगा।', 'bn-IN': 'ফোনে সংরক্ষিত হয়েছে। ইন্টারনেট এলে নিজে থেকেই পাঠানো হবে।', 'od-IN': 'ଫୋନରେ ସାଇତା ହେଲା। ଇଣ୍ଟରନେଟ ଆସିଲେ ନିଜେ ନିଜେ ପଠାଯିବ।', 'ta-IN': 'போனில் சேமிக்கப்பட்டது. இணையம் வந்ததும் தானாக அனுப்பப்படும்.', 'te-IN': 'ఫోన్‌లో సేవ్ అయింది. ఇంటర్నెట్ వచ్చినప్పుడు ఆటోమేటిక్‌గా పంపబడుతుంది.', 'kn-IN': 'ಫೋನ್‌ನಲ್ಲಿ ಉಳಿಸಲಾಗಿದೆ. ಇಂಟರ್ನೆಟ್ ಬಂದಾಗ ತಾನಾಗಿಯೇ ಕಳುಹಿಸಲಾಗುತ್ತದೆ.', 'ml-IN': 'ഫോണിൽ സേവ് ചെയ്തു. ഇന്റർനെറ്റ് വരുമ്പോൾ തനിയെ അയയ്ക്കും.', 'en-IN': 'Saved on this phone. It will sync when you are online.' },
    off_pending: { 'hi-IN': '{n} एंट्री भेजना बाकी है', 'bn-IN': '{n}টি এন্ট্রি পাঠানো বাকি', 'od-IN': '{n}ଟି ଏଣ୍ଟ୍ରି ପଠାଇବା ବାକି', 'ta-IN': '{n} பதிவுகள் அனுப்ப காத்திருக்கின்றன', 'te-IN': '{n} ఎంట్రీలు పంపడానికి వేచి ఉన్నాయి', 'kn-IN': '{n} ಎಂಟ್ರಿಗಳನ್ನು ಕಳುಹಿಸಲು ಬಾಕಿ ಇದೆ', 'ml-IN': '{n} എൻട്രികൾ അയയ്ക്കാൻ ബാക്കി', 'en-IN': '{n} waiting to sync' },
    off_sync_now: { 'hi-IN': 'अभी भेजें', 'bn-IN': 'এখনই পাঠান', 'od-IN': 'ଏବେ ପଠାନ୍ତୁ', 'ta-IN': 'இப்போது அனுப்பு', 'te-IN': 'ఇప్పుడే పంపండి', 'kn-IN': 'ಈಗ ಕಳುಹಿಸಿ', 'ml-IN': 'ഇപ്പോൾ അയയ്ക്കുക', 'en-IN': 'Sync now' },
    off_syncing: { 'hi-IN': 'भेजा जा रहा है…', 'bn-IN': 'পাঠানো হচ্ছে…', 'od-IN': 'ପଠାଯାଉଛି…', 'ta-IN': 'அனுப்புகிறது…', 'te-IN': 'పంపుతోంది…', 'kn-IN': 'ಕಳುಹಿಸಲಾಗುತ್ತಿದೆ…', 'ml-IN': 'അയയ്ക്കുന്നു…', 'en-IN': 'Syncing…' },
    off_synced: { 'hi-IN': '{n} एंट्री भेज दी गईं', 'bn-IN': '{n}টি এন্ট্রি পাঠানো হয়েছে', 'od-IN': '{n}ଟି ଏଣ୍ଟ୍ରି ପଠାଗଲା', 'ta-IN': '{n} பதிவுகள் அனுப்பப்பட்டன', 'te-IN': '{n} ఎంట్రీలు పంపబడ్డాయి', 'kn-IN': '{n} ಎಂಟ್ರಿಗಳನ್ನು ಕಳುಹಿಸಲಾಗಿದೆ', 'ml-IN': '{n} എൻട്രികൾ അയച്ചു', 'en-IN': '{n} synced' },
    off_sync_failed: { 'hi-IN': 'अभी नहीं भेज पाए। बाद में फिर कोशिश होगी।', 'bn-IN': 'এখন পাঠানো গেল না। পরে আবার চেষ্টা হবে।', 'od-IN': 'ଏବେ ପଠାଯାଇପାରିଲା ନାହିଁ। ପରେ ପୁଣି ଚେଷ୍ଟା ହେବ।', 'ta-IN': 'இப்போது அனுப்ப முடியவில்லை. பிறகு மீண்டும் முயற்சிக்கும்.', 'te-IN': 'ఇప్పుడు పంపలేకపోయాం. తర్వాత మళ్లీ ప్రయత్నిస్తాం.', 'kn-IN': 'ಈಗ ಕಳುಹಿಸಲಾಗಲಿಲ್ಲ. ನಂತರ ಮತ್ತೆ ಪ್ರಯತ್ನಿಸಲಾಗುತ್ತದೆ.', 'ml-IN': 'ഇപ്പോൾ അയയ്ക്കാനായില്ല. പിന്നീട് വീണ്ടും ശ്രമിക്കും.', 'en-IN': 'Could not sync now. Will try again.' },
    off_offline: { 'hi-IN': 'आप ऑफ़लाइन हैं', 'bn-IN': 'আপনি অফলাইনে আছেন', 'od-IN': 'ଆପଣ ଅଫଲାଇନରେ ଅଛନ୍ତି', 'ta-IN': 'நீங்கள் ஆஃப்லைனில் இருக்கிறீர்கள்', 'te-IN': 'మీరు ఆఫ్‌లైన్‌లో ఉన్నారు', 'kn-IN': 'ನೀವು ಆಫ್‌ಲೈನ್‌ನಲ್ಲಿ ಇದ್ದೀರಿ', 'ml-IN': 'നിങ്ങൾ ഓഫ്‌ലൈനിലാണ്', 'en-IN': 'You are offline' },
    off_no_rec: { 'hi-IN': 'इंटरनेट नहीं है। बोलकर लिखने के लिए इंटरनेट चाहिए। नमूना चुनें या हाथ से लिखें, बाद में अपने-आप भेज दिया जाएगा।', 'bn-IN': 'ইন্টারনেট নেই। বলে লিখতে ইন্টারনেট লাগে। নমুনা বাছুন বা হাতে লিখুন, পরে নিজে থেকেই পাঠানো হবে।', 'od-IN': 'ଇଣ୍ଟରନେଟ ନାହିଁ। କହି ଲେଖିବାକୁ ଇଣ୍ଟରନେଟ ଦରକାର। ନମୁନା ବାଛନ୍ତୁ କିମ୍ବା ହାତରେ ଲେଖନ୍ତୁ, ପରେ ନିଜେ ନିଜେ ପଠାଯିବ।', 'ta-IN': 'இணையம் இல்லை. பேசிப் பதிவு செய்ய இணையம் தேவை. மாதிரியைத் தேர்ந்தெடுக்கவும் அல்லது கையால் எழுதவும்; பின்னர் தானாக அனுப்பப்படும்.', 'te-IN': 'ఇంటర్నెట్ లేదు. మాట్లాడి రికార్డ్ చేయడానికి ఇంటర్నెట్ కావాలి. నమూనా ఎంచుకోండి లేదా చేతితో రాయండి; తర్వాత ఆటోమేటిక్‌గా పంపబడుతుంది.', 'kn-IN': 'ಇಂಟರ್ನೆಟ್ ಇಲ್ಲ. ಮಾತನಾಡಿ ದಾಖಲಿಸಲು ಇಂಟರ್ನೆಟ್ ಬೇಕು. ಮಾದರಿ ಆಯ್ಕೆಮಾಡಿ ಅಥವಾ ಕೈಯಿಂದ ಬರೆಯಿರಿ; ನಂತರ ತಾನಾಗಿಯೇ ಕಳುಹಿಸಲಾಗುತ್ತದೆ.', 'ml-IN': 'ഇന്റർനെറ്റ് ഇല്ല. സംസാരിച്ച് രേഖപ്പെടുത്താൻ ഇന്റർനെറ്റ് വേണം. സാമ്പിൾ തിരഞ്ഞെടുക്കുക അല്ലെങ്കിൽ കൈകൊണ്ട് എഴുതുക; പിന്നീട് തനിയെ അയയ്ക്കും.', 'en-IN': 'No internet. Recording needs the internet. Pick a sample or write the entry by hand; it will sync later.' },
    off_manual: { 'hi-IN': 'हाथ से लिखें', 'bn-IN': 'হাতে লিখুন', 'od-IN': 'ହାତରେ ଲେଖନ୍ତୁ', 'ta-IN': 'கையால் எழுது', 'te-IN': 'చేతితో రాయండి', 'kn-IN': 'ಕೈಯಿಂದ ಬರೆಯಿರಿ', 'ml-IN': 'കൈകൊണ്ട് എഴുതുക', 'en-IN': 'Write by hand' },
    inst_title: { 'hi-IN': 'Hisaab इंस्टॉल करें', 'bn-IN': 'Hisaab ইনস্টল করুন', 'od-IN': 'Hisaab ଇନଷ୍ଟଲ କରନ୍ତୁ', 'ta-IN': 'Hisaab ஐ நிறுவு', 'te-IN': 'Hisaab ఇన్‌స్టాల్ చేయండి', 'kn-IN': 'Hisaab ಇನ್‌ಸ್ಟಾಲ್ ಮಾಡಿ', 'ml-IN': 'Hisaab ഇൻസ്റ്റാൾ ചെയ്യുക', 'en-IN': 'Install Hisaab' },
    inst_lead: { 'hi-IN': 'Hisaab को अपने फ़ोन की होम स्क्रीन पर रखें। यह ऐप की तरह खुलता है और कमज़ोर इंटरनेट में भी चलता है।', 'bn-IN': 'Hisaab আপনার ফোনের হোম স্ক্রিনে রাখুন। এটি অ্যাপের মতো খোলে এবং দুর্বল ইন্টারনেটেও চলে।', 'od-IN': 'Hisaab କୁ ଆପଣଙ୍କ ଫୋନର ହୋମ ସ୍କ୍ରିନରେ ରଖନ୍ତୁ। ଏହା ଆପ୍ ପରି ଖୋଲେ ଏବଂ ଦୁର୍ବଳ ଇଣ୍ଟରନେଟରେ ମଧ୍ୟ ଚାଲେ।', 'ta-IN': 'Hisaab ஐ உங்கள் போனின் முகப்புத் திரையில் வைக்கவும். இது செயலி போலத் திறக்கும்; இணையம் மெதுவாக இருந்தாலும் வேலை செய்யும்.', 'te-IN': 'Hisaab ను మీ ఫోన్ హోమ్ స్క్రీన్‌పై ఉంచండి. ఇది యాప్‌లా తెరుచుకుంటుంది, బలహీనమైన ఇంటర్నెట్‌లో కూడా పని చేస్తుంది.', 'kn-IN': 'Hisaab ಅನ್ನು ನಿಮ್ಮ ಫೋನ್‌ನ ಹೋಮ್ ಸ್ಕ್ರೀನ್‌ನಲ್ಲಿ ಇರಿಸಿ. ಇದು ಆ್ಯಪ್‌ನಂತೆ ತೆರೆಯುತ್ತದೆ ಮತ್ತು ದುರ್ಬಲ ಇಂಟರ್ನೆಟ್‌ನಲ್ಲೂ ಕೆಲಸ ಮಾಡುತ್ತದೆ.', 'ml-IN': 'Hisaab നിങ്ങളുടെ ഫോണിന്റെ ഹോം സ്ക്രീനിൽ വയ്ക്കുക. ഇത് ആപ്പ് പോലെ തുറക്കും, ദുർബലമായ ഇന്റർനെറ്റിലും പ്രവർത്തിക്കും.', 'en-IN': 'Put Hisaab on your home screen. It opens like an app and works even when the internet is weak.' },
    inst_btn: { 'hi-IN': 'इंस्टॉल करें', 'bn-IN': 'ইনস্টল করুন', 'od-IN': 'ଇନଷ୍ଟଲ କରନ୍ତୁ', 'ta-IN': 'நிறுவு', 'te-IN': 'ఇన్‌స్టాల్ చేయండి', 'kn-IN': 'ಇನ್‌ಸ್ಟಾಲ್ ಮಾಡಿ', 'ml-IN': 'ഇൻസ്റ്റാൾ ചെയ്യുക', 'en-IN': 'Install' },
    inst_done: { 'hi-IN': 'Hisaab इस फ़ोन पर इंस्टॉल है।', 'bn-IN': 'Hisaab এই ফোনে ইনস্টল করা আছে।', 'od-IN': 'Hisaab ଏହି ଫୋନରେ ଇନଷ୍ଟଲ ହୋଇଛି।', 'ta-IN': 'Hisaab இந்த போனில் நிறுவப்பட்டுள்ளது.', 'te-IN': 'Hisaab ఈ ఫోన్‌లో ఇన్‌స్టాల్ అయింది.', 'kn-IN': 'Hisaab ಈ ಫೋನ್‌ನಲ್ಲಿ ಇನ್‌ಸ್ಟಾಲ್ ಆಗಿದೆ.', 'ml-IN': 'Hisaab ഈ ഫോണിൽ ഇൻസ്റ്റാൾ ചെയ്തിട്ടുണ്ട്.', 'en-IN': 'Hisaab is installed on this phone.' },
    inst_android: { 'hi-IN': "Chrome में ⋮ मेन्यू दबाएँ, फिर 'ऐप इंस्टॉल करें' या 'होम स्क्रीन पर जोड़ें' चुनें।", 'bn-IN': "Chrome-এ ⋮ মেনু চাপুন, তারপর 'অ্যাপ ইনস্টল করুন' বা 'হোম স্ক্রিনে যোগ করুন' বাছুন।", 'od-IN': "Chrome ରେ ⋮ ମେନୁ ଦବାନ୍ତୁ, ତା'ପରେ 'ଆପ୍ ଇନଷ୍ଟଲ' କିମ୍ବା 'ହୋମ ସ୍କ୍ରିନରେ ଯୋଡ଼ନ୍ତୁ' ବାଛନ୍ତୁ।", 'ta-IN': "Chrome இல் ⋮ மெனுவைத் தட்டி, 'செயலியை நிறுவு' அல்லது 'முகப்புத் திரையில் சேர்' என்பதைத் தேர்ந்தெடுக்கவும்.", 'te-IN': "Chrome లో ⋮ మెనూ నొక్కి, 'యాప్ ఇన్‌స్టాల్ చేయండి' లేదా 'హోమ్ స్క్రీన్‌కు జోడించండి' ఎంచుకోండి.", 'kn-IN': "Chrome ನಲ್ಲಿ ⋮ ಮೆನು ಒತ್ತಿ, 'ಆ್ಯಪ್ ಇನ್‌ಸ್ಟಾಲ್ ಮಾಡಿ' ಅಥವಾ 'ಹೋಮ್ ಸ್ಕ್ರೀನ್‌ಗೆ ಸೇರಿಸಿ' ಆಯ್ಕೆಮಾಡಿ.", 'ml-IN': "Chrome ൽ ⋮ മെനു അമർത്തി, 'ആപ്പ് ഇൻസ്റ്റാൾ ചെയ്യുക' അല്ലെങ്കിൽ 'ഹോം സ്ക്രീനിലേക്ക് ചേർക്കുക' തിരഞ്ഞെടുക്കുക.", 'en-IN': "Chrome: tap the ⋮ menu, then 'Install app' or 'Add to Home screen'." },
    inst_ios: { 'hi-IN': "Safari में शेयर बटन दबाएँ, फिर 'होम स्क्रीन में जोड़ें' चुनें।", 'bn-IN': "Safari-তে শেয়ার বোতাম চাপুন, তারপর 'হোম স্ক্রিনে যোগ করুন' বাছুন।", 'od-IN': "Safari ରେ ସେୟାର ବଟନ ଦବାନ୍ତୁ, ତା'ପରେ 'ହୋମ ସ୍କ୍ରିନରେ ଯୋଡ଼ନ୍ତୁ' ବାଛନ୍ତୁ।", 'ta-IN': "Safari இல் பகிர் பொத்தானைத் தட்டி, 'முகப்புத் திரையில் சேர்' என்பதைத் தேர்ந்தெடுக்கவும்.", 'te-IN': "Safari లో షేర్ బటన్ నొక్కి, 'హోమ్ స్క్రీన్‌కు జోడించండి' ఎంచుకోండి.", 'kn-IN': "Safari ನಲ್ಲಿ ಶೇರ್ ಬಟನ್ ಒತ್ತಿ, 'ಹೋಮ್ ಸ್ಕ್ರೀನ್‌ಗೆ ಸೇರಿಸಿ' ಆಯ್ಕೆಮಾಡಿ.", 'ml-IN': "Safari ൽ ഷെയർ ബട്ടൺ അമർത്തി, 'ഹോം സ്ക്രീനിലേക്ക് ചേർക്കുക' തിരഞ്ഞെടുക്കുക.", 'en-IN': "Safari: tap the Share button, then 'Add to Home Screen'." },
    inst_ok: { 'hi-IN': 'Hisaab इंस्टॉल हो गया', 'bn-IN': 'Hisaab ইনস্টল হয়েছে', 'od-IN': 'Hisaab ଇନଷ୍ଟଲ ହେଲା', 'ta-IN': 'Hisaab நிறுவப்பட்டது', 'te-IN': 'Hisaab ఇన్‌స్టాల్ అయింది', 'kn-IN': 'Hisaab ಇನ್‌ಸ್ಟಾಲ್ ಆಯಿತು', 'ml-IN': 'Hisaab ഇൻസ്റ്റാൾ ചെയ്തു', 'en-IN': 'Hisaab installed' },
  });

  const isOffline = () => navigator.onLine === false;
  const uuid = () => (window.crypto && crypto.randomUUID ? crypto.randomUUID()
    : 'xxxxxxxx-xxxx-4xxx-yxxx-xxxxxxxxxxxx'.replace(/[xy]/g, (c) => { const r = Math.random() * 16 | 0; return (c === 'x' ? r : (r & 3 | 8)).toString(16); }));

  /* ------------------------------------------------------------------ IndexedDB queue */
  const DB_NAME = 'hisaab-offline', STORE = 'queue';
  let dbp = null;
  const memQueue = new Map();                       // fallback when IndexedDB is unavailable
  function openDb() {
    if (dbp) return dbp;
    dbp = new Promise((resolve) => {
      if (!window.indexedDB) return resolve(null);
      try {
        const r = indexedDB.open(DB_NAME, 1);
        r.onupgradeneeded = () => r.result.createObjectStore(STORE, { keyPath: 'client_id' });
        r.onsuccess = () => resolve(r.result);
        r.onerror = () => resolve(null);
        r.onblocked = () => resolve(null);
      } catch (e) { resolve(null); }
    });
    return dbp;
  }
  async function tx(mode, fn) {
    const db = await openDb();
    if (!db) return fn(null);
    return new Promise((resolve, reject) => {
      const t = db.transaction(STORE, mode);
      const out = fn(t.objectStore(STORE));
      t.oncomplete = () => resolve(out && out.result !== undefined ? out.result : undefined);
      t.onerror = () => reject(t.error);
      t.onabort = () => reject(t.error);
    });
  }
  const qPut = async (item) => { const db = await openDb(); if (!db) { memQueue.set(item.client_id, item); return; } await tx('readwrite', (s) => s.put(item)); };
  const qDel = async (id) => { const db = await openDb(); if (!db) { memQueue.delete(id); return; } await tx('readwrite', (s) => s.delete(id)); };
  const qAll = async () => {
    const db = await openDb();
    if (!db) return [...memQueue.values()];
    return new Promise((resolve) => {
      const r = db.transaction(STORE, 'readonly').objectStore(STORE).getAll();
      r.onsuccess = () => resolve((r.result || []).sort((a, b) => (a.queued_at || '').localeCompare(b.queued_at || '')));
      r.onerror = () => resolve([]);
    });
  };

  /* ------------------------------------------------------------------ state + badge */
  const off = state.offline = { pending: 0, syncing: false, deferredInstall: null };
  const rerender = () => { if (state.screen === 'home' || state.screen === 'install') app.render(); };
  async function refreshPending() {
    try { off.pending = (await qAll()).length; } catch (e) { off.pending = 0; }
    rerender();
  }

  app.slots.homeTop.push(() => {
    const offline = isOffline();
    if (!offline && !off.pending) return '';
    const rows = [];
    if (offline) rows.push(`<div class="offl-row"><span class="offl-ic" aria-hidden="true">📴</span><b>${esc(T('off_offline'))}</b>
      <button class="offl-btn" data-action="offline-manual">✍️ ${esc(T('off_manual'))}</button></div>`);
    if (off.pending) rows.push(`<div class="offl-row"><span class="offl-ic" aria-hidden="true">⏳</span><b>${esc(T('off_pending', { n: off.pending }))}</b>
      <button class="offl-btn" data-action="offline-sync"${off.syncing ? ' disabled' : ''}>${off.syncing ? esc(T('off_syncing')) : '🔄 ' + esc(T('off_sync_now'))}</button></div>`);
    return `<div class="offl-chip${offline ? ' is-off' : ''}" role="status">${rows.join('')}</div>`;
  });

  /* ------------------------------------------------------------------ save: online first, queue on network failure */
  const origSave = app.api.saveEntry;
  const isNetworkErr = (e) => e instanceof app.ApiError && e.code === 'network';

  async function queueEntry(entry) {
    await qPut({ client_id: entry.client_id, worker_id: entry.worker_id, entry, queued_at: new Date().toISOString() });
    await refreshPending();
    // shown after the confirm screen's own toast so the worker sees this one
    setTimeout(() => {
      app.toast('📱 ' + T('off_saved_local'), 'ok', 7000);
      app.speak(T('off_saved_local'), state.lang, null, { quiet: true });
    }, 350);
    return { ...entry, id: null, queued: true };
  }

  app.api.saveEntry = async (entry) => {
    entry = { ...entry };
    if (!entry.client_id) entry.client_id = uuid();
    if (isOffline()) return queueEntry(entry);
    try {
      return await origSave(entry);
    } catch (e) {
      if (isNetworkErr(e)) return queueEntry(entry);   // a timeout may have saved it: the retry is de-duplicated
      if (e && e.status === 409 && e.code === 'duplicate') return { ...entry, duplicate: true };
      throw e;
    }
  };

  /* ------------------------------------------------------------------ sync */
  async function syncNow(manual) {
    if (off.syncing) return;
    const items = await qAll();
    if (!items.length) { off.pending = 0; rerender(); return; }
    if (isOffline()) { if (manual) app.toast(T('off_offline'), 'err'); return; }
    off.syncing = true; rerender();
    let sent = 0, netFail = false;
    for (const it of items) {
      try { await origSave(it.entry); await qDel(it.client_id); sent++; }
      catch (e) {
        if (e && e.status === 409 && e.code === 'duplicate') { await qDel(it.client_id); sent++; }  // already on the server
        else if (isNetworkErr(e)) { netFail = true; break; }
        else console.warn('offline sync: entry rejected', e);   // kept in the queue; not retried in a tight loop
      }
    }
    off.syncing = false;
    await refreshPending();
    if (sent) {
      app.toast('✓ ' + T('off_synced', { n: sent }), 'ok', 4000);
      if (state.worker) { try { await app.loadData(true); } catch (e) { /* ignore */ } }
    } else if ((netFail || manual) && off.pending) app.toast(T('off_sync_failed'), 'err');
  }
  app.offline = { syncNow, pendingCount: () => off.pending, queue: qAll };

  Object.assign(app.actions, {
    'offline-sync'() { syncNow(true); },
    'offline-manual'() { openManual(''); },
  });

  window.addEventListener('online', () => { rerender(); setTimeout(() => syncNow(false), 500); });
  window.addEventListener('offline', () => rerender());
  document.addEventListener('visibilitychange', () => { if (document.visibilityState === 'visible' && off.pending && !isOffline()) syncNow(false); });
  setInterval(() => { if (off.pending && !isOffline() && !off.syncing) syncNow(false); }, 60000);
  app.hooks.onBoot.push(async () => {
    await refreshPending();
    if (off.pending && !isOffline()) setTimeout(() => syncNow(false), 1200);
  });

  /* ------------------------------------------------------------------ offline: no recording, offer samples / manual form */
  function openManual(transcript) {
    const d = new Date(); const p = (n) => String(n).padStart(2, '0');
    state.draft = { work_date: `${d.getFullYear()}-${p(d.getMonth() + 1)}-${p(d.getDate())}`, site: null, contractor: null, start_time: null, end_time: null, hours: null, amount_paid: 0, amount_pending: 0, advance: 0 };
    state.draftMeta = { transcript: transcript || '', language: state.lang, missing: [], confirmation_text: '', wage: null, source: 'manual', transcribe: null };
    state.editing = false;          // go() runs beforeNav, which would "read" an edit form that is not there yet
    app.go('confirm');
    state.editing = true; app.render();
  }
  // capture phase: runs before the mic's own pointer handlers, so no recording starts without a network
  const blockMic = (ev) => {
    if (!isOffline()) return;
    const mic = ev.target && ev.target.closest && ev.target.closest('#mic');
    if (!mic) return;
    ev.preventDefault(); ev.stopImmediatePropagation();
    if (ev.type === 'pointerdown' || ev.type === 'keydown') {
      app.toast(T('off_no_rec'), '', 9000);
      app.speak(T('off_no_rec'), state.lang, null, { quiet: true });
      const s = app.$('#samples'); if (s) s.scrollIntoView({ behavior: 'smooth' });
    }
  };
  for (const t of ['pointerdown', 'pointerup', 'keydown']) document.addEventListener(t, blockMic, true);

  const origSample = app.actions.sample;
  app.actions.sample = (el, ev) => {
    if (!isOffline()) return origSample && origSample(el, ev);
    const s = (state.samples || []).find((x) => x.id === el.dataset.id);
    openManual(s ? s.transcript : '');   // extraction needs the server; type the numbers by hand
  };

  /* ------------------------------------------------------------------ PWA install */
  const standalone = () => (window.matchMedia && matchMedia('(display-mode: standalone)').matches) || navigator.standalone === true
    || !!(window.Capacitor && window.Capacitor.isNativePlatform && window.Capacitor.isNativePlatform());
  window.addEventListener('beforeinstallprompt', (e) => { e.preventDefault(); off.deferredInstall = e; if (state.screen === 'install') app.render(); });
  window.addEventListener('appinstalled', () => { off.deferredInstall = null; app.toast('✓ ' + T('inst_ok'), 'ok'); if (state.screen === 'install') app.render(); });

  // polish: no 'Install Hisaab' row when already running as the Android app or an installed PWA
  const installedApp = !!(window.Capacitor && (window.Capacitor.isNativePlatform ? window.Capacitor.isNativePlatform() : true))
    || (window.matchMedia && window.matchMedia('(display-mode: standalone)').matches) || navigator.standalone === true;
  if (!installedApp) app.slots.moreItems.push({ id: 'install', icon: '📲', labelKey: 'inst_title', screen: 'install' });
  app.screens.install = () => {
    let body;
    if (standalone()) body = `<div class="inst-done">✅ ${esc(T('inst_done'))}</div>`;
    else if (off.deferredInstall) body = `<button class="btn btn-primary" data-action="install-app">📲 ${esc(T('inst_btn'))}</button>`;
    else {
      const ios = /iphone|ipad|ipod/i.test(navigator.userAgent);
      body = `<div class="card inst-steps">${esc(T(ios ? 'inst_ios' : 'inst_android'))}</div>`;
    }
    return `<h1>📲 ${esc(T('inst_title'))}</h1><p class="muted">${esc(T('inst_lead'))}</p>${body}`;
  };
  app.actions['install-app'] = async () => {
    const p = off.deferredInstall; if (!p) return;
    try { p.prompt(); await p.userChoice; } catch (e) { /* dismissed */ }
    off.deferredInstall = null; app.render();
  };

  if ('serviceWorker' in navigator && (location.protocol === 'https:' || location.hostname === 'localhost' || location.hostname === '127.0.0.1')) {
    const reg = () => navigator.serviceWorker.register('/sw.js').catch((e) => console.warn('service worker', e));
    if (document.readyState === 'complete') reg(); else window.addEventListener('load', reg);
  }

  /* ------------------------------------------------------------------ back button = screen history */
  const origGo = app.go;
  let popping = false;
  let depth = 0;          // back: screens pushed in this visit, so Back never leaves the app
  app.go = (screen) => {
    const prev = state.screen;
    origGo(screen);
    if (popping || screen === 'boot') return;
    try {
      if (prev === 'boot' || prev === 'setup' || prev === screen) history.replaceState({ hs: screen }, '');
      else { history.pushState({ hs: screen }, ''); depth++; }
    } catch (e) { /* sandboxed */ }
  };
  // header Back button: the previous screen, like the phone's back gesture; Home when there is none
  app.back = () => {
    if (depth > 0 && history.state && history.state.hs) { history.back(); return; }
    depth = 0; app.go('home');
  };
  window.addEventListener('popstate', (ev) => {
    if (depth > 0) depth--;
    const s = ev.state && ev.state.hs;
    if (!s || !app.screens[s]) return;
    if (s === 'confirm' && !state.draft) return origGo('home');
    popping = true;
    try { app.go(s); } finally { popping = false; }
  });
}
