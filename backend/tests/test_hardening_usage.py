"""hardening: Sarvam usage metering, quotas, daily budget, circuit breaker, rate limits, admin report.
No network: `httpx.post` inside app.sarvam is replaced, so the real metering / guard code runs."""
import io
import json
import wave

import pytest

from app import db, demo_reset, identity, sarvam, usage, usage_text

LANGS = ["hi-IN", "bn-IN", "od-IN", "ta-IN", "te-IN", "kn-IN", "ml-IN", "en-IN"]


class FakeResp:
    def __init__(self, status=200, body=None):
        self.status_code = status
        self._body = body if body is not None else {}
        self.text = json.dumps(self._body)

    def json(self):
        return self._body


BODIES = {
    "/speech-to-text": {"transcript": "aaj 8 ghante kaam kiya 400 mile", "language_code": "hi-IN"},
    "/text-to-speech": {"audios": ["QVVESU8="]},
    "/translate": {"translated_text": "namaste"},
    "/v1/chat/completions": {"choices": [{"message": {"content": "{}"}}], "usage": {"total_tokens": 42}},
}


@pytest.fixture()
def net(monkeypatch):
    """Key 'set' and the HTTP layer faked. net.status can be changed mid-test; net.calls counts requests."""
    monkeypatch.setenv("SARVAM_API_KEY", "test-key-123")

    class N:
        status = 200
        calls = []

    n = N()
    n.calls = []

    def post(url, **kw):
        path = url.replace(sarvam.BASE_URL, "")
        n.calls.append(path)
        if n.status != 200:
            return FakeResp(n.status, {"error": {"message": "No credits available"}})
        return FakeResp(200, BODIES[path])
    monkeypatch.setattr(sarvam.httpx, "post", post)
    return n


@pytest.fixture()
def clock(monkeypatch):
    t = {"now": 1_800_000_000.0}
    monkeypatch.setattr(usage, "_now", lambda: t["now"])
    return t


def wav_bytes(seconds=1):
    b = io.BytesIO()
    with wave.open(b, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(16000)
        w.writeframes(b"\x00\x00" * 16000 * seconds)
    return b.getvalue()


def new_worker(client, lang="hi-IN"):
    return client.post("/api/workers", json={"name": "Quota Test", "language": lang, "city": "Bengaluru"}).json()


def token(conn, wid):
    return identity.create_session(conn, "worker", wid)["token"]


def usage_rows(conn, wid=None):
    q = "SELECT kind, worker_id, calls, units FROM sarvam_usage WHERE day=?"
    args = [usage.today()]
    if wid is not None:
        q += " AND worker_id=?"
        args.append(wid)
    return {(r["kind"], r["worker_id"]): (r["calls"], r["units"]) for r in conn.execute(q, args).fetchall()}


# ------------------------------------------------------------------ metering

def test_usage_recorded_for_every_call_kind(net, conn):
    usage.set_worker(7)
    try:
        sarvam.stt(b"\x00" * 64000, "a.wav", "audio/wav", "hi-IN")
        sarvam.tts("namaste", "hi-IN")
        sarvam.chat([{"role": "user", "content": "hi"}])
        sarvam.translate("hello", "en-IN", "hi-IN")
    finally:
        usage.set_worker(None)
    rows = usage_rows(conn, 7)
    assert rows[("stt", 7)] == (1, 2)           # 64000 bytes of 16 kHz mono = 2 s
    assert rows[("tts", 7)] == (1, 7)           # characters
    assert rows[("chat", 7)] == (1, 42)         # tokens when Sarvam reports them
    assert rows[("translate", 7)] == (1, 5)
    usage.record("stt", None)                   # no worker -> worker_id 0
    assert usage_rows(conn, 0)[("stt", 0)][0] == 1


def test_usage_attributed_to_worker_through_the_api(client, conn, net):
    w = new_worker(client)
    r = client.post("/api/transcribe", files={"audio": ("a.wav", wav_bytes(), "audio/wav")},
                    data={"language": "hi-IN", "worker_id": str(w["id"])})
    assert r.status_code == 200, r.text
    assert usage_rows(conn, w["id"])[("stt", w["id"])][0] == 1


# ------------------------------------------------------------------ quotas

def test_stt_quota_blocks_transcribe_in_worker_language(client, conn, net, monkeypatch):
    monkeypatch.setenv("VOICE_TURNS_PER_WORKER_DAY", "2")
    w = new_worker(client, "ta-IN")
    send = lambda: client.post("/api/transcribe", files={"audio": ("a.wav", wav_bytes(), "audio/wav")},
                               data={"language": "ta-IN", "worker_id": str(w["id"])})
    assert send().status_code == 200 and send().status_code == 200
    r = send()
    assert r.status_code == 429
    j = r.json()
    assert j["error"] == "voice_limited" and j["reason"] == "quota_stt" and j["message"] == usage_text.LIMIT["ta-IN"]
    assert net.calls.count("/speech-to-text") == 2          # the third never reached Sarvam


def test_limit_messages_in_all_languages():
    for lang in LANGS:
        assert usage_text.LIMIT[lang] and usage_text.RESTING[lang] and usage_text.RATE[lang]
    assert usage_text.LIMIT["en-IN"].startswith("Voice limit reached for today")


def test_voice_agent_quota_reply_and_no_sarvam_call(client, net, monkeypatch):
    monkeypatch.setenv("VOICE_TURNS_PER_WORKER_DAY", "0")
    w = new_worker(client, "bn-IN")
    r = client.post("/api/agent/turn", files={"audio": ("a.wav", wav_bytes(), "audio/wav")},
                    data={"worker_id": str(w["id"]), "language": "bn-IN", "speak": "false"})
    assert r.status_code == 200, r.text
    j = r.json()
    assert j["error"] == "voice_limited" and j["reply_text"] == usage_text.LIMIT["bn-IN"]
    assert net.calls == []


def test_tts_quota_falls_back_to_browser_speech(client, conn, net, monkeypatch):
    monkeypatch.setenv("TTS_CHARS_PER_WORKER_DAY", "5")
    w = new_worker(client)
    h = {"Authorization": "Bearer " + token(conn, w["id"])}
    first = client.post("/api/tts", json={"text": "namaste duniya", "language": "hi-IN"}, headers=h).json()
    assert first["audio_base64"]                           # first call allowed (14 chars used)
    again = client.post("/api/tts", json={"text": "namaste", "language": "hi-IN"}, headers=h).json()
    assert again == {"audio_base64": None, "mime": "audio/wav", "fallback": "browser"}
    assert net.calls.count("/text-to-speech") == 1


def test_extract_quota_falls_back_to_rule_parser(client, net, monkeypatch):
    monkeypatch.setenv("CHAT_CALLS_PER_WORKER_DAY", "0")
    w = new_worker(client)
    r = client.post("/api/extract", json={"worker_id": w["id"], "transcript": "aaj 8 ghante kaam kiya 400 mile",
                                          "language": "hi-IN"})
    assert r.status_code == 200 and r.json()["source"] == "rules"
    assert net.calls == []


def test_whatsapp_voice_note_quota_is_text_only(client, net, monkeypatch):
    import test_whatsapp as tw
    from app import whatsapp
    g = tw.FakeGraph()
    monkeypatch.setattr(whatsapp, "graph", g)
    monkeypatch.setenv("WHATSAPP_TOKEN", "t")
    monkeypatch.setenv("WHATSAPP_PHONE_NUMBER_ID", tw.PHONE_ID)
    monkeypatch.setenv("VOICE_TURNS_PER_WORKER_DAY", "0")
    w = new_worker(client, "te-IN")
    with db.get_conn() as c:
        for p in identity.PURPOSES:
            identity.record_consent(c, w["id"], p, identity.DEFAULT_CONSENT[p], "te-IN", "tap")
        wa = tw.new_wa()
        whatsapp.link_worker(c, wa, w["id"], "te-IN")
    g.media["aud1"] = (wav_bytes(), "audio/ogg")
    tw.post(client, tw.m_audio(wa, "aud1"))
    assert usage_text.LIMIT["te-IN"] in g.texts()
    assert not g.audios() and net.calls == []


# ------------------------------------------------------------------ budget + breaker

def test_global_budget_switches_to_fallback(client, conn, net, monkeypatch):
    monkeypatch.setenv("SARVAM_DAILY_CALL_BUDGET", "2")
    assert usage.voice_flag() == "ok"
    sarvam.tts("a", "hi-IN")
    sarvam.tts("b", "hi-IN")
    with pytest.raises(sarvam.SarvamUnavailable) as e:
        sarvam.tts("c", "hi-IN")
    assert e.value.reason == "over_budget" and len(net.calls) == 2
    assert client.get("/api/health").json()["voice"] == "over_budget"
    assert client.get("/api/platform/info").json()["voice"] == "over_budget"
    w = new_worker(client)                                # the app keeps working through fallbacks
    r = client.post("/api/extract", json={"worker_id": w["id"], "transcript": "aaj 8 ghante kaam", "language": "hi-IN"})
    assert r.status_code == 200 and r.json()["source"] == "rules"
    assert client.post("/api/tts", json={"text": "x", "language": "hi-IN"}).json()["fallback"] == "browser"


def test_402_degrades_then_skips_then_retries_after_expiry(client, conn, net, clock):
    net.status = 402
    with pytest.raises(sarvam.SarvamError) as e:
        sarvam.tts("hello", "hi-IN")
    assert e.value.status == 402 and not isinstance(e.value, sarvam.SarvamUnavailable)
    assert usage.voice_state()["voice"] == "degraded" and usage.voice_state()["reason"] == "no_credits"
    assert client.get("/api/health").json()["voice"] == "degraded"
    n = len(net.calls)
    with pytest.raises(sarvam.SarvamUnavailable):         # skipped immediately: no HTTP at all
        sarvam.chat([{"role": "user", "content": "x"}])
    assert len(net.calls) == n
    r = client.post("/api/transcribe", files={"audio": ("a.wav", wav_bytes(), "audio/wav")}, data={"language": "en-IN"})
    assert r.status_code == 429 and r.json()["message"] == usage_text.RESTING["en-IN"] and len(net.calls) == n
    clock["now"] += 14 * 60
    assert usage.voice_flag() == "degraded"
    clock["now"] += 2 * 60                                  # 16 min later: flag expired
    net.status = 200
    assert usage.voice_flag() == "ok"
    assert sarvam.tts("hello", "hi-IN") and len(net.calls) == n + 1


def test_repeated_5xx_degrade_for_two_minutes(conn, net, clock):
    net.status = 503
    for _ in range(usage.OUTAGE_FAILS):
        assert usage.voice_flag() == "ok"
        with pytest.raises(sarvam.SarvamError):
            sarvam.tts("x", "hi-IN")
    s = usage.voice_state()
    assert s["voice"] == "degraded" and s["reason"] == "outage" and s["until"] - clock["now"] <= 120
    clock["now"] += 121
    assert usage.voice_flag() == "ok"


def test_402_flag_not_shortened_by_outage(conn, clock):
    usage.set_degraded("no_credits", usage.DEGRADE_NO_CREDITS)
    usage.set_degraded("outage", usage.DEGRADE_OUTAGE)
    assert usage.voice_state()["reason"] == "no_credits"


# ------------------------------------------------------------------ rate limits (both DBs)

@pytest.mark.ratelimit
def test_ip_rate_limit_returns_429_json(client, monkeypatch):
    monkeypatch.setenv("RATE_LIMIT_TTS_IP", "3")
    codes = [client.post("/api/tts", json={"text": "x", "language": "ta-IN"}).status_code for _ in range(5)]
    assert codes[:3] == [200, 200, 200] and codes[3:] == [429, 429]
    r = client.post("/api/tts", json={"text": "x", "language": "ta-IN"})
    j = r.json()
    assert j["error"] == "rate_limited" and 1 <= j["retry_after"] <= 60 and j["message"] == usage_text.RATE["ta-IN"]


@pytest.mark.ratelimit
def test_worker_rate_limit(client, monkeypatch):
    monkeypatch.setenv("RATE_LIMIT_EXTRACT_WORKER", "2")
    a, b = new_worker(client), new_worker(client, "kn-IN")
    body = lambda w: {"worker_id": w["id"], "transcript": "aaj 8 ghante kaam", "language": "hi-IN"}
    assert [client.post("/api/extract", json=body(a)).status_code for _ in range(3)] == [200, 200, 429]
    r = client.post("/api/extract", json=body(b))
    assert r.status_code == 200                              # another worker is unaffected
    for _ in range(2):
        r = client.post("/api/extract", json=body(b))
    assert r.status_code == 429 and r.json()["message"] == usage_text.RATE["kn-IN"]


@pytest.mark.ratelimit
def test_register_and_witness_and_agent_limits(client, monkeypatch):
    monkeypatch.setenv("RATE_LIMIT_REGISTER_IP", "2")
    monkeypatch.setenv("RATE_LIMIT_WITNESS_IP", "2")
    monkeypatch.setenv("RATE_LIMIT_AGENT_WORKER", "1")
    reg = lambda: client.post("/api/identity/register", json={"name": "Rate Test", "pin": "2580", "over18": True})
    assert [reg().status_code for _ in range(3)] == [200, 200, 429]
    assert [client.get("/api/witness/doesnotexist").status_code for _ in range(3)] == [404, 404, 429]
    w = new_worker(client)
    turn = lambda: client.post("/api/agent/turn", json={"worker_id": w["id"], "text": "kitna baaki hai", "speak": False})
    assert turn().status_code == 200 and turn().status_code == 429


@pytest.mark.ratelimit
def test_rate_limit_counters_are_atomic_upserts(conn, monkeypatch, clock):
    assert [usage._bump("t:x", 60) for _ in range(3)] == [1, 2, 3]
    clock["now"] += 60
    assert usage._bump("t:x", 60) == 1                       # new window


# ------------------------------------------------------------------ admin report + demo reset

def test_usage_endpoint_report(client, conn, net):
    sarvam.tts("namaste", "hi-IN")
    usage.set_worker(1)
    sarvam.chat([{"role": "user", "content": "x"}])
    usage.set_worker(None)
    j = client.get("/api/platform/usage").json()
    assert j["calls_by_kind"]["tts"]["calls"] == 1 and j["calls_by_kind"]["chat"]["calls"] == 1
    assert j["voice"] == "ok" and j["budget"] == 3000 and j["total_calls"] == 2
    top = j["top_workers"][0]["worker"]
    assert "***" in top and "Ramesh" not in json.dumps(j)    # masked
    usage.set_degraded("no_credits", 900)
    j = client.get("/api/platform/usage").json()
    assert j["credits_exhausted"] and j["voice"] == "degraded"


@pytest.mark.auth
def test_usage_endpoint_is_admin_only(client, conn):
    assert client.get("/api/platform/usage").status_code == 401
    wt = client.post("/api/identity/login", json={"hisaab_id": "HS-1001", "pin": "1234"}).json()["token"]
    assert client.get("/api/platform/usage", headers={"Authorization": f"Bearer {wt}"}).status_code == 401
    org = conn.execute("SELECT id FROM orgs WHERE code='DEMO'").fetchone()["id"]
    h, s = identity.hash_pin("1359")
    conn.insert("INSERT INTO caseworkers (org_id, name, pin_hash, salt, is_admin, created_at) VALUES (?,?,?,?,?,?)",
                (org, "Plain Volunteer 2", h, s, 0, identity.now_iso()))
    vol = client.post("/api/identity/caseworker/login", json={"org_code": "DEMO", "pin": "1359"}).json()["token"]
    assert client.get("/api/platform/usage", headers={"Authorization": f"Bearer {vol}"}).status_code == 403
    adm = client.post("/api/identity/caseworker/login", json={"org_code": "DEMO", "pin": "2468"}).json()["token"]
    r = client.get("/api/platform/usage", headers={"Authorization": f"Bearer {adm}"})
    assert r.status_code == 200 and "calls_by_kind" in r.json()


def test_demo_reset_clears_demo_counters_only(conn):
    demo = identity.worker_by_hisaab_id(conn, identity.DEMO_HISAAB_ID)["id"]
    other = demo + 1000
    usage.record("stt", demo)
    usage.record("tts", demo, 1, 50)
    usage.record("stt", other)
    demo_reset.demo_reset(conn)
    rows = usage_rows(conn)
    assert not [k for k in rows if k[1] == demo]
    assert ("stt", other) in rows
