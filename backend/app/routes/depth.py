"""depth: GET /api/platform/depth (public, live numbers for /how.html) and the admin-only "simulate AI outage"
switch: POST/GET/DELETE /api/platform/simulate-outage. Reuses usage.py's circuit breaker (reason "simulated").

While it is on it affects ALL users (workers, WhatsApp, helpdesk). Max 15 minutes, auto-expires, admin only."""
from typing import Optional

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel

from .. import auth, casework, db, depth

router = APIRouter()


class OutageIn(BaseModel):
    minutes: int = depth.DEFAULT_MINUTES


def _admin(request: Request) -> dict:
    cw = auth.require_caseworker(request)          # 401 without a caseworker token
    if not cw.get("is_admin"):
        raise HTTPException(403, "admin_only")
    return cw


@router.get("/platform/depth")
def get_depth():
    return depth.build()


@router.get("/platform/simulate-outage")
def sim_get(request: Request):
    _admin(request)
    return depth.sim_state()


@router.post("/platform/simulate-outage")
def sim_on(request: Request, body: Optional[OutageIn] = None):
    cw = _admin(request)
    minutes = body.minutes if body else depth.DEFAULT_MINUTES
    if not depth.MIN_MINUTES <= minutes <= depth.MAX_MINUTES:
        raise HTTPException(422, f"minutes must be {depth.MIN_MINUTES} to {depth.MAX_MINUTES}")
    if not depth.start_sim(minutes):
        raise HTTPException(409, {"error": "real_outage_active",
                                  "message": "A real outage or credit flag is already on; nothing to simulate."})
    with db.get_conn() as conn:
        casework.audit(conn, cw, "outage_on")
        return depth.sim_state(conn)


@router.delete("/platform/simulate-outage")
def sim_off(request: Request):
    cw = _admin(request)
    ended = depth.stop_sim()
    with db.get_conn() as conn:
        if ended:
            casework.audit(conn, cw, "outage_off")
        return depth.sim_state(conn)
