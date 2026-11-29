"""Minimum-wage table and underpayment logic.

NOTE: figures are ILLUSTRATIVE placeholders for unskilled construction work
(INR per 8-hour day). Update from the latest state notification before real use.
"""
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
