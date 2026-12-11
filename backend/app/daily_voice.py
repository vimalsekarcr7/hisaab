"""daily: keyword routes (no-LLM rule layer) for "I reached the site" (site check-in) and "will my ration
card work here?" (One Nation One Ration Card helper). Called from voice_agent_routes.match.
All 12 worker languages plus romanised Hindi. Returns {"tool", "args", "go"} or None.
Words are drafts for the new languages and need native review (docs/dev/DAILY.md)."""
from typing import Optional

from .voice_agent_routes import _hit, _norm, _prep

SITE = _prep(["site", "saait", "साइट", "सैट", "সাইট", "ସାଇଟ", "சைட", "தளம்", "సైట", "ಸೈಟ", "സൈറ്റ", "સાઇટ", "ਸਾਈਟ", "চাইট"])
REACH = _prep([
    "pahunch", "pahuch", "pahunch gaya", "pahunch gayi", "reached", "reach", "arrived", "arrive", "here now", "aa gaya", "aa gayi",
    "पहुँच", "पहुंच", "पहुच", "आ गया", "आ गई", "पोहोच", "पोहचल", "पोचलो", "পৌঁছ", "পৌছ", "পোঁছ", "পাইছো", "পালো", "ପହଞ୍ଚ", "ପହଁଚ",
    "சேர்ந்த", "வந்து", "வந்த", "చేరుకున్న", "చేరాను", "వచ్చాను", "ತಲುಪಿ", "ಬಂದಿ", "എത്തി", "પહોંચ", "આવી ગયો", "ਪਹੁੰਚ", "ਆ ਗਿਆ"])
CHECKIN = _prep(["check in", "checkin", "checked in", "attendance", "haziri", "hazri", "haajri", "हाज़िरी", "हाजिरी", "हजेरी", "হাজিরা",
                 "ହାଜିରା", "வருகைப்பதிவு", "హాజరు", "ಹಾಜರಿ", "ഹാജർ", "હાજરી", "ਹਾਜ਼ਰੀ", "হাজিৰা"])

RATION = _prep(["ration", "onorc", "one nation one ration", "राशन", "रेशन", "রেশন", "ৰেচন", "ৰেশন", "ରାସନ", "ரேஷன்", "ரேசன்", "రేషన్",
                "ಪಡಿತರ", "ರೇಷನ್", "റേഷൻ", "રેશન", "ਰਾਸ਼ਨ", "ਰਾਸ਼ਨ"])
RATION_Q = _prep([
    "yahan", "yaha", "yahaan", "idhar", "here", "chalega", "chalegi", "milega", "milegi", "milta", "can i", "will", "work", "works", "portab",
    "यहाँ", "यहां", "चलेगा", "चलेगी", "मिलेगा", "मिलेगी", "इथे", "चालेल", "मिळेल", "এখানে", "এইখানে", "চলবে", "পাব", "ପାଇବି", "ଏଠାରେ", "ଚାଲିବ",
    "இங்கே", "இங்கு", "கிடைக்குமா", "செல்லுமா", "ఇక్కడ", "వస్తుందా", "చెల్లుతుందా", "ಇಲ್ಲಿ", "ಸಿಗುತ್ತದೆಯೇ", "ಸಿಗುತ್ತಾ", "ಚಲಿಸುತ್ತಾ",
    "ഇവിടെ", "കിട്ടുമോ", "ചെല്ലുമോ", "અહીં", "ચાલશે", "મળશે", "ਇੱਥੇ", "ਏਥੇ", "ਚੱਲੇਗਾ", "ਮਿਲੇਗਾ", "ইয়াত", "চলিব", "পাম"])


def match(text: str) -> Optional[dict]:
    n = _norm(text)
    if not n:
        return None
    toks = set(n.split())
    if _hit(n, toks, RATION) and _hit(n, toks, RATION_Q):
        return {"tool": "ration_here", "args": {}, "go": "ration"}
    if (_hit(n, toks, SITE) and _hit(n, toks, REACH)) or _hit(n, toks, CHECKIN):
        return {"tool": "site_checkin", "args": {}, "go": "checkin"}
    return None
