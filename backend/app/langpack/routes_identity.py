"""lang: voice-tool replies of routes/identity.py in mr, gu, pa, as. Claude-written drafts, NEED native review.

The target tables are PRIVATE (underscore) names, which the loader skips. To activate this file add these
aliases to backend/app/routes/identity.py (same objects, so nothing else changes):

    LOCKED = _LOCKED
    DISCREET_ASK = _DISCREET_ASK
    DISCREET_DONE = _DISCREET_DONE
    NO_VIEWS = _NO_VIEWS
    VIEWED = _VIEWED

Until then lookups simply fall back to Hindi.
"""

LOCKED = {
    "mr-IN": "ॲप लॉक झाले आहे.",
    "gu-IN": "એપ લોક થઈ ગઈ છે.",
    "pa-IN": "ਐਪ ਲਾਕ ਹੋ ਗਈ ਹੈ।",
    "as-IN": "এপ লক হ'ল।",
}

DISCREET_ASK = {
    True: {
        "mr-IN": "गुप्त मोड चालू करू का? ॲपचे नाव नोट्स दिसेल आणि प्रत्येक वेळी पिन विचारेल. हो म्हणा.",
        "gu-IN": "ગુપ્ત મોડ ચાલુ કરું? એપનું નામ નોટ્સ દેખાશે અને દરેક વખતે પિન માગશે. હા કહો.",
        "pa-IN": "ਗੁਪਤ ਮੋਡ ਚਾਲੂ ਕਰਾਂ? ਐਪ ਦਾ ਨਾਂ ਨੋਟਸ ਦਿਖੇਗਾ ਅਤੇ ਹਰ ਵਾਰ ਪਿੰਨ ਮੰਗੇਗਾ। ਹਾਂ ਬੋਲੋ।",
        "as-IN": "গোপন মোড চালু কৰোঁনে? এপৰ নাম নোটছ দেখুৱাব আৰু প্ৰতিবাৰ পিন বিচাৰিব। হয় কওক।",
    },
    False: {
        "mr-IN": "गुप्त मोड बंद करू का? हो म्हणा.",
        "gu-IN": "ગુપ્ત મોડ બંધ કરું? હા કહો.",
        "pa-IN": "ਗੁਪਤ ਮੋਡ ਬੰਦ ਕਰਾਂ? ਹਾਂ ਬੋਲੋ।",
        "as-IN": "গোপন মোড বন্ধ কৰোঁনে? হয় কওক।",
    },
}

DISCREET_DONE = {
    True: {
        "mr-IN": "गुप्त मोड चालू आहे.",
        "gu-IN": "ગુપ્ત મોડ ચાલુ છે.",
        "pa-IN": "ਗੁਪਤ ਮੋਡ ਚਾਲੂ ਹੈ।",
        "as-IN": "গোপন মোড চালু আছে।",
    },
    False: {
        "mr-IN": "गुप्त मोड बंद आहे.",
        "gu-IN": "ગુપ્ત મોડ બંધ છે.",
        "pa-IN": "ਗੁਪਤ ਮੋਡ ਬੰਦ ਹੈ।",
        "as-IN": "গোপন মোড বন্ধ আছে।",
    },
}

NO_VIEWS = {
    "mr-IN": "तुमची नोंद आतापर्यंत कोणीही पाहिलेली नाही.",
    "gu-IN": "તમારો રેકોર્ડ અત્યાર સુધી કોઈએ જોયો નથી.",
    "pa-IN": "ਤੁਹਾਡਾ ਰਿਕਾਰਡ ਹੁਣ ਤੱਕ ਕਿਸੇ ਨੇ ਨਹੀਂ ਦੇਖਿਆ।",
    "as-IN": "আপোনাৰ ৰেকৰ্ড এতিয়ালৈকে কোনেও চোৱা নাই।",
}

VIEWED = {
    "mr-IN": "तुमची नोंद {n} वेळा पाहिली गेली. शेवटी {who} यांनी, {when}.",
    "gu-IN": "તમારો રેકોર્ડ {n} વાર જોવાયો. છેલ્લે {who} એ, {when}.",
    "pa-IN": "ਤੁਹਾਡਾ ਰਿਕਾਰਡ {n} ਵਾਰ ਦੇਖਿਆ ਗਿਆ। ਆਖ਼ਰੀ ਵਾਰ {who} ਨੇ, {when}।",
    "as-IN": "আপোনাৰ ৰেকৰ্ড {n} বাৰ চোৱা হৈছে। শেষবাৰ {who}ই, {when}।",
}
