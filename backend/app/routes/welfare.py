"""Feature router: welfare (injury log, injury record page, benefits helper, work days certificate).
Mounted under /api by main.py. Logic lives in app/welfare.py; texts in app/welfare_text.py."""
from typing import List, Optional

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import HTMLResponse
from pydantic import BaseModel, Field

from .. import agent_tools, auth, db, hooks, welfare
from .. import welfare_text as txt

router = APIRouter()


def _worker(conn, worker_id: int) -> dict:
    w = db.get_worker(conn, worker_id)
    if not w:
        raise HTTPException(404, "worker not found")
    return w


class InjuryIn(BaseModel):
    what_happened: str = Field(max_length=1000)
    injury_date: Optional[str] = None
    injury_time: Optional[str] = None
    engagement_id: Optional[int] = None
    site: Optional[str] = Field(default=None, max_length=120)
    contractor: Optional[str] = Field(default=None, max_length=120)
    body_part: Optional[str] = None
    told_name: Optional[str] = Field(default=None, max_length=80)
    told_role: Optional[str] = None
    care: Optional[str] = None
    first_aid: bool = False
    hospital: bool = False
    hospital_name: Optional[str] = Field(default=None, max_length=120)
    medical_cost: Optional[float] = Field(default=None, ge=0)
    medical_paid_by: Optional[str] = None
    days_lost: Optional[int] = Field(default=None, ge=0, le=3650)
    evidence_ids: List[int] = []
    audio_id: Optional[int] = None
    transcript: Optional[str] = Field(default=None, max_length=2000)
    language: Optional[str] = None


class WorkTypeIn(BaseModel):
    engagement_id: Optional[int] = None
    work_type: str


class HelpIn(BaseModel):
    topic: str
    note: Optional[str] = Field(default=None, max_length=500)


# ------------------------------------------------------------------ hooks

def _complaint_section(conn, worker: dict, official_lang: str) -> str:
    return welfare.annex_html(conn, worker, official_lang)


def _summary_extras(conn, worker: dict, summary: dict) -> None:
    summary["injuries"] = welfare.injury_totals(conn, worker["id"])


hooks.complaint_sections.append(_complaint_section)
hooks.summary_extras.append(_summary_extras)


# ------------------------------------------------------------------ routes

@router.get("/welfare/ping")
def ping():
    return {"module": "welfare", "ok": True}


@router.get("/welfare/strings")
def strings():
    """Texts the app shows (guide steps, documents, body parts...) in all 8 languages."""
    return {"strings": txt.app_strings(), "body_parts": list(txt.BODY_PART_KEYS),
            "paid_by": list(txt.PAID_BY_KEYS)}


@router.get("/workers/{worker_id}/injuries")
def injuries(worker_id: int, request: Request):
    auth.require_worker_access(request, worker_id)
    with db.get_conn() as conn:
        w = _worker(conn, worker_id)
        return {"injuries": welfare.list_injuries(conn, w), "totals": welfare.injury_totals(conn, worker_id)}


@router.post("/workers/{worker_id}/injuries")
def add_injury(worker_id: int, body: InjuryIn, request: Request):
    auth.require_worker_access(request, worker_id)
    with db.get_conn() as conn:
        w = _worker(conn, worker_id)
        return welfare.add_injury(conn, w, body.model_dump())


@router.get("/workers/{worker_id}/injuries/record", response_class=HTMLResponse)
def injury_record(worker_id: int, request: Request, injury_id: Optional[int] = None):
    auth.require_worker_access(request, worker_id)
    with db.get_conn() as conn:
        w = _worker(conn, worker_id)
        return HTMLResponse(welfare.record_html(conn, w, injury_id))


@router.get("/workers/{worker_id}/injuries/{injury_id}")
def injury_detail(worker_id: int, injury_id: int, request: Request):
    auth.require_worker_access(request, worker_id)
    with db.get_conn() as conn:
        return welfare.get_injury(conn, _worker(conn, worker_id), injury_id)


@router.get("/workers/{worker_id}/welfare/benefits")
def benefits(worker_id: int, request: Request):
    auth.require_worker_access(request, worker_id)
    with db.get_conn() as conn:
        return welfare.benefits(conn, _worker(conn, worker_id))


@router.put("/workers/{worker_id}/welfare/work-type")
def work_type(worker_id: int, body: WorkTypeIn, request: Request):
    auth.require_worker_access(request, worker_id)
    with db.get_conn() as conn:
        _worker(conn, worker_id)
        return welfare.set_work_type(conn, worker_id, body.engagement_id, body.work_type)


@router.get("/workers/{worker_id}/welfare/work-days-certificate", response_class=HTMLResponse)
def work_days_certificate(worker_id: int, request: Request):
    auth.require_worker_access(request, worker_id)
    with db.get_conn() as conn:
        return HTMLResponse(welfare.certificate_html(conn, _worker(conn, worker_id)))


@router.post("/workers/{worker_id}/welfare/help")
def welfare_help(worker_id: int, body: HelpIn, request: Request):
    auth.require_worker_access(request, worker_id)
    with db.get_conn() as conn:
        w = _worker(conn, worker_id)
        with conn.transaction():
            return welfare.ask_help(conn, w, body.topic, body.note)


# ------------------------------------------------------------------ voice agent tools

agent_tools.register(agent_tools.Tool(
    name="report_injury",
    description="Record a workplace injury the worker reports. Ask short follow-up questions for what "
                "happened, when, who was told (contractor or supervisor; 'nobody' if no one) and how many "
                "days off work (0 if none). Read back and wait for a yes before saving.",
    parameters=welfare._tool_parameters(),
    handler=welfare.report_injury_preview, commit=welfare.report_injury_commit, confirm=True, group="safety",
    examples=["Kaam par haath mein chot lag gayi", "मेरे हाथ में चोट लगी है", "I got hurt at work",
              "வேலையில் எனக்கு காயம் ஏற்பட்டது", "ఈ రోజు పనిలో గాయమైంది"]))

agent_tools.register(agent_tools.Tool(
    name="list_injuries",
    description="Tell the worker how many injuries they have recorded and open the injury list.",
    parameters={"type": "object", "properties": {}, "required": []},
    handler=welfare.list_injuries_tool, group="safety",
    examples=["Meri chot ka record dikhao", "मेरी चोटें दिखाओ", "Show my injuries"]))

agent_tools.register(agent_tools.Tool(
    name="check_benefits",
    description="Tell the worker how many days they worked in the last 12 months and what welfare "
                "registrations (e-Shram, construction welfare board) they may be eligible for.",
    parameters={"type": "object", "properties": {}, "required": []},
    handler=welfare.check_benefits_tool, group="legal",
    examples=["Mujhe kya labh mil sakta hai?", "मैंने कितने दिन काम किया, बोर्ड में रजिस्टर हो सकता हूँ?",
              "Am I eligible for e-Shram or the welfare board?"]))

agent_tools.register(agent_tools.Tool(
    name="open_benefit_guide",
    description="Open the step-by-step guide for e-Shram and construction welfare board registration.",
    parameters={"type": "object", "properties": {}, "required": []},
    handler=welfare.open_guide_tool, group="legal",
    examples=["E-Shram kaise banwaye", "ई-श्रम कार्ड कैसे बनवाएँ", "Open the benefits guide"]))

agent_tools.register(agent_tools.Tool(
    name="open_injury_form",
    description="Open the injury report page (photo, body part, who was told, days off).",
    parameters={"type": "object", "properties": {}, "required": []},
    handler=welfare.open_injury_form_tool, group="safety",
    examples=["Chot ka form kholo", "चोट दर्ज करने का पन्ना खोलो", "Open the injury form"]))
