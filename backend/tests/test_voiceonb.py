"""voiceonb: voice onboarding (rule parser in many languages, LLM grounding, validation, registration, PIN, degraded)."""
import pytest

from app import sarvam, usage, voiceonb

P = voiceonb.parse


def rules(text, lang="hi-IN", **kw):
    return P(text, lang, use_llm=False, **kw)


# ------------------------------------------------------------------ rule parser

@pytest.mark.parametrize("text,lang,name,state,city", [
    ("मेरा नाम रमेश कुमार है, मैं बिहार से हूँ, बेंगलुरु में काम करता हूँ", "hi-IN", "रमेश कुमार", "Bihar", "Bengaluru"),
    ("My name is Ramesh Kumar, I'm from Bihar, I work in Bengaluru", "en-IN", "Ramesh Kumar", "Bihar", "Bengaluru"),
    ("mera naam Ramesh Kumar hai, main Bihar se hoon, Bangalore mein kaam karta hoon", "hi-IN", "Ramesh Kumar", "Bihar", "Bengaluru"),
    ("मैं सुरेश हूँ, उत्तर प्रदेश से, चेन्नई में काम", "hi-IN", "सुरेश", "Uttar Pradesh", "Chennai"),
    ("I am Anil Yadav from Jharkhand working in Hyderabad", "en-IN", "Anil Yadav", "Jharkhand", "Hyderabad"),
    ("আমার নাম রহিম শেখ, আমি পশ্চিমবঙ্গ থেকে, কোচিতে কাজ করি", "bn-IN", "রহিম শেখ", "West Bengal", "Kochi"),
    ("ମୋ ନାମ ସୁଶାନ୍ତ ସାହୁ, ମୁଁ ଓଡ଼ିଶା ରୁ, ବେଙ୍ଗାଲୁରୁରେ କାମ", "od-IN", "ସୁଶାନ୍ତ ସାହୁ", "Odisha", "Bengaluru"),
    ("என் பெயர் முருகன், நான் தமிழ்நாடு, சென்னையில் வேலை", "ta-IN", "முருகன்", "Tamil Nadu", "Chennai"),
    ("నా పేరు రవి కుమార్, నేను బీహార్ నుండి, హైదరాబాద్ లో పని", "te-IN", "రవి కుమార్", "Bihar", "Hyderabad"),
    ("ನನ್ನ ಹೆಸರು ಮಂಜುನಾಥ, ನಾನು ಕರ್ನಾಟಕ, ಬೆಂಗಳೂರಿನಲ್ಲಿ ಕೆಲಸ", "kn-IN", "ಮಂಜುನಾಥ", "Karnataka", "Bengaluru"),
    ("എന്റെ പേര് ബിജു, ഞാൻ കേരളം, കൊച്ചിയിൽ ജോലി", "ml-IN", "ബിജു", "Kerala", "Kochi"),
    ("माझे नाव गणेश पाटील, मी महाराष्ट्र, बेंगळुरू मध्ये काम", "mr-IN", "गणेश पाटील", "Maharashtra", "Bengaluru"),
    ("મારું નામ જિગ્નેશ, હું ગુજરાત, હૈદરાબાદ માં કામ", "gu-IN", "જિગ્નેશ", "Gujarat", "Hyderabad"),
    ("ਮੇਰਾ ਨਾਮ ਗੁਰਪ੍ਰੀਤ ਸਿੰਘ, ਮੈਂ ਪੰਜਾਬ ਤੋਂ, ਚੇਨਈ ਵਿੱਚ ਕੰਮ", "pa-IN", "ਗੁਰਪ੍ਰੀਤ ਸਿੰਘ", "Punjab", "Chennai"),
    ("মোৰ নাম বিকাশ দাস, মই অসম, কোচিত কাম", "as-IN", "বিকাশ দাস", "Assam", "Kochi"),
])
def test_rules_full_sentences(text, lang, name, state, city):
    r = rules(text, lang)
    assert (r["name"], r["home_state"], r["work_city"]) == (name, state, city), r
    assert r["work_city_known"] is True


def test_partial_info_gives_null_not_guess():
    r = rules("मेरा नाम रमेश है")
    assert r["name"] == "रमेश" and r["home_state"] is None and r["work_city"] is None
    r = rules("I work in Chennai")
    assert r["name"] is None and r["work_city"] == "Chennai" and r["home_state"] is None
    r = rules("बिहार से हूँ")
    assert r["name"] is None and r["home_state"] == "Bihar" and r["work_city"] is None
    assert 0 < r["confidence"] < 0.5


def test_noise_and_empty():
    for t in ("", "   ", "umm hello hello testing", "एक दो तीन", "हाँ"):
        r = rules(t)
        assert r["name"] is None and r["home_state"] is None and r["work_city"] is None and r["confidence"] == 0
    assert rules("मैं मजदूर हूँ")["name"] is None            # an occupation is not a name
    assert rules("ठेकेदार का नाम सुरेश है")["name"] is None   # someone else's name, no "my name"


def test_unknown_city_is_free_text_and_not_supported():
    r = rules("mera naam Raju hai, Surat mein kaam karta hoon", "hi-IN")
    assert r["name"] == "Raju" and r["work_city"] == "Surat" and r["work_city_known"] is False
    r = rules("My name is Raju and I work in Jaipur")
    assert r["work_city"] == "Jaipur" and r["work_city_known"] is False   # known by name, not supported
    r = rules("मेरा नाम राजू है, कोयंबटूर में काम")
    assert r["work_city"] == "Coimbatore" and r["work_city_known"] is False


def test_city_after_from_is_home_not_work():
    r = rules("I am Raju from Patna, I work in Bengaluru")
    assert r["work_city"] == "Bengaluru" and r["work_city_known"] is True
    r = rules("मैं राजू हूँ, पटना से हूँ")
    assert r["work_city"] is None


def test_correction_utterances():
    assert rules("नाम राकेश है", expect="confirm")["name"] == "राकेश"
    assert rules("नहीं, नाम राकेश है", expect="confirm")["name"] == "राकेश"
    assert rules("राकेश कुमार", field="name")["name"] == "राकेश कुमार"
    assert rules("शहर चेन्नई है", field="work_city")["work_city"] == "Chennai"
    assert rules("Hyderabad", field="work_city")["work_city"] == "Hyderabad"
    assert rules("Jharkhand", field="home_state")["home_state"] == "Jharkhand"


@pytest.mark.parametrize("text,ans", [
    ("हाँ", "yes"), ("हां सही है", "yes"), ("haan theek hai", "yes"), ("Yes", "yes"), ("అవును", "yes"),
    ("நான் சரி", "yes"), ("ਹਾਂ", "yes"), ("નહીં", "no"), ("नहीं", "no"), ("nahi galat hai", "no"),
    ("No, my name is Rakesh", "no"), ("না", "no"), ("இல்லை", "no"), ("ಇಲ್ಲ", "no"), ("അല്ല", "no"),
    ("blah", None),
])
def test_yes_no(text, ans):
    assert P(text, "hi-IN", expect="confirm", use_llm=False)["answer"] == ans


def test_yes_no_only_when_asked():
    assert P("हाँ", "hi-IN", use_llm=False)["answer"] is None


def test_supported_city_table_matches_app_cities():
    from app.wages import CITIES
    assert {c["name"] for c in CITIES} == set(voiceonb.SUPPORTED_CITY_ALIASES)
    for c in CITIES:
        assert voiceonb.canon_city(c["name"]) == (c["name"], True)


# ------------------------------------------------------------------ validation

@pytest.mark.parametrize("raw,ok", [
    ("Ramesh Kumar", "Ramesh Kumar"), ("रमेश कुमार", "रमेश कुमार"), ("ramesh kumar", "Ramesh Kumar"),
    ("A", None), ("Ramesh123", None), ("Ramesh 1234", None), ("x" * 61, None), ("a b c d e f", None),
    ("Ramesh <script>", None), ("", None), (None, None), ("D'Souza", "D'Souza"),
])
def test_valid_name(raw, ok):
    assert voiceonb.valid_name(raw) == ok


# ------------------------------------------------------------------ LLM path

@pytest.fixture()
def llm(monkeypatch):
    monkeypatch.setenv("SARVAM_API_KEY", "sk_test")
    calls = []

    def fake(reply):
        def chat(messages, *a, **k):
            calls.append(messages)
            if isinstance(reply, Exception):
                raise reply
            return reply
        monkeypatch.setattr(sarvam, "chat", chat)
        return calls
    return fake


def test_llm_fills_only_gaps_and_keeps_grounded_fields(llm):
    calls = llm('{"name": "Ramesh Kumar", "home_state": "Bihar", "work_city": "Bengaluru"}')
    # an unusual phrasing the rules cannot read: the model supplies all three, each present in the text
    r = P("people call Ramesh Kumar, Bihar side, Bengaluru site", "en-IN")
    assert (r["name"], r["home_state"], r["work_city"]) == ("Ramesh Kumar", "Bihar", "Bengaluru")
    assert r["source"] == "rules+llm" and calls   # state + city by rules, the unusual name by the model
    # rules win where they have a value; the model never overrides them
    llm('{"name": "Someone Else", "home_state": "Kerala", "work_city": "Kochi"}')
    r = P("my name is Ramesh Kumar, Bihar, Chennai", "en-IN")
    assert (r["name"], r["home_state"], r["work_city"]) == ("Ramesh Kumar", "Bihar", "Chennai")


def test_llm_never_invents_values(llm):
    llm('{"name": "Mahesh Singh", "home_state": "Kerala", "work_city": "Chennai"}')
    r = P("hello I came here yesterday", "en-IN")          # none of the three was said
    assert (r["name"], r["home_state"], r["work_city"]) == (None, None, None)
    assert r["confidence"] == 0


def test_llm_null_means_not_said(llm):
    llm('{"name": null, "home_state": null, "work_city": null}')
    r = P("something unclear", "en-IN")
    assert (r["name"], r["home_state"], r["work_city"]) == (None, None, None)


def test_llm_invalid_name_dropped(llm):
    llm('{"name": "Ramesh 1234", "home_state": null, "work_city": null}')
    assert P("people call me Ramesh 1234", "en-IN")["name"] is None


def test_llm_failure_or_garbage_falls_back_to_rules(llm):
    llm(sarvam.SarvamError("boom"))
    r = P("My name is Ramesh Kumar", "en-IN")
    assert r["name"] == "Ramesh Kumar" and r["source"] == "rules"
    llm("not json at all")
    assert P("My name is Ramesh Kumar", "en-IN")["name"] == "Ramesh Kumar"


def test_llm_skipped_when_rules_found_everything_or_voice_degraded(llm, conn):
    calls = llm('{"name": "X Y", "home_state": null, "work_city": null}')
    P("My name is Ramesh Kumar, I'm from Bihar, I work in Bengaluru", "en-IN")
    assert calls == []                                       # nothing left for the model to fill
    usage.set_degraded("outage", 60)
    try:
        P("people call Ramesh Kumar", "en-IN")
        assert calls == []                                   # degraded: offline rules only
    finally:
        usage.clear_degraded()


# ------------------------------------------------------------------ PIN is keypad-only

def test_pin_never_taken_from_voice(llm):
    calls = llm('{"name": "Ramesh", "home_state": null, "work_city": null}')
    r = rules("my name is Ramesh Kumar, my pin is 1 2 3 4")
    assert r["name"] == "Ramesh Kumar" and r["pin_warning"] is True
    assert "1234" not in str(r) and "pin" not in {k for k in r}
    r = rules("मेरा पिन 4821 है")
    assert r["pin_warning"] is True and r["name"] is None
    r = P("mera naam Ramesh hai, pin 4821", "hi-IN")
    assert r["name"] == "Ramesh" and r["pin_warning"] is True
    assert all("4821" not in m["content"] for c in calls for m in c)   # the model never sees the digits
    assert rules("my name is Ramesh 4821")["name"] is None


# ------------------------------------------------------------------ endpoints + registration

def test_status_endpoint(client, conn):
    r = client.get("/api/onboard/status").json()
    assert r["voice"] == "ok" and r["stt"] is False and r["llm"] is False   # no key in tests
    usage.set_degraded("no_credits", 60)
    try:
        assert client.get("/api/onboard/status").json()["voice"] == "degraded"
    finally:
        usage.clear_degraded()


def test_parse_endpoint_offline_no_key_needed(client):
    r = client.post("/api/onboard/parse", json={"text": "मेरा नाम रमेश कुमार है, मैं बिहार से हूँ, बेंगलुरु में काम करता हूँ",
                                                "language": "hi-IN"})
    assert r.status_code == 200
    d = r.json()
    assert d["name"] == "रमेश कुमार" and d["home_state"] == "Bihar" and d["work_city"] == "Bengaluru"
    assert set(d) >= {"name", "home_state", "work_city", "confidence", "source", "work_city_known", "answer", "pin_warning"}
    d = client.post("/api/onboard/parse", json={"text": "हाँ", "language": "hi-IN", "expect": "confirm"}).json()
    assert d["answer"] == "yes" and d["name"] is None
    assert client.post("/api/onboard/parse", json={"text": "x" * 5000}).status_code == 422
    assert client.post("/api/onboard/parse", json={}).json()["name"] is None


def test_registration_with_parsed_fields(client):
    parsed = client.post("/api/onboard/parse", json={"text": "My name is Ramesh Kumar, I'm from Bihar, I work in Chennai",
                                                     "language": "en-IN"}).json()
    r = client.post("/api/identity/register", json={
        "name": parsed["name"], "language": "en-IN", "city": parsed["work_city"], "pin": "4821", "over18": True,
        "consents": {"voice_recordings": True}, "method": "voice"})
    assert r.status_code == 200, r.text
    w = r.json()["worker"]
    assert w["name"] == "Ramesh Kumar" and w["city"] == "Chennai" and w["hisaab_id"].startswith("HS-")
    assert "home_state" not in w                                # no column for it: shown for confirmation only


def test_voice_text_cannot_become_a_pin(client):
    # the register endpoint still wants a 4-digit PIN from the keypad; a spoken sentence is not one
    r = client.post("/api/identity/register", json={"name": "Ramesh", "pin": "my pin is one two three four", "over18": True})
    assert r.status_code == 422


def test_degraded_means_typed_fallback_signal(client, conn):
    usage.set_degraded("outage", 60)
    try:
        h = client.get("/api/health").json()
        s = client.get("/api/onboard/status").json()
        assert h["voice"] == "degraded" and s["voice"] == "degraded" and s["stt"] is False
        # the typed form's endpoint keeps working while voice rests
        r = client.post("/api/identity/register", json={"name": "Typed Person", "pin": "2580", "over18": True})
        assert r.status_code == 200
    finally:
        usage.clear_degraded()


def test_frontend_files_wired():
    import pathlib
    root = pathlib.Path(__file__).resolve().parents[2] / "frontend"
    idx = (root / "js/features/index.js").read_text()
    assert "voiceonb" in idx
    sw = (root / "sw.js").read_text()
    for f in ("/js/features/voiceonb.js", "/js/features/voiceonb-strings.js", "/css/features/voiceonb.css"):
        assert f in sw
    assert "css/features/voiceonb.css" in (root / "index.html").read_text()
    st = (root / "js/features/voiceonb-strings.js").read_text()
    for code in ("hi-IN", "bn-IN", "od-IN", "ta-IN", "te-IN", "kn-IN", "ml-IN", "en-IN", "mr-IN", "gu-IN", "pa-IN", "as-IN"):
        assert f"'{code}'" in st
