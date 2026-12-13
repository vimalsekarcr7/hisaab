// Hisaab service worker: installable PWA + works with a bad or missing network.
//  - app shell (HTML/JS/CSS/icons): network-first, falls back to the cached copy, so a new
//    deploy shows up on the next load but the app still opens in a tunnel or on a dead network
//  - fonts (Google Fonts): cache-first
//  - GET /api/*: network-first, last good answer is served when offline (never for POST,
//    never for /api/health so the app can tell it is offline, never identity/casework data)
//  - navigation with nothing cached: a tiny offline page
// Bump VERSION to drop every old cache.
const VERSION = 'v29';  // v29 Back button on every screen + Back on printable pages, earnings breakdown by voice; v28 Home mic sends questions to the assistant, clearer zero-balance wording; v27 voice speed: text first, pooled Sarvam, 1.0 s silence; v26 mic never fakes listening while voice rests; v25 ui-audit fixes + new worker art; v24 wage slip (weekly/monthly);  // v23 PDF signed link, name match, UTR on payments, polish;  // v22 voicenav; v21 sandbox; v20 voiceonb; v19 how.html + simulate-outage; v18 advance tile; v14 fix5; v5 legal; v6 theme; v7 proof; v8 rules; v9 claim; v10 welfare-reg; v11 access; v12 chain; v13 languages
const SHELL = 'hisaab-shell-' + VERSION;
const API = 'hisaab-api-' + VERSION;
const FONTS = 'hisaab-fonts-' + VERSION;
const NET_TIMEOUT_MS = 4000;

const PRECACHE = [
  // every app-shell JS/CSS file (regenerate when files are added; a file missing here is still
  // cached at runtime on first online load)
  '/', '/index.html', '/manifest.webmanifest', '/icons/icon-192.png', '/icons/icon-512.png',
  '/how.html', '/css/how.css', '/js/how.js', '/js/features/depth.js', '/js/casework/outage.js', // depth:
  '/css/features/sandbox.css', '/js/features/sandbox.js', '/js/features/sandbox-strings.js', // sandbox:
  '/css/features/utr.css', '/js/features/utr.js', '/js/features/utr-strings.js', // utr:
  '/css/features/voiceonb.css', '/js/features/voiceonb.js', '/js/features/voiceonb-strings.js', // voiceonb:
  '/css/features/home.css', '/js/features/home.js', '/js/features/home-strings.js',
  '/css/features/slip.css', '/js/features/slip.js', '/js/features/slip-strings.js', // slip:
  '/js/casework/callbacks.js', // home:
  '/css/features/settle.css', '/js/features/settle.js', '/js/features/settle-strings.js', '/contractor.html', '/js/contractor.js', // settle:
  '/css/features/claim.css', '/css/features/daily.css', '/js/features/daily.js', '/js/features/daily-strings.js', '/js/casework/translations.js', // daily:
  '/js/features/claim.js', '/js/features/claim-strings.js', '/js/casework/directory.js',
  '/css/features/access.css', '/css/features/chain.css', '/css/features/evidence.css', '/css/features/gang.css', '/css/features/identity.css', '/css/features/langdetect.css', '/css/features/ledger.css',
  '/css/features/offline.css', '/css/features/proof.css', '/css/features/rules.css', '/css/features/voice-agent.css', '/css/features/welfare.css', '/css/features/welfare-reg.css', '/js/features/welfare-reg.js', '/js/features/welfare-reg-strings.js', '/css/features/whatsapp.css',
  '/css/features/witness.css', '/css/legal.css', '/css/styles.css', '/css/tokens.css', '/privacy.html', '/terms.html', '/data-deletion.html',
  '/img/hero-worker.svg', '/img/setup-pair.svg', '/img/empty-ledger.svg', '/js/legal.js', '/js/features/hardening.js', '/js/api.js', '/js/app.js', '/js/core.js', '/js/evidence/media.js',
  '/js/evidence/strings.js', '/js/evidence/witness.js', '/js/features/casework.js', '/js/features/chain.js', '/js/features/chain-strings.js', '/js/features/evidence.js',
  '/js/features/gang-strings.js', '/js/features/gang.js', '/js/features/identity-strings.js', '/js/features/identity.js',
  '/family.html', '/js/family.js', '/js/features/access-strings.js', '/js/features/access.js', '/js/features/index.js', '/js/features/ledger-strings.js', '/js/features/langdetect.js', '/js/features/ledger.js', '/js/features/offline.js', '/js/features/proof-strings.js', '/js/features/proof.js', '/js/features/rules.js', '/js/features/rules-strings.js', '/js/casework/rates.js',
  '/js/features/voice-agent.js', '/js/features/voicenav.js', '/js/features/voicenav-strings.js', '/js/features/welfare-strings.js', '/js/features/welfare.js',
  '/js/features/whatsapp.js', '/js/hooks.js', '/js/i18n.js', '/js/mic.js', '/js/recorder.js', '/js/screens/complaint.js',
  '/js/screens/confirm.js', '/js/screens/home.js', '/js/screens/ledger.js', '/js/screens/more.js',
  '/js/screens/setup.js',
  // lang: new-language strings (Marathi, Gujarati, Punjabi, Assamese)
  '/js/lang/index.js', '/js/lang/core.js', '/js/lang/ledger.js', '/js/lang/gang.js', '/js/lang/identity.js',
  '/js/lang/evidence.js', '/js/lang/welfare.js', '/js/lang/offline.js', '/js/lang/whatsapp.js', '/js/lang/casework.js',
  '/js/lang/voiceagent.js', '/js/lang/hardening.js', '/js/lang/langdetect.js',
];

const OFFLINE_HTML = `<!doctype html><html lang="hi"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>Hisaab</title>
<style>body{margin:0;min-height:100vh;display:grid;place-items:center;background:#EEF0F2;color:#14213D;font-family:system-ui,sans-serif;text-align:center;padding:24px}
.l{width:80px;height:80px;border-radius:20px;background:#1F3A93;color:#FFB000;font-size:50px;font-weight:800;display:grid;place-items:center;margin:0 auto 16px}
p{font-size:19px;margin:6px 0}button{margin-top:20px;min-height:56px;padding:0 28px;border:0;border-radius:14px;background:#FFB000;color:#14213D;font-size:19px;font-weight:700}</style></head>
<body><main><div class="l">&#8377;</div><p>इंटरनेट नहीं है। कृपया इंटरनेट चालू करें।</p><p>No internet. Please connect and try again.</p>
<button onclick="location.reload()">&#8635;</button></main></body></html>`;

self.addEventListener('install', (event) => {
  event.waitUntil((async () => {
    const cache = await caches.open(SHELL);
    // one by one: a single missing file must not break the install
    await Promise.all(PRECACHE.map((u) => cache.add(new Request(u, { cache: 'reload' })).catch(() => {})));
    await self.skipWaiting();
  })());
});

self.addEventListener('activate', (event) => {
  event.waitUntil((async () => {
    const keep = new Set([SHELL, API, FONTS]);
    for (const k of await caches.keys()) if (k.startsWith('hisaab-') && !keep.has(k)) await caches.delete(k);
    await self.clients.claim();
  })());
});

self.addEventListener('message', (event) => {
  if (event.data === 'skipWaiting') self.skipWaiting();
});

function timeout(ms) { return new Promise((_, rej) => setTimeout(() => rej(new Error('timeout')), ms)); }

// network first; if it fails (or is slow and a copy exists) answer from the cache
async function networkFirst(req, cacheName, { fallbackToCacheOnSlow = true } = {}) {
  const cache = await caches.open(cacheName);
  const cached = await cache.match(req, { ignoreSearch: false });
  const net = fetch(req).then((res) => {
    if (res && res.ok && res.type !== 'opaque') cache.put(req, res.clone()).catch(() => {});
    return res;
  });
  try {
    if (cached && fallbackToCacheOnSlow) return await Promise.race([net, timeout(NET_TIMEOUT_MS)]);
    return await net;
  } catch (e) {
    net.catch(() => {}); // a late failure must not surface as unhandled
    if (cached) return cached;
    throw e;
  }
}

async function cacheFirst(req, cacheName) {
  const cache = await caches.open(cacheName);
  const hit = await cache.match(req);
  if (hit) return hit;
  const res = await fetch(req);
  if (res && (res.ok || res.type === 'opaque')) cache.put(req, res.clone()).catch(() => {});
  return res;
}

self.addEventListener('fetch', (event) => {
  const req = event.request;
  if (req.method !== 'GET') return;
  const url = new URL(req.url);

  if (url.hostname === 'fonts.googleapis.com' || url.hostname === 'fonts.gstatic.com') {
    event.respondWith(cacheFirst(req, FONTS).catch(() => Response.error()));
    return;
  }
  if (url.origin !== self.location.origin) return;

  if (url.pathname.startsWith('/api/')) {
    const p = url.pathname;
    // health must reflect reality; auth-scoped and per-device data is never kept in a shared cache
    if (p === '/api/health' || p.startsWith('/api/identity') || p.startsWith('/api/casework')
        || p.startsWith('/api/platform')) return;
    event.respondWith(networkFirst(req, API, { fallbackToCacheOnSlow: false }).catch(() => Response.error()));
    return;
  }
  if (url.pathname === '/sw.js') return;

  if (req.mode === 'navigate') {
    event.respondWith((async () => {
      try {
        return await networkFirst(req, SHELL);
      } catch (e) {
        const cache = await caches.open(SHELL);
        return (await cache.match(req)) || (await cache.match('/index.html')) || (await cache.match('/'))
          || new Response(OFFLINE_HTML, { status: 200, headers: { 'Content-Type': 'text/html; charset=utf-8' } });
      }
    })());
    return;
  }
  event.respondWith(networkFirst(req, SHELL).catch(() => Response.error()));
});
