"""Demo sample transcripts (used when no speech key is set, and as parser tests).

`expect` holds the fields the rule-based parser must extract (None = unknown).
It is not exposed through the API; see tests/test_extractor.py.
"""

SAMPLES = [
    {
        "id": "s1", "language": "hi-IN",
        "title": "Hindi (Roman) - long day, underpaid",
        "transcript": "Aaj Whitefield wali site pe subah 8 se shaam 7 tak kaam kiya, thekedar Suresh ne 400 diye, 200 baaki hai.",
        "expect": {"site": "Whitefield site", "contractor": "Suresh", "start_time": "08:00",
                   "end_time": "19:00", "hours": 11.0, "amount_paid": 400.0,
                   "amount_pending": 200.0, "advance": None, "day_offset": 0},
    },
    {
        "id": "s2", "language": "hi-IN",
        "title": "हिन्दी (देवनागरी) - पूरे पैसे मिले",
        "transcript": "आज सरजापुर साइट पर सुबह 8 बजे से शाम 5 बजे तक काम किया। ठेकेदार सुरेश ने 900 रुपये दिए।",
        "expect": {"site": "सरजापुर साइट", "contractor": "सुरेश", "start_time": "08:00",
                   "end_time": "17:00", "hours": 9.0, "amount_paid": 900.0,
                   "amount_pending": None, "advance": None, "day_offset": 0},
    },
    {
        "id": "s3", "language": "hi-IN",
        "title": "Bhojpuri-style (Roman) - advance taken",
        "transcript": "Hum aaj Sarjapur wala site pe subah 7 se saanjh 6 tak kaam kailin. Thekedar Suresh 500 rupaya dihlan, 300 baaki ba, advance 1000 liya.",
        "expect": {"site": "Sarjapur site", "contractor": "Suresh", "start_time": "07:00",
                   "end_time": "18:00", "hours": 11.0, "amount_paid": 500.0,
                   "amount_pending": 300.0, "advance": 1000.0, "day_offset": 0},
    },
    {
        "id": "s4", "language": "bn-IN",
        "title": "বাংলা - কম মজুরি",
        "transcript": "আজ হোয়াইটফিল্ড সাইটে সকাল ৮টা থেকে সন্ধ্যা ৬টা পর্যন্ত কাজ করেছি। ঠিকাদার রমেশ ৫০০ টাকা দিয়েছে, ২০০ টাকা বাকি।",
        "expect": {"site": "হোয়াইটফিল্ড সাইট", "contractor": "রমেশ", "start_time": "08:00",
                   "end_time": "18:00", "hours": 10.0, "amount_paid": 500.0,
                   "amount_pending": 200.0, "advance": None, "day_offset": 0},
    },
    {
        "id": "s5", "language": "od-IN",
        "title": "ଓଡ଼ିଆ - ବାକି ଅଛି",
        "transcript": "ଆଜି ହ୍ୱାଇଟଫିଲ୍ଡ ସାଇଟରେ ସକାଳ ୮ଟାରୁ ସନ୍ଧ୍ୟା ୬ଟା ପର୍ଯ୍ୟନ୍ତ କାମ କଲି। ଠିକାଦାର ରମେଶ ୫୦୦ ଟଙ୍କା ଦେଲେ, ୩୦୦ ଟଙ୍କା ବାକି ଅଛି।",
        "expect": {"site": "ହ୍ୱାଇଟଫିଲ୍ଡ ସାଇଟ", "contractor": "ରମେଶ", "start_time": "08:00",
                   "end_time": "18:00", "hours": 10.0, "amount_paid": 500.0,
                   "amount_pending": 300.0, "advance": None, "day_offset": 0},
    },
    {
        "id": "s6", "language": "en-IN",
        "title": "English - yesterday, overtime",
        "transcript": "Yesterday I worked at the Sarjapur site from 8 am to 6 pm. Contractor Suresh paid 500 and 400 is pending.",
        "expect": {"site": "Sarjapur site", "contractor": "Suresh", "start_time": "08:00",
                   "end_time": "18:00", "hours": 10.0, "amount_paid": 500.0,
                   "amount_pending": 400.0, "advance": None, "day_offset": -1},
    },
    {
        "id": "s7", "language": "hi-IN",
        "title": "Hindi (Roman) - kal, only payment",
        "transcript": "Kal subah 9 se shaam 6 tak Whitefield site pe kaam kiya, 1000 mile.",
        "expect": {"site": "Whitefield site", "contractor": None, "start_time": "09:00",
                   "end_time": "18:00", "hours": 9.0, "amount_paid": 1000.0,
                   "amount_pending": None, "advance": None, "day_offset": -1},
    },
    {
        "id": "s8", "language": "hi-IN",
        "title": "Hindi (Roman) - 14 hour overtime day",
        "transcript": "Aaj Sarjapur site pe subah 7 se raat 9 tak kaam kiya, thekedar Suresh ne 900 diye, 300 baaki hai.",
        "expect": {"site": "Sarjapur site", "contractor": "Suresh", "start_time": "07:00",
                   "end_time": "21:00", "hours": 14.0, "amount_paid": 900.0,
                   "amount_pending": 300.0, "advance": None, "day_offset": 0},
    },
    {
        "id": "s9", "language": "ta-IN",
        "title": "தமிழ் - குறைந்த கூலி",
        "transcript": "இன்று ஒயிட்ஃபீல்ட் சைட்டில் காலை 8 மணி முதல் மாலை 7 மணி வரை வேலை செய்தேன். மேஸ்திரி ராஜு 400 ரூபாய் கொடுத்தார், 200 ரூபாய் பாக்கி.",
        "expect": {"site": "ஒயிட்ஃபீல்ட் சைட்", "contractor": "ராஜு", "start_time": "08:00",
                   "end_time": "19:00", "hours": 11.0, "amount_paid": 400.0,
                   "amount_pending": 200.0, "advance": None, "day_offset": 0},
    },
    {
        "id": "s10", "language": "te-IN",
        "title": "తెలుగు - బాకీ ఉంది",
        "transcript": "ఈరోజు గచ్చిబౌలి సైట్‌లో ఉదయం 8 గంటల నుండి సాయంత్రం 6 గంటల వరకు పని చేశాను. మేస్త్రి రాజు 500 రూపాయలు ఇచ్చారు, 300 రూపాయలు బాకీ ఉంది.",
        "expect": {"site": "గచ్చిబౌలి సైట్", "contractor": "రాజు", "start_time": "08:00",
                   "end_time": "18:00", "hours": 10.0, "amount_paid": 500.0,
                   "amount_pending": 300.0, "advance": None, "day_offset": 0},
    },
    {
        "id": "s11", "language": "kn-IN",
        "title": "ಕನ್ನಡ - ಮುಂಗಡ ತೆಗೆದುಕೊಂಡೆ",
        "transcript": "ಇಂದು ವೈಟ್‌ಫೀಲ್ಡ್ ಸೈಟ್‌ನಲ್ಲಿ ಬೆಳಿಗ್ಗೆ 9 ಗಂಟೆಯಿಂದ ಸಂಜೆ 6 ಗಂಟೆಯವರೆಗೆ ಕೆಲಸ ಮಾಡಿದೆ. ಮೇಸ್ತ್ರಿ ಸುರೇಶ್ 450 ರೂಪಾಯಿ ಕೊಟ್ಟರು, 150 ರೂಪಾಯಿ ಬಾಕಿ ಇದೆ, 500 ರೂಪಾಯಿ ಮುಂಗಡ ತೆಗೆದುಕೊಂಡೆ.",
        "expect": {"site": "ವೈಟ್‌ಫೀಲ್ಡ್ ಸೈಟ್", "contractor": "ಸುರೇಶ್", "start_time": "09:00",
                   "end_time": "18:00", "hours": 9.0, "amount_paid": 450.0,
                   "amount_pending": 150.0, "advance": 500.0, "day_offset": 0},
    },
    {
        "id": "s12", "language": "ml-IN",
        "title": "മലയാളം - ഇന്നലെ",
        "transcript": "ഇന്നലെ കാക്കനാട് സൈറ്റിൽ രാവിലെ 8 മണി മുതൽ വൈകുന്നേരം 5 മണി വരെ ജോലി ചെയ്തു. കരാറുകാരൻ ബിജു 700 രൂപ തന്നു, 200 രൂപ ബാക്കി.",
        "expect": {"site": "കാക്കനാട് സൈറ്റ്", "contractor": "ബിജു", "start_time": "08:00",
                   "end_time": "17:00", "hours": 9.0, "amount_paid": 700.0,
                   "amount_pending": 200.0, "advance": None, "day_offset": -1},
    },
    {
        "id": "s13", "language": "hi-IN",
        "title": "Hindi (Roman) - kharchi (cash for expenses)",
        "transcript": "Aaj 200 kharchi liya, thekedar Suresh se.",
        "expect": {"entry_type": "kharchi", "amount": 200.0, "contractor": "Suresh", "site": None,
                   "hours": None, "amount_paid": None, "amount_pending": None, "advance": None,
                   "day_offset": 0},
    },
    {
        "id": "s14", "language": "hi-IN",
        "title": "हिन्दी - आज काम नहीं मिला",
        "transcript": "आज काम नहीं मिला, ठेकेदार सुरेश के यहाँ।",
        "expect": {"entry_type": "no_work", "contractor": "सुरेश", "hours": None, "amount_paid": None,
                   "amount_pending": None, "advance": None, "day_offset": 0},
    },
    {
        "id": "s15", "language": "hi-IN",
        "title": "Hindi (Roman) - peshgi, dhai hazaar",
        "transcript": "Thekedar Suresh se dhai hazaar peshgi liya.",
        "expect": {"entry_type": "advance", "advance": 2500.0, "contractor": "Suresh", "hours": None,
                   "amount_paid": None, "amount_pending": None, "day_offset": 0},
    },
    {
        "id": "s16", "language": "hi-IN",
        "title": "Hindi (Roman) - piece work, bricks",
        "transcript": "Aaj 1000 int lagayi, har hazaar 600, thekedar Suresh.",
        "expect": {"entry_type": "piece_work", "units": 1000.0, "rate": 600.0, "rate_basis": 1000.0,
                   "amount": 600.0, "contractor": "Suresh", "day_offset": 0},
    },
    # lang: demo samples for the new languages (Claude-written, need native review)
    {
        "id": "s17", "language": "mr-IN",
        "title": "मराठी - काल, ९ तास",
        "transcript": "काल मी सरजापुर साइटवर नऊ तास काम केले. ठेकेदार रमेश यांनी सातशे रुपये दिले, 200 बाकी.",
        "expect": {"site": "सरजापुर साइट", "contractor": "रमेश", "hours": 9.0, "amount_paid": 700.0,
                   "amount_pending": 200.0, "advance": None, "day_offset": -1},
    },
    {
        "id": "s18", "language": "gu-IN",
        "title": "ગુજરાતી - આજે, પૂરા પૈસા",
        "transcript": "આજે સવારે 8 થી સાંજે 6 સુધી કામ કર્યું. કોન્ટ્રાક્ટર રમેશે સાતસો રૂપિયા આપ્યા, 200 બાકી.",
        "expect": {"contractor": "રમેશ", "start_time": "08:00", "end_time": "18:00", "hours": 10.0,
                   "amount_paid": 700.0, "amount_pending": 200.0, "advance": None, "day_offset": 0},
    },
    {
        "id": "s19", "language": "pa-IN",
        "title": "ਪੰਜਾਬੀ - ਐਡਵਾਂਸ",
        "transcript": "ਠੇਕੇਦਾਰ ਮੋਹਨ ਤੋਂ ਪੰਜ ਸੌ ਰੁਪਏ ਐਡਵਾਂਸ ਲਏ।",
        "expect": {"entry_type": "advance", "advance": 500.0, "contractor": "ਮੋਹਨ", "hours": None,
                   "amount_paid": None, "amount_pending": None, "day_offset": 0},
    },
    {
        "id": "s20", "language": "as-IN",
        "title": "অসমীয়া - কালি",
        "transcript": "কালি মই সৰজাপুৰ ছাইটত দহ ঘণ্টা কাম কৰিলোঁ, তিনি শ টকা বাকী।",
        "expect": {"site": "সৰজাপুৰ ছাইট", "hours": 10.0, "amount_pending": 300.0, "amount_paid": None,
                   "advance": None, "day_offset": -1},
    },
]


def public_samples() -> list:
    """API view: id, language, title, transcript."""
    return [{k: s[k] for k in ("id", "language", "title", "transcript")} for s in SAMPLES]
