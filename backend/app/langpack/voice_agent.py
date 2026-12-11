"""lang: voice_agent per-language tables (GROUP_TITLES, plus the FIX_TITLE / FIX_EXAMPLES objects that voice_agent
imports from voice_correction_text) in mr, gu, pa, as. Claude-written drafts, NEED native review.
voice_agent.TEXT is the voice_agent_text.TEXT object and is covered in langpack/voice_agent_text.py."""

COMPLETE = True

GROUP_TITLES = {
    "money": {"mr-IN": "पैसा आणि हिशोब", "gu-IN": "પૈસા અને હિસાબ", "pa-IN": "ਪੈਸਾ ਅਤੇ ਹਿਸਾਬ", "as-IN": "টকা আৰু হিচাব"},
    "diary": {"mr-IN": "कामाची डायरी", "gu-IN": "કામની ડાયરી", "pa-IN": "ਕੰਮ ਦੀ ਡਾਇਰੀ", "as-IN": "কামৰ ডায়েৰী"},
    "navigation": {"mr-IN": "स्क्रीन उघडणे", "gu-IN": "સ્ક્રીન ખોલવી", "pa-IN": "ਸਕਰੀਨ ਖੋਲ੍ਹਣਾ", "as-IN": "স্ক্ৰীণ খোলা"},
    "evidence": {"mr-IN": "पुरावा", "gu-IN": "પુરાવો", "pa-IN": "ਸਬੂਤ", "as-IN": "প্ৰমাণ"},
    "safety": {"mr-IN": "सुरक्षा", "gu-IN": "સુરક્ષા", "pa-IN": "ਸੁਰੱਖਿਆ", "as-IN": "সুৰক্ষা"},
    "legal": {"mr-IN": "तक्रार आणि कायदेशीर मदत", "gu-IN": "ફરિયાદ અને કાનૂની મદદ",
              "pa-IN": "ਸ਼ਿਕਾਇਤ ਅਤੇ ਕਾਨੂੰਨੀ ਮਦਦ", "as-IN": "অভিযোগ আৰু আইনী সহায়"},
    "other": {"mr-IN": "आणखी", "gu-IN": "વધુ", "pa-IN": "ਹੋਰ", "as-IN": "অধিক"},
}

FIX_TITLE = {"mr-IN": "दुरुस्ती", "gu-IN": "સુધારવું", "pa-IN": "ਠੀਕ ਕਰਨਾ", "as-IN": "শুধৰণি"}

FIX_EXAMPLES = {
    "mr-IN": ["नाही, 500 होते", "नाही, ठेकेदार रमेश होता", "8 नाही, 10 तास", "कालचे होते", "खर्ची होती, पेमेंट नाही"],
    "gu-IN": ["ના, 500 હતા", "ના, કોન્ટ્રાક્ટર રમેશ હતા", "8 નહીં, 10 કલાક", "ગઈકાલનું હતું", "ખર્ચી હતી, પેમેન્ટ નહીં"],
    "pa-IN": ["ਨਹੀਂ, 500 ਸਨ", "ਨਹੀਂ, ਠੇਕੇਦਾਰ ਰਮੇਸ਼ ਸੀ", "8 ਨਹੀਂ, 10 ਘੰਟੇ", "ਕੱਲ੍ਹ ਦਾ ਸੀ", "ਖਰਚੀ ਸੀ, ਪੇਮੈਂਟ ਨਹੀਂ"],
    "as-IN": ["নহয়, 500 আছিল", "নহয়, ঠিকাদাৰ ৰমেশ আছিল", "8 নহয়, 10 ঘণ্টা", "কালিৰ আছিল", "খৰচি আছিল, পেমেণ্ট নহয়"],
}
