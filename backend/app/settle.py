"""settle: the pre-complaint step. A polite demand letter from the worker to the contractor, and a signed,
expiring, revocable public link on which the contractor can say "this is correct" or "not correct".

Nothing here invents a number: days, paid, pending and overdue come from `engagements.snapshot` (the same
code behind the ledger cards). Nothing is ever sent from Hisaab: the worker sends the text from their own
phone (wa.me link). Two things are written to the worker's hash chain as `note` entries: "demand letter sent on
<date>" (when the worker taps "I sent it") and the contractor's answer. See docs/dev/SETTLE.md.
"""
import hashlib
import hmac
import json
import os
import re
import secrets
from datetime import date, datetime, timedelta, timezone
from html import escape
from typing import Optional
from urllib.parse import quote

from fastapi import HTTPException

from . import balance, db, engagements, i18n, ledger, ledger_text, settle_text
from .settle_text import LC, t

LINK_TTL_DAYS = 14
DEFAULT_PAY_DAYS = 7
MAX_PAY_DAYS = 30
VERDICTS = ("correct", "disputed")
# proof meter: optional checks on top of the 100-point base (score is capped at 100)
BONUS = {"contractor_ack": 15, "demand_sent": 3}
PARTIAL_FACTOR = 0.5


# ------------------------------------------------------------------ small helpers

def now_utc() -> datetime:
    return datetime.now(timezone.utc).replace(microsecond=0)


def iso(dt: datetime) -> str:
    return dt.isoformat()


def today_ist() -> date:
    from . import welfare
    return welfare.today_ist()


def _canon(obj) -> str:
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def sha(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def fmt_date(iso_date: Optional[str], lang: str) -> str:
    """'2026-12-09' -> '9 December 2026' in the language's month names."""
    try:
        d = date.fromisoformat((iso_date or "")[:10])
    except ValueError:
        return iso_date or "-"
    from . import languages
    months = languages.pick(i18n.MONTHS, lang, i18n.MONTHS["en"])
    return f"{d.day} {months[d.month - 1]} {d.year}"


def first_name(name: Optional[str]) -> str:
    return ((name or "").split() or [""])[0]


# ------------------------------------------------------------------ signed link tokens

def _secret(conn) -> bytes:
    env = os.environ.get("SETTLE_LINK_SECRET", "").strip()
    if env:
        return env.encode()
    row = conn.execute("SELECT value FROM settle_meta WHERE key=?", ("link_secret",)).fetchone()
    if not row:
        conn.execute("INSERT INTO settle_meta (key, value) VALUES (?,?) ON CONFLICT (key) DO NOTHING",
                     ("link_secret", secrets.token_hex(32)))
        row = conn.execute("SELECT value FROM settle_meta WHERE key=?", ("link_secret",)).fetchone()
    return row["value"].encode()


def _sig(conn, tid: str, exp: int) -> str:
    return hmac.new(_secret(conn), f"{tid}.{exp}".encode(), hashlib.sha256).hexdigest()[:24]


def make_token(conn, tid: str, expires_at: str) -> str:
    exp = int(datetime.fromisoformat(expires_at).timestamp())
    return f"{tid}.{exp}.{_sig(conn, tid, exp)}"


_TOKEN = re.compile(r"^([A-Za-z0-9_-]{8,24})\.(\d{9,12})\.([0-9a-f]{24})$")


def parse_token(conn, token: str):
    """-> (tid, exp) when the signature is right, else None. The signature is checked before any lookup."""
    m = _TOKEN.match(token or "")
    if not m:
        return None
    tid, exp, sig = m.group(1), int(m.group(2)), m.group(3)
    if not hmac.compare_digest(_sig(conn, tid, exp), sig):
        return None
    return tid, exp


def link_url(base: str, token: str) -> str:
    return f"{base.rstrip('/')}/contractor.html?t={token}"


# ------------------------------------------------------------------ numbers (always from the ledger)

def numbers(conn, worker: dict, eng: dict, today: Optional[date] = None) -> dict:
    """The figures of one engagement exactly as the ledger card shows them."""
    snap = engagements.snapshot(conn, worker, today=today)
    item = engagements.item_for(snap, eng["id"])
    if not item:
        raise HTTPException(404, "engagement not found")
    bal, od = item["balance"], item["overdue"]
    ents = [e for e in ledger.list_entries(conn, worker["id"], newest_first=False) if e.get("engagement_id") == eng["id"]]
    dates = sorted({e["work_date"] for e in ents if balance.is_work_day(e) or balance.earned_of(e, eng)[0] > 0
                    and e.get("work_date")})
    pending = round(max(0.0, bal["owed"]), 2)
    return {"engagement_id": eng["id"], "days": bal["days"], "from": dates[0] if dates else None,
            "to": dates[-1] if dates else None, "earned": bal["earned"], "paid": bal["paid"],
            "advance": bal["advance"], "kharchi": bal["kharchi"], "deduction": bal["deduction"],
            "pending": pending, "overdue": min(round(od["amount"], 2), pending) if pending else 0.0,
            "overdue_since": od["claim_arises"] if od["amount"] else None,
            "rate": float(eng["wage_rate"]) if eng.get("wage_rate") and (eng.get("rate_unit") or "day") == "day" else None}


def site_of(eng: dict) -> str:
    return (eng.get("site_name") or eng.get("site_address") or "-").strip()


def contractor_name(eng: dict, lang: str) -> str:
    return (eng.get("contractor_name") or "").strip() or ledger_text.tt(lang, "who_default")


def snapshot_for(worker: dict, eng: dict, n: dict) -> dict:
    """The only things the contractor's page may show."""
    return {"first_name": first_name(worker["name"]), "site": site_of(eng), "from": n["from"], "to": n["to"],
            "days": n["days"], "paid": n["paid"], "pending": n["pending"]}


# ------------------------------------------------------------------ the letter

def letter_langs(worker: dict) -> list:
    """Contractor-facing languages offered: the worker's own, Hindi, English, the state's official language."""
    out = []
    from . import wages
    try:
        official = wages.city_info(worker["city"]).get("official_language")
    except Exception:
        official = None
    for c in (worker["language"], "hi-IN", "en-IN", official):
        if c and c in LC and c not in out:
            out.append(c)
    return out


def build_letter(worker: dict, eng: dict, n: dict, lang: str, pay_by: str, link: str, today: date) -> dict:
    """-> {"text", "blocks"}. Blocks are (kind, text) pairs; kinds: p, li, h, sig, gap, head."""
    m = _inr_group  # polish: ₹4,050 / ₹1,15,000 like the app, not ₹4050
    d = lambda x: fmt_date(x, lang)  # noqa: E731
    name = contractor_name(eng, lang)
    site = site_of(eng)
    b = [("head", t("l_to", lang)), ("p", name + (f", {eng['contractor_firm']}" if eng.get("contractor_firm") else ""))]
    if eng.get("principal_employer"):
        b += [("p", f"{t('l_cc', lang)} {eng['principal_employer']}"
               + (f", {eng['principal_employer_address']}" if eng.get("principal_employer_address") else ""))]
    b += [("gap", ""), ("p", f"{t('l_date', lang)}: {d(today.isoformat())}"),
          ("h", f"{t('l_subject_h', lang)}: {t('l_subject', lang, site=site)}"), ("gap", ""),
          ("p", t("l_dear", lang, name=name)),
          ("p", t("l_p1", lang, worker=worker["name"], site=site, days=m(n["days"]), **{"from": d(n["from"]), "to": d(n["to"])}))]
    if n["rate"]:
        b.append(("p", t("l_rate", lang, rate=m(n["rate"]))))
    b.append(("h", t("l_numbers_h", lang)))
    b.append(("li", t("l_earned", lang, v=m(n["earned"]))))
    b.append(("li", t("l_paid", lang, v=m(n["paid"]))))
    for key, k in (("l_advance", "advance"), ("l_kharchi", "kharchi"), ("l_deduction", "deduction")):
        if n[k]:
            b.append(("li", t(key, lang, v=m(n[k]))))
    b.append(("li", t("l_pending", lang, v=m(n["pending"]))))
    if n["overdue"] and n["overdue_since"]:
        b.append(("p", t("l_overdue", lang, amt=m(n["overdue"]), since=d(n["overdue_since"]))))
    b += [("p", t("l_ask", lang, amt=m(n["pending"]), pay_by=d(pay_by))), ("p", t("l_record", lang)),
          ("p", t("l_confirm", lang, link=link)), ("p", t("l_end", lang)), ("p", t("l_thanks", lang)),
          ("sig", worker["name"])]
    return {"blocks": b, "text": "\n".join(x[1] for x in b)}


def letter_html(letter_row: dict, worker_lang: str) -> str:
    """Printable page for a stored letter. Pure text, A4-friendly, no scripts except the print button."""
    lang = letter_row["lang"]
    body = letter_row["body"]
    parts = []
    for line in body.split("\n"):
        parts.append(f"<p>{escape(line)}</p>" if line.strip() else "<br>")
    foot = t("l_foot", lang)
    from . import complaint
    return (f"<!DOCTYPE html><html lang='{i18n.short(lang)}' translate='no'><head><meta charset='utf-8'>"
            f"<meta name='google' content='notranslate'><meta name='viewport' content='width=device-width, initial-scale=1'>"
            f"<title>Hisaab - {escape(t('l_subject_h', lang))}</title>{complaint.FONTS}"
            f"<style>body{{font-family:'Anek Latin','Anek Devanagari','Anek Bangla','Anek Odia','Anek Tamil','Anek Telugu',"
            f"'Anek Kannada','Anek Malayalam','Anek Gujarati','Anek Gurmukhi',system-ui,sans-serif;max-width:720px;margin:24px auto;"
            f"padding:0 16px;line-height:1.55;color:#14213D}}p{{margin:6px 0;white-space:pre-wrap;overflow-wrap:anywhere}}"
            f".foot{{margin-top:28px;font-size:13px;color:#4A5672}}button{{min-height:48px;padding:0 18px;font:inherit;font-weight:700;"
            f"border:2px solid #1F3A93;background:#fff;color:#1F3A93;border-radius:14px;margin-bottom:12px}}"
            f"@media print{{.noprint{{display:none}}}}</style></head><body>"
            f"<button class='noprint' onclick='window.print()'>{escape(i18n.label('print_btn', worker_lang))}</button>"
            f"{''.join(parts)}<p class='foot'>{escape(foot)}</p></body></html>")


# ------------------------------------------------------------------ links

def _active_link(conn, worker_id: int, eid: int) -> Optional[dict]:
    row = conn.execute("SELECT * FROM settle_links WHERE worker_id=? AND engagement_id=? AND revoked_at IS NULL "
                       "AND responded_at IS NULL ORDER BY id DESC LIMIT 1", (worker_id, eid)).fetchone()
    if row and datetime.fromisoformat(row["expires_at"]) > now_utc():
        return row
    return None


def create_link(conn, worker: dict, eng: dict, n: dict, lang: str) -> dict:
    """A link for this exact snapshot. Reuses the live one when nothing changed; otherwise the old ones are revoked."""
    snap = snapshot_for(worker, eng, n)
    h = sha(_canon({"w": worker["id"], "e": eng["id"], "s": snap}))
    cur = _active_link(conn, worker["id"], eng["id"])
    if cur and cur["snapshot_hash"] == h and cur["lang"] == lang:
        return cur
    with conn.transaction():
        now = now_utc()
        conn.execute("UPDATE settle_links SET revoked_at=? WHERE worker_id=? AND engagement_id=? AND revoked_at IS NULL "
                     "AND responded_at IS NULL", (iso(now), worker["id"], eng["id"]))
        tid = secrets.token_urlsafe(9)
        lid = conn.insert("INSERT INTO settle_links (worker_id, engagement_id, tid, lang, snapshot, snapshot_hash, "
                          "created_at, expires_at) VALUES (?,?,?,?,?,?,?,?)",
                          (worker["id"], eng["id"], tid, lang, _canon(snap), h, iso(now),
                           iso(now + timedelta(days=LINK_TTL_DAYS))))
    return conn.execute("SELECT * FROM settle_links WHERE id=?", (lid,)).fetchone()


def revoke_link(conn, worker: dict, link_id: int) -> dict:
    row = conn.execute("SELECT * FROM settle_links WHERE id=? AND worker_id=?", (link_id, worker["id"])).fetchone()
    if not row:
        raise HTTPException(404, "link not found")
    if not row["revoked_at"] and not row["responded_at"]:
        conn.execute("UPDATE settle_links SET revoked_at=? WHERE id=?", (iso(now_utc()), link_id))
        from . import identity
        identity.audit(conn, "worker", worker["id"], worker["id"], "settle_link_revoked", f"link {link_id}")
    return conn.execute("SELECT * FROM settle_links WHERE id=?", (link_id,)).fetchone()


def link_state(row: Optional[dict]) -> str:
    if not row:
        return "none"
    if row["responded_at"]:
        return "responded"
    if row["revoked_at"]:
        return "revoked"
    if datetime.fromisoformat(row["expires_at"]) <= now_utc():
        return "expired"
    return "active"


def _pay_days(v) -> int:
    try:
        v = int(v)
    except (TypeError, ValueError):
        v = DEFAULT_PAY_DAYS
    return max(1, min(MAX_PAY_DAYS, v))


def _wa_url(eng: dict, text: str) -> str:
    """The worker's own WhatsApp opens with the text ready. Never sent from the Hisaab number."""
    phone = (eng.get("contractor_phone") or "")
    digits = "".join(c for c in phone if c.isdigit())
    target = f"91{digits}" if len(digits) == 10 else ""
    return f"https://wa.me/{target}?text={quote(text)}"


def create_letter(conn, worker: dict, eid: int, lang: Optional[str], pay_days, base: str) -> dict:
    eng = engagements.get(conn, worker["id"], eid)
    if not eng:
        raise HTTPException(404, "engagement not found")
    lang = lang if lang in LC else worker["language"]
    if lang not in LC:
        lang = "hi-IN"
    today = today_ist()
    n = numbers(conn, worker, eng, today)
    if not n["days"]:
        raise HTTPException(422, "no work days recorded for this engagement")
    if n["pending"] <= 0:
        raise HTTPException(422, "nothing is pending for this engagement")
    pay_days = _pay_days(pay_days)
    pay_by = (today + timedelta(days=pay_days)).isoformat()
    with conn.transaction():
        link = create_link(conn, worker, eng, n, lang)
        url = link_url(base, make_token(conn, link["tid"], link["expires_at"]))
        built = build_letter(worker, eng, n, lang, pay_by, url, today)
        lid = conn.insert("INSERT INTO demand_letters (worker_id, engagement_id, link_id, lang, pay_days, pay_by, amount, "
                          "overdue, body, text_hash, created_at) VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                          (worker["id"], eng["id"], link["id"], lang, pay_days, pay_by, n["pending"], n["overdue"],
                           built["text"], sha(built["text"]), iso(now_utc())))
    return letter_view(conn, worker, conn.execute("SELECT * FROM demand_letters WHERE id=?", (lid,)).fetchone(), eng, base,
                       n=n, blocks=built["blocks"])


def letter_view(conn, worker: dict, row: dict, eng: dict, base: str, n: Optional[dict] = None, blocks=None) -> dict:
    link = conn.execute("SELECT * FROM settle_links WHERE id=?", (row["link_id"],)).fetchone() if row["link_id"] else None
    url = link_url(base, make_token(conn, link["tid"], link["expires_at"])) if link else None
    return {"id": row["id"], "engagement_id": row["engagement_id"], "lang": row["lang"], "pay_days": row["pay_days"],
            "pay_by": row["pay_by"], "amount": row["amount"], "overdue": row["overdue"], "text": row["body"],
            "text_hash": row["text_hash"], "created_at": row["created_at"], "sent_at": row["sent_at"],
            "blocks": blocks, "link": link_public(link, url), "numbers": n,
            "wa_url": _wa_url(eng, row["body"]), "html": letter_html(row, worker["language"])}


def link_public(row: Optional[dict], url: Optional[str]) -> Optional[dict]:
    if not row:
        return None
    return {"id": row["id"], "state": link_state(row), "lang": row["lang"], "created_at": row["created_at"],
            "expires_at": row["expires_at"], "url": url}


def create_confirm_message(conn, worker: dict, eid: int, lang: Optional[str], base: str) -> dict:
    """'Ask Suresh to confirm': the link and a short message, no money demand."""
    eng = engagements.get(conn, worker["id"], eid)
    if not eng:
        raise HTTPException(404, "engagement not found")
    lang = lang if lang in LC else (worker["language"] if worker["language"] in LC else "hi-IN")
    n = numbers(conn, worker, eng, today_ist())
    if not n["days"]:
        raise HTTPException(422, "no work days recorded for this engagement")
    with conn.transaction():
        link = create_link(conn, worker, eng, n, lang)
        url = link_url(base, make_token(conn, link["tid"], link["expires_at"]))
    text = t("m_confirm", lang, name=contractor_name(eng, lang), worker=worker["name"], site=site_of(eng), link=url)
    return {"engagement_id": eid, "lang": lang, "text": text, "link": link_public(link, url), "numbers": n,
            "wa_url": _wa_url(eng, text)}


def mark_sent(conn, worker: dict, letter_id: int) -> dict:
    """'I sent it': stamp the letter and append a hash-chained note entry (once)."""
    row = conn.execute("SELECT * FROM demand_letters WHERE id=? AND worker_id=?", (letter_id, worker["id"])).fetchone()
    if not row:
        raise HTTPException(404, "letter not found")
    if row["sent_at"]:
        return row
    today = today_ist().isoformat()
    with conn.transaction():
        conn.lock_worker(worker["id"])
        entry = ledger.save_entry(conn, worker, {
            "entry_type": "note", "work_date": today, "engagement_id": row["engagement_id"],
            "notes": settle_text.NOTE_DEMAND.format(date=today), "transcript": "", "language": worker["language"],
            "meta": {"settle": {"kind": "demand_sent", "letter_id": row["id"], "letter_hash": row["text_hash"],
                                "amount": row["amount"], "pay_by": row["pay_by"], "lang": row["lang"]}}})
        conn.execute("UPDATE demand_letters SET sent_at=?, sent_entry_id=? WHERE id=? AND sent_at IS NULL",
                     (iso(now_utc()), entry["id"], row["id"]))
    return conn.execute("SELECT * FROM demand_letters WHERE id=?", (letter_id,)).fetchone()


# ------------------------------------------------------------------ status (owner / caseworker, read-only)

def latest_ack(conn, worker_id: int, eid: int) -> Optional[dict]:
    return conn.execute("SELECT * FROM settle_acks WHERE worker_id=? AND engagement_id=? ORDER BY id DESC LIMIT 1",
                        (worker_id, eid)).fetchone()


def ack_view(row: Optional[dict]) -> Optional[dict]:
    if not row:
        return None
    return {"verdict": row["verdict"], "at": row["created_at"], "reason": row["reason"], "name": row["confirmer_name"],
            "ack_hash": row["ack_hash"], "entry_id": row["entry_id"]}


def status(conn, worker: dict, eid: int, viewer: str = "owner", base: str = "") -> dict:
    eng = engagements.get(conn, worker["id"], eid)
    if not eng:
        raise HTTPException(404, "engagement not found")
    owner = viewer == "owner"
    letter = conn.execute("SELECT * FROM demand_letters WHERE worker_id=? AND engagement_id=? ORDER BY id DESC LIMIT 1",
                          (worker["id"], eid)).fetchone()
    link = conn.execute("SELECT * FROM settle_links WHERE worker_id=? AND engagement_id=? ORDER BY id DESC LIMIT 1",
                        (worker["id"], eid)).fetchone()
    ack = latest_ack(conn, worker["id"], eid)
    ls = link_state(link)
    state = ("confirmed" if ack and ack["verdict"] == "correct" else "disputed" if ack else
             "waiting" if ls in ("active", "expired") else "none")
    url = link_url(base, make_token(conn, link["tid"], link["expires_at"])) if (link and owner and ls == "active") else None
    return {"engagement_id": eid, "viewer": viewer, "state": state,
            "letter": ({"id": letter["id"], "created_at": letter["created_at"], "sent_at": letter["sent_at"],
                        "pay_by": letter["pay_by"], "amount": letter["amount"], "lang": letter["lang"]} if letter else None),
            "link": link_public(link, url), "ack": ack_view(ack),
            "bonus": {"contractor_ack": ack["verdict"] if ack else None, "demand_sent": bool(letter and letter["sent_at"])}}


def worker_statuses(conn, worker: dict, viewer: str = "owner", base: str = "") -> list:
    return [status(conn, worker, e["id"], viewer, base) for e in engagements.list_for(conn, worker["id"])]


# ------------------------------------------------------------------ the public side (no login)

def _link_row(conn, token: str) -> Optional[dict]:
    parsed = parse_token(conn, token)
    if not parsed:
        return None
    return conn.execute("SELECT * FROM settle_links WHERE tid=?", (parsed[0],)).fetchone()


def public_view(conn, token: str) -> dict:
    """What the contractor's page may see. Nothing but the neutral summary; no data at all once the link is
    expired, revoked or answered."""
    row = _link_row(conn, token)
    if not row:
        raise HTTPException(404, "link not found")
    st = link_state(row)
    if st == "responded":
        ack = conn.execute("SELECT verdict FROM settle_acks WHERE link_id=? ORDER BY id DESC LIMIT 1", (row["id"],)).fetchone()
        return {"state": "done", "lang": row["lang"], "verdict": ack["verdict"] if ack else None}
    if st != "active":
        return {"state": st, "lang": row["lang"]}
    return {"state": "ask", "lang": row["lang"], "expires_at": row["expires_at"], "summary": json.loads(row["snapshot"])}


def _clean(v, n: int) -> Optional[str]:
    v = " ".join(str(v or "").split())
    return v[:n] or None


def respond(conn, token: str, verdict: str, reason: Optional[str], name: Optional[str], phone: Optional[str],
            ip_hash: str, user_agent: Optional[str]) -> dict:
    row = _link_row(conn, token)
    if not row:
        raise HTTPException(404, "link not found")
    st = link_state(row)
    if st == "responded":
        raise HTTPException(409, "already answered")
    if st != "active":
        raise HTTPException(410, "link " + st)
    if verdict not in VERDICTS:
        raise HTTPException(422, "verdict must be 'correct' or 'disputed'")
    reason = _clean(reason, 300)
    name = _clean(name, 80)
    from . import evidence
    phone_masked = evidence.mask_phone(_clean(phone, 20))
    ua = _clean(user_agent, 200)
    now = iso(now_utc())
    worker = db.get_worker(conn, row["worker_id"])
    ack_hash = sha(_canon({"link": row["tid"], "snapshot_hash": row["snapshot_hash"], "verdict": verdict, "reason": reason,
                           "name": name, "phone": phone_masked, "at": now, "ip_hash": ip_hash, "ua": ua}))
    today = today_ist().isoformat()
    with conn.transaction():
        conn.lock_worker(worker["id"])
        won = conn.execute("UPDATE settle_links SET responded_at=? WHERE id=? AND responded_at IS NULL AND revoked_at IS NULL",
                           (now, row["id"]))
        if not won.rowcount:
            raise HTTPException(409, "already answered")
        text = (settle_text.NOTE_CONFIRMED if verdict == "correct" else settle_text.NOTE_DISPUTED).format(date=today)
        entry = ledger.save_entry(conn, worker, {
            "entry_type": "note", "work_date": today, "engagement_id": row["engagement_id"], "notes": text,
            "transcript": "", "language": worker["language"],
            "meta": {"settle": {"kind": "contractor_ack", "verdict": verdict, "reason": reason, "ack_hash": ack_hash,
                                "snapshot_hash": row["snapshot_hash"], "by": name}}})
        conn.insert("INSERT INTO settle_acks (link_id, worker_id, engagement_id, verdict, reason, confirmer_name, "
                    "confirmer_phone_masked, snapshot_hash, ack_hash, ip_hash, user_agent, created_at, entry_id) "
                    "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
                    (row["id"], worker["id"], row["engagement_id"], verdict, reason, name, phone_masked,
                     row["snapshot_hash"], ack_hash, ip_hash, ua, now, entry["id"]))
    return {"ok": True, "verdict": verdict}


# ------------------------------------------------------------------ proof meter (optional checks)

def bonus_checks(conn, worker_id: int, eid: int, lang: str) -> list:
    """Two optional checks on top of the 100-point base. A contractor's yes is the strongest evidence there is (15);
    a dispute still shows they know the worker and the site, so it counts half (8). A sent letter is small (3)."""
    ack = latest_ack(conn, worker_id, eid)
    sent = conn.execute("SELECT id, sent_at FROM demand_letters WHERE worker_id=? AND engagement_id=? AND sent_at IS NOT NULL "
                        "ORDER BY id DESC LIMIT 1", (worker_id, eid)).fetchone()
    a_status = "done" if ack and ack["verdict"] == "correct" else ("partial" if ack else "missing")
    out = []
    for key, status_, detail, value in (
            ("contractor_ack", a_status, (ack["created_at"][:10] if ack else None), (ack["verdict"] if ack else None)),
            ("demand_sent", "done" if sent else "missing", (sent["sent_at"][:10] if sent else None), None)):
        w = BONUS[key]
        pts = w if status_ == "done" else (round(w * PARTIAL_FACTOR) if status_ == "partial" else 0)
        pm = "pm_ack" if key == "contractor_ack" else "pm_dem"
        out.append({"key": key, "status": status_, "weight": w, "points": pts, "label": t(pm + "_label", lang),
                    "detail": detail, "value": value, "facts": None,
                    "how_to": t(pm + "_how", lang) if status_ != "done" else None, "action": None, "bonus": True})
    return out


# ------------------------------------------------------------------ printed section (complaint + packet)

def _bi(key: str, langs: list) -> str:
    seen, parts = set(), []
    for code in langs:
        txt = t(key, code)
        if txt not in seen:
            seen.add(txt)
            parts.append(escape(txt, quote=False))
    return " / ".join(parts)


def section_html(conn, worker: dict, langs: Optional[list] = None) -> str:
    """'Contractor's response' for every engagement with a letter or a link. Empty when there is none."""
    langs = langs or [worker["language"], "en-IN"]
    out = []
    for eng in engagements.list_for(conn, worker["id"]):
        letters = conn.execute("SELECT * FROM demand_letters WHERE worker_id=? AND engagement_id=? AND sent_at IS NOT NULL "
                               "ORDER BY id", (worker["id"], eng["id"])).fetchall()
        link = conn.execute("SELECT id FROM settle_links WHERE worker_id=? AND engagement_id=? ORDER BY id DESC LIMIT 1",
                            (worker["id"], eng["id"])).fetchone()
        ack = latest_ack(conn, worker["id"], eng["id"])
        if not (letters or link or ack):
            continue
        rows = []
        for lt in letters:
            rows.append((_bi("pk_letter", langs), escape(lt["sent_at"][:10])))
            rows.append((_bi("pk_asked", langs), escape(i18n.num(lt["amount"]))))
            rows.append((_bi("pk_payby", langs), escape(lt["pay_by"])))
        if ack:
            key = "pk_confirmed" if ack["verdict"] == "correct" else "pk_disputed"
            rows.append((f"<b>{_bi(key, langs)}</b>", escape(ack["created_at"][:16].replace("T", " ")) + " UTC"))
            if ack["reason"]:
                rows.append((_bi("pk_reason", langs), escape(ack["reason"])))
            if ack["confirmer_name"]:
                rows.append((_bi("pk_by", langs), escape(ack["confirmer_name"])))
            rows.append((_bi("pk_hash", langs), f"<span class='hash'>{escape(ack['ack_hash'][:16])}</span>"))
        else:
            rows.append((_bi("pk_noreply", langs), "-"))
        table = "".join(f"<tr><td>{k}</td><td>{v}</td></tr>" for k, v in rows)
        out.append(f"<h2>{_bi('pk_title', langs)}: {escape(engagements.label(eng))}</h2><table class='kv'>{table}</table>"
                   + (f"<p class='note'>{escape(t('pk_note', langs[0]))}</p>" if ack else ""))
    return "".join(out)


def complaint_section(conn, worker: dict, official_lang: str = "en-IN") -> str:
    return section_html(conn, worker, [official_lang, worker["language"], "en-IN"])


def _inr_group(x) -> str:
    """Indian digit grouping for letters: 4050 -> 4,050; 115000 -> 1,15,000; decimals kept as i18n.num does."""
    txt = i18n.num(x)
    whole, _, frac = txt.partition(".")
    neg = whole.startswith("-")
    whole = whole.lstrip("-")
    if len(whole) > 3:
        head, tail = whole[:-3], whole[-3:]
        parts = []
        while len(head) > 2:
            parts.insert(0, head[-2:])
            head = head[:-2]
        if head:
            parts.insert(0, head)
        whole = ",".join(parts + [tail])
    return ("-" if neg else "") + whole + ("." + frac if frac else "")
