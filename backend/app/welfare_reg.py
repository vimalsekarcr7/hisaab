"""Welfare registrations helper: e-Shram and the state construction workers' welfare board (BOCW).

What it does: an eligibility check that counts construction days from the worker's own hash-chained
ledger (reusing welfare.work_days), the worker's own record of registration status (number masked in
every view except the owner's), renewal / "you can apply" alerts, a printable construction work
record, a WhatsApp reminder pass for the existing reminders cron, and two voice tools.

No government API is called, no Aadhaar number is collected. Eligibility wording is deliberately
general and every rule is flagged "verify": ages, the 90 day condition and renewal differ by state
and change (see docs/dev/WELFARE_REG.md for the sources and the check date).
"""
import logging
import re
from datetime import date, datetime, timedelta
from html import escape
from typing import Optional

from fastapi import HTTPException

from . import agent_tools, balance, db, i18n, ledger, welfare
from . import welfare_reg_text as txt

log = logging.getLogger("hisaab.welfare_reg")

SCHEMES = ("eshram", "bocw")
BOCW_DAYS = welfare.BOCW_DAYS
DUE_WINDOWS = (("renew7", 7), ("renew30", 30))      # smallest window first
ESHRAM_AGE = (16, 59)                               # verify on the portal
BOCW_AGE = (18, 60)                                 # verify: boards differ (Maharashtra page: 18 to 60)
QUIET_FROM, QUIET_TO = 20, 8                        # IST hours: no WhatsApp reminders from 20:00 to 08:00
_NUM_OK = re.compile(r"^[A-Za-z0-9][A-Za-z0-9 /\-]{3,39}$")

# Official sites, each fetched and checked on the date below (details in docs/dev/WELFARE_REG.md).
CHECKED_ON = "2026-12-11"
OFFICIAL = {
    "eshram": {"portal": "https://eshram.gov.in", "register": "https://register.eshram.gov.in"},
    "csc_locator": "https://locator.csccloud.in",
}
CITY_STATE = {"bengaluru": "Karnataka", "bangalore": "Karnataka", "hyderabad": "Telangana", "chennai": "Tamil Nadu",
              "kochi": "Kerala", "mumbai": "Maharashtra", "pune": "Maharashtra", "nagpur": "Maharashtra"}
BOARDS = {
    "Karnataka": {"name": "Karnataka Building and Other Construction Workers Welfare Board", "url": "https://kbocwwb.karnataka.gov.in"},
    "Maharashtra": {"name": "Maharashtra Building & Other Construction Workers Welfare Board", "url": "https://mahabocw.in"},
    "Tamil Nadu": {"name": "Tamil Nadu Unorganised Worker Welfare Boards (construction workers)", "url": "https://tnuwwb.tn.gov.in"},
    "Telangana": {"name": "Telangana Department of Labour (construction workers' board)", "url": "https://labour.telangana.gov.in"},
    "Kerala": {"name": "Kerala Building and Other Construction Workers Welfare Board", "url": None},   # site not verified
}
DOCS = {"eshram": ["d_aadhaar_mobile", "d_bank", "d_photo_id"],
        "bocw": ["d_photo_id", "d_age", "d_address", "d_photos", "d_work_proof", "d_bank"]}
STEPS = {"eshram": ["g_check", "g_portal", "g_csc", "g_card"],
         "bocw": ["g_days", "g_cert", "g_apply", "g_renew"]}


def today_ist() -> date:
    return welfare.today_ist()


# ====================================================================== helpers

def work_state(conn, worker: dict, record: Optional[dict] = None) -> Optional[str]:
    if record and record.get("state"):
        return record["state"]
    return CITY_STATE.get((worker.get("city") or "").strip().lower())


def board_info(state: Optional[str]) -> dict:
    b = BOARDS.get(state or "")
    return {"state": state, "name": b["name"] if b else None, "url": b["url"] if b else None, "known": bool(b)}


def mask_number(n: Optional[str]) -> Optional[str]:
    if not n:
        return None
    s = n.strip()
    keep = s[-4:] if len(s) > 4 else ""
    return "X" * max(4, len(s) - len(keep)) + keep


def _iso(v, name) -> Optional[str]:
    if v in (None, ""):
        return None
    d = balance.parse_date(str(v)[:10])
    if not d:
        raise HTTPException(422, f"{name} must be YYYY-MM-DD")
    if d.year < 2000 or d.year > 2100:
        raise HTTPException(422, f"{name} out of range")
    return d.isoformat()


def renewal_state(expires_on: Optional[str], today: Optional[date] = None) -> dict:
    today = today or today_ist()
    d = balance.parse_date(expires_on)
    if not d:
        return {"state": "none", "days_left": None}
    left = (d - today).days
    st = "expired" if left < 0 else "due7" if left <= 7 else "due30" if left <= 30 else "ok"
    return {"state": st, "days_left": left}


# ====================================================================== status CRUD

def _row(conn, wid: int, scheme: str) -> Optional[dict]:
    return conn.execute("SELECT * FROM welfare_regs WHERE worker_id=? AND scheme=?", (wid, scheme)).fetchone()


def _view(row: Optional[dict], scheme: str, owner: bool, today: Optional[date] = None) -> dict:
    row = row or {}
    reg = bool(row.get("registered"))
    out = {"scheme": scheme, "registered": reg, "number_masked": mask_number(row.get("reg_number")) if reg else None,
           "state": row.get("state"), "registered_on": row.get("registered_on"), "expires_on": row.get("expires_on"),
           "updated_at": row.get("updated_at")}
    out["renewal"] = renewal_state(row.get("expires_on"), today) if reg else {"state": "none", "days_left": None}
    if owner:
        out["number"] = row.get("reg_number") if reg else None
    return out


def get_status(conn, worker: dict, owner: bool = True, today: Optional[date] = None) -> dict:
    return {s: _view(_row(conn, worker["id"], s), s, owner, today) for s in SCHEMES}


def set_status(conn, worker: dict, scheme: str, data: dict) -> dict:
    if scheme not in SCHEMES:
        raise HTTPException(404, "unknown scheme")
    registered = bool(data.get("registered"))
    number = (data.get("number") or "").strip() or None
    if number and not _NUM_OK.match(number):
        raise HTTPException(422, "number: 4 to 40 letters, digits, space, / or -")
    reg_on, exp_on = _iso(data.get("registered_on"), "registered_on"), _iso(data.get("expires_on"), "expires_on")
    if reg_on and exp_on and exp_on < reg_on:
        raise HTTPException(422, "expires_on is before registered_on")
    state = (data.get("state") or "").strip()[:40] or None
    if not registered:
        number = reg_on = exp_on = None
    now = ledger.now_iso()
    with conn.transaction():
        row = _row(conn, worker["id"], scheme)
        if row:
            conn.execute("UPDATE welfare_regs SET registered=?, reg_number=?, state=?, registered_on=?, expires_on=?, "
                         "updated_at=? WHERE id=?", (int(registered), number, state, reg_on, exp_on, now, row["id"]))
        else:
            conn.insert("INSERT INTO welfare_regs (worker_id, scheme, registered, reg_number, state, registered_on, "
                        "expires_on, updated_at) VALUES (?,?,?,?,?,?,?,?)",
                        (worker["id"], scheme, int(registered), number, state, reg_on, exp_on, now))
    return _view(_row(conn, worker["id"], scheme), scheme, True)


# ====================================================================== eligibility

def _chk(key, status, **kw):
    return {"key": key, "status": status, **kw}


def _verdict(checks: list) -> str:
    if any(c["status"] == "no" for c in checks):
        return "no"
    return "likely" if all(c["status"] == "ok" for c in checks) else "maybe"


def eligibility(conn, worker: dict, age=None, epfo=None, taxpayer=None, today: Optional[date] = None) -> dict:
    """Tap/voice eligibility check. `age`, `epfo` (member of EPFO/ESIC) and `taxpayer` are the worker's
    answers (None = not answered). Days come from the ledger. Every rule is a "verify" rule."""
    today = today or today_ist()
    wd = welfare.work_days(conn, worker, today)
    try:
        age = int(age) if age not in (None, "") else None
    except (TypeError, ValueError):
        raise HTTPException(422, "age must be a number")
    if age is not None and not 10 <= age <= 100:
        raise HTTPException(422, "age out of range")

    def agecheck(lo_hi):
        lo, hi = lo_hi
        return _chk("age", "unknown" if age is None else "ok" if lo <= age <= hi else "no", min=lo, max=hi)

    def yn(key, v, bad_is_yes=True):
        return _chk(key, "unknown" if v is None else ("no" if (bool(v) == bad_is_yes) else "ok"))

    cons = wd["construction"]
    esh = [agecheck(ESHRAM_AGE), yn("epfo", epfo), yn("taxpayer", taxpayer)]
    boc = [agecheck(BOCW_AGE),
           _chk("construction", "ok" if cons else "no", days=cons),
           _chk("days", "ok" if cons >= BOCW_DAYS else "no", days=cons, need=BOCW_DAYS, short_by=max(0, BOCW_DAYS - cons))]
    status = get_status(conn, worker, True, today)
    state = work_state(conn, worker, _row(conn, worker["id"], "bocw"))
    return {
        "days": {"construction": cons, "total": wd["total"], "need": BOCW_DAYS, "short_by": max(0, BOCW_DAYS - cons),
                 "enough": cons >= BOCW_DAYS, "window_start": wd["window_start"], "window_end": wd["window_end"]},
        "eshram": {"verdict": _verdict(esh), "checks": esh, "documents": DOCS["eshram"], "steps": STEPS["eshram"],
                   "links": OFFICIAL["eshram"], "registered": status["eshram"]["registered"]},
        "bocw": {"verdict": _verdict(boc), "checks": boc, "documents": DOCS["bocw"], "steps": STEPS["bocw"],
                 "board": board_info(state), "registered": status["bocw"]["registered"]},
        "csc_locator": OFFICIAL["csc_locator"], "checked_on": CHECKED_ON, "verify": True,
        "next": next_step(status, cons, esh_verdict=_verdict(esh)),
        "help": _help(conn, worker)}


def next_step(status: dict, cons: int, esh_verdict: str = "maybe") -> dict:
    """One meaningful next action for the home banner and the top of the screen."""
    bocw, esh = status["bocw"], status["eshram"]
    if bocw["registered"]:
        r = bocw["renewal"]["state"]
        if r in ("expired", "due7", "due30"):
            return {"kind": "renew", "scheme": "bocw"}
    if esh["registered"] and esh["renewal"]["state"] in ("expired", "due7", "due30"):
        return {"kind": "renew", "scheme": "eshram"}
    if not bocw["registered"] and cons >= BOCW_DAYS:
        return {"kind": "apply_bocw", "scheme": "bocw"}
    if not esh["registered"]:
        return {"kind": "eshram_now", "scheme": "eshram"}
    if not bocw["registered"]:
        return {"kind": "keep_logging", "scheme": "bocw", "short_by": BOCW_DAYS - cons}
    return {"kind": "all_set", "scheme": None}


def _help(conn, worker: dict) -> dict:
    from . import casework   # lazy: keeps import order simple
    links = casework.active_links(conn, worker["id"])
    return {"linked": bool(links), "org_name": links[0].get("org_name") if links else None}


# ====================================================================== alerts + reminders

def alerts(conn, worker: dict, today: Optional[date] = None) -> list:
    """What to tell this worker now (in-app banner and WhatsApp): renewal due in 30 / 7 days, expired,
    and "you now have 90 construction days, you can apply". Each: {kind, scheme, key, days_left?, date?, n?}."""
    today = today or today_ist()
    out = []
    status = get_status(conn, worker, True, today)
    for scheme in SCHEMES:
        s = status[scheme]
        if not s["registered"] or not s["expires_on"]:
            continue
        st, left = s["renewal"]["state"], s["renewal"]["days_left"]
        if st == "expired":
            out.append({"kind": "expired", "scheme": scheme, "key": s["expires_on"], "date": s["expires_on"], "days_left": left})
        elif st in ("due7", "due30"):
            out.append({"kind": "renew7" if st == "due7" else "renew30", "scheme": scheme, "key": s["expires_on"],
                        "date": s["expires_on"], "days_left": left})
    if not status["bocw"]["registered"]:
        cons = welfare.work_days(conn, worker, today)["construction"]
        if cons >= BOCW_DAYS:
            out.append({"kind": "apply90", "scheme": "bocw", "key": "90", "n": cons})
    return out


def alert_text(alert: dict, lang: str) -> str:
    sch = txt.scheme_name(alert["scheme"], lang)
    kind = alert["kind"]
    if kind == "apply90":
        return txt.tx("rem_apply90", lang, n=alert["n"])
    date_s = i18n.spoken_date(lang, alert.get("date"))
    if kind == "expired":
        return txt.tx("exp_past", lang, scheme=sch, date=date_s)
    return txt.tx("rem_renew7" if kind == "renew7" else "rem_renew30", lang, scheme=sch, date=date_s,
                  days=alert["days_left"])


def _quiet(now: datetime) -> bool:
    h = now.hour
    return h >= QUIET_FROM or h < QUIET_TO


def run_reminders(conn, now_ist: Optional[datetime] = None, limit: int = 100) -> dict:
    """WhatsApp pass, called at the end of whatsapp.run_reminders (the daily cron). Free-form text only,
    only inside the 24 h customer service window, only to active links (STOP unlinks), never in quiet
    hours (20:00 to 08:00 IST), at most one WhatsApp message per worker per day (shared with the
    overdue-wage reminder through wa_reminders), and each alert at most once (wreg_reminders).
    Reminder text never contains the registration number."""
    from . import whatsapp
    out = {"sent": 0, "skipped_quiet": 0, "skipped_window": 0, "skipped_dup": 0, "failed": 0}
    if not whatsapp.enabled():
        out["disabled"] = True
        return out
    now = now_ist or datetime.now(welfare.IST)
    if _quiet(now):
        out["skipped_quiet"] = 1
        return out
    today = now.date()
    day = date.today().isoformat()       # same key whatsapp.run_reminders uses for wa_reminders.day
    sent = 0
    links = conn.execute("SELECT l.* FROM wa_links l JOIN workers w ON w.id=l.worker_id "
                         "WHERE l.active=1 AND w.deletion_requested_at IS NULL ORDER BY l.id").fetchall()
    done = set()
    for l in links:
        wid = l["worker_id"]
        if wid in done:
            continue
        worker = db.get_worker(conn, wid)
        if not worker:
            continue
        if conn.execute("SELECT 1 AS x FROM wa_reminders WHERE worker_id=? AND day=?", (wid, day)).fetchone():
            out["skipped_dup"] += 1
            continue
        todo = [a for a in alerts(conn, worker, today)
                if not conn.execute("SELECT 1 AS x FROM wreg_reminders WHERE worker_id=? AND kind=? AND rkey=?",
                                    (wid, a["kind"] + ":" + a["scheme"], a["key"])).fetchone()]
        if not todo:
            continue
        try:
            in_window = bool(l["last_inbound_at"]) and \
                whatsapp.now_dt() - datetime.fromisoformat(l["last_inbound_at"]) < whatsapp.WINDOW
        except ValueError:
            in_window = False
        if not in_window:
            out["skipped_window"] += 1
            continue
        if sent >= limit:
            break
        a = todo[0]      # most urgent first: alerts() lists renewals before "apply"
        try:
            conn.insert("INSERT INTO wa_reminders (worker_id, wa_id, day, mode, sent_at) VALUES (?,?,?,?,?)",
                        (wid, l["wa_id"], day, "wreg", ledger.now_iso()))
        except Exception:
            out["skipped_dup"] += 1
            continue
        lang = l["language"] or worker.get("language") or "hi-IN"
        if whatsapp.send_text(l["wa_id"], alert_text(a, lang)):
            conn.insert("INSERT INTO wreg_reminders (worker_id, kind, rkey, sent_at) VALUES (?,?,?,?)",
                        (wid, a["kind"] + ":" + a["scheme"], a["key"], ledger.now_iso()))
            sent += 1
            out["sent"] += 1
            done.add(wid)
        else:
            conn.execute("DELETE FROM wa_reminders WHERE worker_id=? AND day=? AND mode=?", (wid, day, "wreg"))
            out["failed"] += 1
    return out


# ====================================================================== caseworker (read only)

def org_statuses(conn, org_id: str) -> dict:
    """{worker_id: {eshram:{...}, bocw:{...}}} for the workers linked to the org (masked numbers only)."""
    from . import casework
    ids = {l["worker_id"] for l in conn.execute(
        "SELECT worker_id FROM worker_org_links WHERE org_id=? AND revoked_at IS NULL", (casework.key(org_id),)).fetchall()}
    out = {}
    for wid in ids:
        w = db.get_worker(conn, wid)
        if w:
            out[wid] = get_status(conn, w, owner=False)
    return out


# ====================================================================== printable work record

def work_record(conn, worker: dict, today: Optional[date] = None) -> dict:
    """Construction days of the last 12 months from the ledger: one row per date, with the ledger entry
    number and the start of its hash. The worker's own record, not an official certificate."""
    today = today or today_ist()
    start = today - timedelta(days=welfare.WINDOW_DAYS - 1)
    types = welfare.work_type_map(conn, worker["id"])
    rows, seen = [], set()
    for e in ledger.list_entries(conn, worker["id"], newest_first=False):
        d = balance.parse_date(e.get("work_date"))
        if not d or d < start or d > today or not balance.is_work_day(e):
            continue
        if types.get(e.get("engagement_id"), "construction") != "construction" or e["work_date"] in seen:
            continue
        seen.add(e["work_date"])
        rows.append({"date": e["work_date"], "site": e.get("site"), "contractor": e.get("contractor"),
                     "entry_id": e["id"], "hash": (e.get("hash") or "")[:12]})
    rows.sort(key=lambda r: r["date"])
    return {"window_start": start.isoformat(), "window_end": today.isoformat(), "days": len(rows),
            "need": BOCW_DAYS, "enough": len(rows) >= BOCW_DAYS, "rows": rows}


def work_record_html(conn, worker: dict, today: Optional[date] = None) -> str:
    rec = work_record(conn, worker, today)
    wl = worker.get("language") or "en-IN"
    langs = [wl] if wl == "en-IN" else [wl, "en-IN"]
    B = lambda key: " / ".join(escape(txt.tx(key, c)) for c in langs)    # noqa: E731
    ver = ledger.verify(conn, worker["id"])
    body_rows = "".join(
        f"<tr><td>{n}</td><td>{escape(r['date'])}</td><td>{escape(' / '.join(x for x in (r['site'], r['contractor']) if x) or '-')}</td>"
        f"<td class='hash'>#{r['entry_id']} {escape(r['hash'])}</td></tr>" for n, r in enumerate(rec["rows"], 1))
    body = (f"<h1>{B('wr_title')}</h1>"
            f"<p style='border:2px solid #b45309;padding:8px;font-weight:700'>{B('wr_disclaimer')}</p>"
            f"<table class=\"kv\"><tr><td>{B('wr_name')}</td><td>{escape(worker['name'])}</td></tr>"
            f"<tr><td>{B('wr_period')}</td><td>{rec['window_start']} &rarr; {rec['window_end']}</td></tr>"
            f"<tr><td>{B('wr_total')}</td><td><b>{rec['days']}</b> <span class='vtag'>({B('wr_verify')}: {BOCW_DAYS})</span></td></tr></table>"
            f"<table><thead><tr><th>#</th><th>{B('wr_date')}</th><th>{B('wr_site')}</th><th>{B('wr_entry')}</th></tr></thead>"
            f"<tbody>{body_rows or '<tr><td colspan=4>-</td></tr>'}</tbody></table>"
            f"<table class=\"kv\"><tr><td>{escape(i18n.label('chain_valid', 'en-IN'))}</td>"
            f"<td>{'OK' if ver['valid'] else 'BROKEN'} ({ver['entries']})</td></tr>"
            f"<tr><td>{escape(i18n.label('head_hash', 'en-IN'))}</td><td class=\"hash\">{escape(ver['head_hash'])}</td></tr></table>"
            f"<table class=\"kv\"><tr><td style='height:80px'>{B('wr_sign')}</td><td>&nbsp;</td></tr></table>")
    return welfare._page(worker, txt.tx("wr_title", "en-IN"), body, langs)


# ====================================================================== voice tools

def _days(conn, worker) -> int:
    return welfare.work_days(conn, worker)["construction"]


def reg_status_tool(conn, worker: dict, args: dict) -> dict:
    """"When does my labour card expire?" Answers from the worker's own record."""
    scheme = "eshram" if (args or {}).get("scheme") == "eshram" else "bocw"
    s = get_status(conn, worker, True)[scheme]
    ui = {"go": "wreg"}
    if s["registered"] and s["expires_on"]:
        left = s["renewal"]["days_left"]
        if left < 0:
            speak = {c: txt.tx("exp_past", c, scheme=txt.scheme_name(scheme, c), date=i18n.spoken_date(c, s["expires_on"])) for c in txt.LANGS}
        else:
            speak = {c: txt.tx("exp_known", c, scheme=txt.scheme_name(scheme, c), date=i18n.spoken_date(c, s["expires_on"]), days=left)
                     for c in txt.LANGS}
    elif s["registered"]:
        speak = {c: txt.tx("exp_nodate", c, scheme=txt.scheme_name(scheme, c)) for c in txt.LANGS}
    else:
        n = _days(conn, worker)
        speak = {c: txt.tx("exp_none", c, scheme=txt.scheme_name(scheme, c), n=n) for c in txt.LANGS}
    return {"ok": True, "speak": speak, "ui": ui, "data": {"scheme": scheme, "status": s}}


def start_registration_tool(conn, worker: dict, args: dict) -> dict:
    """"I want to make an e-Shram card" / "make my labour card": opens the helper on that scheme."""
    scheme = "eshram" if (args or {}).get("scheme") == "eshram" else "bocw"
    n = _days(conn, worker)
    speak = {c: txt.tx("start_eshram" if scheme == "eshram" else "start_bocw", c, n=n) for c in txt.LANGS}
    return {"ok": True, "speak": speak, "ui": {"go": "wreg", "scheme": scheme}, "data": {"scheme": scheme, "days": n}}


_SCHEME_PARAM = {"type": "object", "properties": {"scheme": {"type": "string", "enum": list(SCHEMES),
                 "description": "eshram for e-Shram card, bocw for the construction workers' board (labour) card"}},
                 "required": []}

agent_tools.register(agent_tools.Tool(
    name="registration_status",
    description="Tell the worker whether their e-Shram or construction welfare board (labour card) registration "
                "is recorded and when it expires or needs renewal.",
    parameters=_SCHEME_PARAM, handler=reg_status_tool, group="legal",
    examples=["मेरा लेबर कार्ड कब खत्म होगा?", "Mera labour card kab khatam hoga", "When does my labour card expire?"]))

agent_tools.register(agent_tools.Tool(
    name="start_registration",
    description="The worker wants to get an e-Shram card or the construction welfare board (labour) card. Open the "
                "registration helper: eligibility, papers, steps.",
    parameters=_SCHEME_PARAM, handler=start_registration_tool, group="legal",
    examples=["ई-श्रम कार्ड बनवाना है", "E-Shram card banwana hai", "I want to register for the welfare board"]))
