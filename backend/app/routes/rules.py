"""Feature router: wage-rule checks (overtime, deductions, piece-rate measurement, equal pay) and the
minimum-wage rate table. Mounted under /api by routes/__init__.py. Logic: app/rules.py.
Everything is read-time analysis: no route here changes an entry, a balance or a hash."""
import logging
from typing import Optional

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, ConfigDict

from .. import auth, db, hooks, i18n, ledger, rules, wages

log = logging.getLogger("hisaab.rules")
router = APIRouter()


def _worker(conn, worker_id: int) -> dict:
    w = db.get_worker(conn, worker_id)
    if not w:
        raise HTTPException(404, "worker not found")
    return w


def _lang(worker: dict, lang: Optional[str]) -> str:
    return lang if lang in {l["code"] for l in i18n.WORKER_LANGUAGES} else worker["language"]


@router.get("/rules/ping")
def ping():
    return {"module": "rules", "ok": True}


# ------------------------------------------------------------------ worker analysis

@router.get("/workers/{worker_id}/rules")
def worker_rules(worker_id: int, request: Request, lang: Optional[str] = None):
    auth.require_worker_access(request, worker_id)
    with db.get_conn() as conn:
        worker = _worker(conn, worker_id)
        entries = ledger.list_entries(conn, worker_id, newest_first=False)
        return rules.analyse(conn, worker, entries, _lang(worker, lang))


class CheckIn(BaseModel):
    model_config = ConfigDict(extra="allow")
    worker_id: int
    draft: dict
    lang: Optional[str] = None


@router.post("/rules/check")
def check(body: CheckIn, request: Request):
    """Confirm-screen check of a draft that is not saved yet. Pure read."""
    auth.require_worker_access(request, body.worker_id)
    with db.get_conn() as conn:
        worker = _worker(conn, body.worker_id)
        return rules.check_draft(conn, worker, body.draft, _lang(worker, body.lang))


# ------------------------------------------------------------------ per-engagement settings, gender

class EngRulesIn(BaseModel):
    model_config = ConfigDict(extra="ignore")
    skill: Optional[str] = None
    zone: Optional[str] = None
    agreed_food_room_per_day: Optional[float] = None


@router.get("/workers/{worker_id}/engagements/{engagement_id}/rules")
def get_eng_rules(worker_id: int, engagement_id: int, request: Request):
    auth.require_worker_access(request, worker_id)
    with db.get_conn() as conn:
        _worker(conn, worker_id)
        r = rules.engagement_rule(conn, engagement_id)
        if r and r["worker_id"] != worker_id:
            raise HTTPException(404, "engagement not found")
        return r or {"engagement_id": engagement_id, "skill": "unskilled", "zone": None,
                     "agreed_food_room_per_day": None}


@router.put("/workers/{worker_id}/engagements/{engagement_id}/rules")
def put_eng_rules(worker_id: int, engagement_id: int, body: EngRulesIn, request: Request):
    auth.require_worker_access(request, worker_id)
    patch = body.model_dump(exclude_unset=True)
    with db.get_conn() as conn:
        _worker(conn, worker_id)
        return rules.set_engagement_rules(conn, worker_id, engagement_id, patch)


class GenderIn(BaseModel):
    gender: Optional[str] = None


@router.put("/workers/{worker_id}/rules/gender")
def put_gender(worker_id: int, body: GenderIn, request: Request):
    """Optional and worker-entered; send null to clear. Team members' gender is set through the gang API."""
    auth.require_worker_access(request, worker_id)
    with db.get_conn() as conn:
        _worker(conn, worker_id)
        return {"gender": rules.set_worker_gender(conn, worker_id, body.gender)}


# ------------------------------------------------------------------ piece-rate measurements

class MeasurementIn(BaseModel):
    model_config = ConfigDict(extra="ignore")
    engagement_id: Optional[int] = None
    work_date: Optional[str] = None
    item: Optional[str] = None
    unit: Optional[str] = None
    worker_units: float
    contractor_units: float
    unit_rate: float
    evidence_id: Optional[int] = None
    attach_latest_photo: bool = False
    note: Optional[str] = None


@router.post("/workers/{worker_id}/measurements")
def add_measurement(worker_id: int, body: MeasurementIn, request: Request, lang: Optional[str] = None):
    auth.require_worker_access(request, worker_id)
    with db.get_conn() as conn:
        worker = _worker(conn, worker_id)
        m = rules.add_measurement(conn, worker, body.model_dump())
        from .. import rules_text as rt
        m["text"] = rt.measurement_text(_lang(worker, lang), m) if m["flag"] else None
        return m


@router.get("/workers/{worker_id}/measurements")
def list_measurements(worker_id: int, request: Request, lang: Optional[str] = None):
    auth.require_worker_access(request, worker_id)
    from .. import rules_text as rt
    with db.get_conn() as conn:
        worker = _worker(conn, worker_id)
        rows = rules.measurements(conn, worker_id, rules.config(conn))
        for m in rows:
            m["text"] = rt.measurement_text(_lang(worker, lang), m) if m["flag"] else None
        return {"items": rows, "at_stake": round(sum(m["at_stake"] for m in rows if m["flag"]), 2)}


# ------------------------------------------------------------------ rate table

class RateIn(BaseModel):
    model_config = ConfigDict(extra="ignore")
    state: str
    skill: str = "unskilled"
    category: str = wages.RATE_CATEGORY
    zone: Optional[str] = None
    amount_per_day: float
    effective_from: str
    source_url: Optional[str] = None
    verified: bool = False
    note: Optional[str] = None


@router.get("/rules/rates")
def rates(state: Optional[str] = None):
    """Public reference data: every rate row (newest first), with the verify flag."""
    with db.get_conn() as conn:
        return {"rows": rules.list_rates(conn, state), "skills": list(rules.SKILLS),
                "note": "Minimum wages are revised twice a year. Rows marked not verified are placeholders."}


@router.get("/rules/rates/lookup")
def rate_lookup(state: str, skill: str = "unskilled", on_date: Optional[str] = None,
                category: str = wages.RATE_CATEGORY, zone: Optional[str] = None):
    with db.get_conn() as conn:
        row = wages.rate_for(conn, state, skill, on_date, category, zone)
        return {"rate": row}


@router.post("/rules/rates")
def add_rate(body: RateIn, request: Request):
    """Caseworker only: add a new rate. Rates are never edited; the newest effective_from <= the entry date wins."""
    cw = auth.require_caseworker(request)
    with db.get_conn() as conn:
        row = rules.add_rate(conn, body.model_dump(), by=str(cw.get("name") or cw.get("id") or "caseworker"))
        row["verified"] = bool(row["verified"])
        return row


# ------------------------------------------------------------------ summary hook (separate figures only)

def _summary_extras(conn, worker: dict, summary: dict) -> None:
    """Adds summary["rules"] with the separate estimates. Never touches net_owed, totals or shortfall."""
    entries = ledger.list_entries(conn, worker["id"], newest_first=False)
    a = rules.analyse(conn, worker, entries, worker["language"])
    summary["rules"] = {
        "overtime_owed_estimate": a["overtime"]["total_owed_estimate"],
        "overtime_hours": a["overtime"]["total_ot_hours"],
        "deduction_flags": a["deduction_flag_count"],
        "measurement_at_stake": a["measurement_at_stake"],
        "equal_pay_flags": len(a["equal_pay"]),
    }


hooks.summary_extras.append(_summary_extras)
