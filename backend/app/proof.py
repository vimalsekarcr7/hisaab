"""Who is my contractor? Contractor identity card + evidence-strength meter for one engagement.

Everything here is derived from the real database state (entries, evidence, witnesses, engagement
fields); nothing is invented. Weights and levels are documented in docs/dev/PROOF.md.
Identity edits are plain engagement bookkeeping: they never touch the hash-chained `entries`.
"""
import os
import re
from datetime import datetime, timezone
from html import escape
from typing import Optional

from fastapi import HTTPException

from . import engagements, i18n, identity, ledger
from .proof_text import LANGS, T

WORK_TYPES = ("work", "piece_work")

# (key, weight, evidence-capture action the app should offer)
CHECKS = (
    ("diary_days", 15, None),
    ("wage_agreed", 10, "edit"),
    ("contractor_id", 8, "edit"),
    ("contractor_phone", 7, "edit"),
    ("upi_payment", 15, "photo:upi_receipt"),
    ("site_board", 10, "photo:site_board"),
    ("principal_employer", 10, "edit"),
    ("site_location", 5, "edit"),
    ("witnesses", 8, "witness"),
    ("voice_notes", 6, "voice"),
    ("chain_valid", 6, None),
)
WEIGHTS = {k: w for k, w, _ in CHECKS}
assert sum(WEIGHTS.values()) == 100
LEVELS = (("strong", 75), ("fair", 45), ("weak", 0))   # score >= threshold
DIARY_DONE_DAYS = 5
PARTIAL_FACTOR = 0.5

# identity columns the worker may edit (all plain engagement columns)
EDITABLE = ("contractor_name", "contractor_phone", "contractor_upi_name", "contractor_upi_id",
            "contractor_firm", "contractor_licence_no", "principal_employer", "principal_employer_address",
            "site_rera_no", "site_address", "site_name", "wage_rate")

_UPI_ID = re.compile(r"^[A-Za-z0-9._-]{2,64}@[A-Za-z][A-Za-z0-9]{1,30}$")
_CODE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9 /._-]{2,39}$")
_MAXLEN = {"contractor_name": 80, "contractor_upi_name": 80, "contractor_firm": 120, "principal_employer": 120,
           "principal_employer_address": 300, "site_address": 300, "site_name": 120}
DEMO_ASSET_DIR = os.path.join(os.path.dirname(__file__), "demo_assets")


# ------------------------------------------------------------------ formats

def norm_phone(value) -> Optional[str]:
    """10-digit Indian mobile number (digits only) or None for empty; ValueError if malformed."""
    if value is None:
        return None
    s = str(value).strip()
    if not s:
        return None
    d = "".join(c for c in s if c.isdigit())
    if len(d) == 12 and d.startswith("91"):
        d = d[2:]
    elif len(d) == 11 and d.startswith("0"):
        d = d[1:]
    if len(d) != 10 or d[0] not in "6789":
        raise ValueError("phone must be a 10-digit Indian mobile number")
    return d


def fmt_phone(d: Optional[str]) -> str:
    return f"{d[:5]} {d[5:]}" if d and len(d) == 10 else (d or "")


def mask_phone(d: Optional[str]) -> str:
    return f"{d[:2]}••• ••{d[-3:]}" if d and len(d) == 10 else ""


def mask_upi(v: Optional[str]) -> str:
    if not v or "@" not in v:
        return ""
    user, _, handle = v.partition("@")
    return f"{user[:2]}•••@{handle}"


def clean_identity(data: dict) -> dict:
    """Validate + normalise the editable fields that are present. '' / None clears a field."""
    out = {}
    for k in EDITABLE:
        if k not in data:
            continue
        v = data[k]
        if isinstance(v, str):
            v = " ".join(v.split()) or None
        if v is None:
            out[k] = None
            continue
        if k == "contractor_phone":
            try:
                v = norm_phone(v)
            except ValueError as e:
                raise HTTPException(422, str(e))
        elif k == "contractor_upi_id":
            v = str(v).strip().lower()
            if not _UPI_ID.match(v):
                raise HTTPException(422, "UPI ID must look like name@bank")
        elif k in ("contractor_licence_no", "site_rera_no"):
            v = str(v).strip()
            if not _CODE.match(v):
                raise HTTPException(422, f"{k} must be 3-40 letters, digits or / . - _")
        elif k == "wage_rate":
            try:
                v = float(v)
            except (TypeError, ValueError):
                raise HTTPException(422, "wage_rate must be a number")
            if v <= 0 or v > 100000:
                raise HTTPException(422, "wage_rate must be between 1 and 100000")
        else:
            v = str(v)
            if len(v) < 2 or len(v) > _MAXLEN[k]:
                raise HTTPException(422, f"{k} must be 2-{_MAXLEN[k]} characters")
        out[k] = v
    return out


# ------------------------------------------------------------------ assessment

def _level(score: int) -> str:
    return next(name for name, lo in LEVELS if score >= lo)


def _evidence_rows(conn, worker_id: int, entry_ids: set, eid: int) -> list:
    rows = conn.execute("SELECT id, kind, subkind, sha256, caption, received_at_ist, entry_id, engagement_id "
                        "FROM evidence WHERE worker_id=? AND withdrawn=0 ORDER BY id", (worker_id,)).fetchall()
    return [r for r in rows if r["engagement_id"] == eid or (r["entry_id"] is not None and r["entry_id"] in entry_ids)]


def assess(conn, worker: dict, eng: dict, lang: Optional[str] = None, chain: Optional[dict] = None) -> dict:
    """Score the proof for one engagement. Returns {score, level, checks, top, summary, speak, ...}."""
    lang = lang or worker["language"]
    eid, wid = eng["id"], worker["id"]
    entries = conn.execute("SELECT id, work_date, entry_type, audio_id, meta, amount_paid, amount FROM entries WHERE worker_id=? "
                           "AND engagement_id=? ORDER BY work_date, id", (wid, eid)).fetchall()
    entry_ids = {e["id"] for e in entries}
    work_dates = sorted({e["work_date"] for e in entries if e["entry_type"] in WORK_TYPES})
    evid = _evidence_rows(conn, wid, entry_ids, eid)
    receipts = [e for e in evid if e["subkind"] == "upi_receipt"]
    from . import utr as utr_mod  # utr: payments on this engagement that carry a valid UTR / UPI reference
    utrs = [{"entry_id": e["id"], "work_date": e["work_date"], "utr": utr_mod.meta_utr(e.get("meta")),
             "amount": float(e.get("amount_paid") or e.get("amount") or 0)} for e in entries if utr_mod.meta_utr(e.get("meta"))]
    boards = [e for e in evid if e["subkind"] == "site_board"]
    voices = [e for e in evid if e["kind"] == "voice"]
    witnesses = []
    if entry_ids:
        witnesses = [w for w in conn.execute(
            "SELECT entry_id, name FROM witnesses WHERE worker_id=? AND confirmed_at IS NOT NULL",
            (wid,)).fetchall() if w["entry_id"] in entry_ids]
    chain = chain or ledger.verify(conn, wid)

    def st(done, partial=False):
        return "done" if done else ("partial" if partial else "missing")

    name = (eng.get("contractor_name") or "").strip()
    name_words = [w for w in re.split(r"[\s.]+", engagements.norm_name(name)) if w]
    full_name = bool(eng.get("contractor_firm") or eng.get("contractor_licence_no")) or len(name_words) >= 2
    principal = (eng.get("principal_employer") or "").strip()
    has_loc = bool((eng.get("site_address") or "").strip()) or (eng.get("site_lat") is not None
                                                               and eng.get("site_lng") is not None)
    facts = {
        "diary_days": {"days": len(work_dates), "first": work_dates[0] if work_dates else None,
                       "last": work_dates[-1] if work_dates else None},
        "wage_agreed": {"rate": eng.get("wage_rate"), "unit": eng.get("rate_unit")},
        "upi_payment": {"receipts": len(receipts), "payer_name": bool(eng.get("contractor_upi_name")), "utrs": len(utrs)},  # utr:
        "site_board": {"photos": len(boards)},
        "witnesses": {"confirmed": len(witnesses)},
        "voice_notes": {"voice": len(voices)},
        "chain_valid": {"entries": chain["entries"], "valid": chain["valid"]},
    }
    status = {
        "diary_days": st(len(work_dates) >= DIARY_DONE_DAYS, len(work_dates) >= 1),
        "wage_agreed": st(bool(eng.get("wage_rate")) and float(eng["wage_rate"]) > 0),
        "contractor_id": st(bool(name) and full_name, bool(name)),
        "contractor_phone": st(bool(eng.get("contractor_phone"))),
        "upi_payment": st(bool(receipts) or bool(utrs), bool(eng.get("contractor_upi_name"))),  # utr: a receipt photo OR a payment with a valid UTR
        "site_board": st(bool(boards)),
        "principal_employer": st(bool(principal) and bool(eng.get("site_rera_no") or eng.get("principal_employer_address")),
                                 bool(principal)),
        "site_location": st(has_loc, bool((eng.get("site_name") or "").strip())),
        "witnesses": st(len(witnesses) >= 1),
        "voice_notes": st(len(voices) >= 3, len(voices) >= 1),
        "chain_valid": st(chain["valid"] and chain["entries"] > 0),
    }
    value = {
        "wage_agreed": (f"{i18n.num(eng['wage_rate'])}" if eng.get("wage_rate") else None),
        "contractor_id": name or None,
        "contractor_phone": mask_phone(eng.get("contractor_phone")) or None,
        "upi_payment": eng.get("contractor_upi_name") or (utr_mod.mask(utrs[-1]["utr"]) if utrs else None),  # utr:
        "principal_employer": principal or None,
        "site_location": (eng.get("site_address") or eng.get("site_name") or None),
        "voice_notes": (str(len(voices)) if voices else None),
    }
    checks, score = [], 0
    for key, weight, action in CHECKS:
        s = status[key]
        pts = weight if s == "done" else (round(weight * PARTIAL_FACTOR) if s == "partial" else 0)
        score += pts
        how = T("h_chain_broken" if key == "chain_valid" and chain["entries"] and not chain["valid"]
                else "h_" + key, lang)
        detail = None
        if key == "diary_days" and work_dates:
            detail = T("d_days", lang, n=len(work_dates))
        elif key == "witnesses" and witnesses:
            detail = T("d_witnesses", lang, n=len(witnesses))
        checks.append({"key": key, "status": s, "weight": weight, "points": pts, "label": T("l_" + key, lang),
                       "detail": detail, "value": value.get(key), "facts": facts.get(key),
                       "how_to": how if s != "done" else None, "action": action if s != "done" else None})
    from . import daily  # daily: optional check-ins bonus (only once the worker has used it; capped at 100)
    bonus = daily.proof_bonus(conn, wid, eid, lang)  # daily:
    if bonus:  # daily:
        checks.append(bonus["check"])  # daily:
        score = min(100, score + bonus["points"])  # daily:
    open_checks = [c for c in checks if c["status"] != "done" and not c.get("bonus")]  # daily: bonus never nags
    top = max(open_checks, key=lambda c: (c["weight"] - c["points"], -checks.index(c)), default=None)
    settle_bonus = []  # settle: optional checks on top of the base 100 (contractor_ack 15, demand_sent 3); score capped at 100
    try:  # settle:
        from . import settle  # settle:
        settle_bonus = settle.bonus_checks(conn, wid, eid, lang)  # settle:
        score = min(100, score + sum(b["points"] for b in settle_bonus))  # settle:
    except Exception:  # settle: a failure here must never break the meter
        settle_bonus = []  # settle:
    level = _level(score)
    if level == "strong":
        summary = T("sum_strong_more", lang, next=top["how_to"]) if top else T("sum_strong_done", lang)
    else:
        summary = T("sum_" + level, lang, next=top["how_to"] if top else "")
    return {"score": score, "level": level, "level_label": T("level_" + level, lang), "checks": checks,
            "top": top["key"] if top else None, "summary": summary, "speak": summary,
            "counts": {"done": sum(c["status"] == "done" for c in checks),
                       "partial": sum(c["status"] == "partial" for c in checks),
                       "missing": sum(c["status"] == "missing" for c in checks)},
            "bonus": settle_bonus,  # settle:
            "evidence_ids": {"upi_receipt": [e["id"] for e in receipts], "site_board": [e["id"] for e in boards],
                             "voice": [e["id"] for e in voices]},
            "witness_names": [w["name"] for w in witnesses if w.get("name")],
            "utrs": utrs}  # utr: [{entry_id, work_date, utr, amount}]


# ------------------------------------------------------------------ card

def map_url(lat, lng) -> Optional[str]:
    if lat is None or lng is None:
        return None
    return f"https://www.openstreetmap.org/?mlat={lat}&mlon={lng}#map=17/{lat}/{lng}"


def card(conn, worker: dict, eng: dict, viewer: str = "owner", lang: Optional[str] = None) -> dict:
    """Identity card + meter. Caseworkers (viewer != owner) get masked phone / UPI ID."""
    owner = viewer == "owner"
    phone = eng.get("contractor_phone")
    upi = eng.get("contractor_upi_id")
    out = {
        "engagement_id": eng["id"], "worker_id": worker["id"], "viewer": viewer, "status": eng["status"],
        "contractor": {
            "name": eng.get("contractor_name"), "phone_set": bool(phone), "phone_masked": mask_phone(phone),
            "phone": fmt_phone(phone) if owner else None,
            "upi_name": eng.get("contractor_upi_name"), "upi_id": upi if owner else mask_upi(upi),
            "firm": eng.get("contractor_firm"), "licence_no": eng.get("contractor_licence_no")},
        "principal": {"name": eng.get("principal_employer"), "rera_no": eng.get("site_rera_no"),
                      "address": eng.get("principal_employer_address")},
        "site": {"name": eng.get("site_name"), "address": eng.get("site_address"),
                 "lat": eng.get("site_lat"), "lng": eng.get("site_lng"),
                 "map_url": map_url(eng.get("site_lat"), eng.get("site_lng"))},
        "wage": {"rate": eng.get("wage_rate"), "unit": eng.get("rate_unit")},
        "proof": assess(conn, worker, eng, lang),
    }
    return out


def levels_for_worker(conn, worker: dict, lang: Optional[str] = None) -> list:
    chain = ledger.verify(conn, worker["id"])
    out = []
    for eng in engagements.list_for(conn, worker["id"]):
        a = assess(conn, worker, eng, lang, chain)
        out.append({"engagement_id": eng["id"], "score": a["score"], "level": a["level"],
                    "level_label": a["level_label"], "top": a["top"], "missing": a["counts"]["missing"]})
    return out


# ------------------------------------------------------------------ edits

def update_identity(conn, worker: dict, eid: int, data: dict, actor_type: str = "worker", actor_id=None) -> dict:
    """Edit the identity fields of one engagement. Never touches entries (the hash chain is unchanged)."""
    eng = engagements.get(conn, worker["id"], eid)
    if not eng:
        raise HTTPException(404, "engagement not found")
    f = clean_identity(data)
    if not f:
        raise HTTPException(422, "nothing to update")
    with conn.transaction():
        sets = ",".join(f"{k}=?" for k in f)
        conn.execute(f"UPDATE engagements SET {sets} WHERE id=? AND worker_id=?",
                     list(f.values()) + [eid, worker["id"]])
        # field names only: phone numbers and UPI IDs stay out of the audit text
        identity.audit(conn, actor_type, actor_id if actor_id is not None else worker["id"], worker["id"],
                       "proof_identity_update", f"engagement {eid}: " + ", ".join(sorted(f)))
    return engagements.get(conn, worker["id"], eid)


# ------------------------------------------------------------------ printed section (complaint + packet)

def _bi(key: str, langs: list) -> str:
    seen, parts = set(), []
    for code in langs:
        txt = T(key, code)
        if txt not in seen:
            seen.add(txt)
            parts.append(escape(txt))
    return " / ".join(parts)


def section_html(conn, worker: dict, langs: Optional[list] = None, only_engagement: Optional[int] = None) -> str:
    """'Who the employer is' + numbered 'Proof attached' for each engagement that has entries.
    Facts only; unknown values show a dash. Safe to append to the complaint or the case packet."""
    langs = langs or [worker["language"], "en-IN"]
    chain = ledger.verify(conn, worker["id"])
    out = []
    for eng in engagements.list_for(conn, worker["id"]):
        if only_engagement and eng["id"] != only_engagement:
            continue
        n = conn.execute("SELECT COUNT(*) AS n FROM entries WHERE worker_id=? AND engagement_id=?",
                         (worker["id"], eng["id"])).fetchone()["n"]
        if not n:
            continue
        a = assess(conn, worker, eng, "en-IN", chain)
        url = map_url(eng.get("site_lat"), eng.get("site_lng"))
        phone = fmt_phone(eng.get("contractor_phone")) or "-"
        rows = [
            ("r_contractor", escape(eng.get("contractor_name") or "-")),
            ("r_firm", escape(eng.get("contractor_firm") or "-")),
            ("r_licence", escape(eng.get("contractor_licence_no") or "-")),
            ("r_phone", escape(phone)),
            ("r_upi_name", escape(eng.get("contractor_upi_name") or "-")),
            ("r_principal", f"<b>{escape(eng.get('principal_employer') or '-')}</b>"),
            ("r_rera", escape(eng.get("site_rera_no") or "-")),
            ("r_principal_addr", escape(eng.get("principal_employer_address") or "-")),
            ("l_site_location", escape(eng.get("site_address") or eng.get("site_name") or "-")),
        ]
        if url:
            rows.append(("r_map", f"<a href='{escape(url)}'>{escape(url)}</a>"))
        table = "".join(f"<tr><td>{_bi(k, langs)}</td><td>{v}</td></tr>" for k, v in rows)
        items = []
        for c in a["checks"]:
            if c["status"] == "missing" or c["key"] in ("chain_valid",):
                continue
            extra = c["detail"] or c["value"] or ""
            if c["key"] == "upi_payment" and (a["evidence_ids"]["upi_receipt"] or a["utrs"]):
                extra = ", ".join([f"{len(a['evidence_ids']['upi_receipt'])} photo(s)"] * bool(a["evidence_ids"]["upi_receipt"])
                                  + [f"UTR {u['utr']} ({u['work_date']}, {i18n.num(u['amount'])})" for u in a["utrs"]])  # utr: full numbers, the worker's own data
            elif c["key"] == "site_board" and a["evidence_ids"]["site_board"]:
                extra = f"{len(a['evidence_ids']['site_board'])} photo(s)"
            elif c["key"] == "witnesses" and a["witness_names"]:
                extra = f"{c['detail']}: {', '.join(a['witness_names'])}"
            items.append(f"<li>{_bi('l_' + c['key'], langs)}"
                         f"{' <small>(' + escape(str(extra)) + ')</small>' if extra else ''}"
                         f"{' <small>[partial]</small>' if c['status'] == 'partial' else ''}</li>")
        label = escape(engagements.label(eng))
        out.append(f"<h2>{_bi('s_employer', langs)}: {label}</h2><table class='kv'>{table}</table>"
                   f"<h3>{_bi('s_proof', langs)}</h3><ol class='law'>{''.join(items) or '<li>-</li>'}</ol>")
    return "".join(out)


def complaint_section(conn, worker: dict, official_lang: str = "en-IN") -> str:
    return section_html(conn, worker, [official_lang, worker["language"], "en-IN"])


# ------------------------------------------------------------------ demo data (seed + demo_reset)

DEMO = {
    "contractor_name": "Suresh Yadav", "contractor_phone": "9845000000",
    "contractor_upi_name": "SURESH YADAV", "contractor_upi_id": "suresh.demo@demo",
    "contractor_firm": "Yadav Labour Supply (demo)", "contractor_licence_no": "DEMO/LIC/0001",
    "principal_employer": "Nirmaan Homes Pvt Ltd (demo)", "site_rera_no": "PRM/KA/RERA/DEMO/0001",
    "principal_employer_address": "Demo Tower, Bengaluru (fictional address)",
    "site_address": "Sarjapur Road, Bengaluru (demo site)",
}


def _asset(name: str) -> Optional[bytes]:
    try:
        with open(os.path.join(DEMO_ASSET_DIR, name), "rb") as f:
            return f.read()
    except OSError:
        return None


def seed_demo(conn, worker: dict, eng_id: int) -> None:
    """Make the demo Sarjapur engagement 'Strong' with exactly one missing item (voice notes).
    Idempotent per engagement and scoped to the given worker. Caller owns the transaction."""
    from . import evidence as ev
    now = datetime.now(timezone.utc).replace(microsecond=0).isoformat()
    sets = ",".join(f"{k}=?" for k in DEMO)
    conn.execute(f"UPDATE engagements SET {sets} WHERE id=? AND worker_id=?",
                 list(DEMO.values()) + [eng_id, worker["id"]])
    entries = conn.execute("SELECT id FROM entries WHERE worker_id=? AND engagement_id=? ORDER BY work_date, id",
                           (worker["id"], eng_id)).fetchall()
    first_entry = entries[0]["id"] if entries else None
    for fname, subkind, caption in (
            ("demo_site_board.png", "site_board", "Site board (DEMO sample image)"),
            ("demo_receipt.png", "upi_receipt", "Payment receipt (DEMO sample image)")):
        have = conn.execute("SELECT 1 AS x FROM evidence WHERE worker_id=? AND engagement_id=? AND subkind=?",
                            (worker["id"], eng_id, subkind)).fetchone()
        data = _asset(fname)
        if have or not data:
            continue
        ev.store_evidence(conn, worker["id"], "photo", data, "image/png", subkind=subkind, caption=caption,
                          entry_id=first_entry if subkind == "upi_receipt" else None, engagement_id=eng_id,
                          actor="system:demo_seed")
    if first_entry and not conn.execute(
            "SELECT 1 AS x FROM witnesses WHERE worker_id=? AND entry_id=? AND name=?",
            (worker["id"], first_entry, "Sunita (demo)")).fetchone():
        conn.insert("INSERT INTO witnesses (entry_id, worker_id, code, lang, created_at, name, phone_masked, "
                    "confirmed_at) VALUES (?,?,?,?,?,?,?,?)",
                    (first_entry, worker["id"], f"DEMO{worker['id']:03d}{eng_id:03d}", "hi-IN", now,
                     "Sunita (demo)", "xxxxxx0000", now))
