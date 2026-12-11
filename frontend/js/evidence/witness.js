// witness.html: a co-worker confirms an entry with a tap or a short voice note. Public page, no login.
import { Recorder } from '../recorder.js';
import { sha256Hex } from './media.js';

const LANGS = [['hi-IN', 'हिन्दी'], ['bn-IN', 'বাংলা'], ['od-IN', 'ଓଡ଼ିଆ'], ['ta-IN', 'தமிழ்'], ['te-IN', 'తెలుగు'], ['kn-IN', 'ಕನ್ನಡ'], ['ml-IN', 'മലയാളം'], ['en-IN', 'English'],
  ['mr-IN', 'मराठी'], ['gu-IN', 'ગુજરાતી'], ['pa-IN', 'ਪੰਜਾਬੀ'], ['as-IN', 'অসমীয়া']];   // lang: +4 (strings fall back to Hindi)
const L = LANGS.map((x) => x[0]);
const m = (...v) => Object.fromEntries(L.map((c, i) => [c, v[i]]));
const S = {
  title: m('साथी के काम की पुष्टि', 'সহকর্মীর কাজের নিশ্চিতকরণ', 'ସାଥୀଙ୍କ କାମର ନିଶ୍ଚିତକରଣ', 'சக தொழிலாளரின் வேலைக்கு உறுதி', 'సహోద్యోగి పనికి ధృవీకరణ', 'ಸಹೋದ್ಯೋಗಿಯ ಕೆಲಸದ ದೃಢೀಕರಣ', 'സഹപ്രവർത്തകന്റെ ജോലി സ്ഥിരീകരണം', "Confirm a co-worker's work"),
  intro: m('{name} कहते हैं कि उन्होंने यह काम किया:', '{name} বলছেন তিনি এই কাজ করেছেন:', '{name} କହୁଛନ୍ତି ସେ ଏହି କାମ କରିଛନ୍ତି:', '{name} இந்த வேலையைச் செய்ததாகச் சொல்கிறார்:', '{name} ఈ పని చేశారని చెబుతున్నారు:', '{name} ಈ ಕೆಲಸ ಮಾಡಿದ್ದಾರೆ ಎನ್ನುತ್ತಾರೆ:', '{name} ഈ ജോലി ചെയ്തു എന്ന് പറയുന്നു:', '{name} says they did this work:'),
  date: m('तारीख', 'তারিখ', 'ତାରିଖ', 'தேதி', 'తేదీ', 'ದಿನಾಂಕ', 'തീയതി', 'Date'),
  site: m('जगह', 'জায়গা', 'ସ୍ଥାନ', 'இடம்', 'చోటు', 'ಸ್ಥಳ', 'സ്ഥലം', 'Site'),
  contractor: m('ठेकेदार', 'ঠিকাদার', 'ଠିକାଦାର', 'ஒப்பந்ததாரர்', 'కాంట్రాక్టర్', 'ಗುತ್ತಿಗೆದಾರ', 'കരാറുകാരൻ', 'Contractor'),
  hours: m('घंटे', 'ঘণ্টা', 'ଘଣ୍ଟା', 'மணி', 'గంటలు', 'ಗಂಟೆ', 'മണിക്കൂർ', 'Hours'),
  paid: m('मिले', 'পেয়েছেন', 'ମିଳିଛି', 'கிடைத்தது', 'వచ్చింది', 'ಸಿಕ್ಕಿದ್ದು', 'കിട്ടിയത്', 'Paid'),
  pending: m('बाकी', 'বাকি', 'ବାକି', 'நிலுவை', 'బాకీ', 'ಬಾಕಿ', 'ബാക്കി', 'Pending'),
  advance: m('एडवांस', 'অগ্রিম', 'ଅଗ୍ରୀମ', 'முன்பணம்', 'అడ్వాన్స్', 'ಮುಂಗಡ', 'അഡ്വാൻസ്', 'Advance'),
  name: m('आपका नाम', 'আপনার নাম', 'ଆପଣଙ୍କ ନାମ', 'உங்கள் பெயர்', 'మీ పేరు', 'ನಿಮ್ಮ ಹೆಸರು', 'നിങ്ങളുടെ പേര്', 'Your name'),
  phone: m('फोन (वैकल्पिक)', 'ফোন (ঐচ্ছিক)', 'ଫୋନ୍ (ଇଚ୍ଛାଧୀନ)', 'தொலைபேசி (விருப்பம்)', 'ఫోన్ (ఐచ్ఛికం)', 'ಫೋನ್ (ಐಚ್ಛಿಕ)', 'ഫോൺ (ഓപ്ഷണൽ)', 'Phone (optional)'),
  yes: m('हाँ, यह सच है', 'হ্যাঁ, এটি সত্য', 'ହଁ, ଏହା ସତ', 'ஆம், இது உண்மை', 'అవును, ఇది నిజం', 'ಹೌದು, ಇದು ನಿಜ', 'അതെ, ഇത് സത്യമാണ്', 'Yes, this is true'),
  voice: m('आवाज़ से पुष्टि रिकॉर्ड करें', 'কণ্ঠে নিশ্চিতকরণ রেকর্ড করুন', 'ସ୍ୱରରେ ନିଶ୍ଚିତକରଣ ରେକର୍ଡ କରନ୍ତୁ', 'குரலில் உறுதியைப் பதிவு செய்', 'వాయిస్‌తో ధృవీకరణ రికార్డ్ చేయండి', 'ಧ್ವನಿಯಲ್ಲಿ ದೃಢೀಕರಣ ರೆಕಾರ್ಡ್ ಮಾಡಿ', 'ശബ്ദത്തിൽ സ്ഥിരീകരണം റെക്കോർഡ് ചെയ്യൂ', 'Record a voice confirmation'),
  stop: m('रोकें', 'থামান', 'ବନ୍ଦ କରନ୍ତୁ', 'நிறுத்து', 'ఆపు', 'ನಿಲ್ಲಿಸಿ', 'നിർത്തുക', 'Stop'),
  recorded: m('आवाज़ रिकॉर्ड हो गई', 'কণ্ঠ রেকর্ড হয়েছে', 'ସ୍ୱର ରେକର୍ଡ ହେଲା', 'குரல் பதிவானது', 'వాయిస్ రికార్డ్ అయింది', 'ಧ್ವನಿ ರೆಕಾರ್ಡ್ ಆಯಿತು', 'ശബ്ദം റെക്കോർഡ് ചെയ്തു', 'Voice recorded'),
  discard: m('हटाएँ', 'মুছুন', 'ହଟାନ୍ତୁ', 'நீக்கு', 'తొలగించు', 'ತೆಗೆಯಿರಿ', 'നീക്കുക', 'Remove'),
  say: m('बोलिए: "मैंने इनके साथ यह काम देखा।"', 'বলুন: "আমি ওঁর সঙ্গে এই কাজ দেখেছি।"', 'କୁହନ୍ତୁ: "ମୁଁ ଏହାଙ୍କ ସହ ଏହି କାମ ଦେଖିଛି।"', 'சொல்லுங்கள்: "இவருடன் இந்த வேலையைப் பார்த்தேன்."', 'చెప్పండి: "నేను వీరితో ఈ పని చూశాను."', 'ಹೇಳಿ: "ನಾನು ಇವರೊಂದಿಗೆ ಈ ಕೆಲಸ ನೋಡಿದ್ದೇನೆ."', 'പറയൂ: "ഞാൻ ഇദ്ദേഹത്തോടൊപ്പം ഈ ജോലി കണ്ടു."', 'Say: "I saw this work with them."'),
  thanks: m('धन्यवाद! आपकी पुष्टि दर्ज हो गई।', 'ধন্যবাদ! আপনার নিশ্চিতকরণ নথিভুক্ত হয়েছে।', 'ଧନ୍ୟବାଦ! ଆପଣଙ୍କ ନିଶ୍ଚିତକରଣ ଦର୍ଜ ହେଲା।', 'நன்றி! உங்கள் உறுதி பதிவானது.', 'ధన్యవాదాలు! మీ ధృవీకరణ నమోదైంది.', 'ಧನ್ಯವಾದ! ನಿಮ್ಮ ದೃಢೀಕರಣ ದಾಖಲಾಗಿದೆ.', 'നന്ദി! നിങ്ങളുടെ സ്ഥിരീകരണം രേഖപ്പെടുത്തി.', 'Thank you! Your confirmation is recorded.'),
  bad: m('यह कोड सही नहीं है।', 'এই কোডটি সঠিক নয়।', 'ଏହି କୋଡ୍ ସଠିକ୍ ନୁହେଁ।', 'இந்தக் குறியீடு சரியில்லை.', 'ఈ కోడ్ సరైనది కాదు.', 'ಈ ಕೋಡ್ ಸರಿಯಲ್ಲ.', 'ഈ കോഡ് ശരിയല്ല.', 'This code is not valid.'),
  used: m('इस कोड से पुष्टि हो चुकी है।', 'এই কোড দিয়ে আগেই নিশ্চিত করা হয়েছে।', 'ଏହି କୋଡ୍ ଦ୍ୱାରା ପୂର୍ବରୁ ନିଶ୍ଚିତ ହୋଇଛି।', 'இந்தக் குறியீட்டால் ஏற்கனவே உறுதி செய்யப்பட்டுள்ளது.', 'ఈ కోడ్‌తో ఇప్పటికే ధృవీకరించారు.', 'ಈ ಕೋಡ್‌ನಿಂದ ಈಗಾಗಲೇ ದೃಢೀಕರಿಸಲಾಗಿದೆ.', 'ഈ കോഡ് ഉപയോഗിച്ച് ഇതിനകം സ്ഥിരീകരിച്ചു.', 'This code was already used to confirm.'),
  expired: m('यह कोड पुराना हो गया है।', 'এই কোডের মেয়াদ শেষ।', 'ଏହି କୋଡ୍ ର ମିଆଦ ଶେଷ ହୋଇଛି।', 'இந்தக் குறியீடு காலாவதியானது.', 'ఈ కోడ్ గడువు ముగిసింది.', 'ಈ ಕೋಡ್ ಅವಧಿ ಮುಗಿದಿದೆ.', 'ഈ കോഡിന്റെ കാലാവധി കഴിഞ്ഞു.', 'This code has expired.'),
  need_name: m('कृपया अपना नाम लिखें।', 'অনুগ্রহ করে আপনার নাম লিখুন।', 'ଦୟାକରି ଆପଣଙ୍କ ନାମ ଲେଖନ୍ତୁ।', 'தயவுசெய்து உங்கள் பெயரை எழுதுங்கள்.', 'దయచేసి మీ పేరు రాయండి.', 'ದಯವಿಟ್ಟು ನಿಮ್ಮ ಹೆಸರು ಬರೆಯಿರಿ.', 'ദയവായി നിങ്ങളുടെ പേര് എഴുതൂ.', 'Please write your name.'),
  mic: m('माइक की अनुमति नहीं मिली।', 'মাইকের অনুমতি মেলেনি।', 'ମାଇକ୍ ଅନୁମତି ମିଳିଲା ନାହିଁ।', 'மைக் அனுமதி கிடைக்கவில்லை.', 'మైక్ అనుమతి లభించలేదు.', 'ಮೈಕ್ ಅನುಮತಿ ಸಿಗಲಿಲ್ಲ.', 'മൈക്ക് അനുമതി ലഭിച്ചില്ല.', 'Microphone permission denied.'),
  error: m('कुछ गड़बड़ हुई। फिर कोशिश करें।', 'কিছু ভুল হয়েছে। আবার চেষ্টা করুন।', 'କିଛି ଭୁଲ ହେଲା। ପୁଣି ଚେଷ୍ଟା କରନ୍ତୁ।', 'ஏதோ தவறு நடந்தது. மீண்டும் முயற்சிக்கவும்.', 'ఏదో పొరపాటు జరిగింది. మళ్ళీ ప్రయత్నించండి.', 'ಏನೋ ತಪ್ಪಾಗಿದೆ. ಮತ್ತೆ ಪ್ರಯತ್ನಿಸಿ.', 'എന്തോ പിശക് സംഭവിച്ചു. വീണ്ടും ശ്രമിക്കൂ.', 'Something went wrong. Please try again.'),
  note: m('सिर्फ तभी पुष्टि करें जब आपने इनके साथ यह काम सच में देखा हो। आपका नाम और आवाज़ सुरक्षित रखी जाएगी; फोन नंबर छिपाकर रखा जाता है।', 'শুধু তখনই নিশ্চিত করুন যখন আপনি সত্যিই ওঁর সঙ্গে এই কাজ দেখেছেন। আপনার নাম ও কণ্ঠ সংরক্ষিত থাকবে; ফোন নম্বর আংশিক লুকানো থাকে।', 'ଆପଣ ପ୍ରକୃତରେ ଏହାଙ୍କ ସହ ଏହି କାମ ଦେଖିଥିଲେ ହିଁ ନିଶ୍ଚିତ କରନ୍ତୁ। ଆପଣଙ୍କ ନାମ ଓ ସ୍ୱର ସୁରକ୍ଷିତ ରହିବ; ଫୋନ୍ ନମ୍ବର ଲୁଚାଯାଏ।', 'இவருடன் இந்த வேலையை உண்மையில் பார்த்திருந்தால் மட்டுமே உறுதி செய்யுங்கள். உங்கள் பெயரும் குரலும் பாதுகாக்கப்படும்; தொலைபேசி எண் மறைக்கப்படும்.', 'మీరు నిజంగా వీరితో ఈ పని చూసి ఉంటేనే ధృవీకరించండి. మీ పేరు, గొంతు భద్రంగా ఉంటాయి; ఫోన్ నంబర్ దాచబడుతుంది.', 'ನೀವು ನಿಜವಾಗಿಯೂ ಇವರೊಂದಿಗೆ ಈ ಕೆಲಸ ನೋಡಿದ್ದರೆ ಮಾತ್ರ ದೃಢೀಕರಿಸಿ. ನಿಮ್ಮ ಹೆಸರು, ಧ್ವನಿ ಸುರಕ್ಷಿತ; ಫೋನ್ ಸಂಖ್ಯೆ ಮರೆಮಾಡಲಾಗುತ್ತದೆ.', 'നിങ്ങൾ യഥാർത്ഥത്തിൽ ഇദ്ദേഹത്തോടൊപ്പം ഈ ജോലി കണ്ടെങ്കിൽ മാത്രം സ്ഥിരീകരിക്കൂ. നിങ്ങളുടെ പേരും ശബ്ദവും സുരക്ഷിതമായി സൂക്ഷിക്കും; ഫോൺ നമ്പർ മറച്ചുവയ്ക്കും.', 'Confirm only if you really saw this work with them. Your name and voice are kept safe; your phone number is stored partly hidden.'),
};

const $ = (s) => document.querySelector(s);
const esc = (s) => String(s ?? '').replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
const code = (new URLSearchParams(location.search).get('code') || '').trim().toUpperCase();
let lang = 'hi-IN', info = null, state = 'load', voice = null, rec = null, recording = false, busy = false;
const T = (k, v) => { let s = (S[k] && (S[k][lang] || S[k]['hi-IN'] || S[k]['en-IN'])) || k; for (const x in (v || {})) s = s.replace('{' + x + '}', v[x]); return s; };
const inr = (n) => '₹' + new Intl.NumberFormat('en-IN').format(Number(n) || 0);

function pickLang(preferred) {
  const saved = (() => { try { return localStorage.getItem('hisaab_witness_lang'); } catch (e) { return null; } })();
  const nav = (navigator.language || '').slice(0, 2).toLowerCase();
  const byNav = { hi: 'hi-IN', bn: 'bn-IN', or: 'od-IN', ta: 'ta-IN', te: 'te-IN', kn: 'kn-IN', ml: 'ml-IN', en: 'en-IN', mr: 'mr-IN', gu: 'gu-IN', pa: 'pa-IN', as: 'as-IN' }[nav];
  lang = [saved, preferred, byNav, 'hi-IN'].find((l) => L.includes(l));
}

function render() {
  const root = $('#w-body');
  document.documentElement.lang = lang.slice(0, 2);
  document.title = 'Hisaab — ' + T('title');
  if (state === 'load') { root.innerHTML = '<div class="w-load">…</div>'; return; }
  if (state === 'bad' || state === 'used' || state === 'expired') { root.innerHTML = `<div class="w-msg"><span class="big">${state === 'used' ? 'ℹ️' : '⚠️'}</span>${esc(T(state))}</div>`; return; }
  if (state === 'done') { root.innerHTML = `<div class="w-msg"><span class="big">✅</span>${esc(T('thanks'))}</div>`; return; }
  const e = info.entry || {};
  const row = (k, v) => (v === null || v === undefined || v === '' ? '' : `<div class="w-row"><span>${esc(T(k))}</span><b>${esc(v)}</b></div>`);
  const name = ($('#w-name') || {}).value || '', phone = ($('#w-phone') || {}).value || '';
  root.innerHTML = `<h1>🤝 ${esc(T('title'))}</h1><p>${esc(T('intro', { name: info.worker_first_name || '…' }))}</p>
    <div class="w-card">${row('date', e.work_date)}${row('site', e.site)}${row('contractor', e.contractor)}${row('hours', e.hours)}
    ${Number(e.amount_paid) ? row('paid', inr(e.amount_paid)) : ''}${Number(e.amount_pending) ? row('pending', inr(e.amount_pending)) : ''}${Number(e.advance) ? row('advance', inr(e.advance)) : ''}</div>
    <label class="w-f" for="w-name">${esc(T('name'))}</label><input class="w-in" id="w-name" autocomplete="name" maxlength="80" value="${esc(name)}">
    <label class="w-f" for="w-phone">${esc(T('phone'))}</label><input class="w-in" id="w-phone" type="tel" inputmode="tel" autocomplete="tel" maxlength="20" value="${esc(phone)}">
    <button class="w-btn w-yes" id="w-yes" ${busy ? 'disabled' : ''}>✅ ${esc(T('yes'))}</button>
    <button class="w-btn w-voice${recording ? ' rec' : ''}" id="w-voice" ${busy ? 'disabled' : ''}>${recording ? '⏹ ' + esc(T('stop')) : '🎤 ' + esc(T('voice'))}</button>
    ${recording ? '' : `<p class="w-note">${esc(T('say'))}</p>`}
    ${voice ? `<p class="w-ok">✔ ${esc(T('recorded'))} <button class="w-in" id="w-drop" style="width:auto;min-height:44px;margin-left:8px">${esc(T('discard'))}</button></p>` : ''}
    <p class="w-note" id="w-msg" aria-live="polite"></p><p class="w-note">${esc(T('note'))}</p>`;
  $('#w-yes').onclick = submit; $('#w-voice').onclick = toggleVoice;
  const d = $('#w-drop'); if (d) d.onclick = () => { voice = null; render(); };
}
const say = (msg, err) => { const el = $('#w-msg'); if (el) { el.textContent = msg; el.className = 'w-note ' + (err ? 'w-err' : ''); } };

async function toggleVoice() {
  if (recording) {
    recording = false; const r = await rec.stop(); voice = r && r.blob && r.blob.size > 500 ? r : null; render(); return;
  }
  if (!Recorder.supported()) { say(T('mic'), true); return; }
  rec = new Recorder({ onAuto: () => toggleVoice() });
  try { await rec.start(); recording = true; voice = null; render(); } catch (e) { say(T('mic'), true); }
}

async function submit() {
  if (busy) return;
  if (recording) { recording = false; const r = await rec.stop(); voice = r && r.blob && r.blob.size > 500 ? r : null; }
  const name = ($('#w-name').value || '').trim();
  if (!name) { render(); $('#w-name').focus(); say(T('need_name'), true); return; }
  const phone = ($('#w-phone').value || '').trim();
  busy = true; render(); const n2 = $('#w-name'); if (n2) n2.value = name; const p2 = $('#w-phone'); if (p2) p2.value = phone;
  const fd = new FormData(); fd.append('name', name); if (phone) fd.append('phone', phone);
  if (voice) { fd.append('voice', voice.blob, 'witness.' + voice.ext); const h = await sha256Hex(voice.blob); if (h) fd.append('client_sha256', h); }
  try {
    const res = await fetch(`/api/witness/${encodeURIComponent(code)}/confirm`, { method: 'POST', body: fd });
    if (res.status === 409) state = 'used'; else if (res.status === 410) state = 'expired'; else if (res.status === 404) state = 'bad';
    else if (!res.ok) throw new Error('HTTP ' + res.status);
    else state = 'done';
  } catch (e) { busy = false; render(); say(T('error'), true); return; }
  busy = false; render();
}

async function init() {
  const sel = $('#w-lang');
  sel.innerHTML = LANGS.map(([c, n]) => `<option value="${c}">${n}</option>`).join('');
  pickLang(null); sel.value = lang;
  sel.onchange = () => { lang = sel.value; try { localStorage.setItem('hisaab_witness_lang', lang); } catch (e) { /* ignore */ } render(); };
  render();
  if (!/^[A-Z0-9]{6}$/.test(code)) { state = 'bad'; render(); return; }
  try {
    const res = await fetch(`/api/witness/${encodeURIComponent(code)}`);
    if (!res.ok) { state = res.status === 404 ? 'bad' : 'bad'; render(); return; }
    info = await res.json();
    pickLang(info.lang || info.worker_language); sel.value = lang;
    state = info.confirmed ? 'used' : info.expired ? 'expired' : 'ask';
  } catch (e) { state = 'bad'; }
  render();
}
init();
