"""Feature router: claim (where to file, My case timeline, org handover, anonymous report, private
safety notes). Mounted under /api. See docs/dev/CLAIM.md."""
from typing import List, Optional

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import HTMLResponse
from pydantic import BaseModel, Field

from .. import agent_tools, auth, casework, claim, db

router = APIRouter()


def _cw(request: Request) -> dict:
    return auth.require_caseworker(request)


def _worker(conn, worker_id: int) -> dict:
    w = db.get_worker(conn, worker_id)
    if not w:
        raise HTTPException(404, "worker not found")
    return w


@router.get("/claim/ping")
def ping():
    return {"module": "claim", "ok": True}


# ------------------------------------------------------------------ directory

class AuthorityIn(BaseModel):
    kind: str
    state: Optional[str] = Field(default=None, max_length=80)
    district: Optional[str] = Field(default=None, max_length=80)
    name: str = Field(max_length=200)
    address: Optional[str] = Field(default=None, max_length=400)
    phone: Optional[str] = Field(default=None, max_length=60)
    hours: Optional[str] = Field(default=None, max_length=120)
    source_url: Optional[str] = Field(default=None, max_length=400)
    verified: bool = False
    note: Optional[str] = Field(default=None, max_length=600)
    active: bool = True


class AuthorityPatch(BaseModel):
    kind: Optional[str] = None
    state: Optional[str] = None
    district: Optional[str] = None
    name: Optional[str] = None
    address: Optional[str] = None
    phone: Optional[str] = None
    hours: Optional[str] = None
    source_url: Optional[str] = None
    verified: Optional[bool] = None
    note: Optional[str] = None
    active: Optional[bool] = None


@router.get("/claim/directory")
def directory(state: Optional[str] = None, district: Optional[str] = None, kind: Optional[str] = None):
    """Public: nearest first when state/district are given."""
    with db.get_conn() as conn:
        if state or district:
            rows = claim.nearest(conn, state, district)
            return [r for r in rows if not kind or r["kind"] == kind]
        return claim.list_authorities(conn, kind=kind)


@router.get("/casework/directory")
def directory_admin(request: Request):
    cw = _cw(request)
    with db.get_conn() as conn:
        return {"items": claim.list_authorities(conn, include_inactive=True), "kinds": list(claim.KINDS),
                "can_edit": bool(cw.get("is_admin"))}


@router.post("/casework/directory")
def directory_add(body: AuthorityIn, request: Request):
    cw = _cw(request)
    with db.get_conn() as conn:
        return claim.save_authority(conn, cw, body.model_dump())


@router.put("/casework/directory/{authority_id}")
def directory_edit(authority_id: int, body: AuthorityPatch, request: Request):
    cw = _cw(request)
    with db.get_conn() as conn:
        return claim.save_authority(conn, cw, body.model_dump(exclude_unset=True), authority_id)


@router.delete("/casework/directory/{authority_id}")
def directory_delete(authority_id: int, request: Request):
    cw = _cw(request)
    with db.get_conn() as conn:
        claim.delete_authority(conn, cw, authority_id)
        return {"ok": True}


# ------------------------------------------------------------------ worker: guide, my case, handover

@router.get("/workers/{worker_id}/claim/guide")
def guide(worker_id: int, request: Request):
    auth.require_worker_access(request, worker_id)
    with db.get_conn() as conn:
        return claim.claim_guide(conn, _worker(conn, worker_id))


@router.get("/workers/{worker_id}/claim/mycase")
def mycase(worker_id: int, request: Request):
    auth.require_worker_access(request, worker_id)
    with db.get_conn() as conn:
        return claim.timeline(conn, _worker(conn, worker_id))


class ConsentIn(BaseModel):
    agree: bool


@router.post("/workers/{worker_id}/claim/handover/{hid}/consent")
def handover_consent(worker_id: int, hid: int, body: ConsentIn, request: Request):
    auth.require_worker_self(request, worker_id)
    with db.get_conn() as conn:
        return claim.worker_consent(conn, _worker(conn, worker_id), hid, body.agree)


# ------------------------------------------------------------------ worker: anonymous report

class AnonIn(BaseModel):
    violations: List[str]
    workers_affected: Optional[int] = Field(default=None, ge=1, le=10000)
    note: Optional[str] = Field(default=None, max_length=800)


@router.post("/workers/{worker_id}/claim/anonymous-report")
def anonymous_report(worker_id: int, body: AnonIn, request: Request):
    auth.require_worker_self(request, worker_id)
    with db.get_conn() as conn:
        return claim.anonymous_report(conn, _worker(conn, worker_id), body.violations, body.workers_affected, body.note)


@router.post("/workers/{worker_id}/claim/anonymous-report/page", response_class=HTMLResponse)
def anonymous_report_page(worker_id: int, body: AnonIn, request: Request):
    auth.require_worker_self(request, worker_id)
    with db.get_conn() as conn:
        return HTMLResponse(claim.anonymous_report(conn, _worker(conn, worker_id), body.violations,
                                                   body.workers_affected, body.note)["html"])


# ------------------------------------------------------------------ worker: private safety notes

class NoteIn(BaseModel):
    text: str = Field(max_length=4000)
    kind: str = "text"


class ShareIn(BaseModel):
    org_id: str


def _note_view(n: dict) -> dict:
    return {"id": n["id"], "kind": n["kind"], "text": n["text"], "created_at": n["created_at"],
            "shared_org": n.get("shared_org"), "shared_at": n.get("shared_at")}


@router.get("/workers/{worker_id}/claim/safety/notes")
def safety_list(worker_id: int, request: Request):
    auth.require_worker_self(request, worker_id)    # not require_worker_access: a linked caseworker must not pass
    with db.get_conn() as conn:
        _worker(conn, worker_id)
        links = [{"org_id": l["org_id"], "org_name": l.get("org_name") or casework.org_name(conn, l["org_id"])}
                 for l in casework.active_links(conn, worker_id)]
        return {"notes": [_note_view(n) for n in claim.list_safety_notes(conn, worker_id)], "orgs": links}


@router.post("/workers/{worker_id}/claim/safety/notes")
def safety_add(worker_id: int, body: NoteIn, request: Request):
    auth.require_worker_self(request, worker_id)
    with db.get_conn() as conn:
        return _note_view(claim.add_safety_note(conn, _worker(conn, worker_id), body.text, body.kind))


@router.delete("/workers/{worker_id}/claim/safety/notes/{nid}")
def safety_delete(worker_id: int, nid: int, request: Request):
    auth.require_worker_self(request, worker_id)
    with db.get_conn() as conn:
        claim.delete_safety_note(conn, worker_id, nid)
        return {"ok": True}


@router.post("/workers/{worker_id}/claim/safety/notes/{nid}/share")
def safety_share(worker_id: int, nid: int, body: ShareIn, request: Request):
    auth.require_worker_self(request, worker_id)
    with db.get_conn() as conn:
        return _note_view(claim.share_safety_note(conn, _worker(conn, worker_id), nid, body.org_id))


@router.post("/workers/{worker_id}/claim/safety/notes/{nid}/unshare")
def safety_unshare(worker_id: int, nid: int, request: Request):
    auth.require_worker_self(request, worker_id)
    with db.get_conn() as conn:
        claim.unshare_safety_note(conn, worker_id, nid)
        return {"ok": True}


# ------------------------------------------------------------------ caseworker side

class WorkerUpdateIn(BaseModel):
    hearing_date: Optional[str] = None
    note: Optional[str] = Field(default=None, max_length=1000)


class HandoverIn(BaseModel):
    to_org: str
    mode: str = "share"


@router.post("/casework/cases/{case_id}/worker-update")
def worker_update(case_id: int, body: WorkerUpdateIn, request: Request):
    cw = _cw(request)
    with db.get_conn() as conn:
        ups = claim.worker_update(conn, cw, case_id, body.hearing_date, body.note)
        return {"updates": ups}


@router.get("/casework/cases/{case_id}/worker-updates")
def worker_updates(case_id: int, request: Request):
    cw = _cw(request)
    with db.get_conn() as conn:
        casework.get_case(conn, case_id, casework.cw_org(cw))
        return conn.execute("SELECT * FROM case_updates WHERE case_id=? ORDER BY id DESC", (case_id,)).fetchall()


@router.post("/casework/cases/{case_id}/handover")
def handover_request(case_id: int, body: HandoverIn, request: Request):
    cw = _cw(request)
    with db.get_conn() as conn:
        return claim.request_handover(conn, cw, case_id, body.to_org, body.mode)


@router.get("/casework/cases/{case_id}/handovers")
def handovers(case_id: int, request: Request):
    cw = _cw(request)
    with db.get_conn() as conn:
        return claim.case_handovers(conn, cw, case_id)


@router.post("/casework/handovers/{hid}/complete")
def handover_complete(hid: int, request: Request):
    cw = _cw(request)
    with db.get_conn() as conn:
        return claim.complete_handover(conn, cw, hid)


@router.get("/casework/handover-log")
def handover_log(request: Request):
    cw = _cw(request)
    with db.get_conn() as conn:
        return claim.handover_log(conn, cw)


@router.get("/casework/workers/{worker_id}/shared-safety-notes")
def shared_safety(worker_id: int, request: Request):
    cw = _cw(request)
    with db.get_conn() as conn:
        return claim.shared_safety_notes(conn, cw, worker_id)


# ------------------------------------------------------------------ voice: "what happened to my case?"

def _case_update_tool(conn, worker: dict, args: dict) -> dict:
    return claim.voice_answer(conn, worker, args.get("language"))


_prev = agent_tools.TOOLS.get("get_case_status")
agent_tools.register(agent_tools.Tool(
    name="get_case_status",
    description="Tell the worker the latest status of their case with the helpdesk and the next hearing or "
                "follow-up date.",
    parameters={"type": "object", "properties": {}, "required": []},
    handler=_case_update_tool, group=getattr(_prev, "group", ""),
    examples=["मेरे केस का क्या हुआ?", "Mera case kahan tak pahuncha?", "What happened to my case?",
              "मेरी अगली तारीख कब है?", "When is my next hearing?"],
))
