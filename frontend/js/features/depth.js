// depth: a "How Hisaab is built" row in More (lands under Settings automatically) that opens the public page
// /how.html, which shows what Hisaab built beyond the AI APIs with live numbers. Slots used: moreItems. Screen: how.
const STR = {
  how_title: { 'en-IN': 'How Hisaab is built', 'hi-IN': 'Hisaab कैसे बना है' },
  how_lead: {
    'en-IN': 'See the rules, checks and fallbacks (when the AI is down) behind your diary, with live numbers from the running app.',
    'hi-IN': 'आपकी डायरी के पीछे के नियम, जाँच और AI बंद होने पर काम करने वाले विकल्प देखें, चालू ऐप के असली आँकड़ों के साथ।',
  },
  how_open: { 'en-IN': 'Open the page', 'hi-IN': 'पेज खोलें' },
};

export function register(app) {
  const { esc, T } = app;
  app.addStrings(STR);
  app.slots.moreItems.push({ id: 'how', icon: '🧩', labelKey: 'how_title', screen: 'how' });
  app.screens.how = () => `<h1>🧩 ${esc(T('how_title'))}</h1><p class="muted">${esc(T('how_lead'))}</p>
    <p><a class="btn btn-primary" href="/how.html" target="_blank" rel="noopener">${esc(T('how_open'))}</a></p>`;
}
