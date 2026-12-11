"""chain: who the money passes through, what was promised, and how the real payments compare.

* chain_links     ordered intermediaries per engagement (principal employer > contractor > sub-contractor >
                  mukadam), name / role / optional phone / how paid.
* hiring_terms    "what was promised": where and when hired, who recruited, promised rate, advance and its
                  repayment, food / room / travel / deduction terms, expected duration, pay period. Versions are
                  append-only. A real capture also writes a hash-chained `note` ledger entry (meta.hiring_terms),
                  so the terms are sealed in the worker's ledger like any other record.
* mukadam lump sum  one payment for the whole gang, split per person through gang.py (equal by default,
                  editable). Every person's share is written by the normal team-entry path, so each member's own
                  ledger and the hash chain follow exactly the existing gang rules; the lump-sum facts sit in
                  entries.meta.lump (covered by the v2 hash).
* alerts          promised vs actual: rate below promise, advance recovered beyond the amount, deductions that
                  were not agreed, pay held beyond the agreed period, lump sums that fall short.
* signals         gentle bonded-labour indicators; they feed casework.worker_flags so the existing helpdesk
                  pathway shows them.
"""
import json
from datetime import date, datetime, timedelta, timezone
from html import escape
from typing import Optional

from fastapi import HTTPException

from . import balance, casework, chain_rules, chain_text, db, engagements, gang, i18n, ledger
from .chain_text import tt

ROLES = ("principal_employer", "contractor", "sub_contractor", "mukadam", "agent", "other")
HOW_PAID = ("cash", "upi", "lump", "other")
FOOD_VALUES = ("provided", "deducted", "worker")
REPAY = ("from_wages", "cash")
PERIODS = {"daily": 1, "weekly": 7, "fortnightly": 15, "monthly": 30}
ADVANCE_REASONS = ("advance", "peshgi", "recovery", "dadan", "एडवांस", "पेशगी", "दादन", "অগ্রিম", "দাদন")
REASON_WORDS = {
    "food": ("food", "khana", "khaana", "meal", "bhojan", "खाना", "खाने", "भोजन", "খাবার"),
    "room": ("room", "rent", "kamra", "kamre", "कमरा", "कमरे", "किराया", "रहना", "ঘর", "থাকা"),
    "travel": ("travel", "ticket", "train", "fare", "bhada", "सफर", "यात्रा", "भाड़ा", "ভাড়া"),
    "advance": ADVANCE_REASONS,
}
DEMO_NAMES = {"mukadam": "Rajesh (demo)", "sub": "Fictional sub-contractor (demo)"}


def now_iso() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def _f(v) -> float:
    try:
        return float(v or 0)
    except (TypeError, ValueError):
        return 0.0


def _num(v, label: str) -> Optional[float]:
    if v in (None, ""):
        return None
    try:
        f = float(v)
    except (TypeError, ValueError):
        raise HTTPException(422, f"{label} must be a number")
    if f < 0:
        raise HTTPException(422, f"{label} must be >= 0")
    return f


def _txt(v, n: int = 80) -> Optional[str]:
    s = " ".join(str(v).split()) if v not in (None, "") else ""
    return s[:n] or None


def current_engagement_id(conn, worker_id: int) -> Optional[int]:
    cur = engagements.current(conn, worker_id)
    return cur["id"] if cur else None


# ------------------------------------------------------------------ chain links

def link_view(r: dict, mask: bool = True) -> dict:
    return {"id": r["id"], "engagement_id": r["engagement_id"], "position": r["seq"], "role": r["role"],
            "name": r["name"], "phone": casework.mask_phone(r["phone"]) if mask and r.get("phone") else (r.get("phone") or None),
            "has_phone": bool(r.get("phone")), "how_paid": r["how_paid"], "is_demo": bool(r["is_demo"]),
            "created_at": r["created_at"]}


def list_links(conn, worker_id: int, engagement_id: Optional[int] = None, all_engagements: bool = False) -> list:
    rows = conn.execute("SELECT * FROM chain_links WHERE worker_id=? AND active=1 ORDER BY seq, id",
                        (worker_id,)).fetchall()
    if all_engagements or engagement_id is None:
        return rows
    return [r for r in rows if r["engagement_id"] in (None, engagement_id)]


def get_link(conn, worker_id: int, link_id) -> Optional[dict]:
    try:
        lid = int(link_id)
    except (TypeError, ValueError):
        return None
    return conn.execute("SELECT * FROM chain_links WHERE id=? AND worker_id=?", (lid, worker_id)).fetchone()


def _clean_link(data: dict, partial: bool = False) -> dict:
    out = {}
    if "name" in data or not partial:
        name = _txt(data.get("name"))
        if not name:
            raise HTTPException(422, "name is required (max 80 characters)")
        out["name"] = name
    if "role" in data or not partial:
        role = str(data.get("role") or "contractor").strip().lower().replace("-", "_").replace(" ", "_")
        if role not in ROLES:
            raise HTTPException(422, "role must be one of " + ", ".join(ROLES))
        out["role"] = role
    if "phone" in data:
        out["phone"] = _txt(data.get("phone"), 20)
    if "how_paid" in data:
        hp = data.get("how_paid")
        if hp not in (None, "") and hp not in HOW_PAID:
            raise HTTPException(422, "how_paid must be one of " + ", ".join(HOW_PAID))
        out["how_paid"] = hp or None
    if "position" in data and data["position"] not in (None, ""):
        try:
            out["seq"] = max(1, int(data["position"]))
        except (TypeError, ValueError):
            raise HTTPException(422, "position must be a number")
    return out


def add_link(conn, worker: dict, data: dict, is_demo: bool = False) -> dict:
    d = _clean_link(data)
    eid = data.get("engagement_id")
    if eid in (None, ""):
        eid = current_engagement_id(conn, worker["id"])
    elif not engagements.get(conn, worker["id"], eid):
        raise HTTPException(422, "engagement not found for this worker")
    same = [r for r in list_links(conn, worker["id"], eid, all_engagements=True) if r["engagement_id"] == eid]
    dup = next((r for r in same if r["name"].casefold() == d["name"].casefold() and r["role"] == d["role"]), None)
    if dup:
        return dup
    pos = d.get("seq") or (max([r["seq"] for r in same], default=0) + 1)
    with conn.transaction():
        for r in same:            # insert at `pos`: everyone from there moves down one place
            if r["seq"] >= pos:
                conn.execute("UPDATE chain_links SET seq=? WHERE id=?", (r["seq"] + 1, r["id"]))
        lid = conn.insert("INSERT INTO chain_links (worker_id, engagement_id, seq, role, name, phone, how_paid, "
                          "is_demo, active, created_at) VALUES (?,?,?,?,?,?,?,?,?,?)",
                          (worker["id"], eid, pos, d["role"], d["name"], d.get("phone"), d.get("how_paid"),
                           1 if is_demo else 0, 1, now_iso()))
    return get_link(conn, worker["id"], lid)


def update_link(conn, worker_id: int, link_id: int, patch: dict) -> dict:
    r = get_link(conn, worker_id, link_id)
    if not r or not r["active"]:
        raise HTTPException(404, "chain link not found")
    d = _clean_link(patch, partial=True)
    if d:
        sets = ", ".join(f"{k}=?" for k in d)
        conn.execute(f"UPDATE chain_links SET {sets} WHERE id=? AND worker_id=?", (*d.values(), r["id"], worker_id))
    return get_link(conn, worker_id, r["id"])


def remove_link(conn, worker_id: int, link_id: int) -> dict:
    r = get_link(conn, worker_id, link_id)
    if not r:
        raise HTTPException(404, "chain link not found")
    conn.execute("UPDATE chain_links SET active=0 WHERE id=? AND worker_id=?", (r["id"], worker_id))
    return get_link(conn, worker_id, r["id"])


def chain_line(links: list, lang: str) -> str:
    return " > ".join(f"{r['name']} ({tt(lang, 'role_' + r['role'])})" for r in links)


# ------------------------------------------------------------------ hiring terms ("what was promised")

TERM_FIELDS = ("source_village", "source_district", "source_state", "hired_on", "recruiter_name", "recruiter_role",
               "promised_rate", "rate_unit", "advance_amount", "repay_terms", "food", "food_deduction", "room", "travel",
               "deductions_agreed", "pay_period", "expected_days", "note")


def get_terms(conn, worker_id: int, engagement_id: Optional[int] = None) -> Optional[dict]:
    rows = conn.execute("SELECT * FROM hiring_terms WHERE worker_id=? AND active=1 ORDER BY id DESC",
                        (worker_id,)).fetchall()
    if engagement_id is not None:
        for r in rows:
            if r["engagement_id"] == engagement_id:
                return r
    return next((r for r in rows if r["engagement_id"] in (None, engagement_id)), rows[0] if rows else None)


def terms_data(r: Optional[dict]) -> dict:
    """Stored row -> plain dict of the term fields that have a value."""
    if not r:
        return {}
    out = {k: r.get(k) for k in TERM_FIELDS if r.get(k) not in (None, "")}
    if isinstance(out.get("deductions_agreed"), str):
        try:
            out["deductions_agreed"] = json.loads(out["deductions_agreed"])
        except ValueError:
            out["deductions_agreed"] = [out["deductions_agreed"]]
    return out


def clean_terms(data: dict) -> dict:
    out = {}
    for k in ("source_village", "source_district", "source_state", "recruiter_name", "note"):
        if data.get(k) not in (None, ""):
            out[k] = _txt(data[k], 200 if k == "note" else 80)
    if data.get("hired_on") not in (None, ""):
        try:
            out["hired_on"] = date.fromisoformat(str(data["hired_on"])[:10]).isoformat()
        except ValueError:
            raise HTTPException(422, "hired_on must be YYYY-MM-DD")
    role = data.get("recruiter_role")
    if role not in (None, ""):
        if role not in ROLES:
            raise HTTPException(422, "recruiter_role must be one of " + ", ".join(ROLES))
        out["recruiter_role"] = role
    for k in ("promised_rate", "advance_amount", "food_deduction"):
        v = _num(data.get(k), k)
        if v is not None:
            out[k] = v
    if data.get("rate_unit") not in (None, ""):
        if data["rate_unit"] not in ("day", "month", "piece"):
            raise HTTPException(422, "rate_unit must be day, month or piece")
        out["rate_unit"] = data["rate_unit"]
    elif "promised_rate" in out:
        out["rate_unit"] = "day"
    if data.get("repay_terms") not in (None, ""):
        if data["repay_terms"] not in REPAY:
            raise HTTPException(422, "repay_terms must be from_wages or cash")
        out["repay_terms"] = data["repay_terms"]
    for k in ("food", "room", "travel"):
        if data.get(k) not in (None, ""):
            if data[k] not in FOOD_VALUES + ("employer",):
                raise HTTPException(422, f"{k} must be provided, deducted or worker")
            out[k] = "provided" if data[k] == "employer" else data[k]
    if data.get("pay_period") not in (None, ""):
        if data["pay_period"] not in PERIODS:
            raise HTTPException(422, "pay_period must be daily, weekly, fortnightly or monthly")
        out["pay_period"] = data["pay_period"]
    if data.get("expected_days") not in (None, ""):
        try:
            n = int(float(data["expected_days"]))
        except (TypeError, ValueError):
            raise HTTPException(422, "expected_days must be a number")
        if not 0 < n <= 3650:
            raise HTTPException(422, "expected_days must be between 1 and 3650")
        out["expected_days"] = n
    agreed = data.get("deductions_agreed")
    if isinstance(agreed, str):
        agreed = [a.strip() for a in agreed.split(",") if a.strip()]
    if agreed is None:      # derive from what was said
        agreed = [k for k in ("food", "room", "travel") if out.get(k) == "deducted"]
        if out.get("repay_terms") == "from_wages":
            agreed.append("advance")
    if agreed:
        out["deductions_agreed"] = [str(a)[:30] for a in agreed][:10]
    if "food_deduction" in out and out.get("food") != "deducted":
        out["food"] = out.get("food") or "deducted"
    return out


def save_terms(conn, worker: dict, data: dict, transcript: str = "", engagement_id=None,
               is_demo: bool = False, write_entry: bool = True) -> dict:
    """New active version of the worker's hiring terms. Returns the stored row."""
    d = clean_terms(data)
    if not any(k in d for k in ("promised_rate", "advance_amount", "food", "room", "travel", "source_state",
                                "source_district", "source_village", "recruiter_name", "repay_terms", "expected_days")):
        raise HTTPException(422, "nothing to save: give the promised wage, the advance or a term")
    eid = engagement_id if engagement_id not in (None, "") else current_engagement_id(conn, worker["id"])
    if eid is not None and not engagements.get(conn, worker["id"], eid):
        raise HTTPException(422, "engagement not found for this worker")
    with conn.transaction():
        conn.lock_worker(worker["id"])
        entry = None
        if write_entry:
            entry = ledger.save_entry(conn, worker, {
                "entry_type": "note", "work_date": date.today().isoformat(), "engagement_id": eid,
                "notes": "Hiring terms (what was promised)", "transcript": transcript or "",
                "language": worker["language"], "meta": {"hiring_terms": d}})
        conn.execute("UPDATE hiring_terms SET active=0 WHERE worker_id=? AND active=1 AND "
                     "(engagement_id IS NULL OR engagement_id=?)", (worker["id"], eid if eid is not None else -1))
        cols = {k: d.get(k) for k in TERM_FIELDS}
        cols["deductions_agreed"] = json.dumps(d["deductions_agreed"]) if d.get("deductions_agreed") else None
        tid = conn.insert(
            "INSERT INTO hiring_terms (worker_id, engagement_id, entry_id, terms_hash, " + ", ".join(TERM_FIELDS)
            + ", is_demo, active, created_at) VALUES (?,?,?,?," + ",".join("?" * len(TERM_FIELDS)) + ",?,?,?)",
            (worker["id"], eid, entry["id"] if entry else None, entry["hash"] if entry else None,
             *[cols[k] for k in TERM_FIELDS], 1 if is_demo else 0, 1, now_iso()))
    return conn.execute("SELECT * FROM hiring_terms WHERE id=?", (tid,)).fetchone()


def terms_view(r: Optional[dict], lang: str) -> Optional[dict]:
    if not r:
        return None
    d = terms_data(r)
    out = {"id": r["id"], "engagement_id": r["engagement_id"], "entry_id": r["entry_id"], "terms_hash": r["terms_hash"],
           "created_at": r["created_at"], "is_demo": bool(r["is_demo"]), **d}
    out["place"] = ", ".join(x for x in (d.get("source_village"), d.get("source_district"), d.get("source_state")) if x)
    out["labels"] = {k: tt(lang, "f_" + d[k]) for k in ("food", "room", "travel") if d.get(k)}
    if d.get("repay_terms"):
        out["labels"]["repay_terms"] = tt(lang, "rep_" + d["repay_terms"])
    if d.get("pay_period"):
        out["labels"]["pay_period"] = tt(lang, "per_" + d["pay_period"])
    if d.get("recruiter_role"):
        out["labels"]["recruiter_role"] = tt(lang, "role_" + d["recruiter_role"])
    return out


def terms_readback(d: dict, lang: str) -> str:
    place = ""
    p = ", ".join(x for x in (d.get("source_village"), d.get("source_district"), d.get("source_state")) if x)
    if p:
        place = tt(lang, "terms_place", p=p)
    if d.get("promised_rate") is not None:
        rate = tt(lang, "terms_rate_month" if d.get("rate_unit") == "month" else "terms_rate", v=i18n.num(d["promised_rate"]))
    else:
        rate = tt(lang, "terms_none")
    adv = tt(lang, "terms_adv", v=i18n.num(d["advance_amount"])) if d.get("advance_amount") is not None else tt(lang, "terms_none")
    bits = []
    for k in ("food", "room", "travel"):
        if d.get(k):
            extra = f" ₹{i18n.num(d['food_deduction'])}" if k == "food" and d.get("food_deduction") else ""
            bits.append(f"{tt(lang, 'lbl_' + k)}: {tt(lang, 'f_' + d[k])}{extra}")
    if d.get("repay_terms"):
        bits.append(f"{tt(lang, 'c_adv')}: {tt(lang, 'rep_' + d['repay_terms'])}")
    if d.get("recruiter_name") or d.get("recruiter_role"):
        who = d.get("recruiter_name") or tt(lang, "role_" + d["recruiter_role"])
        bits.append(f"{tt(lang, 'c_by')}: {who}")
    extras = (" " + "; ".join(bits) + ".") if bits else ""
    return tt(lang, "terms_prev", place=place, rate=rate, adv=adv, extras=extras)


# ------------------------------------------------------------------ promised vs actual (alerts)

def _reason(e: dict) -> str:
    m = e.get("meta") if isinstance(e.get("meta"), dict) else {}
    return str(m.get("reason") or e.get("notes") or "").strip().lower()


def _reason_is(reason: str, kind: str) -> bool:
    return any(w in reason for w in REASON_WORDS[kind])


def alerts(conn, worker: dict, today: Optional[date] = None, entries: Optional[list] = None) -> dict:
    """Compare the ledger with what was promised. Returns {"has_terms", "alerts": [...]}; each alert has
    kind, severity, data and text in the worker's language plus all 8 (`texts`)."""
    today = today or date.today()
    t = get_terms(conn, worker["id"], current_engagement_id(conn, worker["id"]))
    entries = entries if entries is not None else ledger.list_entries(conn, worker["id"], newest_first=False)
    out = []

    def add(kind, severity, data, key):
        out.append({"kind": kind, "severity": severity, "data": data,
                    "text": tt(worker["language"], key, **data), "texts": chain_text.all_langs(key, **data)})
    # lump sums that fall short of the promised rate (they carry their own facts)
    lumps = [e for e in entries if isinstance(e.get("meta"), dict) and isinstance(e["meta"].get("lump"), dict)]
    short_days = [e for e in lumps if _f(e["meta"]["lump"].get("shortfall_each")) > 0]
    if short_days:
        first = short_days[0]["meta"]["lump"]
        add("lump_short", "warn", {"payer": first.get("payer") or tt(worker["language"], "mukadam_default"),
                                   "days": len(short_days), "rate": i18n.num(first.get("promised_rate")),
                                   "gap": i18n.num(sum(_f(e["meta"]["lump"]["shortfall_each"]) for e in short_days))},
            "a_lump")
    if not t:
        return {"has_terms": False, "alerts": out}
    d = terms_data(t)
    eid = t["engagement_id"]
    mine = [e for e in entries if eid is None or e.get("engagement_id") == eid]
    # 1. rate below the promised daily rate
    rate = _f(d.get("promised_rate"))
    if rate > 0 and d.get("rate_unit", "day") == "day":
        days, gap = 0, 0.0
        for e in mine:
            if (e.get("entry_type") or "work") != "work":
                continue
            earned = _f(e.get("amount_paid")) + _f(e.get("amount_pending"))
            if earned <= 0:
                continue
            hrs = _f(e.get("hours"))
            need = rate * min(hrs, 8) / 8 if hrs else rate
            if need - earned > 0.5:
                days += 1
                gap += need - earned
        if days:
            add("rate_below_promise", "warn", {"promised": i18n.num(rate), "days": days, "gap": i18n.num(round(gap))},
                "a_rate")
    # 2. advance recovered beyond the amount of the advance
    promised_adv = _f(d.get("advance_amount"))
    recovered = sum(_f(e.get("amount")) for e in mine if e.get("entry_type") == "deduction"
                    and any(w in _reason(e) for w in ADVANCE_REASONS))
    if promised_adv > 0 and recovered - promised_adv > 0.5:
        add("advance_over_recovered", "warn", {"advance": i18n.num(promised_adv), "recovered": i18n.num(recovered),
                                               "extra": i18n.num(recovered - promised_adv)}, "a_adv")
    # 3. deductions that were not agreed
    agreed = set(d.get("deductions_agreed") or [])
    by_reason: dict = {}
    for e in mine:
        if e.get("entry_type") != "deduction":
            continue
        r = _reason(e)
        if any(w in r for w in ADVANCE_REASONS):
            continue
        if any(_reason_is(r, k) for k in agreed if k in REASON_WORDS):
            continue
        by_reason[r or "-"] = by_reason.get(r or "-", 0.0) + _f(e.get("amount"))
    for r, amt in by_reason.items():
        add("deduction_not_agreed", "warn", {"amt": i18n.num(amt), "reason": r}, "a_ded")
    # 4. pay held beyond the agreed pay period
    period = d.get("pay_period")
    if period in PERIODS:
        held, oldest = 0.0, 0
        for e in mine:
            pend = _f(e.get("amount_pending"))
            wd = balance.parse_date(e.get("work_date"))
            if pend > 0 and wd:
                age = (today - wd).days
                if age > PERIODS[period]:
                    held += pend
                    oldest = max(oldest, age)
        if held > 0:
            add("held_beyond_period", "warn", {"amt": i18n.num(held), "days": oldest,
                                               "period": tt(worker["language"], "per_" + period)}, "a_held")
    return {"has_terms": True, "alerts": out}


# ------------------------------------------------------------------ mukadam lump sum

def _members_pick(conn, worker: dict, names: list, member_ids: list) -> list:
    members = gang.list_members(conn, worker["id"])
    picked = []
    for raw in member_ids or []:
        m = gang.get_member(conn, worker["id"], raw)
        if m and m["active"] and m["id"] not in [p["id"] for p in picked]:
            picked.append(m)
        elif not m:
            raise HTTPException(422, f"team member {raw} not found")
    for raw in names or []:
        low = str(raw).strip().casefold()
        if not low:
            continue
        hit = next((m for m in members if m["name"].casefold() == low), None) or next(
            (m for m in members if m["name"].casefold().startswith(low) or low.startswith(m["name"].casefold())), None)
        if not hit:
            rel = gang.canon_relation(raw)
            same = [m for m in members if m["relation"] == rel]
            hit = same[0] if len(same) == 1 else None
        if not hit:
            raise HTTPException(422, f"'{raw}' is not in your team; add them first")
        if hit["id"] not in [p["id"] for p in picked]:
            picked.append(hit)
    return picked


def plan_lump(conn, worker: dict, args: dict, today: Optional[date] = None) -> dict:
    """Work out who gets what from one lump sum. Nothing is written.
    args: total, people (head count including the worker), days (default 1), payer, members (names),
    member_ids, shares ({"me": total for me, "<member_id>": total for that person}, over all days), work_date."""
    today = today or date.today()
    total = _num(args.get("total"), "total")
    if not total or total <= 0:
        raise HTTPException(422, "total must be more than 0")
    try:
        people = int(float(args.get("people") or 0))
        days = int(float(args.get("days") or 1))
    except (TypeError, ValueError):
        raise HTTPException(422, "people and days must be numbers")
    if not 1 <= people <= 60:
        raise HTTPException(422, "people must be between 1 and 60")
    if not 1 <= days <= 14:
        raise HTTPException(422, "days must be between 1 and 14")
    wd = args.get("work_date") or today.isoformat()
    try:
        last_day = date.fromisoformat(wd)
    except ValueError:
        raise HTTPException(422, "work_date must be YYYY-MM-DD")
    members = gang.list_members(conn, worker["id"])
    picked = _members_pick(conn, worker, args.get("members") or [], args.get("member_ids") or [])
    if not picked:
        if people - 1 >= len(members):
            picked = list(members)
        elif people > 1:
            raise HTTPException(422, "lump_need_names")
    if len(picked) > people - 1:
        raise HTTPException(422, f"you named {len(picked) + 1} people but the payment was for {people}")
    unnamed = people - 1 - len(picked)
    named = [{"key": "me", "name": None, "member": None}] + [{"key": str(m["id"]), "name": m["name"], "member": m}
                                                          for m in picked]
    raw_shares = {str(k): v for k, v in (args.get("shares") or {}).items()}
    bad = set(raw_shares) - {p["key"] for p in named}
    if bad:
        raise HTTPException(422, "shares for people not in this payment: " + ", ".join(sorted(bad)))
    equal = gang.split_amount(total, people)           # whole rupees, odd rupees to the first people
    totals = {}
    custom = bool(raw_shares)
    if custom:
        fixed = sum(_f(v) for v in raw_shares.values())
        if fixed > total + 0.005:
            raise HTTPException(422, "shares add up to more than the amount paid")
        rest = round(total - fixed, 2)
        free = [p for p in named if p["key"] not in raw_shares]
        n_free = len(free) + unnamed
        if n_free == 0 and abs(rest) > 0.005:
            raise HTTPException(422, f"shares must add up to {total:g}")
        parts = gang.split_amount(max(rest, 0), n_free) if n_free else []
        for p in named:
            totals[p["key"]] = round(_f(raw_shares[p["key"]]), 2) if p["key"] in raw_shares else parts.pop(0)
        unnamed_total = round(sum(parts), 2)
    else:
        for i, p in enumerate(named):
            totals[p["key"]] = equal[i]
        unnamed_total = round(sum(equal[len(named):]), 2)
    day_totals = gang.split_amount(total, days)
    # each named person's share per day (their own total spread over the days)
    per_day = {k: gang.split_amount(v, days) for k, v in totals.items()}
    unnamed_day = gang.split_amount(unnamed_total, days) if unnamed_total else [0.0] * days
    # promised rate
    t = get_terms(conn, worker["id"], args.get("engagement_id") or current_engagement_id(conn, worker["id"]))
    promised = None
    if t and t.get("rate_unit") in (None, "day") and _f(t.get("promised_rate")) > 0:
        promised = _f(t["promised_rate"])
    else:
        eng = engagements.current(conn, worker["id"])
        if eng and (eng.get("rate_unit") or "day") == "day" and _f(eng.get("wage_rate")) > 0:
            promised = _f(eng["wage_rate"])
    each = round(total / people / days, 2)
    shortfall_each = round(max(0.0, promised - each), 2) if promised else 0.0
    persons = []
    for p in named:
        short = round(max(0.0, promised * days - totals[p["key"]]), 2) if promised else 0.0
        persons.append({"key": p["key"], "member_id": p["member"]["id"] if p["member"] else None,
                        "name": p["name"], "is_me": p["key"] == "me", "total": totals[p["key"]],
                        "per_day": per_day[p["key"]], "shortfall": short})
    return {"total": total, "people": people, "days": days, "work_date": last_day.isoformat(), "custom": custom,
            "persons": persons, "unnamed": unnamed, "unnamed_total": unnamed_total, "unnamed_day": unnamed_day,
            "day_totals": day_totals, "promised_rate": promised, "each": each, "shortfall_each": shortfall_each,
            "shortfall_total": round(shortfall_each * people * days, 2),
            "payer": _txt(args.get("payer")) or _txt(args.get("mukadam"))}


def ensure_payer(conn, worker: dict, name: Optional[str]) -> dict:
    """The mukadam link for this payment (created when new, so the chain stays complete)."""
    eid = current_engagement_id(conn, worker["id"])
    links = [r for r in list_links(conn, worker["id"], eid) if r["role"] == "mukadam"]
    if name:
        hit = next((r for r in links if r["name"].casefold() == name.casefold()), None)
        if hit:
            return hit
    elif links:
        return links[-1]
    return add_link(conn, worker, {"name": name or tt(worker["language"], "mukadam_default"), "role": "mukadam",
                                   "how_paid": "lump", "engagement_id": eid})


def commit_lump(conn, worker: dict, plan: dict, transcript: str = "", lang: Optional[str] = None) -> list:
    """Write one team work entry per day through ledger.save_entry (gang hooks split it per member, seal the
    allocation in the hashed meta and write each member's entry_members row)."""
    lang = lang or worker["language"]
    saved = []
    last = date.fromisoformat(plan["work_date"])
    ids = [p["member_id"] for p in plan["persons"] if p["member_id"]]
    eid = current_engagement_id(conn, worker["id"])
    with conn.transaction():
        payer = ensure_payer(conn, worker, plan.get("payer"))
        for i in range(plan["days"]):
            day = last - timedelta(days=plan["days"] - 1 - i)
            paid_each = {p["key"]: p["per_day"][i] for p in plan["persons"]}
            named_total = round(sum(paid_each.values()), 2)
            lump = {"payer": payer["name"], "payer_role": payer["role"], "link_id": payer["id"],
                    "total": plan["total"], "day_total": plan["day_totals"][i], "people": plan["people"],
                    "days": plan["days"], "day": i + 1, "unnamed": plan["unnamed"],
                    "unnamed_amount": plan["unnamed_day"][i], "promised_rate": plan["promised_rate"],
                    "each": plan["each"], "shortfall_each": plan["shortfall_each"]}
            entry = {"worker_id": worker["id"], "entry_type": "work", "work_date": day.isoformat(),
                     "amount_paid": named_total, "amount_pending": 0, "hours": None, "language": lang,
                     "transcript": transcript or "", "engagement_id": eid, "meta": {"lump": lump},
                     "team": {"member_ids": ids, "shares": {p["key"]: {"paid": paid_each[p["key"]]}
                                                            for p in plan["persons"]}}}
            saved.append(ledger.save_entry(conn, worker, entry))
    return saved


def lump_readback(plan: dict, lang: str) -> str:
    parts = []
    for p in plan["persons"]:
        parts.append(f"{tt(lang, 'who_me') if p['is_me'] else p['name']} ₹{i18n.num(p['total'])}")
    shares = ", ".join(parts)
    short = tt(lang, "lump_short", rate=i18n.num(plan["promised_rate"]), each=i18n.num(plan["shortfall_each"])) \
        if plan["shortfall_each"] > 0 else ""
    if plan["unnamed"]:
        short += tt(lang, "lump_unnamed", u=plan["unnamed"], amt=i18n.num(plan["unnamed_total"]))
    return tt(lang, "lump_prev", payer=plan.get("payer") or tt(lang, "mukadam_default"), n=plan["people"],
              days=plan["days"], total=i18n.num(plan["total"]), shares=shares, short=short)


# ------------------------------------------------------------------ bonded-labour signals

_FLAG_OF = {"advance_tied": "debt_bondage", "documents_withheld": "documents_withheld",
            "phone_withheld": "documents_withheld", "not_free_to_leave": "confinement"}
LAW = {
    "act": "Bonded Labour System (Abolition) Act, 1976",
    "verify": "General wording only. Verify with a lawyer or the helpdesk before relying on it.",
}


def active_signals(conn, worker_id: int) -> list:
    return [r["kind"] for r in conn.execute(
        "SELECT kind FROM chain_signals WHERE worker_id=? AND active=1 ORDER BY id", (worker_id,)).fetchall()]


def add_signals(conn, worker: dict, kinds: list, source: str = "worker") -> list:
    bad = [k for k in kinds if k not in chain_rules.SIGNALS]
    if bad:
        raise HTTPException(422, "unknown signal: " + ", ".join(bad))
    have = set(active_signals(conn, worker["id"]))
    with conn.transaction():
        for k in kinds:
            if k not in have:
                conn.insert("INSERT INTO chain_signals (worker_id, kind, source, active, created_at) VALUES (?,?,?,?,?)",
                            (worker["id"], k, source, 1, now_iso()))
        flags = casework.get_flags(conn, worker["id"])      # the helpdesk pathway reads worker_flags
        want = {"confinement": flags["confinement"], "documents_withheld": flags["documents_withheld"],
                "debt_bondage": flags["debt_bondage"]}
        for k in kinds:
            if k in _FLAG_OF:
                want[_FLAG_OF[k]] = True
        if want != {k: flags[k] for k in want}:
            casework.set_flags(conn, worker["id"], **want)
    return active_signals(conn, worker["id"])


def clear_signals(conn, worker_id: int) -> None:
    conn.execute("UPDATE chain_signals SET active=0 WHERE worker_id=? AND active=1", (worker_id,))


UNPAID_DAYS = 45      # derived sign: wages that stay unpaid this long


def red_flags(conn, worker: dict, today: Optional[date] = None) -> dict:
    """Is the bonded-labour screen warranted? Only worker-reported signs (or helpdesk flags) and wages
    unpaid for a very long time count; an ordinary late payment never does."""
    signals = active_signals(conn, worker["id"])
    flags = casework.get_flags(conn, worker["id"])
    derived = []
    snap = engagements.snapshot(conn, worker, today=today)
    worst = max((r["overdue"]["worst_days_overdue"] for r in snap["overdue"]["engagements"]), default=0)
    if worst >= UNPAID_DAYS and "unpaid_long" not in signals:
        derived.append("unpaid_long")
    allk = signals + derived
    return {"active": bool(allk) or bool(flags["bonded"]), "signals": allk, "derived": derived, "flags": flags,
            "worst_days_overdue": worst, "law": LAW,
            "spoken": {lang: tt(lang, "bonded_calm") for lang in chain_text.LANGS}}


def discreet(conn, worker_id: int) -> bool:
    try:
        from . import identity
        cr = identity.credentials(conn, worker_id)
        return bool(cr and cr.get("discreet"))
    except Exception:
        return False


# ------------------------------------------------------------------ complaint / packet section

def _kv(rows: list) -> str:
    return "<table class='kv'>" + "".join(f"<tr><td>{escape(k)}</td><td>{v}</td></tr>" for k, v in rows if v) + "</table>"


def section_html(conn, worker: dict, lang: str = "en-IN") -> str:
    """'Chain of contractors and what was promised'. Empty when nothing is recorded. Additive: it never
    touches the proof agent's 'who the employer is' section."""
    eid = current_engagement_id(conn, worker["id"])
    links = list_links(conn, worker["id"], eid)
    t = get_terms(conn, worker["id"], eid)
    al = alerts(conn, worker)
    if not links and not t and not al["alerts"]:
        return ""
    L = lambda k: escape(tt(lang, k))
    title = escape(tt(lang, "c_title")) + ("" if i18n.short(lang) == "en" else f" / {escape(tt('en-IN', 'c_title'))}")
    out = [f"<h2>{title}</h2>"]
    if links:
        rows = "".join(f"<tr><td class='n'>{i}</td><td>{L('role_' + r['role'])}</td><td><b>{escape(r['name'])}</b></td>"
                       f"<td>{escape(casework.mask_phone(r['phone'])) if r.get('phone') else '-'}</td>"
                       f"<td>{L('how_' + r['how_paid']) if r.get('how_paid') else '-'}</td></tr>"
                       for i, r in enumerate(links, 1))
        out.append(f"<h3>{L('c_chain')}</h3><table><thead><tr><th class='n'>#</th><th>{L('c_role')}</th><th>{L('c_name')}</th>"
                   f"<th>{L('c_phone')}</th><th>{L('c_how')}</th></tr></thead><tbody>{rows}</tbody></table>")
    if t:
        d = terms_data(t)
        v = terms_view(t, lang)
        unit = tt(lang, "unit_" + (d.get("rate_unit") or "day"))
        rows = [
            (tt(lang, "c_from"), escape(v["place"]) + (f" ({escape(d['hired_on'])})" if d.get("hired_on") else "")),
            (tt(lang, "c_by"), escape(" - ".join(x for x in (d.get("recruiter_name"), v["labels"].get("recruiter_role")) if x))),
            (tt(lang, "c_rate"), f"<b>₹{i18n.num(d['promised_rate'])}</b> {escape(unit)}" if d.get("promised_rate") else ""),
            (tt(lang, "c_adv"), (f"₹{i18n.num(d['advance_amount'])}" if d.get("advance_amount") is not None else "")
             + (f" - {escape(v['labels']['repay_terms'])}" if d.get("repay_terms") else "")),
        ]
        for k in ("food", "room", "travel"):
            if d.get(k):
                extra = f" (₹{i18n.num(d['food_deduction'])})" if k == "food" and d.get("food_deduction") else ""
                rows.append((tt(lang, "lbl_" + k), escape(v["labels"][k]) + extra))
        if d.get("expected_days"):
            rows.append((tt(lang, "c_days"), f"{d['expected_days']} {escape(tt(lang, 'unit_days'))}"))
        out.append(f"<h3>{L('c_promised')}</h3>{_kv(rows)}")
    if al["alerts"]:
        out.append(f"<h3>{L('c_vs')}</h3><ul class='law'>" + "".join(
            f"<li>{escape(a['texts'].get(lang) or a['text'])}</li>" for a in al["alerts"]) + "</ul>")
    out.append(f"<p class='note'>{L('c_note')}</p>")
    return "".join(out)


# ------------------------------------------------------------------ hooks / demo

def complaint_section(conn, worker: dict, official_lang: str) -> str:
    return section_html(conn, worker, official_lang or "en-IN")


def packet_section(conn, worker: dict, lang: str = "en-IN") -> str:
    return section_html(conn, worker, lang)


def seed_demo(conn, worker: dict, engagement_id: int, today: Optional[date] = None) -> None:
    """Fictional chain + hiring terms for Ramesh's current (Sarjapur) engagement. Additive and idempotent:
    does nothing when the worker already has any chain rows. It writes NO ledger entry, so entry counts,
    the balance, the overdue alert and the demo voice lines stay exactly as before."""
    today = today or date.today()
    wid = worker["id"]
    if conn.execute("SELECT 1 AS x FROM chain_links WHERE worker_id=? LIMIT 1", (wid,)).fetchone() or \
            conn.execute("SELECT 1 AS x FROM hiring_terms WHERE worker_id=? LIMIT 1", (wid,)).fetchone():
        return
    eng = engagements.get(conn, wid, engagement_id)
    if not eng:
        return
    for pos, (role, name, how) in enumerate([
            ("contractor", eng.get("contractor_name") or "Suresh", "cash"),
            ("sub_contractor", DEMO_NAMES["sub"], "cash"),
            ("mukadam", DEMO_NAMES["mukadam"], "lump")], 1):
        conn.insert("INSERT INTO chain_links (worker_id, engagement_id, seq, role, name, phone, how_paid, is_demo, "
                    "active, created_at) VALUES (?,?,?,?,?,?,?,?,?,?)",
                    (wid, engagement_id, pos, role, name, None, how, 1, 1, now_iso()))
    start = balance.parse_date(eng.get("start_date")) or today
    d = clean_terms({"source_district": "Siwan", "source_state": "Bihar", "hired_on": (start - timedelta(days=9)).isoformat(),
                     "recruiter_name": DEMO_NAMES["mukadam"], "recruiter_role": "mukadam", "promised_rate": 700,
                     "rate_unit": "day", "advance_amount": 3000, "repay_terms": "from_wages", "food": "deducted",
                     "food_deduction": 100, "room": "provided", "expected_days": 180,
                     "note": "Demo data (fictional)"})
    cols = {k: d.get(k) for k in TERM_FIELDS}
    cols["deductions_agreed"] = json.dumps(d["deductions_agreed"])
    conn.insert("INSERT INTO hiring_terms (worker_id, engagement_id, entry_id, terms_hash, " + ", ".join(TERM_FIELDS)
                + ", is_demo, active, created_at) VALUES (?,?,?,?," + ",".join("?" * len(TERM_FIELDS)) + ",?,?,?)",
                (wid, engagement_id, None, None, *[cols[k] for k in TERM_FIELDS], 1, 1, now_iso()))


def ensure_demo(conn) -> None:
    """Boot-time top-up for an existing demo database that was seeded before this feature existed."""
    w = conn.execute("SELECT * FROM workers WHERE name=? ORDER BY id LIMIT 1", ("Ramesh Kumar",)).fetchone()
    if not w:
        return
    eng = engagements.current(conn, w["id"])
    if not eng or eng.get("site_name") != "Sarjapur site" or eng.get("contractor_name") != "Suresh":
        return
    seed_demo(conn, w, eng["id"])
