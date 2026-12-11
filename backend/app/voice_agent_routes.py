"""polish: keyword routes for the welfare (injury, benefits) and team tools, used by the voice agent's
rule layer ONLY when there is no LLM (no Sarvam key) or the LLM call failed. With a key the LLM picks
the tool as before, so the richer report_injury follow-up questions stay available there.

match(text) -> {"tool": name, "args": {...}, "go": optional screen} or None. All 8 languages plus
romanised Hindi. Keywords are normalised with the same function as the worker's text.
"""
import unicodedata
from typing import Optional


def _norm(text: str) -> str:
    text = unicodedata.normalize("NFKC", text or "").lower()
    return " ".join("".join(c if unicodedata.category(c)[0] in "LMN" else " " for c in text).split())


def _prep(words) -> list:
    return [_norm(w) for w in words if _norm(w)]


INJURY = _prep([
    # romanised Hindi / English
    "chot", "chote", "choten", "chotein", "ghayal", "zakhmi", "jakhmi", "zakhm", "jakhm", "accident",
    "haadsa", "hadsa", "haadsaa", "injury", "injured", "hurt", "got hurt", "gir gaya", "gir gayi",
    "haath kat", "kat gaya", "kat gayi", "khoon nikla",
    # hi
    "चोट", "घायल", "दुर्घटना", "हादसा", "ज़ख्म", "जख्म", "एक्सीडेंट", "ऐक्सिडेंट", "खून निकल",
    # bn
    "আঘাত", "চোট", "দুর্ঘটনা", "জখম", "আহত", "অ্যাক্সিডেন্ট", "এক্সিডেন্ট",
    # od
    "ଆଘାତ", "ଚୋଟ", "ଦୁର୍ଘଟଣା", "ଜଖମ", "ଆହତ", "ଆକ୍ସିଡେଣ୍ଟ",
    # ta
    "காயம்", "காயமடை", "விபத்து", "அடிபட்ட", "ஆக்சிடென்ட்",
    # te
    "గాయం", "గాయమ", "ప్రమాదం", "దెబ్బ", "యాక్సిడెంట్",
    # kn
    "ಗಾಯ", "ಅಪಘಾತ", "ಪೆಟ್ಟು", "ಆಕ್ಸಿಡೆಂಟ್",
    # ml
    "പരിക്ക്", "പരിക്കേ", "അപകടം", "മുറിവ്", "ആക്സിഡന്റ്",
])

INJURY_LIST = _prep([
    "record", "records", "list", "history", "show", "dikhao", "dikha", "dekho", "dekhna",
    "रिकॉर्ड", "दिखाओ", "दिखा", "देखो", "দেখাও", "রেকর্ড", "ଦେଖାନ୍ତୁ", "ରେକର୍ଡ", "காட்டு", "பதிவு",
    "చూపించు", "రికార్డ్", "ತೋರಿಸು", "ದಾಖಲೆ", "കാണിക്ക", "രേഖ",
])

BENEFITS = _prep([
    # romanised Hindi / English
    "eshram", "e shram", "shram card", "shramik card", "labour card", "labor card", "lebar card", "labour",
    "bocw", "welfare", "yojana", "yojna", "labh", "fayde", "fayda", "faayde", "benefit", "benefits",
    "scheme", "pension", "eligible",
    # hi
    "ई श्रम", "ईश्रम", "श्रम कार्ड", "श्रमिक कार्ड", "लेबर कार्ड", "लेबर", "फायदे", "फ़ायदे", "फायदा", "लाभ",
    "योजना", "पेंशन", "कल्याण बोर्ड",
    # bn
    "ই শ্রম", "ই-শ্রম", "শ্রমিক কার্ড", "লেবার কার্ড", "সুবিধা", "প্রকল্প", "যোজনা", "পেনশন",
    # od
    "ଇ ଶ୍ରମ", "ଶ୍ରମିକ କାର୍ଡ", "ଲେବର କାର୍ଡ", "ସୁବିଧା", "ଯୋଜନା", "ଲାଭ", "ପେନସନ",
    # ta
    "இ ஷ்ரம்", "இ-ஷ்ரம்", "தொழிலாளர் அட்டை", "லேபர் கார்டு", "நன்மை", "நலத்திட்ட", "திட்டம்", "பலன்", "ஓய்வூதியம்",
    # te
    "ఈ శ్రమ", "ఇ శ్రమ", "లేబర్ కార్డ్", "ప్రయోజనాలు", "లబ్ధి", "పథకం", "పింఛన్", "సంక్షేమ",
    # kn
    "ಇ ಶ್ರಮ", "ಲೇಬರ್ ಕಾರ್ಡ್", "ಪ್ರಯೋಜನ", "ಯೋಜನೆ", "ಲಾಭ", "ಪಿಂಚಣಿ", "ಕಲ್ಯಾಣ",
    # ml
    "ഇ ശ്രം", "ലേബർ കാർഡ്", "ആനുകൂല്യ", "പദ്ധതി", "ക്ഷേമ", "പെൻഷൻ",
])

BENEFIT_GUIDE = _prep([
    "kaise", "how", "guide", "banwao", "banwaye", "banwana", "apply", "register",
    "कैसे", "गाइड", "बनवाएँ", "बनवाओ", "बनवाना", "আবেদন", "কীভাবে", "କିପରି", "எப்படி", "ఎలా", "ಹೇಗೆ", "എങ്ങനെ",
])

TEAM = _prep([
    # romanised Hindi / English
    "meri team", "mera team", "team ka", "team ke", "team ki", "team", "meri toli", "hum dono", "hum dono ne",
    "ham dono", "hum dono ka", "jodi", "joda", "jori", "meri biwi", "meri patni", "my team", "our team",
    "both of us", "me and my wife", "me and my husband",
    # hi
    "मेरी टीम", "टीम", "हम दोनों", "हम दोनो", "जोड़ी", "मेरी बीवी", "मेरी पत्नी", "टोली", "मैं और मेरी बीवी",
    # bn
    "আমার দল", "টিম", "আমরা দুজন", "জুটি", "আমার স্ত্রী", "আমার বউ",
    # od
    "ମୋ ଦଳ", "ଟିମ୍", "ଆମେ ଦୁହେଁ", "ଯୋଡ଼ି", "ମୋ ସ୍ତ୍ରୀ",
    # ta
    "என் குழு", "குழு", "டீம்", "நாங்கள் இருவரும்", "ஜோடி", "என் மனைவி",
    # te
    "నా టీమ్", "టీమ్", "మేమిద్దరం", "జంట", "బృందం", "నా భార్య",
    # kn
    "ನನ್ನ ತಂಡ", "ತಂಡ", "ನಾವಿಬ್ಬರು", "ಜೋಡಿ", "ನನ್ನ ಹೆಂಡತಿ",
    # ml
    "എന്റെ ടീം", "ടീം", "ഞങ്ങൾ രണ്ടുപേരും", "ജോഡി", "സംഘം", "എന്റെ ഭാര്യ",
])

WORK_OR_PAY = _prep([
    "kaam", "work", "worked", "ghante", "ghanta", "hours", "mile", "mila", "paid", "got",
    "काम", "घंटे", "मिले", "मिला", "কাজ", "ঘণ্টা", "পেয়েছি", "କାମ", "ଘଣ୍ଟା", "ମିଳିଲା", "வேலை", "மணி", "கிடைத்தது",
    "పని", "గంట", "వచ్చాయి", "ಕೆಲಸ", "ಗಂಟೆ", "ಸಿಕ್ಕಿತು", "ജോലി", "മണിക്കൂർ", "കിട്ടി",
])


def _hit(n: str, toks: set, words: list) -> bool:
    padded = f" {n} "
    for w in words:
        if w.isascii():
            if f" {w} " in padded:
                return True
        elif w in n:
            return True
    return False


def match(text: str) -> Optional[dict]:
    n = _norm(text)
    if not n:
        return None
    toks = set(n.split())
    from . import home_voice  # home:
    hv = home_voice.match(text)  # home:
    if hv:  # home:
        return hv  # home:
    from . import proof_voice  # proof:
    pm = proof_voice.match(text)  # proof:
    if pm:  # proof:
        return pm  # proof:
    if _hit(n, toks, INJURY):
        if _hit(n, toks, INJURY_LIST):
            return {"tool": "list_injuries", "args": {}}
        return {"tool": "open_injury_form", "args": {}}
    from . import daily_voice  # daily: site check-in / ration card here
    dm = daily_voice.match(text)  # daily:
    if dm:  # daily:
        return dm  # daily:
    from . import welfare_reg_voice  # welfare-reg: registration status / start phrases come first
    r = welfare_reg_voice.match(text)
    if r:
        return r
    if _hit(n, toks, BENEFITS):
        if _hit(n, toks, BENEFIT_GUIDE):
            return {"tool": "open_benefit_guide", "args": {}}
        return {"tool": "check_benefits", "args": {}, "go": "benefits"}
    if _hit(n, toks, TEAM):
        if any(c.isdigit() for c in n) and _hit(n, toks, WORK_OR_PAY):
            return None          # a team work log: the work-log flow hands it to log_team_work
        return {"tool": "get_team_balance", "args": {}}
    return None
