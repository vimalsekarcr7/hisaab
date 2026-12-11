"""chain: rule parsers (no LLM, no network) for the contractor-chain feature.

  parse_lump(text)    "मुकादम ने 5 लोगों के 3500 दिए" / "mukadam paid 3500 for 5 people for 1 day"
  parse_terms(text)   "गाँव में 5000 एडवांस मिला, 700 रोज़ बोला था, खाना उनका"
  parse_signals(text) bonded-labour signs (documents / phone kept, not free to leave, advance tied, unpaid)

Languages: hi-IN (Devanagari and romanised), en-IN and bn-IN carry full keyword lists; the other five
(od ta te kn ml) only have the role words (mukadam / people / day / advance), so a lump-sum phrase is
caught there but terms and signals fall back to the LLM route or the form. Numbers go through the same
normalisers as the work-log parser (native digits, "saade teen sau", "দুই হাজার").
"""
import re
import unicodedata
from datetime import date, timedelta
from typing import Optional

from .extractor import normalize_digits
from .rule_numbers import normalize_numbers


def prep(text: str) -> str:
    t = unicodedata.normalize("NFC", text or "")
    t = normalize_numbers(normalize_digits(t))
    t = re.sub(r"(?<=\d),(?=\d{3}\b)", "", t)         # 3,500 -> 3500
    return t.lower()


def _alt(words) -> str:
    return "|".join(re.escape(w) for w in sorted(set(words), key=len, reverse=True))


def _has(pattern: str, text: str) -> bool:
    return re.search(pattern, text) is not None


def _words_re(words) -> str:
    """Alternation of words; ASCII words must stand alone, native-script words may carry suffixes."""
    ascii_w = [w for w in words if w.isascii()]
    native = [w for w in words if not w.isascii()]
    parts = []
    if ascii_w:
        parts.append(r"(?<![a-z0-9])(?:" + _alt(ascii_w) + r")(?![a-z0-9])")
    if native:
        parts.append(_alt(native))
    return "(?:" + "|".join(parts) + ")"


# ------------------------------------------------------------------ vocab

PAYER_WORDS = [
    "mukadam", "mukaddam", "mukkadam", "muqaddam", "mukadum", "mukadim", "jamadar", "jamadaar", "jamedar",
    "sardar", "maistry", "mestri",
    "मुकादम", "मुक़द्दम", "मुकद्दम", "मुकादाम", "जमादार", "सरदार", "मेस्त्री", "मेठ",
    "মুকাদ্দম", "মুকাদম", "মুকাদ্দাম", "জমাদার", "সর্দার", "মেস্ত্রি",
    "ମୁକାଦମ", "ମୁକଦ୍ଦମ", "ଜମାଦାର", "மேஸ்திரி", "முகாதம்", "మేస్త్రి", "ముకాదం", "ಮೇಸ್ತ್ರಿ", "ಮುಕಾದಮ್", "മേസ്തിരി", "മുകാദം",
]
PEOPLE_WORDS = [
    "log", "logon", "logo", "aadmi", "aadmiyon", "admi", "majdoor", "majdooron", "mazdoor", "mazdooron",
    "people", "persons", "person", "workers", "worker", "men", "labourers", "laborers", "members",
    "लोग", "लोगों", "लोगो", "आदमी", "आदमियों", "मज़दूर", "मजदूर", "मजदूरों", "मज़दूरों", "साथियों",
    "জন", "জনের", "জনকে", "লোক", "লোকের", "শ্রমিক", "ଜଣ", "ଲୋକ", "ஆட்கள்", "பேர்", "பேருக்கு",
    "మంది", "ಜನ", "ಜನರ", "ആളുകൾ", "പേർ", "പേർക്ക്",
]
DAY_WORDS = ["din", "dino", "day", "days", "दिन", "दिनों", "দিন", "দিনের", "ଦିନ", "நாள்", "நாட்கள்", "రోజు", "రోజులు",
             "ದಿನ", "ದಿನಗಳು", "ദിവസം", "ദിവസത്തെ"]
SMALL = {"ek": 1, "एक": 1, "one": 1, "এক": 1, "do": 2, "दो": 2, "two": 2, "দুই": 2, "দু": 2, "teen": 3, "तीन": 3,
         "three": 3, "তিন": 3, "char": 4, "chaar": 4, "चार": 4, "four": 4, "চার": 4, "paanch": 5, "panch": 5,
         "पाँच": 5, "पांच": 5, "five": 5, "পাঁচ": 5, "chhe": 6, "chhah": 6, "छह": 6, "छः": 6, "six": 6, "ছয়": 6,
         "saat": 7, "सात": 7, "seven": 7, "সাত": 7, "aath": 8, "आठ": 8, "eight": 8, "আট": 8, "nau": 9, "नौ": 9,
         "nine": 9, "নয়": 9, "das": 10, "दस": 10, "ten": 10, "দশ": 10}
_NUMTOK = r"(\d+(?:\.\d+)?|" + _alt(SMALL) + r")"
_STOP_NAME = {"ne", "ने", "ji", "जी", "ka", "ki", "ke", "का", "की", "के", "mere", "meri", "mera", "hamare", "hamara", "our",
              "my", "the", "a", "wo", "vo", "woh", "वो", "उस", "हमारे", "मेरे", "हमारा", "मेरा", "us", "usne", "उसने",
              "paid", "gave", "diya", "diye", "दिया", "दिए", "from", "by", "se", "से", "ko", "को", "aaj", "आज", "kal", "कल",
              "today", "yesterday", "pay", "paying", "bhi", "भी", "ek", "एक", "ও", "ওই", "আমার", "আমাদের", "তিনি", "ওনার",
              "ne,", "has", "had", "was", "and", "ने।"}


def _tok_val(s: str) -> Optional[float]:
    if s in SMALL:
        return float(SMALL[s])
    try:
        return float(s)
    except ValueError:
        return None


def _name_near(text: str, role_alt: str) -> Optional[str]:
    """Name written right before ("Rajesh mukadam") or after ("mukadam Rajesh") the role word."""
    m = re.search(rf"(\S+)\s+(?:{role_alt})", text)
    if m:
        w = m.group(1).strip(",.।:;")
        if w and w not in _STOP_NAME and not w.isdigit():
            return w
    m = re.search(rf"(?:{role_alt})\s+(\S+)", text)
    if m:
        w = m.group(1).strip(",.।:;")
        if w and w not in _STOP_NAME and not w.isdigit() and not re.fullmatch(r"\W+", w):
            return w
    return None


def _cap(name: Optional[str]) -> Optional[str]:
    return name[:1].upper() + name[1:] if name and name.isascii() else name


# ------------------------------------------------------------------ mukadam lump sum

def parse_lump(text: str) -> Optional[dict]:
    """A gang leader paid ONE sum for several people. None unless a payer word, a head count and an
    amount are all there (so an ordinary work log never matches)."""
    t = prep(text)
    if not _has(_words_re(PAYER_WORDS), t):
        return None
    pm = re.search(rf"(?<![\w.]){_NUMTOK}\s*{_words_re(PEOPLE_WORDS)}", t)
    if not pm:
        return None
    people = _tok_val(pm.group(1))
    if not people or people < 1 or people > 60 or people != int(people):
        return None
    rest = t[:pm.start()] + " " * (pm.end() - pm.start()) + t[pm.end():]
    days = 1
    dm = re.search(rf"(?<![\w.]){_NUMTOK}\s*{_words_re(DAY_WORDS)}", rest)
    if dm:
        d = _tok_val(dm.group(1))
        if d and 1 <= d <= 31 and d == int(d):
            days = int(d)
        rest = rest[:dm.start()] + " " * (dm.end() - dm.start()) + rest[dm.end():]
    nums = [float(x) for x in re.findall(r"(?<![\w.])\d+(?:\.\d+)?", rest)]
    nums = [n for n in nums if n >= 10]
    if not nums:
        return None
    return {"total": max(nums), "people": int(people), "days": days, "payer_role": "mukadam",
            "payer_name": _cap(_name_near(t, _alt(PAYER_WORDS)))}


# ------------------------------------------------------------------ hiring terms

ADV_WORDS = ["advance", "peshgi", "peshagi", "dadan", "dadhan", "एडवांस", "ऐडवांस", "पेशगी", "दादन",
             "अग्रिम", "অগ্রিম", "অ্যাডভান্স", "এডভান্স", "পেশগি", "দাদন", "ଅଗ୍ରୀମ", "ଦାଦନ", "முன்பணம்",
             "అడ్వాన్స్", "ಮುಂಗಡ", "അഡ്വാൻസ്", "മുൻകൂർ"]
RATE_WORDS = ["roz", "rozana", "rojana", "per day", "a day", "/day", "daily", "perday", "din ka", "din ke", "har din",
              "रोज़", "रोज", "रोजाना", "रोज़ाना", "प्रतिदिन", "दिन का", "दिन के", "हर दिन", "दिहाड़ी", "dihadi", "dihari",
              "প্রতিদিন", "রোজ", "দৈনিক", "প্রতি দিন", "ଦିନକୁ", "ପ୍ରତିଦିନ", "நாளொன்றுக்கு", "ஒரு நாளைக்கு", "రోజుకు", "ದಿನಕ್ಕೆ",
              "ദിവസം"]
PROMISE_WORDS = ["bola", "kaha tha", "promised", "promise", "told", "said", "tay", "vaada", "wada", "बोला", "कहा था",
                 "तय", "वादा", "बताया", "বলেছিল", "বলেছিলেন", "ঠিক"]
MONTH_RATE = ["per month", "monthly", "mahina", "mahine", "महीना", "महीने", "मासिक", "প্রতি মাস", "মাসে"]
VILLAGE_HINT = ["gaon", "gaanv", "village", "ghar", "गाँव", "गांव", "घर पर", "घर में", "গ্রামে", "গ্রাম", "বাড়িতে"]
PROMISE_HINT = PROMISE_WORDS + ["hired", "recruited", "bulaya", "laya", "बुलाया", "लाया", "बुला", "बोले थे",
                                "নিয়ে এসেছিল"]
FOOD = ["khana", "khaana", "khane", "food", "meals", "meal", "bhojan", "खाना", "खाने", "भोजन", "খাবার", "খাওয়া", "ଖାଦ୍ୟ",
        "உணவு", "ఆహారం", "ಊಟ", "ഭക്ഷണം"]
ROOM = ["room", "rehna", "rahna", "rehne", "rahne", "kamra", "kamre", "jhuggi", "jhopdi", "accommodation", "housing", "stay",
        "रहना", "रहने", "कमरा", "कमरे", "झोपड़ी", "झुग्गी", "ठहरने", "রুম", "থাকা", "থাকার", "ঘর", "ଘର", "தங்க", "బస", "ವಾಸ", "താമസം"]
TRAVEL = ["travel", "train", "ticket", "tickets", "fare", "bhada", "bhaada", "safar", "yatra", "ट्रेन", "टिकट", "सफर",
          "सफ़र", "यात्रा", "भाड़ा", "भाड़े", "ট্রেন", "টিকিট", "ভাড়া", "যাত্রা", "பயணம்", "ప్రయాణం", "ಪ್ರಯಾಣ", "യാത്ര"]
PROVIDED = ["free", "muft", "unka", "unki", "unke", "malik ka", "malik ki", "provided", "included", "by them", "by contractor",
            "by employer", "milega", "milegi", "denge", "dete", "dega", "dengi", "paid by",
            "उनका", "उनकी", "उनके", "मुफ्त", "मुफ़्त", "फ्री", "मालिक का", "ठेकेदार का", "मिलेगा", "मिलेगी", "देंगे", "देते", "देगा",
            "বিনামূল্যে", "ফ্রি", "ওদের", "তাদের", "ওনাদের", "দেবে", "দেবেন", "ମାଗଣା", "இலவசம்", "ఉచితం", "ಉಚಿತ", "സൗജന്യം"]
OWN = ["apna", "apni", "apne", "khud", "hamara", "hamari", "own", "myself", "ourselves", "self", "worker pays", "we pay",
       "अपना", "अपनी", "अपने", "खुद", "हमारा", "हमारी", "निजी", "নিজের", "আমাদের", "আমার"]
DEDUCT = ["kat", "kate", "katega", "katenge", "katta", "katti", "kaat", "kaatenge", "deduct", "deducted", "cut", "charged",
          "kaatna", "कटेगा", "कटेंगे", "कटता", "कटती", "कटौती", "काटेंगे", "काटेगा", "काटते", "कटे", "কাটবে", "কাটা", "কেটে",
          "କଟିବ", "ಕಡಿತ"]
FROM_WAGES = ["wage", "wages", "salary", "mazdoori", "majduri", "pagar", "tankhwah", "tankha",
              "मजदूरी", "मज़दूरी", "पगार", "तनख्वाह", "वेतन", "মজুরি", "বেতন", "মাইনে"]
CASH_BACK = ["vapas", "wapas", "lauta", "lautana", "return", "repay", "pay back", "payback", "chuka", "chukana", "चुका", "वापस",
             "लौटा", "लौटाना", "ফেরত", "শোধ"]
STATES = [("Bihar", ["bihar", "बिहार", "বিহার", "ବିହାର"]),
          ("Uttar Pradesh", ["uttar pradesh", "यूपी", "उत्तर प्रदेश", "উত্তর প্রদেশ"]),
          ("Jharkhand", ["jharkhand", "झारखंड", "ঝাড়খণ্ড"]), ("Odisha", ["odisha", "orissa", "ओडिशा", "उड़ीसा", "ଓଡ଼ିଶା"]),
          ("West Bengal", ["west bengal", "bengal", "पश्चिम बंगाल", "बंगाल", "পশ্চিমবঙ্গ", "বাংলা"]),
          ("Madhya Pradesh", ["madhya pradesh", "मध्य प्रदेश", "মধ্য প্রদেশ"]),
          ("Chhattisgarh", ["chhattisgarh", "छत्तीसगढ़", "ছত্তিশগড়"]), ("Assam", ["assam", "असम", "আসাম"]),
          ("Rajasthan", ["rajasthan", "राजस्थान", "রাজস্থান"])]
RECRUITER_ROLES = [("mukadam", PAYER_WORDS), ("agent", ["agent", "dalal", "dalaal", "एजेंट", "दलाल", "এজেন্ট", "দালাল"]),
                   ("contractor", ["thekedar", "contractor", "ठेकेदार", "ঠিকাদার", "ঠিকেদার"])]
RECRUIT_VERBS = ["laya", "laye", "layi", "bulaya", "bulaye", "le gaya", "le aaya", "lekar aaya", "recruited", "hired", "brought",
                 "called", "bheja", "bheje", "भर्ती", "लाया", "लाये", "लाए", "बुलाया", "बुलाए", "ले गया", "ले आया", "भेजा",
                 "নিয়ে এসেছিল", "ডেকে এনেছিল", "এনেছিল"]
_DURATION_UNITS = ["mahine", "mahina", "महीने", "महीना", "month", "months", "মাস", "মাসের"]
_AGO = ["pehle", "pahle", "ago", "पहले", "আগে"]
_NOT_MONEY_AFTER = ["mahine", "महीने", "months", "month", "মাস", "din", "दिन", "days", "day", "साल", "year", "years", "বছর"]


def _clauses(t: str, split_and: bool = True) -> list:
    pat = r"[,;।\n]|\.(?!\d)" + (r"|\band\b|\baur\b|\bऔर\b|\bএবং\b" if split_and else "")
    return [c.strip() for c in re.split(pat, t) if c.strip()]


def _kw_hits(t: str, words, kind: str) -> list:
    return [(m.start(), m.end(), kind) for m in re.finditer(_words_re(words), t)]


def _attr(clause: str) -> Optional[str]:
    """provided | worker | deducted for one clause that mentions food / room / travel."""
    if _has(_words_re(DEDUCT), clause):
        return "deducted"
    if _has(_words_re(OWN), clause):
        return "worker"
    if _has(_words_re(PROVIDED), clause):
        return "provided"
    return None


def _state_of(t: str):
    for name, words in STATES:
        for w in sorted(words, key=len, reverse=True):
            m = re.search(rf"(?<![\w]){re.escape(w)}(?![\w])", t)
            if m:
                return name, m.start(), m.end()
    return None


def _place(t: str) -> dict:
    out = {}
    st = _state_of(t)
    if not st:
        return out
    out["source_state"] = st[0]
    before = re.sub(r"[,.]", " ", t[:st[1]]).split()
    stop = {"in", "at", "from", "me", "में", "se", "से", "ke", "के", "ka", "का", "ki", "की", "hired", "village", "district",
            "gaon", "गाँव", "गांव", "ज़िला", "जिला", "zila", "jila", "the", "a", "ज़िले", "जिले", "state", "राज्य", "was", "i",
            "recruited"}
    words = [w for w in before if w not in stop and not re.fullmatch(r"[\d\W]+", w)]
    if words:
        cand = words[-1]
        if len(cand) > 2 and cand not in _STOP_NAME:
            vill = _has(rf"(?:village|gaon|gaanv|गाँव|गांव)\s+{re.escape(cand)}|{re.escape(cand)}\s+(?:village|gaon|गाँव|गांव)", t)
            out["source_village" if vill else "source_district"] = _cap(cand)
    return out


def parse_terms(text: str, today: Optional[date] = None) -> dict:
    """What the worker says they were promised at hiring. Returns only the fields that were found."""
    today = today or date.today()
    t = prep(text)
    out: dict = {}
    # numbers -> advance / rate / food deduction, by the nearest keyword
    hits = (_kw_hits(t, ADV_WORDS, "adv") + _kw_hits(t, RATE_WORDS, "rate") + _kw_hits(t, PROMISE_WORDS, "rate")
            + _kw_hits(t, MONTH_RATE, "month") + _kw_hits(t, FOOD, "food"))
    for m in re.finditer(r"(?<![\w.])(\d+(?:\.\d+)?)(?![\w.])", t):
        val = float(m.group(1))
        if val < 10 or _has(r"^\s*" + _words_re(_NOT_MONEY_AFTER), t[m.end():]):
            continue
        cands = sorted((max(s_ - m.end(), m.start() - e_, 0), 0 if s_ >= m.end() else 1, kind) for s_, e_, kind in hits)
        for gap, _side, kind in cands:
            if gap > 18:
                break
            key = {"adv": "advance_amount", "rate": "promised_rate", "month": "promised_rate", "food": "food_deduction"}[kind]
            if key in out:
                continue                      # that slot is taken: try the next nearest keyword
            out[key] = val
            if kind in ("month", "rate"):
                out["rate_unit"] = "month" if kind == "month" else "day"
            break
    # food / room / travel / repayment by clause
    for c in _clauses(t):
        for key, words in (("food", FOOD), ("room", ROOM), ("travel", TRAVEL)):
            if key not in out and _has(_words_re(words), c):
                a = _attr(c)
                if a:
                    out[key] = a
        if "repay_terms" not in out and _has(_words_re(ADV_WORDS), c):
            if _has(_words_re(DEDUCT), c) or _has(_words_re(FROM_WAGES), c):
                out["repay_terms"] = "from_wages"
            elif _has(_words_re(CASH_BACK), c):
                out["repay_terms"] = "cash"
    if out.get("food") != "deducted":
        out.pop("food_deduction", None)
    agreed = [k for k in ("food", "room", "travel") if out.get(k) == "deducted"]
    if out.get("repay_terms") == "from_wages":
        agreed.append("advance")
    if agreed:
        out["deductions_agreed"] = agreed
    out.update(_place(t))
    # who recruited
    for c in _clauses(t):
        if not _has(_words_re(RECRUIT_VERBS), c):
            continue
        for role, words in RECRUITER_ROLES:
            if _has(_words_re(words), c):
                out["recruiter_role"] = role
                nm = _name_near(c, _alt(words))
                if nm:
                    out["recruiter_name"] = _cap(nm)
                break
        if "recruiter_role" in out:
            break
    # duration, hired date, pay period
    m = re.search(rf"(?<![\w.]){_NUMTOK}\s*{_words_re(_DURATION_UNITS)}(?!\s*{_words_re(_AGO)})", t)
    if m and _tok_val(m.group(1)) and 1 <= _tok_val(m.group(1)) <= 24:
        out["expected_days"] = int(_tok_val(m.group(1)) * 30)
    m = re.search(rf"(?<![\w.]){_NUMTOK}\s*{_words_re(_DURATION_UNITS)}\s*{_words_re(_AGO)}", t)
    if m and _tok_val(m.group(1)):
        out["hired_on"] = (today - timedelta(days=int(_tok_val(m.group(1)) * 30))).isoformat()
        out.pop("expected_days", None)
    if _has(r"\b(?:har hafte|weekly|every week|saptahik)\b|हर हफ्ते|साप्ताहिक|हफ्ते में|প্রতি সপ্তাহ", t):
        out["pay_period"] = "weekly"
    elif _has(r"\b(?:har mahine|every month|month end)\b|हर महीने|महीने के अंत|প্রতি মাসে", t):
        out["pay_period"] = "monthly"
    return out


def looks_like_terms(text: str, parsed: Optional[dict] = None) -> bool:
    """Is this sentence about what was promised at hiring (not a normal work log)?"""
    t = prep(text)
    p = parsed if parsed is not None else parse_terms(text)
    if _has(r"(?<![\w])(?:ghante|ghanta|hours?|hrs)(?![\w])|घंटे|घण्टे|ঘণ্টা", t):
        return False
    money = ("advance_amount" in p) + ("promised_rate" in p)
    extras = sum(1 for k in ("food", "room", "travel", "repay_terms", "source_state", "recruiter_role") if k in p)
    promise = _has(_words_re(PROMISE_HINT), t) or _has(_words_re(VILLAGE_HINT), t)
    if money == 2 or (money and extras):
        return True
    return bool(money and promise)


# ------------------------------------------------------------------ bonded-labour signs

DOCS = ["aadhaar", "aadhar", "adhaar", "id card", "documents", "document", "papers", "kagaz", "pehchan", "voter card",
        "ration card", "passbook", "pan card", "आधार", "कागज़", "कागज", "दस्तावेज", "पहचान", "वोटर", "राशन कार्ड", "पासबुक",
        "আধার", "কাগজ", "নথি", "পরিচয়পত্র"]
PHONE = ["phone", "mobile", "cell", "फोन", "फ़ोन", "मोबाइल", "ফোন", "মোবাইল"]
TAKEN = ["rakh liya", "rakh liye", "rakh lia", "rakh li", "rakh lete", "le liya", "le liye", "le li", "chheen", "cheen", "jama",
         "zabt", "kept", "took", "taken", "withheld", "holding", "seized", "confiscated", "snatched", "nahi lauta", "not return",
         "रख लिया", "रख लिए", "रख ली", "रख लेते", "ले लिया", "ले लिए", "ले ली", "छीन", "जमा कर", "ज़ब्त", "जब्त", "नहीं लौटा",
         "রেখে দিয়েছে", "রেখে নিয়েছে", "কেড়ে নিয়েছে", "নিয়ে নিয়েছে", "জমা রেখেছে"]
NOT_FREE = ["jaane nahi dete", "jane nahi dete", "jaane nahi denge", "ja nahi sakte", "ja nahi sakta", "nahi ja sakte",
            "nahi ja sakta", "bahar nahi jaane", "bahar nahi jane", "taala", "tala laga", "band kar", "can't leave",
            "cannot leave", "not allowed to leave", "won't let me leave", "wont let me leave", "not free to leave",
            "not let us leave", "locked", "not allowed to go", "can not leave", "cant leave",
            "जाने नहीं देते", "जाने नहीं देंगे", "जाने नही देते", "जा नहीं सकते", "जा नहीं सकता", "नहीं जा सकते", "नहीं जा सकता",
            "बाहर नहीं जाने", "ताला", "बंद कर", "बंद रखते", "যেতে দেয় না", "যেতে দেয়না", "যেতে পারি না", "তালা"]
TIED = ["tab tak", "jab tak", "until", "till", "before leaving", "chukaye bina", "chukaye", "paid back", "repay",
        "wapas kiye bina", "जब तक", "तब तक", "चुकाए बिना", "चुकाये बिना", "वापस किए बिना", "বিনা শোধে", "যতক্ষণ না", "শোধ না"]
LEAVE = ["leave", "go", "jaa", "chhod", "chod", "jane", "jaane", "jana", "जा", "जाने", "छोड़", "छोड", "যেতে", "ছাড়"]
UNPAID = ["paisa nahi", "paise nahi", "mazdoori nahi", "majduri nahi", "tankhwah nahi", "pagar nahi", "nahi mila", "nahi mili",
          "not paid", "unpaid", "no pay", "without pay", "haven't been paid", "havent been paid", "not been paid", "never paid",
          "पैसा नहीं", "पैसे नहीं", "मजदूरी नहीं", "मज़दूरी नहीं", "तनख्वाह नहीं", "पगार नहीं", "नहीं मिला", "नहीं मिली",
          "টাকা দেয়নি", "টাকা দেয় না", "মজুরি দেয়নি", "পাইনি"]
LONG = ["months", "month", "mahine", "mahino", "mahinon", "weeks", "hafte", "haftey", "since", "महीने",
        "महीनों", "हफ्ते", "हफ़्ते", "सप्ताह", "মাস", "মাসের", "সপ্তাহ"]

SIGNALS = ("advance_tied", "documents_withheld", "phone_withheld", "not_free_to_leave", "unpaid_long")


def parse_signals(text: str) -> list:
    """Which bonded-labour signs does this sentence describe? (list of SIGNALS keys, may be empty)"""
    t = prep(text)
    found = []

    def add(k):
        if k not in found:
            found.append(k)
    for c in _clauses(t, split_and=False):
        if _has(_words_re(DOCS), c) and _has(_words_re(TAKEN), c):
            add("documents_withheld")
        if _has(_words_re(PHONE), c) and _has(_words_re(TAKEN), c):
            add("phone_withheld")
        if _has(_words_re(NOT_FREE), c) or _has(r"(?:n't|not|nt)\s+let\s+(?:us|me|them)\s+(?:leave|go)", c):
            add("not_free_to_leave")
        if _has(_words_re(ADV_WORDS), c) and _has(_words_re(TIED), c) and (
                _has(_words_re(LEAVE), c) or _has(_words_re(NOT_FREE), c)):
            add("advance_tied")
        if _has(_words_re(UNPAID), c) and _has(_words_re(LONG), c):
            add("unpaid_long")
    return found
