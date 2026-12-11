"""Pure balance / overdue maths for the ledger (no DB access, easy to test).

Money model (all amounts INR):
  earned   = work days (amount_paid + amount_pending, or the engagement day-rate when only the
             day was recorded) + piece_work (units x rate) + withheld (money the employer is
             holding back counts as earned-but-unpaid, so it is part of what is owed)
  paid     = sum of amount_paid on every entry (work rows and `payment` rows)
  advance  = sum of `advance` on every entry (peshgi)
  kharchi  = entries of type kharchi (small cash for expenses)
  deduction= entries of type deduction (reason in meta)
  owed     = earned - paid - advance - kharchi - deduction   (negative = worker took more)

Code on Wages 2019 s.17 due dates are per engagement wage_period (see due_date()).
"""
from datetime import date, timedelta
from typing import Optional

WORK_TYPES = ("work", "piece_work")
PERIODS = ("daily", "weekly", "fortnightly", "monthly")
LEGACY_PERIOD = "weekly"      # entries without an engagement are treated as weekly-paid


def f(x) -> float:
    try:
        return float(x or 0)
    except (TypeError, ValueError):
        return 0.0


def etype(e: dict) -> str:
    return e.get("entry_type") or "work"


def _meta(e: dict) -> dict:
    m = e.get("meta")
    return m if isinstance(m, dict) else {}


def parse_date(s) -> Optional[date]:
    try:
        return date.fromisoformat(s) if s else None
    except (TypeError, ValueError):
        return None


def add_working_days(d: date, n: int) -> date:
    """Move n working days forward (Sundays are the weekly holiday)."""
    while n > 0:
        d += timedelta(days=1)
        if d.weekday() != 6:
            n -= 1
    return d


def add_years(d: date, n: int) -> date:
    try:
        return d.replace(year=d.year + n)
    except ValueError:  # 29 Feb
        return d.replace(year=d.year + n, day=28)


def earned_of(e: dict, eng: Optional[dict]):
    """(earned, estimated) for one entry."""
    t = etype(e)
    if t == "work":
        stated = f(e.get("amount_paid")) + f(e.get("amount_pending"))
        if stated > 0:
            return stated, False
        worked = f(e.get("hours")) > 0 or (e.get("start_time") and e.get("end_time"))
        if worked and eng and (eng.get("rate_unit") or "day") == "day" and f(eng.get("wage_rate")) > 0:
            return f(eng["wage_rate"]), True
        return 0.0, False
    if t == "piece_work":
        if f(e.get("amount")) > 0:
            return f(e["amount"]), False
        m = _meta(e)
        units, rate, basis = f(m.get("units")), f(m.get("rate")), f(m.get("rate_basis")) or 1.0
        if units > 0 and rate > 0:
            return round(units / basis * rate, 2), False
        return 0.0, False
    if t == "withheld":
        return f(e.get("amount")), False
    return 0.0, False


def is_work_day(e: dict) -> bool:
    """A day on which work was done (not an advance-only row, payment, kharchi, no_work...)."""
    t = etype(e)
    if t == "piece_work":
        return True
    if t != "work":
        return False
    return bool(e.get("hours")) or f(e.get("amount_paid")) > 0 or f(e.get("amount_pending")) > 0


def compute_balance(entries: list, eng: Optional[dict] = None) -> dict:
    earned = estimated = 0.0
    paid = adv = kharchi = ded = withheld = 0.0
    days, no_work = set(), set()
    for e in entries:
        t = etype(e)
        er, est = earned_of(e, eng)
        earned += er
        if est:
            estimated += er
        if t == "withheld":
            withheld += er
        paid += f(e.get("amount_paid"))
        adv += f(e.get("advance"))
        if t == "kharchi":
            kharchi += f(e.get("amount"))
        elif t == "deduction":
            ded += f(e.get("amount"))
        if is_work_day(e) or (t == "work" and er > 0):
            days.add(e.get("work_date"))
        if t == "no_work":
            no_work.add(e.get("work_date"))
    owed = earned - paid - adv - kharchi - ded
    r = lambda x: round(x, 2)  # noqa: E731
    return {"days": len(days), "no_work_days": len(no_work), "earned": r(earned), "paid": r(paid),
            "advance": r(adv), "kharchi": r(kharchi), "deduction": r(ded), "withheld": r(withheld),
            "owed": r(owed), "gross_pending": r(max(0.0, earned - paid)),
            "estimated": estimated > 0, "estimated_amount": r(estimated)}


# ---------------------------------------------------------------- due dates (Code on Wages s.17)

def _anchor(eng: Optional[dict], first_date: Optional[date]) -> date:
    return parse_date((eng or {}).get("start_date")) or first_date or date.today()


def period_due(period: str, d: date, anchor: date) -> date:
    """Last day by which wages for work done on `d` must be paid under a wage period."""
    if period == "weekly":                      # before the weekly holiday: end of the Mon-Sun week
        return d - timedelta(days=d.weekday()) + timedelta(days=6)
    if period == "fortnightly":                 # within 2 days after the fortnight ends
        k = max(0, (d - anchor).days // 14)
        return anchor + timedelta(days=14 * (k + 1) - 1 + 2)
    if period == "monthly":                     # by the 7th of the next month
        first_next = date(d.year + (d.month == 12), d.month % 12 + 1, 1)
        return first_next + timedelta(days=6)
    return d                                    # daily: end of the shift


def due_date(eng: Optional[dict], d: date, anchor: date):
    """Returns (due_date, rule) where rule is the wage period or 'leaving'."""
    period = LEGACY_PERIOD if eng is None else (eng.get("wage_period") or "daily")
    due, rule = period_due(period, d, anchor), period
    end = parse_date((eng or {}).get("end_date"))
    if eng and eng.get("status") in ("left", "settled") and end:
        leave_due = add_working_days(end, 2)    # on leaving: within 2 working days
        if leave_due < due:
            due, rule = leave_due, "leaving"
    return due, rule


def compute_overdue(entries: list, eng: Optional[dict], today: Optional[date] = None) -> dict:
    """FIFO: money out (paid, advance, kharchi, deduction) settles the oldest earnings first;
    whatever is left on a day whose due date has passed is overdue."""
    today = today or date.today()
    items = []
    for e in sorted(entries, key=lambda x: (x.get("work_date") or "", x.get("id") or 0)):
        er, _ = earned_of(e, eng)
        d = parse_date(e.get("work_date"))
        if er > 0 and d:
            items.append({"date": d, "left": er})
    out = sum(f(e.get("amount_paid")) + f(e.get("advance")) for e in entries) + sum(
        f(e.get("amount")) for e in entries if etype(e) in ("kharchi", "deduction"))
    for it in items:
        take = min(it["left"], out)
        it["left"] -= take
        out -= take
    anchor = _anchor(eng, items[0]["date"] if items else None)
    late, total, rule_seen = [], 0.0, None
    for it in items:
        if it["left"] <= 0.005:
            continue
        due, rule = due_date(eng, it["date"], anchor)
        if due < today:
            late.append({"work_date": it["date"].isoformat(), "amount": round(it["left"], 2),
                         "due_date": due.isoformat(), "days_overdue": (today - due).days,
                         "rule": rule})
            total += it["left"]
            rule_seen = rule_seen or rule
    claim = min((x["due_date"] for x in late), default=None)
    limit = add_years(date.fromisoformat(claim), 3).isoformat() if claim else None
    return {"engagement_id": (eng or {}).get("id"), "amount": round(total, 2), "items": late,
            "claim_arises": claim, "limitation_until": limit, "rule": rule_seen,
            "worst_days_overdue": max((x["days_overdue"] for x in late), default=0)}


def outstanding_advances(entries: list, eng: Optional[dict]) -> float:
    """Advances still outstanding. Recovered through deductions whose meta.reason is the advance.
    OSH Code s.65 (verify with a caseworker): on the end of employment they are extinguished,
    so a left/settled engagement carries none."""
    if eng and eng.get("status") in ("left", "settled"):
        return 0.0
    adv = sum(f(e.get("advance")) for e in entries)
    rec = sum(f(e.get("amount")) for e in entries if etype(e) == "deduction"
              and str(_meta(e).get("reason") or "").lower() in ("advance", "peshgi", "recovery"))
    return round(max(0.0, adv - rec), 2)


def group_by_engagement(entries: list) -> dict:
    g: dict = {}
    for e in entries:
        g.setdefault(e.get("engagement_id"), []).append(e)
    return g
