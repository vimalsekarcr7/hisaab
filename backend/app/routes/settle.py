"""Feature router: settle = demand letter (pre-complaint) + the contractor's confirmation link.

Worker side (all call auth.require_worker_access; writes need the worker themself):
  GET  /api/settle/workers/{worker_id}                 status per engagement (ledger cards)
  GET  /api/settle/engagements/{eid}                   status + letter languages (owner, or a linked caseworker: read-only)
  POST /api/settle/engagements/{eid}/letter            make the letter (+ link)      {lang, pay_days}
  POST /api/settle/engagements/{eid}/confirm-link      "Ask Suresh to confirm"       {lang}
  GET  /api/settle/letters/{lid}                       a stored letter (text, html, wa_url)
  GET  /api/settle/letters/{lid}/print                 printable HTML page
  POST /api/settle/letters/{lid}/sent                  "I sent it" -> hash-chained note entry
  POST /api/settle/links/{id}/revoke                   revoke the link
Public (no login, rate-limited, one signed link):
  GET  /api/contractor/{token}                         the neutral summary (or the state: expired / revoked / done)
  POST /api/contractor/{token}/respond                 {verdict: correct|disputed, reason?, name?, phone?}

Voice tool: make_demand_letter (keyword route in settle_voice.py, no LLM needed).
Hooks: complaint_sections ("Contractor's response").
"""
from typing import Optional

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import HTMLResponse
from pydantic import BaseModel, ConfigDict

from .. import agent_tools, auth, db, engagements, hooks, i18n, ledger_text, settle, settle_text, settle_voice, usage, voice_agent
from ..settle_text import LC, t

router = APIRouter()

usage.RATE_DEFAULTS.setdefault("settle", (60, 0))      # per minute per IP, env RATE_LIMIT_SETTLE_IP


class LetterIn(BaseModel):
    model_config = ConfigDict(extra="ignore")
    lang: Optional[str] = None
    pay_days: Optional[int] = None


class RespondIn(BaseModel):
    model_config = ConfigDict(extra="ignore")
    verdict: str
    reason: Optional[str] = None
    name: Optional[str] = None
    phone: Optional[str] = None


def _base(request: Request) -> str:
    import os
    env = os.environ.get("PUBLIC_BASE_URL", "").strip()
    if env:
        return env.rstrip("/")
    proto = request.headers.get("x-forwarded-proto") or request.url.scheme
    host = request.headers.get("x-forwarded-host") or request.headers.get("host") or request.url.netloc
    return f"{proto}://{host}"


def _viewer(request: Request) -> str:
    p = auth.principal(request)
    return "caseworker" if p and p["kind"] == "caseworker" else "owner"


def _eng(conn, eid: int) -> dict:
    row = conn.execute("SELECT * FROM engagements WHERE id=?", (eid,)).fetchone()
    if not row:
        raise HTTPException(404, "engagement not found")
    return row


def _letter_row(conn, lid: int) -> dict:
    row = conn.execute("SELECT * FROM demand_letters WHERE id=?", (lid,)).fetchone()
    if not row:
        raise HTTPException(404, "letter not found")
    return row


@router.get("/settle/ping")
def ping():
    return {"module": "settle", "ok": True}


@router.get("/settle/workers/{worker_id}")
def worker_status(worker_id: int, request: Request):
    auth.require_worker_access(request, worker_id)
    with db.get_conn() as conn:
        worker = db.get_worker(conn, worker_id)
        if not worker:
            raise HTTPException(404, "worker not found")
        return {"engagements": settle.worker_statuses(conn, worker, _viewer(request), _base(request))}


@router.get("/settle/engagements/{eid}")
def engagement_status(eid: int, request: Request):
    with db.get_conn() as conn:
        eng = _eng(conn, eid)
        auth.require_worker_access(request, eng["worker_id"])
        worker = db.get_worker(conn, eng["worker_id"])
        out = settle.status(conn, worker, eid, _viewer(request), _base(request))
        n = settle.numbers(conn, worker, eng, settle.today_ist())
        out["numbers"] = n
        out["contractor"] = (eng.get("contractor_name") or "").strip() or None
        out["letter_langs"] = settle.letter_langs(worker)
        out["worker_lang"] = worker["language"]
        return out


@router.post("/settle/engagements/{eid}/letter")
def make_letter(eid: int, body: LetterIn, request: Request):
    with db.get_conn() as conn:
        eng = _eng(conn, eid)
        auth.require_worker_self(request, eng["worker_id"])
        worker = db.get_worker(conn, eng["worker_id"])
        return settle.create_letter(conn, worker, eid, body.lang, body.pay_days, _base(request))


@router.post("/settle/engagements/{eid}/confirm-link")
def make_confirm_link(eid: int, body: LetterIn, request: Request):
    with db.get_conn() as conn:
        eng = _eng(conn, eid)
        auth.require_worker_self(request, eng["worker_id"])
        worker = db.get_worker(conn, eng["worker_id"])
        return settle.create_confirm_message(conn, worker, eid, body.lang, _base(request))


@router.get("/settle/letters/{lid}")
def get_letter(lid: int, request: Request):
    with db.get_conn() as conn:
        row = _letter_row(conn, lid)
        auth.require_worker_access(request, row["worker_id"])
        worker = db.get_worker(conn, row["worker_id"])
        eng = engagements.get(conn, worker["id"], row["engagement_id"])
        return settle.letter_view(conn, worker, row, eng, _base(request))


@router.get("/settle/letters/{lid}/print", response_class=HTMLResponse)
def print_letter(lid: int, request: Request):
    with db.get_conn() as conn:
        row = _letter_row(conn, lid)
        auth.require_worker_access(request, row["worker_id"])
        worker = db.get_worker(conn, row["worker_id"])
        return HTMLResponse(settle.letter_html(row, worker["language"]))


@router.post("/settle/letters/{lid}/sent")
def letter_sent(lid: int, request: Request):
    with db.get_conn() as conn:
        row = _letter_row(conn, lid)
        auth.require_worker_self(request, row["worker_id"])
        worker = db.get_worker(conn, row["worker_id"])
        done = settle.mark_sent(conn, worker, lid)
        return {"id": done["id"], "sent_at": done["sent_at"], "entry_id": done["sent_entry_id"]}


@router.post("/settle/links/{link_id}/revoke")
def revoke(link_id: int, request: Request):
    with db.get_conn() as conn:
        row = conn.execute("SELECT * FROM settle_links WHERE id=?", (link_id,)).fetchone()
        if not row:
            raise HTTPException(404, "link not found")
        auth.require_worker_self(request, row["worker_id"])
        worker = db.get_worker(conn, row["worker_id"])
        return settle.link_public(settle.revoke_link(conn, worker, link_id), None)


# ------------------------------------------------------------------ public (no login)

def _public_guard(request: Request) -> None:
    usage.rate_limit(request, "settle", None, "hi-IN")     # DB-backed per-IP limit, shared across instances


@router.get("/contractor/{token}")
def contractor_info(token: str, request: Request):
    _public_guard(request)
    with db.get_conn() as conn:
        return settle.public_view(conn, token)


@router.post("/contractor/{token}/respond")
def contractor_respond(token: str, body: RespondIn, request: Request):
    _public_guard(request)
    with db.get_conn() as conn:
        return settle.respond(conn, token, body.verdict, body.reason, body.name, body.phone,
                              usage._ip_key(usage.client_ip(request)), request.headers.get("user-agent"))


# ------------------------------------------------------------------ hooks + voice

hooks.complaint_sections.append(settle.complaint_section)


def _make_letter_tool(conn, worker, args):
    from . import proof as proof_routes
    lang = args.get("language") or worker["language"]
    eng = proof_routes._pick_engagement(conn, worker, args)
    if not eng:
        return {"ok": False, "speak": {c: t("v_noeng", c) for c in LC}, "data": {"error": "no_engagement"}}
    n = settle.numbers(conn, worker, eng, settle.today_ist())
    name = settle.contractor_name(eng, lang)
    if not n["days"] or n["pending"] <= 0:
        return {"ok": False, "speak": {c: t("v_none", c, name=settle.contractor_name(eng, c)) for c in LC},
                "data": {"error": "nothing_pending", "engagement_id": eng["id"]}}
    return {"ok": True, "speak": {c: t("v_letter", c, name=settle.contractor_name(eng, c), amt=i18n.num(n["pending"])) for c in LC},
            "ui": {"go": "settle", "engagement_id": eng["id"], "settle_action": "letter"},
            "data": {"engagement_id": eng["id"], "pending": n["pending"], "overdue": n["overdue"]}}


agent_tools.register(agent_tools.Tool(
    name="make_demand_letter",
    description="Make a polite demand letter asking the contractor to pay the pending wages (days, rate, paid, pending "
                "and overdue taken from the ledger). Opens the letter screen where the worker checks it and sends it "
                "from their own WhatsApp. Nothing is sent by Hisaab. Use for 'Suresh ko paise mangne ka patra banao', "
                "'demand letter for Suresh'.",
    parameters={"type": "object", "properties": {"contractor": {"type": "string"}, "engagement_id": {"type": "integer"}},
                "required": []},
    handler=_make_letter_tool, group="evidence",
    examples=["सुरेश को पैसे माँगने का पत्र बनाओ", "demand letter for Suresh", "সুরেশকে টাকা চাওয়ার চিঠি বানাও",
              "சுரேஷுக்கு பணம் கேட்கும் கடிதம் எழுது"]))

voice_agent.EXTRA_RULES.append(settle_voice.rule_match)
