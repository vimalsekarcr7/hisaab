"""Hisaab FastAPI app: JSON API under /api, static frontend at /."""
import logging
from contextlib import asynccontextmanager
from datetime import date, datetime, timezone

from fastapi import APIRouter, FastAPI, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import HTMLResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from . import __version__, audio, complaint, db, extractor, i18n, ledger, sarvam, seed, wages
from .config import settings
from .models import EntryIn, ExtractIn, TtsIn, WorkerIn
from .samples import public_samples

log = logging.getLogger("hisaab")


@asynccontextmanager
async def lifespan(app: FastAPI):
    db.init_db()
    if settings.demo_seed:
        try:
            seed.seed_demo()
        except Exception:  # never block startup on demo data
            log.exception("demo seed failed")
    yield


app = FastAPI(title="Hisaab", version=__version__, lifespan=lifespan)
api = APIRouter(prefix="/api")


# ------------------------------------------------------------ error handling

@app.exception_handler(sarvam.KeyNotSet)
async def _key_not_set(_: Request, exc: sarvam.KeyNotSet):
    return JSONResponse(status_code=503, content={
        "error": "key_not_set", "message": "SARVAM_API_KEY not set — use a demo sample"})


@app.exception_handler(sarvam.SarvamError)
async def _provider_error(_: Request, exc: sarvam.SarvamError):
    return JSONResponse(status_code=502, content={"error": "provider_error", "message": str(exc)})


@app.exception_handler(HTTPException)
async def _http_error(_: Request, exc: HTTPException):
    return JSONResponse(status_code=exc.status_code,
                        content={"error": "http_error", "message": str(exc.detail)})


def _worker_or_404(conn, worker_id: int) -> dict:
    w = db.get_worker(conn, worker_id)
    if not w:
        raise HTTPException(404, "worker not found")
    return w


# ------------------------------------------------------------------ meta

@api.get("/health")
def health():
    return {"status": "ok", "sarvam_key_set": settings.sarvam_key_set, "version": __version__}


@api.get("/config")
def config():
    return {"worker_languages": i18n.WORKER_LANGUAGES, "cities": wages.CITIES,
            "sarvam_key_set": settings.sarvam_key_set,
            "min_wage_note": wages.MIN_WAGE_NOTE}


@api.get("/samples")
def samples():
    return public_samples()


# ------------------------------------------------------------------ workers

@api.get("/workers")
def list_workers():
    with db.get_conn() as conn:
        return [dict(r) for r in conn.execute("SELECT * FROM workers ORDER BY id")]


@api.post("/workers")
def create_worker(body: WorkerIn):
    city = wages.city_info(body.city)["name"]  # normalise; unknown -> Bengaluru
    now = datetime.now(timezone.utc).replace(microsecond=0).isoformat()
    with db.get_conn() as conn:
        cur = conn.execute(
            "INSERT INTO workers (name, language, city, phone, created_at) VALUES (?,?,?,?,?)",
            (body.name.strip(), body.language, city, body.phone, now))
        return db.get_worker(conn, cur.lastrowid)


@api.get("/workers/{worker_id}")
def get_worker(worker_id: int):
    with db.get_conn() as conn:
        return _worker_or_404(conn, worker_id)


# ------------------------------------------------------------------ speech

@api.post("/transcribe")
async def transcribe(audio_file: UploadFile = File(..., alias="audio"),
                     language: str = Form("unknown")):
    if not settings.sarvam_key_set:
        raise sarvam.KeyNotSet()
    raw = await audio_file.read()
    if not raw:
        raise HTTPException(400, "empty audio upload")
    data, name, mime = audio.to_wav16k(raw, audio_file.filename or "audio.webm")
    result = sarvam.stt(data, name, mime, language)
    return {"transcript": result["transcript"], "language_code": result["language_code"],
            "source": "sarvam"}


@api.post("/tts")
def tts(body: TtsIn):
    """Without a key (or on provider failure) tell the client to use browser speech."""
    if not settings.sarvam_key_set or not body.text.strip():
        return {"audio_base64": None, "mime": "audio/wav", "fallback": "browser"}
    try:
        return {"audio_base64": sarvam.tts(body.text, body.language), "mime": "audio/wav",
                "fallback": None}
    except sarvam.SarvamError as exc:
        log.warning("TTS failed, falling back to browser: %s", exc)
        return {"audio_base64": None, "mime": "audio/wav", "fallback": "browser"}


# ------------------------------------------------------------------ extract + save

@api.post("/extract")
def extract(body: ExtractIn):
    with db.get_conn() as conn:
        worker = _worker_or_404(conn, body.worker_id)
    # read back in the language the worker spoke (UI language), so text and voice match
    worker_codes = {l["code"] for l in i18n.WORKER_LANGUAGES}
    lang = body.language if body.language in worker_codes else worker["language"]
    draft, source = extractor.extract(body.transcript, lang)
    min_daily = wages.city_info(worker["city"])["min_daily_wage"]
    day_wage = (draft["amount_paid"] or 0) + (draft["amount_pending"] or 0)
    check = wages.wage_check(min_daily, draft["hours"], day_wage)
    return {"draft": draft, "missing_fields": extractor.missing_fields(draft),
            "confirmation_text": i18n.confirmation_text(lang, draft, check["shortfall"]),
            "source": source, "wage_check": check}


@api.post("/entries")
def save_entry(body: EntryIn):
    data = body.model_dump()
    if data.get("work_date"):
        try:
            date.fromisoformat(data["work_date"])
        except ValueError:
            raise HTTPException(422, "work_date must be YYYY-MM-DD")
    # The ledger is append-only, so refuse rows that record nothing.
    if not (data.get("hours") or (data.get("start_time") and data.get("end_time"))
            or any((data.get(k) or 0) > 0 for k in ("amount_paid", "amount_pending", "advance"))):
        raise HTTPException(422, "entry needs hours, start and end time, or an amount")
    with db.get_conn() as conn:
        worker = _worker_or_404(conn, body.worker_id)
        return ledger.add_entry(conn, worker, data)


@api.get("/workers/{worker_id}/entries")
def entries(worker_id: int):
    with db.get_conn() as conn:
        _worker_or_404(conn, worker_id)
        return ledger.list_entries(conn, worker_id)


@api.get("/workers/{worker_id}/summary")
def summary(worker_id: int):
    with db.get_conn() as conn:
        return ledger.summary(conn, _worker_or_404(conn, worker_id))


@api.get("/workers/{worker_id}/verify")
def verify(worker_id: int):
    with db.get_conn() as conn:
        _worker_or_404(conn, worker_id)
        return ledger.verify(conn, worker_id)


# ------------------------------------------------------------------ complaint

def _official_lang(worker: dict, requested):
    if requested in wages.OFFICIAL_LANGUAGES:
        return requested
    return wages.city_info(worker["city"])["official_language"]


def _period(entries_list):
    dates = [e["work_date"] for e in entries_list]
    return (min(dates), max(dates)) if dates else ("-", "-")


@api.get("/workers/{worker_id}/complaint", response_class=HTMLResponse)
def complaint_page(worker_id: int, official_language: str = None):
    with db.get_conn() as conn:
        worker = _worker_or_404(conn, worker_id)
        rows = ledger.list_entries(conn, worker_id, newest_first=False)
        summ = ledger.summary(conn, worker)
        ver = ledger.verify(conn, worker_id)
    official = _official_lang(worker, official_language)
    start, end = _period(rows)
    stmts = complaint.build_statements(worker, summ, start, end, official)
    return HTMLResponse(complaint.render(worker, rows, summ, ver, official, stmts))


@api.get("/workers/{worker_id}/complaint/summary")
def complaint_summary(worker_id: int, official_language: str = None):
    with db.get_conn() as conn:
        worker = _worker_or_404(conn, worker_id)
        rows = ledger.list_entries(conn, worker_id, newest_first=False)
        summ = ledger.summary(conn, worker)
    start, end = _period(rows)
    return {"spoken_summary": i18n.complaint_spoken(worker["language"], summ),
            "whatsapp_text": i18n.whatsapp_text(worker, summ, start, end, worker["language"]),
            "official_language": _official_lang(worker, official_language)}


app.include_router(api)


# ------------------------------------------------------------------ frontend

_front = settings.frontend_dir
if _front.is_dir():
    # html=True serves index.html for "/" and for directory paths
    app.mount("/", StaticFiles(directory=str(_front), html=True), name="frontend")
else:
    @app.get("/", response_class=HTMLResponse, include_in_schema=False)
    def no_frontend():
        return ("<h1>Hisaab API is running</h1><p>Frontend folder not found "
                f"({_front}). See <a href='/docs'>/docs</a>.</p>")
