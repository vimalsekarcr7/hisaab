"""Ledger agent tests: engagements, money-flow entry types, balance maths, hash v2, overdue wages,
settlement, voice tools, REST endpoints and the ledger text in all 8 languages."""
import json
import re
from datetime import date

import pytest

from app import agent_tools, balance, db, engagements, extractor, i18n, ledger, ledger_text

LANGS = ["hi-IN", "bn-IN", "od-IN", "ta-IN", "te-IN", "kn-IN", "ml-IN", "en-IN"]


def new_worker(client, lang="en-IN", city="Bengaluru"):
    r = client.post("/api/workers", json={"name": "T", "language": lang, "city": city})
    assert r.status_code == 200
    return r.json()


def post(client, worker, **kw):
    r = client.post("/api/entries", json={"worker_id": worker["id"], **kw})
    assert r.status_code == 200, r.text
    return r.json()


# ------------------------------------------------------------------ hash v2 / v1 compatibility

def _insert_v1(conn, worker, **over):
    """Insert a legacy (hash_version 1) row exactly like the pre-v2 code did."""
    entry = {"worker_id": worker["id"], "work_date": "2026-01-05", "site": "Old site", "contractor": "Old",
             "start_time": None, "end_time": None, "hours": 8.0, "amount_paid": 500.0, "amount_pending": 0.0,
             "advance": 0.0, "notes": None, "transcript": "", "language": "hi-IN", "latitude": None,
             "longitude": None, "expected_wage": 650, "shortfall": 150.0, "created_at": "2026-01-05T10:00:00+00:00"}
    entry.update(over)
    prev = ledger._head(conn, worker["id"])
    entry["prev_hash"] = prev
    entry["hash"] = ledger.compute_hash(prev, entry)  # no hash_version key => v1
    cols = ledger.HASHED_FIELDS + ["prev_hash", "hash"]
    conn.insert(f"INSERT INTO entries ({','.join(cols)}) VALUES ({','.join('?' * len(cols))})",
                [entry[c] for c in cols])


def test_v1_rows_still_verify_and_chain_continues_with_v2(client, conn):
    w = new_worker(client)
    row = db.get_worker(conn, w["id"])
    _insert_v1(conn, row)
    _insert_v1(conn, row, work_date="2026-01-06")
    assert ledger.verify(conn, w["id"])["valid"]
    saved = ledger.save_entry(conn, row, {"entry_type": "kharchi", "amount": 100, "work_date": "2026-01-07"})
    assert saved["hash_version"] == 2
    rows = ledger.list_entries(conn, w["id"], newest_first=False)
    assert [r["hash_version"] for r in rows] == [1, 1, 2]
    assert ledger.verify(conn, w["id"]) == {"valid": True, "entries": 3, "broken_at": None,
                                            "head_hash": rows[-1]["hash"]}


@pytest.mark.parametrize("col,val", [("entry_type", "payment"), ("engagement_id", 999), ("amount", 5.0),
                                     ("meta", '{"reason":"x"}'), ("hash_version", 1)])
def test_v2_fields_are_tamper_evident(client, conn, col, val):
    w = new_worker(client)
    row = db.get_worker(conn, w["id"])
    ledger.save_entry(conn, row, {"entry_type": "deduction", "amount": 300, "meta": {"reason": "tools"},
                                  "contractor": "Raju"})
    second = ledger.save_entry(conn, row, {"entry_type": "kharchi", "amount": 50})
    assert ledger.verify(conn, w["id"])["valid"]
    first_id = ledger.list_entries(conn, w["id"], newest_first=False)[0]["id"]
    conn.execute(f"UPDATE entries SET {col}=? WHERE id=?", (val, first_id))
    v = ledger.verify(conn, w["id"])
    assert v["valid"] is False and v["broken_at"] == first_id
    assert second["id"] > first_id


def test_v1_fields_still_tamper_evident_on_v2_rows(client, conn):
    w = new_worker(client)
    row = db.get_worker(conn, w["id"])
    e = ledger.save_entry(conn, row, {"entry_type": "payment", "amount_paid": 400})
    conn.execute("UPDATE entries SET amount_paid=? WHERE id=?", (900, e["id"]))
    assert ledger.verify(conn, w["id"])["valid"] is False


def test_meta_string_and_dict_hash_identically(client, conn):
    w = new_worker(client)
    row = db.get_worker(conn, w["id"])
    ledger.save_entry(conn, row, {"entry_type": "deduction", "amount": 10, "meta": '{"b": 1, "a": "é"}'})
    ledger.save_entry(conn, row, {"entry_type": "deduction", "amount": 10, "meta": {"b": 1, "a": "é"}})
    assert ledger.verify(conn, w["id"])["valid"]


# ------------------------------------------------------------------ entry types / validation

@pytest.mark.parametrize("body", [
    {"entry_type": "payment"}, {"entry_type": "advance"}, {"entry_type": "kharchi"},
    {"entry_type": "deduction"}, {"entry_type": "withheld"}, {"entry_type": "piece_work"},
    {"entry_type": "kharchi", "amount": -5}, {"entry_type": "kharchi", "amount": "abc"},
])
def test_money_types_need_an_amount(client, body):
    w = new_worker(client)
    r = client.post("/api/entries", json={"worker_id": w["id"], **body})
    assert r.status_code == 422


@pytest.mark.parametrize("etype", ["no_work", "told_to_leave", "note", "settlement"])
def test_content_free_types_are_allowed(client, etype):
    w = new_worker(client)
    assert post(client, w, entry_type=etype)["entry_type"] == etype


def test_payment_and_advance_use_their_own_columns(client):
    w = new_worker(client)
    p = post(client, w, entry_type="payment", amount=700)
    a = post(client, w, entry_type="advance", amount=300)
    assert p["amount_paid"] == 700 and p["amount"] is None
    assert a["advance"] == 300 and a["amount"] is None


def test_non_work_entries_have_no_wage_shortfall(client):
    w = new_worker(client)
    e = post(client, w, entry_type="payment", amount_paid=100)
    assert e["shortfall"] == 0 and e["expected_wage"] is None
    assert client.get(f"/api/workers/{w['id']}/summary").json()["underpaid_days"] == 0


def test_piece_work_priced_from_units_and_rate(client):
    w = new_worker(client)
    e = post(client, w, entry_type="piece_work", units=2500, rate=600, rate_basis=1000, piece_unit="per 1000 bricks",
             contractor="Suresh")
    assert e["amount"] == 1500 and e["meta"]["units"] == 2500 and e["meta"]["piece_unit"] == "per 1000 bricks"
    s = client.get(f"/api/workers/{w['id']}/summary").json()
    assert s["days_worked"] == 1 and s["net_owed"] == 1500 and s["total_pending"] == 1500


def test_piece_work_uses_engagement_piece_rate(client):
    w = new_worker(client)
    eng = client.post(f"/api/workers/{w['id']}/engagements",
                      json={"contractor_name": "Ali", "rate_unit": "piece", "wage_rate": 500, "piece_basis": 1000,
                            "piece_unit": "per 1000 bricks"}).json()
    e = post(client, w, entry_type="piece_work", engagement_id=eng["id"], units=3000)
    assert e["amount"] == 1500


def test_deduction_reason_is_stored_in_meta(client):
    w = new_worker(client)
    e = post(client, w, entry_type="deduction", amount=200, reason="tools", contractor="Raju")
    assert e["meta"] == {"reason": "tools"}


# ------------------------------------------------------------------ balance maths

def _e(t="work", **kw):
    return {"entry_type": t, "work_date": kw.pop("work_date", "2026-03-02"), "hours": None, "amount_paid": 0,
            "amount_pending": 0, "advance": 0, "amount": None, "meta": None, "id": kw.pop("id", 1), **kw}


def test_balance_formula_all_types():
    es = [_e(hours=8, amount_paid=400, amount_pending=300, work_date="2026-03-02"),
          _e(hours=8, amount_paid=700, work_date="2026-03-03", id=2),
          _e("payment", amount_paid=200, id=3),
          _e("advance", advance=500, id=4),
          _e("kharchi", amount=150, id=5),
          _e("deduction", amount=100, id=6),
          _e("withheld", amount=250, id=7),
          _e("no_work", id=8)]
    b = balance.compute_balance(es)
    # earned 700 + 700 + withheld 250; paid 400+700+200; advance 500; kharchi 150; deduction 100
    assert b["earned"] == 1650 and b["paid"] == 1300 and b["advance"] == 500
    assert b["owed"] == 1650 - 1300 - 500 - 150 - 100 == -400
    assert b["withheld"] == 250 and b["days"] == 2 and b["no_work_days"] == 1


def test_withheld_counts_as_owed():
    b = balance.compute_balance([_e(hours=8, amount_paid=700), _e("withheld", amount=500, id=2)])
    assert b["owed"] == 500


def test_day_rate_estimates_earnings_when_no_money_was_said():
    eng = {"rate_unit": "day", "wage_rate": 700}
    b = balance.compute_balance([_e(hours=8, id=i, work_date=f"2026-03-0{i}") for i in range(1, 4)], eng)
    assert b["earned"] == 2100 and b["estimated"] is True and b["owed"] == 2100


def test_spoken_balance_example_in_every_language():
    bal = {"owed": 4350.0, "days": 9, "kharchi": 2000.0, "advance": 0, "deduction": 0, "withheld": 0}
    eng = {"contractor_name": "Suresh"}
    en = ledger_text.balance_text("en-IN", eng, bal)
    assert en == "Suresh owes you 4350 rupees for 9 days. You took 2000 rupees as kharchi."
    for lang in LANGS:
        t = ledger_text.balance_text(lang, eng, bal)
        assert "4350" in t and "2000" in t and "9" in t and "{" not in t


def test_summary_net_owed_matches_legacy_semantics(client):
    w = new_worker(client)
    post(client, w, hours=8, amount_paid=500, amount_pending=100, advance=200, contractor="A", site="S")
    s = client.get(f"/api/workers/{w['id']}/summary").json()
    assert s["net_owed"] == -100 and s["total_pending"] == 100 and s["total_advance"] == 200
    assert s["days_worked"] == 1


def test_full_scenario_matches_spoken_example(client):
    """9 days at 650 earned 5850; 2000 kharchi...: Suresh owes 4350 for 9 days (kharchi 1500 => 5850-1500)."""
    w = new_worker(client)
    for d in range(1, 10):
        post(client, w, hours=8, amount_pending=650, contractor="Suresh", site="Yelahanka",
             work_date=f"2026-03-{d:02d}")
    post(client, w, entry_type="kharchi", amount=1500, contractor="Suresh")
    item = client.get(f"/api/workers/{w['id']}/engagements").json()["engagements"][0]
    assert item["balance"]["owed"] == 4350 and item["balance"]["days"] == 9
    assert item["balance"]["kharchi"] == 1500
    assert "4350" in item["spoken"] and "9" in item["spoken"]


# ------------------------------------------------------------------ engagements

def test_new_contractor_creates_engagement_and_attaches(client):
    w = new_worker(client)
    a = post(client, w, hours=8, amount_paid=600, contractor="Suresh", site="Whitefield site")
    b = post(client, w, hours=8, amount_paid=600, contractor="suresh (thekedar)", site="whitefield")
    c = post(client, w, hours=8, amount_paid=600, contractor="Suresh", site="Sarjapur site")
    assert a["engagement_id"] == b["engagement_id"] != c["engagement_id"]
    lst = client.get(f"/api/workers/{w['id']}/engagements").json()
    assert len(lst["engagements"]) == 2
    assert lst["current_engagement_id"] == c["engagement_id"]       # newest becomes current


def test_unnamed_entry_goes_to_current_engagement(client):
    w = new_worker(client)
    a = post(client, w, hours=8, amount_paid=600, contractor="Suresh", site="Whitefield site")
    p = post(client, w, entry_type="payment", amount=300)
    assert p["engagement_id"] == a["engagement_id"] and p["contractor"] == "Suresh"
    n = post(client, w, entry_type="no_work")
    assert n["engagement_id"] == a["engagement_id"]


def test_entry_without_any_names_and_no_engagement_stays_unattached(client):
    w = new_worker(client)
    e = post(client, w, hours=8, amount_paid=600)
    assert e["engagement_id"] is None
    assert client.get(f"/api/workers/{w['id']}/engagements").json()["engagements"][0]["id"] is None


def test_engagement_crud_and_current(client):
    w = new_worker(client)
    wid = w["id"]
    e1 = client.post(f"/api/workers/{wid}/engagements", json={"contractor_name": "Ali", "site_name": "A",
                                                                "wage_rate": 700, "wage_period": "monthly",
                                                                "contractor_phone": "9876543210",
                                                                "principal_employer": "ABC Builders"}).json()
    e2 = client.post(f"/api/workers/{wid}/engagements", json={"contractor_name": "Bob"}).json()
    assert e1["wage_period"] == "monthly" and e1["principal_employer"] == "ABC Builders"
    assert client.get(f"/api/workers/{wid}/engagements").json()["current_engagement_id"] == e2["id"]
    assert client.post(f"/api/workers/{wid}/engagements/{e1['id']}/current").json()["is_current"] == 1
    assert client.get(f"/api/workers/{wid}/engagements").json()["current_engagement_id"] == e1["id"]
    r = client.patch(f"/api/workers/{wid}/engagements/{e1['id']}", json={"wage_rate": 800, "site_address": "Hosur Rd"})
    assert r.json()["wage_rate"] == 800 and r.json()["site_address"] == "Hosur Rd"
    assert client.get(f"/api/workers/{wid}/engagements/{e1['id']}").json()["engagement"]["wage_rate"] == 800
    assert client.delete(f"/api/workers/{wid}/engagements/{e2['id']}").json() == {"deleted": e2["id"]}
    assert client.get(f"/api/workers/{wid}/engagements/{e2['id']}").status_code == 404


@pytest.mark.parametrize("bad", [{"wage_period": "hourly"}, {"rate_unit": "hour"}, {"status": "gone"},
                                 {"wage_rate": -1}, {"start_date": "yesterday"}])
def test_engagement_validation(client, bad):
    w = new_worker(client)
    assert client.post(f"/api/workers/{w['id']}/engagements", json=bad).status_code == 422


def test_engagement_with_entries_cannot_be_deleted(client):
    w = new_worker(client)
    e = post(client, w, hours=8, amount_paid=600, contractor="Suresh")
    r = client.delete(f"/api/workers/{w['id']}/engagements/{e['engagement_id']}")
    assert r.status_code == 409


def test_engagements_are_scoped_to_their_worker(client):
    w1, w2 = new_worker(client), new_worker(client)
    e = client.post(f"/api/workers/{w1['id']}/engagements", json={"contractor_name": "Ali"}).json()
    assert client.get(f"/api/workers/{w2['id']}/engagements/{e['id']}").status_code == 404
    assert client.patch(f"/api/workers/{w2['id']}/engagements/{e['id']}", json={"wage_rate": 1}).status_code == 404
    # an entry cannot be attached to another worker's engagement
    r = client.post("/api/entries", json={"worker_id": w2["id"], "hours": 8, "amount_paid": 5,
                                          "engagement_id": e["id"]})
    assert r.status_code == 422


def test_all_routes_check_worker_access(client, monkeypatch):
    from fastapi import HTTPException
    w = new_worker(client)
    e = client.post(f"/api/workers/{w['id']}/engagements", json={"contractor_name": "Ali"}).json()

    def deny(request, worker_id):
        raise HTTPException(403, "no")
    monkeypatch.setattr("app.auth.require_worker_access", deny)
    p = f"/api/workers/{w['id']}"
    for method, url in [("get", "/engagements"), ("post", "/engagements"), ("get", f"/engagements/{e['id']}"),
                        ("patch", f"/engagements/{e['id']}"), ("delete", f"/engagements/{e['id']}"),
                        ("post", f"/engagements/{e['id']}/current"), ("get", f"/engagements/{e['id']}/balance"),
                        ("get", f"/engagements/{e['id']}/settlement"), ("post", f"/engagements/{e['id']}/settlement"),
                        ("get", "/overdue"), ("get", "/advances"), ("get", "/balance")]:
        r = getattr(client, method)(p + url, **({"json": {}} if method in ("post", "patch") else {}))
        assert r.status_code == 403, (method, url)


def test_balances_are_per_engagement_and_overall(client):
    w = new_worker(client)
    post(client, w, hours=8, amount_paid=600, amount_pending=100, contractor="A", site="One")
    post(client, w, hours=8, amount_paid=500, amount_pending=300, contractor="B", site="Two")
    data = client.get(f"/api/workers/{w['id']}/balance").json()
    owed = sorted(i["balance"]["owed"] for i in data["engagements"])
    assert owed == [100, 300] and data["overall"]["owed"] == 400


def test_set_current_only_for_active(client):
    w = new_worker(client)
    e = post(client, w, entry_type="told_to_leave", contractor="Ali")
    assert client.post(f"/api/workers/{w['id']}/engagements/{e['engagement_id']}/current").status_code == 409


# ------------------------------------------------------------------ overdue (Code on Wages s.17)

def D(s):
    return date.fromisoformat(s)


def test_period_due_dates():
    anchor = D("2026-03-02")
    assert balance.period_due("daily", D("2026-03-04"), anchor) == D("2026-03-04")
    assert balance.period_due("weekly", D("2026-03-04"), anchor) == D("2026-03-08")      # Sunday
    assert balance.period_due("weekly", D("2026-03-08"), anchor) == D("2026-03-08")
    # fortnight 1 = 2 Mar..15 Mar, due 2 days after = 17 Mar; fortnight 2 due 31 Mar
    assert balance.period_due("fortnightly", D("2026-03-10"), anchor) == D("2026-03-17")
    assert balance.period_due("fortnightly", D("2026-03-16"), anchor) == D("2026-03-31")
    assert balance.period_due("monthly", D("2026-03-10"), anchor) == D("2026-04-07")
    assert balance.period_due("monthly", D("2026-12-31"), anchor) == D("2027-01-07")


def test_working_days_skip_sunday():
    assert balance.add_working_days(D("2026-03-06"), 2) == D("2026-03-09")   # Fri +2 => Sat, Mon
    assert balance.add_working_days(D("2026-03-07"), 2) == D("2026-03-10")   # Sat +2 => Mon, Tue


def _eng(period, **kw):
    return {"id": 1, "wage_period": period, "status": "active", "rate_unit": "day", "start_date": "2026-03-02", **kw}


def test_overdue_by_period():
    ents = [_e(hours=8, amount_pending=700, work_date="2026-03-04")]
    for period, today, expect in [("daily", "2026-03-05", 700), ("daily", "2026-03-04", 0),
                                  ("weekly", "2026-03-08", 0), ("weekly", "2026-03-09", 700),
                                  ("fortnightly", "2026-03-17", 0), ("fortnightly", "2026-03-18", 700),
                                  ("monthly", "2026-04-07", 0), ("monthly", "2026-04-08", 700)]:
        od = balance.compute_overdue(ents, _eng(period), D(today))
        assert od["amount"] == expect, (period, today)


def test_overdue_claim_arises_date_and_three_year_limit():
    ents = [_e(hours=8, amount_pending=700, work_date="2026-03-04")]
    od = balance.compute_overdue(ents, _eng("weekly"), D("2026-04-01"))
    assert od["claim_arises"] == "2026-03-08" and od["limitation_until"] == "2029-03-08"
    assert od["items"][0]["days_overdue"] == 24 and od["worst_days_overdue"] == 24


def test_overdue_on_leaving_uses_two_working_days():
    ents = [_e(hours=8, amount_pending=700, work_date="2026-03-04")]
    eng = _eng("monthly", status="left", end_date="2026-03-06")        # Friday; due Mon 9 Mar
    assert balance.compute_overdue(ents, eng, D("2026-03-09"))["amount"] == 0
    od = balance.compute_overdue(ents, eng, D("2026-03-10"))
    assert od["amount"] == 700 and od["rule"] == "leaving" and od["claim_arises"] == "2026-03-09"


def test_payments_settle_oldest_days_first():
    ents = [_e(hours=8, amount_pending=700, work_date="2026-03-02", id=1),
            _e(hours=8, amount_pending=700, work_date="2026-03-09", id=2),
            _e("payment", amount_paid=700, work_date="2026-03-10", id=3)]
    od = balance.compute_overdue(ents, _eng("weekly"), D("2026-03-20"))
    assert [i["work_date"] for i in od["items"]] == ["2026-03-09"] and od["amount"] == 700


def test_advances_and_kharchi_are_not_overdue_wages():
    ents = [_e(hours=8, amount_pending=700, work_date="2026-03-02", id=1), _e("kharchi", amount=700, id=2)]
    assert balance.compute_overdue(ents, _eng("daily"), D("2026-04-01"))["amount"] == 0


def test_overdue_endpoint_and_summary(client):
    w = new_worker(client)
    post(client, w, hours=8, amount_pending=700, contractor="Suresh", site="X", work_date="2026-01-05")
    od = client.get(f"/api/workers/{w['id']}/overdue").json()
    assert od["amount"] == 700 and od["claim_arises"] and od["engagements"][0]["overdue"]["limitation_until"]
    assert "700" in od["spoken"]
    s = client.get(f"/api/workers/{w['id']}/summary").json()
    assert s["overdue"]["amount"] == 700 and "700" in s["spoken_summary"]


# ------------------------------------------------------------------ advances (OSH s.65)

def test_advances_outstanding_and_extinguished_on_leaving(client):
    w = new_worker(client)
    post(client, w, entry_type="advance", amount=1000, contractor="Suresh", site="X")
    post(client, w, entry_type="advance", amount=500, contractor="Suresh")
    post(client, w, entry_type="deduction", amount=300, reason="advance", contractor="Suresh")
    adv = client.get(f"/api/workers/{w['id']}/advances").json()
    assert adv["outstanding_total"] == 1200 and adv["verify"] is True and "65" in adv["section"]
    post(client, w, entry_type="told_to_leave", contractor="Suresh")
    assert client.get(f"/api/workers/{w['id']}/advances").json()["outstanding_total"] == 0


# ------------------------------------------------------------------ told to leave / settlement

def test_told_to_leave_marks_engagement_left(client):
    w = new_worker(client)
    e = post(client, w, hours=8, amount_paid=600, contractor="Suresh", site="X")
    t = post(client, w, entry_type="told_to_leave", work_date="2026-03-06")
    assert t["engagement_id"] == e["engagement_id"]
    eng = client.get(f"/api/workers/{w['id']}/engagements/{e['engagement_id']}").json()["engagement"]
    assert eng["status"] == "left" and eng["end_date"] == "2026-03-06" and eng["is_current"] == 0


def test_settlement_preview_and_commit(client):
    w = new_worker(client, lang="hi-IN")
    wid = w["id"]
    for d in (2, 3, 4):
        post(client, w, hours=8, amount_paid=400, amount_pending=300, contractor="Suresh", site="X",
             work_date=f"2026-03-0{d}")
    post(client, w, entry_type="kharchi", amount=200, contractor="Suresh")
    eid = client.get(f"/api/workers/{wid}/engagements").json()["engagements"][0]["id"]
    prev = client.get(f"/api/workers/{wid}/engagements/{eid}/settlement?end_date=2026-03-06").json()
    b = prev["balance"]
    assert b["days"] == 3 and b["earned"] == 2100 and b["paid"] == 1200 and b["kharchi"] == 200 and b["owed"] == 700
    assert prev["pay_by"] == "2026-03-09" and prev["pay_clock_working_days"] == 2   # Fri + 2 working days
    assert prev["certificate"]["section"] == "OSH Code s.56" and prev["certificate"]["verify"] is True
    assert prev["overdue"]["amount"] == 700 and "700" in prev["spoken"]
    # preview must not write
    assert client.get(f"/api/workers/{wid}/engagements/{eid}").json()["engagement"]["status"] == "active"
    r = client.post(f"/api/workers/{wid}/engagements/{eid}/settlement",
                    json={"end_date": "2026-03-06", "received": 300})
    assert r.status_code == 200
    out = r.json()
    assert out["entry"]["entry_type"] == "settlement" and out["entry"]["amount"] == 700
    assert out["entry"]["amount_paid"] == 300 and out["entry"]["meta"]["pay_by"] == "2026-03-09"
    assert out["engagement"]["status"] == "left" and out["engagement"]["end_date"] == "2026-03-06"
    assert out["settlement"]["balance"]["owed"] == 400
    assert client.get(f"/api/workers/{wid}/verify").json()["valid"]


def test_settlement_in_full_marks_settled_and_blocks_repeat(client):
    w = new_worker(client)
    wid = w["id"]
    e = post(client, w, hours=8, amount_pending=500, contractor="Suresh", site="X", work_date="2026-03-02")
    eid = e["engagement_id"]
    r = client.post(f"/api/workers/{wid}/engagements/{eid}/settlement", json={"end_date": "2026-03-03", "received": 500})
    assert r.json()["engagement"]["status"] == "settled"
    assert client.post(f"/api/workers/{wid}/engagements/{eid}/settlement", json={}).status_code == 409


def test_settlement_bad_input(client):
    w = new_worker(client)
    e = post(client, w, hours=8, amount_pending=500, contractor="Suresh")
    base = f"/api/workers/{w['id']}/engagements/{e['engagement_id']}/settlement"
    assert client.get(base + "?end_date=nope").status_code == 422
    assert client.post(base, json={"received": -1}).status_code == 422
    assert client.get(f"/api/workers/{w['id']}/engagements/99999/settlement").status_code == 404


# ------------------------------------------------------------------ voice tools

def _run(conn, name, worker_id, args, confirmed=False):
    worker = db.get_worker(conn, worker_id)
    return agent_tools.run_tool(name, conn, worker, args, confirmed=confirmed)


def test_tools_registered_and_confirm_shaped():
    names = {"record_payment", "record_advance", "record_kharchi", "record_deduction", "report_no_work",
             "report_told_to_leave", "set_current_engagement", "update_engagement_details", "start_settlement",
             "get_engagement_balance", "list_overdue"}
    assert names <= set(agent_tools.TOOLS)
    for n in ("record_payment", "record_advance", "record_kharchi", "record_deduction", "report_no_work",
              "report_told_to_leave", "update_engagement_details", "start_settlement"):
        t = agent_tools.TOOLS[n]
        assert t.confirm and t.commit and t.examples
    assert not agent_tools.TOOLS["list_overdue"].confirm
    specs = {s["function"]["name"] for s in agent_tools.tool_specs()}
    assert names <= specs


@pytest.mark.parametrize("lang", LANGS)
@pytest.mark.parametrize("tool,args,etype", [
    ("record_payment", {"amount": 500, "contractor": "Suresh"}, "payment"),
    ("record_advance", {"amount": 1000, "contractor": "Suresh"}, "advance"),
    ("record_kharchi", {"amount": 200, "contractor": "Suresh"}, "kharchi"),
    ("record_deduction", {"amount": 300, "contractor": "Suresh", "reason": "tools"}, "deduction"),
    ("report_no_work", {"contractor": "Suresh"}, "no_work"),
    ("report_told_to_leave", {"contractor": "Suresh"}, "told_to_leave"),
])
def test_money_tools_preview_then_commit(client, conn, lang, tool, args, etype):
    w = new_worker(client, lang=lang)
    wid = w["id"]
    before = len(ledger.list_entries(conn, wid))
    pre = _run(conn, tool, wid, args)
    assert pre["ok"] and pre["data"]["pending"]["tool"] == tool
    assert len(ledger.list_entries(conn, wid)) == before                  # preview does not write
    text = agent_tools.speak_text(pre, lang)
    assert text and "{" not in text
    if "amount" in args:
        assert str(args["amount"]) in text
    done = _run(conn, tool, wid, pre["data"]["pending"]["args"], confirmed=True)
    assert done["ok"] and done["ui"]["go"] in ("ledger", "settlement")
    rows = ledger.list_entries(conn, wid)
    assert len(rows) == before + 1 and rows[0]["entry_type"] == etype
    assert ledger.verify(conn, wid)["valid"]


def test_money_tool_needs_amount(client, conn):
    w = new_worker(client, lang="hi-IN")
    r = _run(conn, "record_kharchi", w["id"], {"contractor": "Suresh"})
    assert r["ok"] is False and "रुपये" in r["speak"]


def test_tool_ui_screens_exist_in_frontend():
    """ui.go values must be screens the app registers."""
    screens = {"home", "ledger", "complaint", "more", "settlement", "confirm"}
    import pathlib
    js = pathlib.Path(__file__).resolve().parents[2] / "frontend" / "js"
    if not js.is_dir():
        pytest.skip("frontend not available")
    text = "".join(p.read_text() for p in js.rglob("*.js"))
    for s in ("ledger", "settlement"):
        assert re.search(rf"app\.screens\.{s}\s*=", text), s
    assert {"ledger", "settlement"} <= screens


def test_start_settlement_tool(client, conn):
    w = new_worker(client, lang="en-IN")
    wid = w["id"]
    post(client, w, hours=8, amount_pending=700, contractor="Suresh", site="X", work_date="2026-03-02")
    pre = _run(conn, "start_settlement", wid, {"contractor": "Suresh", "date": "2026-03-04", "received": 200})
    assert pre["ok"] and pre["ui"]["go"] == "settlement"
    assert "700" in pre["speak"] and "certificate" in pre["speak"]
    eid = pre["ui"]["engagement_id"]
    assert engagements.get(conn, wid, eid)["status"] == "active"
    done = _run(conn, "start_settlement", wid, pre["data"]["pending"]["args"], confirmed=True)
    assert done["ok"] and engagements.get(conn, wid, eid)["status"] == "left"
    assert _run(conn, "start_settlement", wid, {"contractor": "Nobody"})["ok"] is False


def test_balance_overdue_current_and_update_tools(client, conn):
    w = new_worker(client, lang="en-IN")
    wid = w["id"]
    e1 = post(client, w, hours=8, amount_pending=700, contractor="Suresh", site="X", work_date="2026-01-05")
    post(client, w, hours=8, amount_pending=100, contractor="Ramesh", site="Y", work_date="2026-01-06")
    r = _run(conn, "get_engagement_balance", wid, {"contractor": "Suresh"})
    assert r["ok"] and "Suresh owes you 700" in r["speak"]
    od = _run(conn, "list_overdue", wid, {})
    assert od["ok"] and od["data"]["amount"] == 800
    cur = _run(conn, "set_current_engagement", wid, {"contractor": "Suresh"})
    assert cur["ok"] and engagements.current(conn, wid)["id"] == e1["engagement_id"]
    assert _run(conn, "set_current_engagement", wid, {"contractor": "Nobody"})["ok"] is False
    pre = _run(conn, "update_engagement_details", wid, {"wage_rate": 750, "wage_period": "monthly",
                                                        "contractor_phone": "9000000000"})
    assert pre["ok"] and "750" in pre["speak"] and engagements.current(conn, wid)["wage_rate"] is None
    _run(conn, "update_engagement_details", wid, pre["data"]["pending"]["args"], confirmed=True)
    row = engagements.current(conn, wid)
    assert row["wage_rate"] == 750 and row["wage_period"] == "monthly" and row["contractor_phone"] == "9000000000"
    bad = _run(conn, "update_engagement_details", wid, {"wage_period": "hourly"})
    assert bad["ok"] is False


# ------------------------------------------------------------------ extractor

TODAY = date(2026, 11, 29)


def ex(text):
    return extractor.Draft(**extractor.rule_extract(text, TODAY)).model_dump()


@pytest.mark.parametrize("text,exp", [
    ("Aaj 200 kharchi liya, thekedar Suresh se", {"entry_type": "kharchi", "amount": 200.0, "contractor": "Suresh"}),
    ("खर्ची 150 रुपये ली", {"entry_type": "kharchi", "amount": 150.0}),
    ("Thekedar ne 300 kaat liye khane ke liye", {"entry_type": "deduction", "amount": 300.0, "reason": "khane"}),
    ("कटौती 250 रुपये", {"entry_type": "deduction", "amount": 250.0}),
    ("Thekedar Suresh ne 500 rok liya", {"entry_type": "withheld", "amount": 500.0, "contractor": "Suresh"}),
    ("Aaj kaam nahi mila", {"entry_type": "no_work", "amount_paid": None}),
    ("Thekedar ne kaam se nikal diya", {"entry_type": "told_to_leave"}),
    ("Final hisaab: thekedar Suresh ne 4000 diye", {"entry_type": "settlement", "amount_paid": 4000.0}),
    ("Suresh ne 500 diye", {"entry_type": "payment", "amount_paid": 500.0, "contractor": "Suresh"}),
    ("500 advance liya", {"entry_type": "advance", "advance": 500.0}),
    ("I took an advance of 2000 from Suresh", {"entry_type": "advance", "advance": 2000.0}),
    ("There was no work today", {"entry_type": "no_work"}),
    ("The contractor told me to leave", {"entry_type": "told_to_leave"}),
    ("Aaj 8 ghante kaam kiya, 600 mile", {"entry_type": "work", "hours": 8.0, "amount_paid": 600.0}),
])
def test_entry_type_detection(text, exp):
    got = ex(text)
    for k, v in exp.items():
        assert got[k] == v, (text, k, got[k])


def test_mixed_work_and_kharchi_keeps_work_and_reports_kharchi():
    got = ex("Aaj Whitefield site pe 8 ghante kaam kiya, 600 mile, 200 kharchi liya")
    assert got["entry_type"] == "work" and got["hours"] == 8.0 and got["amount_paid"] == 600.0
    assert got["kharchi"] == 200.0


@pytest.mark.parametrize("text,value", [
    ("dedh sau", 150), ("dhai sau", 250), ("saade teen sau", 350), ("hazaar", 1000), ("dedh hazaar", 1500),
    ("dhai hazaar", 2500), ("do hazaar paanch sau", 2500), ("paanch sau", 500), ("2 hazaar", 2000),
    ("1.5 hazaar", 1500), ("पाँच सौ", 500), ("डेढ़ सौ", 150), ("ढाई हज़ार", 2500), ("साढ़े तीन सौ", 350),
    ("sawa sau", 125), ("do lakh", 200000), ("5 sau", 500),
])
def test_hindi_number_words(text, value):
    assert extractor.normalize_numbers(text) == str(value)


def test_plain_number_words_are_left_alone():
    t = "ek nayi site pe do log the, teen baje"
    assert extractor.normalize_numbers(t) == t


def test_number_words_flow_into_amounts():
    assert ex("Suresh ne dedh hazaar diye")["amount_paid"] == 1500.0
    assert ex("saade teen sau rupaye kharchi liya")["amount"] == 350.0
    assert ex("Thekedar Suresh se dhai hazaar peshgi liya")["advance"] == 2500.0


def test_piece_work_extraction():
    got = ex("Aaj 1000 int lagayi, har hazaar 600, thekedar Suresh")
    assert got["entry_type"] == "piece_work" and got["units"] == 1000.0 and got["rate"] == 600.0
    assert got["rate_basis"] == 1000.0 and got["amount"] == 600.0 and got["piece_unit"] == "per 1000 bricks"
    got = ex("Laid 2500 bricks, 400 per 1000 bricks")
    assert got["entry_type"] == "piece_work" and got["amount"] == 1000.0


@pytest.mark.parametrize("text,exp", [
    ("ঠিকাদার রমেশের কাছ থেকে ২০০ টাকা খরচি নিয়েছি", {"entry_type": "kharchi", "amount": 200.0, "contractor": "রমেশ"}),
    ("আজ কাজ পাইনি, ঠিকাদার রমেশ", {"entry_type": "no_work", "contractor": "রমেশ"}),
    ("ଆଜି କାମ ମିଳିଲା ନାହିଁ", {"entry_type": "no_work"}),
    ("மேஸ்திரி ராஜு 300 ரூபாய் செலவுக்கு கொடுத்தார்", {"entry_type": "kharchi", "amount": 300.0, "contractor": "ராஜு"}),
    ("இன்று வேலை கிடைக்கவில்லை", {"entry_type": "no_work"}),
    ("మేస్త్రి రాజు 400 రూపాయలు కోత పెట్టారు", {"entry_type": "deduction", "amount": 400.0, "contractor": "రాజు"}),
    ("ఈరోజు పని దొరకలేదు", {"entry_type": "no_work"}),
    ("ಇಂದು ಕೆಲಸ ಸಿಗಲಿಲ್ಲ, ಮೇಸ್ತ್ರಿ ಸುರೇಶ್", {"entry_type": "no_work", "contractor": "ಸುರೇಶ್"}),
    ("ಮೇಸ್ತ್ರಿ ಸುರೇಶ್ 200 ರೂಪಾಯಿ ಖರ್ಚಿಗೆ ಕೊಟ್ಟರು", {"entry_type": "kharchi", "amount": 200.0}),
    ("മേസ്തിരി ബിജു 2 ആയിരം രൂപ പിടിച്ചുവച്ചു", {"entry_type": "withheld", "amount": 2000.0}),
    ("കരാറുകാരൻ ബിജു എന്നെ ജോലിയിൽ നിന്ന് പുറത്താക്കി", {"entry_type": "told_to_leave"}),
    ("ജോലി കിട്ടിയില്ല", {"entry_type": "no_work"}),
])
def test_money_flow_types_in_indian_languages(text, exp):
    got = ex(text)
    for k, v in exp.items():
        assert got[k] == v, (text, k, got[k])


def test_missing_fields_follow_the_entry_type():
    assert extractor.missing_fields({"entry_type": "no_work"}) == []
    assert extractor.missing_fields({"entry_type": "kharchi"}) == ["amount"]
    assert extractor.missing_fields({"entry_type": "kharchi", "amount": 5}) == []
    assert "hours" in extractor.missing_fields({"entry_type": "work"})


def test_draft_rejects_unknown_entry_type_by_defaulting_to_work():
    assert extractor.Draft(entry_type="banana").entry_type == "work"
    assert extractor.Draft(entry_type="KHARCHI").entry_type == "kharchi"


def test_llm_path_accepts_new_fields(monkeypatch):
    seen = {}

    def fake_chat(messages, **kw):
        seen["system"] = messages[0]["content"]
        seen["max_tokens"] = kw.get("max_tokens")
        return json.dumps({"entry_type": "kharchi", "amount": 250, "contractor": "Suresh", "advance": None})
    monkeypatch.setattr(extractor.sarvam, "chat", fake_chat)
    d = extractor.llm_extract("kharchi 250", "hi-IN", TODAY)
    assert d["entry_type"] == "kharchi" and d["amount"] == 250.0
    assert seen["max_tokens"] == 4000
    for key in ("entry_type", "kharchi", "piece_unit", "rate_basis", "reason"):
        assert f'"{key}"' in seen["system"]
    assert "no_work" in seen["system"] and "dedh=1.5" in seen["system"]


def test_extract_endpoint_returns_type(client):
    w = new_worker(client, lang="hi-IN")
    r = client.post("/api/extract", json={"worker_id": w["id"], "transcript": "Aaj 200 kharchi liya"}).json()
    assert r["draft"]["entry_type"] == "kharchi" and r["draft"]["amount"] == 200.0
    assert r["missing_fields"] == []
    assert "200" in r["confirmation_text"] and "खर्ची" in r["confirmation_text"]


# ------------------------------------------------------------------ text completeness

def test_ledger_text_has_all_languages_with_matching_placeholders():
    for key, per in ledger_text.TEXT.items():
        assert set(per) == {"hi", "bn", "od", "ta", "te", "kn", "ml", "en"}, key
        want = set(re.findall(r"\{(\w+)\}", per["en"]))
        for lang, s in per.items():
            assert set(re.findall(r"\{(\w+)\}", s)) == want, (key, lang)
            assert s.strip()


@pytest.mark.parametrize("lang", LANGS)
def test_read_back_every_type_every_language(lang):
    for etype, data in [("payment", {"amount": 500}), ("advance", {"amount": 500}), ("kharchi", {"amount": 500}),
                        ("deduction", {"amount": 500, "reason": "x"}), ("withheld", {"amount": 500}),
                        ("no_work", {}), ("told_to_leave", {}),
                        ("piece_work", {"amount": 600, "units": 1000, "piece_unit": "bricks"}),
                        ("settlement", {"amount": 700, "amount_paid": 200})]:
        t = ledger_text.read_back(lang, etype, {"work_date": "2026-03-04", "contractor": "Suresh", **data})
        assert t and "{" not in t and "}" not in t


# ------------------------------------------------------------------ demo seed + summary shape

def test_demo_worker_has_engagements_and_overdue(client):
    s = client.get("/api/workers/1/summary").json()
    assert len(s["engagements"]) == 2 and s["current_engagement_id"]
    assert s["days_worked"] == 12 and s["chain_valid"] is True
    assert s["overdue"]["amount"] > 0
    left = [e for e in s["engagements"] if e["engagement"]["status"] == "left"]
    assert len(left) == 1 and left[0]["claim_deadline"]


def test_samples_endpoint_lists_new_samples(client):
    ids = {s["id"] for s in client.get("/api/samples").json()}
    assert {"s13", "s14", "s15", "s16"} <= ids


def test_concurrent_chain_stays_valid_with_mixed_types(client, conn):
    w = new_worker(client)
    for i in range(5):
        post(client, w, entry_type="payment", amount=10 + i)
        post(client, w, hours=8, amount_paid=100, contractor="Z")
        post(client, w, entry_type="kharchi", amount=5)
    assert client.get(f"/api/workers/{w['id']}/verify").json()["valid"]


def test_llm_cleanup_of_kharchi_and_reason(monkeypatch):
    monkeypatch.setattr(extractor.sarvam, "chat", lambda m, **k: json.dumps(
        {"entry_type": "deduction", "amount": 300, "kharchi": 300, "reason": "khane ke liye"}))
    d = extractor.llm_extract("x", "hi-IN", TODAY)
    assert d["kharchi"] is None and d["reason"] == "khane"


def test_piece_read_back_drops_per_prefix():
    t = ledger_text.confirm_text("en-IN", "piece_work", {"amount": 600, "units": 1000, "piece_unit": "per 1000 bricks"})
    assert t == "1000 bricks of piece work, 600 rupees in total."


# ------------------------------------------------------------------ cross-script contractor names

@pytest.mark.parametrize("latin,native", [
    ("Suresh", "सुरेश"), ("Suresh", "সুরেশ"), ("Suresh", "சுரேஷ்"), ("Suresh", "సురేష్"),
    ("Suresh", "ಸುರೇಶ್"), ("Biju", "ബിജു"), ("Raju", "ராஜு"), ("Whitefield", "व्हाइटफ़ील्ड"),
    ("Sarjapur", "सरजापुर"), ("Chennai", "சென்னை"),
])
def test_same_name_in_different_scripts_matches(latin, native):
    from app import engagements
    assert engagements._same(engagements.norm_name(latin), engagements.norm_name(native))


def test_different_names_do_not_match():
    from app import engagements
    assert not engagements._same("suresh", "रमेश")
    assert not engagements._same("ram", "राजू")


def test_devanagari_payment_attaches_to_latin_engagement(client, conn):
    wid = conn.insert("INSERT INTO workers (name,language,city,created_at) VALUES ('X','hi-IN','Bengaluru','2026-01-01')", ())
    eng = client.post(f"/api/workers/{wid}/engagements",
                      json={"contractor_name": "Suresh", "site_name": "Whitefield", "make_current": True}).json()
    r = client.post("/api/entries", json={"worker_id": wid, "entry_type": "payment", "contractor": "सुरेश",
                                          "amount_paid": 300, "work_date": "2026-12-01"})
    assert r.status_code == 200, r.text
    assert r.json()["engagement_id"] == eng["id"]
    assert len(client.get(f"/api/workers/{wid}/engagements").json()["engagements"]) == 1
