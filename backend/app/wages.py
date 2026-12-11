"""Minimum-wage table and underpayment logic.

NOTE: the CITIES figures are ILLUSTRATIVE placeholders for unskilled construction work
(INR per 8-hour day) and still drive the per-entry shortfall in the ledger. The versioned
dataset (table min_wages, see the lookup functions at the bottom) carries the notified
rates with their source and a "verify" flag; the claim and the case packet show it.
"""
from datetime import date
from typing import Optional

MIN_WAGE_NOTE = "placeholder — update from latest state notification"

# language code -> native label of official languages
OFFICIAL_LANGUAGES = {
    "kn-IN": "ಕನ್ನಡ",
    "te-IN": "తెలుగు",
    "ta-IN": "தமிழ்",
    "ml-IN": "മലയാളം",
}

CITIES = [
    {"name": "Bengaluru", "state": "Karnataka", "official_language": "kn-IN",
     "official_language_label": "ಕನ್ನಡ", "min_daily_wage": 650},
    {"name": "Hyderabad", "state": "Telangana", "official_language": "te-IN",
     "official_language_label": "తెలుగు", "min_daily_wage": 600},
    {"name": "Chennai", "state": "Tamil Nadu", "official_language": "ta-IN",
     "official_language_label": "தமிழ்", "min_daily_wage": 650},
    {"name": "Kochi", "state": "Kerala", "official_language": "ml-IN",
     "official_language_label": "മലയാളം", "min_daily_wage": 800},
]

STANDARD_HOURS = 8.0


def city_info(name: Optional[str]) -> dict:
    """Case-insensitive city lookup; falls back to Bengaluru."""
    for c in CITIES:
        if name and c["name"].lower() == name.strip().lower():
            return c
    return CITIES[0]


def wage_check(min_daily: float, hours: Optional[float], day_wage: float) -> dict:
    """Overtime is paid at 2x the hourly minimum (min_daily / 8).

    expected = min_daily + max(0, hours-8) * (min_daily/8) * 2
    shortfall only computed when hours are known and day_wage > 0.
    """
    result = {"min_daily_wage": min_daily, "expected": None, "shortfall": 0.0, "underpaid": False}
    if hours is None:
        return result
    overtime = max(0.0, hours - STANDARD_HOURS)
    expected = min_daily + overtime * (min_daily / STANDARD_HOURS) * 2
    result["expected"] = round(expected)
    if day_wage and day_wage > 0:
        shortfall = max(0.0, expected - day_wage)
        result["shortfall"] = float(round(shortfall))
        result["underpaid"] = shortfall > 0
    return result


# ---------------------------------------------------------------------------
# Versioned minimum-wage dataset (table min_wages, migration 040_casework.sql)
# ---------------------------------------------------------------------------
SKILLS = ("unskilled", "semi-skilled", "skilled", "highly-skilled")
DEFAULT_EMPLOYMENT = "construction"
DEFAULT_ZONE = {"karnataka": "Zone 1", "central": "Area A"}   # zone used when none is asked for
CITY_ZONE = {"Bengaluru": "Zone 1"}                           # city -> zone within its state
VERIFY_NOTE = "verify against the current state notification before relying on it"


def _decorate(row: Optional[dict]) -> Optional[dict]:
    if not row:
        return None
    row = dict(row)
    row["verified"] = bool(row.get("verified"))
    row["verify"] = not row["verified"]          # True -> show a "verify" flag in the UI / packet
    return row


def lookup_min_wage(conn, state: str, skill: str = "unskilled", on_date: Optional[str] = None,
                    employment: str = DEFAULT_EMPLOYMENT, zone: Optional[str] = None) -> Optional[dict]:
    """The rate in force on `on_date` (ISO, default today), or None when the dataset has nothing
    that early. Zone defaults to the state's main zone (Karnataka Zone 1, central Area A)."""
    on_date = on_date or date.today().isoformat()
    zone = zone or DEFAULT_ZONE.get((state or "").strip().lower())
    sql = ("SELECT * FROM min_wages WHERE lower(state)=? AND lower(employment)=? AND lower(skill)=? "
           "AND effective_from<=?")
    params = [(state or "").strip().lower(), employment.lower(), (skill or "unskilled").lower(), on_date]
    if zone:
        sql += " AND lower(zone)=?"
        params.append(zone.lower())
    sql += " ORDER BY effective_from DESC, id DESC LIMIT 1"
    return _decorate(conn.execute(sql, params).fetchone())


def min_wage_for_city(conn, city: Optional[str], on_date: Optional[str] = None,
                      skill: str = "unskilled") -> Optional[dict]:
    info = city_info(city)
    return lookup_min_wage(conn, info["state"], skill, on_date, zone=CITY_ZONE.get(info["name"]))


def min_wage_rows(conn, state: Optional[str] = None) -> list:
    if state:
        rows = conn.execute("SELECT * FROM min_wages WHERE lower(state)=? "
                            "ORDER BY state, zone, skill, effective_from DESC",
                            (state.strip().lower(),)).fetchall()
    else:
        rows = conn.execute("SELECT * FROM min_wages ORDER BY state, zone, skill, "
                            "effective_from DESC").fetchall()
    return [_decorate(r) for r in rows]


# ---------------------------------------------------------------------------
# rules: data-driven day minimum (table min_wage_rates, migration 160_rules.sql)
# ---------------------------------------------------------------------------
RATE_SKILLS = ("unskilled", "semi_skilled", "skilled", "highly_skilled")   # rules:
RATE_CATEGORY = "construction"                                              # rules:


def rate_for(conn, state: str, skill: str = "unskilled", on_date: Optional[str] = None,  # rules:
             category: str = RATE_CATEGORY, zone: Optional[str] = None) -> Optional[dict]:
    """The min_wage_rates row in force on `on_date` (newest effective_from <= date), or None.
    A skill with no row of its own falls back to unskilled (row['skill_fallback'] = True).
    A zone-specific row beats a zone-less one when `zone` is given."""
    on_date = (on_date or date.today().isoformat())[:10]
    st = (state or "").strip().lower()
    for sk, fb in ((skill or "unskilled", False), ("unskilled", True)):
        sql = ("SELECT * FROM min_wage_rates WHERE lower(state)=? AND lower(category)=? AND lower(skill)=? "
               "AND effective_from<=? AND (zone IS NULL OR zone='' OR lower(zone)=?) "
               "ORDER BY effective_from DESC, (CASE WHEN zone IS NULL OR zone='' THEN 0 ELSE 1 END) DESC, id DESC LIMIT 1")
        row = conn.execute(sql, (st, category.lower(), sk.lower(), on_date, (zone or "-").lower())).fetchone()
        if row:
            row = dict(row)
            row["verified"] = bool(row.get("verified"))
            row["skill_fallback"] = fb and (skill or "unskilled") != "unskilled"
            return row
        if sk == "unskilled":
            break
    return None


def min_daily_wage(conn, city: Optional[str], on_date: Optional[str] = None,  # rules:
                   skill: str = "unskilled") -> float:
    """Day minimum used by the ledger. Reads min_wage_rates; same figure as city_info()['min_daily_wage']
    until someone adds a newer rate. Falls back to the built-in CITIES figure when the table has none."""
    info = city_info(city)
    try:
        row = rate_for(conn, info["state"], skill, on_date)
    except Exception:  # table missing (very old DB) -> built-in figure
        row = None
    if not row:
        return info["min_daily_wage"]
    v = float(row["amount_per_day"])
    return int(v) if v == int(v) else v
