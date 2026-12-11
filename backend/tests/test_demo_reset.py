"""One-tap demo reset: restores exactly the fresh-boot demo state for HS-1001 and nothing else."""
import pytest

from app import casework, db, demo_reset, identity, ledger

URL = "/api/casework/admin/reset-demo"


def demo(conn):
    return identity.worker_by_hisaab_id(conn, identity.DEMO_HISAAB_ID)


def state(conn, wid):
    w = db.get_worker(conn, wid)
    s = ledger.summary(conn, w)
    n = lambda t: conn.execute(f"SELECT COUNT(*) AS n FROM {t} WHERE worker_id=?", (wid,)).fetchone()["n"]
    return {"entries": n("entries"), "engagements": n("engagements"), "cases": n("cases"),
            "owed": s["net_owed"], "pending": s["total_pending"], "chain": s["chain_valid"],
            "hours": s["total_hours"], "paid": s["total_paid"],
            "open_cases": conn.execute("SELECT COUNT(*) AS n FROM cases WHERE worker_id=? AND status NOT IN "
                                       "('resolved','closed_unresolved')", (wid,)).fetchone()["n"],
            "evidence": n("evidence"), "injuries": n("injuries"), "gang": n("gang_members")}


def dirty(client, conn, w):
    """Mess up the demo worker in every dependent table."""
    wid = w["id"]
    mem = client.post(f"/api/workers/{wid}/team/members", json={"name": "Sita", "relation": "wife"})
    assert mem.status_code == 200, mem.text
    r = client.post("/api/entries", json={"worker_id": wid, "work_date": "2026-12-01", "hours": 8, "amount_paid": 500,
                                          "amount_pending": 400, "contractor": "Suresh", "site": "Hebbal",
                                          "team": {"member_ids": [mem.json()["id"]]}})
    assert r.status_code == 200, r.text
    eid = r.json()["id"]
    r = client.post(f"/api/workers/{wid}/injuries", json={
        "what_happened": "Brick fell on hand", "injury_date": "2026-12-01", "body_part": "arm"})
    assert r.status_code == 200, r.text
    png = (b"\x89PNG\r\n\x1a\n" + b"\x00" * 64)
    r = client.post(f"/api/workers/{wid}/evidence/photo", files={"file": ("a.png", png, "image/png")},
                    data={"kind": "other", "entry_id": str(eid)})
    assert r.status_code == 200, r.text
    r = client.post(f"/api/workers/{wid}/entries/{eid}/witness")
    assert r.status_code in (200, 201), r.text
    conn.insert("INSERT INTO agent_sessions (id, worker_id, language, state, created_at, updated_at) "
                "VALUES (?,?,?,?,?,?)", (f"s-reset-{eid}", wid, "hi-IN", "{}", "2026-12-01", "2026-12-01"))
    conn.insert("INSERT INTO agent_turns (session_id, role, text, at) VALUES (?,?,?,?)",
                (f"s-reset-{eid}", "user", "hello", "2026-12-01"))
    case = conn.execute("SELECT id FROM cases WHERE worker_id=? ORDER BY id LIMIT 1", (wid,)).fetchone()
    casework.add_note(conn, case["id"], "Tester", "scribble")
    casework.set_status(conn, case["id"], "closed_unresolved", "Tester", "dropped")
    conn.execute("UPDATE workers SET language='ta-IN' WHERE id=?", (wid,))
    conn.insert("INSERT INTO casework_access_log (org_id, caseworker_id, worker_id, case_id, action, at) "
                "VALUES (?,?,?,?,?,?)", ("demo", "1", wid, None, "view", "2026-12-01"))


def fresh_expectations(st):
    assert st["entries"] == 12 and st["engagements"] == 2 and st["cases"] == 2
    assert st["owed"] == 650 and st["chain"] is True and st["open_cases"] == 1
    assert st["evidence"] == 2 and st["injuries"] == 0 and st["gang"] == 0   # proof: 2 demo sample images


def test_reset_restores_fresh_boot_state(client, conn):
    w = demo(conn)
    dirty(client, conn, w)
    assert state(conn, w["id"])["entries"] > 12
    out = demo_reset.demo_reset(conn)
    fresh_expectations(state(conn, w["id"]))
    assert out["entries"] == 12 and out["balance"] == 650 and out["cases"] == 2 and out["chain_valid"]
    assert db.get_worker(conn, w["id"])["language"] == "hi-IN"
    # leftovers of every dependent table are gone
    assert conn.execute("SELECT COUNT(*) AS n FROM witnesses WHERE worker_id=?", (w["id"],)).fetchone()["n"] == 1  # proof: Sunita (demo)
    for sql in ("SELECT COUNT(*) AS n FROM agent_sessions WHERE worker_id=?",
                "SELECT COUNT(*) AS n FROM casework_access_log WHERE worker_id=?"):
        assert conn.execute(sql, (w["id"],)).fetchone()["n"] == 0
    assert conn.execute("SELECT COUNT(*) AS n FROM agent_turns WHERE session_id LIKE 's-reset-%'").fetchone()["n"] == 0
    assert conn.execute("SELECT COUNT(*) AS n FROM case_notes WHERE text='scribble'").fetchone()["n"] == 0
    assert conn.execute("SELECT COUNT(*) AS n FROM evidence_custody WHERE evidence_id NOT IN "
                        "(SELECT id FROM evidence)").fetchone()["n"] == 0
    assert conn.execute("SELECT COUNT(*) AS n FROM entry_members WHERE entry_id NOT IN "
                        "(SELECT id FROM entries)").fetchone()["n"] == 0
    # kept: credentials, consents, helpdesk link, audit record of the reset
    assert identity.credentials(conn, w["id"])
    assert conn.execute("SELECT COUNT(*) AS n FROM consents WHERE worker_id=?", (w["id"],)).fetchone()["n"] > 0
    assert casework.is_linked(conn, w["id"], "demo")
    a = conn.execute("SELECT * FROM audit_log WHERE worker_id=? AND action='demo_reset'", (w["id"],)).fetchone()
    assert a and a["actor_type"] == "caseworker"


def test_reset_is_idempotent_and_matches_a_second_reset(conn):
    w = demo(conn)
    demo_reset.demo_reset(conn)
    first = state(conn, w["id"])
    rows1 = [(e["work_date"], e["hours"], e["amount_paid"], e["amount_pending"]) for e in ledger.list_entries(conn, w["id"], newest_first=False)]
    demo_reset.demo_reset(conn)
    second = state(conn, w["id"])
    assert first == second
    fresh_expectations(second)
    assert [(e["work_date"], e["hours"], e["amount_paid"], e["amount_pending"]) for e in ledger.list_entries(conn, w["id"], newest_first=False)] == rows1
    assert ledger.verify(conn, w["id"])["valid"]


def test_reset_never_touches_other_workers(client, conn):
    other = client.post("/api/workers", json={"name": "Real Worker", "language": "bn-IN", "city": "Kochi"}).json()
    r = client.post("/api/entries", json={"worker_id": other["id"], "work_date": "2026-12-02", "hours": 8,
                                          "amount_paid": 700, "amount_pending": 0})
    assert r.status_code == 200, r.text
    mem = client.post(f"/api/workers/{other['id']}/team/members", json={"name": "Mina"})
    assert mem.status_code == 200
    oc = casework.create_case(conn, db.get_worker(conn, other["id"]), "demo", "T", claimed=100)
    before = state(conn, other["id"])
    hashes = [e["hash"] for e in ledger.list_entries(conn, other["id"])]
    demo_reset.demo_reset(conn)
    assert state(conn, other["id"]) == before
    assert [e["hash"] for e in ledger.list_entries(conn, other["id"])] == hashes
    assert db.get_worker(conn, other["id"])["language"] == "bn-IN"
    assert conn.execute("SELECT 1 AS x FROM cases WHERE id=?", (oc["id"],)).fetchone()
    assert conn.execute("SELECT COUNT(*) AS n FROM gang_members WHERE worker_id=?", (other["id"],)).fetchone()["n"] == 1


def test_reset_refuses_when_demo_worker_missing(conn, monkeypatch):
    from fastapi import HTTPException
    monkeypatch.setattr(identity, "DEMO_HISAAB_ID", "HS-9999")
    with pytest.raises(HTTPException) as e:
        demo_reset.demo_reset(conn)
    assert e.value.status_code == 404
    assert conn.execute("SELECT COUNT(*) AS n FROM entries").fetchone()["n"] > 0   # nothing was deleted


def test_reset_rolls_back_on_failure(client, conn, monkeypatch):
    w = demo(conn)
    before = state(conn, w["id"])
    monkeypatch.setattr(casework, "seed_demo", lambda c, ww: (_ for _ in ()).throw(RuntimeError("boom")))
    with pytest.raises(RuntimeError):
        demo_reset.demo_reset(conn)
    assert state(conn, w["id"]) == before    # all-or-nothing


def test_endpoint_open_mode_returns_summary(client, conn):
    w = demo(conn)
    dirty(client, conn, w)
    r = client.post(URL)
    assert r.status_code == 200, r.text
    j = r.json()
    assert j["entries"] == 12 and j["balance"] == 650 and j["cases"] == 2 and j["chain_valid"] is True
    fresh_expectations(state(conn, w["id"]))
    me = client.get("/api/casework/me").json()
    assert me["is_admin"] is True and me["demo_reset"] is True


def test_endpoint_disabled_when_demo_seed_off(client, monkeypatch):
    from app.config import settings
    monkeypatch.setenv("DEMO_SEED", "false")
    assert settings.demo_seed is False
    assert client.post(URL).status_code == 409


@pytest.mark.auth
def test_endpoint_requires_admin_caseworker(client, conn):
    assert client.post(URL).status_code == 401                                       # no token
    wtok = client.post("/api/identity/login", json={"hisaab_id": "HS-1001", "pin": "1234"}).json()["token"]
    assert client.post(URL, headers={"Authorization": f"Bearer {wtok}"}).status_code == 401   # worker token
    org = conn.execute("SELECT id FROM orgs WHERE code='DEMO'").fetchone()["id"]
    h, s = identity.hash_pin("1357")
    conn.insert("INSERT INTO caseworkers (org_id, name, pin_hash, salt, is_admin, created_at) VALUES (?,?,?,?,?,?)",
                (org, "Plain Volunteer", h, s, 0, identity.now_iso()))
    # the volunteer shares the DEMO org code with the admin: log in through the API with the volunteer's PIN
    lg = client.post("/api/identity/caseworker/login", json={"org_code": "DEMO", "pin": "1357"})
    assert lg.status_code == 200, lg.text
    vol = {"Authorization": f"Bearer {lg.json()['token']}"}
    assert client.post(URL, headers=vol).status_code == 403
    me = client.get("/api/casework/me", headers=vol).json()
    assert me["is_admin"] is False and me["demo_reset"] is False
    adm = client.post("/api/identity/caseworker/login", json={"org_code": "DEMO", "pin": "2468"}).json()["token"]
    r = client.post(URL, headers={"Authorization": f"Bearer {adm}"})
    assert r.status_code == 200, r.text
    assert r.json()["entries"] == 12 and r.json()["balance"] == 650
