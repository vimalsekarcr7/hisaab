"""Welfare feature: injury log (hash-chained), injury record page, claim annex, caseworker view,
day counting for the benefits helper, work days certificate, helpdesk ask, voice tools, texts."""
import hashlib
from datetime import timedelta

import pytest

from app import agent_tools, auth, casework, ledger, welfare
from app import welfare_text as wt

JPEG = b"\xff\xd8\xff\xe0" + b"\x00\x10JFIF" + b"z" * 400


def _worker(client, name="Welfare Worker", lang="hi-IN", city="Bengaluru"):
    return client.post("/api/workers", json={"name": name, "language": lang, "city": city,
                                              "phone": "9876543210"}).json()


def _work(client, wid, day, **kw):
    body = {"worker_id": wid, "work_date": day, "hours": 8, "amount_paid": 600, "site": "Tower A",
            "contractor": "Suresh", **kw}
    r = client.post("/api/entries", json=body)
    assert r.status_code == 200, r.text
    return r.json()


def _day(n):
    return (welfare.today_ist() - timedelta(days=n)).isoformat()


def _injury(client, wid, **kw):
    body = {"what_happened": "Brick fell on my left hand", "injury_date": _day(1), "body_part": "arm",
            "told_name": "Suresh", "told_role": "contractor", "care": "hospital", "medical_cost": 1500,
            "medical_paid_by": "worker", "days_lost": 4, **kw}
    r = client.post(f"/api/workers/{wid}/injuries", json=body)
    assert r.status_code == 200, r.text
    return r.json()


# ------------------------------------------------------------------ injury log

def test_injury_saved_and_hash_chain_valid(client, conn):
    w = _worker(client)
    _work(client, w["id"], _day(3))
    inj = _injury(client, w["id"])
    assert inj["days_lost"] == 4 and inj["body_part"] == "arm" and inj["hospital"] and inj["first_aid"]
    assert inj["entry_id"] and inj["entry_hash"]
    entry = conn.execute("SELECT * FROM entries WHERE id=?", (inj["entry_id"],)).fetchone()
    assert entry["entry_type"] == "injury" and entry["hash"] == inj["entry_hash"]
    meta = ledger.list_entries(conn, w["id"], newest_first=False)[-1]["meta"]
    assert meta["injury_id"] == inj["id"] and meta["days_lost"] == 4
    assert not entry["amount"] and not entry["amount_paid"] and not entry["advance"]
    assert client.get(f"/api/workers/{w['id']}/verify").json()["valid"] is True
    # tamper with the injury meta: the chain notices
    conn.execute("UPDATE entries SET meta=? WHERE id=?", ('{"days_lost": 0}', inj["entry_id"]))
    assert client.get(f"/api/workers/{w['id']}/verify").json()["valid"] is False


def test_injury_defaults_to_current_engagement(client):
    w = _worker(client)
    _work(client, w["id"], _day(2))
    inj = _injury(client, w["id"])
    assert inj["site"] == "Tower A" and inj["contractor"] == "Suresh" and inj["engagement_id"]


def test_injury_entry_is_ignored_by_balances(client, conn):
    w = _worker(client)
    _work(client, w["id"], _day(3), amount_paid=400, amount_pending=200)
    before = client.get(f"/api/workers/{w['id']}/summary").json()
    _injury(client, w["id"])
    after = client.get(f"/api/workers/{w['id']}/summary").json()
    for k in ("net_owed", "total_paid", "total_pending", "total_advance", "days_worked", "total_shortfall",
              "total_hours"):
        assert after[k] == before[k], k
    assert after["injuries"]["count"] == 1 and after["injuries"]["days_lost"] == 4
    assert after["chain_valid"] is True
    # and the injury day is not counted as a work day
    assert welfare.work_days(conn, {"id": w["id"]})["total"] == 1


def test_injury_validation(client):
    w = _worker(client)
    url = f"/api/workers/{w['id']}/injuries"
    assert client.post(url, json={"what_happened": " "}).status_code == 422
    assert client.post(url, json={"what_happened": "x" * 3, "injury_date": "2999-01-01"}).status_code == 422
    assert client.post(url, json={"what_happened": "cut", "injury_date": "not-a-date"}).status_code == 422
    assert client.post(url, json={"what_happened": "cut", "injury_time": "99:99"}).status_code == 422
    assert client.post(url, json={"what_happened": "cut", "medical_paid_by": "santa"}).status_code == 422
    assert client.post(url, json={"what_happened": "cut", "days_lost": -1}).status_code == 422
    assert client.post(url, json={"what_happened": "cut", "care": "magic"}).status_code == 422
    ok = client.post(url, json={"what_happened": "cut finger", "body_part": "weird"})
    assert ok.status_code == 200 and ok.json()["body_part"] == "other"
    assert ok.json()["injury_date"] == welfare.today_ist().isoformat()


def test_injury_with_photo_links_evidence_and_hash(client, conn):
    w = _worker(client)
    r = client.post(f"/api/workers/{w['id']}/evidence/photo", data={"kind": "injury"},
                    files={"file": ("p.jpg", JPEG, "image/jpeg")})
    assert r.status_code == 200, r.text
    ev = r.json()
    inj = _injury(client, w["id"], evidence_ids=[ev["id"]])
    assert [e["id"] for e in inj["evidence"]] == [ev["id"]]
    assert inj["evidence"][0]["sha256"] == hashlib.sha256(JPEG).hexdigest()
    row = conn.execute("SELECT entry_id FROM evidence WHERE id=?", (ev["id"],)).fetchone()
    assert row["entry_id"] == inj["entry_id"]
    meta = ledger.list_entries(conn, w["id"])[0]["meta"]
    assert meta["evidence"][0]["sha256"] == ev["sha256"]
    # somebody else's evidence is refused
    other = _worker(client, "Other")
    r2 = client.post(f"/api/workers/{other['id']}/evidence/photo", data={"kind": "injury"},
                     files={"file": ("p.jpg", JPEG + b"1", "image/jpeg")}).json()
    bad = client.post(f"/api/workers/{w['id']}/injuries",
                      json={"what_happened": "fell", "evidence_ids": [r2["id"]]})
    assert bad.status_code == 422


def test_injury_list_and_detail(client):
    w = _worker(client)
    a = _injury(client, w["id"], injury_date=_day(5), days_lost=2)
    b = _injury(client, w["id"], injury_date=_day(1), days_lost=3)
    lst = client.get(f"/api/workers/{w['id']}/injuries").json()
    assert [i["id"] for i in lst["injuries"]] == [b["id"], a["id"]]
    assert lst["totals"] == {"count": 2, "days_lost": 5, "medical_cost": 3000.0}
    assert client.get(f"/api/workers/{w['id']}/injuries/{a['id']}").json()["days_lost"] == 2
    assert client.get(f"/api/workers/{w['id']}/injuries/99999").status_code == 404


def test_witness_flow_reuses_evidence_witness(client):
    w = _worker(client)
    inj = _injury(client, w["id"])
    r = client.post(f"/api/workers/{w['id']}/entries/{inj['entry_id']}/witness")
    assert r.status_code == 200, r.text
    code = r.json()["code"]
    assert client.post(f"/api/witness/{code}/confirm", data={"name": "Raju"}).status_code == 200
    got = client.get(f"/api/workers/{w['id']}/injuries/{inj['id']}").json()
    assert got["witnesses"][0]["name"] == "Raju"
    assert "Raju" in client.get(f"/api/workers/{w['id']}/injuries/record").text


# ------------------------------------------------------------------ printable record + annex

def test_injury_record_page_has_facts_and_verify_flags(client):
    w = _worker(client, lang="hi-IN")
    inj = _injury(client, w["id"], what_happened="Fell from scaffold <b>x</b>")
    html = client.get(f"/api/workers/{w['id']}/injuries/record").text
    assert "चोट का रिकॉर्ड" in html and "Injury record" in html
    assert "Fell from scaffold &lt;b&gt;x&lt;/b&gt;" in html and "<b>x</b>" not in html
    assert inj["entry_hash"] in html and "Suresh" in html
    assert "1500" in html and "verify with caseworker" in html
    assert "Social Security, 2020" in html or "Social Security" in html
    one = client.get(f"/api/workers/{w['id']}/injuries/record?injury_id={inj['id']}")
    assert one.status_code == 200
    assert client.get(f"/api/workers/{w['id']}/injuries/record?injury_id=99999").status_code == 404


def test_injury_record_page_english_worker_single_language(client):
    w = _worker(client, lang="en-IN")
    _injury(client, w["id"])
    html = client.get(f"/api/workers/{w['id']}/injuries/record").text
    assert "Injury record" in html and "चोट" not in html


def test_injury_annex_in_wage_claim(client):
    w = _worker(client)
    _work(client, w["id"], _day(4))
    plain = client.get(f"/api/workers/{w['id']}/complaint").text
    assert "Annex: injuries at work" not in plain
    inj = _injury(client, w["id"])
    html = client.get(f"/api/workers/{w['id']}/complaint").text
    assert "Annex: injuries at work" in html and "Brick fell" in html and inj["entry_hash"][:10] in html


def test_injuries_visible_to_linked_caseworker(client, conn, monkeypatch):
    w = _worker(client, "Case Worker One")
    _work(client, w["id"], _day(4))
    inj = _injury(client, w["id"])
    conn.insert("INSERT INTO worker_org_links (worker_id, org_id, consented_at, org_name, scope) "
                "VALUES (?,?,?,?,?)", (w["id"], "welfareorg", casework.now_iso(), "Welfare Org", "x"))
    monkeypatch.setattr(auth, "require_caseworker", lambda request: {
        "id": 1, "org_id": "welfareorg", "name": "Asha", "org_name": "Welfare Org"})
    d = client.get(f"/api/casework/workers/{w['id']}").json()
    assert d["injuries"][0]["id"] == inj["id"] and d["injuries"][0]["days_lost"] == 4
    case = client.post("/api/casework/cases", json={"worker_id": w["id"]}).json()
    pk = client.get(f"/api/casework/cases/{case['id']}/packet").text
    assert "Injuries at work (1)" in pk and "Brick fell" in pk


# ------------------------------------------------------------------ day counting

def test_work_days_window_and_dedupe(client, conn):
    w = _worker(client)
    wid = w["id"]
    _work(client, wid, _day(0))
    _work(client, wid, _day(0), hours=2, amount_paid=100)          # same day twice: one day
    _work(client, wid, _day(30))
    _work(client, wid, _day(364))                                   # last day inside the window
    _work(client, wid, _day(366))                                   # outside
    _work(client, wid, _day(500))                                   # outside
    client.post("/api/entries", json={"worker_id": wid, "entry_type": "advance", "advance": 100,
                                      "work_date": _day(10)})        # not a work day
    client.post("/api/entries", json={"worker_id": wid, "entry_type": "no_work", "work_date": _day(11)})
    wd = welfare.work_days(conn, {"id": wid})
    assert wd["total"] == 3 and wd["construction"] == 3
    assert wd["window_start"] == _day(364) and wd["window_end"] == _day(0)
    assert len(wd["engagements"]) == 1 and wd["engagements"][0]["days"] == 3
    assert not wd["enough"] and wd["short_by"] == 87


def test_work_days_reach_ninety_and_work_type_split(client, conn):
    w = _worker(client)
    wid = w["id"]
    for n in range(95):
        _work(client, wid, _day(n), site="Tower A", contractor="Suresh")
    for n in range(95, 110):
        _work(client, wid, _day(n), site="Farm Z", contractor="Mohan")
    b = client.get(f"/api/workers/{wid}/welfare/benefits").json()
    assert b["days"]["total"] == 110 and b["days"]["construction"] == 110 and b["days"]["enough"]
    assert len(b["engagements"]) == 2
    farm = next(e for e in b["engagements"] if e["site"] == "Farm Z")
    r = client.put(f"/api/workers/{wid}/welfare/work-type",
                   json={"engagement_id": farm["engagement_id"], "work_type": "other"})
    assert r.status_code == 200
    b2 = client.get(f"/api/workers/{wid}/welfare/benefits").json()
    assert b2["days"]["total"] == 110 and b2["days"]["construction"] == 95 and b2["days"]["enough"]
    client.put(f"/api/workers/{wid}/welfare/work-type", json={"engagement_id": farm["engagement_id"],
                                                              "work_type": "construction"})
    assert client.get(f"/api/workers/{wid}/welfare/benefits").json()["days"]["construction"] == 110
    assert client.put(f"/api/workers/{wid}/welfare/work-type",
                      json={"engagement_id": 999999, "work_type": "other"}).status_code == 404
    assert client.put(f"/api/workers/{wid}/welfare/work-type",
                      json={"engagement_id": None, "work_type": "mining"}).status_code == 422


def test_benefits_screen_data(client):
    w = _worker(client, lang="en-IN")
    wid = w["id"]
    empty = client.get(f"/api/workers/{wid}/welfare/benefits").json()
    assert empty["days"]["total"] == 0 and "Start logging" in empty["speak"]
    for n in range(10):
        _work(client, wid, _day(n))
    b = client.get(f"/api/workers/{wid}/welfare/benefits").json()
    assert b["days"]["total"] == 10 and b["days"]["short_by"] == 80 and b["days"]["need"] == 90
    assert "about 80 more" in b["speak"] and "e-Shram" in b["speak"]
    assert b["bocw"]["verify"] is True and b["eshram"]["url"] == "https://eshram.gov.in" and b["eshram"]["free"]
    assert "d_cert" in b["documents"] and "d_aadhaar" in b["documents"]
    assert b["help"]["linked"] is False and b["help"]["referrals"]   # referral directory when not linked
    assert b["injuries"]["count"] == 0


def test_benefits_speak_in_worker_language(client):
    w = _worker(client, lang="ta-IN")
    for n in range(95):
        _work(client, w["id"], _day(n))
    b = client.get(f"/api/workers/{w['id']}/welfare/benefits").json()
    assert "95" in b["speak"] and "கடந்த 12 மாதங்களில்" in b["speak"]


def test_work_days_certificate_page(client):
    w = _worker(client, lang="hi-IN")
    for n in range(5):
        _work(client, w["id"], _day(n))
    html = client.get(f"/api/workers/{w['id']}/welfare/work-days-certificate").text
    assert "Work days certificate request" in html and "काम के दिनों के प्रमाणपत्र" in html
    assert "Tower A" in html and "Suresh" in html and "<b>5</b>" in html
    assert "verify with caseworker" in html and "Aadhaar" in html
    assert "Latest record hash" in html


# ------------------------------------------------------------------ helpdesk

def test_ask_help_without_link_returns_referrals(client):
    w = _worker(client)
    r = client.post(f"/api/workers/{w['id']}/welfare/help", json={"topic": "bocw"}).json()
    assert r["sent"] is False and r["linked"] is False and r["referrals"]
    assert client.post(f"/api/workers/{w['id']}/welfare/help", json={"topic": "nope"}).status_code == 422


def test_ask_help_creates_then_appends_case_note(client, conn):
    w = _worker(client, "Helped Worker")
    for n in range(4):
        _work(client, w["id"], _day(n))
    conn.insert("INSERT INTO worker_org_links (worker_id, org_id, consented_at, org_name, scope) "
                "VALUES (?,?,?,?,?)", (w["id"], "helporg", casework.now_iso(), "Help Org", "x"))
    r = client.post(f"/api/workers/{w['id']}/welfare/help", json={"topic": "bocw", "note": "please help"}).json()
    assert r["sent"] and r["created"] and r["org_name"] == "Help Org"
    note = conn.execute("SELECT text FROM case_notes WHERE case_id=?", (r["case_id"],)).fetchone()["text"]
    assert "4 work days" in note and "please help" in note
    _injury(client, w["id"])
    r2 = client.post(f"/api/workers/{w['id']}/welfare/help", json={"topic": "injury"}).json()
    assert r2["sent"] and not r2["created"] and r2["case_id"] == r["case_id"]
    notes = conn.execute("SELECT text FROM case_notes WHERE case_id=?", (r["case_id"],)).fetchall()
    assert len(notes) == 2 and any("injury" in n["text"].lower() for n in notes)


# ------------------------------------------------------------------ voice tools

def _run(conn, worker, name, args=None, confirmed=False):
    return agent_tools.run_tool(name, conn, worker, args or {}, confirmed=confirmed)


def test_voice_tools_registered():
    for n in ("report_injury", "list_injuries", "check_benefits", "open_benefit_guide", "open_injury_form"):
        assert n in agent_tools.TOOLS
    assert agent_tools.TOOLS["report_injury"].confirm is True and agent_tools.TOOLS["report_injury"].commit


def test_report_injury_asks_follow_up_questions_in_order(client, conn):
    w = _worker(client, lang="hi-IN")
    p = _run(conn, w, "report_injury", {})
    assert p["ok"] is False and p["data"]["question"] == "q_what" and "क्या हुआ" in agent_tools.speak_text(p, "hi-IN")
    p = _run(conn, w, "report_injury", {"what_happened": "haath kata"})
    assert p["data"]["question"] == "q_when"
    p = _run(conn, w, "report_injury", {"what_happened": "haath kata", "when": "yesterday"})
    assert p["data"]["question"] == "q_told"
    p = _run(conn, w, "report_injury", {"what_happened": "haath kata", "when": "yesterday", "told_name": "nobody"})
    assert p["data"]["question"] == "q_days"
    assert conn.execute("SELECT COUNT(*) AS n FROM injuries WHERE worker_id=?", (w["id"],)).fetchone()["n"] == 0


def test_report_injury_preview_then_commit(client, conn):
    w = _worker(client, lang="en-IN")
    args = {"what_happened": "cut my hand on a sheet", "when": "yesterday", "told_name": "Suresh",
            "days_lost": 2, "body_part": "arm"}
    p = _run(conn, w, "report_injury", args)
    assert p["ok"] and p["data"]["needs_confirmation"]
    said = agent_tools.speak_text(p, "en-IN")
    assert "cut my hand" in said and "Suresh" in said and "2" in said and "yes" in said.lower()
    assert conn.execute("SELECT COUNT(*) AS n FROM injuries WHERE worker_id=?", (w["id"],)).fetchone()["n"] == 0
    pend = p["data"]["pending"]
    assert pend["tool"] == "report_injury"
    assert pend["args"]["injury_date"] == _day(1)
    c = _run(conn, w, "report_injury", pend["args"], confirmed=True)
    assert c["ok"] and c["ui"]["go"] == "injury" and c["data"]["injury"]["days_lost"] == 2
    assert "Saved" in agent_tools.speak_text(c, "en-IN")
    assert ledger.verify(conn, w["id"])["valid"]
    assert conn.execute("SELECT COUNT(*) AS n FROM entries WHERE worker_id=? AND entry_type='injury'",
                        (w["id"],)).fetchone()["n"] == 1


def test_list_injuries_tool(client, conn):
    w = _worker(client, lang="en-IN")
    r = _run(conn, w, "list_injuries")
    assert "No injury" in agent_tools.speak_text(r, "en-IN")
    _injury(client, w["id"])
    r = _run(conn, w, "list_injuries")
    said = agent_tools.speak_text(r, "en-IN")
    assert "1 injuries" in said and "Brick fell" in said and r["ui"]["go"] == "injury"


def test_check_benefits_and_open_guide_tools(client, conn):
    w = _worker(client, lang="en-IN")
    for n in range(20):
        _work(client, w["id"], _day(n))
    r = _run(conn, w, "check_benefits")
    said = agent_tools.speak_text(r, "en-IN")
    assert "20 work days" in said and "about 70 more" in said and r["data"]["days_total"] == 20
    for lang in wt.LANGS:
        assert agent_tools.speak_text(r, lang)
    g = _run(conn, w, "open_benefit_guide")
    assert g["ui"]["go"] == "benefits" and g["ok"]
    assert _run(conn, w, "open_injury_form")["ui"]["go"] == "injury_new"


# ------------------------------------------------------------------ texts, auth

def test_all_texts_have_eight_languages():
    for key, d in wt.TEXT.items():
        if key.startswith("help_note_"):
            continue
        assert set(d) == set(wt.LANGS), key
        assert all(v.strip() for v in d.values()), key
    for table in (wt.BODY_PARTS, wt.PAID_BY, wt.CARE):
        for key, d in table.items():
            assert set(d) == set(wt.LANGS), key
    s = wt.app_strings()
    assert all(set(v) == set(wt.LANGS) for v in s.values())


def test_format_strings_fill_in_every_language():
    for lang in wt.LANGS:
        wt.tx("confirm", lang, date="1 May", what="x", told="y", days=2)
        wt.tx("list", lang, n=2, date="1 May", what="x", days=2)
        wt.tx("ben_have", lang, days=1, cdays=1, need=90)
        wt.tx("ben_short", lang, days=1, cdays=1, need=90, short=89)


def test_strings_endpoint(client):
    s = client.get("/api/welfare/strings").json()
    assert "w_g_bocw_1" in s["strings"] and "w_bp_head" in s["strings"] and "head" in s["body_parts"]


@pytest.mark.auth
def test_routes_require_worker_access(client):
    for path in ("/injuries", "/injuries/record", "/welfare/benefits", "/welfare/work-days-certificate"):
        assert client.get(f"/api/workers/1{path}").status_code == 401
    assert client.post("/api/workers/1/injuries", json={"what_happened": "cut"}).status_code == 401
    assert client.post("/api/workers/1/welfare/help", json={"topic": "bocw"}).status_code == 401


def test_generic_entry_route_refuses_injury_type(client):
    r = client.post("/api/entries", json={"worker_id": 1, "entry_type": "injury", "work_date": "2026-12-01"})
    assert r.status_code == 422


def test_extractor_never_yields_injury_type():
    from app.extractor import Draft
    assert Draft(entry_type="injury").entry_type == "note"
