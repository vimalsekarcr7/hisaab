"""Tamper-evident, append-only wage ledger.

Each entry stores `prev_hash` (hash of the worker's previous entry, or
"GENESIS-<worker_id>" for the first) and `hash = sha256(prev_hash + canonical
JSON of the entry fields)`. Editing or deleting any row breaks every later hash,
which `verify()` detects. There are deliberately no update/delete functions:
corrections are appended as new entries with notes "correction".
"""
import hashlib
import json
from datetime import date, datetime, timedelta, timezone
from typing import Optional

from . import balance, hooks, i18n, wages

# Fields that are covered by the hash (everything except id / hash / prev_hash).
HASHED_FIELDS = [
    "worker_id", "work_date", "site", "contractor", "start_time", "end_time", "hours",
    "amount_paid", "amount_pending", "advance", "notes", "transcript", "language",
    "latitude", "longitude", "expected_wage", "shortfall", "created_at",
]
NUMERIC = {"hours", "amount_paid", "amount_pending", "advance", "latitude", "longitude",
           "expected_wage", "shortfall"}


# Extension columns. EXT_FIELDS are stored on the row; since hash v2 they are covered by the
# hash too (see HASH_V2_EXTRA). v1 rows (hash_version 1) keep verifying with the v1 payload.
EXT_FIELDS = ["entry_type", "engagement_id", "audio_id", "meta", "hash_version", "amount"]
HASH_V2_EXTRA = ["entry_type", "engagement_id", "meta", "amount"]   # audio_id stays outside the hash
CURRENT_HASH_VERSION = 2

# Money-flow entry types (entries.entry_type). Where the money lives:
#   work/piece_work  hours/times + amount_paid / amount_pending (piece_work: amount = units x rate)
#   payment          amount_paid (money received on another day)
#   advance          advance (peshgi)
#   kharchi, deduction (reason in meta), withheld, settlement   amount
#   no_work, told_to_leave, note   nothing
ENTRY_TYPES = ("work", "piece_work", "payment", "advance", "kharchi", "deduction", "withheld",
               "no_work", "told_to_leave", "settlement", "note",
               "injury")  # welfare: injury log (amount 0, days lost in meta; no money)
# types that must carry a real figure; others (no_work, told_to_leave, settlement, note and any
# type another feature defines) skip the "needs content" rule.
ENTRY_TYPES_REQUIRING_CONTENT = {"work", "piece_work", "payment", "advance", "kharchi",
                                 "deduction", "withheld"}
MONEY_FIELDS = ("amount_paid", "amount_pending", "advance")


def _pos(v) -> bool:
    try:
        return float(v or 0) > 0
    except (TypeError, ValueError):
        return False


def entry_has_content(data: dict) -> bool:
    """Does this entry record something? Type-aware (work needs hours, times or money)."""
    t = data.get("entry_type") or "work"
    if t == "payment":
        return _pos(data.get("amount_paid")) or _pos(data.get("amount"))
    if t == "advance":
        return _pos(data.get("advance")) or _pos(data.get("amount"))
    if t in ("kharchi", "deduction", "withheld"):
        return _pos(data.get("amount"))
    if t == "piece_work":
        meta = data.get("meta") if isinstance(data.get("meta"), dict) else {}
        units = data.get("units") or meta.get("units")
        rate = data.get("rate") or meta.get("rate")
        return _pos(data.get("amount")) or (_pos(units) and (_pos(rate) or data.get("engagement_id")))
    return bool(data.get("hours") or (data.get("start_time") and data.get("end_time"))
                or any(_pos(data.get(k)) for k in MONEY_FIELDS))


def validate_entry(data: dict) -> None:
    """Raise HTTPException(422) for an invalid entry."""
    from fastapi import HTTPException
    if data.get("work_date"):
        try:
            date.fromisoformat(data["work_date"])
        except ValueError:
            raise HTTPException(422, "work_date must be YYYY-MM-DD")
    if data.get("amount") is not None:
        try:
            if float(data["amount"]) < 0:
                raise ValueError
        except (TypeError, ValueError):
            raise HTTPException(422, "amount must be a number >= 0")
    # The ledger is append-only, so refuse rows that record nothing.
    etype = data.get("entry_type") or "work"
    if etype in ENTRY_TYPES_REQUIRING_CONTENT and not entry_has_content(data):
        raise HTTPException(422, "entry needs hours, start and end time, or an amount")


def genesis(worker_id: int) -> str:
    return f"GENESIS-{worker_id}"


def canonical(entry: dict) -> str:
    """Canonical JSON of the hashed fields. hash_version 1: the original fields only.
    hash_version 2: also entry_type, engagement_id, meta and amount (and a version marker)."""
    payload = {}
    for f in HASHED_FIELDS:
        v = entry.get(f)
        if f in NUMERIC and v is not None:
            v = float(v)
        payload[f] = v
    if int(entry.get("hash_version") or 1) >= 2:
        eid = entry.get("engagement_id")
        amt = entry.get("amount")
        payload.update({
            "v": 2,
            "entry_type": entry.get("entry_type") or "work",
            "engagement_id": int(eid) if eid is not None else None,
            "meta": _meta_to_text(entry.get("meta")),
            "amount": float(amt) if amt is not None else None,
        })
    return json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def compute_hash(prev_hash: str, entry: dict) -> str:
    return hashlib.sha256((prev_hash + canonical(entry)).encode("utf-8")).hexdigest()


def now_iso() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def _head(conn, worker_id: int) -> str:
    row = conn.execute("SELECT hash FROM entries WHERE worker_id=? ORDER BY id DESC LIMIT 1",
                       (worker_id,)).fetchone()
    return row["hash"] if row else genesis(worker_id)


def _skill(conn, data: dict) -> str:  # rules: skill level chosen for the engagement (default unskilled)
    try:
        from . import rules
        return rules.skill_for(conn, data.get("engagement_id"))
    except Exception:
        return "unskilled"


def add_entry(conn, worker: dict, data: dict, created_at: Optional[str] = None) -> dict:
    """Validate wage, chain-hash and append one entry. Returns the stored row."""
    etype = data.get("entry_type") or "work"
    paid = float(data.get("amount_paid") or 0)
    pending = float(data.get("amount_pending") or 0)
    advance = float(data.get("advance") or 0)
    amount = data.get("amount")
    amount = float(amount) if amount not in (None, "") else None
    # keep one home for each kind of money (see ENTRY_TYPES)
    if etype == "payment" and not paid and amount:
        paid, amount = amount, None
    elif etype == "advance" and not advance and amount:
        advance, amount = amount, None
    elif etype in ("payment", "advance", "work", "no_work", "told_to_leave"):
        amount = None
    hours = data.get("hours")
    hours = float(hours) if hours is not None else None
    if etype in ("work", "piece_work"):
        min_daily = wages.min_daily_wage(conn, worker["city"], data.get("work_date"), _skill(conn, data))  # rules: table lookup, same figure by default
        check = wages.wage_check(min_daily, hours, paid + pending)
    else:
        check = {"expected": None, "shortfall": 0.0}

    entry = {
        "worker_id": worker["id"],
        "work_date": data.get("work_date") or date.today().isoformat(),
        "site": data.get("site"), "contractor": data.get("contractor"),
        "start_time": data.get("start_time"), "end_time": data.get("end_time"),
        "hours": hours, "amount_paid": paid, "amount_pending": pending, "advance": advance,
        "notes": data.get("notes"), "transcript": data.get("transcript") or "",
        "language": data.get("language") or worker["language"],
        "latitude": data.get("latitude"), "longitude": data.get("longitude"),
        "expected_wage": check["expected"], "shortfall": check["shortfall"],
        "created_at": created_at or now_iso(),
    }
    ext = {
        "entry_type": etype,
        "engagement_id": data.get("engagement_id"),
        "audio_id": data.get("audio_id"),
        "meta": _meta_to_text(data.get("meta")),
        "hash_version": CURRENT_HASH_VERSION,
        "amount": amount,
    }
    with conn.transaction():          # joins an outer transaction if there is one
        conn.lock_worker(worker["id"])  # serialise writers so the chain cannot fork
        prev = _head(conn, worker["id"])
        entry["prev_hash"] = prev
        entry["hash"] = compute_hash(prev, {**entry, **ext})
        cols = HASHED_FIELDS + ["prev_hash", "hash"]
        row = {**entry, **ext}
        all_cols = cols + EXT_FIELDS
        entry["id"] = conn.insert(
            f"INSERT INTO entries ({','.join(all_cols)}) VALUES ({','.join('?' * len(all_cols))})",
            [row[c] for c in all_cols])
    entry.update(ext)
    entry["meta"] = _meta_from_text(ext["meta"])
    return entry


def save_entry(conn, worker: dict, data: dict) -> dict:
    """The one way to save an entry: validate, run hooks, append, all in one transaction.
    Used by POST /api/entries and by voice-agent tools."""
    validate_entry(data)
    with conn.transaction():
        hooks.run_before_entry_save(conn, worker, data)
        validate_entry(data)  # hooks may have changed the data
        saved = add_entry(conn, worker, data)
        hooks.run_after_entry_save(conn, worker, saved)
    return saved


def _meta_to_text(meta) -> Optional[str]:
    if meta is None or meta == "":
        return None
    if isinstance(meta, str):       # normalise JSON text so hashing is stable across round trips
        try:
            meta = json.loads(meta)
        except ValueError:
            return meta
    return json.dumps(meta, ensure_ascii=False, sort_keys=True)


def _meta_from_text(text):
    if not text:
        return None
    try:
        return json.loads(text)
    except ValueError:
        return text


def list_entries(conn, worker_id: int, newest_first: bool = True) -> list:
    order = "DESC" if newest_first else "ASC"
    rows = conn.execute(f"SELECT * FROM entries WHERE worker_id=? ORDER BY id {order}",
                        (worker_id,)).fetchall()
    for r in rows:
        r["meta"] = _meta_from_text(r.get("meta"))
    return rows


def verify(conn, worker_id: int) -> dict:
    """Recompute the whole chain. broken_at is the id of the first bad entry."""
    prev = genesis(worker_id)
    rows = list_entries(conn, worker_id, newest_first=False)
    for r in rows:
        if r["prev_hash"] != prev or compute_hash(prev, r) != r["hash"]:
            return {"valid": False, "entries": len(rows), "broken_at": r["id"],
                    "head_hash": rows[-1]["hash"]}
        prev = r["hash"]
    return {"valid": True, "entries": len(rows), "broken_at": None, "head_hash": prev}


def _week_start(d: date) -> date:
    return d - timedelta(days=d.weekday())  # Monday


def weekly_breakdown(entries: list) -> list:
    """Group entries by ISO week (Mon-Sun), oldest week first."""
    weeks: dict = {}
    for e in entries:
        try:
            d = date.fromisoformat(e["work_date"])
        except ValueError:
            continue
        ws = _week_start(d)
        w = weeks.setdefault(ws, {"week_start": ws.isoformat(),
                                  "week_end": (ws + timedelta(days=6)).isoformat(),
                                  "dates": set(), "paid": 0.0, "pending": 0.0,
                                  "advance": 0.0, "shortfall": 0.0})
        if _is_work_day(e):
            w["dates"].add(e["work_date"])
        w["paid"] += e["amount_paid"] or 0
        w["pending"] += e["amount_pending"] or 0
        w["advance"] += e["advance"] or 0
        w["shortfall"] += e["shortfall"] or 0
    out = []
    for ws in sorted(weeks):
        w = weeks[ws]
        w["days"] = len(w.pop("dates"))
        for k in ("paid", "pending", "advance", "shortfall"):
            w[k] = round(w[k], 2)
        out.append(w)
    return out


def _is_work_day(e: dict) -> bool:
    """Real work only: not an advance-only row, payment, kharchi, no_work, ..."""
    return balance.is_work_day(e)


def summary(conn, worker: dict) -> dict:
    from . import engagements
    entries = list_entries(conn, worker["id"], newest_first=False)
    snap = engagements.snapshot(conn, worker, entries)
    o = snap["overall"]
    short = sum(e["shortfall"] or 0 for e in entries)
    data = {
        "days_worked": len({e["work_date"] for e in entries if _is_work_day(e)}),
        "total_hours": round(sum(e["hours"] or 0 for e in entries), 2),
        "total_earned": o["earned"],
        "total_paid": o["paid"],
        "total_pending": o["gross_pending"],   # earned and not yet paid
        "total_advance": o["advance"],
        # earned - paid - advances - kharchi - deductions; may be negative
        "net_owed": o["owed"],
        "total_kharchi": o["kharchi"], "total_deduction": o["deduction"],
        "total_withheld": o["withheld"], "no_work_days": o["no_work_days"],
        "total_shortfall": round(short, 2),
        "underpaid_days": sum(1 for e in entries if (e["shortfall"] or 0) > 0),
        "weeks": weekly_breakdown(entries),
        "chain_valid": verify(conn, worker["id"])["valid"],
        "engagements": snap["engagements"],
        "overdue": snap["overdue"],
        "advances": snap["advances"],
        "current_engagement_id": snap["current_engagement_id"],
    }
    from . import ledger_text
    spoken = i18n.spoken_summary(worker["language"], data)
    extra = []
    if data["total_kharchi"]:
        extra.append(ledger_text.tt(worker["language"], "kharchi_note", amt=ledger_text.money(data["total_kharchi"])))
    if data["total_deduction"]:
        extra.append(ledger_text.tt(worker["language"], "deduct_note", amt=ledger_text.money(data["total_deduction"])))
    if snap["overdue"]["amount"]:
        top = snap["overdue"]["engagements"][0]
        extra.append(ledger_text.overdue_text(worker["language"], top["engagement"], top["overdue"]))
    data["spoken_summary"] = " ".join([spoken] + extra)
    hooks.run_summary_extras(conn, worker, data)
    return data
