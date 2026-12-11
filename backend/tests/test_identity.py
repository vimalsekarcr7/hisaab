"""Identity, consent, safety. Tests marked `auth` run with real enforcement."""
import itertools
from datetime import timedelta

import pytest

from app import agent_tools, auth, db, identity

auth_on = pytest.mark.auth
_n = itertools.count(1)


def H(tok):
    return {"Authorization": f"Bearer {tok}"}


def register(client, name=None, pin="4321", consents=None, **kw):
    body = {"name": name or f"Worker{next(_n)}", "language": "hi-IN", "city": "Bengaluru", "pin": pin,
            "over18": True, "consents": consents or {}}
    body.update(kw)
    r = client.post("/api/identity/register", json=body)
    assert r.status_code == 200, r.text
    return r.json()


def cw_login(client, org="DEMO", pin="2468"):
    r = client.post("/api/identity/caseworker/login", json={"org_code": org, "pin": pin})
    assert r.status_code == 200, r.text
    return r.json()["token"]


def demo_login(client):
    r = client.post("/api/identity/login", json={"hisaab_id": "HS-1001", "pin": "1234"})
    assert r.status_code == 200, r.text
    return r.json()


@pytest.fixture()
def links(conn):
    """The casework agent owns worker_org_links; create a compatible one if it does not exist yet."""
    pk = "INTEGER PRIMARY KEY AUTOINCREMENT" if conn.dialect == "sqlite" else "BIGSERIAL PRIMARY KEY"
    conn.execute(f"CREATE TABLE IF NOT EXISTS worker_org_links (id {pk}, "
                 "worker_id INTEGER NOT NULL, org_id INTEGER NOT NULL, consented_at TEXT, revoked_at TEXT)")
    org = conn.execute("SELECT id FROM orgs WHERE code='DEMO'").fetchone()["id"]
    if not conn.execute("SELECT 1 AS x FROM worker_org_links WHERE worker_id=1 AND org_id=?", (org,)).fetchone():
        conn.insert("INSERT INTO worker_org_links (worker_id, org_id, consented_at) VALUES (1,?,?)",
                    (org, identity.now_iso()))
    yield
    ids = [r["id"] for r in conn.execute("SELECT w.id AS id FROM workers w WHERE w.hisaab_id IS NOT NULL "
                                         "AND w.hisaab_id<>?", (identity.DEMO_HISAAB_ID,)).fetchall()]
    for i in ids:
        conn.execute("DELETE FROM worker_org_links WHERE worker_id=?", (i,))


# ------------------------------------------------------------------ compatibility (no marker)

def test_enforcement_off_by_default_in_tests(client):
    assert auth.ENFORCE is False
    assert client.get("/api/workers/1/summary").status_code == 200


# ------------------------------------------------------------------ worker identity + tokens

@auth_on
def test_register_login_and_token_guard(client):
    r = register(client, name="Sunita", pin="4821")
    wid, tok = r["worker"]["id"], r["token"]
    assert r["worker"]["hisaab_id"].startswith("HS-")
    assert "pin" not in str(r["worker"]).lower()
    # no token / wrong worker / right worker
    assert client.get(f"/api/workers/{wid}/summary").status_code == 401
    assert client.get(f"/api/workers/{wid}/summary", headers=H("garbage")).status_code == 401
    assert client.get("/api/workers/1/summary", headers=H(tok)).status_code == 403
    assert client.get(f"/api/workers/{wid}/summary", headers=H(tok)).status_code == 200
    assert client.get(f"/api/workers/{wid}/entries", headers=H(tok)).status_code == 200
    # login by Hisaab ID gives a fresh working token
    lg = client.post("/api/identity/login", json={"hisaab_id": r["worker"]["hisaab_id"], "pin": "4821"})
    assert lg.status_code == 200 and lg.json()["token"] != tok
    assert client.get(f"/api/workers/{wid}", headers=H(lg.json()["token"])).status_code == 200
    # writes need the token too
    e = client.post("/api/entries", json={"worker_id": wid, "hours": 8, "amount_paid": 500})
    assert e.status_code == 401
    e = client.post("/api/entries", json={"worker_id": wid, "hours": 8, "amount_paid": 500}, headers=H(tok))
    assert e.status_code == 200


@auth_on
def test_pin_is_hashed_with_salt(client, conn):
    r = register(client, pin="7777")
    c = identity.credentials(conn, r["worker"]["id"])
    assert "7777" not in c["pin_hash"] and len(c["salt"]) >= 16
    r2 = register(client, pin="7777")
    c2 = identity.credentials(conn, r2["worker"]["id"])
    assert c["pin_hash"] != c2["pin_hash"]  # per-user salt
    assert client.get("/api/workers").json()  # public list never exposes credentials
    assert all("pin_hash" not in w for w in client.get("/api/workers").json())


@auth_on
def test_logout_revokes_token(client):
    r = register(client)
    wid, tok = r["worker"]["id"], r["token"]
    assert client.post("/api/identity/logout", headers=H(tok)).status_code == 200
    assert client.get(f"/api/workers/{wid}", headers=H(tok)).status_code == 401


@auth_on
def test_expired_token_rejected(client, conn):
    r = register(client)
    conn.execute("UPDATE sessions SET expires_at=? WHERE subject_id=? AND kind='worker'",
                 (identity.now_iso(timedelta(days=-1)), r["worker"]["id"]))
    assert client.get(f"/api/workers/{r['worker']['id']}", headers=H(r["token"])).status_code == 401


@auth_on
def test_wrong_pin_lockout_after_five(client):
    r = register(client, pin="1111")
    hid = r["worker"]["hisaab_id"]
    for i in range(4):
        x = client.post("/api/identity/login", json={"hisaab_id": hid, "pin": "0000"})
        assert x.status_code == 401 and x.json()["attempts_left"] == 4 - i
    x = client.post("/api/identity/login", json={"hisaab_id": hid, "pin": "0000"})
    assert x.status_code == 429 and x.json()["retry_after"] > 0
    # even the right PIN is refused while locked
    x = client.post("/api/identity/login", json={"hisaab_id": hid, "pin": "1111"})
    assert x.status_code == 429


@auth_on
def test_lockout_expires_and_success_resets_counter(client, conn):
    r = register(client, pin="2222")
    hid, wid = r["worker"]["hisaab_id"], r["worker"]["id"]
    for _ in range(3):
        client.post("/api/identity/login", json={"hisaab_id": hid, "pin": "0000"})
    assert client.post("/api/identity/login", json={"hisaab_id": hid, "pin": "2222"}).status_code == 200
    for _ in range(4):  # counter was reset: 4 more wrong tries do not lock
        client.post("/api/identity/login", json={"hisaab_id": hid, "pin": "0000"})
    assert client.post("/api/identity/login", json={"hisaab_id": hid, "pin": "2222"}).status_code == 200
    for _ in range(5):
        client.post("/api/identity/login", json={"hisaab_id": hid, "pin": "0000"})
    conn.execute("UPDATE auth_lockouts SET locked_until=? WHERE lock_key=?",
                 (identity.now_iso(timedelta(seconds=-1)), f"w:{wid}"))
    assert client.post("/api/identity/login", json={"hisaab_id": hid, "pin": "2222"}).status_code == 200


@auth_on
def test_bad_pin_format_rejected(client):
    r = client.post("/api/identity/register", json={"name": "X", "pin": "12", "over18": True})
    assert r.status_code == 422
    r = client.post("/api/identity/register", json={"name": "X", "pin": "12ab", "over18": True})
    assert r.status_code == 422


def test_age_gate_creates_nothing(client, conn):
    before = db.worker_count(conn)
    r = client.post("/api/identity/register", json={"name": "Kid", "pin": "1234", "over18": False})
    assert r.status_code == 403 and "under_age" in r.json()["message"]
    assert db.worker_count(conn) == before


def test_hisaab_ids_unique_and_demo_credentials(client, conn):
    ids = {register(client)["worker"]["hisaab_id"] for _ in range(6)}
    assert len(ids) == 6
    d = client.get("/api/identity/demo").json()
    assert d["available"] and d["hisaab_id"] == "HS-1001" and d["pin"] == "1234"
    assert d["caseworker"] == {"org_code": "DEMO", "pin": "2468"}
    assert demo_login(client)["worker"]["id"] == 1


@auth_on
def test_me_endpoint(client):
    r = register(client, consents={"location": True})
    me = client.get("/api/identity/me", headers=H(r["token"])).json()
    assert me["worker"]["id"] == r["worker"]["id"] and me["consents"]["location"] is True
    assert client.get("/api/identity/me").status_code == 401


# ------------------------------------------------------------------ caseworker auth

@auth_on
def test_caseworker_login_me_and_bad_pin(client):
    tok = cw_login(client)
    me = client.get("/api/identity/caseworker/me", headers=H(tok)).json()
    assert me["name"] == "Demo Caseworker" and me["org_name"] == "Demo Helpdesk"
    assert {"id", "org_id", "org", "name", "org_name"} <= set(me)
    assert client.get("/api/identity/caseworker/me").status_code == 401
    # a worker token is not a caseworker token
    wt = register(client)["token"]
    assert client.get("/api/identity/caseworker/me", headers=H(wt)).status_code == 401
    x = client.post("/api/identity/caseworker/login", json={"org_code": "NOPE", "pin": "2468"})
    assert x.status_code == 401
    x = client.post("/api/identity/caseworker/login", json={"org_code": "demo", "pin": "2468"})
    assert x.status_code == 200  # org code is case-insensitive


@auth_on
def test_caseworker_login_lockout(client):
    for _ in range(5):
        client.post("/api/identity/caseworker/login", json={"org_code": "LOCKME", "pin": "9999"})
    x = client.post("/api/identity/caseworker/login", json={"org_code": "LOCKME", "pin": "9999"})
    assert x.status_code == 429


@auth_on
def test_caseworker_cannot_use_worker_token_routes_without_link(client, monkeypatch, links, conn):
    cwt = cw_login(client)
    other = register(client)["worker"]["id"]
    # table exists: only an active consented link grants access (demo seed links worker 1)
    assert client.get("/api/workers/1/summary", headers=H(cwt)).status_code == 200
    assert client.get(f"/api/workers/{other}/summary", headers=H(cwt)).status_code == 403
    org = conn.execute("SELECT id FROM orgs WHERE code='DEMO'").fetchone()["id"]
    lid = conn.insert("INSERT INTO worker_org_links (worker_id, org_id, consented_at) VALUES (?,?,?)",
                      (other, org, identity.now_iso()))
    assert client.get(f"/api/workers/{other}/summary", headers=H(cwt)).status_code == 200
    # revoked link: denied again
    conn.execute("UPDATE worker_org_links SET revoked_at=? WHERE id=?", (identity.now_iso(), lid))
    assert client.get(f"/api/workers/{other}/summary", headers=H(cwt)).status_code == 403
    # unconsented link: denied
    conn.execute("UPDATE worker_org_links SET revoked_at=NULL, consented_at=NULL WHERE id=?", (lid,))
    assert client.get(f"/api/workers/{other}/summary", headers=H(cwt)).status_code == 403


@auth_on
def test_caseworker_fallback_demo_only_without_links_table(client, monkeypatch):
    monkeypatch.setattr(identity, "links_table_exists", lambda conn: False)
    cwt = cw_login(client)
    other = register(client)["worker"]["id"]
    assert client.get("/api/workers/1/summary", headers=H(cwt)).status_code == 200
    assert client.get(f"/api/workers/{other}/summary", headers=H(cwt)).status_code == 403


@auth_on
def test_other_org_cannot_see_linked_worker(client, conn, links):
    h, s = identity.hash_pin("1357")
    oid = conn.insert("INSERT INTO orgs (code, name) VALUES (?,?)", (f"ORG{next(_n)}", "Other Helpdesk"))
    conn.insert("INSERT INTO caseworkers (org_id, name, pin_hash, salt, is_admin, created_at) VALUES (?,?,?,?,0,?)",
                (oid, "Other CW", h, s, identity.now_iso()))
    code = conn.execute("SELECT code FROM orgs WHERE id=?", (oid,)).fetchone()["code"]
    tok = cw_login(client, code, "1357")
    assert client.get("/api/workers/1/summary", headers=H(tok)).status_code == 403
    assert client.post("/api/identity/purge-due", headers=H(tok)).status_code == 403  # not admin


# ------------------------------------------------------------------ reset PIN

@auth_on
def test_caseworker_reset_pin_for_linked_worker(client, links, conn):
    r = register(client, pin="1010")
    wid, hid = r["worker"]["id"], r["worker"]["hisaab_id"]
    cwt = cw_login(client)
    assert client.post(f"/api/identity/workers/{wid}/reset-pin", json={"new_pin": "5555"},
                       headers=H(cwt)).status_code == 403  # not linked yet
    # worker cannot reset their own PIN this way
    assert client.post(f"/api/identity/workers/{wid}/reset-pin", json={}, headers=H(r["token"])).status_code == 401
    org = conn.execute("SELECT id FROM orgs WHERE code='DEMO'").fetchone()["id"]
    conn.insert("INSERT INTO worker_org_links (worker_id, org_id, consented_at) VALUES (?,?,?)",
                (wid, org, identity.now_iso()))
    for _ in range(5):
        client.post("/api/identity/login", json={"hisaab_id": hid, "pin": "0000"})  # locked
    x = client.post(f"/api/identity/workers/{wid}/reset-pin", json={"new_pin": "5555"}, headers=H(cwt))
    assert x.status_code == 200 and x.json()["temporary_pin"] == "5555"
    assert client.get(f"/api/workers/{wid}", headers=H(r["token"])).status_code == 401  # old session gone
    assert client.post("/api/identity/login", json={"hisaab_id": hid, "pin": "1010"}).status_code == 401
    assert client.post("/api/identity/login", json={"hisaab_id": hid, "pin": "5555"}).status_code == 200
    # random temporary PIN when none given
    y = client.post(f"/api/identity/workers/{wid}/reset-pin", json={}, headers=H(cwt)).json()
    assert identity.valid_pin(y["temporary_pin"])
    log = conn.execute("SELECT * FROM audit_log WHERE worker_id=? AND action='pin_reset'", (wid,)).fetchall()
    assert len(log) == 2 and log[0]["actor_type"] == "caseworker"


# ------------------------------------------------------------------ consent

@auth_on
def test_consent_history_append_only_and_defaults(client, conn):
    r = register(client, consents={"voice_recordings": True, "photos": True})
    wid, tok = r["worker"]["id"], r["token"]
    assert identity.has_consent(conn, wid, "voice_recordings") is True
    assert identity.has_consent(conn, wid, "location") is False  # off by default
    assert identity.has_consent(conn, wid, "research") is False
    x = client.post(f"/api/identity/workers/{wid}/consents",
                    json={"purpose": "voice_recordings", "granted": False}, headers=H(tok))
    assert x.status_code == 200 and x.json()["consents"]["voice_recordings"] is False
    client.post(f"/api/identity/workers/{wid}/consents", json={"purpose": "location", "granted": True,
                                                               "method": "voice"}, headers=H(tok))
    assert identity.has_consent(conn, wid, "voice_recordings") is False
    assert identity.has_consent(conn, wid, "location") is True
    h = client.get(f"/api/identity/workers/{wid}/consents", headers=H(tok)).json()
    vr = [c for c in h["history"] if c["purpose"] == "voice_recordings"]
    assert [bool(c["granted"]) for c in vr] == [False, True]  # newest first, old row kept
    assert any(c["method"] == "voice" for c in h["history"])
    assert all(c["notice_version"] == identity.NOTICE_VERSION for c in h["history"])
    # unchanged value adds no row
    n = len(h["history"])
    client.post(f"/api/identity/workers/{wid}/consents", json={"purpose": "location", "granted": True}, headers=H(tok))
    assert len(client.get(f"/api/identity/workers/{wid}/consents", headers=H(tok)).json()["history"]) == n
    assert client.post(f"/api/identity/workers/{wid}/consents", json={"purpose": "nope", "granted": True},
                       headers=H(tok)).status_code == 422
    # bulk form + audit
    client.post(f"/api/identity/workers/{wid}/consents", json={"consents": {"photos": False, "research": True}},
                headers=H(tok))
    assert identity.has_consent(conn, wid, "research") and not identity.has_consent(conn, wid, "photos")
    assert conn.execute("SELECT COUNT(*) AS n FROM audit_log WHERE worker_id=? AND action='consent_change'",
                        (wid,)).fetchone()["n"] >= 4


@auth_on
def test_only_worker_can_change_consent(client, conn):
    r = register(client)
    wid = r["worker"]["id"]
    cwt = cw_login(client)
    p = {"purpose": "research", "granted": True}
    assert client.post(f"/api/identity/workers/{wid}/consents", json=p).status_code == 401
    assert client.post(f"/api/identity/workers/{wid}/consents", json=p, headers=H(cwt)).status_code == 403
    other = register(client)
    assert client.post(f"/api/identity/workers/{wid}/consents", json=p, headers=H(other["token"])).status_code == 403


@auth_on
def test_withdrawing_helpdesk_consent_revokes_links(client, conn, links):
    r = register(client, consents={"share_helpdesk": True})
    wid = r["worker"]["id"]
    org = conn.execute("SELECT id FROM orgs WHERE code='DEMO'").fetchone()["id"]
    conn.insert("INSERT INTO worker_org_links (worker_id, org_id, consented_at) VALUES (?,?,?)",
                (wid, org, identity.now_iso()))
    cwt = cw_login(client)
    assert client.get(f"/api/workers/{wid}/summary", headers=H(cwt)).status_code == 200
    client.post(f"/api/identity/workers/{wid}/consents", json={"purpose": "share_helpdesk", "granted": False},
                headers=H(r["token"]))
    assert client.get(f"/api/workers/{wid}/summary", headers=H(cwt)).status_code == 403


def test_notice_in_all_eight_languages(client):
    n = client.get("/api/identity/notice").json()
    assert set(n["languages"]) == {"hi-IN", "bn-IN", "od-IN", "ta-IN", "te-IN", "kn-IN", "ml-IN", "en-IN"}
    for lang, t in n["languages"].items():
        assert t["intro"] and t["withdraw"] and set(t["items"]) == set(n["purposes"])
    assert n["defaults"]["location"] is False and n["defaults"]["research"] is False
    assert n["defaults"]["share_helpdesk"] is False


# ------------------------------------------------------------------ audit log

@auth_on
def test_caseworker_views_are_logged_and_visible_to_worker(client, conn, links):
    r = register(client, consents={"share_helpdesk": True})
    wid, tok = r["worker"]["id"], r["token"]
    org = conn.execute("SELECT id FROM orgs WHERE code='DEMO'").fetchone()["id"]
    conn.insert("INSERT INTO worker_org_links (worker_id, org_id, consented_at) VALUES (?,?,?)",
                (wid, org, identity.now_iso()))
    cwt = cw_login(client)
    client.get(f"/api/workers/{wid}/summary", headers=H(cwt))
    client.get(f"/api/workers/{wid}/complaint", headers=H(cwt))
    client.get(f"/api/workers/{wid}/summary", headers=H(tok))  # the worker's own reads are not logged
    log = client.get(f"/api/identity/workers/{wid}/access-log", headers=H(tok)).json()["entries"]
    assert {e["action"] for e in log} == {"view", "export"}
    assert log[0]["actor_name"] == "Demo Caseworker" and log[0]["org_name"] == "Demo Helpdesk"
    # a caseworker cannot read the worker's access log, nor another worker
    assert client.get(f"/api/identity/workers/{wid}/access-log", headers=H(cwt)).status_code == 403
    assert client.get(f"/api/identity/workers/{wid}/access-log").status_code == 401
    other = register(client)["token"]
    assert client.get(f"/api/identity/workers/{wid}/access-log", headers=H(other)).status_code == 403


# ------------------------------------------------------------------ deletion escrow

@auth_on
def test_deletion_escrow_hides_then_purges(client, conn):
    r = register(client, pin="3333")
    wid, tok, hid = r["worker"]["id"], r["token"], r["worker"]["hisaab_id"]
    client.post("/api/entries", json={"worker_id": wid, "hours": 8, "amount_paid": 400}, headers=H(tok))
    # wrong PIN cannot delete
    assert client.post(f"/api/identity/workers/{wid}/delete-request", json={"pin": "0000"},
                       headers=H(tok)).status_code == 401
    x = client.post(f"/api/identity/workers/{wid}/delete-request", json={"pin": "3333"}, headers=H(tok))
    assert x.status_code == 200 and x.json()["escrow_days"] == 30
    # hidden immediately
    assert client.get(f"/api/workers/{wid}/summary", headers=H(tok)).status_code == 401
    assert client.post("/api/identity/login", json={"hisaab_id": hid, "pin": "3333"}).status_code == 404
    assert wid not in [w["id"] for w in client.get("/api/workers").json()]
    # but still held in escrow
    assert conn.execute("SELECT COUNT(*) AS n FROM entries WHERE worker_id=?", (wid,)).fetchone()["n"] == 1
    cwt = cw_login(client)
    assert wid not in client.post("/api/identity/purge-due", headers=H(cwt)).json()["purged"]
    assert db.get_worker(conn, wid) is not None
    # cancel with the PIN restores everything
    bad = client.post("/api/identity/cancel-deletion", json={"hisaab_id": hid, "pin": "0000"})
    assert bad.status_code == 401
    ok = client.post("/api/identity/cancel-deletion", json={"hisaab_id": hid, "pin": "3333"})
    assert ok.status_code == 200
    assert client.get(f"/api/workers/{wid}/summary", headers=H(ok.json()["token"])).status_code == 200
    # delete again, let 30 days pass, purge erases for good
    client.post(f"/api/identity/workers/{wid}/delete-request", json={"pin": "3333"}, headers=H(ok.json()["token"]))
    conn.execute("UPDATE workers SET deletion_requested_at=? WHERE id=?",
                 (identity.now_iso(timedelta(days=-31)), wid))
    assert client.post("/api/identity/purge-due").status_code == 401  # needs a caseworker token
    res = client.post("/api/identity/purge-due", headers=H(cwt)).json()
    assert wid in res["purged"]
    assert db.get_worker(conn, wid) is None
    for t in ("entries", "consents", "worker_credentials"):
        assert conn.execute(f"SELECT COUNT(*) AS n FROM {t} WHERE worker_id=?", (wid,)).fetchone()["n"] == 0
    acts = [a["action"] for a in conn.execute("SELECT action FROM audit_log WHERE worker_id=?", (wid,)).fetchall()]
    assert "deletion_requested" in acts and "purged" in acts  # audit rows survive the purge
    assert client.post("/api/identity/cancel-deletion", json={"hisaab_id": hid, "pin": "3333"}).status_code == 404


@auth_on
def test_not_yet_due_is_not_purged(client, conn):
    r = register(client, pin="3344")
    wid = r["worker"]["id"]
    client.post(f"/api/identity/workers/{wid}/delete-request", json={"pin": "3344"}, headers=H(r["token"]))
    conn.execute("UPDATE workers SET deletion_requested_at=? WHERE id=?",
                 (identity.now_iso(timedelta(days=-29)), wid))
    res = client.post("/api/identity/purge-due", headers=H(cw_login(client))).json()
    assert wid not in res["purged"] and db.get_worker(conn, wid) is not None
    conn.execute("DELETE FROM sessions WHERE subject_id=?", (wid,))


@auth_on
def test_caseworker_cannot_read_deletion_requested_worker(client, conn, links):
    r = register(client, pin="3355")
    wid = r["worker"]["id"]
    org = conn.execute("SELECT id FROM orgs WHERE code='DEMO'").fetchone()["id"]
    conn.insert("INSERT INTO worker_org_links (worker_id, org_id, consented_at) VALUES (?,?,?)",
                (wid, org, identity.now_iso()))
    client.post(f"/api/identity/workers/{wid}/delete-request", json={"pin": "3355"}, headers=H(r["token"]))
    assert client.get(f"/api/workers/{wid}/summary", headers=H(cw_login(client))).status_code == 403


# ------------------------------------------------------------------ discreet mode + duress

@auth_on
def test_discreet_setting_round_trip(client):
    r = register(client)
    wid, tok = r["worker"]["id"], r["token"]
    assert client.post(f"/api/identity/workers/{wid}/settings", json={"discreet": True}, headers=H(tok)).json()["discreet"]
    assert client.get("/api/identity/me", headers=H(tok)).json()["discreet"] is True
    lg = client.post("/api/identity/login", json={"hisaab_id": r["worker"]["hisaab_id"], "pin": "4321"}).json()
    assert lg["discreet"] is True


@auth_on
def test_duress_pin_opens_empty_decoy_and_flags_silently(client, conn, links):
    r = register(client, pin="1212", consents={"share_helpdesk": True})
    wid, tok, hid = r["worker"]["id"], r["token"], r["worker"]["hisaab_id"]
    client.post("/api/entries", json={"worker_id": wid, "hours": 8, "amount_paid": 700}, headers=H(tok))
    org = conn.execute("SELECT id FROM orgs WHERE code='DEMO'").fetchone()["id"]
    conn.insert("INSERT INTO worker_org_links (worker_id, org_id, consented_at) VALUES (?,?,?)",
                (wid, org, identity.now_iso()))
    # same as real PIN is refused; wrong current PIN is refused
    assert client.post(f"/api/identity/workers/{wid}/duress-pin", json={"pin": "1212", "duress_pin": "1212"},
                       headers=H(tok)).status_code == 422
    assert client.post(f"/api/identity/workers/{wid}/duress-pin", json={"pin": "0000", "duress_pin": "9999"},
                       headers=H(tok)).status_code == 401
    x = client.post(f"/api/identity/workers/{wid}/duress-pin", json={"pin": "1212", "duress_pin": "9999"},
                    headers=H(tok))
    assert x.status_code == 200 and x.json()["has_duress"]
    d = client.post("/api/identity/login", json={"hisaab_id": hid, "pin": "9999"})
    assert d.status_code == 200
    dj = d.json()
    assert dj["worker"]["hisaab_id"] == hid and dj["worker"]["id"] != wid and dj["worker"]["name"] == r["worker"]["name"]
    did = dj["worker"]["id"]
    s = client.get(f"/api/workers/{did}/summary", headers=H(dj["token"])).json()
    assert s["days_worked"] == 0  # empty decoy diary
    assert client.get(f"/api/workers/{wid}/summary", headers=H(dj["token"])).status_code == 403
    assert did not in [w["id"] for w in client.get("/api/workers").json()]
    # the duress token still works after /me and shows no sign of being a decoy
    assert client.get("/api/identity/me", headers=H(dj["token"])).json()["worker"]["hisaab_id"] == hid
    # faking a deletion in the decoy changes nothing real
    assert client.post(f"/api/identity/workers/{did}/delete-request", json={"pin": "9999"},
                       headers=H(dj["token"])).status_code == 200
    assert db.get_worker(conn, wid)["deletion_requested_at"] is None
    # real PIN still opens the real diary; the worker's own access log hides the flag
    real = client.post("/api/identity/login", json={"hisaab_id": hid, "pin": "1212"}).json()
    assert client.get(f"/api/workers/{wid}/summary", headers=H(real["token"])).json()["days_worked"] == 1
    log = client.get(f"/api/identity/workers/{wid}/access-log", headers=H(real["token"])).json()["entries"]
    assert all(e["action"] != "duress_login" for e in log)
    # the linked caseworker sees the silent flag
    al = client.get("/api/identity/caseworker/alerts", headers=H(cw_login(client))).json()["alerts"]
    assert any(a["worker_id"] == wid and a["kind"] == "duress" for a in al)
    # clearing the duress PIN
    c = client.post(f"/api/identity/workers/{wid}/duress-pin", json={"pin": "1212", "duress_pin": None},
                    headers=H(real["token"]))
    assert c.json()["has_duress"] is False
    assert client.post("/api/identity/login", json={"hisaab_id": hid, "pin": "9999"}).status_code == 401


# ------------------------------------------------------------------ voice tools

def test_voice_tools_registered_and_speak_in_worker_language(client, conn):
    for name in ("lock_app", "explain_privacy", "toggle_discreet_mode", "who_viewed_my_record"):
        assert name in agent_tools.TOOLS
    assert agent_tools.TOOLS["toggle_discreet_mode"].confirm is True
    w = db.get_worker(conn, 1)
    r = agent_tools.run_tool("lock_app", conn, w, {})
    assert r["ok"] and r["ui"]["identity"] == "lock" and agent_tools.speak_text(r, "hi-IN")
    r = agent_tools.run_tool("explain_privacy", conn, w, {})
    assert agent_tools.speak_text(r, w["language"]) == identity.notice_text("hi-IN")
    assert r["ui"]["go"] == "privacy"
    r = agent_tools.run_tool("who_viewed_my_record", conn, w, {})
    assert r["ok"] and agent_tools.speak_text(r, "hi-IN")


def test_toggle_discreet_requires_confirmation(client, conn):
    wid = register(client)["worker"]["id"]
    w = db.get_worker(conn, wid)
    p = agent_tools.run_tool("toggle_discreet_mode", conn, w, {"on": True})
    assert p["data"]["pending"]["tool"] == "toggle_discreet_mode"
    assert not identity.credentials(conn, wid)["discreet"]  # preview wrote nothing
    c = agent_tools.run_tool("toggle_discreet_mode", conn, w, p["data"]["pending"]["args"], confirmed=True)
    assert c["ok"] and c["ui"]["on"] is True and identity.credentials(conn, wid)["discreet"]


def test_who_viewed_counts_caseworker_reads(client, conn):
    wid = register(client)["worker"]["id"]
    w = db.get_worker(conn, wid)
    cw = identity.demo_caseworker(conn)
    identity.audit(conn, "caseworker", cw["id"], wid, "view", "GET /x")
    identity.audit(conn, "caseworker", cw["id"], wid, "export", "GET /complaint")
    r = agent_tools.run_tool("who_viewed_my_record", conn, w, {})
    assert r["data"]["views"] == 2
    assert "Demo Caseworker" in agent_tools.speak_text(r, w["language"])
