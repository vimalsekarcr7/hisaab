// Node checks for voicenav's pure matcher (no browser needed). Run: node scripts/voicenav_frontend_test.mjs
import assert from 'node:assert/strict';
import { core } from '../frontend/js/features/voicenav.js';
import { STRINGS, EXAMPLES } from '../frontend/js/features/voicenav-strings.js';

const { norm, skel, ordinalOf, parseCommand, parseType, labelScore, pickBest, classify, isSecretField, yesNo } = core;

// ---- normalisation: emoji, punctuation, case, nukta, native digits
assert.equal(norm('💰 पैसे मिले!'), 'पैसे मिले');
assert.equal(norm('  Got  PAID?? '), 'got paid');
assert.equal(norm('ज़रूरी'), norm('जरूरी'));                       // nukta tolerant
assert.equal(norm('५०० रुपये'), '500 रुपये');                      // Devanagari digits -> ASCII
// ---- romanised Hindi vs Devanagari
assert.equal(skel('paise mile'), skel('पैसे मिले'));
assert.equal(skel('dabao'), skel('दबाओ'));
assert.ok(labelScore('paise mile', 'पैसे मिले') >= 0.8, 'romanised label matches native script');
assert.ok(labelScore('paisa mila', 'पैसे मिले') >= 0.7);
// ---- fuzzy: token overlap, suffixed forms, missing words
assert.equal(labelScore('got paid', '💰 Got paid'), 1);
assert.ok(labelScore('paid', 'Got paid') >= 0.7 && labelScore('paid', 'Got paid') < 1);
assert.ok(labelScore('குடும்ப அணுகல்', 'குடும்ப அணுகலை') >= 0.7);
assert.ok(labelScore('save', 'Cancel') < 0.5);
assert.ok(labelScore('परिवार', 'पैसे मिले') < 0.5);

// ---- picking: unique, ambiguous, none
const btn = (...labels) => ({ labels });
const cands = [btn('पैसे मिले'), btn('काम किया'), btn('Save'), btn('Save and add another'), btn('Cancel')];
assert.equal(pickBest('पैसे मिले', cands).kind, 'one');
assert.equal(pickBest('काम', cands).kind, 'one');
const sv = pickBest('save', [btn('Save draft'), btn('Save and send')]);
assert.equal(sv.kind, 'many'); assert.equal(sv.items.length, 2);
assert.equal(pickBest('save', cands).kind, 'one');                  // an exact "Save" beats "Save and add another"
assert.equal(pickBest('zebra', cands).kind, 'none');
assert.ok(pickBest('x', Array.from({ length: 9 }, () => btn('x'))).items.length <= 5);

// ---- ordinals
for (const [t, n] of [['पहला', 1], ['दूसरा', 2], ['तीसरा', 3], ['first', 1], ['second one', 2], ['third', 3], ['number 2', 0], ['पहला वाला', 1], ['चौथा', 4], ['pehla', 1]]) {
  assert.equal(ordinalOf(t, true), n, t);
}
assert.equal(ordinalOf('दो', true), 0);                              // without a list a bare number word is not an ordinal
assert.equal(ordinalOf('दो', false), 2);
assert.equal(ordinalOf('2', false), 2);
assert.equal(ordinalOf('500 मिले', false), 0);

// ---- commands
const T = (t, o) => parseCommand(t, o);
assert.deepEqual(T('पैसे मिले दबाओ'), { type: 'press', label: 'पैसे मिले' });
assert.deepEqual(T('पैसे मिले पर क्लिक करो'), { type: 'press', label: 'पैसे मिले' });
assert.deepEqual(T('press got paid'), { type: 'press', label: 'got paid' });
assert.deepEqual(T('tap on the Save button'), { type: 'press', label: 'save' });
assert.deepEqual(T('Save चुनो'), { type: 'press', label: 'save' });
assert.deepEqual(T('paise mile dabao'), { type: 'press', label: 'paise mile' });
assert.deepEqual(T('पैसे मिले'), { type: 'bare', label: 'पैसे मिले' });
for (const [t, ty] of [['वापस', 'back'], ['go back', 'back'], ['back', 'back'], ['वापस जाओ', 'back'], ['पीछे', 'back'], ['होम', 'home'], ['go to home', 'home'],
  ['आगे', 'next'], ['next', 'next'], ['अगला', 'next'], ['बंद करो', 'close'], ['close', 'close'], ['छुपाओ', 'hide'], ['hide', 'hide'], ['quick exit', 'hide']]) {
  assert.equal(T(t).type, ty, t);
}
assert.deepEqual(T('ऊपर'), { type: 'scroll', dir: 'up' });
assert.deepEqual(T('scroll up'), { type: 'scroll', dir: 'up' });
assert.deepEqual(T('नीचे'), { type: 'scroll', dir: 'down' });
assert.deepEqual(T('scroll down'), { type: 'scroll', dir: 'down' });
assert.deepEqual(T('neeche'), { type: 'scroll', dir: 'down' });
assert.deepEqual(T('दूसरा'), { type: 'ordinal', n: 2 });
assert.equal(T('हाँ', { confirming: true }).type, 'yes');
assert.equal(T('नहीं', { confirming: true }).type, 'no');
assert.equal(yesNo('yes'), 'yes'); assert.equal(yesNo('no'), 'no'); assert.equal(yesNo('maybe'), null);
assert.notEqual(T('हाँ').type, 'yes');                                // yes means nothing unless a confirmation is open

// ---- dictation
assert.deepEqual(parseType('नाम में रमेश लिखो'), { field: 'नाम', value: 'रमेश' });
assert.deepEqual(parseType('type Ramesh in name'), { value: 'Ramesh', field: 'name' });
assert.deepEqual(parseType('write 500 in the amount field'), { value: '500', field: 'amount' });
assert.deepEqual(parseType('amount mein 500 likho'), { field: 'amount', value: '500' });
assert.equal(parseType('मेरा कितना बाकी है?'), null);
assert.deepEqual(T('type Ramesh in name'), { type: 'type', value: 'Ramesh', field: 'name' });

// ---- the worker's other utterances are not commands that press anything
assert.equal(T('मेरा कितना बाकी है?').type, 'bare');               // a bare "label": only acts if a visible button matches it very well
assert.equal(labelScore('मेरा कितना बाकी है', 'पैसे मिले'), 0);
assert.equal(T('आज सरजापुर साइट पर सुरेश ठेकेदार के यहाँ 10 घंटे काम किया 400 मिले 300 बाकी'), null);   // too long to be a label

// ---- safety: PIN pad / password / duress are denied, destructive buttons ask first
assert.equal(classify({ label: '5', action: 'id-key', deny: true }), 'deny');
assert.equal(classify({ label: '5', action: 'id-key' }) === 'ok', true);        // the region flag (not the action name) is what denies; the DOM layer sets it for #id-pad
assert.equal(classify({ label: 'PIN', type: 'password' }), 'deny');
assert.equal(classify({ label: 'x', voice: 'no' }), 'deny');
assert.equal(classify({ label: 'छुपाओ', action: 'id-quick-exit', allow: true }), 'ok');
assert.equal(classify({ label: 'मेरा डेटा मिटाओ', action: 'id-delete' }), 'confirm');
assert.equal(classify({ label: 'Delete my data', action: '' }), 'confirm');
assert.equal(classify({ label: 'पहुँच बंद करें', action: 'acc-stop' }), 'confirm');
assert.equal(classify({ label: 'Revoke', action: 'help-revoke' }), 'confirm');
assert.equal(classify({ label: 'Remove', action: 'acc-remove-profile' }), 'confirm');
assert.equal(classify({ label: 'Send letter', action: 'home-send' }), 'confirm');
assert.equal(classify({ label: 'Submit', action: 'claim-hand' }), 'confirm');
assert.equal(classify({ label: 'Mark called', action: 'help-cancel' }), 'confirm');
assert.equal(classify({ label: 'Cancel request', action: 'home-cb-cancel' }), 'confirm');
assert.equal(classify({ label: 'कुछ भी', action: '', cls: 'btn btn-red' }), 'confirm');
assert.equal(classify({ label: 'कुछ भी', action: '', confirmAttr: true }), 'confirm');
assert.equal(classify({ label: 'पैसे मिले', action: 'sample' }), 'ok');
assert.equal(classify({ label: 'Got paid', action: 'nav' }), 'ok');
assert.equal(classify({ label: 'Stop recording', action: 'stop-rec' }), 'ok');
assert.equal(isSecretField({ type: 'password', label: 'x' }), true);
assert.equal(isSecretField({ type: 'text', label: 'Enter PIN' }), true);
assert.equal(isSecretField({ type: 'text', label: 'पिन' }), true);
assert.equal(isSecretField({ type: 'text', id: 'sp-p1', label: '' }), true);
assert.equal(isSecretField({ type: 'text', label: 'Name' }), false);
assert.equal(isSecretField({ type: 'text', label: 'Pinned note' }), false);

// ---- strings: every key in all 12 languages, same placeholders; 5 examples per language
const LANGS = ['hi-IN', 'bn-IN', 'od-IN', 'ta-IN', 'te-IN', 'kn-IN', 'ml-IN', 'en-IN', 'mr-IN', 'gu-IN', 'pa-IN', 'as-IN'];
const ph = (s) => (s.match(/\{\w+\}/g) || []).sort().join();
for (const [k, row] of Object.entries(STRINGS)) {
  for (const l of LANGS) assert.ok(row[l] && row[l].trim(), `${k} missing ${l}`);
  for (const l of LANGS) assert.equal(ph(row[l]), ph(row['en-IN']), `${k} placeholders differ in ${l}`);
}
for (const l of LANGS) assert.ok(EXAMPLES[l] && EXAMPLES[l].length === 5, `examples ${l}`);
// the PIN refusal exists in every language and is never the word for "pressed"
for (const l of LANGS) assert.ok(/PIN/.test(STRINGS.vn_pin[l]), l);

console.log('voicenav frontend checks passed:', Object.keys(STRINGS).length, 'string keys x 12 languages');
