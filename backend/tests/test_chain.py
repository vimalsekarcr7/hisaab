"""chain: contractor chain, what was promised, mukadam lump sums, promised-vs-actual alerts, bonded-labour
signs, complaint/packet section and the demo-data invariants. Sarvam is never called (no key in tests)."""
from datetime import date, timedelta

import pytest

from app import agent_tools, chain, chain_rules, chain_text, db, demo_reset, identity, ledger

TODAY = date.today().isoformat()
LANGS = ["hi-IN", "bn-IN", "od-IN", "ta-IN", "te-IN", "kn-IN", "ml-IN", "en-IN"]


def new_worker(client, lang="hi-IN", name="Chain Test"):
    r = client.post("/api/workers", json={"name": name, "language": lang, "city": "Bengaluru", "phone": "9876543210"})
    assert r.status_code == 200
    return r.json()


def add_member(client, w, name, relation=None):
    r = client.post(f"/api/workers/{w['id']}/team/members", json={"name": name, "relation": relation})
    assert r.status_code == 200, r.text
    return r.json()


def turn(client, w, text, sid=None, lang="hi-IN"):
    body = {"worker_id": w["id"], "language": lang, "text": text}
    if sid:
        body["session_id"] = sid
    r = client.post("/api/agent/turn", json=body)
    assert r.status_code == 200, r.text
    return r.json()


def work(client, w, day, paid, pending=0, hours=8, **kw):
    r = client.post("/api/entries", json={"worker_id": w["id"], "work_date": day, "hours": hours, "amount_paid": paid,
                                          "amount_pending": pending, "contractor": "Suresh", "site": "Hebbal", **kw})
    assert r.status_code == 200, r.text
    return r.json()


def terms(client, w, **kw):
    r = client.put(f"/api/workers/{w['id']}/chain/terms", json=kw)
    assert r.status_code == 200, r.text
    return r.json()


# ------------------------------------------------------------------ rule parser: lump sum (hi, en, bn + odia/tamil roles)

@pytest.mark.parametrize("text,total,people,days", [
    ("मुकादम ने 5 लोगों के 3500 दिए", 3500, 5, 1),
    ("mukadam paid 3500 for 5 people for 1 day", 3500, 5, 1),
    ("Rajesh mukadam ne paanch logon ke saade teen hazaar diye 2 din ke", 3500, 5, 2),
    ("जमादार ने चार आदमियों के 2800 रुपये दिए 2 दिन के", 2800, 4, 2),
    ("মুকাদ্দম ৫ জনের ৩৫০০ টাকা দিয়েছে", 3500, 5, 1),
    ("மேஸ்திரி 5 பேருக்கு 3500 கொடுத்தார்", 3500, 5, 1),
])
def test_rule_parser_lump_sum(text, total, people, days):
    p = chain_rules.parse_lump(text)
    assert p and p["total"] == total and p["people"] == people and p["days"] == days, p


def test_rule_parser_lump_names_the_mukadam_and_ignores_ordinary_logs():
    assert chain_rules.parse_lump("Rajesh mukadam ne paanch logon ke 3500 diye")["payer_name"] == "Rajesh"
    for text in ("आज 8 घंटे काम किया 500 मिले", "mukadam ne 500 diye", "5 लोगों ने काम किया 3500 मिले", "hello"):
        assert chain_rules.parse_lump(text) is None, text


# ------------------------------------------------------------------ rule parser: hiring terms

def test_rule_parser_terms_hindi_demo_line():
    p = chain_rules.parse_terms("गाँव में 5000 एडवांस मिला, 700 रोज़ बोला था, खाना उनका")
    assert p["advance_amount"] == 5000 and p["promised_rate"] == 700 and p["rate_unit"] == "day"
    assert p["food"] == "provided"
    assert chain_rules.looks_like_terms("गाँव में 5000 एडवांस मिला, 700 रोज़ बोला था, खाना उनका", p)


def test_rule_parser_terms_english_with_place_food_deduction_and_recruiter():
    p = chain_rules.parse_terms("hired in Siwan, Bihar; promised 700 per day; advance 3000; food deducted 100 per day")
    assert p["source_district"] == "Siwan" and p["source_state"] == "Bihar"
    assert p["promised_rate"] == 700 and p["advance_amount"] == 3000
    assert p["food"] == "deducted" and p["food_deduction"] == 100 and p["deductions_agreed"] == ["food"]
    q = chain_rules.parse_terms("mukadam Rajesh laya tha, 700 roz bola tha, advance 3000 mazdoori se katega, khana apna, room free")
    assert q["recruiter_role"] == "mukadam" and q["recruiter_name"] == "Rajesh"
    assert q["repay_terms"] == "from_wages" and q["food"] == "worker" and q["room"] == "provided"
    assert "advance" in q["deductions_agreed"]


def test_rule_parser_terms_bengali_and_not_a_work_log():
    p = chain_rules.parse_terms("গ্রামে ৫০০০ অগ্রিম পেয়েছি, প্রতিদিন ৭০০ বলেছিল, খাবার ওদের")
    assert p["advance_amount"] == 5000 and p["promised_rate"] == 700 and p["food"] == "provided"
    for text in ("आज 8 घंटे काम किया 500 एडवांस लिया", "advance 500 liya", "आज 400 मिले, 300 बाकी"):
        assert not chain_rules.looks_like_terms(text), text


def test_rule_parser_bonded_signs():
    assert chain_rules.parse_signals("ठेकेदार ने मेरा आधार कार्ड रख लिया और फोन भी ले लिया") == [
        "documents_withheld", "phone_withheld"]
    assert "advance_tied" in chain_rules.parse_signals("एडवांस चुकाए बिना जाने नहीं देते")
    assert "not_free_to_leave" in chain_rules.parse_signals("they don't let us leave")
    assert chain_rules.parse_signals("3 महीने से पैसा नहीं मिला") == ["unpaid_long"]
    assert chain_rules.parse_signals("I worked 8 hours and got 500") == []
    assert chain_rules.parse_signals("आज सुरेश ने 300 बाकी रखा") == []


# ------------------------------------------------------------------ chain CRUD + auth

def test_chain_crud_orders_links_and_never_leaks_across_workers(client):
    w, other = new_worker(client), new_worker(client, name="Other")
    base = f"/api/workers/{w['id']}/chain/links"
    a = client.post(base, json={"name": "Builder Co", "role": "principal_employer"}).json()
    b = client.post(base, json={"name": "Suresh", "role": "contractor", "phone": "9812345678", "how_paid": "cash"}).json()
    c = client.post(base, json={"name": "Rajesh", "role": "mukadam", "how_paid": "lump"}).json()
    d = client.post(base, json={"name": "Mohan", "role": "sub_contractor", "position": 3}).json()
    ov = client.get(f"/api/workers/{w['id']}/chain").json()
    assert [x["name"] for x in ov["links"]] == ["Builder Co", "Suresh", "Mohan", "Rajesh"]
    assert [x["position"] for x in ov["links"]] == [1, 2, 3, 4]
    assert b["phone"] != "9812345678" and b["has_phone"]                    # phones are masked in the API
    assert client.post(base, json={"name": "Suresh", "role": "contractor"}).json()["id"] == b["id"]   # no duplicates
    assert client.post(base, json={"name": "X", "role": "boss"}).status_code == 422
    assert client.post(base, json={"name": " "}).status_code == 422
    assert client.post(base, json={"name": "X", "how_paid": "gold"}).status_code == 422
    assert client.patch(f"{base}/{c['id']}", json={"name": "Rajesh K", "how_paid": "upi"}).json()["name"] == "Rajesh K"
    assert client.delete(f"{base}/{a['id']}").status_code == 200
    assert [x["name"] for x in client.get(f"/api/workers/{w['id']}/chain").json()["links"]][0] == "Suresh"
    # another worker can neither see nor touch these links
    assert client.get(f"/api/workers/{other['id']}/chain").json()["links"] == []
    assert client.patch(f"/api/workers/{other['id']}/chain/links/{b['id']}", json={"name": "Hack"}).status_code == 404
    assert client.delete(f"/api/workers/{other['id']}/chain/links/{b['id']}").status_code == 404
    assert client.get("/api/workers/99999/chain").status_code == 404


@pytest.mark.auth
def test_chain_routes_require_worker_access(client):
    w = new_worker(client)
    for method, path in (("get", ""), ("post", "/links"), ("put", "/terms"), ("get", "/alerts"), ("post", "/lumpsum"),
                         ("get", "/red-flags"), ("post", "/red-flags")):
        r = getattr(client, method)(f"/api/workers/{w['id']}/chain{path}", **({} if method == "get" else {"json": {}}))
        assert r.status_code in (401, 403), (method, path, r.status_code)


# ------------------------------------------------------------------ hiring terms: hash-chained note + promised vs actual

def test_terms_are_saved_as_a_hash_chained_note_entry(client, conn):
    w = new_worker(client)
    t = terms(client, w, promised_rate=700, advance_amount=3000, source_district="Siwan", source_state="Bihar",
              food="deducted", food_deduction=100, repay_terms="from_wages", recruiter_name="Rajesh",
              recruiter_role="mukadam", expected_days=180)
    assert t["promised_rate"] == 700 and t["deductions_agreed"] == ["food", "advance"] and t["place"] == "Siwan, Bihar"
    assert t["entry_id"] and t["terms_hash"]
    entries = ledger.list_entries(conn, w["id"], newest_first=False)
    note = entries[-1]
    assert note["entry_type"] == "note" and note["id"] == t["entry_id"] and note["hash"] == t["terms_hash"]
    assert note["meta"]["hiring_terms"]["promised_rate"] == 700
    assert ledger.verify(conn, w["id"])["valid"] is True
    # no money moved
    s = ledger.summary(conn, w)
    assert s["net_owed"] == 0 and s["days_worked"] == 0 and s["total_paid"] == 0
    # a second capture is a new version; the old one stays in history, the current one wins
    terms(client, w, promised_rate=750)
    assert client.get(f"/api/workers/{w['id']}/chain/terms").json()["terms"]["promised_rate"] == 750
    assert conn.execute("SELECT COUNT(*) AS n FROM hiring_terms WHERE worker_id=?", (w["id"],)).fetchone()["n"] == 2
    assert conn.execute("SELECT COUNT(*) AS n FROM hiring_terms WHERE worker_id=? AND active=1", (w["id"],)).fetchone()["n"] == 1
    assert ledger.verify(conn, w["id"])["valid"] is True
    # bad input
    assert client.put(f"/api/workers/{w['id']}/chain/terms", json={}).status_code == 422
    assert client.put(f"/api/workers/{w['id']}/chain/terms", json={"promised_rate": 1, "food": "maybe"}).status_code == 422
    assert client.put(f"/api/workers/{w['id']}/chain/terms", json={"promised_rate": 1, "pay_period": "yearly"}).status_code == 422


def test_promised_vs_actual_alerts(client, conn):
    w = new_worker(client)
    assert client.get(f"/api/workers/{w['id']}/chain/alerts").json() == {"has_terms": False, "alerts": []}
    terms(client, w, promised_rate=700, advance_amount=3000, food="deducted", food_deduction=100,
          repay_terms="from_wages", pay_period="weekly")
    d = lambda n: (date.today() - timedelta(days=n)).isoformat()
    work(client, w, d(20), 700)                      # fine
    work(client, w, d(19), 500, 100)                 # 600 earned: 100 short
    work(client, w, d(18), 400, 0)                   # 400 earned: 300 short
    r = client.get(f"/api/workers/{w['id']}/chain/alerts").json()
    kinds = {a["kind"]: a for a in r["alerts"]}
    assert kinds["rate_below_promise"]["data"] == {"promised": "700", "days": 2, "gap": "400"}
    assert kinds["held_beyond_period"]["data"]["days"] == 19       # the 100 pending is older than a week
    assert set(kinds["rate_below_promise"]["texts"]) == set(LANGS)
    # advance recovered beyond the advance, and a deduction that was never agreed
    for amount, reason in ((2000, "advance"), (1500, "advance"), (300, "safety kit"), (100, "khana")):
        r = client.post("/api/entries", json={"worker_id": w["id"], "entry_type": "deduction", "amount": amount,
                                              "work_date": d(10), "meta": {"reason": reason}})
        assert r.status_code == 200, r.text
    kinds = {a["kind"]: a for a in client.get(f"/api/workers/{w['id']}/chain/alerts").json()["alerts"]}
    assert kinds["advance_over_recovered"]["data"]["extra"] == "500"
    ded = [a for a in client.get(f"/api/workers/{w['id']}/chain/alerts").json()["alerts"] if a["kind"] == "deduction_not_agreed"]
    assert len(ded) == 1 and ded[0]["data"]["reason"] == "safety kit"      # the food deduction was agreed
    # the English text reads sensibly
    en = ded[0]["texts"]["en-IN"]
    assert "safety kit" in en and "not part of what was agreed" in en


def test_matching_account_gives_no_alerts(client):
    w = new_worker(client)
    terms(client, w, promised_rate=600, advance_amount=1000)
    work(client, w, (date.today() - timedelta(days=2)).isoformat(), 650, 0)
    assert client.get(f"/api/workers/{w['id']}/chain/alerts").json()["alerts"] == []


# ------------------------------------------------------------------ mukadam lump sum

def test_lump_sum_split_equally_per_member_with_hash_chain(client, conn):
    w = new_worker(client)
    sunita = add_member(client, w, "Sunita", "wife")
    mohan = add_member(client, w, "Mohan", "coworker")
    terms(client, w, promised_rate=700)
    body = {"total": 1500, "people": 3, "days": 1, "payer": "Rajesh", "work_date": TODAY, "transcript": "mukadam ne 3 logon ke 1500"}
    pre = client.post(f"/api/workers/{w['id']}/chain/lumpsum/preview", json=body).json()
    assert [p["total"] for p in pre["plan"]["persons"]] == [500, 500, 500]
    assert pre["plan"]["shortfall_each"] == 200 and pre["plan"]["shortfall_total"] == 600
    assert [e for e in ledger.list_entries(conn, w["id"]) if e["entry_type"] == "work"] == []   # preview wrote nothing
    r = client.post(f"/api/workers/{w['id']}/chain/lumpsum", json=body)
    assert r.status_code == 200, r.text
    e = r.json()["entries"][0]
    assert e["amount_paid"] == 500                                         # my own share is on my own row
    assert {m["name"]: m["paid"] for m in e["meta"]["members"]} == {"Sunita": 500, "Mohan": 500}
    assert e["meta"]["lump"]["total"] == 1500 and e["meta"]["lump"]["shortfall_each"] == 200
    # each member's own account got the share (entry_members, the gang path)
    team = client.get(f"/api/workers/{w['id']}/team").json()
    assert {m["name"]: m["paid"] for m in team["members"]} == {"Sunita": 500, "Mohan": 500}
    assert client.get(f"/api/workers/{w['id']}/team/verify").json()["valid"] is True
    assert ledger.verify(conn, w["id"])["valid"] is True
    # the payer joined the chain as a mukadam paid by lump sum
    links = client.get(f"/api/workers/{w['id']}/chain").json()["links"]
    assert [(x["name"], x["role"], x["how_paid"]) for x in links] == [("Rajesh", "mukadam", "lump")]
    # the shortfall vs the promised 700 is flagged
    al = client.get(f"/api/workers/{w['id']}/chain/alerts").json()["alerts"]
    assert any(a["kind"] == "lump_short" for a in al)
    assert sunita and mohan


def test_lump_sum_odd_rupees_custom_shares_unnamed_people_and_multi_day(client, conn):
    w = new_worker(client)
    a = add_member(client, w, "Sunita", "wife")
    # 1000 for 3 people, only one member: 334 / 333 and 333 for a person who is not in the team
    pre = client.post(f"/api/workers/{w['id']}/chain/lumpsum/preview", json={"total": 1000, "people": 3}).json()["plan"]
    assert pre["unnamed"] == 1 and [p["total"] for p in pre["persons"]] == [334, 333] and pre["unnamed_total"] == 333
    # editable split: the worker takes more, Sunita less; the unnamed person is left with the rest
    r = client.post(f"/api/workers/{w['id']}/chain/lumpsum/preview", json={
        "total": 1000, "people": 3, "shares": {"me": 500, str(a["id"]): 300}}).json()["plan"]
    assert [p["total"] for p in r["persons"]] == [500, 300] and r["unnamed_total"] == 200
    assert client.post(f"/api/workers/{w['id']}/chain/lumpsum/preview", json={
        "total": 1000, "people": 3, "shares": {"me": 900, str(a["id"]): 300}}).status_code == 422
    # two days: one team entry per day, the totals add up
    out = client.post(f"/api/workers/{w['id']}/chain/lumpsum", json={
        "total": 2000, "people": 2, "days": 2, "payer": "Rajesh", "work_date": TODAY}).json()
    assert len(out["entries"]) == 2
    assert sum(e["amount_paid"] for e in out["entries"]) == 1000
    assert [e["work_date"] for e in out["entries"]] == [(date.today() - timedelta(days=1)).isoformat(), TODAY]
    assert ledger.verify(conn, w["id"])["valid"] is True


def test_lump_sum_validation(client):
    w = new_worker(client)
    add_member(client, w, "A", "coworker")
    add_member(client, w, "B", "coworker")
    url = f"/api/workers/{w['id']}/chain/lumpsum/preview"
    assert client.post(url, json={"total": 0, "people": 3}).status_code == 422
    assert client.post(url, json={"total": 100, "people": 0}).status_code == 422
    assert client.post(url, json={"total": 100, "people": 3, "days": 30}).status_code == 422
    assert client.post(url, json={"total": 100, "people": 2}).status_code == 422          # 2 members but 1 other person: who?
    assert client.post(url, json={"total": 100, "people": 3, "members": ["Nobody"]}).status_code == 422
    assert client.post(url, json={"total": 100, "people": 2, "members": ["A", "B"]}).status_code == 422
    assert client.post(url, json={"total": 100, "people": 2, "members": ["B"]}).status_code == 200


def test_lump_sum_by_voice_hindi_read_back_then_yes(client, conn, monkeypatch):
    w = new_worker(client)
    add_member(client, w, "Sunita", "wife")
    add_member(client, w, "Mohan", "coworker")
    add_member(client, w, "Geeta", "coworker")
    add_member(client, w, "Ravi", "coworker")
    terms(client, w, promised_rate=800)
    r = turn(client, w, "मुकादम ने 5 लोगों के 3500 दिए")
    assert r["state"] == "confirm" and r["tool"] == "log_mukadam_payment", r
    assert "700" in r["reply_text"] and "सुनीता" not in r["reply_text"] and "Sunita" in r["reply_text"]
    assert "₹100" in r["reply_text"] or "100" in r["reply_text"]                       # 100 below the promised 800
    assert conn.execute("SELECT COUNT(*) AS n FROM entries WHERE worker_id=? AND entry_type='work'", (w["id"],)).fetchone()["n"] == 0
    done = turn(client, w, "हाँ", sid=r["session_id"])
    assert done["state"] == "done" and done["ui"].get("go") == "chain", done
    s = client.get(f"/api/workers/{w['id']}/team").json()
    assert sorted(m["paid"] for m in s["members"]) == [700, 700, 700, 700]
    # cancel path writes nothing
    r2 = turn(client, w, "mukadam paid 3500 for 5 people for 1 day", lang="en-IN")
    assert r2["state"] == "confirm"
    turn(client, w, "cancel", sid=r2["session_id"], lang="en-IN")
    assert conn.execute("SELECT COUNT(*) AS n FROM entries WHERE worker_id=? AND entry_type='work'", (w["id"],)).fetchone()["n"] == 1


def test_lump_sum_voice_asks_for_names_when_unclear(client):
    w = new_worker(client)
    add_member(client, w, "A", "coworker")
    add_member(client, w, "B", "coworker")
    r = turn(client, w, "mukadam paid 3500 for 2 people", lang="en-IN")
    assert r["state"] != "confirm" and "team" in r["reply_text"].lower()


# ------------------------------------------------------------------ hiring terms by voice

def test_hiring_terms_by_voice_hindi_and_english(client, conn):
    w = new_worker(client)
    r = turn(client, w, "गाँव में 5000 एडवांस मिला, 700 रोज़ बोला था, खाना उनका")
    assert r["state"] == "confirm" and r["tool"] == "record_hiring_terms", r
    assert "700" in r["reply_text"] and "5,000" in r["reply_text"] or "5000" in r["reply_text"]
    assert client.get(f"/api/workers/{w['id']}/chain/terms").json()["terms"] is None
    done = turn(client, w, "हाँ", sid=r["session_id"])
    assert done["state"] == "done", done
    t = client.get(f"/api/workers/{w['id']}/chain/terms").json()["terms"]
    assert t["promised_rate"] == 700 and t["advance_amount"] == 5000 and t["food"] == "provided" and t["entry_id"]
    w2 = new_worker(client, lang="en-IN", name="Eng")
    r = turn(client, w2, "hired in Siwan, Bihar; promised 700 per day; advance 3000; food deducted 100 per day", lang="en-IN")
    assert r["state"] == "confirm" and r["tool"] == "record_hiring_terms"
    turn(client, w2, "yes", sid=r["session_id"], lang="en-IN")
    t = client.get(f"/api/workers/{w2['id']}/chain/terms").json()["terms"]
    assert t["source_district"] == "Siwan" and t["food_deduction"] == 100
    w3 = new_worker(client, lang="bn-IN", name="Bn")
    r = turn(client, w3, "গ্রামে ৫০০০ অগ্রিম পেয়েছি, প্রতিদিন ৭০০ বলেছিল, খাবার ওদের", lang="bn-IN")
    assert r["state"] == "confirm" and r["tool"] == "record_hiring_terms", r


def test_normal_work_log_is_not_mistaken_for_chain_phrases(client):
    w = new_worker(client)
    r = turn(client, w, "आज सरजापुर साइट पर सुरेश ठेकेदार के यहाँ 10 घंटे काम किया, 400 मिले, 300 बाकी")
    assert r["tool"] == "log_work_entry"
    r = turn(client, w, "आज 8 घंटे काम किया, 500 एडवांस लिया")
    assert r["tool"] == "log_work_entry"


def test_voice_tools_registered_with_confirm_and_all_languages():
    for name in ("log_mukadam_payment", "record_hiring_terms", "add_chain_link", "report_bonded_signs"):
        t = agent_tools.TOOLS[name]
        assert t.confirm and t.commit
    assert not agent_tools.TOOLS["show_chain"].confirm and not agent_tools.TOOLS["check_promised_vs_paid"].confirm
    for key, row in chain_text.TEXT.items():
        assert set(row) == set(LANGS), key
        assert all(v.strip() for v in row.values()), key


def test_add_chain_link_and_show_chain_by_voice(client):
    w = new_worker(client, lang="en-IN", name="Eng2")
    with db.get_conn() as conn:
        pre = agent_tools.run_tool("add_chain_link", conn, w, {"name": "Rajesh", "role": "mukadam"})
        assert pre["ok"] and pre["data"]["pending"]["tool"] == "add_chain_link"
        out = agent_tools.run_tool("add_chain_link", conn, w, pre["data"]["pending"]["args"], confirmed=True)
        assert out["ok"]
        shown = agent_tools.run_tool("show_chain", conn, w, {})
        assert "Rajesh" in shown["speak"] and "Mukadam" in shown["speak"]


# ------------------------------------------------------------------ bonded-labour red flags

def test_red_flags_screen_trigger_and_calm_voice_reply(client, conn):
    w = new_worker(client)
    assert client.get(f"/api/workers/{w['id']}/chain/red-flags").json()["active"] is False
    # a late payment alone never triggers it
    work(client, w, (date.today() - timedelta(days=12)).isoformat(), 0, 700)
    assert client.get(f"/api/workers/{w['id']}/chain/red-flags").json()["active"] is False
    r = turn(client, w, "ठेकेदार ने मेरा आधार कार्ड रख लिया और एडवांस चुकाए बिना जाने नहीं देते")
    assert r["state"] == "confirm" and r["tool"] == "report_bonded_signs", r
    assert "!" not in r["reply_text"]
    done = turn(client, w, "हाँ", sid=r["session_id"])
    assert done["state"] == "done" and done["ui"].get("go") == "bonded"
    rf = client.get(f"/api/workers/{w['id']}/chain/red-flags").json()
    assert rf["active"] is True and {"documents_withheld", "not_free_to_leave", "advance_tied"} <= set(rf["signals"])
    assert rf["flags"]["bonded"] is True                                   # the existing helpdesk pathway sees it
    assert "1976" in rf["law"]["act"] and "lawyer" in rf["law"]["verify"]
    assert set(rf["spoken"]) == set(LANGS)
    # form route + parse route + clear
    p = client.post(f"/api/workers/{w['id']}/chain/red-flags/parse", json={"transcript": "my phone was taken"}).json()
    assert p["signals"] == ["phone_withheld"]
    assert client.post(f"/api/workers/{w['id']}/chain/red-flags", json={"signals": ["bogus"]}).status_code == 422
    assert client.post(f"/api/workers/{w['id']}/chain/red-flags", json={"clear": True}).json()["signals"] == []


def test_red_flags_discreet_mode_says_nothing_alarming_aloud(client, conn):
    w = new_worker(client)
    loud = agent_tools.run_tool("report_bonded_signs", conn, w, {"signals": ["phone_withheld"]}, confirmed=True)
    assert loud["ok"] and loud["ui"]["go"] == "bonded" and loud["data"]["quiet"] is False
    assert "शुक्रिया" in loud["speak"]
    w2 = new_worker(client, name="Quiet")
    conn.execute("INSERT INTO worker_credentials (worker_id, pin_hash, salt, discreet, over18, created_at, updated_at) "
                 "VALUES (?,?,?,?,?,?,?)", (w2["id"], "x", "y", 1, 1, "2026-01-01", "2026-01-01"))
    quiet = agent_tools.run_tool("report_bonded_signs", conn, w2, {"signals": ["phone_withheld"]}, confirmed=True)
    assert quiet["data"]["quiet"] is True and "शुक्रिया" not in quiet["speak"] and "कानून" not in quiet["speak"]


def test_derived_unpaid_sign_only_after_very_long_delay(client):
    w = new_worker(client)
    work(client, w, (date.today() - timedelta(days=90)).isoformat(), 0, 700)
    rf = client.get(f"/api/workers/{w['id']}/chain/red-flags").json()
    assert rf["active"] and rf["derived"] == ["unpaid_long"]


# ------------------------------------------------------------------ complaint + packet section

def test_complaint_section_names_everyone_in_the_chain(client, conn):
    w = new_worker(client, lang="en-IN", name="Sec Test")
    for name, role in (("Builder Pvt Ltd", "principal_employer"), ("Suresh", "contractor"), ("Mohan", "sub_contractor"),
                       ("Rajesh", "mukadam")):
        client.post(f"/api/workers/{w['id']}/chain/links", json={"name": name, "role": role})
    terms(client, w, promised_rate=700, advance_amount=3000, source_district="Siwan", source_state="Bihar", food="deducted",
          food_deduction=100)
    work(client, w, (date.today() - timedelta(days=3)).isoformat(), 400)
    r = client.get(f"/api/workers/{w['id']}/complaint?official_language=en-IN")
    assert r.status_code == 200
    html = r.text
    assert "Chain of contractors and what was promised" in html
    for who in ("Builder Pvt Ltd", "Suresh", "Mohan", "Rajesh"):
        assert who in html
    assert "Siwan, Bihar" in html and "700" in html and "3000" in html
    # nothing recorded -> no section (and no noise for other workers)
    w2 = new_worker(client, name="Empty")
    assert "Chain of contractors and what was promised" not in client.get(f"/api/workers/{w2['id']}/complaint?official_language=en-IN").text


def test_packet_section_is_additive(client, conn):
    w = new_worker(client)
    client.post(f"/api/workers/{w['id']}/chain/links", json={"name": "Rajesh", "role": "mukadam"})
    html = chain.packet_section(conn, db.get_worker(conn, w["id"]), "en-IN")
    assert "Rajesh" in html and "Chain of contractors" in html
    assert chain.packet_section(conn, db.get_worker(conn, new_worker(client, name="Nobody")["id"]), "en-IN") == ""


# ------------------------------------------------------------------ demo data invariants

def _demo(conn):
    return identity.worker_by_hisaab_id(conn, identity.DEMO_HISAAB_ID)


def _snapshot(conn, w):
    s = ledger.summary(conn, w)
    return {"owed": s["net_owed"], "overdue": s["overdue"]["amount"], "spoken": s["spoken_summary"],
            "entries": conn.execute("SELECT COUNT(*) AS n FROM entries WHERE worker_id=?", (w["id"],)).fetchone()["n"],
            "days": s["days_worked"], "valid": s["chain_valid"], "shortfall": s["total_shortfall"]}


def test_demo_has_fictional_chain_and_terms_without_touching_the_ledger(client, conn):
    w = _demo(conn)
    snap = _snapshot(conn, w)
    assert snap["owed"] == 650 and snap["overdue"] == 200 and snap["entries"] == 12 and snap["days"] == 12 and snap["valid"]
    ov = client.get(f"/api/workers/{w['id']}/chain").json()
    names = [(x["role"], x["name"]) for x in ov["links"]]
    assert ("mukadam", "Rajesh (demo)") in names and any("demo" in n.lower() and r == "sub_contractor" for r, n in names)
    t = ov["terms"]
    assert t["source_district"] == "Siwan" and t["source_state"] == "Bihar" and t["promised_rate"] == 700
    assert t["advance_amount"] == 3000 and t["food"] == "deducted" and t["food_deduction"] == 100 and t["is_demo"]
    assert all(x["is_demo"] for x in ov["links"])
    assert [a["kind"] for a in ov["alerts"]] == ["rate_below_promise"]          # the demo shows the promised-vs-paid gap
    assert ov["red_flags"]["active"] is False


def test_demo_reset_restores_chain_and_keeps_balance_alert_and_voice_lines(client, conn):
    w = _demo(conn)
    before = _snapshot(conn, w)
    # mess up the chain side
    client.post(f"/api/workers/{w['id']}/chain/links", json={"name": "Intruder", "role": "other"})
    terms(client, w, promised_rate=999)
    client.post(f"/api/workers/{w['id']}/chain/red-flags", json={"signals": ["phone_withheld"]})
    demo_reset.demo_reset(conn)
    again = _snapshot(conn, _demo(conn))
    assert again["owed"] == before["owed"] == 650 and again["overdue"] == before["overdue"] == 200
    assert again["entries"] == 12 and again["days"] == 12 and again["valid"]
    assert again["spoken"] == before["spoken"]
    ov = client.get(f"/api/workers/{w['id']}/chain").json()
    assert [x["name"] for x in ov["links"]] == ["Suresh Yadav", "Fictional sub-contractor (demo)", "Rajesh (demo)"]  # proof gives the demo contractor his full name
    assert ov["terms"]["promised_rate"] == 700 and ov["red_flags"]["signals"] == []
    # idempotent: a second reset and a boot top-up do not duplicate anything
    demo_reset.demo_reset(conn)
    chain.ensure_demo(conn)
    n = lambda t: conn.execute(f"SELECT COUNT(*) AS n FROM {t} WHERE worker_id=?", (w["id"],)).fetchone()["n"]
    assert n("chain_links") == 3 and n("hiring_terms") == 1 and n("chain_signals") == 0
    assert _snapshot(conn, _demo(conn)) == again


def test_demo_voice_lines_from_the_finale_script_still_route_as_before(client, conn):
    w = _demo(conn)
    r = turn(client, w, "आज सरजापुर साइट पर सुरेश ठेकेदार के यहाँ 10 घंटे काम किया, 400 मिले, 300 बाकी")
    assert r["state"] in ("confirm", "need_info") and r["tool"] == "log_work_entry"   # needs the LLM key for the contractor, as before
    turn(client, w, "रद्द", sid=r["session_id"])
    r = turn(client, w, "मेरा कितना बाकी है?")
    assert r["tool"] == "get_balance" and "650" in r["reply_text"]
    r = turn(client, w, "आज मैं और सुनीता ने सरजापुर साइट पर सुरेश के यहाँ 8 घंटे काम किया, 900 मिले")
    assert r["tool"] == "log_work_entry", r          # unchanged: the team route needs a team member (or the LLM)
    turn(client, w, "रद्द", sid=r["session_id"])
    assert _snapshot(conn, _demo(conn))["owed"] == 650
