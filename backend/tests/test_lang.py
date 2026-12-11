"""lang: new languages (Marathi mr-IN, Gujarati gu-IN, Punjabi pa-IN, Assamese as-IN) + Bhojpuri/Maithili/Magahi
dialect words. Registry, fallback chain, rule-parser numbers/amounts/dialects, language detection, TTS/Translate
capability handling, complaint language selection, consent notice, quota messages. Sarvam is never called."""
from datetime import date

import pytest

from app import casework_text, complaint, extractor, i18n, identity, langdetect, languages, sarvam, usage_text
from app.config import settings
from app.rule_numbers import normalize_numbers

TODAY = date(2026, 12, 11)
NEW = ["mr-IN", "gu-IN", "pa-IN", "as-IN"]


def ex(text):
    return extractor.rule_extract(text, TODAY)


# ------------------------------------------------------------------ registry
def test_registry_is_the_single_list_of_languages():
    assert languages.CODES[:8] == ("hi-IN", "bn-IN", "od-IN", "ta-IN", "te-IN", "kn-IN", "ml-IN", "en-IN")
    assert list(languages.NEW_CODES) == NEW
    assert [l["code"] for l in i18n.WORKER_LANGUAGES] == list(languages.CODES)
    assert langdetect.SUPPORTED == languages.CODES
    assert all(l["stt"] for l in languages.LANGUAGES)              # a language is only added when Saaras supports it
    assert languages.BY_CODE["as-IN"]["tts"] is False               # Bulbul has no Assamese voice
    assert all(languages.BY_CODE[c]["tts"] for c in ("mr-IN", "gu-IN", "pa-IN"))
    assert sarvam.TTS_LANGS == set(languages.TTS_CODES) and "as-IN" not in sarvam.TTS_LANGS
    assert all(languages.BY_CODE[c]["translate"] for c in NEW)
    assert [languages.SHORT[c] for c in NEW] == ["mr", "gu", "pa", "as"]


def test_config_endpoint_exposes_capabilities(client):
    langs = {l["code"]: l for l in client.get("/api/config").json()["worker_languages"]}
    assert set(NEW) <= set(langs) and langs["as-IN"]["tts"] is False and langs["mr-IN"]["tts"] is True


def test_fallback_chain_new_language_goes_hindi_then_english():
    table = {"hi-IN": "हिन्दी", "en-IN": "English", "ta-IN": "தமிழ்"}
    assert languages.chain("mr-IN") == ("mr-IN", "hi-IN", "en-IN")
    assert languages.chain("ta-IN") == ("ta-IN", "en-IN")                 # the original eight still fall back to English
    assert languages.pick(table, "mr-IN") == "हिन्दी"                      # untranslated -> Hindi
    assert languages.pick(table, "ta-IN") == "தமிழ்" and languages.pick({"en-IN": "E"}, "gu-IN") == "E"
    assert languages.pick({"en-IN": "E"}, "xx-IN") == "E" and languages.pick({}, "mr-IN", "d") == "d"
    short_table = {"hi": "हि", "en": "E"}
    assert languages.pick(short_table, "pa-IN") == "हि"
    languages.register(table, {"mr-IN": "मराठी"})                         # an overlay wins over the Hindi fallback
    assert languages.pick(table, "mr-IN") == "मराठी" and languages.pick(table, "gu-IN") == "हिन्दी"


@pytest.mark.parametrize("lang", NEW)
def test_core_texts_exist_for_new_languages(lang):
    s = {"days_worked": 3, "total_hours": 24, "total_paid": 900, "total_pending": 300, "total_advance": 100,
         "net_owed": 200, "underpaid_days": 1, "total_shortfall": 80}
    draft = {"work_date": "2026-12-10", "site": "X", "contractor": "Y", "hours": 8, "amount_paid": 400,
             "amount_pending": 200, "advance": 100}
    for text in (i18n.confirmation_text(lang, draft, 50), i18n.spoken_summary(lang, s), i18n.complaint_spoken(lang, s)):
        assert text and text != i18n.confirmation_text("en-IN", draft, 50)
    assert i18n.spoken_summary(lang, s) != i18n.spoken_summary("hi-IN", s)             # really translated, not Hindi
    assert i18n.label("title", lang) not in ("Wage Complaint", i18n.label("title", "hi-IN"))
    assert i18n.statement(lang, {"name": "A", "city": "Kochi"}, s, "2026-12-01", "2026-12-10").count("₹") >= 3
    assert i18n.spoken_date(lang, "2026-12-11").startswith("11 ")


# ------------------------------------------------------------------ number words in every new language
@pytest.mark.parametrize("text,value", [
    # Marathi
    ("सातशे", 700), ("पाचशे", 500), ("दोन हजार", 2000), ("दीडशे", 150), ("अडीचशे", 250), ("साडे तीनशे", 350),
    ("शंभर", 100), ("दीड हजार", 1500), ("एक लाख", 100000),
    # Gujarati
    ("સાતસો", 700), ("બસો", 200), ("પાંચસો", 500), ("બે હજાર", 2000), ("દોઢસો", 150), ("અઢી હજાર", 2500),
    ("અઢીસો", 250), ("ત્રણ હજાર પાંચસો", 3500),
    # Punjabi
    ("ਸੱਤ ਸੌ", 700), ("ਦੋ ਹਜ਼ਾਰ", 2000), ("ਡੇਢ ਸੌ", 150), ("ਢਾਈ ਸੌ", 250), ("ਪੰਜ ਸੌ", 500), ("ਸਾਢੇ ਤਿੰਨ ਸੌ", 350),
    ("ਡੇਢ ਹਜ਼ਾਰ", 1500),
    # Assamese
    ("পাঁচশ", 500), ("দুই হাজাৰ", 2000), ("আঢ়ৈ হাজাৰ", 2500), ("দেৰ হাজাৰ", 1500), ("সাত শ", 700),
])
def test_number_words_new_languages(text, value):
    assert normalize_numbers(text) == str(value)


@pytest.mark.parametrize("text,hours", [("दहा तास", 10), ("દસ કલાક", 10), ("ਦਸ ਘੰਟੇ", 10), ("দহ ঘণ্টা", 10)])
def test_bare_number_before_hours_word(text, hours):
    assert normalize_numbers(text).split()[0] == str(hours)


def test_native_digits_are_read():
    assert ex("આજે ૮ કલાક કામ કર્યું, ૫૦૦ રૂપિયા આપ્યા")["hours"] == 8
    assert ex("ਅੱਜ ੮ ਘੰਟੇ ਕੰਮ ਕੀਤਾ, ੫੦੦ ਰੁਪਏ ਦਿੱਤੇ")["amount_paid"] == 500
    assert ex("আজি ৮ ঘণ্টা কাম কৰিলোঁ, ৫০০ টকা দিলে")["amount_paid"] == 500


# ------------------------------------------------------------------ amounts / hours / types per new language
@pytest.mark.parametrize("text,want", [
    ("आज सकाळी 8 ते संध्याकाळी 6 पर्यंत काम केले, ठेकेदार रमेश यांनी सातशे रुपये दिले, 200 बाकी",
     dict(start_time="08:00", end_time="18:00", hours=10.0, amount_paid=700.0, amount_pending=200.0, contractor="रमेश")),
    ("काल मी सरजापुर साइटवर नऊ तास काम केले, 300 रुपये बाकी आहेत",
     dict(hours=9.0, amount_pending=300.0, site="सरजापुर साइट")),
    ("ठेकेदार मोहन कडून पाचशे रुपये आगाऊ घेतले", dict(entry_type="advance", advance=500.0, contractor="मोहन")),
    ("आज काम मिळाले नाही", dict(entry_type="no_work")),
    ("આજે સવારે 8 થી સાંજે 6 સુધી કામ કર્યું, કોન્ટ્રાક્ટર રમેશે સાતસો રૂપિયા આપ્યા, 200 બાકી",
     dict(hours=10.0, amount_paid=700.0, amount_pending=200.0, contractor="રમેશ")),
    ("ગઈકાલે મેં સરજાપુર સાઇટ પર દસ કલાક કામ કર્યું, ત્રણસો રૂપિયા બાકી છે",
     dict(hours=10.0, amount_pending=300.0, site="સરજાપુર સાઇટ")),
    ("કોન્ટ્રાક્ટર મોહન પાસેથી પાંચસો રૂપિયા એડવાન્સ લીધા", dict(entry_type="advance", advance=500.0, contractor="મોહન")),
    ("આજે કામ મળ્યું નથી", dict(entry_type="no_work")),
    ("ਅੱਜ ਸਵੇਰੇ 8 ਤੋਂ ਸ਼ਾਮ 6 ਤੱਕ ਕੰਮ ਕੀਤਾ, ਠੇਕੇਦਾਰ ਰਮੇਸ਼ ਨੇ ਸੱਤ ਸੌ ਰੁਪਏ ਦਿੱਤੇ, 200 ਬਾਕੀ",
     dict(hours=10.0, amount_paid=700.0, amount_pending=200.0, contractor="ਰਮੇਸ਼")),
    ("ਕੱਲ੍ਹ ਮੈਂ ਸਰਜਾਪੁਰ ਸਾਈਟ 'ਤੇ ਦਸ ਘੰਟੇ ਕੰਮ ਕੀਤਾ, ਤਿੰਨ ਸੌ ਰੁਪਏ ਬਾਕੀ ਹਨ",
     dict(hours=10.0, amount_pending=300.0, site="ਸਰਜਾਪੁਰ ਸਾਈਟ")),
    ("ਠੇਕੇਦਾਰ ਮੋਹਨ ਤੋਂ ਪੰਜ ਸੌ ਰੁਪਏ ਐਡਵਾਂਸ ਲਏ", dict(entry_type="advance", advance=500.0, contractor="ਮੋਹਨ")),
    ("ਅੱਜ ਕੰਮ ਨਹੀਂ ਮਿਲਿਆ", dict(entry_type="no_work")),
    ("আজি পুৱা ৮ বজাৰ পৰা সন্ধিয়া ৬ বজালৈ কাম কৰিলোঁ, ঠিকাদাৰ ৰমেশে সাত শ টকা দিলে, ২০০ বাকী",
     dict(hours=10.0, amount_paid=700.0, amount_pending=200.0, contractor="ৰমেশ")),
    ("কালি মই সৰজাপুৰ ছাইটত দহ ঘণ্টা কাম কৰিলোঁ, তিনি শ টকা বাকী", dict(hours=10.0, amount_pending=300.0)),
    ("ঠিকাদাৰ মোহনৰ পৰা পাঁচশ টকা আগতীয়া ললোঁ", dict(entry_type="advance", advance=500.0, contractor="মোহন")),
    ("আজি কাম পোৱা নাই", dict(entry_type="no_work")),
])
def test_rule_parser_new_languages(text, want):
    d = ex(text)
    for k, v in want.items():
        assert d[k] == v, (k, d)


def test_dates_in_new_languages():
    assert ex("કાલે ગઈકાલે 8 કલાક કામ કર્યું")["work_date"] == "2026-12-10"
    assert ex("ગઈકાલે 8 કલાક કામ કર્યું")["work_date"] == "2026-12-10"
    assert ex("ਕੱਲ੍ਹ 8 ਘੰਟੇ ਕੰਮ ਕੀਤਾ")["work_date"] == "2026-12-10"
    assert ex("ਪਰਸੋਂ 8 ਘੰਟੇ ਕੰਮ ਕੀਤਾ")["work_date"] == "2026-12-09"
    assert ex("कालच नाही, परवा 8 तास काम केले")["work_date"] == "2026-12-09"
    assert ex("পৰহি 8 ঘণ্টা কাম কৰিলোঁ")["work_date"] == "2026-12-09"


# ------------------------------------------------------------------ Bhojpuri / Maithili / Magahi under the Hindi pipeline
@pytest.mark.parametrize("text,want", [
    ("आज 8 घंटा काम कइनी, ठेकेदार रमेश 500 रुपिया दिहलस, 200 बाकी बा",
     dict(hours=8.0, amount_paid=500.0, amount_pending=200.0, contractor="रमेश")),
    ("काल्हि 9 घंटा काम कइनी, 300 रुपिया बाकी बा, 400 मिलल",
     dict(hours=9.0, amount_paid=400.0, amount_pending=300.0, work_date="2026-12-10")),
    ("आइ 8 घंटा काज केलहुँ, ठेकेदार मोहन 500 टाका देलक, 300 बाँकी छै",           # Maithili
     dict(hours=8.0, amount_paid=500.0, amount_pending=300.0, contractor="मोहन")),
    ("काल 600 रुपया भेटल, 100 बचल बा", dict(amount_paid=600.0, amount_pending=100.0)),
    ("ठेकेदार दिनेश से डेढ़ हजार रुपया एडवांस दिहलस", dict(advance=1500.0)),
    ("आज काम नहि भेटल", dict(entry_type="no_work")),
    ("आज काम नइखे मिलल", dict(entry_type="no_work")),
    ("ठेकेदार सुरेश काम से निकाल देलक", dict(entry_type="told_to_leave", contractor="सुरेश")),
    ("ठेकेदार सुरेश 200 रुपिया काट लेलक", dict(entry_type="deduction", amount=200.0)),
    ("ठेकेदार सुरेश 300 रुपिया रोक लिहलस", dict(entry_type="withheld", amount=300.0)),
])
def test_bhojpuri_maithili_magahi_words(text, want):
    d = ex(text)
    for k, v in want.items():
        assert d[k] == v, (k, d)


def test_existing_hindi_demo_lines_unchanged():
    d = ex("आज सरजापुर साइट पर सुरेश ठेकेदार के यहाँ 10 घंटे काम किया, 400 मिले, 300 बाकी")
    assert d["hours"] == 10.0 and d["amount_paid"] == 400.0 and d["amount_pending"] == 300.0
    assert d["site"] == "सरजापुर साइट" and d["entry_type"] == "work"
    assert ex("नहीं, 9 घंटे")["hours"] == 9.0
    assert ex("आज काम नहीं मिला")["entry_type"] == "no_work"


# ------------------------------------------------------------------ read-back through the API in a new language
@pytest.mark.parametrize("lang,ask", [("mr-IN", "हे बरोबर आहे का?"), ("gu-IN", "શું આ બરાબર છે?"),
                                       ("pa-IN", "ਕੀ ਇਹ ਸਹੀ ਹੈ?"), ("as-IN", "এইটো ঠিক নে?")])
def test_extract_reads_back_in_the_new_language(client, lang, ask):
    r = client.post("/api/extract", json={"worker_id": 1, "transcript": "ਅੱਜ 8 ਘੰਟੇ ਕੰਮ ਕੀਤਾ, 500 ਰੁਪਏ ਦਿੱਤੇ", "language": lang})
    assert r.status_code == 200
    assert ask in r.json()["confirmation_text"]


def test_money_flow_read_back_in_new_language(client):
    r = client.post("/api/extract", json={"worker_id": 1, "transcript": "ठेकेदार मोहन कडून पाचशे रुपये आगाऊ घेतले",
                                          "language": "mr-IN"})
    d = r.json()
    assert d["draft"]["entry_type"] == "advance" and "हे बरोबर आहे का?" in d["confirmation_text"]


# ------------------------------------------------------------------ language detection
def test_langdetect_accepts_new_scripts():
    mr = "आज आठ तास काम केले ठेकेदाराने सातशे रुपये दिले"
    gu = "આજે આઠ કલાક કામ કર્યું કોન્ટ્રાક્ટરે સાતસો રૂપિયા આપ્યા"
    pa = "ਅੱਜ ਅੱਠ ਘੰਟੇ ਕੰਮ ਕੀਤਾ ਠੇਕੇਦਾਰ ਨੇ ਸੱਤ ਸੌ ਰੁਪਏ ਦਿੱਤੇ"
    asm = "আজি আঠ ঘণ্টা কাম কৰিলোঁ ঠিকাদাৰে সাত শ টকা দিলে"
    assert langdetect.resolve("ta-IN", "gu-IN", 0.95, gu)["language_used"] == "gu-IN"
    assert langdetect.resolve("ta-IN", "pa-IN", 0.95, pa)["language_used"] == "pa-IN"
    assert langdetect.resolve("od-IN", "mr-IN", 0.95, mr)["language_used"] == "mr-IN"
    assert langdetect.resolve("te-IN", "as-IN", 0.95, asm)["language_used"] == "as-IN"
    # the code says Gujarati but the text is Devanagari (or the other way round): keep the UI language
    r = langdetect.resolve("ta-IN", "gu-IN", 0.95, mr)
    assert r["language_used"] == "ta-IN" and r["reason"] == "script_mismatch"
    assert langdetect.resolve("ta-IN", "mr-IN", 0.95, gu)["reason"] == "script_mismatch"


def test_langdetect_sibling_guard_hindi_marathi_bengali_assamese():
    mr = "आज आठ तास काम केले ठेकेदाराने सातशे रुपये दिले"
    # a Bhojpuri / Hindi speaker misdetected as Marathi must not flip: needs >= 0.9
    r = langdetect.resolve("hi-IN", "mr-IN", 0.8, mr)
    assert r["language_used"] == "hi-IN" and r["reason"] == "sibling_language"
    assert langdetect.resolve("hi-IN", "mr-IN", 0.95, mr)["language_used"] == "mr-IN"
    assert langdetect.resolve("mr-IN", "hi-IN", 0.8, mr)["language_used"] == "mr-IN"
    asm = "আজি আঠ ঘণ্টা কাম কৰিলোঁ ঠিকাদাৰে সাত শ টকা দিলে"
    assert langdetect.resolve("bn-IN", "as-IN", 0.75, asm)["reason"] == "sibling_language"
    # unrelated pairs keep the old 0.6 threshold
    assert langdetect.resolve("hi-IN", "ta-IN", 0.7, "இன்று எட்டு மணி நேரம் வேலை செய்தேன்")["language_used"] == "ta-IN"


# ------------------------------------------------------------------ Sarvam capability handling (no network)
def test_tts_only_calls_sarvam_for_languages_with_a_voice(monkeypatch):
    monkeypatch.setenv("SARVAM_API_KEY", "test-key")
    sent = []

    def fake_post(path, **kw):
        sent.append((path, kw.get("json")))
        return {"audios": ["QUJD"]}

    monkeypatch.setattr(sarvam, "_post", lambda path, kind="", units=0, **kw: fake_post(path, **kw))
    assert sarvam.tts("नमस्कार", "mr-IN") == "QUJD"
    assert sent[-1][1]["language_code"] == "mr-IN" and sent[-1][1]["speaker"] == settings.tts_speaker
    sarvam.tts("ਸਤ ਸ੍ਰੀ ਅਕਾਲ", "pa-IN")
    assert sent[-1][1]["language_code"] == "pa-IN"
    n = len(sent)
    with pytest.raises(sarvam.SarvamError):                # Assamese: no Bulbul voice -> caller falls back to browser speech
        sarvam.tts("নমস্কাৰ", "as-IN")
    assert len(sent) == n


def test_tts_endpoint_falls_back_to_browser_for_assamese(client, monkeypatch):
    monkeypatch.setenv("SARVAM_API_KEY", "test-key")
    monkeypatch.setattr(sarvam, "_post", lambda *a, **k: {"audios": ["QUJD"]})
    r = client.post("/api/tts", json={"text": "নমস্কাৰ", "language": "as-IN"}).json()
    assert r["audio_base64"] is None and r["fallback"] == "browser"
    r = client.post("/api/tts", json={"text": "नमस्कार", "language": "mr-IN"}).json()
    assert r["audio_base64"] == "QUJD" and r["fallback"] is None


# ------------------------------------------------------------------ complaint: worker-language section
def _worker(lang):
    return {"name": "Test", "city": "Kochi", "language": lang}


_SUM = {"days_worked": 3, "total_paid": 900, "total_pending": 300, "total_advance": 100, "underpaid_days": 1,
        "total_shortfall": 80, "total_hours": 24, "net_owed": 200}


@pytest.mark.parametrize("lang", NEW)
def test_complaint_uses_the_new_language(lang, monkeypatch):
    monkeypatch.setenv("SARVAM_API_KEY", "")
    assert casework_text.worker_statement_source(lang) == "static"
    st = complaint.build_statements(_worker(lang), _SUM, "2026-12-01", "2026-12-10", "ml-IN")
    assert st["worker"] and st["worker"] != st["english"] and st["note"] is None
    assert st["worker"] == casework_text.s45_statement(lang, _worker(lang), _SUM, "2026-12-01", "2026-12-10", {})


def test_complaint_translates_when_no_template_but_translate_supports_it(monkeypatch):
    monkeypatch.setenv("SARVAM_API_KEY", "test-key")
    table = casework_text.STATEMENT_S45
    ov = languages._EXTRA[id(table)]
    saved = dict(ov[1])
    ov[1].pop("as-IN", None); ov[1].pop("as", None)               # pretend Assamese has no static template
    calls = []
    monkeypatch.setattr(sarvam, "translate", lambda text, src, tgt: calls.append((src, tgt)) or f"[{tgt}] {text[:12]}")
    try:
        assert casework_text.worker_statement_source("as-IN") == "translate"
        st = complaint.build_statements(_worker("as-IN"), _SUM, "2026-12-01", "2026-12-10", "ml-IN")
        assert st["worker"].startswith("[as-IN]") and st["note"] is None
        assert ("en-IN", "as-IN") in calls and ("as-IN", "ml-IN") in calls
        # translate fails -> English + state language only, with a note
        def boom(*a):
            raise sarvam.SarvamError("down")
        monkeypatch.setattr(sarvam, "translate", boom)
        st = complaint.build_statements(_worker("as-IN"), _SUM, "2026-12-01", "2026-12-10", "ml-IN")
        assert st["worker"] is None and st["note"] and st["english"]
        html = complaint.render({**_worker("as-IN"), "id": 1, "hisaab_id": "HS-1", "phone": None, "state": "Kerala"},
                                [], {**_SUM, "chain_valid": True}, {"valid": True, "head_hash": "x"}, "ml-IN", st)
        assert "not available" in html
    finally:
        ov[1].clear(); ov[1].update(saved)


# ------------------------------------------------------------------ consent notice, quota messages
@pytest.mark.parametrize("lang", NEW)
def test_consent_notice_and_quota_messages(lang):
    n = identity.notice_text(lang)
    assert n and n != identity.notice_text("hi-IN") and n != identity.notice_text("en-IN")
    assert len(identity.notice_payload()["languages"][lang]["items"]) == len(identity.PURPOSES)
    for fn in (usage_text.limit_msg, usage_text.resting_msg, usage_text.rate_msg):
        assert fn(lang) not in (fn("hi-IN"), fn("en-IN"))


def test_quota_message_for_unknown_language_is_hindi():
    assert usage_text.limit_msg("xx-IN") == usage_text.limit_msg("hi-IN")
