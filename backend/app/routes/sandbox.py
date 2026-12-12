"""sandbox: POST /api/sandbox/start (public). See sandbox.py and docs/dev/SANDBOX.md."""
from typing import Optional

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel

from .. import db, identity, sandbox, usage, usage_text
from ..config import settings
from . import identity as identity_routes

router = APIRouter()


class StartIn(BaseModel):
    language: Optional[str] = "hi-IN"


def _rate_limit(request: Request, lang: str) -> None:
    """Hourly per-IP limit on the existing usage counters (same switch, salt and 429 shape as usage.rate_limit)."""
    lim = sandbox.rate_ip()
    if not usage.RATE_LIMITS_ENABLED or not lim:
        return
    try:
        over = usage._bump(f"sandbox:ip:{usage._ip_key(usage.client_ip(request))}", 3600) > lim
    except Exception:
        return   # fail open, like usage.rate_limit
    if over:
        retry = 3600 - int(usage._now() % 3600) or 1
        raise HTTPException(429, {"error": "rate_limited", "retry_after": retry,
                                  "message": usage_text.rate_msg(lang)})


@router.post("/sandbox/start")
def start(body: StartIn, request: Request):
    lang = body.language or "hi-IN"
    if not settings.demo_seed:
        raise HTTPException(404, {"error": "sandbox_off", "message": "sandbox is not available"})
    _rate_limit(request, lang)
    with db.get_conn() as conn:
        made = sandbox.create(conn, lang)
        w = made["worker"]
        sess = identity.create_session(conn, "worker", w["id"])
        out = identity_routes._worker_payload(conn, w, sess)
    out["pin"] = made["pin"]
    out["sandbox"] = {"created_at": w["created_at"], "ttl_hours": sandbox.ttl_hours()}
    return out
