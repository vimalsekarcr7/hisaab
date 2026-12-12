"""Engagements (one contractor x one site), balances, auto-attach and the leave-site settlement.

An engagement is mutable bookkeeping (rate, wage period, status); the money trail itself lives in
the hash-chained `entries` (v2 hashes cover entries.engagement_id).
"""
import re
import unicodedata
from datetime import date, datetime, timezone
from typing import Optional

from fastapi import HTTPException

from . import balance, hooks, i18n, ledger, ledger_text

FIELDS = ("contractor_name", "contractor_phone", "principal_employer", "site_name", "site_address",
          "site_lat", "site_lng", "wage_rate", "rate_unit", "piece_unit", "piece_basis",
          "wage_period", "start_date", "end_date", "status")
RATE_UNITS = ("day", "piece")
STATUSES = ("active", "left", "settled")
DEFAULT_PERIOD = "weekly"          # what auto-created engagements use (most sites pay weekly)
# entry types that attach to / create an engagement
ATTACH_TYPES = set(ledger.ENTRY_TYPES) - {"note", "injury"}  # welfare: injury picks its own engagement

_TITLES = {"thekedar", "thekedaar", "contractor", "mestri", "maistry", "ji", "sir", "bhai", "seth",
           "ठेकेदार", "मेस्त्री", "जी", "ঠিকাদার", "ଠିକାଦାର", "மேஸ்திரி", "మేస్త్రి", "ಮೇಸ್ತ್ರಿ",
           "കരാറുകാരൻ", "site", "साइट", "সাইট", "ସାଇଟ", "சைட்", "సైట్", "ಸೈಟ್", "സൈറ്റ്"}


def norm_name(s: Optional[str]) -> str:
    """Comparable form of a contractor/site name: no titles, brackets or case."""
    if not s:
        return ""
    s = re.sub(r"\(.*?\)", " ", str(s)).casefold()
    words = [w for w in re.split(r"[\s,.;:।-]+", s) if w and w not in _TITLES]
    return " ".join(words)


_INDIC_VOWELS = {"A", "AA", "I", "II", "U", "UU", "E", "EE", "AI", "O", "OO", "AU", "R", "RR", "L", "LL"}
_LATIN_MAP = str.maketrans({"w": "v", "f": "p", "q": "k", "z": "j", "x": "ks", "c": "s"})


def _latin_skeleton(s: str) -> str:
    """Consonant skeleton of romanised text: no vowels/h/y, a few sound-alike letters merged."""
    s = "".join(ch for ch in s.lower().translate(_LATIN_MAP) if ch.isalpha() and ch not in "aeiouhy")
    return re.sub(r"(.)\1+", r"\1", s)


def sound_key(s: Optional[str]) -> str:
    """Script-independent key so 'Suresh', 'सुरेश', 'সুরেশ' and 'சுரேஷ்' compare equal ('srs').
    Indic letters are romanised from their Unicode names (e.g. DEVANAGARI LETTER SHA -> 'sh'),
    which follow the same scheme in every Indian script; vowel signs, viramas and marks drop out."""
    if not s:
        return ""
    out = []
    for ch in norm_name(s):
        if ch.isascii():
            out.append(ch)
            continue
        try:
            name = unicodedata.name(ch)
        except ValueError:
            continue
        if " LETTER " not in name or "VOWEL" in name:
            continue
        tok = name.rsplit(" ", 1)[-1]
        if tok in _INDIC_VOWELS:
            continue
        out.append(tok[:-1].lower() if tok.endswith("A") and len(tok) > 1 else tok.lower())
    return _latin_skeleton("".join(out))


def _same(a: str, b: str) -> bool:
    if not a or not b:
        return False
    if a == b or a.startswith(b + " ") or b.startswith(a + " "):
        return True
    # same name written in a different script (STT gives Devanagari, the LLM often Latin)
    ka, kb = sound_key(a), sound_key(b)
    if len(ka) >= 2 and ka == kb:
        return True
    # fix: first name in one script vs full name in another ("सुरेश" vs "Suresh Yadav"):
    # compare word by word, the shorter name must be the start of the longer one
    ta = [k for k in (sound_key(w) for w in a.split()) if k]
    tb = [k for k in (sound_key(w) for w in b.split()) if k]
    short, long_ = (ta, tb) if len(ta) <= len(tb) else (tb, ta)
    return bool(short) and len(short[0]) >= 2 and long_[:len(short)] == short


def now_iso() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


# ------------------------------------------------------------------ CRUD

def get(conn, worker_id: int, eid) -> Optional[dict]:
    try:
        eid = int(eid)
    except (TypeError, ValueError):
        return None
    return conn.execute("SELECT * FROM engagements WHERE id=? AND worker_id=?",
                        (eid, worker_id)).fetchone()


def list_for(conn, worker_id: int) -> list:
    return conn.execute("SELECT * FROM engagements WHERE worker_id=? ORDER BY id", (worker_id,)).fetchall()


def clean_fields(data: dict) -> dict:
    out = {}
    for k in FIELDS:
        if k not in data:
            continue
        v = data[k]
        if isinstance(v, str):
            v = v.strip() or None
        if k in ("wage_rate", "site_lat", "site_lng", "piece_basis") and v is not None:
            try:
                v = float(v)
            except (TypeError, ValueError):
                raise HTTPException(422, f"{k} must be a number")
            if k in ("wage_rate", "piece_basis") and v < 0:
                raise HTTPException(422, f"{k} must be >= 0")
        if k == "rate_unit" and v is not None and v not in RATE_UNITS:
            raise HTTPException(422, "rate_unit must be 'day' or 'piece'")
        if k == "wage_period" and v is not None and v not in balance.PERIODS:
            raise HTTPException(422, "wage_period must be daily, weekly, fortnightly or monthly")
        if k == "status" and v is not None and v not in STATUSES:
            raise HTTPException(422, "status must be active, left or settled")
        for dk in ("start_date", "end_date"):
            if k == dk and v:
                try:
                    date.fromisoformat(v)
                except ValueError:
                    raise HTTPException(422, f"{dk} must be YYYY-MM-DD")
        out[k] = v
    return out


def create(conn, worker_id: int, data: dict, make_current: bool = True) -> dict:
    f = clean_fields(data)
    f.setdefault("rate_unit", "day")
    f.setdefault("wage_period", DEFAULT_PERIOD)
    f.setdefault("status", "active")
    f.setdefault("piece_basis", 1)
    for k in ("rate_unit", "wage_period", "status", "piece_basis"):
        if f.get(k) is None:
            f[k] = {"rate_unit": "day", "wage_period": DEFAULT_PERIOD, "status": "active", "piece_basis": 1}[k]
    f.setdefault("start_date", date.today().isoformat())
    cols = ["worker_id", "is_current", "created_at"] + list(f)
    vals = [worker_id, 0, now_iso()] + [f[k] for k in f]
    with conn.transaction():
        eid = conn.insert(f"INSERT INTO engagements ({','.join(cols)}) VALUES ({','.join('?' * len(cols))})", vals)
        if make_current and f["status"] == "active":
            set_current(conn, worker_id, eid)
    return get(conn, worker_id, eid)


def update(conn, worker_id: int, eid: int, data: dict) -> dict:
    f = clean_fields(data)
    if f:
        sets = ",".join(f"{k}=?" for k in f)
        conn.execute(f"UPDATE engagements SET {sets} WHERE id=? AND worker_id=?",
                     list(f.values()) + [eid, worker_id])
        if f.get("status") in ("left", "settled"):
            conn.execute("UPDATE engagements SET is_current=0 WHERE id=?", (eid,))
            row = get(conn, worker_id, eid)
            if row and not row["end_date"]:
                conn.execute("UPDATE engagements SET end_date=? WHERE id=?", (date.today().isoformat(), eid))
    return get(conn, worker_id, eid)


def set_current(conn, worker_id: int, eid: int) -> dict:
    with conn.transaction():
        conn.execute("UPDATE engagements SET is_current=0 WHERE worker_id=?", (worker_id,))
        conn.execute("UPDATE engagements SET is_current=1 WHERE id=? AND worker_id=?", (eid, worker_id))
    return get(conn, worker_id, eid)


def current(conn, worker_id: int) -> Optional[dict]:
    rows = conn.execute("SELECT * FROM engagements WHERE worker_id=? AND status='active' "
                        "ORDER BY is_current DESC, id DESC LIMIT 1", (worker_id,)).fetchall()
    return rows[0] if rows and rows[0]["is_current"] else None


def label(eng: Optional[dict]) -> str:
    if not eng:
        return ""
    return " · ".join(x for x in (eng.get("contractor_name"), eng.get("site_name")) if x) or f"#{eng['id']}"


def find_match(conn, worker_id: int, contractor: Optional[str], site: Optional[str]) -> Optional[dict]:
    """Active engagement for the named contractor/site; with no name, the current one."""
    c, s = norm_name(contractor), norm_name(site)
    if not c and not s:
        return current(conn, worker_id)
    best = None
    for e in conn.execute("SELECT * FROM engagements WHERE worker_id=? AND status='active' ORDER BY id DESC",
                          (worker_id,)).fetchall():
        ec, es = norm_name(e["contractor_name"]), norm_name(e["site_name"])
        if c and not _same(c, ec):
            continue
        if s and es and not _same(s, es):
            continue
        if not c and not _same(s, es):
            continue
        score = (2 if (s and _same(s, es)) else 0) + (1 if e["is_current"] else 0)
        if best is None or score > best[0]:
            best = (score, e)
    return best[1] if best else None


# ------------------------------------------------------------------ hooks

def _fold_extras(data: dict, eng: Optional[dict]) -> None:
    """Move loose extraction keys (reason, units, rate...) into meta; price piece work."""
    meta = data.get("meta") if isinstance(data.get("meta"), dict) else {}
    meta = dict(meta)
    for k in ("reason", "units", "rate", "rate_basis", "piece_unit"):
        v = data.pop(k, None) if k in data else None
        if v not in (None, ""):
            meta.setdefault(k, v)
    if data.get("entry_type") == "piece_work":
        if eng and eng.get("rate_unit") == "piece":
            meta.setdefault("rate", eng.get("wage_rate"))
            meta.setdefault("rate_basis", eng.get("piece_basis") or 1)
            meta.setdefault("piece_unit", eng.get("piece_unit"))
        units, rate = balance.f(meta.get("units")), balance.f(meta.get("rate"))
        basis = balance.f(meta.get("rate_basis")) or 1.0
        meta["rate_basis"] = basis
        if not balance.f(data.get("amount")) and units > 0 and rate > 0:
            data["amount"] = round(units / basis * rate, 2)
    data["meta"] = {k: v for k, v in meta.items() if v is not None} or None


def before_save(conn, worker: dict, data: dict) -> None:
    """Attach the entry to an engagement (creating one for a new contractor/site)."""
    etype = data.get("entry_type") or "work"
    eng = None
    if data.get("engagement_id") not in (None, ""):
        eng = get(conn, worker["id"], data["engagement_id"])
        if not eng:
            raise HTTPException(422, "engagement not found for this worker")
        data["engagement_id"] = eng["id"]
    elif etype in ATTACH_TYPES:
        contractor, site = data.get("contractor"), data.get("site")
        eng = find_match(conn, worker["id"], contractor, site)
        if eng is None and (norm_name(contractor) or norm_name(site)):
            eng = create(conn, worker["id"], {
                "contractor_name": (contractor or "").strip() or None,
                "site_name": (site or "").strip() or None,
                "start_date": data.get("work_date") or date.today().isoformat()})
        if eng:
            data["engagement_id"] = eng["id"]
    if eng:
        data["contractor"] = data.get("contractor") or eng.get("contractor_name")
        data["site"] = data.get("site") or eng.get("site_name")
        # learn missing names from entries that mention them
        fill = {}
        if not eng.get("contractor_name") and data.get("contractor"):
            fill["contractor_name"] = data["contractor"]
        if not eng.get("site_name") and data.get("site"):
            fill["site_name"] = data["site"]
        if fill:
            update(conn, worker["id"], eng["id"], fill)
    _fold_extras(data, eng)


def after_save(conn, worker: dict, saved: dict) -> None:
    """told_to_leave / settlement end the engagement."""
    etype, eid = saved.get("entry_type"), saved.get("engagement_id")
    if not eid or etype not in ("told_to_leave", "settlement"):
        return
    eng = get(conn, worker["id"], eid)
    if not eng or eng["status"] != "active" and etype == "told_to_leave":
        return
    status = "left"
    if etype == "settlement":
        entries = [e for e in ledger.list_entries(conn, worker["id"], newest_first=False)
                   if e.get("engagement_id") == eid]
        if balance.compute_balance(entries, eng)["owed"] <= 0.5:
            status = "settled"
    conn.execute("UPDATE engagements SET status=?, end_date=?, is_current=0 WHERE id=?",
                 (status, saved.get("work_date"), eid))


hooks.before_entry_save.append(before_save)
hooks.after_entry_save.append(after_save)


# ------------------------------------------------------------------ snapshot (balances + overdue)

def _bucket_label(entries: list) -> dict:
    """Pseudo-engagement for entries saved before engagements existed."""
    c = next((e["contractor"] for e in entries if e.get("contractor")), None)
    s = next((e["site"] for e in entries if e.get("site")), None)
    return {"id": None, "contractor_name": c, "site_name": s, "status": "active", "wage_period": balance.LEGACY_PERIOD,
            "rate_unit": "day", "wage_rate": None, "legacy": True, "is_current": 0}


def snapshot(conn, worker: dict, entries: Optional[list] = None, today: Optional[date] = None) -> dict:
    """Per-engagement balances + overdue wages + advances, and the overall totals."""
    today = today or date.today()
    lang = worker["language"]
    if entries is None:
        entries = ledger.list_entries(conn, worker["id"], newest_first=False)
    groups = balance.group_by_engagement(entries)
    engs = list_for(conn, worker["id"])
    items, keys = [], ("earned", "paid", "advance", "kharchi", "deduction", "withheld", "owed", "gross_pending")
    overall = {k: 0.0 for k in keys}
    overall["no_work_days"] = 0
    overdue_rows, adv_total, adv_rows = [], 0.0, []
    buckets = [(e, groups.get(e["id"], [])) for e in engs]
    if groups.get(None):
        buckets.append((_bucket_label(groups[None]), groups[None]))
    for eng, ents in buckets:
        bal = balance.compute_balance(ents, eng)
        od = balance.compute_overdue(ents, eng if not eng.get("legacy") else None, today)
        adv = balance.outstanding_advances(ents, eng if not eng.get("legacy") else None)
        for k in keys:
            overall[k] += bal[k]
        overall["no_work_days"] += bal["no_work_days"]
        adv_total += adv
        item = {"engagement": eng, "id": eng["id"], "label": label(eng) or ledger_text.tt(lang, "who_default"),
                "balance": bal, "overdue": od, "advances_outstanding": adv,
                "spoken": ledger_text.balance_text(lang, eng, bal, od if od["amount"] else None)}
        if eng["status"] in ("left", "settled") and od["claim_arises"]:
            item["claim_deadline"] = od["limitation_until"]
        items.append(item)
        if od["amount"] > 0:
            overdue_rows.append({"engagement": eng, "overdue": od})
        if adv:
            adv_rows.append({"engagement_id": eng["id"], "label": item["label"], "outstanding": adv})
    overall = {k: round(v, 2) for k, v in overall.items()}
    overall["no_work_days"] = int(overall["no_work_days"])
    overdue_rows.sort(key=lambda r: -r["overdue"]["worst_days_overdue"])
    cur = next((e["id"] for e in engs if e["is_current"] and e["status"] == "active"), None)
    return {
        "engagements": items, "overall": overall, "current_engagement_id": cur,
        "overdue": {"amount": round(sum(r["overdue"]["amount"] for r in overdue_rows), 2),
                    "engagements": overdue_rows,
                    "claim_arises": min((r["overdue"]["claim_arises"] for r in overdue_rows), default=None),
                    "spoken": " ".join(ledger_text.overdue_text(lang, r["engagement"], r["overdue"])
                                       for r in overdue_rows) or ledger_text.tt(lang, "none_overdue")},
        "advances": {"outstanding_total": round(adv_total, 2), "by_engagement": adv_rows,
                     "note_key": "advance_osh", "note": ledger_text.tt(lang, "advance_osh"),
                     "verify": True, "section": "OSH Code s.65"},
    }


def item_for(snap: dict, eid) -> Optional[dict]:
    return next((i for i in snap["engagements"] if i["id"] == eid), None)


# ------------------------------------------------------------------ settlement ("before I leave")

def settlement_preview(conn, worker: dict, eid: int, end_date: Optional[str] = None,
                       today: Optional[date] = None) -> dict:
    eng = get(conn, worker["id"], eid)
    if not eng:
        raise HTTPException(404, "engagement not found")
    lang = worker["language"]
    end = date.fromisoformat(end_date) if end_date else (balance.parse_date(eng.get("end_date")) or date.today())
    ents = [e for e in ledger.list_entries(conn, worker["id"], newest_first=False) if e.get("engagement_id") == eid]
    leaving = {**eng, "status": "left", "end_date": end.isoformat()}
    bal = balance.compute_balance(ents, leaving)
    od = balance.compute_overdue(ents, leaving, today)
    pay_by = balance.add_working_days(end, 2)
    prev = {
        "engagement": eng, "engagement_id": eid, "end_date": end.isoformat(), "balance": bal, "overdue": od,
        "pay_by": pay_by.isoformat(), "pay_clock_working_days": 2,
        "certificate": {"reminder_key": "s_cert", "reminder": ledger_text.tt(lang, "s_cert"),
                        "section": "OSH Code s.56", "verify": True},
        "advances": {"outstanding": balance.outstanding_advances(ents, eng),
                     "note": ledger_text.tt(lang, "advance_osh"), "section": "OSH Code s.65", "verify": True},
        "already_settled": eng["status"] == "settled",
    }
    prev["spoken"] = ledger_text.settlement_text(lang, eng, prev)
    return prev


def settlement_commit(conn, worker: dict, eid: int, end_date: Optional[str] = None, received: float = 0,
                      transcript: str = "", language: Optional[str] = None) -> dict:
    """Record a settlement entry (and, via the after-save hook, mark the engagement left/settled)."""
    prev = settlement_preview(conn, worker, eid, end_date)
    b = prev["balance"]
    received = max(0.0, float(received or 0))
    data = {
        "entry_type": "settlement", "engagement_id": eid, "work_date": prev["end_date"],
        "amount": round(max(0.0, b["owed"]), 2), "amount_paid": received,
        "transcript": transcript or "", "language": language or worker["language"],
        "meta": {"earned": b["earned"], "paid": b["paid"], "advance": b["advance"], "kharchi": b["kharchi"],
                 "deduction": b["deduction"], "withheld": b["withheld"], "days": b["days"],
                 "owed_final": b["owed"], "pay_by": prev["pay_by"], "overdue": prev["overdue"]["amount"],
                 "certificate_reminded": True},
    }
    saved = ledger.save_entry(conn, worker, data)
    return {"entry": saved, "settlement": settlement_preview(conn, worker, eid, prev["end_date"]),
            "engagement": get(conn, worker["id"], eid)}
