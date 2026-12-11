"""settle: keyword route (no LLM, no key) for "make a demand letter for Suresh" in the 12 worker languages.

Rule: a LETTER word and a MONEY/DEMAND word in a short sentence, and no COMPLAINT word (a "complaint letter" is
the existing complaint flow). Registered in voice_agent.EXTRA_RULES, so it runs before the LLM and the work-log
rules and works with SARVAM_API_KEY empty.

  "सुरेश को पैसे माँगने का पत्र बनाओ"   "demand letter for Suresh"   "সুরেশকে টাকা চাওয়ার চিঠি বানাও"
"""
import unicodedata
from typing import Optional


def _norm(text: str) -> str:
    text = unicodedata.normalize("NFKC", text or "").lower()
    return " ".join("".join(c if unicodedata.category(c)[0] in "LMN" else " " for c in text).split())


def _prep(words) -> list:
    return [_norm(w) for w in words if _norm(w)]


def _hit(n: str, words: list) -> bool:
    padded = f" {n} "
    for w in words:
        if w.isascii():
            if f" {w} " in padded:
                return True
        elif w in n:
            return True
    return False


LETTER = _prep([
    "letter", "patra", "patr", "chitthi", "chithi", "lettar", "पत्र", "चिट्ठी", "चिठ्ठी", "लेटर", "চিঠি", "পত্র", "ଚିଠି", "ପତ୍ର",
    "கடிதம்", "లేఖ", "ఉత్తరం", "లెటర్", "ಪತ್ರ", "ಲೆಟರ್", "കത്ത്", "ലെറ്റർ", "પત્ર", "ચિઠ્ઠી", "ਚਿੱਠੀ", "ਪੱਤਰ", "পত্ৰ"])
DEMAND = _prep([
    # romanised Hindi / English
    "demand", "paise", "paisa", "paisey", "mango", "maango", "mangne", "maangne", "baaki", "bakaya", "majduri", "payment", "pay",
    "dues", "wages", "owed", "money", "reminder",
    # hi / mr
    "पैसे", "पैसा", "माँग", "मांग", "मागणी", "मागण्या", "मागा", "बकाया", "बाकी", "मजदूरी", "मजुरी", "थकबाकी", "पेमेंट", "भुगतान", "डिमांड",
    # bn / as
    "টাকা", "পাওনা", "দাবি", "দাবী", "মজুরি", "মজুৰি", "বকেয়া", "বাকি", "বাকী", "চাওয়া", "বিচৰা",
    # od
    "ଟଙ୍କା", "ଦାବି", "ମଜୁରି", "ବାକି", "ବକେୟା", "ମାଗିବା",
    # ta
    "பணம்", "கோரிக்கை", "சம்பளம்", "நிலுவை", "கூலி", "கேட்க",
    # te
    "డబ్బు", "డిమాండ్", "జీతం", "బకాయి", "కూలి", "అడిగ",
    # kn
    "ಹಣ", "ಬೇಡಿಕೆ", "ಸಂಬಳ", "ಬಾಕಿ", "ಕೂಲಿ", "ಕೇಳ",
    # ml
    "പണം", "ആവശ്യ", "ശമ്പളം", "കൂലി", "കുടിശ്ശിക", "ചോദി",
    # gu
    "પૈસા", "માંગ", "મજૂરી", "બાકી", "માંગવા",
    # pa
    "ਪੈਸੇ", "ਮੰਗ", "ਮਜ਼ਦੂਰੀ", "ਬਕਾਇਆ", "ਮੰਗਣ"])
COMPLAINT = _prep([
    "complaint", "shikayat", "fir", "शिकायत", "অভিযোগ", "ଅଭିଯୋଗ", "புகார்", "ఫిర్యాదు", "ದೂರು", "പരാതി", "तक्रार", "ફરિયાદ", "ਸ਼ਿਕਾਇਤ"])


def match(text: str) -> bool:
    n = _norm(text)
    if not n or len(n.split()) > 14:
        return False
    return _hit(n, LETTER) and _hit(n, DEMAND) and not _hit(n, COMPLAINT)


def rule_match(conn, worker: dict, text: str) -> Optional[dict]:
    if match(text):
        return {"tool": "make_demand_letter", "args": {"transcript": text}}
    return None
