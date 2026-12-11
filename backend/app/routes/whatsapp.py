"""Feature router: WhatsApp channel (Meta Cloud API webhook, link codes, secure views, reminders).

GET  /api/whatsapp/webhook               Meta verification handshake (public)
POST /api/whatsapp/webhook               inbound messages/statuses (public; X-Hub-Signature-256 checked)
GET  /api/whatsapp/status                caseworker: configured?, graph version, linked numbers, last error
POST /api/whatsapp/workers/{id}/link-code  worker: 6-digit code (10 min) to send as "LINK 123456"
GET  /api/whatsapp/workers/{id}/links    worker: which numbers are linked (masked)
POST /api/whatsapp/workers/{id}/unlink   worker: unlink all numbers
GET  /api/whatsapp/view/{token}          signed 24 h read-only HTML (claim, certificate, injury)
POST /api/whatsapp/reminders/run         caseworker admin or X-Reminder-Secret: overdue-wage reminders
"""
import hmac
import logging
import os
from typing import Optional

from fastapi import APIRouter, BackgroundTasks, HTTPException, Query, Request
from fastapi.responses import HTMLResponse, JSONResponse, PlainTextResponse
from starlette.concurrency import run_in_threadpool

from .. import auth, db, identity, whatsapp

log = logging.getLogger("hisaab.whatsapp.route")
router = APIRouter()


@router.get("/whatsapp/ping")
def ping():
    return {"module": "whatsapp", "ok": True, "enabled": whatsapp.enabled()}


# ------------------------------------------------------------------ webhook (public, no bearer header)

@router.get("/whatsapp/webhook")
def verify(hub_mode: Optional[str] = Query(None, alias="hub.mode"),
           hub_verify_token: Optional[str] = Query(None, alias="hub.verify_token"),
           hub_challenge: Optional[str] = Query(None, alias="hub.challenge")):
    expected = whatsapp.verify_token()
    if (hub_mode == "subscribe" and expected and hub_verify_token
            and hmac.compare_digest(hub_verify_token, expected)):
        return PlainTextResponse(hub_challenge or "")
    return PlainTextResponse("forbidden", status_code=403)


@router.post("/whatsapp/webhook")
async def webhook(request: Request, background: BackgroundTasks):
    raw = await request.body()
    if not whatsapp.valid_signature(raw, request.headers.get("x-hub-signature-256")):
        return JSONResponse(status_code=401, content={"error": "bad_signature"})
    try:
        payload = await request.json()
    except ValueError:
        return JSONResponse(status_code=400, content={"error": "bad_json"})
    if not whatsapp.enabled():
        return {"ok": True, "enabled": False}
    msgs, statuses = whatsapp.parse_events(payload)
    background.add_task(whatsapp.note_webhook, statuses)
    for m, name in msgs:                       # answer 200 now; work happens after the response
        background.add_task(whatsapp.process_message, m, name)
    return {"ok": True}


# ------------------------------------------------------------------ status (caseworker)

@router.get("/whatsapp/status")
def status(request: Request):
    auth.require_caseworker(request)
    with db.get_conn() as conn:
        return whatsapp.status(conn)


# ------------------------------------------------------------------ worker: link code

def _self(request: Request, worker_id: int) -> None:
    auth.require_worker_self(request, worker_id)


@router.post("/whatsapp/workers/{worker_id}/link-code")
def link_code(worker_id: int, request: Request):
    _self(request, worker_id)
    with db.get_conn() as conn:
        w = db.get_worker(conn, worker_id)
        if not w or w.get("deletion_requested_at"):
            raise HTTPException(404, "worker not found")
        out = whatsapp.create_link_code(conn, worker_id)
        out.update(enabled=whatsapp.enabled(), bot_number=whatsapp.bot_number() or None,
                   linked=whatsapp.linked_numbers(conn, worker_id))
    if out["bot_number"]:
        out["wa_me"] = f"https://wa.me/{out['bot_number']}?text=LINK%20{out['code']}"
    return out


@router.get("/whatsapp/workers/{worker_id}/links")
def links(worker_id: int, request: Request):
    _self(request, worker_id)
    with db.get_conn() as conn:
        return {"enabled": whatsapp.enabled(), "bot_number": whatsapp.bot_number() or None,
                "linked": whatsapp.linked_numbers(conn, worker_id)}


@router.post("/whatsapp/workers/{worker_id}/unlink")
def unlink(worker_id: int, request: Request):
    _self(request, worker_id)
    with db.get_conn() as conn:
        n = whatsapp.unlink_worker(conn, worker_id)
        identity.audit(conn, "worker", worker_id, worker_id, "whatsapp_unlinked", "from app")
    return {"unlinked": n}


# ------------------------------------------------------------------ secure read-only views

@router.get("/whatsapp/view/{token}", response_class=HTMLResponse)
def view(token: str):
    p = whatsapp.read_token(token)
    if not p:
        raise HTTPException(403, "link expired or invalid")
    with db.get_conn() as conn:
        html = whatsapp.render_view(conn, p["w"], p["k"])
        if html is None:
            raise HTTPException(404, "not available")
        identity.audit(conn, "system", None, p["w"], "wa_view", p["k"], dedupe_seconds=60)
    return HTMLResponse(html, headers={"Cache-Control": "no-store", "X-Robots-Tag": "noindex",
                                       "Referrer-Policy": "no-referrer"})


# ------------------------------------------------------------------ reminders

@router.post("/whatsapp/reminders/run")
async def reminders(request: Request):
    secret = os.environ.get("WHATSAPP_REMINDER_SECRET", "").strip()
    sent = request.headers.get("x-reminder-secret", "")
    if not (secret and sent and hmac.compare_digest(sent, secret)):
        cw = auth.require_caseworker(request)
        if not cw.get("is_admin", True):
            raise HTTPException(403, "admin only")

    def _run():
        with db.get_conn() as conn:
            return whatsapp.run_reminders(conn)
    return await run_in_threadpool(_run)
