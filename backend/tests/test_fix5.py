"""fix5: "who is Suresh?", spoken phone numbers, case status without the LLM, hearing reminders, family access
cooling-off. No network, no Sarvam key, WhatsApp mocked."""
import itertools
from datetime import date, datetime, timedelta, timezone

import pytest

from app import (access, agent_tools, casework, claim, db, demo_reset, engagements, fix5, fix5_text, gang, identity,
                 languages, number_words as nw, voice_agent, whatsapp, welfare)
from app import voice_agent_routes as vroutes
# the family-access helpers of the access tests (fixtures `cw` and `fake` come with them)
from test_access import (add_nominee, audit_actions, bearer, cw, cw_token_for, fake, link_wa, login, make_worker,  # noqa: F401
                         second_cw, wa_post)

_n = itertools.count(1)
ALL_LANGS = [c for c in ("hi-IN", "bn-IN", "od-IN", "ta-IN", "te-IN", "kn-IN", "ml-IN", "en-IN", "mr-IN", "gu-IN",
                         "pa-IN", "as-IN")]


def new_worker(client, lang="hi-IN", name=None):
    return client.post("/api/workers", json={"name": name or f"Fix5 Tester {next(_n)}", "language": lang,
                                             "city": "Bengaluru", "phone": "9876543210"}).json()


def day_entry(client, wid, contractor="Ravi", back=1, **kw):
    d = (date.today() - timedelta(days=back)).isoformat()
    r = client.post("/api/entries", json={"worker_id": wid, "work_date": d, "hours": 8, "amount_paid": 600,
                                          "contractor": contractor, "site": "Hebbal", **kw})
    assert r.status_code == 200, r.text
    return r.json()


def turn(conn, worker, text, lang="hi-IN", key=False, st=None):
    return voice_agent.process(conn, worker, st or voice_agent.new_state(), text, lang, key_set=key)


@pytest.fixture()
def demo(client, conn):
    demo_reset.demo_reset(conn)
    dw = identity.worker_by_hisaab_id(conn, identity.DEMO_HISAAB_ID)
    return db.get_worker(conn, dw["id"])


def suresh_id(conn, wid):
    return next(e["id"] for e in engagements.list_for(conn, wid) if e["contractor_name"] == "Suresh Yadav")


# ===================================================================== 1. who is <name>?

WHO_NAMES = [
    ("सुरेश कौन है?", "hi-IN"), ("सुरेश कौन हैं", "hi-IN"), ("Suresh kaun hai", "hi-IN"), ("suresh kon hai?", "hi-IN"),
    ("who is Suresh?", "en-IN"), ("Who's Suresh", "en-IN"), ("Suresh Yadav kaun hai", "hi-IN"),
    ("ठेकेदार सुरेश कौन है", "hi-IN"),
    ("সুরেশ কে?", "bn-IN"), ("ସୁରେଶ କିଏ?", "od-IN"), ("சுரேஷ் யார்?", "ta-IN"), ("సురేష్ ఎవరు?", "te-IN"),
    ("ಸುರೇಶ್ ಯಾರು?", "kn-IN"), ("സുരേഷ് ആരാണ്?", "ml-IN"), ("सुरेश कोण आहे?", "mr-IN"),
    ("સુરેશ કોણ છે?", "gu-IN"), ("ਸੁਰੇਸ਼ ਕੌਣ ਹੈ?", "pa-IN"), ("সুৰেশ কোন?", "as-IN"),
]
WHO_MINE = [
    "मेरा ठेकेदार कौन है?", "mera thekedar kaun hai", "who is my contractor?", "আমার ঠিকাদার কে?",
    "என் ஒப்பந்தக்காரர் யார்?", "నా కాంట్రాక్టర్ ఎవరు?", "ನನ್ನ ಗುತ್ತಿಗೆದಾರ ಯಾರು?", "എന്റെ കരാറുകാരൻ ആരാണ്?",
    "माझा ठेकेदार कोण आहे?", "મારો કોન્ટ્રાક્ટર કોણ છે?", "ਮੇਰਾ ਠੇਕੇਦਾਰ ਕੌਣ ਹੈ?", "ମୋ ଠିକାଦାର କିଏ?",
]
NOT_WHO = [
    "सुरेश का कितना बाकी है?", "मेरा सबूत कितना पक्का है?", "आज सरजापुर साइट पर सुरेश ठेकेदार के यहाँ 10 घंटे काम किया, 400 मिले, 300 बाकी",
    "आज मैं और सुनीता ने सरजापुर साइट पर सुरेश के यहाँ 8 घंटे काम किया, 900 मिले", "मेरी टीम का हिसाब बताओ",
    "मेरी टीम में कौन कौन है", "मेरा ठेकेदार कौन कौन है?", "मैं कौन हूँ", "kaun hai", "शिकायत बनाओ", "मेरा कितना बाकी है?",
    "who am I", "Suresh ka number 9845000000 hai", "कौन सी साइट",
]


@pytest.mark.parametrize("text,lang", WHO_NAMES)
def test_who_match_names(text, lang):
    m = fix5.who_match(text)
    assert m is not None and m["name"], (text, m)
    assert fix5._sk(m["name"].split()[0]) == "srs", m


@pytest.mark.parametrize("text", WHO_MINE)
def test_who_match_my_contractor(text):
    assert fix5.who_match(text) == {"name": ""}, text


@pytest.mark.parametrize("text", NOT_WHO)
def test_who_does_not_steal(text):
    assert fix5.who_match(text) is None, text


def test_rule_layer_does_not_steal_demo_lines(client, conn, demo):
    for text in NOT_WHO:
        assert fix5.rule_match(conn, demo, text) is None, text


@pytest.mark.parametrize("text,lang", WHO_NAMES)
def test_who_is_suresh_opens_his_proof(client, conn, demo, text, lang):
    r = turn(conn, demo, text, lang)           # no key
    assert r.tool == "who_is_contractor" and r.state == "done", (text, r)
    assert r.ui == {"go": "proof", "engagement_id": suresh_id(conn, demo["id"])}
    # Latin-script contractor name, spoken in the app language
    assert "Suresh Yadav" in r.text


def test_who_is_answer_has_firm_employer_and_level(client, conn, demo):
    r = turn(conn, demo, "सुरेश कौन है?")
    assert "Suresh Yadav" in r.text and "Yadav Labour Supply" in r.text and "Nirmaan Homes" in r.text
    assert "मज़बूत" in r.text                                   # Proof: Strong, as in the finale demo
    en = turn(conn, demo, "who is Suresh?", "en-IN")
    assert "Your proof is strong" in en.text and "Principal employer: Nirmaan Homes" in en.text


def test_who_is_my_contractor_uses_current_engagement(client, conn, demo):
    r = turn(conn, demo, "मेरा ठेकेदार कौन है?")
    assert r.tool == "who_is_contractor" and r.ui["go"] == "proof" and r.ui["engagement_id"]


def test_who_is_works_before_the_llm_even_with_a_key(client, conn, demo, monkeypatch):
    def boom(*a, **k):
        raise AssertionError("the LLM must not be asked")
    monkeypatch.setattr(voice_agent, "llm_route", boom)
    r = turn(conn, demo, "सुरेश कौन है?", key=True)
    assert r.tool == "who_is_contractor" and r.ui["go"] == "proof"


def test_demo_lines_still_route_as_before(client, conn, demo):
    assert turn(conn, demo, "सुरेश का कितना बाकी है?").tool == "get_balance"
    r = turn(conn, demo, "मेरा सबूत कितना पक्का है?")
    assert r.tool == "get_proof_strength" and r.ui["go"] == "proof"
    assert "मज़बूत" in r.text
    assert vroutes.match("मेरी टीम का हिसाब")["tool"] == "get_team_balance"


def test_who_unknown_name_offers_to_add(client, conn, demo):
    r = turn(conn, demo, "रमेश कौन है?")
    assert r.tool == "who_is_contractor" and r.ui == {}
    assert "रमेश" in r.text and "नहीं मिला" in r.text and "8 घंटे" in r.text
    en = turn(conn, demo, "who is Mahesh?", "en-IN")
    assert "could not find Mahesh" in en.text and "log a day" in en.text


def test_who_nobody_recorded(client, conn):
    w = db.get_worker(conn, new_worker(client)["id"])
    r = turn(conn, w, "मेरा ठेकेदार कौन है?")
    assert "कोई ठेकेदार दर्ज नहीं" in r.text


def test_who_team_member_keeps_the_team_answer(client, conn):
    w = new_worker(client)
    day_entry(client, w["id"], contractor="Ravi")
    worker = db.get_worker(conn, w["id"])
    gang.add_member(conn, worker, "Sunita", "wife")
    r = turn(conn, worker, "सुनीता कौन है?")
    assert r.tool == "who_is_contractor" and r.ui.get("go") == "team"          # the existing get_team_balance answer
    r2 = turn(conn, worker, "Ravi kaun hai", "en-IN")                          # a contractor, not a member
    assert r2.ui["go"] == "proof" and "Ravi" in r2.text


def test_who_texts_in_all_12_languages():
    for lang in ALL_LANGS:
        for key, kw in (("who_found", {"name": "X"}), ("who_firm", {"firm": "F"}), ("who_emp", {"emp": "E"}),
                        ("who_level", {"level": "L"}), ("who_none", {"name": "X"}), ("who_nobody", {}),
                        ("hear_d1", {"date": "D", "org": "O"}), ("hear_d0", {"date": "D", "org": "O"}),
                        ("cool_notify", {"org": "O", "nominee": "N", "when": "W"}), ("cool_stopped", {}), ("cool_none", {})):
            assert languages.has_entry(fix5_text.TEXT[key], lang), (key, lang)
            assert fix5_text.t(key, lang, **kw).strip()
        for lv in ("strong", "fair", "weak"):
            assert languages.has_entry(fix5_text.TEXT["lv_" + lv], lang)


def test_proof_screen_honours_engagement_id():
    js = open("/app/frontend/js/features/proof.js", encoding="utf-8").read()
    assert "focus:" in js and "S.eid = eid" in js
    va = open("/app/frontend/js/features/voice-agent.js", encoding="utf-8").read()
    assert "app.proof.focus(ui.engagement_id)" in va


# ===================================================================== 2. spoken phone numbers

D = {   # digit words 0..9 per language (native script, as a worker or STT would say them)
    "hi": "शून्य एक दो तीन चार पाँच छह सात आठ नौ",
    "hi-rom": "shunya ek do teen chaar paanch chhe saat aath nau",
    "en": "zero one two three four five six seven eight nine",
    "bn": "শূন্য এক দুই তিন চার পাঁচ ছয় সাত আট নয়",
    "od": "ଶୂନ୍ୟ ଏକ ଦୁଇ ତିନି ଚାରି ପାଞ୍ଚ ଛଅ ସାତ ଆଠ ନଅ",
    "ta": "பூஜ்ஜியம் ஒன்று இரண்டு மூன்று நான்கு ஐந்து ஆறு ஏழு எட்டு ஒன்பது",
    "te": "సున్నా ఒకటి రెండు మూడు నాలుగు ఐదు ఆరు ఏడు ఎనిమిది తొమ్మిది",
    "kn": "ಸೊನ್ನೆ ಒಂದು ಎರಡು ಮೂರು ನಾಲ್ಕು ಐದು ಆರು ಏಳು ಎಂಟು ಒಂಬತ್ತು",
    "ml": "പൂജ്യം ഒന്ന് രണ്ട് മൂന്ന് നാല് അഞ്ച് ആറ് ഏഴ് എട്ട് ഒമ്പത്",
    "mr": "शून्य एक दोन तीन चार पाच सहा सात आठ नऊ",
    "gu": "શૂન્ય એક બે ત્રણ ચાર પાંચ છ સાત આઠ નવ",
    "pa": "ਜ਼ੀਰੋ ਇੱਕ ਦੋ ਤਿੰਨ ਚਾਰ ਪੰਜ ਛੇ ਸੱਤ ਅੱਠ ਨੌ",
    "as": "শূন্য এক দুই তিনি চাৰি পাঁচ ছয় সাত আঠ নয়",
}


def say_digits(lang, digits):
    words = D[lang].split()
    return " ".join(words[int(c)] for c in digits)


@pytest.mark.parametrize("lang", sorted(D))
def test_parse_phone_digit_words_per_language(lang):
    for phone in ("9845000000", "9876543210", "7001234567"):
        assert nw.parse_phone(say_digits(lang, phone), lang) == phone, (lang, phone)
        assert nw.parse_phone(f"नंबर {say_digits(lang, phone)} है", lang) == phone     # with words around it


def test_parse_phone_spoken_examples_from_the_brief():
    p = "9845000000"
    assert nw.parse_phone("नौ आठ चार पाँच शून्य शून्य शून्य शून्य शून्य शून्य") == p
    assert nw.parse_phone("nau aath chaar paanch zero zero zero zero zero zero") == p
    assert nw.parse_phone("nine eight four five oh oh oh oh oh oh") == p
    assert nw.parse_phone("98450 शून्य शून्य शून्य शून्य शून्य") == p                  # mixed digits and words
    assert nw.parse_phone("98450 zero zero 000") == p
    assert nw.parse_phone("98450 00000") == p and nw.parse_phone("98450-00000") == p


def test_parse_phone_double_triple_and_prefixes():
    assert nw.parse_phone("nine eight double five zero zero zero zero zero zero") == "9855000000"
    assert nw.parse_phone("नौ आठ डबल पाँच शून्य शून्य शून्य शून्य शून्य शून्य") == "9855000000"
    assert nw.parse_phone("nine triple eight zero zero zero zero zero zero") == "9888000000"
    assert nw.parse_phone("+91 98450 00000") == "9845000000"
    assert nw.parse_phone("+919845000000") == "9845000000"
    assert nw.parse_phone("0 98450 00000") == "9845000000"
    assert nw.parse_phone("91 nau aath chaar paanch zero zero zero zero zero zero") == "9845000000"
    assert nw.parse_phone("९८४५० ००००० है") == "9845000000"                           # Devanagari digits
    assert nw.parse_phone("९८४५०००००० ") == "9845000000"


def test_parse_phone_rejects_bad_numbers():
    for bad in ("", "kuch nahi", "98450", "nine eight four five", "1234567890", "5845000000", "98450000001",
                "ninety eight forty five", "आज 500 रुपये मिले"):
        assert nw.parse_phone(bad) is None, bad
    assert nw.group_phone("9845000000") == "98450 00000"
    assert nw.spoken_phone("9845000000") == "9 8 4 5 0, 0 0 0 0 0"


def test_contractor_phone_by_voice_words(client, conn):
    w = new_worker(client)
    day_entry(client, w["id"], contractor="Ravi")
    worker = db.get_worker(conn, w["id"])
    st = voice_agent.new_state()
    r = turn(conn, worker, "Ravi का नंबर नौ आठ चार पाँच शून्य शून्य शून्य शून्य शून्य शून्य है", st=st)
    assert r.state == "confirm" and r.pending["tool"] == "set_contractor_phone", r
    assert "9 8 4 5 0, 0 0 0 0 0" in r.text                                     # read back digit-grouped
    assert engagements.list_for(conn, w["id"])[0]["contractor_phone"] is None   # not saved before the yes
    r2 = turn(conn, worker, "हाँ", st=st)
    assert r2.state == "done" and engagements.list_for(conn, w["id"])[0]["contractor_phone"] == "9845000000"


@pytest.mark.parametrize("text", [
    "Ravi ka number nau aath chaar paanch zero zero zero zero zero zero hai",
    "Ravi's phone number is nine eight four five oh oh oh oh oh oh",
    "रवि का फोन नंबर 98450 शून्य शून्य शून्य शून्य शून्य",
    "ரவி எண் ஒன்பது எட்டு நான்கு ஐந்து பூஜ்ஜியம் பூஜ்ஜியம் பூஜ்ஜியம் பூஜ்ஜியம் பூஜ்ஜியம் பூஜ்ஜியம்",
])
def test_contractor_phone_route_matches_words(text):
    m = vroutes.match(text)
    assert m and m["tool"] == "set_contractor_phone" and m["args"]["phone"] == "9845000000", (text, m)


def test_nominee_chain_and_team_phone_by_words(client, conn):
    w = new_worker(client)
    worker = db.get_worker(conn, w["id"])
    words = "nine eight four five zero zero zero zero zero one"
    prev = agent_tools.run_tool("add_nominee", conn, worker, {"name": "Sunita", "relation": "wife", "phone": words})
    assert prev["data"]["pending"]["args"]["phone"] == "9845000001"
    assert "9 8 4 5 0, 0 0 0 0 1" in agent_tools.speak_text(prev, "en-IN")
    done = agent_tools.run_tool("add_nominee", conn, worker, prev["data"]["pending"]["args"], confirmed=True)
    assert done["ok"] and access.list_nominees(conn, w["id"])[0]["phone"] == "9845000001"
    cp = agent_tools.run_tool("add_chain_link", conn, worker, {"name": "Rajesh", "role": "mukadam", "phone": words})
    assert cp["data"]["pending"]["args"]["phone"] == "9845000001"
    assert "9 8 4 5 0, 0 0 0 0 1" in agent_tools.speak_text(cp, "en-IN")
    tp = agent_tools.run_tool("add_team_member", conn, worker, {"name": "Meena", "relation": "wife",
                                                                "phone": "९८४५०००००१"})
    assert tp["data"]["pending"]["args"]["phone"] == "9845000001"
    # digits still work as before
    cp2 = agent_tools.run_tool("add_chain_link", conn, worker, {"name": "Raju", "phone": "9845000002"})
    assert cp2["data"]["pending"]["args"]["phone"] == "9845000002"


# ===================================================================== 3. case status without the LLM

CASE_LINES = [
    "मेरे केस का क्या हुआ?", "mera case kahan tak pahuncha", "Mera case kahan tak pahuncha?", "what happened to my case?",
    "when is my next hearing?", "अगली तारीख कब है?", "agli tareekh kab hai", "मेरी अगली सुनवाई कब है", "मेरा केस कहाँ तक पहुँचा",
    "আমার মামলার কী হল?", "আমার কেসের স্থিতি কী", "আমার পরের শুনানি কবে?", "ମୋ କେସ୍ କଣ ହେଲା?", "ମୋ ପରବର୍ତ୍ତୀ ଶୁଣାଣି କେବେ?",
    "என் வழக்கு என்ன ஆனது?", "அடுத்த விசாரணை எப்போது?", "నా కేసు ఏమైంది?", "తదుపరి విచారణ ఎప్పుడు?",
    "ನನ್ನ ಕೇಸ್ ಏನಾಯಿತು?", "ಮುಂದಿನ ವಿಚಾರಣೆ ಯಾವಾಗ?", "എന്റെ കേസ് എന്തായി?", "അടുത്ത വിചാരണ എപ്പോൾ?",
    "माझ्या केसचे काय झाले?", "पुढची सुनावणी केव्हा?", "મારા કેસનું શું થયું?", "આગામી સુનાવણી ક્યારે છે?",
    "ਮੇਰੇ ਕੇਸ ਦਾ ਕੀ ਹੋਇਆ?", "ਅਗਲੀ ਸੁਣਵਾਈ ਕਦੋਂ ਹੈ?", "মোৰ গোচৰৰ কি হ'ল?",
]


@pytest.mark.parametrize("text", CASE_LINES)
def test_case_status_keywords(text):
    assert fix5.case_match(text), text


@pytest.mark.parametrize("text", [
    "मेरा कितना बाकी है?", "शिकायत बनाओ", "आज की तारीख क्या है", "सुरेश का कितना बाकी है?", "मेरा सबूत कितना पक्का है?",
    "आज 8 घंटे काम किया 600 मिले", "who is Suresh?", "मेरी टीम का हिसाब", "मेरी अगली तारीख 12 को है", "ledger kholo",
])
def test_case_status_does_not_steal(text):
    assert not fix5.case_match(text), text


def test_case_status_answers_with_no_sarvam_key(client, conn, monkeypatch):
    monkeypatch.delenv("SARVAM_API_KEY", raising=False)
    from app.config import settings
    assert not settings.sarvam_key_set
    w = new_worker(client)
    wid = w["id"]
    worker = db.get_worker(conn, wid)
    case = casework.create_case(conn, worker, "demo", "Tester", source="worker", title="Unpaid wages - test") \
        if casework.is_linked(conn, wid, "demo") else None
    if case is None:
        casework.link_worker(conn, worker, "DEMO")
        case = casework.create_case(conn, worker, "demo", "Tester", source="worker", title="Unpaid wages - test")
    hearing = (date.today() + timedelta(days=9)).isoformat()
    claim.record_update(conn, case, "hearing", "Tester", hearing_date=hearing)
    for text in ("मेरे केस का क्या हुआ?", "mera case kahan tak pahuncha", "what happened to my case?",
                 "when is my next hearing?", "अगली तारीख कब है?"):
        r = turn(conn, worker, text, "hi-IN" if text[0] not in "mwW" else "en-IN", key=False)
        assert r.tool == "get_case_status" and r.state == "done" and r.ui.get("go") == "mycase", (text, r)
        assert f" {int(hearing[8:])} " in f" {r.text} " and hearing not in r.text, (text, r.text)  # spoken date ("20 दिसंबर"), not ISO


def test_case_status_for_a_worker_without_a_case(client, conn):
    worker = db.get_worker(conn, new_worker(client)["id"])
    r = turn(conn, worker, "मेरे केस का क्या हुआ?")
    assert r.tool == "get_case_status" and r.text and "चाबी" not in r.text


# ===================================================================== 4. hearing reminders

IST = welfare.IST


def mk_hearing(conn, worker_id, days_ahead=1, org="demo", status=None):
    worker = db.get_worker(conn, worker_id)
    if not casework.is_linked(conn, worker_id, org):
        casework.link_worker(conn, worker, "DEMO")
    case = casework.create_case(conn, worker, org, "Tester", source="worker", title="Unpaid wages - SECRET TITLE")
    hd = (welfare.today_ist() + timedelta(days=days_ahead)).isoformat()
    claim.record_update(conn, case, "hearing", "Tester", hearing_date=hd)
    if status:
        conn.execute("UPDATE cases SET status=? WHERE id=?", (status, case["id"]))
    return conn.execute("SELECT * FROM cases WHERE id=?", (case["id"],)).fetchone(), hd


def wa_setup(conn, wid, last_inbound_hours=1, lang="hi-IN", active=1):
    conn.execute("DELETE FROM wa_links WHERE worker_id=?", (wid,))
    conn.execute("DELETE FROM wa_reminders WHERE worker_id=?", (wid,))
    conn.execute("DELETE FROM claim_wa_queue WHERE worker_id=?", (wid,))
    conn.insert("INSERT INTO wa_links (wa_id, worker_id, language, linked_at, last_inbound_at, active) VALUES (?,?,?,?,?,?)",
                (f"91991{wid:07d}", wid, lang, whatsapp.now_iso(), whatsapp.now_iso(timedelta(hours=-last_inbound_hours)), active))
    return f"91991{wid:07d}"


@pytest.fixture()
def wa_on(monkeypatch):
    sent = []
    monkeypatch.setattr(whatsapp, "enabled", lambda: True)
    monkeypatch.setattr(whatsapp, "send_text", lambda wa_id, text: sent.append((wa_id, text)) or True)
    monkeypatch.setattr(whatsapp, "send_template", lambda *a, **k: sent.append(("template",)) or True)
    return sent


def at(day_offset, hour, minute=0):
    d = welfare.today_ist() + timedelta(days=day_offset)
    return datetime(d.year, d.month, d.day, hour, minute, tzinfo=IST)


def test_selection_windows(client, conn):
    w = new_worker(client)
    c1, d1 = mk_hearing(conn, w["id"], 1)
    today = welfare.today_ist()
    assert [(d["kind"], d["date"]) for d in fix5.due_hearings(conn, w["id"], today)] == [("d1", d1)]
    assert [d["kind"] for d in fix5.due_hearings(conn, w["id"], today + timedelta(days=1))] == ["d0"]
    assert fix5.due_hearings(conn, w["id"], today - timedelta(days=1)) == []            # two days out: not yet
    assert fix5.due_hearings(conn, w["id"], today + timedelta(days=2)) == []            # past: no
    conn.execute("UPDATE cases SET status='resolved' WHERE id=?", (c1["id"],))
    assert fix5.due_hearings(conn, w["id"], today) == []                                # closed case: no reminder


def test_only_a_hearing_shared_with_the_worker_counts(client, conn):
    w = new_worker(client)
    worker = db.get_worker(conn, w["id"])
    casework.link_worker(conn, worker, "DEMO") if not casework.is_linked(conn, w["id"], "demo") else None
    case = casework.create_case(conn, worker, "demo", "Tester", source="worker", title="x")
    conn.execute("UPDATE cases SET next_action_date=? WHERE id=?",
                 ((welfare.today_ist() + timedelta(days=1)).isoformat(), case["id"]))     # caseworker-only date
    assert fix5.due_hearings(conn, w["id"], welfare.today_ist()) == []


def test_day_before_and_morning_of_each_sent_once(client, conn, wa_on):
    w = new_worker(client)
    wid = w["id"]
    case, hd = mk_hearing(conn, wid, 1)
    wa_setup(conn, wid)
    out = fix5.run_hearing_reminders(conn, at(0, 10))
    assert out["sent"] == 1 and len(wa_on) == 1
    text = wa_on[0][1]
    assert "कल" in text and "सुनवाई" in text
    assert "SECRET TITLE" not in text and "Unpaid" not in text and "₹" not in text    # nothing beyond date / place / bring
    assert "पहचान पत्र" in text
    # again the same day (cap cleared on purpose) and from a second cron run: once only
    conn.execute("DELETE FROM wa_reminders WHERE worker_id=?", (wid,))
    assert fix5.run_hearing_reminders(conn, at(0, 11))["sent"] == 0 and len(wa_on) == 1
    # the morning of the hearing: one more, "आज"
    conn.execute("DELETE FROM wa_reminders WHERE worker_id=?", (wid,))
    assert fix5.run_hearing_reminders(conn, at(1, 9))["sent"] == 1 and len(wa_on) == 2
    assert "आज" in wa_on[1][1]
    conn.execute("DELETE FROM wa_reminders WHERE worker_id=?", (wid,))
    assert fix5.run_hearing_reminders(conn, at(1, 12))["sent"] == 0 and len(wa_on) == 2
    kinds = [r["kind"] for r in conn.execute("SELECT kind FROM hearing_reminders WHERE worker_id=? ORDER BY id", (wid,)).fetchall()]
    assert kinds == ["d1", "d0"]


def test_rescheduled_hearing_gets_its_own_reminder(client, conn, wa_on):
    w = new_worker(client)
    wid = w["id"]
    case, hd = mk_hearing(conn, wid, 1)
    wa_setup(conn, wid)
    assert fix5.run_hearing_reminders(conn, at(0, 10))["sent"] == 1
    new = (welfare.today_ist() + timedelta(days=3)).isoformat()
    claim.record_update(conn, case, "hearing", "Tester", hearing_date=new)
    conn.execute("DELETE FROM wa_reminders WHERE worker_id=?", (wid,))
    assert fix5.run_hearing_reminders(conn, at(1, 10))["sent"] == 0                    # the old date no longer applies
    assert fix5.run_hearing_reminders(conn, at(2, 10))["sent"] == 1                    # the day before the new date
    assert len([t for (_, t) in wa_on if "याद दिलाता" in t]) == 2                       # (claim's own "date changed" text is separate)


def test_quiet_hours_20_to_08_ist(client, conn, wa_on):
    w = new_worker(client)
    wid = w["id"]
    mk_hearing(conn, wid, 1)
    wa_setup(conn, wid)
    for h, m in ((20, 0), (23, 30), (3, 0), (7, 59)):
        out = fix5.run_hearing_reminders(conn, at(0, h, m))
        assert out["skipped_quiet"] == 1 and out["sent"] == 0
    assert wa_on == []
    assert fix5.run_hearing_reminders(conn, at(0, 8, 0))["sent"] == 1                  # 08:00 is open
    wa_setup(conn, wid)
    wa_on.clear()
    conn.execute("DELETE FROM hearing_reminders WHERE worker_id=?", (wid,))
    assert fix5.run_hearing_reminders(conn, at(0, 19, 59))["sent"] == 1


def test_one_whatsapp_reminder_per_worker_per_day_shared_with_other_passes(client, conn, wa_on):
    w = new_worker(client)
    wid = w["id"]
    mk_hearing(conn, wid, 1)
    link = wa_setup(conn, wid)
    now = at(0, 10)
    conn.insert("INSERT INTO wa_reminders (worker_id, wa_id, day, mode, sent_at) VALUES (?,?,?,?,?)",
                (wid, link, now.date().isoformat(), "text", whatsapp.now_iso()))       # the wage pass already wrote to this worker
    out = fix5.run_hearing_reminders(conn, now)
    assert out["sent"] == 0 and out["skipped_dup"] == 1 and wa_on == []
    # and the other way round: after a hearing reminder, the wage / welfare passes skip that worker today
    conn.execute("DELETE FROM wa_reminders WHERE worker_id=?", (wid,))
    assert fix5.run_hearing_reminders(conn, now)["sent"] == 1
    row = conn.execute("SELECT * FROM wa_reminders WHERE worker_id=?", (wid,)).fetchall()
    assert len(row) == 1 and row[0]["mode"] == "hearing" and row[0]["day"] == now.date().isoformat()
    assert fix5.run_hearing_reminders(conn, now)["sent"] == 0 and len(wa_on) == 1


def test_stop_unlinks_and_nothing_is_sent(client, conn, wa_on):
    w = new_worker(client)
    wid = w["id"]
    mk_hearing(conn, wid, 1)
    wa_setup(conn, wid, active=0)                                                       # STOP / unlink
    assert fix5.run_hearing_reminders(conn, at(0, 10))["sent"] == 0 and wa_on == []
    assert conn.execute("SELECT COUNT(*) AS n FROM hearing_reminders WHERE worker_id=?", (wid,)).fetchone()["n"] == 0
    # no link at all: nothing; WhatsApp disabled: nothing
    conn.execute("DELETE FROM wa_links WHERE worker_id=?", (wid,))
    assert fix5.run_hearing_reminders(conn, at(0, 10))["sent"] == 0


def test_disabled_whatsapp_is_a_noop(client, conn, monkeypatch):
    monkeypatch.setattr(whatsapp, "enabled", lambda: False)
    assert fix5.run_hearing_reminders(conn, at(0, 10)).get("disabled")


def test_outside_the_24h_window_it_is_queued_then_sent_on_next_message(client, conn, wa_on):
    w = new_worker(client)
    wid = w["id"]
    mk_hearing(conn, wid, 1)
    wa = wa_setup(conn, wid, last_inbound_hours=40)
    out = fix5.run_hearing_reminders(conn, at(0, 10))
    assert out["queued"] == 1 and out["sent"] == 0 and wa_on == []
    q = conn.execute("SELECT * FROM claim_wa_queue WHERE worker_id=? AND sent_at IS NULL", (wid,)).fetchall()
    assert len(q) == 1 and "सुनवाई" in q[0]["text"]
    # once only: a second pass does not queue it again
    conn.execute("DELETE FROM wa_reminders WHERE worker_id=?", (wid,))
    assert fix5.run_hearing_reminders(conn, at(0, 11))["queued"] == 0
    assert claim.flush_queue(conn, wa) == 1 and len(wa_on) == 1


def test_main_cron_runs_hearing_pass_first_and_caps_the_day(client, conn, wa_on):
    w = new_worker(client)
    wid = w["id"]
    day_entry(client, wid, back=10)                    # an overdue wage too: the wage pass must not add a second message
    mk_hearing(conn, wid, 1)
    wa_setup(conn, wid)
    sent_before = len(wa_on)
    out = whatsapp.run_reminders(conn)
    # the real clock decides whether the pass is in quiet hours; either way never two texts for one worker
    mine = [t for (wa_id, t) in wa_on[sent_before:] if wa_id.endswith(f"{wid:07d}")]
    assert len(mine) <= 1 and "hearing" in out


def test_banner_endpoint_today_and_tomorrow(client, conn):
    w = new_worker(client)
    wid = w["id"]
    _, hd = mk_hearing(conn, wid, 1)
    b = client.get(f"/api/workers/{wid}/fix5/hearing-banner").json()["banners"]
    assert b == [{"case_id": b[0]["case_id"], "date": hd, "when": "tomorrow"}]
    w2 = new_worker(client)
    mk_hearing(conn, w2["id"], 0)
    assert client.get(f"/api/workers/{w2['id']}/fix5/hearing-banner").json()["banners"][0]["when"] == "today"
    w3 = new_worker(client)
    mk_hearing(conn, w3["id"], 5)
    assert client.get(f"/api/workers/{w3['id']}/fix5/hearing-banner").json()["banners"] == []


def test_reminder_text_in_all_12_languages(client, conn):
    w = new_worker(client)
    case, hd = mk_hearing(conn, w["id"], 1)
    d = {"case": case, "date": hd, "kind": "d1"}
    for lang in ALL_LANGS:
        txt = fix5.reminder_text(conn, d, lang)
        assert txt.strip() and "{" not in txt and "SECRET" not in txt


def test_demo_reset_clears_hearing_reminders(client, conn):
    dw = identity.worker_by_hisaab_id(conn, identity.DEMO_HISAAB_ID)
    conn.insert("INSERT INTO hearing_reminders (worker_id, case_id, hearing_date, kind, sent_at) VALUES (?,?,?,?,?)",
                (dw["id"], 1, "2026-12-14", "d1", whatsapp.now_iso()))
    demo_reset.demo_reset(conn)
    assert conn.execute("SELECT COUNT(*) AS n FROM hearing_reminders WHERE worker_id=?", (dw["id"],)).fetchone()["n"] == 0


# ===================================================================== 5. family access cooling-off

@pytest.fixture(autouse=True)
def _clean_family_lockouts():
    with db.get_conn() as c:
        c.execute("DELETE FROM auth_lockouts WHERE lock_key LIKE 'fam:%'")
    yield
    with db.get_conn() as c:
        c.execute("DELETE FROM auth_lockouts WHERE lock_key LIKE 'fam:%'")


class Clock:
    def __init__(self):
        self.shift = timedelta(0)

    def __call__(self):
        return datetime.now(timezone.utc) + self.shift


@pytest.fixture()
def clock(monkeypatch):
    c = Clock()
    monkeypatch.setattr(access, "_now", c)
    return c


def family_setup(client, cw, second_cw, reason="serious_injury"):
    w = make_worker(client, cw)
    nom = add_nominee(client, w)
    body = {"worker_id": w["id"], "nominee_id": nom["id"], "reason": reason,
            "proof_notes": "Hospital discharge note seen, original", "nominee_id_seen": True}
    with db.get_conn() as c:
        c.execute("DELETE FROM sessions WHERE kind='worker' AND subject_id=?", (w["id"],))
    rid = client.post("/api/access/family/requests", json=body, headers=cw)
    assert rid.status_code == 200, rid.text
    rid = rid.json()["id"]
    r = client.post(f"/api/access/family/requests/{rid}/confirm",
                    json={"confirm_note": "Re-checked the note and the nominee ID", "proof_rechecked": True},
                    headers=cw_token_for(client, second_cw))
    assert r.status_code == 200, r.text
    w["h"] = bearer(login(client, w["hid"], w["pin"]).json()["token"])
    return w, rid, r.json()


@pytest.mark.auth
def test_code_blocked_during_cooling_and_works_after(client, cw, second_cw, monkeypatch, clock):
    monkeypatch.setenv("FAMILY_ACCESS_COOLING_HOURS", "48")
    w, rid, c = family_setup(client, cw, second_cw)
    code = c["access_code"]
    fh = {"X-Family-Code": code}
    start = datetime.fromisoformat(c["active_from"])
    assert 47.9 < (start - datetime.now(timezone.utc)).total_seconds() / 3600 <= 48
    assert "starts working at" in c["note"]
    # now, and 47 hours later: the right code, but "access starts at ..."
    r = client.get("/api/access/family/view", headers=fh)
    assert r.status_code == 403 and r.json()["error"] == "access_not_started" and r.json()["active_from"] == c["active_from"]
    clock.shift = timedelta(hours=47)
    assert client.get("/api/access/family/view", headers=fh).json()["error"] == "access_not_started"
    assert client.get("/api/access/family/claim", headers=fh).status_code == 403
    # a wrong code is still just "wrong"
    assert client.get("/api/access/family/view", headers={"X-Family-Code": "AAAA-AAAA-AAAA"}).json()["error"] == "code_invalid"
    with db.get_conn() as cn:   # the early attempts did not count as a use and did not trip the lockout
        row = cn.execute("SELECT uses, last_used_at, expires_at, active_from FROM access_codes WHERE request_id=?", (rid,)).fetchone()
        assert row["uses"] == 0 and row["last_used_at"] is None
        # 30 days of use start when it becomes active
        assert abs((datetime.fromisoformat(row["expires_at"]) - datetime.fromisoformat(row["active_from"])).days - 30) <= 0
    # after the cooling-off it works
    clock.shift = timedelta(hours=48, minutes=1)
    v = client.get("/api/access/family/view", headers=fh)
    assert v.status_code == 200 and v.json()["read_only"] is True
    assert client.get("/api/access/family/claim", headers=fh).status_code == 200
    # audit rows
    acts = audit_actions(w["id"])
    for a in ("family_request_opened", "family_request_confirmed", "family_cooling_started",
              "family_view_before_start", "family_view"):
        assert a in acts, a
    assert acts.index("family_view_before_start") < acts.index("family_view")
    # expiry counts from the start, not from the confirmation
    clock.shift = timedelta(hours=48 + 30 * 24 + 1)
    assert client.get("/api/access/family/view", headers=fh).status_code == 403


@pytest.mark.auth
def test_worker_and_caseworker_see_the_start_time(client, cw, second_cw, monkeypatch, clock):
    monkeypatch.setenv("FAMILY_ACCESS_COOLING_HOURS", "48")
    w, rid, c = family_setup(client, cw, second_cw)
    fam = client.get(f"/api/access/workers/{w['id']}/family", headers=w["h"]).json()
    req = next(r for r in fam["requests"] if r["id"] == rid)
    assert req["status"] == "confirmed" and req["code"]["active_from"] == c["active_from"]
    lst = client.get("/api/access/family/requests", headers=cw).json()["items"]
    assert next(r for r in lst if r["id"] == rid)["code"]["active_from"] == c["active_from"]
    js = open("/app/frontend/js/casework/onboard.js", encoding="utf-8").read()
    assert "active from" in js and "Cooling-off" in js


@pytest.mark.auth
def test_worker_cancels_with_their_pin_session_during_cooling(client, cw, second_cw, monkeypatch, clock):
    monkeypatch.setenv("FAMILY_ACCESS_COOLING_HOURS", "48")
    w, rid, c = family_setup(client, cw, second_cw)
    fh = {"X-Family-Code": c["access_code"]}
    assert client.post(f"/api/access/workers/{w['id']}/family/revoke").status_code == 401        # needs the worker's login
    rv = client.post(f"/api/access/workers/{w['id']}/family/revoke", headers=w["h"])
    assert rv.status_code == 200 and rv.json()["revoked"] >= 1
    clock.shift = timedelta(hours=100)                                                              # even after the cooling-off
    r = client.get("/api/access/family/view", headers=fh)
    assert r.status_code == 403 and r.json()["error"] == "code_invalid"
    assert "family_access_revoked" in audit_actions(w["id"])


@pytest.mark.auth
@pytest.mark.parametrize("word", ["STOP-FAMILY", "stop family", "रोको"])
def test_whatsapp_stop_family_cancels(client, cw, second_cw, fake, monkeypatch, clock, word):
    monkeypatch.setenv("FAMILY_ACCESS_COOLING_HOURS", "48")
    w, rid, c = family_setup(client, cw, second_cw)
    wa = link_wa(w["id"])
    fh = {"X-Family-Code": c["access_code"]}
    assert wa_post(client, wa, word).status_code == 200
    out = fake.texts()
    assert out and ("परिवार की पहुँच रोक दी गई" in out[-1])
    clock.shift = timedelta(hours=100)
    assert client.get("/api/access/family/view", headers=fh).json()["error"] == "code_invalid"
    acts = audit_actions(w["id"])
    assert "family_access_stopped_whatsapp" in acts and "family_access_revoked" in acts
    with db.get_conn() as cn:
        assert cn.execute("SELECT status FROM access_requests WHERE id=?", (rid,)).fetchone()["status"] == "cancelled"
        assert cn.execute("SELECT active FROM wa_links WHERE wa_id=?", (wa,)).fetchone()["active"] == 1   # still linked
    # nothing left: a second message says so and changes nothing
    fake.sent.clear()
    wa_post(client, wa, word)
    assert "कोई" in fake.texts()[-1]


@pytest.mark.auth
def test_plain_stop_still_unlinks_and_does_not_touch_family_access(client, cw, second_cw, fake, monkeypatch, clock):
    monkeypatch.setenv("FAMILY_ACCESS_COOLING_HOURS", "48")
    w, rid, c = family_setup(client, cw, second_cw)
    wa = link_wa(w["id"])
    wa_post(client, wa, "STOP")
    with db.get_conn() as cn:
        assert cn.execute("SELECT active FROM wa_links WHERE wa_id=?", (wa,)).fetchone()["active"] == 0
        assert cn.execute("SELECT status FROM access_requests WHERE id=?", (rid,)).fetchone()["status"] == "confirmed"


@pytest.mark.auth
def test_worker_is_told_on_whatsapp_when_the_request_is_confirmed(client, cw, second_cw, fake, monkeypatch, clock):
    monkeypatch.setenv("FAMILY_ACCESS_COOLING_HOURS", "48")
    w = make_worker(client, cw)
    wa = link_wa(w["id"], "en-IN")
    with db.get_conn() as cn:
        cn.execute("UPDATE workers SET language='en-IN' WHERE id=?", (w["id"],))
    nom = add_nominee(client, w)
    with db.get_conn() as cn:
        cn.execute("DELETE FROM sessions WHERE kind='worker' AND subject_id=?", (w["id"],))
    rid = client.post("/api/access/family/requests", json={
        "worker_id": w["id"], "nominee_id": nom["id"], "reason": "missing", "proof_notes": "Police report seen",
        "nominee_id_seen": True}, headers=cw).json()["id"]
    fake.sent.clear()
    client.post(f"/api/access/family/requests/{rid}/confirm",
                json={"confirm_note": "Checked the report again", "proof_rechecked": True},
                headers=cw_token_for(client, second_cw))
    msg = [t for t in fake.texts() if "will not start before" in t]
    assert msg and "STOP-FAMILY" in msg[0] and "Sunita" in msg[0]


@pytest.mark.auth
def test_death_keeps_its_rule_and_also_has_cooling(client, cw, second_cw, monkeypatch, clock):
    monkeypatch.setenv("FAMILY_ACCESS_COOLING_HOURS", "48")
    w = make_worker(client, cw)
    nom = add_nominee(client, w)
    body = {"worker_id": w["id"], "nominee_id": nom["id"], "reason": "death",
            "proof_notes": "Death certificate seen, original", "nominee_id_seen": True}
    r = client.post("/api/access/family/requests", json=body, headers=cw)           # logged in just now -> refused
    assert r.status_code == 409 and r.json()["error"] == "worker_recently_active"
    clock.shift = timedelta(days=15)                                                  # 15 days later: allowed
    with db.get_conn() as cn:
        cn.execute("DELETE FROM sessions WHERE kind='worker' AND subject_id=?", (w["id"],))
    r = client.post("/api/access/family/requests", json=body, headers=cw)
    assert r.status_code == 200
    c = client.post(f"/api/access/family/requests/{r.json()['id']}/confirm",
                    json={"confirm_note": "Re-checked the certificate", "proof_rechecked": True},
                    headers=cw_token_for(client, second_cw)).json()
    assert c["active_from"]
    assert client.get("/api/access/family/view", headers={"X-Family-Code": c["access_code"]}).json()["error"] == "access_not_started"
    clock.shift = timedelta(days=15, hours=49)
    assert client.get("/api/access/family/view", headers={"X-Family-Code": c["access_code"]}).status_code == 200


@pytest.mark.auth
def test_zero_hours_means_no_cooling_and_default_is_48(client, cw, second_cw, monkeypatch):
    monkeypatch.delenv("FAMILY_ACCESS_COOLING_HOURS", raising=False)
    assert access.cooling_hours() == 48
    monkeypatch.setenv("FAMILY_ACCESS_COOLING_HOURS", "garbage")
    assert access.cooling_hours() == 48
    monkeypatch.setenv("FAMILY_ACCESS_COOLING_HOURS", "0")
    w, rid, c = family_setup(client, cw, second_cw)
    assert c["active_from"] is None
    assert client.get("/api/access/family/view", headers={"X-Family-Code": c["access_code"]}).status_code == 200


def test_family_page_and_dashboard_show_the_start():
    js = open("/app/frontend/js/family.js", encoding="utf-8").read()
    assert "access_not_started" in js and "acc_f_wait" in js
    for f in ("access.js", "claim.js"):
        assert "fix5:" in open("/app/frontend/js/features/" + f, encoding="utf-8").read()
    sw = open("/app/frontend/sw.js", encoding="utf-8").read()
    import re as _re
    assert int(_re.search(r"const VERSION = 'v(\d+)'", sw).group(1)) >= 14   # later releases bump it further


def test_case_status_prefers_open_case_over_newer_closed_case(client):
    """fix5: the voice answer and My case list put the live case first, even when a settled case has a higher id."""
    from app import db, claim, casework
    with db.get_conn() as conn:
        w = conn.execute("SELECT * FROM workers WHERE hisaab_id=?", ("HS-1001",)).fetchone()
        cases = conn.execute("SELECT * FROM cases WHERE worker_id=? ORDER BY id", (w["id"],)).fetchall()
        tl = claim.timeline(conn, w)["cases"]
        if any(c["status"] not in casework.CLOSED_STATUSES for c in cases):
            assert tl[0]["status"] not in casework.CLOSED_STATUSES
            ans = claim.voice_answer(conn, w, "hi-IN")
            assert ans["data"]["status"] not in casework.CLOSED_STATUSES


def test_balance_words_do_not_steal_specific_routes_when_a_key_is_set(demo, conn, monkeypatch):
    """With a Sarvam key (as in production), a sentence containing "हिसाब" must still reach its own feature
    route; a plain balance question must still be answered as a balance (and the LLM is never needed)."""
    def no_llm(*a, **k):
        raise AssertionError("LLM should not be needed for these")
    monkeypatch.setattr(voice_agent, "llm_route", no_llm)
    r = turn(conn, demo, "घर वालों को महीने का हिसाब भेजो", key=True)
    assert r.tool == "send_summary_home", (r.tool, r.text)
    for q in ("मेरा कितना बाकी है?", "सुरेश का कितना बाकी है?", "मेरा हिसाब बताओ"):
        r = turn(conn, demo, q, key=True)
        assert r.tool == "get_balance", (q, r.tool, r.text)
        assert "650" in r.text, (q, r.text)


@pytest.mark.parametrize("text,lang", [
    ("Make a complaint", "en-IN"), ("I want to file a complaint", "en-IN"), ("make complaint", "en-IN"),
    ("शिकायत बनाओ", "hi-IN"), ("मुझे शिकायत करनी है", "hi-IN"), ("शिकायत दर्ज करो", "hi-IN"),
    ("shikayat karni hai", "hi-IN")])
def test_complaint_phrases_open_the_complaint_screen_offline(demo, conn, text, lang):
    r = turn(conn, demo, text, lang, key=False)
    assert r.ui.get("go") == "complaint", (text, r.tool, r.text, r.ui)


@pytest.mark.parametrize("text", ["I want to send money home", "show my ledger"])
def test_complaint_verbs_do_not_open_other_screens_wrongly(demo, conn, text):
    r = turn(conn, demo, text, "en-IN", key=False)
    assert r.ui.get("go") != "complaint", (text, r.ui)
    if "send money home" in text:
        assert r.ui.get("go") != "home", (text, r.ui)


def test_call_me_back_by_voice_reaches_the_helpdesk_queue(demo, conn):
    st = voice_agent.new_state()
    r1 = voice_agent.process(conn, demo, st, "call me back", "en-IN", key_set=False)
    assert r1.state == "confirm" and r1.text.count("?") <= 2, r1.text     # one question, not "Say yes. Is this correct?"
    r2 = voice_agent.process(conn, demo, st, "yes", "en-IN", key_set=False)
    assert r2.state == "done"
    rows = conn.execute("SELECT status FROM home_callbacks WHERE worker_id=?", (demo["id"],)).fetchall()
    assert [r["status"] for r in rows] == ["requested"]


def test_first_name_in_devanagari_matches_full_latin_name():
    """The demo line says "सुरेश"; the demo contractor is "Suresh Yadav". It must be the same engagement."""
    from app import engagements as E
    n = E.norm_name
    assert E._same(n("सुरेश"), n("Suresh Yadav"))
    assert E._same(n("Suresh Yadav"), n("सुरेश यादव"))
    assert E._same(n("सरजापुर साइट"), n("Sarjapur site"))
    assert not E._same(n("सुरेश"), n("Ramesh Yadav"))
    assert not E._same(n("Yadav"), n("Suresh Yadav"))      # a surname alone is not the same person


def test_demo_line_adds_the_day_to_the_existing_sarjapur_engagement(demo, conn):
    """Saving the verified demo line must not create a second 'सुरेश · सरजापुर' card."""
    before = len(engagements.list_for(conn, demo["id"]))
    st = voice_agent.new_state()
    r = turn(conn, demo, "आज सरजापुर साइट पर सुरेश ठेकेदार के यहाँ 10 घंटे काम किया, 400 मिले, 300 बाकी", st=st)
    if r.state != "confirm":           # offline the agent may ask for the contractor first
        r = turn(conn, demo, "सुरेश", st=st)
    assert r.state == "confirm", (r.state, r.text)
    r = turn(conn, demo, "हाँ", st=st)
    assert r.state == "done", r.text
    assert len(engagements.list_for(conn, demo["id"])) == before
    sar = next(e for e in engagements.list_for(conn, demo["id"]) if "Sarjapur" in (e["site_name"] or ""))
    last = conn.execute("SELECT engagement_id FROM entries WHERE worker_id=? ORDER BY id DESC LIMIT 1", (demo["id"],)).fetchone()
    assert last["engagement_id"] == sar["id"]


def test_printable_complaint_opens_through_a_signed_link(client, conn, demo):
    """The PDF button used a plain new tab with no login (auth_required). It now gets a short-lived signed link."""
    from app import identity as _id
    tok = _id.issue_token(conn, demo["id"]) if hasattr(_id, "issue_token") else None
    hdr = {"Authorization": f"Bearer {tok}"} if tok else {}
    r = client.post(f"/api/workers/{demo['id']}/complaint/link?official_language=kn-IN", headers=hdr)
    assert r.status_code == 200, r.text
    url = r.json()["url"]
    assert url.startswith("/api/whatsapp/view/")
    page = client.get(url)                                    # no Authorization header: like a new tab
    assert page.status_code == 200 and "45" in page.text      # the Section 45 application
    assert "ಕ" in page.text or "kn" in page.text.lower()        # the chosen official language (Kannada) is used
    assert client.get(url[:-3] + "AAA").status_code == 403


def test_utr_kept_when_the_llm_routes_a_short_payment_line(demo, conn, monkeypatch):
    """With a key the LLM routed "आज 400 मिले, UTR 4123 4567 8901" to record_payment without the UTR. It must keep it."""
    def fake_route(text, lang, st):
        return {"tool": "record_payment", "args": {"amount": 400, "reason": "UTR 4123 4567 8901"}, "reply": None}
    monkeypatch.setattr(voice_agent, "llm_route", fake_route)
    st = voice_agent.new_state()
    r = turn(conn, demo, "आज 400 मिले, UTR 4123 4567 8901", key=True, st=st)
    assert r.state == "confirm", r.text
    assert "8 9 0 1" in r.text or "8901" in r.text, r.text            # read-back mentions the UTR
    r = turn(conn, demo, "हाँ", key=True, st=st)
    assert r.state == "done", r.text
    last = conn.execute("SELECT * FROM entries WHERE worker_id=? ORDER BY id DESC LIMIT 1", (demo["id"],)).fetchone()
    import json as _j
    assert '412345678901' in (last.get("meta") if isinstance(last.get("meta"), str) else _j.dumps(last.get("meta") or {}))
