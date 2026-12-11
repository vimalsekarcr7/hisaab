"""Feature router: "Who is my contractor?" identity card + evidence-strength meter.

  GET   /api/proof/engagements/{id}              card + meter (owner, or a caseworker with a consented link: masked)
  PATCH /api/proof/engagements/{id}/contractor   edit the identity fields (owner only)
  GET   /api/proof/workers/{worker_id}           level per engagement (for the ledger pill)

Voice tools: get_proof_strength, set_contractor_phone, set_principal_employer.
Hooks: complaint_sections (the 'Who the employer is' + 'Proof attached' section).
"""
from typing import Optional

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, ConfigDict

from .. import agent_tools, auth, db, engagements, hooks, i18n, ledger_text, proof, proof_voice
from ..proof_text import T, all_langs

router = APIRouter()


class ContractorIn(BaseModel):
    model_config = ConfigDict(extra="ignore")
    contractor_name: Optional[str] = None
    contractor_phone: Optional[str] = None
    contractor_upi_name: Optional[str] = None
    contractor_upi_id: Optional[str] = None
    contractor_firm: Optional[str] = None
    contractor_licence_no: Optional[str] = None
    principal_employer: Optional[str] = None
    principal_employer_address: Optional[str] = None
    site_rera_no: Optional[str] = None
    site_address: Optional[str] = None
    site_name: Optional[str] = None
    wage_rate: Optional[float] = None


def _eng_row(conn, eid: int) -> dict:
    row = conn.execute("SELECT * FROM engagements WHERE id=?", (eid,)).fetchone()
    if not row:
        raise HTTPException(404, "engagement not found")
    return row


def _viewer(request: Request) -> str:
    p = auth.principal(request)
    return "caseworker" if p and p["kind"] == "caseworker" else "owner"


@router.get("/proof/ping")
def ping():
    return {"module": "proof", "ok": True}


@router.get("/proof/engagements/{eid}")
def get_card(eid: int, request: Request, lang: Optional[str] = None):
    with db.get_conn() as conn:
        eng = _eng_row(conn, eid)
        auth.require_worker_access(request, eng["worker_id"])
        worker = db.get_worker(conn, eng["worker_id"])
        return proof.card(conn, worker, eng, _viewer(request), lang if lang in i18n.LANG_SHORT else None)


@router.patch("/proof/engagements/{eid}/contractor")
def patch_contractor(eid: int, body: ContractorIn, request: Request, lang: Optional[str] = None):
    with db.get_conn() as conn:
        eng = _eng_row(conn, eid)
        auth.require_worker_self(request, eng["worker_id"])
        worker = db.get_worker(conn, eng["worker_id"])
        data = body.model_dump(exclude_unset=True)
        row = proof.update_identity(conn, worker, eid, data)
        return proof.card(conn, worker, row, "owner", lang if lang in i18n.LANG_SHORT else None)


@router.get("/proof/workers/{worker_id}")
def worker_levels(worker_id: int, request: Request, lang: Optional[str] = None):
    auth.require_worker_access(request, worker_id)
    with db.get_conn() as conn:
        worker = db.get_worker(conn, worker_id)
        if not worker:
            raise HTTPException(404, "worker not found")
        return {"engagements": proof.levels_for_worker(conn, worker, lang if lang in i18n.LANG_SHORT else None)}


# ------------------------------------------------------------------ hooks

hooks.complaint_sections.append(proof.complaint_section)


# ------------------------------------------------------------------ voice tools

def _lang(worker: dict, args: dict) -> str:
    return args.get("language") or worker["language"]


def _pick_engagement(conn, worker: dict, args: dict) -> Optional[dict]:
    """engagement_id, else a contractor named in the worker's words, else the current / only / latest one."""
    if args.get("engagement_id"):
        return engagements.get(conn, worker["id"], args["engagement_id"])
    rows = engagements.list_for(conn, worker["id"])
    text = args.get("transcript") or args.get("contractor") or ""
    if text:
        keys = {engagements.sound_key(t) for t in text.split()} - {""}
        low = {t.casefold() for t in text.split()}
        for e in reversed(rows):
            first = (engagements.norm_name(e.get("contractor_name")) or "").split(" ")[0]
            if first and (first in low or (len(engagements.sound_key(first)) >= 2
                                           and engagements.sound_key(first) in keys)):
                return e
    cur = engagements.current(conn, worker["id"])
    if cur:
        return cur
    active = [e for e in rows if e["status"] == "active"]
    return (active or rows or [None])[-1]


def _ask(lang: str) -> str:
    s = i18n.short(lang)
    return i18n.CONFIRM[s if s in i18n.CONFIRM else "en"]["ask"]


def _strength(conn, worker, args):
    lang = _lang(worker, args)
    eng = _pick_engagement(conn, worker, args)
    if not eng:
        return {"ok": False, "speak": ledger_text.tt(lang, "no_eng"), "data": {"error": "no_engagement"}}
    a = proof.assess(conn, worker, eng, lang)
    return {"ok": True, "speak": a["speak"], "ui": {"go": "proof", "engagement_id": eng["id"]},
            "data": {"engagement_id": eng["id"], "score": a["score"], "level": a["level"], "top": a["top"]}}


def _phone_preview(conn, worker, args):
    lang = _lang(worker, args)
    eng = _pick_engagement(conn, worker, args)
    if not eng:
        return {"ok": False, "speak": ledger_text.tt(lang, "no_eng"), "data": {"error": "no_engagement"}}
    try:
        from .. import number_words  # fix5: digits said as words
        phone = (number_words.parse_phone(str(args.get("phone") or "")) or number_words.parse_phone(args.get("transcript") or "")
                 or proof.norm_phone(args.get("phone") or proof_voice.digits_in(args.get("transcript") or "")))
    except ValueError:
        phone = None
    if not phone:
        return {"ok": False, "speak": T("v_bad_phone", lang), "data": {"error": "bad_phone"}}
    who = ledger_text.who(lang, eng)
    spoken = " ".join(phone[:5]) + ", " + " ".join(phone[5:])
    return {"ok": True, "speak": T("v_phone_read", lang, who=who, digits=spoken) + " " + _ask(lang),
            "data": {"engagement_id": eng["id"], "needs_confirmation": True,
                     "pending": {"tool": "set_contractor_phone",
                                 "args": {"engagement_id": eng["id"], "phone": phone, "language": lang}}}}


def _phone_commit(conn, worker, args):
    lang = _lang(worker, args)
    eng = engagements.get(conn, worker["id"], args.get("engagement_id"))
    if not eng:
        return {"ok": False, "speak": ledger_text.tt(lang, "no_eng"), "data": {"error": "no_engagement"}}
    try:
        row = proof.update_identity(conn, worker, eng["id"], {"contractor_phone": args.get("phone")})
    except Exception:
        return {"ok": False, "speak": T("v_bad_phone", lang), "data": {"error": "bad_phone"}}
    return {"ok": True, "speak": T("v_saved", lang), "ui": {"go": "proof", "engagement_id": row["id"]},
            "data": {"engagement_id": row["id"]}}


def _employer_preview(conn, worker, args):
    lang = _lang(worker, args)
    eng = _pick_engagement(conn, worker, args)
    if not eng:
        return {"ok": False, "speak": ledger_text.tt(lang, "no_eng"), "data": {"error": "no_engagement"}}
    name = " ".join(str(args.get("principal_employer") or "").split())
    if len(name) < 2:
        return {"ok": False, "speak": T("v_need_name", lang), "data": {"error": "need_name"}}
    return {"ok": True, "speak": T("v_emp_read", lang, name=name) + " " + _ask(lang),
            "data": {"engagement_id": eng["id"], "needs_confirmation": True,
                     "pending": {"tool": "set_principal_employer",
                                 "args": {"engagement_id": eng["id"], "principal_employer": name,
                                          "language": lang}}}}


def _employer_commit(conn, worker, args):
    lang = _lang(worker, args)
    eng = engagements.get(conn, worker["id"], args.get("engagement_id"))
    if not eng:
        return {"ok": False, "speak": ledger_text.tt(lang, "no_eng"), "data": {"error": "no_engagement"}}
    try:
        row = proof.update_identity(conn, worker, eng["id"], {"principal_employer": args.get("principal_employer")})
    except Exception:
        return {"ok": False, "speak": T("v_need_name", lang), "data": {"error": "need_name"}}
    return {"ok": True, "speak": T("v_saved", lang), "ui": {"go": "proof", "engagement_id": row["id"]},
            "data": {"engagement_id": row["id"]}}


agent_tools.register(agent_tools.Tool(
    name="get_proof_strength",
    description="Tell the worker how strong their proof of employment is (strong / fair / weak) and the single "
                "most useful thing still missing (contractor phone, site board photo, UPI receipt, co-worker "
                "confirmation...). Opens the 'Who is my contractor?' screen. Use for 'how strong is my proof', "
                "'mera saboot kitna pakka hai'.",
    parameters={"type": "object", "properties": {"contractor": {"type": "string"},
                                                 "engagement_id": {"type": "integer"}}, "required": []},
    handler=_strength, group="evidence",
    examples=["मेरा सबूत कितना पक्का है?", "How strong is my proof?", "আমার প্রমাণ কতটা মজবুত?",
              "என் ஆதாரம் எவ்வளவு வலுவானது?"]))

agent_tools.register(agent_tools.Tool(
    name="set_contractor_phone",
    description="Save the contractor's mobile number on the current (or named) engagement. Read the number "
                "back and wait for a yes. Pass the 10 digits in `phone`.",
    parameters={"type": "object", "properties": {"phone": {"type": "string", "description": "10-digit mobile"},
                                                 "contractor": {"type": "string"},
                                                 "engagement_id": {"type": "integer"}}, "required": ["phone"]},
    handler=_phone_preview, commit=_phone_commit, confirm=True, group="evidence",
    examples=["Suresh का नंबर 9845000000 है", "Suresh's number is 98450 00000", "সুরেশের নম্বর 9845000000"]))

agent_tools.register(agent_tools.Tool(
    name="set_principal_employer",
    description="Save the name of the company or builder who owns the project (the principal employer) on the "
                "current (or named) engagement. Read the name back and wait for a yes.",
    parameters={"type": "object", "properties": {"principal_employer": {"type": "string"},
                                                 "contractor": {"type": "string"},
                                                 "engagement_id": {"type": "integer"}},
                "required": ["principal_employer"]},
    handler=_employer_preview, commit=_employer_commit, confirm=True, group="evidence",
    examples=["कंपनी का नाम Nirmaan Homes है", "The builder's name is Nirmaan Homes", "बिल्डर का नाम बताता हूँ"]))
