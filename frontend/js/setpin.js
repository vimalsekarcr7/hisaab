// Set-PIN page for the one-time link the WhatsApp bot sends (token in the URL fragment: #t=...).
// The PIN is typed here, twice, and sent only to /api/whatsapp/setpin. It never goes through WhatsApp.
const L = ['hi-IN', 'bn-IN', 'od-IN', 'ta-IN', 'te-IN', 'kn-IN', 'ml-IN', 'en-IN'];
const D = {
  title: ['अपना PIN सेट करें', 'আপনার PIN সেট করুন', 'ଆପଣଙ୍କ PIN ସେଟ୍ କରନ୍ତୁ', 'உங்கள் PIN-ஐ அமைக்கவும்', 'మీ PIN సెట్ చేయండి', 'ನಿಮ್ಮ PIN ಹೊಂದಿಸಿ', 'നിങ്ങളുടെ PIN സെറ്റ് ചെയ്യൂ', 'Set your PIN'],
  your_id: ['आपकी हिसाब ID', 'আপনার হিসাব ID', 'ଆପଣଙ୍କ ହିସାବ ID', 'உங்கள் ஹிசாப் ID', 'మీ హిసాబ్ ID', 'ನಿಮ್ಮ ಹಿಸಾಬ್ ID', 'നിങ്ങളുടെ ഹിസാബ് ID', 'Your Hisaab ID'],
  pin1: ['4 अंकों का नया PIN', 'নতুন ৪ সংখ্যার PIN', 'ନୂଆ ୪ ଅଙ୍କର PIN', 'புதிய 4 இலக்க PIN', 'కొత్త 4 అంకెల PIN', 'ಹೊಸ 4 ಅಂಕಿಯ PIN', 'പുതിയ 4 അക്ക PIN', 'New 4-digit PIN'],
  pin2: ['वही PIN दोबारा', 'একই PIN আবার', 'ସେହି PIN ପୁଣି', 'அதே PIN மீண்டும்', 'అదే PIN మళ్లీ', 'ಅದೇ PIN ಮತ್ತೊಮ್ಮೆ', 'അതേ PIN വീണ്ടും', 'Same PIN again'],
  save: ['PIN सेव करें', 'PIN সেভ করুন', 'PIN ସେଭ୍ କରନ୍ତୁ', 'PIN சேமி', 'PIN సేవ్ చేయండి', 'PIN ಉಳಿಸಿ', 'PIN സേവ് ചെയ്യൂ', 'Save PIN'],
  mismatch: ['दोनों PIN एक जैसे नहीं हैं।', 'দুটি PIN মেলেনি।', 'ଦୁଇ PIN ମିଳୁନାହିଁ।', 'இரண்டு PIN-உம் பொருந்தவில்லை.', 'రెండు PIN లు సరిపోలలేదు.', 'ಎರಡೂ PIN ಹೊಂದಿಕೆಯಾಗಿಲ್ಲ.', 'രണ്ട് PIN-ഉം ചേരുന്നില്ല.', 'The two PINs do not match.'],
  digits: ['PIN में ठीक 4 अंक होने चाहिए।', 'PIN-এ ঠিক ৪টি সংখ্যা লাগবে।', 'PIN ରେ ଠିକ୍ ୪ଟି ଅଙ୍କ ଦରକାର।', 'PIN-ல் சரியாக 4 இலக்கங்கள் வேண்டும்.', 'PIN లో సరిగ్గా 4 అంకెలు ఉండాలి.', 'PIN ನಲ್ಲಿ ಸರಿಯಾಗಿ 4 ಅಂಕಿಗಳು ಬೇಕು.', 'PIN-ൽ കൃത്യമായി 4 അക്കങ്ങൾ വേണം.', 'The PIN must be exactly 4 digits.'],
  in_use: ['यह PIN इस्तेमाल नहीं हो सकता। दूसरा चुनें।', 'এই PIN ব্যবহার করা যাবে না। অন্যটি বেছে নিন।', 'ଏହି PIN ବ୍ୟବହାର ହେବନାହିଁ। ଅନ୍ୟଟି ବାଛନ୍ତୁ।', 'இந்த PIN-ஐ பயன்படுத்த முடியாது. வேறொன்றைத் தேர்ந்தெடுங்கள்.', 'ఈ PIN వాడలేరు. మరొకటి ఎంచుకోండి.', 'ಈ PIN ಬಳಸಲಾಗದು. ಬೇರೆ ಆರಿಸಿ.', 'ഈ PIN ഉപയോഗിക്കാനാവില്ല. മറ്റൊന്ന് തിരഞ്ഞെടുക്കൂ.', 'This PIN cannot be used. Choose another.'],
  bad_link: ['यह लिंक एक बार ही चलता है और 10 मिनट में खत्म हो जाता है। WhatsApp पर "PIN" लिखकर नया लिंक मँगाइए।', 'এই লিংক একবারই কাজ করে এবং ১০ মিনিটে শেষ হয়। WhatsApp-এ "PIN" লিখে নতুন লিংক নিন।', 'ଏହି ଲିଙ୍କ୍ ଥରେ ମାତ୍ର କାମ କରେ ଏବଂ ୧୦ ମିନିଟରେ ସରିଯାଏ। WhatsApp ରେ "PIN" ଲେଖି ନୂଆ ଲିଙ୍କ୍ ନିଅନ୍ତୁ।', 'இந்த இணைப்பு ஒரு முறை மட்டுமே; 10 நிமிடத்தில் முடிந்துவிடும். WhatsApp-ல் "PIN" என்று அனுப்பி புதிய இணைப்பைப் பெறுங்கள்.', 'ఈ లింక్ ఒక్కసారే పనిచేస్తుంది, 10 నిమిషాల్లో ముగుస్తుంది. WhatsApp లో "PIN" అని పంపి కొత్త లింక్ తీసుకోండి.', 'ಈ ಲಿಂಕ್ ಒಂದೇ ಬಾರಿ ಕೆಲಸ ಮಾಡುತ್ತದೆ, 10 ನಿಮಿಷದಲ್ಲಿ ಮುಗಿಯುತ್ತದೆ. WhatsApp ನಲ್ಲಿ "PIN" ಎಂದು ಕಳುಹಿಸಿ ಹೊಸ ಲಿಂಕ್ ಪಡೆಯಿರಿ.', 'ഈ ലിങ്ക് ഒരു തവണ മാത്രം പ്രവർത്തിക്കും, 10 മിനിറ്റിൽ തീരും. WhatsApp-ൽ "PIN" എന്ന് അയച്ച് പുതിയ ലിങ്ക് വാങ്ങൂ.', 'This link works once and ends after 10 minutes. Send "PIN" on WhatsApp to get a new link.'],
  done: ['आपका PIN सेट हो गया।', 'আপনার PIN সেট হয়েছে।', 'ଆପଣଙ୍କ PIN ସେଟ୍ ହେଲା।', 'உங்கள் PIN அமைக்கப்பட்டது.', 'మీ PIN సెట్ అయింది.', 'ನಿಮ್ಮ PIN ಹೊಂದಿಸಲಾಗಿದೆ.', 'നിങ്ങളുടെ PIN സെറ്റ് ആയി.', 'Your PIN is set.'],
  next: ['अब ऐप खोलिए। शुरू में "मैंने PIN WhatsApp पर सेट किया" चुनिए और अपनी हिसाब ID व PIN डालिए।', 'এবার অ্যাপ খুলুন। শুরুতে "আমি WhatsApp-এ PIN সেট করেছি" বেছে নিয়ে হিসাব ID ও PIN দিন।', 'ଏବେ ଆପ୍ ଖୋଲନ୍ତୁ। ଆରମ୍ଭରେ "ମୁଁ WhatsApp ରେ PIN ସେଟ୍ କରିଛି" ବାଛି ହିସାବ ID ଓ PIN ଦିଅନ୍ତୁ।', 'இப்போது செயலியைத் திறக்கவும். தொடக்கத்தில் "WhatsApp-ல் PIN அமைத்தேன்" என்பதைத் தேர்ந்து ஹிசாப் ID, PIN-ஐ உள்ளிடுங்கள்.', 'ఇప్పుడు యాప్ తెరవండి. మొదట "నేను WhatsApp లో PIN సెట్ చేశాను" ఎంచుకుని హిసాబ్ ID, PIN నమోదు చేయండి.', 'ಈಗ ಆ್ಯಪ್ ತೆರೆಯಿರಿ. ಆರಂಭದಲ್ಲಿ "ನಾನು WhatsApp ನಲ್ಲಿ PIN ಹೊಂದಿಸಿದೆ" ಆರಿಸಿ, ಹಿಸಾಬ್ ID ಮತ್ತು PIN ನಮೂದಿಸಿ.', 'ഇനി ആപ്പ് തുറക്കൂ. തുടക്കത്തിൽ "ഞാൻ WhatsApp-ൽ PIN സെറ്റ് ചെയ്തു" തിരഞ്ഞെടുത്ത് ഹിസാബ് ID, PIN നൽകൂ.', 'Now open the app. At the start choose "I set my PIN on WhatsApp" and enter your Hisaab ID and PIN.'],
  open_app: ['ऐप खोलें', 'অ্যাপ খুলুন', 'ଆପ୍ ଖୋଲନ୍ତୁ', 'செயலியைத் திற', 'యాప్ తెరవండి', 'ಆ್ಯಪ್ ತೆರೆಯಿರಿ', 'ആപ്പ് തുറക്കൂ', 'Open the app'],
  safe: ['यह PIN सिर्फ़ इसी पेज पर डालें, WhatsApp चैट में कभी नहीं।', 'এই PIN শুধু এই পাতায় দিন, WhatsApp চ্যাটে কখনো নয়।', 'ଏହି PIN କେବଳ ଏହି ପୃଷ୍ଠାରେ ଦିଅନ୍ତୁ, WhatsApp ଚାଟ୍‌ରେ କେବେ ନୁହେଁ।', 'இந்த PIN-ஐ இந்தப் பக்கத்தில் மட்டும் உள்ளிடுங்கள், WhatsApp அரட்டையில் ஒருபோதும் வேண்டாம்.', 'ఈ PIN ను ఈ పేజీలో మాత్రమే నమోదు చేయండి, WhatsApp చాట్‌లో ఎప్పుడూ వద్దు.', 'ಈ PIN ಅನ್ನು ಈ ಪುಟದಲ್ಲಿ ಮಾತ್ರ ನಮೂದಿಸಿ, WhatsApp ಚಾಟ್‌ನಲ್ಲಿ ಎಂದಿಗೂ ಬೇಡ.', 'ഈ PIN ഈ പേജിൽ മാത്രം നൽകൂ, WhatsApp ചാറ്റിൽ ഒരിക്കലും വേണ്ട.', 'Type this PIN only on this page, never in the WhatsApp chat.'],
  error: ['कुछ गड़बड़ हुई। फिर कोशिश कीजिए।', 'কিছু ভুল হয়েছে। আবার চেষ্টা করুন।', 'କିଛି ଗଣ୍ଡଗୋଳ ହେଲା। ପୁଣି ଚେଷ୍ଟା କରନ୍ତୁ।', 'ஏதோ தவறு நடந்தது. மீண்டும் முயலுங்கள்.', 'ఏదో తప్పు జరిగింది. మళ్లీ ప్రయత్నించండి.', 'ಏನೋ ತಪ್ಪಾಯಿತು. ಮತ್ತೆ ಪ್ರಯತ್ನಿಸಿ.', 'എന്തോ പിശക് സംഭവിച്ചു. വീണ്ടും ശ്രമിക്കൂ.', 'Something went wrong. Try again.'],
};
export const SETPIN_STRINGS = Object.fromEntries(Object.entries(D).map(([k, a]) => [k, Object.fromEntries(L.map((l, i) => [l, a[i]]))]));

// lang: Marathi, Gujarati, Punjabi, Assamese (draft translations); a missing key falls back to Hindi
import { SETPIN_STRINGS as NEW_SETPIN } from './lang/setpin.js';
for (const k in NEW_SETPIN) Object.assign(SETPIN_STRINGS[k] || (SETPIN_STRINGS[k] = {}), NEW_SETPIN[k]);
const body = document.getElementById('sp-body');
const esc = (s) => String(s).replace(/[&<>"]/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c]));
let lang = 'hi-IN';
const T = (k) => (SETPIN_STRINGS[k] && (SETPIN_STRINGS[k][lang] || SETPIN_STRINGS[k]['hi-IN'] || SETPIN_STRINGS[k]['en-IN'])) || k;

function tokenFromHash() {
  const m = /[#&]t=([^&]+)/.exec(location.hash || '');
  return m ? decodeURIComponent(m[1]) : '';
}

async function post(path, payload) {
  try {
    const r = await fetch('/api' + path, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(payload) });
    let data = {}; try { data = await r.json(); } catch (e) { data = {}; }
    return { status: r.status, data };
  } catch (e) { return { status: 0, data: {} }; }
}

function showBad() {
  body.innerHTML = `<h1>${esc(T('title'))}</h1><p class="sp-err" role="alert">${esc(T('bad_link'))}</p>`;
}

function showForm(token, info) {
  body.innerHTML = `<h1>${esc(T('title'))}</h1>
    <p class="sp-muted">${esc(T('your_id'))}</p><div class="sp-hid">${esc(info.hisaab_id || '')}</div>
    <form id="sp-form" autocomplete="off">
      <label for="sp-p1">${esc(T('pin1'))}</label>
      <input id="sp-p1" type="password" inputmode="numeric" pattern="[0-9]*" maxlength="4" autocomplete="new-password" required>
      <label for="sp-p2">${esc(T('pin2'))}</label>
      <input id="sp-p2" type="password" inputmode="numeric" pattern="[0-9]*" maxlength="4" autocomplete="new-password" required>
      <p class="sp-err" id="sp-err" role="alert"></p>
      <button type="submit" id="sp-go">${esc(T('save'))}</button>
    </form>
    <p class="sp-muted">${esc(T('safe'))}</p>`;
  const f = document.getElementById('sp-form');
  const err = document.getElementById('sp-err');
  f.addEventListener('submit', async (ev) => {
    ev.preventDefault();
    const p1 = document.getElementById('sp-p1').value.trim();
    const p2 = document.getElementById('sp-p2').value.trim();
    if (!/^\d{4}$/.test(p1)) { err.textContent = T('digits'); return; }
    if (p1 !== p2) { err.textContent = T('mismatch'); return; }
    const btn = document.getElementById('sp-go'); btn.disabled = true; err.textContent = '';
    const r = await post('/whatsapp/setpin', { token, pin: p1 });
    if (r.status === 200) { showDone(r.data.hisaab_id || info.hisaab_id); return; }
    btn.disabled = false;
    if (r.status === 403) { showBad(); return; }
    err.textContent = r.status === 422 && r.data && r.data.detail === 'pin_in_use' ? T('in_use') : T('error');
  });
  document.getElementById('sp-p1').focus();
}

function showDone(hid) {
  body.innerHTML = `<h1 class="sp-ok">✅ ${esc(T('done'))}</h1>
    <p class="sp-muted">${esc(T('your_id'))}</p><div class="sp-hid">${esc(hid || '')}</div>
    <p>${esc(T('next'))}</p><a class="sp-btn" href="/">${esc(T('open_app'))}</a>`;
}

(async function main() {
  const token = tokenFromHash();
  try { history.replaceState(null, '', location.pathname); } catch (e) { /* keep the fragment */ }
  if (!token) { showBad(); return; }
  const r = await post('/whatsapp/setpin/check', { token });
  if (r.status !== 200) { showBad(); return; }
  lang = SETPIN_STRINGS.title[r.data.language] ? r.data.language : 'hi-IN';
  document.documentElement.lang = lang.slice(0, 2);
  showForm(token, r.data);
})();
