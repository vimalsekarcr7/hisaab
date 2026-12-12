"""voiceonb: voice onboarding endpoints (public: the worker has no account yet). Mounted under /api.

  GET  /api/onboard/status   {voice: ok|degraded|over_budget, stt: bool, llm: bool}  -> can the screen offer voice?
  POST /api/onboard/parse    {text, language, field?, expect?} -> {name, home_state, work_city, work_city_known,
                              confidence, source, answer, pin_warning}
Nothing is stored. Docs: docs/dev/VOICEONB.md
"""
from typing import Optional

from fastapi import APIRouter, Request
from pydantic import BaseModel, Field

from .. import usage, voiceonb
from ..config import settings

router = APIRouter()


class ParseIn(BaseModel):
    text: str = Field(default="", max_length=2000)
    language: str = "hi-IN"
    field: Optional[str] = None     # name | home_state | work_city: the screen asked for just this one
    expect: Optional[str] = None    # "confirm": also read a yes / no


@router.get("/onboard/status")
def status():
    v = usage.voice_state()["voice"]
    return {"voice": v, "stt": bool(settings.sarvam_key_set and v == "ok"), "llm": voiceonb.llm_available()}


@router.post("/onboard/parse")
def parse(body: ParseIn, request: Request):
    usage.rate_limit(request, "extract", None, None)
    field = body.field if body.field in voiceonb.FIELDS else None
    expect = "confirm" if body.expect == "confirm" else None
    return voiceonb.parse(body.text, body.language, field, expect)
