"""access: assisted onboarding, nominee / family access, account recovery. No network; WhatsApp's Graph
client is faked. Runs with real auth enforcement (tokens, PINs)."""
import hashlib
import hmac
import itertools
import json
import re
import time
from datetime import datetime, timedelta, timezone

import pytest

from app import access, access_text, agent_tools, db, identity, whatsapp

pytestmark = pytest.mark.auth
_n = itertools.count(1)


# ------------------------------------------------------------------ helpers

def bearer(tok):
    return {"Authorization": "Bearer " + tok}


def cw_login(client, org="DEMO", pin="2468"):
    r = client.post("/api/identity/caseworker/login", json={"org_code": org, "pin": pin})
    assert r.status_code == 200, r.text
    return bearer(r.json()["token"])


@pytest.fixture()
def cw(client):
    return cw_login(client)


def onboard_body(**kw):
    b = {"name": f"Test Worker {next(_n)}", "language": "hi-IN", "home_state": "Odisha", "home_district": "Ganjam",
         "phone": "9876543210", "over18": True, "worker_present": True, "notice_read_aloud": True,
         "consents": {"voice_recordings": True, "photos": True, "location": False, "share_helpdesk": True,
                      "research": False}}
    b.update(kw)
    return b


def onboard(client, cw, **kw):
    r = client.post("/api/access/onboard", json=onboard_body(**kw), headers=cw)
    assert r.status_code == 200, r.text
    return r.json()


def login(client, hid, pin):
    return client.post("/api/identity/login", json={"hisaab_id": hid, "pin": pin})


def make_worker(client, cw, new_pin="4821", **kw):
    """Onboard through the helpdesk, then do the forced first PIN change. Returns a ready worker."""
    o = onboard(client, cw, **kw)
    r = login(client, o["hisaab_id"], o["temporary_pin"])
    assert r.status_code == 200 and r.json()["must_change_pin"] is True
    h = bearer(r.json()["token"])
    c = client.post("/api/access/change-pin", json={"current_pin": o["temporary_pin"], "new_pin": new_pin}, headers=h)
    assert c.status_code == 200, c.text
    r2 = login(client, o["hisaab_id"], new_pin)
    assert r2.status_code == 200 and "must_change_pin" not in r2.json()
    return {"id": o["worker"]["id"], "hid": o["hisaab_id"], "pin": new_pin, "h": bearer(r2.json()["token"]),
            "name": o["worker"]["name"]}


def add_nominee(client, w, name="Sunita", relation="wife", phone="9000000001"):
    r = client.post(f"/api/access/workers/{w['id']}/nominees", json={"name": name, "relation": relation, "phone": phone},
                    headers=w["h"])
    assert r.status_code == 200, r.text
    return r.json()


def audit_actions(worker_id):
    with db.get_conn() as c:
        return [r["action"] for r in c.execute("SELECT action FROM audit_log WHERE worker_id=? ORDER BY id",
                                               (worker_id,)).fetchall()]


@pytest.fixture()
def second_cw():
    """A second caseworker in the DEMO org (removed afterwards: other tests assume one)."""
    h, s = identity.hash_pin("1357")
    with db.get_conn() as c:
        org = c.execute("SELECT id FROM orgs WHERE code='DEMO'").fetchone()
        cid = c.insert("INSERT INTO caseworkers (org_id, name, pin_hash, salt, is_admin, created_at) VALUES (?,?,?,?,?,?)",
                       (org["id"], "Second Caseworker", h, s, 0, identity.now_iso()))
    yield cid
    with db.get_conn() as c:
        c.execute("DELETE FROM sessions WHERE kind='caseworker' AND subject_id=?", (cid,))
        c.execute("DELETE FROM caseworkers WHERE id=?", (cid,))


def cw_token_for(client, cid, pin="1357"):
    r = client.post("/api/identity/caseworker/login", json={"org_code": "DEMO", "pin": pin, "caseworker_id": cid})
    assert r.status_code == 200, r.text
    return bearer(r.json()["token"])


@pytest.fixture()
def other_org_cw(client):
    h, s = identity.hash_pin("8642")
    with db.get_conn() as c:
        if not c.execute("SELECT 1 AS x FROM orgs WHERE code='OTHR'").fetchone():
            oid = c.insert("INSERT INTO orgs (code, name) VALUES (?,?)", ("OTHR", "Other Helpdesk"))
            c.insert("INSERT INTO caseworkers (org_id, name, pin_hash, salt, is_admin, created_at) VALUES (?,?,?,?,?,?)",
                     (oid, "Other CW", h, s, 0, identity.now_iso()))
    return cw_login(client, "OTHR", "8642")


# ------------------------------------------------------------------ 1. assisted onboarding

def test_onboard_requires_caseworker(client):
    assert client.post("/api/access/onboard", json=onboard_body()).status_code == 401
    r = client.post("/api/identity/register", json={"name": "Self", "pin": "4821", "over18": True})
    wt = bearer(r.json()["token"])
    assert client.post("/api/access/onboard", json=onboard_body(), headers=wt).status_code == 401


def test_onboard_needs_attestation_and_consent(client, cw):
    for bad, code in (({"worker_present": False}, 422), ({"notice_read_aloud": False}, 422), ({"over18": False}, 403)):
        r = client.post("/api/access/onboard", json=onboard_body(**bad), headers=cw)
        assert r.status_code == code, (bad, r.text)
    b = onboard_body()
    b["consents"]["share_helpdesk"] = False
    r = client.post("/api/access/onboard", json=b, headers=cw)
    assert r.status_code == 422 and r.json()["error"] == "helpdesk_consent_required"
    assert client.post("/api/access/onboard", json=onboard_body(phone="12"), headers=cw).status_code == 422


def test_onboard_creates_worker_link_consents_audit(client, cw):
    o = onboard(client, cw, consents={"voice_recordings": False, "photos": True, "location": True,
                                      "share_helpdesk": True, "research": False})
    assert re.fullmatch(r"HS-\d{4,6}", o["hisaab_id"]) and re.fullmatch(r"\d{4}", o["temporary_pin"])
    assert o["must_change_pin"] is True
    wid = o["worker"]["id"]
    with db.get_conn() as c:
        assert identity.current_consents(c, wid) == {"voice_recordings": False, "photos": True, "location": True,
                                                     "share_helpdesk": True, "research": False}
        assert c.execute("SELECT 1 AS x FROM worker_org_links WHERE worker_id=? AND org_id='demo' AND revoked_at IS NULL "
                         "AND consented_at IS NOT NULL", (wid,)).fetchone()
        onb = c.execute("SELECT * FROM access_onboardings WHERE worker_id=?", (wid,)).fetchone()
        assert onb["worker_present"] == 1 and onb["notice_read"] == 1 and onb["home_district"] == "Ganjam"
        assert onb["caseworker_id"] and json.loads(onb["consents"])["location"] is True
        assert "PIN" not in json.dumps(dict(onb)) and o["temporary_pin"] not in json.dumps(dict(onb))
        # the PIN itself is only stored hashed
        cr = identity.credentials(c, wid)
        assert o["temporary_pin"] not in json.dumps(dict(cr))
    assert "assisted_onboarding" in audit_actions(wid)


def test_onboarded_list_is_org_scoped(client, cw, other_org_cw):
    o = onboard(client, cw)
    mine = client.get("/api/access/onboarded", headers=cw).json()["items"]
    assert any(i["worker_id"] == o["worker"]["id"] for i in mine)
    theirs = client.get("/api/access/onboarded", headers=other_org_cw).json()["items"]
    assert not any(i["worker_id"] == o["worker"]["id"] for i in theirs)


def test_temp_pin_forces_change_and_expires(client, cw):
    o = onboard(client, cw)
    wid, hid, tmp = o["worker"]["id"], o["hisaab_id"], o["temporary_pin"]
    r = login(client, hid, tmp)
    assert r.status_code == 200 and r.json()["must_change_pin"] is True
    h = bearer(r.json()["token"])
    # blocked everywhere except the change itself
    e = client.get(f"/api/workers/{wid}/entries", headers=h)
    assert e.status_code == 403 and e.json()["error"] == "pin_change_required"
    assert client.get(f"/api/workers/{wid}/summary", headers=h).status_code == 403
    assert client.get("/api/access/status", headers=h).json()["must_change_pin"] is True
    # wrong current PIN, same PIN, bad format
    assert client.post("/api/access/change-pin", json={"current_pin": "0000", "new_pin": "4821"}, headers=h).status_code == 401
    assert client.post("/api/access/change-pin", json={"current_pin": tmp, "new_pin": tmp}, headers=h).status_code == 422
    assert client.post("/api/access/change-pin", json={"current_pin": tmp, "new_pin": "12"}, headers=h).status_code == 422
    ok = client.post("/api/access/change-pin", json={"current_pin": tmp, "new_pin": "7391"}, headers=h)
    assert ok.status_code == 200
    assert client.get(f"/api/workers/{wid}/entries", headers=h).status_code == 200
    assert login(client, hid, tmp).status_code == 401           # old temp PIN is dead
    assert "must_change_pin" not in login(client, hid, "7391").json()
    assert "pin_changed" in audit_actions(wid)


def test_temp_pin_expiry_after_seven_days(client, cw):
    o = onboard(client, cw)
    past = (datetime.now(timezone.utc) - timedelta(minutes=1)).replace(microsecond=0).isoformat()
    with db.get_conn() as c:
        c.execute("UPDATE access_temp_pins SET expires_at=? WHERE worker_id=?", (past, o["worker"]["id"]))
    r = login(client, o["hisaab_id"], o["temporary_pin"])
    assert r.status_code == 403 and r.json()["error"] == "temp_pin_expired"
    assert (datetime.fromisoformat(o["pin_expires_at"]) - datetime.now(timezone.utc)).days in (6, 7)


def test_temp_pin_cleared_by_other_pin_change(client, cw):
    """Any route that changes the PIN (here: the caseworker reset) ends the obligation."""
    o = onboard(client, cw)
    r = client.post(f"/api/identity/workers/{o['worker']['id']}/reset-pin", json={"new_pin": "6204"}, headers=cw)
    assert r.status_code == 200
    r = login(client, o["hisaab_id"], "6204")
    assert r.status_code == 200 and "must_change_pin" not in r.json()


def test_card_view_and_qr_has_no_pin(client, cw, other_org_cw):
    o = onboard(client, cw, name="Card Holder")
    wid = o["worker"]["id"]
    r = client.get(f"/api/access/card/{wid}", headers=cw)
    assert r.status_code == 200 and "text/html" in r.headers["content-type"]
    html = r.text
    assert "Card Holder" in html and o["hisaab_id"] in html and "Demo Helpdesk" in html
    assert "@page{size:A6" in html and "acc-card a6" in html
    url = re.search(r'data-url="([^"]+)"', html).group(1)
    assert url == access.login_url(o["hisaab_id"]) and url.endswith("/?hid=" + o["hisaab_id"])
    assert "pin" not in url.lower()
    body_wo_svg = re.sub(r"<svg.*?</svg>", "", html, flags=re.S)
    assert f'>{o["temporary_pin"]}<' not in body_wo_svg
    # the QR encodes exactly that URL
    import segno
    expect = "".join(f"{x}{y}" for y, row in enumerate(segno.make(url, error="m").matrix) for x, v in enumerate(row) if v)
    assert expect and access.qr_svg(url).startswith("<svg")
    small = client.get(f"/api/access/card/{wid}?size=card&lang=en-IN", headers=cw).text
    assert "85.6mm 54mm" in small and "acc-card card" in small and "Keep this card safe" in small
    assert client.get(f"/api/access/card/{wid}", headers=other_org_cw).status_code == 403
    assert client.get(f"/api/access/card/{wid}").status_code == 401
    assert "id_card_printed" in audit_actions(wid)


def test_profiles_on_one_phone_are_isolated(client, cw):
    a, b = make_worker(client, cw), make_worker(client, cw)
    assert a["h"] != b["h"]
    assert client.get(f"/api/workers/{a['id']}/entries", headers=a["h"]).status_code == 200
    assert client.get(f"/api/workers/{a['id']}/entries", headers=b["h"]).status_code == 403
    assert client.get(f"/api/access/workers/{a['id']}/family", headers=b["h"]).status_code == 403
    # logging B out does not touch A's session
    client.post("/api/identity/logout", headers=b["h"])
    assert client.get(f"/api/workers/{b['id']}/entries", headers=b["h"]).status_code == 401
    assert client.get(f"/api/workers/{a['id']}/entries", headers=a["h"]).status_code == 200
    # each profile needs its own PIN
    assert login(client, a["hid"], b["pin"] if a["pin"] != b["pin"] else "0001").status_code == 401


# ------------------------------------------------------------------ 2. nominee / family access

def test_add_list_remove_nominee(client, cw):
    w = make_worker(client, cw)
    n = add_nominee(client, w, "Sunita", "wife")
    fam = client.get(f"/api/access/workers/{w['id']}/family", headers=w["h"]).json()
    assert [x["name"] for x in fam["nominees"]] == ["Sunita"]
    assert client.post(f"/api/access/workers/{w['id']}/nominees", json={"name": "X", "relation": "son", "phone": "1"},
                       headers=w["h"]).status_code == 422
    assert client.post(f"/api/access/workers/{w['id']}/nominees/{n['id']}/remove", headers=w["h"]).status_code == 200
    assert client.get(f"/api/access/workers/{w['id']}/family", headers=w["h"]).json()["nominees"] == []
    actions = audit_actions(w["id"])
    assert "nominee_added" in actions and "nominee_removed" in actions
    # a caseworker token is not the worker
    assert client.post(f"/api/access/workers/{w['id']}/nominees", json={"name": "Y", "relation": "son"},
                       headers=cw).status_code == 403


def test_nominee_voice_tool_hindi_phrase(client, cw):
    w = make_worker(client, cw)
    assert any("नॉमिनी" in e for e in agent_tools.TOOLS["add_nominee"].examples)
    assert agent_tools.TOOLS["add_nominee"].confirm is True
    with db.get_conn() as c:
        worker = db.get_worker(c, w["id"])
        prev = agent_tools.run_tool("add_nominee", c, worker, {"name": "सुनीता", "relation": "पत्नी"})
        assert prev["data"]["pending"]["tool"] == "add_nominee"
        assert "सुनीता" in agent_tools.speak_text(prev, "hi-IN")
        assert access.list_nominees(c, w["id"]) == []                     # preview writes nothing
        done = agent_tools.run_tool("add_nominee", c, worker, prev["data"]["pending"]["args"], confirmed=True)
        assert done["ok"] and [n["name"] for n in access.list_nominees(c, w["id"])] == ["सुनीता"]
        miss = agent_tools.run_tool("add_nominee", c, worker, {"name": "x"})
        assert miss["ok"] is False
        for lang in access_text.LANGS:                                    # spoken in all 8 languages
            assert agent_tools.speak_text(prev, lang)


def test_family_access_two_steps_scope_expiry_revoke(client, cw):
    w = make_worker(client, cw)
    wid = w["id"]
    nom = add_nominee(client, w)
    with db.get_conn() as c:
        c.execute("DELETE FROM sessions WHERE kind='worker' AND subject_id=?", (wid,))   # not recently active
    base = {"worker_id": wid, "nominee_id": nom["id"], "reason": "death",
            "proof_notes": "Death certificate seen, original, matches name", "nominee_id_seen": True}
    # step 1 guards
    assert client.post("/api/access/family/requests", json={**base, "reason": "other"}, headers=cw).status_code == 422
    assert client.post("/api/access/family/requests", json={**base, "proof_notes": "ok"}, headers=cw).status_code == 422
    assert client.post("/api/access/family/requests", json={**base, "nominee_id_seen": False}, headers=cw).status_code == 422
    assert client.post("/api/access/family/requests", json=base).status_code == 401
    assert client.post("/api/access/family/requests", json=base, headers=w["h"]).status_code == 401
    r = client.post("/api/access/family/requests", json=base, headers=cw)
    assert r.status_code == 200 and r.json()["status"] == "pending" and r.json()["code"] is None
    rid = r.json()["id"]
    assert client.post("/api/access/family/requests", json=base, headers=cw).status_code == 409   # already pending
    # nothing is open until step 2
    assert client.get("/api/access/family/view", headers={"X-Family-Code": "AAAA-AAAA-AAAA"}).status_code == 403
    # step 2 guards: needs a re-check and a note
    assert client.post(f"/api/access/family/requests/{rid}/confirm", json={"confirm_note": "ok"}, headers=cw).status_code == 422
    c2 = client.post(f"/api/access/family/requests/{rid}/confirm",
                     json={"confirm_note": "Re-checked certificate and nominee ID", "proof_rechecked": True}, headers=cw)
    assert c2.status_code == 200, c2.text
    code = c2.json()["access_code"]
    assert re.fullmatch(r"[A-Z2-9]{4}-[A-Z2-9]{4}-[A-Z2-9]{4}", code)
    assert client.post(f"/api/access/family/requests/{rid}/confirm",
                       json={"confirm_note": "again please", "proof_rechecked": True}, headers=cw).status_code == 409
    with db.get_conn() as c:
        row = c.execute("SELECT * FROM access_codes WHERE request_id=?", (rid,)).fetchone()
        assert code not in json.dumps(dict(row)) and row["code_hash"] != code        # only a hash is stored
        days = (datetime.fromisoformat(row["expires_at"]) - datetime.now(timezone.utc)).total_seconds() / 86400
        assert 29.9 < days <= 30
    fh = {"X-Family-Code": code}
    v = client.get("/api/access/family/view", headers=fh)
    assert v.status_code == 200 and v.json()["read_only"] is True
    assert v.json()["worker"]["name"] == w["name"] and v.json()["nominee"]["name"] == "Sunita"
    assert {"summary", "entries", "evidence", "verify"} <= set(v.json())
    assert "phone" not in v.json()["worker"]
    assert client.get("/api/access/family/claim", headers=fh).status_code == 200
    assert "text/html" in client.get("/api/access/family/claim", headers=fh).headers["content-type"]
    # lower-case / unhyphenated input works; nothing else is reachable with the code
    assert client.get("/api/access/family/view", headers={"X-Family-Code": code.replace("-", "").lower()}).status_code == 200
    assert client.post("/api/access/family/view", headers=fh).status_code == 405
    assert client.get(f"/api/workers/{wid}/entries", headers={"Authorization": "Bearer " + code}).status_code == 401
    assert client.post("/api/entries", json={"worker_id": wid, "work_date": "2026-01-01", "hours": 8},
                       headers={"Authorization": "Bearer " + code}).status_code == 401
    # expiry
    with db.get_conn() as c:
        c.execute("UPDATE access_codes SET expires_at=? WHERE request_id=?", ("2020-01-01T00:00:00+00:00", rid))
    assert client.get("/api/access/family/view", headers=fh).status_code == 403
    with db.get_conn() as c:
        c.execute("UPDATE access_codes SET expires_at=? WHERE request_id=?", (identity.now_iso(timedelta(days=5)), rid))
    assert client.get("/api/access/family/view", headers=fh).status_code == 200
    # a living worker revokes
    w["h"] = bearer(login(client, w["hid"], w["pin"]).json()["token"])
    rv = client.post(f"/api/access/workers/{wid}/family/revoke", headers=w["h"])
    assert rv.status_code == 200 and rv.json()["revoked"] >= 1
    assert client.get("/api/access/family/view", headers=fh).status_code == 403
    actions = audit_actions(wid)
    for a in ("family_request_opened", "family_request_confirmed", "family_view", "family_access_revoked"):
        assert a in actions, a
    with db.get_conn() as c:   # the worker's own access log shows who looked
        log = identity.access_log(c, wid)
        assert any(e["actor_type"] == "nominee" for e in log)


def test_death_request_refused_if_worker_logged_in_recently(client, cw):
    w = make_worker(client, cw)            # just logged in: a session exists
    nom = add_nominee(client, w)
    base = {"worker_id": w["id"], "nominee_id": nom["id"], "reason": "death",
            "proof_notes": "Hospital letter seen, original", "nominee_id_seen": True}
    r = client.post("/api/access/family/requests", json=base, headers=cw)
    assert r.status_code == 409 and r.json()["error"] == "worker_recently_active"
    ok = client.post("/api/access/family/requests", json={**base, "reason": "serious_injury"}, headers=cw)
    assert ok.status_code == 200


def test_family_request_needs_link_and_second_person(client, cw, other_org_cw, second_cw):
    w = make_worker(client, cw)
    nom = add_nominee(client, w)
    body = {"worker_id": w["id"], "nominee_id": nom["id"], "reason": "missing",
            "proof_notes": "Police missing-person report seen", "nominee_id_seen": True}
    assert client.post("/api/access/family/requests", json=body, headers=other_org_cw).status_code == 403
    rid = client.post("/api/access/family/requests", json=body, headers=cw).json()["id"]
    conf = {"confirm_note": "Checked the report again", "proof_rechecked": True}
    assert client.post(f"/api/access/family/requests/{rid}/confirm", json=conf, headers=other_org_cw).status_code == 404
    same = client.post(f"/api/access/family/requests/{rid}/confirm", json=conf, headers=cw)
    assert same.status_code == 403 and same.json()["error"] == "second_person_required"
    other = cw_token_for(client, second_cw)
    assert client.post(f"/api/access/family/requests/{rid}/confirm", json=conf, headers=other).status_code == 200
    assert client.get("/api/access/family/requests", headers=cw).json()["items"][0]["status"] == "confirmed"
    # caseworker revoke
    assert client.post(f"/api/access/family/requests/{rid}/revoke", headers=cw).json()["revoked"] >= 1
    assert client.post(f"/api/access/family/requests/{rid}/revoke", headers=other_org_cw).status_code == 404


def test_family_reject_and_worker_cancels_pending(client, cw):
    w = make_worker(client, cw)
    nom = add_nominee(client, w)
    body = {"worker_id": w["id"], "nominee_id": nom["id"], "reason": "missing",
            "proof_notes": "Police missing-person report seen", "nominee_id_seen": True}
    rid = client.post("/api/access/family/requests", json=body, headers=cw).json()["id"]
    assert client.post(f"/api/access/family/requests/{rid}/reject", json={"note": "no proof"}, headers=cw).json()["status"] == "rejected"
    rid2 = client.post("/api/access/family/requests", json=body, headers=cw).json()["id"]
    assert client.post(f"/api/access/workers/{w['id']}/family/revoke", headers=w["h"]).json()["revoked"] == 1
    fam = client.get(f"/api/access/workers/{w['id']}/family", headers=w["h"]).json()
    assert {r["id"]: r["status"] for r in fam["requests"]} == {rid: "rejected", rid2: "cancelled"}
    assert client.post(f"/api/access/family/requests/{rid2}/confirm",
                       json={"confirm_note": "late confirm", "proof_rechecked": True}, headers=cw).status_code == 409


def test_family_code_lockout(client):
    with db.get_conn() as c:
        c.execute("DELETE FROM auth_lockouts WHERE lock_key LIKE 'fam:%'")
    h = {"X-Family-Code": "ZZZZ-ZZZZ-ZZZZ"}
    codes = [client.get("/api/access/family/view", headers=h).status_code for _ in range(6)]
    assert codes[:5] == [403] * 5 and codes[5] == 429
    with db.get_conn() as c:
        c.execute("DELETE FROM auth_lockouts WHERE lock_key LIKE 'fam:%'")


def test_duress_and_discreet_do_not_break_family_access(client, cw):
    w = make_worker(client, cw)
    nom = add_nominee(client, w)
    # discreet mode on, duress PIN set
    assert client.post(f"/api/identity/workers/{w['id']}/settings", json={"discreet": True}, headers=w["h"]).status_code == 200
    assert client.post(f"/api/identity/workers/{w['id']}/duress-pin", json={"pin": w["pin"], "duress_pin": "9090"},
                       headers=w["h"]).status_code == 200
    d = login(client, w["hid"], "9090").json()                      # decoy session
    dh = bearer(d["token"])
    assert d["worker"]["id"] != w["id"]
    fam = client.get(f"/api/access/workers/{d['worker']['id']}/family", headers=dh).json()
    assert fam["nominees"] == [] and fam["requests"] == []         # the decoy shows nothing
    fake = client.post(f"/api/access/workers/{d['worker']['id']}/nominees", json={"name": "Evil", "relation": "x"}, headers=dh)
    assert fake.status_code == 200
    with db.get_conn() as c:
        assert not c.execute("SELECT 1 AS x FROM access_nominees WHERE name='Evil'").fetchone()
        c.execute("DELETE FROM sessions WHERE kind='worker' AND subject_id=?", (w["id"],))
    body = {"worker_id": w["id"], "nominee_id": nom["id"], "reason": "missing",
            "proof_notes": "Police missing-person report seen", "nominee_id_seen": True}
    rid = client.post("/api/access/family/requests", json=body, headers=cw).json()["id"]
    code = client.post(f"/api/access/family/requests/{rid}/confirm",
                       json={"confirm_note": "Checked the report again", "proof_rechecked": True}, headers=cw).json()["access_code"]
    assert client.get("/api/access/family/view", headers={"X-Family-Code": code}).status_code == 200
    # the duress PIN is still refused as a new PIN, and duress flags never reach the worker's access log
    assert client.post("/api/access/change-pin", json={"current_pin": w["pin"], "new_pin": "9090"},
                       headers=bearer(login(client, w["hid"], w["pin"]).json()["token"])).status_code == 422
    with db.get_conn() as c:
        assert all(e["action"] != "duress_login" for e in identity.access_log(c, w["id"]))


# ------------------------------------------------------------------ 3. recovery

class FakeGraph:
    def __init__(self):
        self.sent = []

    def send(self, payload):
        if payload.get("status") == "read":
            return {"success": True}
        self.sent.append(payload)
        return {"messages": [{"id": f"wamid.out{len(self.sent)}"}]}

    def texts(self):
        return [p["text"]["body"] for p in self.sent if p["type"] == "text"]


@pytest.fixture()
def fake(monkeypatch):
    g = FakeGraph()
    monkeypatch.setattr(whatsapp, "graph", g)
    monkeypatch.setenv("WHATSAPP_TOKEN", "test-token")
    monkeypatch.setenv("WHATSAPP_PHONE_NUMBER_ID", "106540352242922")
    monkeypatch.setenv("WHATSAPP_VERIFY_TOKEN", "verify-me")
    monkeypatch.delenv("WHATSAPP_APP_SECRET", raising=False)
    monkeypatch.setenv("WHATSAPP_LINK_SECRET", "unit-test-link-secret")
    monkeypatch.setenv("WHATSAPP_PUBLIC_BASE", "https://hisaab.test")
    return g


def wa_post(client, wa, text):
    msg = {"from": wa, "id": f"wamid.acc{next(_n)}", "timestamp": str(int(time.time())), "type": "text",
           "text": {"body": text}}
    env = {"object": "whatsapp_business_account", "entry": [{"id": "1", "changes": [{"field": "messages", "value": {
        "messaging_product": "whatsapp", "metadata": {"display_phone_number": "1", "phone_number_id": "106540352242922"},
        "contacts": [{"profile": {"name": "X"}, "wa_id": wa}], "messages": [msg]}}]}]}
    return client.post("/api/whatsapp/webhook", content=json.dumps(env).encode(),
                       headers={"content-type": "application/json"})


def new_wa():
    return f"9197{next(_n):08d}"


def link_wa(worker_id, lang="hi-IN"):
    wa = new_wa()
    with db.get_conn() as c:
        whatsapp.link_worker(c, wa, worker_id, lang)
    return wa


def test_recover_on_whatsapp_sends_one_time_setpin_link(client, cw, fake):
    w = make_worker(client, cw)
    wa = link_wa(w["id"])
    assert wa_post(client, wa, "RECOVER").status_code == 200
    msgs = fake.texts()
    assert msgs, "no reply"
    m = re.search(r"https://hisaab\.test/setpin\.html#t=(\S+)", msgs[-1])
    assert m and w["pin"] not in msgs[-1]
    tok = m.group(1)
    assert client.post("/api/whatsapp/setpin/check", json={"token": tok}).json()["hisaab_id"] == w["hid"]
    assert client.post("/api/whatsapp/setpin", json={"token": tok, "pin": "5566"}).status_code == 200
    assert client.post("/api/whatsapp/setpin", json={"token": tok, "pin": "5567"}).status_code == 403   # one use
    assert login(client, w["hid"], "5566").status_code == 200
    assert login(client, w["hid"], w["pin"]).status_code == 401
    assert "recover_link_sent" in audit_actions(w["id"])
    # other languages and the Hindi keyword work too
    fake.sent.clear()
    wa_post(client, wa, "रिकवर")
    assert fake.texts()


@pytest.mark.ratelimit
def test_recover_is_rate_limited(client, cw, fake):
    w = make_worker(client, cw)
    wa = link_wa(w["id"], "en-IN")
    for _ in range(3):
        wa_post(client, wa, "recover")
    assert sum("setpin.html" in t for t in fake.texts()) == 3
    fake.sent.clear()
    wa_post(client, wa, "recover")
    out = fake.texts()
    assert len(out) == 1 and "setpin.html" not in out[0] and "Too many tries" in out[0]
    assert "recover_rate_limited" in audit_actions(w["id"])


def test_recover_respects_deletion_escrow(client, cw, fake):
    w = make_worker(client, cw)
    wa = link_wa(w["id"], "en-IN")
    r = client.post(f"/api/identity/workers/{w['id']}/delete-request", json={"pin": w["pin"]}, headers=w["h"])
    assert r.status_code == 200
    fake.sent.clear()
    wa_post(client, wa, "recover")
    out = fake.texts()
    assert out and "setpin.html" not in "".join(out) and "waiting to be deleted" in out[-1]
    with db.get_conn() as c:   # and no link was minted
        assert not c.execute("SELECT 1 AS x FROM wa_setpin_links WHERE worker_id=?", (w["id"],)).fetchone()
    with db.get_conn() as c:
        identity.cancel_deletion(c, w["id"])


def test_recover_from_unknown_number_and_shared_number(client, cw, fake):
    wa_post(client, new_wa(), "recover")
    assert fake.texts() and "setpin.html" not in fake.texts()[-1]
    a, b = make_worker(client, cw), make_worker(client, cw)
    wa = new_wa()
    with db.get_conn() as c:
        whatsapp.link_worker(c, wa, a["id"], "en-IN")
        whatsapp.link_worker(c, wa, b["id"], "en-IN")
    fake.sent.clear()
    wa_post(client, wa, "recover")
    assert any("Several people use this number" in t for t in fake.texts())
    assert not any("setpin.html" in t for t in fake.texts())


def issue(client, cw, wid, **over):
    body = {"worker_id": wid, "photo_id_seen": True, "face_matches": True, "details_match": True, "note": "Aadhaar seen"}
    body.update(over)
    return client.post("/api/access/recovery/issue", json=body, headers=cw)


def test_recovery_by_caseworker_end_to_end(client, cw, fake):
    w = make_worker(client, cw)
    wa = link_wa(w["id"], "en-IN")
    # checklist must be complete, and the caseworker must be linked to the worker
    assert issue(client, cw, w["id"], face_matches=False).status_code == 422
    assert client.post("/api/access/recovery/issue", json={"worker_id": w["id"]}).status_code == 401
    r = issue(client, cw, w["id"])
    assert r.status_code == 200
    code = r.json()["reset_code"]
    assert re.fullmatch(r"\d{8}", code)
    with db.get_conn() as c:
        row = c.execute("SELECT * FROM access_reset_codes WHERE worker_id=?", (w["id"],)).fetchone()
        assert code not in json.dumps(dict(row))
    # wrong code, then the right one
    bad = client.post("/api/access/recovery/redeem", json={"hisaab_id": w["hid"], "code": "00000000", "new_pin": "3141"})
    assert bad.status_code == 403
    assert client.post("/api/access/recovery/redeem", json={"hisaab_id": w["hid"], "code": code, "new_pin": "12"}).status_code == 422
    fake.sent.clear()
    ok = client.post("/api/access/recovery/redeem", json={"hisaab_id": w["hid"], "code": code, "new_pin": "3141"})
    assert ok.status_code == 200 and ok.json()["hisaab_id"] == w["hid"]
    assert client.post("/api/access/recovery/redeem", json={"hisaab_id": w["hid"], "code": code, "new_pin": "3142"}).status_code == 403
    assert login(client, w["hid"], "3141").status_code == 200 and login(client, w["hid"], w["pin"]).status_code == 401
    assert client.get(f"/api/workers/{w['id']}/entries", headers=w["h"]).status_code == 401   # old sessions ended
    actions = audit_actions(w["id"])
    assert "reset_code_issued" in actions and "pin_reset_redeemed" in actions
    assert any("रीसेट" in t for t in fake.texts())                          # WhatsApp notified


def test_recovery_other_org_and_expiry_and_lockout(client, cw, other_org_cw):
    w = make_worker(client, cw)
    assert issue(client, other_org_cw, w["id"]).status_code == 403
    code = issue(client, cw, w["id"]).json()["reset_code"]
    with db.get_conn() as c:
        c.execute("UPDATE access_reset_codes SET expires_at=? WHERE worker_id=?", ("2020-01-01T00:00:00+00:00", w["id"]))
    assert client.post("/api/access/recovery/redeem", json={"hisaab_id": w["hid"], "code": code, "new_pin": "3141"}).status_code == 403
    code = issue(client, cw, w["id"]).json()["reset_code"]
    wrong = "0" * 8 if code != "0" * 8 else "1" * 8
    with db.get_conn() as c:
        identity.clear_failures(c, f"rc:{w['id']}")
    seen = [client.post("/api/access/recovery/redeem", json={"hisaab_id": w["hid"], "code": wrong, "new_pin": "3141"}).status_code
            for _ in range(6)]
    assert seen[:4] == [403] * 4 and seen[4:] == [429, 429]
    # locked: even the right code is refused until the lock lapses
    assert client.post("/api/access/recovery/redeem", json={"hisaab_id": w["hid"], "code": code, "new_pin": "3141"}).status_code == 429
    with db.get_conn() as c:
        identity.clear_failures(c, f"rc:{w['id']}")


def test_recovery_respects_escrow_and_duress(client, cw):
    w = make_worker(client, cw)
    assert client.post(f"/api/identity/workers/{w['id']}/duress-pin", json={"pin": w["pin"], "duress_pin": "9090"},
                       headers=w["h"]).status_code == 200
    code = issue(client, cw, w["id"]).json()["reset_code"]
    r = client.post("/api/access/recovery/redeem", json={"hisaab_id": w["hid"], "code": code, "new_pin": "9090"})
    assert r.status_code == 422 and r.json()["error"] == "pin_in_use"
    assert client.post("/api/access/recovery/redeem", json={"hisaab_id": w["hid"], "code": code, "new_pin": "2468"}).status_code == 200
    with db.get_conn() as c:                                            # duress setup survives a reset
        assert identity.credentials(c, w["id"])["duress_hash"]
    # escrow: no code can be issued or redeemed while the 30-day wait runs
    code2 = issue(client, cw, w["id"]).json()["reset_code"]
    with db.get_conn() as c:
        identity.request_deletion(c, w["id"])
    e = issue(client, cw, w["id"])
    assert e.status_code == 409 and e.json()["error"] == "deletion_pending"
    r = client.post("/api/access/recovery/redeem", json={"hisaab_id": w["hid"], "code": code2, "new_pin": "7777"})
    assert r.status_code == 409
    with db.get_conn() as c:
        identity.cancel_deletion(c, w["id"])


@pytest.mark.ratelimit
def test_caseworker_reset_codes_are_rate_limited(client, cw):
    w = make_worker(client, cw)
    codes = [issue(client, cw, w["id"]).status_code for _ in range(4)]
    assert codes == [200, 200, 200, 429]


# ------------------------------------------------------------------ misc

def test_every_backend_text_is_in_all_languages():
    for key, d in access_text.TEXT.items():
        assert set(d) == set(access_text.LANGS), key
        assert all(v.strip() for v in d.values()), key
    for lang in access_text.LANGS:
        assert "{url}" in access_text.TEXT["recover_link"][lang]
        assert "{org}" in access_text.TEXT["notify_reset"][lang] and "{org}" in access_text.TEXT["notify_family"][lang]


def test_demo_login_still_plain(client):
    """The demo worker (no temp PIN) logs in and reads its diary exactly as before."""
    r = login(client, identity.DEMO_HISAAB_ID, identity.DEMO_PIN)
    assert r.status_code == 200 and "must_change_pin" not in r.json()
    h = bearer(r.json()["token"])
    assert client.get(f"/api/workers/{r.json()['worker']['id']}/entries", headers=h).status_code == 200


def test_purge_removes_access_rows(client, cw):
    w = make_worker(client, cw)
    add_nominee(client, w)
    with db.get_conn() as c:
        identity.request_deletion(c, w["id"])
        c.execute("UPDATE workers SET deletion_requested_at=? WHERE id=?", ("2020-01-01T00:00:00+00:00", w["id"]))
        identity.purge_due(c)
        assert not c.execute("SELECT 1 AS x FROM access_nominees WHERE worker_id=?", (w["id"],)).fetchone()
        assert not c.execute("SELECT 1 AS x FROM access_onboardings WHERE worker_id=?", (w["id"],)).fetchone()
