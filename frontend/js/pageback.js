// back: a "← Back" bar for standalone pages (set PIN, witness, family, contractor). It is shown only when
// there is somewhere to go back to (opened from the app, or reached from another Hisaab page), so someone
// who opened a WhatsApp link is not pushed into the worker app.
(function () {
  var L = { hi: 'वापस', bn: 'ফিরে যান', or: 'ପଛକୁ', od: 'ପଛକୁ', ta: 'திரும்ப', te: 'వెనక్కి', kn: 'ಹಿಂದೆ', ml: 'തിരികെ',
            mr: 'मागे', gu: 'પાછા', pa: 'ਵਾਪਸ', as: 'উভতি যাওক', en: 'Back' };
  var ref = document.referrer || '';
  var fromApp = false;
  try { fromApp = !!(window.opener && !window.opener.closed); } catch (e) { fromApp = false; }
  var fromHisaab = ref.indexOf(location.origin) === 0;
  if (!fromApp && !fromHisaab) return;
  function back() {
    if (fromApp) { try { window.close(); } catch (e) {} }
    setTimeout(function () { if (fromHisaab && history.length > 1) history.back(); else location.href = '/'; }, 250);
  }
  function add() {
    if (document.getElementById('hs-back')) return;
    var lang = (document.documentElement.lang || 'en').slice(0, 2).toLowerCase();
    var lab = L[lang] || L.en;
    var st = document.createElement('style');
    st.textContent = '#hs-back{position:sticky;top:0;z-index:9999;padding:8px 10px;background:rgba(245,245,244,.96);border-bottom:1px solid #e7e5e4}'
      + '#hs-back button{min-height:48px;padding:10px 18px;font:inherit;font-size:17px;font-weight:700;border-radius:999px;border:0;background:#FFB000;color:#14213D;cursor:pointer}'
      + '@media print{#hs-back{display:none!important}}';
    var d = document.createElement('div'); d.id = 'hs-back';
    var b = document.createElement('button'); b.type = 'button';
    b.textContent = '← ' + lab + (lab === L.en ? '' : ' · ' + L.en);
    b.setAttribute('aria-label', 'Back'); b.onclick = back;
    d.appendChild(b); document.head.appendChild(st); document.body.insertBefore(d, document.body.firstChild);
  }
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', add); else add();
})();
