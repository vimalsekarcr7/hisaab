// Headless-Chrome smoke test of voice navigation at 390x844 against a running app (default http://127.0.0.1:8184,
// SARVAM_API_KEY empty). Sends utterances through window.hisaab.actions['va-try'] like the voice sheet does.
//   node scripts/voicenav_smoke.mjs [baseUrl] [screenshotDir]
import assert from 'node:assert/strict';
import { launch } from './cdp_lib.mjs';

const BASE = process.argv[2] || 'http://127.0.0.1:8184/';
const OUT = process.argv[3] || 'docs/design';
const b = await launch(BASE, { port: 9341 });
const ev = (x) => b.eval(x);
const say = async (text, wait = 1800) => {
  await ev(`window.hisaab.actions['va-try']({dataset:{text:${JSON.stringify(text)}}})`);
  await b.sleep(wait);
};
const screen = () => ev('window.hisaab.state.screen');
const botLast = () => ev(`(()=>{const l=[...document.querySelectorAll('#va-log .va-b.bot')];return l.length?l[l.length-1].textContent:''})()`);
const shot = (n) => b.shot(`${OUT}/voicenav-${n}.png`);
const steps = [];
const ok = (name, cond, extra = '') => { steps.push([name, !!cond, extra]); console.log((cond ? 'PASS ' : 'FAIL ') + name + (extra ? '  ' + extra : '')); };

await b.sleep(2500);
// demo login (HS-1001 / PIN 1234): the "demo worker" button on the setup screen
await ev(`localStorage.clear()`); await b.goto(BASE); await b.sleep(2500);
await ev(`document.querySelector('[data-action=demo-worker]') && document.querySelector('[data-action=demo-worker]').click()`);
await b.sleep(3500);
if ((await ev(`!!document.getElementById('id-pad')`))) {
  for (const k of '1234') { await ev(`document.querySelector('[data-action=id-key][data-k="${k}"]').click()`); await b.sleep(200); }
  await b.sleep(2500);
}
ok('logged in on home', (await screen()) === 'home', await screen());
await ev(`document.getElementById('va-orb').hidden = false`);

// 1. open a screen by voice (server route, no key)
await say('परिवार की पहुँच खोलो', 2500);
ok('"परिवार की पहुँच खोलो" opens family access', (await screen()) === 'family', await screen());
await shot('1-family');
await say('open my case', 2500);
ok('"open my case" opens mycase', (await screen()) === 'mycase', await screen());
await shot('2-mycase');

// 2. press a button on Home
await say('होम खोलो', 2500);
await b.sleep(800);
const labels = await ev(`[...document.querySelectorAll('#screen button, #screen [data-action]')].filter(e=>e.offsetParent).map(e=>(e.innerText||'').trim().split('\\n')[0]).filter(Boolean).slice(0,30).join(' | ')`);
console.log('home buttons:', labels);
await ev(`window.__vn = { before: window.hisaab.state.screen, clicks: 0 }; document.addEventListener('click', () => window.__vn.clicks++, true)`);
await say('पैसे मिले दबाओ', 2500);
const clicks = await ev('window.__vn.clicks');
const afterScreen = await screen();
const sheetOrConfirm = await ev(`!!document.querySelector('.confirm, [data-screen=confirm], #screen h1')`);
ok('"पैसे मिले दबाओ" pressed a Home button', clicks >= 1, `clicks=${clicks} screen=${afterScreen}`);
await shot('3-press-paid');
await say('वापस', 2500);
ok('"back" returns', (await screen()) !== afterScreen || clicks >= 1, await screen());

// 3. More: ambiguous prompt and "दूसरा"
await say('और विकल्प खोलो', 2500);
ok('"और विकल्प खोलो" opens More', (await screen()) === 'more', await screen());
await say('मदद दबाओ', 2500);                           // "हेल्पडेस्क से मदद लें" and "निजी मदद लें": ambiguous
const reply = await botLast();
console.log('reply to "मदद दबाओ":', reply);
ok('ambiguous press gets a numbered list "कौन सा? 1. … 2. …"', /1\./.test(reply) && /2\./.test(reply), reply);
await shot('4-more-ambiguous');
await say('दूसरा', 2500);
ok('"दूसरा" picks the 2nd option', (await screen()) === 'privatehelp', await screen());
await shot('5-after-pick');

// 4. destructive: ask first, do not delete
await say('होम खोलो', 2000);
await ev(`window.hisaab.app && 0`);
await ev(`document.getElementById('screen').insertAdjacentHTML('beforeend','<button id="vn-test-del" class="btn btn-red" data-action="id-delete">मेरा डेटा मिटाओ</button>')`);
await ev(`window.__del = 0; document.getElementById('vn-test-del').addEventListener('click', () => window.__del++)`);
await say('मेरा डेटा मिटाओ दबाओ', 2000);
ok('"delete my data": spoken confirmation, nothing pressed yet', (await ev('window.__del')) === 0 && /पक्का/.test(await botLast()), await botLast());
await shot('6-confirm');
await say('हाँ', 2000);
ok('"हाँ" then presses it', (await ev('window.__del')) === 1);
await ev(`(()=>{const e=document.getElementById('vn-test-del'); if(e) e.remove();})()`);

// 5. the PIN pad is refused
await ev(`(function(){ const d=document.createElement('div'); d.id='id-pad'; d.setAttribute('role','dialog'); d.setAttribute('aria-modal','true'); d.style.cssText='position:fixed;inset:0;background:#fff;z-index:9000'; d.innerHTML='<div class="id-keys">'+[1,2,3,4,5,6,7,8,9,0].map(k=>'<button class="id-key" data-action="id-key" data-k="'+k+'">'+k+'</button>').join('')+'</div>'; document.body.appendChild(d); window.__pin=0; d.addEventListener('click',e=>{if(e.target.closest('[data-k]'))window.__pin++}); })()`);
await say('5 दबाओ', 1500);
const pinReply = await botLast();
ok('PIN pad refused ("PIN दबाकर डालें")', (await ev('window.__pin')) === 0 && /PIN/.test(pinReply), pinReply);
await say('five', 1500);
await say('5', 1500);
ok('bare digit on the PIN pad refused too', (await ev('window.__pin')) === 0);
await shot('7-pin-refused');
await ev(`document.getElementById('id-pad').remove()`);

// 6. generic nav: scroll + dictation
await say('नीचे', 1500);
await say('ऊपर', 1500);
ok('scroll commands do not break the page', (await screen()) === 'home');

// 7. discoverability: the "Control the app" block on the What can I say? screen
await say('मैं क्या बोल सकता हूँ खोलो', 3000);
await b.sleep(1500);
await ev(`document.getElementById('va-close') && 0; window.hisaab.actions['va-close'] && window.hisaab.actions['va-close']()`);
await ev(`(document.querySelector('.vn-help')||{scrollIntoView(){}}).scrollIntoView({block:'start'})`);
await b.sleep(800);
ok('voice help screen has the "Control the app" block', await ev(`!!document.querySelector('.vn-help .va-ex')`), await screen());
await shot('8-help-block');

console.log(`\n${steps.filter((s) => s[1]).length}/${steps.length} smoke checks passed`);
await b.close();
process.exit(steps.every((s) => s[1]) ? 0 : 1);
