"""home: HTTP for the monthly family summary, the full-record export and callback requests.
Mounted under /api by routes/__init__.py. Logic: app/home.py, app/home_export.py. Doc: docs/dev/HOME.md.

Worker (Bearer worker token, the worker herself):
  GET  /workers/{id}/home/family                 consent, contact, nominees, history, bot status
  POST /workers/{id}/home/family/consent         {granted}
  POST /workers/{id}/home/family/contact         {nominee_id} or {name, relation, phone}, include_contractor
  POST /workers/{id}/home/family/remove
  GET  /workers/{id}/home/family/preview?month=  the message + wa.me link (403 until consent)
  POST /workers/{id}/home/family/share           record "sent from my WhatsApp", returns the wa.me link
  POST /workers/{id}/home/family/bot-code        FAMILY_SUMMARY_BOT only: one-time code for the family number
  POST /workers/{id}/home/family/bot-send        FAMILY_SUMMARY_BOT only
  POST /workers/{id}/home/family/bot-unlink
  GET  /workers/{id}/home/export                 the record page (owner, or a linked caseworker with consent)
  POST /workers/{id}/home/export/link            short-lived link for the system browser (no header needed)
  GET  /home/export/view/{token}                 public, signed, 10 minutes
  GET/POST /workers/{id}/home/callback           status + guidance / request a call back
  POST /workers/{id}/home/callback/{cid}/cancel
Caseworker (Bearer caseworker token):
  GET  /casework/callbacks?status=open|all       the helpdesk's queue with a prepared case summary
  POST /casework/callbacks/{id}/mark             {result: called|no_answer, note}
"""
from typing import Optional

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import HTMLResponse
from pydantic import BaseModel, Field

from .. import auth, db, home, home_export, identity, whatsapp

router = APIRouter()
EXPORT_TTL = 600


@router.get("/home/ping")
def ping():
    return {"module": "home", "ok": True, "family_bot": home.bot_flag()}


def _worker(conn, worker_id: int) -> dict:
    w = db.get_worker(conn, worker_id)
    if not w or w.get("deletion_requested_at"):
        raise HTTPException(404, "worker not found")
    return w


def _decoy(w: dict) -> bool:
    return bool(w.get("hidden"))      # a duress session: look successful, store nothing


# ------------------------------------------------------------------ family summary

class ConsentIn(BaseModel):
    granted: bool
    language: Optional[str] = None
    method: str = "tap"


class ContactIn(BaseModel):
    nominee_id: Optional[int] = None
    name: Optional[str] = Field(default=None, max_length=80)
    relation: Optional[str] = Field(default=None, max_length=40)
    phone: Optional[str] = None
    include_contractor: Optional[bool] = None


class MonthIn(BaseModel):
    month: Optional[str] = None
    language: Optional[str] = None


@router.get("/workers/{worker_id}/home/family")
def family(worker_id: int, request: Request):
    auth.require_worker_self(request, worker_id)
    with db.get_conn() as conn:
        w = _worker(conn, worker_id)
        if _decoy(w):
            return {"consent": False, "contact": None, "nominees": [], "history": [], "due_month": None,
                    "bot": {"enabled": False, "linked": False, "numbers": []}, "month": home.month_key(home.ist_now().date()),
                    "language": w["language"]}
        return home.overview(conn, w)


@router.post("/workers/{worker_id}/home/family/consent")
def family_consent(worker_id: int, body: ConsentIn, request: Request):
    auth.require_worker_self(request, worker_id)
    with db.get_conn() as conn:
        w = _worker(conn, worker_id)
        if _decoy(w):
            return {"consent": bool(body.granted)}
        return {"consent": home.set_consent(conn, w, body.granted, body.language, body.method)}


@router.post("/workers/{worker_id}/home/family/contact")
def family_contact(worker_id: int, body: ContactIn, request: Request):
    auth.require_worker_self(request, worker_id)
    with db.get_conn() as conn:
        w = _worker(conn, worker_id)
        if _decoy(w):
            return {"contact": {"name": body.name or "", "relation": body.relation or ""}}
        return {"contact": home.set_contact(conn, w, body.nominee_id, body.name, body.relation, body.phone,
                                            body.include_contractor)}


@router.post("/workers/{worker_id}/home/family/remove")
def family_remove(worker_id: int, request: Request):
    auth.require_worker_self(request, worker_id)
    with db.get_conn() as conn:
        w = _worker(conn, worker_id)
        if not _decoy(w):
            home.remove_contact(conn, worker_id)
    return {"ok": True}


@router.get("/workers/{worker_id}/home/family/preview")
def family_preview(worker_id: int, request: Request, month: Optional[str] = None, language: Optional[str] = None):
    auth.require_worker_self(request, worker_id)
    with db.get_conn() as conn:
        return home.preview(conn, _worker(conn, worker_id), month, language)


@router.post("/workers/{worker_id}/home/family/share")
def family_share(worker_id: int, body: MonthIn, request: Request):
    auth.require_worker_self(request, worker_id)
    with db.get_conn() as conn:
        return home.share(conn, _worker(conn, worker_id), body.month, body.language)


@router.post("/workers/{worker_id}/home/family/bot-code")
def family_bot_code(worker_id: int, request: Request):
    auth.require_worker_self(request, worker_id)
    with db.get_conn() as conn:
        return home.create_family_code(conn, _worker(conn, worker_id))


@router.post("/workers/{worker_id}/home/family/bot-send")
def family_bot_send(worker_id: int, body: MonthIn, request: Request):
    auth.require_worker_self(request, worker_id)
    with db.get_conn() as conn:
        if not home.bot_enabled():
            raise HTTPException(409, {"error": "bot_disabled", "message": "Sending from Hisaab is not switched on."})
        return home.send_bot(conn, _worker(conn, worker_id), body.month, None, body.language)


@router.post("/workers/{worker_id}/home/family/bot-unlink")
def family_bot_unlink(worker_id: int, request: Request):
    auth.require_worker_self(request, worker_id)
    with db.get_conn() as conn:
        _worker(conn, worker_id)
        return {"unlinked": home.unlink_family_wa(conn, worker_id)}


# ------------------------------------------------------------------ full record export

def _export_html(conn, worker: dict, actor_type: str, actor_id, label: str) -> str:
    html = home_export.render(conn, worker, requested_by=label)
    identity.audit(conn, actor_type, actor_id, worker["id"], "record_export", "full record page")
    return html


_NOSTORE = {"Cache-Control": "no-store", "X-Robots-Tag": "noindex", "Referrer-Policy": "no-referrer"}


@router.get("/workers/{worker_id}/home/export", response_class=HTMLResponse)
def export(worker_id: int, request: Request):
    """Owner, or a caseworker whose helpdesk has the worker's consented link (auth.require_worker_access)."""
    auth.require_worker_access(request, worker_id)
    p = auth.principal(request)
    with db.get_conn() as conn:
        w = _worker(conn, worker_id)
        if p and p["kind"] == "caseworker":
            cw = identity.caseworker_dict(conn, p["id"]) or {}
            html = _export_html(conn, w, "caseworker", p["id"], f"caseworker {cw.get('name', '')} ({cw.get('org_name', '')})")
        else:
            html = _export_html(conn, w, "worker", worker_id, "the worker")
    return HTMLResponse(html, headers=_NOSTORE)


@router.post("/workers/{worker_id}/home/export/link")
def export_link(worker_id: int, request: Request):
    """The WebView cannot send a header to a page opened in the system browser: a signed 10-minute link."""
    auth.require_worker_self(request, worker_id)
    with db.get_conn() as conn:
        _worker(conn, worker_id)
    tok = whatsapp.make_token(worker_id, "home_export", EXPORT_TTL)
    return {"url": f"/api/home/export/view/{tok}", "expires_in": EXPORT_TTL}


@router.get("/home/export/view/{token}", response_class=HTMLResponse)
def export_view(token: str):
    p = whatsapp.read_token(token)
    if not p or p["k"] != "home_export":
        raise HTTPException(403, "link expired or invalid")
    with db.get_conn() as conn:
        w = _worker(conn, p["w"])
        html = _export_html(conn, w, "worker", w["id"], "the worker")
    return HTMLResponse(html, headers=_NOSTORE)


# ------------------------------------------------------------------ callback

class CallbackIn(BaseModel):
    window: str = "now"
    reason: Optional[str] = None
    phone: Optional[str] = None
    org_id: Optional[str] = None


@router.get("/workers/{worker_id}/home/callback")
def callback_status(worker_id: int, request: Request):
    auth.require_worker_self(request, worker_id)
    with db.get_conn() as conn:
        w = _worker(conn, worker_id)
        if _decoy(w):
            return {"linked": False, "orgs": [], "requests": [], "open": None, "discreet": True, "phone": None,
                    "guidance": home.guidance(conn)}
        return home.worker_callbacks(conn, w)


@router.post("/workers/{worker_id}/home/callback")
def callback_create(worker_id: int, body: CallbackIn, request: Request):
    auth.require_worker_self(request, worker_id)
    with db.get_conn() as conn:
        w = _worker(conn, worker_id)
        if _decoy(w):   # decoy session: look successful, send nothing to anyone
            return {"created": True, "linked": True, "notice": home.ht.tx("cb_neutral", w["language"]),
                    "request": {"id": 0, "status": "requested", "window": body.window, "reason": "other"}}
        return home.request_callback(conn, w, body.window, body.reason, body.phone, body.org_id)


@router.post("/workers/{worker_id}/home/callback/{cid}/cancel")
def callback_cancel(worker_id: int, cid: int, request: Request):
    auth.require_worker_self(request, worker_id)
    with db.get_conn() as conn:
        home.cancel_callback(conn, _worker(conn, worker_id), cid)
    return {"ok": True}


class MarkIn(BaseModel):
    result: str
    note: Optional[str] = Field(default=None, max_length=300)


@router.get("/casework/callbacks")
def cw_callbacks(request: Request, status: str = "open"):
    cw = auth.require_caseworker(request)
    with db.get_conn() as conn:
        return {"items": home.queue(conn, cw, "all" if status == "all" else "open")}


@router.post("/casework/callbacks/{cid}/mark")
def cw_mark(cid: int, body: MarkIn, request: Request):
    cw = auth.require_caseworker(request)
    with db.get_conn() as conn:
        return home.mark_callback(conn, cw, cid, body.result, body.note)
