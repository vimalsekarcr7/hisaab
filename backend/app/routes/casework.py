"""Feature router: casework (helpdesk links, cases, caseworker dashboard API, case packet, minimum
wages, referrals) and the voice tools request_help / get_case_status / prepare_claim / find_help.
Mounted under /api by main.py. Caseworker routes call auth.require_caseworker; worker routes call
auth.require_worker_access (through the module, so both can be monkeypatched)."""
from datetime import date
from typing import Optional

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import HTMLResponse
from pydantic import BaseModel, Field

from ..config import settings  # reset:

from .. import chain, settle, agent_tools, auth, casework, casework_text, db, demo_reset, gang, i18n, ledger, packet, proof, wages  # gang: +gang; reset: +demo_reset; proof: +proof; settle: +settle

router = APIRouter()


def _cw(request: Request) -> dict:
    return auth.require_caseworker(request)


def _worker(conn, worker_id: int) -> dict:
    w = db.get_worker(conn, worker_id)
    if not w:
        raise HTTPException(404, "worker not found")
    return w


@router.post("/casework/admin/reset-demo")  # reset:
def reset_demo(request: Request):
    """Admin-only rehearsal helper: restore the demo worker (HS-1001) to the fresh-boot diary."""
    cw = _cw(request)
    if not cw.get("is_admin"):
        raise HTTPException(403, "admin_only")
    if not settings.demo_seed:
        raise HTTPException(409, "demo_disabled")
    with db.get_conn() as conn:
        return demo_reset.demo_reset(conn, actor_id=cw.get("id"))


@router.get("/casework/ping")
def ping():
    return {"module": "casework", "ok": True}


# ------------------------------------------------------------------ public reference data

@router.get("/casework/helpdesks")
def helpdesks():
    with db.get_conn() as conn:
        return casework.list_helpdesks(conn)


@router.get("/casework/helpdesks/lookup")
def helpdesk_lookup(code: str):
    """Resolve a typed helpdesk code to its name (the consent screen shows it before linking)."""
    with db.get_conn() as conn:
        hd = casework.find_helpdesk(conn, code)
        if not hd:
            raise HTTPException(404, "helpdesk code not found")
        return {"code": hd["code"], "name": hd["name"], "city": hd["city"]}


@router.get("/casework/referrals")
def referrals(city: Optional[str] = None):
    return {"city": wages.city_info(city)["name"], "items": casework.referrals_for(city),
            "note": "verify numbers and offices before use"}


@router.get("/casework/min-wages")
def min_wages(state: Optional[str] = None, skill: str = "unskilled", on_date: Optional[str] = None,
              employment: str = wages.DEFAULT_EMPLOYMENT, zone: Optional[str] = None,
              city: Optional[str] = None):
    """With `state` (or `city`): the rate in force on `on_date`. Without: the whole dataset."""
    if on_date:
        try:
            date.fromisoformat(on_date)
        except ValueError:
            raise HTTPException(422, "on_date must be YYYY-MM-DD")
    with db.get_conn() as conn:
        if city:
            return {"rate": wages.min_wage_for_city(conn, city, on_date, skill)}
        if state:
            return {"rate": wages.lookup_min_wage(conn, state, skill, on_date, employment, zone)}
        return {"rows": wages.min_wage_rows(conn), "note": wages.VERIFY_NOTE}


# ------------------------------------------------------------------ worker side: link, request, flags

class LinkIn(BaseModel):
    code: str
    consent: bool = False


class RevokeIn(BaseModel):
    org_id: Optional[str] = None


class HelpRequestIn(BaseModel):
    note: Optional[str] = Field(default=None, max_length=1000)
    org_id: Optional[str] = None


class FlagsIn(BaseModel):
    confinement: bool = False
    documents_withheld: bool = False
    debt_bondage: bool = False


_APP_LABELS = ("ind_confinement", "ind_documents", "ind_debt", "bonded_title", "bonded_route")


def _app_strings() -> dict:
    """Backend labels the worker app also shows, as {key: {lang_code: text}} for app.addStrings."""
    code = {v: k for k, v in i18n.LANG_SHORT.items()}
    return {k: {code[s]: t for s, t in casework_text.LABELS[k].items()} for k in _APP_LABELS}


def _help_state(conn, worker: dict) -> dict:
    summ = ledger.summary(conn, worker)
    lang = worker["language"]
    return {
        "strings": _app_strings(),
        "links": [casework.link_view(conn, l) for l in casework.active_links(conn, worker["id"])],
        "cases": casework.worker_cases(conn, worker["id"], lang),
        "flags": casework.get_flags(conn, worker["id"]),
        "claim": {"amount": casework.claim_amount(summ), "pending": summ["total_pending"],
                  "shortfall": summ["total_shortfall"]},
        "referrals": casework.referrals_for(worker["city"]),
        "helpdesks": casework.list_helpdesks(conn),
        "share": casework.SHARE_SCOPE.split(","),
    }


@router.get("/workers/{worker_id}/help")
def help_state(worker_id: int, request: Request):
    auth.require_worker_access(request, worker_id)
    with db.get_conn() as conn:
        return _help_state(conn, _worker(conn, worker_id))


@router.post("/workers/{worker_id}/help/link")
def help_link(worker_id: int, body: LinkIn, request: Request):
    """Consent step: the worker has seen what is shared and agrees (consent=true is required)."""
    auth.require_worker_access(request, worker_id)
    if not body.consent:
        raise HTTPException(422, "consent is required to share your diary with a helpdesk")
    with db.get_conn() as conn:
        w = _worker(conn, worker_id)
        link = casework.link_worker(conn, w, body.code)
        return {"link": casework.link_view(conn, link), "already": link["already"]}


@router.post("/workers/{worker_id}/help/revoke")
def help_revoke(worker_id: int, request: Request, body: Optional[RevokeIn] = None):
    auth.require_worker_access(request, worker_id)
    with db.get_conn() as conn:
        _worker(conn, worker_id)
        n = casework.revoke_links(conn, worker_id, body.org_id if body else None)
        return {"revoked": n}


@router.post("/workers/{worker_id}/help/request")
def help_request(worker_id: int, request: Request, body: Optional[HelpRequestIn] = None):
    """'I need help with my wages': opens (or refreshes) a case with the linked helpdesk."""
    auth.require_worker_access(request, worker_id)
    body = body or HelpRequestIn()
    with db.get_conn() as conn:
        w = _worker(conn, worker_id)
        links = casework.active_links(conn, worker_id)
        if body.org_id:
            links = [l for l in links if l["org_id"] == casework.key(body.org_id)]
        if not links:
            raise HTTPException(409, "choose a helpdesk first")
        case = casework.create_case(conn, w, links[0]["org_id"], w["name"], source="worker", note=body.note)
        return casework.case_view(conn, case, w["language"])


@router.put("/workers/{worker_id}/help/flags")
def help_flags(worker_id: int, body: FlagsIn, request: Request):
    auth.require_worker_access(request, worker_id)
    with db.get_conn() as conn:
        _worker(conn, worker_id)
        return casework.set_flags(conn, worker_id, body.confinement, body.documents_withheld, body.debt_bondage)


# ------------------------------------------------------------------ caseworker side

class CaseIn(BaseModel):
    worker_id: int
    title: Optional[str] = Field(default=None, max_length=200)
    claimed_amount: Optional[float] = Field(default=None, ge=0)
    engagement_id: Optional[int] = None
    note: Optional[str] = Field(default=None, max_length=1000)


class StatusIn(BaseModel):
    status: str
    note: Optional[str] = Field(default=None, max_length=1000)
    next_action: Optional[str] = Field(default=None, max_length=300)
    next_action_date: Optional[str] = None


class NoteIn(BaseModel):
    text: str = Field(max_length=2000)


class OutcomeIn(BaseModel):
    recovered_amount: float = Field(ge=0)
    resolution: str = Field(default="", max_length=1000)
    status: Optional[str] = None


@router.get("/casework/me")
def me(request: Request):
    cw = _cw(request)
    with db.get_conn() as conn:
        return {"id": cw.get("id"), "name": casework.cw_name(cw), "org_id": casework.cw_org(cw),
                "org_name": cw.get("org_name") or casework.org_name(conn, casework.cw_org(cw)),
                "statuses": casework.STATUSES,
                "is_admin": bool(cw.get("is_admin")), "demo_reset": bool(cw.get("is_admin")) and settings.demo_seed}  # reset:


@router.get("/casework/metrics")
def metrics(request: Request):
    cw = _cw(request)
    with db.get_conn() as conn:
        return casework.metrics(conn, casework.cw_org(cw))


@router.get("/casework/cases")
def cases(request: Request, status: Optional[str] = None, q: Optional[str] = None):
    cw = _cw(request)
    with db.get_conn() as conn:
        return casework.list_cases(conn, casework.cw_org(cw), status, q)


@router.post("/casework/cases")
def create_case(body: CaseIn, request: Request):
    cw = _cw(request)
    with db.get_conn() as conn:
        w = casework.require_link(conn, body.worker_id, cw)
        casework.audit(conn, cw, "case_create", body.worker_id)
        c = casework.create_case(conn, w, casework.cw_org(cw), casework.cw_name(cw), "caseworker",
                                 body.title, body.claimed_amount, body.engagement_id, body.note)
        return casework.case_view(conn, c)


def _case_detail(conn, cw: dict, case_id: int) -> dict:
    org = casework.cw_org(cw)
    c = casework.get_case(conn, case_id, org)
    out = {"case": casework.case_view(conn, c)}
    out["notes"] = conn.execute("SELECT * FROM case_notes WHERE case_id=? ORDER BY id DESC", (case_id,)).fetchall()
    out["events"] = conn.execute("SELECT * FROM case_events WHERE case_id=? ORDER BY id", (case_id,)).fetchall()
    out["referrals"] = []
    w = db.get_worker(conn, c["worker_id"])
    if casework.is_linked(conn, c["worker_id"], org):
        casework.audit(conn, cw, "case_view", c["worker_id"], case_id)
        out["access"] = True
        out["worker_detail"] = casework.worker_detail(conn, w)
        out["referrals"] = casework.referrals_for(w["city"])
    else:
        out["access"] = False   # the worker stopped sharing: case history stays, diary is closed
    return out


@router.get("/casework/cases/{case_id}")
def case_detail(case_id: int, request: Request):
    cw = _cw(request)
    with db.get_conn() as conn:
        return _case_detail(conn, cw, case_id)


@router.post("/casework/cases/{case_id}/status")
def case_status(case_id: int, body: StatusIn, request: Request):
    cw = _cw(request)
    with db.get_conn() as conn:
        casework.get_case(conn, case_id, casework.cw_org(cw))
        c = casework.set_status(conn, case_id, body.status, casework.cw_name(cw), body.note,
                                body.next_action, body.next_action_date)
        return casework.case_view(conn, c)


@router.post("/casework/cases/{case_id}/notes")
def case_note(case_id: int, body: NoteIn, request: Request):
    cw = _cw(request)
    with db.get_conn() as conn:
        casework.get_case(conn, case_id, casework.cw_org(cw))
        return casework.add_note(conn, case_id, casework.cw_name(cw), body.text)


@router.post("/casework/cases/{case_id}/outcome")
def case_outcome(case_id: int, body: OutcomeIn, request: Request):
    cw = _cw(request)
    with db.get_conn() as conn:
        casework.get_case(conn, case_id, casework.cw_org(cw))
        c = casework.record_outcome(conn, case_id, body.recovered_amount, body.resolution,
                                    casework.cw_name(cw), body.status)
        return casework.case_view(conn, c)


@router.get("/casework/cases/{case_id}/packet", response_class=HTMLResponse)
def case_packet(case_id: int, request: Request, lang: str = "en-IN"):
    cw = _cw(request)
    if lang not in {l["code"] for l in i18n.WORKER_LANGUAGES}:
        lang = "en-IN"
    with db.get_conn() as conn:
        org = casework.cw_org(cw)
        c = casework.get_case(conn, case_id, org)
        w = casework.require_link(conn, c["worker_id"], cw)
        casework.audit(conn, cw, "packet", w["id"], case_id)
        rows = ledger.list_entries(conn, w["id"], newest_first=False)
        summ = ledger.summary(conn, w)
        ver = ledger.verify(conn, w["id"])
        ctx = casework.claim_context(conn, w, rows, summ, engagement_id=c.get("engagement_id"))
        notes = conn.execute("SELECT * FROM case_notes WHERE case_id=? ORDER BY id", (case_id,)).fetchall()
        events = conn.execute("SELECT * FROM case_events WHERE case_id=? ORDER BY id", (case_id,)).fetchall()
        return HTMLResponse(packet.render(w, c, rows, summ, ver, ctx, notes, events, lang,
                                          casework.org_name(conn, org),
                                          team_html=gang.packet_section(conn, w, lang) + proof.section_html(conn, w, [lang, "en-IN"])
                                          + chain.packet_section(conn, w, lang)
                                          + settle.section_html(conn, w, [lang, "en-IN"])))  # gang: / proof: / chain: / settle:


@router.get("/casework/workers")
def workers(request: Request):
    cw = _cw(request)
    with db.get_conn() as conn:
        casework.audit(conn, cw, "worker_list")
        return casework.linked_workers(conn, casework.cw_org(cw))


@router.get("/casework/workers/{worker_id}")
def worker_detail(worker_id: int, request: Request):
    cw = _cw(request)
    with db.get_conn() as conn:
        w = casework.require_link(conn, worker_id, cw)
        casework.audit(conn, cw, "worker_view", worker_id)
        out = casework.worker_detail(conn, w)
        out["cases"] = casework.list_cases(conn, casework.cw_org(cw), worker_id=worker_id)
        return out


@router.post("/casework/workers/{worker_id}/reveal-phone")
def reveal_phone(worker_id: int, request: Request):
    cw = _cw(request)
    with db.get_conn() as conn:
        w = casework.require_link(conn, worker_id, cw)
        casework.audit(conn, cw, "phone_reveal", worker_id)
        return {"phone": w.get("phone")}


@router.get("/casework/access-log")
def access_log(request: Request, limit: int = 50):
    cw = _cw(request)
    with db.get_conn() as conn:
        return conn.execute("SELECT * FROM casework_access_log WHERE org_id=? ORDER BY id DESC LIMIT ?",
                            (casework.cw_org(cw), max(1, min(limit, 500)))).fetchall()


# ------------------------------------------------------------------ voice tools

def _lang(worker: dict, args: dict) -> str:
    return args.get("language") or worker["language"]


def _request_help_preview(conn, worker: dict, args: dict) -> dict:
    lang = _lang(worker, args)
    flags = casework.get_flags(conn, worker["id"])
    if flags["bonded"]:
        return {"ok": True, "speak": casework_text.speak("bonded", lang), "ui": {"go": "complaint"},
                "data": {"bonded": True}}
    links = casework.active_links(conn, worker["id"])
    if not links:
        return {"ok": False, "speak": casework_text.speak("no_link", lang), "ui": {"go": "help"},
                "data": {"error": "no_link"}}
    amount = casework.claim_amount(ledger.summary(conn, worker))
    name = links[0].get("org_name") or casework.org_name(conn, links[0]["org_id"])
    return {"ok": True,
            "speak": casework_text.speak("confirm", lang, org=name, amt=i18n.num(amount)),
            "data": {"needs_confirmation": True, "amount": amount, "org": name,
                     "pending": {"tool": "request_help",
                                 "args": {"org_id": links[0]["org_id"], "note": args.get("note"),
                                          "language": lang}}}}


def _request_help_commit(conn, worker: dict, args: dict) -> dict:
    lang = _lang(worker, args)
    org = args.get("org_id")
    if not org or not casework.is_linked(conn, worker["id"], org):
        return {"ok": False, "speak": casework_text.speak("no_link", lang), "ui": {"go": "help"},
                "data": {"error": "no_link"}}
    case = casework.create_case(conn, worker, org, worker["name"], source="worker", note=args.get("note"))
    return {"ok": True,
            "speak": casework_text.speak("requested", lang, org=casework.org_name(conn, org),
                                         amt=i18n.num(case["claimed_amount"])),
            "ui": {"go": "help"}, "data": {"case_id": case["id"], "claimed_amount": case["claimed_amount"]}}


def _get_case_status(conn, worker: dict, args: dict) -> dict:
    lang = _lang(worker, args)
    cases = casework.worker_cases(conn, worker["id"], lang)
    if not cases:
        return {"ok": True, "speak": casework_text.speak("no_case", lang), "ui": {"go": "help"},
                "data": {"cases": []}}
    c = cases[0]
    return {"ok": True,
            "speak": casework_text.speak("status", lang, org=c["org_name"], status=c["status_text"],
                                         c=i18n.num(c["claimed_amount"]), r=i18n.num(c["recovered_amount"])),
            "ui": {"go": "help"},
            "data": {"case_id": c["id"], "status": c["status"], "claimed_amount": c["claimed_amount"],
                     "recovered_amount": c["recovered_amount"]}}


def _prepare_claim(conn, worker: dict, args: dict) -> dict:
    lang = _lang(worker, args)
    bonded = casework.get_flags(conn, worker["id"])["bonded"]
    return {"ok": True, "speak": casework_text.speak("bonded" if bonded else "claim", lang),
            "ui": {"go": "complaint"}, "data": {"bonded": bonded}}


def _find_help(conn, worker: dict, args: dict) -> dict:
    lang = _lang(worker, args)
    city = wages.city_info(args.get("city") or worker["city"])["name"]
    return {"ok": True, "speak": casework_text.speak("find_help", lang, city=city), "ui": {"go": "help"},
            "data": {"city": city, "items": casework.referrals_for(city)}}


_NO_ARGS = {"type": "object", "properties": {}, "required": []}

agent_tools.register(agent_tools.Tool(
    name="request_help",
    description="The worker asks a linked helpdesk for help recovering unpaid wages ('I need help with my "
                "wages'). Creates or updates a case for the claim amount from the ledger. Read the amount "
                "back and wait for a yes before sending. If the worker mentions confinement, held documents "
                "or an unpayable debt, this speaks the bonded-labour route instead.",
    parameters={"type": "object", "properties": {"note": {"type": "string",
                                                          "description": "optional note for the caseworker"}},
                "required": []},
    handler=_request_help_preview, commit=_request_help_commit, confirm=True,
    examples=["Mujhe apni mazdoori ke liye madad chahiye", "मुझे मजदूरी के लिए मदद चाहिए",
              "எனக்கு ஊதியத்திற்கு உதவி வேண்டும்", "I need help with my wages"],
))

agent_tools.register(agent_tools.Tool(
    name="get_case_status",
    description="Tell the worker the status of their help request / case with the helpdesk, the amount "
                "claimed and the amount recovered so far.",
    parameters=_NO_ARGS, handler=_get_case_status,
    examples=["Mera case kahan tak pahuncha?", "मेरे केस का क्या हुआ?", "What is the status of my case?"],
))

agent_tools.register(agent_tools.Tool(
    name="prepare_claim",
    description="Open the worker's wage claim application (Section 45, Code on Wages) so they can print or "
                "share it.",
    parameters=_NO_ARGS, handler=_prepare_claim,
    examples=["Mera claim form taiyaar karo", "मेरा दावा तैयार करो", "Prepare my wage claim"],
))

agent_tools.register(agent_tools.Tool(
    name="find_help",
    description="Tell the worker where to get help in their city: India Labourline, the District Legal "
                "Services Authority (free legal aid) and the state labour department.",
    parameters={"type": "object", "properties": {"city": {"type": "string"}}, "required": []},
    handler=_find_help,
    examples=["Madad kahan milegi?", "मदद कहाँ मिलेगी?", "Where can I get help?"],
))
