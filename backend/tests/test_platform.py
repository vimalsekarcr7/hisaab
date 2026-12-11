"""Platform: offline-sync idempotency (client_id), /api/platform/info, PWA files at the root."""
import uuid

from app import ledger


def _entry(**kw):
    e = {"worker_id": 1, "transcript": "offline test", "work_date": "2026-03-01",
         "hours": 8, "amount_paid": 500, "amount_pending": 0}
    e.update(kw)
    return e


def test_info_endpoint(client):
    r = client.get("/api/platform/info")
    assert r.status_code == 200
    j = r.json()
    assert j["db"] in ("sqlite", "postgres")
    assert j["version"] and "build" in j
    assert "password" not in r.text.lower() and "postgres://" not in r.text


def test_client_id_saved_and_duplicate_rejected(client):
    cid = str(uuid.uuid4())
    r1 = client.post("/api/entries", json=_entry(client_id=cid))
    assert r1.status_code == 200, r1.text
    first = r1.json()
    assert first["client_id"] == cid
    r2 = client.post("/api/entries", json=_entry(client_id=cid))
    assert r2.status_code == 409
    body = r2.json()
    assert body["error"] == "duplicate"
    assert body["entry_id"] == first["id"]
    rows = [e for e in client.get("/api/workers/1/entries").json() if e.get("client_id") == cid]
    assert len(rows) == 1
    assert client.get("/api/workers/1/verify").json()["valid"] is True


def test_entries_without_client_id_still_work(client):
    a = client.post("/api/entries", json=_entry(transcript="a"))
    b = client.post("/api/entries", json=_entry(transcript="b"))
    assert a.status_code == 200 and b.status_code == 200
    assert a.json().get("client_id") is None


def test_client_id_too_long(client):
    r = client.post("/api/entries", json=_entry(client_id="x" * 200))
    assert r.status_code == 422


def test_save_entry_via_ledger_stores_client_id(conn):
    from app import db
    worker = db.get_worker(conn, 1)
    cid = str(uuid.uuid4())
    saved = ledger.save_entry(conn, worker, _entry(client_id=cid))
    row = conn.execute("SELECT client_id FROM entries WHERE id=?", (saved["id"],)).fetchone()
    assert row["client_id"] == cid


def test_service_worker_served(client):
    r = client.get("/sw.js")
    assert r.status_code == 200
    assert "javascript" in r.headers["content-type"]
    assert "no-cache" in r.headers["cache-control"]
    assert r.headers.get("service-worker-allowed") == "/"
    assert "addEventListener('fetch'" in r.text


def test_manifest_served(client):
    r = client.get("/manifest.webmanifest")
    assert r.status_code == 200
    assert "manifest+json" in r.headers["content-type"]
    m = r.json()
    assert m["name"] == "Hisaab" and m["display"] == "standalone"
    assert m["theme_color"] == "#C2410C" and m["background_color"] == "#FEF3C7"
    sizes = {i["sizes"] for i in m["icons"]}
    assert {"192x192", "512x512"} <= sizes
    assert any(i.get("purpose") == "maskable" for i in m["icons"])
    for i in m["icons"]:
        assert client.get(i["src"]).status_code == 200


def test_index_links_manifest(client):
    html = client.get("/").text
    assert 'rel="manifest"' in html and "apple-touch-icon" in html
