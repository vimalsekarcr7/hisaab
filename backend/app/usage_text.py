"""hardening: worker-facing messages for voice limits, in the 8 worker languages."""
from . import languages  # lang: registry + fallback chain

LIMIT = {   # per-worker daily quota reached
    "hi-IN": "आज की आवाज़ सीमा पूरी हो गई — आप टाइप कर सकते हैं, नमूना दबा सकते हैं या कीपैड इस्तेमाल कर सकते हैं।",
    "bn-IN": "আজকের ভয়েস সীমা শেষ — আপনি টাইপ করতে, নমুনা ট্যাপ করতে বা কীপ্যাড ব্যবহার করতে পারেন।",
    "od-IN": "ଆଜିର ଭଏସ୍ ସୀମା ପୂରଣ ହୋଇଗଲା — ଆପଣ ଟାଇପ୍ କରିପାରିବେ, ନମୁନା ଟାପ୍ କରିପାରିବେ କିମ୍ବା କୀପ୍ୟାଡ୍ ବ୍ୟବହାର କରିପାରିବେ।",
    "ta-IN": "இன்றைய குரல் வரம்பு முடிந்தது — தட்டச்சு செய்யலாம், மாதிரியைத் தொடலாம் அல்லது கீபேடைப் பயன்படுத்தலாம்.",
    "te-IN": "ఈ రోజు వాయిస్ పరిమితి పూర్తయింది — మీరు టైప్ చేయవచ్చు, నమూనాను నొక్కవచ్చు లేదా కీప్యాడ్ వాడవచ్చు.",
    "kn-IN": "ಇಂದಿನ ಧ್ವನಿ ಮಿತಿ ಮುಗಿದಿದೆ — ನೀವು ಟೈಪ್ ಮಾಡಬಹುದು, ಮಾದರಿಯನ್ನು ಒತ್ತಬಹುದು ಅಥವಾ ಕೀಪ್ಯಾಡ್ ಬಳಸಬಹುದು.",
    "ml-IN": "ഇന്നത്തെ വോയ്‌സ് പരിധി കഴിഞ്ഞു — നിങ്ങൾക്ക് ടൈപ്പ് ചെയ്യാം, സാമ്പിൾ തൊടാം അല്ലെങ്കിൽ കീപാഡ് ഉപയോഗിക്കാം.",
    "en-IN": "Voice limit reached for today — you can still type, tap a sample, or use the keypad.",
}
RESTING = {   # whole app in fallback mode (no credits / outage / daily budget)
    "hi-IN": "आवाज़ अभी आराम कर रही है — टाइप करें या टैप करें।",
    "bn-IN": "ভয়েস এখন বিশ্রামে — টাইপ করুন বা ট্যাপ করুন।",
    "od-IN": "ଭଏସ୍ ବିଶ୍ରାମରେ ଅଛି — ଟାଇପ୍ କରନ୍ତୁ କିମ୍ବା ଟାପ୍ କରନ୍ତୁ।",
    "ta-IN": "குரல் இப்போது ஓய்வில் உள்ளது — தட்டச்சு செய்யுங்கள் அல்லது தொடுங்கள்.",
    "te-IN": "వాయిస్ ప్రస్తుతం విశ్రాంతిలో ఉంది — టైప్ చేయండి లేదా నొక్కండి.",
    "kn-IN": "ಧ್ವನಿ ಈಗ ವಿಶ್ರಾಂತಿಯಲ್ಲಿದೆ — ಟೈಪ್ ಮಾಡಿ ಅಥವಾ ಟ್ಯಾಪ್ ಮಾಡಿ.",
    "ml-IN": "വോയ്‌സ് ഇപ്പോൾ വിശ്രമത്തിലാണ് — ടൈപ്പ് ചെയ്യുകയോ ടാപ്പ് ചെയ്യുകയോ ചെയ്യൂ.",
    "en-IN": "Voice is resting — type or tap instead.",
}
RATE = {
    "hi-IN": "बहुत ज़्यादा अनुरोध — कृपया थोड़ी देर रुकें।",
    "bn-IN": "অনেক বেশি অনুরোধ — একটু অপেক্ষা করুন।",
    "od-IN": "ଅତ୍ୟଧିକ ଅନୁରୋଧ — ଦୟାକରି କିଛି ସମୟ ଅପେକ୍ଷା କରନ୍ତୁ।",
    "ta-IN": "அதிக கோரிக்கைகள் — சிறிது நேரம் காத்திருங்கள்.",
    "te-IN": "చాలా అభ్యర్థనలు — కొంత సేపు ఆగండి.",
    "kn-IN": "ತುಂಬಾ ವಿನಂತಿಗಳು — ದಯವಿಟ್ಟು ಸ್ವಲ್ಪ ಕಾಯಿರಿ.",
    "ml-IN": "വളരെയധികം അഭ്യർത്ഥനകൾ — ദയവായി അല്പം കാത്തിരിക്കൂ.",
    "en-IN": "Too many requests — please wait a moment.",
}


def _pick(table: dict, lang) -> str:
    return languages.pick(table, lang if lang in languages.BY_CODE else "hi-IN", table["hi-IN"])  # lang: unknown -> Hindi as before


def limit_msg(lang) -> str:
    return _pick(LIMIT, lang)


def resting_msg(lang) -> str:
    return _pick(RESTING, lang)


def rate_msg(lang) -> str:
    return _pick(RATE, lang)


def for_reason(reason: str, lang) -> str:
    """quota_* -> the per-worker limit text; degraded / over_budget -> the 'resting' text."""
    return limit_msg(lang) if str(reason).startswith("quota") else resting_msg(lang)
