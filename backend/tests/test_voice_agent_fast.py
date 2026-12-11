"""Voice agent: the fast conversational model is used on the voice path (sarvam mocked)."""
import json

import pytest

from app import sarvam


@pytest.fixture()
def worker(client):
    return client.post("/api/workers", json={"name": "Fast Test", "language": "hi-IN", "city": "Bengaluru"}).json()


def turn(client, worker, text, sid=None):
    body = {"worker_id": worker["id"], "language": "hi-IN", "text": text}
    if sid:
        body["session_id"] = sid
    r = client.post("/api/agent/turn", json=body)
    assert r.status_code == 200, r.text
    return r.json()


def test_chat_override_selects_model(monkeypatch):
    seen = []
    monkeypatch.setenv("SARVAM_API_KEY", "k")
    monkeypatch.setattr(sarvam, "_post", lambda path, **kw: (seen.append(kw["json"]) or
                                                             {"choices": [{"message": {"content": "x"}}]}))
    sarvam.chat([{"role": "user", "content": "a"}])
    with sarvam.chat_override(model="fast-model", reasoning="off"):
        sarvam.chat([{"role": "user", "content": "a"}])
    sarvam.chat([{"role": "user", "content": "a"}])
    assert seen[0]["model"] == "sarvam-105b" and seen[0].get("reasoning_effort") == "low"
    assert seen[1]["model"] == "fast-model" and "reasoning_effort" not in seen[1]
    assert seen[2]["model"] == "sarvam-105b"


def test_voice_log_extracts_with_fast_model_and_drops_lone_start_time(client, worker, monkeypatch):
    monkeypatch.setenv("SARVAM_API_KEY", "test-key-123")
    monkeypatch.setattr(sarvam, "tts", lambda text, lang: None)
    overrides = []

    def chat(messages, max_tokens=700, temperature=0.1, model=None, reasoning=None):
        overrides.append(sarvam._chat_override.get())
        return json.dumps({"work_date": None, "site": "Whitefield", "contractor": "Suresh",
                           "start_time": "08:00", "hours": 8, "amount_paid": 400})

    monkeypatch.setattr(sarvam, "chat", chat)
    r = turn(client, worker, "aaj Whitefield site pe 8 ghante kaam kiya, Suresh ne 400 diye")
    assert r["state"] == "confirm" and overrides[0]["model"] == "sarvam-105b-conversations"
    d = r["pending"]["args"]["draft"]
    assert d["start_time"] is None and d["hours"] == 8 and d["contractor"] == "Suresh"
