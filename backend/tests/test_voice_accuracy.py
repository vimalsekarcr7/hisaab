"""Voice accuracy: field-level corrections after "no", the keypad double-check for large / doubtful
amounts, number read-back and low-confidence prompts. Sarvam is always mocked (no network)."""
import json
from datetime import date, timedelta

import pytest

from app import number_words, sarvam, voice_agent
from app import voice_correction as vc
from app.voice_agent_text import LANGS, TEXT, tx
from app.voice_correction_text import FIX_EXAMPLES

LOG = "thekedar Suresh ne aaj 8 ghante kaam kiya 300 diye"


@pytest.fixture()
def worker(client):
    return client.post("/api/workers", json={"name": "Acc Test", "language": "hi-IN", "city": "Bengaluru"}).json()


def turn(client, worker, text=None, sid=None, lang=None, intent=None, **extra):
    body = {"worker_id": worker["id"], "language": lang or worker["language"]}
    if text is not None:
        body["text"] = text
    if sid:
        body["session_id"] = sid
    if intent:
        body["intent"] = intent
    body.update(extra)
    r = client.post("/api/agent/turn", json=body)
    assert r.status_code == 200, r.text
    return r.json()


def entries(client, worker):
    return client.get(f"/api/workers/{worker['id']}/entries").json()


def valid_chain(client, worker):
    return client.get(f"/api/workers/{worker['id']}/verify").json()["valid"] is True


@pytest.fixture()
def llm(monkeypatch):
    """A key is 'set'; chat answers the router / correction prompts from a script, the extractor falls back to rules."""
    monkeypatch.setenv("SARVAM_API_KEY", "test-key-123")
    monkeypatch.setattr(sarvam, "tts", lambda text, lang: "QVVESU8=")
    script = {"router": [], "correction": []}

    def chat(messages, **k):
        sys_ = messages[0]["content"]
        if "You are Hisaab" in sys_:
            return json.dumps(script["router"].pop(0))
        if "is correcting a draft" in sys_:
            return json.dumps(script["correction"].pop(0))
        raise sarvam.SarvamError("extractor off in tests")        # extractor -> rules

    monkeypatch.setattr(sarvam, "chat", chat)
    return script


# ------------------------------------------------------------------ the rule parser

TODAY = date(2026, 12, 11)


@pytest.mark.parametrize("text,expect", [
    ("nahi, 500 the", {"_num": 500.0}),
    ("नहीं, 500 थे", {"_num": 500.0}),
    ("500 nahi 600 the", {"_num": 600.0, "_rej": [500.0]}),
    ("8 nahi 10 ghante", {"hours": 10.0, "_rej": [8.0]}),
    ("8 नहीं, 10 घंटे", {"hours": 10.0}),
    ("kal ka tha", {"work_date": "2026-12-10"}),
    ("aaj nahi, kal tha", {"work_date": "2026-12-10"}),
    ("parso ki baat hai", {"work_date": "2026-12-09"}),
    ("nahi contractor Ramesh tha", {"contractor": "Ramesh"}),
    ("नहीं, ठेकेदार रमेश था", {"contractor": "रमेश"}),
    ("kharchi thi, payment nahi", {"entry_type": "kharchi"}),
    ("Khaana wali site thi",{"site": "Khaana site"}),
    ("nahi 9 se 6 baje tak", {"start_time": "09:00", "end_time": "18:00"}),
    ("nahi, 700 diye the", {"amount_paid": 700.0}),
])
def test_parse_rules(text, expect):
    f = vc.parse_rules(text, TODAY)
    for k, v in expect.items():
        assert f.get(k) == v, (text, f)


def test_parse_rules_nothing():
    assert not vc.has_change(vc.parse_rules("mmm kuch pata nahi", TODAY))
    assert not vc.has_change(vc.parse_rules("", TODAY))


def test_parse_rules_two_bare_numbers_are_not_guessed():
    f = vc.parse_rules("500 aur 600", TODAY)
    assert f.get("_num_many") == [500.0, 600.0] and "_num" not in f


# ------------------------------------------------------------------ field correction (rules only, no key)

def _confirm(client, worker, text=LOG, lang=None):
    r = turn(client, worker, text, lang=lang)
    assert r["state"] == "confirm", r
    return r


def test_no_asks_what_to_change_and_keeps_the_draft(client, worker):
    before = len(entries(client, worker))
    r1 = _confirm(client, worker)
    r2 = turn(client, worker, "nahi", sid=r1["session_id"])
    assert r2["state"] == "need_info" and r2["pending"] is None
    assert r2["reply_text"] == tx("ask_correct", "hi-IN")            # "kya badalna hai?", not "say it all again"
    assert len(entries(client, worker)) == before


def test_amount_correction_then_yes_saves_one_corrected_entry(client, worker):
    before = len(entries(client, worker))
    r1 = _confirm(client, worker)
    sid = r1["session_id"]
    turn(client, worker, "nahi", sid=sid)
    r3 = turn(client, worker, "nahi, 500 the", sid=sid)
    assert r3["state"] == "confirm" and r3["reply_text"].startswith(tx("fixed", "hi-IN"))
    d = r3["pending"]["args"]["draft"]
    assert d["amount_paid"] == 500 and d["hours"] == 8 and d["contractor"] == "Suresh"      # only the amount moved
    assert "500" in r3["reply_text"] and len(entries(client, worker)) == before             # still nothing saved
    r4 = turn(client, worker, "haan", sid=sid)
    assert r4["state"] == "done"
    ents = entries(client, worker)
    assert len(ents) == before + 1                                                          # exactly one entry
    e = ents[0]
    assert e["amount_paid"] == 500 and e["hours"] == 8 and e["contractor"] == "Suresh"
    assert e["transcript"].startswith("thekedar Suresh ne aaj")                              # the worker's own words
    assert valid_chain(client, worker)
    assert len(entries(client, worker)) == before + 1                                        # a second yes saves nothing
    turn(client, worker, "haan", sid=sid)
    assert len(entries(client, worker)) == before + 1


def test_correction_straight_after_readback_without_saying_no(client, worker):
    r1 = _confirm(client, worker)
    r2 = turn(client, worker, "nahi, 500 the", sid=r1["session_id"])      # "no" + the fix in one breath
    assert r2["state"] == "confirm" and r2["pending"]["args"]["draft"]["amount_paid"] == 500


@pytest.mark.parametrize("fix,field,expected", [
    ("nahi, 10 ghante", "hours", 10),
    ("8 nahi 10 ghante", "hours", 10),
    ("contractor Ramesh tha", "contractor", "Ramesh"),
    ("nahi, thekedar Ramesh the", "contractor", "Ramesh"),
    ("kal ka tha", "work_date", (date.today() - timedelta(days=1)).isoformat()),
    ("parso ka tha", "work_date", (date.today() - timedelta(days=2)).isoformat()),
    ("nahi, 700 diye the", "amount_paid", 700),
    ("300 nahi 450 the", "amount_paid", 450),
    ("Whitefield wali site thi", "site", "Whitefield site"),
])
def test_each_field_type_changes_only_that_field(client, worker, fix, field, expected):
    r1 = _confirm(client, worker)
    base = r1["pending"]["args"]["draft"]
    r2 = turn(client, worker, fix, sid=r1["session_id"])
    assert r2["state"] == "confirm", r2
    d = r2["pending"]["args"]["draft"]
    assert d[field] == expected
    for k in ("hours", "amount_paid", "contractor", "work_date", "site"):
        if k != field:
            assert d[k] == base[k], (k, d[k], base[k])


def test_multi_field_correction_in_one_turn(client, worker):
    r1 = _confirm(client, worker)
    r2 = turn(client, worker, "nahi, kal ka tha, 10 ghante, 600 mile", sid=r1["session_id"])
    d = r2["pending"]["args"]["draft"]
    assert (d["hours"], d["amount_paid"], d["contractor"]) == (10, 600, "Suresh")
    assert d["work_date"] == (date.today() - timedelta(days=1)).isoformat()


def test_unclear_correction_asks_one_question_naming_the_fields(client, worker):
    before = len(entries(client, worker))
    r1 = _confirm(client, worker)
    sid = r1["session_id"]
    turn(client, worker, "nahi", sid=sid)
    r = turn(client, worker, "mmm kuch pata nahi", sid=sid)
    assert r["state"] == "need_info" and r["reply_text"] == tx("ask_which", "hi-IN")
    assert r["reply_text"].count("?") == 1
    r = turn(client, worker, "500", sid=sid)                       # a bare figure is a clear answer
    assert r["state"] == "confirm" and r["pending"]["args"]["draft"]["amount_paid"] == 500
    assert len(entries(client, worker)) == before


def test_two_amounts_unclear_which_is_asked(client, worker):
    r1 = turn(client, worker, "thekedar Suresh ne aaj 8 ghante kaam kiya 300 diye 100 baaki")
    assert r1["state"] == "confirm"
    r2 = turn(client, worker, "nahi, 500 the", sid=r1["session_id"])
    assert r2["state"] == "need_info" and r2["reply_text"] == tx("which_amount", "hi-IN")
    r3 = turn(client, worker, "500 baaki", sid=r1["session_id"])
    d = r3["pending"]["args"]["draft"]
    assert d["amount_pending"] == 500 and d["amount_paid"] == 300


def test_cancel_after_no_and_cancel_phrases(client, worker):
    before = len(entries(client, worker))
    for phrase in ("cancel", "rehne do"):
        r1 = _confirm(client, worker)
        sid = r1["session_id"]
        turn(client, worker, "nahi", sid=sid)
        r = turn(client, worker, phrase, sid=sid)
        assert r["state"] == "done" and r["reply_text"] == tx("cancelled", "hi-IN")
        assert turn(client, worker, "haan", sid=sid)["state"] == "done"            # nothing left to confirm
    assert len(entries(client, worker)) == before


def test_yes_while_asked_what_to_change_rereads_instead_of_saving(client, worker):
    before = len(entries(client, worker))
    r1 = _confirm(client, worker)
    sid = r1["session_id"]
    turn(client, worker, "nahi", sid=sid)
    r = turn(client, worker, "haan", sid=sid)
    assert r["state"] == "confirm" and len(entries(client, worker)) == before


def test_second_no_falls_back_to_saying_it_all_again(client, worker):
    r1 = _confirm(client, worker)
    sid = r1["session_id"]
    turn(client, worker, "nahi", sid=sid)
    turn(client, worker, "nahi", sid=sid)
    r = turn(client, worker, "nahi", sid=sid)
    assert r["state"] == "need_info" and r["reply_text"] == tx("ask_change", "hi-IN")
    r = turn(client, worker, "thekedar Suresh ne aaj 8 ghante kaam kiya 500 diye", sid=sid)
    assert r["state"] == "confirm" and "500" in r["reply_text"]


def test_unrelated_request_abandons_the_correction(client, worker):
    r1 = _confirm(client, worker)
    sid = r1["session_id"]
    turn(client, worker, "nahi", sid=sid)
    r = turn(client, worker, "mera kitna baaki hai", sid=sid)
    assert r["tool"] == "get_balance"
    assert turn(client, worker, "haan", sid=sid)["state"] == "done"                  # nothing pending any more


# ------------------------------------------------------------------ money tools (ledger_ext)

def _route(llm, tool, **args):
    llm["router"].append({"tool": tool, "args": args, "missing": [], "reply": "", "intent": None})


def test_correct_amount_of_an_advance_and_save_once(client, worker, llm):
    _route(llm, "record_advance", amount=300, contractor="Ramesh")
    r1 = turn(client, worker, "Ramesh se 300 advance liya")
    assert r1["state"] == "confirm" and r1["pending"]["tool"] == "record_advance"
    sid = r1["session_id"]
    turn(client, worker, "nahi", sid=sid)
    r3 = turn(client, worker, "nahi 500 the", sid=sid)
    assert r3["state"] == "confirm" and r3["pending"]["args"]["amount"] == 500 and "500" in r3["reply_text"]
    assert len(entries(client, worker)) == 0
    assert turn(client, worker, "haan", sid=sid)["state"] == "done"
    ents = entries(client, worker)
    assert len(ents) == 1 and ents[0]["entry_type"] == "advance" and ents[0]["advance"] == 500
    assert valid_chain(client, worker)


def test_correct_type_kharchi_not_payment(client, worker, llm):
    _route(llm, "record_payment", amount=200, contractor="Ramesh")
    r1 = turn(client, worker, "Ramesh ne 200 diye")
    assert r1["pending"]["tool"] == "record_payment"
    sid = r1["session_id"]
    turn(client, worker, "nahi", sid=sid)
    r3 = turn(client, worker, "kharchi thi, payment nahi", sid=sid)
    assert r3["state"] == "confirm" and r3["pending"]["tool"] == "record_kharchi"
    assert r3["pending"]["args"]["amount"] == 200
    turn(client, worker, "haan", sid=sid)
    ents = entries(client, worker)
    assert len(ents) == 1 and ents[0]["entry_type"] == "kharchi"


def test_llm_parses_a_correction_the_rules_cannot(client, worker, llm):
    _route(llm, "record_payment", amount=200, contractor="Ramesh")
    r1 = turn(client, worker, "Ramesh ne 200 diye")
    sid = r1["session_id"]
    turn(client, worker, "nahi", sid=sid)
    llm["correction"].append({"changes": {"contractor": "Suresh"}})
    r3 = turn(client, worker, "Suresh tha bhai", sid=sid)
    assert r3["state"] == "confirm" and r3["pending"]["args"]["contractor"] == "Suresh"
    assert r3["pending"]["args"]["amount"] == 200 and r3["source"] == "llm"


def test_llm_garbage_correction_asks_one_question(client, worker, llm):
    _route(llm, "record_payment", amount=200, contractor="Ramesh")
    r1 = turn(client, worker, "Ramesh ne 200 diye")
    sid = r1["session_id"]
    turn(client, worker, "nahi", sid=sid)
    llm["correction"].append({"changes": {}})
    r3 = turn(client, worker, "pata nahi kya tha bhai", sid=sid)
    assert r3["state"] == "need_info" and r3["reply_text"] == tx("ask_which", "hi-IN")


# ------------------------------------------------------------------ keypad double-check

def _advance_2500(client, worker, llm):
    _route(llm, "record_advance", amount=2500, contractor="Ramesh")
    return turn(client, worker, "Ramesh se dhai hazaar advance liya")


def test_large_amount_requires_the_keypad(client, worker, llm):
    r1 = _advance_2500(client, worker, llm)
    assert r1["state"] == "confirm"
    assert r1["pending"]["keypad"]["required"] is True and r1["pending"]["keypad"]["reason"] == "large"
    assert r1["pending"]["keypad"]["digits"] == 4 and "amount" not in r1["pending"]["keypad"]
    assert tx("keypad_ask", "hi-IN") in r1["reply_text"] and "2500" in r1["reply_text"]
    sid = r1["session_id"]
    r2 = turn(client, worker, "haan", sid=sid)                            # a spoken yes never skips the keypad
    assert r2["state"] == "confirm" and r2["reply_text"] == tx("keypad_ask", "hi-IN")
    assert turn(client, worker, intent="yes", sid=sid)["state"] == "confirm"
    assert len(entries(client, worker)) == 0


def test_keypad_mismatch_blocks_commit(client, worker, llm):
    r1 = _advance_2500(client, worker, llm)
    sid = r1["session_id"]
    r2 = turn(client, worker, sid=sid, keypad_amount=250)
    assert r2["state"] == "confirm" and r2["pending"]["keypad"]["required"] is True
    assert "250" in r2["reply_text"] and "2500" in r2["reply_text"]
    assert len(entries(client, worker)) == 0
    r3 = turn(client, worker, sid=sid, keypad_amount="25000")
    assert r3["state"] == "confirm" and len(entries(client, worker)) == 0
    r4 = turn(client, worker, sid=sid, keypad_amount=0)
    assert r4["state"] == "confirm" and len(entries(client, worker)) == 0


def test_keypad_match_saves_exactly_one_entry(client, worker, llm):
    r1 = _advance_2500(client, worker, llm)
    sid = r1["session_id"]
    turn(client, worker, sid=sid, keypad_amount=999)
    r = turn(client, worker, sid=sid, keypad_amount="2500")
    assert r["state"] == "done"
    ents = entries(client, worker)
    assert len(ents) == 1 and ents[0]["advance"] == 2500 and valid_chain(client, worker)
    again = turn(client, worker, sid=sid, keypad_amount=2500)             # a repeated press saves nothing more
    assert again["state"] == "done" and len(entries(client, worker)) == 1


def test_typed_amount_replaces_the_draft_only_after_an_explicit_yes(client, worker, llm):
    r1 = _advance_2500(client, worker, llm)
    sid = r1["session_id"]
    turn(client, worker, sid=sid, keypad_amount=2000)
    assert len(entries(client, worker)) == 0
    r = turn(client, worker, "haan", sid=sid)                              # yes = "use what I typed"
    assert r["state"] == "confirm" and r["pending"]["args"]["amount"] == 2000
    assert len(entries(client, worker)) == 0                               # still has to be confirmed
    assert turn(client, worker, "haan", sid=sid)["state"] == "done"
    assert entries(client, worker)[0]["advance"] == 2000 and valid_chain(client, worker)


def test_correction_to_a_large_amount_requires_the_keypad_again(client, worker, llm):
    _route(llm, "record_advance", amount=300, contractor="Ramesh")
    r1 = turn(client, worker, "Ramesh se 300 advance liya")
    assert "keypad" not in r1["pending"]
    sid = r1["session_id"]
    turn(client, worker, "nahi", sid=sid)
    r3 = turn(client, worker, "nahi 3000 the", sid=sid)
    assert r3["pending"]["keypad"]["required"] is True
    assert turn(client, worker, "haan", sid=sid)["state"] == "confirm"
    assert turn(client, worker, sid=sid, keypad_amount=3000)["state"] == "done"
    assert entries(client, worker)[0]["advance"] == 3000


def test_work_log_with_a_large_amount_needs_the_keypad(client, worker):
    r1 = turn(client, worker, "thekedar Suresh ne aaj 8 ghante kaam kiya 2500 diye")
    assert r1["state"] == "confirm" and r1["pending"]["keypad"]["required"] is True
    assert turn(client, worker, "haan", sid=r1["session_id"])["state"] == "confirm"
    assert turn(client, worker, sid=r1["session_id"], keypad_amount=2500)["state"] == "done"
    assert entries(client, worker)[0]["amount_paid"] == 2500 and valid_chain(client, worker)


def test_just_under_the_threshold_is_not_gated(client, worker):
    r1 = turn(client, worker, "thekedar Suresh ne aaj 8 ghante kaam kiya 1999 diye")
    assert r1["state"] == "confirm" and "keypad" not in r1["pending"]


def test_threshold_is_configurable(client, worker, monkeypatch):
    monkeypatch.setenv("KEYPAD_THRESHOLD", "500")
    r1 = turn(client, worker, "thekedar Suresh ne aaj 8 ghante kaam kiya 600 diye")
    assert r1["pending"]["keypad"]["reason"] == "large"


def test_transcript_amount_disagreement_requires_the_keypad(client, worker, llm):
    _route(llm, "record_advance", amount=600, contractor="Ramesh")        # the model "heard" 600, the words say 500
    r1 = turn(client, worker, "Ramesh se paanch sau advance liya")
    assert r1["pending"]["keypad"]["reason"] == "doubt"
    assert tx("keypad_ask_doubt", "hi-IN") in r1["reply_text"]
    assert turn(client, worker, "haan", sid=r1["session_id"])["state"] == "confirm"
    assert len(entries(client, worker)) == 0


def test_matching_transcript_amount_is_not_gated(client, worker, llm):
    _route(llm, "record_advance", amount=500, contractor="Ramesh")
    r1 = turn(client, worker, "Ramesh se paanch sau advance liya")
    assert "keypad" not in r1["pending"]


def test_low_stt_confidence_requires_the_keypad(client, worker, monkeypatch):
    monkeypatch.setenv("SARVAM_API_KEY", "test-key-123")
    monkeypatch.setattr(sarvam, "tts", lambda text, lang: "QVVESU8=")
    monkeypatch.setattr(sarvam, "chat", lambda *a, **k: (_ for _ in ()).throw(sarvam.SarvamError("off")))
    monkeypatch.setattr(sarvam, "stt", lambda *a, **k: {"transcript": LOG, "language_code": "hi-IN",
                                                          "language_probability": 0.31})
    r = client.post("/api/agent/turn", data={"worker_id": str(worker["id"]), "language": "hi-IN"},
                    files={"audio": ("a.webm", b"\x1aE\xdf\xa3junk", "audio/webm")}).json()
    assert r["state"] == "confirm" and r["pending"]["keypad"]["reason"] == "doubt"


def test_rule_and_llm_parser_disagreement_requires_the_keypad(client, worker, monkeypatch):
    monkeypatch.setenv("SARVAM_API_KEY", "test-key-123")
    monkeypatch.setattr(sarvam, "tts", lambda text, lang: None)
    monkeypatch.setattr(sarvam, "chat", lambda *a, **k: json.dumps(
        {"work_date": None, "site": None, "contractor": "Suresh", "hours": 8, "amount_paid": 700}))
    r = turn(client, worker, "thekedar Suresh ne aaj 8 ghante kaam kiya 300 diye")      # rules say 300, LLM says 700
    assert r["state"] == "confirm" and r["pending"]["keypad"]["reason"] == "doubt"


# ------------------------------------------------------------------ number read-back

def test_number_words_hindi_and_english():
    assert number_words.hindi_words(400) == "चार सौ"
    assert number_words.hindi_words(2500) == "दो हज़ार पाँच सौ"
    assert number_words.hindi_words(75) == "पचहत्तर"
    assert number_words.hindi_words(100000) == "एक लाख"
    assert number_words.english_words(2500) == "two thousand five hundred"
    assert number_words.english_words(0) == "zero"


def test_speakable_only_touches_plain_whole_numbers():
    assert number_words.speakable("आपको 400 रुपये मिले", "hi-IN") == "आपको चार सौ रुपये मिले"
    assert number_words.speakable("You got 2500 rupees.", "en-IN") == "You got two thousand five hundred rupees."
    assert number_words.speakable("Call 1800-833-9020 at 10:30, rate 1.5", "hi-IN") == "Call 1800-833-9020 at 10:30, rate 1.5"
    assert number_words.speakable("2500 रुपये", "ta-IN") == "2500 रुपये"                 # TTS normalises these itself


def test_tts_receives_amounts_as_words(client, worker, monkeypatch):
    monkeypatch.setenv("SARVAM_API_KEY", "test-key-123")
    spoken = []
    monkeypatch.setattr(sarvam, "tts", lambda text, lang: spoken.append((text, lang)) or "QVVESU8=")
    monkeypatch.setattr(sarvam, "chat", lambda *a, **k: (_ for _ in ()).throw(sarvam.SarvamError("off")))
    r = turn(client, worker, LOG)
    assert "300" in r["reply_text"]                                   # the screen keeps digits
    assert "तीन सौ" in spoken[-1][0] and "300" not in spoken[-1][0]


@pytest.mark.parametrize("lang", LANGS)
def test_confirmation_text_contains_the_amount_in_every_language(client, worker, lang):
    r1 = turn(client, worker, LOG, lang=lang)
    assert r1["state"] == "confirm" and r1["reply_lang"] == lang
    assert "300" in r1["reply_text"], r1["reply_text"]
    r2 = turn(client, worker, "nahi, 450 the", sid=r1["session_id"], lang=lang)
    assert r2["state"] == "confirm" and "450" in r2["reply_text"]
    assert r2["reply_text"].startswith(tx("fixed", lang))


@pytest.mark.parametrize("lang", LANGS)
def test_keypad_and_correction_strings_exist_in_every_language(lang):
    for key in ("ask_correct", "ask_which", "which_amount", "fixed", "keypad_ask", "keypad_ask_doubt",
                "keypad_mismatch", "didnt_catch", "ask_hours"):
        assert TEXT[key][lang].strip(), (key, lang)
    assert "{typed}" in TEXT["keypad_mismatch"][lang] and "{heard}" in TEXT["keypad_mismatch"][lang]
    assert len(FIX_EXAMPLES[lang]) >= 4


# ------------------------------------------------------------------ low confidence

def test_empty_transcript_with_open_confirmation_asks_again_not_fails(client, worker, monkeypatch):
    monkeypatch.setenv("SARVAM_API_KEY", "test-key-123")
    monkeypatch.setattr(sarvam, "tts", lambda text, lang: None)
    monkeypatch.setattr(sarvam, "chat", lambda *a, **k: (_ for _ in ()).throw(sarvam.SarvamError("off")))
    r1 = turn(client, worker, LOG)
    monkeypatch.setattr(sarvam, "stt", lambda *a, **k: {"transcript": "", "language_code": "hi-IN"})
    r2 = client.post("/api/agent/turn", data={"worker_id": str(worker["id"]), "session_id": r1["session_id"]},
                     files={"audio": ("a.webm", b"junk", "audio/webm")}).json()
    assert r2["state"] == "confirm" and r2["reply_text"].startswith(tx("didnt_catch", "hi-IN"))
    assert len(entries(client, worker)) == 0
    monkeypatch.setattr(sarvam, "stt", lambda *a, **k: {"transcript": "ह", "language_code": "hi-IN"})   # one letter
    r3 = client.post("/api/agent/turn", data={"worker_id": str(worker["id"]), "session_id": r1["session_id"]},
                     files={"audio": ("a.webm", b"junk", "audio/webm")}).json()
    assert r3["state"] == "confirm" and r3["reply_text"].startswith(tx("didnt_catch", "hi-IN"))
    # and the confirmation is still alive
    assert turn(client, worker, "haan", sid=r1["session_id"])["state"] == "done"


def test_short_answers_are_not_mistaken_for_silence():
    for ok in ("हा", "no", "ना", "5", "ஆம்"):
        assert voice_agent.too_short(ok) is False, ok
    for bad in ("", " ", ".", "a"):
        assert voice_agent.too_short(bad) is True, bad


def test_missing_amount_asks_a_short_targeted_question(client, worker):
    r1 = turn(client, worker, "thekedar Ramesh ke saath 9 ghante kaam kiya")
    assert r1["state"] == "need_info" and r1["reply_text"] == tx("ask_amount", "hi-IN")
    r2 = turn(client, worker, "500", sid=r1["session_id"])
    assert r2["state"] == "confirm" and r2["pending"]["args"]["draft"]["amount_paid"] == 500


# ------------------------------------------------------------------ help examples

@pytest.mark.parametrize("lang", LANGS)
def test_help_examples_include_corrections(client, lang):
    j = client.get("/api/agent/examples", params={"language": lang}).json()
    fix = [g for g in j["groups"] if g["group"] == "fix"]
    assert fix and fix[0]["tools"][0]["examples"] == FIX_EXAMPLES[lang]
    assert fix[0]["title"]
