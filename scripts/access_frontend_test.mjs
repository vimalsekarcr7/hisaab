// Node checks for the access feature's pure frontend logic and strings (no browser needed).
// Run: node scripts/access_frontend_test.mjs
import assert from 'node:assert/strict';
import { STRINGS, LANG_CODES } from '../frontend/js/features/access-strings.js';
import { maskName, maskId, parseHid, pendingByWorker, RELATIONS } from '../frontend/js/features/access.js';

assert.equal(LANG_CODES.length, 8);
for (const [k, row] of Object.entries(STRINGS)) {
  for (const c of LANG_CODES) assert.ok(row[c] && row[c].trim(), `${k} missing ${c}`);
  const ph = (s) => (s.match(/\{\w+\}/g) || []).sort().join();
  for (const c of LANG_CODES) assert.equal(ph(row[c]), ph(row['en-IN']), `${k} placeholders differ in ${c}`);
}
for (const r of RELATIONS) assert.ok(STRINGS['acc_rel_' + r], 'relation label ' + r);
// names stay hidden until the PIN is entered
assert.equal(maskName('Ramesh Kumar'), 'R•••');
assert.equal(maskName(''), '•••');
assert.ok(!maskId('HS-1234').includes('12') && maskId('HS-1234').endsWith('34'));
// QR deep link
assert.equal(parseHid('?hid=hs-1234'), 'HS-1234');
assert.equal(parseHid('?hid=HS-12'), null);
assert.equal(parseHid('?hid=<script>'), null);
assert.equal(parseHid('?x=1'), null);
// offline queue items stay tied to their own worker
assert.deepEqual(pendingByWorker([{ worker_id: 1 }, { worker_id: 2 }, { entry: { worker_id: 1 } }]), { 1: 2, 2: 1 });
console.log('access frontend checks passed:', Object.keys(STRINGS).length, 'string keys x 8 languages');
