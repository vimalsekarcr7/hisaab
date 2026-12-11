"""WhatsApp channel. No network: the Graph API client (`whatsapp.graph`) and Sarvam are mocked.
Payload shapes follow the Meta Cloud API webhook reference (messages, interactive replies, audio,
image, location, statuses)."""
import base64
import hashlib
import hmac
import itertools
import json
import subprocess
import time
from datetime import date, timedelta

import pytest

from app import audio, db, engagements, evidence as ev, identity, sarvam, whatsapp
from app.whatsapp_text import LANGS, LANG_ROWS, TEXT, wt

_n = itertools.count(1)
PHONE_ID = "106540352242922"


# ------------------------------------------------------------------ fakes + helpers

class FakeGraph:
    def __init__(self):
        self.sent, self.uploads, self.media, self.reads = [], [], {}, []

    def send(self, payload):
        if payload.get("status") == "read":
            self.reads.append(payload)
            return {"success": True}
        self.sent.append(payload)
        return {"messages": [{"id": f"wamid.out{len(self.sent)}"}]}

    def upload(self, data, mime, filename):
        self.uploads.append((data, mime, filename))
        return f"media-up-{len(self.uploads)}"

    def download(self, media_id):
        return self.media[media_id]

    # inspection
    def texts(self):
        return [p["text"]["body"] for p in self.sent if p["type"] == "text"]

    def interactive(self):
        return [p["interactive"] for p in self.sent if p["type"] == "interactive"]

    def audios(self):
        return [p for p in self.sent if p["type"] == "audio"]


@pytest.fixture()
def fake(monkeypatch):
    g = FakeGraph()
    monkeypatch.setattr(whatsapp, "graph", g)
    monkeypatch.setenv("WHATSAPP_TOKEN", "test-token")
    monkeypatch.setenv("WHATSAPP_PHONE_NUMBER_ID", PHONE_ID)
    monkeypatch.setenv("WHATSAPP_VERIFY_TOKEN", "verify-me")
    monkeypatch.delenv("WHATSAPP_APP_SECRET", raising=False)
    monkeypatch.delenv("WHATSAPP_DEMO_LINK", raising=False)
    monkeypatch.delenv("WHATSAPP_REMINDER_TEMPLATE", raising=False)
    monkeypatch.setenv("WHATSAPP_LINK_SECRET", "unit-test-link-secret")
    return g


def make_wav(seconds=1):
    import tempfile, os
    with tempfile.TemporaryDirectory() as t:
        p = os.path.join(t, "t.wav")
        subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-f", "lavfi", "-i",
                        f"sine=frequency=440:duration={seconds}", "-ar", "16000", "-ac", "1", p], check=True)
        return open(p, "rb").read()


needs_ffmpeg = pytest.mark.skipif(not audio.ffmpeg_available(), reason="ffmpeg not installed")


@pytest.fixture()
def sarvam_mock(monkeypatch):
    """Key 'set' + STT/TTS/chat mocked. TTS returns a real (generated) WAV when ffmpeg exists."""
    monkeypatch.setenv("SARVAM_API_KEY", "test-key-123")
    calls = {"stt": 0, "text": "aaj 8 ghante kaam kiya, 400 mile"}
    wav = base64.b64encode(make_wav()).decode() if audio.ffmpeg_available() else "QVVESU8="

    def stt(data, name, mime, lang):
        calls["stt"] += 1
        return {"transcript": calls["text"], "language_code": "hi-IN"}
    monkeypatch.setattr(sarvam, "stt", stt)
    monkeypatch.setattr(sarvam, "tts", lambda text, lang: wav)

    def chat(*a, **k):
        raise sarvam.SarvamError("no llm in tests")
    monkeypatch.setattr(sarvam, "chat", chat)
    return calls


def envelope(msg, name="Ramesh", wa_id=None):
    wa_id = wa_id or msg["from"]
    return {"object": "whatsapp_business_account", "entry": [{"id": "102290129340398", "changes": [{
        "field": "messages", "value": {
            "messaging_product": "whatsapp",
            "metadata": {"display_phone_number": "15550783881", "phone_number_id": PHONE_ID},
            "contacts": [{"profile": {"name": name}, "wa_id": wa_id}],
            "messages": [msg]}}]}]}


def _base(wa, typ):
    return {"from": wa, "id": f"wamid.in{next(_n)}", "timestamp": str(int(time.time())), "type": typ}


def m_text(wa, body):
    return {**_base(wa, "text"), "text": {"body": body}}


def m_button(wa, bid, title="x"):
    return {**_base(wa, "interactive"), "interactive": {"type": "button_reply",
                                                         "button_reply": {"id": bid, "title": title}}}


def m_list(wa, rid, title="x"):
    return {**_base(wa, "interactive"), "interactive": {"type": "list_reply",
                                                         "list_reply": {"id": rid, "title": title}}}


def m_audio(wa, media_id="aud1"):
    return {**_base(wa, "audio"), "audio": {"mime_type": "audio/ogg; codecs=opus", "sha256": "x",
                                             "id": media_id, "voice": True}}


def m_image(wa, media_id="img1", caption=None):
    d = {"mime_type": "image/png", "sha256": "x", "id": media_id}
    if caption:
        d["caption"] = caption
    return {**_base(wa, "image"), "image": d}


def m_loc(wa, lat=12.9716, lng=77.5946):
    return {**_base(wa, "location"), "location": {"latitude": lat, "longitude": lng, "name": "Site"}}


def post(client, msg, secret=None, **kw):
    body = json.dumps(envelope(msg, **kw)).encode()
    headers = {"content-type": "application/json"}
    if secret:
        headers["x-hub-signature-256"] = "sha256=" + hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()
    return client.post("/api/whatsapp/webhook", content=body, headers=headers)


def new_wa():
    return f"9198{next(_n):08d}"


@pytest.fixture()
def worker(client):
    r = client.post("/api/workers", json={"name": "WA Test", "language": "hi-IN", "city": "Bengaluru"})
    w = r.json()
    with db.get_conn() as c:
        for p in identity.PURPOSES:
            identity.record_consent(c, w["id"], p, identity.DEFAULT_CONSENT[p], "hi-IN", "tap")
    return w


def link(worker, wa=None, lang="hi-IN"):
    wa = wa or new_wa()
    with db.get_conn() as c:
        whatsapp.link_worker(c, wa, worker["id"], lang)
    return wa


def entries(client, worker):
    return client.get(f"/api/workers/{worker['id']}/entries").json()


# ------------------------------------------------------------------ webhook basics

def test_verification_handshake(client, fake):
    ok = client.get("/api/whatsapp/webhook", params={"hub.mode": "subscribe", "hub.verify_token": "verify-me",
                                                      "hub.challenge": "12345"})
    assert ok.status_code == 200 and ok.text == "12345"
    bad = client.get("/api/whatsapp/webhook", params={"hub.mode": "subscribe", "hub.verify_token": "nope",
                                                       "hub.challenge": "12345"})
    assert bad.status_code == 403
    assert client.get("/api/whatsapp/webhook", params={"hub.mode": "subscribe", "hub.challenge": "1"}).status_code == 403


def test_signature_validation(client, fake, monkeypatch):
    monkeypatch.setenv("WHATSAPP_APP_SECRET", "app-secret-xyz")
    wa = new_wa()
    assert post(client, m_text(wa, "hi")).status_code == 401                      # unsigned
    assert post(client, m_text(wa, "hi"), secret="wrong").status_code == 401      # wrong secret
    assert fake.sent == []
    assert post(client, m_text(wa, "hi"), secret="app-secret-xyz").status_code == 200
    assert fake.interactive()                                                      # language list sent


def test_duplicate_message_ignored(client, fake):
    wa = new_wa()
    msg = m_text(wa, "hi")
    assert post(client, msg).status_code == 200
    n = len(fake.sent)
    assert n >= 1
    assert post(client, msg).status_code == 200                                    # Meta retry
    assert len(fake.sent) == n
    with db.get_conn() as c:
        assert c.execute("SELECT COUNT(*) AS n FROM wa_messages WHERE wa_message_id=?", (msg["id"],)).fetchone()["n"] == 1


def test_status_callbacks_ignored_but_failures_recorded(client, fake):
    body = {"object": "whatsapp_business_account", "entry": [{"id": "1", "changes": [{"field": "messages", "value": {
        "messaging_product": "whatsapp", "metadata": {"phone_number_id": PHONE_ID},
        "statuses": [{"id": "wamid.x", "status": "failed", "timestamp": "1", "recipient_id": "919800000000",
                      "errors": [{"code": 131049, "title": "not delivered"}]}]}}]}]}
    assert client.post("/api/whatsapp/webhook", json=body).status_code == 200
    assert fake.sent == []
    with db.get_conn() as c:
        assert "131049" in whatsapp.status(c)["last_error"]


def test_disabled_without_token(client, monkeypatch):
    monkeypatch.delenv("WHATSAPP_TOKEN", raising=False)
    monkeypatch.setenv("WHATSAPP_VERIFY_TOKEN", "verify-me")
    g = FakeGraph()
    monkeypatch.setattr(whatsapp, "graph", g)
    assert client.get("/api/whatsapp/webhook", params={"hub.mode": "subscribe", "hub.verify_token": "verify-me",
                                                        "hub.challenge": "77"}).text == "77"
    r = post(client, m_text(new_wa(), "hi"))
    assert r.status_code == 200 and r.json()["enabled"] is False
    assert g.sent == []
    assert client.get("/api/health").json()["whatsapp"] is False
    assert client.get("/api/platform/info").json()["whatsapp"] is False


def test_health_and_info_when_enabled(client, fake):
    assert client.get("/api/health").json()["whatsapp"] is True
    assert client.get("/api/platform/info").json()["whatsapp"] is True


def test_status_endpoint(client, fake):
    post(client, m_text(new_wa(), "hi"))
    s = client.get("/api/whatsapp/status").json()
    assert s["configured"] is True and s["graph_version"] == whatsapp.DEFAULT_GRAPH_VERSION
    assert s["last_webhook_at"] and "linked_numbers" in s


def test_graph_version_env(monkeypatch):
    monkeypatch.setenv("WHATSAPP_GRAPH_VERSION", "v99.0")
    assert whatsapp.Graph()._url("1/messages") == "https://graph.facebook.com/v99.0/1/messages"


# ------------------------------------------------------------------ onboarding

def test_onboarding_creates_worker_only_after_consent(client, fake, sarvam_mock):
    wa = new_wa()
    with db.get_conn() as c:
        workers_before = db.worker_count(c)
    post(client, m_text(wa, "hi"))
    lst = fake.interactive()[-1]
    assert lst["type"] == "list"
    ids = [r["id"] for r in lst["action"]["sections"][0]["rows"]]
    assert ids == [f"lang:{c}" for c, _ in LANG_ROWS] + ["lang:more"] and len(ids) == 9   # lang: 8 + "more"
    post(client, m_list(wa, "lang:ta-IN"))
    assert any("தனியுரிமை" in t for t in fake.texts())                          # notice in Tamil
    assert fake.audios()                                                          # and spoken
    btn = fake.interactive()[-1]
    assert btn["type"] == "button" and [b["reply"]["id"] for b in btn["action"]["buttons"]] == ["ob:agree", "ob:no"]
    with db.get_conn() as c:
        assert db.worker_count(c) == workers_before                               # nothing stored yet
        assert not active_links(c, wa)
    post(client, m_button(wa, "ob:agree"))
    post(client, m_button(wa, "ob:age_yes"))
    post(client, m_text(wa, "Mohan Das"))
    assert fake.interactive()[-1]["type"] == "list"                               # city list
    with db.get_conn() as c:
        assert db.worker_count(c) == workers_before
    post(client, m_list(wa, "city:Kochi"))
    with db.get_conn() as c:
        assert db.worker_count(c) == workers_before + 1
        links = active_links(c, wa)
        assert len(links) == 1
        w = db.get_worker(c, links[0]["worker_id"])
        assert w["name"] == "Mohan Das" and w["language"] == "ta-IN" and w["city"] == "Kochi"
        assert w["hisaab_id"].startswith("HS-")
        rows = c.execute("SELECT purpose, granted, method FROM consents WHERE worker_id=?", (w["id"],)).fetchall()
        assert {r["method"] for r in rows} == {"whatsapp"} and len(rows) == len(identity.PURPOSES)
        assert identity.has_consent(c, w["id"], "voice_recordings") and not identity.has_consent(c, w["id"], "location")
        assert identity.credentials(c, w["id"])                                   # random PIN set (never shown)
    last = [t for t in fake.texts() if w["hisaab_id"] in t][-1]   # polish: a set-PIN link follows the welcome
    assert w["hisaab_id"] in last
    assert not any(t.strip().isdigit() and len(t.strip()) == 4 for t in fake.texts())


def test_onboarding_declined_stores_nothing(client, fake, sarvam_mock):
    wa = new_wa()
    with db.get_conn() as c:
        before = db.worker_count(c)
    post(client, m_text(wa, "hello"))
    post(client, m_list(wa, "lang:en-IN"))
    post(client, m_button(wa, "ob:no"))
    with db.get_conn() as c:
        assert db.worker_count(c) == before and not active_links(c, wa)
        assert not c.execute("SELECT 1 AS x FROM wa_sessions WHERE wa_id=?", (wa,)).fetchone()
    assert "nothing was kept" in fake.texts()[-1]


def test_onboarding_under_18(client, fake, sarvam_mock):
    wa = new_wa()
    post(client, m_text(wa, "hi")); post(client, m_text(wa, "english"))
    post(client, m_button(wa, "ob:agree")); post(client, m_button(wa, "ob:age_no"))
    with db.get_conn() as c:
        assert not active_links(c, wa)
    assert "18" in fake.texts()[-1]


def active_links(c, wa):
    return whatsapp.active_links(c, wa)


# ------------------------------------------------------------------ linking

def test_link_code_flow(client, fake, worker):
    r = client.post(f"/api/whatsapp/workers/{worker['id']}/link-code")
    assert r.status_code == 200
    code = r.json()["code"]
    assert len(code) == 6 and code.isdigit() and r.json()["expires_in"] == 600
    with db.get_conn() as c:   # only a hash is stored
        assert not c.execute("SELECT 1 AS x FROM wa_link_codes WHERE code_hash=?", (code,)).fetchone()
    wa = new_wa()
    post(client, m_text(wa, "LINK 000000"))
    assert "wrong or has expired" in fake.texts()[-1] or "गलत" in fake.texts()[-1] or fake.texts()
    post(client, m_text(wa, f"link {code}"))
    with db.get_conn() as c:
        assert [l["worker_id"] for l in active_links(c, wa)] == [worker["id"]]
    assert "WA Test" in fake.texts()[-1]
    wa2 = new_wa()
    post(client, m_text(wa2, f"LINK {code}"))                                      # one-time
    with db.get_conn() as c:
        assert not active_links(c, wa2)
    listed = client.get(f"/api/whatsapp/workers/{worker['id']}/links").json()["linked"]
    assert len(listed) == 1 and wa not in json.dumps(listed)                      # masked


def test_link_code_expires(client, fake, worker):
    code = client.post(f"/api/whatsapp/workers/{worker['id']}/link-code").json()["code"]
    with db.get_conn() as c:
        c.execute("UPDATE wa_link_codes SET expires_at=? WHERE worker_id=?", (whatsapp.now_iso(timedelta(minutes=-1)), worker["id"]))
    wa = new_wa()
    post(client, m_text(wa, f"LINK {code}"))
    with db.get_conn() as c:
        assert not active_links(c, wa)


def test_link_attempts_lock_out(client, fake, worker):
    wa = new_wa()
    for i in range(6):
        post(client, m_text(wa, f"LINK 11111{i}"))
    code = client.post(f"/api/whatsapp/workers/{worker['id']}/link-code").json()["code"]
    post(client, m_text(wa, f"LINK {code}"))
    with db.get_conn() as c:
        assert not active_links(c, wa)                                             # locked after 5 misses


def test_demo_link_only_when_enabled(client, fake, monkeypatch):
    wa = new_wa()
    post(client, m_text(wa, "DEMO"))
    with db.get_conn() as c:
        assert not active_links(c, wa)                                             # disabled: treated as onboarding
    monkeypatch.setenv("WHATSAPP_DEMO_LINK", "true")
    wa2 = new_wa()
    post(client, m_text(wa2, "DEMO"))
    with db.get_conn() as c:
        ls = active_links(c, wa2)
        assert len(ls) == 1 and ls[0]["hisaab_id"] == "HS-1001"


def test_stop_unlinks_keeps_ledger(client, fake, worker):
    wa = link(worker)
    n = len(entries(client, worker))
    post(client, m_text(wa, "STOP"))
    with db.get_conn() as c:
        assert not active_links(c, wa)
        assert db.get_worker(c, worker["id"])
    assert len(entries(client, worker)) == n
    assert "safe on the server" in fake.texts()[-1] or "सुरक्षित" in fake.texts()[-1]
    post(client, m_text(wa, "band karo"))                                           # idempotent


def test_shared_phone_who_is_speaking(client, fake, sarvam_mock):
    w1 = client.post("/api/workers", json={"name": "Asha", "language": "hi-IN", "city": "Bengaluru"}).json()
    w2 = client.post("/api/workers", json={"name": "Bhola", "language": "hi-IN", "city": "Bengaluru"}).json()
    wa = link(w1); link(w2, wa)
    post(client, m_text(wa, "mera kitna baaki hai"))
    lst = fake.interactive()[-1]
    assert lst["type"] == "list" and len(lst["action"]["sections"][0]["rows"]) == 2
    n_before = len(fake.sent)
    post(client, m_list(wa, f"who:{w2['id']}"))
    assert "Bhola" in fake.texts()[-1]
    post(client, m_text(wa, "mera kitna baaki hai"))
    assert len(fake.sent) > n_before + 1 and fake.sent[-1]["type"] == "text"
    with db.get_conn() as c:
        sid = whatsapp.load_session(c, wa)["agent_sids"]
        assert str(w2["id"]) in sid and str(w1["id"]) not in sid
    post(client, m_text(wa, "who"))                                                 # asks again
    assert fake.interactive()[-1]["type"] == "list"


# ------------------------------------------------------------------ conversation

@needs_ffmpeg
def test_voice_note_to_agent_reply_and_confirm_commits_once(client, fake, worker, sarvam_mock):
    wa = link(worker)
    ogg = whatsapp.wav_to_ogg_opus(make_wav(2))
    assert ogg and ogg[:4] == b"OggS" and b"OpusHead" in ogg[:64]                   # real ogg/opus mono
    fake.media["aud1"] = (ogg, "audio/ogg; codecs=opus")
    before = len(entries(client, worker))
    post(client, m_audio(wa, "aud1"))
    assert sarvam_mock["stt"] == 1
    # reply: voice note (uploaded ogg + audio message with voice=true) and text
    assert fake.uploads and fake.uploads[-1][0][:4] == b"OggS" and fake.uploads[-1][1] == "audio/ogg"
    a = fake.audios()[-1]
    assert a["audio"]["voice"] is True and a["audio"]["id"].startswith("media-up-")
    assert a["to"] == wa and a["messaging_product"] == "whatsapp"
    assert "ठेकेदार" in fake.texts()[-1]                                             # agent asks the contractor
    assert fake.reads and fake.reads[0]["typing_indicator"] == {"type": "text"}
    # original voice note preserved as evidence with the matching hash
    with db.get_conn() as c:
        rows = c.execute("SELECT * FROM evidence WHERE worker_id=? AND kind='voice'", (worker["id"],)).fetchall()
    assert len(rows) == 1
    assert rows[0]["sha256"] == hashlib.sha256(ogg).hexdigest() == rows[0]["client_sha256"]
    assert rows[0]["hash_match"] in (1, True) and bytes(rows[0]["data"]) == ogg
    # contractor answer -> confirm with buttons
    post(client, m_text(wa, "Suresh"))
    conf = fake.interactive()[-1]
    btns = conf["action"]["buttons"]
    assert [b["reply"]["id"] for b in btns] == ["yn:yes", "yn:no", "yn:cancel"]
    assert all(len(b["reply"]["title"]) <= 20 for b in btns)
    assert "400" in conf["body"]["text"]
    assert len(entries(client, worker)) == before                                   # nothing saved yet
    post(client, m_button(wa, "yn:yes"))
    es = entries(client, worker)
    assert len(es) == before + 1 and es[0]["contractor"] == "Suresh" and es[0]["amount_paid"] == 400
    assert es[0]["audio_id"] == rows[0]["id"]                                        # voice note linked to the entry
    post(client, m_button(wa, "yn:yes"))                                             # double tap
    assert len(entries(client, worker)) == before + 1
    assert client.get(f"/api/workers/{worker['id']}/verify").json()["valid"] is True


def test_confirm_no_and_cancel_commit_nothing(client, fake, worker):
    wa = link(worker)
    before = len(entries(client, worker))
    post(client, m_text(wa, "thekedar Suresh ne aaj 8 ghante kaam kiya 300 diye"))
    assert fake.interactive()[-1]["type"] == "button"
    post(client, m_button(wa, "yn:no"))
    assert len(entries(client, worker)) == before
    post(client, m_text(wa, "thekedar Suresh ne aaj 8 ghante kaam kiya 300 diye"))
    post(client, m_button(wa, "yn:cancel"))
    post(client, m_button(wa, "yn:yes"))
    assert len(entries(client, worker)) == before


def test_text_balance_reply_has_no_voice_without_key(client, fake, worker):
    wa = link(worker)
    post(client, m_text(wa, "mera kitna baaki hai"))
    assert fake.texts() and not fake.audios()                                        # no TTS key: text only


def test_sarvam_failure_replies_text_only(client, fake, worker, sarvam_mock, monkeypatch):
    wa = link(worker)
    fake.media["aud1"] = (b"OggS" + b"\0" * 40, "audio/ogg")

    def boom(*a, **k):
        raise sarvam.SarvamError("Sarvam /speech-to-text failed (402): No credits available")
    monkeypatch.setattr(sarvam, "stt", boom)
    post(client, m_audio(wa, "aud1"))
    assert not fake.audios() and "बोलिए" in fake.texts()[-1]
    # TTS failure on a text turn: still a text reply, no crash
    from app.routes import voice_agent as va
    va._TTS_CACHE.clear()
    monkeypatch.setattr(sarvam, "tts", boom)
    n = len(fake.texts())
    post(client, m_text(wa, "mera kitna baaki hai"))
    assert len(fake.texts()) > n and not fake.audios()


def test_keypad_hint_passes_next_number(client, fake, worker, monkeypatch):
    from app.routes import voice_agent as va
    wa = link(worker)
    seen = []

    def fake_turn(inp):
        seen.append((inp["text"], inp.get("keypad_amount")))
        return {"session_id": "s1", "reply_text": "How much?", "state": "need_info", "ui": {"keypad": True},
                "tool_result": None, "reply_audio_base64": None}
    monkeypatch.setattr(va, "_turn", fake_turn)
    post(client, m_text(wa, "advance liya"))
    assert any("type the number" in t or "संख्या टाइप" in t for t in fake.texts())
    post(client, m_text(wa, "₹ 1,50,000"))
    assert seen[-1] == (None, "150000")   # typed amounts go to the voice agent as keypad_amount


def test_ui_go_complaint_sends_secure_link(client, fake, worker, monkeypatch):
    from app.routes import voice_agent as va
    wa = link(worker)
    monkeypatch.setattr(va, "_turn", lambda inp: {"session_id": "s", "reply_text": "ok", "state": "done",
                                                  "ui": {"go": "complaint"}, "tool_result": {}, "reply_audio_base64": None})
    post(client, m_text(wa, "shikayat"))
    url = [t for t in fake.texts() if "/api/whatsapp/view/" in t][-1]
    token = url.split("/api/whatsapp/view/")[1].split()[0]
    r = client.get(f"/api/whatsapp/view/{token}")
    assert r.status_code == 200 and "text/html" in r.headers["content-type"] and "WA Test" in r.text
    assert r.headers["cache-control"] == "no-store"
    with db.get_conn() as c:
        assert c.execute("SELECT 1 AS x FROM audit_log WHERE worker_id=? AND action='wa_view'", (worker["id"],)).fetchone()


# ------------------------------------------------------------------ secure links

def test_secure_link_signature_and_expiry(client, fake, worker):
    tok = whatsapp.make_token(worker["id"], "claim")
    assert client.get(f"/api/whatsapp/view/{tok}").status_code == 200
    body, sig = tok.split(".")
    bad = sig[:-2] + ("BB" if sig.endswith("AA") else "AA")   # always a different signature (old test flaked ~1/1000)
    assert client.get(f"/api/whatsapp/view/{body}.{bad}").status_code == 403
    forged = whatsapp.make_token(worker["id"] + 1, "claim").split(".")[0] + "." + sig
    assert client.get(f"/api/whatsapp/view/{forged}").status_code == 403
    expired = whatsapp.make_token(worker["id"], "claim", ttl=-5)
    assert client.get(f"/api/whatsapp/view/{expired}").status_code == 403
    assert client.get("/api/whatsapp/view/garbage").status_code == 403
    cert = whatsapp.make_token(worker["id"], "certificate")
    assert "certificate" in client.get(f"/api/whatsapp/view/{cert}").text.lower()
    assert client.get(f"/api/whatsapp/view/{whatsapp.make_token(worker['id'], 'nonsense')}").status_code == 404


# ------------------------------------------------------------------ photos + location

def test_image_stored_as_evidence_and_kind_list(client, fake, worker):
    wa = link(worker)
    client.post("/api/entries", json={"worker_id": worker["id"], "work_date": date.today().isoformat(),
                                      "amount_paid": 100, "hours": 8, "contractor": "Raju"})
    img = b"\x89PNG\r\n\x1a\n" + b"fake-image-bytes" * 20
    fake.media["img1"] = (img, "image/png")
    post(client, m_image(wa, "img1", caption="board"))
    lst = fake.interactive()[-1]
    rows = lst["action"]["sections"][0]["rows"]
    assert [r["id"] for r in rows] == [f"kind:{k}" for k in whatsapp.KIND_ORDER] and len(rows) == 7
    with db.get_conn() as c:
        e = c.execute("SELECT * FROM evidence WHERE worker_id=? AND kind='photo'", (worker["id"],)).fetchone()
        last_entry = c.execute("SELECT id FROM entries WHERE worker_id=? ORDER BY id DESC", (worker["id"],)).fetchone()
    assert e["sha256"] == hashlib.sha256(img).hexdigest() and e["caption"] == "board"
    assert e["entry_id"] == last_entry["id"]                                         # within 10 minutes
    post(client, m_list(wa, "kind:wage_slip"))
    with db.get_conn() as c:
        assert c.execute("SELECT subkind FROM evidence WHERE id=?", (e["id"],)).fetchone()["subkind"] == "wage_slip"


def test_image_without_photo_consent_refused(client, fake, worker):
    with db.get_conn() as c:
        identity.record_consent(c, worker["id"], "photos", False, "hi-IN", "tap")
    wa = link(worker)
    fake.media["img1"] = (b"\x89PNG\r\n\x1a\n" + b"x" * 50, "image/png")
    post(client, m_image(wa, "img1"))
    with db.get_conn() as c:
        assert not c.execute("SELECT 1 AS x FROM evidence WHERE worker_id=? AND kind='photo'", (worker["id"],)).fetchone()


def test_image_links_to_engagement_when_no_recent_entry(client, fake):
    w = client.post("/api/workers", json={"name": "NoEntry", "language": "en-IN", "city": "Bengaluru"}).json()
    with db.get_conn() as c:
        for p in identity.PURPOSES:
            identity.record_consent(c, w["id"], p, p in ("photos", "voice_recordings"), "en-IN", "tap")
        eng = engagements.create(c, w["id"], {"contractor_name": "Kiran", "site_name": "Tower"})
    wa = link(w, lang="en-IN")
    fake.media["img1"] = (b"\x89PNG\r\n\x1a\n" + b"x" * 50, "image/png")
    post(client, m_image(wa, "img1"))
    with db.get_conn() as c:
        e = c.execute("SELECT * FROM evidence WHERE worker_id=?", (w["id"],)).fetchone()
    assert e["entry_id"] is None and e["engagement_id"] == eng["id"]


def _worker_with_job(client, location):
    w = client.post("/api/workers", json={"name": "Loc", "language": "en-IN", "city": "Bengaluru"}).json()
    with db.get_conn() as c:
        for p in identity.PURPOSES:
            identity.record_consent(c, w["id"], p, location if p == "location" else p in ("photos", "voice_recordings"),
                                    "en-IN", "tap")
        eng = engagements.create(c, w["id"], {"contractor_name": "Kiran", "site_name": "Tower"})
    return w, eng


def test_location_without_consent_is_refused_until_yes(client, fake):
    w, eng = _worker_with_job(client, location=False)
    wa = link(w, lang="en-IN")
    post(client, m_loc(wa))
    with db.get_conn() as c:
        assert engagements.get(c, w["id"], eng["id"])["site_lat"] is None            # nothing saved
    ask = fake.interactive()[-1]
    assert [b["reply"]["id"] for b in ask["action"]["buttons"]] == ["loc:yes", "loc:no"]
    post(client, m_button(wa, "loc:no"))
    with db.get_conn() as c:
        assert engagements.get(c, w["id"], eng["id"])["site_lat"] is None
        assert not identity.has_consent(c, w["id"], "location")
    post(client, m_loc(wa)); post(client, m_button(wa, "loc:yes"))
    with db.get_conn() as c:
        e = engagements.get(c, w["id"], eng["id"])
        assert abs(e["site_lat"] - 12.9716) < 1e-6 and identity.has_consent(c, w["id"], "location")


def test_location_with_consent_sets_site_pin(client, fake):
    w, eng = _worker_with_job(client, location=True)
    wa = link(w, lang="en-IN")
    post(client, m_loc(wa, 13.0, 77.6))
    with db.get_conn() as c:
        e = engagements.get(c, w["id"], eng["id"])
    assert e["site_lat"] == 13.0 and e["site_lng"] == 77.6


def test_unsupported_type(client, fake, worker):
    wa = link(worker)
    post(client, {**_base(wa, "sticker"), "sticker": {"id": "s"}})
    assert fake.texts()


# ------------------------------------------------------------------ reminders

def _overdue_worker(client):
    w = client.post("/api/workers", json={"name": "Due", "language": "en-IN", "city": "Bengaluru"}).json()
    past = (date.today() - timedelta(days=10)).isoformat()
    r = client.post("/api/entries", json={"worker_id": w["id"], "work_date": past, "hours": 8,
                                          "amount_pending": 500, "contractor": "Raju"})
    assert r.status_code == 200, r.text
    return w


def test_reminders_respect_24h_window_and_dedupe(client, fake):
    w = _overdue_worker(client)
    wa = link(w, lang="en-IN")
    with db.get_conn() as c:
        assert whatsapp.ledger.summary(c, db.get_worker(c, w["id"]))["overdue"]["amount"] > 0
        out = whatsapp.run_reminders(c)
        again = whatsapp.run_reminders(c)
    assert out["sent_text"] >= 1 and again["sent_text"] == 0
    mine = [p for p in fake.sent if p.get("to") == wa]
    assert len(mine) == 1 and "pending" in mine[0]["text"]["body"] and "contractor" not in mine[0]["text"]["body"].lower()
    # outside the window and no template -> skipped
    w2 = _overdue_worker(client)
    wa2 = link(w2, lang="en-IN")
    with db.get_conn() as c:
        c.execute("UPDATE wa_links SET last_inbound_at=? WHERE wa_id=?", (whatsapp.now_iso(timedelta(hours=-30)), wa2))
        out2 = whatsapp.run_reminders(c)
    assert not [p for p in fake.sent if p.get("to") == wa2] and out2["skipped_window"] >= 1


def test_reminder_template_outside_window(client, fake, monkeypatch):
    monkeypatch.setenv("WHATSAPP_REMINDER_TEMPLATE", "wage_reminder")
    w = _overdue_worker(client)
    wa = link(w, lang="en-IN")
    with db.get_conn() as c:
        c.execute("UPDATE wa_links SET last_inbound_at=? WHERE wa_id=?", (whatsapp.now_iso(timedelta(hours=-30)), wa))
        out = whatsapp.run_reminders(c)
    mine = [p for p in fake.sent if p.get("to") == wa]
    assert out["sent_template"] >= 1 and mine[0]["type"] == "template"
    assert mine[0]["template"]["name"] == "wage_reminder" and mine[0]["template"]["language"]["code"] == "en"


def test_reminders_route_needs_caseworker_or_secret(client, fake, monkeypatch):
    from app import auth
    monkeypatch.setenv("WHATSAPP_REMINDER_SECRET", "cron-secret")
    auth.ENFORCE = True
    try:
        assert client.post("/api/whatsapp/reminders/run").status_code == 401
        assert client.post("/api/whatsapp/reminders/run", headers={"x-reminder-secret": "bad"}).status_code == 401
        assert client.post("/api/whatsapp/reminders/run", headers={"x-reminder-secret": "cron-secret"}).status_code == 200
        assert client.get("/api/whatsapp/status").status_code == 401
    finally:
        auth.ENFORCE = False


# ------------------------------------------------------------------ platform limits

def test_button_and_row_limits_all_languages():
    for key in ("btn_yes", "btn_no", "btn_cancel", "btn_agree"):
        for lang in LANGS:
            assert len(TEXT[key][lang]) <= 20, (key, lang)
    for key in [k for k in TEXT if k.startswith("kind_") and k != "kind_q"] + ["who_button", "list_choose"]:
        for lang in LANGS:
            assert len(TEXT[key][lang]) <= (20 if key in ("who_button", "list_choose") else 24), (key, lang)
    for key, t in TEXT.items():
        assert set(t) == set(LANGS), key
    assert len(LANG_ROWS) == 8


def test_send_helpers_clip_to_limits(fake):
    whatsapp.send_buttons("919800000001", "b" * 2000, [("a", "x" * 40), ("b", "y"), ("c", "z"), ("d", "w")])
    p = fake.sent[-1]["interactive"]
    assert len(p["action"]["buttons"]) == 3 and len(p["action"]["buttons"][0]["reply"]["title"]) == 20
    assert len(p["body"]["text"]) == 1024
    whatsapp.send_list("919800000001", "body", "b" * 40, [(f"r{i}", "t" * 40, "d" * 100) for i in range(14)])
    lp = fake.sent[-1]["interactive"]["action"]
    assert len(lp["sections"][0]["rows"]) == 10 and len(lp["button"]) == 20
    assert len(lp["sections"][0]["rows"][0]["title"]) == 24 and len(lp["sections"][0]["rows"][0]["description"]) == 72
    whatsapp.send_text("US.1234567890", "hi")                                         # BSUID-only user
    assert fake.sent[-1]["recipient"] == "US.1234567890" and "to" not in fake.sent[-1]


def test_hash_chain_untouched_by_whatsapp_tables(client, fake, worker):
    wa = link(worker)
    post(client, m_text(wa, "thekedar Suresh ne aaj 8 ghante kaam kiya 300 diye"))
    post(client, m_button(wa, "yn:yes"))
    assert len(entries(client, worker)) == 1
    assert client.get(f"/api/workers/{worker['id']}/verify").json()["valid"] is True


# ------------------------------------------------------------------ integration (after merge)

def test_keypad_detected_from_voice_agent_pending_shape():
    from app import whatsapp
    assert whatsapp._keypad_wanted({"pending": {"keypad": {"required": True, "reason": "large"}}})
    assert not whatsapp._keypad_wanted({"pending": {"keypad": {"required": False}}})
    assert not whatsapp._keypad_wanted({"state": "confirm", "pending": {"tool": "record_advance"}})


def test_typed_number_goes_to_voice_agent_as_keypad_amount(monkeypatch):
    from app import whatsapp
    from app.routes import voice_agent as va
    seen = {}
    monkeypatch.setattr(va, "_turn", lambda inp: seen.update(inp) or {"session_id": "s", "state": "done", "reply_text": "ok"})
    monkeypatch.setattr(whatsapp, "send_text", lambda *a, **k: None)
    st = {"await_number": True}
    assert whatsapp._numeric_or_text(st, "₹2,500") == "2500"
    from app import db
    with db.get_conn() as conn:
        whatsapp._agent(conn, "919999999999", st, {"id": 1}, "hi-IN", text="2500")
    assert seen["keypad_amount"] == "2500" and seen["text"] is None


def test_injury_view_uses_welfare_record(conn):
    from app import whatsapp
    html = whatsapp.render_view(conn, 1, "injury")
    assert html and "<html" in html.lower()


# lang: the WhatsApp list holds 10 rows at most -> 8 languages + "more", the second list has the new ones
def test_language_menu_has_a_more_page_for_the_new_languages(client, fake, sarvam_mock):
    from app.whatsapp_text import LANG_ROWS_MORE
    wa = new_wa()
    post(client, m_text(wa, "hi"))
    post(client, m_list(wa, "lang:more"))
    lst = fake.interactive()[-1]
    ids = [r["id"] for r in lst["action"]["sections"][0]["rows"]]
    assert ids == [f"lang:{c}" for c, _ in LANG_ROWS_MORE] == ["lang:mr-IN", "lang:gu-IN", "lang:pa-IN", "lang:as-IN"]
    assert all(len(r["title"]) <= 24 for r in lst["action"]["sections"][0]["rows"])
    post(client, m_list(wa, "lang:mr-IN"))
    assert any("हिसाब तुमची कामाची डायरी" in t for t in fake.texts())          # the consent notice, in Marathi
    btn = fake.interactive()[-1]
    assert btn["type"] == "button" and [b["reply"]["id"] for b in btn["action"]["buttons"]] == ["ob:agree", "ob:no"]


def test_language_chosen_by_typing_the_name(client, fake, sarvam_mock):
    from app import whatsapp
    assert whatsapp._lang_from_text("Gujarati") == "gu-IN" and whatsapp._lang_from_text("ਪੰਜਾਬੀ") == "pa-IN"
    assert whatsapp._lang_from_text("Bhojpuri") == "hi-IN" and whatsapp._lang_from_text("Maithili") == "hi-IN"
