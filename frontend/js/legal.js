// Language toggle for the legal pages. Blocks carry data-l="en|hi|bn|od|ta|te|kn|ml|mr|gu|pa|as".
// English and Hindi are full texts; the other languages show a short summary above the full English text.
(function () {
  var CODES = { en: 'en-IN', hi: 'hi-IN', bn: 'bn-IN', od: 'od-IN', ta: 'ta-IN', te: 'te-IN', kn: 'kn-IN', ml: 'ml-IN', mr: 'mr-IN', gu: 'gu-IN', pa: 'pa-IN', as: 'as-IN' };  // lang: +4
  var LABEL = { en: 'English', hi: 'हिन्दी', bn: 'বাংলা', od: 'ଓଡ଼ିଆ', ta: 'தமிழ்', te: 'తెలుగు', kn: 'ಕನ್ನಡ', ml: 'മലയാളം', mr: 'मराठी', gu: 'ગુજરાતી', pa: 'ਪੰਜਾਬੀ', as: 'অসমীয়া' };  // lang: +4
  var FULL = { en: 1, hi: 1 };

  function short(code) { return String(code || '').slice(0, 2).toLowerCase(); }
  function fromCode(c) { c = String(c || ''); for (var k in CODES) { if (CODES[k] === c || k === short(c) || (k === 'od' && short(c) === 'or')) return k; } return ''; }
  function pick() {
    var q = new URLSearchParams(location.search).get('lang');
    var l = fromCode(q);
    if (!l) { try { l = fromCode(localStorage.getItem('hisaab_lang')); } catch (e) { /* private mode */ } }
    if (!l) l = fromCode(navigator.language) || 'en';
    return l;
  }

  function apply(l) {
    document.documentElement.lang = l === 'od' ? 'or' : l;
    var nodes = document.querySelectorAll('[data-l]');
    for (var i = 0; i < nodes.length; i++) {
      var b = nodes[i].getAttribute('data-l');
      var show = b === l || (!FULL[l] && b === 'en');   // summary languages also show the full English text
      nodes[i].classList.toggle('lg-show', show);
    }
    var btns = document.querySelectorAll('.lg-langs button');
    for (var j = 0; j < btns.length; j++) btns[j].setAttribute('aria-pressed', btns[j].getAttribute('data-go') === l ? 'true' : 'false');
    var links = document.querySelectorAll('.lg-nav a, a[data-keeplang]');
    for (var k = 0; k < links.length; k++) {
      try { var u = new URL(links[k].getAttribute('href'), location.href); if (u.origin === location.origin) { u.searchParams.set('lang', CODES[l]); links[k].setAttribute('href', u.pathname + u.search + u.hash); } } catch (e) { /* ignore */ }
    }
    try { var url = new URL(location.href); url.searchParams.set('lang', CODES[l]); history.replaceState(null, '', url.pathname + url.search + url.hash); } catch (e) { /* ignore */ }
  }

  function init() {
    var host = document.querySelector('.lg-langs');
    if (host && !host.children.length) {
      Object.keys(LABEL).forEach(function (k) {
        var b = document.createElement('button');
        b.type = 'button'; b.setAttribute('data-go', k); b.setAttribute('lang', k === 'od' ? 'or' : k); b.textContent = LABEL[k];
        b.addEventListener('click', function () { try { localStorage.setItem('hisaab_lang', CODES[k]); } catch (e) { /* ignore */ } apply(k); });
        host.appendChild(b);
      });
    }
    apply(pick());
  }
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', init); else init();
})();
