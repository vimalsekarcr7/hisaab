"""Offline rule-parser fixes found by the goldset (eval/RESULTS.md): number words in every language,
told-to-leave / deduction / no-work paraphrases, contractor-name hygiene, day-before-yesterday,
agglutinated advance words and glued case suffixes. No network."""
from datetime import date

import pytest

from app import extractor

TODAY = date(2026, 12, 11)


def ex(text):
    return extractor.rule_extract(text, TODAY)


# ------------------------------------------------------------ 1 + 2: number words, all languages
@pytest.mark.parametrize("text,value", [
    # English
    ("two thousand", 2000), ("five hundred", 500), ("one thousand five hundred", 1500),
    ("twenty five hundred", 2500), ("two lakh", 200000), ("one hundred and fifty", 150),
    # Hindi / Bhojpuri (devanagari + roman)
    ("दो हज़ार", 2000), ("तीन सौ पचास", 350), ("एक हजार", 1000), ("पौने दो सौ", 175), ("sawa sau", 125),
    # Bengali
    ("দুই হাজার", 2000), ("পাঁচশো", 500), ("আড়াইশো", 250), ("দেড় হাজার", 1500), ("সাড়ে তিনশো", 350),
    ("তিন হাজার পাঁচশো", 3500), ("দুশো", 200),
    # Odia
    ("ଦୁଇ ହଜାର", 2000), ("ପାଞ୍ଚ ଶହ", 500), ("ସାଢ଼େ ତିନି ଶହ", 350), ("ଅଢ଼େଇ ହଜାର", 2500), ("ପାଞ୍ଚଶହ", 500),
    # Tamil
    ("இரண்டாயிரம்", 2000), ("ஐநூறு", 500), ("ஆயிரத்து ஐநூறு", 1500), ("ஒன்றரை ஆயிரம்", 1500),
    ("மூன்று ஆயிரம்", 3000), ("இரண்டு நூறு", 200),
    # Telugu
    ("రెండు వేలు", 2000), ("ఐదు వందల", 500), ("మూడు వేల ఐదు వందలు", 3500), ("రెండున్నర వేలు", 2500),
    ("వెయ్యి", 1000),
    # Kannada
    ("ಎರಡು ಸಾವಿರ", 2000), ("ಐನೂರು", 500), ("ಒಂದೂವರೆ ಸಾವಿರ", 1500), ("ಮೂರು ಸಾವಿರದ ಐನೂರು", 3500),
    # Malayalam
    ("രണ്ടായിരം", 2000), ("അഞ്ഞൂറ്", 500), ("ആയിരത്തി അഞ്ഞൂറ്", 1500), ("രണ്ടര ആയിരം", 2500),
    ("മൂന്ന് ആയിരം", 3000),
])
def test_number_words_all_languages(text, value):
    assert extractor.normalize_numbers(text) == str(value)


@pytest.mark.parametrize("text", [
    "ek nayi site pe do log the", "দুই জন", "ಒಂದು ಸೈಟ್", "ஒரு நாள்", "రెండు గంటలకు", "I need one", "பத்து மணிக்கு",
])
def test_plain_unit_words_are_untouched(text):
    assert extractor.normalize_numbers(text) == text


@pytest.mark.parametrize("text,field,value", [
    ("দুই হাজার টাকা বাকি আছে, ঠিকাদার পাপ্পু দেয়নি।", "amount_pending", 2000.0),
    ("ଦୁଇ ହଜାର ଟଙ୍କା ବାକି ଅଛି, ଠିକାଦାର ପପୁ ଦେଇ ନାହାଁନ୍ତି।", "amount_pending", 2000.0),
    ("ಎರಡು ಸಾವಿರ ರೂಪಾಯಿ ಬಾಕಿ ಇದೆ, ಮೇಸ್ತ್ರಿ ಪಪ್ಪು ಕೊಟ್ಟಿಲ್ಲ.", "amount_pending", 2000.0),
    ("இரண்டாயிரம் ரூபாய் பாக்கி இருக்கு, மேஸ்திரி பப்பு கொடுக்கவில்லை.", "amount_pending", 2000.0),
    ("రెండు వేల రూపాయలు బాకీ ఉంది, మేస్త్రి పప్పు ఇవ్వలేదు.", "amount_pending", 2000.0),
    ("രണ്ടായിരം രൂപ ബാക്കി ഉണ്ട്, കരാറുകാരൻ പപ്പു തന്നില്ല.", "amount_pending", 2000.0),
    ("Two thousand rupees is pending, contractor Pappu has not paid.", "amount_pending", 2000.0),
    ("সকাল ৭টা থেকে বিকেল ৫টা পর্যন্ত কাজ করেছি, পাঁচশো টাকা পেয়েছি।", "amount_paid", 500.0),
    ("ঠিকাদার সঞ্জয়ের কাছ থেকে আড়াইশো টাকা অগ্রিম নিয়েছি।", "advance", 250.0),
    ("ସକାଳ ୭ଟାରୁ ଅପରାହ୍ଣ ୫ଟା ପର୍ଯ୍ୟନ୍ତ କାମ କଲି, ସାଢ଼େ ତିନି ଶହ ଟଙ୍କା ମିଳିଲା।", "amount_paid", 350.0),
    ("காலை 7 மணி முதல் மாலை 5 மணி வரை வேலை செய்தேன், ஐநூறு ரூபாய் கிடைத்தது.", "amount_paid", 500.0),
    ("ఉదయం 7 గంటల నుండి సాయంత్రం 5 గంటల వరకు పని చేశాను, ఐదు వందల రూపాయలు వచ్చాయి.", "amount_paid", 500.0),
    ("ಬೆಳಿಗ್ಗೆ 7 ಗಂಟೆಯಿಂದ ಸಂಜೆ 5 ಗಂಟೆಯವರೆಗೆ ಕೆಲಸ ಮಾಡಿದೆ, ಐನೂರು ರೂಪಾಯಿ ಸಿಕ್ಕಿತು.", "amount_paid", 500.0),
    ("രാവിലെ 7 മണി മുതൽ വൈകുന്നേരം 5 മണി വരെ ജോലി ചെയ്തു, അഞ്ഞൂറ് രൂപ കിട്ടി.", "amount_paid", 500.0),
    ("I worked from 7 in the morning till 5 in the evening and got five hundred rupees.", "amount_paid", 500.0),
])
def test_amount_from_number_words_in_sentence(text, field, value):
    got = ex(text)
    assert got[field] == value, got
    others = {"amount_paid", "amount_pending", "advance"} - {field}
    assert all(got[o] is None for o in others), got      # nothing invented


def test_number_words_before_hours_word():
    assert ex("काल दस घंटा काम कइनी")["hours"] == 10.0
    assert ex("I worked eight hours")["hours"] == 8.0
    assert ex("আজ আট ঘণ্টা কাজ করেছি")["hours"] == 8.0


# ------------------------------------------- 3: told to leave / deduction paraphrases, no invented contractor
@pytest.mark.parametrize("text", [
    "ଠିକାଦାର ଆଜି ମୋତେ କାମରୁ କାଢ଼ି ଦେଲେ।", "ଠିକାଦାର ମୋତେ କାମରୁ ଛଡ଼ାଇ ଦେଲେ।",
    "மேஸ்திரி இன்று என்னை வேலையில் இருந்து நிறுத்திவிட்டார்.", "மேஸ்திரி என்னை வேலையை விட்டு போகச் சொல்லிவிட்டார்.",
    "మేస్త్రి ఈరోజు నన్ను పని నుండి తీసేశారు.", "మేస్త్రి నన్ను పని మానేయమన్నారు.",
    "ಮೇಸ್ತ್ರಿ ಇಂದು ನನ್ನನ್ನು ಕೆಲಸದಿಂದ ತೆಗೆದರು.", "ಮೇಸ್ತ್ರಿ ನನ್ನನ್ನು ಕೆಲಸ ಬಿಡಲು ಹೇಳಿದರು.",
    "കരാറുകാരൻ ഇന്ന് എന്നെ ജോലിയിൽ നിന്ന് പറഞ്ഞുവിട്ടു.", "കരാറുകാരൻ എന്നോട് ജോലി നിർത്താൻ പറഞ്ഞു.",
    "Contractor asked me to stop coming to work.", "The contractor asked me to leave today.",
    "Contractor told me to leave the job today.", "The contractor kicked me out.",
])
def test_told_to_leave_and_no_invented_contractor(text):
    got = ex(text)
    assert got["entry_type"] == "told_to_leave", got
    assert got["contractor"] is None, got
    assert got["amount_paid"] is None and got["amount"] is None


@pytest.mark.parametrize("text", [
    "தாமதமாக வந்ததால் மேஸ்திரி 500 ரூபாய் பிடித்துக்கொண்டார்.",
    "ఆలస్యంగా వచ్చానని మేస్త్రి 500 రూపాయలు కట్ చేశారు.",
    "ತಡವಾಗಿ ಬಂದಿದ್ದಕ್ಕೆ ಮೇಸ್ತ್ರಿ 500 ರೂಪಾಯಿ ಕಡಿತ ಮಾಡಿದರು.",
    "വൈകി വന്നതിന് കരാറുകാരൻ 500 രൂപ പിടിച്ചു.",
    "ଡେରିରେ ଆସିଥିବାରୁ ଠିକାଦାର ୫୦୦ ଟଙ୍କା କାଟି ନେଲେ।",
    "The contractor cut 500 rupees from my pay for coming late.", "Contractor cut my pay by 500 rupees.",
    "Contractor Suresh docked 500 rupees.",
])
def test_deduction_paraphrases(text):
    got = ex(text)
    assert got["entry_type"] == "deduction" and got["amount"] == 500.0, got
    assert got["amount_paid"] is None
    assert got["contractor"] in (None, "Suresh"), got   # never a verb/pronoun/date word


@pytest.mark.parametrize("text,name", [
    ("contractor asked me to leave", None), ("Contractor Ramesh paid me 500 rupees", "Ramesh"),
    ("ଠିକାଦାର ଆଜି ମୋତେ 500 ଟଙ୍କା ଦେଲେ", None), ("மேஸ்திரி இன்று என்னை அனுப்பினார்", None),
    ("మేస్త్రి నన్ను 500 రూపాయలు ఇచ్చారు", None), ("ಮೇಸ್ತ್ರಿ ನನ್ನನ್ನು 500 ರೂಪಾಯಿ ಕೊಟ್ಟರು", None),
    ("കരാറുകാരൻ ഇന്ന് എന്നെ 500 രൂപ തന്നു", None), ("ঠিকাদার আজ আমাকে ৫০০ টাকা দিয়েছে", None),
    ("ठेकेदार आज मुझे 500 रुपये दिए", None), ("மேஸ்திரி ரமேஷ் 500 ரூபாய் கொடுத்தார்", "ரமேஷ்"),
    ("ಮೇಸ್ತ್ರಿ ರಮೇಶ್ 500 ರೂಪಾಯಿ ಕೊಟ್ಟರು", "ರಮೇಶ್"),
])
def test_contractor_never_a_pronoun_date_or_verb(text, name):
    assert ex(text)["contractor"] == name


# ------------------------------------------------------------------------- 4: no work
@pytest.mark.parametrize("text", [
    "आज काम ना मिलल।", "हम काम ना पइनी", "आज काम नहीं मिला।", "I did not get any work today.",
    "I didn't get work yesterday", "Could not find any work today", "There was no work.",
    "আজ কাজ পাইনি।", "পরশু কাজ ছিল না।", "ପରଶି କାମ ନ ଥିଲା।", "ಮೊನ್ನೆ ಕೆಲಸ ಇರಲಿಲ್ಲ.",
])
def test_no_work(text):
    got = ex(text)
    assert got["entry_type"] == "no_work", got
    assert got["amount_paid"] is None and got["hours"] is None


# --------------------------------------------------------------- 5: day before yesterday = today - 2
@pytest.mark.parametrize("text", [
    "परसों काम नहीं था।", "Parso kaam nahi tha", "পরশু কাজ ছিল না।", "ପରଶି କାମ ନ ଥିଲା।", "ପରଶୁ କାମ ନ ଥିଲା।",
    "நேற்று முன்தினம் வேலை இல்லை.", "మొన్న పని లేదు.", "ಮೊನ್ನೆ ಕೆಲಸ ಇರಲಿಲ್ಲ.",
    "മിനിഞ്ഞാന്ന് ജോലി ഇല്ലായിരുന്നു.", "There was no work the day before yesterday.",
    "I worked 8 hours the day before yesterday",
])
def test_day_before_yesterday(text):
    assert ex(text)["work_date"] == "2026-12-09"


def test_yesterday_does_not_fire_inside_morning():
    # কাল (yesterday) must not match inside সকাল (morning); ସକାଳ/କାଲି likewise
    assert ex("সকাল ৭টা থেকে বিকেল ৫টা পর্যন্ত কাজ করেছি")["work_date"] == "2026-12-11"
    assert ex("ସକାଳ ୭ଟାରୁ ସନ୍ଧ୍ୟା ୬ଟା ପର୍ଯ୍ୟନ୍ତ କାମ କଲି")["work_date"] == "2026-12-11"
    assert ex("গতকাল ৯ ঘণ্টা কাজ করেছি")["work_date"] == "2026-12-10"
    assert ex("ଗତକାଲି ୯ ଘଣ୍ଟା କାମ କଲି")["work_date"] == "2026-12-10"


# ----------------------------------------------- 6: Tamil / Malayalam suffixed advance ("advance too", "as advance")
@pytest.mark.parametrize("text", [
    "மேஸ்திரி இர்பான் 800 ரூபாய் கொடுத்தார், 1000 ரூபாய் அட்வான்ஸும் வாங்கினேன்.",
    "1000 ரூபாய் அட்வான்ஸாக வாங்கினேன்.",
    "കരാറുകാരൻ ഇർഫാൻ 800 രൂപ തന്നു, 1000 രൂപ അഡ്വാൻസും വാങ്ങി.",
    "1000 രൂപ അഡ്വാൻസായി വാങ്ങി.",
])
def test_agglutinated_advance(text):
    got = ex(text)
    assert got["advance"] == 1000.0, got
    if "800" in text:
        assert got["amount_paid"] == 800.0


# ------------------------------------------------------------- 7: glued case suffixes on names
@pytest.mark.parametrize("text,name", [
    ("ଗତକାଲି ଠିକାଦାର ବିଜୟଙ୍କଠାରୁ ୫୦୦ ଟଙ୍କା ମିଳିଲା।", "ବିଜୟ"),
    ("ଠିକାଦାର ସଞ୍ଜୟଙ୍କଠାରୁ ୨୫୦ ଟଙ୍କା ଆଡଭାନ୍ସ ନେଲି।", "ସଞ୍ଜୟ"),
    ("ମେସ୍ତ୍ରୀ ଠିକାଦାର ହରିଶଙ୍କ ପାଖରେ କାମ ଥିଲା", "ହରିଶ"),
    ("மேஸ்திரி மோகனிடம் ஆயிரம் ரூபாய் அட்வான்ஸ் வாங்கினேன்.", "மோகன்"),
    ("மேஸ்திரி சஞ்சய்யிடம் 250 ரூபாய் அட்வான்ஸ் வாங்கினேன்.", "சஞ்சய்"),
    ("കരാറുകാരൻ മോഹനിൽ നിന്ന് ആയിരം രൂപ അഡ്വാൻസ് വാങ്ങി.", "മോഹൻ"),
])
def test_case_suffix_stripped_from_name(text, name):
    assert ex(text)["contractor"] == name


def test_odia_payment_from_suffixed_contractor():
    got = ex("ଗତକାଲି ଠିକାଦାର ବିଜୟଙ୍କଠାରୁ ୫୦୦ ଟଙ୍କା ମିଳିଲା।")
    assert got["entry_type"] == "payment" and got["amount_paid"] == 500.0
    assert got["work_date"] == "2026-12-10"
