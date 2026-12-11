"""Feature router: accuracy evaluation summary (public, read-only).

GET /api/eval/summary serves the latest eval/results/<date>.json (headline numbers per language and
condition; the per-clip detail is stripped unless ?detail=1). Results are produced offline by
eval/run_eval.py; nothing here calls Sarvam.
"""
import json
import os
from pathlib import Path

from fastapi import APIRouter, HTTPException

router = APIRouter()


def _results_dir() -> Path:
    explicit = os.environ.get("EVAL_RESULTS_DIR", "").strip()
    if explicit:
        return Path(explicit)
    here = Path(__file__).resolve()
    for cand in (here.parents[3] / "eval" / "results", Path("/app/eval/results")):  # repo root, docker
        if cand.is_dir():
            return cand
    return here.parents[3] / "eval" / "results"


def latest_results(detail: bool = False) -> dict:
    d = _results_dir()
    files = sorted(d.glob("*.json")) if d.is_dir() else []
    if not files:
        raise HTTPException(404, "no evaluation results published yet")
    data = json.loads(files[-1].read_text(encoding="utf-8"))
    if not detail:
        data.pop("clips", None)
    data["file"] = files[-1].name
    return data


@router.get("/eval/summary")
def eval_summary(detail: int = 0):
    return latest_results(bool(detail))
