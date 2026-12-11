"""Feature router: government welfare registrations (e-Shram, construction welfare board / BOCW).
Mounted under /api. Logic: app/welfare_reg.py, texts: app/welfare_reg_text.py.

GET  /api/workers/{id}/welfare-reg                 status of both schemes + alerts (owner sees the full number)
PUT  /api/workers/{id}/welfare-reg/{scheme}        worker only: registered yes/no, number, state, dates
GET  /api/workers/{id}/welfare-reg/check           eligibility (?age=&epfo=&taxpayer=), days from the ledger
GET  /api/workers/{id}/welfare-reg/work-record     printable construction days (worker's own record)
GET  /api/casework/welfare-reg/statuses            caseworker, read only, linked workers, masked numbers
"""
from typing import Optional

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import HTMLResponse
from pydantic import BaseModel, Field

from .. import auth, casework, db, welfare_reg

router = APIRouter()


def _worker(conn, worker_id: int) -> dict:
    w = db.get_worker(conn, worker_id)
    if not w:
        raise HTTPException(404, "worker not found")
    return w


def _is_owner(request: Request, worker_id: int) -> bool:
    """Full registration numbers go to the worker's own token only (never to a linked caseworker)."""
    if not auth.ENFORCE:
        return True
    p = auth.principal(request)
    return bool(p and p["kind"] == "worker" and p["id"] == worker_id)


class RegIn(BaseModel):
    registered: bool
    number: Optional[str] = Field(default=None, max_length=60)
    state: Optional[str] = Field(default=None, max_length=40)
    registered_on: Optional[str] = None
    expires_on: Optional[str] = None


@router.get("/welfare-reg/ping")
def ping():
    return {"module": "welfare-reg", "ok": True}


@router.get("/workers/{worker_id}/welfare-reg")
def status(worker_id: int, request: Request):
    auth.require_worker_access(request, worker_id)
    with db.get_conn() as conn:
        w = _worker(conn, worker_id)
        owner = _is_owner(request, worker_id)
        st = welfare_reg.get_status(conn, w, owner)
        al = welfare_reg.alerts(conn, w)
        return {"status": st, "alerts": [dict(a, text=welfare_reg.alert_text(a, w.get("language") or "hi-IN")) for a in al],
                "work_state": welfare_reg.work_state(conn, w, st["bocw"] if st["bocw"]["state"] else None),
                "board": welfare_reg.board_info(welfare_reg.work_state(conn, w, st["bocw"] if st["bocw"]["state"] else None)),
                "checked_on": welfare_reg.CHECKED_ON}


@router.put("/workers/{worker_id}/welfare-reg/{scheme}")
def put_status(worker_id: int, scheme: str, body: RegIn, request: Request):
    auth.require_worker_self(request, worker_id)
    with db.get_conn() as conn:
        w = _worker(conn, worker_id)
        return welfare_reg.set_status(conn, w, scheme, body.model_dump())


@router.get("/workers/{worker_id}/welfare-reg/check")
def check(worker_id: int, request: Request, age: Optional[int] = None, epfo: Optional[bool] = None,
          taxpayer: Optional[bool] = None):
    auth.require_worker_access(request, worker_id)
    with db.get_conn() as conn:
        return welfare_reg.eligibility(conn, _worker(conn, worker_id), age, epfo, taxpayer)


@router.get("/workers/{worker_id}/welfare-reg/work-record")
def work_record(worker_id: int, request: Request, format: str = "html"):
    auth.require_worker_access(request, worker_id)
    with db.get_conn() as conn:
        w = _worker(conn, worker_id)
        if format == "json":
            return welfare_reg.work_record(conn, w)
        return HTMLResponse(welfare_reg.work_record_html(conn, w))


@router.get("/casework/welfare-reg/statuses")
def caseworker_statuses(request: Request):
    cw = auth.require_caseworker(request)
    with db.get_conn() as conn:
        casework.audit(conn, cw, "welfare_reg_list")
        return {"statuses": {str(k): v for k, v in welfare_reg.org_statuses(conn, casework.cw_org(cw)).items()}}
