// hardening: tell the worker, once, when voice is resting (no credits / outage / daily budget / own daily
// limit) so a failed mic is never a mystery. Typing, samples and the keypad keep working.
const RESTING = {
  'hi-IN': 'आवाज़ अभी आराम कर रही है — टाइप करें या टैप करें।',
  'bn-IN': 'ভয়েস এখন বিশ্রামে — টাইপ করুন বা ট্যাপ করুন।',
  'od-IN': 'ଭଏସ୍ ବିଶ୍ରାମରେ ଅଛି — ଟାଇପ୍ କରନ୍ତୁ କିମ୍ବା ଟାପ୍ କରନ୍ତୁ।',
  'ta-IN': 'குரல் இப்போது ஓய்வில் உள்ளது — தட்டச்சு செய்யுங்கள் அல்லது தொடுங்கள்.',
  'te-IN': 'వాయిస్ ప్రస్తుతం విశ్రాంతిలో ఉంది — టైప్ చేయండి లేదా నొక్కండి.',
  'kn-IN': 'ಧ್ವನಿ ಈಗ ವಿಶ್ರಾಂತಿಯಲ್ಲಿದೆ — ಟೈಪ್ ಮಾಡಿ ಅಥವಾ ಟ್ಯಾಪ್ ಮಾಡಿ.',
  'ml-IN': 'വോയ്‌സ് ഇപ്പോൾ വിശ്രമത്തിലാണ് — ടൈപ്പ് ചെയ്യുകയോ ടാപ്പ് ചെയ്യുകയോ ചെയ്യൂ.',
  'en-IN': 'Voice is resting — type or tap instead.',
};

const POLICY = {
  'hi-IN': 'पूरी गोपनीयता नीति पढ़ें', 'bn-IN': 'সম্পূর্ণ গোপনীয়তা নীতি পড়ুন', 'od-IN': 'ସମ୍ପୂର୍ଣ୍ଣ ଗୋପନୀୟତା ନୀତି ପଢ଼ନ୍ତୁ',
  'ta-IN': 'முழு தனியுரிமைக் கொள்கையைப் படியுங்கள்', 'te-IN': 'పూర్తి గోప్యతా విధానాన్ని చదవండి',
  'kn-IN': 'ಪೂರ್ಣ ಗೌಪ್ಯತಾ ನೀತಿಯನ್ನು ಓದಿ', 'ml-IN': 'പൂർണ്ണ സ്വകാര്യതാ നയം വായിക്കുക', 'en-IN': 'Read the full privacy policy',
};
const TERMS = {
  'hi-IN': 'उपयोग की शर्तें', 'bn-IN': 'ব্যবহারের শর্তাবলী', 'od-IN': 'ବ୍ୟବହାର ସର୍ତ୍ତାବଳୀ', 'ta-IN': 'பயன்பாட்டு விதிமுறைகள்',
  'te-IN': 'వినియోగ నిబంధనలు', 'kn-IN': 'ಬಳಕೆಯ ನಿಯಮಗಳು', 'ml-IN': 'ഉപയോഗ നിബന്ധനകൾ', 'en-IN': 'Terms of use',
};
const DELETE = {
  'hi-IN': 'अपना डेटा कैसे मिटाएँ', 'bn-IN': 'আপনার ডেটা কীভাবে মুছবেন', 'od-IN': 'ଆପଣଙ୍କ ଡାଟା କିପରି ଲିଭାଇବେ',
  'ta-IN': 'உங்கள் தரவை எப்படி அழிப்பது', 'te-IN': 'మీ డేటాను ఎలా తొలగించాలి', 'kn-IN': 'ನಿಮ್ಮ ಡೇಟಾ ಅಳಿಸುವುದು ಹೇಗೆ',
  'ml-IN': 'നിങ്ങളുടെ ഡാറ്റ എങ്ങനെ ഇല്ലാതാക്കാം', 'en-IN': 'How to delete your data',
};

export function register(app) {
  app.addStrings({ voice_resting: RESTING, legal_read_policy: POLICY, legal_terms: TERMS, legal_delete: DELETE });
  app.addStrings({ voice_resting_type: {"en-IN": "Voice is resting — type your message below.", "hi-IN": "आवाज़ अभी आराम कर रही है — नीचे लिखकर भेजें।", "bn-IN": "ভয়েস এখন বিশ্রামে — নিচে লিখে পাঠান।", "od-IN": "ଭଏସ୍ ବିଶ୍ରାମରେ ଅଛି — ତଳେ ଲେଖି ପଠାନ୍ତୁ।", "ta-IN": "குரல் இப்போது ஓய்வில் — கீழே தட்டச்சு செய்து அனுப்புங்கள்.", "te-IN": "వాయిస్ ప్రస్తుతం విశ్రాంతిలో ఉంది — కింద టైప్ చేసి పంపండి.", "kn-IN": "ಧ್ವನಿ ಈಗ ವಿಶ್ರಾಂತಿಯಲ್ಲಿದೆ — ಕೆಳಗೆ ಟೈಪ್ ಮಾಡಿ ಕಳುಹಿಸಿ.", "ml-IN": "വോയ്‌സ് ഇപ്പോൾ വിശ്രമത്തിലാണ് — താഴെ ടൈപ്പ് ചെയ്ത് അയയ്ക്കൂ.", "mr-IN": "आवाज सध्या विश्रांती घेत आहे — खाली लिहून पाठवा.", "gu-IN": "અવાજ હમણાં આરામમાં છે — નીચે લખીને મોકલો.", "pa-IN": "ਆਵਾਜ਼ ਹੁਣ ਆਰਾਮ ਕਰ ਰਹੀ ਹੈ — ਹੇਠਾਂ ਲਿਖ ਕੇ ਭੇਜੋ।", "as-IN": "কণ্ঠ এতিয়া জিৰণিত — তলত লিখি পঠিয়াওক।"} });

  // mic-resting: before the mic starts, ask whether voice works. When it was resting, re-check the server (at most every
  // 10 s) so it comes back by itself after credits are topped up; while resting the mic never pretends to listen.
  let lastCheck = 0;
  app.voiceResting = () => { const v = app.state.health && app.state.health.voice; return !!v && v !== 'ok'; };
  app.voiceReady = async () => {
    if (!app.voiceResting()) return true;
    if (Date.now() - lastCheck > 10000) {
      lastCheck = Date.now();
      try {
        const ctl = new AbortController(); const t = setTimeout(() => ctl.abort(), 4000);
        const h = await (await fetch('/api/health', { cache: 'no-store', signal: ctl.signal })).json(); clearTimeout(t);
        app.state.health = { ...(app.state.health || {}), voice: h.voice };
      } catch (e) { /* offline: stay resting */ }
    }
    return !app.voiceResting();
  };

  // links to the public pages (opened in a new tab, in the worker's language)
  app.legalLinks = (lang, all) => {
    const l = encodeURIComponent(lang || app.lang());
    const a = (href, key) => `<a href="${href}?lang=${l}" target="_blank" rel="noopener">${app.esc(app.T(key))}</a>`;
    return `<p class="small hk-legal">${a('/privacy.html', 'legal_read_policy')}${all ? ` &middot; ${a('/terms.html', 'legal_terms')} &middot; ${a('/data-deletion.html', 'legal_delete')}` : ''}</p>`;
  };
  let shown = false;

  function notice() {
    if (shown) return;
    try { if (sessionStorage.getItem('hisaab_voice_notice')) { shown = true; return; } } catch (e) { /* private mode */ }
    shown = true;
    try { sessionStorage.setItem('hisaab_voice_notice', '1'); } catch (e) { /* ignore */ }
    app.toast(app.T('voice_resting'), '', 7000);
  }

  app.hooks.onBoot.push(async () => {
    const v = app.state.health && app.state.health.voice;
    if (v && v !== 'ok') notice();
  });

  // an API answer with error "voice_limited" means the mic will not work right now: remember it and say so once
  app.hooks.onError.push((status, path, code) => {
    if (code !== 'voice_limited') return;
    app.state.health = { ...(app.state.health || {}), voice: 'degraded' };
    notice();
  });
}
