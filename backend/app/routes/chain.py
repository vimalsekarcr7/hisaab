"""Feature router: contractor chain, what was promised, mukadam lump sums, bonded-labour signs. Mounted under /api.

  GET    /api/chain/ping
  GET    /api/workers/{id}/chain                       links + terms + alerts + red flags + lump sums (one call)
  POST   /api/workers/{id}/chain/links                 add a person to the chain
  PATCH  /api/workers/{id}/chain/links/{lid}           edit / move (position)
  DELETE /api/workers/{id}/chain/links/{lid}           remove (kept in history)
  GET    /api/workers/{id}/chain/terms                 the current "what was promised"
  PUT    /api/workers/{id}/chain/terms                 save new terms (writes a hash-chained note entry)
  POST   /api/workers/{id}/chain/terms/parse           sentence -> fields (no write)
  GET    /api/workers/{id}/chain/alerts                promised vs actual
  POST   /api/workers/{id}/chain/lumpsum/preview       who gets what from a mukadam lump sum (no write)
  POST   /api/workers/{id}/chain/lumpsum               save it (one team entry per day, per-member shares)
  POST   /api/workers/{id}/chain/lumpsum/parse         sentence -> total / people / days (no write)
  GET    /api/workers/{id}/chain/red-flags             bonded-labour screen state
  POST   /api/workers/{id}/chain/red-flags             record signs the worker reported
  POST   /api/workers/{id}/chain/red-flags/parse       sentence -> signs (no write)
Voice tools: log_mukadam_payment, record_hiring_terms, add_chain_link, show_chain, check_promised_vs_paid,
report_bonded_signs. Hooks: complaint section.
"""
from typing import Dict, List, Optional

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, ConfigDict

from .. import agent_tools, auth, chain, chain_rules, chain_text, db, hooks, i18n, ledger, number_words, voice_agent  # fix5: number_words
from ..chain_text import tt

router = APIRouter()

hooks.complaint_sections.append(chain.complaint_section)


class LinkIn(BaseModel):
    model_config = ConfigDict(extra="ignore")
    name: Optional[str] = None
    role: Optional[str] = None
    phone: Optional[str] = None
    how_paid: Optional[str] = None
    position: Optional[int] = None
    engagement_id: Optional[int] = None


class TermsIn(BaseModel):
    model_config = ConfigDict(extra="ignore")
    source_village: Optional[str] = None
    source_district: Optional[str] = None
    source_state: Optional[str] = None
    hired_on: Optional[str] = None
    recruiter_name: Optional[str] = None
    recruiter_role: Optional[str] = None
    promised_rate: Optional[float] = None
    rate_unit: Optional[str] = None
    advance_amount: Optional[float] = None
    repay_terms: Optional[str] = None
    food: Optional[str] = None
    food_deduction: Optional[float] = None
    room: Optional[str] = None
    travel: Optional[str] = None
    deductions_agreed: Optional[List[str]] = None
    pay_period: Optional[str] = None
    expected_days: Optional[int] = None
    note: Optional[str] = None
    engagement_id: Optional[int] = None
    transcript: Optional[str] = None


class TextIn(BaseModel):
    transcript: str = ""


class LumpIn(BaseModel):
    model_config = ConfigDict(extra="ignore")
    total: float = 0
    people: int = 0
    days: int = 1
    payer: Optional[str] = None
    members: List[str] = []
    member_ids: List[int] = []
    shares: Optional[Dict[str, float]] = None
    work_date: Optional[str] = None
    transcript: Optional[str] = None


class SignalsIn(BaseModel):
    model_config = ConfigDict(extra="ignore")
    signals: List[str] = []
    clear: bool = False


def _worker(conn, request: Request, worker_id: int) -> dict:
    auth.require_worker_access(request, worker_id)
    w = db.get_worker(conn, worker_id)
    if not w:
        raise HTTPException(404, "worker not found")
    return w


def _lumps(entries: list) -> list:
    out = []
    for e in entries:
        m = e.get("meta") if isinstance(e.get("meta"), dict) else {}
        if isinstance(m.get("lump"), dict):
            out.append({"entry_id": e["id"], "work_date": e["work_date"], "my_share": e["amount_paid"], **m["lump"],
                        "members": m.get("members") or []})
    return out


def overview(conn, w: dict) -> dict:
    lang = w["language"]
    eid = chain.current_engagement_id(conn, w["id"])
    entries = ledger.list_entries(conn, w["id"], newest_first=False)
    al = chain.alerts(conn, w, entries=entries)
    return {"engagement_id": eid,
            "links": [chain.link_view(r) for r in chain.list_links(conn, w["id"], eid)],
            "terms": chain.terms_view(chain.get_terms(conn, w["id"], eid), lang),
            "alerts": al["alerts"], "has_terms": al["has_terms"],
            "red_flags": chain.red_flags(conn, w), "lump_sums": _lumps(entries)[-20:],
            "roles": list(chain.ROLES), "how_paid": list(chain.HOW_PAID)}


@router.get("/chain/ping")
def ping():
    return {"module": "chain", "ok": True}


@router.get("/workers/{worker_id}/chain")
def get_chain(worker_id: int, request: Request):
    with db.get_conn() as conn:
        return overview(conn, _worker(conn, request, worker_id))


@router.post("/workers/{worker_id}/chain/links")
def add_link(worker_id: int, body: LinkIn, request: Request):
    with db.get_conn() as conn:
        w = _worker(conn, request, worker_id)
        r = chain.add_link(conn, w, body.model_dump(exclude_none=True))
        return chain.link_view(r)


@router.patch("/workers/{worker_id}/chain/links/{link_id}")
def patch_link(worker_id: int, link_id: int, body: LinkIn, request: Request):
    with db.get_conn() as conn:
        w = _worker(conn, request, worker_id)
        patch = {k: v for k, v in body.model_dump().items() if k in body.model_fields_set and k != "engagement_id"}
        return chain.link_view(chain.update_link(conn, w["id"], link_id, patch))


@router.delete("/workers/{worker_id}/chain/links/{link_id}")
def delete_link(worker_id: int, link_id: int, request: Request):
    with db.get_conn() as conn:
        w = _worker(conn, request, worker_id)
        return chain.link_view(chain.remove_link(conn, w["id"], link_id))


@router.get("/workers/{worker_id}/chain/terms")
def get_terms(worker_id: int, request: Request):
    with db.get_conn() as conn:
        w = _worker(conn, request, worker_id)
        return {"terms": chain.terms_view(chain.get_terms(conn, w["id"], chain.current_engagement_id(conn, w["id"])),
                                          w["language"])}


@router.put("/workers/{worker_id}/chain/terms")
def put_terms(worker_id: int, body: TermsIn, request: Request):
    with db.get_conn() as conn:
        w = _worker(conn, request, worker_id)
        data = body.model_dump(exclude_none=True)
        r = chain.save_terms(conn, w, data, transcript=data.pop("transcript", "") or "",
                             engagement_id=data.pop("engagement_id", None))
        return chain.terms_view(r, w["language"])


@router.post("/workers/{worker_id}/chain/terms/parse")
def parse_terms(worker_id: int, body: TextIn, request: Request):
    with db.get_conn() as conn:
        w = _worker(conn, request, worker_id)
        p = chain_rules.parse_terms(body.transcript)
        return {"fields": p, "looks_like_terms": chain_rules.looks_like_terms(body.transcript, p),
                "spoken": chain.terms_readback(p, w["language"]) if p else ""}


@router.get("/workers/{worker_id}/chain/alerts")
def get_alerts(worker_id: int, request: Request):
    with db.get_conn() as conn:
        return chain.alerts(conn, _worker(conn, request, worker_id))


@router.post("/workers/{worker_id}/chain/lumpsum/parse")
def parse_lump(worker_id: int, body: TextIn, request: Request):
    with db.get_conn() as conn:
        _worker(conn, request, worker_id)
        return {"fields": chain_rules.parse_lump(body.transcript)}


def _plan(conn, w: dict, body: LumpIn) -> dict:
    args = body.model_dump()
    if body.shares:
        args["shares"] = {str(k): v for k, v in body.shares.items()}
    try:
        return chain.plan_lump(conn, w, args)
    except HTTPException as e:
        if e.detail == "lump_need_names":
            raise HTTPException(422, tt(w["language"], "lump_need_names"))
        raise


@router.post("/workers/{worker_id}/chain/lumpsum/preview")
def lump_preview(worker_id: int, body: LumpIn, request: Request):
    with db.get_conn() as conn:
        w = _worker(conn, request, worker_id)
        plan = _plan(conn, w, body)
        return {"plan": plan, "spoken": chain.lump_readback(plan, w["language"])}


@router.post("/workers/{worker_id}/chain/lumpsum")
def lump_save(worker_id: int, body: LumpIn, request: Request):
    with db.get_conn() as conn:
        w = _worker(conn, request, worker_id)
        plan = _plan(conn, w, body)
        saved = chain.commit_lump(conn, w, plan, transcript=body.transcript or "")
        return {"plan": plan, "entries": saved, "spoken": tt(w["language"], "lump_saved")}


@router.get("/workers/{worker_id}/chain/red-flags")
def get_red_flags(worker_id: int, request: Request):
    with db.get_conn() as conn:
        w = _worker(conn, request, worker_id)
        out = chain.red_flags(conn, w)
        out["discreet"] = chain.discreet(conn, w["id"])
        return out


@router.post("/workers/{worker_id}/chain/red-flags")
def post_red_flags(worker_id: int, body: SignalsIn, request: Request):
    with db.get_conn() as conn:
        w = _worker(conn, request, worker_id)
        if body.clear:
            chain.clear_signals(conn, w["id"])
        elif body.signals:
            chain.add_signals(conn, w, body.signals)
        return chain.red_flags(conn, w)


@router.post("/workers/{worker_id}/chain/red-flags/parse")
def parse_red_flags(worker_id: int, body: TextIn, request: Request):
    with db.get_conn() as conn:
        _worker(conn, request, worker_id)
        return {"signals": chain_rules.parse_signals(body.transcript)}


# ------------------------------------------------------------------ voice tools

def _lang(worker: dict, args: dict) -> str:
    return args.get("language") or worker["language"]


def _lump_preview(conn, worker: dict, args: dict) -> dict:
    lang = _lang(worker, args)
    transcript = (args.get("transcript") or "").strip()
    p = chain_rules.parse_lump(transcript) if transcript else None
    a = {k: v for k, v in args.items() if v is not None}
    for src, dst in (("total", "total"), ("people", "people"), ("days", "days"), ("payer_name", "payer")):
        if p and p.get(src) is not None and a.get(dst) in (None, ""):
            a[dst] = p[src]
    if not a.get("total") or not a.get("people"):
        return {"ok": False, "speak": tt(lang, "lump_need_total"), "data": {"error": "need_total"}}
    try:
        plan = chain.plan_lump(conn, worker, a)
    except HTTPException as e:
        msg = tt(lang, "lump_need_names") if e.detail == "lump_need_names" else str(e.detail)
        return {"ok": False, "speak": msg, "ui": {"go": "team"} if e.detail == "lump_need_names" else {},
                "data": {"error": "lump_plan", "detail": str(e.detail)}}
    pending = {"total": plan["total"], "people": plan["people"], "days": plan["days"], "payer": plan["payer"],
               "member_ids": [x["member_id"] for x in plan["persons"] if x["member_id"]],
               "work_date": a.get("work_date"), "transcript": transcript, "language": lang,
               "shares": {x["key"]: x["total"] for x in plan["persons"]} if plan["custom"] else None}
    return {"ok": True, "speak": chain.lump_readback(plan, lang),
            "data": {"plan": plan, "needs_confirmation": True,
                     "pending": {"tool": "log_mukadam_payment", "args": pending}}}


def _lump_commit(conn, worker: dict, args: dict) -> dict:
    lang = _lang(worker, args)
    plan = chain.plan_lump(conn, worker, {k: v for k, v in args.items() if v is not None})
    saved = chain.commit_lump(conn, worker, plan, transcript=args.get("transcript") or "", lang=lang)
    return {"ok": True, "speak": tt(lang, "lump_saved"), "ui": {"go": "chain", "refresh": True},
            "data": {"entries": [e["id"] for e in saved], "plan": plan}}


agent_tools.register(agent_tools.Tool(
    name="log_mukadam_payment",
    description="The mukadam / jamadar (gang leader) paid ONE lump sum for several people ('mukadam ne 5 logon ke 3500 "
                "diye'). Splits it equally between the worker and their team members (each person's share goes to their "
                "own ledger) and says if it is below the promised daily rate. Pass the worker's words in `transcript`; "
                "total, people (head count including the worker), days and mukadam name are optional overrides. "
                "Always read the split back and wait for a yes.",
    parameters={"type": "object", "properties": {
        "transcript": {"type": "string", "description": "the worker's words, any Indian language"},
        "total": {"type": "number", "description": "the whole amount the mukadam paid"},
        "people": {"type": "number", "description": "how many people it was for, including the worker"},
        "days": {"type": "number", "description": "for how many days (default 1)"},
        "payer": {"type": "string", "description": "the mukadam's name"},
        "members": {"type": "array", "items": {"type": "string"}, "description": "names of the others"},
        "work_date": {"type": "string", "description": "YYYY-MM-DD, last day covered"}},
        "required": ["transcript"]},
    handler=_lump_preview, commit=_lump_commit, confirm=True, group="money",
    examples=["मुकादम ने 5 लोगों के 3500 दिए", "Mukadam paid 3500 for 5 people for 1 day",
              "মুকাদ্দম ৫ জনের ৩৫০০ টাকা দিয়েছে", "Rajesh mukadam ne 4 logon ke 2800 diye 2 din ke"]))


def _terms_args(args: dict) -> dict:
    p = chain_rules.parse_terms(args.get("transcript") or "")
    for k in chain.TERM_FIELDS:
        if args.get(k) not in (None, ""):
            p[k] = args[k]
    return p


def _terms_preview(conn, worker: dict, args: dict) -> dict:
    lang = _lang(worker, args)
    try:
        d = chain.clean_terms(_terms_args(args))
    except HTTPException as e:
        return {"ok": False, "speak": str(e.detail), "data": {"error": "terms_invalid"}}
    if not any(k in d for k in ("promised_rate", "advance_amount", "food", "room", "travel", "source_state",
                                "source_district", "recruiter_name", "repay_terms")):
        return {"ok": False, "speak": tt(lang, "terms_need"), "data": {"error": "terms_empty"}}
    return {"ok": True, "speak": chain.terms_readback(d, lang),
            "data": {"terms": d, "needs_confirmation": True,
                     "pending": {"tool": "record_hiring_terms",
                                 "args": {**d, "transcript": args.get("transcript") or "", "language": lang}}}}


def _terms_commit(conn, worker: dict, args: dict) -> dict:
    lang = _lang(worker, args)
    data = {k: v for k, v in args.items() if k in chain.TERM_FIELDS}
    r = chain.save_terms(conn, worker, data, transcript=args.get("transcript") or "")
    return {"ok": True, "speak": tt(lang, "terms_saved"), "ui": {"go": "chain", "refresh": True},
            "data": {"terms_id": r["id"], "entry_id": r["entry_id"]}}


agent_tools.register(agent_tools.Tool(
    name="record_hiring_terms",
    description="Record what the worker was PROMISED when they were hired: where they were hired, who recruited them, the "
                "promised daily wage, the advance (dadan / peshgi) and how it is repaid, whether food / room / travel are "
                "provided or deducted, expected duration. Pass the worker's words in `transcript`. Always read it back and "
                "wait for a yes. Do not use this for a normal day of work.",
    parameters={"type": "object", "properties": {
        "transcript": {"type": "string", "description": "the worker's words, any Indian language"},
        "promised_rate": {"type": "number"}, "advance_amount": {"type": "number"},
        "food": {"type": "string", "enum": ["provided", "deducted", "worker"]},
        "room": {"type": "string", "enum": ["provided", "deducted", "worker"]},
        "source_district": {"type": "string"}, "source_state": {"type": "string"}},
        "required": ["transcript"]},
    handler=_terms_preview, commit=_terms_commit, confirm=True, group="money",
    examples=["गाँव में 5000 एडवांस मिला, 700 रोज़ बोला था, खाना उनका", "They promised 700 a day and a 3000 advance, food is deducted",
              "গ্রামে ৫০০০ অগ্রিম পেয়েছি, প্রতিদিন ৭০০ বলেছিল"]))


def _link_preview(conn, worker: dict, args: dict) -> dict:
    lang = _lang(worker, args)
    try:
        d = chain._clean_link({"name": args.get("name"), "role": args.get("role") or "contractor",
                               "phone": number_words.phone_from_args(args), "how_paid": args.get("how_paid")})  # fix5:
    except HTTPException as e:
        return {"ok": False, "speak": str(e.detail), "data": {"error": "link_invalid"}}
    ph = d.get("phone")  # fix5: read the number back grouped
    return {"ok": True, "speak": tt(lang, "link_prev", name=d["name"], role=tt(lang, "role_" + d["role"]))
            + (f" ({number_words.spoken_phone(ph)})" if ph and str(ph).isdigit() and len(str(ph)) == 10 else ""),
            "data": {"needs_confirmation": True, "pending": {"tool": "add_chain_link", "args": {**d, "language": lang}}}}


def _link_commit(conn, worker: dict, args: dict) -> dict:
    r = chain.add_link(conn, worker, {k: args.get(k) for k in ("name", "role", "phone", "how_paid") if args.get(k)})
    return {"ok": True, "speak": tt(_lang(worker, args), "link_saved"), "ui": {"go": "chain", "refresh": True},
            "data": {"link": chain.link_view(r)}}


agent_tools.register(agent_tools.Tool(
    name="add_chain_link",
    description="Add a person to the worker's contractor chain: principal employer, contractor, sub-contractor or mukadam "
                "(gang leader), with their name and optional phone. Read back and wait for a yes.",
    parameters={"type": "object", "properties": {
        "name": {"type": "string"},
        "role": {"type": "string", "enum": list(chain.ROLES)},
        "phone": {"type": "string"}, "how_paid": {"type": "string", "enum": list(chain.HOW_PAID)}},
        "required": ["name"]},
    handler=_link_preview, commit=_link_commit, confirm=True, group="diary",
    examples=["Rajesh mukadam ko chain mein jodo", "ठेकेदार के ऊपर सब-ठेकेदार का नाम जोड़ो", "Add Rajesh as my mukadam"]))


def _show_chain(conn, worker: dict, args: dict) -> dict:
    lang = _lang(worker, args)
    links = chain.list_links(conn, worker["id"], chain.current_engagement_id(conn, worker["id"]))
    if not links:
        return {"ok": True, "speak": tt(lang, "chain_empty"), "ui": {"go": "chain"}, "data": {"links": []}}
    return {"ok": True, "speak": tt(lang, "chain_show", list=chain.chain_line(links, lang)), "ui": {"go": "chain"},
            "data": {"links": [chain.link_view(r) for r in links]}}


agent_tools.register(agent_tools.Tool(
    name="show_chain",
    description="Tell the worker who is in their contractor chain (principal employer, contractor, sub-contractor, mukadam).",
    parameters={"type": "object", "properties": {}, "required": []}, handler=_show_chain, group="diary",
    examples=["Mera thekedar kaun kaun hai?", "मेरी चेन बताओ", "Who is in my contractor chain?"]))


def _promised_vs_paid(conn, worker: dict, args: dict) -> dict:
    lang = _lang(worker, args)
    al = chain.alerts(conn, worker)
    if not al["has_terms"] and not al["alerts"]:
        return {"ok": True, "speak": tt(lang, "a_none"), "ui": {"go": "chain"}, "data": al}
    text = " ".join(a["texts"].get(lang) or a["text"] for a in al["alerts"]) or tt(lang, "a_ok")
    return {"ok": True, "speak": text, "ui": {"go": "chain"}, "data": al}


agent_tools.register(agent_tools.Tool(
    name="check_promised_vs_paid",
    description="Compare what was promised at hiring (daily wage, advance, deductions, pay period) with what was actually paid, "
                "and read out the differences.",
    parameters={"type": "object", "properties": {}, "required": []}, handler=_promised_vs_paid, group="money",
    examples=["Jo bola tha wo mila kya?", "वादे से कितना कम मिला?", "Did I get what was promised?"]))


def _bonded_preview(conn, worker: dict, args: dict) -> dict:
    lang = _lang(worker, args)
    signs = [s for s in (args.get("signals") or chain_rules.parse_signals(args.get("transcript") or ""))
             if s in chain_rules.SIGNALS]
    if not signs:
        return {"ok": False, "speak": tt(lang, "terms_need"), "data": {"error": "no_signs"}}
    text = ", ".join(tt(lang, "sg_" + s) for s in signs)
    return {"ok": True, "speak": tt(lang, "bonded_confirm", signs=text),
            "data": {"needs_confirmation": True, "pending": {"tool": "report_bonded_signs",
                                                              "args": {"signals": signs, "language": lang}}}}


def _bonded_commit(conn, worker: dict, args: dict) -> dict:
    lang = _lang(worker, args)
    chain.add_signals(conn, worker, args.get("signals") or [], source="voice")
    quiet = chain.discreet(conn, worker["id"])        # discreet mode: nothing alarming is said aloud
    speak = tt(lang, "link_saved") if quiet else tt(lang, "bonded_calm")
    return {"ok": True, "speak": speak, "ui": {"go": "bonded", "refresh": True},
            "data": {"signals": chain.active_signals(conn, worker["id"]), "quiet": quiet}}


agent_tools.register(agent_tools.Tool(
    name="report_bonded_signs",
    description="The worker says they are not free to leave, an advance ties them to the job, their ID papers or phone were "
                "taken, or they have not been paid for a long time. Records it gently and opens the rights / helpdesk screen. "
                "Read back and wait for a yes. Never alarm the worker.",
    parameters={"type": "object", "properties": {
        "transcript": {"type": "string", "description": "the worker's words, any Indian language"},
        "signals": {"type": "array", "items": {"type": "string", "enum": list(chain_rules.SIGNALS)}}},
        "required": ["transcript"]},
    handler=_bonded_preview, commit=_bonded_commit, confirm=True, group="safety",
    examples=["ठेकेदार ने मेरा आधार कार्ड रख लिया है", "They won't let us leave until the advance is paid",
              "एडवांस चुकाए बिना जाने नहीं देते"]))


# ------------------------------------------------------------------ voice rules (used when there is no LLM key)

def rule_match(conn, worker: dict, text: str) -> Optional[dict]:
    """Deterministic routes: lump sum, bonded signs, then hiring terms. None for everything else."""
    if chain_rules.parse_lump(text):
        return {"tool": "log_mukadam_payment", "args": {"transcript": text}}
    if chain_rules.parse_signals(text):
        return {"tool": "report_bonded_signs", "args": {"transcript": text}}
    if chain_rules.looks_like_terms(text):
        return {"tool": "record_hiring_terms", "args": {"transcript": text}}
    return None


voice_agent.EXTRA_RULES.append(rule_match)
