"""Casework domain logic: helpdesk links (worker consent), cases, metrics, claim context
(who's-who, s.17 overdue, evidence counts), referral directory. Pure functions over a db.Conn;
the HTTP layer is routes/casework.py, the printable documents are complaint.py and packet.py."""
import logging
from datetime import date, datetime, timezone
from statistics import median
from typing import Optional

from fastapi import HTTPException

from . import casework_text, db, ledger, wages

log = logging.getLogger("hisaab.casework")

STATUSES = ["new", "contacted", "mediation", "legal_notice", "claim_filed", "resolved",
            "closed_unresolved"]
CLOSED_STATUSES = ("resolved", "closed_unresolved")
OPEN_STATUSES = [s for s in STATUSES if s not in CLOSED_STATUSES]
SHARE_SCOPE = "profile,ledger,evidence,cases"   # what a linked helpdesk can see (shown at consent)


def now_iso() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def key(v) -> str:
    """Normalised org key: lower-case text ('' for none)."""
    return "" if v in (None, "") else str(v).strip().lower()


def cw_org(cw: dict) -> str:
    """The caseworker's org key: the org's lower-case code ('demo'), the same key identity uses
    for worker_org_links. Falls back to org_id only when no code is present."""
    for k in ("org", "org_code"):
        if cw.get(k) not in (None, ""):
            return key(cw[k])
    return key(cw.get("org_id"))


def cw_name(cw: dict) -> str:
    return cw.get("name") or "Caseworker"


def mask_phone(phone: Optional[str]) -> str:
    if not phone:
        return "-"
    digits = "".join(c for c in str(phone) if c.isdigit())
    return ("xxxxxx" + digits[-4:]) if len(digits) >= 4 else "xxxx"


def _flag(v) -> bool:
    return bool(v) and v not in (0, "0", "false", "False")


# ------------------------------------------------------------------ audit

def audit(conn, cw: dict, action: str, worker_id: Optional[int] = None,
          case_id: Optional[int] = None) -> None:
    """Record a caseworker read/write of worker data: own table plus identity.audit when present."""
    try:
        conn.insert("INSERT INTO casework_access_log (org_id, caseworker_id, worker_id, case_id, action, at) "
                    "VALUES (?,?,?,?,?,?)",
                    (cw_org(cw), str(cw.get("id")), worker_id, case_id, action, now_iso()))
    except Exception:
        log.exception("casework audit insert failed")
    # identity's audit log is what the worker sees in "who viewed my record"
    try:
        from . import identity
        detail = f"case {case_id}" if case_id else None
        identity.audit(conn, "caseworker", cw.get("id"), worker_id, action, detail, dedupe_seconds=60)
    except Exception:
        log.exception("identity.audit failed")


# ------------------------------------------------------------------ helpdesks and links

def list_helpdesks(conn) -> list:
    """Helpdesks shown in the worker app. Unlisted ones are only reachable by typing their code."""
    return conn.execute("SELECT id, code, name, city FROM helpdesks WHERE active=1 AND listed=1 "
                        "ORDER BY id").fetchall()


def find_helpdesk(conn, code: str) -> Optional[dict]:
    code = (code or "").strip().upper()
    if not code:
        return None
    return conn.execute("SELECT * FROM helpdesks WHERE upper(code)=? AND active=1", (code,)).fetchone()


def _org_key_for(conn, hd: dict) -> str:
    """The org key stored on links: the helpdesk's lower-case code, which is also the key
    identity.caseworker_can_access compares against (caseworker['org'])."""
    return key(hd.get("code") or hd["org_key"])


def org_name(conn, org_id: str) -> str:
    row = conn.execute("SELECT org_name FROM worker_org_links WHERE org_id=? AND org_name IS NOT NULL "
                       "ORDER BY id DESC LIMIT 1", (org_id,)).fetchone()
    if row and row["org_name"]:
        return row["org_name"]
    row = conn.execute("SELECT name FROM helpdesks WHERE org_key=?", (org_id,)).fetchone()
    return row["name"] if row else org_id


def active_links(conn, worker_id: int) -> list:
    return conn.execute("SELECT * FROM worker_org_links WHERE worker_id=? AND revoked_at IS NULL "
                        "ORDER BY id DESC", (worker_id,)).fetchall()


def is_linked(conn, worker_id: int, org_id: str) -> bool:
    return conn.execute("SELECT 1 AS x FROM worker_org_links WHERE worker_id=? AND org_id=? AND "
                        "revoked_at IS NULL", (worker_id, key(org_id))).fetchone() is not None


def link_worker(conn, worker: dict, code: str) -> dict:
    hd = find_helpdesk(conn, code)
    if not hd:
        raise HTTPException(404, "helpdesk code not found")
    org = _org_key_for(conn, hd)
    existing = conn.execute("SELECT * FROM worker_org_links WHERE worker_id=? AND org_id=? AND "
                            "revoked_at IS NULL", (worker["id"], org)).fetchone()
    if existing:
        return {**existing, "helpdesk": hd["name"], "already": True}
    link_id = conn.insert("INSERT INTO worker_org_links (worker_id, org_id, consented_at, org_name, scope) "
                          "VALUES (?,?,?,?,?)", (worker["id"], org, now_iso(), hd["name"], SHARE_SCOPE))
    row = conn.execute("SELECT * FROM worker_org_links WHERE id=?", (link_id,)).fetchone()
    return {**row, "helpdesk": hd["name"], "already": False}


def revoke_links(conn, worker_id: int, org_id: Optional[str] = None) -> int:
    sql = "UPDATE worker_org_links SET revoked_at=? WHERE worker_id=? AND revoked_at IS NULL"
    params = [now_iso(), worker_id]
    if org_id:
        sql += " AND org_id=?"
        params.append(key(org_id))
    return conn.execute(sql, params).rowcount


def link_view(conn, link: dict) -> dict:
    return {"id": link["id"], "org_id": link["org_id"], "org_name": link.get("org_name") or org_name(conn, link["org_id"]),
            "consented_at": link["consented_at"], "revoked_at": link.get("revoked_at"),
            "scope": (link.get("scope") or SHARE_SCOPE).split(",")}


# ------------------------------------------------------------------ bonded-labour indicators

def get_flags(conn, worker_id: int) -> dict:
    row = conn.execute("SELECT * FROM worker_flags WHERE worker_id=? ORDER BY id DESC LIMIT 1",
                       (worker_id,)).fetchone()
    flags = {"confinement": False, "documents_withheld": False, "debt_bondage": False}
    if row:
        for k in flags:
            flags[k] = _flag(row[k])
    flags["bonded"] = any(flags.values())
    return flags


def set_flags(conn, worker_id: int, confinement=False, documents_withheld=False, debt_bondage=False) -> dict:
    conn.insert("INSERT INTO worker_flags (worker_id, confinement, documents_withheld, debt_bondage, updated_at) "
                "VALUES (?,?,?,?,?)", (worker_id, int(bool(confinement)), int(bool(documents_withheld)),
                                       int(bool(debt_bondage)), now_iso()))
    return get_flags(conn, worker_id)


# ------------------------------------------------------------------ ledger facts

def _meta(e: dict) -> dict:
    m = e.get("meta")
    return m if isinstance(m, dict) else {}


def _walk(d: dict, depth: int = 0):
    for k, v in d.items():
        yield k, v
        if isinstance(v, dict) and depth < 2:
            yield from _walk(v, depth + 1)


def flag_reasons(e: dict) -> list:
    """Why an entry should be reviewed: low extraction confidence or edited after capture."""
    reasons = []
    for k, v in _walk(_meta(e)):
        lk = str(k).lower()
        if lk in ("confidence", "stt_confidence", "extraction_confidence", "amount_confidence"):
            try:
                if float(v) < 0.7:
                    reasons.append("low_confidence")
            except (TypeError, ValueError):
                pass
        elif lk in ("low_confidence", "needs_review", "flagged") and _flag(v):
            reasons.append("low_confidence")
        elif lk in ("edited", "was_edited", "corrected", "edited_fields", "edits", "edit_count") and _flag(v):
            reasons.append("edited")
    if (e.get("entry_type") == "correction") or str(e.get("notes") or "").strip().lower().startswith("correction"):
        reasons.append("edited")
    return sorted(set(reasons))


def overdue_info(entries: list, today: Optional[date] = None) -> dict:
    """Section 17: daily-rated wages fall due at the end of the shift, so pending money and any
    minimum-wage shortfall on a past work date is overdue from that date."""
    today = today or date.today()
    amount, oldest, rows = 0.0, None, 0
    for e in entries:
        due = (e.get("amount_pending") or 0) + (e.get("shortfall") or 0)
        if due <= 0:
            continue
        try:
            d = date.fromisoformat(e["work_date"])
        except (ValueError, TypeError):
            continue
        if d < today:
            amount += due
            rows += 1
            oldest = d if oldest is None or d < oldest else oldest
    limit = None
    if oldest:
        try:
            limit = oldest.replace(year=oldest.year + 3)
        except ValueError:   # 29 Feb
            limit = oldest.replace(year=oldest.year + 3, day=28)
    return {"amount": round(amount, 2), "oldest_due": oldest.isoformat() if oldest else None,
            "days_overdue": (today - oldest).days if oldest else 0,
            "limitation_until": limit.isoformat() if limit else None, "entries": rows}


def claim_amount(summary: dict) -> float:
    """What the worker claims: wages still pending plus the minimum-wage shortfall."""
    return round((summary.get("total_pending") or 0) + (summary.get("total_shortfall") or 0), 2)


def _first(row: dict, names: tuple):
    for n in names:
        v = row.get(n)
        if v not in (None, ""):
            return v
    return None


def engagement_info(conn, worker_id: int, entries: list, engagement_id: Optional[int] = None) -> dict:
    """Who employed the worker. Uses the ledger agent's `engagements` table when it exists
    (columns are matched by common names), else the contractor/site written on the entries."""
    out = {"contractor": None, "contractor_phone": None, "principal_employer": None, "site": None,
           "chain": None, "rate": None, "source": "entries", "engagement_id": None}
    try:
        rows = conn.execute("SELECT * FROM engagements WHERE worker_id=? ORDER BY id DESC",
                            (worker_id,)).fetchall()
    except Exception:
        rows = []
    if rows:
        row = next((r for r in rows if engagement_id and r["id"] == engagement_id), rows[0])
        out.update({
            "contractor": _first(row, ("contractor_name", "contractor")),
            "contractor_phone": _first(row, ("contractor_phone", "phone")),
            "principal_employer": _first(row, ("principal_employer", "principal_employer_name", "builder",
                                               "principal", "site_owner")),
            "site": _first(row, ("site_name", "site", "site_address")),
            "chain": _first(row, ("chain", "chain_above", "contractor_chain")),
            "rate": _first(row, ("wage_rate", "daily_rate", "rate", "agreed_rate")),
            "source": "engagement", "engagement_id": row["id"],
        })
    contractors = sorted({e["contractor"] for e in entries if e.get("contractor")})
    sites = sorted({e["site"] for e in entries if e.get("site")})
    if not out["contractor"] and contractors:
        out["contractor"] = ", ".join(contractors)
    if not out["site"] and sites:
        out["site"] = ", ".join(sites)
    if isinstance(out["chain"], (list, tuple)):
        out["chain"] = " > ".join(str(c) for c in out["chain"])
    return out


def _count_any(conn, tables: tuple, worker_id: int) -> int:
    for t in tables:
        try:
            r = conn.execute(f"SELECT COUNT(*) AS n FROM {t} WHERE worker_id=?", (worker_id,)).fetchone()
            return int(r["n"])
        except Exception:
            continue
    return 0


def evidence_counts(conn, worker_id: int, summary: Optional[dict] = None) -> dict:
    summary = summary or {}
    ev = summary.get("evidence_count")
    wit = summary.get("witness_count")
    # exact schemas from 020_evidence (no guessing: a failed query would abort a Postgres transaction)
    if ev is None:
        ev = conn.execute("SELECT COUNT(*) AS n FROM evidence WHERE worker_id=? AND withdrawn=0",
                          (worker_id,)).fetchone()["n"]
    if wit is None:
        wit = conn.execute("SELECT COUNT(*) AS n FROM witnesses WHERE worker_id=? AND confirmed_at IS NOT NULL",
                           (worker_id,)).fetchone()["n"]
    return {"evidence": int(ev or 0), "witnesses": int(wit or 0)}


def claim_context(conn, worker: dict, entries_old_first: list, summary: dict,
                  today: Optional[date] = None, engagement_id: Optional[int] = None) -> dict:
    """Everything the s.45 application and the case packet add on top of the ledger summary."""
    today = today or date.today()
    employer = engagement_info(conn, worker["id"], entries_old_first, engagement_id)
    last = entries_old_first[-1]["work_date"] if entries_old_first else today.isoformat()
    rate = wages.min_wage_for_city(conn, worker["city"], last)
    shortfall_notified = None
    if rate:
        shortfall_notified = round(sum(
            wages.wage_check(rate["total"], e["hours"], (e["amount_paid"] or 0) + (e["amount_pending"] or 0))["shortfall"]
            for e in entries_old_first if e.get("hours") is not None), 2)
    info = wages.city_info(worker["city"])
    flags = get_flags(conn, worker["id"])
    return {"employer": employer, "overdue": overdue_info(entries_old_first, today),
            "rate": rate, "shortfall_notified": shortfall_notified,
            "ledger_min_wage": info["min_daily_wage"], "flags": flags, "bonded": flags["bonded"],
            "counts": evidence_counts(conn, worker["id"], summary),
            "claimed": claim_amount(summary), "referrals": referrals_for(worker["city"]),
            "state": info["state"],
            "injuries": _injuries_for_packet(conn, worker)}  # welfare:


def _injuries_for_packet(conn, worker: dict) -> list:  # welfare:
    from . import welfare
    return welfare.list_injuries(conn, worker, "en-IN")


# ------------------------------------------------------------------ referral directory

_DISTRICT = {"Bengaluru": "Bengaluru Urban", "Hyderabad": "Hyderabad", "Chennai": "Chennai", "Kochi": "Ernakulam"}
_LABOUR_DEPT = {
    "Karnataka": ("Karnataka Labour Department (Labour Commissioner's office)", "https://labour.karnataka.gov.in"),
    "Telangana": ("Telangana Labour Department (Labour Commissioner's office)", "https://labour.telangana.gov.in"),
    "Tamil Nadu": ("Tamil Nadu Labour Department (Commissioner of Labour)", "https://labour.tn.gov.in"),
    "Kerala": ("Kerala Labour Department (Labour Commissioner's office)", "https://lc.kerala.gov.in"),
}
REFERRAL_KINDS = ("helpline", "legal_aid", "labour_dept", "dm_police")


def referrals_for(city: Optional[str]) -> list:
    """Help options for a destination city. Every entry carries verify=True: numbers and sites come
    from secondary sources and must be checked before use (see research notes)."""
    info = wages.city_info(city)
    district = _DISTRICT.get(info["name"], info["name"])
    dept_name, dept_url = _LABOUR_DEPT.get(info["state"], ("State Labour Department", None))
    return [
        {"kind": "helpline", "name": "India Labourline", "phone": "1800-833-9020", "url": None, "verify": True,
         "note": "Free helpline for wage disputes (tele-mediation, field mediation, legal notice). Number from 2021-22 sources; current status not confirmed."},
        {"kind": "legal_aid", "name": f"District Legal Services Authority, {district}", "phone": "15100",
         "url": None, "verify": True,
         "note": "Free legal services for industrial workmen (Legal Services Authorities Act, 1987, s.12(c)). 15100 is the NALSA helpline; confirm locally."},
        {"kind": "labour_dept", "name": f"{dept_name}, {info['name']}", "phone": None, "url": dept_url,
         "verify": True,
         "note": "Office of the Inspector-cum-Facilitator and the Section 45 Authority for your district; ask which office is notified."},
        {"kind": "dm_police", "name": f"District Magistrate (Collector) and police, {district}", "phone": None,
         "url": None, "verify": True,
         "note": "For bonded labour, confinement or confiscated documents: Bonded Labour System (Abolition) Act, 1976."},
    ]


# ------------------------------------------------------------------ cases

def _case_row(conn, case_id: int) -> Optional[dict]:
    return conn.execute("SELECT * FROM cases WHERE id=?", (case_id,)).fetchone()


def get_case(conn, case_id: int, org_id: Optional[str] = None) -> dict:
    c = _case_row(conn, case_id)
    if not c or (org_id is not None and c["org_id"] != key(org_id)):
        raise HTTPException(404, "case not found")
    return c


def _event(conn, case_id: int, kind: str, status=None, by=None, note=None, amount=None) -> None:
    conn.insert("INSERT INTO case_events (case_id, kind, status, by_name, note, amount, at) VALUES (?,?,?,?,?,?,?)",
                (case_id, kind, status, by, note, amount, now_iso()))


def open_case_for(conn, worker_id: int, org_id: str) -> Optional[dict]:
    return conn.execute("SELECT * FROM cases WHERE worker_id=? AND org_id=? AND status NOT IN ('resolved','closed_unresolved') "
                        "ORDER BY id DESC LIMIT 1", (worker_id, key(org_id))).fetchone()


def create_case(conn, worker: dict, org_id: str, by: str, source: str = "caseworker",
                title: Optional[str] = None, claimed: Optional[float] = None,
                engagement_id: Optional[int] = None, note: Optional[str] = None) -> dict:
    """Open a case for (worker, org). If one is already open the claimed amount is refreshed instead."""
    org_id = key(org_id)
    summ = ledger.summary(conn, worker)
    amount = claim_amount(summ) if claimed is None else round(float(claimed), 2)
    existing = open_case_for(conn, worker["id"], org_id)
    if existing:
        conn.execute("UPDATE cases SET claimed_amount=? WHERE id=?", (amount, existing["id"]))
        if note:
            add_note(conn, existing["id"], by, note)
        out = _case_row(conn, existing["id"])
        out["created"] = False
        return out
    if not title:
        rows = ledger.list_entries(conn, worker["id"], newest_first=False)
        emp = engagement_info(conn, worker["id"], rows, engagement_id)
        title = "Unpaid wages" + (f" - {emp['contractor']}" if emp.get("contractor") else "")
    with conn.transaction():
        case_id = conn.insert(
            "INSERT INTO cases (worker_id, org_id, engagement_id, title, claimed_amount, status, recovered_amount, "
            "opened_at, source, created_by) VALUES (?,?,?,?,?,?,?,?,?,?)",
            (worker["id"], org_id, engagement_id, title, amount, "new", 0, now_iso(), source, by))
        _event(conn, case_id, "created", "new", by, note)
        if note:
            add_note(conn, case_id, by, note)
    out = _case_row(conn, case_id)
    out["created"] = True
    return out


def add_note(conn, case_id: int, author: str, text: str) -> dict:
    text = (text or "").strip()
    if not text:
        raise HTTPException(422, "note text is empty")
    nid = conn.insert("INSERT INTO case_notes (case_id, author, text, at) VALUES (?,?,?,?)",
                      (case_id, author, text, now_iso()))
    return conn.execute("SELECT * FROM case_notes WHERE id=?", (nid,)).fetchone()


def set_status(conn, case_id: int, status: str, by: str, note: Optional[str] = None,
               next_action: Optional[str] = None, next_action_date: Optional[str] = None) -> dict:
    if status not in STATUSES:
        raise HTTPException(422, f"status must be one of {', '.join(STATUSES)}")
    if next_action_date:
        try:
            date.fromisoformat(next_action_date)
        except ValueError:
            raise HTTPException(422, "next_action_date must be YYYY-MM-DD")
    resolved_at = now_iso() if status in CLOSED_STATUSES else None
    with conn.transaction():
        conn.execute("UPDATE cases SET status=?, resolved_at=?, next_action=COALESCE(?, next_action), "
                     "next_action_date=COALESCE(?, next_action_date) WHERE id=?",
                     (status, resolved_at, next_action, next_action_date, case_id))
        _event(conn, case_id, "status", status, by, note)
        if note:
            add_note(conn, case_id, by, note)
    from . import claim  # claim: tell the worker (timeline + WhatsApp)
    claim.on_status_change(conn, case_id, status, by, next_action_date)  # claim:
    return _case_row(conn, case_id)


def record_outcome(conn, case_id: int, recovered: float, resolution: str, by: str,
                   status: Optional[str] = None) -> dict:
    status = status or "resolved"
    if status not in CLOSED_STATUSES:
        raise HTTPException(422, "outcome status must be resolved or closed_unresolved")
    if recovered is None or float(recovered) < 0:
        raise HTTPException(422, "recovered_amount must be 0 or more")
    with conn.transaction():
        conn.execute("UPDATE cases SET status=?, recovered_amount=?, resolution=?, resolved_at=? WHERE id=?",
                     (status, round(float(recovered), 2), resolution, now_iso(), case_id))
        _event(conn, case_id, "outcome", status, by, resolution, round(float(recovered), 2))
    return _case_row(conn, case_id)


def case_view(conn, c: dict, lang: Optional[str] = None) -> dict:
    w = db.get_worker(conn, c["worker_id"]) or {}
    out = dict(c)
    out["worker_name"] = w.get("name")
    out["worker_city"] = w.get("city")
    out["worker_language"] = w.get("language")
    out["worker_phone_masked"] = mask_phone(w.get("phone"))
    out["org_name"] = org_name(conn, c["org_id"])
    out["is_open"] = c["status"] not in CLOSED_STATUSES
    out["status_text"] = casework_text.status_text(c["status"], lang or w.get("language") or "en-IN")
    try:
        opened = datetime.fromisoformat(c["opened_at"])
        end = datetime.fromisoformat(c["resolved_at"]) if c.get("resolved_at") else datetime.now(timezone.utc)
        out["days_open"] = max(0, (end - opened).days)
    except (ValueError, TypeError):
        out["days_open"] = None
    return out


def list_cases(conn, org_id: str, status: Optional[str] = None, q: Optional[str] = None,
               worker_id: Optional[int] = None) -> list:
    sql = "SELECT * FROM cases WHERE org_id=?"
    params = [key(org_id)]
    if status == "open":
        sql += " AND status NOT IN ('resolved','closed_unresolved')"
    elif status == "closed":
        sql += " AND status IN ('resolved','closed_unresolved')"
    elif status:
        sql += " AND status=?"
        params.append(status)
    if worker_id:
        sql += " AND worker_id=?"
        params.append(worker_id)
    sql += " ORDER BY id DESC"
    out = [case_view(conn, c) for c in conn.execute(sql, params).fetchall()]
    if q:
        ql = q.strip().lower()
        out = [c for c in out if ql in (c["title"] or "").lower() or ql in (c["worker_name"] or "").lower()
               or ql == str(c["id"])]
    return out


def worker_cases(conn, worker_id: int, lang: str) -> list:
    rows = conn.execute("SELECT * FROM cases WHERE worker_id=? ORDER BY id DESC", (worker_id,)).fetchall()
    return [case_view(conn, c, lang) for c in rows]


def metrics(conn, org_id: str) -> dict:
    """Outcome metrics for one org: claimed vs recovered, recovery ratio over closed cases,
    median days to resolution, share resolved within 15 / 30 days, cases by status."""
    cases = conn.execute("SELECT * FROM cases WHERE org_id=?", (key(org_id),)).fetchall()
    by_status = {s: 0 for s in STATUSES}
    for c in cases:
        by_status[c["status"]] = by_status.get(c["status"], 0) + 1
    closed = [c for c in cases if c["status"] in CLOSED_STATUSES]
    claimed_all = sum(c["claimed_amount"] or 0 for c in cases)
    recovered_all = sum(c["recovered_amount"] or 0 for c in cases)
    claimed_closed = sum(c["claimed_amount"] or 0 for c in closed)
    recovered_closed = sum(c["recovered_amount"] or 0 for c in closed)
    days = []
    for c in cases:
        if c["status"] == "resolved" and c.get("resolved_at"):
            try:
                days.append(max(0, (datetime.fromisoformat(c["resolved_at"]) - datetime.fromisoformat(c["opened_at"])).days))
            except (ValueError, TypeError):
                pass
    n_res = by_status["resolved"]
    return {
        "total_cases": len(cases),
        "open_cases": sum(by_status[s] for s in OPEN_STATUSES),
        "closed_cases": len(closed),
        "claimed_total": round(claimed_all, 2),
        "recovered_total": round(recovered_all, 2),
        "claimed_closed": round(claimed_closed, 2),
        "recovered_closed": round(recovered_closed, 2),
        "recovery_ratio": round(recovered_closed / claimed_closed, 4) if claimed_closed else None,
        "median_days_to_resolution": median(days) if days else None,
        "resolved_within_15_days": round(sum(1 for d in days if d <= 15) / len(closed), 4) if closed else None,
        "resolved_within_30_days": round(sum(1 for d in days if d <= 30) / len(closed), 4) if closed else None,
        "fully_resolved_share": round(n_res / len(closed), 4) if closed else None,
        "by_status": by_status,
        "linked_workers": conn.execute("SELECT COUNT(DISTINCT worker_id) AS n FROM worker_org_links WHERE org_id=? "
                                       "AND revoked_at IS NULL", (key(org_id),)).fetchone()["n"],
    }


# ------------------------------------------------------------------ workers (caseworker view)

def linked_workers(conn, org_id: str) -> list:
    links = conn.execute("SELECT * FROM worker_org_links WHERE org_id=? AND revoked_at IS NULL ORDER BY id DESC",
                         (key(org_id),)).fetchall()
    out, seen = [], set()
    for l in links:
        if l["worker_id"] in seen:
            continue
        seen.add(l["worker_id"])
        w = db.get_worker(conn, l["worker_id"])
        if not w:
            continue
        last = conn.execute("SELECT work_date FROM entries WHERE worker_id=? ORDER BY id DESC LIMIT 1",
                            (w["id"],)).fetchone()
        n_cases = conn.execute("SELECT COUNT(*) AS n FROM cases WHERE worker_id=? AND org_id=?",
                               (w["id"], key(org_id))).fetchone()["n"]
        out.append({"id": w["id"], "name": w["name"], "language": w["language"], "city": w["city"],
                    "phone_masked": mask_phone(w.get("phone")), "last_entry": last["work_date"] if last else None,
                    "linked_since": l["consented_at"], "cases": n_cases})
    return out


def require_link(conn, worker_id: int, cw: dict) -> dict:
    """Caseworkers only see workers who linked to their org and have not revoked."""
    w = db.get_worker(conn, worker_id)
    if not w:
        raise HTTPException(404, "worker not found")
    if not is_linked(conn, worker_id, cw_org(cw)):
        raise HTTPException(403, "this worker has not shared their diary with your helpdesk")
    return w


def worker_detail(conn, worker: dict) -> dict:
    rows = ledger.list_entries(conn, worker["id"], newest_first=False)
    summ = ledger.summary(conn, worker)
    ver = ledger.verify(conn, worker["id"])
    entries = []
    for e in rows:
        reasons = flag_reasons(e)
        entries.append({"id": e["id"], "work_date": e["work_date"], "entry_type": e.get("entry_type"),
                        "site": e["site"], "contractor": e["contractor"], "hours": e["hours"],
                        "amount_paid": e["amount_paid"], "amount_pending": e["amount_pending"],
                        "advance": e["advance"], "shortfall": e["shortfall"], "notes": e["notes"],
                        "transcript": e["transcript"], "language": e["language"],
                        "created_at": e["created_at"], "hash": e["hash"], "flags": reasons})
    ctx = claim_context(conn, worker, rows, summ)
    from . import welfare  # welfare: injuries are visible to the linked caseworker
    return {"injuries": welfare.list_injuries(conn, worker, "en-IN"),  # welfare:
            "worker": {"id": worker["id"], "name": worker["name"], "language": worker["language"],
                       "city": worker["city"], "phone_masked": mask_phone(worker.get("phone")),
                       "created_at": worker["created_at"]},
            "summary": {k: v for k, v in summ.items() if k not in ("weeks",)},
            "verify": ver, "entries": entries, "flagged": [e for e in entries if e["flags"]],
            "context": {"employer": ctx["employer"], "overdue": ctx["overdue"], "rate": ctx["rate"],
                        "shortfall_notified": ctx["shortfall_notified"], "flags": ctx["flags"],
                        "counts": ctx["counts"], "claimed": ctx["claimed"], "state": ctx["state"]}}


# ------------------------------------------------------------------ demo data

def seed_demo(conn, worker: dict) -> None:
    """Link the demo worker to the demo helpdesk and add two cases so the dashboard has data."""
    # keyed on cases, not the link: identity's seed may already have linked the demo worker
    if conn.execute("SELECT 1 AS x FROM cases WHERE worker_id=?", (worker["id"],)).fetchone():
        return
    org = "demo"
    if not is_linked(conn, worker["id"], org):
        link_worker(conn, worker, "DEMO")
    case = create_case(conn, worker, org, "Demo caseworker", source="worker",
                       title="Unpaid wages - Suresh (thekedar)")
    set_status(conn, case["id"], "mediation", "Demo caseworker", "Called the contractor; he agreed to talk.",
               next_action="Follow-up call with the contractor", next_action_date=date.today().isoformat())
    from . import claim  # claim: one fictional demo hearing date
    claim.seed_demo(conn, case["id"], worker["id"])  # claim:
    old = conn.insert("INSERT INTO cases (worker_id, org_id, title, claimed_amount, status, recovered_amount, "
                      "opened_at, resolved_at, resolution, source, created_by) VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                      (worker["id"], org, "Earlier wage dispute (settled)", 4200, "resolved", 3500,
                       "2026-09-01T09:00:00+00:00", "2026-09-12T09:00:00+00:00",
                       "Contractor paid Rs 3500 after tele-mediation", "caseworker", "Demo caseworker"))
    _event(conn, old, "created", "new", "Demo caseworker")
    _event(conn, old, "outcome", "resolved", "Demo caseworker", "Contractor paid Rs 3500 after tele-mediation", 3500)


def ensure_demo() -> None:
    """Boot-time: give the demo worker (HS-1001, or the seeded Ramesh) the two demo cases if missing.
    Runs under a transaction-level advisory lock on Postgres so parallel boots do it once."""
    with db.get_conn() as conn:
        with conn.transaction():
            if conn.dialect == "postgres":
                conn.execute("SELECT pg_advisory_xact_lock(727276)")
            w = conn.execute("SELECT * FROM workers WHERE hisaab_id='HS-1001'").fetchone() or \
                conn.execute("SELECT * FROM workers WHERE name='Ramesh Kumar' ORDER BY id LIMIT 1").fetchone()
            if w:
                seed_demo(conn, w)
