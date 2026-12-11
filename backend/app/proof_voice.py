"""proof: keyword routes (no LLM) for the contractor-proof voice tools, called first by
voice_agent_routes.match(). All 8 languages plus romanised Hindi.

  "Suresh का नंबर 98450 00000 है"        -> set_contractor_phone
  "कंपनी का नाम Nirmaan Homes है"        -> set_principal_employer
  "मेरा सबूत कितना पक्का है?"             -> get_proof_strength
"""
import re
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


PHONE_WORDS = _prep([
    "number", "phone", "mobile", "nambar", "nanbar", "numbar", "नंबर", "नम्बर", "फोन", "फ़ोन", "मोबाइल",
    "নম্বর", "ফোন", "মোবাইল", "ନମ୍ବର", "ଫୋନ", "ମୋବାଇଲ", "நம்பர்", "எண்", "தொலைபேசி", "மொபைல்",
    "నంబర్", "నెంబర్", "ఫోన్", "మొబైల్", "ನಂಬರ್", "ನಂಬರ", "ಫೋನ್", "ಮೊಬೈಲ್", "നമ്പർ", "ഫോൺ", "മൊബൈൽ"])
OTHER_MONEY = _prep(["ghante", "hours", "mile", "mila", "diye", "paid", "घंटे", "मिले", "रुपये", "रुपए", "rupees"])

PROOF_WORDS = _prep([
    "saboot", "sabut", "saboot", "proof", "evidence", "सबूत", "प्रमाण", "প্রমাণ", "ପ୍ରମାଣ", "ஆதாரம்", "ஆதார",
    "సాక్ష్యం", "సాక్ష్య", "ಸಾಕ್ಷ್ಯ", "ಸಾಕ್ಷ", "തെളിവ്", "തെളിവ"])
STRENGTH_WORDS = _prep([
    "kitna", "kitne", "kitni", "pakka", "pakki", "mazboot", "majboot", "strong", "strength", "weak", "how strong",
    "कितना", "कितने", "पक्का", "पक्की", "मज़बूत", "मजबूत", "कमज़ोर", "कमजोर", "কতটা", "কতটুকু", "পাকা", "মজবুত",
    "শক্ত", "କେତେ", "ମଜବୁତ", "ପକ୍କା", "எவ்வளவு", "வலுவ", "உறுதி", "ఎంత", "బలంగా", "బలమైన", "గట్టి", "ಎಷ್ಟು",
    "ಬಲ", "ಗಟ್ಟಿ", "എത്ര", "ശക്ത", "ഉറപ്പ"])

COMPANY_WORDS = _prep([
    "company", "builder", "principal employer", "kampani", "company ka", "कंपनी", "कम्पनी", "बिल्डर", "मालिक",
    "কোম্পানি", "কোম্পানির", "বিল্ডার", "ମାଲିକ", "କମ୍ପାନୀ", "ବିଲ୍ଡର", "நிறுவனம்", "நிறுவனத்தின்", "கம்பெனி", "பில்டர்",
    "కంపెనీ", "బిల్డర్", "ಕಂಪನಿ", "ಬಿಲ್ಡರ್", "കമ്പനി", "ബിൽഡർ"])
NAME_WORDS = _prep([
    "naam", "name", "नाम", "নাম", "ନାମ", "பெயர்", "பேர்", "పేరు", "ಹೆಸರು", "പേര്"])
_TRAIL = {"hai", "hain", "है", "हैं", "হয়", "হল", "ହୁଏ", "ଅଟେ", "ஆகும்", "உள்ளது", "ఉంది", "ಆಗಿದೆ", "ആണ്", "is",
          "hai.", "ji", "जी", "please", "ho", "हो"}


def digits_in(text: str) -> str:
    """Digits of the (possibly spaced / hyphenated) number in the text: '98450 00000' -> '9845000000'."""
    t = unicodedata.normalize("NFKC", text or "")
    t = re.sub(r"(?<=\d)[\s\-.,]+(?=\d)", "", t)
    runs = re.findall(r"\+?\d{10,13}", t)
    return max(runs, key=len) if runs else ""


def _employer_name(text: str) -> Optional[str]:
    """The words after '<company> ... <name> ' ('कंपनी का नाम Nirmaan Homes है' -> 'Nirmaan Homes')."""
    toks = unicodedata.normalize("NFKC", text or "").replace("।", " ").split()
    low = [_norm(t) for t in toks]
    idx = next((i for i, t in enumerate(low) if t in NAME_WORDS), None)
    if idx is None:
        return None
    rest = [t for t in toks[idx + 1:] if _norm(t) not in _TRAIL]
    while rest and _norm(rest[0]) in ("hai", "है", "is", ":", "-"):
        rest.pop(0)
    name = " ".join(rest).strip(" .,:;-")
    return name if 2 <= len(name) <= 120 else None


def match(text: str) -> Optional[dict]:
    n = _norm(text)
    if not n:
        return None
    d = digits_in(text)
    if len(d) < 10 and _hit(n, PHONE_WORDS) and not _hit(n, OTHER_MONEY):   # fix5: digits said as words
        from . import number_words
        d = number_words.parse_phone(text) or ""
    if len(d) >= 10 and _hit(n, PHONE_WORDS) and not _hit(n, OTHER_MONEY):
        return {"tool": "set_contractor_phone", "args": {"phone": d, "transcript": text}}
    if _hit(n, COMPANY_WORDS) and _hit(n, NAME_WORDS) and not any(c.isdigit() for c in n):
        name = _employer_name(text)
        return {"tool": "set_principal_employer", "args": {"principal_employer": name or "", "transcript": text}}
    if _hit(n, PROOF_WORDS) and _hit(n, STRENGTH_WORDS) and len(n.split()) <= 9 and not any(c.isdigit() for c in n):
        return {"tool": "get_proof_strength", "args": {"transcript": text}, "go": "proof"}
    return None
