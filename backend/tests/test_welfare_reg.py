"""welfare-reg: e-Shram / construction welfare board helper. Eligibility day count from the ledger,
status CRUD + masking + auth, alert selection and the WhatsApp reminder pass, caseworker read-only scope,
voice routes and demo invariants. Sarvam and the WhatsApp sender are mocked; no network."""
import itertools
from datetime import datetime, timedelta

import pytest

from app import agent_tools, auth, casework, demo_reset, identity, ledger, welfare, welfare_reg, whatsapp
from app import welfare_reg_text as wt
from app import welfare_reg_voice

LANGS = list(wt.LANGS)
_n = itertools.count(1)


def _worker(client, lang="hi-IN", city="Bengaluru"):
    return client.post("/api/workers", json={"name": f"Reg Worker {next(_n)}", "language": lang, "city": city,
                                              "phone": "9876543210"}).json()


def _day(n):
    return (welfare.today_ist() - timedelta(days=n)).isoformat()


def _work(client, wid, n, site="Tower A", contractor="Suresh", **kw):
    body = {"worker_id": wid, "work_date": _day(n), "hours": 8, "amount_paid": 600, "site": site,
            "contractor": contractor, **kw}
    r = client.post("/api/entries", json=body)
    assert r.status_code == 200, r.text
    return r.json()


def _put(client, wid, scheme, **kw):
    body = {"registered": True, **kw}
    return client.put(f"/api/workers/{wid}/welfare-reg/{scheme}", json=body)


# ------------------------------------------------------------------ eligibility: days from the ledger

def test_days_counted_from_ledger_window_and_non_work(client, conn):
    w = _worker(client)
    wid = w["id"]
    for n in (0, 1, 2, 30, 364):
        _work(client, wid, n)
    _work(client, wid, 365)                      # one day outside the 12-month window
    _work(client, wid, 400)
    client.post("/api/entries", json={"worker_id": wid, "entry_type": "advance", "advance": 100, "work_date": _day(5)})
    client.post("/api/entries", json={"worker_id": wid, "entry_type": "no_work", "work_date": _day(6)})
    client.post("/api/entries", json={"worker_id": wid, "entry_type": "kharchi", "amount_paid": 50, "work_date": _day(7)})
    c = client.get(f"/api/workers/{wid}/welfare-reg/check").json()
    assert c["days"]["construction"] == 5 and c["days"]["short_by"] == 85 and not c["days"]["enough"]
    assert c["days"]["window_start"] == _day(364)
    days = {x["key"]: x for x in c["bocw"]["checks"]}
    assert days["days"]["status"] == "no" and days["days"]["short_by"] == 85 and c["bocw"]["verdict"] == "no"
    assert c["next"]["kind"] == "eshram_now" and c["verify"] is True and c["checked_on"]


def test_non_construction_engagement_is_not_counted(client):
    w = _worker(client)
    wid = w["id"]
    for n in range(60):
        _work(client, wid, n, site="Tower A", contractor="Suresh")
    for n in range(60, 100):
        _work(client, wid, n, site="Farm Z", contractor="Mohan")
    assert client.get(f"/api/workers/{wid}/welfare-reg/check").json()["days"]["construction"] == 100
    b = client.get(f"/api/workers/{wid}/welfare/benefits").json()
    farm = next(e for e in b["engagements"] if e["site"] == "Farm Z")
    client.put(f"/api/workers/{wid}/welfare/work-type", json={"engagement_id": farm["engagement_id"], "work_type": "other"})
    c = client.get(f"/api/workers/{wid}/welfare-reg/check").json()
    assert c["days"]["construction"] == 60 and c["days"]["total"] == 100 and not c["days"]["enough"]
    rec = client.get(f"/api/workers/{wid}/welfare-reg/work-record?format=json").json()
    assert rec["days"] == 60 and all(r["site"] == "Tower A" for r in rec["rows"])


def test_ninety_days_apply_and_answers(client):
    w = _worker(client)
    wid = w["id"]
    for n in range(92):
        _work(client, wid, n)
    c = client.get(f"/api/workers/{wid}/welfare-reg/check?age=30&epfo=false&taxpayer=false").json()
    assert c["days"]["enough"] and c["bocw"]["verdict"] == "likely" and c["eshram"]["verdict"] == "likely"
    assert c["next"]["kind"] == "apply_bocw" and c["bocw"]["board"]["state"] == "Karnataka"
    assert c["bocw"]["board"]["url"].startswith("https://")
    # answers that disqualify, unanswered questions, bad input
    assert client.get(f"/api/workers/{wid}/welfare-reg/check?age=70").json()["eshram"]["verdict"] == "no"
    assert client.get(f"/api/workers/{wid}/welfare-reg/check?epfo=true").json()["eshram"]["verdict"] == "no"
    assert client.get(f"/api/workers/{wid}/welfare-reg/check").json()["eshram"]["verdict"] == "maybe"
    assert client.get(f"/api/workers/{wid}/welfare-reg/check?age=5").status_code == 422


def test_board_known_states_only_have_verified_links():
    for state, b in welfare_reg.BOARDS.items():
        assert b["url"] is None or b["url"].startswith("https://")
    assert welfare_reg.board_info("Kerala")["url"] is None          # not verified: no link
    assert welfare_reg.board_info("Atlantis") == {"state": "Atlantis", "name": None, "url": None, "known": False}


# ------------------------------------------------------------------ status CRUD + masking

def test_status_crud_and_masking(client):
    w = _worker(client)
    wid = w["id"]
    empty = client.get(f"/api/workers/{wid}/welfare-reg").json()
    assert empty["status"]["bocw"]["registered"] is False and empty["alerts"] == []
    r = _put(client, wid, "bocw", number="KA-12345678", state="Karnataka", registered_on="2026-01-10", expires_on="2027-01-09")
    assert r.status_code == 200, r.text
    v = r.json()
    assert v["number"] == "KA-12345678" and v["number_masked"] == "XXXXXXX5678"
    assert "12345" not in v["number_masked"]
    got = client.get(f"/api/workers/{wid}/welfare-reg").json()["status"]["bocw"]
    assert got["registered"] and got["expires_on"] == "2027-01-09" and got["state"] == "Karnataka"
    # un-register clears the number and dates
    r = _put(client, wid, "bocw", registered=False, number="KA-1", expires_on="2027-01-01")
    assert r.json()["registered"] is False and r.json()["number"] is None and r.json()["expires_on"] is None
    # validation
    assert _put(client, wid, "bocw", number="a b").status_code == 422
    assert _put(client, wid, "bocw", number="KA<script>").status_code == 422
    assert _put(client, wid, "bocw", registered_on="2026-05-01", expires_on="2026-01-01").status_code == 422
    assert _put(client, wid, "bocw", expires_on="not-a-date").status_code == 422
    assert _put(client, wid, "pension").status_code == 404
    assert welfare_reg.mask_number("AB123456789") == "XXXXXXX6789" and welfare_reg.mask_number("12") == "XXXX"
    assert welfare_reg.mask_number(None) is None


def test_renewal_states():
    t = welfare.today_ist()
    st = lambda d: welfare_reg.renewal_state((t + timedelta(days=d)).isoformat(), t)["state"]  # noqa: E731
    assert (st(-1), st(0), st(7), st(8), st(30), st(31)) == ("expired", "due7", "due7", "due30", "due30", "ok")
    assert welfare_reg.renewal_state(None)["state"] == "none"


@pytest.mark.auth
def test_auth_owner_only_full_number_and_writes(client, conn):
    from test_identity import cw_login, demo_login, H
    tok = demo_login(client)
    ctok = cw_login(client)
    tok = tok["token"] if isinstance(tok, dict) else tok
    wid = identity.worker_by_hisaab_id(conn, identity.DEMO_HISAAB_ID)["id"]
    try:
        assert client.get(f"/api/workers/{wid}/welfare-reg").status_code == 401
        assert client.put(f"/api/workers/{wid}/welfare-reg/bocw", json={"registered": True}).status_code == 401
        r = client.put(f"/api/workers/{wid}/welfare-reg/bocw", headers=H(tok),
                       json={"registered": True, "number": "KA99887766", "expires_on": "2030-01-01"})
        assert r.status_code == 200 and r.json()["number"] == "KA99887766"
        own = client.get(f"/api/workers/{wid}/welfare-reg", headers=H(tok)).json()["status"]["bocw"]
        assert own["number"] == "KA99887766"
        # the linked caseworker may read, but only the masked number; and cannot write
        cw = client.get(f"/api/workers/{wid}/welfare-reg", headers=H(ctok))
        assert cw.status_code == 200 and "number" not in cw.json()["status"]["bocw"]
        assert "KA9988" not in cw.text and cw.json()["status"]["bocw"]["number_masked"].endswith("7766")
        assert client.put(f"/api/workers/{wid}/welfare-reg/bocw", headers=H(ctok), json={"registered": False}).status_code == 403
        # another worker cannot read or write it
        other = client.post("/api/identity/register", json={"name": "Other One", "language": "hi-IN", "city": "Bengaluru",
                                                            "pin": "4321", "over18": True, "consents": {}}).json()
        ot = other["token"]
        assert client.get(f"/api/workers/{wid}/welfare-reg", headers=H(ot)).status_code == 403
        assert client.put(f"/api/workers/{wid}/welfare-reg/bocw", headers=H(ot), json={"registered": True}).status_code == 403
        # caseworker list: masked only
        lst = client.get("/api/casework/welfare-reg/statuses", headers=H(ctok))
        assert lst.status_code == 200 and "KA9988" not in lst.text
        assert lst.json()["statuses"][str(wid)]["bocw"]["registered"] is True
        assert client.get("/api/casework/welfare-reg/statuses", headers=H(tok)).status_code == 401   # worker token is not a caseworker
        assert client.get("/api/casework/welfare-reg/statuses").status_code == 401
    finally:
        conn.execute("DELETE FROM welfare_regs WHERE worker_id=?", (wid,))


def test_caseworker_scope_linked_workers_only(client, conn, monkeypatch):
    for code, key in (("WRORG", "wrorg"), ("WROTHER", "wrother")):
        if not conn.execute("SELECT 1 AS x FROM helpdesks WHERE code=?", (code,)).fetchone():
            conn.insert("INSERT INTO helpdesks (org_key, code, name, city, active) VALUES (?,?,?,?,1)",
                        (key, code, f"{code} Helpdesk", "Bengaluru"))
    linked, unlinked = _worker(client), _worker(client)
    for w in (linked, unlinked):
        _put(client, w["id"], "bocw", number="XY-55556666", expires_on=(welfare.today_ist() + timedelta(days=3)).isoformat())
    assert client.post(f"/api/workers/{linked['id']}/help/link", json={"code": "WRORG", "consent": True}).status_code == 200
    monkeypatch.setattr(auth, "require_caseworker", lambda request: {"id": 9, "org_id": "wrorg", "org": "wrorg", "name": "A", "org_name": "WR"})
    r = client.get("/api/casework/welfare-reg/statuses")
    assert r.status_code == 200
    st = r.json()["statuses"]
    assert str(linked["id"]) in st and str(unlinked["id"]) not in st
    b = st[str(linked["id"])]["bocw"]
    assert b["registered"] and b["renewal"]["state"] == "due7" and "number" not in b and b["number_masked"].endswith("6666")
    assert "55556666" not in r.text
    # a different org sees nothing of this worker
    monkeypatch.setattr(auth, "require_caseworker", lambda request: {"id": 9, "org_id": "wrother", "org": "wrother", "name": "B", "org_name": "O"})
    assert str(linked["id"]) not in client.get("/api/casework/welfare-reg/statuses").json()["statuses"]
    # no write route exists for caseworkers
    assert client.put("/api/casework/welfare-reg/statuses", json={}).status_code in (404, 405)
    assert client.post("/api/casework/welfare-reg/statuses", json={}).status_code in (404, 405)


# ------------------------------------------------------------------ alerts and reminders

def test_alert_selection_windows(client, conn):
    w = _worker(client)
    wid = w["id"]
    t = welfare.today_ist()
    wrow = {"id": wid, "language": "hi-IN"}
    kinds = lambda: sorted((a["kind"], a["scheme"]) for a in welfare_reg.alerts(conn, wrow, t))  # noqa: E731
    assert kinds() == []
    _put(client, wid, "bocw", expires_on=(t + timedelta(days=45)).isoformat())
    assert kinds() == []
    _put(client, wid, "bocw", expires_on=(t + timedelta(days=30)).isoformat())
    assert kinds() == [("renew30", "bocw")]
    _put(client, wid, "bocw", expires_on=(t + timedelta(days=7)).isoformat())
    assert kinds() == [("renew7", "bocw")]
    _put(client, wid, "bocw", expires_on=(t - timedelta(days=2)).isoformat())
    assert kinds() == [("expired", "bocw")]
    _put(client, wid, "bocw", registered=False)
    assert kinds() == []
    _put(client, wid, "eshram", expires_on=(t + timedelta(days=10)).isoformat())
    assert kinds() == [("renew30", "eshram")]
    for n in range(91):
        _work(client, wid, n)
    assert kinds() == [("apply90", "bocw"), ("renew30", "eshram")]
    _put(client, wid, "bocw", number="KA-1234")            # registered with the board: no "apply" nudge
    assert ("apply90", "bocw") not in kinds()
    api = client.get(f"/api/workers/{wid}/welfare-reg").json()
    assert api["alerts"] and all(a["text"] for a in api["alerts"])


def _wa_setup(conn, wid, last_inbound_hours=1, lang="hi-IN", active=1):
    conn.execute("DELETE FROM wa_links WHERE worker_id=?", (wid,))
    conn.execute("DELETE FROM wa_reminders WHERE worker_id=?", (wid,))
    conn.execute("DELETE FROM wreg_reminders WHERE worker_id=?", (wid,))
    conn.insert("INSERT INTO wa_links (wa_id, worker_id, language, linked_at, last_inbound_at, active) VALUES (?,?,?,?,?,?)",
                (f"91990000{wid:04d}", wid, lang, whatsapp.now_iso(), whatsapp.now_iso(timedelta(hours=-last_inbound_hours)), active))


@pytest.fixture()
def wa_on(monkeypatch):
    sent = []
    monkeypatch.setattr(whatsapp, "enabled", lambda: True)
    monkeypatch.setattr(whatsapp, "send_text", lambda wa_id, text: sent.append((wa_id, text)) or True)
    monkeypatch.setattr(whatsapp, "send_template", lambda *a, **k: sent.append(("template",)) or True)
    return sent


NOON = datetime.now(welfare.IST).replace(hour=12, minute=0, second=0, microsecond=0)   # today, noon IST (was a fixed date)


def test_reminders_send_once_in_window_and_respect_optout(client, conn, wa_on):
    w = _worker(client)
    wid = w["id"]
    _put(client, wid, "bocw", number="KA-777788889999", expires_on=(welfare.today_ist() + timedelta(days=6)).isoformat())
    _wa_setup(conn, wid)
    out = welfare_reg.run_reminders(conn, NOON)
    assert out["sent"] == 1 and len(wa_on) == 1
    text = wa_on[0][1]
    assert "7777" not in text and "8889999" not in text            # never the registration number
    # same alert again, even on another call: once only
    conn.execute("DELETE FROM wa_reminders WHERE worker_id=?", (wid,))
    assert welfare_reg.run_reminders(conn, NOON)["sent"] == 0 and len(wa_on) == 1
    # a different alert kind later (due30 -> due7 was one key; now expired) is a new alert
    _put(client, wid, "bocw", number="KA-1234", expires_on=(welfare.today_ist() - timedelta(days=1)).isoformat())
    conn.execute("DELETE FROM wa_reminders WHERE worker_id=?", (wid,))
    assert welfare_reg.run_reminders(conn, NOON)["sent"] == 1 and len(wa_on) == 2


def test_reminders_window_quiet_hours_optout_and_one_per_day(client, conn, wa_on):
    w = _worker(client)
    wid = w["id"]
    _put(client, wid, "eshram", number="E-12345678", expires_on=(welfare.today_ist() + timedelta(days=20)).isoformat())
    _wa_setup(conn, wid, last_inbound_hours=30)                      # outside the 24 h window
    out = welfare_reg.run_reminders(conn, NOON)
    assert out["sent"] == 0 and out["skipped_window"] >= 1 and not wa_on
    _wa_setup(conn, wid)
    q = welfare_reg.run_reminders(conn, NOON.replace(hour=22))       # quiet hours
    assert q["sent"] == 0 and q["skipped_quiet"] == 1 and not wa_on
    assert welfare_reg.run_reminders(conn, NOON.replace(hour=7))["skipped_quiet"] == 1
    _wa_setup(conn, wid, active=0)                                   # STOP / unlinked
    assert welfare_reg.run_reminders(conn, NOON)["sent"] == 0 and not wa_on
    _wa_setup(conn, wid)                                             # one WhatsApp message per day: overdue reminder already sent
    conn.insert("INSERT INTO wa_reminders (worker_id, wa_id, day, mode, sent_at) VALUES (?,?,?,?,?)",
                (wid, "x", __import__("datetime").date.today().isoformat(), "text", whatsapp.now_iso()))
    assert welfare_reg.run_reminders(conn, NOON)["sent"] == 0 and not wa_on
    # worker language is used
    _wa_setup(conn, wid, lang="en-IN")
    assert welfare_reg.run_reminders(conn, NOON)["sent"] == 1 and "e-Shram" in wa_on[0][1] and "20" in wa_on[0][1]


def test_apply90_reminder_and_failed_send_is_retried(client, conn, monkeypatch):
    w = _worker(client)
    wid = w["id"]
    for n in range(91):
        _work(client, wid, n)
    _wa_setup(conn, wid, lang="en-IN")
    monkeypatch.setattr(whatsapp, "enabled", lambda: True)
    monkeypatch.setattr(whatsapp, "send_text", lambda *a: False)       # Meta refuses
    assert welfare_reg.run_reminders(conn, NOON)["failed"] == 1
    sent = []
    monkeypatch.setattr(whatsapp, "send_text", lambda wa_id, text: sent.append(text) or True)
    assert welfare_reg.run_reminders(conn, NOON)["sent"] == 1
    assert "91" in sent[0] and "apply" in sent[0]
    assert welfare_reg.run_reminders(conn, NOON)["sent"] == 0


def test_main_reminder_cron_calls_welfare_reg_and_is_noop_when_disabled(client, conn, monkeypatch):
    out = whatsapp.run_reminders(conn)                                  # no token: whole run is a no-op
    assert out.get("disabled") is True
    w = _worker(client)
    _put(client, w["id"], "bocw", number="KA-4444", expires_on=(welfare.today_ist() + timedelta(days=5)).isoformat())
    _wa_setup(conn, w["id"])
    sent = []
    monkeypatch.setattr(whatsapp, "enabled", lambda: True)
    monkeypatch.setattr(whatsapp, "send_text", lambda wa_id, text: sent.append(text) or True)
    monkeypatch.setattr(welfare_reg, "_quiet", lambda now: False)
    out = whatsapp.run_reminders(conn)
    assert "welfare_reg" in out and out["welfare_reg"]["sent"] >= 1 and sent


def test_texts_complete_in_all_languages():
    for key, entry in wt.TEXT.items():
        assert set(entry) == set(LANGS), key
        for lang, s in entry.items():
            assert s.strip(), (key, lang)
    for s in wt.SCHEME.values():
        assert set(s) == set(LANGS)
    for lang in LANGS:                      # placeholders format in every language
        a = {"kind": "renew7", "scheme": "bocw", "date": "2027-01-01", "days_left": 5}
        assert welfare_reg.alert_text(a, lang) and welfare_reg.alert_text({"kind": "apply90", "scheme": "bocw", "n": 95}, lang)
        assert "95" in welfare_reg.alert_text({"kind": "apply90", "scheme": "bocw", "n": 95}, lang)
    # WhatsApp text messages stay short
    for key in ("rem_renew30", "rem_renew7", "rem_apply90"):
        assert all(len(wt.tx(key, c, scheme=wt.scheme_name("bocw", c), date="31 Dec", days=30, n=95)) < 600 for c in LANGS)


# ------------------------------------------------------------------ work record, voice, demo

def test_work_record_page_is_labelled_own_record(client):
    w = _worker(client, lang="hi-IN")
    for n in (0, 1, 2):
        _work(client, w["id"], n)
    r = client.get(f"/api/workers/{w['id']}/welfare-reg/work-record")
    assert r.status_code == 200 and "text/html" in r.headers["content-type"]
    assert "not an official or board certificate" in r.text and "मेरा अपना रिकॉर्ड" in r.text
    assert _day(0) in r.text and "SHA-256" in r.text or "hash" in r.text
    j = client.get(f"/api/workers/{w['id']}/welfare-reg/work-record?format=json").json()
    assert j["days"] == 3 and j["rows"][0]["entry_id"] and len(j["rows"][0]["hash"]) == 12 and not j["enough"]


def test_voice_phrases_route_and_tools_answer(client, conn):
    cases = {"मेरा लेबर कार्ड कब खत्म होगा?": ("registration_status", "bocw"),
             "ई-श्रम कार्ड बनवाना है": ("start_registration", "eshram"),
             "Mera labour card kab khatam hoga": ("registration_status", "bocw"),
             "When does my labour card expire": ("registration_status", "bocw"),
             "e shram card banwana hai": ("start_registration", "eshram"),
             "என் லேபர் கார்டு எப்போது முடியும்": ("registration_status", "bocw"),
             "ఈ శ్రమ కార్డ్ చేయించుకోవాలి": ("start_registration", "eshram")}
    for text, (tool, scheme) in cases.items():
        m = welfare_reg_voice.match(text)
        assert m and m["tool"] == tool and m["args"]["scheme"] == scheme and m["go"] == "wreg", text
    assert welfare_reg_voice.match("aaj 8 ghante kaam kiya") is None
    from app import voice_agent_routes
    assert voice_agent_routes.match("मेरा लेबर कार्ड कब खत्म होगा?")["tool"] == "registration_status"
    assert voice_agent_routes.match("मेरी चोट दिखाओ")["tool"] == "list_injuries"        # old routes still work
    assert voice_agent_routes.match("मुझे क्या लाभ मिल सकता है")["tool"] == "check_benefits"

    w = _worker(client, lang="en-IN")
    wid = w["id"]
    worker = {**w}
    for n in range(4):
        _work(client, wid, n)
    r = agent_tools.run_tool("registration_status", conn, worker, {"scheme": "bocw"})
    assert r["ok"] and "not recorded" in r["speak"]["en-IN"] and "4 days" in r["speak"]["en-IN"] and r["ui"]["go"] == "wreg"
    _put(client, wid, "bocw", number="KA-1234", expires_on=(welfare.today_ist() + timedelta(days=40)).isoformat())
    r = agent_tools.run_tool("registration_status", conn, worker, {"scheme": "bocw"})
    assert "40 days left" in r["speak"]["en-IN"] and set(r["speak"]) == set(LANGS)
    _put(client, wid, "bocw", number="KA-1234", expires_on=(welfare.today_ist() - timedelta(days=3)).isoformat())
    assert "ended" in agent_tools.run_tool("registration_status", conn, worker, {})["speak"]["en-IN"]
    _put(client, wid, "bocw", number="KA-1234")
    assert "end date" in agent_tools.run_tool("registration_status", conn, worker, {})["speak"]["en-IN"]
    s = agent_tools.run_tool("start_registration", conn, worker, {"scheme": "eshram"})
    assert s["ui"] == {"go": "wreg", "scheme": "eshram"} and "e-Shram" in s["speak"]["en-IN"]
    assert {"registration_status", "start_registration"} <= set(agent_tools.TOOLS)


def test_demo_ramesh_not_registered_with_twelve_days_and_reset_restores(client, conn):
    w = identity.worker_by_hisaab_id(conn, identity.DEMO_HISAAB_ID)
    wid = w["id"]
    demo_reset.demo_reset(conn)
    before = demo_reset.demo_summary(conn, db_worker(conn, wid))
    c = client.get(f"/api/workers/{wid}/welfare-reg/check").json()
    assert c["days"]["construction"] == 12 and c["days"]["short_by"] == 78
    assert c["next"]["kind"] == "eshram_now" and c["bocw"]["registered"] is False
    assert client.get(f"/api/workers/{wid}/welfare-reg").json()["alerts"] == []
    # the demo user records a registration and a reminder is logged; money and diary are untouched
    _put(client, wid, "bocw", number="KA-DEMO-0001", expires_on=(welfare.today_ist() + timedelta(days=3)).isoformat())
    conn.insert("INSERT INTO wreg_reminders (worker_id, kind, rkey, sent_at) VALUES (?,?,?,?)", (wid, "renew7:bocw", "x", ledger.now_iso()))
    mid = demo_reset.demo_summary(conn, db_worker(conn, wid))
    assert mid == before
    demo_reset.demo_reset(conn)
    assert client.get(f"/api/workers/{wid}/welfare-reg").json()["status"]["bocw"]["registered"] is False
    assert conn.execute("SELECT COUNT(*) AS n FROM wreg_reminders WHERE worker_id=?", (wid,)).fetchone()["n"] == 0
    after = demo_reset.demo_summary(conn, db_worker(conn, wid))
    assert after == before and after["entries"] == 12


def db_worker(conn, wid):
    from app import db
    return db.get_worker(conn, wid)


def test_reset_only_touches_demo_worker(client, conn):
    other = _worker(client)
    _put(client, other["id"], "bocw", number="KA-KEEP-9999")
    demo_reset.demo_reset(conn)
    assert client.get(f"/api/workers/{other['id']}/welfare-reg").json()["status"]["bocw"]["registered"] is True
