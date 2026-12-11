"""Numbers as spoken words for TTS (voice-accuracy).

A read-back such as "आपको 400 रुपये मिले" can be spoken digit by digit ("चार शून्य शून्य") by some voices.
For Hindi and English we turn whole numbers into words ("चार सौ", "four hundred") just before TTS;
the text shown on screen keeps its digits. Other languages are sent unchanged: Sarvam bulbul:v3
normalises digits to words for them (checked by comparing clip lengths, see the voice-accuracy notes).
"""
import re
from typing import Optional

_HI =("शून्य एक दो तीन चार पाँच छह सात आठ नौ दस ग्यारह बारह तेरह चौदह पंद्रह सोलह सत्रह अठारह उन्नीस बीस "
       "इक्कीस बाईस तेईस चौबीस पच्चीस छब्बीस सत्ताईस अट्ठाईस उनतीस तीस इकतीस बत्तीस तैंतीस चौंतीस पैंतीस "
       "छत्तीस सैंतीस अड़तीस उनतालीस चालीस इकतालीस बयालीस तैंतालीस चौंतालीस पैंतालीस छियालीस सैंतालीस "
       "अड़तालीस उनचास पचास इक्यावन बावन तिरपन चौवन पचपन छप्पन सत्तावन अट्ठावन उनसठ साठ इकसठ बासठ तिरसठ "
       "चौंसठ पैंसठ छियासठ सड़सठ अड़सठ उनहत्तर सत्तर इकहत्तर बहत्तर तिहत्तर चौहत्तर पचहत्तर छिहत्तर सतहत्तर "
       "अठहत्तर उनासी अस्सी इक्यासी बयासी तिरासी चौरासी पचासी छियासी सत्तासी अट्ठासी नवासी नब्बे इक्यानवे "
       "बानवे तिरानवे चौरानवे पंचानवे छियानवे सत्तानवे अट्ठानवे निन्यानवे").split()
assert len(_HI) == 100

_EN_ONES = ("zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen "
            "sixteen seventeen eighteen nineteen").split()
_EN_TENS = "_ _ twenty thirty forty fifty sixty seventy eighty ninety".split()


def hindi_words(n: int) -> str:
    if n < 100:
        return _HI[n]
    parts = []
    for size, word in ((10_000_000, "करोड़"), (100_000, "लाख"), (1000, "हज़ार"), (100, "सौ")):
        q, n = divmod(n, size)
        if q:
            parts.append(f"{_HI[q] if q < 100 else hindi_words(q)} {word}")
    if n:
        parts.append(_HI[n])
    return " ".join(parts)


def english_words(n: int) -> str:
    if n < 20:
        return _EN_ONES[n]
    if n < 100:
        t, o = divmod(n, 10)
        return _EN_TENS[t] + (f" {_EN_ONES[o]}" if o else "")
    parts = []
    for size, word in ((10_000_000, "crore"), (100_000, "lakh"), (1000, "thousand"), (100, "hundred")):
        q, n = divmod(n, size)
        if q:
            parts.append(f"{english_words(q)} {word}")
    if n:
        parts.append(english_words(n))
    return " ".join(parts)


_WORDERS = {"hi-IN": hindi_words, "en-IN": english_words}
# a plain whole number, not part of a time, date, phone number, decimal or digit-letter token
_NUM = re.compile(r"(?<![\w.:/,\-])(\d{1,8})(?![\w:/\-]|[.,]\d)")


def speakable(text: str, lang: str) -> str:
    """Text for TTS: whole numbers written as words where we have a converter, else unchanged."""
    fn = _WORDERS.get(lang)
    if not fn or not text:
        return text
    return _NUM.sub(lambda m: fn(int(m.group(1))), text)


# ------------------------------------------------------------------ fix5: phone numbers said aloud

# digit words per language (native script + romanised Hindi + English); every word maps to one digit.
# Claude-written; hi / en reviewed, the rest need a native speaker (docs/dev/LANGUAGES.md).
_DIGIT_WORDS = {
    0: "zero oh o shunya sunna जीरो ज़ीरो शून्य শূন্য ଶୂନ୍ୟ பூஜ்ஜியம் சுழியம் ஜீரோ సున్నా జీరో ಸೊನ್ನೆ ಜೀರೋ പൂജ്യം സീറോ "
       "શૂન્ય ਜ਼ੀਰੋ ਸਿਫ਼ਰ ਸਿਫਰ জিৰো ଜିରୋ",
    1: "one ek एक এক ଏକ ஒன்று ఒకటి ಒಂದು ഒന്ന് એક ਇੱਕ ਇਕ",
    2: "two do दो दोन দুই ଦୁଇ இரண்டு రెండు ಎರಡು രണ്ട് બે ਦੋ",
    3: "three teen तीन তিন ତିନି ତିନ மூன்று మూడు ಮೂರು മൂന്ന് ત્રણ ਤਿੰਨ তিনি",
    4: "four char chaar चार চার ଚାରି நான்கு నాలుగు ನಾಲ್ಕು നാല് ચાર ਚਾਰ চাৰি",
    5: "five paanch panch paach पाँच पांच पाच পাঁচ ପାଞ୍ଚ ஐந்து ఐదు ಐದು അഞ്ച് પાંચ ਪੰਜ",
    6: "six chhe chhah chah छह छः छे सहा ছয় ଛଅ ஆறு ఆరు ಆರು ആറ് છ ਛੇ",
    7: "seven saat sat सात সাত ସାତ ஏழு ఏడు ಏಳು ഏഴ് સાત ਸੱਤ",
    8: "eight aath aat आठ আট ଆଠ எட்டு ఎనిమిది ಎಂಟು എട്ട് આઠ ਅੱਠ আঠ",
    9: "nine nau nao नौ नऊ নয় ନଅ ஒன்பது తొమ్మిది ಒಂಬತ್ತು ഒമ്പത് ഒൻപത് નવ ਨੌ",
}
_DOUBLE = set("double dabal dubal डबल দ্বিগুণ ডাবল ଡବଲ் டபுள் డబుల్ ಡಬಲ್ ഡബിൾ ਡਬਲ ડબલ ডবল".split())
_TRIPLE = set("triple tripal ट्रिपल ট্রিপল ଟ୍ରିପଲ டிரிபிள் ట్రిపుల్ ಟ್ರಿಪಲ್ ട്രിപ്പിൾ ਟ੍ਰਿਪਲ ટ્રિપલ".split())
_DIGIT_LOOKUP: dict = {}
for _d, _ws in _DIGIT_WORDS.items():
    for _w in _ws.split():
        _DIGIT_LOOKUP.setdefault(_w.casefold(), str(_d))
_FILL = set("aur और and plus".split())      # may sit between digit words without breaking the number


def _tokens(text: str) -> list:
    import unicodedata
    t = unicodedata.normalize("NFKC", text or "").casefold()
    out, cur = [], ""
    for ch in t:
        if unicodedata.category(ch)[0] in "LMN":
            cur += ch
        else:
            if cur:
                out.append(cur)
            cur = ""
    if cur:
        out.append(cur)
    return out


def _ascii_digits(tok: str) -> Optional[str]:
    import unicodedata
    if not tok or not all(c.isdigit() for c in tok):
        return None
    try:
        return "".join(str(unicodedata.digit(c)) for c in tok)
    except ValueError:
        return None


def _clean_phone(d: str) -> Optional[str]:
    if len(d) == 12 and d.startswith("91"):
        d = d[2:]
    elif len(d) == 11 and d.startswith("0"):
        d = d[1:]
    elif len(d) == 13 and d.startswith("091"):
        d = d[3:]
    return d if len(d) == 10 and d[0] in "6789" else None


def digit_runs(text: str) -> list:
    """utr: every run of spoken / typed digits in `text` as a digit string ("4123 4567" -> "41234567",
    "चार एक दो" -> "412", "double five" -> "55"). Shared by parse_phone and the UTR parser (utr.py)."""
    runs, cur, mult = [], [], 1
    for tok in _tokens(text):
        dg = _ascii_digits(tok)
        if dg is not None:
            cur.append(dg * mult)
            mult = 1
        elif tok in _DIGIT_LOOKUP:
            cur.append(_DIGIT_LOOKUP[tok] * mult)
            mult = 1
        elif tok in _DOUBLE:
            mult = 2
        elif tok in _TRIPLE:
            mult = 3
        elif tok in _FILL and cur:
            continue
        else:
            if cur:
                runs.append("".join(cur))
            cur, mult = [], 1
    if cur:
        runs.append("".join(cur))
    return runs


def digit_token(tok: str) -> Optional[str]:
    """utr: the digit(s) one already-casefolded token stands for ('७' -> '7', 'चार' -> '4'), or None."""
    dg = _ascii_digits(tok)
    return dg if dg is not None else _DIGIT_LOOKUP.get(tok)


def digit_multiplier(tok: str) -> int:
    """utr: 2 for 'double', 3 for 'triple' (any language), else 1."""
    return 2 if tok in _DOUBLE else 3 if tok in _TRIPLE else 1


def is_fill(tok: str) -> bool:
    return tok in _FILL


def parse_phone(text: str, lang: Optional[str] = None) -> Optional[str]:
    """A 10-digit Indian mobile number from what a worker said or typed, or None.

    Accepts digits ("98450 00000", "+91 98450-00000", "098450 00000"), digit words in the 12 languages and
    romanised Hindi / English ("नौ आठ चार पाँच शून्य ...", "nau aath chaar paanch zero zero ...", "nine eight four
    five oh oh ..."), "double five" / "डबल पाँच" / "triple", and mixes ("98450 शून्य शून्य शून्य शून्य शून्य").
    A phone number is read digit by digit: number words above nine ("ninety eight") are not digits here.
    `lang` is accepted for symmetry; the word tables are language independent."""
    for r in sorted(digit_runs(text), key=len, reverse=True):
        p = _clean_phone(r)
        if p:
            return p
    return None


def group_phone(phone: str) -> str:
    """'9845000000' -> '98450 00000' (how it is shown and read back)."""
    p = "".join(c for c in str(phone or "") if c.isdigit())
    return f"{p[:5]} {p[5:]}" if len(p) == 10 else p


def spoken_phone(phone: str) -> str:
    """Digit by digit, in two groups of five: '9 8 4 5 0, 0 0 0 0 0' (so the TTS never reads it as one big number)."""
    p = "".join(c for c in str(phone or "") if c.isdigit())
    return " ".join(p[:5]) + ", " + " ".join(p[5:]) if len(p) == 10 else p


def phone_from_args(args: dict):
    """fix5: the phone a voice tool got ('phone' may be digits, words, or only in 'transcript'): 10 digits when it
    parses, else whatever was passed (so the tool's own validation still decides)."""
    raw = args.get("phone")
    return parse_phone(str(raw or "")) or (parse_phone(args.get("transcript") or "") if not raw else None) or raw
