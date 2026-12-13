"""Static text: spoken confirmation / summary templates (worker languages) and the
three-language complaint label dictionary. Works with no API key.

Worker languages : hi-IN, bn-IN, od-IN, ta-IN, te-IN, kn-IN, ml-IN, en-IN
Official langs   : kn-IN, te-IN, ta-IN, ml-IN
"""
from datetime import date
from typing import Optional

from . import languages as _languages  # lang: single registry of worker languages

WORKER_LANGUAGES = [{"code": l["code"], "label": l["label"], "stt": l["stt"], "tts": l["tts"],  # lang: from the registry
                     "translate": l["translate"]} for l in _languages.LANGUAGES]

LANG_SHORT = dict(_languages.SHORT)


def short(lang: Optional[str]) -> str:
    return LANG_SHORT.get(lang or "", "en")


def num(n) -> str:
    """Whole numbers without decimals, otherwise at most 2 decimals."""
    if n is None:
        return "0"
    n = float(n)
    return str(int(n)) if n == int(n) else f"{n:.2f}".rstrip("0").rstrip(".")


MONTHS = {
    "en": ["January", "February", "March", "April", "May", "June", "July", "August",
           "September", "October", "November", "December"],
    "hi": ["जनवरी", "फ़रवरी", "मार्च", "अप्रैल", "मई", "जून", "जुलाई", "अगस्त", "सितंबर",
           "अक्टूबर", "नवंबर", "दिसंबर"],
    "bn": ["জানুয়ারি", "ফেব্রুয়ারি", "মার্চ", "এপ্রিল", "মে", "জুন", "জুলাই", "আগস্ট",
           "সেপ্টেম্বর", "অক্টোবর", "নভেম্বর", "ডিসেম্বর"],
    "od": ["ଜାନୁଆରୀ", "ଫେବୃଆରୀ", "ମାର୍ଚ୍ଚ", "ଅପ୍ରେଲ", "ମଇ", "ଜୁନ", "ଜୁଲାଇ", "ଅଗଷ୍ଟ",
           "ସେପ୍ଟେମ୍ବର", "ଅକ୍ଟୋବର", "ନଭେମ୍ବର", "ଡିସେମ୍ବର"],
    "ta": ["ஜனவரி", "பிப்ரவரி", "மார்ச்", "ஏப்ரல்", "மே", "ஜூன்", "ஜூலை", "ஆகஸ்ட்",
           "செப்டம்பர்", "அக்டோபர்", "நவம்பர்", "டிசம்பர்"],
    "te": ["జనవరి", "ఫిబ్రవరి", "మార్చి", "ఏప్రిల్", "మే", "జూన్", "జూలై", "ఆగస్టు",
           "సెప్టెంబర్", "అక్టోబర్", "నవంబర్", "డిసెంబర్"],
    "kn": ["ಜನವರಿ", "ಫೆಬ್ರವರಿ", "ಮಾರ್ಚ್", "ಏಪ್ರಿಲ್", "ಮೇ", "ಜೂನ್", "ಜುಲೈ", "ಆಗಸ್ಟ್",
           "ಸೆಪ್ಟೆಂಬರ್", "ಅಕ್ಟೋಬರ್", "ನವೆಂಬರ್", "ಡಿಸೆಂಬರ್"],
    "ml": ["ജനുവരി", "ഫെബ്രുവരി", "മാർച്ച്", "ഏപ്രിൽ", "മേയ്", "ജൂൺ", "ജൂലൈ", "ഓഗസ്റ്റ്",
           "സെപ്റ്റംബർ", "ഒക്ടോബർ", "നവംബർ", "ഡിസംബർ"],
}


def spoken_date(lang: str, iso: Optional[str]) -> str:
    try:
        d = date.fromisoformat(iso or "")
    except ValueError:
        return iso or ""
    s = short(lang)
    return f"{d.day} {_languages.pick(MONTHS, lang, MONTHS['en'])[d.month - 1]}"  # lang: fallback chain


# --------------------------------------------------------------------------
# Spoken confirmation of one extracted entry (read back before saving)
# --------------------------------------------------------------------------
CONFIRM = {
    "hi": {
        "date": "{date} का हिसाब।", "site": "{site} पर काम।", "hours": "{hours} घंटे काम।",
        "times": "{start} से {end} तक काम।", "contractor": "ठेकेदार {contractor}।",
        "paid": "{n} रुपये मिले।", "pending": "{n} रुपये बाकी।",
        "advance": "{n} रुपये एडवांस लिया।",
        "warn": "ध्यान दें: न्यूनतम मजदूरी से {n} रुपये कम।",
        "ask": "क्या यह सही है?", "nothing": "मैं समझ नहीं पाया। कृपया दोबारा बोलें।",
    },
    "bn": {
        "date": "{date}-এর হিসাব।", "site": "{site}-এ কাজ।", "hours": "{hours} ঘণ্টা কাজ।",
        "times": "{start} থেকে {end} পর্যন্ত কাজ।", "contractor": "ঠিকাদার {contractor}।",
        "paid": "{n} টাকা পেয়েছেন।", "pending": "{n} টাকা বাকি।",
        "advance": "{n} টাকা অগ্রিম নিয়েছেন।",
        "warn": "সতর্কতা: ন্যূনতম মজুরির চেয়ে {n} টাকা কম।",
        "ask": "এটা কি ঠিক আছে?", "nothing": "বুঝতে পারিনি। অনুগ্রহ করে আবার বলুন।",
    },
    "od": {
        "date": "{date} ତାରିଖର ହିସାବ।", "site": "{site}ରେ କାମ।", "hours": "{hours} ଘଣ୍ଟା କାମ।",
        "times": "{start} ରୁ {end} ପର୍ଯ୍ୟନ୍ତ କାମ।", "contractor": "ଠିକାଦାର {contractor}।",
        "paid": "{n} ଟଙ୍କା ପାଇଛନ୍ତି।", "pending": "{n} ଟଙ୍କା ବାକି।",
        "advance": "{n} ଟଙ୍କା ଅଗ୍ରୀମ ନେଇଛନ୍ତି।",
        "warn": "ସତର୍କ: ନ୍ୟୂନତମ ମଜୁରିଠାରୁ {n} ଟଙ୍କା କମ୍।",
        "ask": "ଏହା ଠିକ୍ କି?", "nothing": "ବୁଝିପାରିଲି ନାହିଁ। ଦୟାକରି ପୁଣି କୁହନ୍ତୁ।",
    },
    "ta": {
        "date": "{date} கணக்கு.", "site": "வேலை இடம் {site}.", "hours": "{hours} மணி நேரம் வேலை.",
        "times": "{start} முதல் {end} வரை வேலை.", "contractor": "மேஸ்திரி {contractor}.",
        "paid": "{n} ரூபாய் கிடைத்தது.", "pending": "{n} ரூபாய் பாக்கி.",
        "advance": "{n} ரூபாய் அட்வான்ஸ் வாங்கினீர்கள்.",
        "warn": "கவனிக்கவும்: குறைந்தபட்ச ஊதியத்தை விட {n} ரூபாய் குறைவு.",
        "ask": "இது சரியா?", "nothing": "புரியவில்லை. தயவுசெய்து மீண்டும் சொல்லுங்கள்.",
    },
    "te": {
        "date": "{date} లెక్క.", "site": "పని స్థలం {site}.", "hours": "{hours} గంటలు పని.",
        "times": "{start} నుండి {end} వరకు పని.", "contractor": "మేస్త్రి {contractor}.",
        "paid": "{n} రూపాయలు వచ్చాయి.", "pending": "{n} రూపాయలు బాకీ.",
        "advance": "{n} రూపాయలు అడ్వాన్స్ తీసుకున్నారు.",
        "warn": "గమనిక: కనీస వేతనం కంటే {n} రూపాయలు తక్కువ.",
        "ask": "ఇది సరైనదేనా?", "nothing": "అర్థం కాలేదు. దయచేసి మళ్ళీ చెప్పండి.",
    },
    "kn": {
        "date": "{date} ಲೆಕ್ಕ.", "site": "ಕೆಲಸದ ಸ್ಥಳ {site}.", "hours": "{hours} ಗಂಟೆ ಕೆಲಸ.",
        "times": "{start} ರಿಂದ {end} ರವರೆಗೆ ಕೆಲಸ.", "contractor": "ಮೇಸ್ತ್ರಿ {contractor}.",
        "paid": "{n} ರೂಪಾಯಿ ಸಿಕ್ಕಿದೆ.", "pending": "{n} ರೂಪಾಯಿ ಬಾಕಿ.",
        "advance": "{n} ರೂಪಾಯಿ ಮುಂಗಡ ತೆಗೆದುಕೊಂಡಿದ್ದೀರಿ.",
        "warn": "ಗಮನಿಸಿ: ಕನಿಷ್ಠ ವೇತನಕ್ಕಿಂತ {n} ರೂಪಾಯಿ ಕಡಿಮೆ.",
        "ask": "ಇದು ಸರಿಯೇ?", "nothing": "ಅರ್ಥವಾಗಲಿಲ್ಲ. ದಯವಿಟ್ಟು ಮತ್ತೆ ಹೇಳಿ.",
    },
    "ml": {
        "date": "{date}-ലെ കണക്ക്.", "site": "ജോലി സ്ഥലം {site}.", "hours": "{hours} മണിക്കൂർ ജോലി.",
        "times": "{start} മുതൽ {end} വരെ ജോലി.", "contractor": "കരാറുകാരൻ {contractor}.",
        "paid": "{n} രൂപ കിട്ടി.", "pending": "{n} രൂപ ബാക്കി.",
        "advance": "{n} രൂപ അഡ്വാൻസ് വാങ്ങി.",
        "warn": "ശ്രദ്ധിക്കുക: മിനിമം കൂലിയേക്കാൾ {n} രൂപ കുറവ്.",
        "ask": "ഇത് ശരിയാണോ?", "nothing": "മനസ്സിലായില്ല. ദയവായി വീണ്ടും പറയൂ.",
    },
    "en": {
        "date": "Entry for {date}.", "site": "Work at {site}.", "hours": "{hours} hours of work.",
        "times": "Worked from {start} to {end}.", "contractor": "Contractor {contractor}.",
        "paid": "You received {n} rupees.", "pending": "{n} rupees pending.",
        "advance": "You took an advance of {n} rupees.",
        "warn": "Warning: {n} rupees below the minimum wage.",
        "ask": "Is this correct?", "nothing": "I could not understand. Please say it again.",
    },
}


def confirmation_text(lang: str, draft: dict, shortfall: float = 0.0) -> str:
    t = _languages.pick(CONFIRM, lang, CONFIRM["en"])  # lang: fallback chain
    parts = []
    if draft.get("work_date"):
        parts.append(t["date"].format(date=spoken_date(lang, draft["work_date"])))
    if draft.get("site"):
        parts.append(t["site"].format(site=draft["site"]))
    if draft.get("hours") is not None:
        parts.append(t["hours"].format(hours=num(draft["hours"])))
    elif draft.get("start_time") and draft.get("end_time"):
        parts.append(t["times"].format(start=draft["start_time"], end=draft["end_time"]))
    if draft.get("contractor"):
        parts.append(t["contractor"].format(contractor=draft["contractor"]))
    for key in ("paid", "pending", "advance"):
        v = draft.get({"paid": "amount_paid", "pending": "amount_pending", "advance": "advance"}[key])
        if v:
            parts.append(t[key].format(n=num(v)))
    # nothing understood besides the default date
    informative = any(draft.get(k) not in (None, 0) for k in
                      ("site", "contractor", "hours", "start_time", "amount_paid",
                       "amount_pending", "advance"))
    if not informative:
        return t["nothing"]
    if shortfall and shortfall > 0:
        parts.append(t["warn"].format(n=num(shortfall)))
    if draft.get("utr"):  # utr: "UTR ending 8 9 0 1." before the question
        from . import utr_text
        parts.append(utr_text.ending(lang, draft["utr"]))
    parts.append(t["ask"])
    return " ".join(parts)


# --------------------------------------------------------------------------
# Spoken running-balance summary
# --------------------------------------------------------------------------
SUMMARY = {
    "hi": {
        "none": "अभी कोई हिसाब दर्ज नहीं है।",
        "earned": "आपकी कुल कमाई {earned} रुपये है।",
        "main": "आपने {days} दिन काम किया, कुल {hours} घंटे। अब तक {paid} रुपये मिले, {pending} रुपये बाकी, {advance} रुपये एडवांस लिया।",
        "owed": "ठेकेदार से आपके {net} रुपये लेने हैं।",
        "over": "आपने {net} रुपये ज़्यादा एडवांस लिया है।",
        "even": "अभी आपका कुछ बाकी नहीं है, काम का पूरा पैसा मिल चुका है।",
        "short": "{u} दिन न्यूनतम मजदूरी से कम मिली, कुल {s} रुपये कम।",
        "complaint": "आपकी शिकायत तैयार है। {days} दिन काम, {pending} रुपये बाकी, {s} रुपये न्यूनतम मजदूरी से कम। इंडिया लेबरलाइन पर 1800-833-9020 पर फ़ोन करें।",
    },
    "bn": {
        "none": "এখনো কোনো হিসাব নেই।",
        "earned": "আপনার মোট আয় {earned} টাকা।",
        "main": "আপনি {days} দিন কাজ করেছেন, মোট {hours} ঘণ্টা। এ পর্যন্ত {paid} টাকা পেয়েছেন, {pending} টাকা বাকি, {advance} টাকা অগ্রিম নিয়েছেন।",
        "owed": "ঠিকাদারের কাছে আপনার {net} টাকা পাওনা।",
        "over": "আপনি {net} টাকা বেশি অগ্রিম নিয়েছেন।",
        "even": "এখন আপনার কোনো পাওনা বাকি নেই, কাজের পুরো টাকা পেয়ে গেছেন।",
        "short": "{u} দিন ন্যূনতম মজুরির চেয়ে কম পেয়েছেন, মোট {s} টাকা কম।",
        "complaint": "আপনার অভিযোগ তৈরি। {days} দিন কাজ, {pending} টাকা বাকি, ন্যূনতম মজুরির চেয়ে {s} টাকা কম। ইন্ডিয়া লেবারলাইনে 1800-833-9020 নম্বরে ফোন করুন।",
    },
    "od": {
        "none": "ଏପର୍ଯ୍ୟନ୍ତ କୌଣସି ହିସାବ ନାହିଁ।",
        "earned": "ଆପଣଙ୍କ ମୋଟ ରୋଜଗାର {earned} ଟଙ୍କା।",
        "main": "ଆପଣ {days} ଦିନ କାମ କରିଛନ୍ତି, ମୋଟ {hours} ଘଣ୍ଟା। ଏପର୍ଯ୍ୟନ୍ତ {paid} ଟଙ୍କା ପାଇଛନ୍ତି, {pending} ଟଙ୍କା ବାକି, {advance} ଟଙ୍କା ଅଗ୍ରୀମ ନେଇଛନ୍ତି।",
        "owed": "ଠିକାଦାରଙ୍କ ପାଖରୁ ଆପଣଙ୍କର {net} ଟଙ୍କା ପାଇବାର ଅଛି।",
        "over": "ଆପଣ {net} ଟଙ୍କା ଅଧିକ ଅଗ୍ରୀମ ନେଇଛନ୍ତି।",
        "even": "ଏବେ ଆପଣଙ୍କର କିଛି ବାକି ନାହିଁ, କାମର ପୂରା ଟଙ୍କା ମିଳିଯାଇଛି।",
        "short": "{u} ଦିନ ନ୍ୟୂନତମ ମଜୁରିଠାରୁ କମ୍ ମିଳିଛି, ମୋଟ {s} ଟଙ୍କା କମ୍।",
        "complaint": "ଆପଣଙ୍କ ଅଭିଯୋଗ ପ୍ରସ୍ତୁତ। {days} ଦିନ କାମ, {pending} ଟଙ୍କା ବାକି, ନ୍ୟୂନତମ ମଜୁରିଠାରୁ {s} ଟଙ୍କା କମ୍। ଇଣ୍ଡିଆ ଲେବରଲାଇନ୍ 1800-833-9020 ରେ ଫୋନ୍ କରନ୍ତୁ।",
    },
    "ta": {
        "none": "இன்னும் கணக்கு எதுவும் இல்லை.",
        "earned": "உங்கள் மொத்த சம்பாத்தியம் {earned} ரூபாய்.",
        "main": "நீங்கள் {days} நாட்கள் வேலை செய்தீர்கள், மொத்தம் {hours} மணி நேரம். இதுவரை {paid} ரூபாய் கிடைத்தது, {pending} ரூபாய் பாக்கி, {advance} ரூபாய் அட்வான்ஸ் வாங்கினீர்கள்.",
        "owed": "மேஸ்திரியிடமிருந்து உங்களுக்கு {net} ரூபாய் வர வேண்டும்.",
        "over": "நீங்கள் {net} ரூபாய் அதிகமாக அட்வான்ஸ் வாங்கியுள்ளீர்கள்.",
        "even": "இப்போது உங்களுக்கு எதுவும் பாக்கி இல்லை, வேலைக்கான முழுப் பணமும் கிடைத்துவிட்டது.",
        "short": "{u} நாட்கள் குறைந்தபட்ச ஊதியத்தை விடக் குறைவாகக் கிடைத்தது, மொத்தம் {s} ரூபாய் குறைவு.",
        "complaint": "உங்கள் புகார் தயார். {days} நாட்கள் வேலை, {pending} ரூபாய் பாக்கி, குறைந்தபட்ச ஊதியத்தை விட {s} ரூபாய் குறைவு. இந்தியா லேபர்லைன் 1800-833-9020 எண்ணை அழையுங்கள்.",
    },
    "te": {
        "none": "ఇంకా ఏ లెక్కా నమోదు కాలేదు.",
        "earned": "మీ మొత్తం సంపాదన {earned} రూపాయలు.",
        "main": "మీరు {days} రోజులు పని చేశారు, మొత్తం {hours} గంటలు. ఇప్పటివరకు {paid} రూపాయలు వచ్చాయి, {pending} రూపాయలు బాకీ, {advance} రూపాయలు అడ్వాన్స్ తీసుకున్నారు.",
        "owed": "కాంట్రాక్టర్ నుండి మీకు {net} రూపాయలు రావాలి.",
        "over": "మీరు {net} రూపాయలు ఎక్కువ అడ్వాన్స్ తీసుకున్నారు.",
        "even": "ఇప్పుడు మీకు ఏమీ బాకీ లేదు, పనికి పూర్తి డబ్బు వచ్చేసింది.",
        "short": "{u} రోజులు కనీస వేతనం కంటే తక్కువ వచ్చింది, మొత్తం {s} రూపాయలు తక్కువ.",
        "complaint": "మీ ఫిర్యాదు సిద్ధంగా ఉంది. {days} రోజులు పని, {pending} రూపాయలు బాకీ, కనీస వేతనం కంటే {s} రూపాయలు తక్కువ. ఇండియా లేబర్‌లైన్ 1800-833-9020 కి ఫోన్ చేయండి.",
    },
    "kn": {
        "none": "ಇನ್ನೂ ಯಾವುದೇ ಲೆಕ್ಕ ದಾಖಲಾಗಿಲ್ಲ.",
        "earned": "ನಿಮ್ಮ ಒಟ್ಟು ಸಂಪಾದನೆ {earned} ರೂಪಾಯಿ.",
        "main": "ನೀವು {days} ದಿನ ಕೆಲಸ ಮಾಡಿದ್ದೀರಿ, ಒಟ್ಟು {hours} ಗಂಟೆ. ಇಲ್ಲಿಯವರೆಗೆ {paid} ರೂಪಾಯಿ ಸಿಕ್ಕಿದೆ, {pending} ರೂಪಾಯಿ ಬಾಕಿ, {advance} ರೂಪಾಯಿ ಮುಂಗಡ ತೆಗೆದುಕೊಂಡಿದ್ದೀರಿ.",
        "owed": "ಗುತ್ತಿಗೆದಾರರಿಂದ ನಿಮಗೆ {net} ರೂಪಾಯಿ ಬರಬೇಕು.",
        "over": "ನೀವು {net} ರೂಪಾಯಿ ಹೆಚ್ಚು ಮುಂಗಡ ತೆಗೆದುಕೊಂಡಿದ್ದೀರಿ.",
        "even": "ಈಗ ನಿಮಗೆ ಏನೂ ಬಾಕಿ ಇಲ್ಲ, ಕೆಲಸದ ಪೂರ್ಣ ಹಣ ಸಿಕ್ಕಿದೆ.",
        "short": "{u} ದಿನ ಕನಿಷ್ಠ ವೇತನಕ್ಕಿಂತ ಕಡಿಮೆ ಸಿಕ್ಕಿದೆ, ಒಟ್ಟು {s} ರೂಪಾಯಿ ಕಡಿಮೆ.",
        "complaint": "ನಿಮ್ಮ ದೂರು ಸಿದ್ಧವಾಗಿದೆ. {days} ದಿನ ಕೆಲಸ, {pending} ರೂಪಾಯಿ ಬಾಕಿ, ಕನಿಷ್ಠ ವೇತನಕ್ಕಿಂತ {s} ರೂಪಾಯಿ ಕಡಿಮೆ. ಇಂಡಿಯಾ ಲೇಬರ್‌ಲೈನ್ 1800-833-9020 ಗೆ ಕರೆ ಮಾಡಿ.",
    },
    "ml": {
        "none": "ഇതുവരെ കണക്കൊന്നും രേഖപ്പെടുത്തിയിട്ടില്ല.",
        "earned": "നിങ്ങളുടെ ആകെ സമ്പാദ്യം {earned} രൂപ.",
        "main": "നിങ്ങൾ {days} ദിവസം ജോലി ചെയ്തു, ആകെ {hours} മണിക്കൂർ. ഇതുവരെ {paid} രൂപ കിട്ടി, {pending} രൂപ ബാക്കി, {advance} രൂപ അഡ്വാൻസ് വാങ്ങി.",
        "owed": "കരാറുകാരനിൽ നിന്ന് നിങ്ങൾക്ക് {net} രൂപ കിട്ടാനുണ്ട്.",
        "over": "നിങ്ങൾ {net} രൂപ കൂടുതൽ അഡ്വാൻസ് വാങ്ങിയിട്ടുണ്ട്.",
        "even": "ഇപ്പോൾ നിങ്ങൾക്ക് ഒന്നും കിട്ടാനില്ല, ജോലിയുടെ മുഴുവൻ പണവും കിട്ടി.",
        "short": "{u} ദിവസം മിനിമം കൂലിയേക്കാൾ കുറവ് കിട്ടി, ആകെ {s} രൂപ കുറവ്.",
        "complaint": "നിങ്ങളുടെ പരാതി തയ്യാറാണ്. {days} ദിവസം ജോലി, {pending} രൂപ ബാക്കി, മിനിമം കൂലിയേക്കാൾ {s} രൂപ കുറവ്. ഇന്ത്യ ലേബർലൈനിൽ 1800-833-9020 എന്ന നമ്പറിൽ വിളിക്കൂ.",
    },
    "en": {
        "none": "No records yet.",
        "earned": "You have earned {earned} rupees in total.",
        "main": "You worked {days} days, {hours} hours in total. You received {paid} rupees, {pending} rupees are pending, and you took {advance} rupees as advance.",
        "owed": "The contractor owes you {net} rupees.",
        "over": "You have taken {net} rupees more advance than pending wages.",
        "even": "Nothing is owed to you right now: you have been paid for all your work.",
        "short": "On {u} days you were paid below the minimum wage, {s} rupees short in total.",
        "complaint": "Your complaint is ready. {days} days worked, {pending} rupees pending, {s} rupees below minimum wage. Call India Labourline on 1800-833-9020.",
    },
}


def spoken_summary(lang: str, s: dict) -> str:
    t = _languages.pick(SUMMARY, lang, SUMMARY["en"])  # lang: fallback chain
    if not s["days_worked"] and not s["total_advance"]:
        return t["none"]
    out = [t["main"].format(days=num(s["days_worked"]), hours=num(s["total_hours"]),
                            paid=num(s["total_paid"]), pending=num(s["total_pending"]),
                            advance=num(s["total_advance"]))]
    net = s["net_owed"]
    if net > 0:
        out.append(t["owed"].format(net=num(net)))
    elif net < 0:
        out.append(t["over"].format(net=num(-net)))
    else:
        out.append(t["even"])
    if s["underpaid_days"]:
        out.append(t["short"].format(u=num(s["underpaid_days"]), s=num(s["total_shortfall"])))
    return " ".join(out)


def complaint_spoken(lang: str, s: dict) -> str:
    t = _languages.pick(SUMMARY, lang, SUMMARY["en"])  # lang: fallback chain
    return t["complaint"].format(days=num(s["days_worked"]), pending=num(s["total_pending"]),
                                 s=num(s["total_shortfall"]))


# --------------------------------------------------------------------------
# Worker statement (complaint body) in worker languages + English
# --------------------------------------------------------------------------
STATEMENT = {
    "en": "I, {name}, worked {days} days in {city} between {start} and {end}. I received Rs {paid}; Rs {pending} is still pending and I took Rs {advance} as advance. On {u} days I was paid below the minimum wage (shortfall Rs {s}). I request action to recover my dues.",
    "hi": "मैं, {name}, ने {city} में {start} से {end} के बीच {days} दिन काम किया। मुझे ₹{paid} मिले, ₹{pending} अभी बाकी हैं और मैंने ₹{advance} एडवांस लिया है। {u} दिन मुझे न्यूनतम मजदूरी से कम मिली (कुल कमी ₹{s})। मेरी बकाया मजदूरी दिलाने की कार्रवाई की जाए।",
    "bn": "আমি, {name}, {city}-এ {start} থেকে {end}-এর মধ্যে {days} দিন কাজ করেছি। আমি ₹{paid} পেয়েছি, ₹{pending} এখনো বাকি এবং আমি ₹{advance} অগ্রিম নিয়েছি। {u} দিন আমাকে ন্যূনতম মজুরির চেয়ে কম দেওয়া হয়েছে (মোট ঘাটতি ₹{s})। আমার বকেয়া মজুরি আদায়ের ব্যবস্থা নেওয়ার অনুরোধ করছি।",
    "od": "ମୁଁ, {name}, {city}ରେ {start} ରୁ {end} ମଧ୍ୟରେ {days} ଦିନ କାମ କରିଛି। ମୁଁ ₹{paid} ପାଇଛି, ₹{pending} ଏପର୍ଯ୍ୟନ୍ତ ବାକି ଅଛି ଏବଂ ମୁଁ ₹{advance} ଅଗ୍ରୀମ ନେଇଛି। {u} ଦିନ ମୋତେ ନ୍ୟୂନତମ ମଜୁରିଠାରୁ କମ୍ ମିଳିଛି (ମୋଟ ଅଭାବ ₹{s})। ମୋର ବକେୟା ମଜୁରି ଆଦାୟ ପାଇଁ ପଦକ୍ଷେପ ନିଆଯାଉ।",
    "ta": "நான், {name}, {city} நகரில் {start} முதல் {end} வரை {days} நாட்கள் வேலை செய்தேன். எனக்கு ₹{paid} கிடைத்தது; ₹{pending} இன்னும் நிலுவையில் உள்ளது, நான் ₹{advance} முன்பணம் பெற்றுள்ளேன். {u} நாட்கள் எனக்குக் குறைந்தபட்ச ஊதியத்தை விடக் குறைவாக வழங்கப்பட்டது (மொத்தக் குறைவு ₹{s}). என் நிலுவை ஊதியத்தைப் பெற்றுத்தர நடவடிக்கை எடுக்க வேண்டுகிறேன்.",
    "te": "నేను, {name}, {city} నగరంలో {start} నుండి {end} మధ్య {days} రోజులు పని చేశాను. నాకు ₹{paid} వచ్చింది; ₹{pending} ఇంకా బకాయి ఉంది, నేను ₹{advance} అడ్వాన్స్ తీసుకున్నాను. {u} రోజులు నాకు కనీస వేతనం కంటే తక్కువ ఇచ్చారు (మొత్తం లోటు ₹{s}). నా బకాయి వేతనం ఇప్పించడానికి చర్య తీసుకోవాలని కోరుతున్నాను.",
    "kn": "ನಾನು, {name}, {city} ನಗರದಲ್ಲಿ {start} ರಿಂದ {end} ರವರೆಗೆ {days} ದಿನ ಕೆಲಸ ಮಾಡಿದ್ದೇನೆ. ನನಗೆ ₹{paid} ಸಿಕ್ಕಿದೆ; ₹{pending} ಇನ್ನೂ ಬಾಕಿ ಇದೆ ಮತ್ತು ನಾನು ₹{advance} ಮುಂಗಡ ಪಡೆದಿದ್ದೇನೆ. {u} ದಿನ ನನಗೆ ಕನಿಷ್ಠ ವೇತನಕ್ಕಿಂತ ಕಡಿಮೆ ನೀಡಲಾಗಿದೆ (ಒಟ್ಟು ಕೊರತೆ ₹{s}). ನನ್ನ ಬಾಕಿ ವೇತನ ವಸೂಲಿಗೆ ಕ್ರಮ ಕೈಗೊಳ್ಳಲು ವಿನಂತಿಸುತ್ತೇನೆ.",
    "ml": "ഞാൻ, {name}, {city} നഗരത്തിൽ {start} മുതൽ {end} വരെ {days} ദിവസം ജോലി ചെയ്തു. എനിക്ക് ₹{paid} കിട്ടി; ₹{pending} ഇനിയും കുടിശ്ശികയാണ്, ഞാൻ ₹{advance} അഡ്വാൻസ് വാങ്ങി. {u} ദിവസം എനിക്ക് മിനിമം കൂലിയേക്കാൾ കുറവാണ് നൽകിയത് (ആകെ കുറവ് ₹{s}). എന്റെ കുടിശ്ശിക വേതനം ലഭിക്കാൻ നടപടി എടുക്കണമെന്ന് അഭ്യർത്ഥിക്കുന്നു.",
}


def statement(lang: str, worker: dict, s: dict, start: str, end: str) -> str:
    t = _languages.pick(STATEMENT, lang, STATEMENT["en"])  # lang: fallback chain
    return t.format(name=worker["name"], city=worker["city"], days=num(s["days_worked"]),
                    start=start, end=end, paid=num(s["total_paid"]),
                    pending=num(s["total_pending"]), advance=num(s["total_advance"]),
                    u=num(s["underpaid_days"]), s=num(s["total_shortfall"]))


def whatsapp_text(worker: dict, s: dict, start: str, end: str, lang: str) -> str:
    """Compact share text: worker language + English."""
    local = statement(lang, worker, s, start, end) if short(lang) != "en" else ""
    en = statement("en-IN", worker, s, start, end)
    tail = "India Labourline 1800-833-9020"
    return "\n\n".join(x for x in (local, en, tail) if x)


# --------------------------------------------------------------------------
# Complaint labels: key -> language -> text (static, no API needed)
# Order of tuple: en, hi, bn, od, kn, te, ta, ml
# --------------------------------------------------------------------------
_ORDER = ["en", "hi", "bn", "od", "kn", "te", "ta", "ml"]

_RAW = {
    "title": ("Wage Complaint", "मजदूरी शिकायत", "মজুরি অভিযোগ", "ମଜୁରି ଅଭିଯୋଗ", "ವೇತನ ದೂರು", "వేతన ఫిర్యాదు", "ஊதியப் புகார்", "വേതന പരാതി"),
    "to": ("To", "प्रति", "প্রতি", "ପ୍ରତି", "ಇವರಿಗೆ", "గౌరవనీయులకు", "பெறுநர்", "സ്വീകർത്താവ്"),
    "to_value": ("The Labour Officer / India Labourline", "श्रम अधिकारी / इंडिया लेबरलाइन", "শ্রম আধিকারিক / ইন্ডিয়া লেবারলাইন", "ଶ୍ରମ ଅଧିକାରୀ / ଇଣ୍ଡିଆ ଲେବରଲାଇନ୍", "ಕಾರ್ಮಿಕ ಅಧಿಕಾರಿ / ಇಂಡಿಯಾ ಲೇಬರ್‌ಲೈನ್", "కార్మిక అధికారి / ఇండియా లేబర్‌లైన్", "தொழிலாளர் அதிகாரி / இந்தியா லேபர்லைன்", "ലേബർ ഓഫീസർ / ഇന്ത്യ ലേബർലൈൻ"),
    "helpline": ("India Labourline helpline", "इंडिया लेबरलाइन हेल्पलाइन", "ইন্ডিয়া লেবারলাইন হেল্পলাইন", "ଇଣ୍ଡିଆ ଲେବରଲାଇନ୍ ହେଲ୍ପଲାଇନ୍", "ಇಂಡಿಯಾ ಲೇಬರ್‌ಲೈನ್ ಸಹಾಯವಾಣಿ", "ఇండియా లేబర్‌లైన్ హెల్ప్‌లైన్", "இந்தியா லேபர்லைன் உதவி எண்", "ഇന്ത്യ ലേബർലൈൻ ഹെൽപ്പ്‌ലൈൻ"),
    "subject": ("Subject: Complaint about unpaid / underpaid wages", "विषय: बकाया / कम मजदूरी की शिकायत", "বিষয়: বকেয়া / কম মজুরির অভিযোগ", "ବିଷୟ: ବକେୟା / କମ୍ ମଜୁରି ବିଷୟରେ ଅଭିଯୋଗ", "ವಿಷಯ: ಬಾಕಿ / ಕಡಿಮೆ ವೇತನದ ಬಗ್ಗೆ ದೂರು", "విషయం: బకాయి / తక్కువ వేతనంపై ఫిర్యాదు", "பொருள்: நிலுவை / குறைந்த ஊதியம் குறித்த புகார்", "വിഷയം: കുടിശ്ശിക / കുറഞ്ഞ വേതനത്തെക്കുറിച്ചുള്ള പരാതി"),
    "date_of_complaint": ("Date of complaint", "शिकायत की तारीख़", "অভিযোগের তারিখ", "ଅଭିଯୋଗ ତାରିଖ", "ದೂರಿನ ದಿನಾಂಕ", "ఫిర్యాదు తేదీ", "புகார் தேதி", "പരാതി തീയതി"),
    "worker_details": ("Worker details", "मजदूर का विवरण", "শ্রমিকের বিবরণ", "ଶ୍ରମିକଙ୍କ ବିବରଣୀ", "ಕಾರ್ಮಿಕರ ವಿವರ", "కార్మికుని వివరాలు", "தொழிலாளர் விவரம்", "തൊഴിലാളിയുടെ വിവരങ്ങൾ"),
    "name": ("Name", "नाम", "নাম", "ନାମ", "ಹೆಸರು", "పేరు", "பெயர்", "പേര്"),
    "city": ("Work city", "काम का शहर", "কাজের শহর", "କାମ ସହର", "ಕೆಲಸದ ನಗರ", "పని చేసే నగరం", "பணி செய்யும் நகரம்", "ജോലി ചെയ്യുന്ന നഗരം"),
    "phone": ("Phone", "फ़ोन", "ফোন", "ଫୋନ୍", "ಫೋನ್", "ఫోన్", "தொலைபேசி", "ഫോൺ"),
    "contractors": ("Contractor(s) and site(s)", "ठेकेदार और साइट", "ঠিকাদার ও সাইট", "ଠିକାଦାର ଓ ସାଇଟ୍", "ಗುತ್ತಿಗೆದಾರ ಮತ್ತು ಸ್ಥಳ", "కాంట్రాక్టర్ మరియు సైట్", "ஒப்பந்ததாரர் மற்றும் பணியிடம்", "കരാറുകാരനും സൈറ്റും"),
    "contractor": ("Contractor", "ठेकेदार", "ঠিকাদার", "ଠିକାଦାର", "ಗುತ್ತಿಗೆದಾರ", "కాంట్రాక్టర్", "ஒப்பந்ததாரர்", "കരാറുകാരൻ"),
    "sites": ("Sites", "साइट", "সাইট", "ସାଇଟ୍", "ಸ್ಥಳಗಳು", "సైట్లు", "பணியிடங்கள்", "സൈറ്റുകൾ"),
    "period": ("Period", "अवधि", "সময়কাল", "ସମୟସୀମା", "ಅವಧಿ", "కాలం", "காலம்", "കാലയളവ്"),
    "days_worked": ("Days worked", "काम के दिन", "কাজের দিন", "କାମ କରିଥିବା ଦିନ", "ಕೆಲಸ ಮಾಡಿದ ದಿನಗಳು", "పని చేసిన రోజులు", "வேலை செய்த நாட்கள்", "ജോലി ചെയ്ത ദിവസങ്ങൾ"),
    "totals": ("Totals", "कुल योग", "মোট", "ମୋଟ ହିସାବ", "ಒಟ್ಟು", "మొత్తాలు", "மொத்தங்கள்", "ആകെ തുകകൾ"),
    "total_hours": ("Total hours", "कुल घंटे", "মোট ঘণ্টা", "ମୋଟ ଘଣ୍ଟା", "ಒಟ್ಟು ಗಂಟೆಗಳು", "మొత్తం గంటలు", "மொத்த மணி நேரம்", "ആകെ മണിക്കൂർ"),
    "total_paid": ("Total paid (Rs)", "कुल मिला (₹)", "মোট পেয়েছি (₹)", "ମୋଟ ପାଇଛି (₹)", "ಒಟ್ಟು ಪಾವತಿ (₹)", "మొత్తం చెల్లింపు (₹)", "மொத்தம் பெற்றது (₹)", "ആകെ ലഭിച്ചത് (₹)"),
    "total_pending": ("Total pending (Rs)", "कुल बकाया (₹)", "মোট বকেয়া (₹)", "ମୋଟ ବାକି (₹)", "ಒಟ್ಟು ಬಾಕಿ (₹)", "మొత్తం బకాయి (₹)", "மொத்த நிலுவை (₹)", "ആകെ കുടിശ്ശിക (₹)"),
    "total_advance": ("Advance taken (Rs)", "लिया हुआ एडवांस (₹)", "নেওয়া অগ্রিম (₹)", "ନେଇଥିବା ଅଗ୍ରୀମ (₹)", "ತೆಗೆದುಕೊಂಡ ಮುಂಗಡ (₹)", "తీసుకున్న అడ్వాన్స్ (₹)", "பெற்ற முன்பணம் (₹)", "വാങ്ങിയ അഡ്വാൻസ് (₹)"),
    "net_owed": ("Net amount owed (Rs)", "कुल देय राशि (₹)", "মোট প্রাপ্য (₹)", "ମୋଟ ପ୍ରାପ୍ୟ (₹)", "ಒಟ್ಟು ಬರಬೇಕಾದ ಮೊತ್ತ (₹)", "మొత్తం రావలసిన మొత్తం (₹)", "மொத்தம் வர வேண்டிய தொகை (₹)", "ആകെ കിട്ടാനുള്ള തുക (₹)"),
    "min_wage": ("Minimum daily wage (Rs)", "न्यूनतम दैनिक मजदूरी (₹)", "ন্যূনতম দৈনিক মজুরি (₹)", "ନ୍ୟୂନତମ ଦୈନିକ ମଜୁରି (₹)", "ಕನಿಷ್ಠ ದೈನಿಕ ವೇತನ (₹)", "కనీస రోజువారీ వేతనం (₹)", "குறைந்தபட்ச தினக்கூலி (₹)", "മിനിമം ദിവസ വേതനം (₹)"),
    "shortfall": ("Shortfall below minimum wage (Rs)", "न्यूनतम मजदूरी से कम (₹)", "ন্যূনতম মজুরির চেয়ে কম (₹)", "ନ୍ୟୂନତମ ମଜୁରିଠାରୁ କମ୍ (₹)", "ಕನಿಷ್ಠ ವೇತನಕ್ಕಿಂತ ಕಡಿಮೆ (₹)", "కనీస వేతనం కంటే తక్కువ (₹)", "குறைந்தபட்ச ஊதியத்தை விடக் குறைவு (₹)", "മിനിമം വേതനത്തേക്കാൾ കുറവ് (₹)"),
    "underpaid_days": ("Days paid below minimum wage", "कम मजदूरी वाले दिन", "কম মজুরির দিন", "କମ୍ ମଜୁରିର ଦିନ", "ಕಡಿಮೆ ವೇತನದ ದಿನಗಳು", "తక్కువ వేతనం పొందిన రోజులు", "குறைவான ஊதியம் பெற்ற நாட்கள்", "കുറഞ്ഞ വേതനം ലഭിച്ച ദിവസങ്ങൾ"),
    "statement": ("Statement of the worker", "मजदूर का बयान", "শ্রমিকের বক্তব্য", "ଶ୍ରମିକଙ୍କ ବୟାନ", "ಕಾರ್ಮಿಕರ ಹೇಳಿಕೆ", "కార్మికుని ప్రకటన", "தொழிலாளியின் கூற்று", "തൊഴിലാളിയുടെ മൊഴി"),
    "ledger": ("Dated wage ledger", "तारीख़वार हिसाब", "তারিখ অনুযায়ী হিসাব", "ତାରିଖ ଅନୁଯାୟୀ ହିସାବ", "ದಿನಾಂಕವಾರು ಲೆಕ್ಕ", "తేదీల వారీ లెక్క", "தேதிவாரி கணக்கு", "തീയതി അനുസരിച്ചുള്ള കണക്ക്"),
    "date": ("Date", "तारीख़", "তারিখ", "ତାରିଖ", "ದಿನಾಂಕ", "తేదీ", "தேதி", "തീയതി"),
    "site": ("Site", "साइट", "সাইট", "ସାଇଟ୍", "ಸ್ಥಳ", "సైట్", "பணியிடம்", "സൈറ്റ്"),
    "hours": ("Hours", "घंटे", "ঘণ্টা", "ଘଣ୍ଟା", "ಗಂಟೆ", "గంటలు", "மணி", "മണിക്കൂർ"),
    "paid": ("Paid", "मिला", "পেয়েছি", "ପାଇଛି", "ಪಾವತಿ", "చెల్లించారు", "பெற்றது", "ലഭിച്ചു"),
    "pending": ("Pending", "बाकी", "বাকি", "ବାକି", "ಬಾಕಿ", "బకాయి", "நிலுவை", "ബാക്കി"),
    "advance": ("Advance", "एडवांस", "অগ্রিম", "ଅଗ୍ରୀମ", "ಮುಂಗಡ", "అడ్వాన్స్", "முன்பணம்", "അഡ്വാൻസ്"),
    "short": ("Short", "कमी", "কম", "କମ୍", "ಕೊರತೆ", "తక్కువ", "குறைவு", "കുറവ്"),
    "hash": ("Hash", "हैश", "হ্যাশ", "ହ୍ୟାସ୍", "ಹ್ಯಾಶ್", "హాష్", "ஹேஷ்", "ഹാഷ്"),
    "integrity": ("Ledger integrity", "रिकॉर्ड की सत्यता", "রেকর্ডের অখণ্ডতা", "ରେକର୍ଡର ସଚ୍ଚୋଟତା", "ದಾಖಲೆಯ ಸಮಗ್ರತೆ", "రికార్డు సమగ్రత", "பதிவின் நம்பகத்தன்மை", "രേഖയുടെ സമഗ്രത"),
    "head_hash": ("Latest record hash", "आख़िरी रिकॉर्ड हैश", "সর্বশেষ রেকর্ড হ্যাশ", "ଶେଷ ରେକର୍ଡ ହ୍ୟାସ୍", "ಇತ್ತೀಚಿನ ದಾಖಲೆ ಹ್ಯಾಶ್", "చివరి రికార్డు హాష్", "கடைசிப் பதிவு ஹேஷ்", "അവസാന രേഖ ഹാഷ്"),
    "chain_valid": ("Chain verified - not edited", "जाँच सही - कोई बदलाव नहीं", "যাচাই সফল - কোনো পরিবর্তন নেই", "ଯାଞ୍ଚ ସଫଳ - କୌଣସି ବଦଳ ନାହିଁ", "ಪರಿಶೀಲನೆ ಯಶಸ್ವಿ - ಬದಲಾವಣೆ ಇಲ್ಲ", "ధృవీకరించబడింది - మార్పులు లేవు", "சரிபார்க்கப்பட்டது - மாற்றம் இல்லை", "പരിശോധിച്ചു - മാറ്റങ്ങളില്ല"),
    "chain_broken": ("WARNING: ledger chain broken", "चेतावनी: रिकॉर्ड में छेड़छाड़", "সতর্কতা: রেকর্ডে পরিবর্তন ধরা পড়েছে", "ସତର୍କ: ରେକର୍ଡରେ ଛେଡ଼ଛାଡ଼", "ಎಚ್ಚರಿಕೆ: ದಾಖಲೆಯಲ್ಲಿ ಬದಲಾವಣೆ ಪತ್ತೆ", "హెచ్చరిక: రికార్డులో మార్పు గుర్తించబడింది", "எச்சரிக்கை: பதிவில் மாற்றம் கண்டறியப்பட்டது", "മുന്നറിയിപ്പ്: രേഖയിൽ മാറ്റം കണ്ടെത്തി"),
    "declaration": ("Declaration", "घोषणा", "ঘোষণা", "ଘୋଷଣା", "ಘೋಷಣೆ", "ప్రకటన", "உறுதிமொழி", "പ്രഖ്യാപനം"),
    "declaration_text": (
        "I declare that the above details are true to the best of my knowledge, and request action for recovery of my dues.",
        "मैं घोषणा करता/करती हूँ कि ऊपर दी गई जानकारी मेरी जानकारी में सही है। मेरी बकाया मजदूरी दिलाने की कार्रवाई का अनुरोध है।",
        "আমি ঘোষণা করছি যে উপরের তথ্য আমার জানা মতে সত্য। আমার বকেয়া মজুরি আদায়ের জন্য ব্যবস্থা নেওয়ার অনুরোধ করছি।",
        "ମୁଁ ଘୋଷଣା କରୁଛି ଯେ ଉପରୋକ୍ତ ବିବରଣୀ ମୋ ଜାଣିବା ଅନୁସାରେ ସତ୍ୟ। ମୋର ବକେୟା ମଜୁରି ଆଦାୟ ପାଇଁ ପଦକ୍ଷେପ ନେବାକୁ ଅନୁରୋଧ।",
        "ಮೇಲಿನ ವಿವರಗಳು ನನ್ನ ತಿಳುವಳಿಕೆಯಂತೆ ಸತ್ಯವೆಂದು ನಾನು ಘೋಷಿಸುತ್ತೇನೆ. ನನ್ನ ಬಾಕಿ ವೇತನ ವಸೂಲಿಗೆ ಕ್ರಮ ಕೈಗೊಳ್ಳಲು ವಿನಂತಿಸುತ್ತೇನೆ.",
        "పై వివరాలు నా తెలిసినంత వరకు నిజమని ప్రకటిస్తున్నాను. నా బకాయి వేతనం ఇప్పించడానికి చర్య తీసుకోవాలని కోరుతున్నాను.",
        "மேற்கண்ட விவரங்கள் என் அறிவுக்கு எட்டிய வரை உண்மை என்று உறுதியளிக்கிறேன். என் நிலுவை ஊதியத்தைப் பெற்றுத்தர நடவடிக்கை எடுக்க வேண்டுகிறேன்.",
        "മുകളിലെ വിവരങ്ങൾ എന്റെ അറിവിൽ സത്യമാണെന്ന് ഞാൻ പ്രഖ്യാപിക്കുന്നു. എന്റെ കുടിശ്ശിക വേതനം ലഭിക്കാൻ നടപടി എടുക്കണമെന്ന് അഭ്യർത്ഥിക്കുന്നു."),
    "signature": ("Signature / thumb impression", "हस्ताक्षर / अंगूठे का निशान", "স্বাক্ষর / বুড়ো আঙুলের ছাপ", "ସ୍ୱାକ୍ଷର / ଅଙ୍ଗୁଠି ଛାପ", "ಸಹಿ / ಹೆಬ್ಬೆರಳಿನ ಗುರುತು", "సంతకం / వేలిముద్ర", "கையொப்பம் / கைரேகை", "ഒപ്പ് / വിരലടയാളം"),
    "print_btn": ("Print / Save as PDF", "प्रिंट / PDF सहेजें", "প্রিন্ট / PDF সংরক্ষণ", "ପ୍ରିଣ୍ଟ୍ / PDF ସେଭ୍", "ಮುದ್ರಿಸಿ / PDF ಉಳಿಸಿ", "ప్రింట్ / PDF సేవ్", "அச்சிடு / PDF சேமி", "പ്രിന്റ് / PDF സേവ്"),
}

LABELS = {k: dict(zip(_ORDER, v)) for k, v in _RAW.items()}


def label(key: str, lang: str) -> str:
    """Label text for a language code (e.g. 'kn-IN'); falls back to English."""
    return _languages.pick(LABELS[key], lang, LABELS[key]["en"])  # lang: fallback chain


# lang: attach the new-language texts (mr, gu, pa, as) as overlays; the 8 original tables stay exactly as they were
from . import lang_text as _lt  # noqa: E402
_languages.register(CONFIRM, _lt.CONFIRM)
_languages.register(SUMMARY, _lt.SUMMARY)
_languages.register(STATEMENT, _lt.STATEMENT)
_languages.register(MONTHS, _lt.MONTHS)
for _short, _labels in _lt.LABELS.items():
    for _key, _text in _labels.items():
        _languages.register(LABELS[_key], {_short: _text})
