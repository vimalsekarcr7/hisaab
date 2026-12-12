// voicenav: control EVERY button of the app by voice (screens are opened by the server: backend/app/voicenav.py).
//
//   "पैसे मिले दबाओ" / "press got paid" / a bare label        -> press the matching visible button, instantly
//   "पहला" / "दूसरा" / "first"                                 -> pick from the numbered list after "कौन सा?"
//   "वापस / ऊपर / नीचे / आगे / बंद करो / छुपाओ"                -> back, scroll, next, close, quick exit
//   "नाम में रमेश लिखो" / "type Ramesh in name"               -> dictate into a labelled field
//
// Runs BEFORE the server round trip; if nothing matches, the utterance goes on to the normal voice agent unchanged.
// Safety (docs/dev/VOICENAV.md): PIN pads, password fields and the calculator cover are never pressed or filled by
// voice; delete / revoke / send / submit style buttons ask "पक्का?" first; discreet mode never reads labels aloud.
// The matching logic below the "pure core" line has no DOM access, so scripts/voicenav_frontend_test.mjs runs it in Node.
import { STRINGS, EXAMPLES } from './voicenav-strings.js';

/* ======================================================================= pure core */

// "5" in Devanagari / Bengali / Odia / Tamil / Telugu / Kannada / Malayalam / Gujarati / Gurmukhi digits -> ASCII
const DIGIT_BASES = [0x966, 0x9e6, 0xb66, 0xbe6, 0xc66, 0xce6, 0xd66, 0xae6, 0xa66];
function asciiDigits(s) {
  return s.replace(/[०-९০-৯୦-୯௦-௯౦-౯೦-೯൦-൯૦-૯੦-੯]/g, (c) => {
    const cp = c.codePointAt(0);
    for (const b of DIGIT_BASES) if (cp >= b && cp < b + 10) return String(cp - b);
    return c;
  });
}

/** Lower-case, NFKC, nukta dropped, digits ASCII, everything but letters / marks / digits -> space. Emoji vanish. */
export function norm(s) {
  let t = asciiDigits(String(s == null ? '' : s).normalize('NFKC').toLowerCase()).replace(/़/g, '');
  t = t.replace(/[^\p{L}\p{M}\p{N}]+/gu, ' ');
  return t.trim().replace(/\s+/g, ' ');
}
export const tokens = (s) => norm(s).split(' ').filter(Boolean);

const DEV = {
  'अ': '', 'आ': '', 'इ': '', 'ई': '', 'उ': '', 'ऊ': '', 'ए': '', 'ऐ': '', 'ओ': '', 'औ': '', 'ऑ': '', 'ऋ': 'r',
  'क': 'k', 'ख': 'k', 'ग': 'g', 'घ': 'g', 'ङ': 'n', 'च': 'c', 'छ': 'c', 'ज': 'j', 'झ': 'j', 'ञ': 'n',
  'ट': 't', 'ठ': 't', 'ड': 'd', 'ढ': 'd', 'ण': 'n', 'त': 't', 'थ': 't', 'द': 'd', 'ध': 'd', 'न': 'n',
  'प': 'p', 'फ': 'p', 'ब': 'b', 'भ': 'b', 'म': 'm', 'य': '', 'र': 'r', 'ल': 'l', 'व': 'v', 'श': 's', 'ष': 's',
  'स': 's', 'ह': '', 'ळ': 'l', 'ं': 'n', 'ँ': 'n', 'ः': '',
};
/** Consonant skeleton: "पैसे मिले" and "paise mile" both become "psml": tolerant of romanised Hindi spellings. */
export function skel(s) {
  let t = norm(s);
  if (!t) return '';
  let out = '';
  for (const ch of t) out += (ch in DEV) ? DEV[ch] : ch;
  out = out.replace(/ph|f/g, 'p').replace(/bh/g, 'b').replace(/kh/g, 'k').replace(/gh/g, 'g').replace(/chh|ch/g, 'c')
    .replace(/sh/g, 's').replace(/th/g, 't').replace(/dh/g, 'd').replace(/w/g, 'v').replace(/z/g, 'j').replace(/q/g, 'k')
    .replace(/x/g, 'ks');
  out = out.replace(/[aeiouyhा-्ऀ-ःॢॣ ]/g, '');   // vowels, matras, h, spaces
  return out.replace(/(.)\1+/g, '$1');
}

const lev1 = (a, b) => {                                       // edit distance <= 1 ?
  if (a === b) return true;
  if (Math.abs(a.length - b.length) > 1) return false;
  let i = 0, j = 0, d = 0;
  while (i < a.length && j < b.length) {
    if (a[i] === b[j]) { i++; j++; continue; }
    if (++d > 1) return false;
    if (a.length > b.length) i++; else if (b.length > a.length) j++; else { i++; j++; }
  }
  return d + (a.length - i) + (b.length - j) <= 1;
};
/** How well two WORDS match, 0..1. */
export function tokScore(a, b) {
  if (a === b) return 1;
  const m = Math.min(a.length, b.length);
  if (m >= 3) {
    let k = 0; while (k < m && a[k] === b[k]) k++;
    if (k >= Math.max(3, m - 1) && Math.abs(a.length - b.length) <= 3) return 0.88;   // suffixed form
  }
  if (m >= 5 && lev1(a, b)) return 0.85;
  const sa = skel(a), sb = skel(b);
  if (sa && sa === sb && sa.length >= 2 && m >= 3) return 0.82;                       // romanised vs native script
  return 0;
}

// words that say HOW to find the button, not WHICH button
const LABEL_STOP = new Set(['button', 'buttons', 'बटन', 'बटन', 'को', 'पर', 'on', 'the', 'a', 'an', 'my', 'का', 'की', 'के', 'वाला', 'वाली',
  'वाले', 'wala', 'wali', 'ko', 'par', 'pe', 'ka', 'ki', 'ke', 'please', 'pls', 'kripya', 'कृपया', 'जी', 'ji', 'करो', 'karo', 'kro',
  'kar', 'करें', 'कीजिए', 'करिए', 'do', 'दो', 'now', 'अब', 'ab', 'to', 'for', 'this', 'that', 'वो', 'ये', 'यह', 'वह', 'option', 'विकल्प',
  'icon', 'आइकन', 'tab', 'link', 'लिंक', 'बटन', 'दबा', 'मुझे', 'mujhe', 'me', 'i', 'want', 'चाहिए', 'chahiye', 'चाहता', 'hoon', 'हूँ']);
const PRESS_WORDS = new Set(['press', 'tap', 'click', 'choose', 'select', 'push', 'hit', 'touch', 'dabao', 'dabaiye', 'dabaye', 'daba', 'dabana',
  'chuno', 'chuniye', 'chunna', 'chunein', 'click', 'klik', 'tapkaro']);
const PRESS_STEMS = ['दबा', 'क्लिक', 'क्लीक', 'टैप', 'टेप', 'चुन', 'सेलेक्ट', 'सिलेक्ट', 'छू', 'চাপ', 'ক্লিক', 'বাছ', 'ଦବା', 'ବାଛ',
  'அழுத்', 'தட்ட', 'கிளிக்', 'தேர்ந்', 'నొక్క', 'క్లిక్', 'ఎంచుకో', 'ಒತ್ತ', 'ಕ್ಲಿಕ್', 'ಆಯ್ಕೆ', 'അമർത്ത', 'ക്ലിക്ക്', 'തിരഞ്ഞെടു',
  'दाब', 'નિવડ', 'દબાવ', 'ਦਬਾ', 'ਚੁਣ', 'টিপ', 'বাচনি'];
const isPressTok = (t) => PRESS_WORDS.has(t) || PRESS_STEMS.some((s) => t.startsWith(s));

const W = (s) => new Set(s.split(' '));
const NAV_FILLER = W('go to the please pls kripya कृपया करो karo kro kar करें करिए कीजिए ji जी जाओ jao jaao जाइए जाना चलो a bit little thoda थोड़ा zara ज़रा जरा और aur page पेज screen स्क्रीन ko को par पर se से ab अब');
const BACK_WORDS = W('back वापस वापिस wapas vapas पीछे peeche pichhe पिछला पिछली previous return ফিরে পিছনে পেছনে ପଛକୁ பின்னால் திரும்பு వెనక్కి ಹಿಂದೆ പിന്നോട്ട് मागे પાછા ਵਾਪਸ ਪਿੱਛੇ উভতি');
const HOME_WORDS = W('home होम ghar घर main मुख्य মূল হোম ହୋମ முகப்பு హోమ్ ಮುಖಪುಟ ഹോം');
const UP_WORDS = W('up upar ऊपर ऊपरी top शुरू ଉପରକୁ মেলে மேலே పైకి ಮೇಲೆ മുകളിൽ वर ઉપર ਉੱਪਰ ওপৰলৈ');
const DOWN_WORDS = W('down neeche niche नीचे bottom নিচে ତଳକୁ கீழே కిందికి ಕೆಳಗೆ താഴെ खाली નીચે ਹੇਠਾਂ তললৈ');
const SCROLL_WORDS = W('scroll स्क्रॉल');
const NEXT_WORDS = W('next aage aagey agla agle आगे अगला अगली बढ़ो badho बढ़ें forward proceed continue जारी jaari আগে ଆଗକୁ அடுத்து తరువాత ಮುಂದೆ അടുത്തത് पुढे આગળ ਅੱਗੇ আগলৈ');
const CLOSE_WORDS = W('close dismiss band बंद बन्द bandh বন্ধ ବନ୍ଦ மூடு மூடுங்கள் మూసివేయి ಮುಚ್ಚಿ അടയ്ക്കൂ बंद। બંધ ਬੰਦ বন্ধ');
const HIDE_WORDS = W('hide छुपाओ छिपाओ छुपा छिपा chhupao chupao quick exit chhupa');

const ORDINALS = {
  1: W('first pehla pahla पहला पहली पहले एक ek one 1 প্রথম ପ୍ରଥମ முதல் మొదటి ಮೊದಲ ആദ്യ पहिला પહેલું ਪਹਿਲਾ প্ৰথম'),
  2: W('second doosra dusra दूसरा दूसरी दूसरे दो do two 2 দ্বিতীয় ଦ୍ୱିତୀୟ இரண்டாவது రెండవ ಎರಡನೇ രണ്ടാമത്തെ दुसरा બીજું ਦੂਜਾ দ্বিতীয়'),
  3: W('third teesra tisra तीसरा तीसरी तीसरे तीन teen three 3 তৃতীয় ତୃତୀୟ மூன்றாவது మూడవ ಮೂರನೇ മൂന്നാമത്തെ तिसरा ત્રીજું ਤੀਜਾ'),
  4: W('fourth chautha चौथा चौथी चौथे चार chaar four 4 চতুর্থ ଚତୁର୍ଥ நான்காவது నాల్గవ ನಾಲ್ಕನೇ നാലാമത്തെ चौथा ચોથું ਚੌਥਾ'),
  5: W('fifth paanchva panchva पाँचवाँ पाँचवा पांचवां पाँच पांच paanch five 5 পঞ্চম ପଞ୍ଚମ ஐந்தாவது ఐదవ ಐದನೇ അഞ്ചാമത്തെ'),
};
const WEAK_ORD = new Set(['एक', 'ek', 'one', 'दो', 'do', 'two', 'तीन', 'teen', 'three', 'चार', 'chaar', 'four', 'पाँच', 'पांच', 'paanch', 'five']);
const ORD_FILLER = W('वाला वाली वाले wala wali the one option विकल्प number नंबर no num नम्बर select press tap choose click चुनो दबाओ करो please जी ji वो वाला number');

/** "पहला / दूसरा / 2 / second / number 3" -> 1..5, else 0. strict = no bare number words ("दो" could mean "give"). */
export function ordinalOf(text, strict = false) {
  const t = tokens(text).filter((x) => !ORD_FILLER.has(x) && !isPressTok(x));
  if (t.length !== 1) return 0;
  for (const [n, set] of Object.entries(ORDINALS)) {
    if (set.has(t[0])) { if (strict && (WEAK_ORD.has(t[0]) || /^\d$/.test(t[0]))) return 0; return Number(n); }
  }
  return 0;
}

const allIn = (toks, ...sets) => toks.length > 0 && toks.every((t) => sets.some((s) => s.has(t)));
const YES_W = W('yes yeah yep ok okay haan han haa ha हाँ हां हा हांजी जी ठीक सही बिल्कुल bilkul theek sahi করো হ্যাঁ ହଁ ஆம் అవును ಹೌದು അതെ हो હા ਹਾਂ হয়');
const NO_W = W('no nahi nahin nope na नहीं नही ना cancel रहने रुको ruko mat मत না ନା இல்லை కాదు ಇಲ್ಲ അല്ല नको ના ਨਹੀਂ নহয়');
export function yesNo(text) {
  const t = tokens(text).filter((x) => !NAV_FILLER.has(x) && !LABEL_STOP.has(x) || YES_W.has(x) || NO_W.has(x));
  if (!t.length || t.length > 3) return null;
  const y = t.some((x) => YES_W.has(x)), n = t.some((x) => NO_W.has(x));
  if (y && !n && t.every((x) => YES_W.has(x) || x === 'ji' || x === 'जी')) return 'yes';
  if (n && !y && t.every((x) => NO_W.has(x) || x === 'ji' || x === 'जी' || x === 'दबाओ')) return 'no';
  return null;
}

const TYPE_EN = /^(?:please\s+)?(?:type|write|enter|put|fill(?:\s+in)?|dictate|input)\s+(.+?)\s+(?:in|into|on|inside|for|to)\s+(?:the\s+|my\s+)?(.+?)(?:\s+(?:field|box|input|column))?\s*[.!?]*$/i;
const TYPE_HI = /^(.+?)\s+(?:में|मे|mein|me|पर|par)\s+(.+?)\s+(?:लिखो|लिखिए|लिखें|लिख\s*दो|लिख\s*दीजिए|भरो|भरिए|भरें|डालो|डालिए|डालें|दर्ज\s*करो|likho|likhiye|likhna|bharo|daalo|dalo|dalna)\s*[.!?।]*$/i;
const TYPE_HI2 = /^(?:लिखो|likho|type)\s+(.+?)\s+(?:में|मे|mein|me)\s+(.+?)\s*[.!?।]*$/i;
/** dictation request -> {field, value} | null */
export function parseType(text) {
  const raw = String(text || '').trim();
  let m = raw.match(TYPE_EN);
  if (m) return { value: m[1].trim(), field: m[2].trim() };
  m = raw.match(TYPE_HI);
  if (m) return { field: m[1].trim(), value: m[2].trim() };
  m = raw.match(TYPE_HI2);
  if (m) return { value: m[1].trim(), field: m[2].trim() };
  return null;
}

/**
 * What did the worker ask for? -> one of
 *   {type:'yes'|'no'} {type:'ordinal', n} {type:'back'|'home'|'next'|'close'|'hide'}
 *   {type:'scroll', dir:'up'|'down'} {type:'type', field, value} {type:'press', label} {type:'bare', label} | null
 */
export function parseCommand(text, opts = {}) {
  const raw = String(text || '').trim();
  const toks = tokens(raw);
  if (!toks.length || toks.length > 14) return null;
  const yn = opts.confirming ? yesNo(raw) : null;
  if (yn) return { type: yn };
  const ord = ordinalOf(raw, !opts.picking);
  if (ord) return { type: 'ordinal', n: ord };
  const core = toks.filter((t) => !NAV_FILLER.has(t));
  if (core.length && core.length <= 3) {
    const noverb = core.filter((t) => !isPressTok(t));
    if (allIn(core, BACK_WORDS)) return { type: 'back' };
    if (allIn(noverb, HOME_WORDS) && noverb.length) return { type: 'home' };
    if (allIn(core, HIDE_WORDS)) return { type: 'hide' };
    if (allIn(core, CLOSE_WORDS)) return { type: 'close' };
    if (allIn(core, NEXT_WORDS)) return { type: 'next' };
    if (allIn(core, UP_WORDS, SCROLL_WORDS) && core.some((t) => UP_WORDS.has(t))) return { type: 'scroll', dir: 'up' };
    if (allIn(core, DOWN_WORDS, SCROLL_WORDS) && core.some((t) => DOWN_WORDS.has(t))) return { type: 'scroll', dir: 'down' };
  }
  const ty = parseType(raw);
  if (ty && ty.value && ty.field) return { type: 'type', ...ty };
  // press / tap / click / "दबाओ" / "चुनो": the label is whatever else was said
  if (toks.some(isPressTok)) {
    const label = toks.filter((t) => !isPressTok(t) && !LABEL_STOP.has(t)).join(' ');
    if (label) return { type: 'press', label };
    return null;
  }
  // a bare label (up to 5 words)
  const bare = toks.filter((t) => !LABEL_STOP.has(t)).join(' ');
  if (bare && toks.length <= 5) return { type: 'bare', label: bare };
  return null;
}

/** 0..1: how well a button's text answers what was asked. */
export function labelScore(query, label) {
  const nq = norm(query), nl = norm(label);
  if (!nq || !nl) return 0;
  if (nq === nl) return 1;
  const tq = nq.split(' ').filter((t) => !LABEL_STOP.has(t));
  const tl = nl.split(' ');
  if (!tq.length) return 0;
  const used = new Set();
  let sum = 0, hit = 0;
  for (const q of tq) {
    let best = 0, bi = -1;
    tl.forEach((l, i) => { if (used.has(i)) return; const s = tokScore(q, l); if (s > best) { best = s; bi = i; } });
    if (bi >= 0) { used.add(bi); sum += best; hit++; }
  }
  const coverage = sum / tq.length;
  if (hit < tq.length) {                                       // some word of the request is missing from the label
    return nq.length >= 4 && nl.includes(nq) ? 0.78 : coverage * 0.55;
  }
  const precision = hit / tl.length;
  return Math.min(0.99, coverage * 0.78 + precision * 0.22);
}

export const MIN_SCORE = 0.7;
/**
 * Choose among candidates [{labels:[…], …}]. -> {kind:'none'} | {kind:'one', item} | {kind:'many', items:[2..5]}
 * Ties (within 0.08 of the best) are ambiguous; a single exact (1.0) match always wins.
 */
export function pickBest(query, cands, minScore = MIN_SCORE) {
  const scored = cands.map((c) => ({ c, s: Math.max(0, ...(c.labels || [c.label]).map((l) => labelScore(query, l))) }))
    .filter((x) => x.s >= minScore).sort((a, b) => b.s - a.s);
  if (!scored.length) return { kind: 'none' };
  const top = scored[0].s;
  const exact = scored.filter((x) => x.s >= 0.995);
  if (exact.length === 1) return { kind: 'one', item: exact[0].c };
  const tied = scored.filter((x) => x.s >= top - 0.08);
  if (tied.length === 1) return { kind: 'one', item: tied[0].c };
  return { kind: 'many', items: tied.slice(0, 5).map((x) => x.c) };
}

// ---- safety classification (pure, so the Node test can exercise it) ----
const CONFIRM_ACTION = /(delete|remove|revoke|stop|withdraw|erase|wipe|reset|unlink|unshare|forget|-del$|-del-|send|submit|confirm|commit|called|share|hand|agree|home-cb-cancel|help-cancel|acc-switch-out|id-lock)/i;
const SAFE_ACTION = /^(stop-rec|va-stop|id-delete-no|id-hear-|speak-|st-sent|ev-cap-mic|ch-mic|lg-mic|gg-mic|wf-mic|claim-rec)/i;
const CONFIRM_LABEL = /(delete|remove|revoke|erase|wipe|withdraw|unlink|stop access|cancel (?:the |my )?(?:request|callback|help)|send|submit|confirm|mark (?:as )?called|मिटा|हटा|डिलीट|रद्द करें अनुरोध|भेज|जमा|पक्का|बंद करें पहुँच|पहुँच बंद|फ़ोन कर दिया|फोन कर दिया)/i;
/**
 * d = {label, action, cls, type, deny (inside PIN pad / calculator cover / password form), allow, voice, confirmAttr}
 * -> 'deny' | 'confirm' | 'ok'
 */
export function classify(d) {
  if (!d) return 'deny';
  if (d.voice === 'no' || d.deny || d.type === 'password') return 'deny';
  if (d.voice === 'yes' || d.allow) return 'ok';
  if (d.confirmAttr || /\b(btn-red|id-danger|danger)\b/.test(d.cls || '')) return 'confirm';
  const act = d.action || '';
  if (SAFE_ACTION.test(act)) return 'ok';
  if (CONFIRM_ACTION.test(act)) return 'confirm';
  if (CONFIRM_LABEL.test(String(d.label || '').toLowerCase())) return 'confirm';
  return 'ok';
}
/** a field that must never be dictated into */
export function isSecretField(d) {
  const lab = norm(`${d.label || ''} ${d.name || ''} ${d.id || ''}`);
  return d.type === 'password' || !!d.deny || /(^| )(pin|पिन|password|पासवर्ड|passcode|otp|ओटीपी|duress)( |$)/.test(lab) || /\bsp p[12]\b/.test(lab);
}

export const core = { norm, tokens, skel, tokScore, ordinalOf, parseType, parseCommand, labelScore, pickBest, classify, isSecretField, yesNo };

/* ======================================================================= DOM wiring */

const DENY_SEL = '#id-pad, #id-cover, .va-kp, #sp-form, input[type=password], [data-action="id-key"], [data-voice="no"], .id-keys';
const ALLOW_SEL = '#id-qx, [data-voice="yes"]';
const CONFIRM_SEL = '.btn-red, .id-danger, [data-confirm], [data-voice-confirm], .wf-qbtn.red';
const CLICKABLE = 'button, a[href], [data-action], [role=button], [role=tab], [role=menuitem], summary, input[type=checkbox], input[type=radio], input[type=submit], input[type=button], label.chip, .chip';
const OUTSIDE = '#va-sheet, #va-orb, #va-hint, #toast, .vn-badge';
const FIELD_SEL = 'input:not([type=hidden]):not([type=checkbox]):not([type=radio]):not([type=file]):not([type=button]):not([type=submit]), textarea';

export function register(app) {
  const { state, T } = app;
  app.addStrings(STRINGS);
  const S = { hist: [], pick: null, confirm: null, timer: 0, badges: [] };

  /* ---------- small helpers ---------- */
  const discreet = () => { try { return !!(app.identity && app.identity.isDiscreet && app.identity.isDiscreet()); } catch (e) { return false; } };
  const root = () => document.getElementById('screen');
  const isVisible = (el) => {
    if (!el || !el.isConnected || el.closest('[hidden], [aria-hidden="true"]')) return false;
    const r = el.getBoundingClientRect();
    if (r.width < 4 || r.height < 4) return false;
    const cs = getComputedStyle(el);
    return cs.visibility !== 'hidden' && cs.display !== 'none' && Number(cs.opacity) > 0.05;
  };
  const textOf = (el) => (el.innerText || el.textContent || '').replace(/\s+/g, ' ').trim();
  const labelsOf = (el) => {
    const out = [];
    const push = (s) => { s = (s || '').replace(/\s+/g, ' ').trim(); if (s && !out.includes(s)) out.push(s.slice(0, 120)); };
    push(el.getAttribute('aria-label'));
    if (el.matches('input[type=checkbox], input[type=radio]')) {
      const lab = el.closest('label') || (el.id && document.querySelector(`label[for="${CSS.escape(el.id)}"]`));
      push(lab ? textOf(lab) : ''); push(el.nextElementSibling ? textOf(el.nextElementSibling) : '');
    } else if (el.matches('input[type=submit], input[type=button]')) push(el.value);
    else {
      const t = textOf(el); push(t);
      const first = (el.innerText || '').split('\n').map((x) => x.trim()).filter(Boolean)[0];
      push(first);
      const imgAlt = el.querySelector('img[alt]'); if (imgAlt) push(imgAlt.alt);
    }
    push(el.getAttribute('title'));
    return out.filter((l) => norm(l));
  };
  const describe = (el) => {
    const labels = labelsOf(el);
    return {
      el, labels, label: labels[0] || '', action: el.dataset ? (el.dataset.action || '') : '', cls: el.className && el.className.baseVal === undefined ? String(el.className) : '',
      type: el.type || '', deny: !!el.closest(DENY_SEL), allow: !!el.closest(ALLOW_SEL), voice: (() => { const v = el.closest('[data-voice]'); return v ? v.dataset.voice : ''; })(),
      confirmAttr: !!el.closest(CONFIRM_SEL) || el.hasAttribute('data-confirm'), id: el.id || '', name: el.getAttribute('name') || '',
    };
  };
  // the part of the page the worker can reach right now: an open dialog / pad, else the whole page minus the assistant itself
  const activeRoot = () => {
    const dlg = [...document.querySelectorAll('#id-pad, .va-kp, [role=dialog][aria-modal=true], dialog[open]')].filter((d) => !d.closest('#va-sheet') && isVisible(d)).pop();
    return dlg || document.body;
  };
  function targets() {
    const r = activeRoot();
    let els = [...r.querySelectorAll(CLICKABLE)];
    if (r === document.body) els.push(...[...document.querySelectorAll('#id-qx')].filter((e) => !els.includes(e)));
    els = els.filter((e) => !e.matches(OUTSIDE) && !e.closest(OUTSIDE) && !e.disabled && e.getAttribute('aria-disabled') !== 'true' && isVisible(e));
    // a wrapper and the button inside it with the same words: keep the inner one
    els = els.filter((e) => !els.some((o) => o !== e && e.contains(o) && norm(labelsOf(o)[0]) === norm(labelsOf(e)[0])));
    return els.map(describe).filter((d) => d.labels.length);
  }
  const hasDeniedVisible = () => [...document.querySelectorAll('#id-pad, #id-cover, .va-kp, #sp-form')].some(isVisible);

  function clearBadges() { S.badges.forEach((b) => b.remove()); S.badges = []; }
  function badge(el, n) {
    const r = el.getBoundingClientRect();
    const b = document.createElement('div');
    b.className = 'vn-badge'; b.textContent = String(n);
    b.style.left = Math.max(2, Math.min(window.innerWidth - 30, r.left)) + 'px'; b.style.top = Math.max(2, r.top - 4) + 'px';
    document.body.appendChild(b); S.badges.push(b);
  }
  function flash(el) {
    el.classList.add('vn-hit'); setTimeout(() => el.classList.remove('vn-hit'), 900);
    try { el.scrollIntoView({ block: 'center', behavior: 'smooth' }); } catch (e) { /* ignore */ }
  }
  const click = (el) => {
    flash(el);
    if (el.matches('input[type=checkbox], input[type=radio]')) { el.click(); return; }
    el.click();
  };
  const say = (key, vars) => T(key, vars);
  const clip = (s) => String(s || '').replace(/[^\p{L}\p{M}\p{N}\s&.,'’-]+/gu, ' ').replace(/\s+/g, ' ').trim().slice(0, 40);   // no emoji in what is shown / spoken
  const reply = (text, extra) => ({ reply: text, ...extra });

  function resetPending() { S.pick = null; S.confirm = null; clearTimeout(S.timer); clearBadges(); }
  function armPending() { clearTimeout(S.timer); S.timer = setTimeout(resetPending, 25000); }

  /* ---------- actions ---------- */
  function doPress(d) {
    const verdict = classify(d);
    if (verdict === 'deny') return reply(say('vn_pin'));
    if (verdict === 'confirm') {
      S.confirm = d; armPending();
      return reply(discreet() ? say('vn_sure') : `${say('vn_sure')} (${clip(d.label)})`, { keepOpen: true });
    }
    click(d.el);
    return reply(discreet() ? say('vn_done') : say('vn_pressed', { label: clip(d.label) }), { close: true });
  }
  function offerList(items) {
    S.pick = items; armPending(); clearBadges();
    items.forEach((d, i) => badge(d.el, i + 1));
    if (discreet()) return reply(say('vn_which_quiet'), { keepOpen: true });
    return reply(`${say('vn_which')} ${items.map((d, i) => `${i + 1}. ${clip(d.label)}`).join('  ')}`, { keepOpen: true });
  }
  function fromList(n) {
    const d = S.pick && S.pick[n - 1];
    resetPending();
    return d && d.el.isConnected ? doPress(d) : null;
  }

  function goBack() {
    const r = activeRoot();
    if (r !== document.body) {                                        // a dialog is open: back = close it
      const x = closeOverlay();
      if (x) return reply(say('vn_done'), { close: true });
    }
    const back = targets().find((d) => /back|वापस|पीछे|←|‹|⬅/i.test(`${d.action} ${d.label}`) && classify(d) !== 'deny' && !/^nav$/.test(d.action));
    if (back) { click(back.el); return reply(say('vn_done'), { close: true }); }
    const prev = S.hist.length > 1 ? S.hist[S.hist.length - 2] : 'home';
    S.hist.pop();
    app.go(prev && app.screens[prev] ? prev : 'home');
    return reply(say('vn_done'), { close: true });
  }
  function closeOverlay() {
    const kp = document.querySelector('.va-kp');
    if (kp && isVisible(kp)) { const x = kp.querySelector('[data-kp=close]'); if (x) { x.click(); return true; } }
    const pad = document.getElementById('id-pad');
    if (pad && isVisible(pad)) { const c = pad.querySelector('[data-action=id-pad-cancel]'); if (c) { c.click(); return true; } return false; }   // a lock screen cannot be closed
    const dlg = [...document.querySelectorAll('[role=dialog]:not(#va-sheet), dialog[open], .modal, .sheet')].filter((d) => !d.closest('#va-sheet') && isVisible(d)).pop();
    if (dlg) {
      const x = [...dlg.querySelectorAll('button, [data-action]')].find((b) => /close|cancel|✕|×|बंद|रद्द|back/i.test(`${b.dataset.action || ''} ${textOf(b)} ${b.getAttribute('aria-label') || ''}`));
      if (x) { x.click(); return true; }
    }
    const det = [...document.querySelectorAll('#screen details[open]')].pop();
    if (det) { det.open = false; return true; }
    return false;
  }
  function scroll(dir) {
    const sc = root() || document.scrollingElement;
    const by = Math.round((sc.clientHeight || window.innerHeight) * 0.8) * (dir === 'up' ? -1 : 1);
    sc.scrollBy({ top: by, behavior: 'smooth' });
    if (window.scrollBy) window.scrollBy({ top: by, behavior: 'smooth' });
    return reply(say('vn_done'), { close: true });
  }
  function goNext() {
    const nx = targets().find((d) => (/(^|-)next$|-next-|continue/i.test(d.action) || NEXT_WORDS.has(norm(d.label).split(' ')[0]) || /^(→|›|»)/.test(d.label)) && classify(d) !== 'deny');
    if (!nx) return null;
    return doPress(nx);
  }
  function quickExit() {
    const q = document.getElementById('id-qx');
    if (!q || q.hidden || !isVisible(q)) return null;
    q.click();
    return reply(say('vn_hidden'), { close: true });
  }
  function typeInto(field, value) {
    const ql = norm(field);
    if (/(^| )(pin|पिन|password|पासवर्ड|passcode|otp)( |$)/.test(ql)) return reply(say('vn_pin'));
    const r = activeRoot();
    const fields = [...r.querySelectorAll(FIELD_SEL + ', select')].filter((e) => !e.closest(OUTSIDE) && !e.disabled && !e.readOnly && isVisible(e));
    const info = fields.map((el) => {
      const labels = [];
      const lab = (el.id && document.querySelector(`label[for="${CSS.escape(el.id)}"]`)) || el.closest('label');
      if (lab) labels.push(textOf(lab));
      ['aria-label', 'placeholder', 'title', 'name'].forEach((a) => { const v = el.getAttribute(a); if (v) labels.push(v); });
      const prev = el.previousElementSibling; if (prev && /^(LABEL|SPAN|DIV|P)$/.test(prev.tagName) && textOf(prev).length < 60) labels.push(textOf(prev));
      labels.push(el.id.replace(/[-_]/g, ' '));
      return { el, labels: labels.filter((l) => norm(l)), label: labels[0] || '', type: el.type || '', id: el.id, name: el.getAttribute('name') || '', deny: !!el.closest(DENY_SEL) };
    }).filter((f) => f.labels.length);
    const best = pickBest(field, info, 0.62);
    if (best.kind === 'none' || best.kind === 'many') {
      const secret = info.find((f) => isSecretField(f) && f.labels.some((l) => labelScore(field, l) >= 0.62));
      return secret ? reply(say('vn_pin')) : null;
    }
    const f = best.item;
    if (isSecretField(f)) return reply(say('vn_pin'));
    let v = value.trim();
    if (f.el.type === 'number' || f.el.inputMode === 'numeric') v = asciiDigits(v).replace(/[^\d.]/g, '');
    if (f.el.tagName === 'SELECT') {
      const o = [...f.el.options].find((op) => labelScore(v, op.text) >= 0.8 || op.value === v);
      if (!o) return null;
      f.el.value = o.value;
    } else f.el.value = v;
    f.el.dispatchEvent(new Event('input', { bubbles: true })); f.el.dispatchEvent(new Event('change', { bubbles: true }));
    flash(f.el);
    return reply(discreet() ? say('vn_typed_quiet') : say('vn_typed', { field: clip(f.label) }), { close: true });
  }

  /* ---------- main entry: called by the voice sheet for every recognised utterance ---------- */
  function tryText(text, ctx = {}) {
    try { return handle(text, ctx); } catch (e) { console.error('voicenav', e); return null; }
  }
  function handle(text, ctx) {
    if (!state.worker) return null;
    const cmd = parseCommand(text, { confirming: !!S.confirm, picking: !!S.pick });
    if (S.confirm) {                                                    // "पक्का?" is open
      const c = S.confirm;
      if (cmd && cmd.type === 'yes') { resetPending(); if (c.el.isConnected) { click(c.el); return reply(discreet() ? say('vn_done') : say('vn_pressed', { label: clip(c.label) }), { close: true }); } return null; }
      if (cmd && cmd.type === 'no') { resetPending(); return reply(say('vn_cancelled'), { close: true }); }
      resetPending();                                                    // anything else drops it and is handled normally
    }
    if (!cmd) { if (S.pick) resetPending(); return null; }
    // the agent is waiting for an answer ("कितने पैसे मिले?"): bare words, numbers and "close" belong to it
    if (ctx.awaiting && !S.pick && ['bare', 'ordinal', 'close', 'yes', 'no'].includes(cmd.type)) return null;
    if (cmd.type === 'ordinal') {
      if (S.pick) return fromList(cmd.n);
      return null;                                                      // without a list "पहला" is left to the agent
    }
    if (S.pick && !['press', 'bare'].includes(cmd.type)) resetPending();
    switch (cmd.type) {
      case 'back': return goBack();
      case 'home': app.go('home'); return reply(say('vn_done'), { close: true });
      case 'scroll': return scroll(cmd.dir);
      case 'next': return goNext();
      case 'hide': return quickExit();
      case 'close': return closeOverlay() ? reply(say('vn_done'), { close: true }) : null;
      case 'type': return typeInto(cmd.field, cmd.value);
      case 'press': case 'bare': {
        const all = targets();
        const isBare = cmd.type === 'bare';
        const res = pickBest(cmd.label, all, isBare ? 0.85 : MIN_SCORE);
        if (res.kind === 'none') {
          if (!isBare && hasDeniedVisible() && all.some((d) => d.deny && d.labels.some((l) => labelScore(cmd.label, l) >= 0.9))) return reply(say('vn_pin'));
          return null;                                                  // nothing matches: the normal voice agent takes it
        }
        if (res.kind === 'one') {
          if (isBare && classify(res.item) === 'deny' && hasDeniedVisible() && /^\d+$/.test(norm(cmd.label))) return reply(say('vn_pin'));   // a digit on a PIN pad
          if (isBare && classify(res.item) !== 'ok') return null;       // a bare word never presses a risky button
          if (isBare && /^(nav|lang)$/.test(res.item.action) && cmd.label.length < 3) return null;
          return doPress(res.item);
        }
        if (isBare) return null;                                         // ambiguous bare words go to the agent
        return offerList(res.items);
      }
      default: return null;
    }
  }

  app.voicenav = {
    tryText, active: () => true, core, discreet,
    examples: (lang) => EXAMPLES[lang] || EXAMPLES['hi-IN'],
    reset: resetPending,
  };

  /* ---------- screen history (for "वापस") ---------- */
  app.hooks.onScreen.push((name) => {
    if (S.hist[S.hist.length - 1] !== name) S.hist.push(name);
    if (S.hist.length > 20) S.hist.shift();
    resetPending();
  });

  /* ---------- the "Control the app" block on the What can I say? screen ---------- */
  const baseHelp = app.screens.voice_help;
  if (typeof baseHelp === 'function') {
    app.screens.voice_help = () => {
      const html = baseHelp();
      const ex = app.voicenav.examples(state.lang);
      const block = `<section class="va-help-group vn-help"><h2>🗣️ ${app.esc(T('vn_title'))}</h2><p class="muted small">${app.esc(T('vn_sub'))}</p>${
        ex.map((e) => `<button class="va-ex" data-action="va-try" data-text="${app.esc(e)}"><span class="q" aria-hidden="true">🎙</span><span>${app.esc(e)}</span></button>`).join('')
      }<p class="va-help-note">🔒 ${app.esc(T('vn_help_note'))}</p></section>`;
      const i = html.indexOf('<p class="va-help-note">');
      return i > 0 ? html.slice(0, i) + block + html.slice(i) : html + block;
    };
  }

  /* ---------- look ---------- */
  const st = document.createElement('style');
  st.textContent = `.vn-hit{outline:3px solid #f59e0b!important;outline-offset:2px;transition:outline-color .3s}
.vn-badge{position:fixed;z-index:99999;min-width:26px;height:26px;padding:0 7px;border-radius:13px;background:#f59e0b;color:#111;font:700 15px/26px system-ui,sans-serif;text-align:center;box-shadow:0 1px 4px rgba(0,0,0,.4);pointer-events:none}`;
  document.head.appendChild(st);
}
