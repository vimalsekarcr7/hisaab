"""voice-speed: reply text first (turn with speak=false), its voice from /api/agent/tts; pooled Sarvam client."""
import httpx

from app import sarvam
from app.routes import voice_agent as va_routes


def _worker(client):
    return client.post("/api/workers", json={"name": "Speed Tester", "language": "hi-IN", "city": "Pune",
                                             "phone": "9876543210"}).json()


def test_turn_without_voice_has_no_audio_and_tts_endpoint_answers(client):
    w = _worker(client)
    r = client.post("/api/agent/turn", json={"worker_id": w["id"], "language": "hi-IN", "text": "मेरा कितना बाकी है?",
                                              "speak": False}).json()
    assert r["reply_text"] and not r.get("reply_audio_base64")
    assert "tts_ms" not in (r.get("timings") or {})
    t = client.post("/api/agent/tts", json={"worker_id": w["id"], "text": r["reply_text"], "language": "hi-IN"})
    assert t.status_code == 200 and "audio_base64" in t.json()       # None without a key -> browser speech


def test_tts_endpoint_needs_a_worker(client):
    assert client.post("/api/agent/tts", json={"text": "नमस्ते"}).status_code == 422


def test_tts_endpoint_uses_the_cached_speakable_voice(client, monkeypatch):
    w = _worker(client)
    seen = []
    monkeypatch.setattr(va_routes.settings.__class__, "sarvam_key_set", property(lambda self: True), raising=False)
    monkeypatch.setattr(sarvam, "tts", lambda text, lang: seen.append((text, lang)) or "QUJD")
    va_routes._TTS_CACHE.clear()
    for _ in range(2):
        j = client.post("/api/agent/tts", json={"worker_id": w["id"], "text": "400 रुपये मिले", "language": "hi-IN"}).json()
        assert j["audio_base64"] == "QUJD"
    assert len(seen) == 1 and "400" not in seen[0][0]                # spoken as words, and cached


def test_pooled_client_but_test_stubs_still_win(monkeypatch):
    assert sarvam._poster().__self__.__class__ is httpx.Client
    stub = lambda *a, **k: None   # noqa: E731
    monkeypatch.setattr(sarvam.httpx, "post", stub)
    assert sarvam._poster() is stub
