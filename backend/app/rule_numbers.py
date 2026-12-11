"""Spoken number words -> digits for the offline rule parser (8 languages, native script + romanized).

normalize_numbers("saade teen sau") == "350"; "দুই হাজার" -> "2000"; "ஐநூறு" -> "500"; "ఐదు వందల" -> "500".

Only phrases that contain a multiplier (sau/hazaar/হাজার/...), a fraction word (dedh/আড়াই/...) or a fused
number word (ஐநூறு, ಐನೂರು, അഞ്ഞൂറ്) are touched, so plain "do" / "ek" / "teen baje" stay as they are.
A bare unit word directly before an hours word ("दस घंटा", "five hours") also becomes a digit.
Nothing is guessed: unknown words end a phrase and leave the text unchanged.
"""
import re
import unicodedata
from typing import Optional

from .number_words import _HI

# kinds: u unit (adds) | f fused whole value (adds, marks a number) | s fraction word (1.5, 2.5) |
#        h "saade" (+0.5 before the multiplier) | q "sawa" (+0.25) | pq "paune" (-0.25) | m multiplier
LEX: dict = {}


def _add(kind: str, words, value: float = 0, need_prefix: bool = False) -> None:
    for w in words.split() if isinstance(words, str) else words:
        LEX[_key(w)] = (kind, value, need_prefix)


def _key(w: str) -> str:
    return unicodedata.normalize("NFC", w).replace("‌", "").replace("‍", "").lower()


def _units(spec: dict, kind: str = "u") -> None:
    for v, ws in spec.items():
        _add(kind, ws, v)


# ----- Hindi / Bhojpuri (Devanagari 1-99 from number_words, romanized common forms)
for _i, _w in enumerate(_HI):
    if _i:
        _add("u", [_w], _i)
_units({
    1: "ek एक", 2: "do दो", 3: "teen तीन", 4: "char chaar चार", 5: "paanch panch paach panj पांच पाँच",
    6: "chhe chhah che chah छह छः छे", 7: "saat सात", 8: "aath aat आठ", 9: "nau नौ", 10: "das दस",
    11: "gyarah ग्यारह", 12: "barah बारह", 13: "terah तेरह", 14: "chaudah चौदह", 15: "pandrah पंद्रह",
    16: "solah सोलह", 17: "satrah सत्रह", 18: "atharah अठारह", 19: "unnis उन्नीस", 20: "bees bis बीस",
    25: "pachees pachchis पच्चीस", 30: "tees तीस", 40: "chalis chaalis चालीस", 50: "pachas पचास",
    60: "saath साठ", 70: "sattar सत्तर", 80: "assi अस्सी", 90: "nabbe नब्बे"})
_add("m", "sau सौ", 100)
_add("m", "hazaar hazar hajar हज़ार हजार", 1000)
_add("m", "lakh लाख", 100000)
_add("s", "dedh डेढ़ डेढ", 1.5)
_add("s", "dhai dhaai adhai ढाई अढ़ाई अढाई", 2.5)
_add("h", "saade sade saadhe साढ़े साढे साड़े")
_add("q", "sawa sava सवा", 0.25)
_add("pq", "paune pauna paun पौने पौन", -0.25)

# ----- English
_units({1: "one", 2: "two", 3: "three", 4: "four", 5: "five", 6: "six", 7: "seven", 8: "eight", 9: "nine",
        10: "ten", 11: "eleven", 12: "twelve", 13: "thirteen", 14: "fourteen", 15: "fifteen", 16: "sixteen",
        17: "seventeen", 18: "eighteen", 19: "nineteen", 20: "twenty", 30: "thirty", 40: "forty", 50: "fifty",
        60: "sixty", 70: "seventy", 80: "eighty", 90: "ninety"})
_add("m", "hundred", 100)
_add("m", "thousand", 1000)
_add("m", "lakh lakhs", 100000)

# ----- Bengali
_units({1: "এক", 2: "দুই দু", 3: "তিন", 4: "চার", 5: "পাঁচ পাচ", 6: "ছয় ছয় ছ", 7: "সাত", 8: "আট", 9: "নয়",
        10: "দশ", 11: "এগারো", 12: "বারো", 13: "তেরো", 14: "চৌদ্দ", 15: "পনেরো", 16: "ষোলো", 17: "সতেরো",
        18: "আঠারো", 19: "উনিশ", 20: "বিশ", 30: "ত্রিশ", 40: "চল্লিশ", 50: "পঞ্চাশ", 60: "ষাট", 70: "সত্তর",
        80: "আশি", 90: "নব্বই"})
_add("m", "শো শ", 100, need_prefix=True)
_add("m", "হাজার", 1000)
_add("m", "লাখ লক্ষ", 100000)
_add("s", "দেড় দেড়", 1.5)
_add("s", "আড়াই আড়াই", 2.5)
_add("h", "সাড়ে সাড়ে")
_add("q", "সওয়া সোয়া", 0.25)
_add("pq", "পৌনে", -0.25)

# ----- Odia
_units({1: "ଏକ", 2: "ଦୁଇ", 3: "ତିନି ତିନୀ", 4: "ଚାରି", 5: "ପାଞ୍ଚ", 6: "ଛଅ", 7: "ସାତ", 8: "ଆଠ", 9: "ନଅ",
        10: "ଦଶ", 11: "ଏଗାର", 12: "ବାର", 13: "ତେର", 14: "ଚଉଦ", 15: "ପନ୍ଦର", 16: "ଷୋହଳ", 17: "ସତର", 18: "ଅଠର",
        19: "ଊଣେଇଶ", 20: "କୋଡ଼ିଏ", 30: "ତିରିଶ", 40: "ଚାଳିଶ", 50: "ପଚାଶ", 60: "ଷାଠିଏ", 70: "ସତୁରୀ", 80: "ଅଶୀ",
        90: "ନବେ"})
_add("m", "ଶହ", 100, need_prefix=True)
_add("m", "ଶହେ", 100)
_add("m", "ହଜାର", 1000)
_add("m", "ଲକ୍ଷ", 100000)
_add("s", "ଦେଢ଼ ଦେଢ", 1.5)
_add("s", "ଅଢ଼େଇ ଅଢେଇ", 2.5)
_add("h", "ସାଢ଼େ ସାଢେ")

# ----- Tamil
_units({1: "ஒன்று ஒரு", 2: "இரண்டு இரு", 3: "மூன்று", 4: "நான்கு நாலு", 5: "ஐந்து அஞ்சு", 6: "ஆறு", 7: "ஏழு",
        8: "எட்டு", 9: "ஒன்பது ஒம்பது", 10: "பத்து", 11: "பதினொன்று", 12: "பன்னிரண்டு", 20: "இருபது",
        30: "முப்பது", 40: "நாற்பது", 50: "ஐம்பது", 60: "அறுபது", 70: "எழுபது", 80: "எண்பது", 90: "தொண்ணூறு"})
_add("m", "நூறு நூற்று", 100)
_add("m", "ஆயிரம் ஆயிரத்து", 1000)
_add("m", "லட்சம் இலட்சம்", 100000)
_add("s", "ஒன்றரை", 1.5)
_add("s", "இரண்டரை", 2.5)
_units({200: "இருநூறு", 300: "முந்நூறு", 400: "நானூறு", 500: "ஐநூறு", 600: "அறுநூறு", 700: "எழுநூறு",
        800: "எண்ணூறு", 900: "தொள்ளாயிரம்", 2000: "இரண்டாயிரம்", 3000: "மூவாயிரம்", 4000: "நாலாயிரம் நான்காயிரம்",
        5000: "ஐயாயிரம்", 6000: "ஆறாயிரம்", 7000: "ஏழாயிரம்", 8000: "எட்டாயிரம்", 9000: "ஒன்பதாயிரம்",
        10000: "பத்தாயிரம்"}, "f")

# ----- Telugu
_units({1: "ఒకటి ఒక", 2: "రెండు", 3: "మూడు", 4: "నాలుగు", 5: "ఐదు అయిదు", 6: "ఆరు", 7: "ఏడు", 8: "ఎనిమిది",
        9: "తొమ్మిది", 10: "పది", 11: "పదకొండు", 12: "పన్నెండు", 13: "పదమూడు", 14: "పధ్నాలుగు", 15: "పదిహేను",
        16: "పదహారు", 17: "పదిహేడు", 18: "పద్దెనిమిది", 19: "పంతొమ్మిది", 20: "ఇరవై", 30: "ముప్పై",
        40: "నలభై", 50: "యాభై", 60: "అరవై", 70: "డెబ్బై", 80: "ఎనభై", 90: "తొంభై"})
_add("m", "వంద నూరు", 100)
_add("m", "వందల వందలు", 100, need_prefix=True)
_add("m", "వెయ్యి వేయి", 1000)
_add("m", "వేల వేలు", 1000, need_prefix=True)
_add("m", "లక్ష", 100000)
_add("s", "ఒకటిన్నర", 1.5)
_add("s", "రెండున్నర", 2.5)
_units({200: "రెండొందలు", 300: "మూడొందలు", 400: "నాలుగొందలు", 500: "ఐదొందలు అయిదొందలు", 600: "ఆరొందలు",
        700: "ఏడొందలు", 800: "ఎనిమిదొందలు", 900: "తొమ్మిదొందలు"}, "f")

# ----- Kannada
_units({1: "ಒಂದು", 2: "ಎರಡು", 3: "ಮೂರು", 4: "ನಾಲ್ಕು", 5: "ಐದು ಅಯ್ದು", 6: "ಆರು", 7: "ಏಳು", 8: "ಎಂಟು",
        9: "ಒಂಬತ್ತು", 10: "ಹತ್ತು", 11: "ಹನ್ನೊಂದು", 12: "ಹನ್ನೆರಡು", 13: "ಹದಿಮೂರು", 14: "ಹದಿನಾಲ್ಕು",
        15: "ಹದಿನೈದು", 16: "ಹದಿನಾರು", 17: "ಹದಿನೇಳು", 18: "ಹದಿನೆಂಟು", 19: "ಹತ್ತೊಂಬತ್ತು", 20: "ಇಪ್ಪತ್ತು",
        30: "ಮೂವತ್ತು", 40: "ನಲವತ್ತು", 50: "ಐವತ್ತು", 60: "ಅರವತ್ತು", 70: "ಎಪ್ಪತ್ತು", 80: "ಎಂಬತ್ತು",
        90: "ತೊಂಬತ್ತು"})
_add("m", "ನೂರು", 100)
_add("m", "ಸಾವಿರ ಸಾವಿರದ", 1000)
_add("m", "ಲಕ್ಷ", 100000)
_add("s", "ಒಂದೂವರೆ", 1.5)
_add("s", "ಎರಡೂವರೆ", 2.5)
_units({200: "ಇನ್ನೂರು", 300: "ಮುನ್ನೂರು", 400: "ನಾನೂರು", 500: "ಐನೂರು", 600: "ಆರುನೂರು", 700: "ಏಳುನೂರು",
        800: "ಎಂಟುನೂರು", 900: "ಒಂಬೈನೂರು", 3.5: "ಮೂರೂವರೆ", 4.5: "ನಾಲ್ಕೂವರೆ", 5.5: "ಐದೂವರೆ"}, "f")

# ----- Malayalam
_units({1: "ഒന്ന് ഒരു", 2: "രണ്ട്", 3: "മൂന്ന്", 4: "നാല്", 5: "അഞ്ച്", 6: "ആറ്", 7: "ഏഴ്", 8: "എട്ട്",
        9: "ഒമ്പത് ഒൻപത്", 10: "പത്ത്", 11: "പതിനൊന്ന്", 12: "പന്ത്രണ്ട്", 13: "പതിമൂന്ന്", 14: "പതിനാല്",
        15: "പതിനഞ്ച്", 16: "പതിനാറ്", 17: "പതിനേഴ്", 18: "പതിനെട്ട്", 19: "പത്തൊമ്പത്", 20: "ഇരുപത്",
        30: "മുപ്പത്", 40: "നാല്പത് നാൽപത്", 50: "അമ്പത്", 60: "അറുപത്", 70: "എഴുപത്", 80: "എൺപത്",
        90: "തൊണ്ണൂറ്"})
_add("m", "നൂറ്", 100)
_add("m", "ആയിരം ആയിരത്തി", 1000)
_add("m", "ലക്ഷം", 100000)
_add("s", "ഒന്നര", 1.5)
_add("s", "രണ്ടര", 2.5)
_units({200: "ഇരുനൂറ്", 300: "മുന്നൂറ്", 400: "നാനൂറ്", 500: "അഞ്ഞൂറ്", 600: "അറുനൂറ്", 700: "എഴുനൂറ്",
        800: "എണ്ണൂറ്", 900: "തൊള്ളായിരം", 2000: "രണ്ടായിരം", 3000: "മൂവായിരം", 4000: "നാലായിരം",
        5000: "അയ്യായിരം", 6000: "ആറായിരം", 7000: "ഏഴായിരം", 8000: "എണ്ണായിരം", 9000: "ഒമ്പതിനായിരം",
        10000: "പതിനായിരം"}, "f")

# ----- lang: Marathi (Devanagari). "सातशे" / "पाचशे" = prefix + the multiplier "शे" (glued, like Bengali শো)
_units({1: "एक", 2: "दोन", 3: "तीन", 4: "चार", 5: "पाच", 6: "सहा", 7: "सात", 8: "आठ", 9: "नऊ", 10: "दहा",
        11: "अकरा", 12: "बारा", 13: "तेरा", 14: "चौदा", 15: "पंधरा", 16: "सोळा", 17: "सतरा", 18: "अठरा",
        19: "एकोणीस", 20: "वीस", 25: "पंचवीस", 30: "तीस", 40: "चाळीस", 50: "पन्नास", 60: "साठ", 70: "सत्तर",
        80: "ऐंशी", 90: "नव्वद"})
_add("m", "शे", 100, need_prefix=True)
_add("m", "शंभर", 100)
_add("s", "दीड", 1.5)
_add("s", "अडीच", 2.5)
_add("h", "साडे साडेतीन")
_add("q", "सव्वा")
_add("pq", "पावणे पाऊण")

# ----- lang: Gujarati. "સાતસો" = prefix + "સો"; "બસો" (200) is one word
_units({1: "એક", 2: "બે", 3: "ત્રણ", 4: "ચાર", 5: "પાંચ", 6: "છ", 7: "સાત", 8: "આઠ", 9: "નવ", 10: "દસ",
        11: "અગિયાર", 12: "બાર", 13: "તેર", 14: "ચૌદ", 15: "પંદર", 16: "સોળ", 17: "સત્તર", 18: "અઢાર",
        19: "ઓગણીસ", 20: "વીસ", 25: "પચ્ચીસ", 30: "ત્રીસ", 40: "ચાલીસ", 50: "પચાસ", 60: "સાઠ", 70: "સિત્તેર",
        80: "એંસી", 90: "નેવું"})
_add("m", "સો", 100)
_add("m", "હજાર", 1000)
_add("m", "લાખ", 100000)
_add("s", "દોઢ", 1.5)
_add("s", "અઢી", 2.5)
_add("h", "સાડા સાડી")
_add("q", "સવા")
_add("pq", "પોણા પોણી")
_units({200: "બસો"}, "f")

# ----- lang: Punjabi (Gurmukhi): "ਸੱਤ ਸੌ", "ਦੋ ਹਜ਼ਾਰ", "ਡੇਢ ਸੌ"
_units({1: "ਇੱਕ ਇਕ", 2: "ਦੋ", 3: "ਤਿੰਨ", 4: "ਚਾਰ", 5: "ਪੰਜ", 6: "ਛੇ", 7: "ਸੱਤ", 8: "ਅੱਠ", 9: "ਨੌਂ ਨੌ", 10: "ਦਸ",
        11: "ਗਿਆਰਾਂ", 12: "ਬਾਰਾਂ", 13: "ਤੇਰਾਂ", 14: "ਚੌਦਾਂ", 15: "ਪੰਦਰਾਂ", 16: "ਸੋਲਾਂ", 17: "ਸਤਾਰਾਂ",
        18: "ਅਠਾਰਾਂ", 19: "ਉੱਨੀ", 20: "ਵੀਹ", 25: "ਪੱਚੀ", 30: "ਤੀਹ", 40: "ਚਾਲੀ", 50: "ਪੰਜਾਹ", 60: "ਸੱਠ",
        70: "ਸੱਤਰ", 80: "ਅੱਸੀ", 90: "ਨੱਬੇ"})
_add("m", "ਸੌ ਸੈਂਕੜਾ", 100)
_add("m", "ਹਜ਼ਾਰ ਹਜਾਰ", 1000)
_add("m", "ਲੱਖ", 100000)
_add("s", "ਡੇਢ", 1.5)
_add("s", "ਢਾਈ", 2.5)
_add("h", "ਸਾਢੇ")
_add("q", "ਸਵਾ")
_add("pq", "ਪੌਣੇ ਪੌਣ")

# ----- lang: Assamese (Bengali script, Assamese letters ৰ ৱ). "পাঁচশ" = prefix + "শ"
_units({1: "এক", 2: "দুই", 3: "তিনি", 4: "চাৰি", 5: "পাঁচ", 6: "ছয়", 7: "সাত", 8: "আঠ", 9: "নৱ", 10: "দহ",
        11: "এঘাৰ", 12: "বাৰ", 13: "তেৰ", 14: "চৌদ্দ", 15: "পোন্ধৰ", 16: "ষোল্ল", 17: "সোতৰ", 18: "আঠাৰ",
        19: "ঊনৈশ", 20: "বিশ", 30: "ত্ৰিশ", 40: "চল্লিশ", 50: "পঞ্চাশ", 60: "ষাঠি", 70: "সত্তৰ", 80: "আশী",
        90: "নব্বৈ"})
_add("m", "হাজাৰ", 1000)
_add("s", "দেৰ", 1.5)
_add("s", "আঢ়ৈ আড়াই", 2.5)
_add("h", "সাঢ়ে")
_add("q", "সোৱা")

# multiplier words that may be glued to a unit/fraction prefix (পাঁচশো, ପାଞ୍ଚଶହ, ఐదువేలు, ಐದುನೂರು ...)
_GLUE_MULTS = sorted((w for w, (k, _v, _n) in LEX.items()
                      if k == "m" and not w.isascii()), key=len, reverse=True)

HOURS_WORDS = {_key(w) for w in (
    "ghante ghanta ghantey hours hour hrs hr घंटे घण्टे घंटा ঘণ্টা ঘন্টা ଘଣ୍ଟା மணிநேரம் గంటలు മണിക്കൂർ").split()}
HOURS_WORDS |= {_key(w) for w in "तास तासांचे કલાક ਘੰਟੇ ਘੰਟਾ ঘণ্টা ঘন্টা घण्टा घंटाक".split()}   # lang:
_TAMIL_HOUR = (_key("மணி"), _key("நேரம்"))
_PUNCT = ",.;।!?:()\"'“”‘’"
_TOKEN_RE = re.compile(r"\S+")
_DIGIT_RE = re.compile(r"\d+(?:\.\d+)?")


def _lookup(core: str):
    k = _key(core)
    hit = LEX.get(k)
    if hit is None and k.endswith("ു"):                  # Malayalam: അഞ്ഞൂറു == അഞ്ഞൂറ്
        hit = LEX.get(k[:-1] + "്")
    return hit


def _split_glued(core: str) -> Optional[list]:
    """'পাঁচশো' -> [('u',5), ('m',100)]; None when the token is not prefix+multiplier."""
    if core.isascii():
        return None
    k = _key(core)
    for m in _GLUE_MULTS:
        if k.endswith(m) and len(k) > len(m):
            pre = LEX.get(k[:-len(m)])
            if pre and pre[0] in ("u", "s"):
                return [pre, LEX[m]]
    return None


def _items(text: str) -> list:
    """Tokens with their span and number meaning: (start, end_of_core, token_end, parts|None, digit|None)."""
    out = []
    for m in _TOKEN_RE.finditer(text):
        tok = m.group()
        lead = len(tok) - len(tok.lstrip(_PUNCT))
        core = tok.strip(_PUNCT)
        s, e = m.start() + lead, m.start() + lead + len(core)
        parts, dig = None, None
        if core:
            if _DIGIT_RE.fullmatch(core):
                dig = float(core)
            elif (hit := _lookup(core)):
                parts = [hit]
            elif core.lower() == "and":
                parts = [("and", 0, False)]
            elif "-" in core and core.isascii() and all(_lookup(p) for p in core.split("-")):
                parts = [_lookup(p) for p in core.split("-")]       # twenty-five
            else:
                parts = _split_glued(core)
        out.append({"s": s, "e": e, "end_punct": tok[lead + len(core):] != "",
                    "core": core, "parts": parts, "dig": dig})
    return out


def _evaluate(parts: list) -> Optional[float]:
    total, cur, half, qd, seen = 0.0, 0.0, False, 0.0, False
    for kind, val, _need in parts:
        if kind == "u":
            cur += val
        elif kind == "f":
            cur += val
            seen = True
        elif kind == "s":
            cur += val
            seen = True
        elif kind == "h":
            half = True
        elif kind in ("q", "pq"):
            qd = val
        elif kind == "m":
            if half:
                cur += 0.5
            if qd:
                cur = (cur or 1) + qd
            half, qd = False, 0.0
            if val >= 1000:
                total += (cur or 1) * val
                cur = 0.0
            else:
                cur = (cur or 1) * val
            seen = True
    return total + cur if seen else None


def _fmt(v: float) -> str:
    return str(int(v)) if v == int(v) else str(v)


def normalize_numbers(text: str) -> str:
    """Replace number-word phrases with digits ('dhai hazaar' -> '2500'); everything else is untouched."""
    if not text:
        return text
    items = _items(text)
    edits = []   # (start, end, replacement)
    i, n = 0, len(items)
    while i < n:
        it = items[i]
        if it["parts"] is None and it["dig"] is None:
            i += 1
            continue
        parts, j = [], i
        while j < n:
            cur = items[j]
            if cur["dig"] is not None:
                # a digit only starts a phrase and must be followed by a multiplier ("2 hazaar")
                nxt = items[j + 1]["parts"] if j + 1 < n else None
                if j != i or not nxt or nxt[0][0] != "m":
                    break
                parts.append(("u", cur["dig"], False))
            elif cur["parts"] is not None:
                ps = cur["parts"]
                if ps[0][0] == "and":
                    # "one hundred and fifty": only between a multiplier and another number word
                    nxt = items[j + 1]["parts"] if j + 1 < n else None
                    if not parts or parts[-1][0] != "m" or not nxt or nxt[0][0] == "and":
                        break
                    j += 1
                    continue
                if ps[0][0] == "m" and ps[0][2] and not parts:   # "शो"/"వేలు" need a number before them
                    break
                parts.extend(ps)
            else:
                break
            last_with_punct = cur["end_punct"]
            j += 1
            if last_with_punct:
                break
        if j == i:
            i += 1
            continue
        val = _evaluate(parts)
        if val is not None and val > 0:
            edits.append((items[i]["s"], items[j - 1]["e"], _fmt(val)))
        elif j - i >= 1 and val is None:
            # unit-only phrase right before an hours word: "दस घंटा" -> "10 घंटा"
            nxt = items[j] if j < n else None
            tot = sum(p[1] for p in parts if p[0] == "u")
            if nxt and all(p[0] == "u" for p in parts) and items[j - 1]["dig"] is None and 0 < tot <= 24 \
                    and not items[j - 1]["end_punct"]:
                k = _key(nxt["core"])
                after = items[j + 1] if j + 1 < n else None
                if k in HOURS_WORDS or (k == _TAMIL_HOUR[0] and after and _key(after["core"]) == _TAMIL_HOUR[1]):
                    edits.append((items[i]["s"], items[j - 1]["e"], _fmt(tot)))
        i = j
    for s, e, rep in reversed(edits):
        text = text[:s] + rep + text[e:]
    return text
