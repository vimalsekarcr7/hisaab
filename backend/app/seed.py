"""Seed a demo worker with 12 work days over the last two weeks (hash-chained)."""
from datetime import date, datetime, timedelta, timezone

from . import db, engagements, ledger

# (hours, paid, pending, advance, site) per work day, oldest first.
# Days 0-5 = week 1 (mostly fair); days 6-11 = week 2 (underpaid, pending, advance, overtime).
PLAN = [
    (8, 700, 0, 0, "Whitefield site"), (8, 700, 0, 0, "Whitefield site"),
    (9, 850, 0, 0, "Whitefield site"), (8, 600, 150, 0, "Whitefield site"),
    (8, 700, 0, 0, "Whitefield site"), (8, 650, 50, 0, "Whitefield site"),
    (8, 500, 100, 0, "Sarjapur site"), (8, 450, 150, 500, "Sarjapur site"),
    (11, 600, 300, 0, "Sarjapur site"),   # 11-hour overtime day, paid far too little
    (8, 650, 0, 0, "Sarjapur site"), (8, 400, 200, 0, "Sarjapur site"),
    (9, 500, 200, 0, "Sarjapur site"),
]


def seed_demo(today: date = None) -> None:
    today = today or date.today()
    with db.get_conn() as conn:
        _seed_if_empty(conn, today)
        try:  # chain: top up an older demo database with the fictional chain + hiring terms
            from . import chain
            chain.ensure_demo(conn)
        except Exception:
            import logging
            logging.getLogger("hisaab").exception("chain demo seed failed")


def _demo_worker_to_repair(conn):
    """A half-finished earlier seed (demo worker created, diary missing) is repaired, never duplicated.
    Only applies when the lone worker is the demo worker with no entries."""
    rows = conn.execute("SELECT id, name FROM workers ORDER BY id LIMIT 2").fetchall()
    if len(rows) != 1 or rows[0]["name"] != "Ramesh Kumar":
        return None
    wid = rows[0]["id"]
    if conn.execute("SELECT 1 AS x FROM entries WHERE worker_id=? LIMIT 1", (wid,)).fetchone():
        return None
    # engagements left behind by the failed attempt have no entries: safe to drop and recreate
    conn.execute("DELETE FROM engagements WHERE worker_id=?", (wid,))
    return wid


def _seed_if_empty(conn, today: date) -> None:
    # all-or-nothing: a failure part-way must not leave a worker with an empty diary
    with conn.transaction():
        if conn.dialect == "postgres":
            # several serverless containers can boot at once: seed only once. A transaction-level
            # lock is safe behind Neon's transaction-pooling proxy (session locks are not).
            conn.execute("SELECT pg_advisory_xact_lock(727275)")
        new_id = _demo_worker_to_repair(conn) if db.worker_count(conn) else None
        if db.worker_count(conn) and new_id is None:
            return
        if new_id is None:
            now = datetime.now(timezone.utc).replace(microsecond=0).isoformat()
            new_id = conn.insert("INSERT INTO workers (name, language, city, phone, created_at) "
                                 "VALUES (?,?,?,?,?)", ("Ramesh Kumar", "hi-IN", "Bengaluru", None, now))
        else:
            import logging
            logging.getLogger("hisaab").warning("repairing a half-finished demo seed for worker %s", new_id)
        worker = db.get_worker(conn, new_id)
        seed_diary(conn, worker, today)  # reset: shared with demo_reset
        try:  # casework demo: link to the demo helpdesk (code DEMO) with two cases
            from . import casework
            casework.seed_demo(conn, worker)
        except Exception:
            import logging
            logging.getLogger("hisaab").exception("casework demo seed failed")


def seed_diary(conn, worker: dict, today: date) -> None:  # reset: extracted from _seed_if_empty
    """Write the demo diary (2 engagements + 12 hash-chained work days) for `worker`.
    Caller owns the transaction. Used by the boot seed and by demo_reset."""
    # 14-day window ending yesterday; Sundays are rest days -> exactly 12 work days
    days = [today - timedelta(days=n) for n in range(14, 0, -1)]
    days = [d for d in days if d.weekday() != 6]
    days = days[-len(PLAN):] if len(days) >= len(PLAN) else days
    # two engagements (same contractor, two sites): Whitefield is over, Sarjapur is current
    pairs = list(zip(days, PLAN))
    last_wf = max(d for d, p in pairs if p[4].startswith("Whitefield"))
    eng_ids = {}
    for site in ("Whitefield site", "Sarjapur site"):
        first = min(d for d, p in pairs if p[4] == site)
        eng = engagements.create(conn, worker["id"], {
            "contractor_name": "Suresh", "contractor_phone": None, "site_name": site,
            "principal_employer": None, "wage_rate": 700, "rate_unit": "day", "wage_period": "weekly",
            "start_date": first.isoformat()}, make_current=site.startswith("Sarjapur"))
        eng_ids[site] = eng["id"]
    engagements.update(conn, worker["id"], eng_ids["Whitefield site"],
                       {"status": "left", "end_date": last_wf.isoformat()})
    for d, (hours, paid, pending, advance, site) in pairs:
        start = 8
        end = start + int(hours)
        transcript = (f"Aaj {site.split()[0]} wali site pe subah {start} se shaam {end - 12} tak "
                      f"kaam kiya, thekedar Suresh ne {paid} diye")
        transcript += f", {pending} baaki hai." if pending else "."
        if advance:
            transcript += f" Advance {advance} liya."
        ledger.add_entry(conn, worker, {
            "work_date": d.isoformat(), "site": site, "contractor": "Suresh (thekedar)",
            "start_time": f"{start:02d}:00", "end_time": f"{end:02d}:00", "hours": float(hours),
            "amount_paid": paid, "amount_pending": pending, "advance": advance,
            "transcript": transcript, "language": "hi-IN", "engagement_id": eng_ids[site],
        }, created_at=datetime.combine(d, datetime.min.time(), timezone.utc)
            .replace(hour=14, minute=30).isoformat())
    from . import proof  # proof: demo contractor identity + sample evidence on the Sarjapur engagement
    proof.seed_demo(conn, worker, eng_ids["Sarjapur site"])  # proof:
    from . import chain  # chain: fictional contractor chain + hiring terms (no ledger entries)
    chain.seed_demo(conn, worker, eng_ids["Sarjapur site"], today)
