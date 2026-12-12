"""Turn a spoken transcript into a structured wage entry.

Two paths:
  (a) LLM  - Sarvam chat with a strict JSON schema prompt, parsed robustly and
             validated with pydantic. Used when SARVAM_API_KEY is set.
  (b) rules - deterministic fallback for romanized Hindi/Bhojpuri, Devanagari,
             Bengali, Odia, Tamil, Telugu, Kannada, Malayalam and English. Works without the AI (no LLM call); used for demo mode and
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
from .rule_numbers import normalize_numbers, _lookup as _num_lookup  # noqa: F401  (normalize_numbers re-exported)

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
    utr: Optional[str] = None            # utr: UPI reference (12 digits) / bank UTR (16-22 alnum); None when invalid

    @field_validator("utr", mode="before")  # utr: invalid values are dropped, never kept
    @classmethod
    def _utr(cls, v):
        from .utr import normalize
        return normalize(v) if v not in (None, "") else None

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


_VIRAMAS = "\u094d\u09cd\u0b4d\u0bcd\u0c4d\u0ccd\u0d4d"
_INDIC = "\u0900-\u0dff"


def _alt(words, stem: bool = False, wb: bool = False) -> str:
    """Regex alternation; Latin words get letter boundaries, native ones do not
    (\\b misbehaves around Indic combining marks). Words are NFC-normalised (so are transcripts).
    stem=True: a native word ending in a virama also matches without it, so agglutinated forms
    (Tamil அட்வான்ஸும், Malayalam അഡ്വാൻസായി) still hit. wb=True: native words must not touch other Indic
    letters (so কাল does not match inside সকাল)."""
    parts = []
    for w in sorted(words, key=len, reverse=True):
        w = unicodedata.normalize("NFC", w)
        if re.fullmatch(r"[A-Za-z' .]+", w):
            parts.append(rf"(?<![A-Za-z]){re.escape(w)}(?![A-Za-z])")
            continue
        if stem and w[-1] in _VIRAMAS and len(w) >= 5:
            w = w[:-1]
        e = re.escape(w)
        parts.append(rf"(?<![{_INDIC}]){e}(?![{_INDIC}])" if wb else e)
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

from . import lang_keywords as LK  # lang: Marathi / Gujarati / Punjabi / Assamese + Bhojpuri / Maithili / Magahi words
AM_WORDS += LK.AM; PM_WORDS += LK.PM; SEPS += LK.SEPS; ENDS += LK.ENDS; SUFFIX += LK.SUFFIX  # lang:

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
                                              "மணிநேரம்", "గంటలు", "ಗಂಟೆ", "മണിക്കൂർ"] + LK.HOURS),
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
           "ಕೊಟ್ಟ", "ಸಿಕ್ಕಿ", "ಸಿಕ್ಕ", "ನೀಡಿ", "തന്നു", "കിട്ടി", "നൽകി",
           # Odia / Bhojpuri past tenses
           "ମିଳିଲା", "ମିଳିଛି", "ମିଳିଗଲା", "ମିଳିଲି", "दिहलन", "दिहल", "दिहलस", "दिहलें", "मिलल", "मिलनी",
           "milal", "dihal", "dihlas"]
ADV_KW += LK.ADV; PEND_KW += LK.PEND; PAID_KW += LK.PAID  # lang:
KW_RES = {k: re.compile(_alt(v, stem=True), re.IGNORECASE)
          for k, v in (("advance", ADV_KW), ("pending", PEND_KW), ("paid", PAID_KW))}

TODAY_RE = re.compile(_alt(["aaj", "today", "आज", "आजु", "আজ", "আজকে", "ଆଜି", "இன்று", "இன்றைக்கு",
                            "இன்னைக்கு", "இன்னிக்கு", "ఈరోజు", "ఈ రోజు", "ఇవాళ", "ಇಂದು",
                            "ಇವತ್ತು", "ഇന്ന്"] + LK.TODAY, wb=True), re.IGNORECASE)
YESTERDAY_RE = re.compile(_alt(["kal", "yesterday", "कल", "काल", "গতকাল", "কাল", "কালকে", "ଗତକାଲି", "କାଲି",
                                "நேற்று", "நேத்து", "நேற்றைக்கு", "నిన్న", "నిన్నటి", "ನಿನ್ನೆ",
                                "ഇന്നലെ"] + LK.YESTERDAY, wb=True), re.IGNORECASE)
DAY_BEFORE_RE = re.compile(_alt(["parso", "parson", "परसों", "परसो", "পরশু", "পরশুদিন", "ପରଶି", "ପରଶୁ",
                                 "முந்தாநாள்", "முந்தா நாள்", "நேற்று முன்தினம்", "முன்தினம்", "మొన్న",
                                 "మొన్నటి", "ಮೊನ್ನೆ", "മിനിഞ്ഞാന്ന്", "day before yesterday",
                                 "the day before yesterday", "two days ago", "2 days ago"] + LK.DAY_BEFORE, wb=True),
                          re.IGNORECASE)

# Tamil/Telugu/Kannada/Malayalam often put the name first ("ராஜு மேஸ்திரி")
CONTRACTOR_KW_DRAV = ["மேஸ்திரி", "காண்ட்ராக்டர்", "கான்ட்ராக்டர்", "ஒப்பந்ததாரர்",
                      "మేస్త్రి", "మేస్త్రీ", "కాంట్రాక్టర్", "ಮೇಸ್ತ್ರಿ", "ಗುತ್ತಿಗೆದಾರ",
                      "ಕಂಟ್ರಾಕ್ಟರ್", "കരാറുകാരൻ", "മേസ്തിരി", "കോൺട്രാക്ടർ"]
CONTRACTOR_KW = ["thekedar", "thekedaar", "thekedar", "contractor", "ठेकेदार", "ঠিকাদার",
                 "ଠିକାଦାର", "mestri", "मेस्त्री"] + CONTRACTOR_KW_DRAV + LK.CONTRACTOR   # lang:
NAME_STOP = {"ne", "ka", "ki", "ko", "se", "ke", "ji", "ne,", "ने", "का", "की", "को", "से",
             "के", "paid", "gave", "gave,", "has", "said", "is", "was", "and",
             "எங்கள்", "என்", "எங்க", "మా", "నా", "ನಮ್ಮ", "ನನ್ನ", "ഞങ്ങളുടെ", "എന്റെ"}
# words that are never a contractor's name: pronouns, date words, verbs, particles (per language).
# Without this "contractor asked me ..." / "ମୋତେ" / "என்னை" / "ನನ್ನನ್ನು" were taken as the name.
_NAME_STOP_MORE = """
asked told cut did does do has have had not never gave paid took take said says kept held stopped removed fired
sacked threw kicked let made was were will would can could also still yet just today yesterday tomorrow me my
mine i we us our he she they it to from at for on in of the a an no didn't hasn't haven't isn't wasn't by with
then now again ordered refused wants want called came come owes owe withheld deducted docked sent asks tells
pays gives takes
mujhe mujhko mujh mere mera meri hum humein humko humne maine main aaj kal abhi nahi nahin na kuch koi bhi to toh
ab phir kaam paisa paise rupaye rupees rupaya ye yeh wo woh us usne unhone isne ne ko se ka ki ke mein me par aur
मुझे मुझको मुझ मेरे मेरा मेरी हमें हमको हम हमने मैंने मैं आज कल अभी कुछ कोई नहीं ना भी तो अब फिर काम पैसे
पैसा रुपये रुपया यह वह उसने उन्होंने में पर और अपने
আমাকে আমায় আমার আমি আমরা আমাদের আমাদেরকে আজ আজকে গতকাল কাল পরশু এখনো এখন কিছু কোনো কাজ টাকা তাকে
তাঁকে ও এবং আর না নেই
ମୋତେ ମତେ ମୁଁ ମୋର ମୋ ଆମକୁ ଆମେ ଆଜି ଗତକାଲି କାଲି ପରଶି ପରଶୁ ଏବେ ଏପର୍ଯ୍ୟନ୍ତ କିଛି କାମ କାମରୁ ଟଙ୍କା ଆଉ ନା ନାହିଁ
என்னை எனக்கு நான் என் என்னிடம் எங்களை எங்களுக்கு நாங்கள் எங்கள் இன்று நேற்று இன்னும் இன்றைக்கு எதுவும் ஏதும்
வேலை வேலையை பணம் ரூபாய் மற்றும் இல்லை
నన్ను నాకు నేను నా నాతో మమ్మల్ని మాకు మేము ఈరోజు ఈ నిన్న ఇంకా ఏమీ ఏమి పని డబ్బు రూపాయలు మరియు లేదు
ನನ್ನನ್ನು ನನಗೆ ನಾನು ನನ್ನ ನನ್ನಿಂದ ನಮ್ಮನ್ನು ನಮಗೆ ನಾವು ಇಂದು ನಿನ್ನೆ ಇನ್ನೂ ಏನೂ ಕೆಲಸ ದುಡ್ಡು ರೂಪಾಯಿ ಮತ್ತು ಇಲ್ಲ
എന്നെ എനിക്ക് ഞാൻ എന്റെ എന്നോട് ഞങ്ങളെ ഞങ്ങൾ ഇന്ന് ഇന്നലെ ഇതുവരെ ഒന്നും ജോലി പണം രൂപ പിന്നെ ഇല്ല
""".split()
CONTRACTOR_STOP = {unicodedata.normalize("NFC", w).lower() for w in list(NAME_STOP) + _NAME_STOP_MORE + LK.NAME_STOP}   # lang:
# clause-final verb forms that mark "not a name" (வந்ததால், వచ్చానని, ಬಂದಿದ್ದಕ್ಕೆ, വന്നതിന്, ଆସିଥିବାରୁ)
_NOT_NAME_ENDINGS = ("தால்", "ానని", "ದ್ದಕ್ಕೆ", "തിന്", "തിനാൽ", "ଥିବାରୁ")
CONTRACTOR_RE = re.compile(
    _alt(CONTRACTOR_KW) + r"\s+(?P<n>[^\s,;.।\d]+(?:\s+(?-i:[A-Z][A-Za-z]+))?)", re.IGNORECASE)
CONTRACTOR_BEFORE_RE = re.compile(r"(?P<n>[^\s,;.।\d]+)\s+" + _alt(CONTRACTOR_KW_DRAV))

SITE_WORD = {"latin": "site", "hi": "साइट", "bn": "সাইট", "od": "ସାଇଟ", "ta": "சைட்",
             "te": "సైట్", "kn": "ಸೈಟ್", "ml": "സൈറ്റ്",
             "gu": "સાઇટ", "pa": "ਸਾਈਟ", "as": "ছাইট"}   # lang:
SITE_STOP = {"aaj", "kal", "ek", "nayi", "naya", "the", "a", "my", "hum", "main", "is", "us",
             "iss", "uss", "at", "on", "in", "i", "worked", "work", "ke", "ki", "ka", "wali",
             "wala", "yesterday", "today", "आज", "कल", "एक", "আজ", "ଆଜି", "এক", "ଏକ",
             "இன்று", "நேற்று", "ஒரு", "ఈరోజు", "నిన్న", "ఒక", "ಇಂದು", "ನಿನ್ನೆ", "ಒಂದು",
             "ഇന്ന്", "ഇന്നലെ", "ഒരു"}
SITE_STOP |= set(LK.SITE_STOP)  # lang:
# "<Name> wali/wala site"  (romanized Hindi / Bhojpuri)
SITE_WALI_RE = re.compile(r"(?P<n>[A-Za-z][A-Za-z-]*(?:\s+[A-Z][A-Za-z-]*)?)\s+(?:wali|wala|waali|"
                          r"waala|wale)\s+site", re.IGNORECASE)
# "the <Name> site" (English, name capitalised, not just case-insensitive)
SITE_LATIN_RE = re.compile(r"(?P<n>[A-Z][A-Za-z-]*(?:\s+[A-Z][A-Za-z-]*)?)\s+[Ss]ite")
SITE_NATIVE = [(re.compile(r"(?P<n>[^\s,;.।]+)\s+(?:वाली\s+|वाला\s+|वाले\s+)?सा[इई]ट"), "hi"),
               (re.compile(r"(?P<n>[^\s,;.।]+)\s+સા[ઇઈ]ટ"), "gu"),       # lang:
               (re.compile(r"(?P<n>[^\s,;.।]+)\s+ਸਾ[ਇਈ]ਟ"), "pa"),        # lang:
               (re.compile(r"(?P<n>[^\s,;.।]+)\s+[ছচ]া[ইঈ]ট"), "as"),      # lang: (Marathi uses the Hindi pattern)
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


def _not_a_name(word: str) -> bool:
    """True for pronouns, date words, verbs, numbers, money/keyword words and clause-final verb forms."""
    w = word.lower()
    if (not w or w in CONTRACTOR_STOP or w[0].isdigit() or w.endswith(_NOT_NAME_ENDINGS)
            or any(rx.match(word) for rx in KW_RES.values())
            or any(rx.fullmatch(word) for rx in (TODAY_RE, YESTERDAY_RE, DAY_BEFORE_RE))
            or any(rx.fullmatch(word) for rx in (NO_WORK_RE, TOLD_LEAVE_RE, DEDUCT_RE, KHARCHI_RE))):
        return True
    return _num_lookup(word) is not None


def _strip_case_suffix(name: Optional[str]) -> Optional[str]:
    """Odia 'ବିଜୟଙ୍କଠାରୁ' -> ବିଜୟ, Tamil 'மோகனிடம்' -> மோகன், Malayalam 'മോഹനിൽ' -> മോഹൻ: case endings glued to a name."""
    if not name or " " in name:
        return name
    for suf in ("ଙ୍କଠାରୁ", "ଙ୍କଠାରେ", "ଙ୍କଠୁ", "ଙ୍କୁ", "ଙ୍କ", "ଠାରୁ"):          # Odia
        if name.endswith(suf) and len(name) - len(suf) >= 2:
            return name[:-len(suf)]
    for suf in ("ிடமிருந்து", "ிடம்"):                                               # Tamil
        if name.endswith(suf) and len(name) - len(suf) >= 2:
            base = name[:-len(suf)]
            if len(base) >= 2 and base[-1] == "ய" and base[-2] == "்":
                return base[:-1]                                                      # சஞ்சய்யிடம் -> சஞ்சய்
            return base + "்" if "\u0b95" <= base[-1] <= "\u0bb9" else base
    for suf in ("ിന്റെ", "ിനോട്", "ിൽ", "ിന്", "ിനു"):                                # Malayalam
        if name.endswith(suf) and len(name) - len(suf) >= 2:
            base = name[:-len(suf)]
            if base[-1] == "ന":
                return base[:-1] + "ൻ"
            return base + "്" if "\u0d15" <= base[-1] <= "\u0d39" else base
    # lang: Gujarati / Assamese / Marathi case endings glued to a name (રમેશે, মোহনৰ, रमेशने)
    if " " not in name and len(name) >= 4:
        for lo, hi, sufs in ((0x0A80, 0x0AFF, ("ને", "થી", "ે")), (0x0980, 0x09FF, ("ৰ", "ে", "ক")),
                             (0x0900, 0x097F, ("ने", "ला", "कडून"))):
            if lo <= ord(name[0]) <= hi:
                for suf in sufs:
                    if name.endswith(suf) and len(name) - len(suf) >= 2:
                        return name[:-len(suf)]
    return name


def _find_contractor(text: str) -> Optional[str]:
    for m in CONTRACTOR_RE.finditer(text):
        name = _clean_name(m["n"])
        words = name.split()
        if not words or _not_a_name(words[0]):
            continue
        # keep a 2nd word only when capitalised and not a stopword
        if len(words) > 1 and _not_a_name(words[1]):
            name = words[0]
        return _strip_case_suffix(name)
    for m in CONTRACTOR_BEFORE_RE.finditer(text):
        name = _clean_name(m["n"])
        if name and not _not_a_name(name):
            return _strip_case_suffix(name)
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
# number words -> digits (all 8 languages) live in rule_numbers.py


NO_WORK_KW = ["kaam nahi mila", "kaam nahin mila", "kaam nahi tha", "kaam nahi mili", "work nahi mila",
              "no work", "did not get work", "didn't get work", "was no work", "got no work",
              "काम नहीं मिला", "काम नहीं मिली", "काम नहीं था", "आज काम नहीं", "কাজ পাইনি", "কাজ নেই",
              "କାମ ମିଳିଲା ନାହିଁ", "କାମ ନାହିଁ", "வேலை கிடைக்கவில்லை", "வேலை இல்லை",
              "పని దొరకలేదు", "పని లేదు", "ಕೆಲಸ ಸಿಗಲಿಲ್ಲ", "ಕೆಲಸ ಇಲ್ಲ", "ജോലി കിട്ടിയില്ല", "ജോലി ഇല്ല",
              # more phrasings / dialects
              "काम नहीं मिल", "काम ना मिल", "काम ना पइनी", "काम ना पाइनी", "काम ना पावल", "काम ना रहल", "काम नइखे", "काम नाहीं मिल", "kaam na mila",
              "kaam na milal", "kaam nahi mil", "kaam nahin mil", "kaam nhi mila", "work not available",
              "কাজ ছিল না", "কাজ পাইনি", "কাজ পাওয়া যায়নি", "କାମ ନ ଥିଲା", "କାମ ମିଳିଲା ନାହିଁ", "କାମ ମିଳିଲାନି",
              "କାମ ମିଳି ନାହିଁ", "କାମ ନଥିଲା", "வேலை கிடைக்கல", "வேலை இல்லாமல்", "வேலை இல்லாததால்", "పని దొరకలేదు",
              "పని లేకుండా", "పని ఇవ్వలేదు", "ಕೆಲಸ ಇರಲಿಲ್ಲ", "ಕೆಲಸ ಸಿಕ್ಕಿಲ್ಲ", "ಕೆಲಸ ಇರಲಿಲ್ಲ",
              "ജോലി ഇല്ലായിരുന്നു", "ജോലി കിട്ടിയില്ല", "ജോലി ഇല്ലാതിരുന്നു"]
TOLD_LEAVE_KW = ["nikal diya", "nikaal diya", "nikal diye", "nikaal diye", "nikal di", "kaam se nikal",
                 "kaam se hata", "hata diya", "told me to leave", "told to leave", "asked me to leave",
                 "sacked", "fired", "terminated", "निकाल दिया", "निकाल दिए", "काम से निकाल", "हटा दिया",
                 "বের করে দিয়েছে", "বের করে দিল", "ছাড়িয়ে দিয়েছে", "ବାହାର କରିଦେଲେ", "କାମରୁ ବାହାର",
                 "வேலையிலிருந்து நீக்கி", "வேலையை விட்டு நீக்கி", "வெளியே அனுப்பி", "తీసేశారు",
                 "పంపించేశారు", "ಕೆಲಸದಿಂದ ತೆಗೆದ", "ತೆಗೆದುಹಾಕಿ", "പുറത്താക്കി", "പിരിച്ചുവിട്ടു",
                 # Odia
                 "କାଢ଼ି ଦେଲେ", "କାଢି ଦେଲେ", "ଛଡ଼ାଇ ଦେଲେ", "ଛଡାଇ ଦେଲେ", "ବାହାର କରି", "କାମରୁ ହଟାଇ", "କାମ ଛାଡ଼ିବାକୁ କହିଲେ",
                 "କାମ ଛାଡିବାକୁ କହିଲେ", "ଆସିବାକୁ ମନା",
                 # Tamil
                 "நிறுத்திவிட்டார்", "நிறுத்தி விட்டார்", "வேலையில் இருந்து நிறுத்த", "வேலையை விட்டு போகச்",
                 "வேலையை விட்டு போக", "போகச் சொல்லி", "வேலை நீக்க", "வெளியேற்றி", "வேலைக்கு வர வேண்டாம்",
                 "வராதே என்று", "வர வேண்டாம்",
                 # Telugu
                 "తీసేశారు", "తీసివేశారు", "పని మానేయమ", "పని మానేయ", "మానేయమన్నారు", "పని నుండి తీసేసారు",
                 "పనికి రావద్దు", "వెళ్ళిపొమ్మ", "బయటకు పంపా",
                 # Kannada
                 "ಕೆಲಸ ಬಿಡಲು ಹೇಳಿ", "ಕೆಲಸ ಬಿಡು ಎಂದ", "ಕೆಲಸಕ್ಕೆ ಬರಬೇಡ", "ಬರಬೇಡ", "ಕೆಲಸದಿಂದ ತೆಗೆ", "ಹೊರಗೆ ಹಾಕಿ",
                 "ಕೆಲಸದಿಂದ ಕಿತ್ತು", "ಕೆಲಸದಿಂದ ಬಿಡಿಸ", "ಕೆಲಸದಿಂದ ಕಳುಹಿಸ",
                 # Malayalam
                 "പറഞ്ഞുവിട്ടു", "ജോലി നിർത്താൻ പറഞ്ഞു", "ജോലിയിൽ നിന്ന് ഒഴിവാക്കി", "ജോലിക്ക് വരണ്ട",
                 "ജോലി മതിയാക്കാൻ പറഞ്ഞു", "പുറത്താക്കി", "ജോലിയിൽ നിന്ന് പിരിച്ചു",
                 # Hindi / Bhojpuri / English
                 "काम पर आने से मना", "काम पर मत आना", "काम छोड़ने को कहा", "काम से हटा", "भगा दिया",
                 "kaam par mat aana", "kaam chhodne ko kaha", "bhaga diya",
                 "kicked me out", "threw me out", "laid me off", "laid off", "let me go", "dismissed me",
                 "removed me from", "not to come to work", "not to come back", "stop coming", "stop me coming",
                 "don't come to work", "do not come to work", "asked me to stop", "told me to stop",
                 "asked me to quit", "told me to quit", "asked me to go", "told me to go", "no longer need me",
                 "no longer want me"]
_TOLD_LEAVE_EN = (r"\b(?:told|asked|ordered|made)\s+(?:me|us)\s+(?:to\s+)?(?:leave|go|quit|stop|go\s+home)\b"
                  r"|\bsend\s+me\s+away\b|\b(?:sent|send)\s+me\s+(?:home|away)\b")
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
             "பிடித்தார்", "பிடிச்சு", "కోత", "ಕಡಿತ", "കിഴിവ്", "പിടിച്ചു",
             # Tamil
             "பிடித்துக்", "கட்டிங்", "கட் செய்", "கட் பண்ணி", "பிடித்து கொண்டார்", "பிடித்துக் கொண்டார்", "கழித்தார்", "கழித்து", "கழிவு", "குறைத்தார்",
             "குறைத்து",
             # Telugu
             "కట్ చేశారు", "కట్ చేసారు", "కట్ చేసి", "కోత పెట్టారు", "తగ్గించారు", "తగ్గించి", "కోసేశారు", "కట్ చేశాడు",
             # Kannada
             "ಕಡಿತ ಮಾಡಿ", "ಕಟ್ ಮಾಡಿ", "ಕಡಿಮೆ ಮಾಡಿ", "ಕಟ್ಟು ಮಾಡಿ",
             # Malayalam
             "കുറച്ചു", "പിടിച്ചുവച്ചു", "കട്ട് ചെയ്തു", "കിഴിച്ചു",
             # Odia
             "କାଟି ନେଲେ", "କାଟି ଦେଲେ", "କଟାଯାଇଛି", "କାଟିଲେ", "କାଟି ରଖିଲେ",
             # Bengali
             "কেটে নিল", "কেটে রাখল", "কেটে রেখেছে", "কেটে নিয়েছে", "কাটা হয়েছে",
             # Hindi
             "पैसे काटे", "काट दिए", "काट दिया", "काटे गए", "kaat diye", "kaat diya", "kat gaye", "docked"]
_DEDUCT_EN = r"\bcut(?:ting)?\b(?=[^.;,]{0,30}\d)|\bcut(?:ting)?\b[^.;,]{0,20}\b(?:pay|wages?|salary|money)\b"
KHARCHI_KW = ["kharchi", "kharchee", "kharcha", "kharch", "pocket money", "for expenses", "expenses",
              "खर्ची", "खर्चा", "खर्च", "খরচি", "খরচ", "ଖର୍ଚ୍ଚି", "ଖର୍ଚ୍ଚ", "செலவுக்கு", "செலவு",
              "ఖర్చులకు", "ఖర్చు", "ಖರ್ಚಿಗೆ", "ಖರ್ಚು", "ചെലവിന്", "ചെലവ്"]
_NO_WORK_EN = (r"\b(?:did\s*not|didn't|do\s*not|don't|have\s*not|haven't|could\s*not|couldn't|cannot|never)\s+"
               r"(?:get|got|find|found|have|had)\s+(?:any\s+|the\s+|a\s+)?(?:work|job)\b|\bno\s+(?:work|job)\b")
NO_WORK_KW += LK.NO_WORK; TOLD_LEAVE_KW += LK.TOLD_LEAVE; SETTLE_KW += LK.SETTLE  # lang:
WITHHELD_KW += LK.WITHHELD; DEDUCT_KW += LK.DEDUCT; KHARCHI_KW += LK.KHARCHI  # lang:
NO_WORK_RE = re.compile(_alt(NO_WORK_KW) + "|" + _NO_WORK_EN, re.IGNORECASE)
TOLD_LEAVE_RE = re.compile(_alt(TOLD_LEAVE_KW) + "|" + _TOLD_LEAVE_EN, re.IGNORECASE)
SETTLE_RE = re.compile(_alt(SETTLE_KW), re.IGNORECASE)
WITHHELD_RE = re.compile(_alt(WITHHELD_KW), re.IGNORECASE)
DEDUCT_RE = re.compile(_alt(DEDUCT_KW, stem=True) + "|" + _DEDUCT_EN, re.IGNORECASE)
KHARCHI_RE = re.compile(_alt(KHARCHI_KW, stem=True), re.IGNORECASE)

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
        if n and n.lower() not in PAYER_STOP and not _not_a_name(n) and not _TITLE_RE.match(n):
            return _strip_case_suffix(n)
    return None


def rule_extract(transcript: str, today: Optional[date] = None) -> dict:
    """Rule-based parse. Returns a dict with all Draft fields (None = unknown)."""
    today = today or date.today()
    text = normalize_digits(unicodedata.normalize("NFC", transcript or ""))
    from . import utr as _utr  # utr: lift the reference number out first, so its digits are never an amount or hours
    utr_val, text = _utr.extract(text)
    text = normalize_numbers(text)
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
    out["utr"] = utr_val  # utr:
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
  "reason": "why money was deducted, or null",
  "utr": "UPI / bank payment reference number (UTR, RRN, transaction id) ONLY if the worker said one, else null"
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
- utr: a reference number said after words like UTR / reference / ref / transaction id (12 digits for UPI, or
  16-22 letters and digits). It is NOT an amount and NOT hours: never put its digits in any other field.
  Copy it exactly (digits only, as spoken); if it is unclear or incomplete use null. Never invent one.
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
    from . import utr as _utr  # utr: the rule parser lifts a clear reference number out; the model never sees its digits
    rule_utr, shown = _utr.extract(normalize_digits(unicodedata.normalize("NFC", transcript or "")))
    if rule_utr:
        shown = re.sub(r" {3,}", " [reference number] ", shown, count=1)
    else:
        shown = transcript
    content = sarvam.chat([{"role": "system", "content": system},
                           {"role": "user", "content": f"Language: {language}\nNote: {shown}"}],
                          # sarvam-105b always reasons first (~1-2k tokens even at "low");
                          # a small cap leaves content empty with finish_reason=length.
                          max_tokens=4000)
    raw = _parse_llm_json(content)
    draft = Draft(**{k: raw.get(k) for k in DRAFT_FIELDS if raw.get(k) is not None}).model_dump()
    draft["contractor"] = _strip_titles(draft["contractor"])
    if rule_utr:  # utr: the deterministic parse of the transcript beats the model's copy
        draft["utr"] = rule_utr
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
