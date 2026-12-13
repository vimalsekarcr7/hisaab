"""docnav: a "Back to Hisaab" bar on every printable page (complaint, wage slip, letters, record, ...).

Those pages open in a new tab, or (in the Android app) replace the app screen, and had only a Print
button, so a worker could not get back. `inject()` adds a large sticky Back button after <body>,
hidden when printing. Back closes the tab when the app opened it, else goes back, else opens the app.
"""
import re

LABELS = {
    "hi": "वापस हिसाब पर", "bn": "হিসাবে ফিরুন", "od": "ହିସାବକୁ ଫେରନ୍ତୁ", "or": "ହିସାବକୁ ଫେରନ୍ତୁ",
    "ta": "ஹிசாபுக்குத் திரும்பு", "te": "హిసాబ్‌కు వెనక్కి", "kn": "ಹಿಸಾಬ್‌ಗೆ ಹಿಂತಿರುಗಿ",
    "ml": "ഹിസാബിലേക്ക് മടങ്ങുക", "mr": "हिसाबकडे परत", "gu": "હિસાબ પર પાછા", "pa": "ਹਿਸਾਬ ਤੇ ਵਾਪਸ",
    "as": "হিচাবলৈ উভতি যাওক", "en": "Back to Hisaab",
}
MARK = 'id="hs-back"'
_BODY = re.compile(r"<body[^>]*>", re.I)
_LANG = re.compile(r"<html[^>]*\blang=[\"']?([a-zA-Z]{2})", re.I)

_SCRIPT = ("function hsBack(){try{if(window.opener&&!window.opener.closed){window.close();}}catch(e){}"
           "setTimeout(function(){var r=document.referrer||'';"
           "if(history.length>1&&r.indexOf(location.origin)===0){history.back();"
           "setTimeout(function(){location.href='/';},700);}else{location.href='/';}},250);}")
_STYLE = ("#hs-back{position:sticky;top:0;z-index:9999;display:flex;justify-content:flex-start;padding:8px 10px;"
          "background:#f5f5f4;border-bottom:1px solid #e7e5e4}"
          "#hs-back button{min-height:48px;padding:10px 18px;font-size:17px;font-weight:700;border-radius:12px;"
          "border:2px solid #1c1917;background:#fff;color:#1c1917;cursor:pointer;font-family:inherit}"
          "@media print{#hs-back{display:none!important}}")


def bar(lang: str = "en") -> str:
    """Style + script for the <head>: the bar is built when the page loads, so the hashed <body> text of a
    document (home_export's doc-hash) is not changed."""
    lab = LABELS.get((lang or "en")[:2].lower(), LABELS["en"])
    txt = "← " + lab + ("" if lab == LABELS["en"] else " · " + LABELS["en"])
    import json
    build = ("document.addEventListener('DOMContentLoaded',function(){if(document.getElementById('hs-back'))return;"
             "var d=document.createElement('div');d.id='hs-back';d.className='noprint no-print';"
             "var b=document.createElement('button');b.type='button';b.textContent=" + json.dumps(txt, ensure_ascii=False) + ";"
             "b.setAttribute('aria-label','Back to Hisaab');b.onclick=hsBack;d.appendChild(b);"
             "document.body.insertBefore(d,document.body.firstChild);});")
    return f"<style>{_STYLE}</style><script>/*{MARK}*/{_SCRIPT}{build}</script>"


def inject(html: str) -> str:
    """Add the bar once to a printable page (one with a Print button); other HTML is returned unchanged."""
    if not html or MARK in html or "window.print()" not in html:
        return html
    lm = _LANG.search(html)
    snippet = bar(lm.group(1) if lm else "en")
    k = html.lower().find("</head>")
    if k >= 0:
        return html[:k] + snippet + html[k:]
    m = _BODY.search(html)
    return html[:m.end()] + snippet + html[m.end():] if m else html
