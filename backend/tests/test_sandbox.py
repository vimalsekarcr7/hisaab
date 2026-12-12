"""sandbox: "Try it yourself" copies of the demo diary (backend/app/sandbox.py, routes/sandbox.py)."""
from datetime import datetime, timedelta, timezone

import pytest

from app import casework, db, demo_reset, engagements, identity, ledger, proof, sandbox, usage

H = {"Authorization": "Bearer "}


def start(client, lang="hi-IN", **kw):
    r = client.post("/api/sandbox/start", json={"language": lang}, **kw)
    assert r.status_code == 200, r.text
    return r.json()


def demo(conn):
    return identity.worker_by_hisaab_id(conn, identity.DEMO_HISAAB_ID)


def snapshot(conn, w):
    s = ledger.summary(conn, w)
    eng = engagements.current(conn, w["id"])
    a = proof.assess(conn, w, eng, "en-IN")
    n = lambda t: conn.execute(f"SELECT COUNT(*) AS n FROM {t} WHERE worker_id=?", (w["id"],)).fetchone()["n"]
    return {"owed": s["net_owed"], "overdue": s["overdue"]["amount"], "hours": s["total_hours"],
            "paid": s["total_paid"], "pending": s["total_pending"], "chain": s["chain_valid"],
            "entries": n("entries"), "engagements": n("engagements"), "evidence": n("evidence"),
            "chain_links": n("chain_links"), "terms": n("hiring_terms"),
            "proof": (a["level"], a["score"]), "flags": s.get("flags") or s.get("alerts")}


def worker_id_tables(conn):
    rows = conn.execute("SELECT DISTINCT m.name AS t FROM sqlite_master m, pragma_table_info(m.name) p "
                        "WHERE m.type='table' AND p.name='worker_id'").fetchall() if conn.dialect == "sqlite" else \
        conn.execute("SELECT DISTINCT table_name AS t FROM information_schema.columns "
                     "WHERE table_schema='public' AND column_name='worker_id'").fetchall()
    return [r["t"] for r in rows]


def leftovers(conn, wid):
    return {t: n for t in worker_id_tables(conn)
            if (n := conn.execute(f"SELECT COUNT(*) AS n FROM {t} WHERE worker_id=?", (wid,)).fetchone()["n"])}


def clean_all(conn):
    for r in conn.execute("SELECT id FROM workers WHERE is_sandbox=1").fetchall():
        sandbox.purge(conn, r["id"])


@pytest.fixture(autouse=True)
def _clean(client, conn):
    clean_all(conn)
    yield
    clean_all(conn)


# ------------------------------------------------------------------ the copy

def test_start_creates_an_exact_copy_of_the_demo(client, conn):
    out = start(client, "hi-IN")
    w = db.get_worker(conn, out["worker"]["id"])
    assert w["is_sandbox"] == 1 and w["hisaab_id"].startswith("HS-S") and out["worker"]["hisaab_id"] == w["hisaab_id"]
    assert w["name"] == "रमेश (आपकी कॉपी)" and w["language"] == "hi-IN"
    assert len(out["pin"]) == 4 and out["pin"].isdigit() and out["token"]
    assert out["sandbox"]["ttl_hours"] == 24
    mine, ramesh = snapshot(conn, w), snapshot(conn, demo(conn))
    assert mine == ramesh
    assert mine["owed"] == 650 and mine["overdue"] == 200 and mine["entries"] == 12 and mine["chain"] is True
    assert mine["proof"][0] == "strong" and mine["engagements"] == 2 and mine["evidence"] == 2
    assert mine["chain_links"] == 3 and mine["terms"] == 1
    assert ledger.verify(conn, w["id"])["valid"]
    assert out["consents"]["voice_recordings"] is True and out["consents"]["share_helpdesk"] is False


def test_language_and_name_follow_the_setup_choice(client, conn):
    out = start(client, "en-IN")
    assert out["worker"]["language"] == "en-IN" and out["worker"]["name"] == "Ramesh (your copy)"
    assert start(client, "xx-IN")["worker"]["language"] == "hi-IN"       # unknown language -> Hindi


def test_unique_ids_pins_tokens_and_independent_copies(client, conn):
    a, b = start(client), start(client)
    assert a["worker"]["hisaab_id"] != b["worker"]["hisaab_id"] and a["token"] != b["token"]
    assert a["worker"]["id"] != b["worker"]["id"]
    # changing one copy does not change the other (or Ramesh)
    r = client.post("/api/entries", json={"worker_id": a["worker"]["id"], "work_date": "2026-12-01", "hours": 8,
                                          "amount_paid": 100, "amount_pending": 600})
    assert r.status_code == 200, r.text
    assert snapshot(conn, db.get_worker(conn, b["worker"]["id"]))["owed"] == 650
    assert snapshot(conn, demo(conn))["owed"] == 650
    assert snapshot(conn, db.get_worker(conn, a["worker"]["id"]))["owed"] != 650


def test_pins_are_random_and_hashed(client, conn):
    pins = set()
    for _ in range(6):
        out = start(client)
        pins.add(out["pin"])
        cr = identity.credentials(conn, out["worker"]["id"])
        assert out["pin"] not in (cr["pin_hash"], cr["salt"]) and identity.check_pin(out["pin"], cr["pin_hash"], cr["salt"])
    assert len(pins) >= 3


def test_login_with_the_shown_pin_and_token_works(client, conn):
    out = start(client)
    hid = out["worker"]["hisaab_id"]
    ok = client.post("/api/identity/login", json={"hisaab_id": hid, "pin": out["pin"]})
    assert ok.status_code == 200 and ok.json()["worker"]["id"] == out["worker"]["id"]
    bad = "0000" if out["pin"] != "0000" else "1111"
    assert client.post("/api/identity/login", json={"hisaab_id": hid, "pin": bad}).status_code == 401
    me = client.get("/api/identity/me", headers={"Authorization": "Bearer " + out["token"]})
    assert me.status_code == 200


@pytest.mark.auth
def test_token_authorises_only_its_own_copy(client, conn):
    a, b = start(client), start(client)
    ha = {"Authorization": "Bearer " + a["token"]}
    assert client.get(f"/api/workers/{a['worker']['id']}/summary", headers=ha).json()["net_owed"] == 650
    assert client.get(f"/api/workers/{a['worker']['id']}/summary").status_code == 401
    assert client.get(f"/api/workers/{b['worker']['id']}/summary", headers=ha).status_code in (401, 403)


def test_shared_phone_profile_data_is_the_normal_login_payload(client, conn):
    out = start(client)
    for k in ("token", "expires_at", "worker", "consents", "discreet", "has_duress"):
        assert k in out                      # same payload as /identity/login: the profile switcher stores it


# ------------------------------------------------------------------ isolation

def test_isolation_from_the_helpdesk_dashboard_and_demo_reset(client, conn):
    before = client.get("/api/casework/workers").json()
    cases_before = client.get("/api/casework/cases").json()
    out = start(client)
    wid = out["worker"]["id"]
    assert not casework.is_linked(conn, wid, "demo")
    assert conn.execute("SELECT COUNT(*) AS n FROM cases WHERE worker_id=?", (wid,)).fetchone()["n"] == 0
    assert client.get("/api/casework/workers").json() == before
    assert client.get("/api/casework/cases").json() == cases_before
    # demo reset leaves the copy alone (even when the copy was changed)
    client.post("/api/entries", json={"worker_id": wid, "work_date": "2026-12-01", "hours": 8,
                                      "amount_paid": 100, "amount_pending": 600})
    mine = snapshot(conn, db.get_worker(conn, wid))
    hashes = [e["hash"] for e in ledger.list_entries(conn, wid)]
    res = demo_reset.demo_reset(conn)
    assert res["balance"] == 650 and res["hisaab_id"] == "HS-1001"
    assert snapshot(conn, db.get_worker(conn, wid)) == mine
    assert [e["hash"] for e in ledger.list_entries(conn, wid)] == hashes
    assert db.get_worker(conn, wid)["language"] == "hi-IN" and db.get_worker(conn, wid)["is_sandbox"] == 1


def test_the_demo_worker_is_not_a_sandbox_and_keeps_its_numbers(conn):
    d = demo(conn)
    assert d["is_sandbox"] == 0 and d["hisaab_id"] == "HS-1001"
    s = snapshot(conn, d)
    assert s["owed"] == 650 and s["overdue"] == 200 and s["entries"] == 12


# ------------------------------------------------------------------ clean-up

def test_cleanup_after_24_hours_removes_every_row(client, conn):
    out = start(client)
    wid = out["worker"]["id"]
    created = datetime.fromisoformat(db.get_worker(conn, wid)["created_at"])
    # touch more tables: a voice-usage row, a session, a witness link, rate-limit bucket
    usage.record("stt", wid)
    conn.execute("INSERT INTO rate_limits (bucket, window_start, count) VALUES (?,?,1)", (f"agent:w:{wid}", 1))
    assert leftovers(conn, wid)
    r = sandbox.cleanup(conn, now=created + timedelta(hours=23, minutes=59))
    assert r == {"expired": 0, "capped": 0} and db.get_worker(conn, wid)
    r = sandbox.cleanup(conn, now=created + timedelta(hours=24, seconds=1))
    assert r["expired"] == 1
    assert db.get_worker(conn, wid) is None and leftovers(conn, wid) == {}
    assert conn.execute("SELECT COUNT(*) AS n FROM sessions WHERE kind='worker' AND subject_id=?", (wid,)).fetchone()["n"] == 0
    assert conn.execute("SELECT COUNT(*) AS n FROM audit_log WHERE worker_id=?", (wid,)).fetchone()["n"] == 0
    assert conn.execute("SELECT COUNT(*) AS n FROM rate_limits WHERE bucket=?", (f"agent:w:{wid}",)).fetchone()["n"] == 0
    for sql in ("SELECT COUNT(*) AS n FROM evidence_custody WHERE evidence_id NOT IN (SELECT id FROM evidence)",
                "SELECT COUNT(*) AS n FROM entry_members WHERE entry_id NOT IN (SELECT id FROM entries)"):
        assert conn.execute(sql).fetchone()["n"] == 0
    assert client.post("/api/identity/login", json={"hisaab_id": out["worker"]["hisaab_id"], "pin": out["pin"]}).status_code == 404


def test_start_cleans_up_expired_copies_lazily(client, conn, monkeypatch):
    old = start(client)
    later = datetime.now(timezone.utc) + timedelta(hours=25)
    monkeypatch.setattr(sandbox, "_now", lambda: later.replace(microsecond=0))
    new = start(client)
    assert db.get_worker(conn, old["worker"]["id"]) is None
    assert db.get_worker(conn, new["worker"]["id"])


def test_cleanup_never_touches_ramesh_or_real_workers(client, conn):
    real = client.post("/api/workers", json={"name": "Real", "language": "bn-IN", "city": "Kochi"}).json()
    client.post("/api/entries", json={"worker_id": real["id"], "work_date": "2020-01-02", "hours": 8, "amount_paid": 500})
    conn.execute("UPDATE workers SET created_at=? WHERE id=?", ("2020-01-01T00:00:00+00:00", real["id"]))
    d = demo(conn)
    conn.execute("UPDATE workers SET created_at=? WHERE id=?", ("2020-01-01T00:00:00+00:00", d["id"]))
    try:
        start(client)
        far = datetime.now(timezone.utc) + timedelta(days=400)
        sandbox.cleanup(conn, now=far)
        assert db.get_worker(conn, real["id"]) and len(ledger.list_entries(conn, real["id"])) == 1
        assert demo(conn) and snapshot(conn, demo(conn))["owed"] == 650
        assert sandbox.purge(conn, d["id"]) is False and sandbox.purge(conn, real["id"]) is False
        assert conn.execute("SELECT COUNT(*) AS n FROM workers WHERE is_sandbox=1").fetchone()["n"] == 0
    finally:
        conn.execute("UPDATE workers SET created_at=? WHERE id=?", (d["created_at"], d["id"]))


def test_purge_refuses_a_flagged_worker_without_the_sandbox_id_series(client, conn):
    real = client.post("/api/workers", json={"name": "Flagged", "language": "hi-IN", "city": "Kochi"}).json()
    conn.execute("UPDATE workers SET is_sandbox=1, hisaab_id=? WHERE id=?", ("HS-9999", real["id"]))
    assert sandbox.purge(conn, real["id"]) is False
    conn.execute("UPDATE workers SET is_sandbox=0 WHERE id=?", (real["id"],))


def test_cap_removes_the_oldest(client, conn, monkeypatch):
    monkeypatch.setenv("SANDBOX_MAX", "3")
    ids = [start(client)["worker"]["id"] for _ in range(5)]
    live = [r["id"] for r in conn.execute("SELECT id FROM workers WHERE is_sandbox=1 ORDER BY id").fetchall()]
    assert live == ids[-3:]
    assert demo(conn)


def test_cleanup_cron_hook_runs_with_the_daily_reminders(client, conn):
    wid = start(client)["worker"]["id"]
    conn.execute("UPDATE workers SET created_at=? WHERE id=?", ("2020-01-01T00:00:00+00:00", wid))
    r = client.post("/api/whatsapp/reminders/run")        # tests run without caseworker enforcement
    assert r.status_code == 200, r.text
    assert db.get_worker(conn, wid) is None


# ------------------------------------------------------------------ limits and quotas

@pytest.mark.ratelimit
def test_rate_limit_per_ip_per_hour(client, conn, monkeypatch):
    monkeypatch.setenv("SANDBOX_RATE_IP", "2")
    ip = {"X-Forwarded-For": "10.9.8.7"}
    start(client, headers=ip)
    start(client, headers=ip)
    r = client.post("/api/sandbox/start", json={"language": "en-IN"}, headers=ip)
    assert r.status_code == 429 and r.json()["error"] == "rate_limited" and r.json()["retry_after"] > 0
    assert client.post("/api/sandbox/start", json={"language": "en-IN"},
                       headers={"X-Forwarded-For": "10.9.8.8"}).status_code == 200      # another IP is fine


@pytest.mark.ratelimit
def test_default_rate_limit_is_generous_for_a_venue(client, conn):
    assert sandbox.rate_ip() == 60


def test_sandbox_workers_have_the_normal_quotas_and_a_lower_voice_cap(client, conn, monkeypatch):
    out = start(client)
    wid = out["worker"]["id"]
    plain = client.post("/api/workers", json={"name": "Plain", "language": "hi-IN", "city": "Kochi"}).json()["id"]
    assert usage.preflight("stt", wid) is None
    usage.record("stt", wid, calls=39)
    usage.record("stt", plain, calls=39)
    assert usage.preflight("stt", wid) is None
    usage.record("stt", wid)
    usage.record("stt", plain)
    assert usage.preflight("stt", wid) == "quota_stt"          # default 40 turns for a sandbox
    assert usage.preflight("stt", plain) is None               # a normal worker still has 80
    monkeypatch.setenv("SANDBOX_VOICE_TURNS_PER_DAY", "100")
    assert usage.preflight("stt", wid) is None                 # never above the normal quota's cap logic: min(80, 100)
    usage.record("stt", wid, calls=40)
    assert usage.preflight("stt", wid) == "quota_stt"          # the normal 80 still applies
    monkeypatch.setenv("TTS_CHARS_PER_WORKER_DAY", "5")
    usage.record("tts", wid, units=9)
    assert usage.preflight("tts", wid) == "quota_tts"          # per-worker quotas apply to sandboxes


def test_start_is_refused_when_demo_data_is_off(client, monkeypatch):
    from app.config import settings
    monkeypatch.setattr(type(settings), "demo_seed", property(lambda self: False))
    assert client.post("/api/sandbox/start", json={"language": "hi-IN"}).status_code == 404
