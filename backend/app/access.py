"""access: assisted onboarding, nominee / family access and account recovery.

Logic only (HTTP lives in routes/access.py). Everything is additive: it reuses identity.py for PIN
hashing, sessions, lockouts, consent and audit, whatsapp.py for the one-time set-PIN link, and the
hardening `usage` helpers for DB-backed rate limits.

Safety rules kept here (see docs/dev/ACCESS.md):
- the temp PIN given at assisted onboarding must be changed on first login and expires in 7 days;
- family access is never automatic: two recorded caseworker steps, then a 30-day read-only code;
- a living worker can revoke at any time; every step is written to identity.audit;
- recovery never bypasses the 30-day deletion escrow, never touches the duress PIN, and is rate limited.
"""
import hashlib
import json
import logging
import os
import re
import secrets
import unicodedata
from datetime import datetime, timedelta, timezone
from typing import Optional

from fastapi import HTTPException

from . import agent_tools, casework, db, identity, usage
from .access_text import at

log = logging.getLogger("hisaab.access")

TEMP_PIN_DAYS = 7
FAMILY_DAYS = 30
RESET_CODE_HOURS = 2
RECENT_LOGIN_DAYS = 14          # a 'death' request is refused if the worker logged in this recently
REASONS = ("death", "serious_injury", "missing")
CODE_ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"
RECOVER_WORDS = {unicodedata.normalize("NFKC", w).lower() for w in (
    "recover", "recovery", "रिकवर", "रिकवरी", "রিকভার", "ରିକଭର", "ரிகவர்", "రికవర్", "ರಿಕವರ್", "റിക്കവർ")}

# fix5: WhatsApp words that cancel family access (the worker's own number only; plain STOP still unlinks WhatsApp)
FAMILY_STOP_WORDS = {unicodedata.normalize("NFKC", w).lower() for w in (
    "stop family", "stopfamily", "family stop", "stop family access", "रोको", "परिवार रोको", "रोको परिवार")}

# per-minute default (per IP, per worker) for the public redeem / family endpoints
usage.RATE_DEFAULTS.setdefault("access", (30, 0))


def _h(s: str) -> str:
    return hashlib.sha256(("hisaab-access:" + s).encode()).hexdigest()


def _now() -> datetime:
    """fix5: the clock behind every timestamp here; tests replace it to time-travel past the cooling-off."""
    return datetime.now(timezone.utc)


def _iso(delta: Optional[timedelta] = None) -> str:
    t = _now().replace(microsecond=0)         # same format as identity.now_iso
    return (t + delta).isoformat() if delta else t.isoformat()


def cooling_hours() -> float:
    """fix5: hours between the caseworker's step-2 confirmation and the nominee code working (env, default 48)."""
    try:
        return max(0.0, float(os.environ.get("FAMILY_ACCESS_COOLING_HOURS", "48")))
    except ValueError:
        return 48.0


def over_limit(bucket: str, limit: int, window: int = 3600) -> bool:
    """DB-backed fixed-window counter (shared across instances). Off in tests unless they opt in."""
    if not usage.RATE_LIMITS_ENABLED:
        return False
    try:
        return usage._bump(bucket, window) > limit
    except Exception:
        log.exception("rate counter failed (allowing)")
        return False


def normalize_phone(p: Optional[str]) -> Optional[str]:
    if not p:
        return None
    d = re.sub(r"\D", "", str(p))
    if len(d) == 12 and d.startswith("91"):
        d = d[2:]
    if not (7 <= len(d) <= 12):
        raise HTTPException(422, "phone must be 7 to 12 digits")
    return d


# ================================================================== temp PIN (assisted onboarding)

def new_temp_pin() -> str:
    while True:
        pin = f"{secrets.randbelow(10000):04d}"
        digits = [int(c) for c in pin]
        if len(set(pin)) == 1 or pin in ("1234", "4321", "0123", "2345", "3456", "4567", "5678", "6789", "9876"):
            continue
        if all(digits[i + 1] - digits[i] == 1 for i in range(3)):
            continue
        return pin


def issue_temp_pin(conn, worker_id: int, issued_by: Optional[int], pin: Optional[str] = None) -> dict:
    """Give the worker a temporary PIN that must be changed at first login (valid 7 days).
    `pin` is passed when the worker row was just created with it (skips a second hash)."""
    if pin is None:
        pin = new_temp_pin()
        identity.set_pin(conn, worker_id, pin)
    cr = identity.credentials(conn, worker_id)
    conn.execute("UPDATE access_temp_pins SET cleared_at=? WHERE worker_id=? AND cleared_at IS NULL",
                 (_iso(), worker_id))
    exp = _iso(timedelta(days=TEMP_PIN_DAYS))
    conn.insert("INSERT INTO access_temp_pins (worker_id, pin_fp, expires_at, issued_by, created_at) VALUES (?,?,?,?,?)",
                (worker_id, _h(cr["pin_hash"]), exp, issued_by, _iso()))
    identity.clear_failures(conn, f"w:{worker_id}")
    return {"pin": pin, "expires_at": exp}


def temp_status(conn, worker_id: int) -> Optional[dict]:
    """{'expires_at', 'expired'} while the temp PIN is still the worker's PIN, else None."""
    row = conn.execute("SELECT * FROM access_temp_pins WHERE worker_id=? AND cleared_at IS NULL ORDER BY id DESC",
                       (worker_id,)).fetchone()
    if not row:
        return None
    cr = identity.credentials(conn, worker_id)
    if not cr or _h(cr["pin_hash"]) != row["pin_fp"]:   # PIN changed some other way: obligation met
        conn.execute("UPDATE access_temp_pins SET cleared_at=? WHERE worker_id=? AND cleared_at IS NULL",
                     (_iso(), worker_id))
        return None
    return {"expires_at": row["expires_at"], "expired": row["expires_at"] <= _iso()}


def gate(worker_id: int) -> None:
    """Called from auth.require_worker_access/_self: a worker still on the temp PIN may only change it."""
    with db.get_conn() as conn:
        st = temp_status(conn, worker_id)
    if st:
        raise HTTPException(403, {"error": "temp_pin_expired" if st["expired"] else "pin_change_required",
                                  "message": "choose your own PIN first"})


def login_payload(conn, worker: dict, payload: dict) -> dict:
    """Called by /identity/login after a correct PIN: refuse an expired temp PIN, flag a live one."""
    st = temp_status(conn, worker["id"])
    if st and st["expired"]:
        identity.revoke_subject(conn, "worker", worker["id"])
        raise HTTPException(403, {"error": "temp_pin_expired",
                                  "message": "this temporary PIN has expired: ask your helpdesk to reset it"})
    if st:
        payload["must_change_pin"] = True
        payload["temp_pin_expires_at"] = st["expires_at"]
    return payload


def change_pin(conn, worker_id: int, current_pin: str, new_pin: str) -> None:
    """Worker changes their own PIN (also used for the forced first change). Lockout-protected."""
    if not identity.valid_pin(new_pin):
        raise HTTPException(422, "PIN must be exactly 4 digits")
    key = f"w:{worker_id}"
    secs = identity.lock_remaining(conn, key)
    if secs:
        raise HTTPException(429, {"error": "locked", "message": "too many wrong PINs", "retry_after": secs})
    cr = identity.credentials(conn, worker_id)
    if not cr or not identity.check_pin(current_pin, cr["pin_hash"], cr["salt"]):
        left = identity.record_failure(conn, key)
        if left <= 0:
            raise HTTPException(429, {"error": "locked", "message": "too many wrong PINs",
                                      "retry_after": identity.LOCK_SECONDS})
        raise HTTPException(401, {"error": "bad_pin", "message": "wrong PIN", "attempts_left": left})
    identity.clear_failures(conn, key)
    if new_pin == current_pin:
        raise HTTPException(422, {"error": "same_pin", "message": "choose a different PIN"})
    if cr.get("duress_hash") and identity.check_pin(new_pin, cr["duress_hash"], cr["duress_salt"]):
        raise HTTPException(422, {"error": "pin_in_use", "message": "choose a different PIN"})
    with conn.transaction():
        identity.set_pin(conn, worker_id, new_pin)
        conn.execute("UPDATE access_temp_pins SET cleared_at=? WHERE worker_id=? AND cleared_at IS NULL",
                     (_iso(), worker_id))
        identity.audit(conn, "worker", worker_id, worker_id, "pin_changed", None)


# ================================================================== assisted onboarding

def _org_phone(conn, cw: dict) -> Optional[str]:
    r = conn.execute("SELECT phone FROM orgs WHERE id=?", (cw.get("org_id"),)).fetchone()
    return (r or {}).get("phone")


def onboard(conn, cw: dict, body: dict) -> dict:
    """Register a worker on their behalf. The caseworker attests presence + notice read aloud."""
    if not body.get("worker_present") or not body.get("notice_read_aloud"):
        raise HTTPException(422, {"error": "attestation_required",
                                  "message": "confirm the worker was present and the notice was read aloud"})
    if not body.get("over18"):
        raise HTTPException(403, "under_age")
    lang = body.get("language") or "hi-IN"
    consents = {p: bool((body.get("consents") or {}).get(p, False)) for p in identity.PURPOSES}
    if not consents["share_helpdesk"]:
        raise HTTPException(422, {"error": "helpdesk_consent_required",
                                  "message": "registering through a helpdesk needs the worker to agree to share with it"})
    phone = normalize_phone(body.get("phone"))
    from .wages import city_info
    city = city_info(body.get("city"))["name"]
    name = (body.get("name") or "").strip()
    if not name:
        raise HTTPException(422, "name required")
    org_key = identity.org_link_key(cw)
    with conn.transaction():
        temp = new_temp_pin()
        w = identity.create_worker(conn, name[:100], lang, city, phone, temp)
        for p in identity.PURPOSES:
            identity.record_consent(conn, w["id"], p, consents[p], lang, "tap")
        conn.insert("INSERT INTO worker_org_links (worker_id, org_id, consented_at, org_name, scope) VALUES (?,?,?,?,?)",
                    (w["id"], org_key, _iso(), cw.get("org_name"), casework.SHARE_SCOPE))
        conn.insert("INSERT INTO access_onboardings (worker_id, caseworker_id, org_key, home_state, home_district, "
                    "notice_language, worker_present, notice_read, consents, attested_at) VALUES (?,?,?,?,?,?,?,?,?,?)",
                    (w["id"], cw["id"], org_key, (body.get("home_state") or "")[:80] or None,
                     (body.get("home_district") or "")[:80] or None, lang, 1, 1, json.dumps(consents), _iso()))
        issued = issue_temp_pin(conn, w["id"], cw["id"], pin=temp)
        if body.get("helpdesk_phone"):
            conn.execute("UPDATE orgs SET phone=? WHERE id=?", (normalize_phone(body["helpdesk_phone"]), cw.get("org_id")))
        identity.audit(conn, "caseworker", cw["id"], w["id"], "assisted_onboarding",
                       f"org {org_key}; worker present, notice read aloud in {lang}; consents "
                       + ",".join(p for p in identity.PURPOSES if consents[p]))
    return {"worker": identity.public_worker(db.get_worker(conn, w["id"])), "hisaab_id": w["hisaab_id"],
            "temporary_pin": issued["pin"], "pin_expires_at": issued["expires_at"], "consents": consents,
            "must_change_pin": True, "card_url": f"/api/access/card/{w['id']}"}


def recent_onboardings(conn, cw: dict, limit: int = 20) -> list:
    rows = conn.execute("SELECT o.id AS id, o.worker_id AS worker_id, o.attested_at AS attested_at, "
                        "o.home_state AS home_state, o.home_district AS home_district, w.name AS name, "
                        "w.hisaab_id AS hisaab_id, w.language AS language FROM access_onboardings o "
                        "JOIN workers w ON w.id=o.worker_id WHERE o.org_key=? ORDER BY o.id DESC",
                        (identity.org_link_key(cw),)).fetchall()
    out = []
    for r in rows[:limit]:
        r["temp_pin_pending"] = bool(temp_status(conn, r["worker_id"]))
        out.append(r)
    return out


# ------------------------------------------------------------------ printable ID card

def public_base() -> str:
    from .config import _get
    base = _get("ACCESS_PUBLIC_BASE", "")
    if base:
        return base.rstrip("/")
    from . import whatsapp
    return whatsapp.public_base()


def login_url(hisaab_id: str) -> str:
    """What the QR opens: the app with the Hisaab ID prefilled. Never contains a PIN."""
    return f"{public_base()}/?hid={hisaab_id}"


def qr_svg(url: str, border: int = 2) -> str:
    import segno
    q = segno.make(url, error="m")
    rows = [list(r) for r in q.matrix]
    n = len(rows)
    d = []
    for y, row in enumerate(rows):
        x = 0
        while x < n:
            if row[x]:
                s = x
                while x < n and row[x]:
                    x += 1
                d.append(f"M{s + border} {y + border}h{x - s}v1h-{x - s}z")
            else:
                x += 1
    size = n + 2 * border
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {size} {size}" role="img" '
            f'aria-label="QR" shape-rendering="crispEdges"><path fill="currentColor" d="{"".join(d)}"/></svg>')


def _esc(s) -> str:
    return (str(s if s is not None else "").replace("&", "&amp;").replace("<", "&lt;")
            .replace(">", "&gt;").replace('"', "&quot;"))


def card_html(conn, cw: dict, worker: dict, size: str = "a6", lang: Optional[str] = None,
              base_url: str = "") -> str:
    lang = lang if lang in ("hi-IN", "bn-IN", "od-IN", "ta-IN", "te-IN", "kn-IN", "ml-IN", "en-IN") else worker["language"]
    size = "card" if size == "card" else "a6"
    org = conn.execute("SELECT name, phone FROM orgs WHERE id=?", (cw.get("org_id"),)).fetchone() or {}
    url = login_url(worker["hisaab_id"])
    phone = org.get("phone") or ""
    page = "85.6mm 54mm" if size == "card" else "A6"
    tr = lambda k: _esc(at(k, lang))  # noqa: E731
    hd_phone = (f'<b dir="ltr">{_esc(phone)}</b>' if phone else '<span class="acc-blank"></span>')
    other = "a6" if size == "card" else "card"
    toolbar = (f'<div class="acc-bar no-print"><button onclick="window.print()">{tr("card_print")}</button>'
               f'<a href="?size={other}&amp;lang={_esc(lang)}">{"A6" if other == "a6" else "85.6 x 54 mm"}</a></div>')
    return f"""<!doctype html><html lang="{_esc(lang[:2])}"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1"><title>{tr("card_title")}</title>
<link rel="stylesheet" href="https://fonts.googleapis.com/css2?family=Anek+Latin:wdth,wght@75..100,400..800&family=Anek+Devanagari:wght@400..800&family=Anek+Bangla:wght@400..800&family=Anek+Odia:wght@400..800&family=Anek+Tamil:wght@400..800&family=Anek+Telugu:wght@400..800&family=Anek+Kannada:wght@400..800&family=Anek+Malayalam:wght@400..800&display=swap">
<link rel="stylesheet" href="{_esc(base_url)}/css/tokens.css">
<style>
@page{{size:{page};margin:0}}
*{{box-sizing:border-box}}
body{{margin:0;background:var(--concrete);color:var(--ink);font-family:var(--font);font-size:var(--t-b)}}
.acc-bar{{display:flex;gap:12px;align-items:center;justify-content:center;padding:12px}}
.acc-bar button,.acc-bar a{{min-height:48px;padding:0 20px;border-radius:var(--r-md);border:2px solid var(--tarp);background:var(--marigold);color:var(--ink);font:inherit;font-weight:700;display:inline-flex;align-items:center;text-decoration:none}}
.acc-bar a{{background:var(--surface);color:var(--tarp)}}
.acc-card{{margin:12px auto;background:var(--surface);border:2px solid var(--tarp);border-radius:var(--r-md);overflow:hidden;display:flex;flex-direction:column}}
.acc-card.a6{{width:105mm;height:148mm}}
.acc-card.card{{width:85.6mm;height:54mm;flex-direction:row}}
.acc-head{{background:var(--tarp);color:var(--surface);padding:3mm 4mm;font-weight:800;display:flex;justify-content:space-between;align-items:center;gap:2mm}}
.acc-head span{{color:var(--marigold)}}
.acc-body{{padding:4mm;display:flex;flex-direction:column;gap:2.5mm;flex:1;min-width:0}}
.acc-card.card .acc-head{{writing-mode:horizontal-tb;flex-direction:column;justify-content:center;width:22mm;font-size:9pt;text-align:center;padding:2mm}}
.acc-name{{font-size:15pt;font-weight:800;line-height:1.2;overflow-wrap:anywhere}}
.acc-card.card .acc-name{{font-size:11pt}}
.acc-id{{font-size:22pt;font-weight:800;letter-spacing:.06em;color:var(--tarp);font-variant-numeric:tabular-nums}}
.acc-card.card .acc-id{{font-size:15pt}}
.acc-qr{{display:flex;align-items:center;gap:3mm;color:var(--ink)}}
.acc-qr svg{{width:34mm;height:34mm;flex:none;background:var(--surface)}}
.acc-card.card .acc-qr svg{{width:20mm;height:20mm}}
.acc-small{{font-size:9pt;color:var(--ink-2);line-height:1.35}}
.acc-card.card .acc-small{{font-size:6.5pt}}
.acc-hd{{border-top:2px solid var(--line);padding-top:2mm;font-size:10pt}}
.acc-card.card .acc-hd{{font-size:7pt;padding-top:1mm}}
.acc-blank{{display:inline-block;min-width:30mm;border-bottom:1px solid var(--ink)}}
.acc-keep{{margin-top:auto;font-weight:700;background:var(--marigold-tint);color:var(--amber-ink);border-radius:var(--r-sm);padding:2mm 3mm;font-size:10pt}}
.acc-card.card .acc-keep{{font-size:6.5pt;padding:1mm 2mm}}
@media print{{.no-print{{display:none}}body{{background:var(--surface)}}.acc-card{{margin:0;border-radius:0}}}}
</style></head><body>
{toolbar}
<div class="acc-card {size}"><div class="acc-head">Hisaab<span>{tr("card_title")}</span></div>
<div class="acc-body">
<div class="acc-name">{_esc(worker["name"])}</div>
<div><div class="acc-small">{tr("card_id")}</div><div class="acc-id">{_esc(worker["hisaab_id"])}</div></div>
<div class="acc-qr" data-url="{_esc(url)}">{qr_svg(url)}<div class="acc-small">{tr("card_scan")}</div></div>
<div class="acc-hd"><b>{tr("card_helpdesk")}:</b> {_esc(org.get("name") or cw.get("org_name") or "")} {hd_phone}</div>
<div class="acc-keep">{tr("card_keep")}</div>
</div></div></body></html>"""


# ================================================================== nominees

NOMINEE_LIMIT = 5


def list_nominees(conn, worker_id: int) -> list:
    return conn.execute("SELECT id, name, relation, phone, created_at FROM access_nominees "
                        "WHERE worker_id=? AND removed_at IS NULL ORDER BY id", (worker_id,)).fetchall()


def add_nominee(conn, worker_id: int, name: str, relation: str, phone: Optional[str]) -> dict:
    name = (name or "").strip()[:80]
    relation = (relation or "").strip()[:40]
    if not name or not relation:
        raise HTTPException(422, "nominee needs a name and a relation")
    phone = normalize_phone(phone)
    if len(list_nominees(conn, worker_id)) >= NOMINEE_LIMIT:
        raise HTTPException(409, {"error": "too_many_nominees", "message": f"at most {NOMINEE_LIMIT} nominees"})
    nid = conn.insert("INSERT INTO access_nominees (worker_id, name, relation, phone, created_at) VALUES (?,?,?,?,?)",
                      (worker_id, name, relation, phone, _iso()))
    identity.audit(conn, "worker", worker_id, worker_id, "nominee_added", f"{relation}")
    return conn.execute("SELECT id, name, relation, phone, created_at FROM access_nominees WHERE id=?", (nid,)).fetchone()


def remove_nominee(conn, worker_id: int, nominee_id: int) -> None:
    n = conn.execute("SELECT id FROM access_nominees WHERE id=? AND worker_id=? AND removed_at IS NULL",
                     (nominee_id, worker_id)).fetchone()
    if not n:
        raise HTTPException(404, "nominee not found")
    with conn.transaction():
        conn.execute("UPDATE access_nominees SET removed_at=? WHERE id=?", (_iso(), nominee_id))
        _revoke(conn, worker_id, "worker", nominee_id=nominee_id)
        identity.audit(conn, "worker", worker_id, worker_id, "nominee_removed", None)


# ================================================================== family access (two caseworker steps)

def _link_exists(conn, cw: dict, worker_id: int) -> bool:
    return bool(conn.execute("SELECT 1 AS x FROM worker_org_links WHERE worker_id=? AND org_id=? AND "
                             "consented_at IS NOT NULL AND revoked_at IS NULL",
                             (worker_id, identity.org_link_key(cw))).fetchone())


def _wa_numbers(conn, worker_id: int) -> list:
    try:
        return [r["wa_id"] for r in conn.execute("SELECT wa_id FROM wa_links WHERE worker_id=? AND active=1",
                                                 (worker_id,)).fetchall()]
    except Exception:
        return []


def notify_worker(conn, worker: dict, key: str, **vars) -> int:
    """Best effort WhatsApp note to the worker's linked numbers (no-op when WhatsApp is off)."""
    from . import whatsapp
    n = 0
    for wa in _wa_numbers(conn, worker["id"]):
        try:
            if whatsapp.send_text(wa, at(key, worker["language"], **vars)):
                n += 1
        except Exception:
            log.exception("access notify failed")
    return n


def when_ist(iso: str, lang: str) -> str:
    """fix5: '13 दिसंबर 18:30' in IST for a stored UTC timestamp."""
    from . import i18n
    try:
        d = datetime.fromisoformat(iso).astimezone(timezone(timedelta(hours=5, minutes=30)))
    except (TypeError, ValueError):
        return iso or ""
    return f"{i18n.spoken_date(lang, d.date().isoformat())} {d:%H:%M}"


def notify_cooling(conn, worker: dict, org: str, nominee: str, start: str) -> int:
    """fix5: WhatsApp note that family access was approved but starts later and how to stop it (best effort)."""
    from . import whatsapp
    from .fix5_text import t
    n = 0
    for wa in _wa_numbers(conn, worker["id"]):
        try:
            if whatsapp.send_text(wa, t("cool_notify", worker["language"], org=org, nominee=nominee,
                                        when=when_ist(start, worker["language"]))):
                n += 1
        except Exception:
            log.exception("cooling notify failed")
    return n


def worker_recently_active(conn, worker_id: int) -> bool:
    since = _iso(timedelta(days=-RECENT_LOGIN_DAYS))
    return bool(conn.execute("SELECT 1 AS x FROM sessions WHERE kind='worker' AND subject_id=? AND created_at>=?",
                             (worker_id, since)).fetchone())


def open_request(conn, cw: dict, body: dict) -> dict:
    """Step 1: the linked caseworker records who asked, why, and what proof they saw."""
    wid = int(body["worker_id"])
    if not identity.caseworker_can_access(conn, cw, wid):
        raise HTTPException(403, "no_consented_link")
    reason = body.get("reason")
    if reason not in REASONS:
        raise HTTPException(422, "reason must be death, serious_injury or missing")
    proof = (body.get("proof_notes") or "").strip()
    if len(proof) < 10:
        raise HTTPException(422, {"error": "proof_required", "message": "note what proof you saw (at least a sentence)"})
    if not body.get("nominee_id_seen"):
        raise HTTPException(422, {"error": "id_check_required", "message": "check the nominee's ID in person"})
    nom = conn.execute("SELECT * FROM access_nominees WHERE id=? AND worker_id=? AND removed_at IS NULL",
                       (int(body["nominee_id"]), wid)).fetchone()
    if not nom:
        raise HTTPException(404, "nominee not found")
    if reason == "death" and worker_recently_active(conn, wid):
        raise HTTPException(409, {"error": "worker_recently_active",
                                  "message": f"the worker logged in within {RECENT_LOGIN_DAYS} days: confirm with them first"})
    dup = conn.execute("SELECT id FROM access_requests WHERE worker_id=? AND nominee_id=? AND status='pending'",
                       (wid, nom["id"])).fetchone()
    if dup:
        raise HTTPException(409, {"error": "already_pending", "request_id": dup["id"]})
    worker = db.get_worker(conn, wid)
    with conn.transaction():
        rid = conn.insert("INSERT INTO access_requests (worker_id, nominee_id, org_key, opened_by, reason, proof_notes, "
                          "status, created_at) VALUES (?,?,?,?,?,?,?,?)",
                          (wid, nom["id"], identity.org_link_key(cw), cw["id"], reason, proof[:1000], "pending", _iso()))
        identity.audit(conn, "caseworker", cw["id"], wid, "family_request_opened",
                       f"request {rid}; reason {reason}; nominee {nom['id']} ({nom['relation']}); ID seen")
    notify_worker(conn, worker, "notify_family", org=cw.get("org_name") or "")
    return request_view(conn, rid)


def request_view(conn, rid: int) -> dict:
    r = conn.execute("SELECT r.*, n.name AS nominee_name, n.relation AS nominee_relation, w.name AS worker_name, "
                     "w.hisaab_id AS hisaab_id FROM access_requests r JOIN access_nominees n ON n.id=r.nominee_id "
                     "JOIN workers w ON w.id=r.worker_id WHERE r.id=?", (rid,)).fetchone()
    if not r:
        raise HTTPException(404, "request not found")
    c = conn.execute("SELECT id, created_at, expires_at, revoked_at, last_used_at, uses, active_from FROM access_codes "
                     "WHERE request_id=? ORDER BY id DESC", (rid,)).fetchone()
    r["code"] = c
    return r


def list_requests(conn, cw: dict) -> list:
    rows = conn.execute("SELECT id FROM access_requests WHERE org_key=? ORDER BY id DESC",
                        (identity.org_link_key(cw),)).fetchall()
    return [request_view(conn, r["id"]) for r in rows[:50]]


def gen_family_code() -> str:
    raw = "".join(secrets.choice(CODE_ALPHABET) for _ in range(12))
    return "-".join(raw[i:i + 4] for i in range(0, 12, 4))


def norm_code(code: str) -> str:
    return re.sub(r"[^A-Z0-9]", "", (code or "").upper())


def confirm_request(conn, cw: dict, rid: int, body: dict) -> dict:
    """Step 2: a second check. A different caseworker of the same org, or the same one when the org
    has only one (recorded as such). Issues a 30-day read-only code, shown once."""
    r = conn.execute("SELECT * FROM access_requests WHERE id=?", (rid,)).fetchone()
    if not r or r["org_key"] != identity.org_link_key(cw):
        raise HTTPException(404, "request not found")
    if r["status"] != "pending":
        raise HTTPException(409, {"error": "not_pending", "status": r["status"]})
    if not identity.caseworker_can_access(conn, cw, r["worker_id"]):
        raise HTTPException(403, "no_consented_link")
    note = (body.get("confirm_note") or "").strip()
    if len(note) < 5 or not body.get("proof_rechecked"):
        raise HTTPException(422, {"error": "second_check_required",
                                  "message": "re-check the proof and write what you confirmed"})
    same = r["opened_by"] == cw["id"]
    if same:
        n_cw = conn.execute("SELECT COUNT(*) AS n FROM caseworkers WHERE org_id=?", (cw.get("org_id"),)).fetchone()["n"]
        if n_cw > 1:
            raise HTTPException(403, {"error": "second_person_required",
                                      "message": "a different caseworker of your helpdesk must confirm"})
    nom = conn.execute("SELECT * FROM access_nominees WHERE id=? AND removed_at IS NULL", (r["nominee_id"],)).fetchone()
    if not nom:
        raise HTTPException(409, {"error": "nominee_removed"})
    code = gen_family_code()
    hrs = cooling_hours()                                    # fix5: cooling-off before the code works
    start = _iso(timedelta(hours=hrs)) if hrs > 0 else None
    with conn.transaction():
        if conn.execute("UPDATE access_requests SET status='confirmed', confirmed_by=?, confirmed_at=?, confirm_note=? "
                        "WHERE id=? AND status='pending'", (cw["id"], _iso(), note[:500], rid)).rowcount != 1:
            raise HTTPException(409, {"error": "not_pending"})
        exp = _iso(timedelta(hours=hrs, days=FAMILY_DAYS))   # fix5: the 30 days start when the code becomes usable
        conn.insert("INSERT INTO access_codes (request_id, worker_id, nominee_id, code_hash, created_at, expires_at, "
                    "active_from) VALUES (?,?,?,?,?,?,?)",
                    (rid, r["worker_id"], nom["id"], _h(norm_code(code)), _iso(), exp, start))
        identity.audit(conn, "caseworker", cw["id"], r["worker_id"], "family_request_confirmed",
                       f"request {rid}; code valid {FAMILY_DAYS} days"
                       + ("; confirmed by the same caseworker (single-person helpdesk)" if same else ""))
        if start:   # fix5
            identity.audit(conn, "caseworker", cw["id"], r["worker_id"], "family_cooling_started",
                           f"request {rid}; the code cannot be used before {start} ({hrs:g} h cooling-off)")
    if start:       # fix5: tell the worker (WhatsApp if linked; the app shows a banner from the request)
        notify_cooling(conn, db.get_worker(conn, r["worker_id"]), cw.get("org_name") or "", nom["name"], start)
    return {**request_view(conn, rid), "access_code": code, "expires_at": exp, "active_from": start,
            "note": "Give this code to the nominee in person. It is shown only once."
                    + (f" It starts working at {start} (cooling-off)." if start else "")}


def reject_request(conn, cw: dict, rid: int, note: str) -> dict:
    r = conn.execute("SELECT * FROM access_requests WHERE id=?", (rid,)).fetchone()
    if not r or r["org_key"] != identity.org_link_key(cw):
        raise HTTPException(404, "request not found")
    if r["status"] != "pending":
        raise HTTPException(409, {"error": "not_pending", "status": r["status"]})
    with conn.transaction():
        conn.execute("UPDATE access_requests SET status='rejected', closed_at=?, confirm_note=? WHERE id=?",
                     (_iso(), (note or "")[:500], rid))
        identity.audit(conn, "caseworker", cw["id"], r["worker_id"], "family_request_rejected", f"request {rid}")
    return request_view(conn, rid)


def _revoke(conn, worker_id: int, who: str, request_id: Optional[int] = None, nominee_id: Optional[int] = None,
            actor_id: Optional[int] = None) -> int:
    where, params = "worker_id=? AND revoked_at IS NULL", [worker_id]
    if request_id:
        where += " AND request_id=?"
        params.append(request_id)
    if nominee_id:
        where += " AND nominee_id=?"
        params.append(nominee_id)
    n = conn.execute(f"UPDATE access_codes SET revoked_at=?, revoked_by=? WHERE {where}", [_iso(), who] + params).rowcount
    rw, rp = "worker_id=? AND status IN ('pending','confirmed')", [worker_id]
    if request_id:
        rw += " AND id=?"
        rp.append(request_id)
    if nominee_id:
        rw += " AND nominee_id=?"
        rp.append(nominee_id)
    c = conn.execute(f"UPDATE access_requests SET status='cancelled', closed_at=? WHERE {rw}", [_iso()] + rp).rowcount
    if n or c:
        identity.audit(conn, "worker" if who == "worker" else "caseworker", actor_id or (worker_id if who == "worker" else None),
                       worker_id, "family_access_revoked", f"{n} code(s), {c} request(s) by {who}")
    return n + c


def revoke_for_worker(conn, worker_id: int, request_id: Optional[int] = None) -> int:
    with conn.transaction():
        return _revoke(conn, worker_id, "worker", request_id=request_id)


def revoke_for_caseworker(conn, cw: dict, rid: int) -> int:
    r = conn.execute("SELECT * FROM access_requests WHERE id=?", (rid,)).fetchone()
    if not r or r["org_key"] != identity.org_link_key(cw):
        raise HTTPException(404, "request not found")
    with conn.transaction():
        return _revoke(conn, r["worker_id"], "caseworker", request_id=rid, actor_id=cw["id"])


def worker_family_overview(conn, worker_id: int) -> dict:
    reqs = conn.execute("SELECT id FROM access_requests WHERE worker_id=? ORDER BY id DESC", (worker_id,)).fetchall()
    return {"nominees": list_nominees(conn, worker_id), "requests": [request_view(conn, r["id"]) for r in reqs[:10]]}


# ------------------------------------------------------------------ the nominee's read-only session

def resolve_code(conn, code: str, ip_key: str = "") -> dict:
    """Validate a family access code. Returns the live access_codes row + nominee + worker."""
    key = f"fam:{ip_key}"
    secs = identity.lock_remaining(conn, key) if ip_key else 0
    if secs:
        raise HTTPException(429, {"error": "locked", "message": "too many wrong codes", "retry_after": secs})
    c = norm_code(code)
    row = conn.execute("SELECT * FROM access_codes WHERE code_hash=?", (_h(c),)).fetchone() if len(c) == 12 else None
    now = _iso()
    bad = (not row or row["revoked_at"] or row["expires_at"] <= now)
    w = db.get_worker(conn, row["worker_id"]) if row and not bad else None
    if not bad and (not w or w.get("deletion_requested_at") or w.get("hidden")):
        bad = True
    nom = None if bad else conn.execute("SELECT * FROM access_nominees WHERE id=? AND removed_at IS NULL",
                                        (row["nominee_id"],)).fetchone()
    if bad or not nom:
        if ip_key:
            identity.record_failure(conn, key)
        raise HTTPException(403, {"error": "code_invalid", "message": "this code is wrong, expired or stopped"})
    if ip_key:
        identity.clear_failures(conn, key)
    if row.get("active_from") and row["active_from"] > now:     # fix5: cooling-off: right code, too early
        identity.audit(conn, "nominee", nom["id"], w["id"], "family_view_before_start",
                       f"code {row['id']}; starts {row['active_from']}", dedupe_seconds=60)
        raise HTTPException(403, {"error": "access_not_started", "active_from": row["active_from"],
                                  "message": "family access has not started yet (cooling-off)"})
    conn.execute("UPDATE access_codes SET last_used_at=?, uses=uses+1 WHERE id=?", (now, row["id"]))
    identity.audit(conn, "nominee", nom["id"], w["id"], "family_view", f"code {row['id']}", dedupe_seconds=60)
    return {"code": row, "nominee": nom, "worker": w}


def wa_stop_family(conn, wa_id: str, links: list) -> None:
    """fix5: STOP-FAMILY / "रोको" from a linked WhatsApp number: cancel every open family request and code of
    the worker(s) linked to this number (cooling-off or already active). Safe direction only: it never grants."""
    from . import whatsapp
    from .fix5_text import t
    seen = set()
    for l in links:
        wid = l["worker_id"]
        if wid in seen:
            continue
        seen.add(wid)
        lang = l.get("language") or "hi-IN"
        live = conn.execute("SELECT 1 AS x FROM access_codes WHERE worker_id=? AND revoked_at IS NULL", (wid,)).fetchone() \
            or conn.execute("SELECT 1 AS x FROM access_requests WHERE worker_id=? AND status IN ('pending','confirmed')",
                            (wid,)).fetchone()
        if not live:
            whatsapp.send_text(wa_id, t("cool_none", lang))
            continue
        with conn.transaction():
            n = _revoke(conn, wid, "worker")
            identity.audit(conn, "worker", wid, wid, "family_access_stopped_whatsapp", f"{n} item(s) via WhatsApp")
        whatsapp.send_text(wa_id, t("cool_stopped", lang))


# ================================================================== account recovery

def wa_recover(conn, wa_id: str, st: dict, links: list) -> None:
    """RECOVER on WhatsApp: send the one-time set-PIN link (never the PIN). Rate limited; refuses
    accounts in the deletion escrow."""
    from . import whatsapp
    lang = (links[0]["language"] if links else "hi-IN")
    if not links:
        esc = conn.execute("SELECT l.language AS language FROM wa_links l JOIN workers w ON w.id=l.worker_id "
                           "WHERE l.wa_id=? AND l.active=1 AND w.deletion_requested_at IS NOT NULL", (wa_id,)).fetchone()
        if esc:
            whatsapp.send_text(wa_id, at("recover_escrow", esc["language"]))
        else:
            whatsapp.send_text(wa_id, at("recover_none", "hi-IN") + "\n\n" + at("recover_none", "en-IN"))
        return
    pick = None
    if len(links) == 1:
        pick = links[0]
    else:
        pick = next((l for l in links if l["worker_id"] == st.get("who")), None)
        if not pick:
            whatsapp.send_text(wa_id, at("recover_who", lang))
            return
    lang = pick["language"]
    if over_limit(f"recover:wa:{wa_id}", 3) or over_limit(f"recover:w:{pick['worker_id']}", 3):
        whatsapp.send_text(wa_id, at("recover_limited", lang))
        identity.audit(conn, "system", None, pick["worker_id"], "recover_rate_limited", whatsapp.mask(wa_id))
        return
    w = db.get_worker(conn, pick["worker_id"])
    if not w or w.get("deletion_requested_at") or w.get("hidden"):
        whatsapp.send_text(wa_id, at("recover_escrow", lang))
        return
    url = whatsapp.create_setpin_link(conn, w["id"])
    whatsapp.send_text(wa_id, at("recover_link", lang, url=url))
    identity.audit(conn, "worker", w["id"], w["id"], "recover_link_sent", "via whatsapp " + whatsapp.mask(wa_id))


def _linked_any(conn, cw: dict, worker_id: int) -> bool:
    return _link_exists(conn, cw, worker_id)


def issue_reset_code(conn, cw: dict, worker_id: int, checklist: dict, note: str) -> dict:
    """Caseworker recovery: after an in-person ID check, issue a one-time reset code."""
    if not _linked_any(conn, cw, worker_id):
        raise HTTPException(403, "no_consented_link")
    w = db.get_worker(conn, worker_id)
    if not w or w.get("hidden"):
        raise HTTPException(404, "worker not found")
    if w.get("deletion_requested_at"):
        raise HTTPException(409, {"error": "deletion_pending",
                                  "message": "this account is in the 30-day deletion wait: the worker must restore it first"})
    needed = ("photo_id_seen", "face_matches", "details_match")
    if not all(bool((checklist or {}).get(k)) for k in needed):
        raise HTTPException(422, {"error": "checklist_incomplete",
                                  "message": "tick every identity check before issuing a reset code"})
    if over_limit(f"recover:cw:{worker_id}", 3):
        raise HTTPException(429, {"error": "rate_limited", "retry_after": 3600})
    code = f"{secrets.randbelow(10 ** 8):08d}"
    exp = _iso(timedelta(hours=RESET_CODE_HOURS))
    with conn.transaction():
        conn.execute("UPDATE access_reset_codes SET used_at=? WHERE worker_id=? AND used_at IS NULL", (_iso(), worker_id))
        conn.insert("INSERT INTO access_reset_codes (worker_id, caseworker_id, code_hash, checklist, note, created_at, expires_at) "
                    "VALUES (?,?,?,?,?,?,?)", (worker_id, cw["id"], _h(f"{worker_id}:{code}"),
                                               json.dumps({k: bool(checklist.get(k)) for k in needed}),
                                               (note or "")[:300], _iso(), exp))
        identity.audit(conn, "caseworker", cw["id"], worker_id, "reset_code_issued",
                       "identity checked in person: photo ID, face, details; expires in 2 hours")
    return {"reset_code": code, "expires_at": exp, "hisaab_id": w["hisaab_id"]}


def redeem_reset_code(conn, hisaab_id: str, code: str, new_pin: str) -> dict:
    if not identity.valid_pin(new_pin):
        raise HTTPException(422, "PIN must be exactly 4 digits")
    w = identity.worker_by_hisaab_id(conn, hisaab_id)
    if not w or w.get("hidden"):
        identity.hash_pin("0000")
        raise HTTPException(403, {"error": "code_invalid", "message": "wrong or expired code"})
    key = f"rc:{w['id']}"
    secs = identity.lock_remaining(conn, key)
    if secs:
        raise HTTPException(429, {"error": "locked", "message": "too many wrong codes", "retry_after": secs})
    if w.get("deletion_requested_at"):
        raise HTTPException(409, {"error": "deletion_pending", "message": "restore the account first"})
    row = conn.execute("SELECT * FROM access_reset_codes WHERE worker_id=? AND used_at IS NULL ORDER BY id DESC",
                       (w["id"],)).fetchone()
    digits = re.sub(r"\D", "", code or "")
    if not row or row["expires_at"] <= _iso() or row["code_hash"] != _h(f"{w['id']}:{digits}"):
        left = identity.record_failure(conn, key)
        if left <= 0:
            raise HTTPException(429, {"error": "locked", "message": "too many wrong codes",
                                      "retry_after": identity.LOCK_SECONDS})
        raise HTTPException(403, {"error": "code_invalid", "message": "wrong or expired code", "attempts_left": left})
    cr = identity.credentials(conn, w["id"]) or {}
    if cr.get("duress_hash") and identity.check_pin(new_pin, cr["duress_hash"], cr["duress_salt"]):
        raise HTTPException(422, {"error": "pin_in_use", "message": "choose a different PIN"})
    with conn.transaction():
        if conn.execute("UPDATE access_reset_codes SET used_at=? WHERE id=? AND used_at IS NULL",
                        (_iso(), row["id"])).rowcount != 1:
            raise HTTPException(403, {"error": "code_invalid", "message": "wrong or expired code"})
        identity.set_pin(conn, w["id"], new_pin)
        identity.clear_failures(conn, key)
        identity.clear_failures(conn, f"w:{w['id']}")
        identity.revoke_subject(conn, "worker", w["id"])
        conn.execute("UPDATE access_temp_pins SET cleared_at=? WHERE worker_id=? AND cleared_at IS NULL", (_iso(), w["id"]))
        identity.audit(conn, "worker", w["id"], w["id"], "pin_reset_redeemed", f"reset code from caseworker {row['caseworker_id']}")
    cw = identity.caseworker_dict(conn, row["caseworker_id"]) or {}
    notify_worker(conn, w, "notify_reset", org=cw.get("org_name") or "")
    return {"ok": True, "hisaab_id": w["hisaab_id"], "language": w["language"]}


# ================================================================== voice tools (nominee)

def _say(d: dict, lang: str, **v) -> dict:
    return {k: s.format(**v) for k, s in d.items()}


_ADD_ASK = {
    "hi-IN": "{relation} {name} को नॉमिनी बनाऊँ? हाँ बोलिए।", "bn-IN": "{relation} {name}-কে নমিনি করব? হ্যাঁ বলুন।",
    "od-IN": "{relation} {name}ଙ୍କୁ ନମିନି କରିବି? ହଁ କୁହନ୍ତୁ।", "ta-IN": "{relation} {name}-ஐ நாமினியாக்கவா? ஆம் என்று சொல்லுங்கள்.",
    "te-IN": "{relation} {name}ను నామినీగా పెట్టనా? అవును అనండి.", "kn-IN": "{relation} {name} ಅವರನ್ನು ನಾಮಿನಿ ಮಾಡಲೇ? ಹೌದು ಎನ್ನಿ.",
    "ml-IN": "{relation} {name} നെ നോമിനിയാക്കട്ടേ? അതെ എന്ന് പറയൂ.", "en-IN": "Make {name} ({relation}) your nominee? Say yes."}
_ADD_DONE = {
    "hi-IN": "{name} नॉमिनी बन गए। आपके रहते कोई उन्हें पहुँच नहीं देगा।", "bn-IN": "{name} নমিনি হলেন। আপনি থাকতে কেউ তাঁকে প্রবেশ দেবে না।",
    "od-IN": "{name} ନମିନି ହେଲେ। ଆପଣ ଥିବାବେଳେ କେହି ପ୍ରବେଶ ଦେବେ ନାହିଁ।", "ta-IN": "{name} நாமினி ஆனார். நீங்கள் இருக்கும்போது யாரும் அணுகல் தர மாட்டார்கள்.",
    "te-IN": "{name} నామినీ అయ్యారు. మీరు ఉన్నప్పుడు ఎవరూ యాక్సెస్ ఇవ్వరు.", "kn-IN": "{name} ನಾಮಿನಿ ಆದರು. ನೀವು ಇರುವಾಗ ಯಾರೂ ಪ್ರವೇಶ ಕೊಡುವುದಿಲ್ಲ.",
    "ml-IN": "{name} നോമിനിയായി. നിങ്ങൾ ഉള്ളപ്പോൾ ആർക്കും ആക്സസ് ലഭിക്കില്ല.", "en-IN": "{name} is now your nominee. No one gets access while you can speak for yourself."}
_NEED = {
    "hi-IN": "नॉमिनी का नाम और रिश्ता बताइए।", "bn-IN": "নমিনির নাম আর সম্পর্ক বলুন।", "od-IN": "ନମିନିଙ୍କ ନାମ ଓ ସମ୍ପର୍କ କୁହନ୍ତୁ।",
    "ta-IN": "நாமினியின் பெயரையும் உறவையும் சொல்லுங்கள்.", "te-IN": "నామినీ పేరు, బంధం చెప్పండి.", "kn-IN": "ನಾಮಿನಿಯ ಹೆಸರು ಮತ್ತು ಸಂಬಂಧ ಹೇಳಿ.",
    "ml-IN": "നോമിനിയുടെ പേരും ബന്ധവും പറയൂ.", "en-IN": "Tell me the nominee's name and relation."}
_STOP_ASK = {
    "hi-IN": "परिवार की सारी पहुँच रोक दूँ? हाँ बोलिए।", "bn-IN": "পরিবারের সব প্রবেশ বন্ধ করব? হ্যাঁ বলুন।",
    "od-IN": "ପରିବାରର ସବୁ ପ୍ରବେଶ ବନ୍ଦ କରିବି? ହଁ କୁହନ୍ତୁ।", "ta-IN": "குடும்ப அணுகல் அனைத்தையும் நிறுத்தவா? ஆம் என்று சொல்லுங்கள்.",
    "te-IN": "కుటుంబ యాక్సెస్ అంతా ఆపనా? అవును అనండి.", "kn-IN": "ಕುಟುಂಬದ ಎಲ್ಲಾ ಪ್ರವೇಶ ನಿಲ್ಲಿಸಲೇ? ಹೌದು ಎನ್ನಿ.",
    "ml-IN": "കുടുംബ ആക്സസ് മുഴുവൻ നിർത്തട്ടേ? അതെ എന്ന് പറയൂ.", "en-IN": "Stop all family access? Say yes."}
_STOP_DONE = {
    "hi-IN": "परिवार की पहुँच रोक दी गई।", "bn-IN": "পরিবারের প্রবেশ বন্ধ হয়েছে।", "od-IN": "ପରିବାର ପ୍ରବେଶ ବନ୍ଦ ହେଲା।",
    "ta-IN": "குடும்ப அணுகல் நிறுத்தப்பட்டது.", "te-IN": "కుటుంబ యాక్సెస్ ఆపబడింది.", "kn-IN": "ಕುಟುಂಬ ಪ್ರವೇಶ ನಿಲ್ಲಿಸಲಾಯಿತು.",
    "ml-IN": "കുടുംബ ആക്സസ് നിർത്തി.", "en-IN": "Family access has been stopped."}


def _add_preview(conn, worker, args):
    name, rel = (args.get("name") or "").strip(), (args.get("relation") or "").strip()
    if not name or not rel:
        return {"ok": False, "speak": dict(_NEED)}
    phone = args.get("phone")
    if phone or args.get("transcript"):      # fix5: a phone said as words ("nau aath ...") -> 10 digits, read back grouped
        from . import number_words
        phone = number_words.parse_phone(str(phone or "")) or number_words.parse_phone(args.get("transcript") or "") or phone
    speak = _say(_ADD_ASK, "", name=name, relation=rel)
    if phone and str(phone).isdigit() and len(str(phone)) == 10:      # fix5:
        from . import number_words
        speak = {k: f"{v} ({number_words.spoken_phone(phone)})" for k, v in speak.items()}
    return {"ok": True, "speak": speak,
            "data": {"needs_confirmation": True, "pending": {"tool": "add_nominee", "args": {
                "name": name, "relation": rel, "phone": phone}}}}


def _add_commit(conn, worker, args):
    n = add_nominee(conn, worker["id"], args.get("name"), args.get("relation"), args.get("phone"))
    return {"ok": True, "speak": _say(_ADD_DONE, "", name=n["name"]), "ui": {"go": "family"}, "data": {"nominee": n}}


def _stop_preview(conn, worker, args):
    return {"ok": True, "speak": dict(_STOP_ASK),
            "data": {"needs_confirmation": True, "pending": {"tool": "stop_family_access", "args": {}}}}


def _stop_commit(conn, worker, args):
    n = revoke_for_worker(conn, worker["id"])
    return {"ok": True, "speak": dict(_STOP_DONE), "data": {"revoked": n}}


agent_tools.register(agent_tools.Tool(
    name="add_nominee", group="safety",
    description="Add a nominee: a family member who may later get read-only access to the worker's records if "
                "the worker dies, is seriously injured or goes missing. Access is only ever given through a "
                "verified helpdesk process, never automatically. Needs the person's name and relation "
                "(wife, husband, son, daughter, mother, father, brother, sister...). Phone is optional.",
    parameters={"type": "object", "properties": {"name": {"type": "string"}, "relation": {"type": "string"},
                                                  "phone": {"type": "string"}}, "required": ["name", "relation"]},
    handler=_add_preview, commit=_add_commit, confirm=True,
    examples=["मेरी पत्नी सुनीता को नॉमिनी बनाओ", "Meri patni Sunita ko nominee banao", "Add my brother Ravi as nominee",
              "मेरे भाई रवि को नॉमिनी बनाओ"]))
agent_tools.register(agent_tools.Tool(
    name="stop_family_access", group="safety",
    description="Stop all family (nominee) access: revokes every active family access code and cancels open requests.",
    parameters={"type": "object", "properties": {}, "required": []},
    handler=_stop_preview, commit=_stop_commit, confirm=True,
    examples=["परिवार की पहुँच बंद करो", "Stop family access", "Parivar ka access band karo"]))
