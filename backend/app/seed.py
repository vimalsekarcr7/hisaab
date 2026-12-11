"""Seed a demo worker with 12 work days over the last two weeks (hash-chained)."""
from datetime import date, datetime, timedelta, timezone

from . import db, ledger

# (hours, paid, pending, advance, site) per work day, oldest first.
# Days 0-5 = week 1 (mostly fair); days 6-11 = week 2 (underpaid, pending, advance, overtime).
PLAN = [
    (8, 700, 0, 0, "Whitefield site"), (8, 700, 0, 0, "Whitefield site"),
    (9, 850, 0, 0, "Whitefield site"), (8, 600, 150, 0, "Whitefield site"),
    (8, 700, 0, 0, "Whitefield site"), (8, 650, 50, 0, "Whitefield site"),
    (8, 500, 100, 0, "Sarjapur site"), (8, 450, 150, 1000, "Sarjapur site"),
    (11, 600, 300, 0, "Sarjapur site"),   # 11-hour overtime day, paid far too little
    (8, 650, 0, 0, "Sarjapur site"), (8, 400, 200, 0, "Sarjapur site"),
    (9, 500, 200, 0, "Sarjapur site"),
]


def seed_demo(today: date = None) -> None:
    today = today or date.today()
    with db.get_conn() as conn:
        if db.worker_count(conn):
            return
        now = datetime.now(timezone.utc).replace(microsecond=0).isoformat()
        new_id = conn.insert("INSERT INTO workers (name, language, city, phone, created_at) "
                             "VALUES (?,?,?,?,?)", ("Ramesh Kumar", "hi-IN", "Bengaluru", None, now))
        worker = db.get_worker(conn, new_id)
        # 14-day window ending yesterday; Sundays are rest days -> exactly 12 work days
        days = [today - timedelta(days=n) for n in range(14, 0, -1)]
        days = [d for d in days if d.weekday() != 6]
        days = days[-len(PLAN):] if len(days) >= len(PLAN) else days
        for d, (hours, paid, pending, advance, site) in zip(days, PLAN):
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
                "transcript": transcript, "language": "hi-IN",
            }, created_at=datetime.combine(d, datetime.min.time(), timezone.utc)
                .replace(hour=14, minute=30).isoformat())
        try:  # casework demo: link to the demo helpdesk (code DEMO) with two cases
            from . import casework
            casework.seed_demo(conn, worker)
        except Exception:
            import logging
            logging.getLogger("hisaab").exception("casework demo seed failed")
