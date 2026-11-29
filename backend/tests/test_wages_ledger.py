from app import db, ledger, wages


def test_wage_check_basic_and_overtime():
    ok = wages.wage_check(650, 8, 650)
    assert ok["underpaid"] is False and ok["expected"] == 650
    ot = wages.wage_check(650, 11, 900)  # expected 650 + 3*81.25*2 = 1138 (rounded to whole rupees)
    assert ot["expected"] == 1138 and ot["shortfall"] == 238 and ot["underpaid"]


def test_wage_check_unknown_hours_or_zero_pay():
    assert wages.wage_check(650, None, 500)["underpaid"] is False
    assert wages.wage_check(650, 8, 0)["shortfall"] == 0


def test_min_wage_table():
    assert [wages.city_info(c)["min_daily_wage"] for c in ("Bengaluru", "Hyderabad", "Chennai", "Kochi")] == [650, 600, 650, 800]


def _new_worker(conn, city="Bengaluru"):
    cur = conn.execute("INSERT INTO workers (name,language,city,created_at) VALUES ('T','hi-IN',?,'2026-01-01')", (city,))
    return db.get_worker(conn, cur.lastrowid)


def test_chain_links_and_verifies(conn):
    w = _new_worker(conn)
    e1 = ledger.add_entry(conn, w, {"work_date": "2026-11-01", "hours": 8, "amount_paid": 700})
    e2 = ledger.add_entry(conn, w, {"work_date": "2026-11-02", "hours": 8, "amount_paid": 700})
    assert e1["prev_hash"] == f"GENESIS-{w['id']}"
    assert e2["prev_hash"] == e1["hash"]
    v = ledger.verify(conn, w["id"])
    assert v["valid"] and v["entries"] == 2 and v["head_hash"] == e2["hash"]


def test_empty_chain_is_valid(conn):
    w = _new_worker(conn)
    assert ledger.verify(conn, w["id"])["valid"]


def test_tamper_detection(conn):
    w = _new_worker(conn)
    ids = [ledger.add_entry(conn, w, {"work_date": f"2026-11-0{i}", "hours": 8, "amount_paid": 700})["id"]
           for i in (1, 2, 3)]
    conn.execute("UPDATE entries SET amount_paid=1 WHERE id=?", (ids[1],))  # edit middle row
    v = ledger.verify(conn, w["id"])
    assert v["valid"] is False and v["broken_at"] == ids[1]


def test_deleted_row_detected(conn):
    w = _new_worker(conn)
    ids = [ledger.add_entry(conn, w, {"work_date": f"2026-11-0{i}", "hours": 8, "amount_paid": 700})["id"]
           for i in (1, 2, 3)]
    conn.execute("DELETE FROM entries WHERE id=?", (ids[1],))
    assert ledger.verify(conn, w["id"])["broken_at"] == ids[2]


def test_shortfall_stored_and_summary(conn):
    w = _new_worker(conn)
    ledger.add_entry(conn, w, {"work_date": "2026-11-02", "hours": 8, "amount_paid": 500, "amount_pending": 100})
    ledger.add_entry(conn, w, {"work_date": "2026-11-03", "hours": 8, "amount_paid": 700, "advance": 200})
    s = ledger.summary(conn, w)
    assert s["days_worked"] == 2 and s["total_paid"] == 1200 and s["total_pending"] == 100
    assert s["net_owed"] == -100 and s["total_shortfall"] == 50 and s["underpaid_days"] == 1
    assert len(s["weeks"]) == 1 and s["weeks"][0]["days"] == 2 and s["chain_valid"]
    assert s["spoken_summary"]


def test_chains_are_per_worker(conn):
    a, b = _new_worker(conn), _new_worker(conn)
    ledger.add_entry(conn, a, {"hours": 8})
    eb = ledger.add_entry(conn, b, {"hours": 8})
    assert eb["prev_hash"] == f"GENESIS-{b['id']}"
