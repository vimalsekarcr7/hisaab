"""Feature router: smarter ledger (engagements, money-flow entries, overdue wages, settlement).
Mounted under /api by main.py. Also registers the ledger voice tools at import time."""
from datetime import date
from typing import Optional

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, ConfigDict

from .. import agent_tools, auth, balance, db, engagements, i18n, ledger, ledger_text
from .. import languages  # lang: registry + fallback chain

router = APIRouter()


# ------------------------------------------------------------------ models

class EngagementIn(BaseModel):
    model_config = ConfigDict(extra="ignore")
    contractor_name: Optional[str] = None
    contractor_phone: Optional[str] = None
    principal_employer: Optional[str] = None
    site_name: Optional[str] = None
    site_address: Optional[str] = None
    site_lat: Optional[float] = None
    site_lng: Optional[float] = None
    wage_rate: Optional[float] = None
    rate_unit: Optional[str] = None
    piece_unit: Optional[str] = None
    piece_basis: Optional[float] = None
    wage_period: Optional[str] = None
    start_date: Optional[str] = None
    end_date: Optional[str] = None
    status: Optional[str] = None
    make_current: Optional[bool] = True


class SettlementIn(BaseModel):
    end_date: Optional[str] = None
    received: float = 0
    transcript: str = ""
    language: Optional[str] = None


def _worker(conn, request: Request, worker_id: int) -> dict:
    auth.require_worker_access(request, worker_id)
    w = db.get_worker(conn, worker_id)
    if not w:
        raise HTTPException(404, "worker not found")
    return w


def _eng_or_404(conn, worker_id: int, eid: int) -> dict:
    e = engagements.get(conn, worker_id, eid)
    if not e:
        raise HTTPException(404, "engagement not found")
    return e


def _given(body: BaseModel) -> dict:
    return {k: v for k, v in body.model_dump().items() if k in body.model_fields_set and k != "make_current"}


# ------------------------------------------------------------------ REST

@router.get("/ledger/ping")
def ping():
    return {"module": "ledger_ext", "ok": True}


@router.get("/workers/{worker_id}/engagements")
def list_engagements(worker_id: int, request: Request):
    with db.get_conn() as conn:
        w = _worker(conn, request, worker_id)
        snap = engagements.snapshot(conn, w)
        return {"engagements": snap["engagements"], "current_engagement_id": snap["current_engagement_id"],
                "overall": snap["overall"]}


@router.post("/workers/{worker_id}/engagements")
def create_engagement(worker_id: int, body: EngagementIn, request: Request):
    with db.get_conn() as conn:
        w = _worker(conn, request, worker_id)
        eng = engagements.create(conn, w["id"], _given(body), make_current=bool(body.make_current))
        return eng


@router.get("/workers/{worker_id}/engagements/{eid}")
def get_engagement(worker_id: int, eid: int, request: Request):
    with db.get_conn() as conn:
        w = _worker(conn, request, worker_id)
        _eng_or_404(conn, w["id"], eid)
        return engagements.item_for(engagements.snapshot(conn, w), eid)


@router.patch("/workers/{worker_id}/engagements/{eid}")
def patch_engagement(worker_id: int, eid: int, body: EngagementIn, request: Request):
    with db.get_conn() as conn:
        w = _worker(conn, request, worker_id)
        _eng_or_404(conn, w["id"], eid)
        return engagements.update(conn, w["id"], eid, _given(body))


@router.delete("/workers/{worker_id}/engagements/{eid}")
def delete_engagement(worker_id: int, eid: int, request: Request):
    with db.get_conn() as conn:
        w = _worker(conn, request, worker_id)
        _eng_or_404(conn, w["id"], eid)
        used = conn.execute("SELECT COUNT(*) AS n FROM entries WHERE engagement_id=? AND worker_id=?",
                            (eid, w["id"])).fetchone()["n"]
        if used:   # entries are hash-chained: never orphan them
            raise HTTPException(409, "engagement has ledger entries; mark it as left instead")
        conn.execute("DELETE FROM engagements WHERE id=? AND worker_id=?", (eid, w["id"]))
        return {"deleted": eid}


@router.post("/workers/{worker_id}/engagements/{eid}/current")
def make_current(worker_id: int, eid: int, request: Request):
    with db.get_conn() as conn:
        w = _worker(conn, request, worker_id)
        e = _eng_or_404(conn, w["id"], eid)
        if e["status"] != "active":
            raise HTTPException(409, "only an active engagement can be current")
        return engagements.set_current(conn, w["id"], eid)


@router.get("/workers/{worker_id}/engagements/{eid}/balance")
def engagement_balance(worker_id: int, eid: int, request: Request):
    with db.get_conn() as conn:
        w = _worker(conn, request, worker_id)
        _eng_or_404(conn, w["id"], eid)
        return engagements.item_for(engagements.snapshot(conn, w), eid)


@router.get("/workers/{worker_id}/engagements/{eid}/settlement")
def settlement_preview(worker_id: int, eid: int, request: Request, end_date: Optional[str] = None):
    with db.get_conn() as conn:
        w = _worker(conn, request, worker_id)
        _eng_or_404(conn, w["id"], eid)
        if end_date:
            try:
                date.fromisoformat(end_date)
            except ValueError:
                raise HTTPException(422, "end_date must be YYYY-MM-DD")
        return engagements.settlement_preview(conn, w, eid, end_date)


@router.post("/workers/{worker_id}/engagements/{eid}/settlement")
def settlement_commit(worker_id: int, eid: int, body: SettlementIn, request: Request):
    with db.get_conn() as conn:
        w = _worker(conn, request, worker_id)
        e = _eng_or_404(conn, w["id"], eid)
        if e["status"] == "settled":
            raise HTTPException(409, "already settled")
        if body.end_date:
            try:
                date.fromisoformat(body.end_date)
            except ValueError:
                raise HTTPException(422, "end_date must be YYYY-MM-DD")
        if body.received < 0:
            raise HTTPException(422, "received must be >= 0")
        return engagements.settlement_commit(conn, w, eid, body.end_date, body.received,
                                             body.transcript, body.language)


@router.get("/workers/{worker_id}/overdue")
def overdue(worker_id: int, request: Request):
    with db.get_conn() as conn:
        w = _worker(conn, request, worker_id)
        return engagements.snapshot(conn, w)["overdue"]


@router.get("/workers/{worker_id}/advances")
def advances(worker_id: int, request: Request):
    with db.get_conn() as conn:
        w = _worker(conn, request, worker_id)
        return engagements.snapshot(conn, w)["advances"]


@router.get("/workers/{worker_id}/balance")
def overall_balance(worker_id: int, request: Request):
    with db.get_conn() as conn:
        w = _worker(conn, request, worker_id)
        snap = engagements.snapshot(conn, w)
        return {"overall": snap["overall"], "engagements": snap["engagements"], "overdue": snap["overdue"],
                "advances": snap["advances"], "current_engagement_id": snap["current_engagement_id"]}


# ------------------------------------------------------------------ voice tools

_MONEY = {"type": "number", "description": "rupees"}
_WHO = {"contractor": {"type": "string", "description": "contractor's name, if the worker said it"},
        "site": {"type": "string", "description": "site name, if said"},
        "date": {"type": "string", "description": "YYYY-MM-DD, default today"}}


def _lang(worker: dict, args: dict) -> str:
    l = args.get("language")
    return l if l in {x["code"] for x in i18n.WORKER_LANGUAGES} else worker["language"]


def _amount(args: dict) -> float:
    try:
        return float(args.get("amount") or 0)
    except (TypeError, ValueError):
        return 0.0


def _entry_data(worker: dict, etype: str, args: dict) -> dict:
    d = {"entry_type": etype, "work_date": args.get("date") or date.today().isoformat(),
         "contractor": args.get("contractor"), "site": args.get("site"),
         "transcript": args.get("transcript") or "", "language": _lang(worker, args),
         "notes": args.get("notes")}
    if args.get("engagement_id"):
        d["engagement_id"] = args["engagement_id"]
    if args.get("amount") is not None:
        d["amount"] = _amount(args)
    if args.get("reason"):
        d["meta"] = {"reason": args["reason"]}
    if etype == "payment":  # utr: a reference number said with the payment (tool argument, else from the words)
        from .. import utr as _utr
        u = args.get("utr") or _utr.find(args.get("transcript"))
        if u:
            d["utr"] = u
    return d


def _who_name(conn, worker: dict, data: dict) -> Optional[str]:
    eng = (engagements.get(conn, worker["id"], data["engagement_id"]) if data.get("engagement_id")
           else engagements.find_match(conn, worker["id"], data.get("contractor"), data.get("site")))
    return (eng and (eng["contractor_name"] or eng["site_name"])) or data.get("contractor")


def _make_money_tool(name: str, etype: str, description: str, examples: list, extra_props: dict = None):
    needs_amount = etype in ("payment", "advance", "kharchi", "deduction", "withheld")

    def preview(conn, worker, args):
        lang = _lang(worker, args)
        if needs_amount and _amount(args) <= 0:
            return {"ok": False, "speak": ledger_text.tt(lang, "need_amount"), "data": {"missing": ["amount"]}}
        data = _entry_data(worker, etype, args)
        try:
            ledger.validate_entry(data)
        except HTTPException as e:
            return {"ok": False, "speak": ledger_text.tt(lang, "need_amount"), "data": {"error": str(e.detail)}}
        who = _who_name(conn, worker, data)
        return {"ok": True, "speak": ledger_text.read_back(lang, etype, data, who),
                "data": {"draft": data, "needs_confirmation": True,
                         "pending": {"tool": name, "args": {**args, "language": lang}}}}

    def commit(conn, worker, args):
        lang = _lang(worker, args)
        data = _entry_data(worker, etype, args)
        saved = ledger.save_entry(conn, worker, data)
        snap = engagements.snapshot(conn, worker)
        item = engagements.item_for(snap, saved.get("engagement_id")) if saved.get("engagement_id") else None
        tail = item["spoken"] if item else ""
        ui = {"go": "ledger"}
        if etype == "told_to_leave" and saved.get("engagement_id"):
            ui = {"go": "settlement", "engagement_id": saved["engagement_id"]}
        speak = " ".join(x for x in (ledger_text.tt(lang, "saved"), tail) if x)
        return {"ok": True, "speak": speak, "ui": ui,
                "data": {"entry": saved, "balance": item["balance"] if item else snap["overall"]}}

    props = {"amount": _MONEY, "reason": {"type": "string"}, **_WHO, **(extra_props or {})}
    if not needs_amount:
        props.pop("amount")
        props.pop("reason")
    return agent_tools.register(agent_tools.Tool(
        name=name, description=description + " Always read it back and wait for a yes before saving.",
        parameters={"type": "object", "properties": props, "required": ["amount"] if needs_amount else []},
        handler=preview, commit=commit, confirm=True, examples=examples))


_make_money_tool("record_payment", "payment",
                 "Record money the worker received on a day other than the work day (a payment from the contractor). "
                 "If the worker says a UPI reference / UTR number, pass it in `utr` (digits only, never invent one).",
                 ["Suresh ne 500 diye", "सुरेश ने आज 1000 रुपये दिए", "Contractor paid me 800", "आज 400 मिले, UTR 4123 4567 8901"],
                 extra_props={"utr": {"type": "string", "description": "UPI reference / UTR exactly as said, only if said"}})  # pdflink-utr
_make_money_tool("record_advance", "advance",
                 "Record an advance (peshgi) the worker took from the contractor.",
                 ["500 advance liya", "पेशगी 1000 ली", "I took an advance of 2000"])
_make_money_tool("record_kharchi", "kharchi",
                 "Record kharchi: small cash the worker took for daily expenses, adjusted against wages.",
                 ["Aaj 200 kharchi liya", "खर्ची 100 ली", "Took 150 for expenses"])
_make_money_tool("record_deduction", "deduction",
                 "Record money the contractor deducted from wages (katauti). Include the reason if said.",
                 ["Thekedar ne 300 kaat liye", "कटौती 200 रुपये, खाने के", "300 was deducted for tools"])
_make_money_tool("report_no_work", "no_work",
                 "Record that the worker turned up but no work was given today (aaj kaam nahi mila).",
                 ["Aaj kaam nahi mila", "आज काम नहीं मिला", "There was no work today"])
_make_money_tool("report_told_to_leave", "told_to_leave",
                 "Record that the contractor or employer told the worker to leave / sacked them (nikal diya). "
                 "This ends the engagement and starts the 2-working-day payment clock.",
                 ["Mujhe kaam se nikal diya", "ठेकेदार ने निकाल दिया", "I was told to leave the site"])


def _find_engagement(conn, worker: dict, args: dict) -> Optional[dict]:
    if args.get("engagement_id"):
        return engagements.get(conn, worker["id"], args["engagement_id"])
    if args.get("contractor") or args.get("site"):
        found = engagements.find_match(conn, worker["id"], args.get("contractor"), args.get("site"))
        if found:
            return found
        # a left engagement can still be asked about
        c, s = engagements.norm_name(args.get("contractor")), engagements.norm_name(args.get("site"))
        for e in reversed(engagements.list_for(conn, worker["id"])):
            if (not c or engagements._same(c, engagements.norm_name(e["contractor_name"]))) and \
               (not s or engagements._same(s, engagements.norm_name(e["site_name"]))):
                return e
        return None
    cur = engagements.current(conn, worker["id"])
    if cur:
        return cur
    rows = engagements.list_for(conn, worker["id"])
    return rows[-1] if len(rows) == 1 else None


def _set_current(conn, worker, args):
    lang = _lang(worker, args)
    eng = _find_engagement(conn, worker, args)
    if not eng or eng["status"] != "active":
        return {"ok": False, "speak": ledger_text.tt(lang, "no_eng"), "data": {"error": "no_engagement"}}
    engagements.set_current(conn, worker["id"], eng["id"])
    return {"ok": True, "speak": ledger_text.tt(lang, "cur_set", who=ledger_text.who(lang, eng)),
            "ui": {"go": "ledger"}, "data": {"engagement_id": eng["id"]}}


agent_tools.register(agent_tools.Tool(
    name="set_current_engagement",
    description="Set which contractor/site the worker is currently working for (new entries attach to it).",
    parameters={"type": "object", "properties": {"contractor": {"type": "string"}, "site": {"type": "string"},
                                                 "engagement_id": {"type": "integer"}}, "required": []},
    handler=_set_current,
    examples=["Ab main Ramesh ke saath kaam kar raha hoon", "अब सरजापुर साइट पर काम है"]))

_FIELD_LABEL = {
    "wage_rate": {"hi": "मजदूरी", "bn": "মজুরি", "od": "ମଜୁରି", "ta": "கூலி", "te": "కూలి", "kn": "ಕೂಲಿ",
                  "ml": "കൂലി", "en": "wage"},
    "wage_period": {"hi": "भुगतान", "bn": "পেমেন্ট", "od": "ଦେୟ", "ta": "பணம் வழங்கல்", "te": "చెల్లింపు",
                    "kn": "ಪಾವತಿ", "ml": "പേയ്മെന്റ്", "en": "pay period"},
    "contractor_phone": {"hi": "फ़ोन", "bn": "ফোন", "od": "ଫୋନ୍", "ta": "போன்", "te": "ఫోన్", "kn": "ಫೋನ್",
                         "ml": "ഫോൺ", "en": "phone"},
    "principal_employer": {"hi": "मालिक/बिल्डर", "bn": "মালিক/বিল্ডার", "od": "ମାଲିକ/ବିଲ୍ଡର", "ta": "முதலாளி/பில்டர்",
                           "te": "యజమాని/బిల్డర్", "kn": "ಮಾಲೀಕ/ಬಿಲ್ಡರ್", "ml": "ഉടമ/ബിൽഡർ", "en": "employer"},
    "site_address": {"hi": "पता", "bn": "ঠিকানা", "od": "ଠିକଣା", "ta": "முகவரி", "te": "చిరునామా",
                     "kn": "ವಿಳಾಸ", "ml": "വിലാസം", "en": "address"},
    "rate_unit": {"hi": "दर", "bn": "হার", "od": "ହାର", "ta": "விகிதம்", "te": "రేటు", "kn": "ದರ", "ml": "നിരക്ക്", "en": "rate"},
}
_UPDATABLE = ("contractor_phone", "principal_employer", "site_address", "wage_rate", "rate_unit",
              "piece_unit", "piece_basis", "wage_period", "contractor_name", "site_name")


def _changes(args: dict) -> dict:
    return {k: args[k] for k in _UPDATABLE if args.get(k) not in (None, "")}


def _update_preview(conn, worker, args):
    lang = _lang(worker, args)
    eng = _find_engagement(conn, worker, args)
    ch = _changes(args)
    if not eng or not ch:
        return {"ok": False, "speak": ledger_text.tt(lang, "no_eng"), "data": {"error": "no_engagement_or_fields"}}
    try:
        engagements.clean_fields(ch)
    except HTTPException as e:
        return {"ok": False, "speak": str(e.detail), "data": {"error": str(e.detail)}}
    s = i18n.short(lang)
    bits = [f"{_FIELD_LABEL.get(k, {}).get(s) or _FIELD_LABEL.get(k, {}).get('en') or k} {v}" for k, v in ch.items()]
    ask = i18n.CONFIRM[s if s in i18n.CONFIRM else "en"]["ask"]
    speak = f"{ledger_text.who(lang, eng)}: " + ", ".join(bits) + ". " + ask
    return {"ok": True, "speak": speak, "data": {"changes": ch, "engagement_id": eng["id"],
            "pending": {"tool": "update_engagement_details", "args": {**ch, "engagement_id": eng["id"],
                                                                     "language": lang}}}}


def _update_commit(conn, worker, args):
    lang = _lang(worker, args)
    eng = _find_engagement(conn, worker, {"engagement_id": args.get("engagement_id")})
    if not eng:
        return {"ok": False, "speak": ledger_text.tt(lang, "no_eng"), "data": {"error": "no_engagement"}}
    row = engagements.update(conn, worker["id"], eng["id"], _changes(args))
    return {"ok": True, "speak": ledger_text.tt(lang, "updated", who=ledger_text.who(lang, row)),
            "ui": {"go": "ledger"}, "data": {"engagement": row}}


agent_tools.register(agent_tools.Tool(
    name="update_engagement_details",
    description="Update details of the current (or named) contractor/site: contractor phone, principal "
                "employer, site address, wage rate (rupees per day, or per piece with rate_unit=piece), "
                "wage_period (daily, weekly, fortnightly, monthly).",
    parameters={"type": "object", "properties": {
        "contractor": {"type": "string", "description": "which engagement (optional, default current)"},
        "site": {"type": "string"}, "engagement_id": {"type": "integer"},
        "contractor_phone": {"type": "string"}, "principal_employer": {"type": "string"},
        "site_address": {"type": "string"}, "wage_rate": {"type": "number"},
        "rate_unit": {"type": "string", "enum": ["day", "piece"]}, "piece_unit": {"type": "string"},
        "piece_basis": {"type": "number", "description": "pieces the rate is for, e.g. 1000 bricks"},
        "wage_period": {"type": "string", "enum": ["daily", "weekly", "fortnightly", "monthly"]}},
        "required": []},
    handler=_update_preview, commit=_update_commit, confirm=True,
    examples=["Thekedar ka number 98765 43210 hai", "Mazdoori 700 rupaye roz hai", "Payment weekly hota hai"]))


def _settle_preview(conn, worker, args):
    lang = _lang(worker, args)
    eng = _find_engagement(conn, worker, args)
    if not eng:
        return {"ok": False, "speak": ledger_text.tt(lang, "no_eng"), "data": {"error": "no_engagement"}}
    if eng["status"] == "settled":
        return {"ok": False, "speak": ledger_text.tt(lang, "nothing", who=ledger_text.who(lang, eng)),
                "data": {"error": "already_settled"}}
    prev = engagements.settlement_preview(conn, worker, eng["id"], args.get("date"))
    received = max(0.0, _amount({"amount": args.get("received")}))
    return {"ok": True, "speak": prev["spoken"] + " " + languages.pick(i18n.CONFIRM, lang, i18n.CONFIRM["en"])["ask"],
            "ui": {"go": "settlement", "engagement_id": eng["id"]},
            "data": {"settlement": prev, "needs_confirmation": True,
                     "pending": {"tool": "start_settlement", "args": {
                         "engagement_id": eng["id"], "date": prev["end_date"], "received": received,
                         "transcript": args.get("transcript") or "", "language": lang}}}}


def _settle_commit(conn, worker, args):
    lang = _lang(worker, args)
    eng = _find_engagement(conn, worker, {"engagement_id": args.get("engagement_id")})
    if not eng:
        return {"ok": False, "speak": ledger_text.tt(lang, "no_eng"), "data": {"error": "no_engagement"}}
    out = engagements.settlement_commit(conn, worker, eng["id"], args.get("date"), args.get("received") or 0,
                                        args.get("transcript") or "", lang)
    return {"ok": True, "speak": ledger_text.tt(lang, "saved") + " " + out["settlement"]["spoken"],
            "ui": {"go": "ledger"}, "data": out}


agent_tools.register(agent_tools.Tool(
    name="start_settlement",
    description="The worker is leaving a site / finishing with a contractor: show the final hisaab for that "
                "engagement (days, earned, paid, advances, owed, 2-working-day payment deadline, certificate "
                "reminder), and on a yes record the settlement and mark the engagement as left. `received` is "
                "money the worker is handed right now.",
    parameters={"type": "object", "properties": {
        "contractor": {"type": "string"}, "site": {"type": "string"}, "engagement_id": {"type": "integer"},
        "date": {"type": "string", "description": "last day of work YYYY-MM-DD, default today"},
        "received": {"type": "number", "description": "rupees received at settlement"}}, "required": []},
    handler=_settle_preview, commit=_settle_commit, confirm=True,
    examples=["Main yeh site chhod raha hoon", "यह काम छोड़ रहा हूँ, फाइनल हिसाब बताओ", "I am leaving this site"]))


def _eng_balance(conn, worker, args):
    lang = _lang(worker, args)
    snap = engagements.snapshot(conn, worker)
    eng = _find_engagement(conn, worker, args) if (args.get("contractor") or args.get("site")
                                                    or args.get("engagement_id")) else None
    if eng:
        item = engagements.item_for(snap, eng["id"])
        return {"ok": True, "speak": item["spoken"], "ui": {"go": "ledger"},
                "data": {"balance": item["balance"], "overdue": item["overdue"], "engagement_id": eng["id"]}}
    cur = snap["current_engagement_id"]
    item = engagements.item_for(snap, cur) if cur else None
    if item and len(snap["engagements"]) == 1:
        return {"ok": True, "speak": item["spoken"], "ui": {"go": "ledger"},
                "data": {"balance": item["balance"], "overdue": item["overdue"], "engagement_id": cur}}
    speak = " ".join(i["spoken"] for i in snap["engagements"]) or ledger_text.tt(lang, "nothing", who=ledger_text.who(lang))
    return {"ok": True, "speak": speak, "ui": {"go": "ledger"}, "data": {"overall": snap["overall"]}}


agent_tools.register(agent_tools.Tool(
    name="get_engagement_balance",
    description="Tell the worker what one contractor/site owes them (days worked, kharchi taken, overdue). "
                "Without a name: the current engagement, or every engagement.",
    parameters={"type": "object", "properties": {"contractor": {"type": "string"}, "site": {"type": "string"},
                                                 "engagement_id": {"type": "integer"}}, "required": []},
    handler=_eng_balance,
    examples=["Suresh ka kitna baaki hai?", "सुरेश पर मेरा कितना बाकी है", "What does Suresh owe me?"]))


def _list_overdue(conn, worker, args):
    snap = engagements.snapshot(conn, worker)
    od = snap["overdue"]
    return {"ok": True, "speak": od["spoken"], "ui": {"go": "ledger"},
            "data": {"amount": od["amount"], "claim_arises": od["claim_arises"],
                     "engagements": [{"engagement_id": r["engagement"]["id"], **r["overdue"]} for r in od["engagements"]]}}


agent_tools.register(agent_tools.Tool(
    name="list_overdue",
    description="List wages that are overdue under the Code on Wages (past the legal payment date), with the "
                "date the claim arose.",
    parameters={"type": "object", "properties": {}, "required": []},
    handler=_list_overdue,
    examples=["Kya mera paisa late hai?", "कौन सी मजदूरी लेट है", "Which of my wages are overdue?"]))
