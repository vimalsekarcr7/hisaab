"""home: keyword routes (no-LLM rule layer) for "send this month's summary home" and "call me back".
Called first from voice_agent_routes.match. All 12 languages plus romanised Hindi. With an LLM the tools
`send_summary_home` / `request_callback` (home.py) are chosen from their descriptions and examples instead.

match(text) -> {"tool", "args", "go"} or None. Lists are substring matches on text normalised like the
worker's words (see voice_agent_routes._norm); ASCII words must match whole words. Written by Claude; native
speakers should extend them with how workers really say it (docs/dev/HOME.md).
"""
from typing import Optional

from .voice_agent_routes import _hit, _norm, _prep

# ---- family summary: needs a "home / family" word, a "summary / account" word and a "send" word
HOME = _prep([
    "ghar", "gharwalon", "parivar", "home", "family", "back home",
    "घर", "परिवार", "বাড়ি", "ঘরে", "পরিবার", "ଘର", "ପରିବାର", "வீட்டு", "குடும்ப", "ఇంటికి", "ఇంట్లో", "కుటుంబ",
    "ಮನೆಗೆ", "ಮನೆಯವರಿಗೆ", "ಕುಟುಂಬ", "വീട്ടിൽ", "വീട്ടിലേക്ക്", "കുടുംബ", "घरी", "घरच्या", "कुटुंब", "ઘરે", "ઘરના", "પરિવાર",
    "ਘਰ", "ਪਰਿਵਾਰ", "ঘৰলৈ", "ঘৰৰ", "পৰিয়াল"])
SUMMARY = _prep([
    "hisaab", "hisab", "summary", "month", "monthly", "mahine", "statement", "account",
    "हिसाब", "महीने", "महीना", "सारांश", "हिशोब", "महिन्या", "হিসাব", "মাসের", "ହିସାବ", "ମାସ", "கணக்கு", "மாத", "లెక్క", "నెల",
    "ಲೆಕ್ಕ", "ತಿಂಗಳ", "കണക്ക്", "മാസ", "હિસાબ", "મહિના", "ਹਿਸਾਬ", "ਮਹੀਨੇ", "হিচাপ", "মাহৰ"])
SEND = _prep([
    "send", "share", "bhej", "bhejo", "भेज", "পাঠ", "ପଠା", "அனுப்ப", "அனுப்பு", "పంపు", "పంపండి", "పంపించ", "ಕಳುಹಿಸ", "ಕಳಿಸ",
    "അയയ്ക്ക", "അയക്ക", "അയച്ച", "पाठव", "મોકલ", "ਭੇਜ", "পঠিয়া", "পঠাওক"])

# ---- callback
CALL = _prep([
    "mujhe phone karo", "mujhe call karo", "mujhe fone karo", "phone karwao", "phone karao", "call me back", "callback",
    "call back", "call me", "ring me", "phone me",
    "मुझे फोन करो", "मुझे फ़ोन करो", "मुझे फोन करें", "मुझे फ़ोन करें", "मुझे कॉल करो", "मुझे कॉल करें", "मुझे फोन कीजिए",
    "फोन करवाओ", "फ़ोन करवाओ", "कॉल बैक", "वापस फोन", "वापस फ़ोन",
    "আমাকে ফোন করুন", "আমাকে ফোন করো", "আমাকে কল করুন", "ফোন করান", "কল ব্যাক",
    "ମୋତେ ଫୋନ୍ କରନ୍ତୁ", "ମୋତେ ଫୋନ କରନ୍ତୁ", "ମୋତେ କଲ୍ କରନ୍ତୁ", "ମୋତେ କଲ କରନ୍ତୁ", "ଫୋନ୍ କରାନ୍ତୁ",
    "எனக்கு போன் செய்யுங்கள்", "எனக்கு போன் பண்ணுங்கள்", "எனக்கு கால் செய்யுங்கள்", "என்னை அழைக்கவும்", "திரும்ப அழை",
    "నాకు ఫోన్ చేయండి", "నాకు కాల్ చేయండి", "నాకు ఫోన్ చేయి",
    "ನನಗೆ ಫೋನ್ ಮಾಡಿ", "ನನಗೆ ಕರೆ ಮಾಡಿ", "ನನಗೆ ಕಾಲ್ ಮಾಡಿ",
    "എന്നെ വിളിക്കൂ", "എന്നെ ഫോൺ ചെയ്യൂ", "എന്നെ തിരിച്ചു വിളിക്കൂ", "എന്നെ വിളിക്കണം",
    "मला फोन करा", "मला कॉल करा", "मला फोन करायला सांगा",
    "મને ફોન કરો", "મને કૉલ કરો", "મને કોલ કરો", "મને ફોન કરાવો",
    "ਮੈਨੂੰ ਫ਼ੋਨ ਕਰੋ", "ਮੈਨੂੰ ਫੋਨ ਕਰੋ", "ਮੈਨੂੰ ਕਾਲ ਕਰੋ",
    "মোক ফোন কৰক", "মোলৈ ফোন কৰক", "মোক কল কৰক", "মোক ফোন কৰিব"])
W_NOW = _prep(["abhi", "turant", "now", "right now", "अभी", "तुरंत", "এখন", "ଏବେ", "இப்போது", "ఇప్పుడు", "ಈಗ", "ഇപ്പോൾ",
               "आत्ता", "હમણાં", "ਹੁਣੇ", "ਹੁਣ", "এতিয়া"])
W_MORNING = _prep(["subah", "morning", "सुबह", "সকাল", "ସକାଳ", "காலை", "ఉదయం", "ಬೆಳಿಗ್ಗೆ", "രാവിലെ", "सकाळ", "સવારે", "ਸਵੇਰ",
                   "ৰাতিপুৱা", "পুৱা"])
W_EVENING = _prep(["shaam", "evening", "शाम", "সন্ধ্যা", "ସନ୍ଧ୍ୟା", "மாலை", "సాయంత్రం", "ಸಂಜೆ", "വൈകുന്നേരം", "संध्याकाळ",
                   "સાંજ", "ਸ਼ਾਮ", "গধূলি", "সন্ধিয়া"])
R_WAGES = _prep(["wage", "wages", "salary", "paisa", "paise", "मजदूरी", "पैसे", "पैसा", "वेतन"])
R_INJURY = _prep(["injury", "injured", "chot", "चोट", "घायल"])
R_SAFETY = _prep(["safety", "unsafe", "suraksha", "सुरक्षा"])


_PARTICLES = {"को", "में", "से", "ਨੂੰ", "ਵਿੱਚ", "ला", "ਤੇ", "पर"}
_WINDOW_WORDS = [w for w in W_NOW + W_MORNING + W_EVENING if not w.isascii() and " " not in w]


def _without_time(n: str) -> str:
    """"मुझे शाम को फ़ोन करो" -> "मुझे फ़ोन करो": drop the time words so the call phrase still matches."""
    keep = [t for t in n.split() if t not in _PARTICLES and not (not t.isascii() and any(t.startswith(w) for w in _WINDOW_WORDS))]
    return " ".join(keep)


def match(text: str) -> Optional[dict]:
    n = _norm(text)
    if not n:
        return None
    toks = set(n.split())
    n2 = _without_time(n)
    if _hit(n, toks, CALL) or _hit(n2, set(n2.split()), CALL):
        window = "evening" if _hit(n, toks, W_EVENING) else "morning" if _hit(n, toks, W_MORNING) else "now"
        reason = ("wages" if _hit(n, toks, R_WAGES) else "injury" if _hit(n, toks, R_INJURY)
                  else "safety" if _hit(n, toks, R_SAFETY) else None)
        args = {"window": window}
        if reason:
            args["reason"] = reason
        return {"tool": "request_callback", "args": args, "go": "callback"}
    if _hit(n, toks, HOME) and _hit(n, toks, SUMMARY) and _hit(n, toks, SEND):
        return {"tool": "send_summary_home", "args": {}, "go": "familysum"}
    return None
