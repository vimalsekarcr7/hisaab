"""Foundation contract tests: migrations, Conn wrapper, hooks, new columns, tool registry, auth."""
import json
import os
import sqlite3

import pytest

from app import agent_tools, auth, db, hooks, ledger, sarvam

PG = bool(os.environ.get("TEST_DATABASE_URL"))


def _worker(conn, lang="hi-IN"):
    wid = conn.insert("INSERT INTO workers (name,language,city,created_at) VALUES ('F',?,'Bengaluru','2026-01-01')",
                      (lang,))
    return db.get_worker(conn, wid)


# ------------------------------------------------------------- migrations

def test_split_statements_and_ddl_translation():
    sql = "-- c;\nCREATE TABLE a (id INTEGER PRIMARY KEY AUTOINCREMENT, b BLOB, c REAL, d TEXT DEFAULT 'x;y');\nINSERT INTO a (d) VALUES ('it''s;ok');"
    parts = db.split_statements(sql)
    assert len(parts) == 2 and "'x;y'" in parts[0] and "it''s;ok" in parts[1]
    pg = db.to_postgres_ddl(parts[0])
    assert "BIGSERIAL PRIMARY KEY" in pg and "BYTEA" in pg and "DOUBLE PRECISION" in pg
    assert "REAL" not in pg and "BLOB" not in pg


def test_migrations_recorded_in_order(client, conn):
    names = [r["name"] for r in conn.execute("SELECT name FROM schema_migrations").fetchall()]
    files = [p.name for p in db.migration_files()]
    assert names == files and names[0] == "001_base.sql" and "002_foundation.sql" in names
    assert {"010_ledger.sql", "020_evidence.sql", "030_identity.sql", "040_casework.sql",
            "050_voice_agent.sql", "060_platform.sql"} <= set(names)


def test_migrations_run_once(conn, tmp_path, monkeypatch):
    mdir = tmp_path / "m"
    mdir.mkdir()
    (mdir / "002_b.sql").write_text("INSERT INTO mig_probe (v) VALUES ('b');")
    (mdir / "001_a.sql").write_text("CREATE TABLE IF NOT EXISTS mig_probe (id INTEGER PRIMARY KEY AUTOINCREMENT, v TEXT);")
    monkeypatch.setattr(db, "MIGRATIONS_DIR", mdir)
    # the real migrations are already recorded; ours are new names
    first = db.run_migrations(conn)
    second = db.run_migrations(conn)
    assert first == ["001_a.sql", "002_b.sql"] and second == []
    assert conn.execute("SELECT COUNT(*) AS n FROM mig_probe").fetchone()["n"] == 1
    conn.execute("DROP TABLE mig_probe")
    conn.execute("DELETE FROM schema_migrations WHERE name IN ('001_a.sql','002_b.sql')")


# ------------------------------------------------------------- Conn wrapper

def test_conn_execute_insert_and_dicts(conn):
    wid = conn.insert("INSERT INTO workers (name,language,city,created_at) VALUES (?,?,?,?)",
                      ("Dict", "hi-IN", "Chennai", "2026-01-01"))
    assert isinstance(wid, int) and wid > 0
    row = conn.execute("SELECT * FROM workers WHERE id=?", (wid,)).fetchone()
    assert isinstance(row, dict) and row["name"] == "Dict"
    assert conn.execute("SELECT * FROM workers WHERE id=?", (-5,)).fetchone() is None
    rows = conn.execute("SELECT * FROM workers WHERE name LIKE 'Di%'").fetchall()
    assert rows and all(isinstance(r, dict) for r in rows)
    assert conn.execute("UPDATE workers SET phone=? WHERE id=?", ("1", wid)).rowcount == 1
    assert conn.dialect == ("postgres" if PG else "sqlite")


def test_transaction_commit_and_rollback(conn):
    wid = _worker(conn)["id"]
    with conn.transaction():
        conn.execute("UPDATE workers SET phone='a' WHERE id=?", (wid,))
    assert conn.execute("SELECT phone FROM workers WHERE id=?", (wid,)).fetchone()["phone"] == "a"
    with pytest.raises(RuntimeError):
        with conn.transaction():
            conn.execute("UPDATE workers SET phone='b' WHERE id=?", (wid,))
            raise RuntimeError("boom")
    assert conn.execute("SELECT phone FROM workers WHERE id=?", (wid,)).fetchone()["phone"] == "a"
    with conn.transaction():          # nested joins outer
        with conn.transaction():
            conn.lock_worker(wid)


def test_concurrent_saves_never_fork_chain(client):
    import threading
    with db.get_conn() as c:
        w = _worker(c)
    errors = []

    def go(i):
        try:
            with db.get_conn() as c:
                ledger.add_entry(c, w, {"work_date": "2026-11-01", "hours": 8, "amount_paid": 100 + i})
        except Exception as e:  # pragma: no cover
            errors.append(e)

    ts = [threading.Thread(target=go, args=(i,)) for i in range(8)]
    [t.start() for t in ts]
    [t.join() for t in ts]
    assert not errors
    with db.get_conn() as c:
        v = ledger.verify(c, w["id"])
    assert v["valid"] and v["entries"] == 8


# ------------------------------------------------------------- entries: new columns

def test_entries_accept_new_columns_and_meta(client):
    wid = client.post("/api/workers", json={"name": "Col", "language": "hi-IN", "city": "Kochi"}).json()["id"]
    r = client.post("/api/entries", json={"worker_id": wid, "hours": 8, "amount_paid": 500,
                                          "entry_type": "work", "engagement_id": None,
                                          "audio_id": None, "meta": {"a": 1, "b": ["x"]}})
    assert r.status_code == 200, r.text
    saved = r.json()
    assert saved["entry_type"] == "work" and saved["meta"] == {"a": 1, "b": ["x"]}
    row = client.get(f"/api/workers/{wid}/entries").json()[0]
    assert row["meta"] == {"a": 1, "b": ["x"]} and row["engagement_id"] is None
    assert client.get(f"/api/workers/{wid}/verify").json()["valid"]


def test_hash_unchanged_by_extension_columns(conn):
    w = _worker(conn)
    base = {"work_date": "2026-11-01", "hours": 8, "amount_paid": 500}
    a = ledger.add_entry(conn, w, base, created_at="2026-11-01T00:00:00+00:00")
    w2 = _worker(conn)
    b = ledger.add_entry(conn, w2, {**base, "entry_type": "work", "meta": {"k": 1}},
                         created_at="2026-11-01T00:00:00+00:00")
    # different worker ids -> different hash, but recomputing from stored rows must verify
    assert ledger.verify(conn, w["id"])["valid"] and ledger.verify(conn, w2["id"])["valid"]
    assert a["hash"] != b["hash"]
    assert ledger.HASHED_FIELDS == [
        "worker_id", "work_date", "site", "contractor", "start_time", "end_time", "hours",
        "amount_paid", "amount_pending", "advance", "notes", "transcript", "language",
        "latitude", "longitude", "expected_wage", "shortfall", "created_at"]


def test_other_entry_types_skip_empty_rule(client):
    wid = client.post("/api/workers", json={"name": "T", "language": "hi-IN", "city": "Kochi"}).json()["id"]
    assert client.post("/api/entries", json={"worker_id": wid}).status_code == 422
    r = client.post("/api/entries", json={"worker_id": wid, "entry_type": "no_work", "notes": "rain"})
    assert r.status_code == 200 and r.json()["entry_type"] == "no_work"


def test_extra_keys_reach_hooks(client):
    seen = {}

    def before(conn, worker, data):
        seen["data"] = dict(data)
        data["notes"] = "mutated-by-hook"

    hooks.before_entry_save.append(before)
    try:
        wid = client.post("/api/workers", json={"name": "X", "language": "hi-IN", "city": "Kochi"}).json()["id"]
        r = client.post("/api/entries", json={"worker_id": wid, "hours": 8, "custom_feature_field": 42})
        assert r.json()["notes"] == "mutated-by-hook"
        assert seen["data"]["custom_feature_field"] == 42
    finally:
        hooks.before_entry_save.remove(before)


# ------------------------------------------------------------- hooks

def test_save_and_summary_and_complaint_hooks(client):
    calls = []
    hooks.before_entry_save.append(lambda c, w, d: calls.append("before"))
    hooks.after_entry_save.append(lambda c, w, e: calls.append(("after", e["id"])))
    hooks.summary_extras.append(lambda c, w, s: s.__setitem__("extra", 7))
    hooks.complaint_sections.append(lambda c, w, ol: f"<section id='x-{ol}'>EXTRA-SECTION</section>")
    try:
        wid = client.post("/api/workers", json={"name": "H", "language": "hi-IN", "city": "Kochi"}).json()["id"]
        saved = client.post("/api/entries", json={"worker_id": wid, "hours": 8}).json()
        assert calls == ["before", ("after", saved["id"])]
        assert client.get(f"/api/workers/{wid}/summary").json()["extra"] == 7
        html = client.get(f"/api/workers/{wid}/complaint").text
        assert "EXTRA-SECTION" in html and "x-ml-IN" in html
    finally:
        hooks.before_entry_save.pop(); hooks.after_entry_save.pop()
        hooks.summary_extras.pop(); hooks.complaint_sections.pop()


def test_after_entry_save_failure_rolls_back(client):
    def boom(c, w, e):
        raise RuntimeError("nope")

    hooks.after_entry_save.append(boom)
    try:
        wid = client.post("/api/workers", json={"name": "R", "language": "hi-IN", "city": "Kochi"}).json()["id"]
        with pytest.raises(RuntimeError):
            client.post("/api/entries", json={"worker_id": wid, "hours": 8})
    finally:
        hooks.after_entry_save.remove(boom)
    assert client.get(f"/api/workers/{wid}/entries").json() == []


def test_before_save_can_reject(client):
    from fastapi import HTTPException

    def reject(c, w, d):
        raise HTTPException(409, "blocked")

    hooks.before_entry_save.append(reject)
    try:
        wid = client.post("/api/workers", json={"name": "B", "language": "hi-IN", "city": "Kochi"}).json()["id"]
        assert client.post("/api/entries", json={"worker_id": wid, "hours": 8}).status_code == 409
    finally:
        hooks.before_entry_save.remove(reject)


def test_after_transcribe_hook(client, monkeypatch):
    monkeypatch.setenv("SARVAM_API_KEY", "test-key-123")
    monkeypatch.setattr("app.audio.to_wav16k", lambda raw, name: (raw, "a.wav", "audio/wav"))
    monkeypatch.setattr(sarvam, "stt", lambda *a, **k: {"transcript": "namaste", "language_code": "hi-IN"})
    got = {}

    def hook(raw, mime, worker_id, result):
        got.update(raw=raw, mime=mime, worker_id=worker_id)
        result["audio_id"] = 99

    hooks.after_transcribe.append(hook)
    try:
        r = client.post("/api/transcribe", files={"audio": ("r.webm", b"abc", "audio/webm")},
                        data={"language": "hi-IN", "worker_id": "1"})
    finally:
        hooks.after_transcribe.remove(hook)
    assert r.status_code == 200, r.text
    assert r.json()["audio_id"] == 99 and r.json()["transcript"] == "namaste"
    assert got == {"raw": b"abc", "mime": "audio/webm", "worker_id": 1}


# ------------------------------------------------------------- feature routers + auth

def test_feature_pings(client):
    for path in ("ledger", "evidence", "identity", "casework", "voice-agent", "platform"):
        assert client.get(f"/api/{path}/ping").json()["ok"] is True


def test_require_worker_access_is_called_everywhere(client, monkeypatch):
    from fastapi import HTTPException

    def deny(request, worker_id):
        raise HTTPException(403, "denied")

    monkeypatch.setattr(auth, "require_worker_access", deny)
    for method, url, kw in [
        ("get", "/api/workers/1", {}), ("get", "/api/workers/1/entries", {}),
        ("get", "/api/workers/1/summary", {}), ("get", "/api/workers/1/verify", {}),
        ("get", "/api/workers/1/complaint", {}), ("get", "/api/workers/1/complaint/summary", {}),
        ("post", "/api/entries", {"json": {"worker_id": 1, "hours": 8}}),
        ("post", "/api/extract", {"json": {"worker_id": 1, "transcript": "x"}}),
        ("post", "/api/transcribe", {"files": {"audio": ("a.webm", b"a", "audio/webm")}, "data": {"worker_id": "1"}}),
    ]:
        r = getattr(client, method)(url, **kw)
        assert r.status_code == 403, (url, r.status_code)


def test_require_caseworker_placeholder():
    assert auth.require_caseworker(None)["org"] == "demo"


# ------------------------------------------------------------- agent tools

def test_registry_has_starter_tools():
    assert {"get_balance", "log_work_entry", "open_screen"} <= set(agent_tools.TOOLS)
    t = agent_tools.TOOLS["log_work_entry"]
    assert t.confirm and t.commit and t.examples
    assert not agent_tools.TOOLS["get_balance"].confirm
    specs = agent_tools.tool_specs()
    assert {s["function"]["name"] for s in specs} >= {"get_balance", "log_work_entry", "open_screen"}
    with pytest.raises(ValueError):
        agent_tools.register(agent_tools.Tool("bad", "d", {"type": "object"}, lambda *a: {}, confirm=True))


def test_tool_get_balance_and_open_screen(client):
    with db.get_conn() as c:
        w = db.get_worker(c, 1)
        r = agent_tools.run_tool("get_balance", c, w)
        assert r["ok"] and r["data"]["days_worked"] == 12 and isinstance(r["speak"], str) and r["speak"]
        r = agent_tools.run_tool("open_screen", c, w, {"screen": "ledger"})
        assert r["ok"] and r["ui"] == {"go": "ledger"} and agent_tools.speak_text(r, "en-IN") == "Ledger"
        assert not agent_tools.run_tool("open_screen", c, w, {"screen": "nope"})["ok"]
        assert agent_tools.run_tool("nope", c, w)["ok"] is False


def test_tool_log_work_entry_preview_then_commit(client):
    with db.get_conn() as c:
        w = _worker(c)
        before = len(ledger.list_entries(c, w["id"]))
        prev = agent_tools.run_tool("log_work_entry", c, w, {
            "transcript": "Aaj 8 ghante kaam kiya, 600 rupaye mile, 200 baaki hai"})
        assert prev["ok"] and prev["speak"] and prev["data"]["needs_confirmation"]
        assert len(ledger.list_entries(c, w["id"])) == before          # preview never writes
        pending = prev["data"]["pending"]
        assert pending["tool"] == "log_work_entry"
        done = agent_tools.run_tool(pending["tool"], c, w, pending["args"], confirmed=True)
        assert done["ok"] and done["data"]["entry"]["amount_paid"] == 600
        assert len(ledger.list_entries(c, w["id"])) == before + 1
        assert ledger.verify(c, w["id"])["valid"]


def test_tool_log_work_entry_needs_details(client):
    with db.get_conn() as c:
        w = _worker(c, "en-IN")
        r = agent_tools.run_tool("log_work_entry", c, w, {"transcript": "hello there"})
        assert r["ok"] is False and "hours" in r["speak"]


def test_seed_repairs_half_finished_demo(monkeypatch):
    """Production hit this: the container was killed after the demo worker was inserted but
    before its diary was written; the next boot must fill the diary, not skip or duplicate."""
    import os, tempfile
    from datetime import date
    from app import db, seed
    path = os.path.join(tempfile.mkdtemp(), "repair.db")
    monkeypatch.setenv("DATABASE_PATH", path)
    monkeypatch.delenv("DATABASE_URL", raising=False)
    db.init_db()
    with db.get_conn() as conn:
        conn.insert("INSERT INTO workers (name, language, city, created_at) VALUES "
                    "('Ramesh Kumar','hi-IN','Bengaluru','2026-01-01')", ())
    seed.seed_demo(date(2026, 12, 11))
    with db.get_conn() as conn:
        assert conn.execute("SELECT COUNT(*) AS n FROM workers").fetchone()["n"] == 1
        assert conn.execute("SELECT COUNT(*) AS n FROM entries").fetchone()["n"] == 12
        assert conn.execute("SELECT COUNT(*) AS n FROM engagements").fetchone()["n"] == 2
    seed.seed_demo(date(2026, 12, 11))  # idempotent
    with db.get_conn() as conn:
        assert conn.execute("SELECT COUNT(*) AS n FROM entries").fetchone()["n"] == 12
