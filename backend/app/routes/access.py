"""access: HTTP for assisted onboarding, nominee / family access and account recovery.
Mounted under /api by routes/__init__.py. Logic is in app/access.py.

Caseworker (Bearer caseworker token): onboard, card, family requests, recovery codes.
Worker (Bearer worker token): status, change PIN, nominees, revoke family access.
Public (rate limited): recovery redeem; family view with the nominee's code in `X-Family-Code`.
"""
from typing import Dict, Optional

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import HTMLResponse, Response
from pydantic import BaseModel, Field

from .. import access, auth, casework, complaint, db, evidence as ev, hooks, identity, ledger, usage, wages

router = APIRouter()


@router.get("/access/ping")
def ping():
    return {"module": "access", "ok": True}


def _cw(request: Request) -> dict:
    return auth.require_caseworker(request)


def _worker(conn, worker_id: int) -> dict:
    w = db.get_worker(conn, worker_id)
    if not w or w.get("deletion_requested_at"):
        raise HTTPException(404, "worker not found")
    return w


def _linked_worker(conn, cw: dict, worker_id: int) -> dict:
    if not identity.caseworker_can_access(conn, cw, worker_id):
        raise HTTPException(403, "no_consented_link")
    return _worker(conn, worker_id)


# ------------------------------------------------------------------ 1. assisted onboarding

class OnboardIn(BaseModel):
    name: str = Field(min_length=1, max_length=100)
    language: str = "hi-IN"
    home_state: Optional[str] = None
    home_district: Optional[str] = None
    city: Optional[str] = None
    phone: Optional[str] = None
    helpdesk_phone: Optional[str] = None
    over18: bool = False
    worker_present: bool = False
    notice_read_aloud: bool = False
    consents: Optional[Dict[str, bool]] = None


@router.post("/access/onboard")
def onboard(body: OnboardIn, request: Request):
    cw = _cw(request)
    if body.language not in ("hi-IN", "bn-IN", "od-IN", "ta-IN", "te-IN", "kn-IN", "ml-IN", "en-IN"):
        raise HTTPException(422, "unsupported language")
    usage.rate_limit(request, "register", None, body.language)
    with db.get_conn() as conn:
        return access.onboard(conn, cw, body.model_dump())


@router.get("/access/onboarded")
def onboarded(request: Request):
    cw = _cw(request)
    with db.get_conn() as conn:
        return {"items": access.recent_onboardings(conn, cw)}


@router.get("/access/card/{worker_id}", response_class=HTMLResponse)
def card(worker_id: int, request: Request, size: str = "a6", lang: Optional[str] = None):
    """Printable ID card (A6, or credit-card size with ?size=card). The QR holds the login link only."""
    cw = _cw(request)
    with db.get_conn() as conn:
        w = _linked_worker(conn, cw, worker_id)
        identity.audit(conn, "caseworker", cw["id"], worker_id, "id_card_printed", size, dedupe_seconds=60)
        base = str(request.base_url).rstrip("/")
        return HTMLResponse(access.card_html(conn, cw, w, size, lang, base))


# ------------------------------------------------------------------ worker: temp PIN, nominees, revoke

class ChangePinIn(BaseModel):
    current_pin: str
    new_pin: str


@router.get("/access/status")
def status(request: Request):
    """Does this worker still have to change a temporary PIN?"""
    p = auth.principal(request)
    if not p or p["kind"] != "worker":
        raise HTTPException(401, "auth_required")
    with db.get_conn() as conn:
        st = access.temp_status(conn, p["id"])
    return {"must_change_pin": bool(st), "expired": bool(st and st["expired"]),
            "expires_at": st["expires_at"] if st else None}


@router.post("/access/change-pin")
def change_pin(body: ChangePinIn, request: Request):
    p = auth.principal(request)
    if not p or p["kind"] != "worker":
        raise HTTPException(401, "auth_required")
    with db.get_conn() as conn:
        w = db.get_worker(conn, p["id"])
        if not w or w.get("deletion_requested_at"):
            raise HTTPException(401, "auth_required")
        if w.get("hidden"):                       # a duress / decoy session: look successful, change nothing
            return {"ok": True}
        access.change_pin(conn, p["id"], body.current_pin, body.new_pin)
    return {"ok": True}


class NomineeIn(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    relation: str = Field(min_length=1, max_length=40)
    phone: Optional[str] = None


class RevokeIn(BaseModel):
    request_id: Optional[int] = None


@router.get("/access/workers/{worker_id}/family")
def family_overview(worker_id: int, request: Request):
    auth.require_worker_self(request, worker_id)
    with db.get_conn() as conn:
        _worker(conn, worker_id)
        return access.worker_family_overview(conn, worker_id)


@router.post("/access/workers/{worker_id}/nominees")
def add_nominee(worker_id: int, body: NomineeIn, request: Request):
    auth.require_worker_self(request, worker_id)
    with db.get_conn() as conn:
        w = _worker(conn, worker_id)
        if w.get("hidden"):                       # decoy session: accept silently, store nothing
            return {"id": 0, "name": body.name, "relation": body.relation, "phone": body.phone}
        return access.add_nominee(conn, worker_id, body.name, body.relation, body.phone)


@router.post("/access/workers/{worker_id}/nominees/{nominee_id}/remove")
def remove_nominee(worker_id: int, nominee_id: int, request: Request):
    auth.require_worker_self(request, worker_id)
    with db.get_conn() as conn:
        _worker(conn, worker_id)
        access.remove_nominee(conn, worker_id, nominee_id)
    return {"ok": True}


@router.post("/access/workers/{worker_id}/family/revoke")
def revoke_family(worker_id: int, request: Request, body: Optional[RevokeIn] = None):
    """A living worker stops all family access (or one request) at any time."""
    auth.require_worker_self(request, worker_id)
    with db.get_conn() as conn:
        _worker(conn, worker_id)
        n = access.revoke_for_worker(conn, worker_id, body.request_id if body else None)
    return {"ok": True, "revoked": n}


# ------------------------------------------------------------------ 2. family access: caseworker steps

class FamilyRequestIn(BaseModel):
    worker_id: int
    nominee_id: int
    reason: str
    proof_notes: str
    nominee_id_seen: bool = False


class ConfirmIn(BaseModel):
    confirm_note: str = ""
    proof_rechecked: bool = False


class RejectIn(BaseModel):
    note: str = ""


@router.get("/access/workers/{worker_id}/nominees")
def cw_nominees(worker_id: int, request: Request):
    """Caseworker: the nominees of a linked worker (to open a family access request)."""
    cw = _cw(request)
    with db.get_conn() as conn:
        _linked_worker(conn, cw, worker_id)
        return {"nominees": access.list_nominees(conn, worker_id)}


@router.get("/access/family/requests")
def family_requests(request: Request):
    cw = _cw(request)
    with db.get_conn() as conn:
        return {"items": access.list_requests(conn, cw), "me": cw["id"]}


@router.post("/access/family/requests")
def family_open(body: FamilyRequestIn, request: Request):
    cw = _cw(request)
    with db.get_conn() as conn:
        return access.open_request(conn, cw, body.model_dump())


@router.post("/access/family/requests/{rid}/confirm")
def family_confirm(rid: int, body: ConfirmIn, request: Request):
    cw = _cw(request)
    with db.get_conn() as conn:
        return access.confirm_request(conn, cw, rid, body.model_dump())


@router.post("/access/family/requests/{rid}/reject")
def family_reject(rid: int, body: RejectIn, request: Request):
    cw = _cw(request)
    with db.get_conn() as conn:
        return access.reject_request(conn, cw, rid, body.note)


@router.post("/access/family/requests/{rid}/revoke")
def family_cw_revoke(rid: int, request: Request):
    cw = _cw(request)
    with db.get_conn() as conn:
        return {"ok": True, "revoked": access.revoke_for_caseworker(conn, cw, rid)}


# ------------------------------------------------------------------ 2b. the nominee's read-only view

def _family(request: Request) -> dict:
    code = request.headers.get("x-family-code") or ""
    usage.rate_limit(request, "access", None, "hi-IN")
    ip = usage._ip_key(usage.client_ip(request))
    with db.get_conn() as conn:
        return access.resolve_code(conn, code, ip)


def _public_entry(e: dict) -> dict:
    out = dict(e)
    for k in ("latitude", "longitude"):     # never hand out the worker's GPS positions
        out.pop(k, None)
    return out


@router.get("/access/family/view")
def family_view(request: Request):
    """Everything the nominee may see, read only: ledger, evidence list, integrity check."""
    f = _family(request)
    w = f["worker"]
    with db.get_conn() as conn:
        summ = ledger.summary(conn, w)
        rows = [_public_entry(e) for e in ledger.list_entries(conn, w["id"])]
        evid = ev.list_evidence(conn, w["id"], None, False)
        ver = ledger.verify(conn, w["id"])
    return {"read_only": True, "expires_at": f["code"]["expires_at"],
            "nominee": {"name": f["nominee"]["name"], "relation": f["nominee"]["relation"]},
            "worker": {"name": w["name"], "language": w["language"], "city": w["city"], "hisaab_id": w["hisaab_id"]},
            "summary": summ, "entries": rows, "evidence": evid, "verify": ver}


@router.get("/access/family/claim", response_class=HTMLResponse)
def family_claim(request: Request, official_language: Optional[str] = None):
    """The worker's claim document (print to PDF), for the nominee to take to a lawyer / helpdesk."""
    f = _family(request)
    worker = f["worker"]
    with db.get_conn() as conn:
        rows = ledger.list_entries(conn, worker["id"], newest_first=False)
        summ = ledger.summary(conn, worker)
        ver = ledger.verify(conn, worker["id"])
        official = official_language if official_language in wages.OFFICIAL_LANGUAGES \
            else wages.city_info(worker["city"])["official_language"]
        extra_html = hooks.run_complaint_sections(conn, worker, official)
        ctx = casework.claim_context(conn, worker, rows, summ)
    dates = [e["work_date"] for e in rows]
    start, end = (min(dates), max(dates)) if dates else ("-", "-")
    stmts = complaint.build_statements(worker, summ, start, end, official, ctx["employer"])
    return HTMLResponse(complaint.render(worker, rows, summ, ver, official, stmts, extra_html=extra_html, ctx=ctx))


@router.get("/access/family/evidence/{evidence_id}/file")
def family_evidence_file(evidence_id: int, request: Request):
    f = _family(request)
    wid = f["worker"]["id"]
    with db.get_conn() as conn:
        row = ev.get_with_data(conn, wid, evidence_id)
        ev.custody(conn, evidence_id, "viewed", f"nominee:{f['nominee']['id']}")
    mime = (row["mime"] or "").split(";")[0].strip().lower()
    safe = mime if (mime.startswith("audio/") or mime in ev.PHOTO_MIMES) else "application/octet-stream"
    headers = {"X-Content-Type-Options": "nosniff", "Content-Security-Policy": "sandbox; default-src 'none'",
               "Cache-Control": "private, no-store", "X-Evidence-SHA256": row["sha256"],
               "Content-Disposition": f'inline; filename="evidence-{evidence_id}"'}
    return Response(content=row["data"], media_type=safe, headers=headers)


# ------------------------------------------------------------------ 3. recovery

class IssueResetIn(BaseModel):
    worker_id: int
    photo_id_seen: bool = False
    face_matches: bool = False
    details_match: bool = False
    note: str = ""


class RedeemIn(BaseModel):
    hisaab_id: str
    code: str
    new_pin: str


@router.post("/access/recovery/issue")
def recovery_issue(body: IssueResetIn, request: Request):
    """Caseworker, after checking the worker's identity in person: a one-time reset code."""
    cw = _cw(request)
    with db.get_conn() as conn:
        return access.issue_reset_code(conn, cw, body.worker_id, body.model_dump(), body.note)


@router.post("/access/recovery/redeem")
def recovery_redeem(body: RedeemIn, request: Request):
    """Worker sets a new PIN with the code the caseworker gave them. Public, rate limited, lockout protected."""
    usage.rate_limit(request, "access", None, "hi-IN")
    with db.get_conn() as conn:
        return access.redeem_reset_code(conn, body.hisaab_id, body.code, body.new_pin)
