"""daily: site check-in (proof of presence), ration card portability helper, translation reports.
Routes: routes/daily.py. Texts: daily_text.py. Voice keywords: daily_voice.py. Docs: docs/dev/DAILY.md.

A check-in is a hash-chained 'note' entry (meta.kind == "checkin", meta is covered by hash v2) plus an
index row in `checkins` (unique per worker x engagement x day = once per day). Location is stored only
when the worker's `location` consent is ON; coordinates are rounded to 3 decimals (~110 m).
"""
import csv
import io
import math
from datetime import datetime, timedelta, timezone
from typing import Optional

from fastapi import HTTPException

from . import agent_tools, engagements, identity, ledger
from .daily_text import LANGS, all_langs, tx

IST = timezone(timedelta(hours=5, minutes=30))
COORD_DECIMALS = 3            # ~110 m
AT_SITE_M = 300               # within this (plus a little for GPS error) = "at site"
MAX_ACCURACY_M = 1000         # worse than this and we cannot compare: "unknown"
STRIP_DAYS = 30
PROOF_BONUS_FULL, PROOF_BONUS_PART, PROOF_FULL_DAYS = 4, 2, 3

RATION_ITEMS = ("card", "aadhaar", "finger", "shop")
# Official sources read on CHECKED_ON (see docs/dev/DAILY.md). Nothing else may be linked from the ration screen.
CHECKED_ON = "2026-12-11"
ONORC_SOURCES = [
    {"id": "impds", "url": "https://impds.nic.in/", "kind": "portal", "verified": True,
     "note": "Official IMPDS portal; lists the Mera Ration app download"},
    {"id": "dfpd", "url": "https://dfpd.gov.in/", "kind": "department", "verified": True,
     "note": "Department of Food and Public Distribution"},
]
# listed on dfpd.gov.in as the department's toll-free number; its exact purpose is not stated there -> flag verify
ONORC_HELPLINE = {"number": "1967", "source": "https://dfpd.gov.in/", "verified": False}

REPORT_LIMIT_PER_HOUR = 10
REPORT_SOURCES = ("settings", "readback", "caseworker")
_MAXLEN = {"screen": 60, "str_key": 80, "shown_text": 500, "correction": 500}


def now_ist() -> datetime:
    return datetime.now(IST)


def now_iso() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


# ------------------------------------------------------------------ preferences

def prefs(conn, worker_id: int) -> dict:
    r = conn.execute("SELECT checkin_on, intro_seen FROM daily_prefs WHERE worker_id=?", (worker_id,)).fetchone()
    return {"enabled": bool(r["checkin_on"]) if r else True, "intro_seen": bool(r["intro_seen"]) if r else False}


def set_prefs(conn, worker_id: int, enabled: Optional[bool] = None, intro_seen: Optional[bool] = None) -> dict:
    cur = prefs(conn, worker_id)
    en = cur["enabled"] if enabled is None else bool(enabled)
    seen = cur["intro_seen"] if intro_seen is None else bool(intro_seen)
    with conn.transaction():
        if conn.execute("SELECT 1 AS x FROM daily_prefs WHERE worker_id=?", (worker_id,)).fetchone():
            conn.execute("UPDATE daily_prefs SET checkin_on=?, intro_seen=?, updated_at=? WHERE worker_id=?",
                         (int(en), int(seen), now_iso(), worker_id))
        else:
            conn.insert("INSERT INTO daily_prefs (worker_id, checkin_on, intro_seen, updated_at) VALUES (?,?,?,?)",
                        (worker_id, int(en), int(seen), now_iso()))
    return prefs(conn, worker_id)


def is_discreet(conn, worker_id: int) -> bool:
    return bool((identity.credentials(conn, worker_id) or {}).get("discreet"))


# ------------------------------------------------------------------ check-in

def round_coord(v) -> Optional[float]:
    return None if v is None else round(float(v), COORD_DECIMALS)


def distance_m(lat1, lng1, lat2, lng2) -> float:
    r = 6371000.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp, dl = p2 - p1, math.radians(lng2 - lng1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * r * math.asin(math.sqrt(a))


def classify(eng: dict, lat, lng, accuracy) -> str:
    """'at_site' | 'away' | 'unknown'. Never blocks a check-in."""
    if lat is None or lng is None or eng.get("site_lat") is None or eng.get("site_lng") is None:
        return "unknown"
    if accuracy is not None and accuracy > MAX_ACCURACY_M:
        return "unknown"
    d = distance_m(lat, lng, float(eng["site_lat"]), float(eng["site_lng"]))
    slack = min(float(accuracy or 0), 200.0)
    return "at_site" if d <= AT_SITE_M + slack else "away"


def pick_engagement(conn, worker_id: int, eid=None) -> Optional[dict]:
    if eid not in (None, ""):
        eng = engagements.get(conn, worker_id, eid)
        if not eng:
            raise HTTPException(422, "engagement not found for this worker")
        return eng
    cur = engagements.current(conn, worker_id)
    if cur:
        return cur
    rows = conn.execute("SELECT * FROM engagements WHERE worker_id=? AND status='active' ORDER BY id DESC LIMIT 1",
                        (worker_id,)).fetchall()
    return rows[0] if rows else None


def _loc_text(loc: str, lang: str, t: str) -> str:
    key = {"off": "ci_time_only", "at_site": "ci_at", "away": "ci_away"}.get(loc, "ci_unknown")
    return tx(key, lang, time=t)


def check_in(conn, worker: dict, engagement_id=None, lat=None, lng=None, accuracy=None, now: datetime = None) -> dict:
    """Record today's presence. Raises 409 {"error": "already"} data via the returned dict (ok False)."""
    wid, lang = worker["id"], worker.get("language") or "hi-IN"
    now = now or now_ist()
    t = now.strftime("%H:%M")
    if not prefs(conn, wid)["enabled"]:
        return {"ok": False, "reason": "off", "speak": tx("ci_off", lang)}
    eng = pick_engagement(conn, wid, engagement_id)
    if not eng:
        return {"ok": False, "reason": "no_engagement", "speak": tx("ci_noeng", lang)}
    day = now.date().isoformat()
    consent = identity.has_consent(conn, wid, "location")
    if not consent:
        lat = lng = accuracy = None                      # server-enforced: no consent, no coordinates
    else:
        try:
            lat = None if lat is None else float(lat)
            lng = None if lng is None else float(lng)
            accuracy = None if accuracy is None else float(accuracy)
        except (TypeError, ValueError):
            raise HTTPException(422, "lat, lng and accuracy must be numbers")
        if (lat is None) != (lng is None) or (lat is not None and not (-90 <= lat <= 90 and -180 <= lng <= 180)):
            raise HTTPException(422, "invalid coordinates")
    rlat, rlng = round_coord(lat), round_coord(lng)
    acc = None if accuracy is None else round(accuracy)
    loc = "off" if not consent else classify(eng, rlat, rlng, accuracy) if rlat is not None else (
        "unknown")
    with conn.transaction():
        conn.lock_worker(wid)
        have = conn.execute("SELECT at FROM checkins WHERE worker_id=? AND engagement_id=? AND day=?",
                            (wid, eng["id"], day)).fetchone()
        if have:
            at = datetime.fromisoformat(have["at"]).astimezone(IST).strftime("%H:%M")
            return {"ok": False, "reason": "already", "time": at, "speak": tx("ci_already", lang, time=at)}
        at_iso = now.astimezone(timezone.utc).replace(microsecond=0).isoformat()
        meta = {"kind": "checkin", "at": at_iso, "location": loc}
        if rlat is not None:
            meta.update({"lat": rlat, "lng": rlng, "accuracy_m": acc})
        saved = ledger.save_entry(conn, worker, {
            "entry_type": "note", "engagement_id": eng["id"], "work_date": day, "language": lang,
            "meta": meta})
        conn.insert("INSERT INTO checkins (worker_id, engagement_id, day, at, entry_id, location, lat, lng, accuracy_m) "
                    "VALUES (?,?,?,?,?,?,?,?,?)", (wid, eng["id"], day, at_iso, saved["id"], loc, rlat, rlng, acc))
    return {"ok": True, "time": t, "day": day, "engagement_id": eng["id"], "location": loc,
            "entry_id": saved["id"], "lat": rlat, "lng": rlng, "accuracy_m": acc,
            "location_consent": consent, "speak": _loc_text(loc, lang, t)}


def strip(conn, worker_id: int, today=None) -> dict:
    """{engagement_id: [bool x 30]} oldest first, plus total days checked in (any engagement)."""
    today = today or now_ist().date()
    first = (today - timedelta(days=STRIP_DAYS - 1)).isoformat()
    rows = conn.execute("SELECT engagement_id, day FROM checkins WHERE worker_id=? AND day>=? AND day<=?",
                        (worker_id, first, today.isoformat())).fetchall()
    days = [(today - timedelta(days=STRIP_DAYS - 1 - i)).isoformat() for i in range(STRIP_DAYS)]
    per = {}
    for r in rows:
        per.setdefault(str(r["engagement_id"]), set()).add(r["day"])
    return {"days": days, "engagements": {k: [d in v for d in days] for k, v in per.items()},
            "total_days": len({r["day"] for r in rows})}


def status(conn, worker: dict, engagement_id=None, today=None) -> dict:
    wid = worker["id"]
    p = prefs(conn, wid)
    eng = pick_engagement(conn, wid, engagement_id) if engagement_id not in (None, "") else pick_engagement(conn, wid)
    today = (today or now_ist().date())
    done = None
    if eng:
        done = conn.execute("SELECT at, location FROM checkins WHERE worker_id=? AND engagement_id=? AND day=?",
                            (wid, eng["id"], today.isoformat())).fetchone()
    discreet = is_discreet(conn, wid)
    return {"enabled": p["enabled"], "intro_seen": p["intro_seen"], "discreet": discreet,
            "button_visible": p["enabled"] and not discreet and eng is not None,
            "location_consent": identity.has_consent(conn, wid, "location"),
            "engagement": {"id": eng["id"], "label": engagements.label(eng),
                           "site_set": eng.get("site_lat") is not None and eng.get("site_lng") is not None} if eng else None,
            "today": ({"done": True, "time": datetime.fromisoformat(done["at"]).astimezone(IST).strftime("%H:%M"),
                       "location": done["location"]} if done else {"done": False}),
            "strip": strip(conn, wid, today)}


def list_checkins(conn, worker_id: int, engagement_id=None, limit: int = 60) -> list:
    sql, args = "SELECT * FROM checkins WHERE worker_id=?", [worker_id]
    if engagement_id not in (None, ""):
        sql += " AND engagement_id=?"
        args.append(int(engagement_id))
    return conn.execute(sql + " ORDER BY day DESC LIMIT ?", args + [limit]).fetchall()


def proof_bonus(conn, worker_id: int, engagement_id: int, lang: str) -> Optional[dict]:
    """Optional proof-meter check. Only present once the worker has at least one check-in for this
    engagement, so workers who never use it are not penalised. Adds up to 4 points (capped at 100)."""
    n = conn.execute("SELECT COUNT(*) AS n FROM checkins WHERE worker_id=? AND engagement_id=?",
                     (worker_id, engagement_id)).fetchone()["n"]
    if not n:
        return None
    full = n >= PROOF_FULL_DAYS
    return {"points": PROOF_BONUS_FULL if full else PROOF_BONUS_PART,
            "check": {"key": "checkins", "status": "done" if full else "partial", "weight": PROOF_BONUS_FULL,
                      "points": PROOF_BONUS_FULL if full else PROOF_BONUS_PART, "label": tx("pf_checkins", lang),
                      "detail": f"{n}", "value": None, "facts": {"days": n},
                      "how_to": None if full else tx("pf_checkins_how", lang), "action": None, "bonus": True}}


# ------------------------------------------------------------------ ration card checklist

def ration_get(conn, worker_id: int) -> dict:
    rows = conn.execute("SELECT item, done FROM ration_checklist WHERE worker_id=?", (worker_id,)).fetchall()
    have = {r["item"]: bool(r["done"]) for r in rows}
    return {"items": {i: have.get(i, False) for i in RATION_ITEMS}}


def ration_set(conn, worker_id: int, item: str, done: bool) -> dict:
    if item not in RATION_ITEMS:
        raise HTTPException(422, "unknown checklist item")
    with conn.transaction():
        if conn.execute("SELECT 1 AS x FROM ration_checklist WHERE worker_id=? AND item=?", (worker_id, item)).fetchone():
            conn.execute("UPDATE ration_checklist SET done=?, updated_at=? WHERE worker_id=? AND item=?",
                         (int(bool(done)), now_iso(), worker_id, item))
        else:
            conn.insert("INSERT INTO ration_checklist (worker_id, item, done, updated_at) VALUES (?,?,?,?)",
                        (worker_id, item, int(bool(done)), now_iso()))
    return ration_get(conn, worker_id)


def onorc_info(lang: str) -> dict:
    return {"sources": ONORC_SOURCES, "helpline": ONORC_HELPLINE, "checked_on": CHECKED_ON,
            "items": list(RATION_ITEMS), "speak": tx("on_say", lang),
            "note": "General guidance. Rules and shop locators differ by state: verify with your state food department."}


# ------------------------------------------------------------------ translation reports

def _clean(s, field) -> Optional[str]:
    if s is None:
        return None
    s = " ".join(str(s).split())
    return s[:_MAXLEN[field]] or None


def add_report(conn, kind: str, reporter_id, worker_id, lang: str, screen=None, key=None, shown=None,
               correction=None, source="settings") -> dict:
    if lang not in LANGS:
        raise HTTPException(422, "unknown language")
    if source not in REPORT_SOURCES:
        source = "settings"
    screen, key, shown, correction = (_clean(screen, "screen"), _clean(key, "str_key"),
                                      _clean(shown, "shown_text"), _clean(correction, "correction"))
    if not (key or shown or correction or screen):
        raise HTTPException(422, "say which screen, string or text is wrong")
    since = (datetime.now(timezone.utc) - timedelta(hours=1)).replace(microsecond=0).isoformat()
    with conn.transaction():
        n = conn.execute("SELECT COUNT(*) AS n FROM translation_reports WHERE reporter_kind=? AND reporter_id=? "
                         "AND created_at>=?", (kind, reporter_id, since)).fetchone()["n"]
        if n >= REPORT_LIMIT_PER_HOUR:
            raise HTTPException(429, "too many reports, please try again later")
        rid = conn.insert("INSERT INTO translation_reports (reporter_kind, reporter_id, worker_id, lang, screen, "
                          "str_key, shown_text, correction, source, status, created_at) VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                          (kind, reporter_id, worker_id, lang, screen, key, shown, correction, source, "new", now_iso()))
    return {"id": rid, "ok": True}


def list_reports(conn, lang=None, status_=None) -> dict:
    sql, args = "SELECT * FROM translation_reports WHERE 1=1", []
    if lang:
        sql += " AND lang=?"
        args.append(lang)
    if status_:
        sql += " AND status=?"
        args.append(status_)
    rows = conn.execute(sql + " ORDER BY id DESC LIMIT 1000", args).fetchall()
    counts = {}
    for r in rows:
        k = (r["lang"], r["str_key"] or r["screen"] or "(text)")
        counts[k] = counts.get(k, 0) + 1
    by_lang = {}
    for r in rows:
        by_lang[r["lang"]] = by_lang.get(r["lang"], 0) + 1
    return {"reports": rows, "by_key": [{"lang": k[0], "key": k[1], "count": n}
                                        for k, n in sorted(counts.items(), key=lambda kv: -kv[1])],
            "by_lang": by_lang, "total": len(rows)}


def set_report_status(conn, rid: int, status_: str) -> None:
    if status_ not in ("new", "reviewed", "fixed", "wontfix"):
        raise HTTPException(422, "bad status")
    if not conn.execute("SELECT 1 AS x FROM translation_reports WHERE id=?", (rid,)).fetchone():
        raise HTTPException(404, "report not found")
    conn.execute("UPDATE translation_reports SET status=? WHERE id=?", (status_, rid))


def _csv_safe(v) -> str:
    s = "" if v is None else str(v)
    return "'" + s if s[:1] in ("=", "+", "-", "@", "\t", "\r") else s


def reports_csv(conn) -> str:
    out = io.StringIO()
    w = csv.writer(out)
    w.writerow(["id", "created_at", "lang", "screen", "key", "shown_text", "correction", "source", "status", "reporter"])
    for r in list_reports(conn)["reports"]:
        w.writerow([r["id"], r["created_at"], r["lang"], _csv_safe(r["screen"]), _csv_safe(r["str_key"]),
                    _csv_safe(r["shown_text"]), _csv_safe(r["correction"]), r["source"], r["status"],
                    f"{r['reporter_kind']}:{r['reporter_id']}"])
    return out.getvalue()


# ------------------------------------------------------------------ voice agent tools

def _checkin_tool(conn, worker: dict, args: dict) -> dict:
    lang = worker.get("language") or "hi-IN"
    if identity.has_consent(conn, worker["id"], "location") and prefs(conn, worker["id"])["enabled"]:
        # the browser holds the GPS: open the check-in screen so one tap adds the location
        return {"ok": True, "speak": all_langs("ci_open"), "ui": {"go": "checkin"}, "data": {}}
    r = check_in(conn, worker)
    return {"ok": r["ok"], "speak": r["speak"], "ui": {"go": "checkin"} if r["ok"] else {}, "data": {k: v for k, v in r.items() if k != "speak"}}


def _ration_tool(conn, worker: dict, args: dict) -> dict:
    return {"ok": True, "speak": all_langs("on_say"), "ui": {"go": "ration"}, "data": {}}


agent_tools.register(agent_tools.Tool(
    name="site_checkin", description="The worker says they reached the work site today. Record a time-stamped "
    "presence check-in (location only if they allowed it).", parameters={"type": "object", "properties": {}, "required": []},
    handler=_checkin_tool, group="diary",
    examples=["मैं साइट पर पहुँच गया", "I reached the site", "Main site par pahunch gaya"]))

agent_tools.register(agent_tools.Tool(
    name="ration_here", description="The worker asks whether their ration card works in the state they work in "
    "(One Nation One Ration Card). Open the ration card helper.", parameters={"type": "object", "properties": {}, "required": []},
    handler=_ration_tool, group="legal",
    examples=["राशन कार्ड यहाँ चलेगा?", "Can I get ration here?", "Ration card yahan chalega"]))
