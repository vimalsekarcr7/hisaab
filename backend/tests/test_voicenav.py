"""voicenav: every screen opens by voice (offline), with and without a Sarvam key, and the verified demo lines
keep routing exactly as before. Sarvam is mocked: the LLM must never be asked for a screen name."""
import json

import pytest

from app import agent_tools, db, demo_reset, identity, languages, voice_agent, voicenav, voicenav_text
from app import voice_agent_routes as vroutes

ALL_LANGS = ["hi-IN", "bn-IN", "od-IN", "ta-IN", "te-IN", "kn-IN", "ml-IN", "en-IN", "mr-IN", "gu-IN", "pa-IN", "as-IN"]

# screen id -> (hindi phrase, english phrase, a third language phrase, that language)
PHRASES = {
    "home": ("होम खोलो", "go to home", "முகப்பு திற", "ta-IN"),
    "complaint": ("शिकायत खोलो", "open complaint", "புகார் திற", "ta-IN"),
    "more": ("और विकल्प खोलो", "open more", "మరిన్ని తెరువు", "te-IN"),
    "settle": ("पैसे माँगने का पत्र खोलो", "open the demand letter page", "বকেয়া চাওয়ার চিঠি খোলো", "bn-IN"),
    "rules": ("मजदूरी की जांच खोलो", "open check my pay", "ನನ್ನ ಕೂಲಿ ಪರಿಶೀಲನೆ ತೆರೆ", "kn-IN"),
    "chain": ("चेन और वादे खोलो", "open chain and promises", "ଚେନ୍ ଓ ପ୍ରତିଶ୍ରୁତି ଖୋଲ", "od-IN"),
    "team": ("मेरी टीम खोलो", "open my team", "என் குழு திற", "ta-IN"),
    "proof": ("मेरा ठेकेदार खोलो", "show who is my contractor", "ನನ್ನ ಗುತ್ತಿಗೆದಾರ ಯಾರು ತೆರೆ", "kn-IN"),
    "checkin": ("साइट हाज़िरी खोलो", "open site check-in", "தள வருகை திற", "ta-IN"),
    "mycase": ("मेरा केस खोलो", "open my case", "என் வழக்கு திற", "ta-IN"),
    "callback": ("मुझे फ़ोन करो वाला पेज खोलो", "open call me back", "எனக்கு அழைப்பு வேண்டும் திற", "ta-IN"),
    "help": ("हेल्पडेस्क खोलो", "open helpdesk", "உதவி மையத்திடம் உதவி பெறுங்கள் திற", "ta-IN"),
    "injury": ("काम पर चोट खोलो", "open injury at work", "வேலையில் காயம் திற", "ta-IN"),
    "wreg": ("सरकारी पंजीकरण खोलो", "open government registrations", "அரசு பதிவு திற", "ta-IN"),
    "ration": ("राशन कार्ड खोलो", "go to ration card", "வெளியூரில் ரேஷன் அட்டை திற", "ta-IN"),
    "safety": ("सुरक्षा खोलो", "open safety", "பாதுகாப்பு திற", "ta-IN"),
    "privatehelp": ("निजी मदद खोलो", "open private help", "தனிப்பட்ட உதவி பெறுங்கள் திற", "ta-IN"),
    "family": ("परिवार की पहुँच खोलो", "open family access", "குடும்ப அணுகல் திற", "ta-IN"),
    "familysum": ("घर का हिसाब खोलो", "open summary for home", "வீட்டுக்குக் கணக்கு அனுப்பு திற", "ta-IN"),
    "privacy": ("गोपनीयता खोलो", "open privacy", "தனியுரிமை & சம்மதம் திற", "ta-IN"),
    "voice_help": ("मैं क्या बोल सकता हूँ खोलो", "open what can I say", "நான் என்ன சொல்லலாம் திற", "ta-IN"),
    "whatsapp": ("व्हाट्सऐप खोलो", "open whatsapp", "WhatsApp இணைக்கவும் திற", "ta-IN"),
    "langdetect": ("भाषा पहचान खोलो", "open language detection", "மொழி கண்டறிதல் திற", "ta-IN"),
    "people": ("इस फ़ोन पर कौन खोलो", "open people on this phone", "இந்த ஃபோனில் யார் திற", "ta-IN"),
    "langreport": ("गलत अनुवाद खोलो", "open report wrong translation", "தவறான மொழிபெயர்ப்பைத் தெரிவிக்க திற", "ta-IN"),
    "claimguide": ("कहाँ दावा दाखिल करें खोलो", "open where to file", "எங்கே கோரிக்கை தாக்கல் செய்வது திற", "ta-IN"),
    "anon": ("बिना नाम के शिकायत खोलो", "open report without my name", "என் பெயர் இல்லாமல் புகார் திற", "ta-IN"),
    "bonded": ("बंधुआ मज़दूरी खोलो", "open bonded labour", "தகவல் திற", "ta-IN"),
    "injury_new": ("चोट दर्ज करें खोलो", "open report an injury", "காயத்தைப் பதிவு செய் திற", "ta-IN"),
    "team_claim": ("पूरी टीम का दावा खोलो", "open claim for the whole team", "முழுக் குழுவின் கோரிக்கை திற", "ta-IN"),
    "install": ("इंस्टॉल खोलो", "open install hisaab", "Hisaab ஐ நிறுவு திற", "ta-IN"),
}
PHRASES["ledger"] = ("बही खाता खोलो", "open my ledger", "കണക്ക് തുറക്കൂ", "ml-IN")
PHRASES["evidence"] = ("मेरे सबूत दिखाओ", "show my evidence", "నా ఆధారాలు తెరువు", "te-IN")
PHRASES["export"] = ("मेरा पूरा रिकॉर्ड खोलो", "open download my record", "என் முழுமையான பதிவு திற", "ta-IN")
PHRASES["slip"] = ("पर्ची खोलो", "open wage slip", "கூலி சீட்டு திற", "ta-IN")  # slip:
PHRASES["benefits"] = ("सरकारी योजना खोलो", "open benefits", "ನೀವು ಪಡೆಯಬಹುದಾದ ಲಾಭಗಳು ತೆರೆ", "kn-IN")


def title_phrase(sid, lang):
    """A phrase in any language: the screen's real title + that language's verb."""
    verb = {"hi-IN": "खोलो", "bn-IN": "খোলো", "od-IN": "ଖୋଲ", "ta-IN": "திற", "te-IN": "తెరువు", "kn-IN": "ತೆರೆ",
            "ml-IN": "തുറക്കൂ", "en-IN": "open", "mr-IN": "उघड", "gu-IN": "ખોલો", "pa-IN": "ਖੋਲ੍ਹੋ", "as-IN": "খোলা"}[lang]
    t = voicenav_text.TITLES[sid].get(lang)
    return f"{verb} {t}" if lang == "en-IN" else f"{t} {verb}"


@pytest.fixture()
def demo(client, conn):
    demo_reset.demo_reset(conn)
    dw = identity.worker_by_hisaab_id(conn, identity.DEMO_HISAAB_ID)
    return db.get_worker(conn, dw["id"])


def turn(conn, worker, text, lang="hi-IN", key=False, st=None):
    return voice_agent.process(conn, worker, st or voice_agent.new_state(), text, lang, key_set=key)


@pytest.fixture()
def no_llm(monkeypatch):
    def boom(*a, **k):
        raise AssertionError("the LLM must not be asked for a screen name")
    monkeypatch.setattr(voice_agent, "llm_route", boom)


def test_registry_covers_every_frontend_screen():
    ids = set(voicenav_text.SCREEN_IDS)
    for must in ("home", "ledger", "complaint", "more", "proof", "settle", "rules", "chain", "team", "evidence", "checkin",
                 "export", "mycase", "callback", "help", "injury", "wreg", "benefits", "ration", "safety", "privatehelp",
                 "family", "familysum", "privacy", "voice_help", "whatsapp", "langdetect", "people", "langreport",
                 "claimguide", "anon", "bonded"):
        assert must in ids, must
    for sid in ids:
        assert sid in agent_tools.SCREEN_LABELS and "hi-IN" in agent_tools.SCREEN_LABELS[sid] and \
            "en-IN" in agent_tools.SCREEN_LABELS[sid], sid
        assert voicenav_text.SYNONYMS.get(sid), sid


def test_open_screen_tool_lists_every_screen():
    spec = agent_tools.TOOLS["open_screen"]
    assert set(spec.parameters["properties"]["screen"]["enum"]) == set(voicenav_text.SCREEN_IDS)
    for sid in voicenav_text.SCREEN_IDS:
        assert sid in spec.description or sid == "voice_help" or sid in ("home",), sid
    assert agent_tools.run_tool("open_screen", None, {"id": 1, "language": "hi-IN"}, {"screen": "nope"})["ok"] is False


@pytest.mark.parametrize("sid", voicenav_text.SCREEN_IDS)
@pytest.mark.parametrize("key", [False, True])
def test_every_screen_opens_in_hi_en_and_a_third_language(client, conn, demo, no_llm, sid, key):
    hi, en, _other, olang = PHRASES[sid]
    other = title_phrase(sid, olang) if olang in voicenav_text.TITLES[sid] else _other
    for text, lang in ((hi, "hi-IN"), (en, "en-IN"), (other, olang)):
        r = turn(conn, demo, text, lang, key=key)
        assert r.tool == "open_screen" and r.state == "done", (sid, text, r.text, r.tool)
        assert r.ui == {"go": sid}, (sid, text, r.ui)
        assert r.source == "rules"


@pytest.mark.parametrize("lang", ALL_LANGS)
def test_title_plus_verb_in_all_12_languages(client, conn, demo, no_llm, lang):
    for sid in ("family", "mycase", "safety", "privacy", "ledger", "team", "evidence", "rules", "home", "complaint"):
        if lang not in voicenav_text.TITLES[sid]:
            continue                      # mr/gu/pa/as without their own text for this screen (hindi title works)
        text = title_phrase(sid, lang)
        r = turn(conn, demo, text, lang)
        assert r.ui == {"go": sid}, (lang, text, r.ui, r.text)
        assert r.tool == "open_screen"


FRONTEND_EXAMPLES = [   # the first "open a screen" example of each language on the What can I say? screen
    ("परिवार की पहुँच खोलो", "hi-IN", "family"), ("Open family access", "en-IN", "family"),
    ("পরিবারের প্রবেশ খোলো", "bn-IN", "family"), ("ମୋ କେସ୍ ଖୋଲ", "od-IN", "mycase"),
    ("குடும்ப அணுகல் திற", "ta-IN", "family"), ("కుటుంబ యాక్సెస్ తెరువు", "te-IN", "family"),
    ("ಕುಟುಂಬ ಪ್ರವೇಶ ತೆರೆ", "kn-IN", "family"), ("കുടുംബ ആക്സസ് തുറക്കൂ", "ml-IN", "family"),
    ("माझे केस उघड", "mr-IN", "mycase"), ("મારો કેસ ખોલો", "gu-IN", "mycase"),
    ("ਮੇਰਾ ਕੇਸ ਖੋਲ੍ਹੋ", "pa-IN", "mycase"), ("মোৰ কেচ খোলক", "as-IN", "mycase"),
]


@pytest.mark.parametrize("text,lang,sid", FRONTEND_EXAMPLES)
def test_the_help_screen_examples_really_work(client, conn, demo, no_llm, text, lang, sid):
    r = turn(conn, demo, text, lang)
    assert r.ui == {"go": sid}, (text, r.ui, r.text)


def test_bare_screen_names_open_when_nothing_is_pending(client, conn, demo, no_llm):
    for text, sid in (("सुरक्षा", "safety"), ("my case", "mycase"), ("मेरा केस", "mycase"), ("evidence", "evidence"),
                      ("गोपनीयता", "privacy")):
        for key in (False, True):
            r = turn(conn, demo, text, key=key)
            assert r.ui == {"go": sid}, (text, key, r.ui, r.tool)


def test_bare_name_does_not_open_while_a_question_is_open(client, conn, demo):
    st = voice_agent.new_state()
    st["task"] = {"tool": voice_agent.LOG_TOOL, "raw": ["aaj kaam kiya"], "field": "contractor", "args": {}}
    r = turn(conn, demo, "सुरक्षा", st=st)
    assert r.ui.get("go") != "safety"


def test_action_titles_are_not_opened_bare(client, conn, demo):
    # "call me back" is the request_callback tool, not the callback page
    r = turn(conn, demo, "call me back", "en-IN")
    assert r.tool == "request_callback" or r.ui.get("go") != "callback"
    assert voicenav.match_screen("call me back", bare=True) is None
    assert voicenav.match_screen("call me back page kholo") == "callback"


def test_offline_route_runs_before_the_llm_with_a_key(client, conn, demo, monkeypatch):
    calls = []
    monkeypatch.setattr(voice_agent, "llm_route", lambda *a, **k: calls.append(1) or {"tool": None, "args": {}, "missing": [], "reply": "", "intent": None})
    for text in ("परिवार की पहुँच खोलो", "open my case", "go to ration card"):
        r = turn(conn, demo, text, "en-IN" if text.isascii() else "hi-IN", key=True)
        assert r.tool == "open_screen"
    assert calls == []


# ------------------------------------------------------------ regression: the verified demo lines
# (docs/FINALE_DEMO.md + tests/test_fix5.py). None of them may turn into an open_screen of the NEW screens.
DEMO_LINES = [
    ("मेरा कितना बाकी है?", "hi-IN", "get_balance"),
    ("सुरेश का कितना बाकी है?", "hi-IN", "get_balance"),
    ("सुरेश कौन है?", "hi-IN", "who_is_contractor"),
    ("मेरा ठेकेदार कौन है?", "hi-IN", "who_is_contractor"),
    ("who is Suresh?", "en-IN", "who_is_contractor"),
    ("Suresh kaun hai", "hi-IN", "who_is_contractor"),
    ("मेरा सबूत कितना पक्का है?", "hi-IN", "get_proof_strength"),
    ("मेरे केस का क्या हुआ?", "hi-IN", "get_case_status"),
    ("अगली तारीख कब है?", "hi-IN", "get_case_status"),
    ("mera case kahan tak pahuncha", "hi-IN", "get_case_status"),
    ("when is my next hearing?", "en-IN", "get_case_status"),
    ("सुरेश को पैसे माँगने का पत्र बनाओ", "hi-IN", "make_demand_letter"),
    ("demand letter for Suresh", "en-IN", "make_demand_letter"),
    ("घर वालों को महीने का हिसाब भेजो", "hi-IN", "send_summary_home"),
    ("मुझे फ़ोन करो", "hi-IN", "request_callback"),
    ("call me back", "en-IN", "request_callback"),
    ("मेरी टीम का हिसाब बताओ", "hi-IN", "get_team_balance"),
    ("राशन कार्ड यहाँ चलेगा?", "hi-IN", "ration_here"),
    ("can I get ration here?", "en-IN", "ration_here"),
]
OPEN_AS_BEFORE = [("शिकायत बनाओ", "complaint"), ("मुझे शिकायत करनी है", "complaint"), ("शिकायत दर्ज करो", "complaint"),
                  ("बही खाता खोलो", "ledger"), ("होम", "home"), ("ledger dikhao", "ledger")]
WORK_LOGS = ["आज सरजापुर साइट पर सुरेश ठेकेदार के यहाँ 10 घंटे काम किया, 400 मिले, 300 बाकी",
             "आज मैं और सुनीता ने सरजापुर साइट पर सुरेश के यहाँ 8 घंटे काम किया, 900 मिले",
             "Aaj 8 ghante kaam kiya, 600 mile, 200 baaki hai", "नहीं, 9 घंटे"]


@pytest.mark.parametrize("text,lang,tool", DEMO_LINES)
@pytest.mark.parametrize("key", [False, True])
def test_demo_lines_route_as_before(client, conn, demo, monkeypatch, text, lang, tool, key):
    if key:   # with a key the LLM may be asked for lines without a keyword route; none of these may open a screen first
        monkeypatch.setattr(voice_agent, "llm_route", lambda *a, **k: {"tool": tool, "args": {}, "missing": [], "reply": "", "intent": None})
    r = turn(conn, demo, text, lang, key=key)
    assert r.tool == tool, (text, key, r.tool, r.text)
    assert voicenav.match_screen(text) is None, text
    assert voicenav.match_screen(text, bare=True) in (None,) or text in ("मेरा ठेकेदार कौन है?",), text


@pytest.mark.parametrize("text,sid", OPEN_AS_BEFORE)
def test_old_open_lines_still_open_the_same_screen(client, conn, demo, text, sid):
    r = turn(conn, demo, text)
    assert r.tool == "open_screen" and r.ui == {"go": sid}


@pytest.mark.parametrize("text", WORK_LOGS)
def test_work_log_lines_are_never_screens(client, conn, demo, text):
    assert voicenav.match_screen(text) is None and voicenav.match_screen(text, bare=True) is None
    r = turn(conn, demo, text)
    assert r.tool != "open_screen"


def test_discreet_mode_names_sensitive_screens_neutrally(client, conn):
    w = client.post("/api/workers", json={"name": "Quiet Nav", "language": "hi-IN", "city": "Bengaluru"}).json()
    from app import home
    # discreet mode lives in the credentials row; fake it through the same helper the tools use
    import app.home as h
    orig = h._is_discreet
    h._is_discreet = lambda c, wid: True
    try:
        r = turn(conn, db.get_worker(conn, w["id"]), "मेरा केस खोलो")
        assert r.ui == {"go": "mycase"} and "केस" not in r.text
        r2 = turn(conn, db.get_worker(conn, w["id"]), "होम खोलो")
        assert "होम" in r2.text
    finally:
        h._is_discreet = orig


def test_agent_turn_http_opens_a_screen_without_a_key(client):
    w = client.post("/api/workers", json={"name": "Nav Http", "language": "hi-IN", "city": "Bengaluru"}).json()
    r = client.post("/api/agent/turn", json={"worker_id": w["id"], "language": "hi-IN", "text": "परिवार की पहुँच खोलो",
                                             "speak": False})
    assert r.status_code == 200, r.text
    j = r.json()
    assert j["ui"] == {"go": "family"} and j["tool"] == "open_screen"


# ------------------------------------------------------------ the audio path: transcribe first, match buttons, then the turn
def test_stt_only_returns_the_transcript_without_acting(client, monkeypatch):
    from app import audio, sarvam
    monkeypatch.setenv("SARVAM_API_KEY", "test-key")
    monkeypatch.setattr(audio, "to_wav16k", lambda raw, name: (raw, "a.wav", "audio/wav"))
    monkeypatch.setattr(sarvam, "stt", lambda *a, **k: {"transcript": "पैसे मिले दबाओ", "language_code": "hi-IN",
                                                        "language_probability": 0.95})
    monkeypatch.setattr(sarvam, "tts", lambda text, lang: pytest.fail("no speech for a transcript-only call"))
    w = client.post("/api/workers", json={"name": "Stt Only", "language": "hi-IN", "city": "Bengaluru"}).json()
    r = client.post("/api/agent/turn", data={"worker_id": str(w["id"]), "language": "hi-IN", "stt_only": "1"},
                    files={"audio": ("a.webm", b"\x1aE\xdf\xa3junk", "audio/webm")})
    assert r.status_code == 200, r.text
    j = r.json()
    assert j["stt_only"] is True and j["transcript"] == "पैसे मिले दबाओ" and j["language_probability"] == 0.95
    assert not j.get("reply_audio_base64") and not j.get("tool")


def test_text_turn_carries_the_stt_meta(client, monkeypatch):
    monkeypatch.setenv("SARVAM_API_KEY", "")
    w = client.post("/api/workers", json={"name": "Stt Meta", "language": "hi-IN", "city": "Bengaluru"}).json()
    r = client.post("/api/agent/turn", json={"worker_id": w["id"], "language": "hi-IN", "text": "परिवार की पहुँच खोलो",
                                             "speak": False, "stt": {"language_code": "hi-IN", "probability": 0.4}})
    assert r.status_code == 200 and r.json()["ui"] == {"go": "family"}
