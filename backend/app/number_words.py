"""Numbers as spoken words for TTS (voice-accuracy).

A read-back such as "आपको 400 रुपये मिले" can be spoken digit by digit ("चार शून्य शून्य") by some voices.
For Hindi and English we turn whole numbers into words ("चार सौ", "four hundred") just before TTS;
the text shown on screen keeps its digits. Other languages are sent unchanged: Sarvam bulbul:v3
normalises digits to words for them (checked by comparing clip lengths, see the voice-accuracy notes).
"""
import re

_HI = ("शून्य एक दो तीन चार पाँच छह सात आठ नौ दस ग्यारह बारह तेरह चौदह पंद्रह सोलह सत्रह अठारह उन्नीस बीस "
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
