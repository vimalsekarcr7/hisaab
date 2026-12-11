"""Feature router: jodi / gang (team) mode. Mounted under /api by main.py.

  GET    /api/workers/{id}/team                      members + per-member balances
  POST   /api/workers/{id}/team/members              add a member
  PATCH  /api/workers/{id}/team/members/{mid}        edit a member
  DELETE /api/workers/{id}/team/members/{mid}        deactivate (history is kept)
  GET    /api/workers/{id}/team/members/{mid}/entries
  POST   /api/workers/{id}/team/detect               "meri biwi aur maine ..." -> suggested members
  POST   /api/workers/{id}/team/split                preview each person's share (no write)
  GET    /api/workers/{id}/team/verify               entry_members vs the sealed meta
  GET    /api/workers/{id}/team/claim                printable group application (s.45(5))
  GET    /api/workers/{id}/team/claim/summary        JSON for the app + share text

A team work entry is saved through POST /api/entries with `team: {member_ids, shares?}`; the
gang hooks (registered below) split it and seal the allocation in the entry meta.
Voice tools: add_team_member, log_team_work, get_team_balance, prepare_group_claim.
"""
from typing import Dict, List, Optional

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import HTMLResponse
from pydantic import BaseModel, ConfigDict

from .. import agent_tools, auth, casework, complaint, db, extractor, gang, gang_text, hooks, i18n, ledger, number_words, wages  # fix5: number_words
from ..gang_text import tt, tt_all

router = APIRouter()

hooks.before_entry_save.append(gang.before_entry_save)
hooks.after_entry_save.append(gang.after_entry_save)
hooks.summary_extras.append(gang.summary_extras)


class MemberIn(BaseModel):
    model_config = ConfigDict(extra="ignore")
    name: Optional[str] = None
    relation: Optional[str] = None
    gender: Optional[str] = None
    phone: Optional[str] = None
    wage_rate: Optional[float] = None
    active: Optional[bool] = None


class DetectIn(BaseModel):
    transcript: str = ""


class SplitIn(BaseModel):
    model_config = ConfigDict(extra="ignore")
    hours: Optional[float] = None
    amount_paid: float = 0
    amount_pending: float = 0
    member_ids: List[int] = []
    shares: Optional[Dict[str, dict]] = None


def _worker(conn, request: Request, worker_id: int) -> dict:
    auth.require_worker_access(request, worker_id)
    w = db.get_worker(conn, worker_id)
    if not w:
        raise HTTPException(404, "worker not found")
    return w


def _official(worker: dict, requested) -> str:
    if requested in wages.OFFICIAL_LANGUAGES:
        return requested
    return wages.city_info(worker["city"])["official_language"]


@router.get("/gang/ping")
def ping():
    return {"module": "gang", "ok": True}


@router.get("/workers/{worker_id}/team")
def get_team(worker_id: int, request: Request):
    with db.get_conn() as conn:
        w = _worker(conn, request, worker_id)
        bal = gang.member_balances(conn, w)
        return {"members": bal["members"], "me": bal["me"], "totals": bal["totals"],
                "min_daily_wage": bal["min_daily_wage"], "relations": gang_text.RELATIONS}


@router.post("/workers/{worker_id}/team/members")
def add_member(worker_id: int, body: MemberIn, request: Request):
    with db.get_conn() as conn:
        w = _worker(conn, request, worker_id)
        m, created = gang.add_member(conn, w, body.name, body.relation, body.gender, body.phone, body.wage_rate)
        return {**gang.member_view(m), "created": created}


@router.patch("/workers/{worker_id}/team/members/{member_id}")
def patch_member(worker_id: int, member_id: int, body: MemberIn, request: Request):
    with db.get_conn() as conn:
        w = _worker(conn, request, worker_id)
        patch = {k: v for k, v in body.model_dump().items() if k in body.model_fields_set}
        return gang.member_view(gang.update_member(conn, w["id"], member_id, patch))


@router.delete("/workers/{worker_id}/team/members/{member_id}")
def delete_member(worker_id: int, member_id: int, request: Request):
    with db.get_conn() as conn:
        w = _worker(conn, request, worker_id)
        return gang.member_view(gang.update_member(conn, w["id"], member_id, {"active": False}))


@router.get("/workers/{worker_id}/team/members/{member_id}/entries")
def member_entries(worker_id: int, member_id: int, request: Request):
    with db.get_conn() as conn:
        w = _worker(conn, request, worker_id)
        if not gang.get_member(conn, w["id"], member_id):
            raise HTTPException(404, "team member not found")
        return gang.member_entries(conn, w["id"], member_id)


@router.post("/workers/{worker_id}/team/detect")
def detect(worker_id: int, body: DetectIn, request: Request):
    with db.get_conn() as conn:
        w = _worker(conn, request, worker_id)
        return gang.detect(body.transcript, gang.list_members(conn, w["id"]))


@router.post("/workers/{worker_id}/team/parse-member")
def parse_member(worker_id: int, body: DetectIn, request: Request):
    with db.get_conn() as conn:
        _worker(conn, request, worker_id)
    return gang.parse_member(body.transcript)


@router.post("/workers/{worker_id}/team/split")
def split_preview(worker_id: int, body: SplitIn, request: Request):
    with db.get_conn() as conn:
        w = _worker(conn, request, worker_id)
        data = {"hours": body.hours, "amount_paid": body.amount_paid, "amount_pending": body.amount_pending}
        return gang.allocate(conn, w, data, {"member_ids": body.member_ids, "shares": body.shares})


@router.get("/workers/{worker_id}/team/verify")
def verify_team(worker_id: int, request: Request):
    with db.get_conn() as conn:
        w = _worker(conn, request, worker_id)
        return {**gang.verify_members(conn, w["id"]), "chain": ledger.verify(conn, w["id"])}


def _ids_param(raw: Optional[str]) -> Optional[list]:
    if not raw:
        return None
    try:
        return [int(x) for x in raw.split(",") if x.strip()]
    except ValueError:
        raise HTTPException(422, "member_ids must be comma separated integers")


@router.get("/workers/{worker_id}/team/claim", response_class=HTMLResponse)
def group_claim(worker_id: int, request: Request, official_language: str = None, member_ids: str = None):
    with db.get_conn() as conn:
        w = _worker(conn, request, worker_id)
        data = gang.claim_data(conn, w, _ids_param(member_ids))
        if data["member_count"] == 0:
            raise HTTPException(409, "no team member has recorded work yet")
        ver = ledger.verify(conn, w["id"])
        official = _official(w, official_language)
        extra = hooks.run_complaint_sections(conn, w, official)
    return HTMLResponse(gang.render_claim(w, data, official, ver, extra_html=extra))


def whatsapp_text(worker: dict, data: dict, lang: str) -> str:
    others = [p["name"] for p in data["people"] if not p["lead"]]
    kw = dict(lead=worker["name"], n_others=len(others), names=", ".join(others), city=worker["city"],
              employer="", start=data["start"], end=data["end"], days=i18n.num(data["total_days"]),
              earned=i18n.num(data["total_earned"]), paid=i18n.num(data["total_paid"]),
              pending=i18n.num(data["total_pending"]), short=i18n.num(data["total_shortfall"]))
    parts = []
    if i18n.short(lang) != "en":
        parts.append(gang_text.statement(lang, **kw))
    parts.append(gang_text.statement("en-IN", **kw))
    lines = "\n".join(f"- {p['name']}: {i18n.num(p['claimed'])}" for p in data["people"])
    return "\n\n".join(parts + [lines, f"India Labourline {complaint.HELPLINE} (verify)"])


@router.get("/workers/{worker_id}/team/claim/summary")
def group_claim_summary(worker_id: int, request: Request, official_language: str = None, member_ids: str = None):
    with db.get_conn() as conn:
        w = _worker(conn, request, worker_id)
        data = gang.claim_data(conn, w, _ids_param(member_ids))
    people = [{k: p.get(k) for k in ("id", "name", "relation", "gender", "days", "hours", "earned", "paid", "pending",
                                     "shortfall", "claimed", "lead")} for p in data["people"]]
    spoken = (tt(w["language"], "claim_ready", n=len(people), amt=i18n.num(data["total_claimed"]))
              if data["member_count"] else tt(w["language"], "claim_none"))
    return {"people": people, "member_count": data["member_count"], "total_claimed": data["total_claimed"],
            "total_pending": data["total_pending"], "total_shortfall": data["total_shortfall"],
            "total_earned": data["total_earned"], "total_paid": data["total_paid"], "women": data["women"],
            "start": data["start"], "end": data["end"], "spoken_summary": spoken,
            "whatsapp_text": whatsapp_text(w, data, w["language"]),
            "official_language": _official(w, official_language)}


# ------------------------------------------------------------------ voice tools

def _lang(worker: dict, args: dict) -> str:
    return args.get("language") or worker["language"]


def _rel_suffix(lang: str, relation) -> str:
    return f" ({gang_text.relation_label(relation, lang)})" if relation else ""


def _add_preview(conn, worker: dict, args: dict) -> dict:
    lang = _lang(worker, args)
    name = (args.get("name") or "").strip()
    if not name:
        return {"ok": False, "speak": tt(lang, "need_name"), "data": {"error": "need_name"}}
    existing = gang.find_by_name(conn, worker["id"], name)
    if existing:
        return {"ok": True, "speak": tt(lang, "member_exists", name=existing["name"]), "ui": {"go": "team"},
                "data": {"member": gang.member_view(existing), "exists": True}}
    rel = gang.canon_relation(args.get("relation"))
    pend = {"name": name, "relation": rel, "gender": args.get("gender"), "phone": number_words.phone_from_args(args),  # fix5:
            "wage_rate": args.get("wage_rate"), "language": lang}
    return {"ok": True, "speak": tt(lang, "add_preview", name=name, rel=_rel_suffix(lang, rel)),
            "data": {"needs_confirmation": True, "draft": pend,
                     "pending": {"tool": "add_team_member", "args": pend}}}


def _add_commit(conn, worker: dict, args: dict) -> dict:
    lang = _lang(worker, args)
    m, created = gang.add_member(conn, worker, args.get("name"), args.get("relation"), args.get("gender"),
                                 args.get("phone"), args.get("wage_rate"))
    return {"ok": True, "speak": tt(lang, "member_added" if created else "member_exists", name=m["name"]),
            "ui": {"go": "team", "refresh": True}, "data": {"member": gang.member_view(m), "created": created}}


agent_tools.register(agent_tools.Tool(
    name="add_team_member",
    description="Add a person to the worker's team (jodi / gang): wife, husband, brother, co-worker... who "
                "works with them and may not have the app. Read back and wait for yes before saving.",
    parameters={"type": "object", "properties": {
        "name": {"type": "string"},
        "relation": {"type": "string", "description": "wife, husband, brother, sister, son, daughter, father, "
                                                      "mother, coworker, friend"},
        "gender": {"type": "string", "enum": ["F", "M", "O"]}, "phone": {"type": "string"},
        "wage_rate": {"type": "number", "description": "agreed daily wage in rupees (optional)"}},
        "required": ["name"]},
    handler=_add_preview, commit=_add_commit, confirm=True, group="diary",
    examples=["Meri biwi Sunita ko team mein jodo", "मेरे भाई रमेश को मेरी टीम में जोड़ो",
              "Add my wife Sunita to my team", "என் மனைவி சுனிதாவைக் குழுவில் சேர்"]))


def _shares_text(lang: str, rows: list) -> str:
    out = []
    for r in rows:
        name = tt(lang, "me") if r.get("is_me") else r["name"]
        if r["pending"] > 0:
            out.append(tt(lang, "share_item_pend", name=name, paid=i18n.num(r["paid"]), pend=i18n.num(r["pending"])))
        else:
            out.append(tt(lang, "share_item", name=name, amt=i18n.num(r["paid"])))
    return ", ".join(out)


def _rows(al: dict) -> list:
    return [{**al["me"], "name": "me", "is_me": True}] + [dict(m) for m in al["members"]]


def _resolve_names(conn, worker: dict, names: list, transcript: str) -> tuple:
    """Names / relations the worker said -> (existing member rows, brand-new names with relation)."""
    members = gang.list_members(conn, worker["id"])
    found, new = [], []
    for raw in names:
        raw = str(raw).strip()
        if not raw:
            continue
        low = raw.casefold()
        hit = next((m for m in members if m["name"].casefold() == low), None)
        if not hit:
            rel = gang.canon_relation(raw)
            same = [m for m in members if m["relation"] == rel] if rel in gang_text.RELATIONS else []
            hit = same[0] if len(same) == 1 else next(
                (m for m in members if m["name"].casefold().startswith(low) or low.startswith(m["name"].casefold())), None)
        if hit and hit["id"] not in [f["id"] for f in found]:
            found.append(hit)
        elif not hit and raw.casefold() not in [n["name"].casefold() for n in new]:
            new.append({"name": raw, "relation": None})
    return found, new


def _team_preview(conn, worker: dict, args: dict) -> dict:
    lang = _lang(worker, args)
    transcript = (args.get("transcript") or "").strip()
    draft = extractor.extract(transcript, lang)[0] if transcript else extractor.Draft().model_dump()
    for k in ("work_date", "site", "contractor", "hours", "amount_paid", "amount_pending"):
        if args.get(k) is not None:
            draft[k] = args[k]
    members = gang.list_members(conn, worker["id"])
    names = list(args.get("members") or [])
    det = gang.detect(transcript, members) if transcript else {"mentioned": [], "new_names": [], "relations": []}
    found, new = _resolve_names(conn, worker, names, transcript)
    for mid in det["mentioned"]:
        m = next((x for x in members if x["id"] == mid), None)
        if m and m["id"] not in [f["id"] for f in found]:
            found.append(m)
    for n in det["new_names"]:
        if n.casefold() not in [x["name"].casefold() for x in new] and not any(f["name"].casefold() == n.casefold() for f in found):
            new.append({"name": n, "relation": None})
    if len(new) == 1 and len(det["relations"]) == 1 and not new[0]["relation"]:
        new[0]["relation"] = det["relations"][0]
    if args.get("include_all") and not found and not new:
        found = list(members)
    if not found and not new and not args.get("members"):
        # "hum dono" and exactly one member in the team: that is who they mean
        if len(members) == 1 and det.get("team_hint"):
            found = [members[0]]
    if not found and not new:
        return {"ok": False, "speak": tt(lang, "tw_need_members"), "ui": {"go": "team"},
                "data": {"error": "need_members", "detected": det}}
    hours = draft.get("hours")
    paid, pend = _f0(draft.get("amount_paid")), _f0(draft.get("amount_pending"))
    if not hours and not paid and not pend:
        return {"ok": False, "speak": tt(lang, "tw_need_money"), "data": {"error": "need_money", "draft": draft}}
    resolved = [{"id": m["id"], "name": m["name"]} for m in found] + [
        {"id": f"new:{i}", "name": n["name"]} for i, n in enumerate(new)]
    al = gang.allocate(conn, worker, {"hours": hours, "amount_paid": paid, "amount_pending": pend},
                       {"member_ids": []}, resolved=resolved)
    n_people = al["team"]["n"]
    key = "tw_preview" if hours else "tw_preview_nohours"
    speak = tt(lang, key, n=n_people, hours=i18n.num(hours or 0), paid=i18n.num(paid), pend=i18n.num(pend),
               shares=_shares_text(lang, _rows(al)))
    pending = {"transcript": transcript, "language": lang, "work_date": draft.get("work_date"),
               "site": draft.get("site"), "contractor": draft.get("contractor"), "hours": hours,
               "amount_paid": paid, "amount_pending": pend, "member_ids": [m["id"] for m in found],
               "new_members": new}
    return {"ok": True, "speak": speak, "data": {"draft": draft, "allocation": al, "needs_confirmation": True,
                                                 "pending": {"tool": "log_team_work", "args": pending}}}


def _f0(v) -> float:
    try:
        return float(v or 0)
    except (TypeError, ValueError):
        return 0.0


def _team_commit(conn, worker: dict, args: dict) -> dict:
    lang = _lang(worker, args)
    ids = list(args.get("member_ids") or [])
    for n in args.get("new_members") or []:
        m, _ = gang.add_member(conn, worker, n["name"], n.get("relation"))
        ids.append(m["id"])
    if not ids:
        return {"ok": False, "speak": tt(lang, "tw_need_members"), "data": {"error": "need_members"}}
    entry = {"worker_id": worker["id"], "entry_type": "work", "transcript": args.get("transcript") or "",
             "language": lang, "hours": args.get("hours"), "amount_paid": args.get("amount_paid") or 0,
             "amount_pending": args.get("amount_pending") or 0, "team": {"member_ids": ids}}
    for k in ("work_date", "site", "contractor"):
        if args.get(k):
            entry[k] = args[k]
    saved = ledger.save_entry(conn, worker, entry)
    meta = saved.get("meta") or {}
    rows = [{**meta["me"], "name": "me", "is_me": True}] + list(meta.get("members") or [])
    return {"ok": True, "speak": tt(lang, "tw_saved", shares=_shares_text(lang, rows)),
            "ui": {"go": "team", "refresh": True}, "data": {"entry": saved}}


agent_tools.register(agent_tools.Tool(
    name="log_team_work",
    description="Record one day of work done by the worker TOGETHER with team members (wife, husband, brother, "
                "co-workers; 'hum dono', 'main aur Sunita'). Hours are per person; amounts are the TOTAL paid / "
                "pending for everyone and are split equally between all people so each person gets their own share. "
                "PREFER this over log_work_entry whenever the worker says someone else worked with them. "   # polish
                "Pass the worker's own words in `transcript`. Always read each person's share back and wait for a yes.",
    parameters={"type": "object", "properties": {
        "transcript": {"type": "string", "description": "the worker's words, any Indian language"},
        "members": {"type": "array", "items": {"type": "string"},
                    "description": "names (or relations like wife) of the other people who worked"},
        "hours": {"type": "number", "description": "hours each person worked"},
        "amount_paid": {"type": "number", "description": "total rupees paid to the whole team"},
        "amount_pending": {"type": "number", "description": "total rupees still unpaid for the whole team"},
        "work_date": {"type": "string", "description": "YYYY-MM-DD"}, "site": {"type": "string"},
        "contractor": {"type": "string"}, "include_all": {"type": "boolean", "description": "everyone in the team worked"}},
        "required": ["transcript"]},
    handler=_team_preview, commit=_team_commit, confirm=True, group="money",
    examples=["Aaj main aur Sunita ne 8 ghante kaam kiya, 900 mile dono ko", "मैंने और मेरी बीवी ने आज 8 घंटे काम किया, 900 मिले",
              "Me and my wife worked 8 hours today, got 900 together", "நானும் என் மனைவியும் இன்று 8 மணி நேரம் வேலை செய்தோம், 900 கிடைத்தது"]))


def _balance_tool(conn, worker: dict, args: dict) -> dict:
    lang = _lang(worker, args)
    bal = gang.member_balances(conn, worker, include_inactive=False)
    want = (args.get("name") or "").strip().casefold()
    rows = [m for m in bal["members"] if m["entries"] and (not want or m["name"].casefold().startswith(want))]
    if not rows:
        return {"ok": True, "speak": tt(lang, "bal_none") if bal["members"] else tt(lang, "team_empty"),
                "ui": {"go": "team"}, "data": {"members": bal["members"]}}
    parts = []
    for m in rows:
        t = tt(lang, "bal_item", name=m["name"], earned=i18n.num(m["earned"]), paid=i18n.num(m["paid"]),
               pend=i18n.num(m["pending"]))
        if m["shortfall"] > 0:
            t += " " + tt(lang, "bal_short", short=i18n.num(m["shortfall"]))
        parts.append(t)
    return {"ok": True, "speak": " ".join(parts), "ui": {"go": "team"},
            "data": {"members": rows, "totals": bal["totals"]}}


agent_tools.register(agent_tools.Tool(
    name="get_team_balance",
    description="Tell the worker what each person in their team (wife, brother, co-workers) has earned, been paid "
                "and is still owed, and any minimum-wage underpayment. Optional `name` for one person.",
    parameters={"type": "object", "properties": {"name": {"type": "string"}}, "required": []},
    handler=_balance_tool, group="money",
    examples=["Meri biwi ka kitna baaki hai?", "टीम का हिसाब बताओ", "How much is my team owed?",
              "আমার দলের কার কত পাওনা?"]))


def _claim_tool(conn, worker: dict, args: dict) -> dict:
    lang = _lang(worker, args)
    data = gang.claim_data(conn, worker)
    if data["member_count"] == 0 or data["total_claimed"] <= 0:
        return {"ok": True, "speak": tt(lang, "claim_none"), "ui": {"go": "team"},
                "data": {"member_count": data["member_count"], "total_claimed": data["total_claimed"]}}
    return {"ok": True, "speak": tt(lang, "claim_ready", n=len(data["people"]), amt=i18n.num(data["total_claimed"])),
            "ui": {"go": "team_claim"},
            "data": {"member_count": data["member_count"], "total_claimed": data["total_claimed"],
                     "url": f"/api/workers/{worker['id']}/team/claim"}}


agent_tools.register(agent_tools.Tool(
    name="prepare_group_claim",
    description="Prepare ONE wage-recovery application (Code on Wages s.45(5)) that covers the worker and all "
                "their team members with each person's dues, days and shortfall, and open it.",
    parameters={"type": "object", "properties": {}, "required": []},
    handler=_claim_tool, group="legal",
    examples=["Poori team ke liye shikayat banao", "हम सब की तरफ से एक आवेदन बनाओ", "Make a group claim for my team",
              "எங்கள் எல்லோருக்கும் சேர்த்து ஒரு விண்ணப்பம் செய்"]))
