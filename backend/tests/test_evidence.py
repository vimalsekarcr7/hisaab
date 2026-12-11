"""Evidence feature: preserved audio + hashes, photos, witnesses, custody, anchors, annex, tools."""
import hashlib
import io

import pytest

from app import agent_tools, audio, db, evidence as ev, sarvam
from app.config import settings  # noqa: F401

JPEG = b"\xff\xd8\xff\xe0" + b"\x00\x10JFIF" + b"x" * 500
PNG = b"\x89PNG\r\n\x1a\n" + b"y" * 200


def sha(b):
    return hashlib.sha256(b).hexdigest()


@pytest.fixture()
def wid(conn):
    return conn.insert("INSERT INTO workers (name,language,city,created_at) VALUES "
                       "('Ravi Kumar','hi-IN','Bengaluru','2026-01-01')", ())


@pytest.fixture()
def stt(monkeypatch):
    monkeypatch.setenv("SARVAM_API_KEY", "test-key")
    monkeypatch.setattr(audio, "to_wav16k", lambda d, n: (b"WAV", "audio.wav", "audio/wav"))
    monkeypatch.setattr(sarvam, "stt", lambda d, n, m, l: {"transcript": "aaj 8 ghante kaam kiya",
                                                          "language_code": "hi-IN"})


def transcribe(client, wid, blob=b"RAWWEBM" * 100, client_hash=None, mime="audio/webm"):
    data = {"language": "hi-IN", "worker_id": str(wid)}
    if client_hash is not None:
        data["client_sha256"] = client_hash
    return client.post("/api/transcribe", data=data, files={"audio": ("r.webm", blob, mime)})


def save_entry(client, wid, **extra):
    body = {"worker_id": wid, "work_date": "2026-03-02", "site": "Tower A", "contractor": "Suresh",
            "hours": 8, "amount_paid": 500, **extra}
    r = client.post("/api/entries", json=body)
    assert r.status_code == 200, r.text
    return r.json()


# ------------------------------------------------------------------ voice

def test_transcribe_stores_original_audio_and_hash(client, conn, wid, stt):
    blob = b"RAWWEBM" * 100
    r = transcribe(client, wid, blob, client_hash=sha(blob))
    assert r.status_code == 200, r.text
    out = r.json()
    assert out["audio_id"] and out["audio_sha256"] == sha(blob) and out["audio_hash_match"] is True
    assert "_client_sha256" not in out
    row = conn.execute("SELECT * FROM evidence WHERE id=?", (out["audio_id"],)).fetchone()
    assert bytes(row["data"]) == blob          # the ORIGINAL upload, not the converted WAV
    assert row["kind"] == "voice" and row["worker_id"] == wid and row["size"] == len(blob)
    assert row["hash_match"] == 1 and row["client_sha256"] == sha(blob)
    assert row["received_at"].endswith("+00:00") and row["received_at_ist"].endswith("+05:30")
    assert [c["action"] for c in conn.execute(
        "SELECT action FROM evidence_custody WHERE evidence_id=?", (row["id"],)).fetchall()] == ["received"]


def test_hash_mismatch_recorded(client, conn, wid, stt):
    out = transcribe(client, wid, b"abc" * 50, client_hash="0" * 64).json()
    assert out["audio_hash_match"] is False
    row = conn.execute("SELECT hash_match, sha256 FROM evidence WHERE id=?", (out["audio_id"],)).fetchone()
    assert row["hash_match"] == 0 and row["sha256"] == sha(b"abc" * 50)


def test_no_client_hash_gives_null_match(client, conn, wid, stt):
    out = transcribe(client, wid, b"zzz" * 50).json()
    assert out["audio_hash_match"] is None
    out2 = transcribe(client, wid, b"zzz" * 50, client_hash="not-a-hash").json()
    assert out2["audio_hash_match"] is None


def test_audio_size_cap(client, wid, stt):
    r = transcribe(client, wid, b"x" * (2 * 1024 * 1024 + 1))
    assert r.status_code == 413
    ok = transcribe(client, wid, b"x" * (2 * 1024 * 1024))
    assert ok.status_code == 200


def test_hook_skips_storage_without_worker(client, conn, stt):
    before = conn.execute("SELECT COUNT(*) AS n FROM evidence").fetchone()["n"]
    r = client.post("/api/transcribe", data={"language": "hi-IN", "client_sha256": "a" * 64},
                    files={"audio": ("r.webm", b"q" * 100, "audio/webm")})
    assert r.status_code == 200 and "audio_id" not in r.json() and "_client_sha256" not in r.json()
    assert conn.execute("SELECT COUNT(*) AS n FROM evidence").fetchone()["n"] == before


def test_audio_id_saved_with_entry_and_streams_back(client, conn, wid, stt):
    blob = b"VOICE" * 80
    aid = transcribe(client, wid, blob).json()["audio_id"]
    e = save_entry(client, wid, audio_id=aid)
    assert e["audio_id"] == aid
    assert e["meta"]["audio"]["sha256"] == sha(blob) and e["meta"]["audio"]["id"] == aid
    assert conn.execute("SELECT entry_id FROM evidence WHERE id=?", (aid,)).fetchone()["entry_id"] == e["id"]
    f = client.get(f"/api/workers/{wid}/evidence/{aid}/file")
    assert f.status_code == 200 and f.content == blob
    assert f.headers["content-type"].startswith("audio/webm")
    assert f.headers["x-evidence-sha256"] == sha(blob)
    # the ledger chain still verifies (meta/audio_id are not hashed)
    assert client.get(f"/api/workers/{wid}/verify").json()["valid"] is True


def test_audio_id_of_other_worker_rejected(client, conn, wid, stt):
    other = conn.insert("INSERT INTO workers (name,language,city,created_at) VALUES "
                        "('Other','hi-IN','Bengaluru','2026-01-01')", ())
    aid = transcribe(client, other).json()["audio_id"]
    r = client.post("/api/entries", json={"worker_id": wid, "hours": 8, "audio_id": aid})
    assert r.status_code == 422
    assert client.get(f"/api/workers/{wid}/evidence/{aid}/file").status_code == 404


# ------------------------------------------------------------------ photos

def upload(client, wid, data=JPEG, kind="upi_receipt", **extra):
    form = {"kind": kind, **{k: str(v) for k, v in extra.items()}}
    return client.post(f"/api/workers/{wid}/evidence/photo", data=form,
                       files={"file": ("p.jpg", data, "image/jpeg")})


def test_photo_upload_list_get(client, conn, wid):
    r = upload(client, wid, client_sha256=sha(JPEG), caption="UPI to Suresh")
    assert r.status_code == 200, r.text
    p = r.json()
    assert p["kind"] == "photo" and p["subkind"] == "upi_receipt" and p["sha256"] == sha(JPEG)
    assert p["hash_match"] is True and p["caption"] == "UPI to Suresh" and p["mime"] == "image/jpeg"
    assert "data" not in p
    lst = client.get(f"/api/workers/{wid}/evidence").json()
    assert [x["id"] for x in lst] == [p["id"]]
    f = client.get(f"/api/workers/{wid}/evidence/{p['id']}/file")
    assert f.content == JPEG and f.headers["content-type"] == "image/jpeg"
    assert f.headers["x-content-type-options"] == "nosniff"
    assert client.get(f"/api/workers/{wid}/evidence/{p['id']}").json()["sha256"] == sha(JPEG)


def test_photo_validation(client, wid):
    assert upload(client, wid, kind="selfie").status_code == 422
    assert upload(client, wid, data=b"<svg onload=alert(1)>").status_code == 415
    assert upload(client, wid, data=b"").status_code == 400
    big = b"\xff\xd8\xff" + b"0" * (3 * 1024 * 1024)
    assert upload(client, wid, data=big).status_code == 413
    assert upload(client, wid, data=PNG, kind="injury").status_code == 200
    assert upload(client, wid, entry_id=999999).status_code == 404
    assert upload(client, 987654).status_code == 404


def test_photo_attached_to_entry_and_engagement(client, conn, wid):
    e = save_entry(client, wid)
    p = upload(client, wid, entry_id=e["id"], engagement_id=7, kind="wage_slip").json()
    assert p["entry_id"] == e["id"] and p["engagement_id"] == 7
    assert [x["id"] for x in client.get(f"/api/workers/{wid}/evidence?entry_id={e['id']}").json()] == [p["id"]]


def test_unsaved_photo_links_on_save_and_records_meta(client, conn, wid):
    p = upload(client, wid).json()
    # engagement ids are validated by the ledger, so use a real one for this worker
    eng = client.post(f"/api/workers/{wid}/engagements",
                      json={"contractor_name": "Suresh", "site_name": "Tower A"}).json()
    e = save_entry(client, wid, evidence_ids=[p["id"]], engagement_id=eng["id"])
    assert e["meta"]["evidence"] == [{"id": p["id"], "kind": "upi_receipt", "sha256": sha(JPEG)}]
    row = conn.execute("SELECT entry_id, engagement_id FROM evidence WHERE id=?", (p["id"],)).fetchone()
    assert row["entry_id"] == e["id"] and row["engagement_id"] == eng["id"]
    other = conn.insert("INSERT INTO workers (name,language,city,created_at) VALUES "
                        "('O2','hi-IN','Bengaluru','2026-01-01')", ())
    bad = client.post("/api/entries", json={"worker_id": other, "hours": 8, "evidence_ids": [p["id"]]})
    assert bad.status_code == 422


def test_withdraw_is_soft_and_logged(client, conn, wid):
    p = upload(client, wid).json()
    r = client.post(f"/api/workers/{wid}/evidence/{p['id']}/withdraw")
    assert r.status_code == 200 and r.json()["withdrawn"] is True
    assert client.get(f"/api/workers/{wid}/evidence").json() == []
    assert len(client.get(f"/api/workers/{wid}/evidence?include_withdrawn=true").json()) == 1
    assert conn.execute("SELECT COUNT(*) AS n FROM evidence WHERE id=?", (p["id"],)).fetchone()["n"] == 1
    log = client.get(f"/api/workers/{wid}/evidence/{p['id']}/custody").json()
    assert [c["action"] for c in log] == ["received", "withdrawn"]
    client.post(f"/api/workers/{wid}/evidence/{p['id']}/withdraw")  # idempotent
    assert len(client.get(f"/api/workers/{wid}/evidence/{p['id']}/custody").json()) == 2


# ------------------------------------------------------------------ custody

def test_custody_view_logged_quiet_skipped(client, wid):
    p = upload(client, wid).json()
    client.get(f"/api/workers/{wid}/evidence/{p['id']}/file?quiet=true")
    client.get(f"/api/workers/{wid}/evidence/{p['id']}/file")
    acts = [c["action"] for c in client.get(f"/api/workers/{wid}/evidence/{p['id']}/custody").json()]
    assert acts == ["received", "viewed"]


def test_custody_unknown_action_and_isolation(client, conn, wid):
    p = upload(client, wid).json()
    with pytest.raises(ValueError):
        ev.custody(conn, p["id"], "deleted", "x")
    assert not hasattr(ev, "delete_custody")
    assert client.get(f"/api/workers/{wid + 1000}/evidence/{p['id']}/custody").status_code == 404


def test_auth_guard_called(client, wid, monkeypatch):
    from fastapi import HTTPException
    from app import auth
    seen = []

    def deny(request, worker_id):
        seen.append(worker_id)
        raise HTTPException(403, "no")
    monkeypatch.setattr(auth, "require_worker_access", deny)
    p = "/api/workers/%d/evidence" % wid
    assert client.get(p).status_code == 403
    assert client.get(p + "/summary").status_code == 403
    assert client.get(p + "/certificate").status_code == 403
    assert client.get(p + "/1/file").status_code == 403
    assert client.get(p + "/1/custody").status_code == 403
    assert client.post(p + "/1/withdraw").status_code == 403
    assert client.post(p + "/photo", data={"kind": "other"},
                       files={"file": ("p.jpg", JPEG, "image/jpeg")}).status_code == 403
    assert client.post("/api/workers/%d/entries/1/witness" % wid).status_code == 403
    assert len(seen) == 8


# ------------------------------------------------------------------ witnesses

def test_witness_flow(client, conn, wid):
    e = save_entry(client, wid)
    w = client.post(f"/api/workers/{wid}/entries/{e['id']}/witness").json()
    code = w["code"]
    assert len(code) == 6 and set(code) <= set(ev.WITNESS_ALPHABET)
    assert w["share_path"] == f"/witness.html?code={code}"

    info = client.get(f"/api/witness/{code.lower()}").json()   # case-insensitive
    assert info["entry"]["site"] == "Tower A" and info["worker_first_name"] == "Ravi"
    assert info["confirmed"] is False
    assert "phone" not in str(info).lower() and "worker_id" not in info["entry"]

    voice = b"WITNESSVOICE" * 20
    r = client.post(f"/api/witness/{code}/confirm", data={"name": "Mohan", "phone": "9876543221",
                                                         "client_sha256": sha(voice)},
                    files={"voice": ("v.webm", voice, "audio/webm")})
    assert r.status_code == 200, r.text
    vid = r.json()["voice_evidence_id"]
    row = conn.execute("SELECT kind, entry_id, worker_id, hash_match, sha256 FROM evidence WHERE id=?",
                       (vid,)).fetchone()
    assert row["kind"] == "witness_voice" and row["entry_id"] == e["id"] and row["worker_id"] == wid
    assert row["hash_match"] == 1 and row["sha256"] == sha(voice)
    wrow = conn.execute("SELECT * FROM witnesses WHERE code=?", (code,)).fetchone()
    assert wrow["name"] == "Mohan" and wrow["phone_masked"] == "XXXXXXXX21"
    assert "9876543221" not in str(wrow) and wrow["confirmed_at"] and wrow["voice_evidence_id"] == vid

    again = client.post(f"/api/witness/{code}/confirm", data={"name": "Mohan"})
    assert again.status_code == 409
    assert client.get(f"/api/witness/{code}").json()["confirmed"] is True

    listing = client.get(f"/api/workers/{wid}/entries/{e['id']}/witnesses").json()
    assert listing[0]["name"] == "Mohan"
    s = client.get(f"/api/workers/{wid}/evidence/summary").json()
    assert s["by_entry"][str(e["id"])]["witnesses"] == 1 and s["totals"]["witnesses"] == 1


def test_witness_tap_confirm_without_voice_and_validation(client, wid):
    e = save_entry(client, wid)
    code = client.post(f"/api/workers/{wid}/entries/{e['id']}/witness").json()["code"]
    assert client.post(f"/api/witness/{code}/confirm", data={"name": "  "}).status_code == 422
    assert client.post(f"/api/witness/{code}/confirm", data={"name": "Sita"}).json()["voice_evidence_id"] is None
    assert client.get("/api/witness/ZZZZZZ").status_code == 404
    other_entry = client.post(f"/api/workers/{wid}/entries/424242/witness")
    assert other_entry.status_code == 404


def test_witness_voice_cap_and_expiry(client, conn, wid):
    e = save_entry(client, wid)
    code = client.post(f"/api/workers/{wid}/entries/{e['id']}/witness").json()["code"]
    big = client.post(f"/api/witness/{code}/confirm", data={"name": "M"},
                      files={"voice": ("v.webm", b"x" * (2 * 1024 * 1024 + 1), "audio/webm")})
    assert big.status_code == 413
    conn.execute("UPDATE witnesses SET created_at='2020-01-01T00:00:00+00:00' WHERE code=?", (code,))
    assert client.post(f"/api/witness/{code}/confirm", data={"name": "M"}).status_code == 410
    assert client.get(f"/api/witness/{code}").json()["expired"] is True


# ------------------------------------------------------------------ anchors

def test_merkle_root_deterministic():
    a, b, c = (sha(x) for x in (b"a", b"b", b"c"))
    assert ev.merkle_root([]) is None
    assert ev.merkle_root([a]) == a
    assert ev.merkle_root([a, b, c]) == ev.merkle_root([c, a, b])
    assert ev.merkle_root([a, b]) != ev.merkle_root([a, b, c])


def test_anchor_seal_signature_and_endpoint(client, conn, wid, monkeypatch):
    monkeypatch.setenv("EVIDENCE_SIGNING_KEY", "unit-test-key")
    p = upload(client, wid).json()
    day = p["received_at"][:10]
    pre = client.get("/api/evidence/anchors").json()
    assert pre["signing_key_is_dev_key"] is False
    assert pre["today_provisional"]["leaf_count"] >= 1  # today is not sealed yet
    sealed = client.post("/api/evidence/anchors/seal").json()["anchors"]
    a = next(x for x in sealed if x["anchor_date"] == day)
    assert a["signature_valid"] is True and len(a["merkle_root"]) == 64
    leaves = ev.day_leaves(conn, day)
    assert a["leaf_count"] == len(leaves) and a["merkle_root"] == ev.merkle_root(leaves)
    # idempotent: sealing again does not change the stored anchor
    upload(client, wid, data=PNG)
    again = client.post("/api/evidence/anchors/seal").json()["anchors"]
    assert next(x for x in again if x["anchor_date"] == day)["merkle_root"] == a["merkle_root"]
    got = client.get("/api/evidence/anchors").json()["anchors"]
    assert got[0]["anchor_date"] == day and got[0]["signature_valid"] is True
    # a different key invalidates the signature
    monkeypatch.setenv("EVIDENCE_SIGNING_KEY", "another-key")
    assert client.get("/api/evidence/anchors").json()["anchors"][0]["signature_valid"] is False


def test_anchor_covers_entry_hashes_and_dev_key_flag(client, conn, wid, monkeypatch):
    monkeypatch.delenv("EVIDENCE_SIGNING_KEY", raising=False)
    e = save_entry(client, wid)
    day = e["created_at"][:10]
    assert ev._leaf("N", e["hash"]) in ev.day_leaves(conn, day)
    assert client.get("/api/evidence/anchors").json()["signing_key_is_dev_key"] is True


# ------------------------------------------------------------------ annex + certificate

def test_complaint_has_evidence_annex(client, conn, wid, stt):
    blob = b"ANNEXVOICE" * 30
    aid = transcribe(client, wid, blob, client_hash=sha(blob)).json()["audio_id"]
    e = save_entry(client, wid, audio_id=aid)
    p = upload(client, wid, entry_id=e["id"]).json()
    wc = client.post(f"/api/workers/{wid}/entries/{e['id']}/witness").json()["code"]
    client.post(f"/api/witness/{wc}/confirm", data={"name": "Mohan <b>", "phone": "9000000012"})
    client.post("/api/evidence/anchors/seal")
    html = client.get(f"/api/workers/{wid}/complaint").text
    assert "Evidence annex" in html and "सबूत का परिशिष्ट" in html
    assert sha(blob) in html and p["sha256"] in html and "Voice note" in html and "UPI receipt" in html
    assert "Co-worker confirmations" in html and "Mohan &lt;b&gt;" in html and "XXXXXXXX12" in html
    assert "9000000012" not in html and "Merkle root" in html


def test_annex_empty(client, wid):
    html = client.get(f"/api/workers/{wid}/complaint").text
    assert "Evidence annex" in html and "No evidence recorded" in html


def test_certificate_part_a_and_export_logged(client, wid):
    p = upload(client, wid).json()
    r = client.get(f"/api/workers/{wid}/evidence/certificate")
    assert r.status_code == 200 and r.headers["content-type"].startswith("text/html")
    t = r.text
    assert "s.63(4)" in t and "Part A" in t and "Part B" in t and "NOT COMPLETED" in t
    assert "reviewed by a lawyer" in t and p["sha256"] in t and "SHA-256" in t
    assert "भारतीय साक्ष्य अधिनियम" in t   # worker-language title
    acts = [c["action"] for c in client.get(f"/api/workers/{wid}/evidence/{p['id']}/custody").json()]
    assert acts == ["received", "exported"]


# ------------------------------------------------------------------ voice tools

def run(conn, name, wid, args=None, confirmed=False):
    worker = db.get_worker(conn, wid)
    return agent_tools.run_tool(name, conn, worker, args or {}, confirmed=confirmed)


def test_tools_registered_with_flags():
    for n in ("add_photo_evidence", "list_evidence", "request_witness", "play_my_voice_note"):
        assert n in agent_tools.TOOLS
    assert agent_tools.TOOLS["request_witness"].confirm is True
    assert agent_tools.TOOLS["add_photo_evidence"].confirm is False


def test_tool_add_photo_and_list(client, conn, wid):
    r = run(conn, "add_photo_evidence", wid, {"kind": "upi_receipt"})
    assert r["ok"] and r["ui"] == {"go": "evidence", "evidence_action": "add_photo", "kind": "upi_receipt"}
    assert run(conn, "add_photo_evidence", wid, {"kind": "bogus"})["ui"]["kind"] == "other"
    for lang in ("hi-IN", "bn-IN", "od-IN", "ta-IN", "te-IN", "kn-IN", "ml-IN", "en-IN"):
        assert agent_tools.speak_text(r, lang)
    r0 = run(conn, "list_evidence", wid)
    assert "No evidence" in agent_tools.speak_text(r0, "en-IN")
    upload(client, wid)
    r1 = run(conn, "list_evidence", wid)
    assert "1 photos" in agent_tools.speak_text(r1, "en-IN") and "1 " in agent_tools.speak_text(r1, "hi-IN")


def test_tool_request_witness_confirm_flow(client, conn, wid):
    nope = run(conn, "request_witness", wid)
    assert nope["ok"] is False
    e = save_entry(client, wid)
    pre = run(conn, "request_witness", wid)
    assert pre["ok"] and pre["data"]["pending"]["args"] == {"entry_id": e["id"]}
    assert "2026-03-02" in agent_tools.speak_text(pre, "en-IN")
    before = conn.execute("SELECT COUNT(*) AS n FROM witnesses WHERE entry_id=?", (e["id"],)).fetchone()["n"]
    assert before == 0                                    # preview wrote nothing
    done = run(conn, "request_witness", wid, pre["data"]["pending"]["args"], confirmed=True)
    code = done["data"]["code"]
    assert done["ui"]["evidence_action"] == "share_witness" and done["ui"]["code"] == code
    assert " ".join(code) in agent_tools.speak_text(done, "hi-IN")


def test_tool_play_voice_note(client, conn, wid, stt):
    assert run(conn, "play_my_voice_note", wid)["ok"] is False
    aid = transcribe(client, wid).json()["audio_id"]
    r = run(conn, "play_my_voice_note", wid)
    assert r["ok"] and r["ui"] == {"go": "evidence", "evidence_action": "play", "evidence_id": aid}
    assert run(conn, "play_my_voice_note", wid, {"evidence_id": aid + 999})["ok"] is False


def test_all_evidence_text_has_eight_languages():
    from app import evidence_text as t
    for table in list(t.SPEAK.values()) + list(t.LABELS.values()):
        assert set(table) == set(t.LANGS) and all(v.strip() for v in table.values())
