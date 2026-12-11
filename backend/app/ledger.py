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

from . import hooks, i18n, wages

# Fields that are covered by the hash (everything except id / hash / prev_hash).
HASHED_FIELDS = [
    "worker_id", "work_date", "site", "contractor", "start_time", "end_time", "hours",
    "amount_paid", "amount_pending", "advance", "notes", "transcript", "language",
    "latitude", "longitude", "expected_wage", "shortfall", "created_at",
]
NUMERIC = {"hours", "amount_paid", "amount_pending", "advance", "latitude", "longitude",
           "expected_wage", "shortfall"}


# Extension columns: stored on the row but NOT covered by the hash (yet). If the ledger
# agent wants them tamper-evident they must version the hash payload (see FEATURE_CONTRACT.md).
EXT_FIELDS = ["entry_type", "engagement_id", "audio_id", "meta"]

# Entry types that must record something (hours, times or an amount) to be saved.
# Other types (advance, kharchi, deduction, settlement, no_work, note, ...) are defined
# by the ledger agent: extend ENTRY_TYPES and/or replace entry_has_content().
ENTRY_TYPES_REQUIRING_CONTENT = {"work"}
MONEY_FIELDS = ("amount_paid", "amount_pending", "advance")


def entry_has_content(data: dict) -> bool:
    """The default 'is this entry non-empty' rule for work entries."""
    return bool(data.get("hours") or (data.get("start_time") and data.get("end_time"))
                or any((data.get(k) or 0) > 0 for k in MONEY_FIELDS))


def validate_entry(data: dict) -> None:
    """Raise HTTPException(422) for an invalid entry. Extend here for new entry types."""
    from fastapi import HTTPException
    if data.get("work_date"):
        try:
            date.fromisoformat(data["work_date"])
        except ValueError:
            raise HTTPException(422, "work_date must be YYYY-MM-DD")
    # The ledger is append-only, so refuse rows that record nothing.
    etype = data.get("entry_type") or "work"
    if etype in ENTRY_TYPES_REQUIRING_CONTENT and not entry_has_content(data):
        raise HTTPException(422, "entry needs hours, start and end time, or an amount")


def genesis(worker_id: int) -> str:
    return f"GENESIS-{worker_id}"


def canonical(entry: dict) -> str:
    """Canonical JSON: only hashed fields, numbers normalised to float, sorted keys."""
    payload = {}
    for f in HASHED_FIELDS:
        v = entry.get(f)
        if f in NUMERIC and v is not None:
            v = float(v)
        payload[f] = v
    return json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def compute_hash(prev_hash: str, entry: dict) -> str:
    return hashlib.sha256((prev_hash + canonical(entry)).encode("utf-8")).hexdigest()


def now_iso() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def _head(conn, worker_id: int) -> str:
    row = conn.execute("SELECT hash FROM entries WHERE worker_id=? ORDER BY id DESC LIMIT 1",
                       (worker_id,)).fetchone()
    return row["hash"] if row else genesis(worker_id)


def add_entry(conn, worker: dict, data: dict, created_at: Optional[str] = None) -> dict:
    """Validate wage, chain-hash and append one entry. Returns the stored row."""
    paid = float(data.get("amount_paid") or 0)
    pending = float(data.get("amount_pending") or 0)
    advance = float(data.get("advance") or 0)
    hours = data.get("hours")
    hours = float(hours) if hours is not None else None
    min_daily = wages.city_info(worker["city"])["min_daily_wage"]
    check = wages.wage_check(min_daily, hours, paid + pending)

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
        "entry_type": data.get("entry_type") or "work",
        "engagement_id": data.get("engagement_id"),
        "audio_id": data.get("audio_id"),
        "meta": _meta_to_text(data.get("meta")),
    }
    with conn.transaction():          # joins an outer transaction if there is one
        conn.lock_worker(worker["id"])  # serialise writers so the chain cannot fork
        prev = _head(conn, worker["id"])
        entry["prev_hash"] = prev
        entry["hash"] = compute_hash(prev, entry)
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
    return meta if isinstance(meta, str) else json.dumps(meta, ensure_ascii=False, sort_keys=True)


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
    """An advance-only / correction row without hours or wages is not a work day."""
    return bool(e.get("hours")) or (e.get("amount_paid") or 0) > 0 or (e.get("amount_pending") or 0) > 0


def summary(conn, worker: dict) -> dict:
    entries = list_entries(conn, worker["id"], newest_first=False)
    paid = sum(e["amount_paid"] or 0 for e in entries)
    pending = sum(e["amount_pending"] or 0 for e in entries)
    advance = sum(e["advance"] or 0 for e in entries)
    short = sum(e["shortfall"] or 0 for e in entries)
    data = {
        "days_worked": len({e["work_date"] for e in entries if _is_work_day(e)}),
        "total_hours": round(sum(e["hours"] or 0 for e in entries), 2),
        "total_paid": round(paid, 2),
        "total_pending": round(pending, 2),
        "total_advance": round(advance, 2),
        # pending wages minus advances already taken; may be negative
        "net_owed": round(pending - advance, 2),
        "total_shortfall": round(short, 2),
        "underpaid_days": sum(1 for e in entries if (e["shortfall"] or 0) > 0),
        "weeks": weekly_breakdown(entries),
        "chain_valid": verify(conn, worker["id"])["valid"],
    }
    data["spoken_summary"] = i18n.spoken_summary(worker["language"], data)
    hooks.run_summary_extras(conn, worker, data)
    return data
