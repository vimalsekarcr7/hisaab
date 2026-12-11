"""Wage-rule checks: overtime, piece-rate measurement, deductions, equal pay, rate table and the
invariants (the demo underpayment line, the demo balance, the hash chain). Sarvam is never called."""
from datetime import date

import pytest

from app import auth, db, ledger, rules, rules_text, wages

LANGS = ["hi-IN", "bn-IN", "od-IN", "ta-IN", "te-IN", "kn-IN", "ml-IN", "en-IN"]
DEMO_LINE = "आज सरजापुर साइट पर सुरेश ठेकेदार के यहाँ 10 घंटे काम किया, 400 मिले, 300 बाकी"


def new_worker(client, city="Bengaluru", lang="hi-IN"):
    r = client.post("/api/workers", json={"name": "Rules Test", "language": lang, "city": city, "phone": "9876543210"})
    assert r.status_code == 200
    return r.json()


def save(client, w, **kw):
    body = {"worker_id": w["id"], "work_date": "2026-11-02", "contractor": "Suresh", "site": "Hebbal",
            "amount_paid": 0, "amount_pending": 0, **kw}
    r = client.post("/api/entries", json=body)
    assert r.status_code == 200, r.text
    return r.json()


def analyse(client, w, lang="en-IN"):
    r = client.get(f"/api/workers/{w['id']}/rules", params={"lang": lang})
    assert r.status_code == 200, r.text
    return r.json()


# ------------------------------------------------------------------ invariants

def test_demo_line_still_flags_275_and_overtime_is_a_separate_line(client):
    w = client.get("/api/workers/1").json()
    ex = client.post("/api/extract", json={"worker_id": 1, "transcript": DEMO_LINE, "language": "hi-IN"}).json()
    d = ex["draft"]
    assert d["hours"] == 10 and d["amount_paid"] == 400 and d["amount_pending"] == 300
    assert ex["wage_check"]["shortfall"] == 275 and ex["wage_check"]["underpaid"]
    assert ex["wage_check"]["min_daily_wage"] == 650
    # confirm-screen check: overtime is its own line and never changes the 275 figure
    chk = client.post("/api/rules/check", json={"worker_id": 1, "draft": d, "lang": "en-IN"}).json()
    ot = [x for x in chk["lines"] if x["kind"] == "overtime"]
    # the 10 h day is 1 h over the daily cap (163); depending on today's date the demo week can also be over
    # the 48 h weekly cap, which adds week overtime on the same line. Either way it never touches the 275.
    assert len(ot) == 1 and ot[0]["ot_hours"] >= 1 and ot[0]["amount"] >= 163   # 1 h x 650/8 x 2 = 162.5
    assert chk["rate"]["amount_per_day"] == 650 and chk["rate"]["skill"] == "unskilled"
    assert client.get("/api/workers/1").json() == w


def test_saved_demo_style_entry_keeps_shortfall_and_hash_chain(client):
    w = new_worker(client)
    e = save(client, w, hours=10, amount_paid=400, amount_pending=300)
    assert e["shortfall"] == 275 and e["expected_wage"] == 975
    assert client.get(f"/api/workers/{w['id']}/verify").json()["valid"]
    a = analyse(client, w)
    assert a["overtime"]["total_owed_estimate"] == 163
    s = client.get(f"/api/workers/{w['id']}/summary").json()
    assert s["total_shortfall"] == 275 and s["net_owed"] == 300          # unchanged by the rules module
    assert s["rules"]["overtime_owed_estimate"] == 163


def test_demo_balance_unchanged_and_rules_figures_are_extra(client):
    s = client.get("/api/workers/1/summary").json()
    assert s["net_owed"] == 650
    assert "rules" in s
    assert client.get("/api/workers/1/verify").json()["valid"]


def test_city_figures_come_from_the_table_unchanged(conn):
    for city in ("Bengaluru", "Hyderabad", "Chennai", "Kochi"):
        assert wages.min_daily_wage(conn, city) == wages.city_info(city)["min_daily_wage"]
        assert wages.min_daily_wage(conn, city, "2026-05-01") == wages.city_info(city)["min_daily_wage"]
    seeded = conn.execute("SELECT count(*) AS n FROM min_wage_rates WHERE created_by='seed' AND verified=0").fetchone()["n"]
    assert seeded == 4


# ------------------------------------------------------------------ overtime

def test_overtime_day_threshold_default_9h(client):
    w = new_worker(client)
    save(client, w, work_date="2026-11-02", hours=9, amount_paid=2000)
    save(client, w, work_date="2026-11-03", hours=11, amount_paid=2000)
    a = analyse(client, w)["overtime"]
    assert a["daily_hours"] == 9 and a["weekly_hours"] == 48 and a["verify"] is True
    assert a["total_ot_hours"] == 2 and a["total_owed_estimate"] == 325        # 2 h x 81.25 x 2
    only = list(a["entries"].values())
    assert len(only) == 1 and only[0]["work_date"] == "2026-11-03" and only[0]["kind"] == "day"


def test_overtime_same_day_two_sites_adds_up(client):
    w = new_worker(client)
    save(client, w, work_date="2026-11-02", hours=6, amount_paid=500, site="A")
    save(client, w, work_date="2026-11-02", hours=5, amount_paid=500, site="B")
    a = analyse(client, w)["overtime"]
    assert a["total_ot_hours"] == 2


def test_overtime_week_threshold_counts_only_what_days_did_not(client):
    w = new_worker(client)
    for day in ("2026-11-02", "2026-11-03", "2026-11-04", "2026-11-05", "2026-11-06", "2026-11-07"):
        save(client, w, work_date=day, hours=9, amount_paid=800)               # 54 h, no day over 9
    a = analyse(client, w)["overtime"]
    assert a["total_ot_hours"] == 6                                           # 54 - 48, all from the week rule
    wk = a["weeks"][0]
    assert wk["week_ot_hours"] == 6 and wk["day_ot_hours"] == 0
    # one 11 h day: 2 h from the day rule, the week then has 56 h -> 8 over, 6 more from the week
    save(client, w, work_date="2026-11-08", hours=11, amount_paid=800)
    a = analyse(client, w)["overtime"]
    assert a["weeks"][0]["hours"] == 65 and a["total_ot_hours"] == 17          # 2 h by the day rule + 15 more by the week rule


def test_overtime_config_is_data(client, conn):
    w = new_worker(client)
    save(client, w, work_date="2026-11-02", hours=10, amount_paid=2000)
    conn.execute("UPDATE rules_config SET value=10 WHERE cfg_key='overtime_daily_hours'")
    try:
        assert analyse(client, w)["overtime"]["total_ot_hours"] == 0
    finally:
        conn.execute("UPDATE rules_config SET value=9 WHERE cfg_key='overtime_daily_hours'")


def test_overtime_uses_higher_agreed_rate(client, conn):
    w = new_worker(client)
    e = save(client, w, work_date="2026-11-02", hours=10, amount_paid=2000)
    eid = e["engagement_id"]
    assert eid
    conn.execute("UPDATE engagements SET wage_rate=800, rate_unit='day' WHERE id=?", (eid,))
    assert analyse(client, w)["overtime"]["total_owed_estimate"] == 200     # 1 h x 800/8 x 2


def test_overtime_text_in_all_languages(client):
    w = new_worker(client)
    save(client, w, work_date="2026-11-02", hours=11, amount_paid=2000)
    for lang in LANGS:
        v = list(analyse(client, w, lang)["overtime"]["entries"].values())[0]
        assert "325" in v["text"] and "{" not in v["text"]


# ------------------------------------------------------------------ deductions

def ded(client, w, reason, amount, **kw):
    return save(client, w, entry_type="deduction", amount=amount, meta={"reason": reason}, **kw)


def codes(client, w):
    a = analyse(client, w)
    return sorted(c["code"] for v in a["deductions"].values() for c in v)


@pytest.mark.parametrize("reason,code", [
    ("helmet and tools", "tools"), ("औज़ार का पैसा", "tools"),
    ("broken machine damage", "damage"), ("नुकसान", "damage"),
    ("fine for late", "fine"), ("जुर्माना", "fine"),
    ("food", "food_unagreed"), ("खाना", "food_unagreed"), ("room rent", "food_unagreed"),
])
def test_suspicious_deduction_flags(client, reason, code):
    w = new_worker(client)
    save(client, w, work_date="2026-11-02", hours=8, amount_paid=5000)       # big earnings: no cap flag
    ded(client, w, reason, 100)
    assert codes(client, w) == [code]


def test_authorised_deductions_are_not_flagged(client):
    w = new_worker(client)
    save(client, w, work_date="2026-11-02", hours=8, amount_paid=5000)
    ded(client, w, "advance recovery", 100)
    ded(client, w, "पेशगी कटौती", 100)
    ded(client, w, "PF", 100)
    assert codes(client, w) == []


def test_deduction_without_reason_and_over_cap(client):
    w = new_worker(client)
    save(client, w, work_date="2026-11-02", hours=8, amount_paid=700)
    ded(client, w, "", 100)
    assert codes(client, w) == ["no_reason"]
    ded(client, w, "advance", 300)                                           # 400 of 700 = 57 % > 50 %
    assert "over_cap" in codes(client, w)


def test_food_deduction_beyond_agreement(client):
    w = new_worker(client)
    e = save(client, w, work_date="2026-11-02", hours=8, amount_paid=5000)
    eid = e["engagement_id"]
    r = client.put(f"/api/workers/{w['id']}/engagements/{eid}/rules", json={"agreed_food_room_per_day": 50})
    assert r.status_code == 200 and r.json()["agreed_food_room_per_day"] == 50
    ded(client, w, "food", 40, engagement_id=eid)
    assert codes(client, w) == []                                            # within 50 x 1 day
    ded(client, w, "food", 40, engagement_id=eid)
    a = analyse(client, w)
    flags = [c for v in a["deductions"].values() for c in v]
    assert [c["code"] for c in flags] == ["food_beyond"] and flags[0]["amount"] == 30


def test_confirm_screen_deduction_check_and_texts(client):
    w = new_worker(client)
    save(client, w, work_date="2026-11-02", hours=8, amount_paid=5000)
    for lang in LANGS:
        chk = client.post("/api/rules/check", json={"worker_id": w["id"], "lang": lang,
                                                    "draft": {"entry_type": "deduction", "amount": 200, "reason": "fine",
                                                              "work_date": "2026-11-02"}}).json()
        assert [x["code"] for x in chk["lines"]] == ["fine"] and "200" in chk["lines"][0]["text"]
        assert "{" not in chk["lines"][0]["text"] and chk["disclaimer"]


def test_all_text_keys_have_all_languages():
    for key, d in rules_text.TEXT.items():
        assert set(d) == {"hi", "bn", "od", "ta", "te", "kn", "ml", "en"}, key
        for lang, s in d.items():
            assert s.strip(), (key, lang)


# ------------------------------------------------------------------ piece-rate measurement

def test_measurement_difference_and_money_at_stake(client):
    w = new_worker(client)
    r = client.post(f"/api/workers/{w['id']}/measurements", params={"lang": "en-IN"},
                    json={"work_date": "2026-11-02", "item": "plastering", "unit": "sq ft",
                          "worker_units": 120, "contractor_units": 100, "unit_rate": 15})
    assert r.status_code == 200, r.text
    m = r.json()
    assert m["diff_units"] == 20 and m["at_stake"] == 300 and m["flag"] is True
    assert "300" in m["text"] and "100" in m["text"]
    ok = client.post(f"/api/workers/{w['id']}/measurements",
                     json={"worker_units": 100, "contractor_units": 100, "unit_rate": 15}).json()
    assert ok["flag"] is False and ok["at_stake"] == 0
    higher = client.post(f"/api/workers/{w['id']}/measurements",
                         json={"worker_units": 90, "contractor_units": 100, "unit_rate": 15}).json()
    assert higher["flag"] is False                                           # contractor counted more: nothing to flag
    lst = client.get(f"/api/workers/{w['id']}/measurements").json()
    assert len(lst["items"]) == 3 and lst["at_stake"] == 300
    assert analyse(client, w)["measurement_at_stake"] == 300
    assert client.post(f"/api/workers/{w['id']}/measurements",
                       json={"worker_units": -1, "contractor_units": 1, "unit_rate": 1}).status_code == 422


def test_measurement_photo_reuses_evidence_capture(client):
    w = new_worker(client)
    png = b"\x89PNG\r\n\x1a\n" + b"0" * 64
    r = client.post(f"/api/workers/{w['id']}/evidence/photo", data={"kind": "measurement"},
                    files={"file": ("p.png", png, "image/png")})
    assert r.status_code == 200 and r.json()["subkind"] == "measurement"
    ev_id = r.json()["id"]
    assert analyse(client, w)["unlinked_photos"] == 1
    m = client.post(f"/api/workers/{w['id']}/measurements",
                    json={"worker_units": 10, "contractor_units": 8, "unit_rate": 5, "attach_latest_photo": True}).json()
    assert m["evidence_id"] == ev_id and analyse(client, w)["unlinked_photos"] == 0
    other = new_worker(client)
    bad = client.post(f"/api/workers/{other['id']}/measurements",
                      json={"worker_units": 1, "contractor_units": 0, "unit_rate": 5, "evidence_id": ev_id})
    assert bad.status_code == 404


# ------------------------------------------------------------------ equal pay

def test_equal_pay_flags_same_work_different_pay(client):
    w = new_worker(client)
    assert client.put(f"/api/workers/{w['id']}/rules/gender", json={"gender": "M"}).json() == {"gender": "M"}
    s = client.post(f"/api/workers/{w['id']}/team/members", json={"name": "Sunita", "gender": "F"}).json()
    save(client, w, hours=8, amount_paid=1800, team={"member_ids": [s["id"]], "shares": {"me": {"paid": 1000}}})
    a = analyse(client, w, "en-IN")
    assert len(a["equal_pay"]) == 1
    f = a["equal_pay"][0]
    assert f["gap"] == 200 and f["lower_rate"] == 100 and f["higher_rate"] == 125 and "200" in f["text"]


def test_equal_pay_not_flagged_when_equal_or_gender_unknown(client):
    w = new_worker(client)
    s = client.post(f"/api/workers/{w['id']}/team/members", json={"name": "Sunita", "gender": "F"}).json()
    save(client, w, hours=8, amount_paid=1800, team={"member_ids": [s["id"]], "shares": {"me": {"paid": 1000}}})
    assert analyse(client, w)["equal_pay"] == []                             # diary owner never gave a gender
    client.put(f"/api/workers/{w['id']}/rules/gender", json={"gender": "F"})
    assert analyse(client, w)["equal_pay"] == []                             # same gender
    client.put(f"/api/workers/{w['id']}/rules/gender", json={"gender": None})
    assert analyse(client, w)["my_gender"] is None
    assert client.put(f"/api/workers/{w['id']}/rules/gender", json={"gender": "x"}).status_code == 422


# ------------------------------------------------------------------ rate table

def test_rate_effective_date_lookup(client, conn):
    base = client.get("/api/rules/rates/lookup", params={"state": "Karnataka", "on_date": "2026-11-02"}).json()["rate"]
    assert base["amount_per_day"] == 650 and base["verified"] is False
    conn.execute("INSERT INTO min_wage_rates (state, category, skill, zone, amount_per_day, effective_from, verified, created_at, created_by) "
                 "VALUES ('Karnataka','construction','unskilled',NULL,700,'2026-10-01',0,'2026-10-02','test')")
    conn.execute("INSERT INTO min_wage_rates (state, category, skill, zone, amount_per_day, effective_from, verified, created_at, created_by) "
                 "VALUES ('Karnataka','construction','unskilled',NULL,720,'2027-04-01',0,'2027-04-02','test')")
    try:
        look = lambda d: client.get("/api/rules/rates/lookup", params={"state": "Karnataka", "on_date": d}).json()["rate"]["amount_per_day"]
        assert look("2026-09-30") == 650 and look("2026-10-01") == 700 and look("2027-03-31") == 700 and look("2027-04-01") == 720
        assert wages.min_daily_wage(conn, "Bengaluru", "2026-09-30") == 650
        assert wages.min_daily_wage(conn, "Bengaluru", "2026-11-02") == 700
        # an entry saved for 2 Nov 2026 now uses 700, one for an earlier date still 650
        w = new_worker(client)
        new = save(client, w, work_date="2026-11-02", hours=8, amount_paid=650)
        old = save(client, w, work_date="2026-09-01", hours=8, amount_paid=650)
        assert new["shortfall"] == 50 and old["shortfall"] == 0
    finally:
        conn.execute("DELETE FROM min_wage_rates WHERE created_by='test'")


def test_skill_level_per_engagement(client, conn):
    w = new_worker(client)
    e = save(client, w, work_date="2026-11-02", hours=8, amount_paid=650)
    eid = e["engagement_id"]
    assert e["shortfall"] == 0
    conn.execute("INSERT INTO min_wage_rates (state, category, skill, zone, amount_per_day, effective_from, verified, created_at, created_by) "
                 "VALUES ('Karnataka','construction','skilled',NULL,900,'2026-01-01',1,'2026-01-02','test')")
    try:
        assert client.put(f"/api/workers/{w['id']}/engagements/{eid}/rules", json={"skill": "skilled"}).status_code == 200
        e2 = save(client, w, work_date="2026-11-03", hours=8, amount_paid=650, engagement_id=eid)
        assert e2["shortfall"] == 250 and e2["expected_wage"] == 900
        # a skill without its own row falls back to unskilled
        client.put(f"/api/workers/{w['id']}/engagements/{eid}/rules", json={"skill": "highly_skilled"})
        e3 = save(client, w, work_date="2026-11-04", hours=8, amount_paid=650, engagement_id=eid)
        assert e3["shortfall"] == 0
        assert client.put(f"/api/workers/{w['id']}/engagements/{eid}/rules", json={"skill": "wizard"}).status_code == 422
    finally:
        conn.execute("DELETE FROM min_wage_rates WHERE created_by='test'")


def test_admin_add_rate_needs_caseworker_and_validates(client, conn):
    body = {"state": "Karnataka", "skill": "semi_skilled", "amount_per_day": 780, "effective_from": "2026-04-01",
            "source_url": "https://example.gov.in/notification", "note": "test", "verified": True}
    prev = auth.ENFORCE
    auth.ENFORCE = True
    try:
        assert client.post("/api/rules/rates", json=body).status_code == 401       # no token
        w = client.get("/api/workers/1").json()
        assert client.post("/api/rules/rates", json=body, headers={"Authorization": "Bearer nope"}).status_code == 401
    finally:
        auth.ENFORCE = prev
    try:
        r = client.post("/api/rules/rates", json=body)                              # demo caseworker (enforcement off)
        assert r.status_code == 200 and r.json()["verified"] is True and r.json()["created_by"]
        look = client.get("/api/rules/rates/lookup", params={"state": "Karnataka", "skill": "semi_skilled",
                                                             "on_date": "2026-05-01"}).json()["rate"]
        assert look["amount_per_day"] == 780 and look["source_url"] == body["source_url"]
        for bad in ({"skill": "wizard"}, {"amount_per_day": 0}, {"effective_from": "soon"}, {"source_url": "javascript:x"}, {"state": ""}):
            assert client.post("/api/rules/rates", json={**body, **bad}).status_code == 422, bad
        listed = client.get("/api/rules/rates", params={"state": "karnataka"}).json()
        assert any(x["amount_per_day"] == 780 for x in listed["rows"]) and "semi_skilled" in listed["skills"]
    finally:
        conn.execute("DELETE FROM min_wage_rates WHERE skill='semi_skilled'")


@pytest.mark.auth
def test_admin_add_rate_with_real_auth(client):
    body = {"state": "Karnataka", "amount_per_day": 700, "effective_from": "2026-12-01"}
    assert client.post("/api/rules/rates", json=body).status_code == 401
    assert client.get("/api/rules/rates").status_code == 200                       # reading the table is public
    assert client.get("/api/workers/1/rules").status_code == 401                   # worker analysis is not


def test_rate_note_text_names_date_and_twice_a_year(client):
    a = analyse(client, new_worker(client), "en-IN")
    assert "twice a year" in a["rate"]["text"] and a["rate"]["updated"] == "2026-12-11"
    assert "{" not in a["rate"]["text"]
