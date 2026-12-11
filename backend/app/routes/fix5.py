"""fix5: router (in-app hearing banner) and voice rule registration for the fix5 features. Logic is in app/fix5.py."""
from fastapi import APIRouter, HTTPException, Request

from .. import auth, db, fix5, voice_agent

router = APIRouter()


@router.get("/fix5/ping")
def ping():
    return {"module": "fix5", "ok": True}


@router.get("/workers/{worker_id}/fix5/hearing-banner")
def hearing_banner(worker_id: int, request: Request):
    """Shared hearings today or tomorrow, for the Home banner (claim.js)."""
    auth.require_worker_access(request, worker_id)
    with db.get_conn() as conn:
        worker = db.get_worker(conn, worker_id)
        if not worker:
            raise HTTPException(404, "worker not found")
        return {"banners": fix5.hearing_banners(conn, worker)}


voice_agent.EXTRA_RULES.append(fix5.rule_match)
