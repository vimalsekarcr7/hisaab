"""Pure scoring helpers shared by eval/run_eval.py and backend/tests/test_goldset_rules.py (no network)."""
import json
import pathlib
import re
import unicodedata
from datetime import date, timedelta

ROOT = pathlib.Path(__file__).resolve().parent
LANGS = ["hi-IN", "bn-IN", "od-IN", "ta-IN", "te-IN", "kn-IN", "ml-IN", "en-IN"]
# lang: new languages (text-only goldset, 5 utterances each) and the Bhojpuri/Maithili/Magahi rows that run through the
# Hindi parser. They are NOT in LANGS, so the published 212-utterance eval numbers stay as measured.
NEW_LANGS = ["mr-IN", "gu-IN", "pa-IN", "as-IN", "hi-IN-dialect"]
MONEY = ("amount_paid", "amount_pending", "advance", "amount")
# fields that must stay null when the speaker did not say them
NULL_CHECK = ("hours", "start_time", "end_time", "amount_paid", "amount_pending", "advance", "amount",
              "contractor", "site")
EVAL_TODAY = date(2026, 12, 11)  # fixed "today" so date words are scored deterministically


def load_goldset(langs=None):
    rows = []
    for lang in langs or LANGS:
        p = ROOT / "goldset" / f"{lang}.jsonl"
        if p.exists():
            rows += [json.loads(l) for l in p.read_text(encoding="utf-8").splitlines() if l.strip()]
    return rows


# ------------------------------------------------------------------ text distance

def _norm_text(s: str) -> str:
    s = unicodedata.normalize("NFC", s or "").lower()
    s = "".join(str(unicodedata.digit(c)) if c.isdigit() and not c.isascii() else c for c in s)
    s = re.sub(r"[‌‍]", "", s)                       # ZWNJ/ZWJ
    s = re.sub(r"[^\w\s]|_", " ", s)                           # punctuation incl. danda
    return re.sub(r"\s+", " ", s).strip()


def _edit(a, b) -> int:
    prev = list(range(len(b) + 1))
    for i, x in enumerate(a, 1):
        cur = [i]
        for j, y in enumerate(b, 1):
            cur.append(min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + (x != y)))
        prev = cur
    return prev[-1]


def wer(ref: str, hyp: str) -> float:
    r, h = _norm_text(ref).split(), _norm_text(hyp).split()
    return _edit(r, h) / max(len(r), 1)


def cer(ref: str, hyp: str) -> float:
    r, h = _norm_text(ref).replace(" ", ""), _norm_text(hyp).replace(" ", "")
    return _edit(r, h) / max(len(r), 1)


# ------------------------------------------------------------------ field scoring

def _eq(a, b) -> bool:
    if a is None or b is None:
        return a is None and b is None
    return abs(float(a) - float(b)) < 0.01


def _name_match(exp, got) -> bool:
    from app import engagements
    if exp is None:
        return got is None
    if not got:
        return False
    ka, kb = engagements.sound_key(exp), engagements.sound_key(got)
    return bool(ka) and (engagements._same(exp, got) or ka in kb or kb in ka)


def score(expect: dict, draft: dict, today: date = EVAL_TODAY) -> dict:
    """Per-utterance booleans for one extracted draft against the gold expectation."""
    s = {}
    s["entry_type"] = (draft.get("entry_type") or "work") == expect["entry_type"]
    s["amount"] = all(_eq(expect[f], draft.get(f)) for f in MONEY)
    s["hours"] = _eq(expect["hours"], draft.get("hours"))
    s["times"] = (expect["start_time"] == draft.get("start_time") and expect["end_time"] == draft.get("end_time"))
    s["contractor"] = _name_match(expect["contractor"], draft.get("contractor"))
    s["site"] = None if expect["site"] is None else _name_match(expect["site"], draft.get("site"))
    off = expect.get("day_offset")
    s["date"] = None if off is None else draft.get("work_date") == (today + timedelta(days=off)).isoformat()
    # hallucination: a money value in the draft that the speaker never said (any role)
    said = {float(expect[f]) for f in MONEY if expect[f] is not None}
    got = [float(draft[f]) for f in MONEY if draft.get(f) is not None]
    s["hallucinated"] = any(all(abs(g - x) > 0.01 for x in said) for g in got)
    s["has_amount_out"] = bool(got)
    # null-correctness: of the fields that should be null, were any invented?
    nulls = [f for f in NULL_CHECK if expect.get(f) is None]
    s["null_total"] = len(nulls)
    s["null_violations"] = sum(1 for f in nulls if draft.get(f) not in (None, ""))
    s["all_core"] = s["entry_type"] and s["amount"] and s["hours"]
    return s


def aggregate(scores: list) -> dict:
    n = len(scores)
    if not n:
        return {"n": 0}

    def rate(key):
        vals = [x[key] for x in scores if x[key] is not None]
        return round(sum(vals) / len(vals), 4) if vals else None

    nt = sum(x["null_total"] for x in scores)
    return {"n": n, "entry_type": rate("entry_type"), "amount": rate("amount"), "hours": rate("hours"),
            "contractor": rate("contractor"), "site": rate("site"), "date": rate("date"),
            "all_core": rate("all_core"),
            "hallucinated_amount": round(sum(x["hallucinated"] for x in scores) / n, 4),
            "null_violation": round(sum(x["null_violations"] for x in scores) / nt, 4) if nt else None}
