def test_health(client):
    r = client.get("/api/health").json()
    assert r == {"status": "ok", "sarvam_key_set": False, "version": "0.1.0"}


def test_config(client):
    c = client.get("/api/config").json()
    assert {l["code"] for l in c["worker_languages"]} == {"hi-IN", "bn-IN", "od-IN", "en-IN"}
    blr = next(x for x in c["cities"] if x["name"] == "Bengaluru")
    assert blr["official_language"] == "kn-IN" and blr["min_daily_wage"] == 650
    assert c["sarvam_key_set"] is False


def test_samples(client):
    s = client.get("/api/samples").json()
    assert len(s) >= 5 and {"id", "language", "title", "transcript"} <= set(s[0])
    assert {"hi-IN", "bn-IN", "od-IN"} <= {x["language"] for x in s}
    assert "expect" not in s[0]


def test_seed_worker(client):
    w = client.get("/api/workers/1").json()
    assert w["name"] == "Ramesh Kumar" and w["city"] == "Bengaluru"
    s = client.get("/api/workers/1/summary").json()
    assert s["days_worked"] == 12 and s["underpaid_days"] >= 3 and s["total_advance"] == 1000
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
    assert "ವೇತನ ದೂರು" in r.text          # Kannada title
    assert "मजदूरी शिकायत" in r.text       # worker language (Hindi)
    assert "Wage Complaint" in r.text      # English
    assert "1800-833-9020" in r.text and "Whitefield site" in r.text


def test_complaint_other_official_language(client):
    r = client.get("/api/workers/1/complaint?official_language=ta-IN")
    assert "ஊதியப் புகார்" in r.text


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
