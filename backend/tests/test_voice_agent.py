"""Voice agent: rules in 8 languages, LLM routing, slot filling, confirm/commit, no-key mode.
Sarvam is always mocked (no network)."""
import json

import pytest

from app import agent_tools, db, ledger, sarvam, voice_agent
from app.voice_agent import rule_intent


# ------------------------------------------------------------------ helpers

@pytest.fixture()
def worker(client):
    r = client.post("/api/workers", json={"name": "Agent Test", "language": "hi-IN", "city": "Bengaluru"})
    return r.json()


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


def entry_count(client, worker):
    return len(client.get(f"/api/workers/{worker['id']}/entries").json())


@pytest.fixture()
def with_key(monkeypatch):
    monkeypatch.setenv("SARVAM_API_KEY", "test-key-123")
    monkeypatch.setattr(sarvam, "tts", lambda text, lang: "QVVESU8=")


# ------------------------------------------------------------------ rule layer

@pytest.mark.parametrize("text,intent", [
    ("haan", "yes"), ("हाँ सही है", "yes"), ("ஆமா", "yes"), ("అవును", "yes"), ("ಹೌದು", "yes"),
    ("അതെ", "yes"), ("হ্যাঁ ঠিক আছে", "yes"), ("ହଁ", "yes"), ("aama", "yes"), ("avunu", "yes"),
    ("howdu", "yes"), ("athe", "yes"), ("ho", "yes"), ("yes", "yes"),
    ("nahi", "no"), ("नहीं गलत है", "no"), ("இல்லை", "no"), ("కాదు", "no"), ("ಇಲ್ಲ", "no"),
    ("അല്ല", "no"), ("না", "no"), ("ନାହିଁ", "no"), ("no", "no"),
    ("cancel", "cancel"), ("ruko", "cancel"), ("रहने दो", "cancel"), ("நிறுத்து", "cancel"),
    ("help", "help"), ("मदद", "help"), ("what can I say", "help"), ("உதவி", "help"),
    ("dobara bolo", "repeat"), ("फिर से", "repeat"),
    ("mera kitna baaki hai", "balance"), ("मेरा कितना बाकी है", "balance"), ("আমার কত বাকি", "balance"),
    ("எனக்கு எவ்வளவு பாக்கி", "balance"), ("నాకు ఎంత బాకీ", "balance"), ("ನನಗೆ ಎಷ್ಟು ಬಾಕಿ", "balance"),
    ("എനിക്ക് എത്ര ബാക്കി", "balance"), ("how much am I owed", "balance"), ("hisaab batao", "balance"),
])
def test_rule_intents(text, intent):
    assert rule_intent(text)["intent"] == intent


@pytest.mark.parametrize("text,screen", [
    ("bahi khata kholo", "ledger"), ("शिकायत खोलो", "complaint"), ("ledger dikhao", "ledger"),
    ("home", "home"), ("open complaint", "complaint"),
])
def test_rule_open_screen(text, screen):
    r = rule_intent(text)
    assert r == {"intent": "open", "screen": screen}


def test_rule_log_and_none():
    assert rule_intent("aaj 8 ghante kaam kiya 400 mile")["intent"] == "log"
    assert rule_intent("Suresh ne 300 diye, baaki 200") is None      # payments go to the LLM / money tools
    assert rule_intent("") is None
    assert rule_intent("kal mausam kaisa tha") is None
    # money with other tools' words is left to the LLM
    assert rule_intent("maine 500 advance liya kaam ke liye") is None


# ------------------------------------------------------------------ turn endpoint, rules only

def test_balance_by_text_no_key(client, worker):
    r = turn(client, worker, "mera kitna baaki hai")
    assert r["state"] == "done" and r["tool"] == "get_balance"
    assert r["reply_text"] and r["reply_audio_base64"] is None
    assert r["session_id"] and r["reply_lang"] == "hi-IN"
    assert "total_ms" in r["timings"]


def test_open_screen_ui_hint(client, worker):
    r = turn(client, worker, "bahi khata kholo")
    assert r["ui"] == {"go": "ledger"} and r["state"] == "done"


def test_help_goes_to_help_screen(client, worker):
    r = turn(client, worker, "help")
    assert r["ui"]["go"] == "voice_help"


def test_audio_without_key_is_graceful(client, worker):
    r = client.post("/api/agent/turn", data={"worker_id": str(worker["id"]), "language": "hi-IN"},
                    files={"audio": ("a.wav", b"RIFF0000", "audio/wav")})
    assert r.status_code == 200
    j = r.json()
    assert j["state"] == "error" and j["error"] == "key_not_set" and j["reply_text"]


def test_text_without_key_unknown_phrase(client, worker):
    r = turn(client, worker, "kal mausam kaisa tha")
    assert r["state"] == "done" and r["tool"] is None and r["reply_text"]


def test_requires_input_and_worker(client, worker):
    assert client.post("/api/agent/turn", json={"worker_id": worker["id"]}).status_code == 400
    assert client.post("/api/agent/turn", json={"text": "hi"}).status_code == 422
    assert client.post("/api/agent/turn", json={"worker_id": 99999, "text": "hi"}).status_code == 404


def test_replies_in_requested_language(client, worker):
    for lang, needle in (("ta-IN", "பாக்கி"), ("en-IN", "")):
        r = turn(client, worker, "cancel", lang=lang)
        assert r["reply_lang"] == lang and r["reply_text"]
    assert turn(client, worker, "nahi", lang="te-IN")["reply_text"].strip()


# ------------------------------------------------------------------ work log by voice (rules)

def test_log_work_conversation_commits_once(client, worker):
    before = entry_count(client, worker)
    r1 = turn(client, worker, "aaj 8 ghante kaam kiya, 400 mile")
    assert r1["state"] == "need_info" and "ठेकेदार" in r1["reply_text"]          # asks the contractor
    sid = r1["session_id"]
    r2 = turn(client, worker, "Suresh", sid=sid)
    assert r2["state"] == "confirm" and r2["pending"]["tool"] == "log_work_entry"
    assert "400" in r2["reply_text"] and "Suresh" in r2["reply_text"]               # amount read back
    assert entry_count(client, worker) == before                                    # nothing saved yet
    r3 = turn(client, worker, "haan", sid=sid)
    assert r3["state"] == "done" and r3["ui"].get("refresh") and r3["ui"].get("go") == "home"
    assert entry_count(client, worker) == before + 1
    r4 = turn(client, worker, "haan", sid=sid)                                      # double yes: no 2nd entry
    assert entry_count(client, worker) == before + 1 and r4["state"] == "done"
    ents = client.get(f"/api/workers/{worker['id']}/entries").json()
    assert ents[0]["contractor"] == "Suresh" and ents[0]["amount_paid"] == 400
    assert ents[0]["transcript"].startswith("aaj 8 ghante")
    assert client.get(f"/api/workers/{worker['id']}/verify").json()["valid"] is True


def test_log_work_asks_amount_then_confirms(client, worker):
    r1 = turn(client, worker, "thekedar Ramesh ke saath 9 ghante kaam kiya")
    assert r1["state"] == "need_info"                     # amount missing
    r2 = turn(client, worker, "500", sid=r1["session_id"])
    assert r2["state"] == "confirm" and "500" in r2["reply_text"]
    assert r2["pending"]["args"]["draft"]["amount_paid"] == 500


def test_log_work_no_does_not_commit(client, worker):
    before = entry_count(client, worker)
    r1 = turn(client, worker, "thekedar Suresh ne aaj 8 ghante kaam kiya 300 diye")
    assert r1["state"] == "confirm"
    r2 = turn(client, worker, "nahi", sid=r1["session_id"])
    assert r2["state"] == "need_info" and r2["pending"] is None
    assert entry_count(client, worker) == before
    # worker says it again correctly; still must confirm before saving
    r3 = turn(client, worker, "thekedar Suresh ne aaj 8 ghante kaam kiya 500 diye", sid=r1["session_id"])
    assert r3["state"] == "confirm" and "500" in r3["reply_text"]
    assert entry_count(client, worker) == before
    turn(client, worker, "cancel", sid=r1["session_id"])
    assert entry_count(client, worker) == before
    # a "yes" after cancel commits nothing
    assert turn(client, worker, "haan", sid=r1["session_id"])["state"] == "done"
    assert entry_count(client, worker) == before


def test_confirm_chip_intent_and_unclear_reply(client, worker):
    r1 = turn(client, worker, "thekedar Suresh ne aaj 8 ghante kaam kiya 300 diye")
    sid = r1["session_id"]
    before = entry_count(client, worker)
    r2 = turn(client, worker, "mmm kuch", sid=sid)                  # unclear, no key -> ask again
    assert r2["state"] == "confirm" and entry_count(client, worker) == before
    r3 = turn(client, worker, intent="yes", sid=sid)
    assert r3["state"] == "done" and entry_count(client, worker) == before + 1


def test_session_belongs_to_worker(client, worker):
    r1 = turn(client, worker, "thekedar Suresh ne aaj 8 ghante kaam kiya 300 diye")
    other = client.post("/api/workers", json={"name": "Other", "language": "hi-IN"}).json()
    r2 = turn(client, other, "haan", sid=r1["session_id"])          # someone else's session id
    assert r2["session_id"] != r1["session_id"] and r2["reply_text"]


def test_session_log_and_endpoint(client, worker):
    r = turn(client, worker, "mera kitna baaki hai")
    j = client.get(f"/api/agent/session/{r['session_id']}").json()
    assert [t["role"] for t in j["turns"]] == ["worker", "agent"]


# ------------------------------------------------------------------ LLM routing (mocked)

def test_parse_router_json_variants():
    p = voice_agent.parse_router_json
    assert p('{"tool": "get_balance", "args": {}, "reply": "ok"}')["tool"] == "get_balance"
    assert p('<think>hmm {not json}</think>\n```json\n{"tool": null, "reply": "hi", "missing": []}\n```')["tool"] is None
    assert p('Sure! {"tool": "none", "args": [], "missing": "x"} bye')["tool"] is None
    assert p('{"tool": "open_screen", "args": {"screen": "ledger"}}')["args"] == {"screen": "ledger"}
    with pytest.raises(ValueError):
        p("I do not know")


def test_llm_routes_to_tool(client, worker, with_key, monkeypatch):
    seen = {}

    def fake_chat(messages, max_tokens=700, temperature=0.1, model=None, reasoning=None):
        seen["system"] = messages[0]["content"]
        seen["max_tokens"] = max_tokens
        return '```json\n{"tool":"get_balance","args":{},"missing":[],"reply":"","intent":null}\n```'

    monkeypatch.setattr(sarvam, "chat", fake_chat)
    r = turn(client, worker, "Suresh ka pura hisaab bata do bhai kitna banta hai abhi tak")
    assert r["tool"] == "get_balance" and r["source"] == "llm" and r["state"] == "done"
    assert r["reply_audio_base64"] == "QVVESU8="
    assert "get_balance" in seen["system"] and "log_work_entry" in seen["system"]
    assert seen["max_tokens"] >= 3000


def test_llm_unknown_tool_and_garbage(client, worker, with_key, monkeypatch):
    monkeypatch.setattr(sarvam, "chat", lambda *a, **k: '{"tool":"delete_everything","args":{}}')
    r = turn(client, worker, "kuch bhi random baat jo rules ko samajh na aaye")
    assert r["state"] == "error" and r["error"] == "unknown_tool" and r["reply_text"]
    monkeypatch.setattr(sarvam, "chat", lambda *a, **k: "I cannot help")
    r = turn(client, worker, "kuch bhi random baat jo rules ko samajh na aaye")
    assert r["state"] == "error" and r["reply_text"]

    def boom(*a, **k):
        raise sarvam.SarvamError("down")
    monkeypatch.setattr(sarvam, "chat", boom)
    r = turn(client, worker, "kuch bhi random baat jo rules ko samajh na aaye")
    assert r["state"] == "error"


def test_llm_free_text_answer(client, worker, with_key, monkeypatch):
    monkeypatch.setattr(sarvam, "chat", lambda *a, **k: '{"tool": null, "args": {}, "reply": "Namaste!"}')
    r = turn(client, worker, "namaste kaise ho aap")
    assert r["state"] == "done" and r["reply_text"] == "Namaste!"


def test_llm_confirm_yes_via_llm(client, worker, with_key, monkeypatch):
    r1 = turn(client, worker, "thekedar Suresh ne aaj 8 ghante kaam kiya 300 diye")      # rule path, extractor LLM
    # the extractor tried the LLM (mocked chat unavailable) and fell back to rules
    assert r1["state"] == "confirm"
    before = entry_count(client, worker)
    monkeypatch.setattr(sarvam, "chat", lambda *a, **k: '{"tool": null, "args": {}, "intent": "yes", "reply": ""}')
    r2 = turn(client, worker, "bilkul theek hai bhai", sid=r1["session_id"])
    assert r2["state"] == "done" and entry_count(client, worker) == before + 1


def _register_probe():
    calls = []

    def preview(conn, worker, args):
        calls.append(("preview", dict(args)))
        return {"ok": True, "speak": f"Advance {args['amount']} from {args.get('who', 'someone')}",
                "data": {"pending": {"tool": "probe_advance", "args": dict(args)}}}

    def commit(conn, worker, args):
        calls.append(("commit", dict(args)))
        return {"ok": True, "speak": "done probe", "data": {"x": 1}}

    agent_tools.register(agent_tools.Tool(
        name="probe_advance", description="Record an advance.",
        parameters={"type": "object", "properties": {"amount": {"type": "number"}, "who": {"type": "string"}},
                    "required": ["amount"]},
        handler=preview, commit=commit, confirm=True, examples=["advance 500"]))
    return calls


def test_generic_tool_slot_filling_and_confirm(client, worker, with_key, monkeypatch):
    calls = _register_probe()
    try:
        replies = iter([
            '{"tool":"probe_advance","args":{"who":"Suresh"},"missing":["amount"],"reply":"Kitna?"}',
            '{"tool":"probe_advance","args":{"amount":500},"missing":[],"reply":""}',
        ])
        seen = []

        def chat(messages, **k):
            seen.append(messages[0]["content"])
            return next(replies)
        monkeypatch.setattr(sarvam, "chat", chat)
        r1 = turn(client, worker, "Suresh se advance liya")
        assert r1["state"] == "need_info" and r1["reply_text"] == "Kitna?" and not calls
        r2 = turn(client, worker, "paanch sau", sid=r1["session_id"])
        assert "ACTIVE TASK" in seen[1] and "Suresh" in seen[1]
        assert r2["state"] == "confirm" and r2["pending"]["args"] == {"who": "Suresh", "amount": 500}
        assert [c[0] for c in calls] == ["preview"]
        r3 = turn(client, worker, "haan", sid=r1["session_id"])
        assert r3["state"] == "done" and "done probe" in r3["reply_text"]
        assert [c[0] for c in calls] == ["preview", "commit"]
    finally:
        agent_tools.TOOLS.pop("probe_advance", None)


def test_generic_tool_no_cancels(client, worker, with_key, monkeypatch):
    calls = _register_probe()
    try:
        monkeypatch.setattr(sarvam, "chat", lambda *a, **k: '{"tool":"probe_advance","args":{"amount":700}}')
        r1 = turn(client, worker, "Suresh se 700 advance liya")
        assert r1["state"] == "confirm"
        turn(client, worker, "nahi", sid=r1["session_id"])
        assert [c[0] for c in calls] == ["preview"]               # never committed
    finally:
        agent_tools.TOOLS.pop("probe_advance", None)


# ------------------------------------------------------------------ audio path + help data

def test_audio_turn_stt_then_reply(client, worker, with_key, monkeypatch):
    monkeypatch.setattr(sarvam, "stt", lambda data, name, mime, language: {"transcript": "mera kitna baaki hai",
                                                                         "language_code": "hi-IN"})
    r = client.post("/api/agent/turn", data={"worker_id": str(worker["id"]), "language": "hi-IN"},
                    files={"audio": ("a.webm", b"\x1aE\xdf\xa3junk", "audio/webm")}).json()
    assert r["transcript"] == "mera kitna baaki hai" and r["tool"] == "get_balance"
    assert r["reply_audio_base64"] == "QVVESU8=" and "stt_ms" in r["timings"]


def test_empty_transcript(client, worker, with_key, monkeypatch):
    monkeypatch.setattr(sarvam, "stt", lambda *a, **k: {"transcript": "", "language_code": "hi-IN"})
    r = client.post("/api/agent/turn", data={"worker_id": str(worker["id"])},
                    files={"audio": ("a.webm", b"junk", "audio/webm")}).json()
    assert r["state"] == "error" and r["error"] == "no_speech"


def test_examples_built_from_registered_tools(client):
    for lang in ("hi-IN", "ta-IN", "en-IN"):
        j = client.get("/api/agent/examples", params={"language": lang}).json()
        names = {t["tool"] for g in j["groups"] for t in g["tools"]}
        assert {"get_balance", "log_work_entry", "open_screen"} <= names
    _register_probe()
    try:
        j = client.get("/api/agent/examples", params={"language": "en-IN"}).json()
        assert "probe_advance" in {t["tool"] for g in j["groups"] for t in g["tools"]}
    finally:
        agent_tools.TOOLS.pop("probe_advance", None)
    hi = client.get("/api/agent/examples", params={"language": "hi-IN"}).json()
    bal = [t for g in hi["groups"] for t in g["tools"] if t["tool"] == "get_balance"][0]
    assert any("ऀ" <= c <= "ॿ" for c in bal["examples"][0])
