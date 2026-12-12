"""sandbox: "Try it yourself". Every visitor gets a private, full copy of the demo diary (Ramesh: 12 days,
650 owed, 200 overdue, proof Strong, valid hash chain) that is deleted after 24 h.

Seeding is NOT duplicated: `seed.seed_diary` (which itself calls the proof and chain demo seeds) writes the
copy. Demo helpdesk cases are deliberately not created: cases belong to an org, so they would appear on the
founder's caseworker dashboard. Cleanup reuses `demo_reset._clear` + `identity.erase_worker` (every table).
Only rows with is_sandbox=1 and a Hisaab ID of the HS-S series are ever deleted. Doc: docs/dev/SANDBOX.md.
"""
import logging
import secrets
from datetime import date, datetime, timedelta, timezone
from typing import Optional

from . import db, demo_reset, identity, languages, seed
from .config import _get

log = logging.getLogger("hisaab.sandbox")

ID_PREFIX = "HS-S"
LOCK_KEY = 727277                   # advisory lock (Postgres): serialises sandbox creation / cap enforcement
NAMES = {   # "Ramesh (your copy)"; hi/en reviewed by us, the rest need native review (docs/dev/SANDBOX.md)
    "hi-IN": "रमेश (आपकी कॉपी)", "en-IN": "Ramesh (your copy)", "bn-IN": "রমেশ (আপনার কপি)",
    "od-IN": "ରମେଶ (ଆପଣଙ୍କ କପି)", "ta-IN": "ரமேஷ் (உங்கள் நகல்)", "te-IN": "రమేష్ (మీ కాపీ)",
    "kn-IN": "ರಮೇಶ್ (ನಿಮ್ಮ ನಕಲು)", "ml-IN": "രമേഷ് (നിങ്ങളുടെ പകർപ്പ്)", "mr-IN": "रमेश (तुमची प्रत)",
    "gu-IN": "રમેશ (તમારી નકલ)", "pa-IN": "ਰਮੇਸ਼ (ਤੁਹਾਡੀ ਕਾਪੀ)", "as-IN": "ৰমেশ (আপোনাৰ কপি)",
}
IST = timezone(timedelta(hours=5, minutes=30))


def _int(name: str, default: int) -> int:
    try:
        return max(0, int(_get(name, str(default))))
    except ValueError:
        return default


def max_live() -> int:
    return _int("SANDBOX_MAX", 500) or 500


def ttl_hours() -> int:
    return _int("SANDBOX_TTL_HOURS", 24) or 24


def rate_ip() -> int:
    return _int("SANDBOX_RATE_IP", 60)        # starts per hour per IP (0 = unlimited)


def _now() -> datetime:                        # tests monkeypatch this to move the clock
    return datetime.now(timezone.utc).replace(microsecond=0)


def is_sandbox(w: Optional[dict]) -> bool:
    return bool(w and w.get("is_sandbox"))


def _new_id(conn) -> str:
    for width in (4, 5, 6):
        for _ in range(40):
            hid = f"{ID_PREFIX}{secrets.randbelow(9 * 10 ** (width - 1)) + 10 ** (width - 1)}"
            if not conn.execute("SELECT 1 AS x FROM workers WHERE hisaab_id=?", (hid,)).fetchone():
                return hid
    raise RuntimeError("could not allocate a sandbox ID")


def new_pin() -> str:
    return f"{secrets.randbelow(10000):04d}"


def live_count(conn) -> int:
    return conn.execute("SELECT COUNT(*) AS n FROM workers WHERE is_sandbox=1").fetchone()["n"]


# ------------------------------------------------------------------ delete

def purge(conn, wid: int) -> bool:
    """Delete one sandbox worker and every row keyed to it. Refuses anything that is not a sandbox worker."""
    w = db.get_worker(conn, wid)
    if not w or not w.get("is_sandbox") or not str(w.get("hisaab_id") or "").startswith(ID_PREFIX) \
            or w.get("hisaab_id") == identity.DEMO_HISAAB_ID:
        return False
    with conn.transaction():
        conn.lock_worker(wid)
        demo_reset._clear(conn, wid)           # children first: the same list demo reset uses
    # the rest (consents, credentials, access_*, sarvam_usage, links ...): every table with a worker_id column
    identity.erase_worker(conn, wid)
    conn.execute("DELETE FROM audit_log WHERE worker_id=?", (wid,))
    conn.execute("DELETE FROM rate_limits WHERE bucket LIKE ?", (f"%:w:{wid}",))
    return True


def cleanup(conn, now: Optional[datetime] = None, make_room: int = 0) -> dict:
    """Delete sandbox workers older than the TTL; then, if more than SANDBOX_MAX - make_room remain,
    delete the oldest ones. Returns {"expired": n, "capped": n}."""
    now = now or _now()
    cutoff = (now - timedelta(hours=ttl_hours())).isoformat()
    out = {"expired": 0, "capped": 0}
    for r in conn.execute("SELECT id FROM workers WHERE is_sandbox=1 AND created_at<=? ORDER BY id",
                          (cutoff,)).fetchall():
        try:
            out["expired"] += 1 if purge(conn, r["id"]) else 0
        except Exception:
            log.exception("sandbox purge failed for %s", r["id"])
    over = live_count(conn) - (max_live() - make_room)
    if over > 0:
        for r in conn.execute("SELECT id FROM workers WHERE is_sandbox=1 ORDER BY created_at, id LIMIT ?",
                              (over,)).fetchall():
            try:
                out["capped"] += 1 if purge(conn, r["id"]) else 0
            except Exception:
                log.exception("sandbox purge failed for %s", r["id"])
    if out["expired"] or out["capped"]:
        log.info("sandbox cleanup: %s", out)
    return out


# ------------------------------------------------------------------ create

def create(conn, language: str, today: Optional[date] = None, now: Optional[datetime] = None) -> dict:
    """New sandbox worker = full copy of the demo diary. Returns {"worker", "pin"}."""
    language = language if language in languages.BY_CODE else "hi-IN"
    now = now or _now()
    today = today or now.astimezone(IST).date()
    pin = new_pin()
    h, s = identity.hash_pin(pin)              # scrypt outside the transaction
    cleanup(conn, now, make_room=1)
    with conn.transaction():
        if conn.dialect == "postgres":
            conn.execute(f"SELECT pg_advisory_xact_lock({LOCK_KEY})")
        hid = _new_id(conn)
        stamp = now.isoformat()
        wid = conn.insert("INSERT INTO workers (name, language, city, phone, created_at, hisaab_id, is_sandbox) "
                          "VALUES (?,?,?,?,?,?,1)",
                          (NAMES.get(language, NAMES["en-IN"]), language, "Bengaluru", None, stamp, hid))
        conn.insert("INSERT INTO worker_credentials (worker_id, pin_hash, salt, created_at, updated_at) "
                    "VALUES (?,?,?,?,?)", (wid, h, s, stamp, stamp))
        for p, v in (("voice_recordings", True), ("photos", True), ("location", False),
                     ("share_helpdesk", False), ("research", False)):
            identity.record_consent(conn, wid, p, v, language, "tap")
        worker = db.get_worker(conn, wid)
        seed.seed_diary(conn, worker, today)   # the same diary + proof + chain seeds as Ramesh
        identity.audit(conn, "system", None, wid, "sandbox_created", None)
    return {"worker": db.get_worker(conn, wid), "pin": pin}


# ------------------------------------------------------------------ quotas

def quota_cap(conn, worker_id: int, kind: str, base: int) -> int:
    """usage.preflight hook: sandbox workers get a lower STT / LLM daily quota (env)."""
    if kind not in ("stt", "chat"):
        return base
    r = conn.execute("SELECT is_sandbox FROM workers WHERE id=?", (worker_id,)).fetchone()
    if not r or not r["is_sandbox"]:
        return base
    cap = _int("SANDBOX_VOICE_TURNS_PER_DAY", 40) if kind == "stt" else _int("SANDBOX_CHAT_CALLS_PER_DAY", 60)
    return min(base, cap)
