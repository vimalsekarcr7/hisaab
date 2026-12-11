"""Turn a spoken transcript into a structured wage entry.

Two paths:
  (a) LLM  - Sarvam chat with a strict JSON schema prompt, parsed robustly and
             validated with pydantic. Used when SARVAM_API_KEY is set.
  (b) rules - deterministic fallback for romanized Hindi/Bhojpuri, Devanagari,
             Bengali, Odia, Tamil, Telugu, Kannada, Malayalam and English. Works offline; used for demo mode and
             whenever the LLM fails.

Neither path invents values: anything not said stays None.
"""
import json
import logging
import re
import unicodedata
from datetime import date, timedelta
from typing import Optional

from pydantic import BaseModel, ValidationError, field_validator

from . import sarvam
from .ledger import ENTRY_TYPES
from .config import settings

log = logging.getLogger("hisaab.extractor")

# ---------------------------------------------------------------- draft model

class Draft(BaseModel):
    work_date: Optional[str] = None
    site: Optional[str] = None
    contractor: Optional[str] = None
    start_time: Optional[str] = None  # HH:MM 24h
    end_time: Optional[str] = None
    hours: Optional[float] = None
    amount_paid: Optional[float] = None
    amount_pending: Optional[float] = None
    advance: Optional[float] = None
    notes: Optional[str] = None
    # ledger entry types (see ledger.ENTRY_TYPES): work, piece_work, payment, advance, kharchi,
    # deduction, withheld, no_work, told_to_leave, settlement
    entry_type: str = "work"
    amount: Optional[float] = None       # kharchi / deduction / withheld / piece_work total
    kharchi: Optional[float] = None      # kharchi taken alongside a work day (saved as its own entry)
    units: Optional[float] = None        # piece work: number of pieces
    rate: Optional[float] = None         # piece work: rupees per `rate_basis` pieces
    rate_basis: Optional[float] = None   # e.g. 1000 for "per 1000 bricks"
    piece_unit: Optional[str] = None     # e.g. "bricks"
    reason: Optional[str] = None         # deduction reason

    @field_validator("entry_type", mode="before")
    @classmethod
    def _etype(cls, v):
        v = (str(v).strip().lower() if v else "work")
        # injuries are recorded only through the injury form/tool (it also writes the injuries row)
        if v == "injury":
            return "note"
        return v if v in ENTRY_TYPES else "work"

    @field_validator("work_date")
    @classmethod
    def _date(cls, v):
        if v in (None, ""):
            return None
        date.fromisoformat(v)  # raises ValueError -> validation error
        return v

    @field_validator("start_time", "end_time")
    @classmethod
    def _time(cls, v):
        if v in (None, ""):
            return None
        if not re.fullmatch(r"([01]\d|2[0-3]):[0-5]\d", v):
            raise ValueError("time must be HH:MM")
        return v

    @field_validator("amount_paid", "amount_pending", "advance", "hours", "amount", "kharchi", "units",
                     "rate", "rate_basis", mode="before")
    @classmethod
    def _num(cls, v):
        if v in (None, ""):
            return None
        if isinstance(v, str):
            v = float(v.replace(",", ""))
        if v < 0:
            raise ValueError("must be >= 0")
        return v

    @field_validator("site", "contractor", "notes", "piece_unit", "reason", mode="before")
    @classmethod
    def _txt(cls, v):
        if v is None:
            return None
        v = str(v).strip()
        return v or None


DRAFT_FIELDS = list(Draft.model_fields)
# fields we ask the worker about when they are not said
MISSING_CHECK = ["site", "contractor", "hours", "amount_paid", "amount_pending"]


MISSING_BY_TYPE = {"payment": ["amount_paid"], "advance": ["advance"], "kharchi": ["amount"],
                   "deduction": ["amount"], "withheld": ["amount"], "piece_work": ["units", "amount"],
                   "no_work": [], "told_to_leave": [], "settlement": [], "note": []}


def missing_fields(d: dict) -> list:
    fields = MISSING_BY_TYPE.get(d.get("entry_type") or "work", MISSING_CHECK)
    return [f for f in fields if d.get(f) is None]


def _hm(h: int, m: int = 0) -> str:
    return f"{h:02d}:{m:02d}"


# ----------------------------------------------------------- rule-based parser

def normalize_digits(text: str) -> str:
    """Convert Devanagari/Bengali/Odia/etc. digits to ASCII."""
    return "".join(str(unicodedata.digit(c)) if c.isdigit() and not c.isascii() else c
                   for c in text)


def _alt(words) -> str:
    """Regex alternation; Latin words get letter boundaries, native ones do not
    (\\b misbehaves around Indic combining marks)."""
    parts = []
    for w in sorted(words, key=len, reverse=True):
        e = re.escape(w)
        parts.append(rf"(?<![A-Za-z]){e}(?![A-Za-z])" if re.fullmatch(r"[A-Za-z' .]+", w) else e)
    return "(?:" + "|".join(parts) + ")"


AM_WORDS = ["subah", "subha", "savere", "morning", "in the morning", "सुबह", "सवेरे", "भोर",
            "সকাল", "ସକାଳ", "am", "a.m.", "a.m",
            "காலை", "ఉదయం", "ಬೆಳಿಗ್ಗೆ", "ಬೆಳಗ್ಗೆ", "രാവിലെ"]
PM_WORDS = ["shaam", "sham", "saanjh", "sanjh", "sandhya", "evening", "in the evening", "raat",
            "night", "at night", "afternoon", "dopahar", "dupahar", "शाम", "साँझ", "सांझ",
            "रात", "दोपहर", "সন্ধ্যা", "বিকেল", "রাত", "দুপুর", "ସନ୍ଧ୍ୟା", "ରାତି", "ଅପରାହ୍ଣ",
            "ଦିପହର", "pm", "p.m.", "p.m",
            "மாலை", "சாயங்காலம்", "இரவு", "ராத்திரி", "மதியம்",
            "సాయంత్రం", "రాత్రి", "మధ్యాహ్నం",
            "ಸಂಜೆ", "ರಾತ್ರಿ", "ಮಧ್ಯಾಹ್ನ",
            "വൈകുന്നേരം", "വൈകിട്ട്", "രാത്രി", "ഉച്ചയ്ക്ക്"]
SEPS = ["se", "से", "থেকে", "ଟାରୁ", "ରୁ", "to", "till", "until", "-", "–", "—",
        "முதல்", "யிலிருந்து", "லிருந்து", "నుండి", "నుంచి", "ಯಿಂದ", "ರಿಂದ", "ನಿಂದ", "മുതൽ"]
ENDS = ["tak", "तक", "পর্যন্ত", "ପର୍ଯ୍ୟନ୍ତ",
        "வரைக்கும்", "வரை", "వరకు", "ಯವರೆಗೆ", "ರವರೆಗೆ", "ವರೆಗೆ", "വരെ"]
SUFFIX = ["baje", "bje", "बजे", "টায়", "টা", "ଟା", "o'clock", "oclock",
          "மணிக்கு", "மணி", "గంటలకు", "గంటల", "గంటకు", "ಗಂಟೆಗೆ", "ಗಂಟೆ", "മണിക്ക്", "മണി"]

PER = _alt(AM_WORDS + PM_WORDS)


def _time_tok(n: str) -> str:
    return (rf"(?:(?P<pre{n}>{PER})\s*)?(?<!\d)(?P<h{n}>\d{{1,2}})(?!\d)(?::(?P<m{n}>[0-5]\d))?"
            rf"\s*(?:{_alt(SUFFIX)})?\s*(?:(?P<post{n}>{PER}))?")


TIME_RANGE_RE = re.compile(
    _time_tok("1") + r"\s*" + _alt(SEPS) + r"\s*" + _time_tok("2") + r"\s*(?:" + _alt(ENDS) + ")?",
    re.IGNORECASE)

HOURS_RE = re.compile(
    r"(?<!\d)(\d{1,2}(?:\.\d+)?)\s*" + _alt(["ghante", "ghanta", "ghantey", "ghanta", "hours",
                                              "hour", "hrs", "hr", "घंटे", "घण्टे", "घंटा",
                                              "ঘণ্টা", "ঘন্টা", "ଘଣ୍ଟା", "மணி நேரம்",
                                              "மணிநேரம்", "గంటలు", "ಗಂಟೆ", "മണിക്കൂർ"]),
    re.IGNORECASE)

ADV_KW = ["advance", "advence", "adwance", "एडवांस", "अडवांस", "अग्रिम", "peshgi", "पेशगी",
          "অগ্রিম", "অ্যাডভান্স", "এডভান্স", "ଅଗ୍ରୀମ", "ଆଡଭାନ୍ସ",
          "அட்வான்ஸ்", "முன்பணம்", "అడ్వాన్స్", "అడ్వాన్సు", "ముందస్తు", "ಮುಂಗಡ", "ಅಡ್ವಾನ್ಸ್",
          "അഡ്വാൻസ്", "മുൻകൂർ"]
PEND_KW = ["baaki", "baki", "bakaya", "bakaaya", "bacha", "bachha", "pending", "due", "owed",
           "owes", "बाकी", "बकाया", "बचा", "বাকি", "বকেয়া", "ବାକି", "ବକେୟା",
           "பாக்கி", "நிலுவை", "బాకీ", "బకాయి", "ಬಾಕಿ", "ബാക്കി", "കുടിശ്ശിക"]
PAID_KW = ["diye", "diya", "diyo", "diyaa", "dihlan", "dihis", "dihin", "dee", "mila", "mile",
           "mili", "milaa", "paid", "pay", "gave", "given", "received", "got", "दिए", "दिये",
           "दिया", "दी", "मिले", "मिला", "मिली", "দিয়েছে", "দিয়েছেন", "দিল", "দিলো",
           "পেয়েছি", "পেলাম", "পেয়েছে", "ଦେଲେ", "ଦେଇଛନ୍ତି", "ଦେଇଛି", "ପାଇଲି", "ପାଇଛି",
           # Dravidian verbs are matched by stem: கொடுத்த- covers கொடுத்தார்/கொடுத்தாங்க
           "கொடுத்த", "கிடைத்த", "கிடைச்ச", "தந்தார்", "ఇచ్చా", "ఇచ్చి", "వచ్చాయి", "వచ్చింది",
           "ಕೊಟ್ಟ", "ಸಿಕ್ಕಿ", "ಸಿಕ್ಕ", "ನೀಡಿ", "തന്നു", "കിട്ടി", "നൽകി"]
KW_RES = {k: re.compile(_alt(v), re.IGNORECASE)
          for k, v in (("advance", ADV_KW), ("pending", PEND_KW), ("paid", PAID_KW))}

TODAY_RE = re.compile(_alt(["aaj", "today", "आज", "আজ", "ଆଜି", "இன்று", "இன்றைக்கு",
                            "இன்னைக்கு", "இன்னிக்கு", "ఈరోజు", "ఈ రోజు", "ఇవాళ", "ಇಂದು",
                            "ಇವತ್ತು", "ഇന്ന്"]), re.IGNORECASE)
YESTERDAY_RE = re.compile(_alt(["kal", "yesterday", "कल", "গতকাল", "কাল", "ଗତକାଲି", "କାଲି",
                                "நேற்று", "நேத்து", "నిన్న", "ನಿನ್ನೆ", "ഇന്നലെ"]),
                          re.IGNORECASE)
DAY_BEFORE_RE = re.compile(_alt(["parso", "parson", "परसों", "परसो", "পরশু", "ପରଶି",
                                 "முந்தாநாள்", "முன்தினம்", "మొన్న", "ಮೊನ್ನೆ",
                                 "മിനിഞ്ഞാന്ന്"]), re.IGNORECASE)

# Tamil/Telugu/Kannada/Malayalam often put the name first ("ராஜு மேஸ்திரி")
CONTRACTOR_KW_DRAV = ["மேஸ்திரி", "காண்ட்ராக்டர்", "கான்ட்ராக்டர்", "ஒப்பந்ததாரர்",
                      "మేస్త్రి", "మేస్త్రీ", "కాంట్రాక్టర్", "ಮೇಸ್ತ್ರಿ", "ಗುತ್ತಿಗೆದಾರ",
                      "ಕಂಟ್ರಾಕ್ಟರ್", "കരാറുകാരൻ", "മേസ്തിരി", "കോൺട്രാക്ടർ"]
CONTRACTOR_KW = ["thekedar", "thekedaar", "thekedar", "contractor", "ठेकेदार", "ঠিকাদার",
                 "ଠିକାଦାର", "mestri", "मेस्त्री"] + CONTRACTOR_KW_DRAV
NAME_STOP = {"ne", "ka", "ki", "ko", "se", "ke", "ji", "ne,", "ने", "का", "की", "को", "से",
             "के", "paid", "gave", "gave,", "has", "said", "is", "was", "and",
             "எங்கள்", "என்", "எங்க", "మా", "నా", "ನಮ್ಮ", "ನನ್ನ", "ഞങ്ങളുടെ", "എന്റെ"}
CONTRACTOR_RE = re.compile(
    _alt(CONTRACTOR_KW) + r"\s+(?P<n>[^\s,;.।\d]+(?:\s+[A-Z][A-Za-z]+)?)", re.IGNORECASE)
CONTRACTOR_BEFORE_RE = re.compile(r"(?P<n>[^\s,;.।\d]+)\s+" + _alt(CONTRACTOR_KW_DRAV))

SITE_WORD = {"latin": "site", "hi": "साइट", "bn": "সাইট", "od": "ସାଇଟ", "ta": "சைட்",
             "te": "సైట్", "kn": "ಸೈಟ್", "ml": "സൈറ്റ്"}
SITE_STOP = {"aaj", "kal", "ek", "nayi", "naya", "the", "a", "my", "hum", "main", "is", "us",
             "iss", "uss", "at", "on", "in", "i", "worked", "work", "ke", "ki", "ka", "wali",
             "wala", "yesterday", "today", "आज", "कल", "एक", "আজ", "ଆଜି", "এক", "ଏକ",
             "இன்று", "நேற்று", "ஒரு", "ఈరోజు", "నిన్న", "ఒక", "ಇಂದು", "ನಿನ್ನೆ", "ಒಂದು",
             "ഇന്ന്", "ഇന്നലെ", "ഒരു"}
# "<Name> wali/wala site"  (romanized Hindi / Bhojpuri)
SITE_WALI_RE = re.compile(r"(?P<n>[A-Za-z][A-Za-z-]*(?:\s+[A-Z][A-Za-z-]*)?)\s+(?:wali|wala|waali|"
                          r"waala|wale)\s+site", re.IGNORECASE)
# "the <Name> site" (English, name capitalised, not just case-insensitive)
SITE_LATIN_RE = re.compile(r"(?P<n>[A-Z][A-Za-z-]*(?:\s+[A-Z][A-Za-z-]*)?)\s+[Ss]ite")
SITE_NATIVE = [(re.compile(r"(?P<n>[^\s,;.।]+)\s+(?:वाली\s+|वाला\s+|वाले\s+)?सा[इई]ट"), "hi"),
               (re.compile(r"(?P<n>[^\s,;.।]+)\s+সাইট"), "bn"),
               (re.compile(r"(?P<n>[^\s,;.।]+)\s+ସାଇଟ"), "od"),
               # stems without the final virama so சைட்டில் / సైటులో / ಸೈಟಿನಲ್ಲಿ / സൈറ്റിൽ match
               (re.compile(r"(?P<n>[^\s,;.।]+)\s+சைட"), "ta"),
               (re.compile(r"(?P<n>[^\s,;.।]+)\s+సైట"), "te"),
               (re.compile(r"(?P<n>[^\s,;.।]+)\s+ಸೈಟ"), "kn"),
               (re.compile(r"(?P<n>[^\s,;.।]+)\s+സൈറ്റ"), "ml")]

CLAUSE_SPLIT_RE = re.compile(r"[,;।|\n]|\.(?!\d)|\s(?:aur|and|और|আর|এবং|ଓ|ଏବଂ|மற்றும்|మరియు|"
                             r"ಮತ್ತು|പിന്നെ)\s", re.IGNORECASE)
NUM_RE = re.compile(r"(?<![\d.])\d[\d,]*(?:\.\d+)?(?![\d])")


def _to_24h(h: int, period: Optional[str]) -> int:
    if period == "pm" and h < 12:
        return h + 12
    if period == "am" and h == 12:
        return 0
    return h


def _period_of(word: Optional[str]) -> Optional[str]:
    if not word:
        return None
    if re.fullmatch(_alt(PM_WORDS), word, re.IGNORECASE):
        return "pm"
    if re.fullmatch(_alt(AM_WORDS), word, re.IGNORECASE):
        return "am"
    return None


def _parse_times(text: str):
    """Return (start 'HH:MM', end 'HH:MM', hours, text-with-times-blanked)."""
    for m in TIME_RANGE_RE.finditer(text):
        h1, h2 = int(m["h1"]), int(m["h2"])
        if h1 > 24 or h2 > 24:
            continue
        p1 = _period_of(m["pre1"] or m["post1"])
        p2 = _period_of(m["pre2"] or m["post2"])
        # a lone "pm" on the end time with a smaller 12h start ("8 to 5 pm") -> start is AM
        s = _to_24h(h1, p1)
        e = _to_24h(h2, p2)
        if p2 is None and h2 <= 12 and e <= s:
            e = h2 + 12 if h2 < 12 else h2  # "8 se 7 tak": evening end
        if e <= s:
            continue
        m1 = int(m["m1"] or 0)
        m2 = int(m["m2"] or 0)
        hours = round(((e * 60 + m2) - (s * 60 + m1)) / 60, 2)
        blanked = text[:m.start()] + " " * (m.end() - m.start()) + text[m.end():]
        return _hm(s, m1), _hm(e, m2), hours, blanked
    return None, None, None, text


def _clean_name(name: str) -> str:
    return name.strip(" ,.;।:-")


_TITLE_RE = re.compile(r"^(?:" + _alt(CONTRACTOR_KW + ["ji", "जी"]) + r")$", re.IGNORECASE)


def _strip_titles(name: Optional[str]) -> Optional[str]:
    """'ಮೇಸ್ತ್ರಿ ಸುರೇಶ್' / 'Suresh thekedar' -> the name alone (read-back adds the title)."""
    if not name:
        return name
    words = [w for w in name.split() if not _TITLE_RE.match(w.strip(" ,.;:-"))]
    return " ".join(words) or None


def _find_contractor(text: str) -> Optional[str]:
    for m in CONTRACTOR_RE.finditer(text):
        name = _clean_name(m["n"])
        first = name.split()[0] if name else ""
        if not first or first.lower() in NAME_STOP or any(rx.match(first) for rx in KW_RES.values()):
            continue
        # keep a 2nd word only when capitalised and not a stopword
        words = name.split()
        if len(words) > 1 and words[1].lower() in NAME_STOP:
            name = words[0]
        return name
    for m in CONTRACTOR_BEFORE_RE.finditer(text):
        name = _clean_name(m["n"])
        if name and name.lower() not in NAME_STOP and not any(rx.match(name) for rx in KW_RES.values()):
            return name
    return None


def _find_site(text: str) -> Optional[str]:
    for m in SITE_WALI_RE.finditer(text):
        n = _clean_name(m["n"])
        words = [w for w in n.split() if w.lower() not in SITE_STOP]
        if words:
            return " ".join(words) + " " + SITE_WORD["latin"]
    for m in SITE_LATIN_RE.finditer(text):
        n = _clean_name(m["n"])
        words = [w for w in n.split() if w.lower() not in SITE_STOP]
        if words:
            return " ".join(words) + " " + SITE_WORD["latin"]
    for rx, lang in SITE_NATIVE:
        for m in rx.finditer(text):
            n = _clean_name(m["n"])
            if n and n not in SITE_STOP:
                return f"{n} {SITE_WORD[lang]}"
    return None


def _find_date(text: str, today: date) -> str:
    if DAY_BEFORE_RE.search(text):
        return (today - timedelta(days=2)).isoformat()
    if YESTERDAY_RE.search(text) and not TODAY_RE.search(text):
        return (today - timedelta(days=1)).isoformat()
    if YESTERDAY_RE.search(text) and TODAY_RE.search(text):
        # "aaj ... kal ..." is ambiguous: keep the first one mentioned
        if YESTERDAY_RE.search(text).start() < TODAY_RE.search(text).start():
            return (today - timedelta(days=1)).isoformat()
    return today.isoformat()


def _amounts(text: str) -> dict:
    """Assign each remaining number to paid / pending / advance by the nearest
    keyword inside its clause. Numbers with no keyword are ignored (never guess)."""
    out = {"paid": None, "pending": None, "advance": None}
    for clause in CLAUSE_SPLIT_RE.split(text):
        if not clause or not clause.strip():
            continue
        kws = []
        for kind, rx in KW_RES.items():
            kws += [(kind, m.start(), m.end()) for m in rx.finditer(clause)]
        if not kws:
            continue
        for nm in NUM_RE.finditer(clause):
            best, best_d = None, 10 ** 6
            for kind, s, e in kws:
                if s >= nm.end():           # keyword after the number (preferred on ties)
                    d = s - nm.end() - 0.5
                else:                        # keyword before the number
                    d = nm.start() - e
                if d < best_d:
                    best, best_d = kind, d
            if best and out[best] is None:
                try:
                    out[best] = float(nm.group().replace(",", ""))
                except ValueError:
                    pass
    return out


# ------------------------------------------------- number words (Hindi) and money-flow types

_UNIT_WORDS = {
    1: ["ek", "एक"], 2: ["do", "दो"], 3: ["teen", "तीन"], 4: ["char", "chaar", "चार"],
    5: ["paanch", "panch", "paach", "पाँच", "पांच"], 6: ["chhe", "chhah", "che", "छह", "छः", "छे"],
    7: ["saat", "सात"], 8: ["aath", "aat", "आठ"], 9: ["nau", "नौ"], 10: ["das", "दस"],
    11: ["gyarah", "ग्यारह"], 12: ["barah", "बारह"], 13: ["terah", "तेरह"], 14: ["chaudah", "चौदह"],
    15: ["pandrah", "पंद्रह"], 16: ["solah", "सोलह"], 17: ["satrah", "सत्रह"], 18: ["atharah", "अठारह"],
    19: ["unnis", "उन्नीस"], 20: ["bees", "बीस"], 25: ["pachees", "पच्चीस"], 30: ["tees", "तीस"],
    40: ["chalis", "चालीस"], 50: ["pachas", "पचास"], 60: ["saath", "साठ"], 70: ["sattar", "सत्तर"],
    80: ["assi", "अस्सी"], 90: ["nabbe", "नब्बे"],
}
UNIT_VAL = {w: v for v, ws in _UNIT_WORDS.items() for w in ws}
MULT_VAL = {"sau": 100, "सौ": 100, "hazaar": 1000, "hazar": 1000, "hajar": 1000, "हज़ार": 1000,
            "हजार": 1000, "lakh": 100000, "लाख": 100000,
            # Bengali / Odia / Dravidian multipliers (used with a digit: "2 হাজার", "2 ஆயிரம்")
            "হাজার": 1000, "শো": 100, "ହଜାର": 1000, "ଶହ": 100, "ஆயிரம்": 1000, "நூறு": 100,
            "వెయ్యి": 1000, "వేలు": 1000, "వంద": 100, "ಸಾವಿರ": 1000, "ನೂರು": 100,
            "ആയിരം": 1000, "നൂറ്": 100}
SPECIAL_VAL = {"dedh": 1.5, "डेढ़": 1.5, "डेढ": 1.5, "dhai": 2.5, "adhai": 2.5, "ढाई": 2.5, "अढ़ाई": 2.5}
HALF_WORDS = {"saade", "sade", "साढ़े", "साढे"}
QUARTER_WORDS = {"sawa", "सवा"}
_WORD_ALT = sorted(set(UNIT_VAL) | set(SPECIAL_VAL) | HALF_WORDS | QUARTER_WORDS | set(MULT_VAL),
                   key=len, reverse=True)
_W = "(?:" + "|".join(re.escape(w) for w in _WORD_ALT) + ")"
_M = "(?:" + "|".join(re.escape(w) for w in sorted(MULT_VAL, key=len, reverse=True)) + ")"
_NUMPHRASE_RE = re.compile(
    rf"(?<!\S)(?:(?P<dig>\d+(?:\.\d+)?)\s*(?P<m1>{_M})(?P<rest1>(?:\s+{_W})*)|(?P<words>{_W}(?:\s+{_W})*))(?=[\s,.;।!?]|$)",
    re.IGNORECASE)


def _eval_words(tokens, cur=0.0) -> Optional[float]:
    total, half, quarter, seen = 0.0, False, False, False
    for t in tokens:
        t = t.lower()
        if t in HALF_WORDS:
            half = True
        elif t in QUARTER_WORDS:
            quarter = True
        elif t in UNIT_VAL:
            cur += UNIT_VAL[t]
        elif t in SPECIAL_VAL:
            cur += SPECIAL_VAL[t]
            seen = True
        elif t in MULT_VAL:
            if half:
                cur += 0.5
            if quarter:
                cur = (cur or 1) + 0.25
            half = quarter = False
            m = MULT_VAL[t]
            if m >= 1000:
                total += (cur or 1) * m
                cur = 0.0
            else:
                cur = (cur or 1) * m
            seen = True
    if not seen:
        return None
    return total + cur


def normalize_numbers(text: str) -> str:
    """'saade teen sau' -> 350, 'dhai hazaar' -> 2500, '2 hazaar' -> 2000, 'dedh sau' -> 150.
    Only phrases that contain a multiplier or dedh/dhai are touched, so plain 'do'/'ek' are safe."""
    def repl(m):
        if m.group("dig") is not None:
            base = float(m.group("dig")) * MULT_VAL[m.group("m1").lower()]
            rest = m.group("rest1").split()
            extra = _eval_words(rest) if rest else 0.0
            val = base + (extra or 0.0)
        else:
            val = _eval_words(m.group("words").split())
        if val is None:
            return m.group(0)
        return str(int(val)) if val == int(val) else str(val)
    return _NUMPHRASE_RE.sub(repl, text)


NO_WORK_KW = ["kaam nahi mila", "kaam nahin mila", "kaam nahi tha", "kaam nahi mili", "work nahi mila",
              "no work", "did not get work", "didn't get work", "was no work", "got no work",
              "काम नहीं मिला", "काम नहीं मिली", "काम नहीं था", "आज काम नहीं", "কাজ পাইনি", "কাজ নেই",
              "କାମ ମିଳିଲା ନାହିଁ", "କାମ ନାହିଁ", "வேலை கிடைக்கவில்லை", "வேலை இல்லை",
              "పని దొరకలేదు", "పని లేదు", "ಕೆಲಸ ಸಿಗಲಿಲ್ಲ", "ಕೆಲಸ ಇಲ್ಲ", "ജോലി കിട്ടിയില്ല", "ജോലി ഇല്ല"]
TOLD_LEAVE_KW = ["nikal diya", "nikaal diya", "nikal diye", "nikaal diye", "nikal di", "kaam se nikal",
                 "kaam se hata", "hata diya", "told me to leave", "told to leave", "asked me to leave",
                 "sacked", "fired", "terminated", "निकाल दिया", "निकाल दिए", "काम से निकाल", "हटा दिया",
                 "বের করে দিয়েছে", "বের করে দিল", "ছাড়িয়ে দিয়েছে", "ବାହାର କରିଦେଲେ", "କାମରୁ ବାହାର",
                 "வேலையிலிருந்து நீக்கி", "வேலையை விட்டு நீக்கி", "வெளியே அனுப்பி", "తీసేశారు",
                 "పంపించేశారు", "ಕೆಲಸದಿಂದ ತೆಗೆದ", "ತೆಗೆದುಹಾಕಿ", "പുറത്താക്കി", "പിരിച്ചുവിട്ടു"]
SETTLE_KW = ["final hisaab", "final hisab", "poora hisaab", "pura hisaab", "hisaab chukta", "full settlement",
             "settled", "फाइनल हिसाब", "पूरा हिसाब", "हिसाब चुकता", "চূড়ান্ত হিসাব", "ସମ୍ପୂର୍ଣ୍ଣ ହିସାବ",
             "முழு கணக்கு", "తుది లెక్క", "ಪೂರ್ಣ ಲೆಕ್ಕ", "പൂർണ്ണ കണക്ക്"]
WITHHELD_KW = ["rok liya", "rok liye", "rok li", "rok diya", "rok rakha", "withheld", "withholding",
               "held back", "kept back", "रोक लिया", "रोक लिए", "रोक दिया", "रोक रखा", "আটকে রেখেছে",
               "আটকে রেখেছেন", "ଅଟକାଇ", "நிறுத்தி வைத்", "ఆపేశారు", "ఆపి ఉంచ", "ತಡೆಹಿಡಿ", "ತಡೆ ಹಿಡಿ",
               "പിടിച്ചുവച്ചു", "തടഞ്ഞുവച്ചു"]
DEDUCT_KW = ["katauti", "katoti", "kat liya", "kaat liya", "kat liye", "kaat liye", "kaat li", "kat li",
             "kata liya", "deducted", "deduction", "cut my", "कटौती", "काट लिया", "काट लिए", "काट ली",
             "কেটে নিয়েছে", "কেটে নিয়েছেন", "কর্তন", "କଟାଇ", "କାଟି ନେଲେ", "କଟା ଯାଇଛି", "பிடித்தம்",
             "பிடித்தார்", "பிடிச்சு", "కోత", "ಕಡಿತ", "കിഴിവ്", "പിടിച്ചു"]
KHARCHI_KW = ["kharchi", "kharchee", "kharcha", "kharch", "pocket money", "for expenses", "expenses",
              "खर्ची", "खर्चा", "खर्च", "খরচি", "খরচ", "ଖର୍ଚ୍ଚି", "ଖର୍ଚ୍ଚ", "செலவுக்கு", "செலவு",
              "ఖర్చులకు", "ఖర్చు", "ಖರ್ಚಿಗೆ", "ಖರ್ಚು", "ചെലവിന്", "ചെലവ്"]
NO_WORK_RE = re.compile(_alt(NO_WORK_KW), re.IGNORECASE)
TOLD_LEAVE_RE = re.compile(_alt(TOLD_LEAVE_KW), re.IGNORECASE)
SETTLE_RE = re.compile(_alt(SETTLE_KW), re.IGNORECASE)
WITHHELD_RE = re.compile(_alt(WITHHELD_KW), re.IGNORECASE)
DEDUCT_RE = re.compile(_alt(DEDUCT_KW), re.IGNORECASE)
KHARCHI_RE = re.compile(_alt(KHARCHI_KW), re.IGNORECASE)

REASON_RE = re.compile(_alt(["for", "ke liye", "ke karan", "ke naam pe", "के लिए", "के कारण", "জন্য",
                             "ପାଇଁ", "காக", "కోసం", "ಗಾಗಿ", "കാരണം"]) + r"\s+(?P<r>[^\s,;.।\d]+(?:\s+[^\s,;.।\d]+){0,2})",
                       re.IGNORECASE)
REASON_BEFORE_RE = re.compile(r"(?P<r>[^\s,;.।\d]+)\s+" + _alt(["ke liye", "ke karan", "के लिए", "के कारण"]), re.IGNORECASE)
_REASON_STOP = {"the", "a", "my", "me", "it", "this"}

PIECE_UNITS = {"bricks": ["int", "inte", "eent", "ent", "brick", "bricks", "ईंट", "ईंटें", "ईंटो", "ইট",
                          "ଇଟା", "செங்கல்", "ఇటుక", "ಇಟ್ಟಿಗೆ", "ഇഷ്ടിക"],
               "tiles": ["tile", "tiles", "टाइल", "টাইল"], "bags": ["bag", "bags", "bori", "बोरी", "বস্তা"],
               "sq ft": ["sqft", "sq ft", "sq.ft", "square feet", "वर्ग फुट", "स्क्वायर फीट"],
               "metres": ["metre", "metres", "meter", "meters", "मीटर"],
               "pieces": ["piece", "pieces", "pcs", "नग", "पीस"]}
_UNIT_LOOKUP = {w.lower(): k for k, ws in PIECE_UNITS.items() for w in ws}
_PIECE_ALT = _alt(sorted(_UNIT_LOOKUP, key=len, reverse=True))
PIECE_RE = re.compile(r"(?<![\d.])(?P<n>\d+(?:\.\d+)?)\s*(?P<u>" + _PIECE_ALT + ")", re.IGNORECASE)
RATE_RE = re.compile(
    r"(?:" + _alt(["har", "per", "prati", "प्रति", "हर", "हरेक", "প্রতি", "ପ୍ରତି", "ஒவ்வொரு", "ప్రతి", "ಪ್ರತಿ",
                   "ഓരോ"]) + r")\s*(?P<b>\d+(?:\.\d+)?)?\s*(?:" + _PIECE_ALT + r")?\s*(?:ka|ke|ki|का|के|की|-)?\s*"
    r"(?:rs\.?|₹|rupaye|rupees|rupaya|रुपये|रुपया|টাকা|ଟଙ୍କା|ரூபாய்|రూపాయలు|ರೂಪಾಯಿ|രൂപ)?\s*(?P<r>\d+(?:\.\d+)?)",
    re.IGNORECASE)


RATE_BEFORE_RE = re.compile(
    r"(?P<r>\d+(?:\.\d+)?)\s*(?:rs\.?|₹|rupees?|rupaye|रुपये)?\s*(?:per|har|प्रति|हर)\s*(?P<b>\d+(?:\.\d+)?)?",
    re.IGNORECASE)


def _nearest_number(clause: str, m_start: int, m_end: int) -> Optional[float]:
    best, best_d = None, 10 ** 6
    for nm in NUM_RE.finditer(clause):
        d = nm.start() - m_end - 0.5 if nm.start() >= m_end else m_start - nm.end()
        if d < best_d:
            best, best_d = nm.group(), d
    try:
        return float(best.replace(",", "")) if best else None
    except ValueError:
        return None


def _amount_near(rest: str, rx) -> Optional[float]:
    """The number closest to a keyword of `rx` inside its clause; else the only number there is."""
    for clause in CLAUSE_SPLIT_RE.split(rest):
        m = rx.search(clause or "")
        if m:
            v = _nearest_number(clause, m.start(), m.end())
            if v is not None:
                return v
    nums = NUM_RE.findall(rest)
    if len(nums) == 1:
        try:
            return float(nums[0].replace(",", ""))
        except ValueError:
            return None
    return None


def num_s(n) -> str:
    return str(int(n)) if n == int(n) else str(n)


def _classify(text: str, rest: str, out: dict) -> dict:
    """Entry type + the fields that belong to it. Hours or a time range keep the entry a normal
    work day (a mixed 'worked 8 hours, took 200 kharchi' stays a work entry)."""
    extra = {"entry_type": "work", "amount": None, "kharchi": None, "units": None, "rate": None, "rate_basis": None,
             "piece_unit": None, "reason": None}
    worked = out["hours"] is not None or out["start_time"] is not None
    zero = {"amount_paid": None, "amount_pending": None, "advance": None}
    if NO_WORK_RE.search(text):
        extra.update(entry_type="no_work")
        return {**extra, **zero}
    if TOLD_LEAVE_RE.search(text):
        extra.update(entry_type="told_to_leave")
        return {**extra, **zero}
    if SETTLE_RE.search(text):
        extra.update(entry_type="settlement")
        return {**extra, "amount_pending": None, "advance": None}
    # piece work: "1000 int ... har hazaar 600"
    pm = PIECE_RE.search(rest)
    if pm and (RATE_RE.search(rest) or RATE_BEFORE_RE.search(rest) or not worked):
        units = float(pm["n"])
        unit = _UNIT_LOOKUP.get(pm["u"].lower(), pm["u"])
        rm = RATE_BEFORE_RE.search(rest) or RATE_RE.search(rest)
        rate = float(rm["r"]) if rm else None
        basis = (float(rm["b"]) if rm["b"] else 1.0) if rm else None
        amount = round(units / basis * rate, 2) if rate and basis else None
        extra.update(entry_type="piece_work", units=units, rate=rate, rate_basis=basis,
                     piece_unit=(f"per {num_s(basis)} {unit}" if basis else unit), amount=amount)
        return {**extra, "amount_pending": None, "advance": None}
    if WITHHELD_RE.search(text):
        extra.update(entry_type="withheld", amount=_amount_near(rest, WITHHELD_RE))
        return {**extra, **zero}
    if DEDUCT_RE.search(text):
        rm = REASON_RE.search(text)
        reason = rm["r"].strip() if rm and rm["r"].lower() not in _REASON_STOP else None
        if not reason:
            bm = REASON_BEFORE_RE.search(text)
            reason = bm["r"] if bm and bm["r"].lower() not in _REASON_STOP else None
        extra.update(entry_type="deduction", amount=_amount_near(rest, DEDUCT_RE), reason=reason)
        return {**extra, **zero}
    if KHARCHI_RE.search(text) and not worked:
        extra.update(entry_type="kharchi", amount=_amount_near(rest, KHARCHI_RE))
        return {**extra, **zero}
    if worked and KHARCHI_RE.search(text):
        extra["kharchi"] = _amount_near(rest, KHARCHI_RE)
    if not worked and not out["site"]:
        if out["advance"] and not out["amount_paid"] and not out["amount_pending"]:
            extra.update(entry_type="advance")
        elif out["amount_paid"] and not out["amount_pending"]:
            extra.update(entry_type="payment")
    return extra


PAYER_STOP = {"main", "maine", "hum", "humne", "usne", "unhone", "i", "we", "he", "she", "they", "who",
              "मैं", "मैंने", "हम", "हमने", "उसने", "उन्होंने", "कंपनी", "company"}
PAYER_RE = re.compile(r"(?<!\w)(?P<n>[A-Z][A-Za-z]+|[^\s,;.।\d]+)\s+(?:ne|ने|paid|gave)(?=\s+(?:me\s+)?(?:Rs\.?\s*)?[\d₹])")


def _fix_bn_possessive(name: Optional[str], text: str) -> Optional[str]:
    """Bengali 'রমেশের কাছ থেকে' (from Ramesh) -> রমেশ."""
    if name and name.endswith("ের") and re.search(re.escape(name) + r"\s+কাছ", text):
        return name[:-2]
    return name


def _find_payer(text: str) -> Optional[str]:
    """'Suresh ne 500 diye' / 'Suresh paid me 500' -> Suresh (only used when no contractor keyword)."""
    for m in PAYER_RE.finditer(text):
        n = _clean_name(m["n"])
        if n and n.lower() not in PAYER_STOP and n.lower() not in NAME_STOP and not n[0].isdigit() \
                and not _TITLE_RE.match(n):
            return n
    return None


def rule_extract(transcript: str, today: Optional[date] = None) -> dict:
    """Rule-based parse. Returns a dict with all Draft fields (None = unknown)."""
    today = today or date.today()
    text = normalize_numbers(normalize_digits(transcript or ""))
    start, end, hours, rest = _parse_times(text)
    if hours is None:
        hm = HOURS_RE.search(rest)
        if hm:
            hours = float(hm.group(1))
            rest = rest[:hm.start()] + " " * (hm.end() - hm.start()) + rest[hm.end():]
    amt = _amounts(rest)
    out = {
        "work_date": _find_date(text, today),
        "site": _find_site(text),
        "contractor": _fix_bn_possessive(_find_contractor(text) or _find_payer(text), text),
        "start_time": start, "end_time": end, "hours": hours,
        "amount_paid": amt["paid"], "amount_pending": amt["pending"], "advance": amt["advance"],
        "notes": None,
    }
    out.update(_classify(text, rest, out))
    return out


# ------------------------------------------------------------------ LLM path

SYSTEM_PROMPT = """You extract a daily wage record from a migrant construction worker's spoken note.
The note may be in Hindi, Bhojpuri, Bengali, Odia, Tamil, Telugu, Kannada, Malayalam or English
(native script or romanized).
Return ONLY one JSON object, no prose, no markdown, with exactly these keys:
{
  "work_date": "YYYY-MM-DD or null",
  "site": "site name or null",
  "contractor": "contractor's name only, without titles like thekedar/mestri/contractor, or null",
  "start_time": "HH:MM 24-hour or null",
  "end_time": "HH:MM 24-hour or null",
  "hours": number of hours worked or null,
  "amount_paid": rupees already paid that day or null,
  "amount_pending": rupees still owed (baaki) or null,
  "advance": rupees taken as advance or null,
  "notes": "short note in the worker's own language for facts not covered above, or null",
  "entry_type": "work | payment | advance | kharchi | deduction | withheld | piece_work | no_work | told_to_leave | settlement",
  "kharchi": rupees of kharchi taken in the same note as a work day (work entries only), or null,
  "amount": rupees for kharchi / deduction / withheld / piece_work total, or null,
  "units": number of pieces for piece work (e.g. 1000 bricks) or null,
  "rate": rupees per rate_basis pieces for piece work or null,
  "rate_basis": pieces the rate is for (1000 for "har hazaar"/"per 1000") or null,
  "piece_unit": "e.g. per 1000 bricks, or null",
  "reason": "why money was deducted, or null"
}
Rules:
- Today is {today}. "aaj"/today = {today}; "kal"/yesterday = {yesterday}.
- Times: "subah/morning/காலை/ఉదయం/ಬೆಳಿಗ್ಗೆ/രാവിലെ" = AM; "shaam/evening/raat/மாலை/సాయంత్రం/ಸಂಜೆ/വൈകുന്നേരം" = PM.
  "8 se 7 tak" with evening = 08:00 to 19:00.
- "thekedar", "mestri/maistry" (மேஸ்திரி, మేస్త్రి, ಮೇಸ್ತ್ರಿ), "contractor", "കരാറുകാരൻ" mark the contractor.
- hours = end_time - start_time when both are given.
- Convert native digits to ASCII numbers. Amounts are plain numbers in INR.
- An amount is paid / pending / advance only when the note says which (diye/mila/gave = paid;
  baaki/pending = pending; advance/peshgi = advance, and the same words in any language).
  If the role of an amount is unclear, use null for it. Do not repeat the other fields in notes.
- entry_type: "work" = a day of work (hours/times/site) - the default. "payment" = only money received
  (no work described). "advance" = only an advance/peshgi taken. "kharchi" = small cash taken for
  expenses (kharchi/kharcha/खर्ची/செலவு). "deduction" = money cut from wages (katauti/kaat liya/கழிவு),
  put the amount in "amount". "withheld" = employer kept back / stopped money (rok liya).
  "piece_work" = paid per piece (int/bricks/tiles/sq ft): fill units, rate, rate_basis, amount=units/rate_basis*rate.
  "no_work" = turned up but got no work (kaam nahi mila). "told_to_leave" = told to leave / sacked
  (nikal diya). "settlement" = final hisaab on leaving. For kharchi/deduction/withheld/no_work/told_to_leave
  leave amount_paid, amount_pending and advance null.
- Hindi number words: dedh=1.5, dhai=2.5, saade teen sau=350, hazaar=1000, sau=100, lakh=100000.
- NEVER guess. If a value is not stated, use null. Do not invent names or amounts.
"""


def _parse_llm_json(content: str) -> dict:
    """Strip <think> blocks and code fences, then parse the first JSON object."""
    content = re.sub(r"<think>.*?</think>", "", content or "", flags=re.DOTALL | re.IGNORECASE)
    content = re.sub(r"^.*?</think>", "", content, flags=re.DOTALL | re.IGNORECASE)
    content = re.sub(r"```(?:json)?", "", content, flags=re.IGNORECASE).strip()
    start = content.find("{")
    if start < 0:
        raise ValueError("no JSON object in LLM output")
    # raw_decode tolerates trailing text after the object
    obj, _ = json.JSONDecoder().raw_decode(content[start:])
    if not isinstance(obj, dict):
        raise ValueError("LLM output is not an object")
    return obj


def llm_extract(transcript: str, language: str, today: Optional[date] = None) -> dict:
    today = today or date.today()
    system = (SYSTEM_PROMPT.replace("{today}", today.isoformat())
              .replace("{yesterday}", (today - timedelta(days=1)).isoformat()))
    content = sarvam.chat([{"role": "system", "content": system},
                           {"role": "user", "content": f"Language: {language}\nNote: {transcript}"}],
                          # sarvam-105b always reasons first (~1-2k tokens even at "low");
                          # a small cap leaves content empty with finish_reason=length.
                          max_tokens=4000)
    raw = _parse_llm_json(content)
    draft = Draft(**{k: raw.get(k) for k in DRAFT_FIELDS if raw.get(k) is not None}).model_dump()
    draft["contractor"] = _strip_titles(draft["contractor"])
    if draft["entry_type"] != "work":
        draft["kharchi"] = None                 # only meaningful next to a work day
    if draft.get("reason"):
        draft["reason"] = re.sub(r"\s*(?:ke liye|ke karan|के लिए|के कारण|for)\s*$", "", draft["reason"],
                                 flags=re.IGNORECASE).strip() or None
    # derive hours only from stated times
    if draft["hours"] is None and draft["start_time"] and draft["end_time"]:
        s = int(draft["start_time"][:2]) * 60 + int(draft["start_time"][3:])
        e = int(draft["end_time"][:2]) * 60 + int(draft["end_time"][3:])
        if e > s:
            draft["hours"] = round((e - s) / 60, 2)
    return draft


def extract(transcript: str, language: str = "hi-IN", today: Optional[date] = None):
    """Return (draft_dict, source). LLM when a key is set, rules otherwise/on failure."""
    today = today or date.today()
    if settings.sarvam_key_set:
        try:
            draft = llm_extract(transcript, language, today)
            draft["work_date"] = draft.get("work_date") or today.isoformat()
            return draft, "llm"
        except (sarvam.SarvamError, ValidationError, ValueError, KeyError) as exc:
            log.warning("LLM extraction failed (%s); using rules", exc)
    return Draft(**rule_extract(transcript, today)).model_dump(), "rules"
