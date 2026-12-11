"""Feature router: voice_agent. Owned by exactly one feature agent (see docs/dev/FEATURE_CONTRACT.md).
Register hooks here (hooks.before_entry_save.append(...)) and add routes below.
Mounted under /api by main.py."""
from fastapi import APIRouter

router = APIRouter()


@router.get("/voice-agent/ping")
def ping():
    return {"module": "voice_agent", "ok": True}
