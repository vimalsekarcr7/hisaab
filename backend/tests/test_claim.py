"""claim: where-to-file directory, case updates + WhatsApp window, voice answer, org handover with
consent, anonymous report (no PII), private safety notes. Sarvam and the WhatsApp sender are mocked."""
import itertools
from datetime import date, datetime, timedelta, timezone

import pytest

from app import agent_tools, casework, claim, db, identity, whatsapp

auth_on = pytest.mark.auth
_n = itertools.count(1)


def H(tok):
    return {"Authorization": f"Bearer {tok}"}


def new_worker(client, name=None, lang="hi-IN", city="Bengaluru"):
    name = name or f"Claimtest Worker{next(_n)}"
    r = client.post("/api/identity/register", json={"name": name, "language": lang, "city": city, "pin": "4321",
                                                    "over18": True, "consents": {}})
    assert r.status_code == 200, r.text
    return r.json()


def new_case(conn, worker_id, org="demo"):
    w = db.get_worker(conn, worker_id)
    if not casework.is_linked(conn, worker_id, org):
        casework.link_worker(conn, w, "DEMO" if org == "demo" else org.upper())
    return casework.create_case(conn, w, org, "Tester", source="worker", title="Unpaid wages - test")


@pytest.fixture()
def other_org(conn):
    if not conn.execute("SELECT 1 AS x FROM helpdesks WHERE code='NORTHNGO'").fetchone():
        conn.insert("INSERT INTO helpdesks (org_key, code, name, city, active, listed) VALUES (?,?,?,?,1,0)",
                    ("northngo", "NORTHNGO", "Home-state NGO", "Patna"))
    return "northngo"


@pytest.fixture()
def wa(monkeypatch):
    sent = []
    monkeypatch.setattr(whatsapp, "enabled", lambda: True)
    monkeypatch.setattr(whatsapp, "send_text", lambda wa_id, text: sent.append((wa_id, text)) or True)
    return sent


def link_wa(conn, worker_id, wa_id, hours_ago, lang="hi-IN"):
    ts = (datetime.now(timezone.utc) - timedelta(hours=hours_ago)).replace(microsecond=0).isoformat()
    conn.execute("DELETE FROM wa_links WHERE wa_id=?", (wa_id,))
    conn.insert("INSERT INTO wa_links (wa_id, worker_id, language, linked_at, last_inbound_at, active) "
                "VALUES (?,?,?,?,?,1)", (wa_id, worker_id, lang, ts, ts))


# ------------------------------------------------------------------ directory

def test_directory_nearest_and_verified_flag(client):
    rows = client.get("/api/claim/directory", params={"state": "Karnataka", "district": "Bengaluru Urban"}).json()
    names = [r["name"] for r in rows]
    assert "Karnataka Labour Department" in names and "NALSA legal aid helpline" in names
    assert "Department of Labour, Telangana" not in names                       # other state filtered out
    assert names.index("Karnataka Labour Department") < names.index("NALSA legal aid helpline")  # state before national
    for r in rows:
        if r["verified"]:
            assert r["source_url"] and r["last_checked"]
        else:
            assert r["check_before_going"] is True
    kar = next(r for r in rows if r["name"] == "Karnataka Labour Department")
    assert kar["verified"] is False and kar["phone"] is None                   # nothing invented
    assert next(r for r in rows if r["name"] == "NALSA legal aid helpline")["phone"] == "15100"


def test_directory_crud_admin_and_verify_rule(client, monkeypatch):
    body = {"kind": "inter_state_migrant_cell", "state": "Kerala", "district": "Ernakulam",
            "name": "Test migrant cell", "phone": "000", "verified": False}
    r = client.post("/api/casework/directory", json=body)
    assert r.status_code == 200, r.text
    e = r.json()
    assert e["verified"] is False and e["last_checked"] is None
    # cannot verify without a source
    assert client.put(f"/api/casework/directory/{e['id']}", json={"verified": True}).status_code == 422
    r = client.put(f"/api/casework/directory/{e['id']}", json={"verified": True, "source_url": "https://example.gov.in/x"})
    assert r.status_code == 200 and r.json()["verified"] is True and r.json()["last_checked"] == date.today().isoformat()
    assert client.post("/api/casework/directory", json={**body, "kind": "bogus"}).status_code == 422
    near = client.get("/api/claim/directory", params={"state": "Kerala", "district": "Ernakulam"}).json()
    assert near[0]["name"] == "Test migrant cell"                              # district match ranks first
    # non-admin is refused
    monkeypatch.setattr("app.auth.require_caseworker", lambda req: {"id": 9, "org": "demo", "name": "X", "is_admin": False})
    assert client.post("/api/casework/directory", json=body).status_code == 403
    assert client.delete(f"/api/casework/directory/{e['id']}").status_code == 403
    monkeypatch.undo()
    assert client.delete(f"/api/casework/directory/{e['id']}").status_code == 200
    assert all(x["id"] != e["id"] for x in client.get("/api/claim/directory").json())


@auth_on
def test_directory_edit_needs_caseworker_token(client):
    assert client.post("/api/casework/directory", json={"kind": "ngo", "name": "x"}).status_code == 401


def test_claim_guide(client):
    g = client.get("/api/workers/1/claim/guide").json()
    assert g["location"]["state"] == "Karnataka"
    assert g["limitation"]["rule"].startswith("s.45(6)")
    assert g["limitation"]["until"]                                             # demo diary has overdue wages
    assert any(e["kind"] == "labour_office" for e in g["entries"])
    assert {"evidence", "witnesses", "claimed"} <= set(g["checklist"])


# ------------------------------------------------------------------ updates + WhatsApp

def test_status_change_creates_timeline_and_queues_outside_window(client, conn, wa):
    w = new_worker(client)["worker"]
    case = new_case(conn, w["id"])
    link_wa(conn, w["id"], "919000000011", hours_ago=30)
    r = client.post(f"/api/casework/cases/{case['id']}/status", json={"status": "contacted", "note": "private words"})
    assert r.status_code == 200
    assert wa == []                                                            # outside the 24 h window: nothing sent
    q = conn.execute("SELECT * FROM claim_wa_queue WHERE wa_id='919000000011'").fetchall()
    assert len(q) == 1 and q[0]["sent_at"] is None
    tl = client.get(f"/api/workers/{w['id']}/claim/mycase").json()
    assert tl["cases"][0]["status"] == "contacted"
    assert [u["kind"] for u in tl["cases"][0]["updates"]] == ["status"]
    assert "private words" not in str(tl)                                      # private status note is not shared
    # next inbound message re-opens the window: queue is flushed
    assert claim.flush_queue(conn, "919000000011") == 1
    assert len(wa) == 1
    assert conn.execute("SELECT sent_at FROM claim_wa_queue WHERE wa_id='919000000011'").fetchone()["sent_at"]


def test_hearing_and_shared_note_sent_inside_window(client, conn, wa):
    w = new_worker(client, lang="en-IN")["worker"]
    case = new_case(conn, w["id"])
    link_wa(conn, w["id"], "919000000012", hours_ago=2, lang="en-IN")
    day = (date.today() + timedelta(days=5)).isoformat()
    r = client.post(f"/api/casework/cases/{case['id']}/worker-update", json={"hearing_date": day, "note": "Bring your ID"})
    assert r.status_code == 200
    assert len(wa) == 2 and day in wa[0][1] and "Bring your ID" in wa[1][1]
    tl = client.get(f"/api/workers/{w['id']}/claim/mycase").json()["cases"][0]
    assert tl["next_date"] == day
    assert client.post(f"/api/casework/cases/{case['id']}/worker-update", json={}).status_code == 422
    assert client.post(f"/api/casework/cases/{case['id']}/worker-update", json={"hearing_date": "5/6"}).status_code == 422
    # a private caseworker note is never part of the worker timeline
    client.post(f"/api/casework/cases/{case['id']}/notes", json={"text": "internal remark"})
    assert "internal remark" not in str(client.get(f"/api/workers/{w['id']}/claim/mycase").json())


def test_wa_disabled_means_no_send(client, conn, monkeypatch):
    sent = []
    monkeypatch.setattr(whatsapp, "enabled", lambda: False)
    monkeypatch.setattr(whatsapp, "send_text", lambda a, t: sent.append(t) or True)
    w = new_worker(client)["worker"]
    case = new_case(conn, w["id"])
    link_wa(conn, w["id"], "919000000013", hours_ago=1)
    client.post(f"/api/casework/cases/{case['id']}/status", json={"status": "mediation"})
    assert sent == []


# ------------------------------------------------------------------ voice

def test_voice_status_answer_with_next_date(client, conn):
    w = new_worker(client, lang="hi-IN")["worker"]
    case = new_case(conn, w["id"])
    day = (date.today() + timedelta(days=3)).isoformat()
    client.post(f"/api/casework/cases/{case['id']}/status", json={"status": "mediation"})
    client.post(f"/api/casework/cases/{case['id']}/worker-update", json={"hearing_date": day})
    wk = db.get_worker(conn, w["id"])
    res = agent_tools.run_tool("get_case_status", conn, wk, {})
    from app import i18n
    assert res["ok"] and i18n.spoken_date(wk["language"], day) in res["speak"] and res["ui"]["go"] == "mycase"  # fix5: spoken date
    assert res["data"]["next_date"] == day
    res = agent_tools.run_tool("get_case_status", conn, wk, {"language": "en-IN"})
    assert "Next date" in res["speak"]
    none = db.get_worker(conn, new_worker(client)["worker"]["id"])
    assert agent_tools.run_tool("get_case_status", conn, none, {})["data"]["cases"] == []


def test_demo_case_has_one_demo_hearing(client, conn):
    case = conn.execute("SELECT * FROM cases WHERE worker_id=1 ORDER BY id LIMIT 1").fetchone()
    hearings = conn.execute("SELECT * FROM case_updates WHERE case_id=? AND kind='hearing'", (case["id"],)).fetchall()
    assert len(hearings) == 1 and "Demo" in hearings[0]["text"]


# ------------------------------------------------------------------ handover

def test_handover_requires_consent_and_is_audited(client, conn, other_org):
    w = new_worker(client)["worker"]
    case = new_case(conn, w["id"])
    r = client.post(f"/api/casework/cases/{case['id']}/handover", json={"to_org": "NORTHNGO", "mode": "share"})
    assert r.status_code == 200, r.text
    h = r.json()
    assert h["state"] == "requested"
    # without the worker's consent nothing moves
    assert client.post(f"/api/casework/handovers/{h['id']}/complete").status_code == 409
    assert casework.list_cases(conn, other_org) == [] or all(c["worker_id"] != w["id"] for c in casework.list_cases(conn, other_org))
    assert not casework.is_linked(conn, w["id"], other_org)
    # worker sees the request, agrees
    tl = client.get(f"/api/workers/{w['id']}/claim/mycase").json()
    assert tl["handover_requests"][0]["to_org_name"] == "Home-state NGO"
    assert client.post(f"/api/workers/{w['id']}/claim/handover/{h['id']}/consent", json={"agree": True}).json()["state"] == "consented"
    done = client.post(f"/api/casework/handovers/{h['id']}/complete").json()
    assert done["state"] == "done" and done["new_case_id"]
    assert casework.is_linked(conn, w["id"], other_org)
    mine = [c for c in casework.list_cases(conn, other_org) if c["worker_id"] == w["id"]]
    assert mine and mine[0]["source"] == "handover"                            # receiving org sees it
    assert casework.get_case(conn, case["id"], "demo")["org_id"] == "demo"     # share keeps the original
    actions = [a["action"] for a in conn.execute("SELECT action FROM claim_audit WHERE case_id=? ORDER BY id", (case["id"],)).fetchall()]
    assert {"handover_requested", "handover_consent", "handover_done"} <= set(actions)


def test_handover_declined_and_transfer(client, conn, other_org):
    w = new_worker(client)["worker"]
    case = new_case(conn, w["id"])
    h = client.post(f"/api/casework/cases/{case['id']}/handover", json={"to_org": "NORTHNGO"}).json()
    client.post(f"/api/workers/{w['id']}/claim/handover/{h['id']}/consent", json={"agree": False})
    assert client.post(f"/api/casework/handovers/{h['id']}/complete").status_code == 409
    assert not casework.is_linked(conn, w["id"], other_org)
    h2 = client.post(f"/api/casework/cases/{case['id']}/handover", json={"to_org": "NORTHNGO", "mode": "transfer"}).json()
    client.post(f"/api/workers/{w['id']}/claim/handover/{h2['id']}/consent", json={"agree": True})
    client.post(f"/api/casework/handovers/{h2['id']}/complete")
    assert casework.get_case(conn, case["id"])["org_id"] == other_org
    assert client.post(f"/api/casework/cases/{case['id']}/handover", json={"to_org": "NOSUCH"}).status_code in (404, 422)


def test_handover_cannot_be_consented_by_another_worker(client, conn, other_org):
    a, b = new_worker(client)["worker"], new_worker(client)["worker"]
    case = new_case(conn, a["id"])
    h = client.post(f"/api/casework/cases/{case['id']}/handover", json={"to_org": "NORTHNGO"}).json()
    assert client.post(f"/api/workers/{b['id']}/claim/handover/{h['id']}/consent", json={"agree": True}).status_code == 404


# ------------------------------------------------------------------ anonymous report

def test_anonymous_report_has_no_identity(client, conn):
    w = db.get_worker(conn, 1)
    r = client.post("/api/workers/1/claim/anonymous-report",
                    json={"violations": ["wages_unpaid", "no_safety"], "note": f"{w['name']} called 9876543210 at HS-1001"})
    assert r.status_code == 200, r.text
    out = r.json()
    blob = out["text"] + out["html"]
    first = w["name"].split()[0]
    assert first not in blob and w["name"] not in blob
    assert "9876543210" not in blob and "HS-1001" not in blob
    assert w.get("phone") is None or w["phone"] not in blob
    assert "Suresh" in blob                                                    # contractor named
    assert "Wages not paid" in blob
    # exact dates are reduced to month + year
    import re
    assert not re.search(r"\d{4}-\d{2}-\d{2}", blob)
    assert out["workers_affected"] >= 1


def test_anonymous_report_lone_worker_and_group_nudge(client, conn):
    w = new_worker(client)["worker"]
    out = client.post(f"/api/workers/{w['id']}/claim/anonymous-report", json={"violations": ["wages_unpaid"]}).json()
    assert "lone_worker" in out["warnings"] and out["workers_affected"] == 1 and out["group_claim_first"] is False
    conn.insert("INSERT INTO gang_members (worker_id, name, active, created_at) VALUES (?,?,1,?)",
                (w["id"], "Mohan Lal", claim.now_iso()))
    out = client.post(f"/api/workers/{w['id']}/claim/anonymous-report",
                      json={"violations": ["wages_unpaid"], "note": "Mohan Lal was also unpaid"}).json()
    assert out["workers_affected"] == 2 and out["group_claim_first"] is True and out["warnings"] == []
    assert "Mohan" not in out["text"]
    assert client.post(f"/api/workers/{w['id']}/claim/anonymous-report", json={"violations": []}).status_code == 422
    assert client.post(f"/api/workers/{w['id']}/claim/anonymous-report", json={"violations": ["x"]}).status_code == 422
    page = client.post(f"/api/workers/{w['id']}/claim/anonymous-report/page", json={"violations": ["no_safety"]})
    assert page.status_code == 200 and "labour inspector" in page.text


# ------------------------------------------------------------------ safety notes

def test_safety_notes_private_until_shared(client, conn):
    w = new_worker(client)["worker"]
    case = new_case(conn, w["id"])
    secret = "private harassment secret 8841"
    n = client.post(f"/api/workers/{w['id']}/claim/safety/notes", json={"text": secret, "kind": "voice"}).json()
    # caseworker views
    assert secret not in str(client.get(f"/api/casework/workers/{w['id']}").json())
    assert secret not in str(client.get(f"/api/casework/cases/{case['id']}").json())
    assert secret not in client.get(f"/api/casework/cases/{case['id']}/packet").text
    assert secret not in str(client.get(f"/api/workers/{w['id']}/complaint").text)
    assert client.get(f"/api/casework/workers/{w['id']}/shared-safety-notes").json() == []
    # sharing needs an active link and goes to one org only
    assert client.post(f"/api/workers/{w['id']}/claim/safety/notes/{n['id']}/share", json={"org_id": "nowhere"}).status_code == 409
    client.post(f"/api/workers/{w['id']}/claim/safety/notes/{n['id']}/share", json={"org_id": "demo"})
    shared = client.get(f"/api/casework/workers/{w['id']}/shared-safety-notes").json()
    assert shared and shared[0]["text"] == secret
    # even shared, it stays out of the general worker/case/packet views
    assert secret not in str(client.get(f"/api/casework/workers/{w['id']}").json())
    assert secret not in client.get(f"/api/casework/cases/{case['id']}/packet").text
    client.post(f"/api/workers/{w['id']}/claim/safety/notes/{n['id']}/unshare")
    assert client.get(f"/api/casework/workers/{w['id']}/shared-safety-notes").json() == []
    client.delete(f"/api/workers/{w['id']}/claim/safety/notes/{n['id']}")
    assert client.get(f"/api/workers/{w['id']}/claim/safety/notes").json()["notes"] == []


@auth_on
def test_safety_notes_denied_to_linked_caseworker_token(client, conn):
    reg = new_worker(client)
    wid, wt = reg["worker"]["id"], reg["token"]
    casework.link_worker(conn, db.get_worker(conn, wid), "DEMO")
    cwt = client.post("/api/identity/caseworker/login", json={"org_code": "DEMO", "pin": "2468"}).json()["token"]
    assert client.post(f"/api/workers/{wid}/claim/safety/notes", json={"text": "x"}, headers=H(wt)).status_code == 200
    assert client.get(f"/api/workers/{wid}/claim/safety/notes", headers=H(cwt)).status_code == 403
    assert client.get(f"/api/workers/{wid}/claim/safety/notes").status_code == 401
    # a caseworker with a consented link can read the diary-level routes but not the private notes
    assert client.get(f"/api/workers/{wid}/summary", headers=H(cwt)).status_code == 200


def test_erase_worker_removes_safety_notes(client, conn):
    w = new_worker(client)["worker"]
    claim.add_safety_note(conn, db.get_worker(conn, w["id"]), "gone soon")
    identity.erase_worker(conn, w["id"])
    assert conn.execute("SELECT COUNT(*) AS n FROM safety_notes WHERE worker_id=?", (w["id"],)).fetchone()["n"] == 0
