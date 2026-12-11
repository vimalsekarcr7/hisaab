"""Automatic spoken-language detection (Sarvam STT language_code "unknown"), sarvam mocked."""
import pytest

from app import db, langdetect, sarvam, whatsapp

TAMIL = "இன்று எட்டு மணி நேரம் வேலை செய்தேன் நானூறு ரூபாய் கிடைத்தது"
HINGLISH = "aaj 8 ghante kaam kiya, thekedar ne 400 diye"
ENGLISH = "I worked eight hours today and the contractor paid me four hundred"
HINDI = "आज आठ घंटे काम किया ठेकेदार ने चार सौ दिए"


@pytest.fixture()
def stt(monkeypatch):
    monkeypatch.setenv("SARVAM_API_KEY", "test-key-123")
    st = {"calls": [], "res": {"transcript": TAMIL, "language_code": "ta-IN", "language_probability": 0.97}}

    def fake(data, name, mime, language="unknown"):
        st["calls"].append(language)
        return dict(st["res"])
    monkeypatch.setattr(sarvam, "stt", fake)
    monkeypatch.setattr(sarvam, "tts", lambda text, lang: "QVVESU8=")

    def nochat(*a, **k):
        raise sarvam.SarvamError("no llm in tests")
    monkeypatch.setattr(sarvam, "chat", nochat)
    from app.routes import voice_agent as va_route
    va_route._TTS_CACHE.clear()
    yield st
    va_route._TTS_CACHE.clear()   # the fake audio must not leak into other tests via the LRU cache


def set_res(st, text, code, prob):
    st["res"] = {"transcript": text, "language_code": code, "language_probability": prob}


def transcribe(client, ui="hi-IN", auto=True):
    data = {"language": ui}
    if auto is not None:
        data["auto_detect"] = "true" if auto else "false"
    r = client.post("/api/transcribe", data=data, files={"audio": ("a.webm", b"x" * 300, "audio/webm")})
    assert r.status_code == 200, r.text
    return r.json()


# ------------------------------------------------------------------ policy (pure)

def test_policy_uses_detected_supported_language():
    r = langdetect.resolve("hi-IN", "ta-IN", 0.9, TAMIL)
    assert r["language_used"] == "ta-IN" and r["reason"] == "detected"


@pytest.mark.parametrize("code,prob,text", [
    ("ta-IN", 0.4, TAMIL),            # low confidence
    ("mr-IN", 0.95, HINDI),           # unsupported language
    (None, None, TAMIL),              # nothing detected
    ("ta-IN", 0.95, HINDI),           # script contradicts the code
    ("ta-IN", 0.95, "ஆமாம்"),          # one word
])
def test_policy_falls_back_to_ui_language(code, prob, text):
    assert langdetect.resolve("hi-IN", code, prob, text)["language_used"] == "hi-IN"


def test_policy_hinglish_guard():
    # Hinglish detected as English stays Hindi, even when the model is sure
    assert langdetect.resolve("hi-IN", "en-IN", 0.97, HINGLISH)["language_used"] == "hi-IN"
    # unsure English stays Hindi; clear English switches
    assert langdetect.resolve("hi-IN", "en-IN", 0.7, ENGLISH)["language_used"] == "hi-IN"
    assert langdetect.resolve("hi-IN", "en-IN", 0.95, ENGLISH)["language_used"] == "en-IN"
    # an English UI is never moved by an Indic detection with low confidence, but Hindi at 0.9 wins
    assert langdetect.resolve("en-IN", "hi-IN", 0.9, HINDI)["language_used"] == "hi-IN"


def test_policy_off_and_sticky():
    assert langdetect.resolve("hi-IN", "ta-IN", 0.99, TAMIL, enabled=False)["language_used"] == "hi-IN"
    assert langdetect.resolve("hi-IN", "ta-IN", 0.99, "ஆமாம்", sticky="ta-IN")["language_used"] == "ta-IN"


# ------------------------------------------------------------------ /api/transcribe

def test_transcribe_detects_and_reports_both_languages(client, stt):
    out = transcribe(client, "hi-IN", auto=True)
    assert stt["calls"] == ["unknown"]
    assert out["transcript"] == TAMIL and out["language_code"] == "ta-IN" and out["language_used"] == "ta-IN"
    assert out["language_probability"] == 0.97


def test_transcribe_low_confidence_and_unsupported_use_ui_language(client, stt):
    set_res(stt, TAMIL, "ta-IN", 0.3)
    assert transcribe(client)["language_used"] == "hi-IN"
    set_res(stt, HINDI, "mr-IN", 0.99)
    out = transcribe(client)
    assert out["language_code"] == "mr-IN" and out["language_used"] == "hi-IN"


def test_transcribe_hinglish_stays_hindi(client, stt):
    set_res(stt, HINGLISH, "en-IN", 0.96)
    out = transcribe(client)
    assert out["language_code"] == "en-IN" and out["language_used"] == "hi-IN"
    set_res(stt, ENGLISH, "en-IN", 0.96)
    assert transcribe(client)["language_used"] == "en-IN"


def test_transcribe_setting_off_keeps_old_behaviour(client, stt):
    out = transcribe(client, "hi-IN", auto=False)
    assert stt["calls"] == ["hi-IN"]                       # hinted with the UI language, as before
    assert out["language_used"] == "hi-IN"
    out = transcribe(client, "hi-IN", auto=None)           # old clients send no flag at all
    assert stt["calls"][-1] == "hi-IN" and out["language_used"] == "hi-IN"


def test_extract_uses_the_detected_language_for_readback(client, conn, stt):
    wid = db.get_worker(conn, 1)["id"]
    r = client.post("/api/extract", json={"worker_id": wid, "transcript": "aaj 8 ghante kaam kiya 400 mile",
                                          "language": "ta-IN"})
    assert r.status_code == 200
    assert any("஀" <= c <= "௿" for c in r.json()["confirmation_text"])   # Tamil script read-back


# ------------------------------------------------------------------ voice agent

def agent(client, wid, auto, ui="hi-IN"):
    data = {"worker_id": str(wid), "language": ui}
    if auto is not None:
        data["auto_detect"] = "true" if auto else "false"
    r = client.post("/api/agent/turn", data=data, files={"audio": ("a.webm", b"x" * 300, "audio/webm")})
    assert r.status_code == 200, r.text
    return r.json()


def test_agent_turn_replies_in_detected_language(client, conn, stt):
    wid = db.get_worker(conn, 1)["id"]
    out = agent(client, wid, True)
    assert stt["calls"] == ["unknown"]
    assert out["detected_language"] == "ta-IN" and out["language_used"] == "ta-IN" and out["reply_lang"] == "ta-IN"
    assert out["transcript"] == TAMIL


def test_agent_turn_fallbacks_and_off(client, conn, stt):
    wid = db.get_worker(conn, 1)["id"]
    set_res(stt, HINGLISH, "en-IN", 0.95)
    out = agent(client, wid, True)
    assert out["detected_language"] == "en-IN" and out["reply_lang"] == "hi-IN" == out["language_used"]
    set_res(stt, TAMIL, "ta-IN", 0.97)
    out = agent(client, wid, False)                        # OFF: hinted with the UI language, no switching
    assert stt["calls"][-1] == "hi-IN" and out["reply_lang"] == "hi-IN" and out["language_used"] == "hi-IN"


# ------------------------------------------------------------------ WhatsApp voice notes

@pytest.fixture()
def wa(monkeypatch, stt):
    seen = {}
    monkeypatch.setattr(whatsapp.graph, "download", lambda mid: (b"x" * 300, "audio/ogg"))
    monkeypatch.setattr(whatsapp, "_agent", lambda conn, wa_id, st, worker, lang, text=None, intent=None:
                        seen.update(lang=lang, text=text))
    monkeypatch.setattr(whatsapp, "send_text", lambda *a, **k: seen.setdefault("sent", []).append(a))
    return seen


def test_whatsapp_voice_note_uses_detected_language(conn, stt, wa):
    w = db.get_worker(conn, 1)
    whatsapp._on_audio(conn, "919800000001", {}, w, "hi-IN", {"audio": {"id": "m1", "mime_type": "audio/ogg"}})
    assert stt["calls"] == ["unknown"] and wa["lang"] == "ta-IN"
    set_res(stt, HINGLISH, "en-IN", 0.95)
    whatsapp._on_audio(conn, "919800000001", {}, w, "hi-IN", {"audio": {"id": "m2", "mime_type": "audio/ogg"}})
    assert wa["lang"] == "hi-IN"                           # Hinglish guard


def test_whatsapp_detection_can_be_switched_off(conn, stt, wa, monkeypatch):
    monkeypatch.setenv("LANG_DETECT", "false")
    w = db.get_worker(conn, 1)
    whatsapp._on_audio(conn, "919800000001", {}, w, "hi-IN", {"audio": {"id": "m1", "mime_type": "audio/ogg"}})
    assert stt["calls"] == ["hi-IN"] and wa["lang"] == "hi-IN"
