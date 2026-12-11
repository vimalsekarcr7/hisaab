"""One-tap demo reset for rehearsals. Resets ONLY the demo worker (Hisaab ID HS-1001, Ramesh) to
the 12-day demo diary a fresh boot produces. Real workers are never touched: every statement
below is scoped to the demo worker's id."""
import logging
from datetime import date

from fastapi import HTTPException

from . import casework, db, identity, ledger, seed, usage  # hardening: +usage

log = logging.getLogger("hisaab")

LOCK_KEY = 727275          # same advisory lock as the boot seed
# tables holding the demo worker's own rows (children are cleared first, see _clear)
_BY_WORKER = ("injuries", "welfare_work_types", "welfare_regs", "wreg_reminders",  # welfare-reg:
               "witnesses", "gang_members", "worker_flags",
              "casework_access_log", "wa_reminders", "wa_link_codes", "wa_setpin_links",
              "engagements", "evidence", "cases", "agent_sessions", "entries",
              "case_updates", "claim_wa_queue", "case_handovers", "safety_notes",  # claim:
              "chain_links", "hiring_terms", "chain_signals",  # chain:
              "hearing_reminders",  # fix5:
              "checkins", "daily_prefs", "ration_checklist",  # daily:
              "demand_letters", "settle_links", "settle_acks",  # settle: no demo letter/link is seeded; this clears a live demo
              "home_family", "home_family_codes", "home_family_wa", "home_summaries", "home_callbacks")  # home:


def _clear(conn, wid: int) -> None:
    """Delete the demo worker's dependent rows (children before parents).
    Kept: worker row, Hisaab ID, PIN credentials, consents, audit log, worker_org_links,
    WhatsApp number links, auth sessions and the global anchors table."""
    sub = {
        "evidence_custody": "evidence_id IN (SELECT id FROM evidence WHERE worker_id=?)",
        "entry_members": "entry_id IN (SELECT id FROM entries WHERE worker_id=?)",
        "case_notes": "case_id IN (SELECT id FROM cases WHERE worker_id=?)",
        "case_events": "case_id IN (SELECT id FROM cases WHERE worker_id=?)",
        "agent_turns": "session_id IN (SELECT id FROM agent_sessions WHERE worker_id=?)",
    }
    for table, cond in sub.items():
        conn.execute(f"DELETE FROM {table} WHERE {cond}", (wid,))
    # WhatsApp conversation state points at the agent session being deleted: detach it, keep the number link
    conn.execute("UPDATE wa_sessions SET agent_session_id=NULL WHERE agent_session_id IN "
                 "(SELECT id FROM agent_sessions WHERE worker_id=?)", (wid,))
    for table in _BY_WORKER:
        conn.execute(f"DELETE FROM {table} WHERE worker_id=?", (wid,))


def demo_summary(conn, worker: dict) -> dict:
    s = ledger.summary(conn, worker)
    wid = worker["id"]
    n = lambda t: conn.execute(f"SELECT COUNT(*) AS n FROM {t} WHERE worker_id=?", (wid,)).fetchone()["n"]
    return {"worker": worker["name"], "hisaab_id": identity.DEMO_HISAAB_ID, "entries": n("entries"),
            "engagements": n("engagements"), "balance": s["net_owed"], "cases": n("cases"),
            "chain_valid": s["chain_valid"]}


def demo_reset(conn, today: date = None, actor_id=None) -> dict:
    """Wipe and re-create the demo worker's diary and cases in one transaction."""
    today = today or date.today()
    with conn.transaction():
        if conn.dialect == "postgres":
            conn.execute(f"SELECT pg_advisory_xact_lock({LOCK_KEY})")
        w = identity.worker_by_hisaab_id(conn, identity.DEMO_HISAAB_ID)
        if not w:
            raise HTTPException(404, "demo worker not found")
        conn.lock_worker(w["id"])
        _clear(conn, w["id"])
        usage.reset_worker_today(conn, w["id"])   # hardening: demo worker's voice counters for today
        from . import home  # home: the family-summary consent is switched off again (consents are kept, not deleted)
        home.set_consent(conn, w, False, method="tap")  # home:
        # same profile a fresh boot has
        conn.execute("UPDATE workers SET language=?, city=? WHERE id=?", ("hi-IN", "Bengaluru", w["id"]))
        w = db.get_worker(conn, w["id"])
        seed.seed_diary(conn, w, today)
        casework.seed_demo(conn, w)   # relinks to the demo helpdesk if the link was revoked
        out = demo_summary(conn, w)
        identity.audit(conn, "caseworker", actor_id, w["id"], "demo_reset", "demo data reset")
    log.warning("demo data reset for worker %s (%s)", w["id"], identity.DEMO_HISAAB_ID)
    return out
