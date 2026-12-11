"""Wage-rule checks: overtime, piece-rate measurement, deductions, equal pay, rate tables.

Everything here is derived at read time from entries and a few side tables (migration 160_rules).
It never writes to `entries` and never changes a balance, a shortfall or a hash: the numbers it
produces are separate estimates shown next to the existing ones. The legal wording is deliberately
general (see docs/dev/RULES.md, "verify with a lawyer"); thresholds live in table rules_config.
"""
import re
from datetime import date, datetime, timedelta, timezone
from typing import Optional

from fastapi import HTTPException

from . import balance, gang, rules_text as rt, wages

DEFAULTS = {"overtime_daily_hours": 9.0, "overtime_weekly_hours": 48.0, "overtime_multiplier": 2.0,
            "overtime_hours_per_day_basis": 8.0, "deduction_cap_pct": 50.0,
            "measurement_tolerance_pct": 2.0, "equal_pay_tolerance_pct": 5.0}
GENDERS = ("F", "M", "O")
SKILLS = wages.RATE_SKILLS
FAKE_ID = 10 ** 12          # id of the not-yet-saved draft when it is checked together with saved entries


def now_iso() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def f(x) -> float:
    return balance.f(x)


def _rnd(x: float) -> int:
    """Whole rupees, halves round up (Python round() would give 162 for 162.5)."""
    return int(x + 0.5)


def rupees(x) -> str:
    return rt.money(x)


# ------------------------------------------------------------------ config

def config(conn) -> dict:
    """Thresholds from rules_config (falls back to DEFAULTS), plus which ones still need verifying."""
    out = dict(DEFAULTS)
    verify = {}
    try:
        for r in conn.execute("SELECT cfg_key, value, verify FROM rules_config").fetchall():
            out[r["cfg_key"]] = float(r["value"])
            verify[r["cfg_key"]] = bool(r["verify"])
    except Exception:
        pass
    out["verify"] = verify
    return out


# ------------------------------------------------------------------ rates

def worker_state(worker: dict) -> str:
    return wages.city_info(worker["city"])["state"]


def engagement_rule(conn, engagement_id) -> Optional[dict]:
    if engagement_id in (None, ""):
        return None
    try:
        return conn.execute("SELECT * FROM engagement_rules WHERE engagement_id=?",
                            (int(engagement_id),)).fetchone()
    except (TypeError, ValueError):
        return None


def skill_for(conn, engagement_id) -> str:
    r = engagement_rule(conn, engagement_id)
    return (r and r["skill"]) or "unskilled"


def rate_info(conn, worker: dict, on_date: Optional[str], engagement_id=None) -> dict:
    """The day minimum that applies, with where it came from."""
    skill = skill_for(conn, engagement_id)
    r = engagement_rule(conn, engagement_id)
    state = worker_state(worker)
    row = wages.rate_for(conn, state, skill, on_date, zone=(r or {}).get("zone"))
    amount = wages.min_daily_wage(conn, worker["city"], on_date, skill)
    return {"state": state, "skill": skill, "amount_per_day": amount, "effective_from": (row or {}).get("effective_from"),
            "verified": bool((row or {}).get("verified")), "source_url": (row or {}).get("source_url"),
            "skill_fallback": bool((row or {}).get("skill_fallback")), "rate_id": (row or {}).get("id")}


def rates_updated(conn, worker: dict) -> Optional[str]:
    """Date the newest rate row for this worker's state was added (shown as 'rates last updated')."""
    row = conn.execute("SELECT max(created_at) AS d FROM min_wage_rates WHERE lower(state)=?",
                       (worker_state(worker).lower(),)).fetchone()
    return (row["d"] or "")[:10] or None if row else None


def add_rate(conn, data: dict, by: str) -> dict:
    state = (data.get("state") or "").strip()
    skill = (data.get("skill") or "unskilled").strip().lower()
    category = (data.get("category") or wages.RATE_CATEGORY).strip().lower()
    if not state:
        raise HTTPException(422, "state is required")
    if skill not in SKILLS:
        raise HTTPException(422, "skill must be one of " + ", ".join(SKILLS))
    try:
        amount = float(data.get("amount_per_day"))
    except (TypeError, ValueError):
        raise HTTPException(422, "amount_per_day must be a number")
    if not (0 < amount < 100000):
        raise HTTPException(422, "amount_per_day must be between 1 and 99999")
    eff = str(data.get("effective_from") or "")[:10]
    try:
        date.fromisoformat(eff)
    except ValueError:
        raise HTTPException(422, "effective_from must be a date (YYYY-MM-DD)")
    url = (data.get("source_url") or "").strip() or None
    if url and not re.match(r"^https?://\S+$", url):
        raise HTTPException(422, "source_url must start with http:// or https://")
    zone = (data.get("zone") or "").strip() or None
    note = (data.get("note") or "").strip()[:500] or None
    rid = conn.insert(
        "INSERT INTO min_wage_rates (state, category, skill, zone, amount_per_day, effective_from, source_url, "
        "verified, note, created_at, created_by) VALUES (?,?,?,?,?,?,?,?,?,?,?)",
        (state, category, skill, zone, amount, eff, url, 1 if data.get("verified") else 0, note, now_iso(), by))
    return conn.execute("SELECT * FROM min_wage_rates WHERE id=?", (rid,)).fetchone()


def list_rates(conn, state: Optional[str] = None) -> list:
    if state:
        rows = conn.execute("SELECT * FROM min_wage_rates WHERE lower(state)=? ORDER BY state, category, skill, "
                            "effective_from DESC, id DESC", (state.strip().lower(),)).fetchall()
    else:
        rows = conn.execute("SELECT * FROM min_wage_rates ORDER BY state, category, skill, "
                            "effective_from DESC, id DESC").fetchall()
    for r in rows:
        r["verified"] = bool(r["verified"])
    return rows


# ------------------------------------------------------------------ per-engagement settings, gender

def set_engagement_rules(conn, worker_id: int, engagement_id: int, patch: dict) -> dict:
    eng = conn.execute("SELECT id FROM engagements WHERE id=? AND worker_id=?", (engagement_id, worker_id)).fetchone()
    if not eng:
        raise HTTPException(404, "engagement not found")
    cur = engagement_rule(conn, engagement_id) or {"skill": "unskilled", "zone": None, "agreed_food_room_per_day": None}
    skill = patch.get("skill", cur["skill"])
    if skill not in SKILLS:
        raise HTTPException(422, "skill must be one of " + ", ".join(SKILLS))
    zone = patch.get("zone", cur["zone"]) or None
    agreed = patch.get("agreed_food_room_per_day", cur["agreed_food_room_per_day"])
    if agreed in ("", None):
        agreed = None
    else:
        try:
            agreed = float(agreed)
        except (TypeError, ValueError):
            raise HTTPException(422, "agreed_food_room_per_day must be a number")
        if agreed < 0:
            raise HTTPException(422, "agreed_food_room_per_day must be >= 0")
    if conn.execute("SELECT id FROM engagement_rules WHERE engagement_id=?", (engagement_id,)).fetchone():
        conn.execute("UPDATE engagement_rules SET skill=?, zone=?, agreed_food_room_per_day=?, updated_at=? "
                     "WHERE engagement_id=?", (skill, zone, agreed, now_iso(), engagement_id))
    else:
        conn.execute("INSERT INTO engagement_rules (engagement_id, worker_id, skill, zone, agreed_food_room_per_day, "
                     "updated_at) VALUES (?,?,?,?,?,?)", (engagement_id, worker_id, skill, zone, agreed, now_iso()))
    return engagement_rule(conn, engagement_id)


def worker_gender(conn, worker_id: int) -> Optional[str]:
    r = conn.execute("SELECT gender FROM rules_worker_gender WHERE worker_id=?", (worker_id,)).fetchone()
    return r["gender"] if r else None


def set_worker_gender(conn, worker_id: int, gender) -> Optional[str]:
    """Optional and worker-entered. None / '' clears it."""
    g = None
    if gender not in (None, ""):
        g = str(gender).strip().upper()[:1]
        if g not in GENDERS:
            raise HTTPException(422, "gender must be F, M or O (or empty)")
    conn.execute("DELETE FROM rules_worker_gender WHERE worker_id=?", (worker_id,))
    if g:
        conn.execute("INSERT INTO rules_worker_gender (worker_id, gender, updated_at) VALUES (?,?,?)",
                     (worker_id, g, now_iso()))
    return g


# ------------------------------------------------------------------ overtime

def _hours(e: dict) -> float:
    return f(e.get("hours"))


def _is_work(e: dict) -> bool:
    return balance.etype(e) in balance.WORK_TYPES and _hours(e) > 0


def _day_wage(conn, worker: dict, e: dict) -> float:
    """Ordinary day wage for the overtime rate: the higher of the legal minimum and the agreed day rate."""
    rate = rate_info(conn, worker, e.get("work_date"), e.get("engagement_id"))["amount_per_day"]
    if e.get("engagement_id"):
        eng = conn.execute("SELECT wage_rate, rate_unit FROM engagements WHERE id=?",
                           (e["engagement_id"],)).fetchone()
        if eng and eng["rate_unit"] in (None, "day") and f(eng["wage_rate"]) > rate:
            rate = f(eng["wage_rate"])
    return float(rate)


def overtime(conn, worker: dict, entries: list, cfg: Optional[dict] = None) -> dict:
    """Overtime from recorded hours.

    A day over `overtime_daily_hours` counts the extra hours; a week over `overtime_weekly_hours` counts
    the hours beyond the cap that the daily rule has not already counted. Owed (estimate) is the extra
    hours x ordinary hourly rate x multiplier (not less than twice the ordinary rate, Code on Wages 2019).
    Day and week overtime are put on the last entry of that day or week."""
    cfg = cfg or config(conn)
    d_cap, w_cap = cfg["overtime_daily_hours"], cfg["overtime_weekly_hours"]
    mult, basis = cfg["overtime_multiplier"], cfg["overtime_hours_per_day_basis"] or 8.0
    work = [e for e in entries if _is_work(e) and balance.parse_date(e.get("work_date"))]
    by_day: dict = {}
    for e in sorted(work, key=lambda x: (x["work_date"], x.get("id") or 0)):
        by_day.setdefault(e["work_date"], []).append(e)
    per_entry: dict = {}
    weeks: dict = {}
    for day, es in by_day.items():
        total = sum(_hours(e) for e in es)
        d = balance.parse_date(day)
        ws = (d - timedelta(days=d.weekday())).isoformat()
        w = weeks.setdefault(ws, {"week_start": ws, "hours": 0.0, "day_ot": 0.0, "last": None, "dates": 0})
        w["hours"] += total
        w["dates"] += 1
        last = es[-1]
        w["last"] = max(w["last"], last, key=lambda x: (x["work_date"], x.get("id") or 0)) if w["last"] else last
        ot = max(0.0, total - d_cap)
        w["day_ot"] += ot
        if ot > 0:
            hourly = _day_wage(conn, worker, last) / basis
            per_entry[last["id"]] = {"entry_id": last["id"], "work_date": day, "kind": "day", "day_hours": round(total, 2),
                                     "ot_hours": round(ot, 2), "hourly": round(hourly, 2),
                                     "owed": _rnd(ot * hourly * mult)}
    week_rows = []
    for ws, w in sorted(weeks.items()):
        extra = max(0.0, max(0.0, w["hours"] - w_cap) - w["day_ot"])
        row = {"week_start": ws, "hours": round(w["hours"], 2), "day_ot_hours": round(w["day_ot"], 2),
               "week_ot_hours": round(extra, 2)}
        if extra > 0 and w["last"]:
            hourly = _day_wage(conn, worker, w["last"]) / basis
            owed = _rnd(extra * hourly * mult)
            row["owed"] = owed
            cur = per_entry.get(w["last"]["id"])
            if cur:
                cur["ot_hours"] = round(cur["ot_hours"] + extra, 2)
                cur["owed"] += owed
                cur["kind"] = "day+week"
                cur["week_ot_hours"] = round(extra, 2)
            else:
                per_entry[w["last"]["id"]] = {"entry_id": w["last"]["id"], "work_date": w["last"]["work_date"],
                                              "kind": "week", "week_hours": round(w["hours"], 2), "ot_hours": round(extra, 2),
                                              "hourly": round(hourly, 2), "owed": owed, "week_ot_hours": round(extra, 2)}
        week_rows.append(row)
    total_owed = sum(v["owed"] for v in per_entry.values())
    return {"entries": per_entry, "weeks": week_rows, "total_owed_estimate": int(total_owed),
            "total_ot_hours": round(sum(v["ot_hours"] for v in per_entry.values()), 2),
            "daily_hours": d_cap, "weekly_hours": w_cap, "multiplier": mult,
            "verify": bool(cfg["verify"].get("overtime_daily_hours", True) or cfg["verify"].get("overtime_weekly_hours", True))}


# ------------------------------------------------------------------ deductions

# Keyword catalogue: category -> words (lower-case, matched as substrings). Native-script words are
# marked for native review in docs/dev/RULES.md.
CATALOGUE = {
    "advance": ["advance", "peshgi", "पेशगी", "एडवांस", "अग्रिम", "অগ্রিম", "ଅଗ୍ରିମ", "முன்பணம்", "అడ్వాన్స్", "ಮುಂಗಡ", "അഡ്വാൻസ്", "adv"],
    "statutory": ["pf", "esi", "tds", "provident", "भविष्य निधि", "tax", "टैक्स", "कर "],
    "fine": ["fine", "penalty", "jurmana", "jurmaana", "जुर्माना", "जुरमाना", "জরিমানা", "ଜରିମାନା", "அபராதம்", "జరిమానా", "ದಂಡ", "പിഴ"],
    "damage": ["damage", "broke", "broken", "lost", "loss", "nuksan", "nukshan", "नुकसान", "टूट", "खो ", "गुम", "ক্ষতি", "ଲୋକସାନ", "ନଷ୍ଟ",
               "சேதம்", "நஷ்டம்", "నష్టం", "నష్ట", "ನಷ್ಟ", "ನಷ್ಟ", "നഷ്ടം", "കേട്"],
    "tools": ["tool", "equipment", "helmet", "gloves", "shoes", "boots", "jacket", "aujar", "hathiyar", "औज़ार", "औजार", "हथियार", "हेलमेट",
              "दस्ताने", "যন্ত্রপাতি", "সরঞ্জাম", "ଯନ୍ତ୍ର", "ଔଜାର", "கருவி", "உபகரண", "పనిముట్లు", "ఉపకరణ", "ಉಪಕರಣ", "ಸಲಕರಣೆ", "ഉപകരണ", "ഹെൽമെറ്റ്"],
    "food_room": ["food", "khana", "khaana", "meal", "ration", "room", "rent", "kamra", "kiraya", "lodging", "bijli", "electricity",
                  "खाना", "भोजन", "राशन", "कमरा", "किराया", "बिजली", "খাবার", "খাওয়া", "ঘর", "ভাড়া", "ଖାଦ୍ୟ", "ଖାଇବା", "ଘର", "ଭଡ଼ା",
                  "உணவு", "சாப்பாடு", "அறை", "வாடகை", "భోజనం", "ఆహారం", "గది", "అద్దె", "ಊಟ", "ಆಹಾರ", "ಕೋಣೆ", "ಬಾಡಿಗೆ", "ഭക്ഷണം", "മുറി", "വാടക"],
}


def classify_reason(reason: Optional[str]) -> Optional[str]:
    text = " " + (reason or "").lower() + " "
    if not text.strip():
        return None
    # authorised first, so "advance recovery" or "PF" is not mistaken for a suspicious item
    for cat in ("advance", "statutory", "fine", "damage", "tools", "food_room"):
        for w in CATALOGUE[cat]:
            if w.lower() in text:
                return cat
    return None


def _meta(e: dict) -> dict:
    m = e.get("meta")
    return m if isinstance(m, dict) else {}


def _earned(e: dict) -> float:
    t = balance.etype(e)
    if t == "piece_work":
        return f(e.get("amount")) or f(e.get("amount_paid"))
    if t == "work":
        return f(e.get("amount_paid")) + f(e.get("amount_pending"))
    return 0.0


def _week(day: str) -> Optional[str]:
    d = balance.parse_date(day)
    return (d - timedelta(days=d.weekday())).isoformat() if d else None


def deduction_flags(conn, worker: dict, entries: list, d: dict, cfg: Optional[dict] = None) -> list:
    """Flags for one deduction (a saved entry or a confirm-screen draft). `entries` = saved entries
    (the draft itself is not in it). Each flag: {code, severity, amount?, extra?}."""
    cfg = cfg or config(conn)
    amount = f(d.get("amount"))
    if amount <= 0:
        return []
    reason = (d.get("reason") or _meta(d).get("reason") or d.get("notes") or "").strip()
    cat = classify_reason(reason)
    flags = []
    if cat in ("advance", "statutory"):
        pass                                           # usually authorised: no warning
    elif cat == "tools":
        flags.append({"code": "tools", "severity": "warn", "amount": amount})
    elif cat == "damage":
        flags.append({"code": "damage", "severity": "warn", "amount": amount})
    elif cat == "fine":
        flags.append({"code": "fine", "severity": "warn", "amount": amount})
    elif cat == "food_room":
        eid = d.get("engagement_id")
        rule = engagement_rule(conn, eid)
        agreed = f((rule or {}).get("agreed_food_room_per_day"))
        if not agreed:
            flags.append({"code": "food_unagreed", "severity": "warn", "amount": amount})
        else:
            days = len({e["work_date"] for e in entries
                        if str(e.get("engagement_id") or "") == str(eid or "") and balance.is_work_day(e)})
            allowed = agreed * max(days, 1)
            prior = sum(f(e.get("amount")) for e in entries if balance.etype(e) == "deduction"
                        and str(e.get("engagement_id") or "") == str(eid or "")
                        and classify_reason(_meta(e).get("reason")) == "food_room" and (d.get("id") is None or e.get("id") < d["id"]))
            if prior + amount > allowed + 0.5:
                flags.append({"code": "food_beyond", "severity": "warn", "amount": round(prior + amount - allowed),
                              "extra": {"agreed": agreed, "days": days}})
    elif not reason:
        flags.append({"code": "no_reason", "severity": "warn", "amount": amount})
    # total above the cap for the wage week
    wk = _week(d.get("work_date") or "")
    if wk:
        same = [e for e in entries if _week(e.get("work_date") or "") == wk and e.get("id") != d.get("id")]
        gross = sum(_earned(e) for e in same)
        ded = sum(f(e.get("amount")) for e in same if balance.etype(e) == "deduction") + amount
        cap = cfg["deduction_cap_pct"]
        if gross > 0 and ded > gross * cap / 100.0:
            flags.append({"code": "over_cap", "severity": "warn", "amount": round(ded),
                          "extra": {"pct": cap, "gross": round(gross)}})
    return flags


def deductions(conn, worker: dict, entries: list, cfg: Optional[dict] = None) -> dict:
    cfg = cfg or config(conn)
    out = {}
    for e in entries:
        if balance.etype(e) != "deduction":
            continue
        fl = deduction_flags(conn, worker, entries, e, cfg)
        if fl:
            out[e["id"]] = fl
    return out


# ------------------------------------------------------------------ piece-rate measurement

def measurement_view(m: dict, cfg: Optional[dict] = None) -> dict:
    tol = (cfg or DEFAULTS)["measurement_tolerance_pct"]
    w, c, rate = f(m["worker_units"]), f(m["contractor_units"]), f(m["unit_rate"])
    diff = round(w - c, 2)
    pct = (abs(diff) / w * 100.0) if w else 0.0
    flagged = diff > 0 and pct > tol
    return {**m, "diff_units": diff, "at_stake": round(diff * rate, 2) if diff > 0 else 0.0,
            "flag": flagged, "diff_pct": round(pct, 1)}


def add_measurement(conn, worker: dict, data: dict) -> dict:
    def num(k, required=True):
        v = data.get(k)
        if v in (None, ""):
            if required:
                raise HTTPException(422, f"{k} is required")
            return None
        try:
            v = float(v)
        except (TypeError, ValueError):
            raise HTTPException(422, f"{k} must be a number")
        if v < 0:
            raise HTTPException(422, f"{k} must be >= 0")
        return v
    wu, cu, rate = num("worker_units"), num("contractor_units"), num("unit_rate")
    day = str(data.get("work_date") or date.today().isoformat())[:10]
    try:
        date.fromisoformat(day)
    except ValueError:
        raise HTTPException(422, "work_date must be a date (YYYY-MM-DD)")
    eng = data.get("engagement_id")
    if eng not in (None, ""):
        if not conn.execute("SELECT id FROM engagements WHERE id=? AND worker_id=?", (eng, worker["id"])).fetchone():
            raise HTTPException(404, "engagement not found")
    else:
        eng = None
    ev_id = data.get("evidence_id")
    if ev_id in (None, "") and data.get("attach_latest_photo"):
        ev_id = latest_unlinked_photo(conn, worker["id"])
    if ev_id not in (None, ""):
        row = conn.execute("SELECT id, worker_id, subkind FROM evidence WHERE id=?", (ev_id,)).fetchone()
        if not row or row["worker_id"] != worker["id"]:
            raise HTTPException(404, "evidence not found")
    else:
        ev_id = None
    mid = conn.insert(
        "INSERT INTO piece_measurements (worker_id, engagement_id, work_date, item, unit, worker_units, "
        "contractor_units, unit_rate, evidence_id, note, created_at) VALUES (?,?,?,?,?,?,?,?,?,?,?)",
        (worker["id"], eng, day, (data.get("item") or "").strip()[:80] or None, (data.get("unit") or "").strip()[:30] or None,
         wu, cu, rate, ev_id, (data.get("note") or "").strip()[:300] or None, now_iso()))
    return measurement_view(conn.execute("SELECT * FROM piece_measurements WHERE id=?", (mid,)).fetchone(), config(conn))


def latest_unlinked_photo(conn, worker_id: int) -> Optional[int]:
    row = conn.execute(
        "SELECT id FROM evidence WHERE worker_id=? AND kind='photo' AND subkind='measurement' AND withdrawn=0 "
        "AND id NOT IN (SELECT evidence_id FROM piece_measurements WHERE evidence_id IS NOT NULL) "
        "ORDER BY id DESC LIMIT 1", (worker_id,)).fetchone()
    return row["id"] if row else None


def unlinked_photo_count(conn, worker_id: int) -> int:
    row = conn.execute(
        "SELECT count(*) AS n FROM evidence WHERE worker_id=? AND kind='photo' AND subkind='measurement' AND withdrawn=0 "
        "AND id NOT IN (SELECT evidence_id FROM piece_measurements WHERE evidence_id IS NOT NULL)",
        (worker_id,)).fetchone()
    return int(row["n"]) if row else 0


def measurements(conn, worker_id: int, cfg: Optional[dict] = None) -> list:
    rows = conn.execute("SELECT * FROM piece_measurements WHERE worker_id=? ORDER BY work_date DESC, id DESC",
                        (worker_id,)).fetchall()
    return [measurement_view(r, cfg) for r in rows]


# ------------------------------------------------------------------ equal pay

def equal_pay(conn, worker: dict, entries: list, cfg: Optional[dict] = None) -> list:
    """Same engagement, same day, same hours, different pay by gender. Only people with a gender
    entered (optional, worker-entered) are compared; nobody is guessed."""
    cfg = cfg or config(conn)
    tol = cfg["equal_pay_tolerance_pct"] / 100.0
    my_gender = worker_gender(conn, worker["id"])
    genders = {m["id"]: m.get("gender") for m in conn.execute(
        "SELECT id, gender FROM gang_members WHERE worker_id=?", (worker["id"],)).fetchall()}
    names = {m["id"]: m for m in conn.execute("SELECT id, name FROM gang_members WHERE worker_id=?", (worker["id"],)).fetchall()}
    groups: dict = {}
    for e in entries:
        if balance.etype(e) != "work":
            continue
        m = _meta(e)
        if not m.get("members"):
            continue
        key = (e.get("engagement_id"), e["work_date"])
        g = groups.setdefault(key, {})
        me = m.get("me") or {}
        mine = g.setdefault("me", {"name": None, "gender": my_gender, "hours": 0.0, "pay": 0.0})
        mine["hours"] += f(me.get("hours")) or f(e.get("hours"))
        mine["pay"] += f(me.get("paid")) + f(me.get("pending"))
        for p in m["members"]:
            pid = p.get("member_id")
            row = g.setdefault(pid, {"name": p.get("name") or (names.get(pid) or {}).get("name"),
                                     "gender": gang.canon_gender(genders.get(pid)), "hours": 0.0, "pay": 0.0})
            row["hours"] += f(p.get("hours")) or f(e.get("hours"))
            row["pay"] += f(p.get("paid")) + f(p.get("pending"))
    flags = []
    for (eid, day), people in sorted(groups.items(), key=lambda kv: kv[0][1]):
        known = [p for p in people.values() if p["gender"] in GENDERS and p["hours"] > 0]
        if len({p["gender"] for p in known}) < 2:
            continue
        for p in known:
            p["rate"] = p["pay"] / p["hours"]
        best = max(known, key=lambda p: p["rate"])
        lower = [p for p in known if p["gender"] != best["gender"] and p["rate"] < best["rate"] * (1 - tol)]
        if not lower:
            continue
        gap = sum((best["rate"] - p["rate"]) * p["hours"] for p in lower)
        flags.append({"code": "equal_pay", "work_date": day, "engagement_id": eid, "gap": round(gap),
                      "hours": round(best["hours"], 2), "higher_rate": round(best["rate"], 2),
                      "lower_rate": round(min(p["rate"] for p in lower), 2),
                      "severity": "warn"})
    return flags


# ------------------------------------------------------------------ assemble

def analyse(conn, worker: dict, entries: list, lang: str) -> dict:
    cfg = config(conn)
    ot = overtime(conn, worker, entries, cfg)
    ded = deductions(conn, worker, entries, cfg)
    ep = equal_pay(conn, worker, entries, cfg)
    ms = measurements(conn, worker["id"], cfg)
    for v in ot["entries"].values():
        v["text"] = rt.overtime_text(lang, v, ot["daily_hours"], ot["weekly_hours"])
    ded_out = {str(k): [{**x, "text": rt.deduction_text(lang, x)} for x in v] for k, v in ded.items()}
    for x in ep:
        x["text"] = rt.tt(lang, "equal_pay", amt=rupees(x["gap"]), hours=rt.num(x["hours"]))
    for m in ms:
        m["text"] = rt.measurement_text(lang, m) if m["flag"] else None
    at_stake = round(sum(m["at_stake"] for m in ms if m["flag"]), 2)
    return {
        "overtime": {**ot, "entries": {str(k): v for k, v in ot["entries"].items()},
                     "note": rt.tt(lang, "ot_note")},
        "deductions": ded_out, "deduction_flag_count": sum(len(v) for v in ded_out.values()),
        "measurements": ms, "measurement_at_stake": at_stake,
        "unlinked_photos": unlinked_photo_count(conn, worker["id"]),
        "equal_pay": ep, "my_gender": worker_gender(conn, worker["id"]),
        "rate": {**rate_info(conn, worker, date.today().isoformat(), None), "updated": rates_updated(conn, worker),
                 "text": rt.tt(lang, "rates_note", date=rates_updated(conn, worker) or "-")},
        "config": {k: v for k, v in cfg.items() if k != "verify"}, "config_verify": cfg["verify"],
        "disclaimer": rt.tt(lang, "disclaimer"),
    }


def check_draft(conn, worker: dict, draft: dict, lang: str) -> dict:
    """Confirm-screen check for a draft that is not saved yet: overtime (day and week) and deduction flags."""
    from . import ledger
    entries = ledger.list_entries(conn, worker["id"], newest_first=False)
    cfg = config(conn)
    t = draft.get("entry_type") or "work"
    out = {"lines": [], "rate": None}
    day = str(draft.get("work_date") or date.today().isoformat())[:10]
    if t == "work" and f(draft.get("hours")) > 0:
        fake = {"id": FAKE_ID, "worker_id": worker["id"], "entry_type": "work", "work_date": day, "hours": draft.get("hours"),
                "engagement_id": draft.get("engagement_id"), "amount_paid": 0, "amount_pending": 0}
        ot = overtime(conn, worker, [e for e in entries if e.get("id") != draft.get("id")] + [fake], cfg)
        v = ot["entries"].get(FAKE_ID)
        if v:
            out["lines"].append({"kind": "overtime", "severity": "info", "amount": v["owed"], "ot_hours": v["ot_hours"],
                                 "text": rt.overtime_text(lang, v, ot["daily_hours"], ot["weekly_hours"])})
        out["rate"] = rate_info(conn, worker, day, draft.get("engagement_id"))
        out["rate"]["text"] = rt.tt(lang, "rates_note", date=rates_updated(conn, worker) or "-")
    if t == "deduction":
        d = {**draft, "work_date": day}
        for x in deduction_flags(conn, worker, entries, d, cfg):
            out["lines"].append({"kind": "deduction", "code": x["code"], "severity": x["severity"], "amount": x.get("amount"),
                                 "text": rt.deduction_text(lang, x)})
    out["disclaimer"] = rt.tt(lang, "disclaimer")
    return out
