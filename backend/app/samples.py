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
]


def public_samples() -> list:
    """API view: id, language, title, transcript."""
    return [{k: s[k] for k in ("id", "language", "title", "transcript")} for s in SAMPLES]
