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
from pydantic import BaseModel  # polish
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

def _cron_ok(request: Request) -> bool:
    """polish: Vercel Cron sends `Authorization: Bearer $CRON_SECRET`; never true when CRON_SECRET is unset."""
    secret = os.environ.get("CRON_SECRET", "").strip()
    h = request.headers.get("authorization") or ""
    return bool(secret and h[:7].lower() == "bearer " and hmac.compare_digest(h[7:].strip(), secret))


async def _reminders(request: Request, allow_session: bool):
    secret = os.environ.get("WHATSAPP_REMINDER_SECRET", "").strip()
    sent = request.headers.get("x-reminder-secret", "")
    if not (secret and sent and hmac.compare_digest(sent, secret)) and not _cron_ok(request):
        if not allow_session:
            raise HTTPException(401, "auth_required")
        cw = auth.require_caseworker(request)
        if not cw.get("is_admin", True):
            raise HTTPException(403, "admin only")

    def _run():
        with db.get_conn() as conn:
            try:  # sandbox: delete expired "Try it yourself" copies in the daily cron
                from .. import sandbox
                sandbox.cleanup(conn)
            except Exception:
                pass
            return whatsapp.run_reminders(conn)    # no-op ({"disabled": true}) when WhatsApp is not configured
    return await run_in_threadpool(_run)


@router.post("/whatsapp/reminders/run")
async def reminders(request: Request):
    return await _reminders(request, True)


@router.get("/whatsapp/reminders/run")        # polish: Vercel Cron issues GET (see vercel.json `crons`)
async def reminders_cron(request: Request):
    return await _reminders(request, False)


# ------------------------------------------------------------------ polish: set PIN via one-time link

class SetPinCheckIn(BaseModel):
    token: str


class SetPinIn(BaseModel):
    token: str
    pin: str


@router.post("/whatsapp/setpin/check")
def setpin_check(body: SetPinCheckIn):
    """Is this link still good? Does not consume it. Returns the worker's language + Hisaab ID."""
    with db.get_conn() as conn:
        info = whatsapp.setpin_info(conn, body.token)
    if not info:
        raise HTTPException(403, "link_invalid")
    return info


@router.post("/whatsapp/setpin")
def setpin(body: SetPinIn):
    """Set the worker's PIN from a WhatsApp link: single use, 10 minutes, PIN typed on this page only."""
    if not identity.valid_pin(body.pin):
        raise HTTPException(422, "PIN must be exactly 4 digits")
    with db.get_conn() as conn:
        info = whatsapp.setpin_info(conn, body.token)
        if not info:
            raise HTTPException(403, "link_invalid")
        w = identity.worker_by_hisaab_id(conn, info["hisaab_id"] or "")
        cr = identity.credentials(conn, w["id"]) if w else None
        if cr and cr.get("duress_hash") and identity.check_pin(body.pin, cr["duress_hash"], cr["duress_salt"]):
            raise HTTPException(422, "pin_in_use")
        w = whatsapp.consume_setpin(conn, body.token, body.pin)
    if not w:
        raise HTTPException(403, "link_invalid")
    return {"ok": True, "hisaab_id": w["hisaab_id"], "language": w["language"]}
