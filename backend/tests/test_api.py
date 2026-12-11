import pytest


def test_health(client):
    r = client.get("/api/health").json()
    assert r == {"status": "ok", "sarvam_key_set": False, "version": "0.1.0",
                 "whatsapp": False, "voice": "ok"}  # whatsapp: + hardening: voice


def test_config(client):
    c = client.get("/api/config").json()
    assert {l["code"] for l in c["worker_languages"]} == {"hi-IN", "bn-IN", "od-IN", "ta-IN", "te-IN",
                                                          "kn-IN", "ml-IN", "en-IN",
                                                          "mr-IN", "gu-IN", "pa-IN", "as-IN"}  # lang: +4
    blr = next(x for x in c["cities"] if x["name"] == "Bengaluru")
    assert blr["official_language"] == "kn-IN" and blr["min_daily_wage"] == 650
    assert c["sarvam_key_set"] is False


def test_samples(client):
    s = client.get("/api/samples").json()
    assert len(s) >= 5 and {"id", "language", "title", "transcript"} <= set(s[0])
    assert {"hi-IN", "bn-IN", "od-IN", "ta-IN", "te-IN", "kn-IN", "ml-IN"} <= {x["language"] for x in s}
    assert "expect" not in s[0]


def test_seed_worker(client):
    w = client.get("/api/workers/1").json()
    assert w["name"] == "Ramesh Kumar" and w["city"] == "Bengaluru"
    s = client.get("/api/workers/1/summary").json()
    assert s["days_worked"] == 12 and s["underpaid_days"] >= 3 and s["total_advance"] == 500
    assert client.get("/api/workers/1/verify").json()["valid"]


def test_unknown_worker_404(client):
    r = client.get("/api/workers/9999")
    assert r.status_code == 404 and r.json()["error"] == "http_error"


def test_full_flow(client):
    w = client.post("/api/workers", json={"name": "Anil", "language": "hi-IN", "city": "Hyderabad"}).json()
    wid = w["id"]
    sample = client.get("/api/samples").json()[0]
    ex = client.post("/api/extract", json={"worker_id": wid, "transcript": sample["transcript"],
                                           "language": "hi-IN"}).json()
    assert ex["source"] == "rules"
    d = ex["draft"]
    assert d["hours"] == 11.0 and d["amount_paid"] == 400.0 and d["amount_pending"] == 200.0
    assert ex["wage_check"]["min_daily_wage"] == 600 and ex["wage_check"]["underpaid"]
    assert "400" in ex["confirmation_text"] and "रुपये" in ex["confirmation_text"]
    assert "site" not in ex["missing_fields"] and "advance" not in ex["missing_fields"]

    saved = client.post("/api/entries", json={"worker_id": wid, "transcript": sample["transcript"],
                                              "language": "hi-IN", **d}).json()
    assert saved["prev_hash"] == f"GENESIS-{wid}" and len(saved["hash"]) == 64
    assert saved["shortfall"] > 0

    assert len(client.get(f"/api/workers/{wid}/entries").json()) == 1
    s = client.get(f"/api/workers/{wid}/summary").json()
    assert s["days_worked"] == 1 and s["total_pending"] == 200 and s["chain_valid"]
    v = client.get(f"/api/workers/{wid}/verify").json()
    assert v["valid"] and v["entries"] == 1 and v["head_hash"] == saved["hash"]


def test_entries_are_append_only(client):
    assert client.delete("/api/entries/1").status_code in (404, 405)
    assert client.put("/api/entries/1", json={}).status_code in (404, 405)


def test_complaint_html_contains_kannada(client):
    r = client.get("/api/workers/1/complaint")
    assert r.status_code == 200 and r.headers["content-type"].startswith("text/html")
    # the complaint is now the worker's s.45 application (casework agent): titles changed, intent kept
    assert "ವೇತನ ವಸೂಲಿಗಾಗಿ ಅರ್ಜಿ" in r.text          # Kannada title
    assert "मजदूरी वसूली का आवेदन" in r.text       # worker language (Hindi)
    assert "Application for recovery of wages" in r.text      # English
    assert "1800-833-9020" in r.text and "Whitefield site" in r.text


def test_complaint_other_official_language(client):
    r = client.get("/api/workers/1/complaint?official_language=ta-IN")
    assert "ஊதியம் வசூலிக்கக் கோரும் விண்ணப்பம்" in r.text


def test_complaint_summary(client):
    r = client.get("/api/workers/1/complaint/summary").json()
    assert r["spoken_summary"] and "1800-833-9020" in r["whatsapp_text"]


def test_transcribe_without_key_is_503(client):
    r = client.post("/api/transcribe", files={"audio": ("a.webm", b"123", "audio/webm")},
                    data={"language": "hi-IN"})
    assert r.status_code == 503
    assert r.json()["error"] == "key_not_set" and "SARVAM_API_KEY" in r.json()["message"]


def test_tts_without_key_falls_back_to_browser(client):
    r = client.post("/api/tts", json={"text": "namaste", "language": "hi-IN"})
    assert r.status_code == 200
    assert r.json() == {"audio_base64": None, "mime": "audio/wav", "fallback": "browser"}


def test_provider_error_is_502(client, monkeypatch):
    from app import sarvam
    monkeypatch.setenv("SARVAM_API_KEY", "sk_test")
    monkeypatch.setattr(sarvam, "stt", lambda *a, **k: (_ for _ in ()).throw(sarvam.SarvamError("boom")))
    r = client.post("/api/transcribe", files={"audio": ("a.wav", b"123", "audio/wav")})
    assert r.status_code == 502 and r.json()["error"] == "provider_error"


def test_tts_with_key_returns_audio(client, monkeypatch):
    from app import sarvam
    monkeypatch.setenv("SARVAM_API_KEY", "sk_test")
    monkeypatch.setattr(sarvam, "tts", lambda t, l: "QUJD")
    assert client.post("/api/tts", json={"text": "hi", "language": "hi-IN"}).json()["audio_base64"] == "QUJD"


def test_empty_entry_rejected(client):
    w = client.post("/api/workers", json={"name": "Sunil", "language": "hi-IN", "city": "Chennai"}).json()
    empty = {"worker_id": w["id"], "transcript": "10 रुपये का।", "work_date": "2026-11-29",
             "hours": None, "amount_paid": 0, "amount_pending": 0, "advance": 0, "notes": "10 रुपये का"}
    assert client.post("/api/entries", json=empty).status_code == 422
    assert client.post("/api/entries", json={**empty, "site": "Adyar"}).status_code == 422
    assert client.get(f"/api/workers/{w['id']}/entries").json() == []
    # advance-only and time-only rows are still real records
    assert client.post("/api/entries", json={**empty, "advance": 200}).status_code == 200
    assert client.post("/api/entries", json={**empty, "start_time": "08:00", "end_time": "17:00"}).status_code == 200


@pytest.mark.parametrize("lang,sid,city,official,word", [
    ("ta-IN", "s9", "Bengaluru", "kn-IN", "ரூபாய்"),
    ("te-IN", "s10", "Hyderabad", "te-IN", "రూపాయలు"),
    ("kn-IN", "s11", "Chennai", "ta-IN", "ರೂಪಾಯಿ"),
    ("ml-IN", "s12", "Kochi", "ml-IN", "രൂപ"),
])
def test_dravidian_worker_flow(client, lang, sid, city, official, word):
    w = client.post("/api/workers", json={"name": "Selvi", "language": lang, "city": city}).json()
    sample = next(x for x in client.get("/api/samples").json() if x["id"] == sid)
    ex = client.post("/api/extract", json={"worker_id": w["id"], "transcript": sample["transcript"]}).json()
    assert word in ex["confirmation_text"]            # read back in the worker's language
    saved = client.post("/api/entries", json={"worker_id": w["id"], "transcript": sample["transcript"],
                                              "language": lang, **ex["draft"]})
    assert saved.status_code == 200
    s = client.get(f"/api/workers/{w['id']}/summary").json()
    assert s["days_worked"] == 1 and word in s["spoken_summary"]
    html = client.get(f"/api/workers/{w['id']}/complaint?official_language={official}").text
    assert f"lang='{lang}'" in html                    # worker-language statement present
    assert html.count("class='statement'") == 2       # no key: worker + English statement


def test_same_language_complaint_skips_translation(monkeypatch):
    from app import complaint, sarvam
    monkeypatch.setenv("SARVAM_API_KEY", "sk_test")
    calls = []
    monkeypatch.setattr(sarvam, "translate", lambda *a, **k: calls.append(a) or "மொழிபெயர்ப்பு")
    summ = {"days_worked": 2, "total_paid": 800, "total_pending": 400, "total_advance": 0,
            "underpaid_days": 1, "total_shortfall": 175}
    ta_worker = {"name": "Selvi", "city": "Chennai", "language": "ta-IN"}
    assert complaint.build_statements(ta_worker, summ, "a", "b", "ta-IN")["official"] is None
    assert calls == []
    assert complaint.build_statements(ta_worker, summ, "a", "b", "kn-IN")["official"] == "மொழிபெயர்ப்பு"
    assert calls and calls[0][1:] == ("ta-IN", "kn-IN")


def test_readback_follows_spoken_language(client):
    # a Hindi-registered worker who switches the app to Tamil hears Tamil back
    w = client.post("/api/workers", json={"name": "Mixed", "language": "hi-IN", "city": "Chennai"}).json()
    t = next(x for x in client.get("/api/samples").json() if x["id"] == "s9")["transcript"]
    ta = client.post("/api/extract", json={"worker_id": w["id"], "transcript": t, "language": "ta-IN"}).json()
    assert "ரூபாய்" in ta["confirmation_text"]
    default = client.post("/api/extract", json={"worker_id": w["id"], "transcript": t}).json()
    assert "रुपये" in default["confirmation_text"]           # no language -> worker's language
    odd = client.post("/api/extract", json={"worker_id": w["id"], "transcript": t, "language": "unknown"}).json()
    assert "रुपये" in odd["confirmation_text"]
