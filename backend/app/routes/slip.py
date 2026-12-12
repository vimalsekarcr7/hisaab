"""slip: HTTP for the weekly / monthly wage slip. Mounted under /api by routes/__init__.py. Logic: app/slip.py.

  GET  /workers/{id}/slip?period=week|month&date=YYYY-MM-DD&language=   the numbers + labels (owner or linked caseworker)
  GET  /workers/{id}/slip/page?period=&date=&language=                 the printable page (with the header token)
  POST /workers/{id}/slip/link {period, date, language}                 a signed 10-minute link for the system browser
  GET  /slip/view/{token}                                               public, signed: the printable page
"""
from typing import Optional

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import HTMLResponse
from pydantic import BaseModel

from .. import auth, db, identity, languages, slip, slip_text, whatsapp

router = APIRouter()
LINK_TTL = 600
_NOSTORE = {"Cache-Control": "no-store", "X-Robots-Tag": "noindex", "Referrer-Policy": "no-referrer"}


def _worker(conn, worker_id: int) -> dict:
    w = db.get_worker(conn, worker_id)
    if not w or w.get("deletion_requested_at"):
        raise HTTPException(404, "worker not found")
    return w


def _lang(worker: dict, language: Optional[str]) -> str:
    return language if language in languages.CODES else (worker.get("language") or "hi-IN")


def _period(p: Optional[str]) -> str:
    return p if p in slip.PERIODS else "week"


@router.get("/slip/ping")
def ping():
    return {"module": "slip", "ok": True}


@router.get("/workers/{worker_id}/slip")
def get_slip(worker_id: int, request: Request, period: str = "week", date: Optional[str] = None,
             language: Optional[str] = None):
    auth.require_worker_access(request, worker_id)
    with db.get_conn() as conn:
        w = _worker(conn, worker_id)
        lang = _lang(w, language)
        data = slip.build(conn, {**w, "language": lang}, _period(period), slip.parse_ref(date))
    data["labels"] = slip_text.ui(lang)
    data["language"] = lang
    return data


def _page(conn, w: dict, period: str, ref: Optional[str], language: Optional[str], actor: tuple) -> str:
    lang = _lang(w, language)
    data = slip.build(conn, {**w, "language": lang}, _period(period), slip.parse_ref(ref))
    identity.audit(conn, actor[0], actor[1], w["id"], "slip_view", f"{data['kind']} {data['start']}")
    return slip.render_html(data, lang)


@router.get("/workers/{worker_id}/slip/page", response_class=HTMLResponse)
def slip_page(worker_id: int, request: Request, period: str = "week", date: Optional[str] = None,
              language: Optional[str] = None):
    auth.require_worker_access(request, worker_id)
    p = auth.principal(request) or {}
    actor = ("caseworker", p.get("id")) if p.get("kind") == "caseworker" else ("worker", worker_id)
    with db.get_conn() as conn:
        html = _page(conn, _worker(conn, worker_id), period, date, language, actor)
    return HTMLResponse(html, headers=_NOSTORE)


class LinkIn(BaseModel):
    period: Optional[str] = "week"
    date: Optional[str] = None
    language: Optional[str] = None


@router.post("/workers/{worker_id}/slip/link")
def slip_link(worker_id: int, body: LinkIn, request: Request):
    """The WebView cannot send a header to a page opened in the system browser: a signed 10-minute link."""
    auth.require_worker_self(request, worker_id)
    with db.get_conn() as conn:
        w = _worker(conn, worker_id)
    ref = slip.parse_ref(body.date)
    lang = _lang(w, body.language)
    kind = f"slip:{_period(body.period)}:{ref.isoformat() if ref else ''}:{lang}"
    tok = whatsapp.make_token(worker_id, kind, LINK_TTL)
    return {"url": f"/api/slip/view/{tok}", "expires_in": LINK_TTL}


@router.get("/slip/view/{token}", response_class=HTMLResponse)
def slip_view(token: str):
    p = whatsapp.read_token(token)
    if not p or not str(p.get("k", "")).startswith("slip:"):
        raise HTTPException(403, "link expired or invalid")
    _, period, ref, lang = (p["k"].split(":") + ["", "", ""])[:4]
    with db.get_conn() as conn:
        w = _worker(conn, p["w"])
        html = _page(conn, w, period, ref or None, lang or None, ("worker", w["id"]))
    return HTMLResponse(html, headers=_NOSTORE)
