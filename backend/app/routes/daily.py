"""Feature router: daily. Mounted under /api. Logic: app/daily.py, texts: app/daily_text.py.

GET  /api/workers/{id}/checkin              status: enabled, button_visible, today, 30-day strip, consent
POST /api/workers/{id}/checkin              record today's presence (coords used only with location consent)
PUT  /api/workers/{id}/checkin/settings     worker only: enabled / intro_seen
GET  /api/workers/{id}/checkins             list of check-ins (?engagement_id=)
GET  /api/ration/onorc                      ONORC helper: official sources (verified), helpline, spoken summary
GET  /api/workers/{id}/ration-checklist     ticked items
PUT  /api/workers/{id}/ration-checklist     {item, done}
POST /api/translation-reports               worker or caseworker reports a wrong translation (rate-limited)
GET  /api/casework/translation-reports      caseworker: list + counts per language/key
GET  /api/casework/translation-reports.csv  caseworker: CSV export
PATCH /api/casework/translation-reports/{id}  caseworker: status new|reviewed|fixed|wontfix
"""
from typing import Optional

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import Response
from pydantic import BaseModel, Field

from .. import auth, casework, daily, db

router = APIRouter()


def _worker(conn, worker_id: int) -> dict:
    w = db.get_worker(conn, worker_id)
    if not w:
        raise HTTPException(404, "worker not found")
    return w


class CheckinIn(BaseModel):
    engagement_id: Optional[int] = None
    lat: Optional[float] = None
    lng: Optional[float] = None
    accuracy: Optional[float] = None


class SettingsIn(BaseModel):
    enabled: Optional[bool] = None
    intro_seen: Optional[bool] = None


class ChecklistIn(BaseModel):
    item: str = Field(max_length=20)
    done: bool


class ReportIn(BaseModel):
    worker_id: Optional[int] = None
    lang: str = Field(max_length=10)
    screen: Optional[str] = Field(default=None, max_length=200)
    key: Optional[str] = Field(default=None, max_length=200)
    shown_text: Optional[str] = Field(default=None, max_length=2000)
    correction: Optional[str] = Field(default=None, max_length=2000)
    source: str = "settings"


class StatusIn(BaseModel):
    status: str


@router.get("/daily/ping")
def ping():
    return {"module": "daily", "ok": True}


@router.get("/workers/{worker_id}/checkin")
def checkin_status(worker_id: int, request: Request, engagement_id: Optional[int] = None):
    auth.require_worker_access(request, worker_id)
    with db.get_conn() as conn:
        return daily.status(conn, _worker(conn, worker_id), engagement_id)


@router.post("/workers/{worker_id}/checkin")
def checkin(worker_id: int, body: CheckinIn, request: Request):
    auth.require_worker_self(request, worker_id)
    with db.get_conn() as conn:
        return daily.check_in(conn, _worker(conn, worker_id), body.engagement_id, body.lat, body.lng, body.accuracy)


@router.put("/workers/{worker_id}/checkin/settings")
def checkin_settings(worker_id: int, body: SettingsIn, request: Request):
    auth.require_worker_self(request, worker_id)
    with db.get_conn() as conn:
        _worker(conn, worker_id)
        return daily.set_prefs(conn, worker_id, body.enabled, body.intro_seen)


@router.get("/workers/{worker_id}/checkins")
def checkins(worker_id: int, request: Request, engagement_id: Optional[int] = None):
    auth.require_worker_access(request, worker_id)
    with db.get_conn() as conn:
        _worker(conn, worker_id)
        return {"checkins": daily.list_checkins(conn, worker_id, engagement_id)}


@router.get("/ration/onorc")
def onorc(lang: str = "hi-IN"):
    return daily.onorc_info(lang)


@router.get("/workers/{worker_id}/ration-checklist")
def ration_get(worker_id: int, request: Request):
    auth.require_worker_access(request, worker_id)
    with db.get_conn() as conn:
        _worker(conn, worker_id)
        return daily.ration_get(conn, worker_id)


@router.put("/workers/{worker_id}/ration-checklist")
def ration_put(worker_id: int, body: ChecklistIn, request: Request):
    auth.require_worker_self(request, worker_id)
    with db.get_conn() as conn:
        _worker(conn, worker_id)
        return daily.ration_set(conn, worker_id, body.item, body.done)


@router.post("/translation-reports")
def report(body: ReportIn, request: Request):
    p = auth.principal(request)
    if auth.ENFORCE and not p:
        raise HTTPException(401, "auth_required")
    with db.get_conn() as conn:
        if p and p["kind"] == "caseworker":
            return daily.add_report(conn, "caseworker", p["id"], body.worker_id, body.lang, body.screen, body.key,
                                    body.shown_text, body.correction, "caseworker")
        wid = p["id"] if p and p["kind"] == "worker" else body.worker_id
        if wid is None:
            raise HTTPException(422, "worker_id required")
        auth.require_worker_self(request, wid)
        _worker(conn, wid)
        return daily.add_report(conn, "worker", wid, wid, body.lang, body.screen, body.key, body.shown_text,
                                body.correction, body.source)


@router.get("/casework/translation-reports")
def admin_list(request: Request, lang: Optional[str] = None, status: Optional[str] = None):
    cw = auth.require_caseworker(request)
    with db.get_conn() as conn:
        casework.audit(conn, cw, "translation_reports_list")
        return daily.list_reports(conn, lang, status)


@router.get("/casework/translation-reports.csv")
def admin_csv(request: Request):
    cw = auth.require_caseworker(request)
    with db.get_conn() as conn:
        casework.audit(conn, cw, "translation_reports_export")
        body = daily.reports_csv(conn)
    return Response(body, media_type="text/csv; charset=utf-8",
                    headers={"Content-Disposition": "attachment; filename=translation-reports.csv"})


@router.patch("/casework/translation-reports/{report_id}")
def admin_status(report_id: int, body: StatusIn, request: Request):
    auth.require_caseworker(request)
    with db.get_conn() as conn:
        daily.set_report_status(conn, report_id, body.status)
        return {"ok": True}
