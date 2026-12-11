"""Identity, consent, audit and deletion logic (no HTTP here; see routes/identity.py and auth.py).

Public helpers for other modules:
  has_consent(conn, worker_id, purpose) -> bool      latest consent record wins; no record = False
  audit(conn, actor_type, actor_id, worker_id, action, detail=None)
  purge_hooks.append(fn(conn, worker_id))             extra cleanup when a worker is purged
"""
import hashlib
import hmac
import logging
import secrets
from datetime import datetime, timedelta, timezone
from typing import List, Optional

from . import db
from .identity_notice import NOTICE
from . import languages  # lang: registry + fallback chain

log = logging.getLogger("hisaab.identity")

SESSION_DAYS = 30
MAX_FAILS = 5
LOCK_SECONDS = 300
ESCROW_DAYS = 30
NOTICE_VERSION = "2026-12-v1"
PURPOSES = ("voice_recordings", "photos", "location", "share_helpdesk", "research")
DEFAULT_CONSENT = {"voice_recordings": True, "photos": True, "location": False,
                   "share_helpdesk": False, "research": False}
DEMO_HISAAB_ID = "HS-1001"
DEMO_PIN = "1234"
DEMO_ORG_CODE = "DEMO"
DEMO_CASEWORKER_PIN = "2468"

purge_hooks: List = []


def now_iso(delta: Optional[timedelta] = None) -> str:
    t = datetime.now(timezone.utc).replace(microsecond=0)
    return (t + delta).isoformat() if delta else t.isoformat()


# ------------------------------------------------------------------ PIN hashing

def valid_pin(pin) -> bool:
    return isinstance(pin, str) and len(pin) == 4 and pin.isdigit()


def hash_pin(pin: str, salt: Optional[str] = None):
    salt = salt or secrets.token_hex(16)
    h = hashlib.scrypt(pin.encode(), salt=salt.encode(), n=2 ** 13, r=8, p=1, dklen=32)
    return h.hex(), salt


def check_pin(pin: str, pin_hash: str, salt: str) -> bool:
    if not valid_pin(pin) or not pin_hash:
        return False
    return hmac.compare_digest(hash_pin(pin, salt)[0], pin_hash)


# ------------------------------------------------------------------ lockout

def lock_remaining(conn, key: str) -> int:
    """Seconds left on a lockout for `key`, 0 when not locked."""
    row = conn.execute("SELECT locked_until FROM auth_lockouts WHERE lock_key=?", (key,)).fetchone()
    if not row or not row["locked_until"]:
        return 0
    left = (datetime.fromisoformat(row["locked_until"]) - datetime.now(timezone.utc)).total_seconds()
    return max(0, int(left) + (1 if left > 0 else 0))


def record_failure(conn, key: str) -> int:
    """Count a wrong attempt; returns attempts left (0 = now locked)."""
    row = conn.execute("SELECT id, failed_attempts FROM auth_lockouts WHERE lock_key=?", (key,)).fetchone()
    fails = (row["failed_attempts"] if row else 0) + 1
    locked = now_iso(timedelta(seconds=LOCK_SECONDS)) if fails >= MAX_FAILS else None
    if fails >= MAX_FAILS:
        fails = 0
    if row:
        conn.execute("UPDATE auth_lockouts SET failed_attempts=?, locked_until=? WHERE id=?",
                     (fails, locked, row["id"]))
    else:
        conn.insert("INSERT INTO auth_lockouts (lock_key, failed_attempts, locked_until) VALUES (?,?,?)",
                    (key, fails, locked))
    return 0 if locked else MAX_FAILS - fails


def clear_failures(conn, key: str) -> None:
    conn.execute("UPDATE auth_lockouts SET failed_attempts=0, locked_until=NULL WHERE lock_key=?", (key,))


# ------------------------------------------------------------------ sessions

def _th(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def create_session(conn, kind: str, subject_id: int) -> dict:
    token = secrets.token_urlsafe(32)
    exp = now_iso(timedelta(days=SESSION_DAYS))
    conn.insert("INSERT INTO sessions (token_hash, kind, subject_id, created_at, expires_at) "
                "VALUES (?,?,?,?,?)", (_th(token), kind, subject_id, now_iso(), exp))
    return {"token": token, "expires_at": exp}


def lookup_session(conn, token: str) -> Optional[dict]:
    row = conn.execute("SELECT * FROM sessions WHERE token_hash=?", (_th(token),)).fetchone()
    if not row or row["expires_at"] <= now_iso():
        return None
    return row


def revoke_token(conn, token: str) -> None:
    conn.execute("DELETE FROM sessions WHERE token_hash=?", (_th(token),))


def revoke_subject(conn, kind: str, subject_id: int) -> None:
    conn.execute("DELETE FROM sessions WHERE kind=? AND subject_id=?", (kind, subject_id))


# ------------------------------------------------------------------ workers

def new_hisaab_id(conn) -> str:
    for width in (4, 5, 6):
        lo, hi = 10 ** (width - 1), 10 ** width - 1
        for _ in range(40):
            hid = f"HS-{secrets.randbelow(hi - lo + 1) + lo}"
            if not conn.execute("SELECT 1 AS x FROM workers WHERE hisaab_id=?", (hid,)).fetchone():
                return hid
    raise RuntimeError("could not allocate a Hisaab ID")


def public_worker(w: dict) -> dict:
    return {k: w.get(k) for k in ("id", "name", "language", "city", "phone", "created_at", "hisaab_id")}


def worker_by_hisaab_id(conn, hisaab_id: str) -> Optional[dict]:
    hid = (hisaab_id or "").strip().upper()
    if hid.isdigit():
        hid = "HS-" + hid
    return conn.execute("SELECT * FROM workers WHERE hisaab_id=?", (hid,)).fetchone() if hid else None


def credentials(conn, worker_id: int) -> Optional[dict]:
    return conn.execute("SELECT * FROM worker_credentials WHERE worker_id=?", (worker_id,)).fetchone()


def create_worker(conn, name: str, language: str, city: str, phone: Optional[str], pin: str) -> dict:
    """New worker with a Hisaab ID + hashed PIN (no consents; caller records them)."""
    now = now_iso()
    wid = None
    for _ in range(5):
        hid = new_hisaab_id(conn)
        try:
            wid = conn.insert("INSERT INTO workers (name, language, city, phone, created_at, hisaab_id) "
                              "VALUES (?,?,?,?,?,?)", (name, language, city, phone, now, hid))
            break
        except Exception:  # unique-id race: pick another
            log.warning("hisaab id collision")
    if wid is None:
        raise RuntimeError("could not create worker")
    set_pin(conn, wid, pin)
    return db.get_worker(conn, wid)


def set_pin(conn, worker_id: int, pin: str) -> None:
    h, s = hash_pin(pin)
    now = now_iso()
    if credentials(conn, worker_id):
        conn.execute("UPDATE worker_credentials SET pin_hash=?, salt=?, updated_at=? WHERE worker_id=?",
                     (h, s, now, worker_id))
    else:
        conn.insert("INSERT INTO worker_credentials (worker_id, pin_hash, salt, created_at, updated_at) "
                    "VALUES (?,?,?,?,?)", (worker_id, h, s, now, now))


def is_demo_worker(conn, worker_id: int) -> bool:
    w = db.get_worker(conn, worker_id)
    return bool(w and w.get("hisaab_id") == DEMO_HISAAB_ID)


# ------------------------------------------------------------------ consent

def current_consents(conn, worker_id: int) -> dict:
    """{purpose: bool}; the latest record per purpose wins, no record = False."""
    out = {p: False for p in PURPOSES}
    for r in conn.execute("SELECT purpose, granted FROM consents WHERE worker_id=? ORDER BY id",
                          (worker_id,)).fetchall():
        if r["purpose"] in out:
            out[r["purpose"]] = bool(r["granted"])
    return out


def has_consent(conn, worker_id: int, purpose: str) -> bool:
    r = conn.execute("SELECT granted FROM consents WHERE worker_id=? AND purpose=? ORDER BY id DESC",
                     (worker_id, purpose)).fetchone()
    return bool(r and r["granted"])


def record_consent(conn, worker_id: int, purpose: str, granted: bool, language: Optional[str] = None,
                   method: str = "tap", notice_version: Optional[str] = None) -> int:
    if purpose not in PURPOSES:
        raise ValueError("unknown purpose")
    if method not in ("tap", "voice", "whatsapp"):  # whatsapp: consent given in the WhatsApp chat
        method = "tap"
    cid = conn.insert("INSERT INTO consents (worker_id, purpose, granted, notice_version, language, at, method) "
                      "VALUES (?,?,?,?,?,?,?)",
                      (worker_id, purpose, 1 if granted else 0, notice_version or NOTICE_VERSION,
                       language, now_iso(), method))
    if purpose == "share_helpdesk" and not granted:
        revoke_links(conn, worker_id)
    return cid


def consent_history(conn, worker_id: int) -> list:
    return conn.execute("SELECT id, purpose, granted, notice_version, language, at, method FROM consents "
                        "WHERE worker_id=? ORDER BY id DESC", (worker_id,)).fetchall()


# ------------------------------------------------------------------ audit

def audit(conn, actor_type: str, actor_id, worker_id, action: str, detail: Optional[str] = None,
          dedupe_seconds: int = 0) -> None:
    if dedupe_seconds:
        since = now_iso(timedelta(seconds=-dedupe_seconds))
        if conn.execute("SELECT 1 AS x FROM audit_log WHERE actor_type=? AND actor_id=? AND worker_id=? "
                        "AND action=? AND detail=? AND at>=?",
                        (actor_type, actor_id, worker_id, action, detail, since)).fetchone():
            return
    conn.insert("INSERT INTO audit_log (actor_type, actor_id, worker_id, action, detail, at) "
                "VALUES (?,?,?,?,?,?)", (actor_type, actor_id, worker_id, action, detail, now_iso()))


def access_log(conn, worker_id: int, limit: int = 100) -> list:
    """Worker-facing 'who viewed my record'. Duress flags are never shown here."""
    rows = conn.execute("SELECT id, actor_type, actor_id, action, detail, at FROM audit_log "
                        "WHERE worker_id=? AND actor_type<>'worker' AND action<>'duress_login' "
                        "ORDER BY id DESC", (worker_id,)).fetchall()
    out = []
    for r in rows[:limit]:
        who = None
        if r["actor_type"] == "caseworker" and r["actor_id"]:
            who = conn.execute("SELECT c.name AS name, o.name AS org_name FROM caseworkers c "
                               "JOIN orgs o ON o.id=c.org_id WHERE c.id=?", (r["actor_id"],)).fetchone()
        out.append({**r, "actor_name": who["name"] if who else None,
                    "org_name": who["org_name"] if who else None})
    return out


# ------------------------------------------------------------------ helpdesk links (casework agent's table)

def links_table_exists(conn) -> bool:
    # catalog lookup, not a failing SELECT: an error would abort a Postgres transaction
    if conn.dialect == "sqlite":
        q = "SELECT 1 AS x FROM sqlite_master WHERE type='table' AND name='worker_org_links'"
    else:
        q = "SELECT 1 AS x FROM information_schema.tables WHERE table_schema='public' AND table_name='worker_org_links'"
    return bool(conn.execute(q).fetchone())


def org_link_key(cw: dict) -> str:
    """worker_org_links.org_id holds the org's lower-case code (e.g. 'demo'), shared with casework."""
    return str(cw.get("org") or cw.get("org_code") or cw.get("org_id") or "").strip().lower()


def caseworker_can_access(conn, cw: dict, worker_id: int) -> bool:
    """A caseworker may read a worker only through an active, consented link between the
    worker and the caseworker's org. If the casework table is absent, only the demo worker.
    Adjust here after merging if the link table differs."""
    w = db.get_worker(conn, worker_id)
    if not w or w.get("deletion_requested_at") or w.get("hidden"):
        return False
    if links_table_exists(conn):
        return bool(conn.execute(
            "SELECT 1 AS x FROM worker_org_links WHERE worker_id=? AND org_id=? "
            "AND consented_at IS NOT NULL AND revoked_at IS NULL",
            (worker_id, org_link_key(cw))).fetchone())
    return is_demo_worker(conn, worker_id)


def revoke_links(conn, worker_id: int) -> None:
    if links_table_exists(conn):
        conn.execute("UPDATE worker_org_links SET revoked_at=? WHERE worker_id=? AND revoked_at IS NULL",
                     (now_iso(), worker_id))


def linked_worker_ids(conn, cw: dict) -> list:
    if links_table_exists(conn):
        rows = conn.execute("SELECT worker_id FROM worker_org_links WHERE org_id=? AND consented_at IS NOT NULL "
                            "AND revoked_at IS NULL", (org_link_key(cw),)).fetchall()
        return [r["worker_id"] for r in rows]
    d = worker_by_hisaab_id(conn, DEMO_HISAAB_ID)
    return [d["id"]] if d else []


# ------------------------------------------------------------------ caseworkers

def caseworker_dict(conn, cw_id: int) -> Optional[dict]:
    r = conn.execute("SELECT c.id AS id, c.org_id AS org_id, c.name AS name, c.is_admin AS is_admin, "
                     "o.name AS org_name, o.code AS org FROM caseworkers c JOIN orgs o ON o.id=c.org_id "
                     "WHERE c.id=?", (cw_id,)).fetchone()
    if r:
        r["is_admin"] = bool(r["is_admin"])
        r["org_code"] = r["org"]
        r["org"] = r["org"].lower()   # slug, as in the contract's placeholder ({"org": "demo"})
    return r


def demo_caseworker(conn) -> dict:
    org = conn.execute("SELECT id FROM orgs WHERE code=?", (DEMO_ORG_CODE,)).fetchone()
    if org:
        r = conn.execute("SELECT id FROM caseworkers WHERE org_id=? ORDER BY id", (org["id"],)).fetchone()
        if r:
            return caseworker_dict(conn, r["id"])
    return {"id": 0, "org_id": 0, "org": "demo", "org_code": "DEMO", "name": "Demo Caseworker",
            "org_name": "Demo Helpdesk", "is_admin": True}


# ------------------------------------------------------------------ deletion escrow

def request_deletion(conn, worker_id: int) -> None:
    conn.execute("UPDATE workers SET deletion_requested_at=? WHERE id=?", (now_iso(), worker_id))
    revoke_subject(conn, "worker", worker_id)
    cr = credentials(conn, worker_id)
    if cr and cr.get("decoy_worker_id"):
        revoke_subject(conn, "worker", cr["decoy_worker_id"])


def cancel_deletion(conn, worker_id: int) -> None:
    conn.execute("UPDATE workers SET deletion_requested_at=NULL WHERE id=?", (worker_id,))


def _worker_tables(conn) -> list:
    if conn.dialect == "sqlite":
        rows = conn.execute("SELECT DISTINCT m.name AS t FROM sqlite_master m, pragma_table_info(m.name) p "
                            "WHERE m.type='table' AND p.name='worker_id'").fetchall()
    else:
        rows = conn.execute("SELECT DISTINCT table_name AS t FROM information_schema.columns "
                            "WHERE table_schema='public' AND column_name='worker_id'").fetchall()
    return [r["t"] for r in rows if r["t"] not in ("audit_log", "workers")]


def erase_worker(conn, worker_id: int) -> None:
    """Permanently delete one worker and everything keyed to worker_id."""
    for fn in list(purge_hooks):
        try:
            fn(conn, worker_id)
        except Exception:
            log.exception("purge hook failed")
    pending = _worker_tables(conn)
    for _ in range(4):  # retry passes: foreign keys may force a child-first order
        left = []
        for t in pending:
            try:
                conn.execute(f"DELETE FROM {t} WHERE worker_id=?", (worker_id,))
            except Exception:
                left.append(t)
        pending = left
        if not pending:
            break
    revoke_subject(conn, "worker", worker_id)
    conn.execute("DELETE FROM workers WHERE id=?", (worker_id,))


def purge_due(conn, days: int = ESCROW_DAYS) -> list:
    """Erase workers whose deletion request is older than `days`. Returns the purged ids."""
    cutoff = now_iso(timedelta(days=-days))
    rows = conn.execute("SELECT id FROM workers WHERE deletion_requested_at IS NOT NULL "
                        "AND deletion_requested_at<=?", (cutoff,)).fetchall()
    purged = []
    for r in rows:
        wid = r["id"]
        cr = credentials(conn, wid)
        decoy = cr["decoy_worker_id"] if cr else None
        erase_worker(conn, wid)
        if decoy:
            erase_worker(conn, decoy)
        audit(conn, "system", None, wid, "purged", "30-day escrow elapsed")
        purged.append(wid)
    conn.execute("DELETE FROM sessions WHERE expires_at<=?", (now_iso(),))
    return purged


# ------------------------------------------------------------------ demo seed

def seed_identity() -> None:
    """Demo helpdesk org + caseworker, and Hisaab ID/PIN for the seeded demo worker."""
    with db.get_conn() as conn:
        org = conn.execute("SELECT id FROM orgs WHERE code=?", (DEMO_ORG_CODE,)).fetchone()
        org_id = org["id"] if org else conn.insert("INSERT INTO orgs (code, name) VALUES (?,?)",
                                                   (DEMO_ORG_CODE, "Demo Helpdesk"))
        if not conn.execute("SELECT 1 AS x FROM caseworkers WHERE org_id=?", (org_id,)).fetchone():
            h, s = hash_pin(DEMO_CASEWORKER_PIN)
            conn.insert("INSERT INTO caseworkers (org_id, name, pin_hash, salt, is_admin, created_at) "
                        "VALUES (?,?,?,?,?,?)", (org_id, "Demo Caseworker", h, s, 1, now_iso()))
        w = conn.execute("SELECT * FROM workers WHERE name=? AND hisaab_id IS NULL ORDER BY id",
                         ("Ramesh Kumar",)).fetchone()
        if w and not worker_by_hisaab_id(conn, DEMO_HISAAB_ID):
            conn.execute("UPDATE workers SET hisaab_id=? WHERE id=?", (DEMO_HISAAB_ID, w["id"]))
            set_pin(conn, w["id"], DEMO_PIN)
            for p, v in (("voice_recordings", True), ("photos", True), ("location", False),
                         ("share_helpdesk", True), ("research", False)):
                record_consent(conn, w["id"], p, v, "hi-IN", "tap")
        d = worker_by_hisaab_id(conn, DEMO_HISAAB_ID)
        if d and links_table_exists(conn):
            try:
                demo_key = DEMO_ORG_CODE.lower()   # same key casework uses ('demo')
                if not conn.execute("SELECT 1 AS x FROM worker_org_links WHERE worker_id=? AND org_id=?",
                                    (d["id"], demo_key)).fetchone():
                    conn.insert("INSERT INTO worker_org_links (worker_id, org_id, consented_at) VALUES (?,?,?)",
                                (d["id"], demo_key, now_iso()))
            except Exception:
                log.warning("could not seed demo helpdesk link", exc_info=True)


# ------------------------------------------------------------------ privacy notice (spoken + shown)

def notice_text(lang: str) -> str:
    n = languages.pick(NOTICE, lang, NOTICE["en-IN"])  # lang:
    return " ".join([n["intro"]] + [n["items"][p] for p in PURPOSES] + [n["withdraw"]])


def notice_payload() -> dict:
    return {"version": NOTICE_VERSION, "purposes": list(PURPOSES), "defaults": DEFAULT_CONSENT,
            "languages": {**NOTICE, **{c: languages.pick(NOTICE, c, NOTICE["en-IN"]) for c in languages.NEW_CODES}}}  # lang: +mr, gu, pa, as
