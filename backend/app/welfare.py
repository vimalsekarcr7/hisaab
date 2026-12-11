"""Welfare: injury log (hash-chained through the ledger), the printable injury record, the
benefits helper (days worked in the last 12 months, e-Shram / construction welfare board guide)
and the work days certificate request.

Facts come from the worker. Every legal or benefit claim shown is flagged "verify with
caseworker": the rules differ by state and change (Social Security Code 2020 in force from
21-11-2025 replaced the Employees' Compensation Act and the BOCW Cess Act). No government API is
called and no Aadhaar number is collected or stored.
"""
import json
import logging
from datetime import date, datetime, timedelta, timezone
from html import escape
from typing import Optional

from fastapi import HTTPException

from . import balance, casework, engagements, evidence, i18n, ledger
from . import welfare_text as txt

log = logging.getLogger("hisaab.welfare")

IST = timezone(timedelta(hours=5, minutes=30))
BOCW_DAYS = 90                    # most boards ask for about 90 days in 12 months: verify, rules vary by state
WINDOW_DAYS = 365
WORK_TYPES = ("construction", "other")
TOLD_ROLES = ("contractor", "supervisor", "owner", "other")
CARE = ("none", "first_aid", "hospital")
HELP_TOPICS = ("eshram", "bocw", "injury", "certificate")
NOBODY = {"nobody", "no one", "none", "no", "noone", "nahi", "नहीं", "किसी को नहीं", "कोई नहीं", "-"}


def today_ist() -> date:
    return datetime.now(IST).date()


def _lang(worker: dict) -> str:
    return worker.get("language") or "en-IN"


# ====================================================================== injuries

def _num(v, kind=float, lo=0, hi=None, name="value"):
    if v in (None, ""):
        return None
    try:
        x = kind(float(v)) if kind is int else float(v)
    except (TypeError, ValueError):
        raise HTTPException(422, f"{name} must be a number")
    if x < lo or (hi is not None and x > hi):
        raise HTTPException(422, f"{name} out of range")
    return x


def parse_when(v, today: Optional[date] = None) -> Optional[str]:
    """ISO date from an ISO string or a few spoken words; None when empty. Never in the future."""
    today = today or today_ist()
    if v in (None, ""):
        return None
    s = str(v).strip().lower()
    if s in ("today", "aaj", "आज", "আজ", "ଆଜି", "இன்று", "ఈ రోజు", "ಇಂದು", "ഇന്ന്"):
        return today.isoformat()
    if s in ("yesterday", "kal", "कल", "কাল", "ନିକାଲି", "ଗତକାଲି", "நேற்று", "నిన్న", "ನಿನ್ನೆ", "ഇന്നലെ"):
        return (today - timedelta(days=1)).isoformat()
    try:
        d = date.fromisoformat(s[:10])
    except ValueError:
        raise HTTPException(422, "injury_date must be YYYY-MM-DD")
    if d > today + timedelta(days=1):
        raise HTTPException(422, "injury_date cannot be in the future")
    return d.isoformat()


def _clean_time(v) -> Optional[str]:
    if v in (None, ""):
        return None
    s = str(v).strip()
    try:
        h, m = s.split(":")[:2]
        if 0 <= int(h) <= 23 and 0 <= int(m) <= 59:
            return f"{int(h):02d}:{int(m):02d}"
    except ValueError:
        pass
    raise HTTPException(422, "injury_time must be HH:MM")


def _text(v, n) -> Optional[str]:
    s = (str(v) if v is not None else "").strip()
    return s[:n] or None


def _ids(v) -> list:
    out = []
    for x in (v or []):
        try:
            out.append(int(x))
        except (TypeError, ValueError):
            continue
    return list(dict.fromkeys(out))


def clean_injury(data: dict, today: Optional[date] = None) -> dict:
    what = _text(data.get("what_happened") or data.get("transcript"), 1000)
    if not what or len(what) < 2:
        raise HTTPException(422, "what_happened is required")
    part = (data.get("body_part") or "").strip().lower() or None
    if part and part not in txt.BODY_PART_KEYS:
        part = "other"
    care = data.get("care")
    if care and care not in CARE:
        raise HTTPException(422, f"care must be one of {', '.join(CARE)}")
    hospital = bool(data.get("hospital")) or care == "hospital"
    first_aid = bool(data.get("first_aid")) or care in ("first_aid", "hospital")
    paid_by = (data.get("medical_paid_by") or "none").strip().lower()
    if paid_by not in txt.PAID_BY_KEYS:
        raise HTTPException(422, f"medical_paid_by must be one of {', '.join(txt.PAID_BY_KEYS)}")
    told = _text(data.get("told_name"), 80)
    if told and told.lower() in NOBODY:
        told = None
    role = (data.get("told_role") or "").strip().lower() or None
    if role and role not in TOLD_ROLES:
        role = "other"
    return {
        "injury_date": parse_when(data.get("injury_date") or data.get("when"), today) or (today or today_ist()).isoformat(),
        "injury_time": _clean_time(data.get("injury_time")),
        "site": _text(data.get("site"), 120), "contractor": _text(data.get("contractor"), 120),
        "engagement_id": data.get("engagement_id"),
        "what_happened": what, "body_part": part, "told_name": told, "told_role": role,
        "first_aid": int(first_aid), "hospital": int(hospital), "hospital_name": _text(data.get("hospital_name"), 120),
        "medical_cost": _num(data.get("medical_cost"), float, 0, 10_000_000, "medical_cost") or 0.0,
        "medical_paid_by": paid_by,
        "days_lost": _num(data.get("days_lost"), int, 0, 3650, "days_lost") or 0,
        "evidence_ids": _ids(data.get("evidence_ids")),
        "language": data.get("language"), "transcript": _text(data.get("transcript"), 2000) or "",
    }


def _engagement_for(conn, worker: dict, c: dict) -> Optional[dict]:
    if c.get("engagement_id") not in (None, ""):
        eng = engagements.get(conn, worker["id"], c["engagement_id"])
        if not eng:
            raise HTTPException(422, "engagement not found for this worker")
        return eng
    if c.get("site") or c.get("contractor"):
        return engagements.find_match(conn, worker["id"], c.get("contractor"), c.get("site"))
    return engagements.current(conn, worker["id"])


def add_injury(conn, worker: dict, data: dict) -> dict:
    """Save one injury: the injuries row and a hash-chained ledger entry (type 'injury', amount 0,
    days lost in meta) in one transaction. Returns the public view."""
    c = clean_injury(data)
    lang = c["language"] if c["language"] in txt.LANGS else _lang(worker)
    with conn.transaction():
        eng = _engagement_for(conn, worker, c)
        if eng:
            c["site"] = c["site"] or eng.get("site_name")
            c["contractor"] = c["contractor"] or eng.get("contractor_name")
        iid = conn.insert(
            "INSERT INTO injuries (worker_id, engagement_id, injury_date, injury_time, site, contractor, "
            "what_happened, body_part, told_name, told_role, first_aid, hospital, hospital_name, "
            "medical_cost, medical_paid_by, days_lost, language, transcript, created_at) "
            "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (worker["id"], eng["id"] if eng else None, c["injury_date"], c["injury_time"], c["site"],
             c["contractor"], c["what_happened"], c["body_part"], c["told_name"], c["told_role"],
             c["first_aid"], c["hospital"], c["hospital_name"], c["medical_cost"], c["medical_paid_by"],
             c["days_lost"], lang, c["transcript"], ledger.now_iso()))
        part = txt.BODY_PARTS.get(c["body_part"] or "", {}).get("en-IN")
        entry = ledger.save_entry(conn, worker, {
            "entry_type": "injury", "work_date": c["injury_date"], "site": c["site"],
            "contractor": c["contractor"], "engagement_id": eng["id"] if eng else None,
            "notes": ("Injury" + (f" ({part})" if part else "") + ": " + c["what_happened"])[:300],
            "transcript": c["transcript"], "language": lang,
            "meta": {"injury_id": iid, "days_lost": c["days_lost"], "body_part": c["body_part"],
                     "medical_cost": c["medical_cost"], "medical_paid_by": c["medical_paid_by"],
                     "told": c["told_name"]},
            "evidence_ids": c["evidence_ids"],
            "audio_id": data.get("audio_id"),
        })
        conn.execute("UPDATE injuries SET entry_id=?, entry_hash=?, engagement_id=? WHERE id=?",
                     (entry["id"], entry["hash"], entry.get("engagement_id"), iid))
    return get_injury(conn, worker, iid)


def _evidence_for(conn, worker_id: int, entry_id) -> list:
    if not entry_id:
        return []
    rows = list(reversed(evidence.list_evidence(conn, worker_id, entry_id=entry_id)))
    return [{"id": r["id"], "kind": r["kind"], "subkind": r.get("subkind"), "sha256": r["sha256"],
             "caption": r.get("caption"), "received_at_ist": r["received_at_ist"],
             "hash_match": r["hash_match"]} for r in rows]


def _view(conn, worker: dict, row: dict, lang: Optional[str] = None) -> dict:
    lang = lang or _lang(worker)
    out = {k: row[k] for k in ("id", "entry_id", "entry_hash", "engagement_id", "injury_date", "injury_time",
                               "site", "contractor", "what_happened", "body_part", "told_name", "told_role",
                               "hospital_name", "medical_cost", "medical_paid_by", "days_lost", "created_at")}
    out["first_aid"] = bool(row["first_aid"])
    out["hospital"] = bool(row["hospital"])
    out["body_part_label"] = txt.BODY_PARTS.get(row["body_part"] or "", {}).get(lang) if row["body_part"] else None
    out["evidence"] = _evidence_for(conn, worker["id"], row["entry_id"])
    out["witnesses"] = ([{"code": w["code"], "name": w["name"], "confirmed_at": w["confirmed_at"]}
                         for w in evidence.witnesses_for_entry(conn, worker["id"], row["entry_id"])]
                        if row["entry_id"] else [])
    return out


def list_injuries(conn, worker: dict, lang: Optional[str] = None) -> list:
    rows = conn.execute("SELECT * FROM injuries WHERE worker_id=? ORDER BY injury_date DESC, id DESC",
                        (worker["id"],)).fetchall()
    return [_view(conn, worker, r, lang) for r in rows]


def get_injury(conn, worker: dict, injury_id: int, lang: Optional[str] = None) -> dict:
    row = conn.execute("SELECT * FROM injuries WHERE id=? AND worker_id=?", (injury_id, worker["id"])).fetchone()
    if not row:
        raise HTTPException(404, "injury not found")
    return _view(conn, worker, row, lang)


def injury_totals(conn, worker_id: int) -> dict:
    r = conn.execute("SELECT COUNT(*) AS n, COALESCE(SUM(days_lost),0) AS d, COALESCE(SUM(medical_cost),0) AS c "
                     "FROM injuries WHERE worker_id=?", (worker_id,)).fetchone()
    return {"count": int(r["n"] or 0), "days_lost": int(r["d"] or 0), "medical_cost": float(r["c"] or 0)}


# ---------------------------------------------------------------------- printable pages

def _page(worker: dict, title: str, body: str, langs: list) -> str:
    from . import complaint   # lazy: complaint -> casework -> ... never imports welfare at load
    wl = worker["language"]
    return (f"<!DOCTYPE html>\n<html lang=\"{wl[:2]}\" translate=\"no\"><head><meta charset=\"utf-8\">"
            f"<meta name=\"google\" content=\"notranslate\">"
            f"<meta name=\"viewport\" content=\"width=device-width, initial-scale=1\">"
            f"<title>Hisaab - {escape(worker['name'])} - {escape(title)}</title>{complaint.FONTS}"
            f"<style>{complaint.CSS}.vtag{{color:#b45309;font-weight:700;font-size:11px}}"
            f".hl{{word-break:break-all;font-size:10px}}.inj{{page-break-inside:avoid;margin-bottom:10px}}"
            f".sub{{display:block;color:#78716c;font-size:.9em}}</style></head><body><div class=\"page\">"
            f"<button class=\"btn noprint\" onclick=\"window.print()\">{escape(i18n.label('print_btn', 'en-IN'))}"
            f" / {escape(i18n.label('print_btn', wl))}</button>{body}"
            f"<p class=\"note\">Generated by Hisaab. Each ledger row is chained with SHA-256 so later edits "
            f"are detectable.</p></div></body></html>")


def _langs(worker: dict) -> list:
    wl = worker["language"]
    return [wl] if wl == "en-IN" else [wl, "en-IN"]


def _bi(key: str, langs: list) -> str:
    """worker language first, then English, one block per language."""
    return "".join(f'<span class="{"l-en" if c == "en-IN" else "l-wk"}" lang="{c}">{escape(txt.tx(key, c))}</span>'
                   for c in langs)


def _vtag(langs: list) -> str:
    return (' <span class="vtag">(' + " / ".join(escape(txt.tx("verify_cw", c)) for c in langs) + ")</span>")


def _paid_by(key: str, langs: list) -> str:
    return " / ".join(escape(txt.PAID_BY.get(key, txt.PAID_BY["none"]).get(c, "")) for c in langs)


def _fmt_dt(inj: dict) -> str:
    return inj["injury_date"] + (f" {inj['injury_time']}" if inj.get("injury_time") else "")


def record_html(conn, worker: dict, injury_id: Optional[int] = None) -> str:
    """Printable injury record (worker language + English). All injuries, or one."""
    langs = _langs(worker)
    injuries = list_injuries(conn, worker, "en-IN")
    if injury_id is not None:
        injuries = [i for i in injuries if i["id"] == injury_id]
        if not injuries:
            raise HTTPException(404, "injury not found")
    ver = ledger.verify(conn, worker["id"])
    L = lambda key: _bi(key, langs)  # noqa: E731
    kv = lambda key, val: f"<tr><td>{L(key)}</td><td>{val}</td></tr>"  # noqa: E731
    info_city = f"{escape(worker['city'])}"
    parts = [f"<h1>{L('rec_title')}</h1><table class=\"kv\">"
             f"<tr><td>{escape(i18n.label('name', 'en-IN'))}</td><td>{escape(worker['name'])}</td></tr>"
             f"<tr><td>{escape(i18n.label('city', 'en-IN'))}</td><td>{info_city}</td></tr>"
             f"<tr><td>{escape(i18n.label('phone', 'en-IN'))}</td><td>{escape(worker.get('phone') or '-')}</td></tr>"
             f"<tr><td>{L('col_date')}</td><td>{today_ist().isoformat()}</td></tr></table>"]
    if not injuries:
        parts.append(f"<p>{L('list_none')}</p>")
    for n, inj in enumerate(injuries, 1):
        part_lbl = " / ".join(txt.BODY_PARTS.get(inj["body_part"] or "other", {}).get(c, "") for c in langs) \
            if inj["body_part"] else "-"
        care = [txt.CARE["hospital"] if inj["hospital"] else None,
                txt.CARE["first_aid"] if inj["first_aid"] and not inj["hospital"] else None]
        care = [c for c in care if c] or [txt.CARE["none"]]
        care_txt = " / ".join(escape(care[0].get(c, "")) for c in langs)
        if inj["hospital_name"]:
            care_txt += f" - {escape(inj['hospital_name'])}"
        told = escape(inj["told_name"]) if inj["told_name"] else L("none_text")
        if inj["told_role"] and inj["told_name"]:
            told += f" ({escape(inj['told_role'])})"
        cost = f"₹{i18n.num(inj['medical_cost'])} - {_paid_by(inj['medical_paid_by'], langs)}"
        ev_rows = "".join(
            f"<tr><td>#{e['id']}</td><td>{escape(e['received_at_ist'].replace('T', ' ')[:19])} IST</td>"
            f"<td class=\"hash hl\">{escape(e['sha256'])}</td><td>{escape(e['caption'] or '')}</td></tr>"
            for e in inj["evidence"] if e["kind"] == "photo")
        photos = (f"<table><thead><tr><th>#</th><th>IST</th><th>SHA-256</th><th></th></tr></thead>"
                  f"<tbody>{ev_rows}</tbody></table>") if ev_rows else "-"
        wit = ", ".join(escape(w["name"]) for w in inj["witnesses"] if w["confirmed_at"]) or "-"
        ledger_row = (f"#{inj['entry_id']} <span class=\"hash hl\">{escape(inj['entry_hash'] or '')}</span>"
                      if inj["entry_id"] else "-")
        parts.append(
            f"<div class=\"inj\"><h2>{n}. {escape(_fmt_dt(inj))}</h2><table class=\"kv\">"
            + kv("rec_when", escape(_fmt_dt(inj)))
            + kv("rec_where", escape(" / ".join(x for x in (inj["site"], inj["contractor"]) if x) or "-"))
            + kv("rec_what", f"<div class=\"statement\">{escape(inj['what_happened'])}</div>")
            + kv("rec_part", part_lbl) + kv("rec_told", told) + kv("rec_care", care_txt)
            + kv("rec_cost", cost) + kv("rec_days", f"<b>{inj['days_lost']}</b>")
            + kv("rec_photos", photos) + kv("rec_witness", wit) + kv("rec_ledger", ledger_row)
            + "</table></div>")
    integrity = (f"<span class='ok'>{escape(i18n.label('chain_valid', 'en-IN'))}</span>" if ver["valid"]
                 else f"<span class='warn'>{escape(i18n.label('chain_broken', 'en-IN'))}</span>")
    parts.append(f"<table class=\"kv\"><tr><td>{escape(i18n.label('chain_valid', 'en-IN'))}</td><td>{integrity}</td></tr>"
                 f"<tr><td>{escape(i18n.label('head_hash', 'en-IN'))}</td>"
                 f"<td class=\"hash hl\">{escape(ver['head_hash'])}</td></tr></table>")
    vt = _vtag(langs)
    parts.append(f"<h2>{L('rec_ask')}{vt}</h2><ol class=\"law\">"
                 + "".join(f"<li>{L(k)}{vt}</li>" for k in ("rec_ask_1", "rec_ask_2", "rec_ask_3", "rec_ask_4"))
                 + f"</ol><p>{L('rec_keep')}{vt}</p><p class=\"note\">{L('rec_note')}</p>")
    return _page(worker, txt.tx("rec_title", "en-IN"), "".join(parts), langs)


def annex_html(conn, worker: dict, official_lang: str = "en-IN") -> str:
    """complaint_sections hook: injuries as an annex of the wage claim (empty when none)."""
    injuries = list_injuries(conn, worker, "en-IN")
    if not injuries:
        return ""
    langs = _langs(worker)
    rows = "".join(
        f"<tr><td>{escape(_fmt_dt(i))}</td><td>{escape(i['site'] or '-')}</td><td>{escape(i['what_happened'][:200])}</td>"
        f"<td class='n'>{i['days_lost']}</td><td class='n'>{i18n.num(i['medical_cost'])}</td>"
        f"<td class='hash'>#{i['entry_id']} {escape((i['entry_hash'] or '')[:10])}</td></tr>" for i in injuries)
    return (f"<h2>{' / '.join(escape(txt.tx('annex_inj', c)) for c in langs)}</h2><table><thead><tr>"
            f"<th>{_bi('col_date', langs)}</th><th>{_bi('col_site', langs)}</th><th>{_bi('rec_what', langs)}</th>"
            f"<th class='n'>{_bi('col_days', langs)}</th><th class='n'>{_bi('col_cost', langs)}</th>"
            f"<th>{_bi('col_entry', langs)}</th></tr></thead><tbody>{rows}</tbody></table>"
            f"<p class='note'>{_bi('rec_ask_3', langs)}{_vtag(langs)}</p>")


def packet_html(injuries: list) -> str:
    """Annex block for the caseworker packet (English)."""
    if not injuries:
        return ""
    rows = "".join(
        f"<tr><td>{escape(_fmt_dt(i))}</td><td>{escape(i['site'] or '-')}</td><td>{escape(i['what_happened'][:200])}</td>"
        f"<td class='n'>{i['days_lost']}</td><td class='n'>{i18n.num(i['medical_cost'])}</td>"
        f"<td>{escape(txt.PAID_BY.get(i['medical_paid_by'], {}).get('en-IN', ''))}</td>"
        f"<td class='hash'>#{i['entry_id']} {escape((i['entry_hash'] or '')[:10])}</td></tr>" for i in injuries)
    return (f"<h2>Injuries at work ({len(injuries)})</h2><table><thead><tr><th>Date</th><th>Site</th><th>What happened</th>"
            f"<th class='n'>Days off</th><th class='n'>Medical cost</th><th>Paid by</th><th>Ledger entry</th></tr></thead>"
            f"<tbody>{rows}</tbody></table><p class='note'>{escape(txt.tx('rec_ask_3', 'en-IN'))} "
            f"<span class='vtag'>({escape(txt.tx('verify_cw', 'en-IN'))})</span></p>")


# ====================================================================== work days

def work_type_map(conn, worker_id: int) -> dict:
    rows = conn.execute("SELECT engagement_id, work_type FROM welfare_work_types WHERE worker_id=?",
                        (worker_id,)).fetchall()
    return {r["engagement_id"]: r["work_type"] for r in rows}


def set_work_type(conn, worker_id: int, engagement_id: Optional[int], work_type: str) -> dict:
    if work_type not in WORK_TYPES:
        raise HTTPException(422, f"work_type must be one of {', '.join(WORK_TYPES)}")
    if engagement_id is not None and not engagements.get(conn, worker_id, engagement_id):
        raise HTTPException(404, "engagement not found")
    with conn.transaction():
        row = conn.execute("SELECT id FROM welfare_work_types WHERE worker_id=? AND "
                           + ("engagement_id=?" if engagement_id is not None else "engagement_id IS NULL"),
                           (worker_id, engagement_id) if engagement_id is not None else (worker_id,)).fetchone()
        if row:
            conn.execute("UPDATE welfare_work_types SET work_type=?, updated_at=? WHERE id=?",
                         (work_type, ledger.now_iso(), row["id"]))
        else:
            conn.insert("INSERT INTO welfare_work_types (worker_id, engagement_id, work_type, updated_at) "
                        "VALUES (?,?,?,?)", (worker_id, engagement_id, work_type, ledger.now_iso()))
    return {"engagement_id": engagement_id, "work_type": work_type}


def work_days(conn, worker: dict, today: Optional[date] = None) -> dict:
    """Distinct work days in the 12 months up to `today`, in total and per engagement. Days at
    engagements the worker has not marked as 'other' work count as construction (the default is
    shown to the worker, who can change it)."""
    today = today or today_ist()
    start = today - timedelta(days=WINDOW_DAYS - 1)
    entries = ledger.list_entries(conn, worker["id"], newest_first=False)
    types = work_type_map(conn, worker["id"])
    engs = {e["id"]: e for e in engagements.list_for(conn, worker["id"])}
    per: dict = {}
    for e in entries:
        d = balance.parse_date(e.get("work_date"))
        if not d or d < start or d > today or not balance.is_work_day(e):
            continue
        per.setdefault(e.get("engagement_id"), set()).add(e["work_date"])
    all_days, cons_days, items = set(), set(), []
    firsts = {}
    for e in entries:
        firsts.setdefault(e.get("engagement_id"), e)
    for eid, days in sorted(per.items(), key=lambda kv: (kv[0] is None, kv[0] or 0)):
        eng = engs.get(eid)
        sample = firsts.get(eid) or {}
        wtype = types.get(eid, "construction")
        ds = sorted(days)
        all_days |= days
        if wtype == "construction":
            cons_days |= days
        items.append({
            "engagement_id": eid,
            "site": (eng or {}).get("site_name") or sample.get("site"),
            "contractor": (eng or {}).get("contractor_name") or sample.get("contractor"),
            "contractor_phone": (eng or {}).get("contractor_phone"),
            "principal_employer": (eng or {}).get("principal_employer"),
            "work_type": wtype, "days": len(ds), "first": ds[0], "last": ds[-1], "dates": ds})
    return {"window_start": start.isoformat(), "window_end": today.isoformat(), "total": len(all_days),
            "construction": len(cons_days), "need": BOCW_DAYS, "short_by": max(0, BOCW_DAYS - len(cons_days)),
            "enough": len(cons_days) >= BOCW_DAYS, "engagements": items}


def ranges(dates: list) -> list:
    """['2026-03-01','2026-03-02','2026-03-05'] -> ['2026-03-01 to 2026-03-02', '2026-03-05']."""
    out, start, prev = [], None, None
    for s in sorted(dates):
        d = date.fromisoformat(s)
        if start is None:
            start = prev = d
        elif (d - prev).days == 1:
            prev = d
        else:
            out.append((start, prev))
            start = prev = d
    if start is not None:
        out.append((start, prev))
    return [a.isoformat() if a == b else f"{a.isoformat()} to {b.isoformat()}" for a, b in out]


def benefits(conn, worker: dict, today: Optional[date] = None) -> dict:
    wd = work_days(conn, worker, today)
    lang = _lang(worker)
    if not wd["total"]:
        speak = txt.tx("ben_none", lang)
    elif wd["enough"]:
        speak = txt.tx("ben_have", lang, days=wd["total"], cdays=wd["construction"], need=BOCW_DAYS)
    else:
        speak = txt.tx("ben_short", lang, days=wd["total"], cdays=wd["construction"], need=BOCW_DAYS,
                       short=wd["short_by"])
    links = casework.active_links(conn, worker["id"])
    return {
        "days": {k: v for k, v in wd.items() if k != "engagements"},
        "engagements": [{k: v for k, v in e.items() if k != "dates"} for e in wd["engagements"]],
        "speak": speak, "speak_all": txt.all_langs("ben_none") if not wd["total"] else None,
        "bocw": {"days_needed": BOCW_DAYS, "verify": True,
                 "note": "Most boards ask for proof of about 90 days of construction work in 12 months. "
                         "Rules vary by state: verify with a caseworker or the board."},
        "eshram": {"url": "https://eshram.gov.in", "free": True, "verify": True},
        "documents": ["d_aadhaar", "d_mobile", "d_bank", "d_photo", "d_cert", "d_address", "d_age", "d_uan"],
        "injuries": injury_totals(conn, worker["id"]),
        "help": {"linked": bool(links),
                 "org_name": links[0].get("org_name") if links else None,
                 "referrals": [] if links else casework.referrals_for(worker["city"])},
    }


def certificate_html(conn, worker: dict, today: Optional[date] = None) -> str:
    """Work days certificate request, to be signed by an employer, contractor, union or caseworker."""
    today = today or today_ist()
    wd = work_days(conn, worker, today)
    langs = _langs(worker)
    L = lambda key: _bi(key, langs)  # noqa: E731
    ver = ledger.verify(conn, worker["id"])
    rows = []
    for e in wd["engagements"]:
        wt = txt.tx("cert_construction" if e["work_type"] == "construction" else "cert_other_work", langs[0])
        if len(langs) > 1:
            wt += " / " + txt.tx("cert_construction" if e["work_type"] == "construction" else "cert_other_work", "en-IN")
        rows.append(
            f"<tr><td>{escape(e['site'] or '-')}</td>"
            f"<td>{escape(e['contractor'] or '-')}<span class='sub'>{escape(str(e.get('contractor_phone') or ''))}</span></td>"
            f"<td>{escape(wt)}</td><td>{escape(e['first'])} &rarr; {escape(e['last'])}</td>"
            f"<td class='n'><b>{e['days']}</b></td></tr>"
            f"<tr><td colspan='5' class='hash hl'>{escape('; '.join(ranges(e['dates'])[:60]))}</td></tr>")
    table = (f"<table><thead><tr><th>{L('cert_site')}</th><th>{L('cert_contractor')}</th><th>{L('cert_type')}</th>"
             f"<th>{L('cert_range')}</th><th class='n'>{L('cert_days')}</th></tr></thead><tbody>"
             f"{''.join(rows) or '<tr><td colspan=5>-</td></tr>'}</tbody></table>")
    sign = "".join(
        f"<tr><td>{L('cert_signer')}</td><td>&nbsp;</td><td>{L('cert_role')}</td><td>&nbsp;</td></tr>"
        f"<tr><td colspan='4' style='height:64px'>{L('cert_sign')}</td></tr>" for _ in range(1))
    body = (f"<h1>{L('cert_title')}</h1><table class=\"kv\">"
            f"<tr><td>{escape(i18n.label('name', 'en-IN'))}</td><td>{escape(worker['name'])}</td></tr>"
            f"<tr><td>{escape(i18n.label('city', 'en-IN'))}</td><td>{escape(worker['city'])}</td></tr>"
            f"<tr><td>{L('cert_uan')}</td><td>&nbsp;</td></tr>"
            f"<tr><td>{L('cert_period')}</td><td>{wd['window_start']} &rarr; {wd['window_end']}</td></tr>"
            f"<tr><td>{L('cert_total')}</td><td><b>{wd['total']}</b></td></tr>"
            f"<tr><td>{L('cert_cons')}</td><td><b>{wd['construction']}</b>{_vtag(langs)}</td></tr></table>"
            f"<p>{L('cert_intro')}</p>{table}"
            f"<h2>{L('cert_hash')}</h2><table class=\"kv\"><tr><td>{escape(i18n.label('chain_valid', 'en-IN'))}</td>"
            f"<td>{'OK' if ver['valid'] else 'BROKEN'} ({ver['entries']})</td></tr>"
            f"<tr><td>{escape(i18n.label('head_hash', 'en-IN'))}</td><td class=\"hash hl\">{escape(ver['head_hash'])}</td></tr></table>"
            f"<h2>{L('cert_declare')}</h2><table class=\"kv\">{sign}</table>"
            f"<p class=\"note\">{L('cert_note')}</p>")
    return _page(worker, txt.tx("cert_title", "en-IN"), body, langs)


# ====================================================================== helpdesk

def ask_help(conn, worker: dict, topic: str, note: Optional[str] = None) -> dict:
    """Open (or append a note to) a case with the linked helpdesk. With no link: the referral list."""
    if topic not in HELP_TOPICS:
        raise HTTPException(422, f"topic must be one of {', '.join(HELP_TOPICS)}")
    links = casework.active_links(conn, worker["id"])
    if not links:
        return {"sent": False, "linked": False, "referrals": casework.referrals_for(worker["city"])}
    wd = work_days(conn, worker)
    inj = injury_totals(conn, worker["id"])
    if topic == "injury":
        text = txt.tx("help_note_injury", "en-IN", n=inj["count"], days=inj["days_lost"])
    else:
        text = txt.tx(f"help_note_{topic}", "en-IN", days=wd["total"], cdays=wd["construction"])
    if note and note.strip():
        text += " Worker says: " + note.strip()[:500]
    org = links[0]["org_id"]
    existing = casework.open_case_for(conn, worker["id"], org)
    if existing:
        casework.add_note(conn, existing["id"], worker["name"], text)
        case_id, created = existing["id"], False
    else:
        title = {"injury": "Workplace injury support", "certificate": "Work days certificate"}.get(
            topic, "Welfare registration help")
        case = casework.create_case(conn, worker, org, worker["name"], source="worker", title=title,
                                    claimed=0, note=text)
        case_id, created = case["id"], True
    return {"sent": True, "linked": True, "case_id": case_id, "created": created,
            "org_name": links[0].get("org_name"), "speak": txt.all_langs("help_sent")}


# ====================================================================== voice tools

def _saved_speak(inj: dict) -> dict:
    return txt.all_langs("saved")


def _missing(args: dict) -> Optional[str]:
    """The next short follow-up question, or None when everything needed is known."""
    if not (args.get("what_happened") or args.get("transcript")):
        return "q_what"
    if args.get("when") in (None, "") and args.get("injury_date") in (None, ""):
        return "q_when"
    if args.get("told_name") is None:
        return "q_told"
    if args.get("days_lost") is None:
        return "q_days"
    return None


def report_injury_preview(conn, worker: dict, args: dict) -> dict:
    args = dict(args or {})
    q = _missing(args)
    lang = args.get("language") or _lang(worker)
    if q:
        return {"ok": False, "speak": txt.all_langs(q),
                "data": {"missing": q[2:], "question": q, "partial": {k: v for k, v in args.items() if v is not None}}}
    try:
        c = clean_injury(args)
    except HTTPException as e:
        return {"ok": False, "speak": txt.all_langs("q_when") if "injury_date" in str(e.detail) else txt.all_langs("q_what"),
                "data": {"error": e.detail}}
    pending = {k: v for k, v in args.items() if v is not None}
    pending["injury_date"] = c["injury_date"]
    pending.pop("when", None)
    pending["language"] = lang if lang in txt.LANGS else _lang(worker)
    speak = {code: txt.tx("confirm", code, date=i18n.spoken_date(code, c["injury_date"]),
                          what=c["what_happened"][:160], told=c["told_name"] or txt.tx("none_told", code),
                          days=c["days_lost"]) for code in txt.LANGS}
    return {"ok": True, "speak": speak,
            "data": {"needs_confirmation": True, "draft": {k: c[k] for k in (
                "injury_date", "what_happened", "body_part", "told_name", "days_lost", "medical_cost")},
                     "pending": {"tool": "report_injury", "args": pending}}}


def report_injury_commit(conn, worker: dict, args: dict) -> dict:
    inj = add_injury(conn, worker, dict(args or {}))
    return {"ok": True, "speak": _saved_speak(inj), "ui": {"go": "injury"}, "data": {"injury": inj}}


def list_injuries_tool(conn, worker: dict, args: dict) -> dict:
    rows = list_injuries(conn, worker)
    if not rows:
        return {"ok": True, "speak": txt.all_langs("list_none"), "ui": {"go": "injury"}, "data": {"injuries": []}}
    t = injury_totals(conn, worker["id"])
    last = rows[0]
    speak = {c: txt.tx("list", c, n=t["count"], date=i18n.spoken_date(c, last["injury_date"]),
                       what=last["what_happened"][:120], days=t["days_lost"]) for c in txt.LANGS}
    return {"ok": True, "speak": speak, "ui": {"go": "injury"}, "data": {"injuries": rows, "totals": t}}


def check_benefits_tool(conn, worker: dict, args: dict) -> dict:
    wd = work_days(conn, worker)
    speak = {}
    for c in txt.LANGS:
        if not wd["total"]:
            speak[c] = txt.tx("ben_none", c)
        elif wd["enough"]:
            speak[c] = txt.tx("ben_have", c, days=wd["total"], cdays=wd["construction"], need=BOCW_DAYS)
        else:
            speak[c] = txt.tx("ben_short", c, days=wd["total"], cdays=wd["construction"], need=BOCW_DAYS,
                              short=wd["short_by"])
    return {"ok": True, "speak": speak,
            "data": {"days_total": wd["total"], "days_construction": wd["construction"], "need": BOCW_DAYS,
                     "enough": wd["enough"], "verify": True}}


def open_guide_tool(conn, worker: dict, args: dict) -> dict:
    return {"ok": True, "speak": txt.all_langs("guide_open"), "ui": {"go": "benefits"}, "data": {}}


def open_injury_form_tool(conn, worker: dict, args: dict) -> dict:
    return {"ok": True, "speak": txt.all_langs("form_open"), "ui": {"go": "injury_new"}, "data": {}}


def _tool_parameters() -> dict:
    return {"type": "object", "properties": {
        "what_happened": {"type": "string", "description": "what happened, in the worker's words"},
        "when": {"type": "string", "description": "YYYY-MM-DD, or today / yesterday"},
        "told_name": {"type": "string", "description": "who was told (contractor or supervisor name); 'nobody' if no one"},
        "days_lost": {"type": "integer", "description": "days the worker could not work; 0 if none"},
        "body_part": {"type": "string", "enum": list(txt.BODY_PART_KEYS)},
        "medical_cost": {"type": "number"}, "medical_paid_by": {"type": "string", "enum": list(txt.PAID_BY_KEYS)},
        "care": {"type": "string", "enum": list(CARE)}, "site": {"type": "string"}, "contractor": {"type": "string"},
    }, "required": []}
