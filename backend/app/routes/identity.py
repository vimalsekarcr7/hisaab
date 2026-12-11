"""Identity, consent, safety. Mounted under /api by main.py.

Worker: POST /identity/register, /identity/login, /identity/logout, GET /identity/me,
        consents, settings, duress PIN, delete-request / cancel-deletion, access-log.
Caseworker: POST /identity/caseworker/login, GET /identity/caseworker/me, reset-pin, purge-due.
Public: GET /identity/notice, GET /identity/demo.
"""
import secrets
from typing import Dict, Optional

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

from .. import access, agent_tools, auth, db, identity, usage  # hardening: +usage; access: +access
from ..config import settings
from ..wages import city_info
from .. import languages  # lang: registry + fallback chain

router = APIRouter()


@router.get("/identity/ping")
def ping():
    return {"module": "identity", "ok": True}


# ------------------------------------------------------------------ models

class RegisterIn(BaseModel):
    name: str = Field(min_length=1, max_length=100)
    language: str = "hi-IN"
    city: str = "Bengaluru"
    phone: Optional[str] = None
    pin: str
    over18: bool = False
    consents: Optional[Dict[str, bool]] = None
    notice_version: Optional[str] = None
    method: str = "tap"


class LoginIn(BaseModel):
    hisaab_id: Optional[str] = None
    worker_id: Optional[int] = None
    pin: str


class ConsentIn(BaseModel):
    purpose: Optional[str] = None
    granted: Optional[bool] = None
    consents: Optional[Dict[str, bool]] = None
    method: str = "tap"
    language: Optional[str] = None
    notice_version: Optional[str] = None


class SettingsIn(BaseModel):
    discreet: Optional[bool] = None


class DuressIn(BaseModel):
    pin: str
    duress_pin: Optional[str] = None


class PinIn(BaseModel):
    pin: str


class CancelDeleteIn(BaseModel):
    hisaab_id: str
    pin: str


class CwLoginIn(BaseModel):
    org_code: str
    pin: str
    caseworker_id: Optional[int] = None


class ResetPinIn(BaseModel):
    new_pin: Optional[str] = None


def _locked(secs: int) -> JSONResponse:
    return JSONResponse(status_code=429, content={
        "error": "locked", "message": "too many wrong PINs", "retry_after": secs})


def _bad_pin(left: int) -> JSONResponse:
    if left <= 0:
        return _locked(identity.LOCK_SECONDS)
    return JSONResponse(status_code=401, content={
        "error": "bad_pin", "message": "wrong PIN", "attempts_left": left})


def _worker_payload(conn, w: dict, session: dict, real: Optional[dict] = None) -> dict:
    """Login/register response. `real` is the true worker when `w` is a duress decoy."""
    base = real or w
    cr = identity.credentials(conn, base["id"]) or {}
    pub = identity.public_worker(w)
    pub["hisaab_id"] = base.get("hisaab_id")
    return {"token": session["token"], "expires_at": session["expires_at"], "worker": pub,
            "consents": identity.current_consents(conn, w["id"]),
            "discreet": bool(cr.get("discreet")), "has_duress": bool(cr.get("duress_hash")) or bool(real)}


def _live_worker(conn, worker_id: int) -> dict:
    w = db.get_worker(conn, worker_id)
    if not w or w.get("deletion_requested_at"):
        raise HTTPException(404, "worker not found")
    return w


# ------------------------------------------------------------------ public

@router.get("/identity/notice")
def notice():
    return identity.notice_payload()


@router.get("/identity/demo")
def demo():
    """Demo credentials, only when DEMO_SEED is on (hackathon judges: one tap in)."""
    if not settings.demo_seed:
        return {"available": False}
    with db.get_conn() as conn:
        w = identity.worker_by_hisaab_id(conn, identity.DEMO_HISAAB_ID)
        if not w or w.get("deletion_requested_at"):
            return {"available": False}
        return {"available": True, "hisaab_id": w["hisaab_id"], "name": w["name"],
                "pin": identity.DEMO_PIN, "language": w["language"],
                "caseworker": {"org_code": identity.DEMO_ORG_CODE, "pin": identity.DEMO_CASEWORKER_PIN}}


# ------------------------------------------------------------------ worker auth

@router.post("/identity/register")
def register(body: RegisterIn, request: Request):
    usage.rate_limit(request, "register", None, body.language)  # hardening: public sign-up endpoint
    if not body.over18:
        raise HTTPException(403, "under_age")
    if not identity.valid_pin(body.pin):
        raise HTTPException(422, "PIN must be exactly 4 digits")
    city = city_info(body.city)["name"]
    with db.get_conn() as conn:
        with conn.transaction():
            w = identity.create_worker(conn, body.name.strip(), body.language, city, body.phone, body.pin)
            given = body.consents or {}
            for p in identity.PURPOSES:
                identity.record_consent(conn, w["id"], p, bool(given.get(p, False)), body.language,
                                        body.method, body.notice_version)
            identity.audit(conn, "worker", w["id"], w["id"], "registered", None)
        sess = identity.create_session(conn, "worker", w["id"])
        return _worker_payload(conn, w, sess)


@router.post("/identity/login")
def login(body: LoginIn):
    with db.get_conn() as conn:
        if body.hisaab_id:
            w = identity.worker_by_hisaab_id(conn, body.hisaab_id)
        elif body.worker_id is not None:
            w = db.get_worker(conn, body.worker_id)
        else:
            raise HTTPException(422, "hisaab_id required")
        if not w or w.get("deletion_requested_at") or w.get("hidden"):
            raise HTTPException(404, "worker_not_found")
        cr = identity.credentials(conn, w["id"])
        if not cr:
            raise HTTPException(404, "worker_not_found")
        key = f"w:{w['id']}"
        secs = identity.lock_remaining(conn, key)
        if secs:
            return _locked(secs)
        if identity.check_pin(body.pin, cr["pin_hash"], cr["salt"]):
            identity.clear_failures(conn, key)
            return access.login_payload(conn, w, _worker_payload(conn, w, identity.create_session(conn, "worker", w["id"])))  # access: temp PIN expiry / must_change_pin
        if cr.get("duress_hash") and cr.get("decoy_worker_id") and \
                identity.check_pin(body.pin, cr["duress_hash"], cr["duress_salt"]):
            identity.clear_failures(conn, key)
            decoy = db.get_worker(conn, cr["decoy_worker_id"])
            identity.audit(conn, "system", None, w["id"], "duress_login", "duress PIN used")
            return _worker_payload(conn, decoy, identity.create_session(conn, "worker", decoy["id"]), real=w)
        return _bad_pin(identity.record_failure(conn, key))


@router.post("/identity/logout")
def logout(request: Request):
    tok = auth.bearer_token(request)
    if tok:
        with db.get_conn() as conn:
            identity.revoke_token(conn, tok)
    return {"ok": True}


@router.get("/identity/me")
def me(request: Request):
    p = auth.principal(request)
    if not p or p["kind"] != "worker":
        raise HTTPException(401, "auth_required")
    with db.get_conn() as conn:
        w = db.get_worker(conn, p["id"])
        if not w or w.get("deletion_requested_at"):
            raise HTTPException(401, "auth_required")
        decoy = bool(w.get("hidden"))
        real = None
        if decoy:
            row = conn.execute("SELECT worker_id FROM worker_credentials WHERE decoy_worker_id=?", (w["id"],)).fetchone()
            real = db.get_worker(conn, row["worker_id"]) if row else None
        out = _worker_payload(conn, w, {"token": p["token"], "expires_at": None}, real=real)
        sess = identity.lookup_session(conn, p["token"])
        out["expires_at"] = sess["expires_at"] if sess else None
        out.pop("token")
        return out


# ------------------------------------------------------------------ consent

@router.get("/identity/workers/{worker_id}/consents")
def get_consents(worker_id: int, request: Request):
    auth.require_worker_access(request, worker_id)
    with db.get_conn() as conn:
        _live_worker(conn, worker_id)
        return {"notice_version": identity.NOTICE_VERSION, "consents": identity.current_consents(conn, worker_id),
                "history": identity.consent_history(conn, worker_id)}


@router.post("/identity/workers/{worker_id}/consents")
def set_consents(worker_id: int, body: ConsentIn, request: Request):
    auth.require_worker_self(request, worker_id)
    items = dict(body.consents or {})
    if body.purpose is not None and body.granted is not None:
        items[body.purpose] = body.granted
    if not items or any(p not in identity.PURPOSES for p in items):
        raise HTTPException(422, "unknown or missing consent purpose")
    with db.get_conn() as conn:
        w = _live_worker(conn, worker_id)
        before = identity.current_consents(conn, worker_id)
        with conn.transaction():
            for p, g in items.items():
                if before.get(p) == bool(g):
                    continue  # unchanged: do not add noise to the history
                identity.record_consent(conn, worker_id, p, bool(g), body.language or w["language"],
                                        body.method, body.notice_version)
                identity.audit(conn, "worker", worker_id, worker_id, "consent_change",
                               f"{p}={'on' if g else 'off'} via {body.method}")
        return {"consents": identity.current_consents(conn, worker_id)}


# ------------------------------------------------------------------ settings, duress, deletion

@router.post("/identity/workers/{worker_id}/settings")
def set_settings(worker_id: int, body: SettingsIn, request: Request):
    auth.require_worker_self(request, worker_id)
    with db.get_conn() as conn:
        _live_worker(conn, worker_id)
        if body.discreet is not None and identity.credentials(conn, worker_id):
            conn.execute("UPDATE worker_credentials SET discreet=?, updated_at=? WHERE worker_id=?",
                         (1 if body.discreet else 0, identity.now_iso(), worker_id))
        cr = identity.credentials(conn, worker_id) or {}
        return {"discreet": bool(cr.get("discreet"))}


def _verify_self_pin(conn, worker_id: int, pin: str):
    """Check a worker's real PIN with lockout. Returns None when ok, else a JSONResponse."""
    cr = identity.credentials(conn, worker_id)
    if not cr:
        raise HTTPException(401, "auth_required")
    key = f"w:{worker_id}"
    secs = identity.lock_remaining(conn, key)
    if secs:
        return _locked(secs)
    if identity.check_pin(pin, cr["pin_hash"], cr["salt"]):
        identity.clear_failures(conn, key)
        return None
    return _bad_pin(identity.record_failure(conn, key))


@router.post("/identity/workers/{worker_id}/duress-pin")
def set_duress(worker_id: int, body: DuressIn, request: Request):
    """Set (or clear, with duress_pin=null) the duress PIN: it opens an empty decoy diary."""
    auth.require_worker_self(request, worker_id)
    with db.get_conn() as conn:
        w = _live_worker(conn, worker_id)
        bad = _verify_self_pin(conn, worker_id, body.pin)
        if bad:
            return bad
        cr = identity.credentials(conn, worker_id)
        if body.duress_pin is None:
            conn.execute("UPDATE worker_credentials SET duress_hash=NULL, duress_salt=NULL WHERE worker_id=?",
                         (worker_id,))
            return {"ok": True, "has_duress": False}
        if not identity.valid_pin(body.duress_pin) or body.duress_pin == body.pin:
            raise HTTPException(422, "duress PIN must be 4 digits and different from your PIN")
        decoy_id = cr.get("decoy_worker_id")
        if not decoy_id:
            decoy_id = conn.insert("INSERT INTO workers (name, language, city, phone, created_at, hidden) "
                                   "VALUES (?,?,?,?,?,1)", (w["name"], w["language"], w["city"], None,
                                                            identity.now_iso()))
        h, s = identity.hash_pin(body.duress_pin)
        conn.execute("UPDATE worker_credentials SET duress_hash=?, duress_salt=?, decoy_worker_id=?, updated_at=? "
                     "WHERE worker_id=?", (h, s, decoy_id, identity.now_iso(), worker_id))
        return {"ok": True, "has_duress": True}


@router.post("/identity/workers/{worker_id}/delete-request")
def delete_request(worker_id: int, body: PinIn, request: Request):
    """Hide the account now; the server keeps it for 30 days (escrow) before purge."""
    auth.require_worker_self(request, worker_id)
    with db.get_conn() as conn:
        w = _live_worker(conn, worker_id)
        if w.get("hidden"):  # a duress/decoy session: look successful, change nothing
            return {"ok": True, "escrow_days": identity.ESCROW_DAYS}
        bad = _verify_self_pin(conn, worker_id, body.pin)
        if bad:
            return bad
        with conn.transaction():
            identity.request_deletion(conn, worker_id)
            identity.audit(conn, "worker", worker_id, worker_id, "deletion_requested",
                           f"escrow {identity.ESCROW_DAYS} days")
        return {"ok": True, "escrow_days": identity.ESCROW_DAYS}


@router.post("/identity/cancel-deletion")
def cancel_deletion(body: CancelDeleteIn):
    with db.get_conn() as conn:
        w = identity.worker_by_hisaab_id(conn, body.hisaab_id)
        if not w or not w.get("deletion_requested_at"):
            raise HTTPException(404, "worker_not_found")
        cr = identity.credentials(conn, w["id"])
        key = f"w:{w['id']}"
        secs = identity.lock_remaining(conn, key)
        if secs:
            return _locked(secs)
        if not cr or not identity.check_pin(body.pin, cr["pin_hash"], cr["salt"]):
            return _bad_pin(identity.record_failure(conn, key))
        identity.clear_failures(conn, key)
        identity.cancel_deletion(conn, w["id"])
        identity.audit(conn, "worker", w["id"], w["id"], "deletion_cancelled", None)
        return _worker_payload(conn, db.get_worker(conn, w["id"]), identity.create_session(conn, "worker", w["id"]))


@router.get("/identity/workers/{worker_id}/access-log")
def access_log(worker_id: int, request: Request):
    """Who viewed or exported my record."""
    auth.require_worker_self(request, worker_id)
    with db.get_conn() as conn:
        _live_worker(conn, worker_id)
        return {"entries": identity.access_log(conn, worker_id)}


# ------------------------------------------------------------------ caseworker

@router.post("/identity/caseworker/login")
def caseworker_login(body: CwLoginIn):
    with db.get_conn() as conn:
        code = body.org_code.strip().upper()
        org = conn.execute("SELECT * FROM orgs WHERE code=?", (code,)).fetchone()
        key = f"o:{code}"
        secs = identity.lock_remaining(conn, key)
        if secs:
            return _locked(secs)
        match = None
        if org:
            rows = conn.execute("SELECT * FROM caseworkers WHERE org_id=? ORDER BY id", (org["id"],)).fetchall()
            for r in rows:
                if body.caseworker_id is not None and r["id"] != body.caseworker_id:
                    continue
                if identity.check_pin(body.pin, r["pin_hash"], r["salt"]):
                    match = r
                    break
        else:  # keep timing/attempt accounting similar for unknown codes
            identity.hash_pin(body.pin if identity.valid_pin(body.pin) else "0000")
        if not match:
            return _bad_pin(identity.record_failure(conn, key))
        identity.clear_failures(conn, key)
        sess = identity.create_session(conn, "caseworker", match["id"])
        identity.audit(conn, "caseworker", match["id"], None, "caseworker_login", None)
        return {"token": sess["token"], "expires_at": sess["expires_at"],
                "caseworker": identity.caseworker_dict(conn, match["id"])}


@router.get("/identity/caseworker/me")
def caseworker_me(request: Request):
    return auth.require_caseworker(request)


@router.get("/identity/caseworker/alerts")
def caseworker_alerts(request: Request):
    """Silent duress flags for workers linked to this caseworker's org."""
    cw = auth.require_caseworker(request)
    with db.get_conn() as conn:
        out = []
        for wid in identity.linked_worker_ids(conn, cw):
            w = db.get_worker(conn, wid)
            for r in conn.execute("SELECT at FROM audit_log WHERE worker_id=? AND action='duress_login' "
                                  "ORDER BY id DESC", (wid,)).fetchall()[:5]:
                out.append({"worker_id": wid, "hisaab_id": w.get("hisaab_id"), "name": w["name"], "at": r["at"],
                            "kind": "duress"})
        return {"alerts": sorted(out, key=lambda a: a["at"], reverse=True)}


@router.post("/identity/workers/{worker_id}/reset-pin")
def reset_pin(worker_id: int, request: Request, body: Optional[ResetPinIn] = None):
    """Caseworker-only recovery (lost SIM, forgot PIN) for a worker linked to the caseworker's org."""
    cw = auth.require_caseworker(request)
    new_pin = body.new_pin if body and body.new_pin else None
    if new_pin is not None and not identity.valid_pin(new_pin):
        raise HTTPException(422, "PIN must be exactly 4 digits")
    with db.get_conn() as conn:
        if not identity.caseworker_can_access(conn, cw, worker_id):
            raise HTTPException(403, "no_consented_link")
        if not new_pin:
            new_pin = f"{secrets.randbelow(10000):04d}"
        with conn.transaction():
            identity.set_pin(conn, worker_id, new_pin)
            identity.clear_failures(conn, f"w:{worker_id}")
            identity.revoke_subject(conn, "worker", worker_id)
            identity.audit(conn, "caseworker", cw["id"], worker_id, "pin_reset", f"org {cw['org']}")
        return {"ok": True, "temporary_pin": new_pin}


@router.post("/identity/purge-due")
def purge_due(request: Request):
    """Permanently erase accounts whose 30-day deletion escrow has elapsed (admin caseworker)."""
    cw = auth.require_caseworker(request)
    if not cw.get("is_admin"):
        raise HTTPException(403, "admin_only")
    with db.get_conn() as conn:
        purged = identity.purge_due(conn)
        return {"purged": purged, "count": len(purged)}


# ------------------------------------------------------------------ voice tools

_LOCKED = {"hi-IN": "ऐप लॉक हो गया है।", "bn-IN": "অ্যাপ লক হয়েছে।", "od-IN": "ଆପ୍ ଲକ୍ ହୋଇଗଲା।",
           "ta-IN": "ஆப் பூட்டப்பட்டது.", "te-IN": "యాప్ లాక్ అయింది.", "kn-IN": "ಆ್ಯಪ್ ಲಾಕ್ ಆಯಿತು.",
           "ml-IN": "ആപ്പ് ലോക്ക് ചെയ്തു.", "en-IN": "The app is locked."}
_DISCREET_ASK = {
    True: {"hi-IN": "गुप्त मोड चालू करूँ? ऐप का नाम नोट्स दिखेगा और हर बार पिन माँगेगा। हाँ बोलिए।",
           "bn-IN": "গোপন মোড চালু করব? অ্যাপের নাম নোটস দেখাবে এবং প্রতিবার পিন চাইবে। হ্যাঁ বলুন।",
           "od-IN": "ଗୁପ୍ତ ମୋଡ୍ ଚାଲୁ କରିବି? ଆପ୍ ନାମ ନୋଟ୍ସ ଦେଖାଯିବ ଓ ପିନ୍ ମାଗିବ। ହଁ କୁହନ୍ତୁ।",
           "ta-IN": "ரகசிய முறையை இயக்கவா? ஆப் பெயர் குறிப்புகள் என்று காட்டி, பின் கேட்கும். ஆம் என்று சொல்லுங்கள்.",
           "te-IN": "రహస్య మోడ్ ఆన్ చేయనా? యాప్ పేరు నోట్స్ అని కనిపించి, పిన్ అడుగుతుంది. అవును అనండి.",
           "kn-IN": "ರಹಸ್ಯ ಮೋಡ್ ಆನ್ ಮಾಡಲೇ? ಆ್ಯಪ್ ಹೆಸರು ನೋಟ್ಸ್ ಎಂದು ತೋರಿಸಿ ಪಿನ್ ಕೇಳುತ್ತದೆ. ಹೌದು ಎನ್ನಿ.",
           "ml-IN": "രഹസ്യ മോഡ് ഓണാക്കട്ടേ? ആപ്പ് പേര് നോട്ട്സ് എന്ന് കാണിക്കുകയും പിൻ ചോദിക്കുകയും ചെയ്യും. അതെ എന്ന് പറയൂ.",
           "en-IN": "Turn on discreet mode? The app will look like Notes and ask for your PIN. Say yes."},
    False: {"hi-IN": "गुप्त मोड बंद करूँ? हाँ बोलिए।", "bn-IN": "গোপন মোড বন্ধ করব? হ্যাঁ বলুন।",
            "od-IN": "ଗୁପ୍ତ ମୋଡ୍ ବନ୍ଦ କରିବି? ହଁ କୁହନ୍ତୁ।", "ta-IN": "ரகசிய முறையை நிறுத்தவா? ஆம் என்று சொல்லுங்கள்.",
            "te-IN": "రహస్య మోడ్ ఆఫ్ చేయనా? అవును అనండి.", "kn-IN": "ರಹಸ್ಯ ಮೋಡ್ ಆಫ್ ಮಾಡಲೇ? ಹೌದು ಎನ್ನಿ.",
            "ml-IN": "രഹസ്യ മോഡ് ഓഫാക്കട്ടേ? അതെ എന്ന് പറയൂ.", "en-IN": "Turn off discreet mode? Say yes."},
}
_DISCREET_DONE = {
    True: {"hi-IN": "गुप्त मोड चालू है।", "bn-IN": "গোপন মোড চালু আছে।", "od-IN": "ଗୁପ୍ତ ମୋଡ୍ ଚାଲୁ ଅଛି।",
           "ta-IN": "ரகசிய முறை இயங்குகிறது.", "te-IN": "రహస్య మోడ్ ఆన్‌లో ఉంది.", "kn-IN": "ರಹಸ್ಯ ಮೋಡ್ ಆನ್ ಆಗಿದೆ.",
           "ml-IN": "രഹസ്യ മോഡ് ഓണാണ്.", "en-IN": "Discreet mode is on."},
    False: {"hi-IN": "गुप्त मोड बंद है।", "bn-IN": "গোপন মোড বন্ধ আছে।", "od-IN": "ଗୁପ୍ତ ମୋଡ୍ ବନ୍ଦ ଅଛି।",
            "ta-IN": "ரகசிய முறை நிறுத்தப்பட்டது.", "te-IN": "రహస్య మోడ్ ఆఫ్‌లో ఉంది.", "kn-IN": "ರಹಸ್ಯ ಮೋಡ್ ಆಫ್ ಆಗಿದೆ.",
            "ml-IN": "രഹസ്യ മോഡ് ഓഫാണ്.", "en-IN": "Discreet mode is off."},
}
_NO_VIEWS = {"hi-IN": "आपका रिकॉर्ड अब तक किसी ने नहीं देखा।", "bn-IN": "আপনার রেকর্ড এখনও কেউ দেখেনি।",
             "od-IN": "ଆପଣଙ୍କ ରେକର୍ଡ ଏପର୍ଯ୍ୟନ୍ତ କେହି ଦେଖିନାହାନ୍ତି।", "ta-IN": "உங்கள் பதிவை இதுவரை யாரும் பார்க்கவில்லை.",
             "te-IN": "మీ రికార్డును ఇప్పటివరకు ఎవరూ చూడలేదు.", "kn-IN": "ನಿಮ್ಮ ದಾಖಲೆಯನ್ನು ಇದುವರೆಗೆ ಯಾರೂ ನೋಡಿಲ್ಲ.",
             "ml-IN": "നിങ്ങളുടെ രേഖ ഇതുവരെ ആരും കണ്ടിട്ടില്ല.", "en-IN": "No one has viewed your record so far."}
_VIEWED = {"hi-IN": "आपका रिकॉर्ड {n} बार देखा गया। आखिरी बार {who} ने, {when}।",
           "bn-IN": "আপনার রেকর্ড {n} বার দেখা হয়েছে। শেষবার {who}, {when}।",
           "od-IN": "ଆପଣଙ୍କ ରେକର୍ଡ {n} ଥର ଦେଖାଯାଇଛି। ଶେଷଥର {who}, {when}।",
           "ta-IN": "உங்கள் பதிவு {n} முறை பார்க்கப்பட்டது. கடைசியாக {who}, {when}.",
           "te-IN": "మీ రికార్డు {n} సార్లు చూడబడింది. చివరిసారి {who}, {when}.",
           "kn-IN": "ನಿಮ್ಮ ದಾಖಲೆಯನ್ನು {n} ಬಾರಿ ನೋಡಲಾಗಿದೆ. ಕೊನೆಯದಾಗಿ {who}, {when}.",
           "ml-IN": "നിങ്ങളുടെ രേഖ {n} തവണ കണ്ടു. അവസാനം {who}, {when}.",
           "en-IN": "Your record was viewed {n} times. Last by {who}, {when}."}


def _tool_lock(conn, worker, args):
    return {"ok": True, "speak": dict(_LOCKED), "ui": {"identity": "lock"}}


def _tool_explain(conn, worker, args):
    lang = args.get("language") or worker["language"]
    return {"ok": True, "speak": {lang: identity.notice_text(lang)}, "ui": {"go": "privacy"},
            "data": {"notice_version": identity.NOTICE_VERSION}}


def _discreet_preview(conn, worker, args):
    on = bool(args.get("on", True))
    return {"ok": True, "speak": dict(_DISCREET_ASK[on]),
            "data": {"needs_confirmation": True, "pending": {"tool": "toggle_discreet_mode", "args": {"on": on}}}}


def _discreet_commit(conn, worker, args):
    on = bool(args.get("on", True))
    if identity.credentials(conn, worker["id"]):
        conn.execute("UPDATE worker_credentials SET discreet=?, updated_at=? WHERE worker_id=?",
                     (1 if on else 0, identity.now_iso(), worker["id"]))
    return {"ok": True, "speak": dict(_DISCREET_DONE[on]), "ui": {"identity": "discreet", "on": on},
            "data": {"discreet": on}}


def _tool_who_viewed(conn, worker, args):
    lang = worker["language"]
    rows = [r for r in identity.access_log(conn, worker["id"]) if r["actor_type"] == "caseworker"
            and r["action"] in ("view", "export")]
    if not rows:
        return {"ok": True, "speak": dict(_NO_VIEWS), "data": {"views": 0}}
    last = rows[0]
    who = f"{last['actor_name'] or '?'} ({last['org_name'] or '?'})"
    tpl = languages.pick(_VIEWED, lang, _VIEWED["en-IN"])  # lang:
    return {"ok": True, "speak": {lang: tpl.format(n=len(rows), who=who, when=last["at"][:10])},
            "data": {"views": len(rows), "last": last}}


agent_tools.register(agent_tools.Tool(
    name="lock_app", description="Lock the app now so the PIN is needed to open it again. "
    "Use for 'lock', 'band karo', 'someone is coming'.",
    parameters={"type": "object", "properties": {}, "required": []}, handler=_tool_lock,
    examples=["App lock karo", "ऐप लॉक करो", "lock the app"]))
agent_tools.register(agent_tools.Tool(
    name="explain_privacy", description="Read out the privacy notice: what is recorded, why, who can "
    "see it and how to withdraw consent.",
    parameters={"type": "object", "properties": {"language": {"type": "string"}}, "required": []},
    handler=_tool_explain, examples=["Meri privacy kya hai?", "मेरा डेटा कौन देख सकता है?", "explain privacy"]))
agent_tools.register(agent_tools.Tool(
    name="toggle_discreet_mode", description="Turn discreet mode on or off. Discreet mode makes the app "
    "look like a Notes app, hides amounts and asks for the PIN each time.",
    parameters={"type": "object", "properties": {"on": {"type": "boolean"}}, "required": ["on"]},
    handler=_discreet_preview, commit=_discreet_commit, confirm=True,
    examples=["Gupt mode chalu karo", "गुप्त मोड चालू करो", "turn on discreet mode"]))
agent_tools.register(agent_tools.Tool(
    name="who_viewed_my_record", description="Tell the worker who (which caseworker) viewed or "
    "exported their record, and when.",
    parameters={"type": "object", "properties": {}, "required": []}, handler=_tool_who_viewed,
    examples=["Mera record kisne dekha?", "मेरा रिकॉर्ड किसने देखा?", "who viewed my record"]))
