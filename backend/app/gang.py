"""Jodi / gang (team) mode.

The recorder (the logged-in worker) keeps a team of named members who may not have the app. One work
entry can credit several people: the entry row holds the RECORDER's own share (own hours, own paid,
own pending) so the recorder's balance and minimum-wage check stay per person, and `entry_members`
holds each member's share. The whole allocation (team total, split mode, every member's hours, paid,
pending, expected wage and shortfall) is also written into `entries.meta`, which the v2 hash covers,
so a member's share cannot be edited later without breaking the chain (see `verify_members`).

Money is split equally by default (whole rupees; the odd rupees go to the recorder first); the
caller may pass custom shares per person.
"""
import re
from datetime import date, datetime, timezone
from typing import Optional

from fastapi import HTTPException

from . import casework, gang_text, i18n, ledger, wages

REL_ALIASES = {
    "wife": ("wife", "biwi", "bivi", "patni", "aurat", "ghar wali", "gharwali", "पत्नी", "बीवी", "वाइफ", "घरवाली",
             "স্ত্রী", "বউ", "ବହୁ", "ସ୍ତ୍ରୀ", "மனைவி", "భార్య", "ಹೆಂಡತಿ", "ഭാര്യ"),
    "husband": ("husband", "pati", "aadmi", "mard", "पति", "आदमी", "স্বামী", "ସ୍ୱାମୀ", "கணவர்", "భర్త", "ಗಂಡ", "ഭർത്താവ്"),
    "brother": ("brother", "bhai", "bhaiya", "भाई", "ভাই", "ଭାଇ", "சகோதரர்", "அண்ணன்", "తమ్ముడు", "అన్న", "ಸಹೋದರ", "ತಮ್ಮ", "സഹോദരൻ"),
    "sister": ("sister", "behen", "bahan", "didi", "बहन", "दीदी", "বোন", "ଭଉଣୀ", "சகோதரி", "అక్క", "చెల్లి", "ಸಹೋದರಿ", "സഹോദരി"),
    "son": ("son", "beta", "bete", "बेटा", "ছেলে", "ପୁଅ", "மகன்", "కొడుకు", "ಮಗ", "മകൻ"),
    "daughter": ("daughter", "beti", "बेटी", "মেয়ে", "ଝିଅ", "மகள்", "కూతురు", "ಮಗಳು", "മകൾ"),
    "father": ("father", "papa", "pita", "पिता", "पापा", "বাবা", "ବାପା", "தந்தை", "తండ్రి", "ತಂದೆ", "അച്ഛൻ"),
    "mother": ("mother", "mummy", "maa", "ammi", "माँ", "मां", "मम्मी", "মা", "ମା", "தாய்", "తల్లి", "ತಾಯಿ", "അമ്മ"),
    "coworker": ("co-worker", "coworker", "saathi", "sathi", "साथी", "সহকর্মী", "ସହକର୍ମୀ", "சக தொழிலாளி", "సహ", "ಸಹೋದ್ಯೋಗಿ", "സഹപ്രവർത്തക"),
    "friend": ("friend", "dost", "दोस्त", "বন্ধু", "ବନ୍ଧୁ", "நண்பர்", "స్నేహితుడు", "ಸ್ನೇಹಿತ", "സുഹൃത്ത്"),
}
GENDER_BY_REL = {**{r: "F" for r in gang_text.FEMALE_REL}, **{r: "M" for r in gang_text.MALE_REL}}
GENDERS = ("F", "M", "O")


def now_iso() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


# ------------------------------------------------------------------ members

def canon_relation(text) -> Optional[str]:
    """'Biwi' / 'पत्नी' / 'wife' -> 'wife'; unknown free text is kept as typed (trimmed)."""
    if not text:
        return None
    raw = str(text).strip()
    low = raw.lower().replace("-", "")
    if low in gang_text.RELATIONS:
        return low
    for key, words in REL_ALIASES.items():
        if low in [w.lower().replace("-", "") for w in words]:
            return key
    return raw[:40]


def canon_gender(g, relation=None) -> Optional[str]:
    if g:
        g = str(g).strip().upper()[:1]
        g = {"W": "F", "S": "F"}.get(g, g)   # woman / stri
        if g in GENDERS:
            return g
    return GENDER_BY_REL.get(relation or "")


def _clean_name(name) -> str:
    n = re.sub(r"\s+", " ", str(name or "")).strip()
    if not n or len(n) > 80:
        raise HTTPException(422, "name is required (max 80 characters)")
    return n


def _num_or_none(v, label="wage_rate"):
    if v in (None, ""):
        return None
    try:
        f = float(v)
    except (TypeError, ValueError):
        raise HTTPException(422, f"{label} must be a number")
    if f < 0:
        raise HTTPException(422, f"{label} must be >= 0")
    return f


def member_view(m: dict, mask: bool = True) -> dict:
    out = {"id": m["id"], "name": m["name"], "relation": m["relation"], "gender": m["gender"],
           "wage_rate": m["wage_rate"], "active": bool(m["active"]), "created_at": m["created_at"],
           "phone": casework.mask_phone(m["phone"]) if mask and m.get("phone") else (m.get("phone") or None)}
    out["has_phone"] = bool(m.get("phone"))
    return out


def list_members(conn, worker_id: int, include_inactive: bool = False) -> list:
    sql = "SELECT * FROM gang_members WHERE worker_id=?"
    if not include_inactive:
        sql += " AND active=1"
    return conn.execute(sql + " ORDER BY id", (worker_id,)).fetchall()


def get_member(conn, worker_id: int, member_id) -> Optional[dict]:
    try:
        mid = int(member_id)
    except (TypeError, ValueError):
        return None
    return conn.execute("SELECT * FROM gang_members WHERE id=? AND worker_id=?", (mid, worker_id)).fetchone()


def find_by_name(conn, worker_id: int, name: str) -> Optional[dict]:
    low = _clean_name(name).casefold()
    for m in list_members(conn, worker_id):
        if m["name"].casefold() == low:
            return m
    return None


def add_member(conn, worker: dict, name, relation=None, gender=None, phone=None, wage_rate=None) -> tuple:
    """Create a member. Returns (member_row, created). A second member with the same name
    (case-insensitive) is not created: the existing one is returned."""
    name = _clean_name(name)
    existing = find_by_name(conn, worker["id"], name)
    if existing:
        return existing, False
    rel = canon_relation(relation)
    mid = conn.insert(
        "INSERT INTO gang_members (worker_id, name, relation, gender, phone, wage_rate, active, created_at) "
        "VALUES (?,?,?,?,?,?,?,?)",
        (worker["id"], name, rel, canon_gender(gender, rel), (str(phone).strip() or None) if phone else None,
         _num_or_none(wage_rate), 1, now_iso()))
    return get_member(conn, worker["id"], mid), True


def update_member(conn, worker_id: int, member_id: int, patch: dict) -> dict:
    m = get_member(conn, worker_id, member_id)
    if not m:
        raise HTTPException(404, "team member not found")
    sets, params = [], []
    if "name" in patch and patch["name"] is not None:
        sets.append("name=?"); params.append(_clean_name(patch["name"]))
    if "relation" in patch:
        rel = canon_relation(patch["relation"])
        sets.append("relation=?"); params.append(rel)
        if "gender" not in patch and not m["gender"]:
            sets.append("gender=?"); params.append(canon_gender(None, rel))
    if "gender" in patch:
        sets.append("gender=?"); params.append(canon_gender(patch["gender"], canon_relation(patch.get("relation") or m["relation"])))
    if "phone" in patch:
        sets.append("phone=?"); params.append((str(patch["phone"]).strip() or None) if patch["phone"] else None)
    if "wage_rate" in patch:
        sets.append("wage_rate=?"); params.append(_num_or_none(patch["wage_rate"]))
    if "active" in patch and patch["active"] is not None:
        sets.append("active=?"); params.append(1 if patch["active"] else 0)
    if sets:
        conn.execute(f"UPDATE gang_members SET {', '.join(sets)} WHERE id=? AND worker_id=?",
                     (*params, m["id"], worker_id))
    return get_member(conn, worker_id, m["id"])


# ------------------------------------------------------------------ splitting

def split_amount(total: float, n: int) -> list:
    """Split `total` into n parts that add up exactly. Whole rupees when total is whole (the odd
    rupees go to the first people), paise otherwise."""
    total = round(float(total or 0), 2)
    if n <= 0:
        return []
    unit = 1.0 if total == int(total) else 0.01
    units = int(round(total / unit))
    base, rem = divmod(units, n)
    return [round((base + (1 if i < rem else 0)) * unit, 2) for i in range(n)]


def _f(v) -> float:
    try:
        return float(v or 0)
    except (TypeError, ValueError):
        return 0.0


def allocate(conn, worker: dict, data: dict, team: dict, resolved: Optional[list] = None) -> dict:
    """Work out each person's share of one team work entry.
    data: the entry (amount_paid / amount_pending = TEAM TOTALS, hours = hours per person).
    team: {"member_ids": [...], "shares": {"me" | "<member_id>": {hours, paid, pending}} (optional)}.
    Returns {"me": {...}, "members": [...], "team": {...}} - nothing is written."""
    ids = []
    if resolved is not None:      # preview with members that do not exist yet: [{"id": key, "name": ...}]
        ids = list(resolved)
    for raw in ([] if resolved is not None else (team.get("member_ids") or [])):
        m = get_member(conn, worker["id"], raw)
        if not m:
            raise HTTPException(422, f"team member {raw} not found")
        if not m["active"]:
            raise HTTPException(422, f"team member {m['name']} is not active")
        if m["id"] not in [x["id"] for x in ids]:
            ids.append(m)
    if not ids:
        raise HTTPException(422, "team needs at least one member")
    total_paid, total_pending = _f(data.get("amount_paid")), _f(data.get("amount_pending"))
    if total_paid < 0 or total_pending < 0:
        raise HTTPException(422, "amounts must be >= 0")
    hours = data.get("hours")
    hours = float(hours) if hours not in (None, "") else None
    people = [{"key": "me", "member": None}] + [{"key": str(m["id"]), "member": m} for m in ids]
    shares = {str(k): v for k, v in (team.get("shares") or {}).items()}
    unknown = set(shares) - {p["key"] for p in people}
    if unknown:
        raise HTTPException(422, "shares for people not in this entry: " + ", ".join(sorted(unknown)))
    custom = bool(shares)
    for field, total in (("paid", total_paid), ("pending", total_pending)):
        fixed = sum(_f(shares[p["key"]].get(field)) for p in people
                    if p["key"] in shares and shares[p["key"]].get(field) not in (None, ""))
        free = [p for p in people if not (p["key"] in shares and shares[p["key"]].get(field) not in (None, ""))]
        left = round(total - fixed, 2)
        if left < -0.005 or (not free and abs(left) > 0.005):
            raise HTTPException(422, f"shares of {field} must add up to {total:g}")
        for p, amt in zip(free, split_amount(max(left, 0), len(free))):
            p[field] = amt
        for p in people:
            if p["key"] in shares and shares[p["key"]].get(field) not in (None, ""):
                p[field] = round(_f(shares[p["key"]][field]), 2)
    min_daily = wages.city_info(worker["city"])["min_daily_wage"]
    total_all = total_paid + total_pending
    out = []
    for p in people:
        sh = shares.get(p["key"]) or {}
        h = sh.get("hours") if sh.get("hours") not in (None, "") else hours
        h = float(h) if h not in (None, "") else None
        chk = wages.wage_check(min_daily, h, p["paid"] + p["pending"])
        row = {"hours": h, "paid": p["paid"], "pending": p["pending"], "expected": chk["expected"],
               "shortfall": chk["shortfall"],
               "share": round((p["paid"] + p["pending"]) / total_all, 4) if total_all else None}
        if p["member"]:
            row = {"member_id": p["member"]["id"], "name": p["member"]["name"], **row}
        out.append(row)
    return {"me": out[0], "members": out[1:],
            "team": {"total_paid": total_paid, "total_pending": total_pending, "hours": hours,
                     "split": "custom" if custom else "equal", "n": len(people)}}


# ------------------------------------------------------------------ hooks (registered in routes/gang.py)

_META_KEYS = ("team", "me", "members")


def before_entry_save(conn, worker: dict, data: dict) -> None:
    """Turn data["team"] into the recorder's own share + meta.members (hashed)."""
    team = data.pop("team", None)
    meta = data.get("meta") if isinstance(data.get("meta"), dict) else None
    if meta and any(k in meta for k in _META_KEYS) and not team:
        # never accept member allocations that were not computed here
        meta = {k: v for k, v in meta.items() if k not in _META_KEYS}
        data["meta"] = meta or None
    if not team:
        return
    if not isinstance(team, dict):
        raise HTTPException(422, "team must be an object")
    if (data.get("entry_type") or "work") != "work":
        raise HTTPException(422, "team allocation only applies to work entries")
    al = allocate(conn, worker, data, team)
    me = al["me"]
    data["hours"] = me["hours"]
    data["amount_paid"], data["amount_pending"] = me["paid"], me["pending"]
    meta = dict(meta or {})
    meta["team"] = al["team"]
    meta["me"] = {k: me[k] for k in ("hours", "paid", "pending", "shortfall")}
    meta["members"] = al["members"]
    data["meta"] = meta


def after_entry_save(conn, worker: dict, saved: dict) -> None:
    """Write entry_members rows for the allocation that is in the (hashed) meta."""
    meta = saved.get("meta")
    if not isinstance(meta, dict) or not meta.get("members"):
        return
    for m in meta["members"]:
        row = get_member(conn, worker["id"], m.get("member_id"))
        if not row:
            raise HTTPException(422, "team member not found for this worker")
        conn.insert("INSERT INTO entry_members (entry_id, member_id, hours, amount_paid, amount_pending, "
                    "share_of_amount) VALUES (?,?,?,?,?,?)",
                    (saved["id"], row["id"], m.get("hours"), _f(m.get("paid")), _f(m.get("pending")),
                     m.get("share")))


def summary_extras(conn, worker: dict, summary: dict) -> None:
    n = conn.execute("SELECT COUNT(*) AS n FROM gang_members WHERE worker_id=? AND active=1",
                     (worker["id"],)).fetchone()["n"]
    if n:
        bal = member_balances(conn, worker)
        summary["team"] = {"members": n, "pending": round(sum(m["pending"] for m in bal["members"]), 2),
                           "shortfall": round(sum(m["shortfall"] for m in bal["members"]), 2),
                           "women": sum(1 for m in bal["members"] if m["gender"] == "F")}


# ------------------------------------------------------------------ balances

def _rows_for(conn, worker_id: int) -> list:
    return conn.execute(
        "SELECT em.*, e.work_date, e.contractor, e.site, e.engagement_id FROM entry_members em "
        "JOIN entries e ON e.id=em.entry_id WHERE e.worker_id=? ORDER BY e.id", (worker_id,)).fetchall()


def _blank(m: Optional[dict]) -> dict:
    return {"days": 0, "hours": 0.0, "earned": 0.0, "paid": 0.0, "pending": 0.0, "shortfall": 0.0,
            "underpaid_days": 0, "last_date": None, "entries": 0}


def _add(b: dict, dates: set, work_date, hours, paid, pending, shortfall) -> None:
    paid, pending = _f(paid), _f(pending)
    b["entries"] += 1
    b["hours"] += _f(hours)
    b["paid"] += paid
    b["pending"] += pending
    b["earned"] += paid + pending
    b["shortfall"] += _f(shortfall)
    if _f(shortfall) > 0:
        b["underpaid_days"] += 1
    if _f(hours) > 0 or paid + pending > 0:
        dates.add(work_date)
    if not b["last_date"] or (work_date or "") > b["last_date"]:
        b["last_date"] = work_date


def _fin(b: dict, dates: set) -> dict:
    b["days"] = len(dates)
    for k in ("hours", "earned", "paid", "pending", "shortfall"):
        b[k] = round(b[k], 2)
    return b


def member_balances(conn, worker: dict, include_inactive: bool = True, min_wage: Optional[float] = None) -> dict:
    """Per-person earned / paid / pending / minimum-wage shortfall from team work entries.
    `min_wage` overrides the ledger's per-city minimum (used for the notified rate)."""
    min_daily = min_wage or wages.city_info(worker["city"])["min_daily_wage"]
    members = list_members(conn, worker["id"], include_inactive=include_inactive)
    acc = {m["id"]: (_blank(m), set()) for m in members}
    for r in _rows_for(conn, worker["id"]):
        if r["member_id"] not in acc:
            continue
        b, dates = acc[r["member_id"]]
        h = r["hours"]
        sf = (wages.wage_check(min_daily, h, _f(r["amount_paid"]) + _f(r["amount_pending"]))["shortfall"]
              if h is not None else 0.0)
        _add(b, dates, r["work_date"], h, r["amount_paid"], r["amount_pending"], sf)
    out = []
    for m in members:
        b, dates = acc[m["id"]]
        out.append({**member_view(m), **_fin(b, dates)})
    # the recorder's own share of the same team entries
    me_b, me_dates = _blank(None), set()
    for e in ledger.list_entries(conn, worker["id"], newest_first=False):
        meta = e.get("meta")
        if isinstance(meta, dict) and meta.get("members"):
            h = e["hours"]
            sf = (wages.wage_check(min_daily, h, _f(e["amount_paid"]) + _f(e["amount_pending"]))["shortfall"]
                  if h is not None else 0.0)
            _add(me_b, me_dates, e["work_date"], h, e["amount_paid"], e["amount_pending"], sf)
    me = {"id": None, "name": worker["name"], "relation": None, "gender": None, "active": True,
          **_fin(me_b, me_dates)}
    women = [m for m in out if m["gender"] == "F"]
    return {"members": out, "me": me,
            "totals": {"earned": round(sum(m["earned"] for m in out), 2),
                       "paid": round(sum(m["paid"] for m in out), 2),
                       "pending": round(sum(m["pending"] for m in out), 2),
                       "shortfall": round(sum(m["shortfall"] for m in out), 2),
                       "women": len(women), "women_days": sum(m["days"] for m in women),
                       "women_hours": round(sum(m["hours"] for m in women), 2),
                       "women_pending": round(sum(m["pending"] for m in women), 2)},
            "min_daily_wage": min_daily}


def member_entries(conn, worker_id: int, member_id: int) -> list:
    return [{"entry_id": r["entry_id"], "work_date": r["work_date"], "contractor": r["contractor"],
             "site": r["site"], "hours": r["hours"], "paid": r["amount_paid"], "pending": r["amount_pending"],
             "share": r["share_of_amount"]} for r in _rows_for(conn, worker_id) if r["member_id"] == member_id]


def verify_members(conn, worker_id: int) -> dict:
    """Do the entry_members rows still match the allocation sealed in each entry's meta? (The meta
    itself is covered by the entry hash, so ledger.verify catches edits there.)"""
    rows = _rows_for(conn, worker_id)
    by_entry: dict = {}
    for r in rows:
        by_entry.setdefault(r["entry_id"], {})[r["member_id"]] = r
    bad = []
    for e in ledger.list_entries(conn, worker_id, newest_first=False):
        meta = e.get("meta")
        sealed = meta.get("members") if isinstance(meta, dict) else None
        have = by_entry.pop(e["id"], {})
        if not sealed and not have:
            continue
        sealed = {m["member_id"]: m for m in (sealed or [])}
        if set(sealed) != set(have):
            bad.append(e["id"]); continue
        for mid, m in sealed.items():
            r = have[mid]
            if (abs(_f(m.get("paid")) - _f(r["amount_paid"])) > 0.005 or abs(_f(m.get("pending")) - _f(r["amount_pending"])) > 0.005
                    or abs(_f(m.get("hours")) - _f(r["hours"])) > 0.005):
                bad.append(e["id"]); break
    bad.extend(by_entry)    # rows pointing at an entry that is not a team entry
    return {"valid": not bad, "mismatched_entries": sorted(set(bad))}


# ------------------------------------------------------------------ detection ("meri biwi aur maine")

PAIR_MARKERS = (
    # hindi (roman + devanagari)
    "hum dono", "hum donon", "hum teeno", "hum tino", "hum log", "hamari jodi", "hamari team", "hum sab", "hum char",
    "hum teen", "meri jodi", "dono ne", "dono ko", "dono ka", "dono mile", "dono ko mile", "biwi ke saath", "patni ke saath",
    "wife ke saath", "hum do", "hum dono ne",
    "हम दोनों", "हम दोनो", "हम तीनों", "हम सब", "हम लोग", "हमारी जोड़ी", "हमारी टीम", "दोनों ने", "दोनों को", "दोनों का",
    "बीवी के साथ", "पत्नी के साथ",
    # bengali / odia / tamil / telugu / kannada / malayalam
    "আমরা দুজন", "আমরা দুইজন", "আমরা সবাই", "দুজনকে", "দুজনে", "আমাদের জুটি",
    "ଆମେ ଦୁହେଁ", "ଆମେ ଦୁଇଜଣ", "ଆମେ ସମସ୍ତେ", "ଦୁହିଁଙ୍କୁ", "ଆମର ଯୋଡ଼ି",
    "நாங்கள் இருவரும்", "நாங்கள் இருவர்", "இருவரும்", "இருவருக்கும்", "நாங்கள் மூவரும்", "எங்கள் ஜோடி",
    "మేమిద్దరం", "మేమిద్దరము", "మేము ఇద్దరం", "ఇద్దరికీ", "మా జంట", "మేమంతా",
    "ನಾವಿಬ್ಬರು", "ನಾವಿಬ್ಬರೂ", "ಇಬ್ಬರಿಗೂ", "ನಮ್ಮ ಜೋಡಿ", "ನಾವೆಲ್ಲರೂ",
    "ഞങ്ങൾ രണ്ടുപേരും", "ഞങ്ങൾ രണ്ടു പേരും", "രണ്ടുപേർക്കും", "ഞങ്ങളുടെ ജോഡി", "ഞങ്ങൾ എല്ലാവരും",
    # english
    "both of us", "the two of us", "we both", "we two", "we three", "me and my", "my wife and i", "my husband and i",
    "us two", "both of them", "our team", "our pair", "we all worked",
)
# "<I> and <NAME>" / "<NAME> and <I>" -> capture the name
_NAME_PATTERNS = (
    r"\b(?:main|mai|mein|maine)\s+aur\s+(?P<n>[A-Za-z]+)", r"(?P<n>[A-Za-z]+)\s+aur\s+(?:main|mai|maine)\b",
    r"\b(?:me|i)\s+and\s+(?P<n>[A-Za-z]+)", r"(?P<n>[A-Za-z]+)\s+and\s+(?:me|i)\b",
    r"(?:मैं|मैंने|मै)\s+और\s+(?P<n>[^\s,।.]+)", r"(?P<n>[^\s,।.]+)\s+और\s+(?:मैं|मैंने|मै)",
    r"আমি\s+(?:আর|ও|এবং)\s+(?P<n>[^\s,।.]+)", r"(?P<n>[^\s,।.]+)\s+(?:আর|ও|এবং)\s+আমি",
    r"ମୁଁ\s+(?:ଓ|ଆଉ)\s+(?P<n>[^\s,।.]+)", r"(?P<n>[^\s,।.]+)\s+(?:ଓ|ଆଉ)\s+ମୁଁ",
    r"நானும்\s+(?P<n>[^\s,।.]+?)(?:வும்|யும்|ும்)(?:\s|$|,|\.)", r"(?P<n>[^\s,।.]+?)(?:வும்|யும்|ும்)\s+நானும்",
    r"నేను\s*(?:మరియు|,|&)\s*(?P<n>[^\s,।.]+)", r"(?P<n>[^\s,।.]+)\s*(?:మరియు|,)\s*నేను",
    r"ನಾನು\s+(?:ಮತ್ತು|ಹಾಗೂ)\s+(?P<n>[^\s,।.]+)", r"(?P<n>[^\s,।.]+)\s+(?:ಮತ್ತು|ಹಾಗೂ)\s+ನಾನು",
    r"ഞാനും\s+(?P<n>[^\s,।.]+?)(?:യും|ും)(?:\s|$|,|\.)", r"(?P<n>[^\s,।.]+?)(?:യും|ും)\s+ഞാനും",
)
_STOP = {"main", "mai", "mein", "maine", "aur", "and", "i", "me", "my", "we", "hum", "ne", "ka", "ki", "ko", "se", "ke",
         "the", "a", "aaj", "kal", "kaam", "work", "worked", "both", "dono", "bhi", "sab", "all", "today", "yesterday",
         "ye", "yeh", "wo", "woh", "is", "was", "at", "in", "on", "to", "for", "of", "hum", "ham", "mera", "meri", "mere",
         "ने", "का", "की", "को", "से", "के", "भी", "सब", "आज", "कल", "काम", "दोनों", "हम", "मेरी", "मेरा", "मेरे", "ने", "में"}
_COUNT2 = ("dono", "donon", "दोनों", "दोनो", "दुजन", "দুজন", "ଦୁହେଁ", "இருவரும்", "இருவர்", "ఇద్దరం", "ఇద్దరు", "ಇಬ್ಬರು", "രണ്ടുപേർ", "both", "two")
_COUNT3 = ("teeno", "tino", "तीनों", "তিনজন", "ତିନିଜଣ", "மூவரும்", "ముగ్గురు", "ಮೂವರು", "മൂന്നുപേർ", "three")


def _has_word(text: str, word: str) -> bool:
    w = word.casefold()
    if re.fullmatch(r"[a-z\- ]+", w):
        return re.search(r"(?<![a-z])" + re.escape(w) + r"(?![a-z])", text) is not None
    return w in text


def detect(transcript: str, members: list) -> dict:
    """Does the utterance say more than one person worked? Returns
    {team_hint, mentioned (member ids), new_names, relations (unmatched relation keys), count}."""
    text = (transcript or "").casefold()
    out = {"team_hint": False, "mentioned": [], "new_names": [], "relations": [], "count": None}
    if not text.strip():
        return out
    mentioned = []
    for m in members:
        n = m["name"].casefold()
        if len(n) >= 2 and n in text and m["id"] not in mentioned:
            mentioned.append(m["id"])
    rels = [rel for rel, words in REL_ALIASES.items() if rel not in ("coworker",)
            and any(_has_word(text, w) for w in words)
            and re.search(r"(?:meri|mera|mere|my|मेरी|मेरा|मेरे|আমার|ମୋ|ମୋର|என்|నా|ನನ್ನ|എന്റെ)\s*" + r"\S{0,3}\s*", text)]
    unmatched = []
    for rel in rels:
        cands = [m for m in members if m["relation"] == rel]
        if len(cands) == 1:
            if cands[0]["id"] not in mentioned:
                mentioned.append(cands[0]["id"])
        elif not cands:
            unmatched.append(rel)
    names = []
    existing = {m["name"].casefold() for m in members}
    rel_words = {w.casefold() for ws in REL_ALIASES.values() for w in ws}
    for pat in _NAME_PATTERNS:
        for mt in re.finditer(pat, text if pat.isascii() else transcript, re.I):
            n = (mt.group("n") or "").strip(" ,.।")
            if len(n) < 2 or n.casefold() in _STOP or n.casefold() in rel_words or n.casefold() in existing:
                continue
            if re.search(r"\d", n):
                continue
            if any(n.casefold().startswith(x) or x.startswith(n.casefold()) for x in existing if len(x) >= 2):
                continue
            if n.casefold() not in [x.casefold() for x in names]:
                names.append(n[:1].upper() + n[1:] if n.isascii() else n)
    count = 3 if any(_has_word(text, w) for w in _COUNT3) else (2 if any(_has_word(text, w) for w in _COUNT2) else None)
    marker = any(_has_word(text, mk) for mk in PAIR_MARKERS)
    out.update({"mentioned": mentioned, "new_names": names[:4], "relations": unmatched, "count": count})
    out["team_hint"] = bool(marker or mentioned or names or rels or count)
    return out


# ------------------------------------------------------------------ group claim (Code on Wages s.45(5))

def claim_data(conn, worker: dict, member_ids: Optional[list] = None, today: Optional[date] = None) -> dict:
    """Everyone on the application: the recorder (whole ledger, same figures as the single s.45
    claim) plus each team member (their team-work shares), with claimed = pending + shortfall."""
    today = today or date.today()
    entries = ledger.list_entries(conn, worker["id"], newest_first=False)
    summ = ledger.summary(conn, worker)
    ctx = casework.claim_context(conn, worker, entries, summ, today)
    rate = (ctx.get("rate") or {}).get("total")
    bal = member_balances(conn, worker, include_inactive=False)
    bal_notified = member_balances(conn, worker, include_inactive=False, min_wage=rate) if rate else None
    people = [{"id": None, "name": worker["name"], "relation": "lead", "gender": None,
               "days": summ["days_worked"], "hours": summ["total_hours"],
               "earned": round(summ["total_paid"] + summ["total_pending"], 2), "paid": summ["total_paid"],
               "pending": summ["total_pending"], "shortfall": summ["total_shortfall"],
               "shortfall_notified": ctx["shortfall_notified"], "lead": True}]
    chosen = {int(i) for i in member_ids} if member_ids else None
    for i, m in enumerate(bal["members"]):
        if chosen is not None and m["id"] not in chosen:
            continue
        if not m["entries"]:
            continue          # no recorded work, nothing to claim for this person
        sn = bal_notified["members"][i]["shortfall"] if bal_notified else None
        people.append({**m, "lead": False, "shortfall_notified": sn})
    for p in people:
        p["claimed"] = round(p["pending"] + p["shortfall"], 2)
    dates = [e["work_date"] for e in entries]
    return {"people": people, "member_count": len(people) - 1,
            "total_claimed": round(sum(p["claimed"] for p in people), 2),
            "total_pending": round(sum(p["pending"] for p in people), 2),
            "total_paid": round(sum(p["paid"] for p in people), 2),
            "total_earned": round(sum(p["earned"] for p in people), 2),
            "total_shortfall": round(sum(p["shortfall"] for p in people), 2),
            "total_days": sum(p["days"] for p in people),
            "women": sum(1 for p in people if p["gender"] == "F"),
            "start": min(dates) if dates else "-", "end": max(dates) if dates else "-",
            "ctx": ctx, "summary": summ, "entries": entries}


def render_claim(worker: dict, data: dict, official_lang: str, verify: dict,
                 today: Optional[date] = None, extra_html: str = "") -> str:
    """Printable s.45(5) group application: official language / worker language / English."""
    from html import escape
    from . import complaint
    today = today or date.today()
    ctx, wl = data["ctx"], worker["language"]
    langs = []
    for code in (official_lang, wl, "en-IN"):
        if i18n.short(code) not in [i18n.short(c) for c in langs]:
            langs.append(code)
    klass = ["l-off", "l-wk", "l-en"]

    def tri(key: str) -> str:
        return "".join(f'<span class="{"l-en" if i18n.short(c) == "en" else klass[min(i, 1)]}" lang="{c}">'
                       f'{escape(i18n.label(key, c))}</span>' for i, c in enumerate(langs))

    def slash(key: str) -> str:
        return " / ".join(escape(i18n.label(key, c)) for c in langs)

    def th(key: str, cls: str = "") -> str:
        return f"<th class='{cls}'>{tri(key)}</th>"

    money = complaint._money
    emp = ctx["employer"]
    people = data["people"]
    others = [p["name"] for p in people if not p["lead"]]
    employer = f" ({emp['contractor']})" if emp.get("contractor") else ""
    stmts = []
    for code in langs:
        stmts.append(f'<div class="statement" lang="{code}">' + escape(gang_text.statement(
            code, lead=worker["name"], n_others=len(others), names=", ".join(others) or "-", city=worker["city"],
            employer=employer, start=data["start"], end=data["end"], days=money(data["total_days"]),
            earned=money(data["total_earned"]), paid=money(data["total_paid"]),
            pending=money(data["total_pending"]), short=money(data["total_shortfall"]))) + "</div>")
    rows = []
    for n, p in enumerate(people, 1):
        rel = ("" if p["lead"] else escape(gang_text.relation_label(p["relation"], wl)))
        who = escape(p["name"]) + (" <small class='verify'>(" + escape(i18n.label("g_lead", wl)) + ")</small>" if p["lead"] else "")
        rows.append(
            f"<tr><td>{n}</td><td>{who}{'<br><small>' + rel + '</small>' if rel else ''}</td>"
            f"<td class='n'>{money(p['days'])}</td><td class='n'>{money(p['hours'])}</td>"
            f"<td class='n'>{money(p['earned'])}</td><td class='n'>{money(p['paid'])}</td>"
            f"<td class='n'>{money(p['pending'])}</td>"
            f"<td class='n {'warn' if p['shortfall'] > 0 else ''}'>{money(p['shortfall'])}</td>"
            f"<td class='n'><b>{money(p['claimed'])}</b></td>"
            f"<td class='thumb'>&nbsp;<br>&nbsp;<br>&nbsp;</td></tr>")
    tot = (f"<tr><th></th><th>{tri('g_total')}</th><th class='n'>{money(data['total_days'])}</th><th></th>"
           f"<th class='n'>{money(data['total_earned'])}</th><th class='n'>{money(data['total_paid'])}</th>"
           f"<th class='n'>{money(data['total_pending'])}</th><th class='n'>{money(data['total_shortfall'])}</th>"
           f"<th class='n'>{money(data['total_claimed'])}</th><th></th></tr>")
    table = (f"<table><thead><tr><th>#</th>{th('g_person')}{th('days_worked', 'n')}{th('hours', 'n')}{th('g_earned', 'n')}"
             f"{th('paid', 'n')}{th('pending', 'n')}{th('short', 'n')}{th('claimed_label', 'n')}{th('g_consent')}</tr></thead>"
             f"<tbody>{''.join(rows)}</tbody><tfoot>{tot}</tfoot></table>")
    consent = "".join(f'<p lang="{c}">{escape(i18n.label("g_consent_line", c))}</p>' for c in langs)
    sign = "".join(f"<div class='sign'>{escape(p['name'])} &nbsp; ({today.isoformat()})</div>" for p in people)
    rate = ctx.get("rate")
    notified = ""
    if ctx.get("shortfall_notified") is not None:
        notified = (f"<tr><td>{tri('shortfall_notified')}</td><td>"
                    f"{money(sum((p.get('shortfall_notified') or 0) for p in people))}"
                    + (f" <span class='verify'>({slash('verify_flag')})</span>" if (rate or {}).get("verify") else "") + "</td></tr>")
    valid = verify["valid"]
    integrity = (f"<span class='ok'>{escape(i18n.label('chain_valid', wl))} / {escape(i18n.label('chain_valid', 'en-IN'))}</span>"
                 if valid else f"<span class='warn'>{escape(i18n.label('chain_broken', wl))} / {escape(i18n.label('chain_broken', 'en-IN'))}</span>")
    kv = lambda key, val: f"<tr><td>{tri(key)}</td><td>{val}</td></tr>"
    css = complaint.CSS + ".thumb{width:22%;min-width:90px}.sign{height:46px}"
    to_val = tri("claim_to_value") + "<small class='verify'>" + slash("claim_verify_authority") + "</small>"
    help_val = "<b>" + complaint.HELPLINE + "</b> <span class='verify'>(" + slash("verify_flag") + ")</span>"
    hash_val = "<span class='hash'>" + escape(verify["head_hash"]) + "</span>"
    title = escape(i18n.label("gclaim_title", "en-IN"))
    print_lbl = escape(i18n.label("print_btn", "en-IN")) + " / " + escape(i18n.label("print_btn", wl))
    head = ('<!DOCTYPE html>\n<html lang="' + official_lang[:2] + '" translate="no"><head><meta charset="utf-8">'
            '<meta name="google" content="notranslate"><meta name="viewport" content="width=device-width, initial-scale=1">'
            '<title>Hisaab - ' + escape(worker["name"]) + ' - ' + title + '</title>' + complaint.FONTS
            + '<style>' + css + '</style></head><body><div class="page">'
            '<button class="btn noprint" onclick="window.print()">' + print_lbl + '</button>')
    lead_tbl = (kv("name", escape(worker["name"])) + kv("city", escape(worker["city"]))
                + kv("phone", escape(worker["phone"] or "-")))
    emp_tbl = (kv("contractor", escape(emp.get("contractor") or "-"))
               + kv("principal_employer", escape(emp.get("principal_employer") or "-"))
               + kv("sites", escape(emp.get("site") or "-"))
               + kv("period", data["start"] + " &rarr; " + data["end"]))
    totals_tbl = (kv("g_total_claimed", "<b>" + money(data["total_claimed"]) + "</b>")
                  + kv("g_women", str(data["women"])) + notified)
    relief = "".join(f"<li>{tri(k)}</li>" for k in ("relief_1", "relief_2", "relief_3", "relief_4"))
    legal = "".join(f"<li>{tri(k)}</li>" for k in ("legal_17", "legal_43", "legal_45")) \
        + f"<li><b>{tri('legal_45_5')}</b></li>" + "".join(f"<li>{tri(k)}</li>" for k in ("legal_59", "legal_osh"))
    return (head + f"<h1>{tri('gclaim_title')}</h1><table class='kv'>{kv('to', to_val)}{kv('helpline', help_val)}"
            f"{kv('date_of_application', today.isoformat())}</table>"
            f"<h2>{tri('gclaim_subject')}</h2>"
            f"<h2>{tri('g_lead')}</h2><table class='kv'>{lead_tbl}</table>"
            f"<h2>{tri('employer_details')}</h2><table class='kv'>{emp_tbl}</table>"
            f"<h2>{tri('g_members_title')} ({len(people)})</h2>{table}"
            f"<table class='kv'>{totals_tbl}</table>"
            f"<p class='note'>{slash('g_note')}</p>"
            f"<h2>{tri('statement')}</h2>{''.join(stmts)}"
            f"<h2>{tri('relief_title')}</h2><ol class='law'>{relief}</ol>"
            f"<h2>{tri('legal_title')}</h2><ul class='law'>{legal}</ul>"
            f"<h2>{tri('integrity')}</h2><table class='kv'>{kv('chain_valid', integrity)}{kv('head_hash', hash_val)}</table>"
            f"{extra_html}"
            f"<h2>{tri('g_consent')}</h2>{consent}{sign}"
            f"<p class='note'>{slash('claim_note')}</p>"
            "<p class='note'>Generated by Hisaab. Each ledger row is chained with SHA-256 so later edits are detectable. "
            "Minimum wage values marked VERIFY come from secondary sources.</p></div></body></html>")


def packet_section(conn, worker: dict, lang: str = "en-IN") -> str:
    """HTML block for the caseworker case packet when the worker has team members with work."""
    from html import escape
    bal = member_balances(conn, worker, include_inactive=False)
    rows = [m for m in bal["members"] if m["entries"]]
    if not rows:
        return ""
    money = i18n.num
    body = "".join(
        f"<tr><td>{escape(m['name'])}</td><td>{escape(gang_text.relation_label(m['relation'], lang))}</td>"
        f"<td>{escape(m['gender'] or '-')}</td><td class='n'>{money(m['days'])}</td><td class='n'>{money(m['hours'])}</td>"
        f"<td class='n'>{money(m['paid'])}</td><td class='n'>{money(m['pending'])}</td>"
        f"<td class='n'>{money(m['shortfall'])}</td></tr>" for m in rows)
    L = lambda k: escape(i18n.label(k, lang))
    t = bal["totals"]
    return (f"<h2>{L('g_members_title')} ({len(rows)})</h2><table><thead><tr><th>{L('name')}</th><th>{L('g_relation')}</th><th>F/M</th>"
            f"<th class='n'>{L('days_worked')}</th><th class='n'>{L('hours')}</th><th class='n'>{L('paid')}</th>"
            f"<th class='n'>{L('pending')}</th><th class='n'>{L('short')}</th></tr></thead><tbody>{body}</tbody></table>"
            f"<p class='note'>{L('legal_45_5')} ({L('g_women')}: {t['women']})</p>")


# ------------------------------------------------------------------ "meri biwi Sunita" -> member fields

_ADD_FILLER = {"meri", "mera", "mere", "my", "ko", "team", "mein", "me", "jodo", "jodiye", "jodna", "jod", "add", "to",
               "your", "the", "a", "name", "naam", "hai", "he", "is", "ka", "ki", "ke", "aur", "and", "please", "karo",
               "kijiye", "kar", "do", "dijiye", "member", "saath", "with", "works", "working", "kaam", "karti", "karta",
               "मेरी", "मेरा", "मेरे", "को", "टीम", "में", "जोड़ो", "जोड़िए", "जोड़ें", "जोड़", "नाम", "है", "का", "की", "के",
               "और", "कृपया", "करो", "कीजिए", "साथ", "काम", "करती", "करता", "আমার", "দলে", "যোগ", "করো", "নাম", "ମୋ", "ମୋର",
               "ଦଳରେ", "ଯୋଡ଼ନ୍ତୁ", "ନାମ", "என்", "குழுவில்", "சேர்", "பெயர்", "నా", "టీమ్‌లో", "చేర్చు", "పేరు",
               "ನನ್ನ", "ತಂಡಕ್ಕೆ", "ಸೇರಿಸಿ", "ಹೆಸರು", "എന്റെ", "ടീമിൽ", "ചേർക്കൂ", "പേര്"}


def parse_member(transcript: str) -> dict:
    """'meri patni Sunita' / 'my brother Ravi' -> {name, relation, gender} (best effort; the
    worker confirms on screen)."""
    text = transcript or ""
    low = text.casefold()
    relation = None
    for rel, words in REL_ALIASES.items():
        if any(_has_word(low, w) for w in words):
            relation = rel
            break
    rel_words = {w.casefold() for ws in REL_ALIASES.values() for w in ws}
    name = None
    for tok in re.split(r"[\s,।.;:!?\"']+", text):
        t = tok.strip()
        if len(t) < 2 or t.casefold() in rel_words or t.casefold() in _ADD_FILLER or re.search(r"\d", t):
            continue
        name = t[:1].upper() + t[1:] if t.isascii() else t
        break
    return {"name": name, "relation": relation, "gender": canon_gender(None, relation)}
