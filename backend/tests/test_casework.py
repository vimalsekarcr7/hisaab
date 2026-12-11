"""Casework agent: s.45 claim, minimum-wage dataset, helpdesk link + consent, cases + metrics,
case packet, referral directory, voice tools."""
from datetime import date, datetime, timedelta, timezone

import pytest

from app import agent_tools, auth, casework, casework_text, complaint, db, i18n, wages

LANGS = ["hi-IN", "bn-IN", "od-IN", "ta-IN", "te-IN", "kn-IN", "ml-IN", "en-IN"]


# ------------------------------------------------------------------ helpers

@pytest.fixture()
def as_cw(monkeypatch):
    """Authenticate caseworker requests as a given org."""
    def _set(org="testorg", cid=7, name="Asha"):
        monkeypatch.setattr(auth, "require_caseworker", lambda request: {
            "id": cid, "org_id": org, "name": name, "org_name": f"{org} helpdesk"})
    return _set


def _helpdesk(conn, code, key):
    if not conn.execute("SELECT 1 AS x FROM helpdesks WHERE code=?", (code,)).fetchone():
        conn.insert("INSERT INTO helpdesks (org_key, code, name, city, active) VALUES (?,?,?,?,1)",
                    (key, code, f"{code.title()} Helpdesk", "Bengaluru"))


def _worker(client, name="Test Worker", lang="hi-IN", city="Bengaluru", phone="9876543210"):
    return client.post("/api/workers", json={"name": name, "language": lang, "city": city, "phone": phone}).json()


def _entry(client, wid, day, hours=8, paid=300, pending=400, advance=0, **kw):
    body = {"worker_id": wid, "work_date": day, "hours": hours, "amount_paid": paid,
            "amount_pending": pending, "advance": advance, "site": "Hebbal site",
            "contractor": "Ravi (thekedar)", **kw}
    r = client.post("/api/entries", json=body)
    assert r.status_code == 200, r.text
    return r.json()


def _days_ago(n):
    return (date.today() - timedelta(days=n)).isoformat()


def _link(client, wid, code="TESTORG"):
    return client.post(f"/api/workers/{wid}/help/link", json={"code": code, "consent": True})


@pytest.fixture()
def org(client, conn):
    _helpdesk(conn, "TESTORG", "testorg")
    _helpdesk(conn, "OTHERORG", "otherorg")


@pytest.fixture()
def linked(client, org, as_cw):
    as_cw("testorg")
    w = _worker(client)
    for n in (5, 4, 3):
        _entry(client, w["id"], _days_ago(n))
    assert _link(client, w["id"]).status_code == 200
    return w


# ------------------------------------------------------------------ s.45 claim

def test_claim_cites_the_right_law_and_authority(client, monkeypatch):
    monkeypatch.setattr(casework, "engagement_info", lambda conn, wid, rows, eid=None: {
        "contractor": "Ravi Contractor", "contractor_phone": "9000011111",
        "principal_employer": "Skyline Builders Pvt Ltd", "site": "Hebbal site",
        "chain": "Ravi > Mahesh", "rate": 700, "source": "engagement"})
    w = _worker(client, "Claim Worker")
    _entry(client, w["id"], _days_ago(10), hours=11, paid=200, pending=300)
    html = client.get(f"/api/workers/{w['id']}/complaint").text
    assert "Application for recovery of wages (Section 45, Code on Wages, 2019)" in html
    assert "वसूली का आवेदन" in html            # worker language (Hindi)
    assert "ವೇತನ ವಸೂಲಿಗಾಗಿ ಅರ್ಜಿ" in html        # office language (Kannada, Bengaluru)
    for needle in ("Section 45(2)", "Section 17", "Section 43", "Section 59", "Section 55(3)",
                   "OSH Code", "Inspector-cum-Facilitator", "Verify the notified authority",
                   "Section 50"):
        assert needle in html, needle
    assert "Skyline Builders Pvt Ltd" in html and "Ravi Contractor" in html and "9000011111" in html
    assert "Ravi &gt; Mahesh" in html
    assert "1800-833-9020" in html and "VERIFY" in html
    assert "ten times" in html
    assert "Signature / thumb impression" in html
    assert "Labour Officer / India Labourline" not in html     # the old addressee is gone


def test_claim_overdue_and_limitation(client):
    w = _worker(client, "Overdue Worker")
    _entry(client, w["id"], _days_ago(40), paid=300, pending=400)
    _entry(client, w["id"], _days_ago(2), paid=300, pending=100)
    ctx_rows = client.get(f"/api/workers/{w['id']}/entries").json()
    od = casework.overdue_info(list(reversed(ctx_rows)))
    assert od["oldest_due"] == _days_ago(40) and od["amount"] >= 500 and od["days_overdue"] == 40
    limit = date.fromisoformat(od["limitation_until"])
    assert limit.year == date.fromisoformat(_days_ago(40)).year + 3
    html = client.get(f"/api/workers/{w['id']}/complaint").text
    assert od["limitation_until"] in html and _days_ago(40) in html


def test_claim_statement_is_first_person_and_fact_only(client):
    w = _worker(client, "Fact Worker", lang="en-IN")
    _entry(client, w["id"], _days_ago(3))
    html = client.get(f"/api/workers/{w['id']}/complaint").text
    assert "I, Fact Worker, make this application under Section 45" in html
    for bad in ("cheat", "thief", "fraud", "criminal", "liar"):
        assert bad not in html.lower()


def test_bonded_labour_pathway_replaces_wage_claim(client, org, as_cw):
    w = _worker(client, "Bonded Worker")
    _entry(client, w["id"], _days_ago(3))
    r = client.put(f"/api/workers/{w['id']}/help/flags", json={"documents_withheld": True, "debt_bondage": True})
    assert r.status_code == 200 and r.json()["bonded"] is True
    html = client.get(f"/api/workers/{w['id']}/complaint").text
    assert "Bonded Labour System (Abolition) Act, 1976" in html
    assert "District Magistrate" in html and "police" in html.lower()
    assert "Section 59" not in html and "Section 45(2)" not in html   # not a wage claim
    assert "identity documents or phone" in html and "confined" not in html.split("What I reported")[1].split("</ul>")[0]
    # clearing the flags restores the wage claim
    client.put(f"/api/workers/{w['id']}/help/flags", json={})
    assert "Section 59" in client.get(f"/api/workers/{w['id']}/complaint").text


def test_complaint_hook_sections_still_inserted(client):
    from app import hooks
    hooks.complaint_sections.append(lambda c, w, ol: "<section>EVIDENCE-ANNEX-X</section>")
    try:
        assert "EVIDENCE-ANNEX-X" in client.get("/api/workers/1/complaint").text
    finally:
        hooks.complaint_sections.pop()


def test_whatsapp_text_updated(client):
    r = client.get("/api/workers/1/complaint/summary").json()
    assert "Section 45" in r["whatsapp_text"] and "1800-833-9020" in r["whatsapp_text"]
    assert "verify" in r["whatsapp_text"]


@pytest.mark.parametrize("lang", LANGS)
def test_statement_and_labels_exist_in_all_languages(lang):
    worker = {"name": "Name", "city": "Chennai", "language": lang}
    s = {"days_worked": 3, "total_paid": 100, "total_pending": 50, "total_advance": 10, "underpaid_days": 1,
         "total_shortfall": 5}
    text = casework_text.s45_statement(lang, worker, s, "2026-01-01", "2026-01-03",
                                       {"contractor": "C1", "principal_employer": "P1"})
    assert "Name" in text and ("45" in text or "४५" in text or "৪৫" in text) and "C1" in text and "P1" in text and "{" not in text
    for key in casework_text.LABELS:
        assert i18n.label(key, lang)
    for key in casework_text.SPEAK:
        assert casework_text.speak(key, lang, org="O", amt="1", status="s", c="1", r="1", city="C")


def test_labels_cover_eight_languages_without_english_fallback():
    for key, row in casework_text._RAW.items():
        assert len(set(row)) >= 7, key        # translations differ (a few short tokens may coincide)


def test_build_statements_official_translation_still_optional(monkeypatch):
    monkeypatch.setenv("SARVAM_API_KEY", "sk_test")
    from app import sarvam
    monkeypatch.setattr(sarvam, "translate", lambda t, a, b: "TRANSLATED")
    s = {"days_worked": 2, "total_paid": 1, "total_pending": 1, "total_advance": 0, "underpaid_days": 0,
         "total_shortfall": 0}
    w = {"name": "A", "city": "Chennai", "language": "hi-IN"}
    assert complaint.build_statements(w, s, "a", "b", "kn-IN")["official"] == "TRANSLATED"
    assert complaint.build_statements(w, s, "a", "b", "kn-IN", {"contractor": "X"})["english"].count("X") == 1


def test_engagement_table_is_read_when_present(client, conn):
    exists = True
    try:
        conn.execute("SELECT 1 AS x FROM engagements WHERE 1=0")
    except Exception:
        exists = False
    if exists:
        pytest.skip("ledger agent's engagements table has its own columns; covered by merge tests")
    pk = "BIGSERIAL PRIMARY KEY" if conn.dialect == "postgres" else "INTEGER PRIMARY KEY AUTOINCREMENT"
    conn.execute(f"CREATE TABLE engagements (id {pk}, worker_id INTEGER, "
                 "contractor_name TEXT, contractor_phone TEXT, principal_employer TEXT, site_name TEXT)")
    try:
        w = _worker(client, "Eng Worker")
        _entry(client, w["id"], _days_ago(3))
        conn.insert("INSERT INTO engagements (worker_id, contractor_name, contractor_phone, principal_employer, "
                    "site_name) VALUES (?,?,?,?,?)", (w["id"], "Eng Contractor", "9111122222", "Eng Builders", "Eng Site"))
        html = client.get(f"/api/workers/{w['id']}/complaint").text
        assert "Eng Builders" in html and "Eng Contractor" in html and "9111122222" in html
    finally:
        conn.execute("DROP TABLE engagements")


# ------------------------------------------------------------------ minimum-wage dataset

def test_wage_check_unchanged():
    assert wages.wage_check(650, 8, 650) == {"min_daily_wage": 650, "expected": 650, "shortfall": 0.0, "underpaid": False}
    r = wages.wage_check(800, 10, 800)           # 2 h overtime at 2x of 100/h
    assert r["expected"] == 1200 and r["shortfall"] == 400.0 and r["underpaid"] is True
    assert wages.wage_check(650, None, 100)["expected"] is None
    assert wages.city_info("kochi")["min_daily_wage"] == 800


def test_lookup_by_date_karnataka_revision(conn):
    new = wages.lookup_min_wage(conn, "Karnataka", "unskilled", "2026-06-01")
    assert new["total"] == 899.09 and new["effective_from"] == "2026-05-22" and new["zone"] == "Zone 1"
    assert new["verify"] is True and "court challenge" in new["notes"]
    day_before = wages.lookup_min_wage(conn, "Karnataka", "unskilled", "2026-05-21")
    assert day_before["total"] == 650 and day_before["effective_from"] == "2020-01-01"
    assert wages.lookup_min_wage(conn, "Karnataka", "unskilled", "2026-05-22")["total"] == 899.09
    assert wages.lookup_min_wage(conn, "Karnataka", "unskilled", "2019-01-01") is None
    z2 = wages.lookup_min_wage(conn, "Karnataka", "unskilled", "2026-06-01", zone="Zone 2")
    assert z2["total"] == 817.35


def test_lookup_central_sphere_and_skills(conn):
    oct_ = wages.lookup_min_wage(conn, "Central", "unskilled", "2026-10-01")
    assert (oct_["basic"], oct_["vda"], oct_["total"]) == (523, 317, 840) and oct_["verify"] is True
    assert wages.lookup_min_wage(conn, "central", "unskilled", "2026-09-30")["total"] == 827
    assert wages.lookup_min_wage(conn, "Central", "skilled", "2026-11-01")["total"] == 1024
    assert wages.lookup_min_wage(conn, "Central", "unskilled", "2026-11-01", zone="Area B")["total"] == 704


def test_placeholder_states_are_flagged_unverified(conn):
    for state, total in (("Telangana", 600), ("Tamil Nadu", 650), ("Kerala", 800)):
        row = wages.lookup_min_wage(conn, state, "unskilled", "2026-12-01")
        assert row["total"] == total and row["verified"] is False and "PLACEHOLDER" in row["notes"]
    assert all(r["verify"] for r in wages.min_wage_rows(conn))      # nothing is marked verified yet


def test_min_wage_for_city_and_endpoint(client, conn):
    assert wages.min_wage_for_city(conn, "Bengaluru", "2026-07-01")["total"] == 899.09
    assert wages.min_wage_for_city(conn, "Chennai", "2026-07-01")["state"] == "Tamil Nadu"
    r = client.get("/api/casework/min-wages?state=Karnataka&on_date=2026-06-01").json()
    assert r["rate"]["total"] == 899.09 and r["rate"]["verify"] is True and r["rate"]["source"]
    assert client.get("/api/casework/min-wages?city=Kochi").json()["rate"]["state"] == "Kerala"
    assert len(client.get("/api/casework/min-wages").json()["rows"]) >= 12
    assert client.get("/api/casework/min-wages?state=Karnataka&on_date=nope").status_code == 422


def test_claim_shows_dataset_rate_source_and_verify(client):
    w = _worker(client, "Rate Worker")
    _entry(client, w["id"], _days_ago(1), hours=8, paid=300, pending=0)
    html = client.get(f"/api/workers/{w['id']}/complaint").text
    assert "899.09" in html and "Secondary compilations" in html and "court challenge" in html
    assert "Shortfall at the notified rate" in html


# ------------------------------------------------------------------ link + consent

def test_link_needs_consent_and_a_valid_code(client, org):
    w = _worker(client)
    assert client.post(f"/api/workers/{w['id']}/help/link", json={"code": "TESTORG"}).status_code == 422
    assert client.post(f"/api/workers/{w['id']}/help/link", json={"code": "NOPE", "consent": True}).status_code == 404
    assert client.get(f"/api/workers/{w['id']}/help").json()["links"] == []
    r = _link(client, w["id"], "testorg")           # code is case-insensitive
    assert r.status_code == 200 and r.json()["link"]["org_id"] == "testorg" and r.json()["already"] is False
    assert _link(client, w["id"]).json()["already"] is True
    st = client.get(f"/api/workers/{w['id']}/help").json()
    assert len(st["links"]) == 1 and st["links"][0]["org_name"] == "Testorg Helpdesk"
    assert "ledger" in st["links"][0]["scope"] and any(h["code"] == "DEMO" for h in st["helpdesks"])


def test_revoke_removes_caseworker_access(client, org, as_cw):
    as_cw("testorg")
    w = _worker(client, "Revoke Worker")
    _entry(client, w["id"], _days_ago(3))
    _link(client, w["id"])
    assert w["id"] in [x["id"] for x in client.get("/api/casework/workers").json()]
    assert client.get(f"/api/casework/workers/{w['id']}").status_code == 200
    assert client.post(f"/api/workers/{w['id']}/help/revoke", json={}).json()["revoked"] == 1
    assert w["id"] not in [x["id"] for x in client.get("/api/casework/workers").json()]
    assert client.get(f"/api/casework/workers/{w['id']}").status_code == 403
    assert client.get(f"/api/workers/{w['id']}/help").json()["links"] == []
    row = db_row("SELECT * FROM worker_org_links WHERE worker_id=?", (w["id"],))
    assert row["revoked_at"] and row["consented_at"]                 # history is kept
    assert _link(client, w["id"]).json()["already"] is False         # can share again


def db_row(sql, params):
    with db.get_conn() as c:
        return c.execute(sql, params).fetchone()


def test_other_org_cannot_see_worker(client, org, as_cw):
    w = _worker(client, "Private Worker")
    _link(client, w["id"], "TESTORG")
    as_cw("otherorg")
    assert client.get(f"/api/casework/workers/{w['id']}").status_code == 403
    assert w["id"] not in [x["id"] for x in client.get("/api/casework/workers").json()]
    assert client.post("/api/casework/cases", json={"worker_id": w["id"]}).status_code == 403


def test_link_table_shape_for_identity_agent(conn):
    cols = conn.execute("SELECT * FROM worker_org_links WHERE 1=0")
    row = conn.insert("INSERT INTO worker_org_links (worker_id, org_id, consented_at) VALUES (?,?,?)",
                      (999999, "shape", "2026-01-01T00:00:00+00:00"))
    got = conn.execute("SELECT * FROM worker_org_links WHERE id=?", (row,)).fetchone()
    assert {"worker_id", "org_id", "consented_at", "revoked_at"} <= set(got)
    conn.execute("DELETE FROM worker_org_links WHERE id=?", (row,))


# ------------------------------------------------------------------ cases + metrics

def test_worker_request_creates_case_with_ledger_amount(client, linked, as_cw):
    wid = linked["id"]
    summ = client.get(f"/api/workers/{wid}/summary").json()
    expect = summ["total_pending"] + summ["total_shortfall"]
    r = client.post(f"/api/workers/{wid}/help/request", json={"note": "Contractor stopped answering"})
    assert r.status_code == 200
    case = r.json()
    assert case["claimed_amount"] == expect and case["status"] == "new" and case["source"] == "worker"
    assert case["org_name"] and case["status_text"] == casework_text.status_text("new", "hi-IN")
    # a second request updates the open case instead of duplicating
    _entry(client, wid, _days_ago(1), pending=250)
    again = client.post(f"/api/workers/{wid}/help/request", json={}).json()
    assert again["id"] == case["id"] and again["claimed_amount"] > expect
    assert len(client.get(f"/api/workers/{wid}/help").json()["cases"]) == 1
    detail = client.get(f"/api/casework/cases/{case['id']}").json()
    assert detail["notes"][0]["text"] == "Contractor stopped answering"
    assert detail["events"][0]["kind"] == "created"


def test_request_without_link_is_conflict(client):
    w = _worker(client)
    assert client.post(f"/api/workers/{w['id']}/help/request", json={}).status_code == 409


def test_case_lifecycle(client, linked, as_cw):
    wid = linked["id"]
    c = client.post("/api/casework/cases", json={"worker_id": wid, "title": "Hebbal dues", "claimed_amount": 2400}).json()
    assert c["status"] == "new" and c["claimed_amount"] == 2400 and c["source"] == "caseworker"
    cid = c["id"]
    for st in ("contacted", "mediation", "legal_notice", "claim_filed"):
        r = client.post(f"/api/casework/cases/{cid}/status", json={"status": st, "note": f"moved to {st}"})
        assert r.status_code == 200 and r.json()["status"] == st and r.json()["resolved_at"] is None
    r = client.post(f"/api/casework/cases/{cid}/status", json={
        "status": "mediation", "next_action": "Call contractor", "next_action_date": "2027-01-05"}).json()
    assert r["next_action"] == "Call contractor" and r["next_action_date"] == "2027-01-05"
    assert client.post(f"/api/casework/cases/{cid}/status", json={"status": "bogus"}).status_code == 422
    assert client.post(f"/api/casework/cases/{cid}/status", json={
        "status": "mediation", "next_action_date": "05/01/2027"}).status_code == 422
    n = client.post(f"/api/casework/cases/{cid}/notes", json={"text": "Spoke to the site supervisor"}).json()
    assert n["author"] == "Asha" and client.post(f"/api/casework/cases/{cid}/notes", json={"text": "  "}).status_code == 422
    out = client.post(f"/api/casework/cases/{cid}/outcome", json={
        "recovered_amount": 1800, "resolution": "Contractor paid in cash at the site office"}).json()
    assert out["status"] == "resolved" and out["recovered_amount"] == 1800 and out["resolved_at"]
    assert out["resolution"].startswith("Contractor paid") and out["is_open"] is False
    detail = client.get(f"/api/casework/cases/{cid}").json()
    assert [e["status"] for e in detail["events"]][0] == "new" and detail["events"][-1]["kind"] == "outcome"
    assert detail["events"][-1]["amount"] == 1800 and len(detail["notes"]) >= 5
    assert detail["access"] is True and detail["worker_detail"]["worker"]["id"] == wid
    # closed_unresolved is a valid outcome with nothing recovered
    c2 = client.post("/api/casework/cases", json={"worker_id": wid, "claimed_amount": 500}).json()
    o2 = client.post(f"/api/casework/cases/{c2['id']}/outcome", json={
        "recovered_amount": 0, "resolution": "Contractor unreachable", "status": "closed_unresolved"}).json()
    assert o2["status"] == "closed_unresolved" and o2["recovered_amount"] == 0
    assert client.post(f"/api/casework/cases/{c2['id']}/outcome", json={"recovered_amount": -1}).status_code == 422
    assert client.post(f"/api/casework/cases/{c2['id']}/outcome", json={
        "recovered_amount": 0, "status": "new"}).status_code == 422


def test_cases_are_org_scoped(client, linked, as_cw):
    c = client.post("/api/casework/cases", json={"worker_id": linked["id"], "claimed_amount": 100}).json()
    as_cw("otherorg")
    assert client.get(f"/api/casework/cases/{c['id']}").status_code == 404
    assert client.post(f"/api/casework/cases/{c['id']}/status", json={"status": "contacted"}).status_code == 404
    assert client.get(f"/api/casework/cases/{c['id']}/packet").status_code == 404
    assert c["id"] not in [x["id"] for x in client.get("/api/casework/cases").json()]


def test_case_list_filters(client, linked, as_cw):
    a = client.post("/api/casework/cases", json={"worker_id": linked["id"], "title": "Alpha dues", "claimed_amount": 10}).json()
    client.post(f"/api/casework/cases/{a['id']}/outcome", json={"recovered_amount": 10, "resolution": "paid"})
    b = client.post("/api/casework/cases", json={"worker_id": linked["id"], "title": "Beta dues", "claimed_amount": 20}).json()
    ids = lambda q: [x["id"] for x in client.get("/api/casework/cases" + q).json()]
    assert {a["id"], b["id"]} <= set(ids(""))
    assert b["id"] in ids("?status=open") and a["id"] not in ids("?status=open")
    assert a["id"] in ids("?status=closed") and a["id"] in ids("?status=resolved")
    assert ids("?q=beta") == [b["id"]] and ids(f"?q={linked['name'].split()[0]}")


def test_metrics(client, org, as_cw, conn):
    as_cw("metricsorg")
    _helpdesk(conn, "METRICSORG", "metricsorg")
    workers = [_worker(client, f"Metric {i}") for i in range(5)]
    for w in workers:
        _entry(client, w["id"], _days_ago(3))
        assert _link(client, w["id"], "METRICSORG").status_code == 200
    ids = [client.post("/api/casework/cases", json={"worker_id": w["id"], "claimed_amount": amt}).json()["id"]
           for w, amt in zip(workers, (1000, 2000, 3000, 4000, 500))]
    m0 = client.get("/api/casework/metrics").json()
    assert m0["total_cases"] == 5 and m0["open_cases"] == 5 and m0["claimed_total"] == 10500
    assert m0["recovered_total"] == 0 and m0["recovery_ratio"] is None and m0["median_days_to_resolution"] is None
    client.post(f"/api/casework/cases/{ids[0]}/status", json={"status": "mediation"})
    # resolved after 10 days: 800 of 1000; resolved after 20 days: 2000 of 2000; one unresolved
    client.post(f"/api/casework/cases/{ids[1]}/outcome", json={"recovered_amount": 2000, "resolution": "paid"})
    client.post(f"/api/casework/cases/{ids[2]}/outcome", json={"recovered_amount": 1000, "resolution": "part paid"})
    client.post(f"/api/casework/cases/{ids[3]}/outcome", json={
        "recovered_amount": 0, "resolution": "unreachable", "status": "closed_unresolved"})
    base = datetime.now(timezone.utc).replace(microsecond=0)
    for cid, days in ((ids[1], 10), (ids[2], 20)):
        conn.execute("UPDATE cases SET opened_at=? WHERE id=?", ((base - timedelta(days=days)).isoformat(), cid))
    m = client.get("/api/casework/metrics").json()
    assert m["by_status"]["mediation"] == 1 and m["by_status"]["resolved"] == 2
    assert m["by_status"]["closed_unresolved"] == 1 and m["by_status"]["new"] == 1
    assert m["open_cases"] == 2 and m["closed_cases"] == 3 and m["linked_workers"] == 5
    assert m["claimed_total"] == 10500 and m["recovered_total"] == 3000
    assert m["claimed_closed"] == 9000 and m["recovered_closed"] == 3000
    assert m["recovery_ratio"] == round(3000 / 9000, 4)
    assert m["median_days_to_resolution"] == 15           # median of 10 and 20
    assert m["resolved_within_15_days"] == round(1 / 3, 4) and m["resolved_within_30_days"] == round(2 / 3, 4)
    assert m["fully_resolved_share"] == round(2 / 3, 4)
    # another org sees none of it
    as_cw("otherorg")
    assert client.get("/api/casework/metrics").json()["total_cases"] == 0


def test_demo_seed_gives_dashboard_data(client):
    with db.get_conn() as c:
        assert casework.is_linked(c, 1, "demo")
        cases = casework.list_cases(c, "demo")
    assert any(x["status"] == "mediation" for x in cases) and any(x["status"] == "resolved" for x in cases)


# ------------------------------------------------------------------ worker detail for the dashboard

def test_worker_detail_flags_low_confidence_and_edited_entries(client, org, as_cw):
    as_cw("testorg")
    w = _worker(client, "Flag Worker", phone="9812345678")
    _entry(client, w["id"], _days_ago(5))
    _entry(client, w["id"], _days_ago(4), meta={"extraction": {"confidence": 0.42}})
    _entry(client, w["id"], _days_ago(3), meta={"edited": True})
    _entry(client, w["id"], _days_ago(2), meta={"confidence": 0.95})
    _link(client, w["id"])
    d = client.get(f"/api/casework/workers/{w['id']}").json()
    assert d["worker"]["phone_masked"] == "xxxxxx5678" and "9812345678" not in str(d)
    flagged = {e["work_date"]: e["flags"] for e in d["flagged"]}
    assert flagged == {_days_ago(4): ["low_confidence"], _days_ago(3): ["edited"]}
    assert d["summary"]["days_worked"] == 4 and d["verify"]["valid"] is True
    assert d["context"]["claimed"] > 0 and d["context"]["employer"]["contractor"] == "Ravi (thekedar)"
    assert d["context"]["counts"] == {"evidence": 0, "witnesses": 0}
    assert client.post(f"/api/casework/workers/{w['id']}/reveal-phone").json()["phone"] == "9812345678"


def test_caseworker_reads_are_audited(client, linked, as_cw):
    client.get(f"/api/casework/workers/{linked['id']}")
    client.get("/api/casework/workers")
    c = client.post("/api/casework/cases", json={"worker_id": linked["id"], "claimed_amount": 5}).json()
    client.get(f"/api/casework/cases/{c['id']}/packet")
    log = client.get("/api/casework/access-log").json()
    actions = {r["action"] for r in log}
    assert {"worker_view", "worker_list", "case_create", "packet"} <= actions
    assert all(r["org_id"] == "testorg" and r["caseworker_id"] == "7" for r in log)


def test_identity_audit_hook_is_called_when_present(client, linked, as_cw, monkeypatch):
    import sys
    import types
    calls = []
    fake = types.ModuleType("app.identity")
    fake.audit = lambda conn, cw, action, **kw: calls.append((action, kw))
    monkeypatch.setitem(sys.modules, "app.identity", fake)
    client.get(f"/api/casework/workers/{linked['id']}")
    assert calls and calls[0][0] == "worker_view" and calls[0][1]["worker_id"] == linked["id"]


def test_legacy_caseworker_placeholder_still_works(client, monkeypatch):
    # the pre-merge placeholder returns {"id":0,"org":"demo","name":...}
    monkeypatch.setattr(auth, "require_caseworker", lambda r: {"id": 0, "org": "demo", "name": "Demo caseworker"})
    assert client.get("/api/casework/me").json()["org_id"] == "demo"
    assert 1 in [w["id"] for w in client.get("/api/casework/workers").json()]
    assert client.get("/api/casework/metrics").json()["total_cases"] >= 2


# ------------------------------------------------------------------ case packet

def test_case_packet_content(client, linked, as_cw, monkeypatch):
    monkeypatch.setattr(casework, "engagement_info", lambda conn, wid, rows, eid=None: {
        "contractor": "Ravi Contractor", "contractor_phone": "9000011111",
        "principal_employer": "Skyline Builders", "site": "Hebbal site", "chain": "Ravi > Mahesh",
        "rate": 700, "source": "engagement"})
    monkeypatch.setattr(casework, "evidence_counts", lambda conn, wid, summary=None: {"evidence": 4, "witnesses": 2})
    c = client.post("/api/casework/cases", json={"worker_id": linked["id"], "title": "Hebbal dues"}).json()
    r = client.get(f"/api/casework/cases/{c['id']}/packet")
    assert r.status_code == 200 and r.headers["content-type"].startswith("text/html")
    h = r.text
    for needle in ("Case packet", "Hebbal dues", "Ravi Contractor", "9000011111", "Skyline Builders",
                   "Hebbal site", "Who is who", "Evidence items", "Co-worker witnesses", "Overdue under Section 17",
                   "Earned (paid + pending)", "Annexures", "Help options", "1800-833-9020", "VERIFY",
                   "India Labourline", "District Legal Services Authority", "Notified minimum daily wage"):
        assert needle in h, needle
    assert "xxxxxx3210" in h and "9876543210" not in h                       # masked phone
    assert "वसूली का आवेदन" not in h and "I, Test Worker, make this application" in h  # English statement
    assert "lang='hi-IN'" in h                                              # worker's statement in Hindi
    assert ">4<" in h and ">2<" in h                                         # evidence + witness counts
    assert h.count("<tr><td>20") >= 3                                       # ledger annexure rows
    # caseworker's language
    hi = client.get(f"/api/casework/cases/{c['id']}/packet?lang=hi-IN").text
    assert "केस पैकेट" in hi and 'lang="hi"' in hi
    assert "Case packet" in client.get(f"/api/casework/cases/{c['id']}/packet?lang=xx-YY").text


def test_packet_closed_after_revoke(client, linked, as_cw):
    c = client.post("/api/casework/cases", json={"worker_id": linked["id"], "claimed_amount": 5}).json()
    client.post(f"/api/workers/{linked['id']}/help/revoke", json={})
    assert client.get(f"/api/casework/cases/{c['id']}/packet").status_code == 403
    d = client.get(f"/api/casework/cases/{c['id']}").json()
    assert d["access"] is False and "worker_detail" not in d and d["case"]["id"] == c["id"]


def test_packet_bonded_flag_banner(client, linked, as_cw):
    client.put(f"/api/workers/{linked['id']}/help/flags", json={"confinement": True})
    c = client.post("/api/casework/cases", json={"worker_id": linked["id"], "claimed_amount": 5}).json()
    assert "Bonded labour concern" in client.get(f"/api/casework/cases/{c['id']}/packet").text


# ------------------------------------------------------------------ referral directory

@pytest.mark.parametrize("city,state,district", [("Bengaluru", "Karnataka", "Bengaluru Urban"),
                                                 ("Hyderabad", "Telangana", "Hyderabad"),
                                                 ("Chennai", "Tamil Nadu", "Chennai"),
                                                 ("Kochi", "Kerala", "Ernakulam")])
def test_referral_directory_by_city(client, city, state, district):
    r = client.get(f"/api/casework/referrals?city={city}").json()
    kinds = [i["kind"] for i in r["items"]]
    assert kinds == ["helpline", "legal_aid", "labour_dept", "dm_police"] and r["city"] == city
    assert all(i["verify"] is True for i in r["items"])
    by = {i["kind"]: i for i in r["items"]}
    assert by["helpline"]["phone"] == "1800-833-9020"
    assert district in by["legal_aid"]["name"] and state in by["labour_dept"]["name"]
    for i in r["items"]:   # no real NGO names in seed data
        for ngo in ("Aajeevika", "Jan Sahas", "CMID", "Jesuit"):
            assert ngo not in str(i)


# ------------------------------------------------------------------ voice tools

def _run(conn, name, worker, args=None, confirmed=False):
    return agent_tools.run_tool(name, conn, worker, args or {}, confirmed)


def test_voice_tools_registered():
    for n in ("request_help", "get_case_status", "prepare_claim", "find_help"):
        assert n in agent_tools.TOOLS
    assert agent_tools.TOOLS["request_help"].confirm is True
    names = {s["function"]["name"] for s in agent_tools.tool_specs()}
    assert {"request_help", "get_case_status", "prepare_claim", "find_help"} <= names


def test_request_help_flow_in_hindi(client, linked, conn):
    w = db.get_worker(conn, linked["id"])
    pre = _run(conn, "request_help", w)
    assert pre["ok"] and pre["data"]["needs_confirmation"] and "रुपये" in pre["speak"]
    assert conn.execute("SELECT COUNT(*) AS n FROM cases WHERE worker_id=?", (w["id"],)).fetchone()["n"] == 0   # preview writes nothing
    done = _run(conn, "request_help", w, pre["data"]["pending"]["args"], confirmed=True)
    assert done["ok"] and done["ui"]["go"] == "help" and done["data"]["claimed_amount"] > 0
    assert "हो गया" in done["speak"]
    st = _run(conn, "get_case_status", w)
    assert st["ok"] and st["data"]["status"] == "new" and "नया" in st["speak"]


def test_request_help_without_link_points_to_help_screen(client, conn):
    w = _worker(client, "Unlinked", lang="ta-IN")
    w = db.get_worker(conn, w["id"])
    r = _run(conn, "request_help", w)
    assert r["ok"] is False and r["ui"]["go"] == "help" and "உதவி" in r["speak"]
    assert _run(conn, "request_help", w, {"org_id": "testorg"}, confirmed=True)["ok"] is False
    assert _run(conn, "get_case_status", w)["data"]["cases"] == []


@pytest.mark.parametrize("lang", LANGS)
def test_voice_speech_in_every_language(client, org, conn, lang):
    w = _worker(client, "Voice Worker", lang=lang, city="Chennai")
    _entry(client, w["id"], _days_ago(2))
    _link(client, w["id"])
    wk = db.get_worker(conn, w["id"])
    pre = _run(conn, "request_help", wk)
    assert pre["speak"] == casework_text.speak("confirm", lang, org="Testorg Helpdesk",
                                               amt=i18n.num(pre["data"]["amount"]))
    _run(conn, "request_help", wk, pre["data"]["pending"]["args"], confirmed=True)
    assert casework_text.status_text("new", lang) in _run(conn, "get_case_status", wk)["speak"]
    assert "1800-833-9020" in _run(conn, "find_help", wk)["speak"]
    assert _run(conn, "prepare_claim", wk)["ui"] == {"go": "complaint"}


def test_find_help_and_prepare_claim_and_bonded(client, conn):
    w = _worker(client, "Kochi Worker", lang="ml-IN", city="Kochi")
    wk = db.get_worker(conn, w["id"])
    fh = _run(conn, "find_help", wk)
    assert "Kochi" in fh["speak"] and any(i["kind"] == "legal_aid" for i in fh["data"]["items"])
    assert _run(conn, "find_help", wk, {"city": "Hyderabad"})["data"]["city"] == "Hyderabad"
    assert _run(conn, "prepare_claim", wk)["data"]["bonded"] is False
    client.put(f"/api/workers/{w['id']}/help/flags", json={"confinement": True})
    pc = _run(conn, "prepare_claim", wk)
    assert pc["data"]["bonded"] is True and pc["speak"] == casework_text.speak("bonded", "ml-IN")
    rh = _run(conn, "request_help", wk)
    assert rh["data"]["bonded"] is True and "needs_confirmation" not in rh["data"]


def test_worker_routes_require_worker_access(client, monkeypatch):
    from fastapi import HTTPException

    def deny(request, worker_id):
        raise HTTPException(403, "denied")

    monkeypatch.setattr(auth, "require_worker_access", deny)
    for method, url, kw in [("get", "/api/workers/1/help", {}),
                            ("post", "/api/workers/1/help/link", {"json": {"code": "DEMO", "consent": True}}),
                            ("post", "/api/workers/1/help/revoke", {"json": {}}),
                            ("post", "/api/workers/1/help/request", {"json": {}}),
                            ("put", "/api/workers/1/help/flags", {"json": {}})]:
        assert getattr(client, method)(url, **kw).status_code == 403, url


def test_caseworker_routes_require_caseworker(client, monkeypatch):
    from fastapi import HTTPException

    def deny(request):
        raise HTTPException(401, "login required")

    monkeypatch.setattr(auth, "require_caseworker", deny)
    for url in ("/api/casework/me", "/api/casework/metrics", "/api/casework/cases", "/api/casework/workers",
                "/api/casework/workers/1", "/api/casework/cases/1", "/api/casework/cases/1/packet",
                "/api/casework/access-log"):
        assert client.get(url).status_code == 401, url
    assert client.post("/api/casework/cases", json={"worker_id": 1}).status_code == 401
    assert client.get("/api/casework/helpdesks").status_code == 200       # reference data stays public
