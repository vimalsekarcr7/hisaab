"""Voice accuracy for money: field-level corrections and the keypad double-check.

* parse_rules / parse_llm   turn "nahi, 500 the" / "8 nahi 10 ghante" / "kal ka tha" into field changes
* apply                     merges ONLY those fields into a pending confirm-tool draft
* keypad_need               when a typed amount is required before saving (large or doubtful amounts)

Nothing here writes to the ledger; voice_agent.py re-runs the tool PREVIEW afterwards and still waits for
an explicit yes (or a matching typed amount).
"""
import logging
import re
from dataclasses import dataclass, field
from datetime import date, timedelta
from typing import Optional

from . import agent_tools, extractor, sarvam
from .config import settings
from .voice_agent_text import HOUR_WORDS, NO, TYPE_WORDS

log = logging.getLogger("hisaab.voice_correction")

MONEY_KEYS = ("amount_paid", "amount_pending", "advance")
AMOUNT_KEYS = ("amount", "received", "amount_paid", "amount_pending", "advance", "kharchi")
DRAFT_FIELDS = ("work_date", "site", "contractor", "start_time", "end_time", "hours",
                "amount_paid", "amount_pending", "advance", "notes", "kharchi")   # polish: keep kharchi
MONEY_TOOLS = {"payment": "record_payment", "advance": "record_advance", "kharchi": "record_kharchi",
               "deduction": "record_deduction"}
TOOL_TYPE = {v: k for k, v in MONEY_TOOLS.items()}
LOG_TOOL = "log_work_entry"


# ------------------------------------------------------------------ tokens

def _tok(t: str) -> str:
    return t.strip(" ,.;:!?।|\"'()").lower()


_NUMERIC = re.compile(r"^\d[\d,]*(?:\.\d+)?$")
_HOUR_TOKS = {w.lower() for w in HOUR_WORDS}


def strip_negated(text: str):
    """Drop what the worker rejects ("500 nahi, 600 the" -> "600 the", "kharchi thi, payment nahi" ->
    "kharchi thi"). Returns (kept_text, rejected_tokens)."""
    toks = text.split()
    drop = set()
    rejected = []
    for i, t in enumerate(toks):
        if _tok(t) not in NO:
            continue
        drop.add(i)
        j = i - 1
        while j >= 0 and j in drop:
            j -= 1
        if j >= 0 and _tok(toks[j]) not in NO:
            drop.add(j)
            rejected.append(_tok(toks[j]))
            k = j - 1                      # "8 ghante nahi": the unit word drags its number along
            if not _NUMERIC.match(_tok(toks[j])) and k >= 0 and _NUMERIC.match(_tok(toks[k])):
                drop.add(k)
                rejected.append(_tok(toks[k]))
    kept = " ".join(t for i, t in enumerate(toks) if i not in drop)
    return kept, rejected


def _span_blank(text: str, m) -> str:
    return text[:m.start()] + " " * (m.end() - m.start()) + text[m.end():]


# ------------------------------------------------------------------ rule parser

def _type_in(text: str) -> Optional[str]:
    low = text.lower()
    best, pos = None, 10 ** 9
    for etype, words in TYPE_WORDS.items():
        for w in words:
            wl = w.lower()
            if wl.isascii():
                m = re.search(rf"(?<![a-z]){re.escape(wl)}(?![a-z])", low)
            else:
                m = re.search(re.escape(wl), low)
            if m and m.start() < pos:
                best, pos = etype, m.start()
    return best


def parse_rules(text: str, today: Optional[date] = None) -> dict:
    """Abstract field changes found in a correction. Keys: work_date, start_time, end_time, hours,
    amount_paid/amount_pending/advance (explicit role), _num (a bare number), _num_many, _rej (rejected
    numbers), contractor, site, entry_type. Empty dict = nothing recognised."""
    today = today or date.today()
    t = extractor.normalize_numbers(extractor.normalize_digits(text or ""))
    kept, rej = strip_negated(t)
    f: dict = {}
    rej_nums = []
    for r in rej:
        try:
            rej_nums.append(float(r.replace(",", "")))
        except ValueError:
            pass
    # date words
    yes_m = extractor.YESTERDAY_RE.search(kept)
    tod_m = extractor.TODAY_RE.search(kept)
    if extractor.DAY_BEFORE_RE.search(kept):
        f["work_date"] = (today - timedelta(days=2)).isoformat()
    elif yes_m and (not tod_m or yes_m.start() < tod_m.start()):
        f["work_date"] = (today - timedelta(days=1)).isoformat()
    elif tod_m:
        f["work_date"] = today.isoformat()
    # times / hours
    start, end, hours, rest = extractor._parse_times(kept)
    if start and end:
        f["start_time"], f["end_time"] = start, end
    if hours is None:
        ms = list(extractor.HOURS_RE.finditer(rest))
        if ms:
            hours = float(ms[-1].group(1))
            rest = _span_blank(rest, ms[-1])
    if hours is not None:
        f["hours"] = hours
    # role-tagged amounts (diye / baaki / advance ...), else one bare number
    amt = extractor._amounts(rest)
    for key, rk in (("paid", "amount_paid"), ("pending", "amount_pending"), ("advance", "advance")):
        if amt[key] is not None:
            f[rk] = amt[key]
    if not any(k in f for k in MONEY_KEYS):
        bare = []
        for m in extractor.NUM_RE.finditer(rest):
            try:
                bare.append(float(m.group().replace(",", "")))
            except ValueError:
                pass
        if len(bare) == 1:
            f["_num"] = bare[0]
        elif len(bare) > 1:
            f["_num_many"] = bare
    if rej_nums:
        f["_rej"] = rej_nums
    name = _trim_name(extractor._strip_titles(extractor._find_contractor(kept)))
    if name:
        f["contractor"] = name
    site = extractor._find_site(kept)
    if site:
        f["site"] = site
    et = _type_in(kept)
    if et:
        f["entry_type"] = et
    return f


_COPULA = {"tha", "the", "thi", "hai", "hain", "was", "is", "tha.", "था", "थे", "थी", "है", "हैं", "ছিল", "ছিলেন",
           "ଥିଲା", "ଥିଲେ", "ଥିଲି", "தான்", "ஆக", "ఉన్నారు", "ఆయన", "ಆಗಿತ್ತು", "ആയിരുന്നു"}


def _trim_name(name: Optional[str]) -> Optional[str]:
    """"Ramesh tha" -> "Ramesh" (the extractor may swallow the verb as a second name word)."""
    if not name:
        return name
    words = [w for w in name.split() if _tok(w) not in _COPULA]
    return " ".join(words) or None


def has_change(f: dict) -> bool:
    return any(k for k in f if k not in ("_rej",))


# ------------------------------------------------------------------ LLM parser

CORR_PROMPT = """A migrant worker in India is correcting a draft wage record that was just read back to them. They speak {lang_name} (often mixed with Hindi/English).
Current draft: {draft}
Return ONLY one JSON object: {{"changes": {{...}}}} listing ONLY the fields the worker is correcting. Allowed keys:
amount (number; the single money figure being corrected), amount_paid, amount_pending, advance (numbers, only if the role is clear), hours (number), start_time and end_time ("HH:MM" 24h), date ("YYYY-MM-DD"), contractor (name only), site (name), entry_type (one of payment, advance, kharchi, deduction).
Rules: never invent values; use only what the worker said; "aaj"/today = {today}, "kal"/yesterday = {yesterday}; numbers as plain digits; if you cannot tell what is being corrected return {{"changes": {{}}}}."""


def parse_llm(text: str, lang_name: str, current: dict, today: Optional[date] = None) -> dict:
    """Fast-model fallback for corrections the rules do not understand ("Ramesh tha"). Returns the same
    abstract dict as parse_rules. Raises SarvamError/ValueError when the model is unusable."""
    today = today or date.today()
    system = CORR_PROMPT.format(lang_name=lang_name, draft=current, today=today.isoformat(),
                                yesterday=(today - timedelta(days=1)).isoformat())
    msgs = [{"role": "system", "content": system}, {"role": "user", "content": text}]
    raw = sarvam.chat(msgs, max_tokens=1500, model=settings.agent_model, reasoning=settings.agent_reasoning)
    obj = extractor._parse_llm_json(raw)
    ch = obj.get("changes") if isinstance(obj.get("changes"), dict) else obj
    return from_llm_changes(ch if isinstance(ch, dict) else {}, today)


def _num(v) -> Optional[float]:
    try:
        x = float(str(v).replace(",", ""))
    except (TypeError, ValueError):
        return None
    return x if x >= 0 else None


def from_llm_changes(ch: dict, today: date) -> dict:
    f: dict = {}
    for k in MONEY_KEYS + ("hours",):
        v = _num(ch.get(k))
        if v is not None:
            f[k] = v
    v = _num(ch.get("amount"))
    if v is not None and not any(k in f for k in MONEY_KEYS):
        f["_num"] = v
    for k in ("start_time", "end_time"):
        if isinstance(ch.get(k), str) and re.fullmatch(r"\d{1,2}:\d{2}", ch[k].strip()):
            h, m = ch[k].strip().split(":")
            f[k] = f"{int(h):02d}:{m}"
    d = ch.get("date") or ch.get("work_date")
    if isinstance(d, str):
        d = d.strip().lower()
        try:
            f["work_date"] = date.fromisoformat(d).isoformat()
        except ValueError:
            if d in ("today", "aaj"):
                f["work_date"] = today.isoformat()
            elif d in ("yesterday", "kal"):
                f["work_date"] = (today - timedelta(days=1)).isoformat()
    for k in ("contractor", "site"):
        v = ch.get(k)
        if isinstance(v, str) and v.strip() and v.strip().lower() not in ("null", "none"):
            f[k] = (extractor._strip_titles(v.strip()) if k == "contractor" else v.strip())
    if ch.get("entry_type") in MONEY_TOOLS:
        f["entry_type"] = ch["entry_type"]
    return f


# ------------------------------------------------------------------ merge into the pending draft

@dataclass
class Applied:
    tool: str
    args: dict                       # new pending args (what commit will get)
    preview_args: dict               # args for the PREVIEW re-run
    changed: list = field(default_factory=list)
    problem: Optional[str] = None    # None | "unclear" | "which_amount"
    amount_fields: list = field(default_factory=list)   # amount keys the correction touched


def _summary_for_llm(tool: str, args: dict) -> dict:
    d = dict(args.get("draft") or {}) if tool == LOG_TOOL else {k: v for k, v in args.items()
                                                               if k in ("amount", "contractor", "site", "date",
                                                                        "received", "reason")}
    return {"tool": tool, **{k: v for k, v in d.items() if v not in (None, "") and k != "notes"}}


def current_summary(tool: str, args: dict) -> dict:
    return _summary_for_llm(tool, args)


def _apply_log(tool: str, args: dict, f: dict, lang: str) -> Applied:
    d = dict(args.get("draft") or {})
    changed, touched, problem = [], [], None
    for k in ("work_date", "contractor", "site", "start_time", "end_time", "hours"):
        if f.get(k) is not None:
            d[k] = f[k]
            changed.append(k)
    if f.get("start_time") and f.get("end_time") and f.get("hours") is None:
        d["hours"] = None                       # recomputed by the extractor/validator, never stale
    for k in MONEY_KEYS:
        if f.get(k) is not None:
            d[k] = f[k]
            changed.append(k)
            touched.append(k)
    if "_num" in f:
        target = None
        for r in f.get("_rej") or []:           # "8 nahi 10 the": the rejected figure names the field
            for k in ("hours",) + MONEY_KEYS:
                try:
                    if d.get(k) not in (None, 0) and float(d[k]) == r:
                        target = k
                except (TypeError, ValueError):
                    pass
        if target is None:
            nz = [k for k in MONEY_KEYS if d.get(k)]
            if len(nz) <= 1:
                target = nz[0] if nz else "amount_paid"
            else:
                problem = "which_amount"
        if target:
            d[target] = f["_num"]
            changed.append(target)
            if target in MONEY_KEYS:
                touched.append(target)
    elif f.get("_num_many"):
        problem = problem or "unclear"
    et = f.get("entry_type")
    new_tool = tool
    if et == "advance" and not d.get("advance") and d.get("amount_paid"):
        d["advance"], d["amount_paid"] = d["amount_paid"], 0
        changed.append("entry_type")
        touched.append("advance")
    elif et == "payment" and d.get("advance") and not d.get("amount_paid"):
        d["amount_paid"], d["advance"] = d["advance"], 0
        changed.append("entry_type")
        touched.append("amount_paid")
    elif et in ("kharchi", "deduction") and MONEY_TOOLS[et] in agent_tools.TOOLS:
        if d.get("hours") or d.get("start_time"):
            problem = problem or "unclear"       # a work day cannot silently turn into kharchi
        else:
            money = sum(float(d.get(k) or 0) for k in MONEY_KEYS)
            new_tool = MONEY_TOOLS[et]
            nargs = {"amount": money, "contractor": d.get("contractor"), "site": d.get("site"),
                     "date": d.get("work_date"), "transcript": args.get("transcript") or "", "language": lang}
            nargs = {k: v for k, v in nargs.items() if v is not None}
            return Applied(new_tool, nargs, dict(nargs), ["entry_type"], problem, ["amount"])
    elif et and et not in ("payment", "advance"):
        problem = problem or "unclear"
    if not changed and not problem:
        problem = "unclear"
    new_args = {**args, "draft": d}
    prev = {k: d[k] for k in DRAFT_FIELDS if d.get(k) is not None}
    prev.update({"transcript": "", "language": args.get("language") or lang})
    return Applied(tool, new_args, prev, changed, problem, touched)


def _apply_generic(tool: str, args: dict, f: dict, lang: str) -> Applied:
    tdef = agent_tools.TOOLS.get(tool)
    props = ((tdef.parameters or {}).get("properties") or {}) if tdef else {}
    a = dict(args)
    changed, touched, problem = [], [], None
    amt_key = "amount" if "amount" in props or "amount" in a else ("received" if "received" in props or "received" in a else None)
    val = None
    for k in MONEY_KEYS:
        if f.get(k) is not None:
            val = f[k]
    if val is None and "_num" in f:
        val = f["_num"]
    if val is None and f.get("_num_many"):
        problem = "unclear"
    if val is not None and amt_key:
        a[amt_key] = val
        changed.append(amt_key)
        touched.append(amt_key)
    for k, dest in (("contractor", "contractor"), ("site", "site"), ("work_date", "date")):
        if f.get(k) is not None and (dest in props or dest in a):
            a[dest] = f[k]
            changed.append(dest)
    et = f.get("entry_type")
    new_tool = tool
    if et and tool in TOOL_TYPE and MONEY_TOOLS[et] in agent_tools.TOOLS and TOOL_TYPE[tool] != et:
        new_tool = MONEY_TOOLS[et]
        changed.append("entry_type")
    if not changed and not problem:
        problem = "unclear"
    return Applied(new_tool, a, dict(a), changed, problem, touched)


def apply(tool: str, args: dict, f: dict, lang: str) -> Applied:
    if tool == LOG_TOOL:
        return _apply_log(tool, args, f, lang)
    return _apply_generic(tool, args, f, lang)


def set_amount(tool: str, args: dict, key: str, value: float, lang: str) -> Applied:
    """Replace one exact amount field (used when a typed amount wins after an explicit yes)."""
    if tool == LOG_TOOL:
        d = dict(args.get("draft") or {})
        d[key] = value
        prev = {k: d[k] for k in DRAFT_FIELDS if d.get(k) is not None}
        prev.update({"transcript": "", "language": args.get("language") or lang})
        return Applied(tool, {**args, "draft": d}, prev, [key], None, [key])
    a = {**args, key: value}
    return Applied(tool, a, dict(a), [key], None, [key])


# ------------------------------------------------------------------ keypad double-check

def pending_amounts(args: dict) -> dict:
    out = {}
    for src in (args or {}, (args or {}).get("draft") or {}):
        for k in AMOUNT_KEYS:
            v = _num(src.get(k)) if isinstance(src, dict) else None
            if v:
                out[k] = v
    return out


def heard_numbers(text: str) -> set:
    t = extractor.normalize_numbers(extractor.normalize_digits(text or ""))
    out = set()
    for m in extractor.NUM_RE.finditer(t):
        try:
            out.add(float(m.group().replace(",", "")))
        except ValueError:
            pass
    for w in re.split(r"[\s,.;।!?]+", t.lower()):        # bare number words ("paanch")
        if w in extractor.UNIT_VAL:
            out.add(float(extractor.UNIT_VAL[w]))
    return out


def threshold() -> float:
    return settings.keypad_threshold


def keypad_need(args: dict, heard: str = "", low: bool = False, only: Optional[list] = None) -> Optional[dict]:
    """None, or {"field", "amount", "reason": "large" | "doubt"}: the amount the worker must type.
    `only` limits the doubt checks (not the size check) to the amount fields a correction touched."""
    amts = pending_amounts(args)
    if not amts:
        return None
    big = {k: v for k, v in amts.items() if v >= threshold()}
    if big:
        k = max(big, key=big.get)
        return {"field": k, "amount": amts[k], "reason": "large"}
    check = {k: v for k, v in amts.items() if only is None or k in only}
    if not check:
        return None
    if low:
        k = max(check, key=check.get)
        return {"field": k, "amount": check[k], "reason": "doubt"}
    nums = heard_numbers(heard)
    if nums:
        for k, v in check.items():
            if v not in nums:                   # transcript says one figure, extraction another
                return {"field": k, "amount": v, "reason": "doubt"}
    if heard and (args or {}).get("draft") is not None:
        try:
            rule = extractor.rule_extract(heard)
        except Exception:                       # never let a parser quirk block the conversation
            rule = {}
        draft = args["draft"]
        for k in MONEY_KEYS:
            rv, dv = rule.get(k), _num(draft.get(k))
            if k in check and rv and dv and float(rv) != dv:
                return {"field": k, "amount": dv, "reason": "doubt"}      # LLM and rule parser disagree
    return None
