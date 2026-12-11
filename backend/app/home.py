"""home: (1) monthly summary to the family back home, (2) "call me back" requests to a linked helpdesk.
The full-record export is in home_export.py. HTTP is routes/home.py, texts home_text.py, doc docs/dev/HOME.md.

Family summary
  Needs an explicit, revocable consent (consents.purpose 'family_summary', off by default) and one family
  contact (a nominee or a name + relation + phone). The text holds days worked, money received, money still
  pending and the overdue part. Nothing else: no contractor names unless the worker turned that on.
  Default delivery: the worker taps send and her own WhatsApp opens with the text filled in (wa.me).
  FAMILY_SUMMARY_BOT=1 (default off) lets the Hisaab bot send it to a family number that messaged the bot
  first and was linked with a one-time code: free text only inside Meta's 24 h window, never in quiet hours
  (20:00 to 08:00 IST), at most one per worker per day, otherwise queued until the number writes again.

Callback
  "Call me back" creates a request for a helpdesk the worker is linked to (consented, not revoked). The
  helpdesk sees it in a queue with a prepared case summary. Without a link the worker gets guidance and the
  verified helplines already in the claim directory; no number is ever made up here.
"""
import logging
import os
import re
import secrets
from datetime import date, datetime, timedelta, timezone
from typing import Optional
from urllib.parse import quote

from fastapi import HTTPException

from . import access, agent_tools, balance, casework, claim, db, identity, ledger
from . import home_text as ht

log = logging.getLogger("hisaab.home")

CONSENT = "family_summary"
IST = timezone(timedelta(hours=5, minutes=30))
QUIET_FROM, QUIET_TO = 20, 8             # IST: no proactive WhatsApp from 20:00 to 08:00
WINDOW = timedelta(hours=24)             # Meta customer service window
FAMILY_CODE_TTL = timedelta(minutes=30)
BOT_PER_DAY = 1                          # bot summaries per worker per IST day
MAX_PER_RUN = 100
WINDOWS = ("now", "morning", "evening")
REASONS = ("wages", "injury", "safety", "other")
CB_PER_DAY = 5
FAMILY_STOP = {"stop", "रोको", "बंद", "बंद करो", "band", "band karo"}
FAMILY_RE = re.compile(r"^family\s*([\d\s]{6,9})$")


# ------------------------------------------------------------------ small helpers

def now_utc() -> datetime:
    return datetime.now(timezone.utc).replace(microsecond=0)


def now_iso() -> str:
    return now_utc().isoformat()


def ist_now() -> datetime:
    return datetime.now(IST)


def bot_flag() -> bool:
    return os.environ.get("FAMILY_SUMMARY_BOT", "0").strip().lower() in ("1", "true", "yes", "on")


def bot_enabled() -> bool:
    """The bot path needs the flag AND a configured WhatsApp channel."""
    from . import whatsapp
    return bot_flag() and whatsapp.enabled()


def month_key(d: date) -> str:
    return f"{d.year:04d}-{d.month:02d}"


def prev_month(d: date) -> str:
    first = d.replace(day=1)
    return month_key(first - timedelta(days=1))


def valid_month(m: Optional[str]) -> str:
    if not m:
        return month_key(ist_now().date())
    if not re.match(r"^\d{4}-(0[1-9]|1[0-2])$", m):
        raise HTTPException(422, "month must be YYYY-MM")
    return m


def month_label(month: str, lang: str) -> str:
    from . import i18n, languages
    y, m = int(month[:4]), int(month[5:7])
    return f"{languages.pick(i18n.MONTHS, lang, i18n.MONTHS['en'])[m - 1]} {y}"


def money(n) -> str:
    return f"{int(round(float(n or 0))):,}"


def _is_discreet(conn, worker_id: int) -> bool:
    cr = identity.credentials(conn, worker_id)
    return bool(cr and cr.get("discreet"))


def _audit(conn, worker_id: int, action: str, detail: Optional[str] = None, actor="worker", actor_id=None) -> None:
    identity.audit(conn, actor, worker_id if actor == "worker" else actor_id, worker_id, action, detail)


# ------------------------------------------------------------------ consent

def has_consent(conn, worker_id: int) -> bool:
    return identity.has_consent(conn, worker_id, CONSENT)


def set_consent(conn, worker: dict, granted: bool, language: Optional[str] = None, method: str = "tap") -> bool:
    """Append a consent record (like identity.record_consent, whose purpose list is fixed). Idempotent."""
    wid = worker["id"]
    if has_consent(conn, wid) == bool(granted):
        return bool(granted)
    with conn.transaction():
        conn.insert("INSERT INTO consents (worker_id, purpose, granted, notice_version, language, at, method) "
                    "VALUES (?,?,?,?,?,?,?)",
                    (wid, CONSENT, 1 if granted else 0, identity.NOTICE_VERSION, language or worker.get("language"),
                     identity.now_iso(), method if method in ("tap", "voice", "whatsapp") else "tap"))
        _audit(conn, wid, "consent_change", f"{CONSENT}={'on' if granted else 'off'} via {method}")
        if not granted:   # revoked: nothing waits to be sent and the family number is unlinked
            conn.execute("DELETE FROM home_summaries WHERE worker_id=? AND status='queued'", (wid,))
            conn.execute("UPDATE home_family_wa SET active=0 WHERE worker_id=? AND active=1", (wid,))
            conn.execute("UPDATE home_family_codes SET used_at=? WHERE worker_id=? AND used_at IS NULL",
                         (now_iso(), wid))
    return bool(granted)


# ------------------------------------------------------------------ family contact

def get_contact(conn, worker_id: int) -> Optional[dict]:
    r = conn.execute("SELECT * FROM home_family WHERE worker_id=? AND removed_at IS NULL ORDER BY id DESC",
                     (worker_id,)).fetchone()
    if not r:
        return None
    r["include_contractor"] = bool(r["include_contractor"])
    return r


def set_contact(conn, worker: dict, nominee_id: Optional[int] = None, name: Optional[str] = None,
                relation: Optional[str] = None, phone: Optional[str] = None,
                include_contractor: Optional[bool] = None) -> dict:
    wid = worker["id"]
    if nominee_id:
        nom = next((n for n in access.list_nominees(conn, wid) if n["id"] == nominee_id), None)
        if not nom:
            raise HTTPException(404, "nominee not found")
        name, relation, phone = nom["name"], nom["relation"], nom.get("phone")
    name, relation = (name or "").strip()[:80], (relation or "").strip()[:40]
    if not name or not relation:
        raise HTTPException(422, "a family contact needs a name and a relation")
    phone = access.normalize_phone(phone) if phone else None
    prev = get_contact(conn, wid)
    inc = bool(include_contractor) if include_contractor is not None else bool(prev and prev["include_contractor"])
    with conn.transaction():
        if prev:
            conn.execute("UPDATE home_family SET removed_at=? WHERE worker_id=? AND removed_at IS NULL", (now_iso(), wid))
            if (prev.get("phone") or None) != (phone or None):   # a different person: the old bot link is void
                conn.execute("UPDATE home_family_wa SET active=0 WHERE worker_id=? AND active=1", (wid,))
        conn.insert("INSERT INTO home_family (worker_id, nominee_id, name, relation, phone, include_contractor, created_at) "
                    "VALUES (?,?,?,?,?,?,?)", (wid, nominee_id, name, relation, phone, 1 if inc else 0, now_iso()))
        _audit(conn, wid, "family_contact_set", relation)
    return get_contact(conn, wid)


def remove_contact(conn, worker_id: int) -> None:
    with conn.transaction():
        conn.execute("UPDATE home_family SET removed_at=? WHERE worker_id=? AND removed_at IS NULL", (now_iso(), worker_id))
        conn.execute("UPDATE home_family_wa SET active=0 WHERE worker_id=? AND active=1", (worker_id,))
        conn.execute("DELETE FROM home_summaries WHERE worker_id=? AND status='queued'", (worker_id,))
        _audit(conn, worker_id, "family_contact_removed")


# ------------------------------------------------------------------ the numbers (always from the ledger)

def numbers(conn, worker: dict, month: str) -> dict:
    """days / received for the month (by work date). pending is what the Home screen shows as owed (net of
    advances and deductions), overdue the part of it already past its legal due date; both are as of today."""
    entries = ledger.list_entries(conn, worker["id"], newest_first=False)
    mine = [e for e in entries if (e.get("work_date") or "")[:7] == month]
    days = len({e["work_date"] for e in mine if ledger._is_work_day(e)})
    received = round(sum(balance.f(e.get("amount_paid")) for e in mine), 2)
    s = ledger.summary(conn, worker)
    who = sorted(({"label": it["label"], "amount": it["balance"]["gross_pending"]} for it in s["engagements"]
                  if it["balance"]["gross_pending"] > 0), key=lambda x: -x["amount"])
    return {"month": month, "days": days, "received": received, "pending": round(max(0.0, s["net_owed"] or 0), 2),
            "overdue": round(s["overdue"]["amount"] or 0, 2), "owed_by": who}


def build_text(worker: dict, nums: dict, lang: Optional[str] = None, with_contractor: bool = False) -> str:
    lang = lang or worker["language"]
    n = lambda k, **kw: ht.tx(k, lang, **kw)    # noqa: E731
    lines = [n("fs_head", name=worker["name"], month=month_label(nums["month"], lang)),
             n("fs_days", n=nums["days"]), n("fs_recv", n=money(nums["received"])),
             n("fs_pend", n=money(nums["pending"]))]
    if nums["overdue"] > 0:
        lines.append(n("fs_over", n=money(nums["overdue"])))
    if with_contractor and nums["owed_by"]:
        lines.append(n("fs_by", who=", ".join(f"{w['label']} ₹{money(w['amount'])}" for w in nums["owed_by"][:2])))
    lines.append(n("fs_foot"))
    return "\n".join(lines)


def wa_me_url(phone: Optional[str], text: str) -> str:
    d = "".join(c for c in (phone or "") if c.isdigit())
    if len(d) == 10:
        d = "91" + d
    return f"https://wa.me/{d}?text={quote(text)}" if d else f"https://wa.me/?text={quote(text)}"


def _need_ready(conn, worker: dict) -> dict:
    """The contact once consent is on; raises 403 consent_required / 409 no_contact otherwise."""
    if not has_consent(conn, worker["id"]):
        raise HTTPException(403, {"error": "consent_required",
                                  "message": "Allow sending the monthly summary to your family first."})
    c = get_contact(conn, worker["id"])
    if not c:
        raise HTTPException(409, {"error": "no_contact", "message": "Choose who in your family gets the summary."})
    return c


def preview(conn, worker: dict, month: Optional[str] = None, lang: Optional[str] = None) -> dict:
    month = valid_month(month)
    c = _need_ready(conn, worker)
    nums = numbers(conn, worker, month)
    text = build_text(worker, nums, lang, c["include_contractor"])
    return {"month": month, "numbers": nums, "text": text, "recipient": {"name": c["name"], "relation": c["relation"],
            "has_phone": bool(c.get("phone"))}, "wa_url": wa_me_url(c.get("phone"), text),
            "with_contractor": c["include_contractor"], "bot": bot_status(conn, worker["id"])}


def record_summary(conn, worker: dict, month: str, channel: str, status: str, text: str, nums: dict,
                   contact: dict, wa_id: Optional[str] = None, with_contractor: bool = False,
                   at: Optional[datetime] = None) -> int:
    stamp = (at or now_utc()).isoformat()
    sent_at = stamp if status in ("shared", "sent") else None
    return conn.insert(
        "INSERT INTO home_summaries (worker_id, month, channel, status, recipient, wa_id, days, received, pending, "
        "overdue, with_contractor, text, created_at, sent_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
        (worker["id"], month, channel, status, f"{contact['name']} ({contact['relation']})", wa_id, nums["days"],
         nums["received"], nums["pending"], nums["overdue"], 1 if with_contractor else 0, text, stamp, sent_at))


def share(conn, worker: dict, month: Optional[str] = None, lang: Optional[str] = None) -> dict:
    """The worker tapped "send from my WhatsApp": record it and return the wa.me link."""
    p = preview(conn, worker, month, lang)
    c = get_contact(conn, worker["id"])
    with conn.transaction():
        sid = record_summary(conn, worker, p["month"], "share", "shared", p["text"], p["numbers"], c,
                             with_contractor=p["with_contractor"])
        _audit(conn, worker["id"], "family_summary_shared", f"{p['month']} to {c['relation']}")
    return {**p, "id": sid}


def history(conn, worker_id: int, limit: int = 12) -> list:
    rows = conn.execute("SELECT id, month, channel, status, recipient, days, received, pending, overdue, "
                        "with_contractor, created_at, sent_at FROM home_summaries WHERE worker_id=? "
                        "ORDER BY id DESC", (worker_id,)).fetchall()
    return rows[:limit]


def due_month(conn, worker_id: int) -> Optional[str]:
    """In the first week of a month: last month, if consent is on and it was not sent yet (app banner)."""
    t = ist_now().date()
    if t.day > 7 or not has_consent(conn, worker_id) or not get_contact(conn, worker_id):
        return None
    m = prev_month(t)
    done = conn.execute("SELECT 1 AS x FROM home_summaries WHERE worker_id=? AND month=? AND status IN "
                        "('shared','sent','queued')", (worker_id, m)).fetchone()
    return None if done else m


def overview(conn, worker: dict) -> dict:
    wid = worker["id"]
    return {"consent": has_consent(conn, wid), "contact": get_contact(conn, wid),
            "nominees": access.list_nominees(conn, wid), "history": history(conn, wid),
            "due_month": due_month(conn, wid), "bot": bot_status(conn, wid),
            "month": month_key(ist_now().date()), "language": worker["language"]}


# ------------------------------------------------------------------ bot path (FAMILY_SUMMARY_BOT)

def bot_status(conn, worker_id: int) -> dict:
    linked = conn.execute("SELECT wa_id FROM home_family_wa WHERE worker_id=? AND active=1", (worker_id,)).fetchall()
    return {"enabled": bot_enabled(), "linked": bool(linked), "numbers": [_mask(r["wa_id"]) for r in linked]}


def _mask(wa_id: str) -> str:
    from . import whatsapp
    return whatsapp.mask(wa_id)


def _quiet(now_ist: datetime) -> bool:
    return now_ist.hour >= QUIET_FROM or now_ist.hour < QUIET_TO


def _in_window(last_inbound: Optional[str], now: datetime) -> bool:
    try:
        return bool(last_inbound) and now - datetime.fromisoformat(last_inbound) < WINDOW
    except ValueError:
        return False


def create_family_code(conn, worker: dict) -> dict:
    if not bot_enabled():
        raise HTTPException(409, {"error": "bot_disabled", "message": "Sending from Hisaab is not switched on."})
    _need_ready(conn, worker)
    from . import whatsapp
    conn.execute("UPDATE home_family_codes SET used_at=? WHERE worker_id=? AND used_at IS NULL", (now_iso(), worker["id"]))
    code = f"{secrets.randbelow(10 ** 6):06d}"
    conn.insert("INSERT INTO home_family_codes (worker_id, code_hash, created_at, expires_at) VALUES (?,?,?,?)",
                (worker["id"], whatsapp._code_hash("family:" + code), now_iso(), (now_utc() + FAMILY_CODE_TTL).isoformat()))
    out = {"code": code, "expires_in": int(FAMILY_CODE_TTL.total_seconds()), "bot_number": whatsapp.bot_number() or None}
    if out["bot_number"]:
        out["wa_me"] = f"https://wa.me/{out['bot_number']}?text=FAMILY%20{code}"
    return out


def unlink_family_wa(conn, worker_id: int) -> int:
    n = conn.execute("UPDATE home_family_wa SET active=0 WHERE worker_id=? AND active=1", (worker_id,)).rowcount
    conn.execute("DELETE FROM home_summaries WHERE worker_id=? AND status='queued'", (worker_id,))
    _audit(conn, worker_id, "family_bot_unlinked")
    return n


def _sent_today(conn, worker_id: int, now_ist: datetime) -> int:
    start = now_ist.replace(hour=0, minute=0, second=0, microsecond=0).astimezone(timezone.utc).isoformat()
    return conn.execute("SELECT COUNT(*) AS n FROM home_summaries WHERE worker_id=? AND channel='bot' AND "
                        "status='sent' AND sent_at>=?", (worker_id, start)).fetchone()["n"]


def send_bot(conn, worker: dict, month: Optional[str] = None, now: Optional[datetime] = None,
             lang: Optional[str] = None) -> dict:
    """Send (or queue) the summary to the linked family number. Returns {"status": ...}:
    sent | queued | duplicate | capped | not_linked | disabled | failed. `now` is for tests."""
    from . import whatsapp
    if not bot_enabled():
        return {"status": "disabled"}
    month = valid_month(month)
    c = _need_ready(conn, worker)
    link = conn.execute("SELECT * FROM home_family_wa WHERE worker_id=? AND active=1 ORDER BY id DESC",
                        (worker["id"],)).fetchone()
    if not link:
        return {"status": "not_linked"}
    now = now or whatsapp.now_dt()
    now_ist = now.astimezone(IST)
    if conn.execute("SELECT 1 AS x FROM home_summaries WHERE worker_id=? AND month=? AND channel='bot' AND status IN "
                    "('sent','queued')", (worker["id"], month)).fetchone():
        return {"status": "duplicate"}
    if _sent_today(conn, worker["id"], now_ist) >= BOT_PER_DAY:
        return {"status": "capped"}
    nums = numbers(conn, worker, month)
    text = build_text(worker, nums, lang or link["language"], c["include_contractor"])
    if _in_window(link["last_inbound_at"], now) and not _quiet(now_ist):
        ok = whatsapp.send_text(link["wa_id"], text)
        sid = record_summary(conn, worker, month, "bot", "sent" if ok else "failed", text, nums, c, link["wa_id"],
                             c["include_contractor"], now)
        if ok:
            _audit(conn, worker["id"], "family_summary_bot_sent", f"{month} to {c['relation']}")
        return {"status": "sent" if ok else "failed", "id": sid}
    why = "quiet" if _in_window(link["last_inbound_at"], now) else "window"
    sid = record_summary(conn, worker, month, "bot", "queued", text, nums, c, link["wa_id"], c["include_contractor"], now)
    _audit(conn, worker["id"], "family_summary_bot_queued", f"{month} ({why})")
    return {"status": "queued", "reason": why, "id": sid}


def flush_queue(conn, wa_id: str, now: Optional[datetime] = None, respect_quiet: bool = False) -> int:
    """Send queued summaries to one family number. Called when that number writes (window just opened: a
    reply, so quiet hours do not apply) and from the daily pass (window must still be open, quiet applies)."""
    from . import whatsapp
    now = now or whatsapp.now_dt()
    if respect_quiet and _quiet(now.astimezone(IST)):
        return 0
    link = conn.execute("SELECT * FROM home_family_wa WHERE wa_id=? AND active=1 ORDER BY id DESC", (wa_id,)).fetchone()
    if not link or not _in_window(link["last_inbound_at"], now):
        return 0
    n = 0
    for r in conn.execute("SELECT * FROM home_summaries WHERE wa_id=? AND status='queued' ORDER BY id", (wa_id,)).fetchall():
        if not has_consent(conn, r["worker_id"]):
            conn.execute("DELETE FROM home_summaries WHERE id=?", (r["id"],))
            continue
        if _sent_today(conn, r["worker_id"], now.astimezone(IST)) >= BOT_PER_DAY:
            continue
        if whatsapp.send_text(wa_id, r["text"]):
            conn.execute("UPDATE home_summaries SET status='sent', sent_at=? WHERE id=?", (now.isoformat(), r["id"]))
            _audit(conn, r["worker_id"], "family_summary_bot_sent", f"{r['month']} (queued)")
            n += 1
    return n


def wa_family_message(conn, wa_id: str, cmd: str, text: str) -> bool:
    """Called first thing for every inbound text (whatsapp._handle). True = this was a family message, handled.
    Does nothing (False) when FAMILY_SUMMARY_BOT is off."""
    if not bot_enabled():
        return False
    from . import whatsapp
    m = FAMILY_RE.match(cmd or "")
    if m:
        return _redeem(conn, wa_id, re.sub(r"\s", "", m.group(1)))
    rows = conn.execute("SELECT * FROM home_family_wa WHERE wa_id=? AND active=1", (wa_id,)).fetchall()
    if not rows:
        return False
    conn.execute("UPDATE home_family_wa SET last_inbound_at=? WHERE wa_id=? AND active=1", (now_iso(), wa_id))
    pure_family = not whatsapp.active_links(conn, wa_id)
    if cmd in FAMILY_STOP and pure_family:
        for r in rows:
            conn.execute("UPDATE home_family_wa SET active=0 WHERE id=?", (r["id"],))
            conn.execute("DELETE FROM home_summaries WHERE worker_id=? AND status='queued' AND wa_id=?", (r["worker_id"], wa_id))
            _audit(conn, r["worker_id"], "family_bot_stopped", "by the family number")
        whatsapp.send_text(wa_id, ht.tx("fam_stop", rows[0]["language"]))
        return True
    flush_queue(conn, wa_id)
    return pure_family          # a family-only number never starts the worker onboarding


def _redeem(conn, wa_id: str, code: str) -> bool:
    from . import whatsapp
    if access.over_limit(f"famcode:{wa_id}", 5, 3600):
        return True
    h = whatsapp._code_hash("family:" + code)
    row = conn.execute("SELECT * FROM home_family_codes WHERE code_hash=? AND used_at IS NULL AND expires_at>? "
                       "ORDER BY id DESC", (h, now_iso())).fetchone()
    w = db.get_worker(conn, row["worker_id"]) if row else None
    c = get_contact(conn, w["id"]) if w and not w.get("deletion_requested_at") else None
    if not (w and c and has_consent(conn, w["id"])):
        whatsapp.send_text(wa_id, ht.tx("fam_bad", "hi-IN", name=""))
        return True
    with conn.transaction():
        conn.execute("UPDATE home_family_codes SET used_at=? WHERE id=?", (now_iso(), row["id"]))
        conn.execute("UPDATE home_family_wa SET active=0 WHERE worker_id=? AND active=1", (w["id"],))
        conn.insert("INSERT INTO home_family_wa (worker_id, wa_id, language, linked_at, last_inbound_at, active) "
                    "VALUES (?,?,?,?,?,1)", (w["id"], wa_id, w["language"], now_iso(), now_iso()))
        _audit(conn, w["id"], "family_bot_linked", c["relation"])
    whatsapp.send_text(wa_id, ht.tx("fam_linked", w["language"], name=w["name"]))
    return True


def run_monthly(conn, now: Optional[datetime] = None, limit: int = MAX_PER_RUN) -> dict:
    """Daily pass (end of whatsapp.run_reminders). On the 1st (IST) it sends last month's summary to every
    consenting worker with a linked family number; every day it releases queued summaries whose window is
    open and which are not in quiet hours. A no-op unless FAMILY_SUMMARY_BOT is on."""
    out = {"sent": 0, "queued": 0, "skipped": 0, "flushed": 0}
    if not bot_enabled():
        out["disabled"] = True
        return out
    from . import whatsapp
    now = now or whatsapp.now_dt()
    now_ist = now.astimezone(IST)
    for r in conn.execute("SELECT DISTINCT wa_id FROM home_summaries WHERE status='queued'").fetchall():
        out["flushed"] += flush_queue(conn, r["wa_id"], now, respect_quiet=True)
    if now_ist.day == 1:
        month = prev_month(now_ist.date())
        n = 0
        for link in conn.execute("SELECT DISTINCT worker_id FROM home_family_wa WHERE active=1 ORDER BY worker_id").fetchall():
            w = db.get_worker(conn, link["worker_id"])
            if not w or w.get("deletion_requested_at") or not has_consent(conn, w["id"]) or not get_contact(conn, w["id"]):
                out["skipped"] += 1
                continue
            if n >= limit:
                break
            res = send_bot(conn, w, month, now)
            if res["status"] in ("sent", "queued"):
                out[res["status"]] += 1
                n += 1
            else:
                out["skipped"] += 1
    return out


# ------------------------------------------------------------------ callbacks

def linked_orgs(conn, worker_id: int) -> list:
    return [{"org_id": l["org_id"], "org_name": l.get("org_name") or casework.org_name(conn, l["org_id"])}
            for l in casework.active_links(conn, worker_id) if l.get("consented_at")]


def helplines(conn) -> list:
    """Only numbers the claim directory marks verified (read from the official page); never invented here."""
    return [{"name": a["name"], "phone": a["phone"], "hours": a.get("hours"), "source_url": a.get("source_url"),
             "last_checked": a.get("last_checked")}
            for a in claim.list_authorities(conn, kind="helpline") if a.get("verified") and a.get("phone")]


def guidance(conn) -> dict:
    return {"steps": ["ask_code", "open_help", "enter_code"], "helplines": helplines(conn)}


def cb_view(r: dict, lang: str, conn=None) -> dict:
    return {"id": r["id"], "org_id": r["org_id"], "org_name": casework.org_name(conn, r["org_id"]) if conn else r["org_id"],
            "window": r["call_window"], "reason": r["reason"], "status": r["status"], "created_at": r["created_at"],
            "handled_at": r["handled_at"], "discreet": bool(r["discreet"])}


def worker_callbacks(conn, worker: dict) -> dict:
    rows = conn.execute("SELECT * FROM home_callbacks WHERE worker_id=? ORDER BY id DESC", (worker["id"],)).fetchall()
    orgs = linked_orgs(conn, worker["id"])
    out = {"linked": bool(orgs), "orgs": orgs, "requests": [cb_view(r, worker["language"], conn) for r in rows[:5]],
           "open": next((cb_view(r, worker["language"], conn) for r in rows if r["status"] == "requested"), None),
           "discreet": _is_discreet(conn, worker["id"]), "phone": worker.get("phone")}
    if not orgs:
        out["guidance"] = guidance(conn)
    return out


def request_callback(conn, worker: dict, window: str = "now", reason: Optional[str] = None,
                     phone: Optional[str] = None, org_id: Optional[str] = None) -> dict:
    """Create a callback request. {"created": False, "linked": False, "guidance": ...} when no helpdesk is linked."""
    wid = worker["id"]
    window = window if window in WINDOWS else "now"
    reason = reason if reason in REASONS else "other"
    discreet = _is_discreet(conn, wid)
    if discreet:
        reason = "other"        # discreet mode: the request carries no topic
    orgs = linked_orgs(conn, wid)
    if not orgs:
        return {"created": False, "linked": False, "guidance": guidance(conn)}
    org = next((o for o in orgs if casework.key(o["org_id"]) == casework.key(org_id)), orgs[0])
    if conn.execute("SELECT 1 AS x FROM home_callbacks WHERE worker_id=? AND org_id=? AND status='requested'",
                    (wid, org["org_id"])).fetchone():
        r = conn.execute("SELECT * FROM home_callbacks WHERE worker_id=? AND org_id=? AND status='requested' ORDER BY id DESC",
                         (wid, org["org_id"])).fetchone()
        return {"created": False, "linked": True, "already": True, "request": cb_view(r, worker["language"], conn),
                "notice": ht.tx("cb_neutral" if discreet else "v_cb_open", worker["language"])}
    since = (now_utc() - timedelta(hours=24)).isoformat()
    if conn.execute("SELECT COUNT(*) AS n FROM home_callbacks WHERE worker_id=? AND created_at>=?",
                    (wid, since)).fetchone()["n"] >= CB_PER_DAY:
        raise HTTPException(429, {"error": "rate_limited", "message": "Too many requests today."})
    ph = access.normalize_phone(phone) if phone else (access.normalize_phone(worker.get("phone")) if worker.get("phone") else None)
    cid = conn.insert("INSERT INTO home_callbacks (worker_id, org_id, call_window, reason, phone, discreet, status, created_at) "
                      "VALUES (?,?,?,?,?,?,'requested',?)", (wid, org["org_id"], window, reason, ph, 1 if discreet else 0, now_iso()))
    _audit(conn, wid, "callback_requested", f"{org['org_id']} {window}")
    r = conn.execute("SELECT * FROM home_callbacks WHERE id=?", (cid,)).fetchone()
    return {"created": True, "linked": True, "request": cb_view(r, worker["language"], conn),
            "notice": ht.tx("cb_neutral" if discreet else "cb_normal", worker["language"])}


def cancel_callback(conn, worker: dict, cid: int) -> None:
    n = conn.execute("UPDATE home_callbacks SET status='cancelled', handled_at=? WHERE id=? AND worker_id=? AND status='requested'",
                     (now_iso(), cid, worker["id"])).rowcount
    if not n:
        raise HTTPException(404, "no open request")
    _audit(conn, worker["id"], "callback_cancelled", str(cid))


def case_summary(conn, worker: dict) -> dict:
    """What the caseworker needs before dialling: balance, overdue, proof level, last entries."""
    s = ledger.summary(conn, worker)
    try:
        from . import proof
        lv = proof.levels_for_worker(conn, worker, "en-IN")
        cur = next((x for x in lv if x["engagement_id"] == s.get("current_engagement_id")), lv[0] if lv else None)
        proof_level = {"level": cur["level"], "label": cur["level_label"], "score": cur["score"]} if cur else None
    except Exception:
        log.exception("proof level failed")
        proof_level = None
    last = ledger.list_entries(conn, worker["id"])[:5]
    od = s["overdue"]
    return {"balance": s["net_owed"], "pending": s["total_pending"], "overdue": od["amount"],
            "overdue_days": max([e["overdue"].get("worst_days_overdue", 0) for e in od["engagements"]] or [0]),
            "proof": proof_level, "days_worked": s["days_worked"], "chain_valid": s["chain_valid"],
            "last_entries": [{"date": e["work_date"], "type": e.get("entry_type") or "work", "site": e["site"],
                              "contractor": e["contractor"], "hours": e["hours"], "paid": e["amount_paid"],
                              "pending": e["amount_pending"]} for e in last]}


def queue(conn, cw: dict, status: str = "open", limit: int = 100) -> list:
    org = casework.cw_org(cw)
    sql = "SELECT * FROM home_callbacks WHERE org_id=?"
    if status == "open":
        sql += " AND status='requested'"
    rows = conn.execute(sql + " ORDER BY id DESC", (org,)).fetchall()
    order = {"now": 0, "morning": 1, "evening": 2}
    if status == "open":
        rows.sort(key=lambda r: (order.get(r["call_window"], 3), r["id"]))
    out = []
    for r in rows[:limit]:
        if not identity.caseworker_can_access(conn, cw, r["worker_id"]):   # link revoked since: not shown
            continue
        w = db.get_worker(conn, r["worker_id"])
        casework.audit(conn, cw, "callback_view", r["worker_id"])
        out.append({"id": r["id"], "worker_id": w["id"], "name": w["name"], "language": w["language"], "city": w["city"],
                    "phone": r["phone"] or w.get("phone"), "window": r["call_window"], "reason": r["reason"],
                    "status": r["status"], "discreet": bool(r["discreet"]), "created_at": r["created_at"],
                    "handled_at": r["handled_at"], "note": r["note"], "summary": case_summary(conn, w)})
    return out


def mark_callback(conn, cw: dict, cid: int, result: str, note: Optional[str] = None) -> dict:
    if result not in ("called", "no_answer"):
        raise HTTPException(422, "result must be called or no_answer")
    r = conn.execute("SELECT * FROM home_callbacks WHERE id=?", (cid,)).fetchone()
    if not r or casework.key(r["org_id"]) != casework.cw_org(cw):
        raise HTTPException(404, "request not found")
    if not identity.caseworker_can_access(conn, cw, r["worker_id"]):
        raise HTTPException(403, "no_consented_link")
    if r["status"] != "requested":
        raise HTTPException(409, {"error": "already_handled", "message": "This request was already handled."})
    conn.execute("UPDATE home_callbacks SET status=?, handled_by=?, handled_at=?, note=? WHERE id=?",
                 (result, cw.get("id"), now_iso(), (note or "")[:300] or None, cid))
    casework.audit(conn, cw, "callback_" + result, r["worker_id"])
    return {"id": cid, "status": result}


# ------------------------------------------------------------------ voice tools

def _sum_tool(conn, worker, args):
    lang = worker["language"]
    if not has_consent(conn, worker["id"]) or not get_contact(conn, worker["id"]):
        return {"ok": False, "speak": ht.tx("v_sum_consent", lang), "ui": {"go": "familysum"}, "data": {"needs": "consent"}}
    return {"ok": True, "speak": ht.tx("v_sum_ready", lang), "ui": {"go": "familysum"}}


def _cb_args(args: dict) -> dict:
    w = args.get("window") if args.get("window") in WINDOWS else "now"
    r = args.get("reason") if args.get("reason") in REASONS else None
    return {"window": w, "reason": r}


def _cb_preview(conn, worker, args):
    lang = worker["language"]
    a = _cb_args(args)
    if not linked_orgs(conn, worker["id"]):
        return {"ok": True, "speak": ht.tx("v_cb_unlinked", lang), "ui": {"go": "callback"}, "data": {"linked": False}}
    return {"ok": True, "speak": ht.tx("v_cb_ask", lang, when=ht.window_label(a["window"], lang)),
            "data": {"needs_confirmation": True, "pending": {"tool": "request_callback", "args": a}}}


def _cb_commit(conn, worker, args):
    lang = worker["language"]
    res = request_callback(conn, worker, **_cb_args(args))
    if not res["linked"]:
        return {"ok": True, "speak": ht.tx("v_cb_unlinked", lang), "ui": {"go": "callback"}}
    if res.get("already"):
        return {"ok": True, "speak": res["notice"], "ui": {"go": "callback"}}
    return {"ok": True, "speak": res["notice"], "ui": {"go": "callback"}, "data": {"request": res["request"]}}


agent_tools.register(agent_tools.Tool(
    name="send_summary_home", group="money",
    description="Open the screen that prepares this month's short summary (days worked, money received, pending, "
                "overdue) for the worker's family back home. The worker sends it from their own WhatsApp after "
                "checking it. Needs the worker's consent, which is set on that screen.",
    parameters={"type": "object", "properties": {}, "required": []}, handler=_sum_tool,
    examples=["घर वालों को महीने का हिसाब भेजो", "send this month's summary home", "Ghar walon ko hisaab bhejo"]))
agent_tools.register(agent_tools.Tool(
    name="request_callback", group="other",
    description="Ask the worker's linked helpdesk (NGO / union) to phone them back. Optional window: now, morning or "
                "evening; optional reason: wages, injury, safety or other. If the worker is not linked to a helpdesk, "
                "explain how to link one and show the official helplines.",
    parameters={"type": "object", "properties": {"window": {"type": "string", "enum": list(WINDOWS)},
                                                  "reason": {"type": "string", "enum": list(REASONS)}}, "required": []},
    handler=_cb_preview, commit=_cb_commit, confirm=True,
    examples=["मुझे फ़ोन करो", "call me back", "Mujhe phone karo shaam ko", "फ़ोन करवाओ"]))
