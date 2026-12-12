// "More" tab: feature entry points contributed via app.slots.moreItems, grouped under headings that match
// the worker's own questions (my money, my proof, help and my case, my safety). Rarely used items fold into
// Settings. Items a feature adds that are not in GROUPS also land in Settings, so nothing ever disappears.
const GROUPS = [
  { key: 'money', icon: '💰', ids: ['slip', 'settle', 'rules', 'chain', 'team'] },
  { key: 'proof', icon: '📎', ids: ['proof', 'evidence', 'checkin', 'export'] },
  { key: 'help', icon: '📣', ids: ['mycase', 'callback', 'help', 'injury', 'wreg', 'benefits', 'ration'] },
  { key: 'safety', icon: '🛡️', ids: ['safety', 'privatehelp', 'family', 'familysum', 'privacy'] },
];

const STRINGS = {
  more_g_money: { 'hi-IN': 'मेरा पैसा', 'bn-IN': 'আমার টাকা', 'od-IN': 'ମୋ ଟଙ୍କା', 'ta-IN': 'என் பணம்', 'te-IN': 'నా డబ్బు', 'kn-IN': 'ನನ್ನ ಹಣ', 'ml-IN': 'എന്റെ പണം', 'en-IN': 'My money', 'mr-IN': 'माझे पैसे', 'gu-IN': 'મારા પૈસા', 'pa-IN': 'ਮੇਰੇ ਪੈਸੇ', 'as-IN': 'মোৰ টকা' },
  more_g_proof: { 'hi-IN': 'मेरा सबूत', 'bn-IN': 'আমার প্রমাণ', 'od-IN': 'ମୋ ପ୍ରମାଣ', 'ta-IN': 'என் ஆதாரம்', 'te-IN': 'నా ఆధారం', 'kn-IN': 'ನನ್ನ ಪುರಾವೆ', 'ml-IN': 'എന്റെ തെളിവ്', 'en-IN': 'My proof', 'mr-IN': 'माझा पुरावा', 'gu-IN': 'મારો પુરાવો', 'pa-IN': 'ਮੇਰਾ ਸਬੂਤ', 'as-IN': 'মোৰ প্ৰমাণ' },
  more_g_help: { 'hi-IN': 'मदद और केस', 'bn-IN': 'সাহায্য ও মামলা', 'od-IN': 'ସାହାଯ୍ୟ ଓ ମାମଲା', 'ta-IN': 'உதவி மற்றும் வழக்கு', 'te-IN': 'సహాయం మరియు కేసు', 'kn-IN': 'ಸಹಾಯ ಮತ್ತು ಕೇಸ್', 'ml-IN': 'സഹായവും കേസും', 'en-IN': 'Help and my case', 'mr-IN': 'मदत आणि केस', 'gu-IN': 'મદદ અને કેસ', 'pa-IN': 'ਮਦਦ ਅਤੇ ਕੇਸ', 'as-IN': 'সহায় আৰু গোচৰ' },
  more_g_safety: { 'hi-IN': 'मेरी सुरक्षा', 'bn-IN': 'আমার নিরাপত্তা', 'od-IN': 'ମୋ ସୁରକ୍ଷା', 'ta-IN': 'என் பாதுகாப்பு', 'te-IN': 'నా భద్రత', 'kn-IN': 'ನನ್ನ ಸುರಕ್ಷತೆ', 'ml-IN': 'എന്റെ സുരക്ഷ', 'en-IN': 'My safety', 'mr-IN': 'माझी सुरक्षा', 'gu-IN': 'મારી સુરક્ષા', 'pa-IN': 'ਮੇਰੀ ਸੁਰੱਖਿਆ', 'as-IN': 'মোৰ সুৰক্ষা' },
  more_g_settings: { 'hi-IN': 'सेटिंग', 'bn-IN': 'সেটিংস', 'od-IN': 'ସେଟିଂସ', 'ta-IN': 'அமைப்புகள்', 'te-IN': 'సెట్టింగ్‌లు', 'kn-IN': 'ಸೆಟ್ಟಿಂಗ್‌ಗಳು', 'ml-IN': 'ക്രമീകരണങ്ങൾ', 'en-IN': 'Settings', 'mr-IN': 'सेटिंग्ज', 'gu-IN': 'સેટિંગ્સ', 'pa-IN': 'ਸੈਟਿੰਗਾਂ', 'as-IN': 'ছেটিংছ' },
};

export function register(app) {
  const { esc, T } = app;
  app.addStrings(STRINGS);
  const row = (m) => `<button class="more-item" data-action="nav" data-to="${esc(m.screen)}"><span class="ic" aria-hidden="true">${m.icon}</span><span>${esc(T(m.labelKey))}</span></button>`;
  const head = (icon, key) => `<h2 class="more-group-h"><span aria-hidden="true">${icon}</span> ${esc(T(key))}</h2>`;

  app.screens.more = () => {
    const items = app.slots.moreItems;
    if (!items.length) return `<h1>☰ ${esc(T('more'))}</h1><div class="empty"><div class="ic">☰</div><p>${esc(T('more_empty'))}</p></div>`;
    const byId = new Map(items.map((m) => [m.id, m]));
    const used = new Set();
    const sections = GROUPS.map((g) => {
      const rows = g.ids.map((id) => byId.get(id)).filter(Boolean);
      rows.forEach((m) => used.add(m.id));
      return rows.length ? `<section class="more-group">${head(g.icon, 'more_g_' + g.key)}<div class="more-list">${rows.map(row).join('')}</div></section>` : '';
    }).join('');
    const rest = items.filter((m) => !used.has(m.id));
    const settings = rest.length
      ? `<details class="more-group more-settings"><summary class="more-group-h"><span aria-hidden="true">⚙️</span> ${esc(T('more_g_settings'))}</summary><div class="more-list">${rest.map(row).join('')}</div></details>`
      : '';
    return `<h1>☰ ${esc(T('more'))}</h1>${sections}${settings}`;
  };
}
