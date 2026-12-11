"""Pydantic request models (responses are plain dicts)."""
from typing import Optional

from pydantic import BaseModel, ConfigDict, Field


class WorkerIn(BaseModel):
    name: str = Field(min_length=1, max_length=100)
    language: str = "hi-IN"
    city: str = "Bengaluru"
    phone: Optional[str] = None


class ExtractIn(BaseModel):
    worker_id: int
    transcript: str
    language: Optional[str] = None  # language spoken; defaults to the worker's language


class TtsIn(BaseModel):
    text: str
    language: str = "hi-IN"


class EntryIn(BaseModel):
    # extra keys are kept (model_dump includes them) so feature fields reach hooks via `data`
    model_config = ConfigDict(extra="allow")

    worker_id: int
    transcript: str = ""
    language: Optional[str] = None
    latitude: Optional[float] = None
    longitude: Optional[float] = None
    work_date: Optional[str] = None
    site: Optional[str] = None
    contractor: Optional[str] = None
    start_time: Optional[str] = None
    end_time: Optional[str] = None
    hours: Optional[float] = Field(default=None, ge=0, le=24)
    amount_paid: Optional[float] = Field(default=0, ge=0)
    amount_pending: Optional[float] = Field(default=0, ge=0)
    advance: Optional[float] = Field(default=0, ge=0)
    notes: Optional[str] = None
    entry_type: str = "work"            # work | advance | kharchi | ... (ledger agent defines more)
    engagement_id: Optional[int] = None
    audio_id: Optional[int] = None
    meta: Optional[dict] = None         # free-form JSON, stored as text
