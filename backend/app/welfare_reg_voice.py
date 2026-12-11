"""welfare-reg: keyword routes (no-LLM rule layer) for "when does my labour card expire?" and
"I want to make an e-Shram card". Called from voice_agent_routes.match before the generic benefits
route. All 8 languages plus romanised Hindi. Returns {"tool", "args", "go"} or None."""
from typing import Optional

from .voice_agent_routes import _hit, _norm, _prep

ESHRAM = _prep(["eshram", "e shram", "shram card", "ई श्रम", "ईश्रम", "श्रम कार्ड", "ই শ্রম", "ଇ ଶ୍ରମ", "இ ஷ்ரம்", "இ ஷ்ரம", "ఈ శ్రమ", "ఇ శ్రమ", "ಇ ಶ್ರಮ", "ഇ ശ്രം"])
BOARD = _prep(["labour card", "labor card", "lebar card", "board card", "bocw", "welfare board", "लेबर कार्ड", "बोर्ड कार्ड", "श्रमिक कार्ड",
               "লেবার কার্ড", "শ্রমিক কার্ড", "ଲେବର କାର୍ଡ", "லேபர் கார்டு", "லேபர் கார்ட", "లేబర్ కార్డ్", "ಲೇಬರ್ ಕಾರ್ಡ್", "ലേബർ കാർഡ്"])
EXPIRY = _prep(["kab khatam", "khatam", "expire", "expiry", "expires", "validity", "valid", "renew", "renewal", "कब खत्म", "खत्म", "एक्सपायर",
                "नवीनीकरण", "रिन्यू", "वैधता", "শেষ হবে", "মেয়াদ", "নবায়ন", "ଶେଷ ହେବ", "ମିଆଦ", "எப்போது முடி", "காலாவதி", "புதுப்பி",
                "ఎప్పుడు ముగ", "గడువు", "పునరుద్ధరణ", "ಯಾವಾಗ ಮುಗಿ", "ಅವಧಿ", "ನವೀಕರ", "എപ്പോൾ അവസാനിക്ക", "കാലാവധി", "പുതുക്ക"])
START = _prep(["banwana", "banwani", "banwao", "banwaye", "banvana", "banana", "register", "registration", "apply", "make", "create", "get",
               "बनवाना", "बनवानी", "बनवाने", "बनवाओ", "बनवाएँ", "बनाना", "रजिस्टर", "पंजीकरण", "आवेदन", "বানাতে", "করাতে", "নিবন্ধন", "আবেদন",
               "ବନେଇବାକୁ", "ପଞ୍ଜୀକରଣ", "ଆବେଦନ", "செய்ய வேண்டும்", "பதிவு", "விண்ணப்", "చేయించుకోవాలి", "నమోదు", "దరఖాస్తు",
               "ಮಾಡಿಸಬೇಕು", "ನೋಂದಣಿ", "ಅರ್ಜಿ", "ഉണ്ടാക്കണം", "രജിസ്റ്റർ", "അപേക്ഷ"])
HOW = _prep(["kaise", "how", "guide", "कैसे", "गाइड", "কীভাবে", "କିପରି", "எப்படி", "ఎలా", "ಹೇಗೆ", "എങ്ങനെ"])   # "how do I...": the existing benefits guide answers


def match(text: str) -> Optional[dict]:
    n = _norm(text)
    if not n:
        return None
    toks = set(n.split())
    esh, board = _hit(n, toks, ESHRAM), _hit(n, toks, BOARD)
    if not (esh or board):
        return None
    scheme = "eshram" if esh and not board else "bocw"
    if _hit(n, toks, EXPIRY):
        return {"tool": "registration_status", "args": {"scheme": scheme}, "go": "wreg"}
    if _hit(n, toks, START) and not _hit(n, toks, HOW):
        return {"tool": "start_registration", "args": {"scheme": scheme}, "go": "wreg"}
    return None
