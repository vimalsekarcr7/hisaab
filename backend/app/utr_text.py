"""utr: spoken / printed texts for the UPI reference number (UTR). All 12 worker languages.
Hindi and English are reviewed; the other ten are drafts that need a native speaker (docs/dev/UTR.md)."""
from . import languages

TEXT = {
    # spoken in the read-back: the last four digits only, one by one so the voice never reads "eight thousand..."
    "ending": {
        "hi-IN": "UTR के आखिरी अंक {d}।", "en-IN": "UTR ending {d}.",
        "bn-IN": "UTR-এর শেষ অঙ্ক {d}।", "od-IN": "UTR ର ଶେଷ ଅଙ୍କ {d}।",
        "ta-IN": "UTR கடைசி எண்கள் {d}.", "te-IN": "UTR చివరి అంకెలు {d}.",
        "kn-IN": "UTR ಕೊನೆಯ ಅಂಕೆಗಳು {d}.", "ml-IN": "UTR അവസാന അക്കങ്ങൾ {d}.",
        "mr-IN": "UTR चे शेवटचे अंक {d}.", "gu-IN": "UTR ના છેલ્લા અંક {d}.",
        "pa-IN": "UTR ਦੇ ਆਖਰੀ ਅੰਕ {d}।", "as-IN": "UTR ৰ শেষৰ অংক {d}।",
    },
    "invalid": {
        "hi-IN": "यह UTR सही नहीं है। UPI रेफरेंस 12 अंकों का होता है; बैंक UTR में 16 से 22 अक्षर या अंक होते हैं।",
        "en-IN": "That is not a valid UTR. A UPI reference has 12 digits; a bank UTR has 16 to 22 letters or digits.",
        "bn-IN": "এই UTR ঠিক নয়। UPI রেফারেন্সে ১২টি অঙ্ক থাকে; ব্যাংক UTR-এ ১৬ থেকে ২২টি অক্ষর বা অঙ্ক থাকে।",
        "od-IN": "ଏହି UTR ଠିକ୍ ନୁହେଁ। UPI ରେଫରେନ୍ସରେ ୧୨ଟି ଅଙ୍କ ଥାଏ; ବ୍ୟାଙ୍କ UTR ରେ ୧୬ ରୁ ୨୨ ଅକ୍ଷର କିମ୍ବା ଅଙ୍କ ଥାଏ।",
        "ta-IN": "இந்த UTR சரியில்லை. UPI குறிப்பு எண்ணில் 12 இலக்கங்கள் இருக்கும்; வங்கி UTR-ல் 16 முதல் 22 எழுத்து அல்லது இலக்கங்கள் இருக்கும்.",
        "te-IN": "ఈ UTR సరైనది కాదు. UPI రిఫరెన్స్‌లో 12 అంకెలు ఉంటాయి; బ్యాంక్ UTRలో 16 నుండి 22 అక్షరాలు లేదా అంకెలు ఉంటాయి.",
        "kn-IN": "ಈ UTR ಸರಿಯಿಲ್ಲ. UPI ರೆಫರೆನ್ಸ್‌ನಲ್ಲಿ 12 ಅಂಕೆಗಳಿರುತ್ತವೆ; ಬ್ಯಾಂಕ್ UTR ನಲ್ಲಿ 16 ರಿಂದ 22 ಅಕ್ಷರ ಅಥವಾ ಅಂಕೆಗಳಿರುತ್ತವೆ.",
        "ml-IN": "ഈ UTR ശരിയല്ല. UPI റഫറൻസിൽ 12 അക്കങ്ങൾ ഉണ്ടാകും; ബാങ്ക് UTR-ൽ 16 മുതൽ 22 വരെ അക്ഷരങ്ങളോ അക്കങ്ങളോ ഉണ്ടാകും.",
        "mr-IN": "हा UTR बरोबर नाही. UPI संदर्भ क्रमांकात 12 अंक असतात; बँक UTR मध्ये 16 ते 22 अक्षरे किंवा अंक असतात.",
        "gu-IN": "આ UTR સાચો નથી. UPI રેફરન્સમાં 12 અંક હોય છે; બેંક UTR માં 16 થી 22 અક્ષર કે અંક હોય છે.",
        "pa-IN": "ਇਹ UTR ਸਹੀ ਨਹੀਂ ਹੈ। UPI ਰੈਫਰੈਂਸ ਵਿੱਚ 12 ਅੰਕ ਹੁੰਦੇ ਹਨ; ਬੈਂਕ UTR ਵਿੱਚ 16 ਤੋਂ 22 ਅੱਖਰ ਜਾਂ ਅੰਕ ਹੁੰਦੇ ਹਨ।",
        "as-IN": "এই UTR শুদ্ধ নহয়। UPI ৰেফাৰেন্সত ১২টা অংক থাকে; বেংক UTR ত ১৬ৰ পৰা ২২টা আখৰ বা অংক থাকে।",
    },
}


def tt(lang, key: str, **kw) -> str:
    entry = TEXT[key]
    s = languages.pick(entry, lang, entry["en-IN"])
    return s.format(**kw) if kw else s


def ending(lang, utr: str) -> str:
    """'UTR ending 8 9 0 1.' in the worker's language ('' when there is no UTR)."""
    d = " ".join((utr or "")[-4:])
    return tt(lang, "ending", d=d) if d else ""
